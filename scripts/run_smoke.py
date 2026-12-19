#!/usr/bin/env python3
from pathlib import Path
import datetime, hashlib, json, os, subprocess, sys
p = Path(__file__).resolve().parent.parent
run_id = datetime.datetime.now(datetime.timezone.utc).strftime("smoke-%Y%m%dT%H%M%SZ")
out = p / "results" / run_id
out.mkdir()
config = p / "configs/smoke_pd.yaml"
cmd = [str(p / ".venv-release/bin/aisimulate"), "predict", "--stack", "dynamo", "--config", str(config), "--output-dir", str(out / "prediction")]
env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
with (out / "run.log").open("w") as log:
    result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
manifest = {"kind": "functional_smoke_only", "hardware_measured": False, "target_model_validated": False, "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(), "command": cmd, "exit_code": result.returncode, "job_id": os.environ.get("SLURM_JOB_ID"), "python": sys.executable}
freeze = subprocess.run([str(p / ".venv-release/bin/python"), "-c", "import importlib.metadata as m,json;print(json.dumps({d.metadata['Name']:d.version for d in m.distributions()},indent=2))"], capture_output=True, text=True)
(out / "packages.json").write_text(freeze.stdout)
(out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(out)
print((out / "run.log").read_text()[-12000:])
sys.exit(result.returncode)
