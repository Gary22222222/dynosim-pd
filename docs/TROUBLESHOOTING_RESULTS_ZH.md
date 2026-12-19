# 排查实施结果：TTFT、batch16和退出137

## 已实施计划
先写 TROUBLESHOOTING_PLAN.md，再分析旧日志、修复项目脚本和测试；不改原venv、不重装/升级/编译NIXL，不修改旧作业结果。新增GPU任务只提交独立阶段B 3456665（2GPU、30min上限），在既有B阶段1GPUh与总12GPUh内；当前待调度，尚无纯RDMA时序结果。

## 1. TTFT增长定位
400/400请求通过客户端rid→decode日志→bootstrap_room→prefill日志关联，非重叠时间标记完整，无重复或非单调区间。以下各列为均值，可相加回TTFT；不同列p95不能相加。

|并发|提交→KV complete(ms)|complete→ready(ms)|ready→admit(ms)|admit→首token(ms)|TTFT(ms)|
|---:|---:|---:|---:|---:|---:|
|1|220.84|0.212|0.055|44.87|265.98|
|2|466.50|0.204|0.056|23.36|490.12|
|4|718.29|0.256|0.087|15.61|734.24|
|8|766.48|0.309|0.112|37.31|804.21|

并发1→8，TTFT增加538.23ms；KV complete之前窗口增加545.63ms，其余窗口合计略下降。因此本次数据不支持“主要堵在KV-ready后的decode准入”。主要增长位于prefill/bootstrap/发送接收完成之前，但尚不能把该窗口全部归因于GPU计算或RDMA。

嵌套诊断：prefill forward窗口均值216.00→615.09ms，prefill队列0.65→29.33ms，bootstrap1.29→94.76ms。这些不是独立GPU kernel计时，不能与上表的接收等待重复相加。尤其decode.transfer_duration的源码边界为decode_transfer_queue_entry→wait_queue_entry，包含等待prefill，不能当纯网络传输。

## 2. 输入与缓存混杂检查
四档平均输入均为7840.14tokens，长度桶请求数固定为<2K:16、2K–8K:31、>=8K:53。100组同session序号/issue/turn已配对；session隔离前缀导致IDs不同，不能称逐token完全相同输入。prefill加权命中率81.40%左右稳定，分桶内TTFT也普遍上升，不能用“并发档输入更长或命中率大降”解释主要趋势。
实测P radix cache开启，D关闭。这是重要模拟边界；已保存observed_cache_policy.json，并在SDK桥接/资格门禁要求逐角色匹配，禁止两角色统一打开prefix cache。

## 3. batch16缺口已定位为不适配容量的测试点
实际attention池251693tokens、state池94slots、请求上限16、prefill chunk8192。16条独立16K输入单prompt就需262144tokens；加每条2个输出需要262176，超过容量10483tokens。同配置最多容纳15条此长度请求，不能因max_running_requests=16就要求batch16。
5个不适配点为point050/053/056/059（prefill prefix16K+新增tokens）和point079（decode context16K）。不适配是共驻留容量约束，不等于发生OOM。prefill出现batch1/2且观测到prefix未命中的8K分块，与长prefix不能共驻留、chunk预算8192的解释相符；没有逐次驱逐事件，不能断言每次缓存失效的因果链。point079出现15/1，与容量上界一致。
重新按forward类别审计后：所有其余可适配点都曾观察到目标batch。先前把辅助prefill chunk也纳入decode点批次集合，会夸大“decode被拆小”的表述，现已修正。
修复：驱动读取实际server-info、按聚合prompt+输出和page size预检、保存skip原因；profile构建排除上述点的5500事件，候选形状231→155（训练143、形状留出12），样本不足组44。profile仍未资格化，不把排除后的表直接宣称高保真。

## 4. 退出137的机制已查明，但资源释放仍需复验
原TokenizerManager的graceful_exit在排空后发ShutdownReq，最多等待scheduler15s，随后调用kill_process_tree(os.getpid(),include_parent=True)；common.py对应函数调用自身.kill()，即SIGKILL。实际日志明确出现parent_pid=pid、include_parent=True。因此此处137有库主动自杀的直接证据，而非凭137猜OOM。
v1 P/D均先记录remaining requests=0，再等满15s后自杀；A校准服务约1s后自杀。Slurm未标记OUT_OF_MEMORY，也没有本次日志中的CUDA OOM证据，但不能据此排除未记录的所有系统事件。
旧forced_kill=0只表示shell未发KILL，不代表库没有自杀；该旧字段语义误导已修复。项目新managed_shutdown.py记录root与子树PID/创建时间、TERM/KILL、存活情况、真实wait状态及自杀日志证据；不改原库、不把137改成0。结束srun前等已知子树退出并短暂settle，不保证CXI告警一定消失。阶段B将提供新的子树退出记录，若仍有CXI busy需继续追踪NIXL/内核释放。

## 5. 新增传输诊断及下一步
已提交3456665，原环境及单srun pipeline，独立合成输入，采真实NIXL descriptor bytes、post与首次DONE poll、P/D内存和独立host时间。first-DONE包含轮询误差，不冒充GPU/网络硬件完成时刻。为适应B阶段1GPUh预算，输出探针采用2/32tokens，官方主实验128/自然512不变。
作业完成后检查真实event覆盖、attention/GDN字节及poll间隔，再判断KV-complete前增长中传输/host所占份额。当前没有新实测结果，不把已提交当问题全部解决。

## 测试与证据
新增5项诊断测试通过：容量不足/可适配边界、缺容量失败关闭、时间语义解析、137自杀分类保留真实状态、受管进程停止后无live survivor。原11项v2测试亦需作为回归运行。大CSV/JSON位于 /work/nvme/bcjw/jsun20/dynosim_pd/diagnostics/。

完整v2的原生DynoSim高维timing/cache-state事件集成、双轨三次正式验证、sim/real误差仍未完成；本次诊断不等于完成整个研究任务。

可视化：/work/nvme/bcjw/jsun20/dynosim_pd/diagnostics/ttft_and_capacity.png（另有PDF）。环境原文件哈希与恢复基线一致，验证清单verification.json；16项本地诊断/回归检查全部通过。


## 3456665：CXI 初始化失败与最小修复

本次失败日志为两端 fi_domain: Function not implemented，随后 NIXL_ERR_BACKEND；尚未进入 B 校准。成功 3252962 的 SLURM_NETWORK 包含 single_node_vni,disable_rdzv_get，且具有 SLINGSHOT_VNIS/SVC_IDS/DEVICES；失败作业只有 disable_rdzv_get，缺失这些 Slurm 注入的凭据。ldd 指向相同的 libfabric 2.3.1 路径。该差异支持单节点 VNI 未分配这一故障假设，尚待实机探针验证。

B/C/D 脚本已在 sbatch 和 srun 显式指定 --network=single_node_vni,disable_rdzv_get，并在模型加载前检查凭据；不复制历史 VNI，不重装或编译环境。新增 network_probe.sbatch 使用原 venv 创建 LIBFABRIC backend，不加载模型；成功只证明后端初始化，不等同于 PD 传输校准通过。探针成功后才重提 B，仍受原预算限制。


## 通信探针 3472733 验证通过

Slurm COMPLETED 0:0，耗时8秒；日志明确包含 Backend LIBFABRIC was instantiated、PASS: LIBFABRIC backend created with Slurm single-node VNI 和 PASS: probe script completed。实际获得 SLINGSHOT_VNIS/SVC_IDS/DEVICES。这验证了显式 single_node_vni 下原 NIXL/LIBFABRIC 后端可初始化，尚不证明完整 PD 传输或性能校准已通过。3463982 缺少执行完成标记，仅作为凭据分配证据。

恢复 B 前，将 A 已验证的 --skip-server-warmup 同步到 B/C/D，跳过无关默认视觉 warmup；校准自身真实文本预热保留。保持环境、模型、原有补丁和 instrumentation 不变。B 已消耗0.07056GPUh，重试最多27分钟×2GPU=0.9GPUh，阶段累计最大0.97056GPUh，不突破1GPUh阶段上限。

已提交 B 重试作业 **3476531**（2GPU、27分钟）；实际累计3.05222GPUh，含本次最大预留3.95222/12GPUh。开始/结束/失败通知仍发送至 user@example.org。


## 阶段 B 3476531：超时退出，部分数据保留

Slurm 状态 TIMEOUT，Elapsed 00:27:13；不能因顶层 ExitCode 0:0 判定成功。P/D/Router 健康检查通过，PD preflight 返回内容，23/24 个校准配置完成，最后 ctx16384-c8-o32 未完成；没有 calibration/complete.json。已落盘请求4024条，success计数{'True': 4024}。通信初始化故障未在此轮重现；本轮终止原因为 wall-time 上限，非日志所见的 NIXL 初始化错误。原始 transfer/memory 数据保留但尚未完成配对、覆盖和完整性审核，不将部分采集称作已合格 profile。不自动追加 GPU 作业，先按实际时间更新预算并审核部分数据。


## 最小补测范围

3476531 的23组完整；ctx16384-c8-o32 已有10批预热和13批测量，尚缺17批测量（136请求）。补测仅该形状，独立服务重启后先做10批预热，再17批测量，保留独立作业与请求前缀；不能将跨启动的30批称为单次连续运行。预算计入 reserve，2GPU×8分钟最多0.26667GPUh，不改变原阶段B上限。已有传输submit12047、完成轮询12046，截止时存在1条未观测完成；不得将其当作已完成传输。两worker均有allocator、pool occupancy/capacity、storage inventory和RSS记录，但语义和配对仍需审核（例如decode requests可用数与size口径不一致），补齐请求数不等于最终profile合格。

最小补测已提交：3477915，2GPU、8分钟上限，保留 BEGIN/END/FAIL 邮件通知。当前实际3.95944GPUh，含补测最大预留4.22611/12GPUh。


## 最小补测 3477915 完成

Slurm COMPLETED 0:0，4分20秒；calibration/complete.json 存在。216请求均成功且输出IDs/计数均为32：80预热、136测量（17批×8）。与原最后一组104条测量合计240条（30批），两次独立服务启动来源保留。至此24组请求采集覆盖已补齐，最终 qualified_for_validation 仍为false，传输完成/重叠和内存计量审核尚未完成。退出stderr仍有两服务Killed，shutdown.tsv保留真实退出状态；不因Slurm完成而认定CXI资源无泄漏。


## 20GPU小时执行与CPU验收

用户已授权20GPUh；账本上限及阶段分配已更新，历史用量不变。24组请求覆盖通过；12700条传输DONE逐条匹配、0配对错误，1条截尾。decode请求表49行，除padding可分配48槽，包含预分配，已解释并修正观察器口径。12个decode留出点APE 0.27%–7.93%，但原driver没有prefill留出形状；已提交3478048补8点（1GPU、20分钟）。详见 docs/CALIBRATION_ACCEPTANCE_ZH.md，native集成仍未通过，不自动放行正式实验。


## 用户指令：删除扩展，改为原生基线

已删除自定义TimingTable/TransferModel/WorkerMemory、相关测试和候选模型构建、旧SDK桥接/扩展冻结器、扩展审核清单、扩展专用AISimulate源码目录及其派生预测。保留原始硬件数据和serving观测器；完整删除清单见native/removal_manifest.json。原生默认和NPZ的CPU真实验证已通过，当前有效计划v3；旧扩展要求不再生效。


## 原生转换：先核实要求再生成候选

已按安装版官方loader/回归完成A格式转换，4个prefill切片+38个decode点，官方输出100/100×100 NPZ且原生replay消费成功。B容量与65536bytes/token可复用，带宽不拟造。decode网格2628/10000点越过至少一项训练边界，独立prefill留出仍有较大误差，candidate未冻结。见docs/NATIVE_CONVERSION_REQUIREMENTS_ZH.md与docs/NATIVE_CONVERSION_RESULTS_ZH.md。


## 原生Qualification继续验收

总KV/平均上下文轴、P缓存开D关、Applied Compute完成+工具等待已实际验证；prefill越界静默外推。当前安装原生PD拒绝agentic_mooncake/Dynamo agentic；代表冻结输入90个转换中12次无法用非负工具长度映射到累积Applied Compute历史。官方回归decode同/跨作业平均APE4.64/3.34%，prefill跨作业22.06%（最大39.82%），非端到端误差。profile仍draft，未冻结，未提交GPU。见docs/NATIVE_QUALIFICATION_ZH.md。
