# WiFi PEACH / WCN7860（17cb:110e）

> **2026-12-21 本機 MHI 適配**：本機 root 原廠記錄已確認 PEACH v2、O2 板級檔與 IPCR 配置。修正未對齊的事件環，提供獨立的本機 64 元素配置測試；主機測試通過，尚未實機驗證。見 [本機依據與差異](HAOTIAN-MHI-20261221.md)。

> **2026-12-21 Wi-Fi**：修正 PEACH BHIe 鏡像範圍，跳過已由 BHI 傳送的 512 KiB SBL；主機 C/ASan/UBSan 測試通過，尚未實機驗收。見 [協定與測試記錄](BOOT-SPLIT-20261221.md)。

> **2026-12-17**：找到并修掉了会让 Wi-Fi 必然起不来的几处问题（见下节）。修改只在主机上验证过（ath12k 真实编译、寄存器与供电逻辑实跑），**还没有上机**。
> 本文后半部分是 12-15 的记录，其中“沿用 WCN7850 HAL”“QDSS 可选”等说法以本节为准。

## 2026-12-17 修复

| 问题 | 后果 | 修改 |
|---|---|---|
| ath12k 把 PEACH 当成 WCN7850 | 芯片版本号都是 2，但 UMAC 寄存器、接收描述符、REO TLV 是 QCC2072 的；环会配到错误地址 | `sensor-wifi/ath12k/0004-wcn7860-peach.patch`：新增 `wcn7860 hw2.0` |
| 没有下发 TME-Lite、AUX ucode、QDSS 配置 | 固件等不到这些文件，不会报 FW_READY | 同一补丁，加上 `mhi_pcie_radio_file()` 的文件名映射 |
| 网卡热复位写到 `0x1e40304` | 这是 WCN7850 的地址，PEACH 在 `0x1e65304`；启动固件之前就写错寄存器 | `sensor-wifi/apply_kernel.py` `mhi_hot_reset()` |
| 供电按 K90 设备树 | 多投了与 haotian 网卡无关的 S1D；`pcie_aop_pdc=1` 会让 S5F 降到 414 mV，而 haotian 设备树的下限是 876 mV | `mhi_power()`：按 `fb_haotian=1` 使用本机范围与 PDC 表 |
| 国内监管域下 5 GHz 信道被全部过滤 | 只能看到 2.4 GHz | `0005-single-pdev-regulatory.patch` |
| RAM 盘没有登记 `configd` 等服务 | 即使驱动正常，iOS 也不会建立网络服务 | [launchd-jobs](../launchd-jobs/README.md) |

已核对、无需修改：PCIe PHY 序列（与 `haotian.dtb` 的 126 项逐项相同）、MHI 配置、BAR/iATU、窗口寄存器 `0x3278`。

ath12k 补丁回移自 Martin Lund 为 SM8750 手机写的主线支持，两处监管域修复分别来自 Shenghan Gao 与 Martin Lund，署名见补丁头。

### 需要的固件（取自本机 `modem_b` 的 `/image/peach`，不要提交）

| `fw/` 里的名字 | 也接受 | 用途 |
|---|---|---|
| `amss20.bin` | `amss.bin` | 主固件 |
| `tmel_peach_20.elf` | `tmel.bin` | TME-Lite |
| `phy_ucode20.elf` | `m3.bin` | PHY ucode（M3） |
| `aux_ucode20.elf` | `aux_ucode.bin` | AUX ucode |
| `qdss_trace_config_v2.cfg` | `qdss_trace_config.bin` | QDSS 配置，缺了不会 FW_READY |
| `bdwlan.elf` | `pcie_bdf=` 指定的文件 | 本机板级数据：**放 `bd_o2.elf` 的内容**，见下 |
| `regdb.bin` | — | 监管数据库：**放 `regdb_xiaomi.bin` 的内容** |

先用 `scripts/read_firmware_fat.py --list /image/peach` 看实际文件名，再逐个 `--file` 取出。

> **2026-12-17 更正**：小米 15 Pro 的官方 cnss2 在板号为 `0xff` 时按机型选文件，haotian（O2）用 `bd_o2.elf`（国际版 `bd_o2gl.elf`）和 `regdb_xiaomi.bin`。
> 同目录里的 `bdwlan.elf` 是高通参考板，`bd_p81.elf` 是别的机型，不要用。取出后改成上表左列的名字再放进 `fw/`。
> 依据见 [ANDROID-DRIVERS-20261217.md](../ANDROID-DRIVERS-20261217.md)。

### 步骤

```sh
# 1. 在 GitHub Actions 运行 kernel-xnu12377（wifi 默认已是 yes），下载内核，用 audio/pack_kernel.py 打入功放固件
# 2. RAM 盘：系统服务 + 固件
python3 haotian-port/launchd-jobs/build_ramdisk.py --ramdisk ramdisk-combined.apfs \
  --stock-cache stock/launchd.plist --features stock/Domain --mkapfs …/mkapfs.py \
  --fw-dir peach-fw --cmdline "pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1 fb_haotian=1" \
  --output ramdisk-wifi.apfs
# 3. 载荷（会先检查 RAM 盘里的固件和内核里的驱动）
python3 haotian-port/persist-var/scripts/build_payload.py --workdir … --no-verify-inputs \
  --kernel kernel-packed --ramdisk ramdisk-wifi.apfs --audio --wifi --wifi-mac-file mac.txt
```

`mac.txt` 一行 `xx:xx:xx:xx:xx:xx`：本机出厂地址，或一个本地管理地址（首字节 `02`）。它会写进载荷，不要分享载荷。

### 看日志

| 阶段 | 成功标志 |
|---|---|
| 供电与链路 | `smpd1 is no supply of this board's card; left alone`、`the link is up` |
| 探测 | `PCI device 0x110e, the chip's hardware version …`（不再是 `0xffffffff`）、`the driver ("wcn7860 hw2.0") is set up` |
| 固件 | `the end after … ms: done`（mission mode）、`qmi tme-lite info sent`、`qmi qdss config sent` |
| 注册 | `IS UP: the radio is registered` |
| 联网 | 设置里能看到网络；加入后 `THE NETWORK IS JOINED` |

失败时最有用的是最后一条 `pcie:` / `ath12k` 行之前的 50 行。

---

## 2026-12-15 记录

> 2026-12-16 审查：此前 PEACH 补丁仅在专项分支，main 实际尚未集成；本地修复已补齐。联网仍未验证。必须同时设置 `pcie=10 pcie_power=1` 并打包本机匹配固件，详见 [审查与验证报告](REVIEW-20261216.md)。

## 硬件与问题

- 设备树节点 `/soc/qcom,cnss-peach@b0000000`（`compatible = "qcom,cnss-peach"`，
  `supported-ids = <0x110e>`，PCI `0000:01:00.0`），见
  [evidence/cnss-peach-node.dts](evidence/cnss-peach-node.dts)。
- K90 上游内核的 MHI/PCIe 与 `wifi/lx/ath12k` 兼容层只认 K90 的 WCN7850 端点
  `17cb:1107`（`wlan_kiwi`）。haotian 的 PEACH 是 `17cb:110e`，精确 ID 检查会让
  BAR0/MSI 设置、MHI 固件加载与 ath12k 全部提前退出，因此 WiFi 完全不起来。
- `haotian-hw-inventory.md` 已标注：Cnss "peach" 代次与 K90 的 ath12k 路径不同，
  Wi-Fi 固件加载与 PCIe 枚举要重走一遍。

## 已落地的内核补丁

分支 `codex/haotian-wifi-peach-20261215`，提交 `c27789d4`（基于 main `b026034`），
改 `haotian-port/sensor-wifi/apply_kernel.py` 并在 CI 工作流加入自测步骤。
补丁由之前的 WiFi agent 产出（`.tmp/agents/wifi/changes.diff`，667 行），本轮核对后合入：

| 变换 | 作用 |
|---|---|
| `mhi_pcie` | 定义 `PEACH_DEVICE 0x110e` 与 `wcn7850_family_device()`；BAR0/MSI 守卫、SMMU/BHI 检查、step 7 上电都接受 0x1107/0x110e；新增 `mhi_pcie_radio_device()` 暴露实测 PCI ID；`mhi_pcie_radio_file()` 加 `bd_p81.elf`（PEACH BDF）与 `m3.bin`（M3）回退 |
| `mhi_private` | 声明 `mhi_pcie_radio_device()` |
| `mhi_fw` | step 7 `amss.bin` ↔ `amss20.bin` 互备 |
| `mhi_wlfw` | step 9 的 M3 改走 `mhi_pcie_radio_file("m3.bin", …)` |
| `annibale_lx` / `lx_header` | 新增 `lx_os_radio_device()` 及其声明 |
| `lx_pci` | `ab->id.device = device_id`（关键：让 ath12k 拿到 0x110e 而非写死 0x1107），并拒绝非家族 ID |
| `ssc` | 传感器样本尾部字段校验 |

自测 `haotian-port/sensor-wifi/test_apply_kernel.py`：5 项全部通过（含幂等性）；
在干净的 `hackios-xnu-kernel-k90-port` 副本上实地应用，所有锚点唯一命中。
CI `wifi=yes` 构建 **run `49563477102` 已 success**（artifact `16893363064`）：
内核 `b85bf0b0680c5a931c7af058cd3069c6a00efdcb77bd7fe9286a3d3ab71c5f55`（21,532,896 B），
`ath12k` 出现 936 次、`lx: BAR0` / `bd_p81.elf` / `board-2.bin` / `PEACH` 均在，
确认 ath12k 对象已链入内核。
本地用 `pack_kernel.py` 打入 CS35L43 固件/校准 → `kernel-wifi-packed`
`bb88bc2c44dab294b2bcf67e79ecb051db2adcdc66e970420cd12782658d77ce`，
并生成基线 cmdline 的候选 `run-payload-wifi.bin`
`94254bba7fc2827fd1b314c66137906f4bd96acf13a950e9a297aa1cc373411b`
（本机 `.tmp/autolock/`，VM `~/haotian-tests/20261215-autolock/`；尚未含 `pcie=10` 与 PEACH 固件）。

## 固件入口与所需文件

内核 `annibale_image_file("fw", name, …)` 从 **md0/md1 内存盘 APFS 的 `fw/` 目录**读固件
（不是 Linux 的 `/lib/firmware`）。K90 的成功先例是 `pcie=10` + `tools/k90auto/package.py`
的 `WIFI_FW=1`（见 VM `~/k90top/docs/progress/2026-11-01-wifi-ath12k-driver.md`）。

本补丁下内核会请求这些 `fw/` 文件名：

| 用途 | 文件名 | 备注 |
|---|---|---|
| step 7 主固件 | `amss.bin` / `amss20.bin` | `pcie_fw=` 可选；两者互备 |
| 同上（Linux 固件路线） | `lfw-amss.bin` | `pcie_fw=3` |
| BDF / board | `bdwlan.elf` | PEACH 且无 `pcie_bdf=` 时回退 `bd_p81.elf` |
| regdb | `regdb.bin` | |
| M3 | `phy_ucode20.elf` | 回退 `m3.bin`；`pcie_fw=3` 用 `lfw-m3.bin` |
| QDSS | `qdss_trace_config_v2.cfg` | `pcie_qdss=1`，缺它会出现 `qmi failed to download QDSS config: -2`，不建网卡 |

**本机固件取证**：已从官方 ROM 的 `super.img` 解出完整 `vendor_a.img`（709 MiB EROFS，
本机 `D:/haotian-tmp/vendor_a.img`，VM `~/haotian-tests/20261215-wifi/vendor_a.img`），
用 `dump.erofs` 列目录确认：

- `/firmware/wlan/qca_cld/{peach,peach_v2}/` 只有 `WCNSS_qcom_cfg.ini` 与 `wlan_mac.bin`
  （符号链接），没有 amss/m3/board 主固件；
- `/firmware_mnt/` 是空目录（挂载点），主固件在**另一个分区**，
  设备在线时应查 `/vendor/firmware_mnt/image/peach/`；
- 参考设备 Lenovo Y700 Gen4（同为 PEACH/WCN7861）的 8 个
  `ath12k/PEACH/hw2.0/` 文件与 SHA256 记在 `.tmp/wifi/ref/firmware-manifest.tsv`
  （`amss.bin`、`aux_ucode.bin`、`board-2.bin`、`board.bin`、`m3.bin`、
  `qdss_trace_config.bin`、`regdb.bin`、`tmel.bin`）；同为 PEACH 代次可作候选，
  但 `board-2.bin` 的 BDF 条目名与本机派生串必须逐字段核对，board 文件换错会救不回 wlan。

## 验证步骤（设备在线后）

1. 把上述固件按内核期望的文件名放进 ramdisk 的 `fw/`（用 `mkapfs.py` 的 `fw` 卷，
   沿用 `build_autolock.py` 的流程），重建 payload。
2. cmdline 加 `pcie=10 pcie_power=1`（启动 PCIe 上电、固件及 ath12k 驱动；loader 还须提供有效 `lowdma`/`lowdma_mb`），必要时 `pcie_bdf=`、`pcie_fw=`、`pcie_qdss=1`。
3. 观察 `pcie: step 7/9`、`lx: BAR0 ... PCI device 0x110e`、`ath12k` 日志与 wlan 接口；
   成功基线是 K90 已从 iOS 设置加入 WPA2 网络并上网。

## 状态

内核补丁已合入分支，`wifi=yes` 云构建成功，固件打包的内核与基线候选 payload 已就绪，
固件入口/文件名/取证路径已明确；**实机未验证**，因为本轮手机未连 adb/fastboot。
还差两步：从设备 `firmware_mnt` 分区取 PEACH 固件放进 ramdisk `fw/`，再加 `pcie=10` 重建 payload。
