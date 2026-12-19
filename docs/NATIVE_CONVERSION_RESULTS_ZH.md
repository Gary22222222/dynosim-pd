# 原生A/B转换结果

执行顺序：先核实官方转换源码和字段，形成 NATIVE_CONVERSION_REQUIREMENTS_ZH.md，再适配原始观测并调用未修改的官方convert_profile_results_to_npz。没有添加模拟器模型或改动安装环境。

| 项目 | 结果 |
|---|---|
| A训练输入 | 4个prefill切片点、38个decode点；每形状≥10warmup/30measurement；留出未参与拟合 |
| 单位与轴 | 原生loader往返通过：ms↔seconds、S/A↔S、S/C↔batch |
| NPZ | 官方回归生成prefill100点、decode100×100；float64、有限、非负、轴递增、维度通过 |
| 原生消费 | 两角色成功加载；1条512输入/4输出的CPU smoke完成，输出数量和TPOT公式通过 |
| B | 两作业4249个正值room字节/索引比均为65536；原作业5个零值/未匹配room排除，GDN不并入 |
| 容量 | 原B P251692/D434915；补测P251693/D434915，差1槽保留来源，不无声统一 |
| 带宽 | 后续3564428拟合原生标量候选90.8465GB/s；独立3574134仅2/24条件达标，未通过Qualification；详见TRANSFER_CALIBRATION_PLAN_ZH.md |
| 冻结 | 未冻结；候选draft，qualification仍false |

## 覆盖和精度限制

官方decode矩形网格10000点中2628点至少越过一项训练边界（KV总量/平均上下文/batch）；其余点也不保证在联合观测支持内。所有网格值是官方回归值，不是实测点。该统计只审计覆盖，不构建替代模型。

独立3478048留出的16个实际shape，用同一官方回归（表背后的模型）评价；以下不是原生replay端到端或NPZ网格插值误差：

| kind | shape [batch,new,total_context] | 实测ms | 原生回归ms | APE |
|---|---|---:|---:|---:|
| prefill | [3, 768, 0] | 95.171 | 133.064 | 39.82% |
| decode | [3, 0, 771] | 57.086 | 61.062 | 6.97% |
| prefill | [3, 768, 12288] | 95.448 | 133.064 | 39.41% |
| decode | [3, 0, 13059] | 56.187 | 61.068 | 8.69% |
| prefill | [3, 3072, 0] | 314.371 | 361.091 | 14.86% |
| decode | [3, 0, 3075] | 56.159 | 61.063 | 8.73% |
| prefill | [3, 3072, 12288] | 338.184 | 361.091 | 6.77% |
| decode | [3, 0, 15363] | 60.759 | 61.069 | 0.51% |
| prefill | [6, 768, 0] | 103.845 | 133.064 | 28.14% |
| decode | [6, 0, 774] | 60.866 | 61.250 | 0.63% |
| prefill | [6, 768, 24576] | 106.119 | 133.064 | 25.39% |
| decode | [6, 0, 25350] | 61.082 | 61.262 | 0.29% |
| prefill | [6, 3072, 0] | 313.335 | 361.091 | 15.24% |
| decode | [6, 0, 3078] | 60.838 | 61.251 | 0.68% |
| prefill | [6, 3072, 24576] | 337.969 | 361.091 | 6.84% |
| decode | [6, 0, 27654] | 61.110 | 61.263 | 0.25% |

prefill训练切片仅batch1/prefix0，不能宣称以上batch3/6或有prefix形状已充分校准；该误差是原生降维基线的真实限制，不通过重新编写模型修正。独立留出不回填拟合。

A数据来自聚合worker，P/D共用表是待验证假设。forward表与原生prefill/first-token边界、native query范围、传输带宽和原生agentic trace仍需后续审核。原生GPU资源统计属于模拟结果，不是CPU smoke实际GPU消费。

## 文件

- NPZ：/work/nvme/bcjw/jsun20/dynosim_pd/native/converted_A3408658/perf_data.npz
- 官方原始输入：/work/nvme/bcjw/jsun20/dynosim_pd/native/converted_A3408658/prefill_raw_data.json、decode_raw_data.json
- 来源/排除/单位/数组范围：/work/nvme/bcjw/jsun20/dynosim_pd/native/converted_A3408658/conversion_manifest.json
- 消费与留出证据：/work/nvme/bcjw/jsun20/dynosim_pd/native/converted_A3408658/qualification.json
- 项目候选配置：configs/native_profile.calibrated_candidate.json（draft）

本轮CPU转换未新增GPU用量，也未覆盖原始数据或default设计草稿。
