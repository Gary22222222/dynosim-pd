#!/bin/bash
#SBATCH --job-name=dynosim-cxi-probe
#SBATCH --account=bcjw-dtai-gh
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --gres=gpu:1
#SBATCH --time=00:03:00
#SBATCH --network=single_node_vni,disable_rdzv_get
#SBATCH --output=/u/jsun20/dynosim_pd/results/network-probe-%j.out
#SBATCH --error=/u/jsun20/dynosim_pd/results/network-probe-%j.err
set -Eeuo pipefail
if [[ "${1:-}" != --step ]]; then
    result="/work/nvme/bcjw/jsun20/dynosim_pd/diagnostics/network_${SLURM_JOB_ID}"
    mkdir -p "$result"
    cp "${BASH_SOURCE[0]}" "$result/submitted_script.sh"
    exec srun --network=single_node_vni,disable_rdzv_get --nodes=1 --ntasks=1 bash -x "$result/submitted_script.sh" --step
fi
for required in SLINGSHOT_VNIS SLINGSHOT_SVC_IDS SLINGSHOT_DEVICES; do
    [[ -n "${!required:-}" ]] || { echo "Missing $required" >&2; exit 78; }
    echo "$required=${!required}"
done
# EXIT must fail closed if a sourced module exits early with status zero.
PROBE_COMPLETE=0
trap 'rc=$?; if [[ "$PROBE_COMPLETE" != 1 && "$rc" == 0 ]]; then echo "FAIL: backend probe did not reach completion" >&2; exit 79; fi' EXIT
module load libfabric/2.3.1
module load craype-network-ofi
source /u/jsun20/venvs/sglang/bin/activate
export CUDA_HOME=/opt/nvidia/hpc_sdk/Linux_aarch64/25.5/cuda/12.9
export NIXL_PLUGIN_DIR="$HOME/nixl-install/lib64/plugins"
export LD_LIBRARY_PATH="$HOME/nixl-install/lib64:$CUDA_HOME/lib64:/opt/cray/libfabric/2.3.1/lib64:${LD_LIBRARY_PATH:-}"
export FI_CXI_OPTIMIZED_MRS=0
export OVERLAP_NIXL_MANUAL_PROGRESS=1
export SGLANG_DISAGGREGATION_NIXL_BACKEND=LIBFABRIC
# No model, allocation pool, serving instrumentation or installed files changed.
probe_py="/work/nvme/bcjw/jsun20/dynosim_pd/diagnostics/network_${SLURM_JOB_ID}/backend_probe.py"
cat > "$probe_py" <<'PYPROBE'
from nixl._api import nixl_agent, nixl_agent_config, nixl_thread_sync_t
import uuid
cfg=nixl_agent_config(enable_prog_thread=False,backends=[],num_threads=0,sync_mode=nixl_thread_sync_t.NIXL_THREAD_SYNC_STRICT)
agent=nixl_agent(str(uuid.uuid4()),cfg)
agent.create_backend('LIBFABRIC',{})
print('PASS: LIBFABRIC backend created with Slurm single-node VNI',flush=True)
del agent
PYPROBE

timeout 60s /u/jsun20/venvs/sglang/bin/python "$probe_py"
PROBE_COMPLETE=1
echo "PASS: probe script completed"
