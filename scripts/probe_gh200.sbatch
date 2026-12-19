#!/bin/bash
#SBATCH --job-name=dynosim-probe
#SBATCH --account=bcjw-dtai-gh
#SBATCH --partition=ghx4-interactive
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --gpus-per-node=1
#SBATCH --time=00:05:00
#SBATCH --output=/u/jsun20/dynosim_pd/results/probe-%j.log
set -eu
printf 'SLURM_JOB_ID=%s\n' "$SLURM_JOB_ID"
date -u
hostname
uname -m
nvidia-smi --query-gpu=index,uuid,name,memory.total,driver_version --format=csv
nvidia-smi topo -m
command -v apptainer || true
command -v nvcc || true
