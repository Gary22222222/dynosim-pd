# 冷缓存状态隔离验收（2026-11-03）

用户已选择“预热后再清缓存；采用冷缓存测量”。正式顺序：清上一配置状态→预热16请求全部DONE→P/D再次flush→至少1秒屏障→测量。累计token/完成计数、活跃请求及session、重置请求/响应、屏障进入/释放均落盘。

## 已通过：CPU与原生模拟端

- 客户端正例核验预热后两worker重置、1秒屏障和cold_after_warmup标记。
- 两个故障注入：预热失败、预热后flush失败，均没有measurement请求发出，不会静默换口径。
- 原生C1/C4分别执行冻结的16个预热请求，有12959/12908 tokens复用，证明warmup阶段存在缓存。
- 重置采用新的原生runtime/worker生命周期。同一warmup prompt的post-reset probe复用为0，下一配置probe仍为0。正式measurement replay各完成100请求，预热不混入统计。
- 原生没有GPU kernel预热状态；稳态时序表不变，测量原点从清理后的空缓存开始。未增加模拟器功能，也不声称验证了原生未建模的GDN状态内存。

证据：NVMe native/qualification/cold_state/summary.json及各report；9项本地客户端/协议测试通过。

## 待完成：硬件验收作业3523388

2GPU、35分钟上限，afterany:3523366避免与自然EOSpipeline同节点端口冲突，计入20GPUh预留。执行C1/C4两组原封不动的controlled输入，各16warmup＋100measurement，另有诊断sentinel：同prompt热复用→真实flush→冷复用归零。P-side cached_input_len通过D-side bootstrap_room关联，不能误用D关闭缓存后的cached_tokens作P命中证据。

SGLang源码确认flush只在is_fully_idle时成功，调用tree_cache.reset、req_to_token_pool.clear和token_to_kv_pool_allocator.clear；HybridReqToTokenPool.clear还调用mamba_allocator.clear。源码是实现依据，硬件通过仍需看作业日志和sentinel结果，不能只凭HTTP200宣称完成。

硬件结果尚未返回，整体状态隔离验收暂不能标为全部通过。该作业是protocol qualification，不混入正式三次重复。

硬件sentinel另核验两次冷状态下同输入的8个输出IDs一致；不一致时停止验收并检查状态泄漏或数值非确定性，不自动忽略。此为同一实测系统的诊断对照，不要求模拟器生成相同语义IDs。
