# 执行状态（2026-10-16）

项目目录 `/u/jsun20/dynosim_pd/`，与 cs546 同级。

## 已完成
- 先创建 IMPLEMENTATION_PLAN.md，再实施实验准备。
- GH200 探测作业 3393868 完成，退出码 0:0，耗时 4 秒，节点 gh055。GPU 名称 GH200 120GB，本次 NVML 可见 97871 MiB；驱动 595.71.05，aarch64，Apptainer/nvcc 可用。单 GPU 探测不能说明 P/D GPU 间拓扑。
- 保留原固定源码 commit 和模型 revision，见 configs/versions.json；源码已解压至 vendor/，普通文件保留，跳过符号链接。
- 项目私有 Rust 1.96.1 工具链已安装；开发环境 .venv 安装 AISimulate 0.13.0.dev2 和 maturin，但原固定源码的 runtime bindings 尚未构建。
- 为优先跑通官方发行版，新建独立 .venv-release：ai-dynamo==1.5.1、ai-dynamo-runtime==1.5.1、aisimulate==0.12.0；没有混装到开发环境。另补装 Planner 导入所需 scikit-learn，完整版本见 configs/release_versions.json。
- 官方 ARM64 native runtime 导入成功。
- **首次 1P+1D 多轮仿真成功**：4 sessions × 3 turns = 12 requests，客户端并发 2。退出码 0，报告 results/smoke-20261016T221006Z/prediction/prediction.json。该实验使用 Llama-3.1-8B、H200 polynomial timing，仅验证功能流程；不是 Qwen/GH200 的性能预测或实测。
- 初次运行因缺 sklearn 失败，日志也保留在 results/smoke-20261016T220926Z/，没有覆盖。
- 误差比较工具已校验正常计算、零分母、非有限输入与重复配对。

## 当前阻塞
- 新的 GH200 serving 环境准备作业提交失败：QOSMaxSubmitJobPerUserLimit；无新 job ID。查询时已有 3395171（stale-extract-scale）等待调度，未取消或修改。
- scripts/setup_serving.sbatch 已准备且通过 bash 语法检查：1 GPU、最多 1 小时，在 .venv-serving 安装 ai-dynamo[vllm]==1.5.1，再验证 CUDA tensor、runtime 导入与 dynamo.vllm --help。它仅准备环境，不是模型性能实验；尚未执行，依赖解析和 CUDA 兼容性仍待验证。
- 尚未下载大模型权重或启动 serving，尚无真实 TTFT/TPOT/内存结果。

## 模型与精度限制
用户所述 Qwen3.8-26B 的确切仓库未确认；候选为官方 Qwen/Qwen3.8-27B。已保存 config，包含 linear/full attention，PD recurrent-state、cache 和内存覆盖仍需实机及源码核验。
本次官方示例的 H200 timing 和固定带宽不是 GH200 校准数据。不能把功能 smoke 的 ITL 数字直接当正式 TPOT，也不能将其用于目标模型误差比较。
P1 功能 smoke 已通过（官方发行版路径）；P2—P5 未完成。

## 下一步
账号名额释放后，从项目根目录提交：

```bash
sbatch --parsable scripts/setup_serving.sbatch
```

检查作业日志后核验目标模型 PD 支持，再锁定 serving 依赖、下载模型指定 revision，完成 GH200 timing/传输/内存校准、真实 1P+1D 和匹配仿真。正式实验至少 2 GPU，当前准备作业只申请 1 GPU。

重跑功能仿真：

```bash
.venv-release/bin/python scripts/run_smoke.py
```

配对误差计算：

```bash
python3 scripts/compare.py paired.csv comparison.csv
```

完整计划见 IMPLEMENTATION_PLAN.md。每个 run 包含 manifest、配置 hash、退出码与包版本。

## 2026-10-18 更新

已成功提交 serving 环境准备作业 **3406015**（1 GPU，最多 1 小时）。此前的提交数量限制已不再阻止此次提交。尚待作业运行及验证，不代表已完成环境准备或模型实测。

## 2026-10-18 环境准备完成，进入目标模型验证

- 作业 **3406015 COMPLETED，退出码 0:0，耗时 3分35秒**，节点 gh026。已安装 ai-dynamo[vllm]==1.5.1、vllm==0.28.0，CUDA 张量运算、Dynamo native runtime 与 `python -m dynamo.vllm --help` 全部通过。完整包清单见 results/serving-environment-3406015.json；日志 serving-setup-3406015.log。
- 已保存 configs/target_baseline.json 和 docs/NEXT_RUN.md。
- 已检查已安装后端：model_executor/models/registry.py 注册 Qwen3_5ForConditionalGeneration；NIXL 实现在 kv_connector/v1/nixl/，有 Mamba/SSM 状态传输分支。connector.py 说明 hybrid SSM 不用 cross-layer layout；base_worker.py 对部分 PP>1 hybrid 布局有 NotImplementedError。初始 PP=1。源码路径的存在不等于目标模型 PD 正确性已验证。
- 已提交 **3406028**，脚本 scripts/model_smoke.sbatch，1 GPU、最多 1 小时；固定模型 revision，BF16，TP=1，4096 context，eager。将首次获取候选 Qwen3.8-27B 权重并做单次生成，只记录正确性与加载后的内存快照，不把它当 TTFT/TPOT 基准；正式 PD 仍未执行。
- 用户所述 26B 与候选仓库 27B 的差异仍显式保留。

## 复用现有 SGLang/NIXL 环境（用户要求）

后续优先复用 /u/jsun20/venvs/sglang，禁止重新安装、升级、重建 venv、重编 NIXL；保留 manual-progress 补丁、NIXL C++ NVTX 和 decode 日志 instrumentation。vLLM/Dynamo 环境保持独立。pipeline 必须在同一个 srun step 启动。

只读核验结果：Slurm 历史确认 3252962 成功（WorkDir 为用户指定目录），但当前 gh-login03 上 /u/jsun20/swebench-workload/overlap_experiment 不存在，成功快照和原脚本不可读；Slurm 也已不能导出该旧 job 的 batch script。venv 和 LIBFABRIC 插件目录存在，但当前可见的 site-packages/sglang 与 torch 目录均无条目，dist-info 无 METADATA；这只是当前文件视图的观察，未判断原成功环境失效。无法核验 conn.py 补丁或 instrumentation，尚未启动 SGLang pipeline。详见 results/existing_sglang_visibility.json。已请求用户确认项目现路径/主机/挂载，未重装或改动任何现有环境。

vLLM 作业 3406028 FAILED 1:0（1分39秒），日志首个原因是 Triton cuda_utils.c 编译缺 Python.h，发生在 model architecture inspection；不能据此判定目标模型不支持。此次未修复或改动独立 vLLM 环境。

## 2026-10-18 快照恢复完成

按用户授权，从 /u/jsun20/.snapshot/snapshot-daily-_2026-10-16_17_00_00_UTC/ 恢复原 SGLang venv 的缺失文件。使用 rsync --ignore-existing：补回 57,253 个普通文件（4,165,288,524 bytes），退出码 0；无文件删除，不覆盖已有文件，无安装/升级/编译。

同时恢复缺失的 overlap_experiment 启动脚本、配套代码和 results/slurm_3252962（约 325MB）；未恢复其他历史 results 或 profiles。原目录现在可读。conn.py、decode.py、原启动脚本、LIBFABRIC 插件均与快照 SHA-256 一致；manual-progress 补丁与 decode NVTX instrumentation 保留，现有 NIXL 二进制未修改。

完整恢复后原 venv 导入检查通过：SGLang 0.5.18，Torch 2.13.0+cu130 / CUDA build 13.0，NIXL 1.4.1。启动脚本 bash -n 通过。当前验证在登录节点进行，不代表已重新验证 GPU/NIXL pipeline。恢复记录见 results/sglang_snapshot_recovery.json。独立 vLLM/Dynamo 环境未修改。

## 恢复后完整 pipeline 验证已提交

作业 3406156，使用恢复后的原 run_benchmark_slurm.sh（无修改），2 GPU、最多 30 分钟；P/D/router/客户端在同一 srun step。原 Llama-3.1-8B 模型四个权重分片及 tokenizer 文件可读。此轮为原成功配置复验，不是目标 Qwen 验证；尚待执行结果。日志位于 /u/jsun20/swebench-workload/overlap_experiment/。

## 3406156 成功，目标 Qwen PD 已提交

原配置复验 3406156 在 gh011 COMPLETED 0:0，耗时 6分06秒。四档并发每档 100 measured + 16 warmup 全部成功，共 400 measured、64 warmup。核验摘要 results/baseline_3406156_validation.json。关闭阶段有 Failed to destroy CXI Service ID / resource busy 和 semaphore cleanup 告警，完整日志保留；退出码不能代替对清理告警的说明。TPOT 仍为旧客户端 [DONE] proxy，不是精确 last-token 口径。

新提交目标模型 1P+1D 功能作业 **3406362**：2 GPU，最长 1 小时，原 SGLang venv 与 LIBFABRIC/CXI 配置、instrumentation 保留；完整 pipeline 同一 srun step。模型仓库和 revision 固定；首次下载权重。4096 context、BF16、TP/PP=1、禁 CUDA graph、最多 8 running requests。客户端禁 thinking，发 3 轮短上下文；此为正确性 smoke，不是正式性能实验。返回内容后仍需审阅语义/状态保持与日志确认传输。GPU memory 每 100ms 采样，需检查 sampler stderr。作业源码 hash 与参数见 results/qwen_pd_3406362_submission.json。

## 权重准备完成，重提 Qwen PD 3408291

3406362 在 gh106 FAILED 1:0（1分07秒），服务未启动，无 prefill/decode 日志；现存日志未能给出唯一失败原因，不推断是 NIXL 或模型支持问题。随后独立运行原下载入口成功，获得固定 revision 全部文件。期间写入明确出现 Disk quota exceeded；quota 报告 home 使用约121G、硬限103G。

仅将本实验的 Qwen 模型缓存移动到 /work/nvme/bcjw/jsun20/dynosim_pd/hf-cache/hub/models--Qwen--Qwen3.8-27B，并保留原 home 路径的符号链接。没有清理其他实验，也未安装/升级/编译环境。18 个权重分片共55,563,006,776 bytes，核验 safetensors JSON header 与 data extent/文件大小一致；未做全量 tensor checksum。见 results/qwen_model_manifest.json。

最小脚本修复：GPU 作业 --local-only，并验证全部索引分片与 tokenizer 文件，错误独立写 model-validation.log，增加 shell 失败行号/状态码。bash 语法和原 venv local-only 路径验证通过。

已重提 **3408291**（2GPU、1小时），继续原 SGLang/NIXL 环境、同一 srun step、三轮短请求和显存采样。提交参数和源码 hash 见 results/qwen_pd_3408291_submission.json；尚未验证成功，更非正式性能数据。

## 正式实验计划先行，首轮已提交

先写 FORMAL_EXPERIMENT_PLAN.md 和 configs/formal_v1.json，再实施F0与正式脚本。冻结3次重复、4档并发、每档100测量+16预热、固定128输出tokens；原环境不改动。以现有4个measurement issues的recorded-history为性能工作负载，不代表live agent质量评估。

F0：12个输入JSONL（共40MB）冻结，最大输入16290tokens，实际IDs与上下文32768验证通过；5个本地token流/HTTP测试通过；hash、计数、session顺序检查通过。结果 results/formal_f0_validation.json。正式累计token-ID API必须先在GPU作业内preflight通过，不能从本地测试推定真实路由可用。

正式作业 **3408404**（rep0，2GPU，45min），四档C=1/2/4/8，禁thinking、ignore_eos、eager、stream_interval=1，seed42，native /generate，TPOT用首/末新增token-ID到达事件并报告coalescing。内存100ms GPU采样、每PID RSS、后端metrics与时间日志保留。每档协议检查后清P/D缓存再预热。源码/计划/配置复制到作业结果，输入运行时验hash。权重和大日志在NVMe。

退出改为router/P/D逐个TERM、最多30s等待、wait并记录状态，超时才KILL，sampler最后关闭；尚未证明CXI清理告警已解决。rep1/rep2仅在rep0数据/协议验证通过后安排；目前未提交。

本阶段先采真实数据；独立engine/transfer校准与DynoSim匹配回放尚未完成，不能把这次运行称为最终仿真精度验证。

## v2 已开始实施（尚未完成研究目标）

用户批准双轨（固定128/自然EOS上限512）及新增12GPUh预算。FORMAL_EXPERIMENT_PLAN.md已替换为v2，v1归档docs/FORMAL_EXPERIMENT_PLAN_v1.md。v2/config正式参数独立，原SGLang/NIXL环境没有改动；conn/decode/LIBFABRIC哈希复核一致。

已实现：27份不可覆盖输入（24主实验+3负载留出），两轨input_ids逐项一致，最大输入16289tokens；预算台账/Slurm资源预留/校准与重复门禁；真实forward CUDA+wall/去重storage/池容量/占用观测；独立PD transfer及host校准驱动、真实NIXL descriptor/首次DONE轮询观测、非同步内存采样；自然EOS/固定长度原生客户端；B/C/D源码快照与退出脚本；严格配对统计、run/session bootstrap、PNG/PDF图形。11项本地测试通过。运行说明v2/README.md，检查v2/implementation_checks.json。

校准A初次3408520于gh033失败，耗时2分15秒（0.0375GPUh）：默认多模态图像warmup需要缺失的FA3。实际调用链证明尚未到校准驱动，不归因于文本模型或NIXL。参数最小修复为 --skip-server-warmup，仍保留每文本shape10次warmup；不装FA3、不编NIXL。重提3408658（1GPU/115min），当前PENDING。v1 pilot3408404按约定保留，当前RUNNING，其实际用量记reserve。最近预算actual约0.3164GPUh，含live最大资源预留约3.4542/12GPUh；最终以v2/budget.py status动态结果为准。

严格未完成项：真实forward表尚未采集合格；B校准尚未提交；原生DynoSim多维timing、cache/recurrent-state分配/回收/驱逐事件、精确recorded-history因果回放尚未完成集成和资格验证。v2/models.py只是测试通过的组件，不冒充原生仿真器；sdk_bridge为原生低维基线路径。v2/native_integration_audit.json明确列出false项。四类profile及原生集成资格未通过前不会生成frozen.json，也不会提交C/D。

因此v2正式三次重复、holdout、真实sim/real误差、内存误差与加速比报告都未完成，不能声称满足高保真研究要求。下一步先处理3408658实际日志/形状覆盖，再推进独立B校准与原生扩展。

## 解决计划及实施结果

见TROUBLESHOOTING_PLAN.md与docs/TROUBLESHOOTING_RESULTS_ZH.md。400条TTFT全关联：平均增长主要在KV-complete前，准入后非主因；输入/缓存混杂受控。5个batch16点的聚合KV需求超过251693容量，已修复预检/过滤及按真实forward种类的覆盖审计。137有原库排空后自SIGKILL直接证据，新增子树关闭审计，不把137改0。阶段B3456665已提交，2GPU30min计入既有B预算，等待纯传输/host数据；不提交C/D。

## Slurm邮件通知

user@example.org为当前3456665设置BEGIN/END/FAIL，scontrol回读确认；本项目scripts和v2下9份sbatch脚本同步加入通知，bash语法检查通过。仅配置自动作业通知，未发送测试邮件。
