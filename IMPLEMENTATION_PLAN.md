> 历史记录：扩展路线及相关门禁已被用户取消；当前仅使用原生DynoSim，执行以 FORMAL_EXPERIMENT_PLAN.md v3 和 docs/PROFILE_DESIGN_ZH.md 为准。历史数据与误差记录保留。

# GH200 上 Agentic PD 推理仿真实验实施方案

日期：2026-10-14。项目目录：/u/jsun20/dynosim_pd，与 cs546 同级。
先编写本方案，再实施；原始数据、代码版本、执行命令和失败日志全部保留。不把模拟值或工具测试数据标为硬件实测。

## 1. 目标
以 NVIDIA DynoSim（Dynamo 的 Mocker/replay 路径）为基础，对 agentic workload 的 Prefill/Decode 分离推理进行高保真仿真，并与 GH200 实测的 TTFT、TPOT 和内存消耗对比。先实现单节点 1P+1D，再研究 1P+2D 和跨节点。聚合 serving 仅用于基线与调试，不能替代 PD 结果。

## 2. 模型与支持边界
用户提出 Qwen3.8-26B；目前官方可核验候选是 Qwen/Qwen3.8-27B。两者不默认等同。先下载轻量 config/model card，锁定 revision，权重下载前确认型号与兼容性。
候选含 Gated DeltaNet 和 Gated Attention；检查混合注意力、recurrent state、prefix cache 及 PD 状态传输的真实支持，不能套用纯全注意力 KV 内存公式。如果 DynoSim 或后端不支持，记录具体源码证据与扩展方案；Qwen3-32B 只能作为独立管线验证，不能代替目标模型结论。
不能把博客的 B200/H200 timing 当 GH200 timing，也不假定存在独立 pip dynosim 包。

## 3. 阶段、产物与退出条件
|阶段|任务|退出条件|
|---|---|---|
|P0|环境、Slurm、模型、上游接口核验|环境清单、固定 commit、能力缺口清单|
|P1|隔离依赖；构建官方 replay；运行官方 smoke|完整命令、版本、日志和成功退出码|
|P2|GH200 模型基线、1P+1D 正确性、timing/传输/内存校准|目标模型能正确迁移状态；独立校准 profile|
|P3|trace 转换与 agent 依赖回放|同一 trace/seed/token/依赖可用于实测和仿真|
|P4|配对仿真与硬件实验|每格至少 3 次重复，保存失败/超时/OOM|
|P5|留出集验证、误差归因、Pareto 和最终报告|结论能追溯到原始日志与 manifest|

## 4. GH200 部署
已知登录节点 gh-login02 为 aarch64，GPU 驱动不可用；Slurm 的 ghx4/test 等分区提供 GH200 120GB，节点有 4 GPU。正式参数以作业内探测为准。
登录节点只执行轻量准备，不跑 GPU 推理或大型编译。先提交短探测作业，再申请至少 2 GPU，TP=1，P/D 各一份权重。记录 GPU UUID、实际 HBM、NUMA/NVLink/网络、驱动/CUDA、CPU、时钟与 Slurm job ID。
使用项目隔离环境或 ARM64 Apptainer 容器，固定 Dynamo、后端、NIXL 与镜像 digest；不修改 cs546 的环境。通过真实后端启动参数验证 transfer，禁止用虚构 CLI 替代。

## 5. 工作负载设计
轨道 A：Mooncake FAST25 toolagent 固定到达回放，研究长度、prefix 与突发。先审计字段；只有长度/hash 的 trace 不等于有原始 prompt 或 agent DAG。不能擅自根据 hash 推断因果关系。
轨道 B：显式 session/turn/dependency 的闭环 agent 回放；前一轮完成并经过工具延迟后再发下一轮，保存历史与共享 prefix。工具结果和延迟确定化，不调用不稳定外部工具。
先用 seed=42、16 sessions × 4 turns 作小规模核验。候选 session 并发 1/4/8/16/32，输入 1K/4K/16K，输出预算 128/512，tool delay 0/100/1000ms；先跑低/中/饱和子集，不直接跑完整笛卡尔积。固定长度性能 replay 与自然终止 agent 实验分别报告。
开放到达负载报告 arrival rate；闭环负载报告 session concurrency。校准与验证按 session 分割，不泄漏重复 prefix 或同一会话。

## 6. 配对参数与指标
固定模型/tokenizer revision、chat template、dtype/KV dtype、TP、P/D worker 数、block/chunk size、scheduler budget、最大上下文、cache/routing、传输、seed 和预热。首轮关闭 speculative decoding 和 autoscaling。
TTFT = 客户端发送请求到首个真实输出 token。
TPOT = (末输出 token 时间 - 首输出 token 时间)/(实际输出 token 数 - 1)；输出不足 2 时记 null。SSE chunk 不等于 token，必须使用后端 token 时间或经过验证的工具获得计数；ITL 另报。
报告 request TTFT/TPOT 的 mean、p50/p90/p95/p99，以及 E2E、吞吐、失败率、完成 session 数。固定预热和测量窗口。
内存分 GPU/worker 报告 idle、loaded、steady、peak HBM，weights、reserved pool、active KV、recurrent state、workspace 和主机 RSS/offload。NVML 与 allocator 联采，建议 100ms，声明峰值采样限制。模拟 active KV 只与实测相同组件比较，不能对比整个 reserved pool。记录 PD transfer 字节、延迟、带宽和排队。

## 7. 校准、误差与验收
独立 microbench 获取 GH200 prefill/decode timing 曲面、状态传输 alpha+bytes/beta 和内存组成。覆盖 batch/长度；插值和外推明确标注。
先报告未校准误差，再用校准集拟合，最后在留出 session/负载上检验。signed%=100*(sim-real)/real；APE=abs(signed%)；real=0 时相对误差留空。相同配置比较相同统计量。置信区间按 run/session bootstrap，避免把相关 token 视作独立样本。
预设研究目标：mean TTFT/TPOT APE <=15%，p95 <=20%，可比内存组件 <=10%；这是目标而非结果。偏差归因覆盖 scheduler、传输、cache/recurrent state、timing 外推和 CPU/网络开销。
每条正式结果需 job_id、GPU、模型 revision、上游 commit、配置与 trace hash、时间和指标口径。缺失项标为非正式。

## 8. 文件布局
IMPLEMENTATION_PLAN.md 为方案；docs/STATUS.md 为执行状态；docs/upstream 为固定版本官方资料；configs 为版本和矩阵；scripts 为探测/回放/比较工具；data 为 trace；results 为按 run ID 分组的日志、manifest、请求数据、内存采样、表与图。

## 9. 官方资料
- https://developer.nvidia.com/blog/dynosim-simulating-the-pareto-frontier/
- https://github.com/ai-dynamo/dynamo
- https://github.com/ai-dynamo/dynamo/blob/main/docs/fern/pages/recipes/feature-benchmarks/mocker-trace-replay.md
- https://huggingface.co/Qwen/Qwen3.8-27B
- https://github.com/kvcache-ai/Mooncake/blob/main/FAST25-release/traces/toolagent_trace.jsonl

## 10. 执行顺序
本方案落盘后立即开始 P0：保存上游 commit 和指南、探测模型配置与环境、核验 Slurm 可用资源，再更新状态文件。遇到不支持或资源阻塞时记录证据，不制造实验结果。
