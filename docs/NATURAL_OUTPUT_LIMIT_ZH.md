# 自然输出上限检查（2026-11-03）

用户目标是评估真实自然输出分布，不能把512上限直接当作实际生成长度，也不能在不知道截断比例时宣称分布无偏。

## 原记录文本的长度代理

从4个measurement issues各前10轮的后续完整prompt恢复40条原助手回复，用已固定Qwen tokenizer重分词（不添加特殊token）。最短7、均值36.425、p50 36.0、p95 52.0、最大73tokens；超过512为0/40。100次重复session加权后仍为0%，但重复不增加独立样本数。

该统计不是原Agent API的completion-token usage：原始source完整文件目前不可用，当前冻结历史只含messages；也不是目标Qwen重新生成的自然EOS分布。若研究目标严格是原Agent记录长度分布，应按记录回复在明确tokenizer下的长度重放，并说明重分词代理；Qwen新生成EOS分布另行报告，两者不能混称。

## 目标Qwen的自然EOS试采

已提交3523366：复用原环境与全pipeline同srun/VNI，40个不同issue/turn完整冻结输入，concurrency4，正常EOS/禁thinking，最大2048 tokens，8条短预热。其目的是估计Qwen输出超过512的比例，以及2048处是否仍有截尾。2GPU、30分钟上限，最多1GPUh计入已授权20GPUh总预算预留；不算正式重复，也不用于拟合计算时序。

结果将保留每条output_ids、实际计数和finish_reason，区分stop/length。若2048仍触顶，则自然尾部仍是右删失，不称真实尾部已完整测出。原始prompt保持不变，不按长度筛选。

正式C目前未提交；原512上限条件暂不冻结，等待试采数据决定。实测启动脚本中的过期扩展引用已修复，新增实测协议与计数审计代码尚待冻结；三次重复自动控制器未启动。不得将提交试采称为完成正式实测。

证据：results/recorded_output_length_audit.json；试采日志results/natural-pilot-3523366.out/.err，NVMe formal_v2/natural_pilot_3523366。
