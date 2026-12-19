# 原生Profile转换要求（转换前确认）

依据：当前未修改安装 ai-dynamo/runtime1.5.1、AISimulate0.12.0 的 `dynamo.mocker.utils.planner_profiler_perf_data_converter`、`dynamo.planner.monitoring.perf_metrics` 和原生 `PrefillRegressionModel/DecodeRegressionModel`。实际依赖可导入；不使用删除的自定义TimingTable、传输或内存模型。

## 1. 官方原始数据入口

路径可以是以下二者之一（优先NPZ）：

- `selected_prefill_interpolation/raw_data.npz`：1D数组 `prefill_isl`、`prefill_ttft`；或目录根 `prefill_raw_data.json` 同名字段。
- `selected_decode_interpolation/raw_data.npz`：同长度1D数组 `x_kv_usage`、`y_context_length`、`z_itl`，以及 `max_kv_tokens` 一元素数组；或根 `decode_raw_data.json`，其中max_kv_tokens是标量。

prefill_ttft与z_itl输入单位均ms，官方先除1000写入FPM秒，再回归并乘1000输出ms。这里prefill_ttft字段实际映射到单次FPM wall_time，绝不能填客户端请求TTFT。

原生prefill loader将num_prefill_requests固定为1，sum_prefill_tokens取prefill_isl。因此本轮保守仅选独立A校准中 requested batch=1、requested prefix=0、observed batch=1、实际prefix=0的训练forward形状；不把不同batch/prefix平均进表。轴表示每pass新增tokens，chunk也按真实forward记，不按请求总长命名。

## 2. Decode精确映射

设实际forward batch为B，S=sum(seq_lens)，C=S/B，A为源worker实际attention token容量：

- x_kv_usage=S/A（fraction，不是百分数，不是token数）；max_kv_tokens=A。
- y_context_length=C（平均每序列上下文，不是S）。
- z_itl=该真实decode forward的wall时间ms，不是请求TPOT、客户端chunk间隔或吞吐倒数。

官方loader用round(x_kv_usage*A)恢复S，用round(S/C)恢复B；必须逐点round-trip验证。仅来自requested kind=decode且实际kind=decode的训练点，防止误纳prefill测量的伴随decode。剔除不符合实际容量的请求形状，不使用batch3/6留出或补采留出参与拟合。

## 3. 统计与原始证据

每个实际形状至少10warmup、30measurement；同形状采用wall ms中位数，记录原始样本数、均值、中位数和CUDA中位数，保存聚合方式。该步骤只改格式/聚合，不实现模拟器模型。原始文件SHA256、job、requested/observed shape、排除原因都写manifest；额外GDN维度无法由原生一维/二维接口表达，必须列为限制。

独立A为聚合worker校准，转换结果不能称为已经分别在P/D角色校准的表；原生PD使用时必须显式说明共用时序假设。native参数对prefill与首token的组合计时边界仍需目标模型实测配对验证，不用人为减去一个decode步来强行对齐。

## 4. 输出：调用官方转换器，不自写拟合

执行 `convert_profile_results_to_npz(profile_dir, output_npz, resolution=100)`，它使用安装版自带回归。输出五数组：prefill_isl、prefill_ttft_ms、decode_active_kv_tokens、decode_context_length、decode_itl。

prefill输出轴在输入token min/max之间；decode原生默认网格为[0,max observed S]×[1,max observed C]。这是矩形网格，含未测量/不可实现的batch-context组合。必须记录该外推事实和校准范围；不能称100×100全部硬件实测或静默扩大覆盖。不改写原生回归，不裁剪/重拟合来改善留出误差。

数值要求：float64、有限、非负、轴递增、shape正确；NPZ能被安装版MockEngineArgs加载，并能完成CPU replay且输出计数/TPOT公式一致。接口通过≠性能qualification；输出先标candidate，不自动冻结。

## 5. B阶段的可复用范围

attention池容量：按worker用实际pool_capacities；page=1时原生num_gpu_blocks=token槽数。核对attention传输字节与enqueue索引数的对应关系后，才填kv_bytes_per_token。GDN独立字节保留为诊断，不塞入统一kv_bytes_per_token。

没有观测到纯链路服务时间/启动开销，不将submit→首次DONE或整个room跨度倒数当实际带宽。kv_transfer_bandwidth本轮保持未校准，不虚构B资格。内存reserved/active/RSS无对应已验证原生组件输出，保留实测，不转换为伪预测。

## 6. 转换后验收分开记录

- 格式资格：shape/单位/round-trip/raw hash/原生读取与replay。
- 覆盖资格：训练和留出隔离、每形状样本计数、外推范围。
- 性能资格：独立留出与真实负载误差，另行报告；转换成功不自动通过。
- 角色与客户端边界、原生传输简化、GDN缺项必须随profile保留。

不提交GPU作业、不修改serving环境。当前转换结果用于原生校准候选基线，不能把候选改成reviewed或生成frozen.json。
