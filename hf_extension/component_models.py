"""Project-isolated measured component models for a future DynoSim event adapter.

These models do not replace the Mocker scheduler. Training records must be independent
of final request-level validation. Unsupported shapes fail rather than extrapolate.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.interpolate import LinearNDInterpolator


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observed_forward_points(paths: list[Path], split: str = "calibration") -> list[dict]:
    """Aggregate actual per-pass wall times by observed shape, never requested shape."""
    grouped: dict[tuple, list[tuple[float, float]]] = collections.defaultdict(list)
    for path in paths:
        for line in path.open():
            row = json.loads(line)
            scenario = row.get("scenario") or {}
            if scenario.get("phase") != "measurement" or row.get("error"):
                continue
            if (scenario.get("requested") or {}).get("split") != split:
                continue
            batch = int(row["batch_size"])
            new = sum(row.get("extend_seq_lens") or [])
            if new:
                kind = "prefill"
                context = sum(row.get("prefix_lens") or [])
            else:
                kind = "decode"
                context = sum(row.get("seq_lens") or [])
            grouped[kind, batch, new, context].append(
                (float(row["forward_wall_ms"]), float(row["forward_cuda_ms"]))
            )
    result = []
    for (kind, batch, new, context), times in sorted(grouped.items()):
        if len(times) < 30:
            continue
        result.append({
            "kind": kind, "batch": batch, "new_tokens": new,
            "total_context_tokens": context, "samples": len(times),
            "wall_ms": statistics.median(x[0] for x in times),
            "cuda_ms": statistics.median(x[1] for x in times),
        })
    return result


class ForwardSurface:
    """Observed-shape interpolation inside the training convex hull only.

    Prefill axes are batch, total new tokens, mean previous context. Decode
    axes are batch, total active context. One profile is used for one role.
    """

    def __init__(self, points: list[dict], kind: str):
        self.kind = kind
        selected = [p for p in points if p["kind"] == kind]
        if kind not in {"prefill", "decode"} or len(selected) < 4:
            raise ValueError("Insufficient qualified forward points")
        if kind == "prefill":
            x = [[p["batch"], p["new_tokens"], p["total_context_tokens"] / p["batch"]] for p in selected]
        else:
            x = [[p["batch"], p["total_context_tokens"]] for p in selected]
        y = [p["wall_ms"] for p in selected]
        self._interp = LinearNDInterpolator(np.asarray(x, dtype=float), np.asarray(y, dtype=float), fill_value=np.nan)
        self._known = {tuple(a): float(b) for a, b in zip(x, y)}
        self.training_points = len(selected)

    def predict_ms(self, batch: int, new_tokens: int, total_context_tokens: int) -> float:
        if batch < 1 or new_tokens < 0 or total_context_tokens < 0:
            raise ValueError("Invalid forward shape")
        if self.kind == "prefill":
            if new_tokens < 1:
                raise ValueError("Prefill requires new tokens")
            x = (batch, new_tokens, total_context_tokens / batch)
        else:
            if new_tokens != 0 or total_context_tokens < batch:
                raise ValueError("Decode expects one token per sequence and prior context")
            x = (batch, total_context_tokens)
        if x in self._known:
            return self._known[x]
        value = float(self._interp(np.asarray(x, dtype=float))[0])
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"Forward shape outside calibration hull: {self.kind} {x}")
        return value


@dataclass(frozen=True)
class LinkService:
    startup_ms: float
    bandwidth_gb_s: float
    kind: str

    def __post_init__(self):
        if not (math.isfinite(self.startup_ms) and self.startup_ms >= 0):
            raise ValueError("Invalid startup")
        if not (math.isfinite(self.bandwidth_gb_s) and self.bandwidth_gb_s > 0):
            raise ValueError("Invalid bandwidth")

    def duration_ms(self, size_bytes: int) -> float:
        if size_bytes < 0:
            raise ValueError("Negative transfer size")
        return 0.0 if size_bytes == 0 else self.startup_ms + 1000 * size_bytes / (1e9 * self.bandwidth_gb_s)


def fit_attention_link(calibration_trials: Path) -> tuple[LinkService, dict]:
    """C1 attention-only calibration, preserving provenance and zero refit policy."""
    rows = [json.loads(line) for line in calibration_trials.open()]
    measurements = []
    for row in rows:
        if row["split"] != "measurement":
            continue
        if not row["verified"] or row["case"]["concurrency"] != 1 or row["case"]["mixed_state"]:
            raise ValueError("Calibration must contain only verified C1 attention data")
        for event in row["transfers"]:
            if event["kind"] != "attention" or event["elapsed_ms"] <= 0:
                raise ValueError("Unexpected calibration transfer")
            measurements.append(event)
    if len(measurements) < 30 or len({e["bytes"] for e in measurements}) < 3:
        raise ValueError("Insufficient transfer shapes")
    x = np.asarray([[1.0, e["bytes"] / 1e9] for e in measurements])
    y = np.asarray([e["elapsed_ms"] for e in measurements])
    startup, slope = np.linalg.lstsq(x, y, rcond=None)[0]
    if startup < 0 or slope <= 0:
        raise ValueError("Nonphysical fit")
    service = LinkService(float(startup), float(1000 / slope), "attention")
    provenance = {"source_sha256": sha256(calibration_trials), "measurement_transfers": len(measurements), "fit": "nonnegative-intercept linear bytes regression", "scope": "attention C1 observed post-to-DONE, not GDN, queue, or full handoff"}
    return service, provenance


@dataclass(frozen=True)
class TransferRequest:
    request_id: str
    arrival_ms: float
    attention_bytes: int
    recurrent_bytes: int = 0


class FifoLink:
    """Minimal event-time link resource; use only after queue discipline validation."""

    def __init__(self, attention: LinkService, recurrent: LinkService | None = None):
        self.attention = attention
        self.recurrent = recurrent
        self.available_ms = 0.0

    def schedule(self, request: TransferRequest) -> dict:
        if request.arrival_ms < 0 or request.attention_bytes < 0 or request.recurrent_bytes < 0:
            raise ValueError("Invalid transfer event")
        if request.recurrent_bytes and self.recurrent is None:
            raise ValueError("Recurrent service is not calibrated")
        start = max(request.arrival_ms, self.available_ms)
        attention_done = start + self.attention.duration_ms(request.attention_bytes)
        done = attention_done + (self.recurrent.duration_ms(request.recurrent_bytes) if self.recurrent and request.recurrent_bytes else 0)
        self.available_ms = done
        return {"request_id": request.request_id, "arrival_ms": request.arrival_ms,
                "start_ms": start, "attention_done_ms": attention_done, "done_ms": done,
                "queue_ms": start - request.arrival_ms}


@dataclass
class WorkerMemory:
    """Event-updated accounting. Static components must come from calibration."""

    weight_bytes: int
    attention_reserved_bytes: int
    recurrent_reserved_bytes: int
    workspace_bytes: int
    hbm_capacity_bytes: int
    attention_bytes_per_token: int
    recurrent_bytes_per_request: int
    active_attention_tokens: int = 0
    active_recurrent_requests: int = 0
    allocation_failures: int = 0

    def __post_init__(self):
        values = [self.weight_bytes, self.attention_reserved_bytes, self.recurrent_reserved_bytes,
                  self.workspace_bytes, self.hbm_capacity_bytes, self.attention_bytes_per_token,
                  self.recurrent_bytes_per_request]
        if any(v < 0 for v in values) or self.hbm_capacity_bytes == 0:
            raise ValueError("Invalid memory calibration")
        if self.reserved_total_bytes > self.hbm_capacity_bytes:
            raise ValueError("Static allocation exceeds HBM")

    @property
    def reserved_total_bytes(self) -> int:
        return self.weight_bytes + self.attention_reserved_bytes + self.recurrent_reserved_bytes + self.workspace_bytes

    def change(self, attention_tokens: int = 0, recurrent_requests: int = 0) -> dict:
        next_tokens = self.active_attention_tokens + attention_tokens
        next_requests = self.active_recurrent_requests + recurrent_requests
        if next_tokens < 0 or next_requests < 0:
            raise ValueError("Releasing unallocated state")
        if (next_tokens * self.attention_bytes_per_token > self.attention_reserved_bytes or
                next_requests * self.recurrent_bytes_per_request > self.recurrent_reserved_bytes):
            self.allocation_failures += 1
            raise MemoryError("State pool capacity exceeded")
        self.active_attention_tokens = next_tokens
        self.active_recurrent_requests = next_requests
        return self.snapshot()

    def snapshot(self) -> dict:
        return {"weights_bytes": self.weight_bytes,
                "attention_reserved_bytes": self.attention_reserved_bytes,
                "recurrent_reserved_bytes": self.recurrent_reserved_bytes,
                "workspace_bytes": self.workspace_bytes,
                "reserved_total_bytes": self.reserved_total_bytes,
                "active_attention_bytes": self.active_attention_tokens * self.attention_bytes_per_token,
                "active_recurrent_bytes": self.active_recurrent_requests * self.recurrent_bytes_per_request,
                "allocation_failures": self.allocation_failures}
