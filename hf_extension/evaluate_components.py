"""CPU-only, one-shot component evaluation. Never tunes on the holdout files."""
import argparse
import collections
import json
import statistics
from pathlib import Path
from component_models import ForwardSurface, fit_attention_link, observed_forward_points, sha256


def summarize(errors):
    if not errors:
        return {"n": 0, "mean_ape_pct": None, "p95_ape_pct": None}
    values = sorted(errors)
    at = .95 * (len(values) - 1)
    i = int(at)
    p95 = values[i] + (values[min(i + 1, len(values) - 1)] - values[i]) * (at - i)
    return {"n": len(values), "mean_ape_pct": statistics.mean(values), "p95_ape_pct": p95}


def run(train_files, holdout_files, calibration_trials, validation_trials, output):
    assert not set(map(str, train_files)) & set(map(str, holdout_files))
    train = observed_forward_points(train_files, split="calibration")
    holdout = observed_forward_points(holdout_files, split="shape_holdout")
    # Cross-job holdout records may retain the same explicit split label.
    if not holdout:
        holdout = observed_forward_points(holdout_files, split="calibration")
    surfaces = {k: ForwardSurface(train, k) for k in ["prefill", "decode"]}
    checks = collections.defaultdict(list)
    predictions = []
    for p in holdout:
        try:
            pred = surfaces[p["kind"]].predict_ms(p["batch"], p["new_tokens"], p["total_context_tokens"])
        except ValueError as error:
            predictions.append({"shape": p, "covered": False, "reason": str(error)})
            continue
        ape = 100 * abs(pred - p["wall_ms"]) / p["wall_ms"]
        checks[p["kind"]].append(ape)
        predictions.append({"shape": p, "covered": True, "prediction_ms": pred, "ape_pct": ape})
    service, provenance = fit_attention_link(calibration_trials)
    rows = [json.loads(s) for s in validation_trials.open()]
    assert all(r["verified"] for r in rows)
    assert not {128, 512, 2048, 8192} & {r["case"]["tokens"] for r in rows}
    transfer_cases = collections.defaultdict(list)
    for row in rows:
        if row["split"] != "measurement" or row["case"]["mixed_state"]:
            continue
        for event in row["transfers"]:
            if event["kind"] != "attention":
                continue
            pred = service.duration_ms(event["bytes"])
            transfer_cases[row["case"]["tokens"], row["case"]["concurrency"]].append(
                100 * abs(pred - event["elapsed_ms"]) / event["elapsed_ms"]
            )
    report = {
        "status": "component_model_exploration_not_dynosim_integration",
        "source_sha256": {str(p): sha256(p) for p in train_files + holdout_files + [calibration_trials, validation_trials]},
        "forward_training_shapes": {k: surfaces[k].training_points for k in surfaces},
        "forward_cross_job": {k: summarize(checks[k]) for k in surfaces},
        "forward_holdout_predictions": predictions,
        "transfer_attention_calibration": {**provenance, "startup_ms": service.startup_ms, "bandwidth_gb_s": service.bandwidth_gb_s},
        "transfer_independent_attention": [{"tokens": t, "concurrency": c, **summarize(v)} for (t, c), v in sorted(transfer_cases.items())],
        "limitations": ["Forward interpolation refuses outside training hull", "Transfer regression trained only C1 attention; concurrency/state require independent calibration", "Component predictions are not request TTFT/TPOT or an installed DynoSim extension"],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"forward": report["forward_cross_job"], "transfer": report["transfer_attention_calibration"]}, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--train", nargs="+", type=Path, required=True)
    p.add_argument("--holdout", nargs="+", type=Path, required=True)
    p.add_argument("--calibration-trials", type=Path, required=True)
    p.add_argument("--validation-trials", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run(a.train, a.holdout, a.calibration_trials, a.validation_trials, a.output)
