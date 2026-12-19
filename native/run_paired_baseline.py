"""Run unmodified DynoSim Mooncake PD against audited real request lengths.

This is an explicitly limited native baseline, not a qualified mixed-state model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import time
from pathlib import Path

from dynamo.replay.api import run_trace_replay
from dynamo.replay.config import load_engine_args
from qualify_recorded_history import adapt, qualify_report


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    at = q * (len(values) - 1)
    lo = int(at)
    return values[lo] + (values[min(lo + 1, len(values) - 1)] - values[lo]) * (at - lo)


def stats(pairs: list[dict], metric: str) -> dict:
    rows = [p for p in pairs if p["metric"] == metric]
    real = [p["real"] for p in rows]
    sim = [p["sim"] for p in rows]
    signed = [p["signed_error"] for p in rows]
    ape = [p["ape_pct"] for p in rows if p["ape_pct"] is not None]
    return {
        "n": len(rows),
        "real_mean": statistics.mean(real) if real else None,
        "sim_mean": statistics.mean(sim) if sim else None,
        "signed_error_mean": statistics.mean(signed) if signed else None,
        "mean_ape_pct": statistics.mean(ape) if ape else None,
        "real_p50": percentile(real, .5) if real else None,
        "sim_p50": percentile(sim, .5) if sim else None,
        "real_p95": percentile(real, .95) if real else None,
        "sim_p95": percentile(sim, .95) if sim else None,
        "real_p99_descriptive": percentile(real, .99) if real else None,
        "sim_p99_descriptive": percentile(sim, .99) if sim else None,
    }


def run(real_root: Path, output: Path, candidate: Path, bandwidth: float) -> None:
    if not math.isfinite(bandwidth) or bandwidth <= 0:
        raise ValueError("Invalid native bandwidth")
    audit = json.loads((real_root / "measurement-audit.json").read_text())
    if not audit.get("complete") or audit.get("measurement_requests") != 800:
        raise ValueError("Real rep0 audit incomplete")
    protocol = json.loads((real_root / "source/measurement-protocol.json").read_text())
    profile = json.loads(candidate.read_text())
    if profile["scope"] != "native_unmodified" or profile["profile_kind"] != "native_npz":
        raise ValueError("Expected native NPZ candidate")
    manifest = json.loads((real_root / "source/input-manifest.json").read_text())
    source_hashes = {x["file"]: x["sha256"] for x in manifest["files"]}
    output.mkdir(parents=True, exist_ok=False)
    metadata = {
        "scope": "unmodified_native_DynoSim_conditional_output_length_baseline",
        "qualification": "exploratory_baseline_not_high_fidelity_qualified",
        "real_root": str(real_root),
        "real_protocol_sha256": sha(real_root / "source/measurement-protocol.json"),
        "input_manifest_sha256": sha(real_root / "source/input-manifest.json"),
        "profile_candidate_sha256": sha(candidate),
        "profile_npz_sha256": {r: sha(Path(profile["workers"][r]["planner_profile_data"])) for r in ("prefill", "decode")},
        "attention_bandwidth_GB_s": bandwidth,
        "bandwidth_status": "C1 calibrated; independent 24-case qualification failed (2/24 passed)",
        "transfer_scope": "attention_only_scalar; GDN, concurrency and overlap missing",
        "timing_scope": "native NPZ reduced prefill axes; not validated across all prompt shapes",
        "memory_scope": "native output has no comparable total HBM/GDN/workspace",
        "client_vs_sim_boundary": "real client arrival vs native simulated engine/queue/handoff; frontend and network mapping uncalibrated",
        "natural_scope": "conditional on actual realized output length; no EOS position prediction",
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    all_summaries = []
    for folder in sorted(real_root.iterdir()):
        if folder.name not in {f"{track}_c{c}" for track in ("controlled", "natural") for c in (1, 2, 4, 8)}:
            continue
        real_manifest = json.loads((folder / "manifest.json").read_text())
        src = Path(real_manifest["input"])
        if sha(src) != source_hashes[str(src)]:
            raise ValueError("Input changed: " + str(src))
        original = [json.loads(line) for line in src.read_text().splitlines()]
        actual = [json.loads(line) for line in (folder / "measurement.requests.jsonl").read_text().splitlines()]
        if len(actual) != 100 or {r["rid"] for r in actual} != {r["rid"] for r in original if r["phase"] == "measurement"}:
            raise ValueError("Real request identity/count mismatch")
        actual_by_rid = {r["rid"]: r for r in actual}
        rows = []
        for row in original:
            row = dict(row)
            if row["phase"] == "measurement":
                measured = actual_by_rid[row["rid"]]
                n = len(measured["output_ids"])
                if n != measured["completion_tokens"] or n != measured["server_meta"]["completion_tokens"]:
                    raise ValueError("Cumulative IDs and counts disagree")
                if row["ignore_eos"] and n != 128:
                    raise ValueError("Controlled output is not 128")
                row["output_tokens"] = n
            rows.append(row)
        case = output / folder.name
        case.mkdir()
        adapt(rows, case)
        args = {}
        for role in ("prefill", "decode"):
            raw = {**profile["workers"][role], "worker_type": role, "kv_transfer_bandwidth": bandwidth}
            args[role] = load_engine_args(raw)
        start = time.perf_counter()
        report = run_trace_replay(
            [str(case / "measurement.mooncake.jsonl")],
            prefill_engine_args=args["prefill"], decode_engine_args=args["decode"],
            num_prefill_workers=1, num_decode_workers=1,
            replay_mode="offline", trace_format="mooncake", trace_block_size=1,
            replay_concurrency=real_manifest["concurrency"], capture_per_request=True,
        ).to_dict()
        cpu_s = time.perf_counter() - start
        qualify_report(report, rows, real_manifest["concurrency"])
        (case / "native_report.json").write_text(json.dumps(report) + "\n")
        simulated = {(r["session_id"], r["turn_index"]): r for r in report["per_request"]}
        pairs = []
        for measured in actual:
            sim = simulated[(measured["session_id"], measured["turn"])]
            if sim["output_length"] != len(measured["output_ids"]) or sim["input_length"] != measured["input_tokens"]:
                raise ValueError("Request work differs")
            metrics = {
                "ttft_ms": (measured["ttft_ms"], sim["ttft_ms"]),
                "tpot_ms": (measured["tpot_ms"], None if sim["output_length"] < 2 else (sim["last_token_ms"] - sim["first_token_ms"]) / (sim["output_length"] - 1)),
                "e2e_ms": (measured["e2e_ms"], sim["e2e_latency_ms"]),
            }
            for metric, (real, prediction) in metrics.items():
                if real is None or prediction is None:
                    continue
                pairs.append({"rid": measured["rid"], "session_id": measured["session_id"],
                              "turn": measured["turn"], "track": measured["track"],
                              "rep": measured["rep"], "concurrency": real_manifest["concurrency"],
                              "input_tokens": measured["input_tokens"],
                              "output_tokens": len(measured["output_ids"]), "metric": metric,
                              "real": real, "sim": prediction,
                              "signed_error": prediction - real,
                              "ape_pct": 100 * abs(prediction - real) / real if real else None})
        (case / "paired.jsonl").write_text("".join(json.dumps(p) + "\n" for p in pairs))
        real_wall_s = json.loads((folder / "measurement.summary.json").read_text())["wall_s"]
        sim_wall_s = report["summary"]["duration_ms"] / 1000
        summary = {"configuration": folder.name, "requests": len(actual),
                   "real_wall_s": real_wall_s, "simulated_wall_s": sim_wall_s,
                   "cpu_replay_s": cpu_s,
                   "real_request_per_s": len(actual) / real_wall_s,
                   "sim_request_per_s": len(actual) / sim_wall_s,
                   "real_output_tokens_per_s": sum(len(r["output_ids"]) for r in actual) / real_wall_s,
                   "sim_output_tokens_per_s": sum(len(r["output_ids"]) for r in actual) / sim_wall_s,
                   "metrics": {m: stats(pairs, m) for m in ("ttft_ms", "tpot_ms", "e2e_ms")}}
        all_summaries.append(summary)
        (output / "progress.json").write_text(json.dumps(all_summaries, indent=2) + "\n")
        print(json.dumps({"configuration": folder.name, "paired_requests": len(actual), "ttft_mean_ape_pct": summary["metrics"]["ttft_ms"]["mean_ape_pct"]}), flush=True)
    if len(all_summaries) != 8:
        raise ValueError("Incomplete eight-configuration baseline")
    (output / "summary.json").write_text(json.dumps({"metadata": metadata, "configurations": all_summaries}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--real-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=Path("/u/jsun20/dynosim_pd/configs/native_profile.calibrated_candidate.json"))
    parser.add_argument("--bandwidth", type=float, default=90.846529676108)
    args = parser.parse_args()
    run(args.real_root, args.output, args.candidate, args.bandwidth)
