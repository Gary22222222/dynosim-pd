# GH200 上 DynoSim 对多轮 LLM 推理的预测精度

阶段报告 · 2026-12-19

**研究问题。** 当 prefill 和 decode 分别运行在一块 GH200 上时，能否用硬件 profiling 和离散事件模拟，预估不同负载下的延迟、吞吐和显存需求，从而减少真实 GPU 实验？

**阶段结论。** 项目已建立可复查的原生 DynoSim 基线。两轮共 1,600 个正式请求均与模拟结果逐一配对。证据最充分的资源结论是 attention KV 的传输数据量：4,249 条有效记录均对应每个 KV 索引 64 KiB。用固定带宽把这些字节换算成耗时，独立验证却只有 2/24 组达到精度要求。端到端误差随指标、并发和运行批次明显变化；现阶段还不能依赖该模型替代真实部署选型，也没有经验证的总显存预测或 GPU 成本节省估计。[转换结果](NATIVE_CONVERSION_RESULTS_ZH.md) · [传输验证](TRANSFER_CALIBRATION_PLAN_ZH.md) · [端到端基线](NATIVE_END_TO_END_BASELINE_ZH.md)

## 1. 已实现和已运行的系统

真实系统使用固定 revision 的 Qwen3.8-27B、SGLang 1P+1D 和 NIXL/LIBFABRIC/CXI。负载来自 SWE-bench 多轮记录，按历史重放完整 prompt。模拟侧使用未修改的原生 DynoSim、Mooncake 1P+1D 路径和由 GH200 实测转换的五数组 NPZ。前期 Llama-3.1-8B 实验积累了 SGLang benchmark、Nsight Systems 和 NIXL NVTX 插桩经验。前期模型的结果单独保留；异步 KV 传输本身不能证明 GPU kernel 在时间线上重叠。[前期实验目录](/u/jsun20/swebench-workload/overlap_experiment) · [原生回放资格记录](NATIVE_QUALIFICATION_ZH.md)

| 协议项目 | 做法与解释 |
|---|---|
| 轨道与并发 | Controlled 固定输出 128 tokens；Natural 使用每个请求真实自然生成的长度。两条轨道均测试并发 1、2、4、8。 |
| 测量单位 | 每轮 8 个配置，每配置 16 个预热请求和 100 个正式请求。预热后清缓存，经过屏障再开始计时。 |
| 请求配对 | 按 session、turn、输入长度及实际输出长度配对。自然输出属于给定输出长度的条件预测，EOS 位置尚未建模。 |
| 完整性 | 两轮各 800/800 个正式请求通过审计，核对完整 prompt、逐请求输出 token、缓存状态和服务日志。 |
| 独立性 | 参数在单独的硬件实验中校准。正式请求只评价预测误差。两轮均基于同一小组 workload，仅有 4 个独立 issue。 |

逐请求绝对百分比误差为 100 × abs(预测值 − 实测值) / 实测值。下文的 MAPE 是这些误差的均值。用两个配置均值计算出的百分差可能与 MAPE 不同。[配对实现](../native/run_paired_baseline.py) · [汇总实现](../native/aggregate_paired_baseline.py)

## 2. 计算、传输与显存能预测到什么程度

| 对象 | 观测或独立验证 | 可支持的结论 |
|---|---|---|
| Forward 耗时 | 以 4 个 prefill 切片点、38 个 decode 点生成原生表；跨作业各留出 8 个形状，prefill 平均 APE 为 22.06%，decode 为 3.34%。 | 该批形状上 decode 预测较准。prefill 拟合切片仅覆盖 batch 1、零 prefix。原生 decode 网格 10,000 点中有 2,628 点超出至少一个训练轴边界。 |
| Attention KV 字节数 | 两个作业合计 4,249 条成功匹配且非零的记录均为 65,536 bytes/index，另有 5 条零值或未匹配记录排除。 | 该配置的 attention 状态字节换算有直接观测依据，GDN 状态另计。 |
| 传输耗时 | 120 次校准测量拟合有效带宽 90.85 GB/s。独立作业使用不重叠的 token 长度，720 次正式测量得到 3,120 个请求槽配对。 | 24 组中仅 2 组同时满足平均 APE ≤15%、p95 APE ≤20%：attention-only、并发 1、长度分别为 4,096 和 12,288 tokens。候选参数未通过整体精度验收。 |
| 真实服务交接 | 1,170 个 SGLang 请求中，用 attention-only 预测对比实际完整 handoff，平均 APE 为 97.478%。 | 完整交接还涉及状态、分块、排队及重叠。该数衡量端到端交接跨度差异，不能作为纯链路误差。 |
| 总 GPU 显存 | 实验保留了运行时显存观测；原生输出缺少独立 GDN、总 HBM 和 workspace 预测。 | 目前可验证 attention 状态的数据量。整卡峰值、预留池与活跃状态仍需各自的预测量和观测边界。 |

依据见[五数组转换与留出形状](NATIVE_CONVERSION_RESULTS_ZH.md)、[原生资格结果](NATIVE_QUALIFICATION_ZH.md)和[独立传输微基准](TRANSFER_CALIBRATION_PLAN_ZH.md)。

## 3. 八个配置的端到端结果

下表的 TTFT 与吞吐为首轮的“实测 / 模拟”；最后两列为两个完整轮次的逐请求 MAPE，顺序为 rep0 / rep1。C 表示并发数。[原始汇总表与审计记录](NATIVE_END_TO_END_BASELINE_ZH.md)

| 轨道 / C | 平均 TTFT（ms） | 吞吐（req/s） | TTFT MAPE | TPOT MAPE |
|---|---:|---:|---:|---:|
| Controlled / 1 | 254.8 / 446.5 | 0.131 / 0.122 | 78.4% / 87.9% | 5.0% / 28.0% |
| Controlled / 2 | 488.8 / 485.8 | 0.240 / 0.241 | 26.4% / 29.0% | 1.2% / 33.4% |
| Controlled / 4 | 726.4 / 554.0 | 0.372 / 0.402 | 32.5% / 32.4% | 6.2% / 33.4% |
| Controlled / 8 | 932.9 / 757.7 | 0.579 / 0.599 | 52.9% / 53.3% | 5.0% / 34.0% |
| Natural / 1 | 252.8 / 446.5 | 0.377 / 0.348 | 79.2% / 93.0% | 1.6% / 29.5% |
| Natural / 2 | 337.7 / 516.1 | 0.655 / 0.668 | 62.0% / 52.6% | 8.6% / 36.4% |
| Natural / 4 | 417.1 / 592.7 | 1.113 / 1.125 | 58.6% / 63.9% | 9.5% / 35.7% |
| Natural / 8 | 615.9 / 1,582.0 | 1.744 / 1.369 | 219.7% / 257.1% | 3.8% / 36.1% |

Controlled/C2 展示了逐请求配对的价值。首轮两个 TTFT 均值只差 3 ms，同一批请求的逐请求 MAPE 仍达 26.4%。Natural/C8 则同时影响尾延迟和容量判断：首轮 p95 TTFT 实测 1,196 ms、模拟 5,328 ms，模拟吞吐比实测低约 21.5%。这些差异足以改变对该配置的部署判断。[首轮逐请求结果目录](/work/nvme/bcjw/jsun20/dynosim_pd/native/paired_baseline_rep0_3587914)

## 4. 已定位的误差范围

**首 token 时间。** Natural/C8 每轮均匹配到 100 条真实 prefill 记录。模拟从 arrival 到 prefill_admit 的平均跨度分别为 774.25、726.56 ms，单这一段就已超过两轮真实客户端完整 TTFT（615.88、549.27 ms）。两轮模拟完整 TTFT 分别为 1,582.03、1,486.49 ms。下一项可检验的问题是录制请求的到达、session 依赖释放与模拟准入是否使用可比的事件边界。服务端 queue_duration 只覆盖一段内部队列，不能据此直接计算排队误差。[分段结果与事件定义](NATIVE_END_TO_END_BASELINE_ZH.md)

**后续 token 时间。** 两轮在不同节点运行，真实平均 TPOT 相差约 26–34 ms/token，模拟仍约为 61 ms/token。用每条请求的服务端 decode forward duration 除以输出长度减一，Natural/C8 中位数从 63.17 升到 95.58 ms/token；Controlled/C1 从 57.98 升到 85.51 ms/token。变化在服务端 forward 跨度内已经可见。节点与运行轮次相互混杂，现有观测不足以区分 GPU 时钟、功耗、系统负载和调度的影响。[第二轮结果](NATIVE_END_TO_END_BASELINE_ZH.md) · [第二轮配对数据](/work/nvme/bcjw/jsun20/dynosim_pd/native/paired_baseline_rep1_3610785)

## 5. 完整运行、失败和预算

| 作业 | 结果 | 纳入统计 |
|---|---|---|
| 3587914 / gh099 | rep0 完成，45 分 43 秒 | 800 个正式请求 |
| 3610785 / gh113 | rep1 完成，64 分 24 秒 | 800 个正式请求 |
| 3620518 / gh029 | rep2 首次尝试，运行 537 秒，真实 PD smoke 在 300 秒时 bootstrap 超时 | 0 |
| 3625020 / gh045 | rep2 重试，运行 519 秒，同一 room 两端分别在 Bootstrapping 和 WaitingForInput 超时 | 0 |

两次失败都发生在正式测量前。重试日志显示目标请求两端输出和 forward 时长均为零；丢失或阻塞发生在哪个控制面环节仍待定位。服务健康检查返回 200 不能代替真实 PD 请求验收。两轮完整作业的关停诊断也保留在原始日志里。[失败诊断](NATIVE_END_TO_END_BASELINE_ZH.md) · [重试客户端日志](../results/v2-validate-3625020.err)

截至 2026-12-19 核对，账本实际用量 **10.045833/20 GPUh**，其中 C 为 **4.257222/6 GPUh**、D 为 **0/3 GPUh**。C 余额按两块 GPU、整分钟申请最多 52 分钟，介于两轮成功作业的实际耗时之间。统计脚本支持按 run 再按 session 重采样，目前两轮汇总只作探索性分析。[预算快照](../v2/budget_status.json) · [两轮探索性汇总](/work/nvme/bcjw/jsun20/dynosim_pd/native/two_run_exploratory_summary.json)

## 6. 扩展模型进度与验收缺口

独立 CPU 原型已实现形状插值、传输服务时间、链路排队和显存记账组件。Prefill 多维插值在已查看的 8 个跨作业形状上，平均 APE 从原生回归的 22.06% 降至 11.20%，但形状误差的 p95 仍为 27.28%。这批数据已参与模型选择，只能用于探索。扩展组件尚未接入 DynoSim 的实际事件路径。[组件实现](../hf_extension/component_models.py) · [逐点结果](../hf_extension/results/component_exploration.json)

| 阶段 | 当前可交付结果 |
|---|---|
| 已实现 | 负载回放、profile 转换、请求配对、审计、分层汇总、CPU 组件原型。 |
| 已运行 | GH200 微基准与硬件 profiling；两轮真实 1P+1D 测量和对应原生模拟。 |
| 已验证 | 1,600 条请求完整性、attention KV 字节换算、指定留出条件的组件误差，以及原生模拟的端到端偏差。 |
| 尚待达到的研究目标 | 可迁移的混合状态传输和整卡显存模型；在独立 workload 上以统一边界比较原生与扩展模型，并检验能否达到预定精度。 |

后续优先使用现有日志对齐到达、准入、首 token 三类事件。新增采集需分离 attention 与 GDN 字节、传输开始与完成、运行中频率与功耗，采集前复核分阶段预算。扩展模型冻结后再使用独立留出 workload，逐请求报告原生与扩展误差；正式测试集继续仅用于评价。[模型接口及验收顺序](../hf_extension/MODEL_SELECTION_ZH.md) · [正式实验计划](FORMAL_EXPERIMENT_PLAN_v1.md)
