#!/bin/bash
#SBATCH --job-name=dynosim-qwen-smoke
#SBATCH --account=bcjw-dtai-gh
#SBATCH --partition=ghx4-interactive
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gpus-per-node=1
#SBATCH --time=01:00:00
#SBATCH --output=/u/jsun20/dynosim_pd/results/model-smoke-%j.log
set -euo pipefail
cd /u/jsun20/dynosim_pd
export HF_HOME=/u/jsun20/dynosim_pd/.hf-cache
export OMP_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1
export VLLM_WORKER_MULTIPROC_METHOD=spawn
printf 'SLURM_JOB_ID=%s\n' "$SLURM_JOB_ID"
date -u
hostname
nvidia-smi --query-gpu=uuid,name,memory.total,driver_version --format=csv
.venv-serving/bin/python scripts/model_smoke.py
