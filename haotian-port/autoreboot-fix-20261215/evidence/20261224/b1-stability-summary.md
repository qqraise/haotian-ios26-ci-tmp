# B1 穩定性實機驗收報告（2026-12-24）

狀態：**`實機日誌`（連續兩輪各 900 秒通過；零掉線、零 UFS 逾時、零 APFS 寫入錯誤、自動 PSCI 無損返回 Android `_a`）**。

## 測試條件與檔案雜湊（全數脫敏）

| 項目 | 值 |
|---|---|
| 機型 / Android 槽位 | Xiaomi 15 Pro（`haotian` / `2410DPN6CC`，`OS4.0.5.0.XOBCNXM`，活動槽 `_a`） |
| 啟動方式 | 僅 `fastboot boot` 暫時啟動（無刷寫、無改槽、無分區變更） |
| Loader 映像 | `Mu-haotian-dsu-batt-ab-03.img`（`2,373,632 B`，SHA-256 `30ee1db2f413c4319ee816b3abfa9836435dd5a1b749b3f9a2f3a3e43c48eecd`） |
| Loader EFI（CI Run `51484399042`） | `loader-phone.efi`（`dsu-batt-ab-03`，提交 `b097525`，SHA-256 `5958ad620be4f1ca56068576b2c6c934b5318fc998a66877742ea52490ff97d2`） |
| 內核 | `kernel-packed`（CI `51463775280` `wifi=yes` + CS35L43 打包，SHA-256 `f1ede8bd2a5479bf93624bb641907568ca326506544b546956c5051efdd5a8f1`） |
| Bootstrap / RAM 盤 | `bootstrap.apfs`（`4bf011b5…`）/ `ramdisk-combined.apfs`（`2a278fa9…`，含 `D27AP`/`V57` 保護 `init` `7bc3d385…`） |
| 載荷 | `payload-b1.bin`（`32,184,728 B`，SHA-256 `b67e015db3030ac3bb5dd858c2497598da58da9d37f9a68e11ea81979822d8f4`） |
| DSU 系統盤 / 指紋 | `23G90` `iPhone14,7`/`D27AP`（`system_gsi` 16 GiB + `userdata_gsi` 2 GiB）；demand 指紋 `f61fa44841707782` |
| 監控腳本參數 | `boot_autolock_monitor.py`（提交 `b09fa3f`）：`--initial-delay 30 --step 10 --keep-every 60 --max-timeouts 3 --seconds 900` |
| 關鍵啟動參數 | `loader_return_after=0`、`battery=1 battery_readonly=1`、`torch_ma=100 cam=0`、`fb_haotian=1 fb_host_manual=1 fb_mode=120`、`haotiantouch=1`、`buttons=1 buttons_volup_pullup=1`（無 `dsu_ramvar`） |

## 兩輪乾淨驗收結果

| 輪次 | `survived_seconds` | `left_loader_at` | `result_after_stop` | `android_restored` | `PERSIST-MARKER` | `ufs: no answer` | `apfs: write failed` | `UEFI EXCEPTION` / `panic(` | `BQ27Z561` 採樣數 |
|---|---:|---|---|---|---|---:|---:|---:|---:|
| `b1-clean-run1` | `900` | `None` | `returned 1441950 0` | `True` | `2` | `0` | `0` | `0` / `0` | `181`（`99% → 97%`，`35.65 → 36.15 C`） |
| `b1-clean-run2` | `900` | `None` | `returned 1441950 0` | `True` | `3` | `0` | `0` | `0` / `0` | `180`（`97% → 95%`，`37.05 → 36.65 C`） |

註：`PERSIST-MARKER` 序列為 `1`（試跑 `b1-run1`）→ `2`（`b1-clean-run1`）→ `3`（`b1-clean-run2`），確認 `userdata_gsi` 持久 APFS 跨重啟正常遞增。

## 試跑與修復記錄

1. **試跑 `b1-run1`（`dsu-batt-ab-02` + 舊監控腳本，不計入乾淨驗收）**：
   - 實際穩定運行 `528.6 s` 後由 `oem stop` 正常返回（`returned 639141 0`），零 panic／UEFI 例外。
   - 舊 `boot_autolock_monitor.py` 因睡眠上限誤寫為 `0.2 s`，在 0–8 s 以 ~3 次/秒密集輪詢 USB，造成 t=28 s `ufs: no answer from the loader to request 17715 in 20 s` 及後續 5,222 條 `apfs: write failed: 5`。提交 `b09fa3f` 修正後，兩輪乾淨驗收均降為 **`0`**。
2. **`haotian` 乾淨 `reboot` 卡死 UEFI `ResetSystem`**：
   - `dsu-batt-ab-02` 在 `oem stop` 後 `kernel_resources_held` 歸零時落入 `ST->rt->reset_system(EfiResetCold)` 而掛死。
   - 提交 `b097525` 將 `platform_is_sm8750()`（含 `platform_haotian`）改走直接 `PSCI_SYSTEM_RESET`（含 ASan/UBSan 主機測試），編成 `dsu-batt-ab-03` 後，兩輪驗收均於 `oem stop` 後**自動無損返回 Android `_a`**。
3. **Android 原廠 Wi-Fi BDF／REGDB 只讀確認（2026-12-24 開機 `dmesg`）**：
   - `cnss: Downloading REGDB: peach/regdb_xiaomi.bin, size: 24278`
   - `cnss: Downloading BDF: peach/bd_o2.elf, size: 125288`

## 關鍵日誌摘要（脫敏）

- `battery: loader policy kernel-owned, kernel battery=1, EFI queries allowed=0`
- `init: skipping V57 camera resource mount (not present on this system volume)`
- `DATA-VOLUME-MODE: PERSISTENT APFS`
- `PERSIST-MARKER: /private/var/db/.haotian-persist-boots = 2`（Run 1）/ `= 3`（Run 2）
- `MiniIOMobileFramebuffer: panel mode 120: DCS 6d00 sequence sent; INTF1 frames +6 in 101005 us`（Run 1）/ `101006 us`（Run 2）
- `haotian-syna: ready: S3910 1439x3199, max10; posting to annibale-touch`
- `HOST_MANUAL enabled ctl=0 intf=1 auto=00000001 vsync=00180031 posted_start_per_present=1`
- `buttons: haotian GPIO6 bias readback verified; level=released`
- `say 28 SpringBoard: sb26: loaded in SpringBoard uuid=50b4cf86-fb4c-330a-b26b-2e5cf7d4f73d`
- 記憶體穩定：Run 1 末期 `free 7792 MB / available 10233 MB`；Run 2 末期 `free 8409 MB / available 10296 MB`。

## 驗收邊界

- 本報告僅證明 **B1 穩定性**（含持久 APFS 與自動 PSCI 返回）在 `payload-b1.bin` 配置下連續 2 × 900 秒無掉線且無儲存錯誤；不代表長期待機／Wi-Fi／音訊／系統服務已通過。
- B1 期間未啟用 `wifi` 與 `haotian_audio_play`；`ramdisk-services.apfs`（B2）、雙喇叭（B3）、Wi-Fi（B4）、藍牙（B5）將依序單獨驗收。
- `b1-clean-run1` 的 `final.log` 有一條 `com.apple.purplebuddy` 的 `Provision violated` Watchdog 行（未開機精靈未完成之用戶態超時，未影響核心運行或返回）。
