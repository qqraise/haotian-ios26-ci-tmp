# UniXNU Ath12kWifi 完整棧替換：階段 0／1（2026-12-24）

## 階段 0：組件構建鏈可行性（通過）

| 項目 | 結果 |
|---|---|
| 鏡像 | `https://mirrors.tuna.tsinghua.edu.cn/git/linux-stable.git`（`git config --global url.<mirror>.insteadOf https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git`）；`v7.0.14^{}=458c6079fc1d41d564c37679c8ace02cd83ee817`，與 `tools/source-lock.json` 的 `linux.commit` 一致 |
| 耗時 | 原 `git.kernel.org` clone 15 分鐘仍卡在 147 MB pack；鏡像後 `fetch-sources.sh`＋`prepare.sh`＋正式編譯合計 2m38s（首次） |
| `fetch-sources.sh` | 驗證 Linux／FreeBSD／supplicant 鎖定源碼，寫 `out/source-identity.json` |
| `prepare.sh` | 生成 include trees、打 ath12k／mac80211／cfg80211 補丁、staged 83 mac80211／32 cfg80211／crypto／cfg80211-native |
| host 檢查腳本 | `tools/build-ath12k.sh` 硬編碼 clang 21 include 路徑，本機 clang 17 ⇒ `stdint.h` 找不到；它是 host 檢查用，不是正式入口 |
| 正式入口 | `UniXNU-sheng/scripts/build-ath12k-wifi.py`（`xcrun -f clang`＋`-print-resource-dir`、`brew llvm` 的 `llvm-nm`／`llvm-objcopy`），13 秒（增量）編出 **128 個內核物件**、8.9 MB，`build-report.json` 的 `runtime=mainline` |

## 階段 1：CI 接入（本機完整跑通，待 CI 驗證）

- 新增 `haotian-port/unixnu-wifi/`：`build_component.py`（固定兩倉庫提交、鏡像、`--cache` 同步、生成 `component-manifest.json`）、`kernel_target.py`（TRIPLE 預設 `arm64-apple-ios17.0`，同 UniXNU 主倉預設）、`test_build_component.py`。
- 固定提交：`UniXNU/Ath12kWifi@aa9a1b024ffb5ca782fda6a4f43c23e32f5383af`、`UniXNU/UniXNU-sheng@7ef60815836d540da312697b89712956094d2a77`。
- `kernel.yml` 新步驟：鏡像 config、`actions/cache`（`work/unixnu-cache`）、`brew llvm`、主機測試、`build_component.py`。
- **物件未链接進 XNU 內核**（`linked_into_kernel: false`）；現有 `tools/mk-ath12k.sh` 與 `xnu26/build-macos.sh` 完全未動，CI 的內核產物不變。
- 本機驗證：`test_build_component.py` PASS；`build_component.py --work … --out … --cache …` 產出 128 物件、`build_report_sha256=72db98e4692ca10c59c991975f3d0c1ad8b71814d31648a0f9ab1a0da85e2621`。
- 測試可證偽性：`ensure_checkout()` 會拒絕 HEAD 不是固定提交的 checkout（改回舊值／換提交會失敗）。

## 後續階段

2. 板級：依 `ANDROID-DRIVERS-20261217.md` 第 8 節檢查表，用本機 `haotian.dtb` 與 `dada-v-oss`／`hakios_dada_wifi.c` 事實寫 haotian 的 `lx_platform`／`nw_board`（PCIe0、WLAN_EN、供電、PDC、MSI、DMA）。
3. OS 層：iOS 26 的 en0／Apple80211／`configd` 與 `wpa_supplicant 2.12` 控制通道。
4. 逐層上機（每輪單一變因），直到設定裡連網、開網頁（用戶確認）。

B4 在完成實機驗收前仍標「未通過」。
