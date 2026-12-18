> 2026-12-18: factory playback register capture identifies DAC output selector mismatch (DSP_TX1 vs TX5). Corrected to 0x36; host-tested, awaiting cloud/device validation.

> 2026-12-18: sync1 also silent in device test; stock-register baseline blocked by unavailable Android root. See evidence/20261218/sync1-device-result.md.

> 2026-12-18: lane 1 device runs remained silent; frame_sync_mode=1 candidate is host-tested only. See evidence/20261218/sync-mode-review.md.

# 音频状态（2026-12-14）

> **2026-12-17**：已定位为 TDM 输出选错数据线（lane 0 / GPIO122，应为 lane 1 / GPIO124），已修改，待编译与听音。见 [ROOTCAUSE-LANE-20261217.md](ROOTCAUSE-LANE-20261217.md)。

**用户实测：控制中心音量已可调节，但扬声器仍无声，设置仍显示 iPhone X。DSP 初始化与系统路由已通过（VA Init Status=0，1 个 Speaker 输出，非零系统 PCM 完成 DMA），这些证据不代表物理出声成功。正在补齐 ArtworkTraits 内的 ArtworkDeviceProductDescription，并定位保护处理之后的 PCM 和功放时钟/静音状态。以下早期段落为历史记录。**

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

## iOS 26.6.2 系统音频服务修复候选（2026-12-15）

从已校验指纹的只读 loader 按需读取本机系统 APFS，确认 23G90，并从原始
/System/Library/xpc/launchd.plist 的 LaunchDaemons 字典取回 audiomxd 和
mediaremoted 定义及三个功能开关域。当前版本音频主服务是 audiomxd，不能
套用旧版 mediaserverd/coreaudiod 名称。已确认两个程序存在。
restore_audio_jobs.py 只添加两个服务，保留原厂用户、程序和 Mach 属性。
本地重建 ramdisk 验证原有 162 条目录/文件的内容和权限；另加一次系统锁屏音
测试，无麦克风访问。原厂配置、固件、校准均未上传。

6ed67fdf 已通过完整编译（49441602201），12 个功放状态机模式和 TDM/测试音
用例通过 ASan/UBSan。audio-system.bin SHA256 为
ebc93fb5b49115ef942851bc9edc1763fcc1cd9ae7f8665bcc88718ea0665f11，
包含本机音频服务配置。该候选尚未真正启动：首次辅助脚本重复 DSU demand
被 loader 拒绝；已修正 --from-loader 的重绑逻辑。随后 loader 重启确认返回
OKAY，但 USB 仅枚举不响应。需重新进入 Fastboot 后继续临时启动和听音验证。

## 实机进展：PCM 完成、中央缓存与 HAL 插件隔离

- device-audio-system-live-bootloader：显式测试音入队 28800 帧，包含
  稳定/尾静音在内的 288 个 PCM 周期全部完成，backlog/inflight/error=0，
  双功放重新待机，无保护停止；这不是系统提示音或物理听音的证明。
- device-audio-cache-live：RAM xpc/launchd.plist 中加回 audiomxd 和
  mediaremoted 后，audiomxd 打开 /dev/annibale-audio 并成功发出初始
  音量 ioctl。原厂其他 HAL 插件仍被扫描，BTAudio 缺服务重试 2881 行，
  尚无系统 PCM。该轮确认 Android/B 槽恢复。
- device-audio-hal-live：子进程挂载被拒绝。官方 bindfs 规则及本内核
  补丁确认只有专用 entitlement 或 PID 1 可以挂载。当前修正版改为
  PID 1 通过 exec 进入小助手，只读绑定单一 Annibale HAL 目录后再
  exec 原厂 launchd；保持原 init 的 PATH/HOME/TERM。助手已本地编译
  并 ad-hoc 签名验证，无 SDK 动态库依赖。

当前待验证包 audio-system-pid1.bin，SHA256
936246f519db60a42a84c030f6db424991b4e5f894a48215fb8d6ed559b95eb9。
内核仍是已完整编译的 6ed67fdf，关闭内核测试音，系统测试用 AudioQueue
低幅度短音及锁屏音。仍不可宣布铃声、控制中心或实际出声已修好。

## 启动交接已通过；剩余问题是系统空路由

device-audio-pid1-live 证明 PID 1 只读 HAL 挂载成功，但该准备镜像的
原厂 launchd 在 /sbin/launchd.ios，直接执行 /sbin/launchd 会回到 stage0。
助手已照原 init 规则优先 launchd.ios，仅 ENOENT 回退，并通过 5 项 ASan/UBSan
启动交接测试。device-audio-handoff-live 中挂载、原厂 launchd、audiomxd
均成功；AudioSession active=1/error=0，AudioQueue accepted=28800/28800，
锁屏音 1100 完成回调均正常。仍为 outputs=0、output-context devices=0，
没有系统 PCM。不可把 API 成功当作已出声。该轮恢复窗口后 ADB 已重新出现。

当前路由诊断包 audio-routes-diagnostic.bin，SHA256
10f9e6eea8c54ddabefedd4adf760a05b7660d10c07c9845031256656ab3d2eb。
开启已隔离插件环境下的 audiomxd 日志，采集实际机型，并间隔两次检查路由。
只读 loader 同时提取原始音频插件目录与配置以定位必要的路由组件。

## iPhone 15 Pro Max 音频兼容身份候选

device-audio-routes-live 的日志确认 ProductType=iPhone10,3、HWModelStr=D22AP。
VirtualAudio 的 RoutingSettingsFactory 报 Unknown product ID (16)，未创建有效
RoutingDatabase；Speaker HAL 端口本身已经 connected/routable。此处 16 是日志中的
内部产品编号，不能直接当成 MobileGestalt 的数值枚举。

按用户选择添加 audio_identity.c / build_audio_identity.py，兼容值为 iPhone16,2 /
D84AP，只注入 audiomxd 和 mg_test。覆盖 ProductType/HWModelStr 的字符串接口
及进程内 hw.machine/hw.model 查询，保留原 MGGetProductType 数值接口，避免猜测。
不改全局内核身份，不持久修改 DSU。

第一轮 device-iphone15promax-v1-usb 中 mg_test 和 audiomxd 出现异常退出，未证明
身份切换成功。v2 改为明确链接 libSystem/MobileGestalt/CoreFoundation 的符号，
移除构造函数中的数值机型查询并加入直接控制台诊断。v2 本地编译、arm64e ABI、
签名及 162 个原 RAM 文件检查通过；待实机验证，不能作为已修好版本。
临时包 audio-iphone15promax-v2.bin SHA256：
9d5a52e7d9735fb2135cb1a5275eeca9c657fbf48c8c588b7ca94a96edfeddd0。

v2 实机 device-iphone15promax-v2/050.log 已确认两个进程的兼容层构造成功；
mg_test 返回 ProductType=iPhone16,2、HWModelStr=D84AP，但原数值接口仍为
0x669eebc5，VirtualAudio 仍报 ProductID 16 和无 RoutingDatabase。因此字符串
切换已通过，数值识别尚未切换，系统声音仍未修复。两轮均通过 ADB 验证回到
Android、haotian、B 槽、boot_completed=1。正在只读核对本机 MobileGestalt 表。

v3 已完成机型识别实机验证：匹配 23G90 的官方 D84 设备树通过范围请求仅取回
约 70 KB，解析 /device-tree/product/product-id 后，与本机 MobileGestalt 表
对应得到 0xaf4ede83；使用已实测的 D22 product-id / 0x669eebc5 校验记录布局。
原始 Apple 数据全部留在本地。复现脚本 resolve_d84_identity.py；完整证据在
boot-test/audio-fix-20261214/stock-d84-device-tree/identity-evidence.json。

device-iphone15promax-v3-loader/050.log：ProductType=iPhone16,2，HWModelStr=D84AP，
MGGetProductType=0xaf4ede83；VirtualAudio ProductID 从 16 改为 41，已无上述
Unknown product / Invalid Product Type 错误。随后 DSPGraphConfig_Utilities.cpp:51
报 Could not construct，初始化未完成，输出仍为 0，AudioQueueStart=-66680。
这是已验证的机型兼容修改，尚未修复实际声音和控制中心音量。
v3 临时包 SHA256：a7d44f36a4b6f94f916b700be6221b5580a82b109f9af79e9aee09a2797a8812。
该轮完整日志取回，脚本确认 Android、haotian、B 槽、boot_completed=1 恢复成功。
汇总证据：boot-test/audio-fix-20261214/iphone15promax-device-result.json。

## DSP 初始化修复与设置机型显示

用户反馈“设置”仍显示 iPhone X 后，新增 marketing-name=iPhone 15 Pro Max，
修正 HWModelStr 混淆键，补齐 MGCopyAnswerWithError 接口，并把兼容库加入
Preferences。SpringBoard 曾参与 v4 测试，收敛版移除该注入，避免改变其功能选择。
现有 SpringBoard/Preferences 的 sb26 库保留；内核注入规则支持同一进程多个库。

原 loader 默认 D22 身份缺少 /product/audio 节点及 AcousticID，而本机 23G90
系统已有 AID8023 配置。音频进程和诊断进程的 AcousticID 兼容接口返回 8023，
其他进程不改该值。v4 解析了 27 个 DSPChainConfig，原先 DSPGraphConfig 的
空路径构建失败消失；系统 HAL 开始交付非零 PCM。三次完整播放/排空，最终
sent=done=1180，backlog/inflight/completion_error 均为 0，双功放正常待机。
完整日志 device-model-dsp-v4/kernel-full.log。恢复超时后 ADB 已另行确认
Android、haotian、B 槽、boot_completed=1。

v5 在音频进程内将缺失的 IODeviceTree:/product/audio 查询桥接到有效 product
entry，并为 acoustic-id 提供四字节 CFData；保留正常 IOKit 查询/所有权及非音频
进程行为。device-model-dsp-v5/050.log 已有 VA Init Status=0，route=1 Speaker，
系统输出上下文 1 个设备，AudioQueueStart=0，共创建 29 个 DSPChainConfig。
完整日志记录非零 PCM，最终 sent=done=1125，无 DMA 错误，双功放正常待机。
可选 EDT 属性仍有缺失诊断，未阻止插件初始化、路由或系统播放。

v6 将 acoustic-id 属性兼容进一步限定到实际桥接的非零 entry，保留 v5 路径。
设置和音频的临时人工验收包 model-dsp-v6-manual.bin，返回窗口 600 秒；
SHA256：0485fcfdcca5ad047698c676a84c13f89076f5f95401f7c117de3435119aaef7。
所有操作仍为临时启动，无分区刷写；Apple 配置、固件、校准不上传。

v6 人工验收包已临时启动。device-model-dsp-v6-manual/050.log 再次确认
marketing-name=iPhone 15 Pro Max、AcousticID=8023、VA Init Status=0，Speaker
输出及输出上下文均为 1，AudioQueueStart=0。采集会话 33367 继续运行到测试窗口
结束并执行 Android 恢复；此时设置实际页面、控制中心操作及听感等待用户反馈。
汇总 model-dsp-v6-device-result.json。v5 恢复超时后也已单独通过 ADB 确认启动完成。

## ArtworkTraits 与物理无声诊断候选（2026-12-15）

用户确认音量控制已恢复，扬声器仍无声，设置仍显示 X。新增 ArtworkTraits
及混淆键的 ArtworkDeviceProductDescription 覆盖，包含单独/批量查询，
不改屏幕几何字段；独立 artwork_probe 检查四种查询结果。兼容库和探针已
编译、签名，本地 RAM 原有 162 条内容/权限检查通过，尚未实机运行。

诊断内核 43ab9f01 / 49480344111 完整编译成功；12 个功放状态机模式、TDM
包和失败路径回归通过。haotian_audio_diag=1 只读采集播放时功放/PLL/ASP
状态及从固件元数据解析的 CLOCK_OK、ERROR、ABNORMAL_MUTE；另记录
保护处理后左右声道峰值，不保存音频样本，不增加增益或关闭保护。

本地包 artwork-silent-diagnostic.bin SHA256：
01c5d4cb5ad30d40da373a970581b6ebed2060f1bc139d1b086fcc5801ae890f。
启动前检查未发现 ADB；Fastboot 也为空。USB 仍枚举本机 Xiaomi 15 Pro，
adb reconnect 后未恢复调试接口，因此此次未执行重启、临时启动或分区刷写。
下一步待设备重新提供 ADB 或 Fastboot 后继续，不可宣布机型页面/实际出声修复。
汇总：boot-test/audio-fix-20261214/artwork-silent-diagnostic-result.json。

## v8 实机与下一轮短测试

用户再次进入 Fastboot 后，device-artwork-silent-v8-retry-bootloader 已成功
临时启动并取回完整日志。两颗功放初始化、暖机启停正常；VA Init Status=0，
明文及混淆 ArtworkTraits 查询均记录 ArtworkDeviceProductDescription =
iPhone 15 Pro Max (verified)。设置实际页面仍需用户验收。

完整日志明确标记首 256 KB 与末 1 MB 之间内容已丢弃；只能观察到
sound_test 的 wait begin，不能据此断言测试停住、未产生 PCM 或探针未执行。
本轮未保留 post-guard/播放寄存器和四项独立机型验证结果，物理无声原因仍未知。
已将探针移到短音之前，并准备 150 秒驱动测试音候选 artwork-v9-kernel-tone.bin，
SHA256 52acf844b2ff9e6d3bdc02edaec8986271f520e56c85d37860e77810c13ed7bb。

v8 恢复脚本超时后，ADB 已另行确认 Android/haotian/B 槽/boot_completed=1；
准备下一轮时 ADB 又消失，Fastboot 也未枚举。v9 尚未实际启动。
汇总：boot-test/audio-fix-20261214/artwork-v8-device-result.json。

更正：前述短音停住的初步判断已撤回，证据不足来自日志中段丢弃。
VA Init Status=0 的本轮保留证据是 050.log；完整日志中该行亦被裁去。
下一轮把独立探针与驱动测试音前移以保留证据。USB 短暂等待后仍无 ADB/Fastboot。
