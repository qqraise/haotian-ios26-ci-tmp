# haotian 蓝牙（WCN7860 / WCN7861 Peach v2）

K90 内核自带蓝牙启动代码（`annibale_bt_hci.c`，`bt=1..4`），但只认 K90 的 WCN7850：固件名 `hmtbtfw20.tlv`、
`hmtnv20.*`。haotian 的实际芯片是 **WCN7861 / Peach v2（PCI 0x110e）**，仓库里保留两套固件路径，
`apply_kernel.py` 按 PCI ID `0x110e` 选择 haotian 的做法，K90 完全不变：

## 两条 haotian 路径

1. **WCN7861 PERI（优先）**：fw 目录里出现 `brhperifw20.tlv`/`brhperinv20.bin`/`brhbtfw20.tlv`/`tmel_peach_20.elf`/
   `brhbtnv20.*` 之一，或显式传 `bt_peri=1` 时选中。冷启动 UART 在 PERI（TX `0x31` / RX `0x34`），
   依次做 `0xFD→0xFC` wake、`GET_VERSION`、`ARBITRATE`、切 8 Mbps（128 MHz GPLL0_MAIN×16/75，div 1，
   `SE_UART_MANUAL_RFR=0x80000002` 保护）、下载 `brhperifw20.tlv`（19,884 B）/`brhperinv20.bin`（741 B）、
   PERI reset、TME-L select + `tmel_peach_20.elf`（56,752 B）、`ACTIVATE BT`，再走标准 EDL/H4 下发
   `brhbtfw20.tlv`（227,932 B）/`brhbtnv20.<board>`（动态 tag 2/17/27），最后 HCI Reset、读版本与 BD_ADDR、
   做 10 s LE scan。依据：同一台手机的主线/`haotian-hakios` 硬件日志（`.tmp` 外部参考，不提交其补丁）。
2. **旧 `gng*` H4 路径（fallback）**：fw 目录只有 `gngbtfw20.mbn` / `gngbtnv20.*` 时使用现有 WCN7860 逻辑
   （ELF rampatch 整份下发、3 Mbaud 前告知 peripheral core）。如果实机取到的是 `brh*`，请用上面 PERI 路径。

## 硬件前置（已写进代码与 `build_payload.py --bt`）

- `pcie_sleep_clock=board`：在 `mhi_pcie_power.c` 把 PMK8550 GPIO3（SPMI `0x0ba`）设为 32.768 kHz `alt_sleep_clk`；
- `pcie_smps_hpm=1`：切换型供电器投票到 HPM（mode=7）；
- `pcie_aop_pdc=1`：向 AOP 发送 haotian 的 `wlan_pdc s5f` 4 条消息（`s5f 876`）；
- haotian (`fb_haotian=1`) 的 `BT_EN` 序列：先把 TLMM GPIO18（`wcn_sw_ctrl`）/GPIO19（`wcn_sw`）切 func 1
  （EGPIO pad 保留 bit11，并置 APPS bit12）；BT_EN 拉低 150 ms（此时 WLAN_EN 低）、拉高、等 GPIO18 高（最多 200 ms）
  再 settle 150 ms；
- 串口 SE14（`0x898000`，GPIO24–27，wrapper 2 SE6）：PERI 模式 CTS/RFR 下拉、TX/RX 上拉，
  RX RFR watermark 间隔 4，`RX_STALE=220`，初始化后切 8 Mbps。

## 试用（需要接线前先只读确认槽位与文件）

1. **先只读盘点**当前活动槽（AGENTS §6：目前 `_a`）的蓝牙分区，不要沿用旧文档 `bluetooth_b` 的假设：
   ```sh
   python3 haotian-port/wifi-peach-20261215/read_firmware_fat.py \
     --partition bluetooth_a --serial xnuloader --loader-version dsu-batt-ab-03 --list /image
   # 同样列出 bluetooth_b 对照；看 /image 里是 brh* + tmel_peach_20.elf 还是 gng*
   ```
   如果实际是 `brh*`，取出 `brhperifw20.tlv`、`brhperinv20.bin`、`brhbtfw20.tlv`、`brhbtnv20.*`（`tmel_peach_20.elf`
   与 Wi-Fi 共用已取出）放进 RAM 盘 fw 目录；如果是 `gng*` 则保留现有两文件。
2. 用 `build_payload.py --wifi --bt 3`（`--wifi` 会打开 `pcie=10 pcie_power=1`；`--bt` 自动追加
   `pcie_bt_en=1 bt=3 pcie_sleep_clock=board pcie_smps_hpm=1 pcie_aop_pdc=1`），RAM 盘 fw 里必须同时包含
   Wi-Fi 固件和完整的蓝牙固件集（preflight 会检查，缺项会拒绝打包）。`bt=3` 成功标志：
   `bt: done: … LE devices in 10 s`；PERI 路径还会看到 `WCN7861 PERI GET_VERSION PASSED`、
   `PERI 8 Mbps ACK PASSED`、`PERI RESET + NOTIF PASSED`、`TME-L LOAD + NOTIF PASSED`、
   `ACTIVATE BT PASSED`、`post-FW HCI_Reset PASSED`。
3. `bt=4` 才交给 iOS 的 `bluetoothd`，需要上游 `package.py` 的 `BLUETOOTH=1` 用户态部件，当前 RAM 盘没有。
4. 上机一律用 `boot_autolock_monitor.py --fingerprint f61fa44841707782`；有异响/发热/异常立即 `oem stop`。

## 主机测试（不需要手机/固件）

```sh
python3 haotian-port/bluetooth/apply_kernel.py <kernel-tree>
python3 haotian-port/bluetooth/test_apply_kernel.py <kernel-tree>   # 旧 gng* 路径与 K90 回归
python3 haotian-port/bluetooth/test_peri.py <kernel-tree>          # PERI + 8 Mbps + TME-L + H4/EDL + LE scan 模拟
```

`test_peri.py` 用主机模拟芯片验证完整 PERI 顺序，并检查 UART 引脚/watermark/8 Mbps 与
`mhi_pcie_power.c` 的 haotian pin/timing 变换可重复、标记存在。

## 實機結果（2026-12-24，本地 CI 內核）

活動槽 `_a` 的 `bluetooth_a` 實際為 `brh*` 套件；以 `build_payload.py --wifi --bt 3` + 本地 CI 內核
（`7041f81b…` → packed `a7ffe6e4…`）+ `ramdisk-wifi-peri.apfs` `682aab77…` 上機，`boot_autolock_monitor.py`
（指紋 `f61fa44841707782`）錄到：

```
bt: WCN7861 PERI GET_VERSION PASSED! status=0 product=0x21 patch=0x6d58 rom=0x200 soc_id=0x40210200
bt: WCN7861 PERI 8 Mbps ACK PASSED! (st=0x1)
bt: PERI loaded /fw/brhperifw20.tlv (19884 B) / brhperinv20.bin (741 B)
bt: WCN7861 PERI RESET + NOTIF PASSED!
bt: WCN7861 TME-L LOAD + NOTIF PASSED!
bt: WCN7861 ACTIVATE BT PASSED! (st=0)
bt: HCI loaded /fw/brhbtfw20.tlv (227932 B) / brhbtnv20.bin (13439 B)
bt: WCN7861 post-FW HCI_Reset PASSED! (patch 0x6d58 -> 0x80ab)
bt: done: … 29 LE devices in 10 s
```

證據與本地 CI minicrypto clobber 注意事項見 `evidence/20261224/b5-device-run.md`。B5 完成標準已達（`實機日誌`）；
iOS `bluetoothd`（`bt=4`）仍需用戶態 `BLUETOOTH=1` 部件，尚未驗證。
