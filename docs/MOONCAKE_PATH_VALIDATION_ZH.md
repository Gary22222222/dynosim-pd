# 原生Mooncake替代路径：完整冻结输入验证

结论：原生完整prompt Mooncake＋session_id＋delay在当前SGLang1P1D下可行。无需扩展、升级或改变SWE-bench prompt。本轮验证的是格式/因果/并发机制，不是性能精度或正式预热实验。

全部27份冻结输入hash核验通过。转换并核对3312条输入（含warmup）；实际CPU执行2880条measurement请求；2592个轮间完成/工具等待检查通过；206280对输入的token最长公共前缀与trace block身份最长公共前缀一致。

## 实现约束

- 每轮独立完整input_length/hash_ids，不累加上轮生成输出；未截断、摘要或按长度筛选。
- trace_block_size=1；用精确prefix trie为(parent_prefix,token_id)分配唯一ID，不直接拿token ID当block ID，也不依赖短哈希碰撞假设。每个文件跨warmup/measurement共用字典。
- 会话按session_id分组，逐轮delay等于既有tool_delay_ms；原生replay_concurrency控制活跃session（含工具等待），engine max_num_seqs仍固定16。
- P prefix cache开启、D关闭；检查D复用量为0。实际缓存命中仍由原生容量/驱逐决定，不把LCP直接当作实际命中数。
- 保留27个独立source文件及请求ID/session/turn来源；重复session不当作独立issue。

## 每配置原生执行结果

| 文件 | 测量请求 | sessions | 指定并发 | session峰值（含等待） | 请求峰值 | 工具等待ms |
|---|---:|---:|---:|---:|---:|---|
| rep0-c1-controlled | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep0-c1-natural | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep0-c2-controlled | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep0-c2-natural | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep0-c4-controlled | 100 | 10 | 4 | 4 | 4 | [0.0] |
| rep0-c4-natural | 100 | 10 | 4 | 4 | 4 | [0.0] |
| rep0-c8-controlled | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep0-c8-natural | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep1-c8-controlled | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep1-c8-natural | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep1-c4-controlled | 100 | 10 | 4 | 4 | 4 | [0.0] |
| rep1-c4-natural | 100 | 10 | 4 | 4 | 4 | [0.0] |
| rep1-c2-controlled | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep1-c2-natural | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep1-c1-controlled | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep1-c1-natural | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep2-c2-controlled | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep2-c2-natural | 100 | 10 | 2 | 2 | 2 | [0.0] |
| rep2-c8-controlled | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep2-c8-natural | 100 | 10 | 8 | 8 | 8 | [0.0] |
| rep2-c1-controlled | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep2-c1-natural | 100 | 10 | 1 | 1 | 1 | [0.0] |
| rep2-c4-controlled | 100 | 10 | 4 | 4 | 4 | [0.0] |
| rep2-c4-natural | 100 | 10 | 4 | 4 | 4 | [0.0] |
| holdout0 | 160 | 16 | 3 | 3 | 3 | [0.0] |
| holdout1 | 160 | 16 | 6 | 6 | 6 | [100.0] |
| holdout2 | 160 | 16 | 12 | 12 | 12 | [1000.0] |

所有请求完成，输入/请求输出长度与源文件一致，每session轮次无丢失/重复，下一轮arrival=前轮terminal+tool delay；同时核对会话峰值和请求峰值，没有只以参数可接受代替并发证据。

## 验证范围与尚未通过项

1. controlled使用冻结128输出，属于精确长度机制验证。natural使用源文件的512上限作为fixture，**不是预测EOS，也不是给定实测输出长度的正式natural配对**；实际输出长度采集后才能构造正式条件模拟。
2. warmup记录已转换并做token/LCP检查，但这27次运行是冷启动measurement replay；正式16次warmup、清缓存及1秒屏障的跨阶段等价性尚未验证。
3. 运行使用已有校准候选NPZ及实测容量，但10GB/s仅是明确标注的CPU机制fixture，未解决B带宽校准；不把此次时间/吞吐当作研究性能结果。
4. prefill降维精度、查询覆盖/外推、P/D角色时序可迁移性、GDN及组件内存限制仍独立保留。

机器证据：/work/nvme/bcjw/jsun20/dynosim_pd/native/qualification/recorded_full_suite/summary.json；每配置native_report.json及warmup/measurement.mooncake.jsonl。源码native/qualify_recorded_history.py。CPU执行约17.71秒；GPU用量0。8项本地契约测试通过。

下一步可以沿SWE-bench recorded-history原生闭环主线推进：先补齐正式预热阶段语义和natural实测长度的对接，并确定传输基线参数。无需改为合成工作负载或因格式问题退回开环。
