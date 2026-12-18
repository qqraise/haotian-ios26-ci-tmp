# haotian iOS 26 移植项目（交接仓库）

在**小米 15 Pro（代号 haotian / 2410DPN6CC，SM8750 骁龙 8 Elite）**上引导 **iOS 26.6.2（23G90）** 的 XNU 内核与用户态。

本仓库是**交接仓库**：文档、自研驱动源码、构建与上机工具、各版镜像全在这里，目标是**换个人也能在一天内把链路跑起来**。
真正的代码树（UEFI、xnu、userland）不在这里，它们分别在虚拟机与 GitHub 上，见 [SETUP.md](SETUP.md)。

> 最后更新：2026-12-15 完整合并包留机 + 自动回 Android 排查（sleepd stub 试验） ｜ 当前进度与阻塞点见 **[STATUS.md](STATUS.md)**

---

## 2026-12-15 当前进度

- **用户数据目录固化已验证**：DSU `userdata_gsi`（2 GiB）经加载器暴露为可写 `darwin_var`，helper init 将 APFS 数据卷挂到 `/private/var`；连续 3 次完整重启启动计数 `1 → 2 → 3`（不再使用 `dsu_ramvar=1`）。详见 **[persist-var/README.md](haotian-port/persist-var/README.md)**。
- **完整合并包已实机启动并留机**：本地 CS35L43 固件 + 工厂校准打入内核，同一启动内启用音频播放、持久化 `/private/var`、120 Hz host-manual 呈现、Synaptics 触控、只读电量采样与电源/音量键（含音量加 GPIO6 上拉）。日志确认 `dual protected amplifiers playing`、PCM 周期完成、`artwork_probe verified=1`、音频身份 `iPhone16,2/D84AP`、`PERSIST-MARKER=4`。说明、脚本与日志摘录见 **[combined-20261215/README.md](haotian-port/combined-20261215/README.md)**；加载器/启动镜像为 `haotian-port/persist-var/Mu-haotian-dsu-persist.img`（`dsu-persist-02`，新增只读 `oem partread`）。
- **留机后自动回 Android 的排查（未解决）**：连续带日志监控确认，临时启动的 iOS 运行约 3–5 分钟后会静默重启回 Android B 槽（Android `persist.sys.boot.reason.history` 最新始终为 `bootloader,...`）。已排除 loader 超时（`loader_return_after=0` 不设时限）与电池/接触问题；`sleepd` XPC stub 已放入 ramdisk 并验证工作（`sleepd-stub: starting/listening`，SpringBoard 的 `sleepd.sleepserver` 报错归零），但重启依旧。1 秒轮询抓到的最后日志显示：背光降到 0（`[Backlight] Setting minimum brightness level: 0.000000`）+ `[IdleTimer]` + `[TouchEvents] canceling paths ... locked` 之后立即掉线，无 panic/HUNG 输出。根因怀疑指向空闲自动锁屏/睡眠路径；源码、脚本、失败经验与摘录日志见 **[sleepd-stub-20261215/README.md](haotian-port/sleepd-stub-20261215/README.md)**。
- **边界**：仍是 `fastboot boot` 临时启动（无刷写、不改槽，实验后重启即回 Android B 槽）；`darwin_nvram` 尚不存在（NVRAM/panic log 不落盘）；2 GiB `userdata_gsi` 数据卷是过渡方案，最终 `darwin_var` 分区仍需用户确认与备份；音频实际听感、按键交互与 120 Hz 活动窗口帧率仍需人工确认。
- 各分支进展：120 Hz 修复见 [display-host-manual/RESULTS-20261214.md](haotian-port/display-host-manual/RESULTS-20261214.md)，音频候选/证据见 [audio/STATUS.md](haotian-port/audio/STATUS.md) 与 [audio/evidence/20261215/README.md](haotian-port/audio/evidence/20261215/README.md)。

下面保留 12 月 11 日第 26 轮及更早的接手资料。

---

## 2026-12-11 第26轮：iOS桌面与物理触控已实机通过

第26轮通过 Synaptics S3910 内核驱动，在小米15 Pro上真实点按/滑动操作 SpringBoard 和设置，用户已确认正常。系统盘采用**只读DSU demand按需读取**，RAM var临时；不再全量预加载约11GB系统镜像。当前仍是 `fastboot boot` 临时测试，600秒自动返回loader。

驱动、云构建和截图见 **[Synaptics接入与验收](haotian-port/synaptics/README.md)**；[第21–26轮进展](haotian-port/synaptics/PROGRESS.md)；[已执行的操作与复现边界](haotian-port/synaptics/OPERATIONS.md)。验收内核提交 `39757dfb71f30f94c44218cf8651ccd8b1e6db68`，云构建 `48738509476` 全部成功。

已验证：只读DSU启动iOS用户态、GPU桌面绘制、S3910供电/报告、DOWN/MOVE/UP输入桥、物理触控翻页与设置界面。Wi-Fi/音频/相机/基带及长期稳定性未在本轮验收。设置里的机型/序列号/容量是兼容层值，不能当作真实小米硬件测量。

下面保留12月9日的历史接手资料与内存启动路线，当前复现应先读上述新操作记录。历史代码签名/preboot阻塞已不再阻挡本轮进入桌面。

## 历史接手步骤（2026-12-09）

1. **读三份文档**：本文件 → [STATUS.md](STATUS.md)（进度与卡点）→ [SETUP.md](SETUP.md)（环境与命令）。
2. **别急着刷机**：先看 `logs/` 里 12-07 ~ 12-09 的排障日志，那里记着**已经证伪的结论**，重走一遍至少浪费两天。
3. **复现一次最小链路**（约 30 分钟）：`fastboot boot D:/haotian-uefi/Mu-haotian-xnu2.img` → 确认屏幕出现 loader 菜单 →
   `tools/kernel-run.sh D:/haotian-uefi/mach.development.bcm2837 15 "-v"` → 看内核日志能否回到 `Waiting on ... IOMedia`。
4. **再跑一次内存路线**（约 40 分钟，依赖 D 盘已缓存的分块）：`tools/ramdisk-run.sh`。这一步能复现 launchd 起来。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `README.md` / `STATUS.md` / `SETUP.md` | 交接四件套：索引、进度与卡点、环境与命令 |
| `REPRODUCE.md` / `MANIFEST.md` | **从零复刻的完整步骤**（含每步验收信号）与 release 资产清单/校验值 |
| `haotian-port/` | **主工作区**。13 份调研文档 + 自研驱动源码 + debug7~11 镜像与构建报告 |
| `haotian-port/*.md` | 硬件清单、内存图、面板时序、UFS/USB 调研、启动链、阶段二方案、内核构建 |
| `haotian-port/UefiTraceDxe/` `UsbCdcAcmDxe/` `DualSerialPortLib/` | 三个自研 UEFI 驱动/库（日志落盘、USB CDC-ACM、双通道串口） |
| `haotian-port/debug7` … `debug11/` | 各版镜像 + `BUILD_REPORT` + `SHA256SUMS` + 该版说明（**演进史在这里**） |
| `tools/` | 34 个脚本：镜像构建、内存图生成、APFS 修复、重签名、载荷打包、上机与取日志 |
| `logs/` | 12-07 / 12-08 / 12-09 三天完整排障记录 + 内核日志抓取样本 |
| `.github/workflows/` | `kernel.yml`（macOS runner 云编译 xnu-12377）、`userland.yml`、`build.yml` |
| `haotian.dtb` | 从手机取出的原生设备树（949,118 B），一切板级参数的源头 |
| `haotian-hw-inventory.md`、`haotian-iOS26-移植准备清单.md` | 整机普查与开工前清单 |

## 关键文档导读

| 想了解 | 看这里 |
|---|---|
| 为什么这么改、每个字段哪来的 | `haotian-port/uefi-haotian.md`（522 行，最全） |
| 内核怎么编、CI 怎么跑 | `haotian-port/kernel-build.md` + `.github/workflows/kernel.yml` |
| 启动链改了哪几处 | `haotian-port/xnu-boot-chain.md` |
| 根盘/用户态方案与风险 | `haotian-port/stage2-plan.md`（含"内存路线"章节） |
| UFS 与 USB 的坑 | `haotian-port/ufs-and-usb-findings.md` |
| 内存图 82 条怎么来的 | `haotian-port/uefi-memory-map.md` |
| 面板 221 包 init 序列 | `haotian-port/panel-init-sequence.md` |
| UniXNU 官方文档对照（我们为何不走它） | `haotian-port/unixnu-doc-findings.md` |

## 不在仓库里的东西（同样重要）

> 已经打进 **Release `v1.0-20261209`** 的：UEFI 镜像、内核、载荷、`root26.apfs`、编译好的用户态、
> `~/kxnu` 改动层、`~/k90top` 快照（共约 41 MB）。清单与 SHA256 见 [MANIFEST.md](MANIFEST.md)。
> **只有 10.3 GB 的 `system26.apfs` 进不了 release**（超过单文件 2 GiB 上限），按 [REPRODUCE.md](REPRODUCE.md) 从 IPSW 重建。

| 东西 | 在哪 | 丢了会怎样 |
|---|---|---|
| `Mu-haotian-*.img`（xnu2、debug7~11）、`mach.development.bcm2837` | `D:\haotian-uefi\` | 能从仓库脚本重建，但要 1~2 小时；xnu2 与内核建议另存一份 |
| 11 GB 常驻镜像 `system26.apfs` + 4 MB `root26.apfs` + `run-payload.bin` | `D:\haotian-uefi\`（分块在 `chunks/`） | **要重走 IPSW 下载（11.5 GB）+ 提取 + 合成，约半天** |
| iOS 26 提取后的 `ios26/` 目录（15 GB + 6 GB） | VM `~/ipsw/ios26/` | 同上；原始 `os.dmg`/`systemos.dmg` **已删**，必须重新下载 IPSW |
| UEFI 树 `~/udada`（uefi-dada + Mu-Silicium 子模块） | VM `192.168.X.62` | 可从 `tools/fork-haotian.py` 重建，需联网抓子模块（VM 连不上 github.com，用 API 绕） |
| xnu 树 `~/kxnu`（overlay，只含改过的文件） | VM `~/kxnu` | overlay 里的 `kern_minimac.c`、`miniamfi*` 是**唯一副本**，务必定期打包 |
| GitHub 仓库 `to-mid/haotian-kernel-ci` | GitHub（public） | 云编译 workflow 与产物 artifact 都在这里 |

## 明确作废的结论（别再重走）

这些是花了三天试出来的**负面知识**，写下来就是为了让接手的人不再试：

1. **USB CDC-ACM 串口这条路放弃。** `UsbfnDwc3Dxe` 是闭源二进制，外部依赖全部满足（debug10 实测 PLATINFO/MEMCARD/CHIPINFO 全 Success）却仍不装 `USBFN-IO` 协议，失败在内部、无法加日志。真正能用的日志通道是 debug11 的 **FAT 卷落盘** + loader 的 `fastboot oem log`。
2. **"UFS 认不到 LUN" 是错的。** `Fat.efi` 早已成功挂载（`Installed Fat filesystem on …`），OcdtDxe 的 `efi no media` 只是 CDT 分区不可见。loader 自带 Native UFS 驱动，`135 partitions and 6 units`。
3. **`gEfiKernelProtocolGuid` 不是 XNU 交接协议。** 它是 Qualcomm LK 调度器服务的封装，全树只有声明、无安装者，与 XNU 引导无关。
4. **UniXNU 启动链不是我们的目标。** 走 K90 轻量链（BootShim + XnuLoader）后，haotian 的三个痛点（无 ESP、FV 只剩 1488 B、闭源 USB 链死）全部绕开。UniXNU 仅作驱动参考。
5. **`strings -a` 搜不到新加的中文字符串** —— UEFI 里是 `CHAR16`，必须 `strings -a -e l`。曾据此误判"改动没编进镜像"。
6. **`oem ramdisk` 必须带 `begin`**：`oem ramdisk begin <total> <window>` 才是 streaming 协议；不带就落到一次性旧分支，11 GB 只剩第一块。
7. **`fastboot.exe` 单块不能超过 32 MiB**（主机内存不够，64/128/256 MiB 全部 `cannot load`）。

## 风险提示

- **这台机器的 userdata 没有备份**（478 GB，D 盘放不下）。目前走的是**内存路线、不划分区**，所以还没动过 `/data`；一旦进入第二阶段的分区步骤（`userdata-dual-carve.py`），失败即丢用户数据。动手前必须让用户自己决定并备份。
- **镜像里有苹果的系统文件**（用户态 15 GB 来自用户自有 IPSW），本仓库只放说明与校验，不放苹果二进制。
- 仓库现为 **public**（2026-12-17 匿名可克隆），提交前必须脱敏（虚拟机密码、PAT 均不入库；`tools/vmssh.py` 改从 `VM_PASS` 环境变量读取）。release 资产同样扫描过 token / 私钥 / 密码 / 设备 MAC，见 `MANIFEST.md`。
- **本仓库不含任何苹果二进制**：系统镜像、dyld cache、IPSW 一律不入库，`haotian-port/` 下的 `.img` 是我们自己编的 UEFI 固件。
- 手机刷机不可逆的操作只有分区那一步；加载 loader 走 `fastboot boot`（不落盘），失败最多重启。
