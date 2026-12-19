# GH200 Agentic PD：高保真模型选择与接口实施

## 结论与边界

采用**保留 DynoSim 离散事件内核和 SGLang 调度器，替换/增强可测的组件模型**的路线。逐 forward 耗时用实际形状的多维测量曲面；PD handoff 用状态字节、启动开销、共享链路排队及事件依赖；内存按 worker 的分配/释放事件更新。真实请求 TTFT/TPOT 仅用于最后的外部验证，不用于拟合组件参数。所有扩展留在本项目，原生安装和 SGLang/NIXL 环境不改。

这是模型选择和接口实施规范，**当前 `component_models.py` 是 CPU 组件原型，尚未接入 DynoSim，不能称为高保真仿真结果**。

## 专家参考实现如何做选择

1. [DynoSim 架构](https://docs.dynamo.nvidia.com/dynamo/knowledge-base/concepts/simulation/dyno-sim-architecture)把负载、调度、KV 和计时模型放在同一离散事件时间线上。其[公开说明](https://developer.nvidia.com/blog/dynosim-simulating-the-pareto-frontier/)也强调测量的引擎时间与事件/资源模型组合。因此扩展应接在逐次 pass、handoff 和 cache 事件处，不能拿请求 TTFT 回归一个总延迟。
2. [Vidur 论文](https://proceedings.mlsys.org/paper_files/paper/2024/file/b74a8de47d2b3c928360e0a011f48351-Paper-Conference.pdf)按算子、通信、调度分层，并对未测形状作预测。其随机森林是参考候选，并非本项目的默认答案：模型须按**跨作业留出**而非同作业随机划分选择。
3. [DistServe](https://arxiv.org/abs/2401.09670)表明 PD 分离时 KV 传输和 P/D 排队会改变首 token 路径。因此 handoff 必须保存 P 完成、D 预留、传输完成、D 首次 forward 的事件依赖。

## 本项目选择及已经观察到的证据

| 组件 | 选用模型 | 校准输入 | 独立检查和当前问题 |
|---|---|---|---|
| Prefill pass | batch、实际新增总 token、既有上下文均值的分片线性插值；仅在训练凸包内预测 | GH200 `forward_wall_ms`，实际执行形状，≥30次/形状 | 跨作业8点 mean APE 11.20%，p95 APE 27.28%；仍不达 p95 目标。原生一维表同一留出 mean APE 22.06%。该留出已参与探索，最终验收必须重新采独立作业。 |
| Decode pass | batch、总 active context 的二维插值 | 同上 | 跨作业8点 mean APE 3.24%，p95 APE 9.62%；仅组件级。 |
| Attention 传输服务 | `startup + bytes / B` | 独立 LIBFABRIC/CXI C1 数据 | 拟合 startup 0.8393 ms、B 110.36 GB/s。另一作业 C4/C8 多数误差 40–80%，表明不能把 C1 服务时间当完整并发 handoff。 |
| GDN/recurrent 传输 | 实际 buffer 字节和单独服务参数 | **待补**实际传输完成事件 | 不拿 attention 的 B 代替；没有参数时拒绝 mixed-state 预测。 |
| 共享链路/重叠 | 离散事件链路资源，队列和 P/D forward 并行推进 | **待补**并发到达、开始、完成、计算重叠日志 | 当前 `FifoLink` 仅是待检验 FIFO 假设；不能据此解释并发误差。 |
| HBM/状态 | 权重、attention pool、recurrent pool、workspace reserved；active 随事件更新 | **待补**独立静态分配和 allocator/状态计数 | `WorkerMemory` 仅实现会计约束；未校准，不输出定量 GH200 HBM 预测。 |

数据和逐点结果见 `results/component_exploration.json`；文件记录 SHA256。注意这里的“p95”是只有8个**形状误差**的描述量，不是请求延迟 p95，也不是置信区间。

## 与当前 DynoSim 的真实接口

固定源码快照的 `lib/mocker/src/engine_adapter.rs` 已实现 `TimingModel`：`predict_prefill_ms(batch_size, mean_isl, mean_prefix)` 和 `predict_decode_ms(batch_size, active_kv_tokens, mean_context_length, total_kv_tokens)`。`config.rs` 的 `dynamo_profile` 只接受原生 NPZ。**直接把 Python 三维曲面文件交给原生 NPZ loader 不会生效。**隔离构建需新增 timing provider 或 callback，保留原生 NPZ 作为基线。

Prefill 接口只传平均长度，`batch * mean_isl` 可能因整数平均而丢失真实 token 总数；更重要的是非均匀 batch 的 token 分布被压缩。先对每个 replay pass 记录原始 `extend_seq_lens` 与接口入参的差异。若误差有影响，应在隔离的 `aisimulate-core`/mocker 分支增加 `total_new_tokens` 和形状摘要，而不是假称三维表已收到原始形状。32K 之外的输入不截断；超出实测曲面则标记未覆盖并补校准，禁止静默外推。

`lib/mocker/src/common/handoff.rs` 当前只向底层 `HandoffTransferTiming` 传 `kv_bytes_per_token` 和单个 `bandwidth_gb_s`。因此项目 Python `FifoLink` 不会自动改变 DynoSim 的真实传输。接入需在隔离构建的底层 handoff 事件处注入 `attention_bytes`、`recurrent_bytes`、`transfer_start/finish`、链路资源占用，并输出每请求 event trace。先用并发微基准验证 FIFO/共享带宽假设，再冻结模型。

内存不能仅从传输时间推断。需以 DynoSim 的 cache allocation/release 事件驱动每 worker active，保留预留容量与静态权重/workspace 的独立测量。GDN state 与 attention KV 不能重复计数。真实 GPU total used、allocator reserved、active state 分别比较。

## 实施和验收顺序

1. **接口契约测试**：隔离构建里让固定 pass 形状进入 callback，比较传入值与原始调度形状；记录截断/四舍五入。通过后才接三维 timing。
2. **组件冻结**：用 A 的校准 split 建表；重新采未看过的形状/作业验证 prefill p95。B 重新分离 attention、GDN、并发队列与重叠；先通过独立微基准。静态内存来自加载/分配检查，不从 C 验证峰值反推。
3. **事件集成测试**：同一小 trace 分别跑原生与扩展；逐事件检查 P forward、D reservation、transfer、D forward、cache release 和时钟单调性。扩展与原生输出都保留。
4. **正式外部验证**：冻结所有参数后，重启服务、预热后清缓存、屏障、执行完整 SWE-bench recorded-history；controlled 实测128，natural 每轮采用真实输出长度并逐请求配对；对 TTFT/TPOT/吞吐和可比内存做分层误差报告及消融。只有端到端目标通过才称高保真。

本轮没有提交 GPU 作业，也没有修改 serving venv、NIXL 或原生 DynoSim 安装。
