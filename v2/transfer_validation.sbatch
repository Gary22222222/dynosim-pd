#!/bin/bash
#SBATCH --job-name=dynosim-transfer-val
#SBATCH --account=bcjw-dtai-gh
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:2
#SBATCH --time=00:15:00
#SBATCH --network=single_node_vni,disable_rdzv_get
#SBATCH --output=/u/jsun20/dynosim_pd/results/transfer-val-%j.out
#SBATCH --error=/u/jsun20/dynosim_pd/results/transfer-val-%j.err
set -Eeuo pipefail
root=/u/jsun20/dynosim_pd
result=/work/nvme/bcjw/jsun20/dynosim_pd/native/transfer/validation_${SLURM_JOB_ID}
if [[ "${1:-}" != --step ]];then
 mkdir -p "$result/source"
 cp "$0" "$result/submitted_script.sh"
 cp "$root/v2/nixl_transfer_benchmark.py" "$root/v2/native_transfer_fit.py" "$result/source/"
 cp "$root/configs/native_transfer_plan.json" "$result/source/plan.json"
 exec srun --network=single_node_vni,disable_rdzv_get --nodes=1 --ntasks=1 --cpus-per-task=8 bash "$result/submitted_script.sh" --step
fi
calibration=/work/nvme/bcjw/jsun20/dynosim_pd/native/transfer/calibration_3564428/data
[[ -s "$calibration/native_scalar_parameter.json" ]] || { echo 'Calibration parameter missing; validation not started' >&2;exit 81; }
python3 - "$calibration" <<'VERIFY'
import hashlib,json,subprocess,sys
from pathlib import Path
p=Path(sys.argv[1]);d=json.loads((p/'native_scalar_parameter.json').read_text())
assert d['status']=='calibration_frozen_awaiting_independent_validation'
assert hashlib.sha256((p/'trials.jsonl').read_bytes()).hexdigest()==d['source_trials_sha256']
raw=subprocess.check_output(['sacct','-X','-n','-P','-j','3564428','--format=JobIDRaw,State,ExitCode'],universal_newlines=True)
assert any(row.split('|')[:3]==['3564428','COMPLETED','0:0'] for row in raw.splitlines()),raw
VERIFY
cp "$calibration/native_scalar_parameter.json" "$result/source/frozen-calibration-parameter.json"
for name in SLINGSHOT_VNIS SLINGSHOT_SVC_IDS SLINGSHOT_DEVICES;do [[ -n "${!name:-}" ]] || { echo "Missing $name" >&2;exit 78; };done
module load libfabric/2.3.1
module load craype-network-ofi
source /u/jsun20/venvs/sglang/bin/activate
export CUDA_HOME=/opt/nvidia/hpc_sdk/Linux_aarch64/25.5/cuda/12.9
export NIXL_PLUGIN_DIR="$HOME/nixl-install/lib64/plugins"
export LD_LIBRARY_PATH="$HOME/nixl-install/lib64:$CUDA_HOME/lib64:/opt/cray/libfabric/2.3.1/lib64:${LD_LIBRARY_PATH:-}"
export SGLANG_DISAGGREGATION_NIXL_BACKEND=LIBFABRIC
export FI_CXI_OPTIMIZED_MRS=0 OVERLAP_NIXL_MANUAL_PROGRESS=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
{ date -u;hostname;env | sort | rg '^(SLINGSHOT_|FI_|NIXL_|CUDA_|SLURM_|OVERLAP_)';nvidia-smi --query-gpu=uuid,name,driver_version,memory.total --format=csv;python --version; } > "$result/environment.txt"
python "$result/source/nixl_transfer_benchmark.py" --plan "$result/source/plan.json" --phase validation --output "$result/data"
python "$result/source/native_transfer_fit.py" --phase validation --root "$result/data" --calibration "$calibration"
