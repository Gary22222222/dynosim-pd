
# Qwen/GH200 PD 正式实验计划 v1

本计划先落盘，再实施正式实验。项目：/u/jsun20/dynosim_pd。原实施方案继续有效，本文冻结首轮研究范围。日期按客户端：2026-10-18。

## 1. 研究问题与完成标准
目标：量化同节点 GH200 的 1P+1D 在多轮 agentic recorded-history 工作负载上的 TTFT、TPOT、吞吐与内存，并与固定版本 DynoSim 对比，解释调度/传输/混合状态建模误差。
模型沿用已验证的官方 Qwen/Qwen3.8-27B，revision 1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0；原需求中的26B名称差异保持显式记录。3408291只证明三轮功能 smoke，不视为正式实验。
完整交付：原始请求/事件、模型/配置/trace hash、每次独立运行的环境/拓扑/日志、内存序列、校准与留出仿真、误差表和中文报告。未具备 GH200/mixed-state timing 时不得用 H200/poly 示例数值冒充目标预测。

## 2. 不可变环境与部署
复用 /u/jsun20/venvs/sglang；SGLang0.5.18、Torch2.13.0+cu130、NIXL1.4.1、libfabric2.3.1，LIBFABRIC/CXI。不安装、升级、重建venv或编译NIXL。保留 manual-progress、NVTX 和 decode 日志 instrumentation。Dynamo仿真继续使用独立 .venv-release，ai-dynamo/runtime1.5.1、AISimulate0.12.0；开发源码pin单独保留，不能混称同一版本。
P/D各1GPU，TP=1、PP=1、BF16、context=32768、mem fraction=.85、max running=16、FlashInfer、stream interval=1、speculation关闭、CUDA graph关闭。选择 eager 是为沿用已验证功能路径，结果不得宣称代表优化后峰值性能。固定radix/cache设置并保存 /get_server_info；正式参数有任何变更须新版本计划与新series。
全部服务、router、客户端和采样器处于同一 srun step；保持 FI_CXI_OPTIMIZED_MRS=0、OVERLAP_NIXL_MANUAL_PROGRESS=1 及用户指定库路径。
权重和大日志写 bcjw NVMe，home仅保留代码/小清单/入口。复用本地权重，GPU作业不下载模型。

## 3. 工作负载与划分
使用恢复项目的 agentic_replay_traces.json，固定hash。沿用4个measurement issues、1个独立warmup issue，按session执行10轮记录历史；每轮完成后才进入下一轮；工具结果使用记录，不调用真实工具，think time=0。
每档10个measurement sessions×10turn=100requests，8个warmup sessions×2turn=16requests。并发session数1/2/4/8，每档独立前缀，warmup与measurement隔离。该corpus只有4个measurement issues，重复session不等于独立任务；置信区间按run/session，不按token独立抽样。
首轮输出固定128tokens：greedy、ignore_eos=True，禁thinking。generated outputs不进入后续历史，保证输入与模拟可冻结匹配；不进行答案质量评估。保存完整input_ids、输出IDs、prefix hash与session依赖。tokenizer及chat template与模型revision一致。长度超限必须在提交前报错，不自动截断。
正式校准不得使用measurement issues。单独保留warmup issue之外的synthetic shape网格作为forward/transfer校准来源；正式warmup不当作校准集。若本轮仅采到request timing而非独立engine timing，标记校准未完成，不能把拟合TTFT当独立预测验证。

## 4. 指标定义
原生 /generate 使用input_ids，返回累计output_ids（关闭incremental streaming）。客户端以收到新增token ID的事件记录首/末token与新增数量，最后usage计数须与IDs一致。不能按文本chunk数计token；重复最终事件不得重复计数。
TTFT = 首个输出token事件 - 提交；TPOT = (末新增token事件-首新增token事件)/(N-1)，N<2时null。同一事件若含多个tokens，保留group size与合并比例；客户端观测存在传输/调度量化，不宣称是GPU逐token完成时间。另报可审计的token-coalescing率。旧[参考DONE] TPOT只作辅助，不能代替主指标。
E2E截止DONE，另报末token到DONE尾部。保留rid便于与后端时间日志匹配。原生路由、IDs语义、固定输出计数须先preflight通过；失败时停止正式measurement，不能静默退回文本chunk计量。
每档报告mean/p50/p90/p95/p99、吞吐、完成sessions、错误/OOM/超时；warmup单独存。预热后至少1s隔离，短基准的p99只作描述。

## 5. 内存与传输
每100ms采GPU UUID、HBM总量/used/utilization；记录idle、loaded、warmup和measurement时间窗。每worker记录 /get_server_info 与 /metrics（可用时），区分weights、reserved pool、active cache与recurrent state。不能拿NVML整卡used比较模拟active KV。NVML为采样峰值，下界，说明100ms采样与监控开销。
保留现有NIXL transfer与decode instrumentation；从日志提取传输量/时序，核验GDN/recurrent state是否计入。不删减instrumentation来追求更好数字。无组件分解时只报实测HBM，模拟内存误差记unavailable而非假精确。

## 6. 执行阶段与资源
F0：写本计划与矩阵，冻结trace、tokenizer、源码快照；本地HTTP测试验证token计量/异常处理；预扫描目标token长度。
F1：首个正式作业内先运行原三轮正确性检查，再测试native /generate协议和token IDs，失败立即停止。验证后进入rep0 measurement。
F2：3次独立Slurm作业，rep0/1/2，每次重新启动服务，4档并发。顺序预先固定：rep0[1,2,4,8]、rep1[8,4,2,1]、rep2[2,8,1,4]；相同冻结trace、prefix策略和固定输出长度。每作业2GPU、45min上限，总上限4.5GPU-hours；不一次提交所有作业，rep0验证通过后再安排rep1/2。扩展拓扑不属于首轮。
F3：独立GH200 forward/transfer校准与原生DynoSim能力审计；使用原生支持的profile路径或有源码证据的扩展，不以默认H200冒充。必要时额外校准作业单独记录资源及结果。
F4：matching replay与未校准/校准后/留出误差分析；sim/real按同一配置、统计量和内存组件配对。signed%=100*(sim-real)/real，real=0记null；保留失败配置。

## 7. 关闭阶段告警处理
未确认3408291 CXI service busy与3s等待存在因果关系。新脚本先停止入口（无在途请求时），给router/P/D分别最多30s TERM等待，wait并记录退出码；仅超时进程KILL并记录forced kill。监控最后停止；srun退出前等待所有直接子进程。保持日志可见。不因为Slurm0:0便声称无资源泄漏。
若告警仅在清理出现、测量完成，保留数据并标记；若发生在测量期间、丢请求或有transfer错误，整档标记invalid并调查。不可通过隐藏stderr将告警算作解决。

## 8. 验收与报告边界
rep0：4档各100measurement和16warmup、顺序/计数/IDs/timestamps有效、无隐式截断、采样完整；失败则不推进rep1。
正式测量与simulation完成是两个里程碑。先出真实数据报告，再填可比仿真列；没有真实支持的混合state模型时报告覆盖缺口，不用自编理论值充作DynoSim。
研究误差目标mean15%、p95 20%、可比内存10%只是待验证目标，不保证达成。引用原始日志、保留配置变更和错误，不挑选最优重复。

## F0 实现补充（提交前冻结）

每档协议检查后、warmup前，对P/D分别调用原生flush_cache；失败停止该档，不静默忽略。并发档间缓存清空，warmup→measurement保留预热后的缓存。tokenizer的BatchEncoding显式读取input_ids，再检查真实长度。
