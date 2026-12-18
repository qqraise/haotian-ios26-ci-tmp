# 自动重启修复：120 Hz 与电池驱动组合触发的隔离验证

> **2026-12-17 更正**：下文「看门狗硬件复位」的结论证据不足，且发现 K90 保护在 haotian 上失效。以 [ROOTCAUSE-20261217.md](ROOTCAUSE-20261217.md) 为准；修复尚未上机。

**目标**：修掉 iOS 启动约 3–5 分钟后静默重启回 Android 的问题，**不靠常亮/常唤醒**。
`keepawake.m` 只是曾经用来确认「熄屏不触发」的诊断注入，不是正式方案，也不进入任何候选载荷。

## 1. 已排除的原因

| 假设 | 证据 |
|---|---|
| loader 返回超时 | `loader_return_after=0` 是「不设返回时限」，不是超时；多次存活 186–336 s 不等 |
| 电量/充电不足 | Android `persist.sys.boot.reason.history` 一律 `bootloader,...`；电量采样正常 |
| 系统睡眠被禁用 | 内核 `gSleepDisabledFlag = 1`，睡眠路径不参与 |
| 单纯熄屏/自动锁屏 | 336 s 存活样本内 6 次熄屏未复位；最终复位发生在电源键唤醒/亮屏约 70 ms 后 |
| sleepd XPC 服务缺失 | stub 已让 SpringBoard 的 `sleepd.sleepserver invalidated` 从 1742 条降到 0，重启依旧 |
| 内核心跳停 50 s 被判 HUNG | 1 秒轮询显示心跳到掉线前 ~16 s 仍活跃，日志无 `THE KERNEL HUNG` |

掉线前共同现象：`[Backlight] Setting minimum brightness level: 0.000000`、
`[IdleTimer] attention client ... cannot reset`、`[TouchEvents] canceling paths ... locked`，
随后 1–10 s 静默复位，无 panic / watchdog 超时文本。

## 2. 用户给出的关键复现线索

> 在修 120 Hz 和电池同时驱动会触发重启，单独工作不触发。

即 `fb_host_manual=1`（120 Hz 修复）与 `battery=1`（电池驱动）**同时启用**才复位，
关掉任意一个都不复位。这把范围从「整个用户态 / 睡眠子系统」缩小到两个内核驱动的运行时交互。

### 电源驱动来源（已核对）

`annibale_battery.c` 基本原样来自 K90 / annibale / SM8750 内核，含 BQ27Z561 位操作 I2C
（QUP1 SE5，SDA=GPIO52、SCL=GPIO53）、pmic_glink / MCA 充电查询、QBG 回退、K90 充电策略。
`haotian-port/driver-bringup/apply_kernel.py` 只做 `battery=1 battery_readonly=1` 的**只读采样封装**：
不写充电限制、不走 QBG / SPMI 回退、把 `spmi_probe()` 包在 `if (!haotian_battery_readonly)` 里。

注意 `annibale_battery_init()` 里 `annibale_ipa_init()`、`annibale_modem_init()`、
`AnnibaleSMCStart()`、`AnnibaleBatteryStart()` 都在解析 `battery=` **之前**无条件调用；
`battery_trace_boot()` 没有 `battery_trace=1` 时是空操作。
所以 `battery=0` 与 `battery=1` 之间唯一的运行时差异就是 **`battery_thread`**。

### 两个驱动的时序特征

- `fb_host_manual=1`（`display-host-manual/haotian_host_manual.inc`）：presenter 每次提交缓冲
  写 `FLIP_CTL_START`，120 Hz ⇒ 8.33 ms 一帧；`haotian_host_manual_note()` 挂在 flip 路径上，
  每 2 s 打一次 `HOST_MANUAL present_window`。
- `battery_thread`：映射 TLMM `0x0f134000`（GPIO52/53）与 DWC3 `0x0a60c000`；每 5 s 采样，
  `sample()` 用 GPIO 位操作 I2C 读 8 个寄存器；`wr()` 带 `dsb sy`，
  `pause_bus()` / `delay_for_interval()` 是**忙等**，`clock_high()` 最长 10000×5 µs = 50 ms 忙等，
  `bus_reinit()` 还有 100 ms 忙等。

因此最可能的共享冲突是**CPU/中断时序**：bit-bang I2C 的忙等窗口与 8.33 ms 帧提交窗口争抢，
或 TLMM / SPMI 通道被抢占；而不是充电策略（只读封装不写 PMIC）。静态分析不能定案，
必须读回复位瞬间的内核栈。

## 3. 实证方案（不耗电、不改槽、不刷写）

新诊断内核把 panic 文本落到 `rawdump` 分区前 2 MiB（Android 启动不会覆盖），
诊断加载器 `dsu-diag-03` 允许该范围的写；复位后 `oem partread rawdump 0 <len>` 读回栈文本。

三个载荷共用**同一个内核、同一个 ramdisk、同一个 bootstrap**，只有 cmdline 不同：

| 变体 | `fb_host_manual` | `battery` | 用途 |
|---|---|---|---|
| `ab-both` | 1 | 1 | 复现 |
| `ab-nomanual` | 0 | 1 | 关 120 Hz 修复 |
| `ab-nobatt` | 1 | 0 | 关电池采样线程 |

产物（本机 `.tmp/autolock/`，VM `~/haotian-tests/20261215-autolock/`）：

- `kernel-rawdump-packed` SHA256 `c47352568534f3bab0bb7710e3a2cc8febbba85e6f6aed77acafaf250b9078b6`
  （CI run `49556410709`，panic → `rawdump`，本地打入 CS35L43 固件与校准）
- `run-payload-ab-both.bin` `14567e91171f2c69ea46be7c558e82295bb96ffa01e400d7ace593909f9dafdf`
- `run-payload-ab-nomanual.bin` `13b4211af7f7750090f2fe9d0edcca93726b2375fceb8a2ee272515433a563f8`
- `run-payload-ab-nobatt.bin` `32005ade54fb9a9302bec27781a582ab2228439c9b9c0542f5d897eb27f36b75`
- 诊断加载器镜像 `.tmp/paniclog/Mu-haotian-dsu-diag.img`（`dsu-diag-03`）

### 运行方式（需手机 adb 在线）

```bash
python3 haotian-port/autoreboot-fix-20261215/scripts/run_ab_matrix.py
```

每次变体：临时 `fastboot boot` → `oem dsu demand` → `stage` → `oem run`，1 秒轮询日志到掉线；
Android 自动恢复 B 槽后再临时启动 loader 读回 `rawdump` 前 256 KiB，
结果写入 `.tmp/autolock/abmatrix-*/summary.json`（存活秒数、panic 文本、panic 关键字）。

## 4. 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/build_ab_variants.py` | 在 VM 上用同一内核/ramdisk 生成三个只改 cmdline 的载荷 |
| `scripts/run_ab_matrix.py` | 依次跑三个变体、抓最后一秒日志、读回 rawdump panic 文本并汇总 |
| `scripts/boot_autolock_monitor.py` | 单变体 1 秒轮询监控（掉线后继续抓 loader 日志） |
| `scripts/apply_helper.py` / `build_autolock.py` | 早期「禁用自动锁屏」候选，已排除该路径，保留作记录 |
| `scripts/keepawake.m` 等 | 仅诊断用常亮注入，**明确不作为修复方案** |

## 5. 实机第一轮（2026-12-16）：`ab-both` 复现成功，且是 watchdog 硬复位

`adb` 上线后执行 `run_ab_matrix.py --variants ab-both --seconds 420`，
目录 `.tmp/autolock/abmatrix-20261216-095856/`。

- 诊断内核正常启动，日志同时出现 `battery: BQ27Z561 SOC=88% V=4215 mV I=-360 mA T=26.75 C`
  与 `HOST_MANUAL present_window ... rate_millihz=10005 ... auto=00000001`，
  即**电池采样线程与 120 Hz host-manual presenter 确实在同时运行**。
- 存活 **387 s** 后 `getvar result` 超时掉线；`android_restored=True`，
  `boot reason = bootloader,1797386808`；加载器在复位后窗口内**不再响应**
  （`AFTER: no loader response within window (panic reset path)`）。
- `oem partread rawdump 0 0x40000` 读回 256 KiB，但**没有任何 panic 文本**
  （`panic_text_bytes=8`，`panic`/`Debugger`/`Backtrace` 关键字全 0）。
  ⇒ 复位**不是内核 panic**，此前「把 panic 文本落到 rawdump」的诊断路线对这条路径无效。

### rawdump 里挖到的 APSS 看门狗证据

读到的是 Qualcomm `Raw_Dmp!` minidump 目录表（`md_RST_STAT.BIN`、`md_CPUCP_LOGBUF.BIN`、
`md_PM_PON_HIST.BIN`、`md_XBL_LOG.BIN` 等），内含 CPUCP / TZ-XBL 日志：

```
[0][402899411] W: APSS Non Secure watchdog bite triggered
[0][520417000] W: APSS Secure watchdog bite triggered
0      20.983150 WDT bite: now_ticks 608239, last_pat 416854, from VM 3
0      20.984136 Abort: Watchdog bite from PC 0xffffff8436c41cb4, FP 0xffffff89ba010e80
0      20.984190 WDT: Triggering NS Watchdog Bite
```

`402899411 / 19.2 MHz ≈ 20.98 s`，与 TZ 时间戳 `20.983150` 完全吻合，是**同一次复位**。
`now_ticks - last_pat = 191385` ticks ≈ 5.8 s（32.768 kHz）未喂狗。
注意这是 rawdump 中**留存的某次早期启动 21 s 时**的咬狗记录（本次运行了 387 s），
因此它证明的是「该硬件/内核组合确实会发生 NS watchdog 咬狗，且给出咬狗时 PC」，
不能直接等同于本次 387 s 复位；但本次同样是硬复位、无 panic 文本、加载器失联，特征一致。

**结论修正**：自动重启是 CPU 停摆型硬件看门狗复位，不是 orderly reboot 也不是内核 panic。
这与「120 Hz + 电池同时驱动才触发」吻合——电池线程的 bit-bang I2C 忙等
（`clock_high()` 最长 50 ms、`bus_reinit()` 100 ms、`pause_bus()` 5 µs 一次）
与 presenter 提交窗口争抢，且 GPIO52/53 属 QUP1 SE5、存在 `pins_taken` 抢占记录，
是最可疑的停摆来源。host-manual 补丁本身无忙等、无关中断，只是每次提交写 `FLIP_CTL_START`。

### 下一步

1. 恢复 USB 后跑 `--variants ab-nomanual ab-nobatt` 两个对照，确认「缺一不触发」。
2. 诊断路线要改：watchdog 咬狗没有 panic 上下文，需靠**内核进度心跳写入 loader mailbox
   或 rawdump 自定义标记**定位停摆点，而不是等 panic 文本。
3. 正式修复候选：把电池采样的忙等改为带超时退让/可睡眠，并避免与 QUP1 SE5 抢占，
   这样既保住 120 Hz 与电量显示，也不增加耗电。

## 6. 状态

内核、加载器、三个载荷、监控与读回脚本都已就绪；`ab-both` 已实机复现并取到看门狗证据。
本轮结束时设备停在 `???????????? fastboot`，`getvar`/`reboot` 均报
`Write to device failed (no link)`（Windows 侧 `Android Bootloader Interface` 显示 OK），
需要重新插拔 USB 或长按电源键强制重启才能继续执行两个对照变体与 WiFi 固件取证。
