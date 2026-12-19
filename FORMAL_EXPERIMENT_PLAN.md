# 原生 DynoSim 基线实验计划 v3

用户最新指示：删除全部自定义DynoSim扩展，先确认原生支持的输入输出，再按原生能力设计profile。本文件取代之前将多维时序、GDN内存扩展设为正式基线前提的条款。完整高保真原始目标仍须据能力限制如实评价，不能把原生基线称为已完成全部要求。

## SWE-bench完整prompt保留规则（用户明确要求，2026-11-03）

正式实验保留所选冻结SWE-bench recorded-history每轮完整input_ids，不截断、不摘要、不按prompt长度筛选，也不为适配profile而改变输入。128/512是输出轨道的token规则，不是prompt长度限制。校准表的128/512/2048/8192是单次forward新增token采样点，不限制请求总prompt长度；8192-token chunked prefill由原生scheduler分块处理完整请求，不删除token。

超出校准覆盖的请求仍保留，明确记录原生外推和误差，必要时补校准；不能通过剔除长prompt提高误差指标。现有32K是服务配置容量，不是工作负载筛选标准。如果完整输入加输出预算超过服务容量，必须显式失败并先评估调整配置/资源，不自动截断或跳过，也不混入不同配置的结果。

## 固定范围

Qwen/Qwen3.8-27B，revision 1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0；保留原26B名称差异。实测复用原SGLang0.5.18/Torch2.13/NIXL1.4.1/LIBFABRIC2.3.1环境及补丁、NVTX/decode观测，不安装、升级或重编serving。GH200同节点1P+1D，完整pipeline同srun，显式single_node_vni；固定BF16/eager/32K实测上下文、max-running16、mem .85、FlashInfer、seed42。

模拟只运行当前未修改ai-dynamo/runtime1.5.1与AISimulate0.12.0；不新增TimingModel、混合状态内存、传输队列模型。原始A/B观测和硬件日志保留为校准/诊断依据。

## Profile与输入输出

以docs/PROFILE_DESIGN_ZH.md及native/verify_io.py实际证据为准。native_default为未硬件校准基线；native_npz只包含原生五数组，一维prefill与二维decode，role可分别配置。KV容量、缓存策略、调度和统一传输字节/带宽仅使用原生字段。不支持GDN独立建模或组件内存输出时明确标注限制，不用Python估计填充。

注意SGLang路径拒绝max_model_len，trace必须外部校验上下文；mooncake长度/hash replay已验证，原生agentic会话依赖仍需独立验证，不能将固定时间trace称为闭环。

## 工作负载与比较

保留已有冻结SWE-bench recorded-history和控制128/natural上限512双轨、C1/2/4/8、每档100测量/16预热、3次重启重复的研究设计；仅4个测量issues，不称新issue泛化。natural按实际输出长度做条件预测。前轮完成和工具等待语义必须使用被验证的原生trace格式；若原生无法复现，只能报告范围明确的open-loop基线，不能暗中改变正式任务定义。

TTFT/逐请求TPOT/E2E、request/s、output-token/s及mean/p50/p95/描述性p99；原生模拟时间吞吐与CPU执行速度分开。先报告引擎/传输/排队边界，再比较客户端边界。内存实测独立报告，原生KV容量不等同总HBM，未支持的配对指标标明不可获得。报告误差和能力限制，不宣称高保真目标已满足。

## 预算与顺序

总预算20GPUh，账本v2/budget.json保留全部历史：A4/B3/C6/D3/reserve4。所有提交通过budget.py，pending/running按上限预留。不得为追求精度默认扩大范围。

1. 删除扩展及专用构建源码、测试和派生预测（已执行，native/removal_manifest.json）。
2. CPU实际验证原生输入输出，保存版本、参数、源码hash和结果（已执行3组接口fixture）。
3. 审核native profile与真实trace、确认标量传输来源和计算表适用范围。当前configs/native_profile.design.json为draft，不冻结。
4. CPU运行native_default，再运行原生NPZ能支持的校准基线，报告默认/校准差异；不新增模型能力。
5. 配置与原生结果通过审核后冻结native/frozen.json，先提交C rep0。rep0计数/缓存/日志等通过后才rep1/2。D使用冻结配置，不根据D误差调参。
6. 配对与误差报告说明原生简化、栈差异和未支持内存项。预算耗尽或能力不足时明确阶段性未完成目标。

通知：user@example.org，BEGIN/END/FAIL。关闭保留真实137等退出状态，不能从Slurm0:0推断CXI资源释放正常。


## 冻结历史原生路径更正（2026-11-03）

当前普通mooncake支持完整prompt session：每轮独立input_length/hash_ids，session_id分组，delay等待前轮完成。两轮6组实际PD测试通过，无需扩展或改成开环。继续SWE-bench recorded-history主线；先核验全文件映射和会话并发。此前基于负delta的全局不兼容推断失效，原生APC累加格式仍不适用于这些负delta。详见docs/RECORDED_HISTORY_REPLAY_RESEARCH_ZH.md。


## 用户确认：预热后冷缓存测量（2026-11-03）

采用清上一配置状态→16次预热全部DONE→再次flush P/D KV/GDN及请求池→至少1秒屏障→测量。权重与已预热kernel保留，不在此处重启serving。模拟每个测量配置使用新原生runtime/worker空缓存；准备过程在测量时间原点之前，不计入测量吞吐。该规则取代此前保留warmup KV的顺序。预热失败/任一flush失败必须停止，不能开始测量。
