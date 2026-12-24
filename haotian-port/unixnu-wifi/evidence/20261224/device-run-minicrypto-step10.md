# UniXNU 完整棧：實機除錯記錄（2026-12-24）

## 已修復的兩個問題

1. **minicrypto sha384 self-test panic（本地 CI 產物）**
   - 首次載荷 `8f00bc09`（內核 `1396a7da`）在 `EARLY_BOOT` panic：`minicrypto: sha384 self-test failed @mc_provider.c:505`
   - 根因：本機 Apple Silicon clang 交叉編譯的 `mc_ce_sha512_compress()` CE 路徑在 SM8750 上自檢失敗；純 C 標量 `sha512_compress_scalar()` 正確
   - 修復：`apply_minicrypto.py` 錨點替換 `mc_digests.c` 的 `sha512_compress()` 強制走標量路徑，`test_apply_minicrypto.py` PASS；載荷 `b537ac20`（內核 `dee2c199`）上機確認 `minicrypto: registered`，不再 panic
2. **step 10 未進入 UniXNU 棧**
   - `b537ac20` 上機：PCIe0 上電與鏈路正常（`the link is up`），但 `annibale_lx.c` 因 `mk-ath12k.sh` 停用而 `lx: THE DRIVER IS NOT BUILT IN ...`，`pcie: step 10: the driver starts (annibale_lx.c): 6`，未呼叫 `mhi_pcie_radio_boot()`
   - 修復：`apply_link.py` 錨點替換 `mhi_pcie.c:1150` 的 `annibale_lx_start()` → `mhi_pcie_radio_boot()`（後者已改為 `unixnu_wifi_board_start()` + `unixnu_wifi_sta_attach()`），`test_apply_link.py` PASS；本地內核 `585fd19d`、打包 `fa4c2a0a`、載荷 `68710f90`

## 第三次上機：loader firmware-fault（未解決）

載荷 `68710f90`，loader 日誌 `.tmp/local-inputs/work/b4-unixnu-run5/latest.log`：
```
UEFI EXCEPTION type=0 elr=cea39f50 esr=96000010 far=ccc00000 lr=cea39eb4 sp=a764b2a0 spsr=80000205
loader image base cea31000 (elr offset 8f50)
result: firmware-fault 0 cea39f50
```
- `esr=0x96000010` = 資料中止（translation fault level 0），`far=0xccc00000`
- 異常發生在 loader 自身（`elr offset 0x8f50`），`loader_04_fault_payload_nvram.inc:107-121` 記錄 `firmware-fault` 並進入有界 USB 服務視窗
- 無內核日誌；`oem dsu demand` 回 1（fault 狀態），`stage`／`oem run` 仍回 0 但 10 秒內即 fault

## 兩個候選原因（需用戶決定，不繼續猜改）

1. **板級 `nw_board` 存取的位址越界**：`unixnu_wifi_board_start()` 中 `mhi_pcie_ep_conf_read()`（新導出的 `ep_conf`，依賴 `mhi_pcie.c` 的 `conf` 映射）或 `u_msi_target` 的 `u_msi_pa` 在 step 10 期間讀寫了Loader 未映射的 `0xccc00000`，觸發資料中止
2. **loader 與內核並發存取 PCIe0 視窗**：`dsu demand` 與 step 10 上電／配置空間 remap 時序重疊（loader 的 `config_window()` 與內核 `mhi_pcie_power.c` 同時操作 region 0／iATU）；需按 `ANDROID-DRIVERS-20261217.md` 第 8 節核對 loader 與內核的 PCIe 視窗所有權

手機目前停在 loader `firmware-fault` 狀態，需用戶強制斷電重啟（或 host 請求 reboot）才能恢復。B4 仍「未通過」。
