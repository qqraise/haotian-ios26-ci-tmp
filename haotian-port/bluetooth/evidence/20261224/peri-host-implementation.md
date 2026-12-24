# B5 WCN7861 PERI 路徑實作（2026-12-24，主機測試）

## 背景
本機為 WCN7861 / Peach v2（PCI `0x110e`）。既有 `annibale_bt_hci.c` 只處理 K90 WCN7850 與
`gngbtfw20.mbn`/`gngbtnv20.*` H4 流程；`haotian-hakios` 同機硬體日誌顯示冷啟動在 PERI（TX `0x31`/RX `0x34`）、
需 8 Mbps、`brhperifw20.tlv`/`brhperinv20.bin`/`tmel_peach_20.elf`/`brhbtfw20.tlv`/`brhbtnv20.*`，以及
`pcie_sleep_clock=board`/`pcie_smps_hpm=1`/`pcie_aop_pdc=1`、`wcn_sw` GPIO18/19 func1、BT_EN 150 ms
放電/150 ms settle。

## 改動（全部在 `haotian-port/bluetooth/`）
- `annibale_bt_peri.inc`：PERI wake/GET_VERSION/8 Mbps/ARBITRATE/PERI fw+NVM/reset/TME-L/ACTIVATE BT、
  H4 EDL 版本與 board id、`brhbtfw20.tlv`/`brhbtnv20.*` 分段下載（動態改 tag 2/17/27）、HCI Reset、
  Local Version、BD_ADDR、IBS sleep/wake，最後做 10 s LE scan 或交 `bluetoothd`。
- `annibale_bt_uart_peri.inc`：SE14 128 MHz GPLL0_MAIN×16/75 div1 切 8 Mbps。
- `apply_kernel.py`：新增 `bt_hci_peri`、`bt_uart`、`bt_private`、`mhi_power_bt` 變換，寫入
  `xnu/files` 與 `xnu-src/...`（idempotent）；PERI 由 `bt_peri=1` 或 fw 目錄存在 `brhperifw20.tlv` 自動選中，
  否則保留 `gng*` 舊路徑；K90 行為不變。
- `test_peri.py`：主機 PERI 晶片模擬器，驗證命令順序、8 Mbps、TME-L、H4/EDL、NVM tag 改寫與 LE scan；
  同時檢查 UART/pin/clock 與 `mhi_pcie_power.c` 變換標記與 idempotency。
- `persist-var/scripts/build_payload.py --bt`：追加 `pcie_sleep_clock=board pcie_smps_hpm=1 pcie_aop_pdc=1`。
- `wifi-peach-20261215/preflight.py` + `test_preflight.py`：`bt=` 必須帶上述三個旗標與完整固件集
  （`brh*` 或 `gng*`；`tmel_peach_20.elf` 只由 Wi-Fi 需求觸發，不再單獨當成 PERI 偵測）。

## 驗證（主機測試，無實機）
- 在 temp tree 依序套 `sensor-wifi` → `wifi-peach` → `bluetooth`（套兩次確認 idempotent）：
  `test_apply_kernel.py` PASS、`test_peri.py` PASS（兩行 PASS）。
- `wifi-peach-20261215/test_preflight.py` 5/5 PASS。
- `wifi-peach-20261215/test_boot_split.py`、`test_mhi_layout.py`、`sensor-wifi/test_peach_window.py`、
  `test_peach_power.py`、`sensor-wifi/test_apply_kernel.py`（使用 Python 3.14）全部 PASS。
- 後續實機（`b5-final-run1`）已用本地 CI packed 內核 `a7ffe6e4…` 通過，見 `b5-device-run.md`。
  活動槽 `_a` 的 `bluetooth_a` 確認為 `brh*` 套件；首次 8 Mbps 失敗後在 PERI 路徑改用
  `annibale_bt_uart_rfr_hold()` 與 S-only stop，詳見 `b5-device-run.md`。
