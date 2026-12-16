# Session01 实机无声复核与下一轮输入遥测

实机启动：2026-12-16 06:08:12 UTC；内核 SHA256
`30b2a702aaf38ea258e946b462a81e3bf0adca64f5346e4508cd6cbf7ec3dfcb`，
payload SHA256 `3e00b3f8ca1c8818c5f9e92137103fc817d0a047919d4e6f78f50c285896de76`。
用户确认仍无声。此次不再把问题归因于缺少播放中快照：四次快照都已成功取得。

本轮分析只读取现场文件，没有操作正在运行的手机。原始证据位于工作区
`review-20261216/device-test-20261216/session01/`。早期播放诊断用 `t040.log`，
系统短音用 `t060.log`，后续状态以 `t085.log` / `user-feedback.log` 为准。
`kernel-full.log` 是早期线性缓冲，不作为最新用户态状态的替代。

## 已确定的实机结果

| 层次 | 实测 | 结论边界 |
| --- | --- | --- |
| 保护后 PCM | `t040.log:1807` 起八次 `L=518 R=0 muted=0` | 首段 T 声道数据没有被软件保护清零 |
| 测试音分段 | 0.2 s T、0.2 s B、0.2 s 双声道 | 前八个 20 ms 周期全在 T 段；R=0 不能证明右声道永久为零 |
| 保护后幅度 | 518/32768，约 -36 dBFS | 与测试音峰值4096再衰减至少18 dB相符，无异常完全静音证据 |
| T/B 保护 DSP | 四次均 `AUDIO_EN_STATUS=1 CLOCK_OK=1 ERROR=0 ABNORMAL_MUTE=0` | DSP接受播放且有时钟；尚不能证明收到非零串行数据 |
| 物理音量设置 | `AMP_CTRL=0x998b` | 数字音量字段817，与本机原厂tinymix一致；HPF位保留，非软件设置的零音量 |
| 功放增益 | `AMP_GAIN=0x240`，字段18 | 与本机原厂配置一致 |
| 输出使能 | `GLOBAL_ENABLES=1 BLOCK_ENABLES=0x3721` | 功放使能位已经置位 |
| ASP | `CONTROL2=0x20200000 DATA_CONTROL5=0x20` | DSP_A、32位槽与32位字长，与生产配置一致 |
| 槽与信号源 | T `FRAME_CONTROL5=0x200`，B `0x401`；RX1使能；DSP RX1/RX2均ASPRX1；DAC源0x32 | 目标槽0/1、DSP输入和DAC选择正确回读 |
| 时钟/配置错误 | `REFCLK_INPUT=0x510`；`IRQ1_STS_2=0x345027/0x14d027` | PLL lock位存在，RX/TX槽配置错误位0x400/0x200未置位 |
| 数据消费 | 内核测试音 `sent288/done288`；后续系统短音 `sent574/done574` | 软件数据提交与消费成功；不是声学输出证据 |

四次 T/B 状态及保护后峰值的结构化摘录见
[session01-audio-summary.json](evidence/20261216/session01-audio-summary.json)。
它记录原始 `t040.log` 的 SHA256，未复制其他用户态内容。

**实际无声仍未最终定因。** 本轮排除了测试音首段被软件mute/guard清零、功放
未收到播放命令、明显的保护DSP错误，以及回读配置未生效。剩余关键断点是：
非零 PCM 是否从 AudioReach 到达功放 ASPRX/保护算法输入，以及保护算法输出
之后到 DAC/扬声器的路径。CLOCK_OK与DMA完成均不足以跨过此断点。

## 没有采用的猜测性修改

- 原厂 `resourcemanager_sun_mtp.xml` 的旧注释提到24位限制，但实际speaker节点
  明确使用32位、`PAL_AUDIO_FMT_PCM_S32_LE`，不能根据旧注释改为24位。
- 原厂 `stock-audio-state.txt` 记录top功放 `rcv switch gpio pull up`，当前GPIO67
  在播放时为高不能单凭名称判为接错听筒，也无法解释两路都无声。
- DSP的TDM逻辑lane与GPIO的I2S data编号存在方向映射关系。当前时钟和槽配置
  均正常，但仍缺实际数据路径证据；没有改lane或输出使能默认值。
- 没有绕开保护DSP、改DAC源为直通、增大音量/增益或清除故障位来强行出声。

## 已实施的最小诊断补丁

`haotian_cs35l43_play.inc` 在现有四次只读快照中追加六个固件遥测标量：

| 控件 | 本机WMFW算法ID / 字偏移 | 用途 |
| --- | --- | --- |
| `AUDIO_IN_MAX` | 0x5f210 / 320 | 保护算法输入幅度遥测，区分只有时钟与实际有输入 |
| `INVALID_STRM_CNT` | 0x5f224 / 35 | 无效流计数 |
| `ACT_BOOT_CNT` | 0x5f224 / 37 | 活动启动计数 |
| `PM_CUR_STATE` | 0x5f206 / 8 | 功放DSP电源状态 |
| `PCL_GAIN_MIN` | 0x5200f / 9 | 功率限制侧增益遥测 |
| `EXCUR_GAIN_MAX` | 0x5f210 / 324 | 保护算法增益遥测 |

这六项均从本机已固定哈希的WMFW元数据核对为XM、4字节、READABLE|VOLATILE。
表中的算法ID/偏移仅用于审查；生产代码继续按名字和运行中算法表解析地址，
不硬编码物理DSP内存地址。缺失的可选控件仍显示found=0，不猜地址、不写控件。

这些值的物理单位、增益Q格式和计数重置规则尚未得到完整厂商文档确认，
下一轮需要看同一播放窗口的变化，不能把单一零值直接等同于确定根因。

## 验证与下一轮判定

使用本地真实bundle执行 `test_play.py`，14种状态机模式均通过ASan/UBSan。
新增测试核对六个名字全部能由真实WMFW解析到有效XM标量，并统计生产诊断
实际读取T/B `AUDIO_IN_MAX` 的次数：每快照各一次，四次上限，关闭诊断零读取；
故障路径仍先关闭输出。此验证不等于新内核已编译或新增控件已在实机运行。

下一轮保持同一受保护测试音、同一硬件配置，启用 `haotian_audio_diag=1`，
把新增六项与既有CLOCK_OK/ERROR/音量/ASP放在同一组快照中：

1. 若非零保护后PCM存在，T/B输入幅度在对应声道测试段仍保持无信号且无效流
   计数变化，重点核对AudioReach输出数据、实际TDM lane与DATA线；需要逻辑分析
   或目标vendor配置确定映射，不能仅凭时钟正常改lane。
2. 若功放输入幅度随测试音出现非零变化，串行数据路径已有直接支持，下一步
   结合PCL/EXCUR增益及PM状态检查保护输出和DAC/物理输出；不再反复改用户态HAL。
3. 若INVALID_STRM_CNT持续增长或ACT_BOOT/PM状态异常，先按固件状态核对流格式、
   唤醒与启动序列，而不是扩大音量。
4. 每次都保留人工听音结论，只有T/B实际听音或获授权的真实声学回采通过后，
   才可把 `hardware_playback_verified` 改为true。

本轮补丁提供明确的下一次分流证据，**没有宣布无声已修复**。
