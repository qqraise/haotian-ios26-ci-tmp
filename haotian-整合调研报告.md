# 小米 15 Pro（haotian / SM8750）移植整合调研报告

> 调研日期：2026-12-24 ｜ 目标机型：Xiaomi 15 Pro（`haotian` / `2410DPN6CC`，骁龙 8 Elite `SM8750-AB`，Adreno 830，12/16 GB，UFS 4.0）
> 结论先行：**可以继续完善，且不需要从零起步。** 板级取证（hakios）、启动链与用户态（to-mid）、同芯片 UniXNU iPadOS 27 全栈（xuanyuan）、haotian 专属 UEFI（Chengdong-Yu）四条线互补，缺口只剩"把它们组装进 UniXNU 框架 + 15 Pro 板级外设差异适配"。
> 本报告只做调研与规划，不改动任何工作区代码。

---

## 1. 上游仓库全景（全部为 2026-12 仍活跃的公开仓）

| 仓库 | 锁定提交（main） | 覆盖域 | 许可/备注 |
| --- | --- | --- | --- |
| [soundmidsummer-cloud/haotian-hakios](https://github.com/soundmidsummer-cloud/haotian-hakios) | `4a961bace6a6`（12-15） | **15 Pro 板级事实源**：`board.dts`/`soc.dtsi`（与真机 FDT 33 项 0 差异）、硬件矩阵、H-01..H-145 证据台账；内核线 Phase 1–7C-2A（SMP/PAC/GPU/OLED 渲染/蓝牙6.0/UFS 只读） | MIT（设备包+工具）；内核在 `oosexgang/hakios-xnu-kernel`，按 `upstream.lock` 锁提交 |
| [to-mid/haotian-ios26-port](https://github.com/to-mid/haotian-ios26-port) | `12f0edf6e7a6`（12-21 推送） | **15 Pro iOS 26.6.2 (23G90) 端到端最远**：SpringBoard + 物理触控翻页验收（12-11）、持久 `/private/var` + CS35L43 音频 + 120Hz host-manual + 按键合并包（12-15）、PEACH Wi-Fi ath12k 补丁已编译（CI `49563477102`，未上机） | 交接仓；文档/驱动/工具/自研 UEFI 镜像全记录，Apple 二进制不入库；BootShim+XnuLoader 轻量链（非 UniXNU） |
| [Chengdong-Yu/MSFKXM-SM8750-WoA-UEFI](https://github.com/Chengdong-Yu/MSFKXM-SM8750-WoA-UEFI) | `d5d40c9edc33`（12-18） | **haotian 专属 Mu-Silicium UEFI**：`haotianPkg` 平台包、`haotian.toml`、`haotian.dtb/dts`、UFSDxe 从手机提取/修补脚本 | BSD-2-Clause（GPLDrivers 除外）；不含预构建镜像与高通私有 blob |
| [Chiron525/UniXNU-xuanyuan](https://github.com/Chiron525/UniXNU-xuanyuan) | `32e43d67b257` | **同芯片 UniXNU Format-2 设备仓模板**：iPadOS 27.0.1 `24A446`（`iPad17,2`/`J818AP`）真机全栈——boot/UFS/预链接、Adreno 830 GOP+显示、触控、亮度、Peach Wi-Fi 7 双频、Ganges BT、Safari 联网 2/2 连续通关 | 按官方 Device Repository 规范；`porting.toml` 过 `porting-record.py` 校验（CI 内置） |
| [lenzhang/UniXNU-xiaomipad8pro](https://github.com/lenzhang/UniXNU-xiaomipad8pro) | `db63836ae7da`（12-07） | SM8750 `piano`（Pad 8 Pro）macOS 27（k27 XNU）EL1-under-Gunyah 参考；A830 用户态 GPU 补丁来源之一（本工作区 `patches/m2/gpu-userland` 已引用） | 176★ |
| [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) | `f28ed30f854d`（12-23） | SM8750 `erhai` macOS 27.3 社区成熟案例（2.1k★），手写笔/键盘外设经验来源 | 与本地 iceland 工作区 README 推荐一致 |
| 本地 `UniXNU-iceland-16g-workspace` | `90ea6fa` | **方法论载体**：4 层补丁管理、`repos*.env` 版本锁定、Gate 1/2 门禁（`check-pac.py`/`check-undef.py`）、`device-ipados27/` 的 defconfig+board.toml+ABI 模板、`PLAN.md` 阶段框架 | 零二进制规范 |

**UniXNU 官方组织（`github.com/UniXNU`）目前没有 haotian 设备仓**，fuxi（小米 13）与 sheng（Pad 6S Pro）是仅有的两个 Xiaomi 官方仓；SM8750 手机形态全部来自上述社区仓。

---

## 2. 15 Pro 板级事实汇总（可直接继承的"硬数据"）

以下全部来自 haotian-hakios `board.dts`/`PORT_STATUS.md` 与 to-mid 文档，均已真机实证：

| 外设 | 事实 | 证据编号 |
| --- | --- | --- |
| **面板** | `qcom,mdss_dsi_o2_42_02_0a_dsc_cmd`，1440×3200，30bpp，**command-mode DSC**，DSI 控制器 2.9（`0xae94000`，`ctrl 0x1f5`）；DCS 背光 `0x51`，15..0x3FFF，**2 字节 MSB-first 反相 DBV**，初始 614；面板 cell `AV154BK03TBJ9`；221 包 init 序列（to-mid `panel-init-sequence.md`） | H-65, H-110, H-114 |
| **GOP/内存图** | splash `0xFC800000 + 0x2B00000`（43 MiB）；payload 地址须避开 `trust_ui_vm_region`，实测迁 `0xB9000000`（134 MiB 连续空闲） | H-13, H-24, H-77 |
| **触控** | Synaptics **S3910P**（`synaptics,tcm-spi`，build 4432581）：`spi@a80000`（qup1_se0），GPIO32–35 总线、reset GPIO161、irq GPIO162、iovdd `ldob12` 1.8V、avdd GPIO114；3 指并发 559 帧 0 错；`TLMM BIT 12 EGPIO_APPS` 与 HBP→LBP 切换已攻克 | H-112, H-115..H-117 |
| **CPU/调度** | Oryon 6E+2P，Prime 位于 MPIDR `0x10000/0x10100`（`Aff2=1`）；核 0 是小核，`cpus=1` 引导会触发 `recount_track_cpu_kind` 越界（上游 `e10c46ac` 回移修复） | H-80, H-91, H-94 |
| **PAC** | 8 核原生 `HAS_STD_PAC` + `ISAR2.APA3`，`bent_return` 触发 SIGBUS 击杀实证 | H-142, H-145 |
| **调频/温控** | `cpucp-v2` SCMI 4.0 双字门铃，sustained 3.53GHz@L17 / 4.09GHz@L15，启动 35s→5.44s；TSENS 4 路 + 6 级降档（89.9→65.7°C），已接 GPU DCVS 限频 | H-100/101, H-102..105, H-117 |
| **按键/RTC** | SPMI v7（`0x70020000`，896ch）：PON=PMK8550 ch501、volup=PM8550 GPIO6 ch618（注意：**15 Pro 音量加在 PM8550 GPIO6，需上拉**）、RTC=PMK8550 `0x6100` ch51 | H-95..H-97, H-118 |
| **存储** | UFS 4.0 三星 `KLUFG4NHHB-F0G1` rev1700（490 GiB，4096B 扇区）；ABL 退出发 `UFS-PowerDown`，需 RPMh 8 轨 + Pin 215 `UFS_RESET` + `DME_LINKSTARTUP`（7.89ms）唤醒；LUN0 64 分区 GPT 只读识别通过 | H-129..H-132 |
| **无线** | FastConnect 7900 / **WCN7861（peach）**：PCIe `0x1c00000` `17cb:110e`（K90 是 `0x1107`），`wlan_en=gpio16`；BT 走 QUP2 SE6 `uart@898000`，8Mbps，已注册 Darwin `BoardBluetooth` | H-138..H-141 |
| **音频** | WCD939x codec + **CS35L43-A1 双功放 @0x40/0x42**（本地固件+工厂校准已打入内核，真机 `dual protected amplifiers playing`）；马达 CS40L26A 130Hz 共振验收 | H-133..H-137 |
| **身份** | ADT 可借用 `iPhone16,2/D84AP`（to-mid 实测）；UniXNU 路线则沿用 xuanyuan 的 `iPad17,2/J818AP` profile | — |
| **USB** | 裸机 UEFI 阶段 DWC3/eUSB2 是硬缺口（`UsbfnDwc3Dxe` 闭源不装协议）；日志通道改用 FAT 落盘 + `fastboot oem log` | to-mid 证伪清单 §1 |

---

## 3. xuanyuan（15 Ultra）→ haotian 差异映射（UniXNU 路线核心工作量）

| 层 | xuanyuan 现成件 | haotian 需改动 | 难度 |
| --- | --- | --- | --- |
| SoC 公共层（sm8750 feed、CPU/GIC/时钟） | `feeds.toml` 锁定的 SM8750 布局 + 2 个 SoC 补丁 | 几乎不改（同 SM8750；Prime 簇 MPIDR 布局两机一致） | 低 |
| OS Profile（24A446、prelink、24a446-adapters） | `LegacyDisplay`/`Backlight27`/`A830Probe`/touch-DMA 适配器 | 直接复用；ADT identity 可换 `iPhone16,2` 或保持 iPad profile | 低 |
| Wi-Fi/BT | Ath12kWifi Peach（17cb:110e）+ Ganges BT，Safari 端到端 | **同芯片族，直接可用**；注意 15 Pro BT UART 在 qup2_se6（`0x898000`），与 Ultra 的引脚/supply 表逐项核对（hakios 已给全表） | 低-中 |
| UFS | `DadaUfs` 压缩只读根运行时（源自 dada/Xiaomi 15，同 UFS4.0 4K 扇区） | 颗粒换成三星 KLUFG4NHHB，几何参数从 hakios H-129..132 抄 | 中 |
| 显示 | GOP 继承 + 亮度控制（`verified=True`） | **同一 splash 基址 0xFC800000**；面板换 o2_42_02_0a DSC CMD 时序、背光 14-bit 反相 | 中 |
| 触控 | `XuanyuanButtonHid` + HID 输入栈 | 15 Pro 是 Synaptics S3910P **SPI**（非 HID over I2C?）——需移植 hakios `board/synaptics.c` 逻辑到 `ShengHidInput` 等价物或走 `HIDUtility` SPI 路径 | **高（最大板级差异）** |
| 音频 | Ultra 方案（bh548 才做，未公开） | 直接拿 hakios/to-mid 的 CS35L43 实证 + WCD939x 调研，反而领先 Ultra 进度 | 中 |
| UEFI | `uefi-iceland` 是 SM8850P，不适用 | 用 Chengdong-Yu `haotianPkg`（Mu-Silicium，已含 haotian.dts/内存图）嫁接 UniXNU.efi/RamDiskDxe 包 | 中 |
| 电池/充电 | — | BQ27Z561 SOC 采样已实证（to-mid）；注意其 bit-bang I2C 忙等与 presenter 争抢（见 §5 阻塞） | 中 |

---

## 4. 两条技术路线对比

| 维度 | A：UniXNU 框架 → iPadOS 27.0.1（24A446） | B：HackiOS 轻量链 → iOS 26.6.2（23G90） |
| --- | --- | --- |
| 引导链 | UEFI（haotianPkg）+ UniXNU.efi + DarwinBoot + XnuPrelink | BootShim + XnuLoader + OpenDuet/OpenCore 系 |
| 当前高度 | 同芯片已验收 Safari 联网（xuanyuan） | **同机型已验收 SpringBoard+触控+音频+持久 var**（to-mid） |
| 用户态 | 完整 iPadOS profile、信任缓存/签名体系走 UniXNU 上游方案 | minimac/自研 AMFI + ad-hoc，plist 分离签名 -67062 与 preboot 曾卡关（12-09 后已绕过进桌面） |
| 与本地工作区契合 | **高**：4 层补丁/Gate 门禁/PLAN.md 直接套 | 低：独立体系 |
| 主要风险 | 触控与 UEFI 嫁接工作量 | 上游 `hakios-xnu-kernel` 与 `oosexgang` 私仓依赖、留机稳定性未解 |
| 建议 | **主线** | 作为驱动参考与"最快出桌面"备份路线 |

---

## 5. 尚未解决的关键阻塞（无论哪条路线都绕不开）

1. **留机 3–5 分钟静默复位（to-mid，未解）**：12-16 已取得硬证据——rawdump 里 `APSS Non Secure watchdog bite`（VM 3，19.1s 未喂狗），无 panic 落盘。首要嫌疑：**电池线程 GPIO52/53 bit-bang I2C 忙等**（`clock_high()` 50ms / `bus_reinit()` 100ms，QUP1 SE5 有 `pins_taken` 抢占记录）与 120Hz host-manual 每 8.33ms 的 `FLIP_CTL_START` 提交争抢 CPU/总线时序。消融实验 `ab-nomanual`/`ab-nobatt` 两变体已就绪未跑（设备当时卡 fastboot no-link）。→ **有真机的人从这里接手，性价比最高。**
2. **USB 调试通道**：裸机阶段 `UsbfnDwc3Dxe` 闭源不装 `USBFN-IO`（to-mid 证伪清单 §1，勿重走）；UniXNU 路线参考 iceland 工作区：内核起来后走 DWC3 + `pymobiledevice3`/`blacktop ipsw` 抓日志。
3. **分区持久化**：15 Pro 无独立 ESP、UEFI FVMAIN 仅剩 ~1488B、`/data` 478GB 不可逆分区必须用户确认备份——两仓都停在 `fastboot boot` 内存路线 + DSU `userdata_gsi`(2GiB) 过渡。
4. **NVRAM 落盘**：`darwin_nvram` 不存在，boot-args/panic log 不持久。
5. **UniXNU 侧空白**：`haotian` 无现成 UniXNU 设备仓（本次调研的产出即是填这块的施工图）。

---

## 6. 真机取证清单（已有已解锁 15 Pro，可立即执行，全部只读）

| 提取项 | 来源 | 用途 |
| --- | --- | --- |
| 实时 FDT | `/sys/firmware/fdt`（hakios `capture-device.sh` 可复用） | `haotian.dts` 对账、UniXNU defconfig 输入 |
| `uefi_a/b.img` → UFSDxe blob | `Chengdong-Yu Tools/haotian/pull_firmware.py` | 编译 haotianPkg |
| GPU 固件 4 件套 `gen80000_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}` | `vendor:/firmware` 分区（同 iceland 清单模式） | AGXAccelerator/NativeMetal 强校验输入 |
| CS35L43 固件 + 工厂校准、WCD939x 配置 | `vendor`/`odm` 分区 + `/proc/device-tree` | Phase 4 音频（可比照 iceland 的 TFA9866 流程） |
| 触控固件（S3910P `build 4432581`） | `odm:/firmware/tp/...` | 触控 bring-up |
| GPT（全 LUN）与 `/proc/iomem`、`runtime.dts` | to-mid/xuanyuan 同款方法 | 内存图、`darwin_var` 分区规划 |
| 电池 gauge（BQ27Z561）读数与校准 | 只读采样 | 电源管理 + 复现看门狗问题 |

> 纪律沿用本地规范：零二进制入库；一切写入仅 `fastboot boot`（RAM），动 GPT 前完整备份 `boot_a/b`、`vendor_boot`、GPT；解锁状态不可丢（刷回官方会重锁）。

---

## 7. 建议里程碑（规划，不动代码）

- **Phase H0（1–2 周）**：照 `device-ipados27/` 模式立 `device-haotian/` 骨架：`repos-haotian.env`（锁定 §1 表提交）、`xuanyuan.dts`→`haotian.dts` 移植（内存/保留区/GOP 基址用 §2 实测值）、`haotian_ipados27_4k_defconfig`、`board.toml`（`ipados-27.0.1-24A446` + J818AP profile）；过 Gate 1 纯开源编译 + `porting-record.py`。
- **Phase H1**：haotianPkg UEFI + UniXNU.efi 包 → `fastboot boot` 亮 GOP 锁屏（DadaUfs + UFS 唤醒补丁、legacy display、无触控）。
- **Phase H2**：S3910P 触控 SPI 驱动进 `24a446-adapters`（最大板级差异件，参考 hakios `board/synaptics.c` 与 to-mid `driver-bringup/apply_kernel.py`）+ 按键/背光。
- **Phase H3**：Peach Wi-Fi + Ganges BT 直接复用 xuanyuan `scripts/bh547` 工具链做 15 Pro 引脚适配 → Safari 联网验收。
- **Phase H4**：Adreno 830 NativeMetal（A830 补丁 piano/xuanyuan 双参考）+ CS35L43 音频 + 顺手把 §5.1 看门狗消融实验跑完（对两条路线都值钱）。

---

## 8. 风险与合规边界

- Apple IPSW/系统镜像一律自备不入库；高通 blob 从**自己的**设备提取。
- 各参考仓许可不一（hakios 设备包 MIT、Mu-Silicium BSD-2/GPL、to-mid 未见声明——引用其补丁前先确认；`oosexgang/hakios-xnu-kernel` 上游为 APSL 衍生）。
- 变砖风险：高通 900E/9008 可救，但 `/data` 不可逆分区步骤必须用户确认 + 备份。

## 附：一句话结论

四家开源各解决了一段：**hakios 给了"这台机器到底是什么"，to-mid 给了"iOS 用户态怎么真机跑到桌面"，xuanyuan 给了"SM8750 上 UniXNU+iPadOS 27 的完整工程形态"，Chengdong-Yu 给了"haotian 的 UEFI 底座"**。把它们按 §7 组装成 `UniXNU-haotian`，你手上已解锁的真机恰好补上最后一块（闭源输入与看门狗消融实验），继续完善完全成立。
