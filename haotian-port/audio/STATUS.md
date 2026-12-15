# 音频状态（2026-12-14）

**核心实现已接入，实际出声尚未通过；当前卡点为 HALO 开始执行时即触发 MPU 错误。**

已实现：WMFW HALO 加载、运行时算法表/WMDR 调音解析，T/B 基础调音和 music delta，本机校准应用/回读，secondary TDM（48 kHz、4×32 位、6.144 MHz、T/B 槽 0/1），双功放启停/静音，软件音量衰减，DSP 邮箱消费/心跳检查，故障复位、GPR 完成超时及播放图清理。云编译只放固件槽，原厂固件和校准在本地封装；五个固件文件的 SHA256 固定到本机硬件配置。

主机验证：真实固件加载/地址模型、九个控制地址、九组功放状态机故障测试、TDM 数据包逐字节检查、初始化隔离和 DMA 超时检查均通过 ASan/UBSan。此类模拟不能替代实机验收。

完整 XNU 云编译：首版 e26eb740 成功（49281733817）；邮箱/心跳版 e5bdd20e 成功（49283460580）。最新阶段日志版的身份见本地 boot-test/audio-fix-20261214/final-build.json。分支 codex/haotian-cs35l43-tdm-20261214。

首版实机证据位于 boot-test/audio-fix-20261214/device-retry-bootloader/kernel-full.log：

- 第 172、509 行：T 芯片识别、HALO ready、校准回读成功。
- 第 510、624 行：B 芯片识别、HALO ready、校准回读成功。
- 第 643 行：DSP 接受 TDM 配置；第 774–777 行播放图准备/启动成功。
- 第 1057 行：power-on 失败，双功放复位；第 1076–1080 行播放图关闭并停止播放。
- 第 1075 行：一个 PCM 完成事件；不能据此声称连续播放或实际出声成功。

阶段诊断版 0d193cdc 编译成功（49286943481），本轮实机完整日志位于 boot-test/audio-fix-20261214/device-phase-bootloader/kernel-full.log。T 功放上电预检查读到 IRQ1=0x40000000、IRQ3=0x190040，包含 DSP MPU 错误位 0x40；失败阶段为 preflight，尚未执行 GLOBAL_ENABLES=1 / AUDIO_PLAY。本轮不能判断违规发生的具体地址或时间，也不能将该错误当成可忽略的残留状态。

下一版 87d68778（49289825540）在第一颗功放 preflight 失败时、输出仍未使能的条件下读取两颗 HALO 的 MPU XM/YM/PM 违规地址/状态和 AHB 调试寄存器，然后保持原有故障复位。运行中故障仍直接复位，不为诊断延迟保护。另修正默认期望静音状态以匹配 feeder 的默认未静音状态；硬件初始化及零 PCM 预热仍静音，软件至少衰减 18 dB。新增无音量 ioctl 的首次播放检查与实测 IRQ3=0x190040 的拒绝上电测试，十组状态机及 TDM 回归通过。

49289825540 未能获得 hosted macOS 26 runner，15 分钟后由 GitHub 报失败，编译步骤未执行；注释明确为 runner 容量不足。按工作流已有备用方案改用 macOS 15，并隔离依赖缓存以避免复用其他 Xcode 安装的 SDK 符号链接；构建配置提交 ff95c854（音频代码仍为 87d68778），重试 49292907648。用户已再次进入 Fastboot，待构建通过后执行临时启动。

随后核对 GitHub 官方 runner 标签表，macos-15 也属于 arm64 池，因此取消仍在排队的 49292907648，使用 macos-26-intel / x64 池交叉编译 ARM64，提交 ecd0b812，构建 49293783499 已获得 runner 并开始执行。音频代码与 87d68778 相同，SDK 仍取自 macOS 26 镜像的 Xcode，依赖缓存再次隔离。

49293783499 已完整编译成功；audio-mpu.bin 已实机临时启动，完整日志位于 boot-test/audio-fix-20261214/device-mpu-bootloader/kernel-full.log。两颗功放具有相同记录：IRQ3=0x190040，XM_VIO_ADDR=0xc077c、XM_VIO_STATUS=0x10001，YM 地址/状态均为 0，PM_VIO_ADDR=0x9dae、PM_VIO_STATUS=0x10001；AHBM_DEBUG0=0、DEBUG1=0xd000000；HALO_STATE=2、AUDIO_STATE=0、HALO_HEARTBEAT=0。仍在首次上电前终止，尚未证明这些状态的具体触发时刻。此轮脚本已通过 ADB 确认 Android、haotian、B 槽恢复并启动完成。结果记录 mpu-device-result.json。

下一版 b32bec4f（49296958665）增加执行前 PM 全部 4975 个 32 位传输字的读回比较，以及启动前/启动后/调音后/串行时钟配置后的 IRQ3 和 CORE_CONTROL 检查点。新增程序损坏拒绝启动测试，十一组状态机在 ASan/UBSan 且禁止 sanitizer 错误恢复条件下通过。修复第二颗功放预检查失败时阶段名可能沿用第一颗末阶段的诊断问题。实机结果见下一段。

49296958665 已编译成功并完成实机启动。两颗 PM 的 4975 字读回均完全一致；启动前 IRQ3=0x190000、CORE_CONTROL=0，启动后立即为 IRQ3=0x190040、CORE_CONTROL=1，随后调音和串行时钟配置不改变该错误。因此程序 PM 传输损坏、后续 delta 和 PLL 切换不符合本轮首次故障时刻；XM/YM 全量内容未据此得到验证。实机证据为 device-audio-program-bootloader/kernel-full.log 和 program-device-result.json。180 秒恢复窗口结束时 Android 还未 boot_completed；随后 ADB 已验证启动完成，记录 android-after-late.txt。

当前候选 81c10c01（49299982552）采用同一原厂 cs35l43_dsp_reset 冷启动路径的显式 CORE_CONTROL=0x80（加载时）及 0x281（启动时），并记录 MPU 权限配置的读回值。此前从 0 更新 0x201 的实测核心状态为 1，与该原厂冷启动路径不同；0x80 的具体位语义未作推测，修复效果仍需实机证据。主机模型要求 PM 写入前核心明确处于 0x80 状态，十一组测试通过。下一轮临时包返回窗口为 150 秒，以容纳程序逐字读回和后续播放检查，Android 恢复观察窗口延长至 240 秒。

手机状态：本轮阶段诊断包已成功临时启动并取回完整日志。自动脚本未能在期限内验证 Android 恢复；随后用户明确反馈“回安卓了”。没有 flash 或分区写入。

候选 audio-first.bin、audio-mailbox.bin、audio-phase.bin 均为 90 秒临时测试包，不能标为已修复出声的正式包。原厂固件和校准只保留在本地 firmware/，未上传 GitHub。

## 冷启动修复与系统播放缺口

81c10c01 / 49299982552 实机验证：两颗功放 PM 各 4975 字一致，CORE_CONTROL
采用原厂冷启动值 0x80 / 0x281 后，IRQ3 保持 0x190000，两颗 AUDIO_PLAY 均
为 state 2，成功进入播放和待机。记录 device-audio-cold-bootloader/kernel-full.log。
用户仍反馈铃声无声、控制中心调节失败；当前没有系统 PCM 或 volume ioctl 证据。
从实际 ramdisk 提取确认 AnnibaleAudio HAL 的设备路径是 /dev/annibale-audio，
但 LaunchDaemons 仅 29 个，未包含 mediaserverd/coreaudiod。正在补查系统服务
启动定义；不可把功放启动成功当作系统声音修复完成。
