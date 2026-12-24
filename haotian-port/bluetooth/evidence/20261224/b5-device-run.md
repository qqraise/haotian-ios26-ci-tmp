# B5 藍牙 WCN7861 PERI 實機通過（2026-12-24）

證據級別：**實機日誌**（B5 完成標準：`bt: done: … LE devices in 10 s`）。
尚未做 iOS `bluetoothd` 實際掃描/配對（需要 `BLUETOOTH=1` 用戶態，見 `bluetooth/README.md`）。

## 硬體與輸入盤點（唯讀）

- Android 活動槽 `_a`；在全新 idle loader `dsu-batt-ab-03` 用 `read_firmware_fat.py --partition bluetooth_a --list /image`：
  - `brhperifw20.tlv` 19,884 B、`brhperinv20.bin` 741 B、`brhbtfw20.tlv` 227,932 B、
    `brhbtnv20.bin` 13,439 B（另有 `brhbtnv20.b{2e,34..39,3e,41}` 變體）；
  - 同時存在 `gng*` 另一套，但本機 PEACH 使用 `brh*` + `tmel_peach_20.elf`。
- `bluetooth_b` 目前不是 FAT volume（`not a FAT volume boot sector`），不影響 `_a`。
- 從 `modem_a` `/image/peach` 先前已取出的 Wi-Fi 固件與 `tmel_peach_20.16/elf` 共用。
- `build_ramdisk.py --fw-dir <b5-fw>` 產出 `ramdisk-wifi-peri.apfs`（14,864,384 B，
  SHA256 `682aab77dac2e334029d17464b6efc93c4c89a2d2f6435d8cacc44936287f967`），
  preflight 選中 `Bluetooth: WCN7861 PERI (brh*)`。

## 本地 CI 內核說明（重要）

依使用者要求改用本地 CI 編譯（未等雲端 Actions）。本地 macOS Xcode 26.3（Apple clang 17.0.0）建出的
`hackios-xnu-kernel` 在開機 `minicrypto` 失敗：

```
PANIC: minicrypto: sha384 self-test failed @mc_provider.c:505
```

原因是 `xnu/files/osfmk/minicrypto/mc_ce_arm64.c` 的 SHA-512 inline asm 在 `#ifdef KERNEL` 分支漏列
`v0..v4` clobber；本機編譯器寄存器分配受影響。**僅在本地建置工作樹**把它們補進 clobber 清單後即可開機
（本地工作樹 `xnu/files` 與 `xnu-src` 兩份同步修改）；這不是 B3/B5 改動，也沒有提交到本倉庫。
修正前本地內核 `e011a186…` 會 panic；修正後本地內核（含 B5 PERI 最終調整）為
`7041f81ba949cf4ca320a5dbb21bc49a809882a8d01fe6efdb6ad1dbbcbe672e`。
本地 CI 工作樹另需 `python3` 指向 `/opt/homebrew/bin/python3`（3.14）。

## 第一次 PERI 實機失敗與修正

- 第一次（本地內核 `61de0d60…`，payload `payload-b5-test2.bin` `5d043d6a…`）：
  `WCN7861 PERI GET_VERSION PASSED! status=0 product=0x21 patch=0x6d58 rom=0x200 soc_id=0x40210200`，
  但 `PERI baud8m timed out`、`PERI baud 8M failed (st=0)`。
- 修正（只動 PERI 路徑，K90 legacy 與 gng* 不變）：
  `annibale_bt_uart_rfr_hold()` 只寫 `SE_UART_MANUAL_RFR(0x2ac)=0x80000002/0`（不順便改
  `TX_TRANS_CFG`）；`annibale_bt_uart_set_baud_8m()` 改成只 cancel S (RX)、等待 2 ms、清空 RX FIFO 與 S IRQ、
  再寫 128 MHz RCG／divider；RCG 等待改為 500×100 us；log 加 `m/n/d/clk`。
  主機測試 `test_peri.py` 同步驗證 `rfr-hold`/`rfr-auto`/markers 與 idempotent。

## 最終通過輪（本地內核 packed）

- 內核：本地 CI 源 `7041f81b…` → `audio/pack_kernel.py` 後
  `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8`。
- RAM 盤：`ramdisk-wifi-peri.apfs` `682aab77…`（560 服務、sb26 dylib、21 個 fw 檔）。
- 载荷：`payload-b5-final.bin` `6dd1620f567039d470dd18f1cabf2b5d85d3ba52ec1a5c0f0ac4cbd2eed3946d`
  （`--wifi --bt 3 --wifi-mac-file … --return-after 0`，cmdline 含
  `pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1 pcie_bt_en=1 bt=3 pcie_sleep_clock=board pcie_smps_hpm=1 pcie_aop_pdc=1`）。
- 監控：`boot_autolock_monitor.py --fingerprint f61fa44841707782`，output `b5-final-run1`；
  `survived_seconds: 40`、`result_after_stop: returned 1139229 0`、`android_restored: true`。
- 關鍵日誌（`b5-final-run1/final.log`）：
  - `pcie: power: haotian wcn_sw GPIO18/19 -> func1 (0x5 0x5)`
  - `bt: WCN7861 PERI GET_VERSION PASSED! status=0 product=0x21 patch=0x6d58 rom=0x200 soc_id=0x40210200`
  - `bt: uart: switched to 8000000 baud (128 MHz GPLL0_MAIN * 16/75, div 1, RCG cmd=0x2 cfg=0x2101 m=0x10 n=0xffc4 d=0xffb4 clk=0x11)`
  - `bt: WCN7861 PERI 8 Mbps ACK PASSED! (st=0x1)`
  - `bt: PERI loaded /fw/brhperifw20.tlv (19884 B, 82 segs) in 62 ms`
  - `bt: PERI loaded /fw/brhperinv20.bin (741 B, 4 segs) in 16 ms`
  - `bt: WCN7861 PERI RESET + NOTIF PASSED!`
  - `bt: WCN7861 TME-L LOAD + NOTIF PASSED!`
  - `bt: WCN7861 ACTIVATE BT PASSED! (st=0)`
  - `bt: HCI loaded /fw/brhbtfw20.tlv (227932 B, 938 segs) in 671 ms`
  - `bt: HCI loaded /fw/brhbtnv20.bin (13439 B, 56 segs) in 398 ms`
  - `bt: WCN7861 post-FW HCI_Reset PASSED!`
  - `bt: WCN7861 LIVE BD_ADDR 02:41:4e:4e:00:02 (patch 0x6d58 -> 0x80ab)`
  - `bt: scan: done: 2543 reports, 29 devices`
  - `bt: done: ROM 20 board 0x4254, brhbtfw20.tlv + brhbtnv20.bin, address 02:41:4e:4e:00:02, manufacturer 0x1d, 29 LE devices in 10 s`
- 同輪亦可見 `minicrypto: CE caps: ... SHA512=1` 與 `minicrypto: registered ...`，無 panic。
- 備註：`edl_bid` 在本機固件回傳 ASCII NVM label（`BTFW.GANGES...`），現有 parser 把前兩字 ASCII 當
  `0x4254` 印出、查找 `brhbtnv20.b54` 不存在而正確回退 `brhbtnv20.bin`；此為 log 顯示瑕疵，不影響本輪通過，
  後續可把非數值 label 視為 0（未在本輪改動以保留已驗證行為）。

## 備份/排除

- B5 已在活動槽 `_a` 的 `bluetooth_a` 固件與本機 WI-FI/藍牙共用固件上完成；沒有 flash/erase/slot 更改。
- 未上 `bt=4`（iOS `bluetoothd`）；只驗證到 kernel 的 LE scan（B5 完成標準）。
