# WiFi PEACH / WCN7861（17cb:110e）修复进展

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
