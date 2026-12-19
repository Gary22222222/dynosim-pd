"""Aggregate independently audited native baseline runs with run/session resampling."""
from __future__ import annotations

import argparse
import collections
import json
import random
import statistics
from pathlib import Path


def quantile(values: list[float], q: float) -> float:
    a = sorted(values)
    if not a:
        raise ValueError("Empty statistic")
    x = (len(a) - 1) * q
    lo = int(x)
    return a[lo] + (a[min(lo + 1, len(a) - 1)] - a[lo]) * (x - lo)


def metrics(rows: list[dict]) -> dict:
    real = [r["real"] for r in rows]
    sim = [r["sim"] for r in rows]
    ape = [r["ape_pct"] for r in rows if r["ape_pct"] is not None]
    return {
        "n": len(rows),
        "real_mean": statistics.mean(real),
        "sim_mean": statistics.mean(sim),
        "signed_error_mean": statistics.mean(r["signed_error"] for r in rows),
        "mean_ape_pct": statistics.mean(ape),
        "real_p50": quantile(real, .5),
        "sim_p50": quantile(sim, .5),
        "real_p95": quantile(real, .95),
        "sim_p95": quantile(sim, .95),
        "real_p99_descriptive": quantile(real, .99),
        "sim_p99_descriptive": quantile(sim, .99),
    }


def resample(runs: list[list[dict]], rng: random.Random) -> list[dict]:
    drawn = []
    for _ in runs:
        one = rng.choice(runs)
        sessions = collections.defaultdict(list)
        for row in one:
            sessions[row["session_id"]].append(row)
        groups = list(sessions.values())
        for _ in groups:
            drawn.extend(rng.choice(groups))
    return drawn


def aggregate(inputs: list[Path], output: Path, draws: int, seed: int) -> None:
    if len(inputs) < 2 or draws < 100:
        raise ValueError("Need at least two runs and 100 bootstrap draws")
    summaries = [json.loads((p / "summary.json").read_text()) for p in inputs]
    provenance = [s["metadata"] for s in summaries]
    keys = ("profile_candidate_sha256", "profile_npz_sha256", "attention_bandwidth_GB_s", "real_protocol_sha256", "input_manifest_sha256")
    for key in keys:
        if any(p[key] != provenance[0][key] for p in provenance):
            raise ValueError("Incompatible baseline input: " + key)
    cases = {c["configuration"] for c in summaries[0]["configurations"]}
    if cases != {f"{track}_c{c}" for track in ("controlled", "natural") for c in (1, 2, 4, 8)}:
        raise ValueError("Incomplete first run")
    if any({c["configuration"] for c in s["configurations"]} != cases for s in summaries):
        raise ValueError("Configuration mismatch")
    rng = random.Random(seed)
    result = {"scope": "native_baseline_run_session_hierarchical_bootstrap", "runs": len(inputs),
              "input_directories": [str(x) for x in inputs], "bootstrap_draws": draws, "seed": seed,
              "notes": ["Sessions within a run are resampled as clusters; runs are resampled first.",
                        "Only four distinct SWE-bench issues; confidence intervals do not measure issue generalization.",
                        "Client and simulated timing boundaries are not identical; no GDN/total-HBM native prediction."],
              "configurations": {}}
    for case in sorted(cases):
        out = {}
        for metric in ("ttft_ms", "tpot_ms", "e2e_ms"):
            per_run = []
            for directory in inputs:
                rows = [json.loads(line) for line in (directory / case / "paired.jsonl").read_text().splitlines()]
                selected = [r for r in rows if r["metric"] == metric]
                if len(selected) != 100:
                    raise ValueError(f"Incomplete pairing: {directory} {case} {metric}")
                if len({(r["session_id"], r["turn"]) for r in selected}) != 100:
                    raise ValueError("Duplicate session/turn pair")
                per_run.append(selected)
            point = metrics([r for one in per_run for r in one])
            samples = collections.defaultdict(list)
            for _ in range(draws):
                sample = metrics(resample(per_run, rng))
                for key in ("real_mean", "sim_mean", "signed_error_mean", "mean_ape_pct", "real_p95", "sim_p95"):
                    samples[key].append(sample[key])
            point["bootstrap_95_ci"] = {key: [quantile(vals, .025), quantile(vals, .975)] for key, vals in samples.items()}
            out[metric] = point
        result["configurations"][case] = out
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    a = parser.parse_args()
    aggregate(a.inputs, a.output, a.draws, a.seed)
