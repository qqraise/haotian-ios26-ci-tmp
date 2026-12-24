# 對齊 Mainline 與 iola1999/hackios-xnu-kernel 的 Wi-Fi 路線探索（2026-12-24）

狀態：**只做上游對照與方案，不改內核、不改手機**。B4 仍為「未通過、根因已定位在自寫 MHI／臨時 ath12k 架構」，現行基線仍是 `b24f07fc`／kernel `f1ede8bd`。

## 1. 這次看了什麼

| 對象 | 版本 | 用途 |
|---|---|---|
| `anfishes/XiaoMi15pro-Mainline` | `8e983efe`（2026-12-07） | 同機型的 Linux 主線移植（README 自述 Wi-Fi 7／WCN7860 `ath12k_wifi7` 於 2.4/5 GHz 可用；未獨立重跑） |
| `yzddmr6/linux-sm8750-piano` `piano/dev` | `7f8d6bed`（Makefile 為 Linux 7.2.15；README 寫 7.2.10-piano8） | Mainline 的 `ath12k`、MHI、QRTR、QMI 與 WCN7860 實際源碼 |
| `iola1999/hackios-xnu-kernel` | 遠端 `ce620f80`，本機 `3a77e8e` | 我們的內核上游；兩者只差 1 個 graphics 提交，**Wi-Fi 路徑沒有更新** |
| `haotian-port/wifi-unixnu`／`unixnu-wifi` | 既有提交 `c49a530`、`aa67d0d` | 既有的 UniXNU 完整棧方案（階段 0／1 只編譯、未鏈入） |
| 本機失敗日誌 | `.tmp/local-inputs/work/b4-wifi-run1/t0180.log` | 輪次 A／B 的 step 7／8 實機證據（不提交） |

> 提醒：Mainline 是第三方倉庫自述在真機可用；本輪沒有第二台手機或 Linux 環境可重跑，只當上游依據與程式對照，不當成我們的驗收證據。

## 2. 對照結果（誰負責哪一段）

| 層 | Mainline（Linux 7.2.15） | iola1999／K90 現況 | haotian 現行 |
|---|---|---|---|
| WCN7860 PCI 探測 | `ath12k/wifi7/pci.c`：`WCN7860_DEVICE_ID 0x110e`、`0x3278` window、HW ver 2 → `ATH12K_HW_WCN7860_HW20` | `lx_pci.c` 手工設定 `hw_rev`、window、`lx_os_radio_*` | 已用 `sensor-wifi` 適配（`fb_haotian=1`／0x110e） |
| WCN7860 HAL／hw 表 | `wifi7/hal.c` `[WCN7860]` 指向 `hal_qcc2072_ops`、`hal_desc_qcc2072`；`wifi7/hw.c` `wcn7860 hw2.0` 條目（`WCN7860/hw2.0`、aux ucode、QCC2072、CE 9、MHI wcn7850 等） | Linux 7.0.14 已有 QCC2072 HAL，但無 0x110e 條目 | 由 `0004-wcn7860-peach.patch` 回移相同的 HW entry、hal entry、QMI 路徑 |
| MHI 主機 | Linux `drivers/bus/mhi/host`（`mhi_register_controller`／`mhi_prepare_for_power_up`／`mhi_sync_power_up`／`mhi_prepare_for_transfer`）；`boot.c` 自動在 `sbl_size` 偏移看到第二個 ELF 時略過前 512 KiB | `wifi/lx` **不編譯 Linux MHI**；`bsd/dev/mhi/mhi_pcie_fw.c` 手寫 BHI/BHIe、contexts、IPCR、step 8 | 手寫 step 7 成功（574 ms 進 mission mode），step 8 失敗 |
| MHI channel 設定 | `wifi7/mhi.c` `ath12k_wifi7_mhi_config_wcn7850`：IPCR 20/21 各 64、event_ring 1、`ee_mask=0x4`、doorbell burst disable；event ring 0/1 為 32/256；`buf_len=8192`、`timeout_ms=2000` | 手寫 `contexts()` 用 32/256、`IPCR_BUFFER=0x8000`；PEACH IPCR 預設 16，只有 `pcie_ipcr64=1` 才 64 | 輪次 B `pcie_ipcr64=1` 與輪次 A 日誌逐字相同，已排除「只改深度」 |
| QRTR／QMI transport | Linux `net/qrtr` + `mhi.c`，`qmi.c` 走 QRTR socket（`AF_QIPCRTR`） | `annibale_qrtr.c`／`annibale_qmi.c` 自寫 QRTR/QMI，介面照 Linux `qmi_*` | 同上游；step 8 通過前 ath12k 的 QMI 根本還沒開始跑 |
| 802.11 層／WPA | 正式 `mac80211`＋`cfg80211`＋用戶態 `wpa_supplicant` | `wifi/lx/src/lx_80211.c`／`lx_join.c`／`lx_wpa.c`：內核小型 station，自行做掃描、WPA2 四次握手 | 同上游；K90 上已工作，haotian 尚未走到 |
| PCIe 供電／GPIO | DTS `wcn7860-pmu`、`wifi@0`（`pci17cb,110e`）、`pcie0`／`pcie0_phy`、`wlan_enable` GPIO16、`swctrl` 18、`bt_en` PM8550 GPIO3、PERST 102、wake 104、各 LDO | `mhi_pcie_power.c`／`mhi_pcie.c` | 已按 `haotian.dtb`／`dada-v-oss` 適配；step 1–6 正常 |
| 韌體檔名 | `amss.bin`／`m3.bin`／`aux_ucode.bin`／`qdss.cfg`／`board-2.bin` 或 `board.bin`／`regdb.bin`；`WCN7860/hw2.0` | `mhi_pcie_radio_file()` 把 Android 檔名映射到 Linux 請求名 | RAM 盤 `fw/` 已放 Android 原檔名；由 kernel 映射（`bd_o2.elf`→`bdwlan.elf`、`regdb_xiaomi.bin`→`regdb.bin` 等） |

## 3. 關鍵發現

1. **Mainline 的優勢不是再換一顆驅動版本，而是整條 Linux 標準傳輸鏈**：它用 Linux MHI host + Linux QRTR/QMI + mac80211/cfg80211 + wpa_supplicant。`iola1999/hackios-xnu-kernel` 從 K90 繼承的是「手寫 PCIe/MHI + 自寫 QRTR/QMI + 精簡 802.11」，K90（WCN7850 `0x1107`）能跑，但 PEACH（WCN7860 `0x110e`）在 step 8 就出事。
2. **實機失敗點很集中**：`b4-wifi-run1/t0180.log` 顯示 step 7 的 BHI/BHIe 上傳與 mission mode 都正常（`amss20.bin` 6,930,496 B、BHIe offset `0x80000`、13 entries、`done after 574 ms`、EE=2/state=2）；接著 `mhi_pcie_ipcr()` 設定 channel 20/21 並送 `MHI_CMD_START_CHAN` 後，於 uptime `37337 ms` 收到 event ring 0 狀態變更，`MHI status 0xff05`、EE=3 (RDDM)、`ERRDBG2/3=0xcafecace`、`channel 20: no answer`，ath12k 報 `failed to power up :-5`。PMIC PON 無異常，不是供電。
3. **我們的手寫 step 8 與 Linux MHI 流程有明確差異，正好在失敗點**：
   - Linux 在 mission mode transition 會 `mhi_create_devices()`，讓 QRTR-MHI 驅動 probe，再由 `mhi_prepare_for_transfer()` → `mhi_prepare_channel()` → `mhi_init_chan_ctxt()` + `mhi_device_get_sync()`（會拉著 device wake／wake DB 127）→ `mhi_update_channel_state()` 送 `START_CHAN` 並等完成；我們的 `mhi_pcie_radio_boot()` 是 step 7 → 直接 `mhi_pcie_ipcr()` 手動填 channel context、送 `START_CHAN`、等 2 秒，**wake doorbell 127 還放在 `mhi_pcie_ipcr()` 成功之後**（`mhi_pcie.c` `mhi_pcie_radio_boot()`）。
   - Linux 在開機前 `mhi_init_dev_ctxt()` 就把所有 configured channel 的 context 寫成 DISABLED（含 chtype/erindex），mission mode 後才在 `mhi_init_chan_ctxt()` 改成 ENABLED；我們是開機 contexts 全零，step 8 才寫 channel 20/21。
   - Linux 用完整 MHI event/PM 狀態機（M0/M1/M2/M3、SYS_ERR/RDDM、command completion、QRTR 的 skb 回收）；我們用 `events_ack()`／`events()` 輪詢與固定 2 秒等待。
   - Linux MHI 版本差異（UniXNU 鎖的 7.0.14 → Mainline 7.2.15）主要是記憶體配置整理、`mhi_soc_reset()` 加一次 read flush 等，**不是決定性差異**；重點是換成標準 MHI host 流程。
   - 原廠 Android/QCA MHI 日誌（`haotian-port/wifi-peach-20261215/evidence/20261221/haotian-mhi-selected.log`）可作旁證：`mhi_fw_load_handler` 印 `tme_supported_image:True`，接著 `mhi_init_bw_scale`（事件環 2）與 `mhi_init_host_notification`，然後 `channel 20/21 state change to START successful`。原廠比我們多開一個帶寬縮放事件環與 host notification DB；但 Mainline `ath12k_wifi7_mhi_config_wcn7850` 只有 2 個事件環也自述可用，且既有 `HAOTIAN-MHI-20261221.md` 已指出不能只盲目增加四事件環。此處只列為 M1 失敗時的診斷線索，不先改。
4. **Mainline 7.2.15 的 `ath12k` WCN7860 並非可直接原樣照抄**：它已含 `wifi7/pci.c`、`hw.c`、`hal.c`、QCC2072 HAL、aux ucode／QDSS／MHI 設定，但 `qmi.c` **沒有** 我們 `0004` 補丁裡的 TME-Lite `0x5B`（`tmel_peach_20.elf`）；本機 Android 原廠 `cnss2` 確實依賴它，且檔名是 `qdss_trace_config_v2.cfg` 而不是 Mainline 的 `qdss.cfg`。所以對齊時要合併，不是蓋掉。
5. **iola1999 上游本身沒有新 Wi-Fi 解法**：`3a77e8e..ce620f8` 只有 1 個 graphics commit；不能靠升級上游直接修 B4。它的價值是保留已經在 haotian 驗證過的板級層（PCIe／SMMU／lowdma／Apple80211／`en0`／`annibale_sta`）與 K90 的 LinuxKPI 框架。
6. **既有 UniXNU 路線仍是完整方案的另一端**：`Ath12kWifi@aa9a1b0` 已用 Linux 7.0.14 的 MHI host、`ath12k/mhi.c`、`wifi7/mhi.c`、mac80211/cfg80211、QMI 與 wpa_supplicant，只是還要補 `nw_board` 板級、iOS `en0`/Apple80211 橋接與 supplicant launchd；且它鎖 7.0.14，還沒有 WCN7860 條目（仍要套 `0004` 等）。階段 1 只編譯 128 物件、未鏈入。

## 4. 推薦路線：以「最小替換」把 MHI 對齊 Mainline/iola1999，不必先搬整條 UniXNU

目標：保留 iola1999 的 `wifi/lx` 外框、`annibale_lx`/Apple80211/`en0`、既有 `lx_80211`/`lx_wpa` 站點與 haotian 板級層；只把 **PCIe 之後的 MHI／IPCR 傳輸** 換成 Mainline／UniXNU 已驗證的 Linux MHI host 流程，先讓 PEACH firmware 不再在 step 8 進 RDDM。

### M0 — 來源鎖定／骨架（主機；不碰手機）
1. 固定來源：Mainline 的 `ath12k` WCN7860 支援（`linux-sm8750-piano@7f8d6be` 的 `wifi7/{pci,hw,hal}.c`、`wifi7/hal_qcc2072.c`、`core.h`、`qmi.c/h`），MHI host 可用已存在 `Ath12kWifi` 鎖定的 Linux 7.0.14（與 7.2.15 功能差異已核對）或直接用 Mainline 7.2.15 的 `drivers/bus/mhi/host`；兩者取一並寫進 lock（URL、commit、SHA256），源碼只在 build/cache，不提交第三方源碼／韌體。
2. 新增 `haotian-port/.../apply_mhi.py`／build 步驟（對固定上游做錨點替換）：在 `wifi/lx` 端編譯 Linux `mhi/init.c`、`main.c`、`pm.c`、`boot.c` 及 `ath12k/mhi.c`、`wifi7/mhi.c`；以 `lx_os_*` 提供 DMA arena（現有 lowdma 128 MiB）、時間、執行緒／鎖、log、中斷輪詢（沿用 `lx_irq_runs` 的輪詢或假 IRQ，不先依賴 GIC SPI）。
3. 把 `lx_pci.c` 的 `power_up` 改成 `mhi_prepare_for_power_up()` → `mhi_sync_power_up()`；由 MHI 的 IPCR channel 回呼接上既有 `annibale_qrtr.c`（或直接用 Linux `net/qrtr/mhi.c` 的同樣 endpoint 邏輯）餵給 `annibale_qmi.c`，不再呼叫手寫 `mhi_pcie_fw.c` 的 step 7/8 與 `mhi_pcie_ipcr()`。保留 `mhi_pcie_power.c` 的 root complex／PHY／PERST／BAR0／SMMU bypass 與 `mhi_pcie_radio_memory()`。
4. 主機測試：新增 `test_align_mhi.py`（或擴充 `wifi-peach-20261215/test_mhi_layout.py`）——對 Linux MHI host 編譯、檢查 PEACH `wifi7/mhi` 設定（IPCR 20/21 64、event 32/256、buf 0x8000、門鈴 disable）、輸出 channel context/command 序列與 Mainline 對照；把新流程改回手寫舊值時測試必須失敗；CI `kernel.yml` `wifi=yes` 綠。
5. 不動：`sensor-wifi/apply_kernel.py` 的供電、PDC、窗口、熱重置、BHIe 分段（PEACH 前 512 KiB SBL 略過由 Linux MHI 的 `boot.c` 第二 ELF 判斷接手，舊測試仍保留作等價檢查）；不改 loader／分區／`battery_readonly=1`。

### M1 — 單一變因實機輪（180 s；風險閘門）
- 同一 RAM 盤 `ramdisk-wifi-sb26.apfs`（`f30ea68c`）、同一 `pcie=10 pcie_power=1`、同 PEACH 固件、同 loader `dsu-batt-ab-03`；只換內核（新 MHI host）。
- 判讀：step 7／8 日誌不出現 `SYS_ERR`／`RDDM`；看得到 IPCR channel 20/21 啟動完成、QRTR HELLO／WLFW 服務（69）、`FW_READY`、`ath12k` radio registered；手機存活 180 秒、`android_restored: true`。
- 若卡死或 Ctrl 無法回話：立即回退 `f1ede8bd`／`b24f07fc`；同一個失敗點再現兩次且無新證據就停下來交日誌與兩個候選。

### M2 — 驅動側再對齊（只在 M1 仍需時才做，單一變因）
- 若 M1 已過 MHI 但卡在 ath12k／QMI／WMI，再把 `wifi/lx` 的 `ath12k` 從 7.0.14 升到 Mainline 7.2.15 的 WCN7860 路徑，或只合併其 `wifi7/pci.c` 與 `hw.c` 差異；**保留** `0004` 的 TME-Lite 0x5B、`0005` 監管域與 `mhi_pcie_radio_file()`／新 platform 的韌體別名表（`tmel_peach_20.elf`、`qdss_trace_config_v2.cfg`、`phy_ucode20.elf`、`aux_ucode20.elf`、`bd_o2.elf`、`regdb_xiaomi.bin`）。

### M3 — 站點／聯網與回歸
- MHI＋driver 成功後先用現有 `lx_80211`／`lx_wpa` 做掃描／WPA2 加入（Settings 由用戶在場提供網路），日誌看 `THE NETWORK IS JOINED`、`en0` link up、DHCP；再跑 300 s＋`oem stop` 回 Android 與音樂／相簿回歸。
- 若精簡站點在 haotian 上失敗，才啟用既有的 UniXNU 完整 mac80211/cfg80211＋wpa_supplicant（`haotian-port/wifi-unixnu/PLAN-20261224.md` 階段 2–4）作為備援；兩者不同時改。

### M4 — 證據與文件
- 每輪記錄內核／loader／payload／ramdisk SHA256、`oem log`、`getvar result`、監控 JSON、PMIC PON；更新 `STATUS.md` 與 `haotian-port/DRIVERS-20261217.md`；B4 只有經「實機日誌＋用戶確認」才改為通過。

## 5. 為什麼不是直接套 Mainline 7.2.15 或等 iola1999 上游

- 直接套 Mainline 7.2.15：XNU 內核沒有 Linux `device`/PM/IRQ/QRTR 子系統可用，`ath12k` 依賴的 LinuxKPI 缺口比 iola1999 `wifi/lx` 目前提供的多很多；等於重做 UniXNU 的階段 2–3，成本更高。
- 只等 iola1999 上游：上游 Wi-Fi 沒動，且它只驗證 K90 WCN7850；haotian 的 PEACH 與 WCN7860 需要我們自己的板級 patch。
- 只移植 UniXNU 的 QMI patch（已做，`53ca821` → `aa67d0d` 回退）：兩次上機卡 75%、無日誌，已證實不可獨立移植；本方案不重試。
- 只改 `pcie_ipcr64=1`（輪次 B）或 MHI 欄位（候選 2）：已實機排除，不重試。

## 6. 主要風險與待決策

| 風險 | 影響 | 對策 |
|---|---|---|
| Linux MHI host 需要的 LinuxKPI 比目前 `wifi/lx` 多（workqueue、completion、device/sysfs、DMA、timer） | 編譯失敗或行為不等價 | 以 `wifi/lx/include` 與 `wifi/lx/patches` 最小 shim；先以 host compile＋Mock DMA 測試；只編 `init/main/pm/boot`，不用 `pci_generic` |
| 128 MiB lowdma 的配置語意（對齊、coherent、釋放） | DMA 失敗或裝置讀到錯位 | 用現有 `mhi_pcie_radio_memory` 對齊配置器；輸出用量峰值；先不改 loader |
| PEACH 對 wake／channel context／QMIC 時序敏感 | 仍 SYS_ERR | 用 Linux MHI mission-mode→device probe→prepare 流程與 wake DB，不再手寫 step 8；固定點失敗兩次即停 |
| 韌體名稱／TME-Lite 差異 | FW_READY 卡住或 QMI 拒絕 | 保留 `0004` QMI 0x5B、`qdss_trace_config_v2.cfg` 與現有 `fw/` 別名；不動 RAM 盤參數 |
| 站點層改動太大 | 回歸 K90／B2 | 第一版不動 `lx_80211`／`lx_wpa`；站點問題另案，不與 MHI 同輪 |
| 第三方源碼／韌體誤提交 | 違反倉庫規範 | 只提交腳本／lock／測試／文件；源碼在 build/cache；韌體只從手機取、放 `.tmp` |

### 開工前想請你確認的選擇
1. 先走「M0–M1 最小 MHI 替換（保留 iola1999 外框與 `lx_80211`）」，還是直接延續既有 UniXNU Ath12kWifi 完整棧階段 2？建議先走前者，變因小、可獨立驗證 step 8。
2. MHI host 來源要鎖 Mainline 7.2.15 `drivers/bus/mhi/host`，還是用 UniXNU 已鎖的 Linux 7.0.14（同功能）？建議鎖一份並寫入 lock；`ath12k` 第一輪先維持現有 7.0.14+0004，不同時升 7.2.15。
3. M1 需要一次手機時段（180 秒，B4 仍維持未通過；首次上機請你在場以便回報狀態與必要時 `oem stop`）。
