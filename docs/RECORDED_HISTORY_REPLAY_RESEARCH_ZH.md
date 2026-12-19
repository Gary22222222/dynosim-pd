# 冻结历史重放的常见方案与本机核实（2026-11-03）

## 结论更正

此前“当前原生DynoSim PD只能开环、不能表达冻结recorded-history”的结论过强。只验证Applied Compute累加格式及两种被PD拒绝的agentic格式，漏查普通Mooncake的完整prompt session语义。负工具长度只证明累加表示不适用，不证明完整输入重放不可行。

当前未修改ai-dynamo/runtime1.5.1、AISimulate0.12.0已实际验证：普通mooncake每轮独立完整input_length/hash_ids，以session_id分组、delay指定前轮完成后的等待，在SGLang1P1D下可工作。不需要升级或扩展，不需要把工具长度截断为0。

## 官方与研究中的做法

1. 冻结请求内容与依赖调度分开表达。每轮记录独立的完整输入/输出长度和前缀身份；会话顺序或DAG边约束何时提交。改变输出长度不应倒推改写下一轮冻结prompt。
2. AIPerf的message_array_with_responses模式将每轮完整历史原样发送，不额外累积；deltas_with_responses使用记录答案而非本轮生成答案。
3. XPerf论文3.6节使用记录input IDs；第一模式固定输出长度/ignore EOS且不要求改引擎，第二模式才强制输出IDs。图节点由前驱完成事件释放，工具节点重放延迟。精确输出IDs对内容敏感的MoE等另有意义，不与仅固定长度混淆。
4. AISimulate当前主线文档明确：mooncake每行是完整prompt；mooncake-delta才把上一轮生成输出和新delta累加。仅凭最新文档不能假定本机支持，所以进行了以下版本实测。

## 本机原生实测

两轮输入128→180、输出128→128，第二轮delay25ms。旧累加公式会得到180-128-128=-76，但完整prompt无需这个公式。

原生NPZ decode=1ms和5ms两种接口fixture，分别设置replay_concurrency=None/1/2，共6组，全部通过：

- 两轮input_length严格保留128/180，未被自动扩成256以上。
- 两轮输出计数均128。
- 下一轮arrival始终为前轮terminal+25ms。
- 改变原生时序表后前轮完成和后轮到达同步变化，不是固定录制时间的开环。
- 第二轮复用128个输入prefix tokens，P缓存开、D关。

fixture时序/10GB/s带宽只是API测试，不是硬件校准值。证明两轮机制可行，不代表完整SWE-bench输入、prefix映射、会话并发/预热及实际profile精度全部已验收。

证据：/work/nvme/bcjw/jsun20/dynosim_pd/native/qualification/full_prompt/full_prompt_evidence.json
复现：native/qualify_full_prompt.py。没有GPU消耗、没有修改serving或simulator环境。

## 下一步应用到本项目

继续使用SWE-bench recorded-history。将每轮冻结token IDs映射为保留prefix身份的hash blocks，写入完整prompt Mooncake行；按session_id与turn顺序编码，delay取原有工具等待。固定输出轨道保持128，natural轨道使用实测实际长度作为条件输入。先CPU核对完整代表文件的请求数、每轮长度、prefix、完成依赖及并发限制，再扩大。此前12/90次负delta不再作为全局兼容性失败门禁。原生prefill精度、查询外推与标量带宽问题独立处理，不能因这次兼容性修正宣称高保真已通过。

## 来源

- AIPerf context modes：https://github.com/ai-dynamo/aiperf/blob/main/docs/reference/conversation-context-mode.md
- AISimulate完整/增量Mooncake：https://github.com/ai-dynamo/aisimulate/blob/main/docs/replay/workloads.md#mooncake-and-mooncake-delta-jsonl
- XPerf论文3.6：https://arxiv.org/html/2608.20370v1#S3.SS6
- NVIDIA Agent Trace Replay：https://docs.nvidia.com/dynamo/v1.5.1/agents/agent-simulation

文档为当前线上资料；本机能力结论以6组CPU实测为准，不推断其它版本/复杂DAG全部受支持。
