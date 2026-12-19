# 原生 DynoSim 端到端配对基线（阶段结果）

## 2026-11-15：首轮 rep0 已完成

真实 SGLang 作业 `3587914`：Slurm `COMPLETED 0:0`，2743秒、2 GPU、实际1.523889 GPUh。关停后审计通过：8配置、800测量请求、每配置100测量/16预热；逐请求累计输出 IDs 与计数、完整 prompt、冷缓存测量、屏障、日志和观测文件均通过。自然轨道400请求均未触及512 token上限。服务退出出现 `library_self_sigkill_after_drain`（shell 137），仍不证明 CXI 资源完全释放。

用**未修改的原生 DynoSim**、GH200 A 转换的五数组 NPZ、attention-only 65536 bytes/token 和 B 校准的单标量90.846529676108 GB/s，按每轮实测实际输出长度执行 Mooncake 1P+1D 完整 prompt replay。所有800请求以 session/turn、输入长度、输出长度配对；自然输出为条件预测，不预测 EOS 位置。以下误差是逐请求客户端TTFT/TPOT与模拟事件时间的**描述性基线**，其中客户端前端/路由/网络边界尚未独立映射，不能把全部误差归因于引擎。

| 轨道/C | TTFT实测均值ms | 模拟均值ms | TTFT逐请求mean APE | TTFT实测/模拟p95 ms | TPOT实测/模拟均值ms | TPOT逐请求mean APE | 实测/模拟req/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| controlled/1 | 254.8 | 446.5 | 78.4% | 391/823 | 58.09/60.94 | 5.0% | .131/.122 |
| controlled/2 | 488.8 | 485.8 | 26.4% | 767/933 | 61.77/61.00 | 1.2% | .240/.241 |
| controlled/4 | 726.4 | 554.0 | 32.5% | 1284/977 | 65.21/61.10 | 6.2% | .372/.402 |
| controlled/8 | 932.9 | 757.7 | 52.9% | 2215/1533 | 64.50/61.30 | 5.0% | .579/.599 |
| natural/1 | 252.8 | 446.5 | 79.2% | 386/823 | 60.32/60.94 | 1.6% | .377/.348 |
| natural/2 | 337.7 | 516.1 | 62.0% | 564/992 | 66.80/61.00 | 8.6% | .655/.668 |
| natural/4 | 417.1 | 592.7 | 58.6% | 745/1101 | 67.59/61.09 | 9.5% | 1.113/1.125 |
| natural/8 | 615.9 | 1582.0 | 219.7% | 1196/5328 | 61.93/61.20 | 3.8% | 1.744/1.369 |

TPOT较接近不能掩盖 TTFT 的明显偏差；natural/C8 模拟首 token 严重偏慢。单次 run 且只有4个独立 issue，暂不宣称统计显著或负载泛化。B 单标量独立资格此前只有2/24条件达标；原生模型没有独立 GDN、总HBM/workspace 预测。配置p95均为单次描述量，最终需3次run/session分层区间。

原始证据：`/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/C_rep0_3587914/measurement-audit.json`、`/work/nvme/bcjw/jsun20/dynosim_pd/native/paired_baseline_rep0_3587914/summary.json`、同目录各配置 `paired.jsonl` 和 `native_report.json`。原生基线实现：[run_paired_baseline.py](../native/run_paired_baseline.py)。

## 后续门禁

## 2026-11-17：第二轮 rep1 已完成

`3610785` 为 `COMPLETED 0:0`，3864秒、实际2.146667 GPUh；关停后审计再次通过800/800条测量请求。相同原生NPZ与90.846529676108 GB/s参数、每轮真实自然输出长度完成8配置逐请求配对，结果位于`/work/nvme/bcjw/jsun20/dynosim_pd/native/paired_baseline_rep1_3610785/summary.json`。自然轨道仍无512-token截断。

| 配置 | rep0/rep1 TTFT逐请求mean APE | rep0/rep1 TPOT实测均值ms | rep0/rep1 TPOT逐请求mean APE |
|---|---:|---:|---:|
| controlled/C1 | 78.4%/87.9% | 58.09/84.82 | 5.0%/28.0% |
| controlled/C2 | 26.4%/29.0% | 61.77/91.66 | 1.2%/33.4% |
| controlled/C4 | 32.5%/32.4% | 65.21/91.85 | 6.2%/33.4% |
| controlled/C8 | 52.9%/53.3% | 64.50/92.93 | 5.0%/34.0% |
| natural/C1 | 79.2%/93.0% | 60.32/86.53 | 1.6%/29.5% |
| natural/C2 | 62.0%/52.6% | 66.80/95.98 | 8.6%/36.4% |
| natural/C4 | 58.6%/63.9% | 67.59/95.07 | 9.5%/35.7% |
| natural/C8 | 219.7%/257.1% | 61.93/95.86 | 3.8%/36.1% |

第二轮实测TPOT比第一轮慢约26–34ms/token，而模拟保持约61ms/token。这是**真实重复间性能变化**，不能从一次run的低误差推断decode已验证。已审核的请求计数、长度、配置hash相同；当前尚未确定GPU时钟、系统负载或服务内部调度等哪一项导致变化，不修改模型参数。服务退出仍有137/self-sigkill，保留原始日志。

进一步从既有SGLang `ReqTimeStats` 日志按每请求 `forward_duration/(output_len-1)` 核对：controlled/C1的中位数由57.98升至85.51ms/token，controlled/C8由64.72升至92.86；natural/C1由61.39升至87.64，natural/C8由63.17升至95.58。每组均有100条decode记录。这说明变化已经出现在**服务端decode forward跨度**，不能单靠客户端网络批量到达解释。rep0运行于`gh099`、rep1运行于`gh113`；日志尚无持续的GPU时钟/功耗采样，因此节点差异是待检验假设，不是已证实原因。

自动控制器按第二轮耗时申请91分钟，超过C阶段剩余额度，预算门禁拒绝。随后按剩余额度上限提交rep2作业`3620518`，2 GPU×69分钟，C阶段总预留5.970556/6 GPUh；第二轮实际64.4分钟，因此第三轮只有约4.6分钟余量，存在超时风险。作业结束后须先完整审计再模拟配对。D留出独立报告。每一步保留原生参数，不根据上述误差重拟合。正式原生基线完成后报告分层区间、指标边界与错误归因；该基线不代替扩展高保真模型的验证。

## 2026-11-18：第三轮首次尝试失败，未产生测量

`3620518` 在`gh029`运行537秒后 `FAILED 1:0`，失败发生于`qwen_pd_smoke_client.py`，正式C配置尚未开始。prefill日志：同一bootstrap room `624556240799947575` 在`KVPoll.Bootstrapping`等待decode提供KV索引300秒后超时；decode日志：`KVPoll.WaitingForInput`同样超时。两侧该请求均`output_len=0`、`forward_duration=0`、`transfer_duration=0`；因此是**控制面bootstrap未完成**，没有证据表明本次是forward慢或已提交的数据传输带宽问题。服务健康检查仍可返回200，这不足以证明PD路径可用。

失败占用0.298333 GPUh计入C阶段，预算剩余约2.031111 GPUh。保留完整stderr、P/D/router日志及shutdown状态；不延长300秒超时、不重装环境、不把失败混入正式配对。后续同配置重试必须先通过真实PD smoke；若资源时限使完整800请求不能完成，应按失败/缺口报告，不抽取部分配置冒充第三次完整重复。

同一冻结脚本与输入的rep2重试作业`3625020`已通过预算门禁提交，2 GPU×60分钟，上限计入后C阶段预留5.968889/6 GPUh。此上限比rep1实际64.4分钟短，存在超时风险；不更改测量或模拟参数。

已准备[分层汇总脚本](../native/aggregate_paired_baseline.py)：先重采样run，再在每个run内按session整组重采样，输出mean/p50/p95/描述性p99和区间。现用两轮数据完成CPU接口检查（8配置均可汇总），两轮结果仅标为探索性；第三轮若失败，不把两轮伪装成原计划的三重复置信度。

## 2026-12-19 核对第三轮重试与 natural/C8 首 token 事件

Slurm 显示重试 3625020 在 gh045 运行 519 秒，FAILED 1:0，计入 C 阶段 0.288333 GPUh。客户端在真实 PD smoke 退出。同一 bootstrap room 3876637129338786712 在 prefill 等待 KV 索引、decode 等待输入时均于 300 秒超时。两侧 output_len 和 forward_duration 为零，decode transfer_duration 为零。第三轮两次尝试均发生在正式测量前。相同失败阶段出现在两个节点，索引或完成消息为何未被对端收到仍待定位。见 [客户端错误](../results/v2-validate-3625020.err) 和 [作业日志目录](/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/C_rep2_3625020)。

现有环境的 v2/budget.py status 核对实际总用量 10.045833/20 GPUh，C 为 4.257222/6 GPUh，D 为 0/3 GPUh。C 余额按 2 GPU、整分钟提交最多 52 分钟，rep0 实际 45 分 43 秒，rep1 实际 64 分 24 秒。

natural/C8 每轮 100 条测量请求，以 paired.jsonl 的 TTFT 行按 rid 匹配真实 prefill ReqTimeStats。模拟侧对同配置 native_report.json 的 per_request 计算相邻事件差。下表均为每请求均值，单位 ms。

| 指标 | rep0 | rep1 |
|---|---:|---:|
| 真实客户端 TTFT | 615.88 | 549.27 |
| 真实 prefill queue_duration | 0.71 | 0.57 |
| 真实 prefill forward_duration | 457.52 | 373.46 |
| 模拟 arrival → prefill_admit | 774.25 | 726.56 |
| 模拟 prefill_admit → source_held | 706.45 | 657.97 |
| 模拟 source_held → decode_admit | 40.12 | 40.76 |
| 模拟 decode_admit → first_token | 61.21 | 61.21 |
| 模拟 TTFT | 1582.03 | 1486.49 |

两轮模拟仅 arrival 至 prefill_admit 的平均时间均已超过整段真实客户端 TTFT。优先核查 replay 的到达时间、session 释放和 admission 边界。真实 queue_duration 只涵盖服务端队列的一段，不能直接与模拟 admission 前跨度相减作为排队误差；source_held 至 decode_admit 也不能直接解释为纯链路传输时间。本分析仅使用冻结基线的既有输出。
