#!/bin/bash
#SBATCH --job-name=dynosim-prefill-holdout
#SBATCH --account=bcjw-dtai-gh
#SBATCH --partition=ghx4
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --gpus-per-node=1
#SBATCH --time=00:20:00
#SBATCH --output=/u/jsun20/dynosim_pd/results/v2-prefill-holdout-%j.out
#SBATCH --error=/u/jsun20/dynosim_pd/results/v2-prefill-holdout-%j.err
set -Eeuo pipefail
trap 'rc=$?; printf "Calibration error line=%s status=%s\n" "$LINENO" "$rc" >&2' ERR
root=/u/jsun20/dynosim_pd
result=/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/A_holdout_${SLURM_JOB_ID}
if [[ "${1:-}" != --pipeline-step ]]; then
    mkdir -p "$result/source/hooks"
    cp "$0" "$result/submitted_script.sh"
    cp "$root/v2/hooks/sitecustomize.py" "$result/source/hooks/"
    cp "$root/v2/capacity.py" "$root/v2/calibration_driver.py" "$root/scripts/fetch_target_model.py" "$result/source/"
    cp "$root/FORMAL_EXPERIMENT_PLAN.md" "$result/source/"
    cp "$root/configs/prefill_holdout.json" "$result/source/formal_v2.json"
    exec srun --nodes=1 --ntasks=1 --cpus-per-task=16 bash "$result/submitted_script.sh" --pipeline-step
fi
source /u/jsun20/venvs/sglang/bin/activate
export CUDA_HOME=/opt/nvidia/hpc_sdk/Linux_aarch64/25.5/cuda/12.9
export NIXL_PLUGIN_DIR=/u/jsun20/nixl-install/lib64/plugins
export SGLANG_DISAGGREGATION_NIXL_BACKEND=LIBFABRIC
export LD_LIBRARY_PATH="/u/jsun20/nixl-install/lib64:$CUDA_HOME/lib64:/opt/cray/libfabric/2.3.1/lib64:${LD_LIBRARY_PATH:-}"
module load libfabric/2.3.1
module load craype-network-ofi
export FI_CXI_OPTIMIZED_MRS=0
export OVERLAP_NIXL_MANUAL_PROGRESS=1
export PYTHONUNBUFFERED=1
export DYNOSIM_CALIBRATION_DIR="$result/forward"
export DYNOSIM_CALIBRATION_CONTROL="$result/calibration/control.json"
export PYTHONPATH="$result/source/hooks${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$result/calibration" "$result/forward"
{ date -u; hostname; python --version; nvidia-smi --query-gpu=uuid,name,memory.total,driver_version --format=csv; } > "$result/environment.txt"
python - "$result" <<'PY'
import hashlib,importlib.metadata as m,json,os,sys
from pathlib import Path
p=Path(sys.argv[1]);config=p/'source/formal_v2.json'
d={'stage':'A','job_id':os.environ['SLURM_JOB_ID'],'config_sha256':hashlib.sha256(config.read_bytes()).hexdigest(),'packages':{d.metadata['Name']:d.version for d in m.distributions()},'source_hashes':{str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in (p/'source').rglob('*') if f.is_file()},'status':'started','purpose':'independent forward calibration; synchronization instrumentation enabled only here'}
(p/'manifest.json').write_text(json.dumps(d,indent=2)+'\n')
PY
model=$(python "$result/source/fetch_target_model.py" --local-only 2> "$result/model-validation.log")
server_pid='';sampler_pid=''
cleanup() {
    local rc=$?;trap - EXIT INT TERM
    for pid in "$server_pid" "$sampler_pid"; do
        [[ -z "$pid" ]] && continue
        kill -TERM "$pid" 2>/dev/null || true
        local deadline=$((SECONDS+30))
        while kill -0 "$pid" 2>/dev/null && (( SECONDS < deadline )); do sleep 1; done
        if kill -0 "$pid" 2>/dev/null; then printf 'forced kill %s\n' "$pid" >> "$result/shutdown.txt";kill -KILL "$pid" 2>/dev/null || true;fi
        if wait "$pid";then printf 'pid=%s status=0\n' "$pid" >> "$result/shutdown.txt";else printf 'pid=%s status=%s\n' "$pid" "$?" >> "$result/shutdown.txt";fi
    done
    printf '%s\n' "$rc" > "$result/pipeline_exit_code.txt"
    return "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
nvidia-smi --query-gpu=timestamp,index,uuid,memory.used,memory.total,utilization.gpu --format=csv -lms 100 > "$result/gpu-memory.csv" 2> "$result/gpu-memory.err" &
sampler_pid=$!
python -m sglang.launch_server --model-path "$model" --host 127.0.0.1 --port 30000 --tp 1 --dtype bfloat16 --context-length 32768 --max-running-requests 16 --mem-fraction-static 0.85 --disable-cuda-graph --skip-server-warmup --attention-backend flashinfer --random-seed 42 --stream-interval 1 --enable-metrics > "$result/server.log" 2>&1 &
server_pid=$!
healthy=0
for ((i=0;i<900;i++));do
    if curl -sf http://127.0.0.1:30000/health > /dev/null;then healthy=1;break;fi
    if ! kill -0 "$server_pid" 2>/dev/null;then tail -80 "$result/server.log";exit 1;fi
    sleep 2
done
[[ "$healthy" == 1 ]]
curl -sf http://127.0.0.1:30000/get_server_info > "$result/server-info.json"
python "$result/source/calibration_driver.py" --config "$result/source/formal_v2.json" --output "$result/calibration"
test -s "$result/calibration/driver_complete.json"
