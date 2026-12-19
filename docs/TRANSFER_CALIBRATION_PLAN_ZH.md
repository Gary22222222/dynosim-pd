# B传输：原生标量校准与独立验证计划

目标是校准安装版DynoSim唯一可直接消费的kv_transfer_bandwidth参数，不增加启动延迟、队列或GDN模拟模型。原有B数据的room跨度不等于链路服务时间，本轮用独立微基准隔离分配、注册和descriptor初始化，再测实际LIBFABRIC/CXI提交到观测完成。

## 已冻结的采样与验证划分

| 作业 | 数据/任务 | GPU上限 |
|---|---|---:|
| 3523450 | calibration：tokens128/512/2048/8192，C1、attention-only | 2×15分钟=0.5GPUh |
| 3523453 | independent validation：tokens256/1024/4096/12288，C1/4/8，attention-only与mixed-state字节条件 | 0.5GPUh |
| 3523457 | 真实SGLang PD验证：context1024/4096/12288，C1/4/8、输出2 | 0.5GPUh |

每形状10warmup+30measurement。校准与验证不同Slurm作业、不同长度；参数在校准结束时写入frozen native_scalar_parameter.json，验证只读取并校验hash，不修改参数。cases预先固定随机顺序；计划configs/native_transfer_plan.json带微基准/分析器source SHA256。验证前检查校准作业COMPLETED0:0、数据完整及原始hash。

所有作业在状态隔离3523388之后串行，使用单srun/VNI、原venv/NIXL插件、LIBFABRIC/CXI、FI_CXI_OPTIMIZED_MRS=0；双方均关闭背景progress，以轮询推进。没有安装或重编依赖。

## 字节与时序

attention为32个layer-contiguous流，每token每流2048bytes，共65536bytes/token；来自B实际KV buffers，排除指针表元数据。mixed微基准增加153944064bytes/request的GDN状态字节，采用2段连续替代buffer；它不复现实际48-layer state-pool stride，因此另有真实SGLang验证，不能仅凭mixed微基准称生产布局已合格。

源GPU/目标GPU分别在独立spawn进程；预分配注册一次，每次改变源数据pattern、清零目标，计时后逐段验证GPU内容，防止旧数据造成假成功。当前微基准32流连续区间不代表随机分页碎片，适用范围必须保留。

计时分开记录initialize_xfer、post开始/返回、最后not-DONE、首次DONE调用返回。参数是包含提交/人工progress/轮询的有效带宽，不声称纯wire bandwidth。buffer填充/分配/注册/descriptor创建不进入post到DONE计时。新SGLang观测器也修正为DONE查询返回时刻，旧日志不改写。

## 原生模型与验收

只拟合t_ms=1000*attention_bytes/bandwidth_bytes_per_second的零截距标量，换算native字段十进制GB/s。校准不拟合GDN，不把state字节摊成额外KV bytes/token；真实PD仍用65536 attention bytes/token。

独立验证给出每形状实测/原生预测、signed error、APE、mean/p95。预声明组件目标为每形状meanAPE<=15%、p95APE<=20%，不是端到端目标已达成。不同并发分开报告；trial内多个slot相关，不冒称独立任务或统计显著。GPU数据校验、样本完整与无验证集重拟合是硬门禁。

真实SGLang验证按请求rid→bootstrap_room→attention/recurrent事件配对。room跨度还含chunk生产、排队和计算重叠，因此单独报告模型迁移误差，不能把其倒数改称新测带宽。所有payload字节的串行估计只作为诊断归因，不替换原生attention-only预测。

## 当前状态

CPU4项布局/单位/独立性/截尾测试及原观测器检查通过。三个GPU作业已提交，均等待依赖；尚无新带宽数值或独立验证结论，不将校准候选设为reviewed，不冻结原生profile。

数据将位于NVMe native/transfer/calibration_3523450/data、validation_3523453/data，以及formal_v2/B_transfer_validation_3523457。原始日志、校准参数SHA与逐项预测保留。总预算20GPUh不变，目前含所有在途最大预留约7.834GPUh。

## 3523450失败与最小修正

校准在首个trial等待接收端通知超时；底层已有WRITE_COMPLETE，但未通过接收端GPU内容核验，因此没有可用带宽。3523453/3523457因缺失校准参数保护退出，未采样。

项目脚本改为在transfer(handle, notif_msg=...)显式传递预期标签；空闲manual-progress轮询使用update_notifs保留通知，而非get_new_notifs取出后丢弃。记录每个handle的notification_tag，便于追溯。原venv、NIXL和安装补丁不变。源hash同步更新；历史快照不改。此修正待GPU端到端验证，不能宣称已解决。

## 持续超时的诊断（2026-11-04）

3528612仍为FAILED1:0，接收端通知超时；此前两项修改不能认定解决根因。当前新增逐消息严格审核：读取update_notifs完整map，记录peer/message/remaining；未知peer或非预期tag立即失败，等待时周期性输出诊断，超时包含已见消息。不跳过目标GPU逐段数据校验，也不修改安装版NIXL。

诊断作业3529886通过预算门禁提交（2GPU×5分钟上限），提交后为PENDING/Priority。5项已有CPU回归通过；GPU修复结论待作业结果，暂不重提完整校准或正式实验。

## 2026-11-09：根因定位与修复验证

诊断作业3529886 FAILED1:0（15秒）已经确认收到正确标签：通知map的peer为字符串`'transfer-sender'`，而`add_remote_agent()`返回`b'transfer-sender'`。此前直接比较两者失败；原check_remote_xfer_done也按字典键查找，因此存在相同类型不一致。链路确实交付了通知，不能将此次问题描述为网络不通。

项目微基准增加严格agent_identity转换，只在身份比较时将bytes按UTF-8转换为str；API连接/传输仍保留返回的原始身份。通知标签仍按bytes精确匹配，未知peer、错误tag和重复tag仍拒绝。显式notif_msg和保留通知逻辑继续保留，未修改NIXL安装或插件。

新增3项回归检查覆盖bytes/str正例、错误peer、错误/重复tag，连同已有测试共8项通过。最小GPU作业3564018已经预算门禁提交，2GPU×5分钟上限，当前PENDING/Priority。必须收到通知、通过目标GPU逐段数据验证及进程干净退出，才能称修复通过；尚未重跑完整带宽校准。实际预算5.508056GPUh，含新作业上限预留5.674722/20GPUh。

## 2026-11-09：GPU修复验收通过，恢复校准

3564018为COMPLETED0:0，16秒。complete.json存在，6个trial全部verified：128tokens/C1/attention-only与256tokens/C2/mixed各1次预热+2次测量。正确通知均匹配，目标GPU逐段内容验证通过，双方进程退出码0。smoke仅用于修复验收，不参与B拟合，不代表并发8/长传输性能已验证。

已恢复三个串行作业：3564428校准；3564430独立微基准验证（afterany3564428，校准参数/作业/hash门禁）；3564432真实SGLang PD验证（afterany3564430）。后两项脚本已指向3564428的参数来源。冻结采样划分和误差阈值保持不变，验证不重拟合。当前校准等待Priority、后续等待Dependency，尚无新带宽或误差结果。

预算：实际5.516944GPUh，含全部在途上限预留7.016944/20GPUh；B阶段含预留2.644444/3GPUh。邮件BEGIN/END/FAIL保留。

## 2026-11-10：完整校准与实际SGLang迁移结果

352旧作业不作为本轮结果。3564428为COMPLETED0:0，校准120条测量全部经过GPU内容验证，生成只读候选`native_scalar_parameter.json`：有效attention带宽B=90.846529676108 GB/s（十进制），65536 bytes/token。四个长度每组30条，均值post→DONE时间：128为1.4217ms、512为1.0419ms、2048为1.5177ms、8192为5.8368ms。零截距拟合明显受长传输主导，短传输含固定/轮询成本，不能预先宣称其准确。原始数据与SHA保存在NVMe`native/transfer/calibration_3564428/data/`。

3564430的独立微基准在采样前因系统Python3.6不支持`subprocess.check_output(text=True)`失败；没有验证数据。入口改用`universal_newlines=True`，不改变样本、拟合值或阈值；新作业3574134通过预算门禁已提交，目前PENDING/Priority。需等它完成并核对与校准作业不同的tokens、hash及GPU逐段内容，才能给同边界独立误差。

3564432真实SGLang PD验证COMPLETED0:0，共1170个measurement请求、0条截尾；对冻结B没有重拟合。按请求room计算的首次提交到所有attention+GDN状态DONE的跨度平均177.913ms，原生attention-only公式平均4.186ms，平均APE97.478%，系统性低估。ctx1024/C1、C4、C8的meanAPE为99.44%、99.57%、99.59%；ctx4096为97.82%、98.28%、98.33%；ctx12288为93.59%、94.68%、94.67%。这一比较的真实跨度还包括chunk生产、状态传输、排队及与计算重叠；因此97.478%描述完整handoff边界的迁移差距，不能单独称为链路带宽拟合误差。不能由此宣称原生标量B已经完成正式Qualification。

当前正式实验profile仍draft。下一门禁是3574134的独立同边界误差和真实路径差异归因；如果固定B不能覆盖短消息或并发，报告适用范围，不用验证数据重拟合。所有在途预算由`v2/budget.py status`实时核对。

## 2026-11-10：独立验证完成，原生单一B未通过Qualification

3574134为COMPLETED0:0（47秒）。校准3564428与验证3574134为不同作业；拟合长度[128,512,2048,8192]与验证长度[256,1024,4096,12288]不重叠。验证原始960个trial含720个measurement，每trial均通过目标GPU逐段内容检查；24个case共3120个request-slot配对。参数SHA与校准冻结文件相同，B=90.846529676108GB/s，验证没有重拟合。完整机器结果：`/work/nvme/bcjw/jsun20/dynosim_pd/native/transfer/validation_3574134/data/validation.json`和同目录`paired_predictions.jsonl`。

预声明阈值为逐case meanAPE≤15%、p95APE≤20%。以下为代表性结果（均为meanAPE/p95APE，单位%）：

| tokens | C1 attention | C1 attention+state | C4 attention | C8 attention |
|---:|---:|---:|---:|---:|
| 256 | 85.80/86.25 | 93.35/93.47 | 94.25/96.48 | 96.19/97.78 |
| 1024 | 52.35/65.65 | 74.31/77.95 | 76.25/84.89 | 85.14/91.38 |
| 4096 | 0.20/0.44 | 35.98/36.34 | 47.23/71.01 | 72.39/86.02 |
| 12288 | 0.29/0.50 | 16.19/16.33 | 53.72/77.05 | 69.94/88.59 |

24组中只有4096和12288 tokens、C1、attention-only两组达到预声明阈值。`attention_only_C1_qualified=false`、`attention_only_all_concurrency_qualified=false`、`mixed_state_native_qualified=false`。短消息的固定提交/轮询成本、并发资源竞争和额外GDN字节是从实验设计与结果推断的差距来源；当前没有分别拟合这些项的原生字段。C8每trial多个slot相关，3120个配对不等于3120个独立任务。

真实SGLang验证3564432另有1170个请求、平均APE97.478%，其真实时间为首次提交到所有状态DONE的handoff span，包含chunk/排队/计算重叠，和微基准纯post→DONE边界不同。此结果描述端到端状态handoff迁移差距，不得单独作为链路带宽误差。

**决策：B参数保留为研究基线候选，不标为通过Qualification，不据此冻结高保真正式profile，也不根据验证集反向重拟合。** 若继续原生DynoSim研究，应清楚标注此结构性限制，先评估原生输入是否有可表达启动/并发/GDN差距的现成字段；若没有，按用户要求保持SDK原生，报告无法满足高保真传输目标。正式C阶段的原门禁尚未满足。
