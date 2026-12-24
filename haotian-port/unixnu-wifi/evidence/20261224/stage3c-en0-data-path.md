# UniXNU 完整棧替換：階段 3c en0 數據路徑（2026-12-24）

## 結果（已編譯／主機測試；未上機）

補上 3a 停用 `mk-ath12k.sh` 後失去的 en0 乙太網收發路徑，復用內核已有的 `annibale_net.c`（`annibale_net_attach`／`annibale_net_input`／`annibale_net_link_state`）：

| 路徑 | 對接 |
|---|---|
| 收（rx） | `nw_wifi_events.rx`／`rx_packet`／`rx_packet_ex` → `annibale_net_input(frame, len)`（限長 ≤ `ANNIBALE_NET_FRAME_MAX`）；`link_update` → `annibale_net_link_state(st->state >= NW_STA_UP)`（configd 因此啟動 DHCP） |
| 發（tx） | `annibale_net_link.transmit` → `mbuf_copydata` 複製到 `kalloc_data` 單一緩衝 → `nw_wifi_tx_packet_ex(frame, len, u_buf_reader, u_buf_release, 0, &wake)`；緩衝所有權由 `u_buf_release` 在模組 wireless worker 上釋放，避免 mbuf 懸空 |
| MAC | 由 `nw_wifi_status_get().mac` 填入 `u_net_link.address` 與 `u_sta_ops.address`（固件為零時保留本地管理地址） |
| 時機 | `unixnu_wifi_sta_attach()` 在 `mhi_pcie_radio_boot()`（step 10，約 1 s）先 `annibale_net_attach` 再 `annibale_sta_attach`，早於 iOS `wifid` 查找 en0 |

## 本地 CI

`xnu26/build-macos.sh` 成功編出 `595cb23f9a9e20690bba28629455db9bbbf6265cabefa0119711f547071d742f`（3b `6a0ac67f`）；`nm` 確認 `_annibale_net_attach`／`_annibale_net_input`／`_annibale_net_link_state`／`_nw_wifi_tx_packet_ex`／`_nw_wifi_set_events`／`_unixnu_wifi_sta_attach` 皆在內核，無未定義／重複符號。`test_apply_link.py` PASS。

## 邊界

未上機；`wpa_supplicant 2.12` 用戶態控制通道尚未加入，但 WPA2 認證可由內核 `nw_wifi_connect(ssid, passphrase/PMK)` 完成。B4 仍標「未通過」，待實機驗收（設定裡連網＋開網頁）。
