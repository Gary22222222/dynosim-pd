# DynoSim PD on NVIDIA GH200

How accurately can DynoSim predict the latency and throughput of a multi-turn coding agent when one GPU handles prefill and another handles decode?

This repository pairs **1,600 measured SGLang requests** with predictions from unmodified DynoSim. It includes the workload protocol, hardware profile conversion, transfer calibration, and request-level analysis used to see where simulation agrees with hardware.

[Stage report · 中文](docs/STAGE_RESULTS_2026_12_19_ZH.md) · [End-to-end results](docs/NATIVE_END_TO_END_BASELINE_ZH.md) · [Experiment plan](FORMAL_EXPERIMENT_PLAN.md)

## What the measurements show

**Predicting KV bytes was easier than predicting transfer time.** All 4,249 matched, nonzero attention records yielded 64 KiB per KV index for this configuration. A fixed 90.85 GB/s bandwidth estimate calibrated on separate measurements passed both error thresholds in only **2 of 24** held-out conditions. The thresholds were mean absolute percentage error (APE) ≤15% and p95 APE ≤20%.

| Evaluation | Observation | Interpretation |
|---|---|---|
| Forward time on eight held-out shapes per stage | Mean APE of 22.06% for prefill and 3.34% for decode | Accuracy differed by stage. Prefill calibration covered batch size 1 with no cached prefix. |
| Natural output at concurrency 8, first run | Mean time to first token was 616 ms measured and 1,582 ms simulated. Throughput was 1.744 and 1.369 requests/s, respectively. | The simulator overestimated first-token latency in this setting. Client and simulator timing boundaries still need alignment. |
| Repeatability | Measured time per output token rose by about 26–34 ms in the second run. Predictions stayed near 61 ms. | Server-side forward timings also changed. The cause remains unresolved. |

The baseline exposes prediction errors that matter for deployment decisions. It does not yet support reliable capacity planning or total GPU memory prediction.

## How the comparison works

1. **Measure hardware.** Run Qwen3.8-27B on two GH200 GPUs with SGLang 1P+1D and NIXL over LIBFABRIC/CXI. Replay full prompts from recorded SWE-bench histories.
2. **Freeze inputs.** Convert GH200 profiles into the five arrays expected by native DynoSim. Calibrate transfer parameters separately from the evaluation requests.
3. **Replay the same work.** Use the Mooncake 1P+1D simulation path. Match each request by session, turn, input length, and observed output length.
4. **Compare matched requests.** Compute absolute percentage error per request before averaging. This can differ substantially from the percentage difference between two means.

| Setting | Protocol |
|---|---|
| Output length | Controlled at 128 tokens, or natural with observed length supplied to the simulator |
| Client concurrency | 1, 2, 4, 8 for each output setting |
| Per configuration | 16 warmup requests, cache flush, synchronization barrier, 100 measured requests |
| Coverage | 2 complete runs × 8 configurations × 100 requests = 1,600 measured pairs |

Both runs reuse four independent issues. Recorded histories preserve the input sequence, while live tool execution and EOS prediction remain outside the evaluation. The two completed runs support descriptive comparisons. They provide limited evidence about other workloads or nodes.

## Explore the repository

| Start here | What to inspect |
|---|---|
| [Profile conversion](docs/NATIVE_CONVERSION_RESULTS_ZH.md) | Mapping hardware measurements to simulator inputs and checking interpolation limits |
| [Transfer calibration](docs/TRANSFER_CALIBRATION_PLAN_ZH.md) | Calibration, held-out lengths, and acceptance criteria |
| [Request pairing](native/run_paired_baseline.py) | How the hardware and simulator traces are aligned |
| [Aggregation](native/aggregate_paired_baseline.py) | Run-level and session-level summaries |
| [High-fidelity prototype](hf_extension/) | Separate exploratory components outside the native baseline |

## Reproduction requirements

The source snapshot includes scripts, configuration files, and summarized evidence. Repeating the hardware experiments requires a GH200 Slurm environment, compatible serving and simulation dependencies, model access, and the workload and profiling artifacts. Raw traces, model weights, upstream source trees, virtual environments, and cluster notification settings are excluded.

Review the [target configuration](configs/target_baseline.json) and [profile specification](docs/PROFILE_DESIGN_ZH.md) before running the scripts. Replace cluster-specific paths and account settings with your own. The dated stage report summarizes the latest completed measurements in this snapshot.
