> 2026-11-03 更正：普通原生Mooncake的完整prompt＋session_id＋delay已在当前SGLang PD下通过6组CPU测试。此前“只能开环/12个负delta说明冻结历史不兼容”的结论撤回；它仅适用于累加格式。详见 docs/RECORDED_HISTORY_REPLAY_RESEARCH_ZH.md。完整数据集与精度仍待验收。

# 下一步：仅运行原生 DynoSim

当前设计：FORMAL_EXPERIMENT_PLAN.md v3；profile输入输出：docs/PROFILE_DESIGN_ZH.md。

1. 原生CPU接口验证已完成，证据在NVMe native/io_check/io_evidence.json，可用native/verify_io.py复现。
2. 审核configs/native_profile.design.json：草稿默认模型并非Qwen/GH200校准，传输带宽尚未确定，不能拿fixture参数作硬件profile。
3. 按安装版本原生agentic格式验证session/turn/tool等待；不把固定timestamp mooncake replay称为闭环。仅mooncake最小输入已执行验证。
4. 运行原生default基线，随后仅在原生五数组与标量配置范围内进行硬件校准对比，不扩展调度/时序/传输/内存。
5. 原生profile与输入来源审核后用native/native_profile.py冻结；budget.py读取native/frozen.json。保留预算和rep0协议门禁，不再等待已删除扩展。
6. 原生不支持的GDN组件内存/总HBM预测如实报告，不制造模拟值。原始实测数据与serving测量观测器继续保留。

总预算20GPUh、邮件BEGIN/END/FAIL不变。完整pipeline同srun且请求single_node_vni，复用既有环境。

原生转换要求及首次结果已完成：docs/NATIVE_CONVERSION_REQUIREMENTS_ZH.md、docs/NATIVE_CONVERSION_RESULTS_ZH.md。候选configs/native_profile.calibrated_candidate.json仍draft；不能因NPZ可读取就宣布性能qualification。

Qualification最新结论见docs/NATIVE_QUALIFICATION_ZH.md：原生格式/轴/缓存/合成会话测试通过，原始recorded-history PD无法直接映射至已验证格式（代表文件90转换中12次需负工具长度），不扩展条件下只能选择范围明确的原生基线，不能直接提交原C方案。

正式实验不得按校准表或人为prompt范围筛选/截断SWE-bench输入。完整prompt规则见当前FORMAL_EXPERIMENT_PLAN.md；native/prompt_preservation_check.json验证冻结输入未改写。

## 2026-11-03完整替代路径验证

27配置原生完整prompt会话/多session并发验证通过；见docs/MOONCAKE_PATH_VALIDATION_ZH.md。后续沿原SWE-bench闭环主线，不再因Dynamo格式拒绝而转开环。尚需正式warmup状态/屏障、natural实测长度及参数/精度范围验收。

B传输校准/独立验证已排队3523450→3523453→3523457，见docs/TRANSFER_CALIBRATION_PLAN_ZH.md；结果返回前不能声称带宽已合格。
