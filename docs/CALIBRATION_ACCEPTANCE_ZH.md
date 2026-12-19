> 历史记录：扩展路线及相关门禁已被用户取消；当前仅使用原生DynoSim，执行以 FORMAL_EXPERIMENT_PLAN.md v3 和 docs/PROFILE_DESIGN_ZH.md 为准。历史数据与误差记录保留。

# A/B 校准验收与20 GPU小时执行记录

本轮按用户授权将总预算改为20GPUh，历史用量保留。A4/B3/C6/D3/reserve4为阶段上限。历史输入与配置快照不改写。

| 验收项 | 结果 | 下一步 |
|---|---|---|
| B请求覆盖 | 24/24，计数和完整batch通过；最后一组跨两次启动 | 保留run来源 |
| 传输逐条配对 | 12700条DONE匹配、0配对错误、1条截尾 | 截尾不计完整时延；继续request/room与重叠审核 |
| decode请求池口径 | 16运行上限、48可分配槽、49行含padding | 按实际48槽计算；项目观察器已修正 |
| decode时序留出 | 12点，APE范围0.27%–7.93%，均值3.12% | 仅组件检查结果，非端到端高保真证据 |
| prefill时序留出 | 原driver仅生成decode留出，属于采集设计遗漏 | 3478048补8点，1GPU×20分钟上限 |
| native DynoSim集成 | 尚未通过 | 不冻结、不提交C |

## 原生接口约束

安装环境AISimulate0.12.0，与vendor Dynamo main引用aisimulate-core0.13.0-dev.2不一致。不得直接将main源码构建产物称为当前release的扩展。必须先确定匹配版本及可接入的逐pass时序/状态事件接口；现有NPZ prefill一维接口不足以表达batch/prefix。serving环境和simulator安装均未覆盖。

## 可追溯结果

CPU验收JSON：/work/nvme/bcjw/jsun20/dynosim_pd/diagnostics/ab_acceptance/audit.json；逐条配对：matched_transfers.jsonl；decode留出结果：timing_holdout.json。所有输入文件带SHA256。

下一步：补采回读→prefill覆盖/留出检查；并行推进CPU传输拟合与独立留出、内存静态/active组件及native事件接口；门禁通过后冻结，先运行正式rep0。


## 请求关联与传输候选模型留出

3120条测量请求均匹配decode bootstrap_room及传输事件，缺失0。候选模型使用各room首个submit至最后DONE的观测跨度，不把跨度称为纯RDMA时间。按批次留出主作业每第5批，补测作业全体作为留出，未用留出结果回调参数。

| 并发 | 留出平均APE | 留出p95 APE |
|---|---:|---:|
| 1 | 3.69% | 8.09% |
| 4 | 26.28% | 38.93% |
| 8 | 29.38% | 91.91% |

并发4/8不合格，候选仅保留为消融基线，不冻结。下一步需要enqueue/submit/DONE的chunk依赖与排队重叠模型。现有C冻结门禁保持拒绝，尚未放宽超时校准来源验收：后续须引用逐配置审核证据而非仅改Slurm成功条件。


## 3478048留出与设计复核

作业COMPLETED 0:0，3分47秒。8个prefill形状均达到10warmup+30measure实际forward样本，另有8个伴随decode形状；全部可在原训练表覆盖内预测，但不自动合格。

| batch | 新增tokens总数 | prefix总数 | prefill APE |
|---:|---:|---:|---:|
| 3 | 768 | 0 | 24.98% |
| 3 | 768 | 12288 | 28.33% |
| 3 | 3072 | 0 | 1.35% |
| 3 | 3072 | 12288 | 1.39% |
| 6 | 768 | 0 | 15.22% |
| 6 | 768 | 24576 | 16.36% |
| 6 | 3072 | 0 | 0.49% |
| 6 | 3072 | 24576 | 1.02% |

prefill平均APE 11.14%，最大28.33%；小新增量误差较大，不能以总体均值掩盖。该组为跨作业留出，与原作业内decode留出分开报告。不得看到误差后把这批留出加入拟合再宣称独立通过；后续修正需新的独立检查集。

设计规范已补充为docs/PROFILE_DESIGN_ZH.md；NEXT_RUN.md已从过时vLLM路径更新至SGLang v2。未修改冻结门禁、原始输入或serving环境。
