# 原生Profile Qualification 结果（2026-11-04更新）

仅使用当前未修改ai-dynamo/runtime1.5.1与AISimulate0.12.0。已删除扩展。当前原生完整prompt Mooncake路径通过全部冻结输入的多session验证；profile仍draft，尚未冻结为高精度/正式协议合格配置。

| 检查项 | 当前结论 |
|---|---|
| 五数组、单位、官方loader、原生加载 | 通过 |
| decode二维轴 | 总KV tokens＋平均上下文同时使用；23/36ms与33/33ms是非对称测试表，不是二选一模型 |
| 首token边界 | 固定prefill3ms/decode1ms：聚合TTFT4ms、PD5.8388608ms；非硬件性能 |
| P缓存开D关 | 小样例P复用128 vs关闭时0；完整27配置D复用为0 |
| 原生完整prompt Mooncake | 全部27份冻结输入无损转换，多session/turn/并发验证通过 |
| 每轮输出长度配对 | controlled核验实际128 tokens；natural使用每轮实测实际输出长度，不用512上限替代；两端累计IDs与完成计数的逐请求配对尚未完成 |
| 正式预热/清缓存/屏障 | 已采用预热后再次清缓存的冷测量协议；CPU负例门禁与原生C1/C4隔离通过；硬件3523388的C1/C4也通过（16预热、100测量、双worker reset、≥1秒屏障、无阶段重叠） |
| B传输 | 3564428拟合候选B=90.8465GB/s；3574134独立720测量/3120配对仅2/24条件达标，Qualification未通过；3564432真实handoff均值APE97.478% |
| 总HBM/GDN/workspace预测 | 已验证原生输出未提供，作为能力限制，不伪造 |

## 独立forward留出误差（官方回归组件，非端到端TTFT）

| 数据 | 点数 | 平均APE | 最大APE |
|---|---:|---:|---:|
| decode_same_job | 12 | 4.64% | 8.02% |
| prefill_cross_job | 8 | 22.06% | 39.82% |
| decode_cross_job | 8 | 3.34% | 8.73% |

prefill训练仅batch1/prefix0，降维与跨角色/作业可迁移性仍有限，不回填留出调参。

## 当前结论

SWE-bench recorded-history原生PD多session替代路径可行，格式/输入身份/完成依赖/并发Qualification通过。正式冷缓存协议已在C1/C4硬件验收；natural全量实测长度对接、传输参数及精度范围仍需独立处理，不能从本次CPU机制测试宣称高保真验证完成。profile未冻结；GPU试采与协议验收已有完成结果，但正式C尚未完成，完整prompt保持不变。


## 自然输出采集条件待定

原记录40条回复文本在Qwen下重分词为7–73tokens，p95=52，0条超过512；不等于目标Qwen新生成的EOS分布。3523366已完成2048上限、40请求试采：平均41.625、p95=55.85、最大127，超过512和触及2048均为0；仅4个issue，不能证明总体无截断。正式C尚未提交，不冻结原512上限；见docs/NATURAL_OUTPUT_LIMIT_ZH.md。

## 项目整体要求与完成情况

详见[项目条件、完成证据与剩余任务](PROJECT_REQUIREMENTS_AND_PROGRESS_ZH.md)，包含整个项目的Situation/Task/Action、确认清单、实际作业结果、预算及正式实验退出条件。

## 2026-11-09传输修复进展

3529886证明正确通知已到达，失败原因为远端名称bytes与通知map键str不一致。已在项目微基准统一身份比较类型，8项CPU测试通过；GPU最小验收3564018等待资源。带宽仍未校准，不能把代码修复标为GPU验收通过。详见[传输记录](TRANSFER_CALIBRATION_PLAN_ZH.md)。

## 最新传输状态（2026-11-09）

3564018 GPU最小验收通过：6trial通知及目标GPU内容全部正确，双方正常退出。校准3564428、独立微基准3564430、真实SGLang验证3564432已串行提交；尚无正式B值或独立误差，profile仍未冻结。此前待验收描述由本节更新。

## 2026-11-10 B独立验证最终结论

3564428校准B=90.846529676108GB/s；3574134独立验证完成并通过960trial GPU数据检查、3120请求级配对及SHA/划分门禁。24case仅4096/12288 tokens、C1、attention-only两组达到预定误差门槛；attention-only C1/全并发及mixed-state总体标记均为false。3564432真实SGLang验证1170请求的完整handoff meanAPE97.478%，计时边界不同于纯传输。B未通过Qualification，正式profile仍draft。完整结果见[传输校准记录](TRANSFER_CALIBRATION_PLAN_ZH.md)。
