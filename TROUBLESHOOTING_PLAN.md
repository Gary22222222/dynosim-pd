> 历史记录：扩展路线及相关门禁已被用户取消；当前仅使用原生DynoSim，执行以 FORMAL_EXPERIMENT_PLAN.md v3 和 docs/PROFILE_DESIGN_ZH.md 为准。历史数据与误差记录保留。

# TTFT / batch16 / 退出异常解决计划

先写计划，再实施。范围为已有v1 3408404与校准A 3408658；不改原SGLang/NIXL环境，不改旧结果，不因诊断自动增加12GPUh预算。

1. 时间语义核验：用客户端rid关联decode日志，再用bootstrap_room关联prefill。必须阅读ReqTimeStats源码，区分排队、引擎窗口及状态接收等待。decode.transfer_duration覆盖transfer队列进入至KV-ready，可能包含等待prefill，不能当纯RDMA。
2. 原始证据分析：对400条请求构造非重叠TTFT分段 start→KV complete→KV ready→batch admit→首token；缺标记/负区间/重复rid单独列出。prefill/bootstrap/queue/forward日志只作嵌套诊断，不强行相加。按输入长度分桶，并对同一session序号/turn和实际input_sha做配对检查，报告缓存命中与重算量。
3. batch16：核验actual batch与mode、真实attention容量、recurrent槽位、chunk budget；计算请求驻留KV所需token下界。若超过已观测容量，标记capacity_infeasible而非校准失败；未知形状不能插值或把batch15当16。修复校准驱动，在flush cache后读取实际server-info容量并检查聚合驻留+输出与state槽位；不通过则保存skip原因和下界。修复覆盖报告，分开prefill辅助pass和目标decode pass。
4. 退出137：核验Slurm状态/OOM、服务器退出末段与kill_process_tree源码、父进程信号/时间。仅原日志证据充分时认定清理导致；否则保留cause unknown。改项目退出包装器捕获受管进程及其子树身份、记录TERM/超时/KILL/wait，不能改原安装；不隐藏stderr或忽略服务137。
5. 补测：先用CPU完成上述审计与有意义测试；确需确认退出行为时，使用独立短诊断作业并计入reserve。batch16若数学上不适配当前容量，不盲目重跑，也不修改模型/显存比例凑成16。新的可适配中间batch只按预算门禁安排，且不得用于拟合已见验证误差。

交付：时间分解及长度桶CSV、逐请求关联与异常清单、校准容量/批次覆盖审计、退出证据、解决状态中文报告。完成标准是明确已证明/仍待验证的原因和脚本修复，不把未观测阶段估成0。后续原生DynoSim集成及正式双轨验证仍属主计划未完成部分。
