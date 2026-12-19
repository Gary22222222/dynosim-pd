#!/usr/bin/env python3
"""Compare paired run summaries; never generates measurement values.
Input CSV: config_id,split,metric,statistic,unit,component,real,sim
Rows must use matching definitions and the same deployment/trace manifest.
"""
import argparse
import csv
import math
from pathlib import Path

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    if args.input.resolve() == args.output.resolve():
        ap.error("input and output must differ")
    rows = []
    seen = set()
    with args.input.open(newline="") as stream:
        reader = csv.DictReader(stream)
        required = ["config_id", "split", "metric", "statistic", "unit", "component", "real", "sim"]
        if not set(required).issubset(reader.fieldnames or []):
            ap.error("missing required columns: " + ",".join(required))
        for row in reader:
            key = tuple(row[k] for k in required[:-2])
            if key in seen:
                ap.error("duplicate pair: " + repr(key))
            seen.add(key)
            real, sim = float(row["real"]), float(row["sim"])
            if not all(math.isfinite(v) and v >= 0 for v in (real, sim)):
                ap.error("metrics must be finite and nonnegative")
            row["signed_error_pct"] = "" if real == 0 else 100 * (sim - real) / real
            row["ape_pct"] = "" if real == 0 else abs(row["signed_error_pct"])
            rows.append({k: row[k] for k in required + ["signed_error_pct", "ape_pct"]})
    with args.output.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=required + ["signed_error_pct", "ape_pct"])
        writer.writeheader()
        writer.writerows(rows)
    print("Compared {} pairs".format(len(rows)))

if __name__ == "__main__":
    main()
