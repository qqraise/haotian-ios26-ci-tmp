# UniXNU 完整棧替換：階段 3a 組件連結（2026-12-24）

## 結果（已編譯／主機測試；未上機）

128 個 UniXNU Ath12kWifi 內核物件合併為單一可重定位物件並連結進 XNU 內核，本地 CI 全流程編譯成功，無未定義／重複符號。

| 項目 | 結果 |
|---|---|
| 合併物件 | `ld -r -arch arm64` → `unixnu-ath12k.o`（1.6 MB，2108 個已定義符號） |
| 與現有內核符號衝突 | **0**（2108 vs 25277，`nwk_` 前綴隔離生效） |
| 未定義符號 | 13 個，全部由現有內核提供（0 缺失） |
| 內核入口 | `_nw_wifi_set_platform`、`_nw_wifi_start`、`_nw_wifi_step` 與 `_unixnu_wifi_board_start`、`_mhi_pcie_radio_boot` 均在內核中 |
| 本地內核 SHA256 | `1d207922a69e02a6e81eed2b74efe61c4420449295c9159e6e864790bf115813`（基線 `e011a186`、階段 2 `3f480f01`） |

## 檔案與接入

- `haotian-port/unixnu-wifi/merge_component.py`：合併 128 個 `.o`（要求 ≥100，避免空目錄）
- `haotian-port/unixnu-wifi/apply_link.py`：錨點替換 `xnu26/build-macos.sh`（`LX` 指向合併物件、停用 `mk-ath12k.sh`）與 `mhi_pcie.c` 的 step 10 `mhi_pcie_radio_boot()`（改呼叫 `unixnu_wifi_board_start()`，帶 extern 宣告）；同時寫 `xnu/files` 與 `xnu-src`，複製合併物件到 `xnu-deps/build/unixnu-wifi/out/`
- `haotian-port/unixnu-wifi/test_apply_link.py`：錨點唯一性、改回舊值／缺錨點會失敗、板級呼叫檢查
- `board/unixnu_wifi_board.c`：啟用 `u_poll()`→`nw_wifi_step()`、`unixnu_wifi_board_start()`→`nw_wifi_set_platform()`＋`nw_wifi_start()`
- `kernel.yml`：新增「UniXNU Ath12kWifi link into kernel (stage 3a)」步驟

## 邊界

本階段只完成內核側連結與本地編譯，**未上機**；iOS 26 OS 層（en0／Apple80211／`configd`）與 `wpa_supplicant 2.12` 用戶態控制通道留階段 3b。B4 仍標「未通過」。
