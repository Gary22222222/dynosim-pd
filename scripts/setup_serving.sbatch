#!/bin/bash
#SBATCH --job-name=dynosim-serving-setup
#SBATCH --account=bcjw-dtai-gh
#SBATCH --partition=ghx4-interactive
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gpus-per-node=1
#SBATCH --time=01:00:00
#SBATCH --output=/u/jsun20/dynosim_pd/results/serving-setup-%j.log
set -euo pipefail
project=/u/jsun20/dynosim_pd
cd "$project"
export UV_CACHE_DIR="$project/.uv-cache"
export HF_HOME="$project/.hf-cache"
export OMP_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false
printf 'SLURM_JOB_ID=%s\n' "$SLURM_JOB_ID"
date -u
hostname
nvidia-smi --query-gpu=index,uuid,name,memory.total,driver_version --format=csv
/u/jsun20/.local/bin/uv venv --python 3.12 "$project/.venv-serving"
/u/jsun20/.local/bin/uv pip install --python "$project/.venv-serving/bin/python" 'ai-dynamo[vllm]==1.5.1'
"$project/.venv-serving/bin/python" - <<'PYCODE'
import importlib.metadata as m
import json, os
from pathlib import Path
import torch
import vllm
import dynamo._core
p=Path('/u/jsun20/dynosim_pd')
assert torch.cuda.is_available(), 'CUDA unavailable'
manifest={'job_id':os.environ['SLURM_JOB_ID'], 'purpose':'serving environment validation only; no benchmark', 'cuda':torch.version.cuda, 'gpu':torch.cuda.get_device_name(0), 'visible_memory_bytes':torch.cuda.get_device_properties(0).total_memory, 'packages':{d.metadata['Name']:d.version for d in m.distributions()}}
x=torch.ones(16,device='cuda');assert x.sum().item()==16
dest=p/'results'/('serving-environment-'+os.environ['SLURM_JOB_ID']+'.json')
dest.write_text(json.dumps(manifest,indent=2)+'\n')
print('Serving environment CUDA smoke passed:',dest)
PYCODE
"$project/.venv-serving/bin/python" -m dynamo.vllm --help
