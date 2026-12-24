# UniXNU 完整棧替換：階段 2 haotian 板級輸入（2026-12-24）

## 結果（已編譯／主機測試；未上機）

按 `ANDROID-DRIVERS-20261217.md` 第 8 節檢查表，用本機 `live.dts`、`dada-v-oss`／`hakios_dada_wifi.c` 與已實機驗證的 `mhi_pcie_power.c`／`mhi_pcie_fw.c` 事實，寫出 haotian（O2，PEACH `17cb:110e`）的 `lx_platform` 18 回調與 `nw_board`：

| 回調／欄位 | 本機依據 |
|---|---|
| `dma_alloc`／`dma_free`／`dma_map`／`msi_target` | `mhi_pcie_radio_memory`（低於 4 GB 的 128 MiB lowdma，總線位址＝pa）、`kvtophys` |
| `fw_get` | `mhi_pcie_radio_file`（依 Linux 固件名映射到 RAM 盤 `fw/`） |
| `alloc`／`free` | `kalloc_data`／`kfree_data`，返回指針前 16 B 存大小（同 UniXNU-sheng `hAlloc`／`hFree`），因 `lx_platform.free` 不帶 size |
| `now_ms`／`now_ns`／`boottime_ns`／`busy_delay_us`／`sleep_ms` | `mach_absolute_time`／`mach_continuous_time`／`absolutetime_to_nanoseconds`／`delay_for_interval` |
| `preempt_disable`／`enable` | XNU C 符號 `_disable_preemption`／`_enable_preemption` |
| `cfg_read`／`cfg_write` | 新導出 `mhi_pcie_ep_conf_read`／`write`，複用 `mhi_pcie.c` 已驗證的端點配置空間 `ep_conf`（bit 31 為 capability offset，同 sheng `pCfgRead`） |
| `device_id`／`msi_cap`／`irq_base`／`pci_mrrs` | `0x110e`、`ep_conf` 能力鏈掃描 MSI(0x05)、`1000`、`512` |
| 上電／固件 | `mhi_pcie_power_up(&windows)` + `mhi_pcie_firmware(&card)`（step 2–7 已實機 574 ms 進 AMSS）；`windows` 與 `card` 位址取自 `live.dts:27153-27182` 的 `pcie@1c00000` |

## 檔案與接入

- `haotian-port/unixnu-wifi/board/unixnu_wifi_board.c`（新）、`board/nw_abi.h`（UniXNU/Ath12kWifi 開源接口頭，BSD-2-Clause-Patent，未改動）
- `haotian-port/unixnu-wifi/apply_board.py`：對固定內核提交做錨點注入（同時寫 `xnu/files` 與 `xnu-src`，避免重同步覆蓋）；在 `bsd/conf/files` 加入 `bsd/dev/unixnu/unixnu_wifi_board.c standard`，在 `mhi_pcie.c` 的 `ep_conf` 後導出配置空間讀寫；冪等
- `haotian-port/unixnu-wifi/test_apply_board.py`：錨點唯一性、改回舊值／缺錨點會失敗、真實內核樹冪等 apply
- `kernel.yml`：新增「UniXNU haotian board inputs (stage 2a; no component link)」步驟

## 本地 CI 驗證

`xnu26/build-macos.sh` 在本機乾淨克隆 `3a77e8eb` 上成功（本地基線 `e011a186`，Apple Silicon 與 Intel CI `babbc81b` 哈希不同，符合 `AGENTS.md` 第 8 節）；套用階段 2 後再次成功編出 `3f480f01`，`nm` 確認 `unixnu_wifi_platform`／`unixnu_wifi_board`／`unixnu_wifi_board_start` 與 `mhi_pcie_ep_conf_read`／`write` 均在內核中，無未定義符號。

**本階段未链接 128 個組件物件、未呼叫 `nw_wifi_start`**（保持單一變因）；链接與 iOS 26 OS 層（en0／Apple80211／supplicant）留待階段 3。B4 仍標「未通過」，未上機。
