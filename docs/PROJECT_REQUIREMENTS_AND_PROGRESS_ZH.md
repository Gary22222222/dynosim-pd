# 项目需要确认的条件、已完成工作与剩余任务

> **2026-11-12 状态更正**：用户现已允许为高保真目标扩展 DynoSim 接口；下文 2026-11-04 的“不扩展”约束及部分 B 作业待完成描述是历史记录，不再是当前执行依据。当前采用 [模型选择与接口实施](../hf_extension/MODEL_SELECTION_ZH.md)；隔离的 CPU 组件原型尚未接入 DynoSim。B 独立验证已完成，但单标量带宽仅 2/24 组达标。预算账本最新实际 5.788611/20 GPUh，C/D 正式实验仍为 0。原始正式验收门槛保持不变。

核对日期：2026-11-04（America/Chicago）。本文件描述整个项目，作业状态、预算和结论以本次查询为准。已编写代码、提交作业、采集数据、通过验收、完成研究目标是不同状态，不能互相替代。

## 1. 项目要回答什么

背景（Situation）：Agentic推理有多轮依赖、变化的上下文和工具等待。Prefill/Decode分离后，计算、排队、缓存与状态传输共同影响延迟和吞吐。逐个在GH200上探索部署成本高，需要评估模拟是否能够替代部分硬件实验。

任务（Task）：针对GH200、Qwen和SWE-bench recorded-history，对比真实SGLang 1P+1D与DynoSim，报告TTFT、TPOT、吞吐及能够比较的内存指标，使用独立数据量化误差，解释适用范围。

行动（Action）：冻结实验对象和输入，验证原生接口与重放语义，采集硬件计算/传输profile，独立验证并冻结参数，再进行双轨、多并发、重复与留出负载的实测—模拟配对。

当前尚未完成整个研究目标。用户已明确不扩展DynoSim，因此本轮是原生能力范围内的验证；原始要求中完整HBM/GDN/workspace预测不能用自制估计填充，也不能被静默移出最终限制说明。

## 2. 必须先确认的条件及目前状态

| 需要确认什么 | 为什么需要 | 当前状态 |
|---|---|---|
| 模型、revision、dtype和硬件一致 | 避免把模型/精度差异归因于模拟误差 | 已固定Qwen/Qwen3.8-27B及revision；报告保留原需求26B命名差异 |
| serving环境和instrumentation可追溯 | 校准和验证必须能复现 | 已复用原venv和补丁，不重装/升级/重编 |
| 原生DynoSim实际接受的输入和输出 | 防止按不存在的能力设计profile | 已实际验证NPZ、加载、调度/缓存/传输字段；完整组件内存输出不支持 |
| 全量完整prompt及前缀身份正确 | 长度相同不等于缓存身份相同 | 27份冻结文件无损转换，token/LCP与block前缀身份检查通过 |
| 下一轮在上一轮完成及工具等待之后提交 | 保持recorded-history多轮因果关系 | 原生完整prompt Mooncake会话路径已通过CPU机制检查 |
| 并发是session级且工具等待期间保留令牌 | 避免真实与模拟施加不同负载 | C1/2/4/8与留出C3/6/12机制检查通过 |
| 每轮输出长度、请求身份和完成数量一致 | TPOT/吞吐比较必须基于相同工作量 | 正式全量实测—模拟逐请求配对尚未完成 |
| 预热、清缓存、屏障与测量不重叠 | 避免初始缓存状态污染比较 | 原生CPU隔离和硬件C1/C4验收通过；正式每次运行仍须检查 |
| 计算profile形状、单位、计时边界正确 | 请求TTFT不能代替forward计算时间 | 官方转换和loader检查通过，prefill覆盖/精度与角色迁移仍有限 |
| 真实路径的传输参数可信 | 默认带宽不是GH200/CXI校准结果 | 未通过；校准与修复后smoke均通知超时 |
| 首token、末token、DONE和客户端/服务端边界一致 | 避免把网络合并到达当GPU逐token时间 | 公式和接口fixture已验证，正式全量边界映射尚未验收 |
| 内存比较对象一致 | KV容量、reserved、active、总HBM不能混用 | 实测观测和容量数据已有；原生完整组件预测缺失 |
| 校准与独立验证隔离，冻结后不调参 | 防止验证误差被数据泄漏美化 | forward已保留独立留出；传输分割已设计但未完成采集 |
| 重复、置信区间和预算可审计 | 单次结果不能称统计显著 | 预算账本可审计；正式三重复及分层统计未完成 |

## 3. 已固定的实验对象与约束

- 模型：Qwen/Qwen3.8-27B，revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`。
- 硬件与拓扑：同节点两张GH200，1 Prefill + 1 Decode，每worker TP=PP=1。
- 实测：BF16、eager、32K服务容量、max-running=16、mem-fraction=.85、FlashInfer、seed=42、stream interval=1，无speculation和CUDA graph。结果只代表此配置。
- 环境：SGLang0.5.18、Python3.12、Torch2.13.0+cu130、NIXL1.4.1、libfabric2.3.1，LIBFABRIC/CXI。保留manual-progress、NVTX和decode日志补丁。
- 完整pipeline在同一srun step运行，并显式申请single_node_vni。不能因为失败默认重配环境。
- 模拟使用独立环境、未修改的ai-dynamo/runtime1.5.1与AISimulate0.12.0。自定义DynoSim模型扩展已删除；项目观测脚本不改变模拟器模型。
- 总预算20GPUh，所有提交经过预算账本。user@example.org，BEGIN/END/FAIL。

## 4. 已完成：工作负载与原生重放机制

研究输入为冻结的SWE-bench recorded-history，仅4个测量issue。前一轮完成后提交下一轮，后轮使用记录历史和工具结果；新生成答案不改写后续prompt。因此不是live agent，也不评估任务解决率。

已采用原生普通Mooncake完整prompt路径：每轮独立input_length/hash_ids，session_id分组，delay表达工具等待。无需反推工具输出长度，也无需修改SDK。

已完成的核验：

- 27份冻结输入共3312条（包含432条warmup）；CPU实际执行2880条measurement请求。
- 2592个轮间完成/工具等待检查通过。
- 206280对输入的token最长公共前缀与trace block身份最长公共前缀一致。
- 使用精确prefix trie为(parent_prefix, token)分配身份，trace_block_size=1；不直接把token ID当缓存block ID。
- 正式C1/2/4/8及留出C3/6/12的活跃session峰值符合指定并发；等待工具期间保留session并发令牌。
- 全部完整prompt保留，不截断、摘要或按profile长度范围筛选。校准点范围不是正式prompt限制。

这些证明重放机制可行，不证明模拟延迟准确。证据：[Mooncake验证](MOONCAKE_PATH_VALIDATION_ZH.md)，机器结果`/work/nvme/bcjw/jsun20/dynosim_pd/native/qualification/recorded_full_suite/summary.json`。

## 5. 已完成：原生接口和A计算时序转换

已确认原生NPZ五数组：prefill_isl、prefill_ttft_ms、decode_active_kv_tokens、decode_context_length、decode_itl。decode同时使用总KV tokens与平均上下文两个轴，不是二选一。

接口fixture验证了官方loader、ms/seconds换算、两角色加载、输出计数及TPOT公式。固定prefill3ms/decode1ms下，聚合TTFT4ms、PD TTFT5.8388608ms，说明原生首token边界包含额外流程；这些数值不是GH200性能。

A作业3408658完成。转换采用未修改官方converter：4个prefill切片点、38个decode点，输出prefill100点和decode100×100网格，单位、维度、有限非负和轴顺序检查通过。网格是官方回归生成值，不是新增硬件采样；10000个decode网格点中2628点至少越过一项边际训练范围。

独立forward误差如下，仅评价官方回归组件，不是端到端TTFT/TPOT误差，也不等于正式replay的NPZ插值误差：

| 检查 | 点数 | 平均APE | 最大APE |
|---|---:|---:|---:|
| decode_same_job | 12 | 4.64% | 8.02% |
| prefill_cross_job | 8 | 22.06% | 39.82% |
| decode_cross_job | 8 | 3.34% | 8.73% |

结论：现有decode样本误差较小；prefill误差明显，训练仅batch1/prefix0，不能声称batch/prefix泛化充分。A来自聚合worker，P/D共用表的可迁移性仍待确认。独立留出不回填训练，不以删去长prompt改善指标。

证据：[转换结果](NATIVE_CONVERSION_RESULTS_ZH.md)；数据`/work/nvme/bcjw/jsun20/dynosim_pd/native/converted_A3408658/`。当前profile仍draft，未冻结。

## 6. 已完成：B采集与状态字节识别；未完成：带宽校准

历史B3476531因时限结束，最小补测3477915完成尾部采集。24组请求采集覆盖已补齐，共3120条测量请求；两次独立服务启动来源保留。覆盖完成不等于传输计量Qualification通过。

可以复用的观测：

- 4249个正值room字节/索引比支持attention为65536bytes/token；不包含GDN。
- attention为32个buffer流，每token每流2048bytes。
- GDN状态字节/request为153944064：conv2949120、temporal150994944；不能摊成统一attention KV bytes/token。
- attention容量P251692（补测251693）、D434915；差异保留来源，不无声统一。
- 已识别state池及request槽容量；这些是分配/容量观测，不是完整原生HBM预测。

当前传输任务是拟合原生支持的标量B：T≈attention_bytes/B。它描述提交、manual progress和轮询边界内的有效带宽，不是理论带宽或纯wire速率。参数应由校准数据冻结，然后用独立长度/并发及真实SGLang路径验证，不能验证后重拟合。

| 新作业 | 实际结果 | 能得出的结论 |
|---|---|---|
| 3523450校准 | FAILED 1:0，2分8秒，接收端通知超时 | 未产生可用B；WRITE_COMPLETE不等于完成端到端数据验收 |
| 3523453独立微基准验证 | FAILED 81:0，4秒，参数缺失保护退出 | 没有验证误差结果 |
| 3523457真实SGLang验证 | FAILED 81:0，4秒，参数缺失保护退出 | 没有真实路径验证结果 |
| 3528612通知修复smoke | FAILED 1:0，2分13秒，仍接收端通知超时 | 显式notif_msg和update_notifs修改尚未解决问题 |

两处修正仍保留在项目脚本中，但不能认定为有效修复。当前根因尚未定位，不应归因于环境，也不应靠延长超时或绕过接收端校验宣布成功。下一步需记录真实通知map、remote agent名称、发送标签和进度过程，核对通知匹配及双方生命周期；先让最小试验通过目标GPU数据验证，再开展校准。

详细设计：[B传输校准计划](TRANSFER_CALIBRATION_PLAN_ZH.md)。原始日志位于项目`results/transfer-cal-3523450.err`、`results/transfer-smoke-3528612.err`；快照在NVMe`native/transfer/`。

## 7. 已完成：预热、清缓存和屏障验收

用户确认采用冷缓存测量：清上一配置状态→16次预热全部DONE→再次清P/D缓存和请求池→至少1秒屏障→测量。保留权重和已预热kernel。

CPU原生隔离已通过。硬件作业3523388为COMPLETED 0:0，31分8秒；C1和C4均通过：

| 检查 | C1 | C4 |
|---|---:|---:|
| warmup请求 | 16 | 16 |
| measurement请求 | 100 | 100 |
| 测量输出严格128 | 全部通过 | 全部通过 |
| warmup后worker reset | 2 | 2 |
| reset时warmup在途请求 | 0 | 0 |
| 屏障 | 1001.068ms | 1001.799ms |
| warmup/measurement重叠 | 无 | 无 |

sentinel重复prompt从cold_before缓存0→hot_repeat复用1600→cold_after缓存0，清缓存前后冷输出身份检查通过。GDN内部每个cell的值没有独立可观测证据，不夸大为逐cell校验。

这是状态协议验收，不是正式性能重复。正式每个配置仍必须重新记录并审核。机器证据`/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/state_isolation_3523388/state_isolation/summary.json`；说明见[状态隔离验收](STATE_ISOLATION_QUALIFICATION_ZH.md)。

## 8. 已完成：自然输出长度试采；未完成：正式长度配对

3523366为COMPLETED 0:0，4分22秒。使用2048上限、正常EOS、禁thinking，对40个唯一issue/turn输入试采：

| 请求数 | 最小 | 平均 | p50 | p95 | 最大 | 超过512 | 触及2048 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 40 | 19 | 41.625 | 37.5 | 55.85 | 127 | 0 | 0 |

这批数据没有发现512截断风险，但仅4个issue，不能证明总体截断率为0，也不能等同原始Agent自然输出分布。原始记录回复文本的Qwen重分词统计和目标模型新生成统计是不同对象。

正式controlled必须核验每请求实际128；natural必须将每轮实际输出N传给模拟器，不用512上限替代N。需要检查real累计output_ids与usage计数一致、请求rid/session/turn/config/trace hash匹配、sim完成数量一致。模拟器不生成语义答案，不要求模拟输出token IDs与真实模型逐字相同。自然轨道是给定已实现输出长度的条件预测，不预测EOS位置。

全量正式逐请求长度配对尚未完成。证据`/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/natural_pilot_3523366/natural_length_pilot/summary.json`。

## 9. 已有性能观测可以说什么

v1作业3408404可作为pilot，不能混入v2正式重复。受控128输出、单次eager配置下，并发1→8：吞吐约4.43倍，平均TTFT266→804ms，p95 TTFT387→2274ms；平均TPOT54.85→60.87ms/token，两卡采样峰值HBM约84.83/86.07GiB。

这些说明该配置增加并发提高总处理量，但首token等待变长；不能据此独立判定瓶颈在prefill、路由或传输，更不能说明模拟器准确、统计显著或性能达到硬件峰值。证据：[v1结果](RESULTS_20261025_ZH.md)。

## 10. 还需要完成什么，按什么顺序

1. 定位并解决通知smoke失败，保留真实异常与GPU数据验证；不重装环境、不跳过通知/数据门禁。
2. 完成B标量校准并冻结；独立微基准和真实SGLang验证报告误差，即使不达标也保留结果与适用范围。
3. 审核A降维、覆盖/外推、P/D角色可迁移性及首token计时边界，明确哪些假设未经验证。
4. 固定自然轨道采集上限及逐请求实际N对接，冻结配置、输入、源码和profile hash。当前native/frozen.json及正式measurement协议尚未完成冻结。
5. 运行C rep0：两轨C1/2/4/8，每档100measurement和16warmup；逐配置验收计数、冷缓存、屏障、错误、日志与内存采样。通过后才运行rep1/2，每次独立重启。
6. 运行留出C3/6/12负载，保持预定工具等待；不能根据留出误差调参，也不能把重复session称新issue泛化。
7. 配对实测与原生模拟，报告TTFT、TPOT、吞吐的real/sim、signed error、APE、mean/p50/p95/描述性p99，按run/session分层bootstrap；展示负载曲线、误差分布及默认/校准原生基线差异。
8. 内存仅比较双方支持且定义一致的量。实测总HBM/RSS单独报告；KV容量不是总HBM，RSS不是独占物理内存；缺失的GDN/workspace预测明确为原生能力限制。
9. 报告模拟运行耗时、真实硬件GPU时间和可比加速比；保留退出码137/CXI告警，不从Slurm0:0推断无泄漏。

初始精度目标mean误差≤15%、p95≤20%、可比内存≤10%尚未证实；当前forward误差不直接替代这些最终指标。若未达到，应给真实误差和原因，不称高保真已验证。

## 11. 预算和当前完成边界

截至本次账本查询，实际累计5.499722GPUh，含在途最大预留同为5.499722GPUh；总上限20GPUh，余额约14.500278GPUh。分阶段实际A1.939167、B1.127222、reserve2.433333、C0、D0。失败作业已计费，未来提交仍需满足阶段上限及总上限。

目前完成的是实验定义、原生接口与重放机制、A官方转换及组件留出、B历史采集/字节识别、冷缓存协议验收和自然长度试采。尚未完成可信B参数、正式三重复与留出、全量配对误差和最终归因报告。原生内存能力限制意味着即使原生基线完成，也不能无条件宣称原始完整高保真目标已经全部满足。

## 后续诊断记录（2026-11-04）

通知逐消息严格诊断已加入项目微基准，3529886已提交、等待资源，尚无GPU结果。未放宽数据完整性验收、未重装依赖。此提交增加最大0.166667GPUh预留，不代表新增已完成测量。

## 2026-11-09：根因定位与修复验证

诊断作业3529886 FAILED1:0（15秒）已经确认收到正确标签：通知map的peer为字符串`'transfer-sender'`，而`add_remote_agent()`返回`b'transfer-sender'`。此前直接比较两者失败；原check_remote_xfer_done也按字典键查找，因此存在相同类型不一致。链路确实交付了通知，不能将此次问题描述为网络不通。

项目微基准增加严格agent_identity转换，只在身份比较时将bytes按UTF-8转换为str；API连接/传输仍保留返回的原始身份。通知标签仍按bytes精确匹配，未知peer、错误tag和重复tag仍拒绝。显式notif_msg和保留通知逻辑继续保留，未修改NIXL安装或插件。

新增3项回归检查覆盖bytes/str正例、错误peer、错误/重复tag，连同已有测试共8项通过。最小GPU作业3564018已经预算门禁提交，2GPU×5分钟上限，当前PENDING/Priority。必须收到通知、通过目标GPU逐段数据验证及进程干净退出，才能称修复通过；尚未重跑完整带宽校准。实际预算5.508056GPUh，含新作业上限预留5.674722/20GPUh。

## 2026-11-09：GPU修复验收通过，恢复校准

3564018为COMPLETED0:0，16秒。complete.json存在，6个trial全部verified：128tokens/C1/attention-only与256tokens/C2/mixed各1次预热+2次测量。正确通知均匹配，目标GPU逐段内容验证通过，双方进程退出码0。smoke仅用于修复验收，不参与B拟合，不代表并发8/长传输性能已验证。

已恢复三个串行作业：3564428校准；3564430独立微基准验证（afterany3564428，校准参数/作业/hash门禁）；3564432真实SGLang PD验证（afterany3564430）。后两项脚本已指向3564428的参数来源。冻结采样划分和误差阈值保持不变，验证不重拟合。当前校准等待Priority、后续等待Dependency，尚无新带宽或误差结果。

预算：实际5.516944GPUh，含全部在途上限预留7.016944/20GPUh；B阶段含预留2.644444/3GPUh。邮件BEGIN/END/FAIL保留。

## 2026-11-10最新传输进展

3564428校准完成，候选原生有效B=90.846529676108GB/s，120条attention测量；未通过独立资格。3564430独立验证因系统Python3.6脚本入口参数不兼容在采样前失败，已最小修复并提交3574134（当前等待资源）。3564432真实SGLang独立验证完成1170请求，attention-only预测相对完整handoff span平均APE97.478%，该跨度含GDN、chunk、排队和重叠，不能误称纯链路误差。详细分组结果与限制见[传输校准记录](TRANSFER_CALIBRATION_PLAN_ZH.md)。正式C阶段仍未开始。

## 2026-11-10：B独立Qualification结论

独立作业3574134完成：960 trials（720测量），24条件、3120请求级配对，全部GPU数据校验通过；拟合/验证长度及作业不重叠，B冻结且未重拟合。单标量B=90.846529676108GB/s仅在4096/12288 tokens、C1、attention-only两个case达到预定mean15%/p95 20%目标；其余22组失败，整体B Qualification未通过。真实SGLang完整handoff 1170请求的meanAPE为97.478%，计时边界包含状态、chunk及排队。详细误差见[传输校准记录](TRANSFER_CALIBRATION_PLAN_ZH.md)。因此native/frozen.json不应按“高保真合格”生成，正式C门禁仍未满足；参数可供明确标注限制的原生基线研究。当前实际预算约5.789/20GPUh。
