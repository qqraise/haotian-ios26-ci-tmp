# Session02：ASP输入遥测为零，TDM输出控制单变量候选

分析证据为 `device-test-20261216/session02/t050.log` 与 `t085.log`；本轮没有操作
ADB或Fastboot，主线程独占设备。用户仍确认无声。现有数据尚不能宣布物理无声已修好。

## 新证据把问题推进到哪里

两路四次快照均有：

| 遥测 | T/B值 | 本轮解释 |
| --- | --- | --- |
| 保护后软件PCM | 首八周期L=518、R=0、muted=0 | T段非零，没有被软件静音 |
| CLOCK_OK | 1 | 有串行参考时钟，不代表DATA线上有音频 |
| AUDIO_IN_MAX | 0 | 固件保护算法没有记录到非零输入幅度；是新的关键断点 |
| INVALID_STRM_CNT | 0 | 未见此固件无效流计数增加 |
| ERROR / ABNORMAL_MUTE | 0 / 0 | 没有相应显式错误或异常静音状态 |
| PM_CUR_STATE | 3 | 非零，符合原厂wake检查的基本要求；不猜测未文档化状态名 |
| ACT_BOOT_CNT | 0 | 本次快照未见活动启动计数增加，不能单独判故障 |
| PCL_GAIN_MIN / EXCUR_GAIN_MAX | 0x3ffe8 / 0x80000 | 并非零值，尚不据未确认Q格式换算实际增益 |

寄存器、音量、DSP输入与DAC源仍与session01一致。AudioReach接受了
`SET_CFG HAOTIAN TDM SINK`、WR_SHMEM与PCM_DEC/CNV配置，图启动并消费PCM，
但这些成功应答不证明非零数据已经到达CS35L43输入。

为避免把“算法本来关闭”误当成“数据未到”，本轮用已有真实本机bundle通过生产
固件/调音加载逻辑离线检查初始化XM：`PROTECT_LITE_EN=1 PCL_ENABLE=1 NG_ENABLE=0`。
这是调音初值核对，不冒充运行中读数。结合四次输入幅度为零，排查优先级转向
AudioReach→TDM DATA→ASPRX路径；仍保留固件遥测重置/采样语义的限制。

## 实施的最小待验候选

只把生产 `PARAM_ID_TDM_INTF_CFG` 中的 `ctrl_data_out_enable` 从0改为1。
依据本地保存的AudioReach `pcm_tdm_api.h`：

- `TDM_CTRL_DATA_OE_DISABLE=0`。
- `TDM_CTRL_DATA_OE_ENABLE=1`。
- 该字段文档默认值为1。

这是可检查的协议字段差异，也是当前“有时钟、软件有数据、功放输入幅度始终零”
下值得单独验证的输出控制候选。**该标志涉及共享DATA输出控制，旧版q6afe有留零的
实现，不能只凭宏名称断言0一定导致物理引脚高阻。实际无声根因仍需这次单变量实机
对照确认。**

没有同时改变lane_mask（仍为1）、LPAIF/SECONDARY索引、槽mask3、四个32位槽、
DSP_A延迟、6.144MHz时钟、音量、软件衰减、校准、功放保护或输出源。
也没有加入可以绕过保护的直通模式。

源码改动仅在 `audio/apply_kernel.py`，对应 `test_tdm.py` 更新外部协议字段断言。
现有主机golden曾原样认可OE=0；新测试明确按packed结构偏移核查internal sync=1、
OE=1，再比较完整200字节的生产TDM配置请求，避免只验证APM返回成功。

## 验证和下一次判据

从固定K90真实 `annibale_audio_reach.c` 运行当前 `transform_reach()`，对生成的生产
源码执行 `test_tdm.py`。ASan/UBSan下GPR配置、零PCM暖机、测试音、feeder启停、
功放启动/健康失败和DMA超时全部通过。没有完整内核构建或新候选实机结果。

下一次同一受保护T/B/双声道测试音、同一其余参数下：

1. 若对应窗口 `AUDIO_IN_MAX` 从零变为非零且T/B实际听音通过，可将OE字段差异
   确认为导致当前无声的根因，并保留成功启动/停止/音量/重复播放的验收证据。
2. 若输入幅度仍全零，OE候选没有获得支持，应明确撤回其根因判断；下一步测量
   DATA线或核对目标TDM逻辑lane的方向映射。不能直接把I2S data1编号当成TDM lane1。
3. 若输入幅度非零但仍无声，数据已推进到功放算法输入，继续检查DSP输出及物理输出，
   不再把DMA成功或CLOCK_OK当作已经出声。

发布时应保留session02为OE=0对照，记录新内核/payload哈希；目前仍保持
`hardware_playback_verified=false`。
