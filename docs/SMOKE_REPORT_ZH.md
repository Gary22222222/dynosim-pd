# 1P+1D 多轮仿真功能验证

2026-10-16，官方 Dynamo 1.5.1 / AISimulate 0.12.0 ARM64 发行版，CPU 离线运行成功。配置 configs/smoke_pd.yaml，运行命令 `.venv-release/bin/python scripts/run_smoke.py`。

4 个会话，每个会话 3 轮，完成 12 请求；并发 2，输入增量 128 token/轮，输出 16 token/轮，工具延迟 100ms；1 prefill worker + 1 decode worker。

此轮使用官方示例 Llama-3.1-8B 和 H200 polynomial timing，传输带宽为示例固定值。目标是验证调度、PD 与多轮回放接口连通；没有 GH200 校准，也没有真实推理服务。不得据此评价目标 Qwen 模型的性能或仿真误差。

成功记录：results/smoke-20261016T221006Z/，包含 run.log、manifest.json、packages.json 和 prediction/prediction.json。首次失败记录完整保留；补装 scikit-learn 后成功。

下一阶段 GH200 serving 环境准备作业受 QOSMaxSubmitJobPerUserLimit 阻塞，尚未执行。
