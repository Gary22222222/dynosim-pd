# 原生 DynoSim Profile 设计（当前有效）

范围：当前未修改的 ai-dynamo/runtime 1.5.1、AISimulate 0.12.0。按用户要求，删除自定义模拟扩展，仅使用已安装SDK输入输出。原始硬件数据与测量instrumentation保留；观测器不参与模拟器的调度、时序或内存计算。

## 已执行的接口验证

`native/verify_io.py` 在CPU实际运行SGLang 1P+1D、P缓存开/D缓存关，使用一条128输入、4输出的mooncake trace。三组是原生默认模型、原生NPZ decode=1ms、原生NPZ decode=5ms；后两组TPOT确为1ms/5ms，逐请求首末token公式一致，输出数量均为4。它们是接口fixture，不是目标Qwen实测或硬件profile。

证据：`/work/nvme/bcjw/jsun20/dynosim_pd/native/io_check/io_evidence.json`。JSON包含版本、SDK签名、完整summary/per_request/coverage及参数；原生最小实验可重复执行，不使用GPU。

## 输入契约

| 输入 | 原生字段/结构 | 当前证据与限制 |
|---|---|---|
| 服务角色 | prefill_engine_args、decode_engine_args；1P+1D | 实际验证；engine_type=sglang |
| 计算profile | 每个role可指定planner_profile_data NPZ | 实际读取生效；不能传自定义TimingTable/回调 |
| token容量 | num_gpu_blocks、block_size | 实际接受；本项目page=1，因此blocks数量等于token槽数；容量不等于总HBM预测 |
| 调度 | max_num_seqs、max_num_batched_tokens、enable_chunked_prefill | 实际接受；SGLang子参数page_size/chunked_prefill_size/max_prefill_tokens |
| 前缀缓存 | enable_prefix_caching，各角色分别设置 | 验证P开D关配置可运行；具体命中行为还需共享前缀trace专项验证 |
| KV传输 | kv_bytes_per_token、kv_transfer_bandwidth、kv_transfer_timing_mode | 仅原生统一token字节与标量带宽；fixture10GB/s对应实测观测间隔0.8388608ms=128×65536/10^10秒，不是校准值 |
| 请求trace | timestamp、input_length、output_length、hash_ids | mooncake最小输入已运行；hash_ids定义分块前缀身份，不等同原始token IDs；trace_block_size必须匹配 |
| replay控制 | replay_concurrency、arrival_speedup_ratio、router_mode、capture_per_request | 使用SDK公开入口；当前执行验证concurrency1、默认round_robin、offline |
| 会话/工具等待 | 需要原生agentic格式 | 尚未执行验证，不能把固定timestamp的mooncake replay称为真实闭环；不自写调度扩展来弥补 |
| 上下文长度 | 硬件32768记录在provenance | SGLang原生路径拒绝max_model_len（仅vLLM支持）；trace预检查只核对容量并显式报错，不能裁剪/筛除输入；不能声称原生已设置32K上限 |

### NPZ五数组及语义

| 数组 | 维度/单位 | 本项目设计 |
|---|---|---|
| prefill_isl | 1D，tokens | 原生一维轴；仅选择明确batch/prefix条件的数据切片；不混合不同shape暗中平均 |
| prefill_ttft_ms | 与prefill_isl同长度，ms | 原生prefill查询的延迟表；名称不授权使用客户端TTFT拟合。独立forward与原生首token路径边界须核对 |
| decode_active_kv_tokens | 1D，tokens | 当前调度逻辑KV总tokens |
| decode_context_length | 1D，tokens/sequence | 平均上下文，总seq长度/batch；不能直接填总上下文 |
| decode_itl | 2D，ms | shape=(len(active_kv_tokens),len(context_length)) |

数组有限、非负、轴严格递增；项目校验器保守要求每轴至少2点。role可指定不同NPZ。表应提供校准覆盖、独立来源、降维假设、转换方法和留出误差。未测量的规则网格点不能用自定义多维模型补值后称作原生硬件表；如需原生converter插值，必须记录其方法与覆盖。原生外插行为未验证，验证集shape越界时不静默采纳。

## 输出契约：由实际报告确认

| 输出 | 字段/含义 |
|---|---|
| 延迟 | summary的mean/median/p95/p99_ttft_ms、tpot_ms、itl_ms、e2e_latency_ms等；逐请求ttft_ms、itl_ms、e2e_latency_ms |
| 吞吐 | request_throughput_rps、input/output/total_throughput_tok_s：模拟时间分母 |
| 仿真执行成本 | wall_time_ms；processed_tokens_per_s/processed_output_tokens_per_s为执行速度，不能当服务吞吐；duration_ms是模拟时长 |
| 模拟资源 | prefill/decode_worker_seconds、gpus_per_worker、gpu_hours：模拟资源估计，不是本次CPU验证消耗GPU |
| 请求时序 | arrival/first_admit/first_token/last_token/terminal_time_ms、role worker idx、source/destination状态时间 |
| 路由与缓存 | routing_history、admission_history、reused_input_tokens、prefix_cache_reused_ratio、readmission_count；字段出现不代表全部行为已验收 |
| 原生报告包装 | summary、per_request、coverage、planner（本次无planner）；capture_per_request必须为true才有请求详情 |

TPOT从逐请求(last-first)/(N-1)重算，再汇总，N<2为null；不把总体token加权ITL等同请求平均TPOT。精确分位数可从per_request重算，保留与原生summary算法的差异。

**本次已验证输出没有weights/GDN/workspace/总HBM/host RSS组件预测。** 实测内存继续报告；原生KV容量单独列为代理量，无法配对的内存指标标明不支持，不产生伪预测。原始要求的完整内存高保真验证因此仍有能力限制，本轮不以扩展填补。

## Profile分层和交付

1. `native_default`：无NPZ，原生默认计算模型，必须明确未针对Qwen/GH200校准；原生默认传输参数也不是实测结果。
2. `native_npz`：只用原生NPZ/标量配置；按角色保留硬件校准来源与降维假设。无GDN独立模型、无自定义传输排队、无额外内存预测。
3. workload、真实指标和provenance是独立文件，不塞进NPZ或冒充原生参数。

设计草稿：`configs/native_profile.design.json`。草稿中attention容量来自3476531，传输带宽未确定，计算为原生默认；`status=draft`不能冻结或提交正式作业。接口fixture的1/5ms、10GB/s禁止用作硬件profile。

冻结器`native/native_profile.py`仅做原生字段/NPZ、版本、来源与接口证据验证，不实现模型；GPU预算门禁改读native/frozen.json，删除了原先必须完成扩展/内存模型的条件。正式基线仍需审核配置、trace语义和比较边界，并通过协议/计数校验。


## 后续Qualification已验证行为

详见docs/NATIVE_QUALIFICATION_ZH.md。PD支持原生Applied Compute合成会话（完成后工具等待），但不支持已测试的agentic_mooncake/Dynamo agentic PD路径；Applied Compute累积长度不等于任意冻结历史。P缓存命中已实际验证。prefill NPZ越界会静默线性外推。不能将之前“有公开入口”当作本项目工作负载已支持。


## 冻结历史原生路径更正（2026-11-03）

当前普通mooncake支持完整prompt session：每轮独立input_length/hash_ids，session_id分组，delay等待前轮完成。两轮6组实际PD测试通过，无需扩展或改成开环。继续SWE-bench recorded-history主线；先核验全文件映射和会话并发。此前基于负delta的全局不兼容推断失效，原生APC累加格式仍不适用于这些负delta。详见docs/RECORDED_HISTORY_REPLAY_RESEARCH_ZH.md。


## SWE-bench完整prompt保留规则（用户明确要求，2026-11-03）

正式实验保留所选冻结SWE-bench recorded-history每轮完整input_ids，不截断、不摘要、不按prompt长度筛选，也不为适配profile而改变输入。128/512是输出轨道的token规则，不是prompt长度限制。校准表的128/512/2048/8192是单次forward新增token采样点，不限制请求总prompt长度；8192-token chunked prefill由原生scheduler分块处理完整请求，不删除token。

超出校准覆盖的请求仍保留，明确记录原生外推和误差，必要时补校准；不能通过剔除长prompt提高误差指标。现有32K是服务配置容量，不是工作负载筛选标准。如果完整输入加输出预算超过服务容量，必须显式失败并先评估调整配置/资源，不自动截断或跳过，也不混入不同配置的结果。



## 用户确认：预热后冷缓存测量（2026-11-03）

采用清上一配置状态→16次预热全部DONE→再次flush P/D KV/GDN及请求池→至少1秒屏障→测量。权重与已预热kernel保留，不在此处重启serving。模拟每个测量配置使用新原生runtime/worker空缓存；准备过程在测量时间原点之前，不计入测量吞吐。该规则取代此前保留warmup KV的顺序。预热失败/任一flush失败必须停止，不能开始测量。
