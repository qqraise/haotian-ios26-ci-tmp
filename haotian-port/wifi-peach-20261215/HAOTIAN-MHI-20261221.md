# 以本機原廠資料適配 PEACH MHI（2026-12-21）

狀態：本機 Android root 唯讀取證完成；本次 MHI 適配的主機 C/ASan/UBSan 測試通過，尚未實機驗證。

## 直接來自本機的證據

重新啟動 Android 後，採集這台 haotian 的 `/sys/firmware/fdt`、原廠開機 dmesg、MHI/CNSS IPC 記錄、regulator summary 及 CNSS 狀態。原始資料僅保存在本機，不公開；下列摘錄不含 MAC、序號或憑證。

| 項目 | 本機已確認的值 |
|---|---|
| PCI | vendor 0x17cb、device 0x110e、revision 1 |
| 驅動 | `qca_cld3_peach_v2`；原廠拒絕為 0x1107 或晶片版本 1 構建的驅動 |
| 主固件 | `peach/amss20.bin`；MHI IPC 明確列印 `tme_supported_image:True` |
| 板級 / 監管檔 | `peach/bd_o2.elf`（125288 bytes）、`peach/regdb_xiaomi.bin`（24278 bytes） |
| IPCR | 通道 20/21 均啟動成功；RX buffer 0x8000 bytes，原廠 CNSS 配置 64 個元素 |
| MHI 擴充 | 原廠初始化帶寬縮放事件環 2、host notification doorbell；時間同步設定失敗後仍能完成 Wi-Fi 初始化 |
| 本機原廠狀態 | `QMI_WLFW_CONNECTED`、`FW_MEM_READY`、`FW_READY`、`DRIVER_PROBED` |
| 裝置樹 | `/soc/qcom,cnss-peach@b0000000`、supported-ids=0x110e；WLAN_EN=GPIO16，host/dev SOL=GPIO202/203 |
| PDC | s5f 電壓 upval/dwnval 均為 876 mV，與既有 haotian 電源適配一致 |

## 源碼依據與修改

使用適用小米 15/15 Pro 的官方 `dada-v-oss`，而不是以 K90 的資料推定本機需求：

- [MiCode WLAN pci.c，0e5909a09a43e4d86f82d7ef9dbde2541b4b61c4](https://github.com/MiCode/vendor_qcom_opensource_wlan/blob/0e5909a09a43e4d86f82d7ef9dbde2541b4b61c4/platform/cnss2/pci.c)：`cnss_mhi_channels_no_diag` 的 IPCR20/21 深度均為 64，事件環 1，傳輸方向 TO/FROM_DEVICE，`buf_len=0x8000`。
- [MiCode MHI init.c，afb5a488a44e7e980b2ef7b4c145703cfcb7aac5](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/afb5a488a44e7e980b2ef7b4c145703cfcb7aac5/drivers/bus/mhi/host/init.c#L132)：註解明確說明 MHI 環須按環長度對齊；`mhi_alloc_aligned_ring()` 依 `len` 對齊 DMA 位址。

12-21 的移植版實機記錄中，第二個事件環的 base 為 `0xcbf8a200`、長度 4096，未符合 4096-byte 對齊。本次對 PEACH 的每個事件環先依其長度對齊，再設定上下文與門鈴。K90 的配置保持原狀。

IPCR backing arrays 擴大到 64；`pcie_ipcr64=1` 僅對 PEACH 啟用本機深度，K90 仍為 16。不帶此開關時保持 16，便於將「修正環地址對齊」和「改用本機 IPCR 深度」分兩輪驗證，避免把兩個變因混為同一結論。這是過渡測試安排；本機 64 元素配置尚未完成實機驗收。

沒有照搬原廠四個事件環：帶寬縮放與衛星 offload 需要對應協定處理，不能只增加數量。也不能僅憑這些差異就斷言它們造成先前的 `0x3086`。先驗證已知環對齊缺陷，再依實機記錄處理其餘差異。

## 主機驗證

`test_mhi_layout.py <kernel-tree>` 抽出實際變換的 `contexts()`、IPCR 選擇函式及 backing array 宣告，以 clang C11、嚴格警告及 ASan/UBSan 編譯執行。檢查 PEACH 兩個環的對齊、互不重疊、上下文與門鈴一致、32 KiB 上下文區域界限、IPCR 開關值 0/1/2、K90 布局保留。移除對齊或把啟用後深度改回 16，同一組測試均會失敗。

既有 BHI/BHIe 分段測試仍通過。先前的 BHIe 修復已實機確認可在 575 ms 進入 AMSS；它不代表後續 MHI、QMI 或聯網適配已完成。
