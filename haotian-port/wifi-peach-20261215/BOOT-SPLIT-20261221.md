# PEACH 的 BHIe 必須跳過 SBL（2026-12-21）

狀態：主機測試通過，尚未以本修復完成實機聯網驗收。

既有 session04：BHI 成功，BHIe 成功，EE 仍停在 SBL=1、MHI M0，約 20 秒後等候 mission mode 逾時。這代表傳輸成功，不能證明傳輸的內容及範圍符合晶片協定。

## 原廠依據

- [cnss2/pci.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/wlan/platform/cnss2/pci.c)：`cnss_is_tme_supported()` 明確包含 `PEACH_DEVICE_ID`；`cnss_pci_register_mhi()` 設定 `sbl_size = SZ_512K`、`seg_len = SZ_512K`、`tme_supported_image`。
- [平台 MHI host/boot.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/bus/mhi/host/boot.c#L527)：`mhi_fw_load_handler()` 在 BHI 成功後，對 `tme_supported_image` 設定 `fw_data = firmware->data + sbl_size`、`fw_sz -= sbl_size`，再建立 BHIe 向量。
- 通用 GKI 的同名檔案沒有這個平台擴充，因此僅對照 common kernel 會漏掉此差異。

## 修改

先執行 `sensor-wifi/apply_kernel.py`，再執行本目錄的 `apply_kernel.py`。兩個內核來源目錄均處理；先驗證所有來源，才寫入，重複執行不變。

- PEACH `0x110e`：BHI 仍傳第一段；BHIe 使用 `seg_pa + 1`、`size - 512 KiB`。
- K90 `0x1107`：BHIe 仍傳整個檔案。
- PEACH 檔案不超過 512 KiB 時拒絕啟動；空向量同樣拒絕。
- 額外列印 BHIe payload offset、大小及向量數。
- 不更改固件內容、驗證機制、版本守衛或逾時設定。

本機 session04 的 amss20.bin 為 6,930,496 bytes，修正後 BHIe 應為 **6,406,208 bytes / 13 entries / offset 0x80000**；原先錯誤為 6,930,496 bytes / 14 entries / offset 0。

## 驗證

`test_boot_split.py <kernel-tree>` 抽取實際變換後的 C 區塊，與內核原有 `mhi_boot.c` 一起，以 clang C11、`-Wall -Wextra -Werror -fsanitize=address,undefined` 編譯執行。

涵蓋 PEACH/K90、SBL 邊界前後、精確整段、尾段、兩種實機固件長度、最大 32 段、非連續 DMA 位址、向量總長、BHI 仍使用第一段，以及 DMA 成功不會提前判定 mission mode 成功。把偏移改回 0 後，同一測試必須失敗。CI 已加入此測試。

待實機確認：先看到上述 payload 記錄，再檢查 EE 進入 AMSS/WFW、QMI FW_READY、網卡註冊、掃描、關聯及網頁流量。此協定差異有明確原廠依據，但目前仍不能宣稱它是所有後續阻塞的唯一原因。
