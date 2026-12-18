# 扬声器无声：TDM 数据送到了错误的数据线（2026-12-17）

状态：**根因证据充分，主机测试通过；尚未编译新内核，也未实机听音**。`hardware_playback_verified` 保持 `false`。

## 根因

`PARAM_ID_TDM_LANE_CFG`（`0x0800106a`）的 `lane_mask` 每一位对应一条数据线。原配置为 `1`，即 lane 0。
haotian 的功放接在 lane 1：

| 线 | 引脚 | 原厂设备树 | 用途 |
|---|---|---|---|
| lane 0 | GPIO122 `i2s1_data0` | `tdm1_din` | 输入 |
| **lane 1** | **GPIO124 `i2s1_data1`** | **`tdm1_dout`** | **输出到两颗 CS35L43** |

时钟和帧同步不分 lane，DMA 也照常完成，因此所有软件状态都成功，而功放收到的一直是零。
这与 session02 完全吻合：保护后 PCM `L=518`、`CLOCK_OK=1`、`ERROR=0`，但 T/B 的 `AUDIO_IN_MAX` 四次均为 0。

## 依据

1. 同一机型的主线 Linux 移植 `anfishes/XiaoMi15pro-Mainline`（提交 `8e983efe753f3e9e5806de58d8eeaa0c2b00cdd6`）标注内置扬声器 Working，
   README 写明播放走 Lane 1 / GPIO124、采集走 Lane 0 / GPIO122。直接解析其 `Xiaomi-15-Pro-tplg.bin`：
   TDM sink 的 token 272（active lane mask）为 `0x2`。
2. 上游 `linux-msm/audioreach-topology` 定义 `AUDIO_IF_LANE_MASK_1 = 0x2`；其 NORD 板的播放用 lane 1、采集用 lane 0。
3. 能正常发声的 K90 使用 I2S `sd_line_idx=2`，即 `I2S_SD1`，也是 GPIO124。移植到 TDM 时这个选择丢失了。

此前审查以「缺少目标 lane 映射证据」为由没有修改，当时是合理的；上述证据补上了这个缺口。

## 修改

只改一个值：`lane_mask` 1 → 2。`test_tdm.py` 逐字节断言新值，已确认旧值会使测试失败。
音量、至少 18 dB 的软件衰减、HALO 保护、校准、时隙和时钟均未改动。

与上述可用 topology 逐项对比后，其余字段一致（sync_src=1、OE=1、slot_mask=3、4×32 位、数据延迟 1、极性不反转），
唯一剩余差异是 `sync_mode`：对方为 1，这里为 0。CS35L43 已报告 `CLOCK_OK=1`，本次不同时修改，只作为下一候选。

`ctrl_data_out_enable=1`（12-16 的候选）保留，但它控制的是与其他主设备共享数据线的三态，不是无声的原因。

## 上机验证

需要重新编译内核，并用 `pack_kernel.py` 打入本机固件与校准；只更换 loader 不会生效。

**这是功放第一次真正收到音频。** 先把系统音量调到最低，不要同时提高增益，出现爆音、异响或发热立即停止。
参考项目提到其样机的底部功放存在硬件短路，所以 T/B 要分开听。

1. 先用 `haotian_audio_tone=1 haotian_audio_diag=1` 播放 0.6 秒测试音（T、B、双声道各 0.2 秒）。
2. `AUDIO_IN_MAX` 变为非零 → 数据已到达功放。注意测试音前 0.2 秒只有 T 声道有信号。
3. 人工确认 T、B 都能听到，再测试系统声音、音量与静音。

| 结果 | 下一步 |
|---|---|
| `AUDIO_IN_MAX` 非零且有声 | 修复确认，更新 `hardware_playback_verified` |
| `AUDIO_IN_MAX` 非零但无声 | 查 DAC、GPIO67 听筒切换、增益限制 |
| `AUDIO_IN_MAX` 仍为零 | 单独试 `sync_mode=1`，再测量 GPIO124 波形 |
| 保护停止 | 保留日志，不要绕过保护 |
