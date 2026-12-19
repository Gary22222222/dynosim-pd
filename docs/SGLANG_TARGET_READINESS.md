# SGLang 目标模型准备检查

复用原环境，不安装、升级或编译。独立 vLLM/Dynamo 环境保持不变。

## 已确认的源码证据
- SGLang 0.5.18 的 srt/models/qwen3_5.py 包含 Qwen3_5ForConditionalGeneration、Qwen3_5GatedDeltaNet 和 linear/full attention 路径，匹配候选模型配置的架构名。
- srt/disaggregation/nixl/conn.py 的 maybe_send_extra 具有 StateType.MAMBA 分支，等 TP 时调用 _send_mamba_state；有 GDN state slice 的处理代码。源码存在并不能证明候选模型的状态池布局和 prefix reuse 实测正确。
- 首轮保持 P/D TP=1、PP=1；不得默认将全部 hybrid state 都按普通 attention KV 传输计量。
- conn.py manual-progress 补丁和 decode.py instrumentation 与恢复快照完全一致。hash 见 configs/sglang_capability_evidence.json。

## 原配置复验
作业 3406156：原 run_benchmark_slurm.sh，2 GPU、30 分钟；完整 pipeline 同一 srun step，LIBFABRIC/CXI。Llama 模型四个权重分片及 tokenizer 均可读。当前等待调度，尚无恢复后的 pipeline 成功结论。

## 目标模型实验必须做的改动（在新项目副本中，保留原脚本）
1. 模型按 configs/versions.json 固定仓库与 revision，不能沿用脚本中的 Llama 路径。下载权重后记录文件清单。
2. benchmark_latency.py 中 MODEL 常量也需匹配新服务。Qwen 必须明确 thinking 模式；当前客户端只认 delta.content，不能把仅 reasoning 输出视作没有 token。首轮禁用 thinking 并记录 chat_template_kwargs；正式指标对 reasoning/content 定义一致。
3. 现有 recorded-history trace 达到约 14K token；4096 上下文只能用于启动 smoke，不能直接运行完整 trace。正式上限先依据目标 tokenizer 扫描精确长度，再固定上下文与 scheduler 参数。
4. 原客户端 TPOT = ([DONE] - 首 content)/(completion_tokens - 1)，含末 token 后到 [DONE] 的尾部开销；这是 client proxy，不能冒充精确 last-token TPOT。与模拟比较前需统一观测点，保留原指标用于历史复验。
5. 新实验在原脚本派生版本内增加按 GPU/worker 的内存采样和状态传输计量，不能从旧 environment.txt 的单次 nvidia-smi 推断整个运行峰值。
6. 聚合与 PD 输出和多轮 prefix/state correctness 通过后才做仿真精度研究。校准集和留出集分开，至少三次正式重复。

此文件为准备检查，无目标模型硬件性能结果。
