# 完整合并包：CS35L43 音频 + 数据固化 + 显示/触控/电量/按键（2026-12-15）

本目录记录一次实机合包启动：内核取最新音频分支内核（`43ab9f0`，run `49480344111`，内核代码与
`ddb240f3` 相同），在本地打入本机 CS35L43 固件/校准，配合含音频服务与兼容身份的 RAM 盘、
可写 `userdata_gsi → darwin_var` 的 `dsu-persist-02` 加载器启动。`loader_return_after=0`，
**启动一次后保持在 iOS**（没有 `oem stop` / 重启，150 s 快照时仍为 `result: running`）。

## 本次启动结果（实机日志）

| 项目 | 日志证据 |
|---|---|
| 音频功放固件/校准 | `haudio: validated local bundle; full PM readback=0`；`T CS35L43 identity=0x35a42/0xa1; loading protection firmware`；`T/B HALO ready, calibration verified; TDM slot 0/1` |
| 功放播放 | `haudio: T/B AUDIO_PLAY state=0x2 transport=1 accepted=1`；`haudio: dual protected amplifiers playing` |
| 系统声音/PCM | `annibale: audio: the volume is 1.000: 0.0 dB under the loudest`；`daudio: PCM periods: slot 5 sent 52 done 50`、`slot 7 sent 103 done 100`、`slot 1 sent 151 done 150`、`slot 3 sent 201 done 200`；`stopped after 2.75 s (0 frames not taken)` |
| HAL 隔离 | `haotian-audio: HAL restricted to AnnibaleAudio.driver (read-only RAM mount)` |
| 音频兼容身份 | `annibale: audio identity: iPhone16,2 / D84AP / MG 0xaf4ede83 ready`；`artwork_probe` 四种查询均为 `ArtworkDeviceProductDescription=iPhone 15 Pro Max verified=1` |
| 用户数据固化 | `DATA-VOLUME-MODE: PERSISTENT APFS`；`PERSIST-MARKER: /private/var/db/.haotian-persist-boots = 4`（第 4 次持久启动） |
| 120 Hz 修复 | `HOST_MANUAL enabled ctl=0 intf=1 auto=00000001 vsync=00180031 posted_start_per_present=1` |
| 触控 | `haotian-syna: ready: S3910 1439x3199, max10; posting to annibale-touch` |
| 电量/电源 | `battery: BQ27Z561 SOC=100% V=4354 mV ...` 持续采样 |
| 按键 | `buttons: haotian GPIO6 bias ... 05 -> 00 (30uA)`、`readback verified; level=released` |
| 运行状态 | 150 s 快照 `result: running 0 0`，手机保持在 iOS，未自动返回、未重启 |

注意：以上是驱动/服务侧日志证据；扬声器实际听感、控制中心音量、设置页机型显示和实体按键交互
仍需人工在屏幕上确认。`darwin_nvram` 仍不存在（NVRAM/panic log 不落盘）。

## 构建与输入（全部可复现）

1. **内核**：CI artifact `49480344111`（`mach.development.bcm2837` SHA256 `1e237a59…`）。
   用 `haotian-port/audio/pack_kernel.py` 打入本地固件/校准，输出 `kernel-audio-packed`：
   - 固件 5 文件来自本机 ODM 分区的 `/firmware`（`odm_a` EROFS），SHA256 全部命中
     `pack_kernel.py` 的 `STOCK_SHA256`：wmfw `4209102f…`、T dsp1 `98633aff…`、B dsp1 `d5f56764…`、
     T delta-music `f7b08ec9…`、B delta-music `6ee5fe52…`；
   - 工厂校准来自本机 persist 分区的 `/audio/crus_calr.bin`（通过加载器只读 `oem partread persist`
     取回，并经 debugfs 核对），8 字节 `8f2300007b1f0000` → T=9103、B=8059（与 `crus_calr.txt` 一致）；
   - 固件包 69,152 字节，bundle SHA256 `7b32bab4cace011641c58ed77ca50bfd13c09bcc9163a8191f865d087106cf9e`；
     内核 SHA256 `e4e4478948798695f50440c9cd3c70d014047305d3838d6186921a50d6575a9a`。
2. **加载器**：`haotian-port/persist-var/loader`（`dsu-persist-02`，新增只读 `oem partread`）
   重装为 `Mu-haotian-dsu-persist.img`：SHA256 `f18ca580188facafc2a67e0e136b97aa5ff829b6b80aa5c3138982ad3e981859`。
3. **音频兼容二进制**（VM 上 clang-21 + iOS ld64 + `ldid -S -Cadhoc`，已确认 CodeDirectory
   `flags=0x2(adhoc)`、arm64e dylib）：
   - `audio_hal_mount`（static，SHA256 `fe1b293d…`）；
   - `libannibale-audio-identity.dylib`（arm64e，SHA256 `d3989cf8…`）；
   - `artwork_probe`（arm64e，SHA256 `a97c6b68…`）。
   `scripts/build_audio_identity_vm.py` 是 `build_audio_identity.py` 的 VM 适配版本。
4. **RAM 盘**：`scripts/prepare_combined_ramdisk.py` 以上次持久化 RAM 盘（含 `PERSIST-MARKER` /
   回退逻辑的 init）为源，经 `restore_audio_jobs.py` 从本机 iOS 26.6.2 23G90 原厂
   `launchd.plist` + `FeatureFlags/Domain/{AirPlay,CoreAudioServices,SoundAnalysis}.plist` 恢复
   `com.apple.audiomxd`（40 个 Mach service）和 `com.apple.mediaremoted`（4 个），更新缓存，
   加入 HAL 只读挂载 helper、identity/ArtworkTraits 注入和 probe；重建后逐项核对原有 162 条
   目录/文件内容与权限全部保留。输出 `ramdisk-combined.apfs`：
   6,430,720 字节，SHA256 `b82c4d1b4f4f863f8744c1990a078b0e925abfec1836a3b81d0cd7fa32ab6a7b`。
5. **载荷**：`scripts/build_combined_payload.py` 用 `xnuloader/mkpayload.py` 组装：
   31,590,664 字节，SHA256 `8e22d4a2a38dfd52813a86673cb8a8ef9b078639e4c42ce04d89a815a7ea9353`。
   `loader_return_after=0`（不自动返回）；`haotian_audio_play=1 annibale_speaker=1
   haotian_audio_pm_verify=0 haotian_audio_tone=0 haotian_audio_diag=0`；保留
   `haotiantouch=1`、`fb_host_manual=1 fb_host_ab=0 fb_haotian=1 fb_mode=120 fb_flip=2`、
   `battery=1 battery_readonly=1`、`buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1`；
   去掉 `dsu_ramvar=1`、`root_apfs=ufs_dsu_system ufs=2 ufs_native=0 bootcpu=1` 不变。

## 复现命令（VM 路径示例）

```sh
# 1. 取固件/校准并打包内核
python3 audio/pack_kernel.py mach.development.bcm2837 fw \
        --output kernel-audio-packed --manifest kernel-audio-packed.json

# 2. 编译并 ad-hoc 签名（见 scripts/build_audio_identity_vm.py 与 audio_hal_mount 的 clang 命令）
#    audio_hal_mount / libannibale-audio-identity.dylib / artwork_probe

# 3. 准备原厂 jobs 与 RAM 盘（原厂 launchd.plist、FeatureFlags Domain plist 从本机 23G90 根盘拷贝）
python3 prepare_combined_ramdisk.py

# 4. 组装载荷
python3 build_combined_payload.py

# 5. 刷入加载器并启动一次留在 iOS（不调用 oem stop / reboot）
fastboot -s <device-serial> boot Mu-haotian-dsu-persist.img
fastboot -s xnuloader oem dsu demand aefd51cae6dc43a4
fastboot -s xnuloader stage run-payload-combined.bin
fastboot -s xnuloader oem run
# 之后只做只读 oem log / get_staged 取快照；日志地址要等内核返回后才能取，所以留机时只能看 loader ring 快照
```

`evidence/20261215/` 保存：`payload-manifest.json`、`audio-ramdisk.json`、
`kernel-audio-packed.json`（含固件/校准哈希与 Mach-O slot 偏移）、`kernel-snapshot-selected.log`
（从 90 s 的 1.3 MB ring 快照中筛出的音频/持久化/显示/触控/电量/按键诊断行）。

## 未验证/边界

- 扬声器是否实际出声、音量键/电源键与设置页显示仍需用户现场确认；日志只证明固件加载、校准校验、
  功放启动、HAL 挂载、AudioReach PCM 完成和兼容身份查询通过。
- 手机当前保持在 iOS；没有刷写、擦除、改槽。`loader_return_after=0` 不会自动回 Android，
  需要返回时由用户重启或主机在 loader 可用时执行 `oem stop`/`reboot`。
- 音频固件/校准/Apple 根盘 plist 仅本地使用，未上传仓库（evidence 只记录哈希和脱敏后的日志行）。
