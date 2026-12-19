# 阶段结果报告（2026-10-25）

## 结论
Qwen3.8-27B/GH200 的1P+1D固定长度试验和独立forward采集已完成，但尚未形成满足v2条件的高保真DynoSim验证。不能报告或推测sim/real误差。v1只有1次运行，不能冒充v2双轨三次重复。

## 实测：作业3408404
节点gh014，COMPLETED 0:0，33分03秒，2GPU。复用原SGLang0.5.18/NIXL1.4.1 LIBFABRIC/CXI，BF16、TP/PP1、1P+1D、eager、32K上下文。4个SWE-bench记录任务，多轮recorded-history，输出固定128tokens，非live-agent质量评估。
每档100测量+16预热，共400测量/64预热全部成功；每条128tokens，采到的token事件合并比例均为0。TTFT为提交到首新增token ID；TPOT为首末新增token ID到达差/(128-1)，包括客户端传输/事件调度，不是GPU核逐token时间。

|并发sessions|TTFT mean(ms)|TTFT p95(ms)|TPOT mean(ms/token)|TPOT p95(ms/token)|requests/s|
|---:|---:|---:|---:|---:|---:|
|1|265.98|387.13|54.85|57.30|0.138|
|2|490.12|761.36|59.18|61.93|0.250|
|4|734.24|1275.06|60.32|63.04|0.398|
|8|804.21|2273.93|60.87|62.81|0.612|

并发1→8吞吐约提高4.43倍，但TTFT尾延迟上升；这是单次、固定输出、eager配置下的描述，不能宣称统计显著或优化后峰值。

## 内存
100ms NVML采样正常，无sampler错误。两张GPU的全作业采样峰值分别86871/88137MiB（84.83/86.07GiB），包含权重、预留池、运行时和workspace，不能视为active KV；本次C8测量窗口也达到这两个峰值。采样峰值不保证捕获瞬时真峰值。

## 独立校准：作业3408658
节点gh057，COMPLETED 0:0，1GPU，1小时50分19秒。86个请求形状全部执行完；采集13324个真实forward事件。按实际形状和10warmup+30measurement门槛聚合后有231个可用形状组、75个样本不足组；231包括128个prefill、91个decode校准组及12个decode形状留出组，不能直接理解成完整覆盖231个预定形状。
关键覆盖缺口：point050/053/056/059请求batch16，实际forward只有batch1/2；point079请求batch16，实际batch1/15。因此请求完成不等于batch16覆盖，profile仍标记qualified_for_validation=false；留出形状误差也尚未评估。point079请求阶段耗时约989秒，原因尚未定位。
首个观测时的单卡静态storage为weights54713461728bytes、attention pool16495018752bytes、recurrent pool14624686112bytes，另有model buffers/request table。它是校准服务的分配快照，不是PD测量期间active占用，也不是已经验证的模拟内存预测。

## 失败与退出
首次A作业3408520失败，2分15秒；默认图像warmup尝试缺失的FA3。仅加已有skip-server-warmup后文本校准完成，未安装、升级、重编NIXL或覆盖原补丁。
v1及A校准结束时服务进程退出码为137，而脚本/Slurm最终0:0。v1 shutdown.tsv记录forced_kill=0，说明该字段没有捕获整个子进程树的退出原因；不能凭此宣称关闭问题已解决。137不自动等于OOM，需要结合子进程与Slurm日志进一步判断。计量阶段请求已全部完成；退出异常保留为报告限制。

## 预算与未完成项
台账中3个作业实际使用约2.9778/12 GPU小时，剩余约9.0222 GPU小时。A阶段用量约1.8761/2 GPU小时；总预算剩余不等于A阶段可任意超额。

阶段B未提交；v2自然输出、三次重复、负载留出均未运行。原生DynoSim多维时序/混合缓存事件/因果回放集成未验证；profile未冻结；没有合法配对模拟值，没有TTFT/TPOT/内存误差表，也没有模拟加速比。下一步须审计batch16覆盖不足、退出137，再完成B校准和原生集成；门禁通过后才运行v2正式验证。

## 数据位置
- 原始v1：/work/nvme/bcjw/jsun20/dynosim_pd/formal_v1/rep0_3408404/
- 原始A：/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/A_3408658/
- 重算CSV及未资格化profile：/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/analysis/
