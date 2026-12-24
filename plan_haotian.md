# 小米 15 Pro（`haotian` / SM8750）iOS 26.6.2（`23G90`）完善移植方案

> **编制日期**：2026-12-24  
> **目标机型**：Xiaomi 15 Pro（`haotian` / `2410DPN6CC`，SM8750-AB，Adreno 830，**16 GB RAM**，Samsung UFS 4.0 `KLUFG4NHHB-F0G1` rev `1700`）  
> **技术路线**：延续本仓 `BootShim + XnuLoader + iola1999/hackios-xnu-kernel (k90-port) + iOS 26.6.2 (23G90)` 路线，以远端最新进展（`to-mid` 12-21 分支 `47a690ee`）为起点，吸收 `haotian-hakios` 硬件实证与上游 `k90-port`（`8df78e83`）最新能力。  
> **宿主环境**：Apple Silicon Mac（已直连 USB 手机（序號以 `HAOTIAN_SERIAL` 表示，不写入仓库），`/opt/homebrew/bin/{adb,fastboot,python3,dtc}` + `clang`/`clang++` 就绪；云编译走 GitHub Actions `kernel.yml`）。

---

## 一、实机基线与仓库现状核对（2026-12-24 实测）

### 1.1 目标真机实测状态（只读核验）

| 项目 | 实测值 | 注意事项 |
| :--- | :--- | :--- |
| ADB 序列号 / 机型 | `<HAOTIAN_SERIAL>` / `2410DPN6CC`（`haotian`） | USB 已直连 Mac |
| 当前系统与槽位 | `OS4.0.5.0.XOBCNXM`（Android 17），**当前槽位 `_a`** | 历史文档多基于 `_b`，本机实操以当前活动槽为准，绝不改槽 |
| 内存 / 存储 | `15,476,196 kB`（16 GB RAM）/ `SAMSUNG KLUFG4NHHB-F0G1` rev `1700` | 4096 B 扇区 |
| 面板 | `qcom,mdss_dsi_o2_42_02_0a_dsc_cmd`（`AV1547109RAJ5`，`Pc6`） | 1440×3200 CMD+DSC；常规亮度上限 `0x1554` |
| Root / BL 状态 | KernelSU root 可用（`uid=0`, `u:r:ksu:s0`） | `getprop` 显示 `flash.locked=1 / VB=green`（多为 KSU/模块伪装，进入 Fastboot 后以 `fastboot getvar unlocked` 实测为准） |
| 本机固件路径（已核实存在） | `/odm/firmware/`、`/mnt/vendor/persist/audio/crus_calr.bin`、`/vendor/firmware_mnt/image/peach/{amss20.bin,bd_o2.elf,regdb_xiaomi.bin,...}`、`/vendor/bt_firmware/image/{gngbtfw20.mbn,gngbtnv20.*}`、`/vendor/etc/sensors`、`/odm/etc/sensors`、`/mnt/vendor/persist/sensors` | 均仅在手机端，Mac 本地尚未提取；提取后仅放 `.tmp/`（不提交 Git） |

### 1.2 仓库基线校准（为何先切到 `47a690ee`）

原仓库 `main`（`12f0edf6`，12-16）落后远端 `to-mid/haotian-ios26-port` 的线性分支 `codex/haotian-wifi-bhie-split-20261221`（`47a690ee`，12-21）**13 个提交**（当前本地已检出到分支 `work/ios26-stabilize`）：

| 子系统 | `47a690ee` 已完成的源码与主机测试 | 当前状态（四级口径） |
| :--- | :--- | :--- |
| **自动重启** | 证伪旧看门狗结论；定位到 loader 中 K90 保护未覆盖 `platform_haotian`（误轮询 EFI 充电服务、异常直接 PSCI 复位），产出 `dsu-batt-ab-02` 隔离策略（`ROOTCAUSE-20261217.md`） | `主机测试` → 待上机 |
| **扬声器无声** | Android root 播放态抓寄存器定位 `DACPCM1_INPUT (0x4c00)` 应为 `0x36 (DSP_TX5)` 而非 `0x32 (DSP_TX1)`，已修源码并过主机模型测试（`3c42d343`） | `主机测试` → 待上机 |
| **PEACH Wi-Fi 7** | 实机验证 BHIe 跳过 512 KiB SBL 在 **575 ms 进入 AMSS**（`8322e2ed`）；修复事件环未 4096 字节对齐并加 `pcie_ipcr64=1`（`47a690ee`）；确认本机用 `amss20.bin` + `bd_o2.elf` + `regdb_xiaomi.bin` | `实机日誌（进 AMSS）` + `主机测试（环对齐/IPCR64）` → 待上机 |
| **系统服务（音乐/相册/拖放）** | `haotian-port/launchd-jobs/` 实现从本机 23G90 原厂 `launchd.plist` 补齐按需服务与 `ReportCrash` | `主机测试` → 待上机 |
| **WCN7860 蓝牙** | `haotian-port/bluetooth/apply_kernel.py` 适配 `gngbtfw20.mbn` + `gngbtnv20.*`、ELF 整包下发与 3 Mbaud 切速 | `主机测试` → 待上机 |
| **振动防护** | `haotian-port/haptics/apply_kernel.py` 在 `fb_haotian=1` 时关闭 K90 PMIH010X 空升压电路 | `主机测试` → 待上机 |
| **传感器** | 已定位缺 `<4 GiB` 12 MB `lowdma`（开启 `pcie=10` 即可满足）与本机传感器配置文件 | 原因明确 → 待打包验证 |

---

## 二、不可违反的红线与安全规范

1. **手机与闪存安全**
   - Phase 0–3 **只允许 `fastboot boot` 临时内存启动**，禁止执行 `fastboot flash`、`erase`、`set_active`、分区修改，以及 loader 的 `oem flash_boot`、`oem logwrite`、`oem android`、`oem dsu patch`。
   - `oem dsu varzero` / `varpatch`、`provision_var.py` 会清空 iOS 数据卷，仅在用户明确确认后执行；Android `userdata`（478 GB）无全量备份，任何触碰 GPT 的操作必须先备份并获明确授权。
2. **硬件保护红线（源自 `haotian-port/ANDROID-DRIVERS-20261217.md`）**
   - 保留 `battery_readonly=1`（绝不向 ADSP 写 K90 7040 mAh 充电限值表）。
   - `fb_haotian=1` 下亮度不得超过常规上限 `0x1554`（未给 HL7603 升压 3850 mV 强拉高亮会过热/加速老化）。
   - 显式固定 `torch_ma=100`（原厂上限 100 mA）与 `cam=0`（防 K90 相机错序上电）。
   - **严禁启用** K90 冲突参数：`touchscreen=`（误驱 NFC GPIO40–43）、`sensors_hw_i2c=` / `sensors_probe=` / `sensors_scan=`（误翻 Wi-Fi 使能 GPIO16）、`modem=`（缺 QTEE 授权会导致基带崩溃）。
   - 不碰安全世界保留引脚 GPIO36–39 / 48–51 / 74；暂不测录音（K90 麦克风路径误动卫星天线切换 GPIO182）。
   - 音频测试不绕过 HALO 保护、不调高增益，首次出声把音量调最低且人在场，异常立即 `oem stop`；Wi-Fi/BT 共享电源轨 S5F 不得低于 `876 mV`。
3. **公开仓库合规**
   - 严禁提交 Apple 二进制/系统文件（IPSW、`launchd.plist`、FeatureFlags、dyld cache）、厂商固件、本机出厂校准（`crus_calr.bin` / `persist/sensors`）、设备序號/MAC/Token/载荷。所有本地提取物与构建产物放在 `.tmp/`（已 `.gitignore`）。
   - 结论严格按四级口径：`主機測試` → `已編譯` → `實機日誌` → `用戶確認`。同一实机测试失败两次且无新证据时立即停手，输出日志与两个候选原因。

---

## 三、分阶段实施计划（Phase 0 ~ Phase 4）

### Phase 0：Mac 环境收口、硬件安全补丁与私有固件本地提取（预计 1–2 天，不刷机）

#### 步骤 0.1：清理并确认本地工作分支
- 当前分支 `work/ios26-stabilize` 已指向 `to-mid` 的 `47a690ee`。
- 清理因旧 `.gitattributes` 产生的 5 个 CRLF 噪声文件：
  ```sh
  git checkout -- haotian-port/
  git status -s
  ```

#### 步骤 0.2：让上机脚本适配 Mac（对应 `AGENTS.md` 任务 A3）
- 改造以下写死 Windows/VM 路径的脚本，改用环境变量 `HAOTIAN_ROOT`、`ADB`、`FASTBOOT`、`HAOTIAN_WORK`（缺省从 `PATH` 和仓库根目录推导）：
  - `haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py`
  - `haotian-port/autoreboot-fix-20261215/scripts/run_ab_matrix.py`
  - `haotian-port/autoreboot-fix-20261215/scripts/build_ab_variants.py`
  - `haotian-port/paniclog/read_part.py`
- 验收：4 个脚本在 Mac 上 `python3 <script> --help` 均退出码 0，代码中无残留 `C:/`、`D:/`、`/home/tomid` 硬编码。

#### 步骤 0.3：补齐硬件安全保护补丁与自测（对应 `AGENTS.md` 任务 A5）
1. **新建内核覆盖 `haotian-port/display-safety/`**（仅在 `fb_haotian=1` 生效，K90 保持原样）：
   - `apply_kernel.py` 同时变换 `xnu/files` 与 `xnu-src/xnu-12377.121.6` 下的：
     - `iokit/Kernel/MiniFramebufferDCS.inc`：`fb_haotian=1` 时将 `DCS_PANEL_MIN/MAX` 动态限定为 `0x0fu .. 0x1554u`（保留 `0` 作为息屏请求，兼容 `display-lock`）。
     - `iokit/Kernel/MiniAppleARMBacklight.cpp`：`fb_haotian=1` 时将 `kBLValueMin/Max` 全部 6 处引用切到 `0x0fu .. 0x1554u`。
   - `test_safety.py`：用 `clang++ -Wall -Wextra -Werror -fsanitize=address,undefined` 在主机上编译并测试 `fb_haotian=0`（保持 `5..0x1a5e`）与 `fb_haotian=1`（强制夹紧到 `0x0f..0x1554` 且放行 `0`），把上限改回 `0x1a5e` 时断言必须失败。
   - 在 `.github/workflows/kernel.yml` 的 `display-lock` 步骤之后加入 `display-safety/apply_kernel.py` 与 `display-safety/test_safety.py`。
2. **加固 `haotian-port/persist-var/scripts/build_payload.py`**：
   - 默认 `cmdline` 增加 `torch_ma=100 cam=0`。
   - `mkpayload.py` 参数增加 `--forbid-cmd touchscreen`、`--forbid-cmd sensors_hw_i2c`、`--forbid-cmd sensors_probe`、`--forbid-cmd sensors_scan`、`--forbid-cmd modem`，并在启用 `battery=1` 时强制要求 `battery_readonly=1`。
   - 新增 `--audio-tone` / `--audio-diag` 开关（供 Phase 1.2 听音与诊断切换）及 `--battery 0|1` 开关（供取证保活）。

#### 步骤 0.4：在 Mac 上提取本机私有固件与只读输入（全只读，存 `.tmp/local-inputs/`）
按目录分类提取并计算 SHA-256 记录到本地清单 `.tmp/local-inputs/MANIFEST.sha256`（不提交 Git）：

1. **CS35L43 音频固件 5 件套 + 本机出厂校准** → `.tmp/local-inputs/audio-fw/`：
   ```sh
   mkdir -p .tmp/local-inputs/{audio-fw,wifi-bt-fw,sensors,fdt,stock-ios26,work}
   # 从 /odm/firmware 提取 5 个 CS35L43 固件，并核对 SHA256 命中 pack_kernel.py 的 STOCK_SHA256
   for f in cs35l43-dsp1-spk-prot.wmfw T-cs35l43-dsp1-spk-prot.bin B-cs35l43-dsp1-spk-prot.bin \
            T-cs35l43-delta-music-spk-prot.bin B-cs35l43-delta-music-spk-prot.bin; do
     adb -s "$HAOTIAN_SERIAL" shell "su -c 'cat /odm/firmware/$f'" > ".tmp/local-inputs/audio-fw/$f"
   done
   adb -s "$HAOTIAN_SERIAL" shell "su -c 'cat /mnt/vendor/persist/audio/crus_calr.bin'" > .tmp/local-inputs/audio-fw/crus_calr.bin
   python3 haotian-port/audio/inspect_firmware.py .tmp/local-inputs/audio-fw
   ```
2. **PEACH Wi-Fi + WCN7860 蓝牙固件** → `.tmp/local-inputs/wifi-bt-fw/`：
   - 先在 Android 上确认本机实际加载的 BDF/监管/主固件日志（`ANDROID-DRIVERS-20261217.md` 第 6 节）：
     ```sh
     adb -s "$HAOTIAN_SERIAL" shell "su -c 'dmesg | grep -iE \"cnss|peach|bd_o2|regdb|amss\" | head -n 40'"
     ```
   - 从 `/vendor/firmware_mnt/image/peach/` 提取：`amss20.bin`、`tmel_peach_20.elf`、`phy_ucode20.elf`、`aux_ucode20.elf`、`qdss_trace_config_v2.cfg`，以及 `bd_o2.elf`（存为 `bdwlan.elf`）、`regdb_xiaomi.bin`（存为 `regdb.bin`）。
   - 从 `/vendor/bt_firmware/image/` 提取：`gngbtfw20.mbn` 及对应板号的 `gngbtnv20.*`（含 `gngbtnv20.bin`）。
   - 用 `haotian-port/wifi-peach-20261215/preflight.py` 校验目录完整性。
3. **本机传感器配置与设备树备份** → `.tmp/local-inputs/sensors/` & `.tmp/local-inputs/fdt/`：
   - 打包拉取 `/vendor/etc/sensors`、`/odm/etc/sensors`、`/mnt/vendor/persist/sensors`（后续放进 `/private/var/annibale/{vendor,odm,persist}/`）。
   - 只读导出 `/sys/firmware/fdt` → `.tmp/local-inputs/fdt/live.dtb` 并用 `dtc -I dtb -O dts` 反编译留存对账。
4. **盘点其余非仓库必需输入（对应 `AGENTS.md` 第 5 节）**：
   - 核查手机上是否已安装 iOS 26.6.2 (`23G90`) DSU（检查 `/data/gsi/` 或 `lpdump` 是否存在 `system_gsi` + `userdata_gsi`）；
   - 确认以下 4 项来源路径并校验 SHA-256：
     - `Mu-haotian-dsu-batt-ab-02.img`（含 `dsu-batt-ab-02` loader，或由 `haotian-port/persist-var/loader/` + `build_loader_image.py` 基于已有 `Mu-haotian-dsu-persist.img` 重新打包）；
     - `ramdisk-combined.apfs`（SHA256 `b82c4d1b...`）与 `bootstrap.apfs`（SHA256 `4bf011b5...`）；
     - `mkapfs.py`（来自 `iola1999/hackios-xnu-userland/tools/apfs/`）；
     - `23G90` 原厂 `/System/Library/xpc/launchd.plist` 与 `/System/Library/FeatureFlags/Domain/`（可通过步骤 0.5 的唯读提取工具直接从手机 DSU 取出，或从自备 IPSW 提取）。

#### 步骤 0.5：编写 DSU / 数据卷唯读提取工具（对应 `AGENTS.md` 任务 A4）
- 基于 `tools/apfs_reader.py` 的 `Container(path, image=obj)` 接口与 `haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py` 的命令白名单模式，新增 `tools/read_dsu_apfs.py`：
  - 支持 `--volume system`（走 `oem dsu read OFFSET LENGTH`）与 `--volume var`（走 `oem dsu varread OFFSET LENGTH`），4 KiB 对齐、单次 ≤ 4 MiB + `get_staged`；
  - 用途：1）无须重下 IPSW 即可取出本机 `23G90` 原厂 `launchd.plist` 与 `FeatureFlags/Domain/`；2）后续若 App 崩溃，直接取出 `/private/var/mobile/Library/Logs/CrashReporter/*.ips`。

#### 步骤 0.6：主机自测全绿 + 触发云端内核编译与打包（对应 `AGENTS.md` 任务 A6）
1. **在 Mac 跑全套主机测试**（不需手机与固件）：
   ```sh
   for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
            wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
            persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
            persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
            audio/test_audio_mount audio/test_serial display-lock/test_preferences; do
     python3 "haotian-port/$t.py" || echo "FAIL: $t"
   done
   ```
   并对本地 `.tmp/work/kernel`（`3a77e8eb`）运行全部 `apply_kernel.py` + `clang`/`clang++` ASan/UBSan 校验（含 `display-safety/test_safety.py`、`test_boot_split.py`、`test_mhi_layout.py`、`bluetooth/test_apply_kernel.py`、`haptics/test_apply_kernel.py`）。
2. **推送分支并触发 GitHub Actions 云编内核**（`wifi=yes`）：
   ```sh
   git push -u origin work/ios26-stabilize
   gh workflow run kernel.yml --ref work/ios26-stabilize -f wifi=yes
   gh run watch <RUN_ID> && gh run download <RUN_ID> -D .tmp/local-inputs/kernel-ci
   shasum -a 256 -c .tmp/local-inputs/kernel-ci/kernel.sha256
   ```
3. **本地打入 CS35L43 固件与校准**：
   ```sh
   python3 haotian-port/audio/pack_kernel.py \
     .tmp/local-inputs/kernel-ci/mach.development.bcm2837 \
     .tmp/local-inputs/audio-fw \
     --output .tmp/local-inputs/work/kernel-packed \
     --manifest .tmp/local-inputs/work/kernel-packed.json
   ```

---

### Phase 1：4 项准成品逐一上机验收（预计 3–5 天，每次只改一个变量）

> 每次上机记录映像、内核、RAM 盘、载荷的 SHA-256 前 8 码，证据落盘 `haotian-port/<主题>/evidence/<日期>/`。

#### Phase 1.1：稳定性闭环（解决 2–7 分钟自动重启）
1. **构建基线载荷**（不开 Wi-Fi / 音频，**`--return-after 0`**）：
   ```sh
   python3 haotian-port/persist-var/scripts/build_payload.py \
     --workdir .tmp/local-inputs/work --no-verify-inputs \
     --mkpayload haotian-port/persist-var/loader/mkpayload.py \
     --loader-version dsu-batt-ab-02 \
     --kernel .tmp/local-inputs/work/kernel-packed \
     --ramdisk .tmp/local-inputs/work/ramdisk-combined.apfs \
     --return-after 0 --output .tmp/local-inputs/work/payload-b1.bin
   ```
2. **运行 900 秒监控**（使用 `Mu-haotian-dsu-batt-ab-02.img`，默认已禁用 EFI 充电轮询并开启异常保留 USB）：
   ```sh
   HAOTIAN_SERIAL=<HAOTIAN_SERIAL> python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
     --image .tmp/local-inputs/work/Mu-haotian-dsu-batt-ab-02.img \
     --payload .tmp/local-inputs/work/payload-b1.bin \
     --loader-version dsu-batt-ab-02 --seconds 900 \
     --out .tmp/local-inputs/work/b1-run1
   ```
3. **判定与分支处置**（按 `ROOTCAUSE-20261217.md` 第 4 节）：
   - **通过标准**：连续 **2 次运行 ≥ 900 秒不掉线**，重启后无损回 Android。
   - **若掉线**：先采集 PMIC 复位记录（`ANDROID-DRIVERS-20261217.md` 第 5 节），再查 `after-*.log` 中 `UEFI EXCEPTION elr/esr/far`；若 `run_ab_matrix.py --variants gauge-only gauge-loader loader-only none` 证实仅内核采样组掉线，将 GPIO52/53（与电荷泵 `0x6e` / 升压 `0x77` 共线）改为非阻塞/ADSP `BATTMGR_OP_BAT_INFO` 读取。

#### Phase 1.2：系统服务恢复 → 音乐、相册、拖放与传感器
1. **用 `launchd-jobs` 重建 RAM 盘**（纳入按需系统服务 + `ReportCrash`）：
   ```sh
   python3 haotian-port/launchd-jobs/build_ramdisk.py \
     --ramdisk .tmp/local-inputs/work/ramdisk-combined.apfs \
     --stock-cache .tmp/local-inputs/stock-ios26/launchd.plist \
     --features .tmp/local-inputs/stock-ios26/Domain \
     --mkapfs .tmp/local-inputs/mkapfs.py \
     --output .tmp/local-inputs/work/ramdisk-services.apfs
   ```
2. **上机验证**：开机等 2 分钟，依次打开**音乐、相册、电话**，并复测**桌面图标拖动、备忘录绘图、系统截图**。
3. **若仍崩溃**：用 `tools/read_dsu_apfs.py --volume var` 取出 `/private/var/mobile/Library/Logs/CrashReporter/{Music,MobileSlideShow}-*.ips`，按崩溃堆栈精准修复，不盲目加服务。

#### Phase 1.3：扬声器物理出声验收（CS35L43 `DSP_TX5 = 0x36`）
1. **先跑 0.6 秒低音量测试音 + 诊断**：用 `build_payload.py --audio --audio-tone --audio-diag` 组装载荷（确保已合入 `3c42d343` 的 `DACPCM1_INPUT = 0x36`），用户将音量调至最低并在场。
2. **检查双声道与日志**：观察顶部/底部两颗功放的 `AUDIO_IN_MAX`、`CLOCK_OK=1`、`ERROR=0` 与物理听感；有爆音/发烫立刻 `fastboot -s xnuloader oem stop`。
3. **切换日常系统播放**：关闭 `--audio-tone`，实测系统锁屏音、铃声、音乐播放与控制中心音量滑动，双喇叭分别确认发声后标为 `用戶確認`。

#### Phase 1.4：PEACH Wi-Fi 7 上网闭环 + 传感器激活
1. **打包带 PEACH 固件的 RAM 盘**（复用 `ramdisk-services.apfs`，绝不省略系统服务以免缺 `configd`）：
   ```sh
   python3 haotian-port/launchd-jobs/build_ramdisk.py \
     --ramdisk .tmp/local-inputs/work/ramdisk-combined.apfs \
     --stock-cache .tmp/local-inputs/stock-ios26/launchd.plist \
     --features .tmp/local-inputs/stock-ios26/Domain \
     --fw-dir .tmp/local-inputs/wifi-bt-fw \
     --cmdline "pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1 fb_haotian=1" \
     --mkapfs .tmp/local-inputs/mkapfs.py \
     --output .tmp/local-inputs/work/ramdisk-wifi.apfs
   ```
2. **两轮变量隔离实机测试**（严格按 `HAOTIAN-MHI-20261221.md`）：
   - **轮次 A**（仅验证 4096 环对齐）：`build_payload.py --wifi ...`（默认 IPCR 16），核对日志中 BHIe 575 ms 进 AMSS、MHI 事件环基址 4096 对齐、QMI `FW_READY`。
   - **轮次 B**（验证原厂 64 深度）：加 `pcie_ipcr64=1`，验证网卡注册、2.4/5 GHz 双频扫描、在 iOS 设置中连接 Wi-Fi 并用 Safari 打开网页。
   - **排障预案**：若关联后出现 `TCL0`/`CE4`/RX 停滞，对照同芯片 `UniXNU-xuanyuan` 根治项（`.supports_shadow_regs=false`、CNSS QMI flags、`MRRS=512B`、`dp_rx` 空指针与 D-Cache 防护）或回移上游 `k90-port` `ec1eecce` 修复。
3. **顺带验证传感器**：在 `pcie=10`（loader 自动分配 `<4 GiB` `lowdma`）就绪的前提下，将 `.tmp/local-inputs/sensors/{vendor,odm,persist}` 写入持久 `/private/var/annibale/` 对应目录，确认 `sensors-ssc` 不再返回 `count=0`（加速度计/自动旋转/光线/接近生效）。

---

### Phase 2：蓝牙、原生身份 `v57` 与振动马达（预计 1–2 周）

1. **WCN7860 蓝牙（分两步）**：
   - **内核扫描（`bt=3`）**：在 Phase 1.4 载荷上加 `--bt 3`（确认 `fw/` 内含 `gngbtfw20.mbn` 与 `gngbtnv20.*`），验收日志出现 `bt: done: … LE devices in 10 s`。
   - **系统蓝牙（`bt=4`）**：对照上游 `package.py` 的 `BLUETOOTH=1` 补齐 `bluetool` 等用户态部件进 RAM 盘，在 iOS 设置中实测蓝牙扫描、耳机/键鼠配对。
2. **原生身份 `v57` 单变量对照**：
   - 单独测试去掉 `--forbid-entry identity` 并启用 `identity=v57`（对齐 23G90 的 V57AP 系统盘），验证是否消除 “Misconfigured Device” 弹窗与图标/状态栏错配，并同步观察音频路由表现。
3. **触控拖曳/绘图复测**：
   - 若 Phase 1.2 补齐系统服务后仍有拖曳或绘图问题，再开启 `haotian_input_trace=1` 抓轨迹日志定位，不提前修改触控解码。
4. **CS40L26A 线性马达（可选，独立方案）**：
   - 参考 `haotian-hakios` 实证（I2C `0x43`，130 Hz/200 ms 无破音共振与软关断，证据 H-134..H-137），写独立设计方案经确认后再接入。

---

### Phase 3：同步上游 `k90-port` 最新基线（`3a77e8eb` → `8df78e83`，预计 1–2 周）

> **前提**：Phase 1–2 全部在固定基线 `3a77e8eb` 上完成实机验收，避免“硬件排障”与“上游 rebase 冲突”耦合。

按模块将 `haotian-port/*/apply_kernel.py` rebase 到 `iola1999/hackios-xnu-kernel` 最新 `k90-port`（`8df78e83`，12-23），并在每步后跑通全部主机 ASan/UBSan 回归：

| 升级收益 | 对应上游提交 | haotian 重点核对项 |
| :--- | :--- | :--- |
| **4 KiB 长 boot-args + 内核默认特性表** | `5982e6ed`、`aec1d45d` | 同步升级 `persist-var/loader/` 传参字段长度，解除 cmdline 截断风险 |
| **熄屏整机深度睡眠 + 帧对齐空闲省电** | `c6f00d46`、`8df78e83` | 核对 `fb_host_manual`、Synaptics 30 ms 息屏轮询（`f29b7683`）、Wi-Fi/BT 共享电源轨（S5F ≥ 876 mV）休眠恢复 |
| **Wi-Fi 省电 + AWDL AirDrop + RX 停滞修复** | `4c88b015`、`c9665805`、`ec1eecce` | 保留 PEACH `0x110e`、BHIe 跳过 SBL、MHI 环 4096 对齐与 IPCR64 |
| **蓝牙 ROM 恢复 + 3 Mbaud 音频稳定** | `9ff16cf3`、`1c76ff28` | 保留 `haotian-port/bluetooth/` 的 `gngbt*` ELF 下发逻辑 |
| **软件锁屏密码 + Keybag + Keychain Class 10** | `57db353d`、`a542e38c` | 配合持久 `/private/var` 验证重启后锁屏与钥匙串持久化 |
| **6 轴 SPU 运动传感器 + Iris AVC 硬编 + OpenGL ES/AIR 修复** | `f0ace833`、`f3f0e7bf`、`80ace494`..`e39199a5` | 同步更新用户态 `libannibaleair.dylib` 与 `root.apfs` |
| **蜂窝基带 IPA 5.5 / VoNR / GNSS（最后单独评估）** | `9568597e`..`edd11d44` | 需先解决 haotian QTEE 授权与调制解调器兼容，未定案前保持 `modem=0` |

---

### Phase 4：持久化双系统安装（最终阶段，不可逆操作）

- **过渡期**：继续用 `fastboot boot` + DSU `userdata_gsi`（2 GiB）零风险运行。
- **正式分区前置条件**（缺一不可）：
  1. Phase 1–3 核心功能（防重启 ≥ 900 s、声音、Wi-Fi、蓝牙、系统 App、深度睡眠）全部达到 `用戶確認`；
  2. 用户已完整备份 `userdata`（478 GB）个人数据及原厂 `boot_a/b`、`vendor_boot_a/b`、主备 GPT 并校验 SHA-256；
  3. 用户明确书面同意执行不可逆分区。
- **执行方案**（参照 `haotian-port/stage2-plan.md`）：
  - 在同一 Android root 会话内在线缩容 `/data` 并划分：`darwin`（16 GiB 三容器直读）+ `darwin_var`（建议 100–200 GiB）+ **`darwin_nvram`（32 MiB，同时恢复 NVRAM 与 panic 落盘能力）**；
  - 将 iOS 独立引导镜像写入与当前 Android 活动槽（`_a`）相对的闲置槽（`_b`），保留双槽无损回退路径。

---

## 四、验收里程碑总表

| 阶段 | 核心交付 | 验收门槛 |
| :--- | :--- | :--- |
| **Phase 0** | `work/ios26-stabilize` + Mac 脚本 + `display-safety`（`0x0f..0x1554`）+ 本机私有固件包 + `kernel-packed` | 全部主机测试全绿、Actions `wifi=yes` 全绿、`pack_kernel.py` 与 `preflight.py` 全过 |
| **Phase 1.1** | 稳定性闭环 | `dsu-batt-ab-02` 连续 2 次运行 **≥ 900 秒**不掉线 |
| **Phase 1.2** | 系统服务与 App | 音乐、相册、电话可正常打开（或拿到 `.ips`）；图标拖动/绘图/截图复测完成 |
| **Phase 1.3** | 双喇叭外放 | `DSP_TX5=0x36` 双扬声器均经用户确认物理出声，无保护告警 |
| **Phase 1.4** | Wi-Fi 7 与传感器 | 设置中连上 2.4/5 GHz Wi-Fi 并用 Safari 打开网页；ADSP 传感器不再全 0 |
| **Phase 2** | 蓝牙 / `v57` / 马达 | `bt=3` BLE 扫描通过 → `bt=4` 系统蓝牙可用；`v57` 对照完成 |
| **Phase 3** | 上游 `k90-port` (`8df78e83`) 升级 | 熄屏深度睡眠、AWDL AirDrop、锁屏密码、Iris 编码在 haotian 回归通过 |
| **Phase 4** | 持久化双系统 | 完整备份后划出 `darwin`/`darwin_var`/`darwin_nvram`，双槽切换稳定 |
