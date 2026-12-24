# UniXNU 完整棧替換：階段 3b Apple80211 控制面（2026-12-24）

## 結果（已編譯／主機測試；未上機）

复用內核已有的 iOS 26 Apple80211 橋接（`annibale_apple80211.c` + `annibale_sta.c`，均在 `bsd/conf/files` 中編譯），補回階段 3a 停用 `mk-ath12k.sh` 後失去的 `annibale_sta_attach()` 呼叫者，將 `annibale_sta_ops` 對接到 UniXNU `nw_wifi_*`：

| `annibale_sta_ops` | UniXNU 入口 |
|---|---|
| `power` / `leave` | `nw_wifi_power` / `nw_wifi_disconnect` |
| `scan` | `nw_wifi_scan_frequencies`＋泵動 `nw_wifi_step()` 等 `scan_done`（上限 15 s） |
| `heard` | `nw_wifi_bss_count`／`nw_wifi_bss_get` → 逐條填 `annibale_sta_bss` |
| `join` | `nw_wifi_connect`（WPA2 PMK 或 passphrase）＋泵動等 `connect_done`（上限 30 s） |
| `state` | `nw_wifi_status_get` → `annibale_sta_state` 相位／BSS／速率 |
| `channels` | 2.4／5 GHz 靜態表（5 GHz 部分被動） |
| `powersave` | no-op（0） |

`nw_wifi_set_events(&u_events)` 註冊 `scan_done`／`connect_done`／`link_lost`（→ `annibale_sta_lost`）；`mhi_pcie_radio_boot()` 在 `unixnu_wifi_board_start()` 成功後呼叫 `unixnu_wifi_sta_attach()`。

## 本地 CI

`xnu26/build-macos.sh` 成功編出 `6a0ac67f7795484cf74a29d863bfe69e59ca6f5857935da1d17584c0a58bed9f`；`nm` 確認 `_unixnu_wifi_sta_attach`、`_annibale_sta_attach`、`_nw_wifi_start` 皆在內核，無未定義／重複符號。`apply_link.py` 同步註冊 `bsd/dev/unixnu/unixnu_wifi_sta.c` 並支援 3a→3b 升級；`test_apply_link.py` PASS。

## 邊界（未上機）

`nw_wifi_events` 的 `rx`／`rx_flush`／`rx_packet`／`rx_packet_ex` 目前是空 implementations，en0 乙太網收發數據路徑留階段 3c；因此本階段只覆蓋「開關、掃描、連線、狀態」，**不足以開網頁**。B4 仍標「未通過」。`wpa_supplicant 2.12` 用戶態控制通道亦留待 3c/3d。
