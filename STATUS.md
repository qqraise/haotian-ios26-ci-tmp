## 2026-12-24 對齊 Mainline 與 iola1999/hackios-xnu-kernel 的 Wi-Fi 路線探索（只讀，不改內核／未上機）

- **B4 維持未通過**（基線 `b24f07fc`／內核 `f1ede8bd`）。對照 `anfishes/XiaoMi15pro-Mainline@8e983ef`、`yzddmr6/linux-sm8750-piano@piano/dev@7f8d6be`（Linux 7.2.15）與 `iola1999/hackios-xnu-kernel@ce620f8`（比本機 base 只多 1 個 graphics 提交，Wi-Fi 無更新）後，確認 Mainline 在 WCN7860 的關鍵是完整 Linux MHI host＋QRTR/QMI＋mac80211/cfg80211/wpa_supplicant；其 `wifi7/pci.c`／`hw.c`／`hal.c` 已有 `0x110e` WCN7860 條目（我們 `0004` 已回移大部分），但 Mainline `qmi.c` **沒有** TME-Lite `0x5B` 且用 `qdss.cfg`，對齊時必須保留 `0004` 的 TME-Lite／Android 韌體映射，不能整包照抄。
- 失敗點再確認：`b4-wifi-run1/t0180.log` 的 step 7 正常（`done after 574 ms`、EE=2），step 8 送 `START_CHAN` 後 `37337 ms` 出現 `MHI status 0xff05`／EE=3 RDDM／`ERRDBG2/3=0xcafecace`／`channel 20: no answer`。手寫 step 8 與 Linux MHI 的差異在於 Linux 走 mission-mode device probe→`mhi_prepare_for_transfer()`（含 device wake／wake DB 127、開機前預填 channel context、完整 PM/event 狀態機），而我們直接呼叫 `mhi_pcie_ipcr()` 且 wake 放在其成功後。
- **建議最小路線（待確認）**：保留 iola1999 `wifi/lx`、`annibale_lx`／Apple80211／`en0` 與現有 `lx_80211`／`lx_wpa` 站點，先把 MHI／IPCR 換成 Mainline／Linux 7.0.14 的標準 `drivers/bus/mhi/host`＋`ath12k/mhi.c`／`wifi7/mhi.c`（不改 RAM 盤、不升 ath12k 版本、不同時改站點），主機測試後單一變因上機 180 s；M1 仍卡才在下一輪升 Mainline 7.2.15 ath12k。完整分析、對照表、風險與待決策見 [EXPLORATION-20261224.md](haotian-port/wifi-mainline/EXPLORATION-20261224.md)；本輪未改任何內核、腳本、手機或 CI。

---

## 2026-12-24 B5 藍牙 PERI 實機通過（實機日誌）；B3 兩聲道輸入端診斷取得（待用戶分開聽）

- **B5 完成（`實機日誌`）**：本地 CI 內核（源 `7041f81b…`、packed `a7ffe6e4…`）+ `ramdisk-wifi-peri.apfs`（`682aab77…`，活動槽 `_a` 的 `bluetooth_a` 含 `brhperifw20.tlv`/`brhperinv20.bin`/`brhbtfw20.tlv`/`brhbtnv20.bin`，共用 `tmel_peach_20.elf`）+ `payload-b5-final.bin`（`6dd1620f…`，`--wifi --bt 3`）以 `boot_autolock_monitor.py`（指紋 `f61fa44841707782`）上機 40 s：`PERI GET_VERSION`（product `0x21`／patch `0x6d58`→`0x80ab`／rom `0x200`／soc `0x40210200`）、`8 Mbps ACK PASSED (st=0x1)`、`brhperifw20.tlv`＋`brhperinv20.bin`、`PERI RESET + NOTIF PASSED`、`TME-L LOAD + NOTIF PASSED`、`ACTIVATE BT PASSED (st=0)`、`brhbtfw20.tlv`＋`brhbtnv20.bin`、`post-FW HCI_Reset PASSED`、`LIVE BD_ADDR`、`bt: scan: done: 2543 reports, 29 devices`、**`bt: done: … 29 LE devices in 10 s`**；`android_restored: true`、無 panic。首次本土 CI 核心在 `minicrypto sha384 self-test` panic 是本地 Xcode 26.3 對 `mc_ce_arm64.c` 漏列 `v0..v4` clobber；僅本地工作樹補上（未提交本倉庫）。PERI 8 Mbps 首次失敗的修正是改用 `SE_UART_MANUAL_RFR(0x2ac)` 專用 hold、只 cancel S(RX) 並等 2 ms／清 FIFO、RCG 等待 500×100 us。證據：[b5-device-run.md](haotian-port/bluetooth/evidence/20261224/b5-device-run.md)。
- **B3 喇叭（實機日誌＋用戶確認，完成）**：本地 packed 內核 `a7ffe6e4…` + `payload-b3-inputpoll-fixed.bin`（`6f357758…`，`--audio --audio-tone --audio-diag`）`b3-inputpoll-run2`：`input poll` 捕獲 T 峰值 **18397**、B 峰值 **17555**，序列 T (`#0 t=50ms T=18397 B=0`) → B (`#2 t=340ms T=1 B=17515`) → both (`#4/#5 T=18397 B=17555`)，無保護停止、`android_restored: true`。追加重播 `b3-tone-listen2`（T 峰值 18407、B 峰值 17515）後用戶確認「可以了」，B3 完成標準（用戶確認兩顆喇叭有聲）達成。註：在 iOS 設定試聽系統鈴聲仍因另一個系統音頻路由缺口（`AVAudioSession` route 0 outputs、`AudioQueueStart -66680`）而無聲，屬系統音頻後續工作，不影響 B3 的 TDM/功放驗收。證據：[input-poll.md](haotian-port/audio/evidence/20261224/input-poll.md)。
- **驗證補註**：本地編譯全部主機測試通過；`test_play.py` 14 模式、`test_peri.py`/`test_apply_kernel.py`/`test_preflight.py` 等全通過。

---

## 2026-12-24 完整 UniXNU 棧：實機除錯（minicrypto 與 step 10 已修，loader firmware-fault 待判）

- **已修 1（minicrypto）**：本地 Apple Silicon clang 編出的 `mc_ce_sha512_compress()` CE 路徑在 SM8750 上 `sha384 self-test failed @mc_provider.c:505`；`apply_minicrypto.py` 錨點強制純 C 標量路徑，上機確認 `minicrypto: registered`（`test_apply_minicrypto.py` PASS）。
- **已修 2（step 10）**：`annibale_lx.c` 因 `mk-ath12k.sh` 停用回傳 `THE DRIVER IS NOT BUILT IN ...: 6`，未進入 `mhi_pcie_radio_boot()`；`apply_link.py` 將 `mhi_pcie.c:1150` 的 `annibale_lx_start()` 改為 `mhi_pcie_radio_boot()`（→ `unixnu_wifi_board_start()` + `unixnu_wifi_sta_attach()`），本地內核 `585fd19d`／載荷 `68710f90`。
- **未解（loader firmware-fault）**：`68710f90` 上機 10 秒內 `UEFI EXCEPTION type=0 elr=cea39f50 esr=96000010 far=ccc00000 lr=cea39eb4`，`result: firmware-fault 0 cea39f50`，無內核日誌。兩個候選原因：(1) 板級 `nw_board` 配置空間／MSI 位址越界；(2) loader 與內核並發存取 PCIe0 視窗。手機停在 loader fault 狀態，需強制斷電重啟。證據見 [device-run-minicrypto-step10.md](haotian-port/unixnu-wifi/evidence/20261224/device-run-minicrypto-step10.md)。B4 仍「未通過」。

---

## 2026-12-24 完整 UniXNU 棧替換：階段 3c en0 數據路徑完成（已編譯／主機測試；未上機）

- **階段 3c**：`board/unixnu_wifi_sta.c` 補上 en0 乙太網收發：rx／rx_packet／rx_packet_ex → `annibale_net_input`，`link_update` → `annibale_net_link_state`（觸發 configd DHCP）；tx 由 `annibale_net_link.transmit` 複製 mbuf 到 `kalloc_data` 緩衝後交 `nw_wifi_tx_packet_ex`，`u_buf_release` 在模組 worker 上釋放；MAC 取 `nw_wifi_status_get().mac`。`unixnu_wifi_sta_attach()` 先 `annibale_net_attach` 再 `annibale_sta_attach`，早於 iOS `wifid` 查找 en0。
- **本地 CI 驗證**：`xnu26/build-macos.sh` 成功編出 `595cb23f`（3b `6a0ac67f`），`nm` 確認 `_annibale_net_attach`／`_annibale_net_input`／`_annibale_net_link_state`／`_nw_wifi_tx_packet_ex`／`_unixnu_wifi_sta_attach` 皆在內核，無未定義／重複符號；`test_apply_link.py` PASS。證據見 [stage3c-en0-data-path.md](haotian-port/unixnu-wifi/evidence/20261224/stage3c-en0-data-path.md)。
- **邊界**：未上機；`wpa_supplicant 2.12` 用戶態控制通道未加入（WPA2 可由內核 `nw_wifi_connect` 完成）。B4 仍「未通過」，待實機驗收（設定裡連網＋開網頁）。

---

## 2026-12-24 完整 UniXNU 棧替換：階段 3b Apple80211 控制面完成（已編譯／主機測試；未上機）

- **階段 3b**：新增 `board/unixnu_wifi_sta.c` 复用內核已有的 `annibale_apple80211.c`／`annibale_sta.c`，補回 3a 停用 `mk-ath12k.sh` 後失去的 `annibale_sta_attach()` 呼叫者，把 `annibale_sta_ops`（開關／掃描／heard／join／leave／state／channels／powersave）對接到 UniXNU `nw_wifi_*`，並註冊 `nw_wifi_set_events` 轉發 `scan_done`／`connect_done`／`link_lost`。`apply_link.py` 同步註冊 `bsd/dev/unixnu/unixnu_wifi_sta.c` 並支援 3a→3b 升級；`test_apply_link.py` PASS。
- **本地 CI 驗證**：`xnu26/build-macos.sh` 成功編出 `6a0ac67f`（3a 為 `1d207922`），`nm` 確認 `_unixnu_wifi_sta_attach`／`_annibale_sta_attach`／`_nw_wifi_start` 均在內核，無未定義／重複符號。證據見 [stage3b-apple80211-control.md](haotian-port/unixnu-wifi/evidence/20261224/stage3b-apple80211-control.md)。
- **邊界**：`nw_wifi_events` 的 rx／tx 數據路徑仍是空桩（階段 3c），**不足以開網頁**；B4 仍「未通過、未上機」。

---

## 2026-12-24 完整 UniXNU 棧替換：階段 3a 組件連結完成（已編譯／主機測試；未上機）

- **階段 3a**：128 個 `Ath12kWifi` 物件以 `ld -r` 合併為 `unixnu-ath12k.o`（1.6 MB，2108 定義符號），與現有內核 **0 符號衝突**、13 個未定義符號全部由內核提供；`merge_component.py`／`apply_link.py`／`test_apply_link.py` 錨點替換 `xnu26/build-macos.sh` 的 `LX` 與 `mhi_pcie.c` 的 step 10（`mhi_pcie_radio_boot()` → `unixnu_wifi_board_start()`），板級 `u_poll`／`unixnu_wifi_board_start` 啟用 `nw_wifi_step`／`nw_wifi_set_platform`／`nw_wifi_start`。
- **本地 CI 驗證**：`xnu26/build-macos.sh` 成功編出 `1d207922`（基線 `e011a186`、階段 2 `3f480f01`），`nm` 確認 `_nw_wifi_start`／`_nw_wifi_set_platform`／`_nw_wifi_step`／`_unixnu_wifi_board_start`／`_mhi_pcie_radio_boot` 均在內核，無未定義／重複符號；`kernel.yml` 新增階段 3a 步驟。證據見 [stage3a-component-link.md](haotian-port/unixnu-wifi/evidence/20261224/stage3a-component-link.md)。
- **邊界**：未上機；iOS 26 OS 層（en0／Apple80211／`configd`）與 `wpa_supplicant 2.12` 留階段 3b。B4 仍標「未通過」。

---

## 2026-12-24 完整 UniXNU 棧替換：階段 2 板級輸入完成（已編譯／主機測試；未上機）

- **階段 2（2a）**：依 `ANDROID-DRIVERS-20261217.md` 第 8 節檢查表與本機 `live.dts`／`dada-v-oss`／已實機 step 2–7，寫出 haotian（PEACH `17cb:110e`）的 `lx_platform` 18 回調與 `nw_board`（`board/unixnu_wifi_board.c`＋UniXNU 開源 `board/nw_abi.h`）；`apply_board.py` 對固定內核提交做錨點注入（註冊 `bsd/dev/unixnu/unixnu_wifi_board.c`、導出 `mhi_pcie_ep_conf_read/write`），`test_apply_board.py` 通過，`kernel.yml` 新增對應步驟。
- **本地 CI 驗證**：改為本機全流程構建（`xnu26/build-macos.sh`，Homebrew Python 3.14＋`nproc` shim），乾淨內核 `3a77e8eb` 基線 `e011a186`，套用階段 2 後 `3f480f01`，`nm` 確認 `unixnu_wifi_platform`／`unixnu_wifi_board`／`unixnu_wifi_board_start`／`mhi_pcie_ep_conf_read/write` 均在內核中，無未定義符號。證據見 [stage2-board-inputs.md](haotian-port/unixnu-wifi/evidence/20261224/stage2-board-inputs.md)。
- **邊界**：本階段未链接 128 組件物件、未呼叫 `nw_wifi_start`（單一變因）；链接與 iOS 26 OS 層（en0／Apple80211／`wpa_supplicant`）留階段 3。B4 仍標「未通過」。

---

## 2026-12-24 完整 UniXNU 棧替換：階段 0／1 完成（已編譯／主機測試；未上機）

- **階段 0（可行性）**：為 Linux 穩定樹配置 TUNA 鏡像 URL 重寫（`v7.0.14^{}=458c6079`，與 `Ath12kWifi/tools/source-lock.json` 固定提交一致），`fetch-sources.sh`＋`prepare.sh` 全流程從 15 分鐘降到 2m38s，驗證 Linux／mac80211／cfg80211／FreeBSD／supplicant 鎖定源碼、83 mac80211／32 cfg80211 staged。`tools/build-ath12k.sh` 是 host 檢查腳本、硬編碼 clang 21 路徑，本機不適用；正式入口 `UniXNU-sheng/scripts/build-ath12k-wifi.py`（動態 `xcrun -f clang`＋resource dir）13 秒編出 **128 個內核物件**。
- **階段 1（CI 接入，不链接內核）**：新增 `haotian-port/unixnu-wifi/build_component.py`、`kernel_target.py`、`test_build_component.py`；`kernel.yml` 加鏡像 config、`actions/cache`（`work/unixnu-cache`）與獨立步驟，固定 `Ath12kWifi@aa9a1b0`、`UniXNU-sheng@7ef6081`。物件**未链接進內核**（`linked_into_kernel: false`），現有 `mk-ath12k.sh` 與內核行為不變。
- **驗證**：`test_build_component.py` 通過（固定提交／鏡像／TRIPLE／`build-ath12k-wifi.py` 錨點，checkout HEAD 不符即拒絕＝改回舊值失敗）；本機完整跑 `build_component.py` 產出 128 物件與 `component-manifest.json`（`build_report_sha256=72db98e4`）。證據見 [stage1-component-build.md](haotian-port/unixnu-wifi/evidence/20261224/stage1-component-build.md)。
- **下一步**：CI 驗證階段 1；階段 2 依 `ANDROID-DRIVERS-20261217.md` 第 8 節檢查表寫 haotian 板級 `lx_platform`／`nw_board`；階段 3 OS 層＋supplicant；階段 4 逐層上機。

---

## 2026-12-24 B4 Wi-Fi 未通過，根因已定位；方案 A 第一階段已回退（實機日誌＋開源對照）

- **B4 狀態：未通過**。B4 載荷 `b24f07fc`（內核 `f1ede8bd`、RAM 盤 `f30ea68c`、cmdline `pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1`）開關點不動，斷點在 `step 8`：`SYS_ERR: MHI status 0xff05, execution environment 3; ERRDBG2/3=0xcafecace`、`channel 20: no answer`、`the IPCR channels did not start`；`wifid PPM Error:No matching driver found`、`SpringBoard failed to acquire WiFiDeviceClientRef`。BHIe 修復已生效（`step 7: done after 574 ms`，BHIe offset `0x80000` / 13 entries），PCIe 供電與鏈路正常。
- **已排除**：`firmware-2.bin`（本機 `modem_a` `/image/peach` 無此檔，屬 Linux 相容層可選路徑）；原廠 MHI 欄位（`IPCR_BUFFER=0x8000`、`erindex=1`、burst off、`ee_mask=0x4` 等價、IPCR 64 深度輪次 B 無效）；PMIC 無 `UVLO`／`OCP`／`OVERTEMP`／`PMIC_WATCHDOG`；BDF／regdb 已核對 `bd_o2.elf`／`regdb_xiaomi.bin` 與本機一致。詳見 [ANDROID-DRIVERS-20261217.md](haotian-port/ANDROID-DRIVERS-20261217.md) 第 2 節第 7 項。
- **開源對照結論**：小米 15（`superboyyy/hakios-arm64e-dada`）同 SoC、同 `dada-v-oss` 的 HackiOS 移植也「WiFi 能走到 WMI，但固件在大多數運行中會崩潰」；UniXNU `Ath12kWifi` 用完整 Linux `ath12k`＋`mac80211`＋`cfg80211` 棧在 sheng 跑通；同機型主線 `anfishes/XiaoMi15pro-Mainline` 的 `ath12k_wifi7` 在本機硬件上 2.4/5 GHz 可用 ⇒ 硬件／固件／供電無問題，問題是 K90 上游手寫 MHI＋臨時 ath12k 相容層的架構性缺陷。
- **方案 A 第一階段失敗並回退**：移植 UniXNU `qmi.c`／`qmi.h` 的 MLO＋按需 DDR TLV 補丁（`53ca821`，CI `51503025263` 成功、主機測試通過）後，兩次上機（`9f0714f7`、`e197d7df`）均卡蘋果 logo／75%，`oem log`／`getvar result`／`oem stop` 全超時、連 `loader_return_after=60` 自動返回都未觸發，無內核日誌；回退到 `b24f07fc` 後恢復正常啟動與日誌（`step 8 SYS_ERR` 與輪次 A 一致），證實 QMI 補丁須配套完整棧、不可單獨移植。補丁、腳本與 kernel.yml 步驟已移除；保留 `build_payload.py --cmdline-extra` 與 MHI 欄位核對記錄。證據見 [unixnu-qmi-patch-failure.md](haotian-port/wifi-peach-20261215/evidence/20261224/unixnu-qmi-patch-failure.md)。
- **下一步**：B4 保持「未通過、根因已定位」。若要根治需另立完整 UniXNU Ath12kWifi 棧替換方案（跨倉庫大改）；或先推進 B5 藍牙。

---

## 2026-12-24 Phase 1.2（B2 系統服務）實機通過（實機日誌＋用戶確認）

- **B2 完成標準達成**：音樂、相簿、電話、圖示拖曳、備忘錄繪圖、截圖全部由用戶確認可正常執行。以 `ramdisk-services-sb26.apfs`（`bccf8b32`，31 → 560 個按需服務，含 `ReportCrash`）+ `payload-b2-sb26.bin`（`3b9787f8`）跑 300 秒 monitor，日誌零 `Corpse`／`EXC_CORPSE_NOTIFY`／`Snapshot generation resulted in an error`／`THE KERNEL HUNG`，`sceneID:com.apple.Music-default`、`com.apple.mobileslideshow-default`、`com.apple.mobilephone-default` 均進入 `foreground`，`survived_seconds: 300`、`result: returned 1441823 0`、`android_restored: true`。證據見 [b2-summary.md](haotian-port/launchd-jobs/evidence/20261224/b2-summary.md) 與 [b2-verification.json](haotian-port/launchd-jobs/evidence/20261224/b2-verification.json)。
- **下一步**：B3 喇叭（先 `--audio --audio-tone` 播 0.6 秒測試音，看 `AUDIO_IN_MAX`，兩個喇叭分開聽；首次出聲前音量調最低並在場，有爆音／異響／發熱立即 `oem stop`）；其後 B4 Wi-Fi、B5 藍牙、C。

---

## 2026-12-24 B2 白屏修复：sb26 `_setupActivationState` 地址对齐（實機日誌＋用戶確認）

- **根因**：B2 补回 529 个按需服务（`ramdisk-services.apfs` `9bbee97e`，共 560 项）后白屏，仅见状态栏电量与 home indicator。`libannibale-sb26.dylib` 只校验 V57AP（iPhone18,3）的 `_setupActivationState` 地址 `0x22452fdc0`；本机 23G90 D27AP（iPhone14,7）共享缓存实际在 `0x224523dc0`（差 `0xc000`），`checked_method()` 拒绝安装激活 hook，SpringBoard 走真实激活流程被 `mobileactivationd` 拉起 `Setup` 白屏。从本机 23G90 `.42` 分卷 prologue 唯一命中独立推得 `0x224523dc0`，与日志 `address=23eabbdc0 expected=23eac7dc0 match=0` 吻合。
- **修复**：用已编译好的双地址回退 dylib `8e13a2d6`（源码 `.tmp/build-combined/src/inject/inject_sb26.c`）替换 RAM 盘 `/lib/libannibale-sb26.dylib`（`5b92f18f`），只改这一个变因；新增可复现脚本 `haotian-port/sb26-activation/apply_sb26.py` 与主机测试 `test_apply_sb26.py`（3/3 通过，改回旧源码会失败）。产出 `ramdisk-services-sb26.apfs` `bccf8b32`、`payload-b2-sb26.bin` `3b9787f8`（kernel `f1ede8bd`、bootstrap `4bf011b5`、cmdline、loader `dsu-batt-ab-03` 均不变）。
- **上机验收**：`sb26: validate _setupActivationState ... address=231423dc0 expected=231423dc0 match=1`、`sb26: build=23G90 activation_installed=1`、`sb26: activation call=1 previous=0 applied=2`，无 `Setup[...]` 渲染、无 Corpse/panic，monitor 180 s 全存活并 `android_restored: true`；用户确认已进入桌面。保留全部 560 个服务（不走 DENY 排除 `mobileactivationd`）。证据见 [b2-activation-fix.md](haotian-port/sb26-activation/evidence/20261224/b2-activation-fix.md) 与 [b2-activation-fix.json](haotian-port/sb26-activation/evidence/20261224/b2-activation-fix.json)。
- **下一步**：B2 继续验收音乐、相册、电话、图标拖动、绘图、截图（App 验收尚未完成，不宣称 B2 完成）。

---

## 2026-12-24 Phase 1.1（B1 稳定性）实机通过（连续 2 × 900 s；`實機日誌`）

- **B1 稳定性验收通过**：在 `haotian`（`OS4.0.5.0.XOBCNXM`，活动槽 `_a`）上使用 `Mu-haotian-dsu-batt-ab-03.img`（`30ee1db2`，CI `51484399042`，提交 `b097525`）+ `payload-b1.bin`（`b67e015d`，`kernel-packed` `f1ede8bd`、`ramdisk-combined.apfs` `2a278fa9`、`bootstrap.apfs` `4bf011b5`、DSU 指纹 `f61fa44841707782`）与修复后的 `boot_autolock_monitor.py`（提交 `b09fa3f`，`--initial-delay 30 --step 10 --keep-every 60 --max-timeouts 3`），**连续两轮各跑满 900 秒**，零掉线、零 UFS 超时、零 APFS 写错、零 UEFI 例外／panic，`PERSIST-MARKER` 依序 `1 → 2 → 3`，且 `oem stop` 后自动通过直接 PSCI 无损返回 Android `_a`。证据见 [b1-stability-summary.md](haotian-port/autoreboot-fix-20261215/evidence/20261224/b1-stability-summary.md) 与 [b1-verification.json](haotian-port/autoreboot-fix-20261215/evidence/20261224/b1-verification.json)。
- **两项本轮修复**：1）`boot_autolock_monitor.py` 修复睡眠上限误写 `0.2 s` 导致的开局 USB 轮询风暴（`b09fa3f`）；2）loader 将 `platform_is_sm8750()`（含 `platform_haotian`）的 `reboot` 一并改走直接 `PSCI_SYSTEM_RESET` 并补 ASan/UBSan 测试（`b097525`，`dsu-batt-ab-03`），解决 `oem stop` 后 `fastboot reboot` 卡死 UEFI `ResetSystem` 的问题。
- **Android 原厂 Wi-Fi 确认**：新鲜开机 `dmesg` 实测 `cnss: Downloading REGDB: peach/regdb_xiaomi.bin, size: 24278` 与 `cnss: Downloading BDF: peach/bd_o2.elf, size: 125288`。
- **Phase 0 收口状态（已于 `cd8e0e5` 完成并归档）**：`read_dsu_apfs.py` 参数化 `--fingerprint`（8/8 通过）、上机脚本支持 `--android-slot auto|_a|_b`、`display-safety`（`0x0f..0x1554`）与全部 11 项主机测试通过、`iPhone14,7_26.6.2_23G90_Restore.ipsw` 输入已落盘（`ramdisk-services.apfs` `9bbee97e`、`ramdisk-wifi.apfs` `c52e930b`，`MANIFEST.sha256` 1,117/1,117 OK）。
- **本段之后的 247 行历史状态与证据从 `47a690e` 原样保留**。
- **下一步**：Phase 1.2（B2：系统服务 → 音乐、相册、电话、图标拖动、绘图、截图，使用 `ramdisk-services.apfs` `9bbee97e`）；其后依序 B3 喇叭、B4 Wi-Fi、B5 蓝牙。

---

> **2026-12-18 DAC route correction**: stock Android playback selects DSP_TX5 (0x36), while iOS selected DSP_TX1 (0x32). Source corrected and host-tested; device verification pending. See [evidence](haotian-port/audio/evidence/20261218/dac-route-review.md).

> **2026-12-21 本機 MHI 適配**：本機 root 原廠記錄已確認 PEACH v2、O2 板級檔與 IPCR 配置。修正未對齊的事件環，提供獨立的本機 64 元素配置測試；主機測試通過，尚未實機驗證。見 [本機依據與差異](haotian-port/wifi-peach-20261215/HAOTIAN-MHI-20261221.md)。

> **2026-12-21 Wi-Fi**：修正 PEACH BHIe 鏡像範圍，跳過已由 BHI 傳送的 512 KiB SBL；主機 C/ASan/UBSan 測試通過，尚未實機驗收。見 [協定與測試記錄](haotian-port/wifi-peach-20261215/BOOT-SPLIT-20261221.md)。

> **2026-12-18 audio update**: frame_sync_mode=1 was device-tested and remained silent by user report. Partial logs show no sustained amplifier input. Android B recovered; stock register comparison now needs Android root restored. See [device evidence](haotian-port/audio/evidence/20261218/sync1-device-result.md).

> **2026-12-18 audio device check**: lane 1 alone remained silent in two runs. A frame-sync mode 1 candidate matching the same-device topology is host-tested, not device-verified. See [evidence](haotian-port/audio/evidence/20261218/sync-mode-review.md).

# 当前状态：2026-12-16 实机复现 + APSS 看门狗证据 / WiFi PEACH 内核候选

> **2026-12-17 驱动审查**：Wi-Fi、蓝牙、振动的修改，以及音乐/相册打不开的原因，见 [DRIVERS-20261217.md](haotian-port/DRIVERS-20261217.md) 与
> [launchd-jobs](haotian-port/launchd-jobs/README.md)。均未上机。

> **2026-12-17 更正**：下文「看门狗硬件复位」的结论证据不足，且发现 K90 保护在 haotian 上失效。以 [ROOTCAUSE-20261217.md](haotian-port/autoreboot-fix-20261215/ROOTCAUSE-20261217.md) 为准；修复尚未上机。

**最新（12-16 10:15）**：手机接上 adb 后跑完 `ab-both` 单变体实证，**成功复现自动重启，并取得此前一直缺的复位类型硬证据**。

- `run_ab_matrix.py --variants ab-both --seconds 420`，目录 `.tmp/autolock/abmatrix-20261216-095856/`：
  诊断内核里电池采样（`battery: BQ27Z561 SOC=88% ...`）与 120 Hz host-manual
  （`HOST_MANUAL present_window ... rate_millihz=10005`）**确实同时运行**；存活 **387 s** 后掉线，
  `android_restored=True`、`boot reason=bootloader,...`、复位后加载器在窗口内不再响应。
- `oem partread rawdump 0 0x40000` 读回 256 KiB，**无任何 panic 文本**（8 字节空白，
  `panic`/`Debugger`/`Backtrace` 全 0）⇒ 复位不是内核 panic，rawdump panic 落盘诊断对这条路径无效。
- 读回内容是 Qualcomm `Raw_Dmp!` minidump 目录表，内含 CPUCP/TZ-XBL 日志：
  `APSS Non Secure watchdog bite triggered`、`WDT bite: now_ticks 608239, last_pat 416854, from VM 3`、
  `Abort: Watchdog bite from PC 0xffffff8436c41cb4, FP 0xffffff89ba010e80`、`WDT: Triggering NS Watchdog Bite`。
  `402899411 / 19.2 MHz ≈ 20.98 s` 与 TZ 时间戳吻合；191385 ticks ≈ 5.8 s 未喂狗。
  该记录对应留存的某次早期启动 21 s 咬狗（本次跑了 387 s），但证明该组合会发生 NS watchdog 咬狗，
  且本次同样是硬复位、无 panic、加载器失联。
- **结论**：自动重启是 CPU 停摆型硬件看门狗复位；最可疑来源是电池线程 bit-bang I2C 忙等
  （`clock_high()` 50 ms、`bus_reinit()` 100 ms、GPIO52/53 属 QUP1 SE5 且有 `pins_taken` 抢占记录）
  与 presenter 提交窗口争抢。host-manual 补丁本身无忙等/无关中断。
- **阻塞**：本轮结束时设备停在 `???????????? fastboot`，`getvar`/`reboot` 报
  `Write to device failed (no link)`（Windows 侧 `Android Bootloader Interface` 为 OK），
  需重新插拔 USB 或长按电源键强制重启，才能继续跑 `ab-nomanual`/`ab-nobatt` 对照与取 PEACH 固件。
  详见 [autoreboot-fix-20261215/README.md](haotian-port/autoreboot-fix-20261215/README.md) 第 5 节。

**12-15 22:30（上一轮）**：按用户给出的关键线索「120 Hz 修复与电池驱动同时启用才触发重启，单独不触发」，
自动重启排查已从用户态/睡眠方向收敛到两个内核驱动的运行时交互；WiFi 则从资料梳理推进到
**可编译的 PEACH/WCN7861 ath12k 内核补丁与 CI 构建**。本轮没有使用常亮/常唤醒作为修复手段。

- **自动重启**：已排除 loader 超时、电量、系统睡眠、单纯熄屏、sleepd XPC 缺失、内核心跳停。
  代码核对：`annibale_battery.c` 原样来自 K90/SM8750，`driver-bringup/apply_kernel.py` 只做
  `battery=1 battery_readonly=1` 只读采样封装；`battery=0/1` 之间唯一的运行时差异是
  `battery_thread`（GPIO52/53 位操作 I2C + `delay_for_interval` 忙等，最长 50 ms `clock_high()`
  与 100 ms `bus_reinit()`），而 120 Hz `fb_host_manual=1` 的 presenter 每 8.33 ms 提交一次
  `FLIP_CTL_START`。最可能是 CPU/中断时序或 TLMM/SPMI 通道争抢，静态分析不能定案。
- **实证载荷已就绪**：CI run `49556410709` 的新内核把 panic 文本落到 `rawdump` 前 2 MiB
  （`haotian-port/paniclog/`，配套诊断加载器 `dsu-diag-03`）；VM 上用 `pack_kernel.py` 打入
  CS35L43 固件/校准后得到 `kernel-rawdump-packed` SHA256 `c4735256…`；用同一内核、同一 ramdisk
  生成只改 cmdline 的三个变体 `ab-both` / `ab-nomanual` / `ab-nobatt`
  （`14567e91…` / `13b4211a…` / `32005ade…`），见
  [autoreboot-fix-20261215/README.md](haotian-port/autoreboot-fix-20261215/README.md)。
  `scripts/run_ab_matrix.py` 会依次启动、1 秒轮询日志到掉线、再读回 `rawdump` 的 panic 文本并汇总。
- **WiFi**：`codex/haotian-wifi-peach-20261215`（提交 `c27789d4`）落地了完整的
  `sensor-wifi` overlay：`PEACH_DEVICE 0x110e` 与 K90 `0x1107` 并入 WCN7850 家族，BAR0/MSI、
  MHI 固件与 BDF 查找接受两者，经 `lx_os_radio_device()` 把实测 PCI ID 传给 ath12k，
  并加 Android/Linux 固件名回退（`bd_p81.elf`、`m3.bin` 等）；附 5 项源码变换自测。
  `wifi=yes` 云构建 **run `49563477102` 已 success**（artifact `16893363064`）：内核
  `b85bf0b0…`（21,532,896 B），`ath12k` 字符串 936 处、`lx: BAR0`、`bd_p81.elf`、`PEACH`
  均在，确认 ath12k 对象已链入。本地打入 CS35L43 固件/校准得 `kernel-wifi-packed` `bb88bc2c…`，
  并生成基线 cmdline 的 `run-payload-wifi.bin` `94254bba…`（尚未含 `pcie=10` 与 PEACH 固件）。
  固件入口/文件名与 vendor 取证见
  [wifi-peach-20261215/README.md](haotian-port/wifi-peach-20261215/README.md)；
  参考设备 PEACH 固件清单 `.tmp/wifi/ref/firmware-manifest.tsv`（8 个 vendor 文件及 SHA256）。
- **遗留待办（12-15 时点，现已部分完成）**：`ab-both` 已于 12-16 实机跑完；
  `ab-nomanual`/`ab-nobatt` 两个对照变体与 WiFi 上机验证仍待设备恢复 USB 后执行。

**18:10（历史）**：合并包（CS35L43 音频 + 数据固化 + 120 Hz host-manual + 触控 + 电量 + 按键）可在 iOS 正常启动并留机，但设备约 3–5 分钟后自动重启回 Android B 槽。最新 `sleepd` XPC stub 试验（`haotian-port/sleepd-stub-20261215/`）确认：stub 已由 launchd 拉起并监听 `com.apple.sleepd.sleepserver`（`sleepd-stub: starting/listening`，pid 37），SpringBoard 的 sleepd 连接报错从单快照 1742 条降到 0；**但重启依旧**。1 秒轮询日志显示掉线前统一出现 `[Backlight] Setting minimum brightness level: 0.000000`、`[IdleTimer] attention client ... cannot reset`、`[TouchEvents] canceling paths ... locked`，随后约 1–10 秒静默复位，无 panic / `THE KERNEL HUNG` / watchdog 超时文本 → 下一步验证空闲自动锁屏/睡眠路径（禁用自动锁屏或持有 idle sleep 断言）。

**已验证（临时启动，无刷写/改槽，Android B 槽每次恢复）**：

- **完整合并包**：`haotian-port/combined-20261215/`（说明、脚本、脱敏日志）——内核 `kernel-audio-packed` SHA256 `e4e44789…`（CI run `49480344111` / commit `43ab9f0` + 本地 CS35L43 固件与校准）；启动载荷 `run-payload-combined.bin` SHA256 `8e22d4a2…`；加载器镜像 `haotian-port/persist-var/Mu-haotian-dsu-persist.img`（`dsu-persist-02`，SHA256 `f18ca580…`）。日志确认 T/B HALO ready/校准校验、`AUDIO_PLAY accepted`、`dual protected amplifiers playing`、PCM 周期完成、HAL 只读挂载、`artwork_probe` 四项 `verified=1`、`annibale: audio identity: iPhone16,2 / D84AP ready`、`PERSIST-MARKER = 4`、`HOST_MANUAL enabled`、`haotian-syna ready`、电量采样与按键上拉回读。
- **sleepd stub 试验**：`haotian-port/sleepd-stub-20261215/`——最小 XPC stub（源码/构建脚本/job plist/verification/摘录日志）；最终 stub SHA256 `b58b154e…`、`ramdisk-sleepd.apfs` `e60df76b…`、`run-payload-sleepd.bin` `89ac58cf…`。失败尝试与修复记录：`-Wl,-no_uuid` 导致缺 `LC_UUID`；iOS 26 无 `/usr/lib/libxpc.dylib`（XPC 符号在 libSystem）；主循环改 `dispatch_main()`。
- **用户数据目录固化**（沿用并已验证）：DSU `userdata_gsi`（2 GiB / 315 extents）→ 可写 `darwin_var` → APFS `/private/var`，启动计数 `/private/var/db/.haotian-persist-boots` 连续三次完整重启 `1 → 2 → 3`；说明见 [persist-var/README.md](haotian-port/persist-var/README.md)。
- **自动回 Android 观察**：本轮多次运行（含 pre-stub 对照）kernel 启动后 186–290 s 离开 loader；Android `persist.sys.boot.reason.history` 最新条目全部为 `bootloader,...`（17:14:07 / 17:29:12 / 17:42:40 / 17:49:08 / 17:54:25 / 18:10:40）。不是 loader 超时、不是电量；怀疑 idle 锁屏/睡眠路径，尚待修复。
- **未完成/未验证**：音频听感、设置页机型显示、实体按键/120 Hz 活动窗口交互仍需人工确认；`darwin_nvram` 不存在（NVRAM/panic log 不落盘）；真实 `darwin_var` 分区与长期稳定性（越过自动重启）未完成。

---

## 2026-12-11 第26轮

已完成 XNU Synaptics S3910 驱动接入并通过iOS真实触控验收。物理手指操作可翻SpringBoard页面、打开设置并滚动，用户确认“正常了”；截图独立显示桌面和设置/关于本机。

- 验收内核：`39757dfb71f30f94c44218cf8651ccd8b1e6db68`；完整云构建：`48738509476`。
- 系统盘：只读DSU demand；RAM var临时；Android保留B槽，没有刷写或改槽。
- 当前是600秒自动返回loader的临时启动，尚未做持久安装和长期稳定性验收。
- 768报告计数快照：坏包0、22 DOWN/725 MOVE/21 UP；不是最终总数。
- 资料：[驱动/截图](haotian-port/synaptics/README.md)、[逐轮进展](haotian-port/synaptics/PROGRESS.md)、[操作记录](haotian-port/synaptics/OPERATIONS.md)、[验收摘要及校验](haotian-port/synaptics/evidence/attempt26-acceptance.json)。
- Wi-Fi、音频、基带、相机未在本轮验收。设置硬件名称/序列号/容量是兼容层值，不能当成真实硬件结果。

---

## 2026-12-09 历史排障记录（以下阻塞状态不代表当前进度）

# 当前状态与卡点（2026-12-09 17:30 更新）

一句话：**launchd 已经能跑完全部 boot task，但 Apple 的信任链挡在两步上——`launchd_cache_loader` 验 plist 签名被判 unsigned，而它的服务缓存又是 launchd 的硬依赖（已用实验证明）。**

---

## 1. 进度时间线

| 日期 | 里程碑 | 关键产物 |
|---|---|---|
| **12-07** | 设备普查（root/分区/面板/触控/电源/Gunyah）、IPSW 提取、UEFI 移植（从 `dadaPkg` fork 出 `haotianPkg`）、内存图重算 | `Mu-haotian.img` 2,183,168 B、`MemoryMapLib.c` 80 条零重叠 |
| **12-08 上午** | debug7→debug11 五版迭代：USB 链定位 → depex 修复 → 可观测性探测 → **FAT 落盘日志通道打通** | debug11 SHA256 `cbe4e59f…` |
| **12-08 下午** | 弃 UniXNU 主线，改走 **K90 轻量链**（BootShim + XnuLoader）；平台识别 bug 修复 | `Mu-haotian-xnu1/xnu2.img` |
| **12-08 傍晚** | **XNU 首次上机成功**：8/8 核、GIC v3、面板点亮、Skywalk 自检全过 | 内核 `mach.development.bcm2837` 21,452,728 B |
| **12-08 夜间** | 用户态云编译（60 targets）、`system26.apfs`(11.08 GB) + `root26.apfs`(4 MB) 合成、11 GB 常驻镜像上机 | `run-payload.bin` 25,647,192 B |
| **12-09 上午** | 整链走通：`BSD root: md0` → APFS → 我们的 init → **Apple 的 launchd 成为 pid 1** | 见 §2 |
| **12-09 下午** | 修掉「镜像缺 launchd.plist」；用「入口改 return 0」的对照实验证明**服务缓存不能省** | 见 §3、§4 |

## 2. 已闭环的问题（不用再查）

### 2.1 rootfs 全部丢了执行位
- 提取器把 241,406 个文件都写成 `0664` → `stage0: cannot run /annibale/sbin/init: Permission denied` → iOS 主动关机。
- 内核 `load_init_program` 走特殊路径**不查执行位**，所以 `0644` 的 stage0 能跑，但 stage0 自己的 `execve()` 会查。
- **根治**：mkapfs 是按 `system.manifest` 里的 mode 写 inode 的，所以不必再打镜像补丁——
  `tools/vm-patch-manifest.py` 把 manifest 每条权限位改成 0755（保留类型位）即可。
  旧办法 `tools/apfs-fixmodes.py`（原地改 APFS catalog b-tree + 重算 Fletcher-64）保留作应急。

### 2.2 `oem ramdisk` 必须带 `begin`
- 正确语法：`oem ramdisk begin <total> <window>`（streaming），不带 `begin` 11 GB 只留第一块 32 MiB。
- 窗口一旦分配就不能改，**必须重启 loader**（`oem ramdisk none` 只清 transfer 不清 `win_size`）。

### 2.3 拿不到完整内核日志
- loader 的 `log_buf` 只有 32 KB。用 **`fastboot oem stage <PA> <LEN>`** 直接读内核内存窗口。
- `tools/ramdisk-run.sh` 已自动化（含 `oem log` → `getvar result` → 解析 `kernel returned: log at`）。

### 2.4 镜像里没有 `launchd.plist`（本轮修掉的）
- 症状：`launchd_cache_loader` 打印 `Code: …/launchd.plist Sig: …/launchd.plist.sig` 后立刻
  `abort: Failed to verify codedirectory [-67062|errSecCSUnsigned]` → pid 24 退出 → panic。
- 根因：`tools/make-images.sh` 从 hackios 上游继承的一行 `rm -rf …/xpc/launchd.plist`——上游根本不跑 Apple 的 launchd，
  但我们已经把 pid 1 交给它了。`.sig` 没被删，所以看起来像签名问题。
- 证据：源 rootfs 里该文件 2,280,931 B，正好等于 `.sig` 里 CodeDirectory 的 `codeLimit`；
  `tools/cs-dump.py --cover-data` 逐页核对 **557/557 全匹配**（SHA-1 与 SHA-256 两份 CD 都过）。
- 已修：`make-images.sh` 保留该文件；重建后 `apfs.py stat` 确认 100755 / 2280931，sha256 与源一致。

## 3. 当前卡点 A：plist 分离签名被判 unsigned（-67062）

文件补上之后**仍在同一行 abort**，所以问题不在「文件缺失」，而在 Security 的判断。

反汇编 `launchd_cache_loader`（`tools/mo_find.py`，capstone）得到的流程：

```
SecStaticCodeCreateWithPath(path, 0, &code)      // 失败 → "Failed to create SecStaticCodeRef"
SecCodeSetDetachedSignature(code, sigData, 0)    // 失败 → "Failed to create set detatched signature"
SecStaticCodeCheckValidity(code, flags=6, NULL)  // 只容忍 -66996，其他非 0 → "Failed to verify codedirectory"
```

**关键推论**：`flags = 6 = kSecCSDoNotValidateExecutable | kSecCSDoNotValidateResources`
⇒ 只走 `validateDirectory()`，**不算页哈希**。所以此前「4 KB vs 16 KB 页」的分析
（`tools/adhsign.py` 的由来）**不是这条失败的原因**——那条分析只解释了 Mach-O exec 被拒。

对照 Apple 开源代码（`Security/OSX/libsecurity_codesigning/lib/StaticCode.cpp`）：

- `verifySignature()` 第一句就是 `if (flag(kSecCodeSignatureAdhoc)) return false;`（ad-hoc 直接算合法，
  连页哈希都不看），而我们的 CD `flags = 0x10002` 正好含 `CS_ADHOC(0x2)`；
- `SecStaticCodeCheckValidity` 在非 macOS 还会自动加 `kSecCSApplyEmbeddedPolicy`，
  没有可信证书链时返回的是 `errSecCSSignatureUntrusted`——这多半就是代码里**容忍的那个 -66996**；
- 能抛 `errSecCSUnsigned` 的地方只剩 `codeDirectory()/codeDirectories()`：
  `loadCodeDirectories()` 里 `if (!add(cdCodeDirectorySlot)) return false; // no classic slot CD -> unsigned`，
  即 `diskRep()->component(0)` 取不到 CodeDirectory。

`.sig` 本身是自洽的（离线核对，`tools/cs-dump.py`）：

| 槽 | 内容 |
|---|---|
| 0 | CodeDirectory，SHA-1，pageSize 4096，nCode 557，codeLimit 2280931，`length = 185 + 557×20` |
| 2 | Requirements（12 B），special slot 哈希对得上 |
| 0x1000 | 备用 CodeDirectory，SHA-256，同样 557 页 |
| 0x10000 | **空** BlobWrapper（纯 ad-hoc，无 CMS） |
| 0x10001 | Team ID `2a2d2916…` |

所以剩下的疑点是「Security 为什么在 DetachedRep 里拿不到 CD」，而 `DetachedRep`（开源实现）明确接受
`CSMAGIC_EMBEDDED_SIGNATURE`（0xfade0cc0，正是我们的魔数）。需要进一步取证。

## 4. 当前卡点 B：没有服务缓存（已证明是硬依赖）

**对照实验**：把 `/usr/libexec/launchd_cache_loader` 的入口改成 `mov w0,#0; ret` 再重签上机
（`tools/asm-ret0.py` + `adhsign.py --page 16384`），结果：

```
launchd_cache_loader  Doing boot task            <- 空跑过去
workload-properties-init / init-exclavekit       <- 继续
pid 1 exited -- … description: No service cache  <- launchd 自己退出 → panic
```

即：**不能绕过缓存 loader**，launchd 必须拿到它产出的服务缓存。而缓存 loader 里
`libignition` 的 `ignite()` 一直在失败：

```
libignition: 1:      preboot: mounting preboot
libignition: 1: failed to lookup preboot: 25        (25 = ENOTTY)
libignition: 1:      preboot: failed to get preboot device: 25
libignition: 1: ignition boot failed: 25
```

镜像侧事实（`tools/apfs-vols.py`）：11 GB 系统镜像的容器里**只有一个卷** `System`（`role=0`，卷组 UUID 全 0）；
设备侧却有 `disk1s1 System / disk1s2 Data / disk1s3 Preboot` 三个卷——它们来自
`xnu/files/bsd/dev/annibale/annibale_disk_nodes.inc` 里那批**共享同一个 minor 的假 /dev 节点**，
launchd 拼出的 `/private/preboot/616E6E6962616C65…`（= ASCII "annibale"）也是驱动给的假卷组 UUID。
所以 preboot 是个「摆设卷」，`libignition` 的查询（ENOTTY）没有真实设备可答。

## 5. 其它已知问题（不阻塞主线）

| 项 | 现象 | 判断 |
|---|---|---|
| AMFI 替代实现 | 无信任缓存，ad-hoc 二进制当 platform binary，unsigned 的 panic（`kern_minimac.c` 注释） | 与 §3 强相关 |
| 录屏 `rec_secs` | 取不到帧：只记录走 swap 路径的帧 | 不影响 |
| 内核与 loader 争 USB | 内核接管 USB 后宿主无法与 loader 通信 | 取日志一律走 `fastboot oem stage` |
| FV 空间 | FVMAIN 只剩 1488 B | 加模块要先腾（`XhciPciEmulationDxe`+`XhciDxe` ~131 KB） |
| swap | `Failed to open swap file 30` / `low swap: failed to create swapfile` | 缺 /private/var，等数据卷 |
| 触控/音频/Wi-Fi | Synaptics TCM over SPI / WCD939X+CS35L43 / ath12k | 第二阶段 |

## 6. 下一步（两关都得过）

1. **验签 -67062**：需要确定 Security 在 DetachedRep 上为什么取不到 CD。
   可做：给 loader 插桩（打印 `component(0)` 返回值 / 实际读到的 .sig 长度 / blob 头 8 字节），
   或核对 iOS 26 那份 Security 与开源 main 分支的差异。
2. **preboot**：让 `libignition` 的查询能成功。方向有三：
   - 驱动侧实现它用的那个查询（`annibale_disk_nodes.inc` / APFS 层返回 ENOTTY 的 ioctl）；
   - 镜像侧造一个真实的 Preboot 卷（mkapfs 支持多卷 + `role=`），并让卷组 UUID 与系统卷一致；
   - 自己造 `/private/preboot/<uuid>/…` 目录树 + 缓存文件，绕开 ignition。
3. 两关都过之后才谈第二阶段：分区（**不可逆，需用户确认和备份**）、触控、音频、Wi-Fi、Metal。

## 7. 交接时必须一起给的东西

- `D:\haotian-uefi\` 整个目录（镜像、内核、11 GB 分块、klog 样本）
- VM `192.168.X.62` 的 `~/kxnu`、`~/udada`、`~/userland`（含 `ios26/rootfs` 与 `system.manifest`）
- GitHub `to-mid/haotian-kernel-ci` 的仓库权限；内核源码在 `iola1999/hackios-xnu-kernel`（分支 `k90-port`）
- 这台手机的**解锁状态不能丢**（`flash.locked=0`，刷回官方会锁）

## 8. 本轮新增/更新的工具

| 工具 | 用途 |
|---|---|
| `tools/apfs-get.py` | 从 APFS 镜像里读文件/列目录/看 mode（Windows 下带 `pread` shim） |
| `tools/apfs-vols.py` | 打印容器的卷表：名字、role、卷 UUID、**卷组 UUID** |
| `tools/cs-dump.py` | 解析 CodeDirectory SuperBlob（内嵌或分离 `.sig`），逐页核对哈希 |
| `tools/asm-ret0.py` | 把 Mach-O 入口改成 `return 0` 并重签（做对照实验用） |
| `tools/mo_find.py` | 极简 Mach-O 反汇编：stub 表、符号、某函数调用点的上下文 |
| `tools/gh-get.py` | 走 api.github.com 取内核仓库文件（raw.githubusercontent 被墙） |
| `tools/vmssh.py` | `--get` 改成流式写盘（原来整块读内存，11 GB 会炸） |
