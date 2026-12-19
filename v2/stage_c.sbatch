#!/bin/bash
#SBATCH --job-name=dynosim-v2-validate
#SBATCH --nodes=1
#SBATCH --network=single_node_vni,disable_rdzv_get
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --account=bcjw-dtai-gh
#SBATCH --gres=gpu:2
#SBATCH --time=02:30:00
#SBATCH --output=/u/jsun20/dynosim_pd/results/v2-validate-%j.out
#SBATCH --error=/u/jsun20/dynosim_pd/results/v2-validate-%j.err

set -Eeuo pipefail
trap 'rc=$?; printf "Pipeline error: line=%s status=%s\n" "$LINENO" "$rc" >&2' ERR

# Run the complete pipeline in one Slurm step so CXI step setup applies
# equally to prefill, decode, and router. Keep the batch environment for comparison.
if [[ "${1:-}" != "--pipeline-step" ]]; then
    RESULT_DIR="/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/C_rep${FORMAL_REP:-0}_${SLURM_JOB_ID}"
    mkdir -p "$RESULT_DIR"
    {
        date
        hostname
        env | LC_ALL=C sort | grep -E '^(OVERLAP_|SLURM_|SLINGSHOT_|FI_|CXI_|CUDA_VISIBLE_DEVICES=|LD_LIBRARY_PATH=|NIXL_|SGLANG_DISAGGREGATION_)' || true
    } > "$RESULT_DIR/batch_environment.txt" 2>&1
    cp -- "${BASH_SOURCE[0]}" "$RESULT_DIR/submitted_script.sh"
    mkdir -p "$RESULT_DIR/source"
    cp /u/jsun20/dynosim_pd/v2/managed_shutdown.py "$RESULT_DIR/source/"
    cp /u/jsun20/dynosim_pd/v2/client.py "$RESULT_DIR/source/client.py"
    cp /u/jsun20/dynosim_pd/scripts/qwen_pd_smoke_client.py /u/jsun20/dynosim_pd/scripts/host_memory.py /u/jsun20/dynosim_pd/scripts/fetch_target_model.py "$RESULT_DIR/source/"
    cp /u/jsun20/dynosim_pd/configs/formal_v2.json /u/jsun20/dynosim_pd/configs/versions.json /u/jsun20/dynosim_pd/FORMAL_EXPERIMENT_PLAN.md "$RESULT_DIR/source/"
    cp /work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/manifest.json "$RESULT_DIR/source/input-manifest.json"
    cp /u/jsun20/dynosim_pd/v2/measurement_protocol.json "$RESULT_DIR/source/measurement-protocol.json"
    cp /u/jsun20/dynosim_pd/v2/measurement_protocol.py /u/jsun20/dynosim_pd/v2/audit_real_measurement.py "$RESULT_DIR/source/"
    mkdir -p "$RESULT_DIR/source/hooks"
    cp /u/jsun20/dynosim_pd/v2/hooks_memory/sitecustomize.py "$RESULT_DIR/source/hooks/"

    exec srun --network=single_node_vni,disable_rdzv_get --nodes=1 --ntasks=1 --cpus-per-task="${SLURM_CPUS_PER_TASK:-16}" \
        bash "$RESULT_DIR/submitted_script.sh" --pipeline-step
fi

# Slurm must allocate actual CXI credentials; never copy values from old jobs.
for required in SLINGSHOT_VNIS SLINGSHOT_SVC_IDS SLINGSHOT_DEVICES; do
    if [[ -z "${!required:-}" ]]; then
        echo "Missing Slurm CXI credential: $required; refusing model load" >&2
        exit 78
    fi
done

echo "=================================================="
echo "SGLang 1P1D Benchmark"
echo "JOB: ${SLURM_JOB_ID}"
echo "HOST: $(hostname)"
echo "DATE: $(date)"
echo "=================================================="

RESULT_DIR="/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/C_rep${FORMAL_REP:-0}_${SLURM_JOB_ID}"
source "$HOME/venvs/sglang/bin/activate"

export NIXL_PLUGIN_DIR="$HOME/nixl-install/lib64/plugins"
export SGLANG_DISAGGREGATION_NIXL_BACKEND=LIBFABRIC
export CUDA_HOME=/opt/nvidia/hpc_sdk/Linux_aarch64/25.5/cuda/12.9

export LD_LIBRARY_PATH="$HOME/nixl-install/lib64:/opt/nvidia/hpc_sdk/Linux_aarch64/25.5/cuda/12.9/lib64:/opt/cray/libfabric/2.3.1/lib64:${LD_LIBRARY_PATH:-}"

module load libfabric/2.3.1
module load craype-network-ofi

# Job 3206277: both schedulers stalled in cxip_mr_enable_opt /
# cxip_mr_wait_append. Use the CXI-documented standard MR path on both peers.
# Keep this setting in startup_diagnostics.txt for benchmark reproducibility.
export FI_CXI_OPTIMIZED_MRS=0
# Job 3241770: both MR modes passed only with background progress disabled.
# Keep MR mode fixed for this full-pipeline validation.
export OVERLAP_NIXL_MANUAL_PROGRESS=1

export PYTHONUNBUFFERED=1
export TZ=UTC
export PYTHONPATH="$RESULT_DIR/source/hooks${PYTHONPATH:+:$PYTHONPATH}"
export DYNOSIM_MEMORY_DIR="$RESULT_DIR/memory"
unset DYNOSIM_CALIBRATION_CONTROL DYNOSIM_CALIBRATION_DIR
python "$RESULT_DIR/source/measurement_protocol.py" verify --protocol "$RESULT_DIR/source/measurement-protocol.json"


WORKDIR="$HOME/swebench-workload/overlap_experiment"
cd "$WORKDIR"

MODEL_ROOT="$HOME/.cache/huggingface/hub/models--meta-llama--Llama-3.1-8B-Instruct/snapshots"

BENCHMARK="$WORKDIR/benchmark_latency.py"

RESULT_DIR="/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/C_rep${FORMAL_REP:-0}_${SLURM_JOB_ID}"
mkdir -p "$RESULT_DIR"

# Capture diagnostics before a startup failure can bypass environment.txt.
{
    date
    hostname
    env | LC_ALL=C sort | grep -E '^(OVERLAP_|SLURM_|SLINGSHOT_|FI_|CXI_|CUDA_VISIBLE_DEVICES=|LD_LIBRARY_PATH=|NIXL_|SGLANG_DISAGGREGATION_|CUDA_HOME=|VIRTUAL_ENV=)' || true
    module list 2>&1 || true
    command -v python fi_info || true
    ldd "$NIXL_PLUGIN_DIR/libplugin_LIBFABRIC.so" || true
    timeout 30s fi_info -p cxi || true
} > "$RESULT_DIR/startup_diagnostics.txt" 2>&1

PREFILL_PORT=30000
DECODE_PORT=30001
ROUTER_PORT=30002
BOOTSTRAP_PORT=8998

# ==================================================
# Find model
# ==================================================

MODEL=$(python "$RESULT_DIR/source/fetch_target_model.py" --local-only 2> "$RESULT_DIR/model-validation.log")
if [[ ! -f "$MODEL/config.json" ]]; then echo "Model download incomplete"; exit 1; fi
echo "MODEL = $MODEL"

# ==================================================
# PIDs
# ==================================================

PREFILL_PID=""
DECODE_PID=""
ROUTER_PID=""
MONITOR_PID=""
HOST_MONITOR_PID=""

terminate_one() {
    local role="$1" pid="$2" code=0
    [[ -z "$pid" ]] && return 0
    if ! python "$RESULT_DIR/source/managed_shutdown.py" --pid "$pid" --timeout 30 --output "$RESULT_DIR/shutdown-${role}.json";then
        printf 'tree_shutdown_error role=%s pid=%s\n' "$role" "$pid" >> "$RESULT_DIR/shutdown-errors.txt"
    fi
    if wait "$pid";then code=0;else code=$?;fi
    python "$RESULT_DIR/source/managed_shutdown.py" --output "$RESULT_DIR/shutdown-${role}.json" --finalize "$code" --log "$RESULT_DIR/${role}.log" || true
    printf '%s\t%s\t%s\n' "$role" "$pid" "$code" >> "$RESULT_DIR/shutdown.tsv"
}

cleanup() {
    local result=$?
    trap - EXIT INT TERM
    printf 'role\tpid\texit_status\n' > "$RESULT_DIR/shutdown.tsv"
    terminate_one router "$ROUTER_PID"
    terminate_one prefill "$PREFILL_PID"
    terminate_one decode "$DECODE_PID"
    terminate_one host_sampler "$HOST_MONITOR_PID"
    terminate_one gpu_sampler "$MONITOR_PID"
    sleep 2 # Allow already-exited children/network resources to quiesce; not proof of CXI release.
    printf '%s\n' "$result" > "$RESULT_DIR/pipeline_exit_code.txt"
    return "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ==================================================
# Check ports
# ==================================================

for port in \
    "$PREFILL_PORT" \
    "$DECODE_PORT" \
    "$ROUTER_PORT"
do
    if ss -ltn 2>/dev/null | grep -q ":${port} "; then
        echo "ERROR: port $port already in use."
        exit 1
    fi
done

# ==================================================
# Prefill
# ==================================================

echo
echo "Starting Prefill..."
nvidia-smi --query-gpu=timestamp,index,uuid,memory.used,memory.total,utilization.gpu --format=csv -lms 100 > "$RESULT_DIR/gpu-memory.csv" 2> "$RESULT_DIR/gpu-memory.err" &
MONITOR_PID=$!


DYNOSIM_WORKER_ROLE=prefill \
CUDA_VISIBLE_DEVICES=0 \
python -m sglang.launch_server \
    --model-path "$MODEL" \
    --host 127.0.0.1 \
    --port "$PREFILL_PORT" \
    --tp 1 \
    --dtype bfloat16 \
    --context-length 32768 \
    --max-running-requests 16 \
    --mem-fraction-static 0.85 \
    --disable-cuda-graph \
    --skip-server-warmup \
    --stream-interval 1 \
    --random-seed 42 \
    --enable-metrics \
    --enable-request-time-stats-logging \
    --disaggregation-mode prefill \
    --disaggregation-transfer-backend nixl \
    --disaggregation-bootstrap-port "$BOOTSTRAP_PORT" \
    --attention-backend flashinfer \
    > "$RESULT_DIR/prefill.log" 2>&1 &

PREFILL_PID=$!

echo "Prefill PID = $PREFILL_PID"

# ==================================================
# Decode
# ==================================================

echo
echo "Starting Decode..."

DYNOSIM_WORKER_ROLE=decode \
CUDA_VISIBLE_DEVICES=1 \
python -m sglang.launch_server \
    --model-path "$MODEL" \
    --host 127.0.0.1 \
    --port "$DECODE_PORT" \
    --tp 1 \
    --dtype bfloat16 \
    --context-length 32768 \
    --max-running-requests 16 \
    --mem-fraction-static 0.85 \
    --disable-cuda-graph \
    --skip-server-warmup \
    --stream-interval 1 \
    --random-seed 42 \
    --enable-metrics \
    --enable-request-time-stats-logging \
    --disaggregation-mode decode \
    --disaggregation-transfer-backend nixl \
    --disaggregation-bootstrap-port "$BOOTSTRAP_PORT" \
    --attention-backend flashinfer \
    > "$RESULT_DIR/decode.log" 2>&1 &

DECODE_PID=$!
python "$RESULT_DIR/source/host_memory.py" "$RESULT_DIR/host-rss.jsonl" "$PREFILL_PID" "$DECODE_PID" > "$RESULT_DIR/host-rss.out" 2> "$RESULT_DIR/host-rss.err" &
HOST_MONITOR_PID=$!

echo "Decode PID = $DECODE_PID"

# ==================================================
# Health check
# ==================================================

wait_health() {
    local port="$1"
    local name="$2"

    echo "Waiting for $name..."

    for i in $(seq 1 900); do
        if curl -sf \
            "http://127.0.0.1:${port}/health" \
            >/dev/null 2>&1
        then
            echo "$name is healthy."
            return 0
        fi

        if [[ "$name" == "Prefill" ]] &&
           ! kill -0 "$PREFILL_PID" 2>/dev/null
        then
            echo "ERROR: Prefill died."
            tail -100 "$RESULT_DIR/prefill.log"
            exit 1
        fi

        if [[ "$name" == "Decode" ]] &&
           ! kill -0 "$DECODE_PID" 2>/dev/null
        then
            echo "ERROR: Decode died."
            tail -100 "$RESULT_DIR/decode.log"
            exit 1
        fi

        sleep 2
    done

    echo "ERROR: $name health check timeout."
    exit 1
}

wait_health "$PREFILL_PORT" "Prefill"
wait_health "$DECODE_PORT" "Decode"

# ==================================================
# Router
# ==================================================

echo
echo "Starting Router..."

python -m sglang_router.launch_router \
    --host 127.0.0.1 \
    --port "$ROUTER_PORT" \
    --pd-disaggregation \
    --prefill "http://127.0.0.1:${PREFILL_PORT}" \
    --decode "http://127.0.0.1:${DECODE_PORT}" \
    > "$RESULT_DIR/router.log" 2>&1 &

ROUTER_PID=$!

echo "Router PID = $ROUTER_PID"

wait_health "$ROUTER_PORT" "Router"

# ==================================================
# Let services settle
# ==================================================

echo
echo "All services healthy."
echo "Waiting 5 seconds before benchmark..."

sleep 5

# ==================================================
# Environment record
# ==================================================

{
    echo "DATE=$(date)"
    echo "HOST=$(hostname)"
    echo "JOB=${SLURM_JOB_ID}"
    echo "MODEL=$MODEL"
    echo "CUDA_HOME=$CUDA_HOME"
    echo "NIXL_PLUGIN_DIR=$NIXL_PLUGIN_DIR"
    echo "SGLANG_DISAGGREGATION_NIXL_BACKEND=$SGLANG_DISAGGREGATION_NIXL_BACKEND"
    echo

    python --version
    python -c 'import torch; print("torch:", torch.__version__)'
    python -c 'import sglang; print("sglang:", getattr(sglang, "__version__", "unknown"))'

    echo
    nvidia-smi || true

} > "$RESULT_DIR/environment.txt" 2>&1

python "$RESULT_DIR/source/qwen_pd_smoke_client.py" "$RESULT_DIR"
echo "Preflight passed; starting controlled/natural hardware measurement."
export FORMAL_REP=${FORMAL_REP:-0}
export FORMAL_RUN_CONFIG="$RESULT_DIR/source/formal_v2.json"
mapfile -t ORDERS < <(python -c 'import json,os;d=json.load(open(os.environ["FORMAL_RUN_CONFIG"]));print("\n".join(map(str,d["orders"][int(os.environ["FORMAL_REP"])])))')
[[ ${#ORDERS[@]} -eq 4 ]]
tracks=(controlled natural)
if [[ "$FORMAL_REP" == 1 ]];then tracks=(natural controlled);fi
for track in "${tracks[@]}";do
    for concurrency in "${ORDERS[@]}";do
        python "$RESULT_DIR/source/client.py" --input "/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/rep${FORMAL_REP}-c${concurrency}-${track}.jsonl" \
            --input-manifest "$RESULT_DIR/source/input-manifest.json" --concurrency "$concurrency" --output "$RESULT_DIR/${track}_c${concurrency}"
    done
done
printf 'complete\n' > "$RESULT_DIR/measurement_status.txt"

python "$RESULT_DIR/source/audit_real_measurement.py" --root "$RESULT_DIR" --stage C --rep "${FORMAL_REP:-0}" --output "$RESULT_DIR/measurement-audit.json" --before-cleanup
