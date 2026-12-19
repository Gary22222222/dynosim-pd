# 硬件采集、数据审计与预算管理

当前仅使用原生DynoSim，见 ../FORMAL_EXPERIMENT_PLAN.md 和 ../docs/PROFILE_DESIGN_ZH.md。原models.py、build_transfer_profile.py、sdk_bridge.py、freeze_profiles.py、native_integration_audit.json与扩展组件测试已按用户要求删除。测量observer保留，不向模拟器增加功能。

CPU原生验证：../native/verify_io.py；配置校验/冻结：../native/native_profile.py；草稿：../configs/native_profile.design.json。

所有GPU提交仍通过budget.py，正式C/D需native/frozen.json，后续重复仍需前轮验收。原始输入、硬件日志、计量协议和20GPUh预算保留。原有实现快照中的扩展路线已失效。
