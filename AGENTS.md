# haotian iOS 26 移植：AI 工作指南

給在這個倉庫裡工作的 AI（Claude Code、Codex 等）。目標：把下面的任務依序做完，讓小米 15 Pro（haotian，SM8750）上的 iOS 26.6.2（23G90）穩定運行，聲音、Wi-Fi、音樂、相簿可用。

整理日期：2026-12-17。和其他文件衝突時，先看倉庫實際內容，再看日期較新的文件。

## 1. 現在的狀態

能用：桌面、GPU、觸控點擊與滑動、120 Hz、亮度與鎖屏、`/private/var` 持久保存、電量讀取、按鍵。

| 問題 | 原因 | 修復狀態 |
|---|---|---|
| 2～7 分鐘後自動重啟 | 未定案。已確定的缺陷：loader 的 K90 保護在 haotian 上失效 | 已改，**未上機** |
| 喇叭無聲 | TDM 資料送到 lane 0，功放接在 lane 1（GPIO124） | 已改，**未上機** |
| 音樂、相簿打不開 | 啟動後崩潰；RAM 盤只登記約 30 個系統服務（原廠 691 條）。後者是原因屬於推斷 | 工具已寫好，**未上機** |
| Wi-Fi | 晶片型號、三個韌體、熱重置位址、供電都按錯機型處理 | 已改，**未上機** |
| 藍牙 | 內核只找 K90 的韌體名 | 已改，**未上機**；iOS 側元件還缺 |
| 感測器 | 缺 4 GB 以下記憶體和本機設定檔 | 原因已知，未改 |
| 振動、相機、行動網路 | 沒有對應驅動 | 未做 |

修復都在分支 `haotian-fix-20261217`。各驅動細節見 `haotian-port/DRIVERS-20261217.md`。
內核來自 Redmi K90，很多硬體值不適用這台手機。**改任何驅動前必讀 `haotian-port/ANDROID-DRIVERS-20261217.md`**：原廠值去哪查、哪些已確認不同、哪些不能碰。

## 2. 不可違反

**手機**
- 只用 `fastboot boot` 暫時啟動。不執行 `fastboot flash`、`erase`、`set_active`、分區修改，也不執行 loader 的 `oem flash_boot`、`oem logwrite`、`oem android`、`oem dsu patch`。
- `oem dsu varzero`、`oem dsu varpatch`（以及 `provision_var.py`、`run_boot.py --provision-dir`）會清掉 iOS 資料卷，用戶明確同意後才能執行。
- Android 的 userdata 沒有備份。任何可能動到它的步驟都停下來問用戶。
- 每次上機前，告訴用戶要啟動哪個映像、哪個載荷、預計多久，等用戶同意。同一時間只有一個 AI 操作手機。
- 保留 `battery_readonly=1`，不開 `touchscreen=`、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`、`modem=`。原因見 `ANDROID-DRIVERS-20261217.md` 第 3 節。
- 不繞過功放保護，不調高增益。第一次出聲前請用戶把音量調到最低並在場；有爆音、異響或發熱立即 `oem stop`。

**倉庫（公開）**
- 不提交：Apple 的檔案（系統映像、`launchd.plist`、FeatureFlags、dyld cache）、廠商韌體、本機校準、手機序號、MAC、token、密碼、載荷。日誌先脫敏。
- 不推送 `main`，不強制推送。從 `haotian-fix-20261217` 開分支，用 PR 合併。
- 不在對話裡索取或接收 token、密碼；需要登入時請用戶自己登入。

**結論**
- 沒在手機上驗證過的，不寫「已修好」。用這四級：`主機測試` → `已編譯` → `實機日誌` → `用戶確認`。
- 「DMA 完成」不等於有聲音，「驅動就緒」不等於能上網。

## 3. 做事方式

1. 開工先讀：本檔 → `STATUS.md` 第一段 → 該任務對應的 README。動到驅動時，先走完 `ANDROID-DRIVERS-20261217.md` 第 8 節的檢查表；查不到原廠依據就不改。
2. 每次上機只改一個變因；載荷、映像、RAM 盤都記錄 SHA256。
3. 內核改動寫在 `haotian-port/*/apply_kernel.py`（對固定的上游提交做錨點替換），不要提交改過的內核原始碼。新改動要有能在主機上跑、而且改回舊值會失敗的測試，並加進 `.github/workflows/kernel.yml`。
4. 同一個測試失敗兩次又沒有新證據，就停下來，把日誌和兩個候選原因交給用戶，不要繼續猜。
5. 缺檔案時先查第 5 節；查不到就問用戶，不要用別的機型的檔案代替。
6. 做完一項：證據放 `haotian-port/<主題>/evidence/<日期>/`，更新 `STATUS.md` 開頭和 `haotian-port/DRIVERS-20261217.md` 的表格，再提交。
7. 用繁體中文回覆用戶，先說結果，再說用戶要做什麼。

## 4. 任務順序

前一項的完成標準沒達到，不要宣稱後一項完成。標「可並行」的不用等。

| # | 任務 | 需要手機 | 完成標準 |
|---|---|---|---|
| A1 | 推送修復分支 | 否 | GitHub 上有 `haotian-fix-20261217` |
| A2 | 盤點輸入檔（可並行） | 否 | 第 5 節每一項都有「路徑＋SHA256」或「缺，來源是…」 |
| A3 | 讓上機腳本能在 Mac 執行（可並行） | 否 | `--help` 能跑，沒有寫死的 Windows 路徑 |
| A4 | 寫唯讀提取工具（可並行） | 測試時要 | 能從手機取出指定檔案，雜湊可重複 |
| A5 | 修正已確認的 K90 差異 | 否 | 亮度上限與啟動參數改好，測試通過 |
| A6 | 雲端編譯內核並打包 | 否 | Actions 全綠，`pack_kernel.py` 成功 |
| B1 | 穩定性 | 是 | 連續兩次運行 900 秒不掉線 |
| B2 | 系統服務 → 音樂、相簿 | 是 | 兩個 App 能打開；或取得 `.ips` 崩潰報告 |
| B3 | 喇叭 | 是 | 用戶確認兩個喇叭都有聲 |
| B4 | Wi-Fi | 是 | 能在設定裡連上網路並開網頁 |
| B5 | 藍牙掃描 | 是 | 日誌出現 `bt: done: … LE devices in 10 s` |
| C | 感測器、身份 `v57`、觸控拖曳 | 是 | 見第 7 節 |

B1 沒過也可以先做 B2，但要註明「B1 未過」。以前每次撐 2～6 分鐘；同一內核設 `battery=0` 時曾持續運行，取證時可以用它換時間（`build_payload.py` 要先加選項）。

### A1 推送
用戶執行修復包裡的 `推送到GitHub.command`。完成後用 `git ls-remote` 核對，再 clone 這個分支工作。

### A2 盤點
第 5 節之外，再用 `ANDROID-DRIVERS-20261217.md` 第 6 節的唯讀指令，在 Android 上確認 Wi-Fi 實際使用的板級檔。

### A3 上機腳本
`run_boot.py`、`provision_var.py`、`read_firmware_fat.py` 直接可用（從 PATH 找 `adb`、`fastboot`）。以下檔案寫死了 Windows 或虛擬機路徑，要改成環境變數（建議 `HAOTIAN_ROOT`、`ADB`、`FASTBOOT`、`HAOTIAN_WORK`），沒設時用 PATH 和倉庫根目錄：
- `haotian-port/autoreboot-fix-20261215/scripts/`：`boot_autolock_monitor.py`、`run_ab_matrix.py`、`build_ab_variants.py`
- `haotian-port/paniclog/read_part.py`

B1 必須用 `boot_autolock_monitor.py`：手機中途掉線時，`run_boot.py` 會因 fastboot 逾時直接退出，留不下記錄。

### A4 唯讀提取工具
倉庫裡還沒有。`tools/apfs_reader.py` 的 `Container(path, image=物件)` 接受任何有 `read(offset, length)` 的物件，所以只要把 loader 的讀取命令包成這個物件：
- 系統盤：`oem dsu read OFFSET LENGTH`，取原廠 `launchd.plist` 和 FeatureFlags，不用重新下載 IPSW。
- 資料卷：`oem dsu varread OFFSET LENGTH`，取崩潰報告。

參數是十六進位、4 KiB 對齊、每次最多 4 MiB，接著用 `get_staged` 取回。要先 `oem dsu demand aefd51cae6dc43a4`，而且 loader 剛啟動、沒有跑過內核。參考 `read_firmware_fat.py` 的命令白名單寫法。

### A5 已確認的差異
`ANDROID-DRIVERS-20261217.md` 第 2 節第 3 項（亮度上限）改內核，只在 `fb_haotian=1` 時生效；第 4、6 項在 `build_payload.py` 加 `torch_ma=100 cam=0`。改之前把方案給用戶看。其餘項目先不動。

### A6 編譯與打包
```sh
gh workflow run kernel.yml --ref 分支名 -f wifi=yes       # A5 所在的分支
gh run list --workflow kernel.yml --limit 1     # 取得 RUN_ID
gh run watch RUN_ID && gh run download RUN_ID   # 核對 kernel.sha256
python3 haotian-port/audio/pack_kernel.py mach.development.bcm2837 FW_DIR \
  --output kernel-packed --manifest kernel-packed.json
```
沒有 `gh` 就請用戶在網頁 Actions → `kernel-xnu12377` 執行。編譯失敗先看是哪個 `apply_kernel.py` 步驟。改完必須更新測試，不要放寬錨點檢查。

### B1 穩定性
映像 `Mu-haotian-dsu-batt-ab-02.img`，先不加 Wi-Fi 和聲音：
```sh
python3 haotian-port/persist-var/scripts/build_payload.py --workdir WORK --no-verify-inputs \
  --mkpayload haotian-port/persist-var/loader/mkpayload.py --loader-version dsu-batt-ab-02 \
  --kernel kernel-packed --ramdisk ramdisk-combined.apfs --return-after 0 --output WORK/payload-b1.bin
```
`WORK` 裡要有 `bootstrap.apfs`。`--return-after` 預設 600 秒會自己返回，B1 一定要設 `0`。完成 A3 後：
```sh
HAOTIAN_SERIAL=adb看到的序號 python3 haotian-port/autoreboot-fix-20261215/scripts/boot_autolock_monitor.py \
  --image Mu-haotian-dsu-batt-ab-02.img --payload WORK/payload-b1.bin --loader-version dsu-batt-ab-02 \
  --seconds 900 --out WORK/b1-run1
```
掉線後**先取 PMIC 復位紀錄**（`ANDROID-DRIVERS-20261217.md` 第 5 節），它能分辨是電壓、過流、過熱還是 SoC 端復位。再按 `haotian-port/autoreboot-fix-20261215/ROOTCAUSE-20261217.md` 第 4 節的表判斷，找 `UEFI EXCEPTION … elr/esr/far`。

### B2 音樂、相簿
按 `haotian-port/launchd-jobs/README.md` 用 `build_ramdisk.py` 做出 `ramdisk-services.apfs`，其餘和 B1 相同。開機等兩分鐘，依序開音樂、相簿、電話，再試圖示拖曳、備忘錄繪圖、截圖。
還是崩潰就用 A4 的工具取 `/private/var/mobile/Library/Logs/CrashReporter/` 的 `Music-*.ips`、`MobileSlideShow-*.ips`，按報告修，不要再加服務碰運氣。

### B3 喇叭
`build_payload.py --audio` 固定 `haotian_audio_tone=0 haotian_audio_diag=0`，先加一個選項讓兩者能設為 1。先播 0.6 秒測試音，看 `AUDIO_IN_MAX` 是否非零，再按 `haotian-port/audio/ROOTCAUSE-LANE-20261217.md` 的表判斷。兩個喇叭分開聽。

### B4 Wi-Fi
RAM 盤用 B2 的同一條指令，再加 `--fw-dir` 和 `--cmdline`；系統服務不能省，缺 `configd` 時驅動正常也不會有網路。韌體用 `read_firmware_fat.py --partition modem_b --serial xnuloader --loader-version dsu-batt-ab-02` 取，先 `--list /image/peach` 看實際檔名。板級檔用 `bd_o2.elf`（改名 `bdwlan.elf`），監管檔用 `regdb_xiaomi.bin`（改名 `regdb.bin`），不要用原本就叫 `bdwlan.elf` 的那個。步驟、檔名和各階段的成功日誌見 `haotian-port/wifi-peach-20261215/README.md`。

### B5 藍牙
B4 的載荷加 `--bt 3`。見 `haotian-port/bluetooth/README.md`。

## 5. 不在倉庫裡的輸入檔

| 檔案 | SHA256 | 來源 |
|---|---|---|
| `Mu-haotian-dsu-batt-ab-02.img` | `350ce7db9ddc32cc06f03f0665fd13006655c97337c1c555a24c8e9d647ab4b7` | 修復包 zip |
| `ramdisk-combined.apfs` | `b82c4d1b4f4f863f8744c1990a078b0e925abfec1836a3b81d0cd7fa32ab6a7b` | 舊構建機 `~/haotian-tests/20261215-combined/` |
| `bootstrap.apfs` | `4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e` | 同上 |
| CS35L43 韌體 5 個 | 寫在 `audio/pack_kernel.py` | 手機 `odm` 分區 `/firmware` |
| `crus_calr.bin`（校準） | 本機專有 | 手機 `persist` 分區 `/audio/` |
| 原廠 `launchd.plist`、`FeatureFlags/Domain/` | — | 手機上的 23G90 系統盤（A4）或用戶自己的 IPSW |
| `mkapfs.py` | — | `iola1999/hackios-xnu-userland` 的 `tools/apfs/` |
| PEACH Wi-Fi、藍牙韌體 | 取出時記錄 | 手機 `modem_b`、`bluetooth_b` |
| iOS 系統盤 | demand 指紋 `aefd51cae6dc43a4` | 已作為 DSU 裝在手機上；指紋只適用這台 |

12-16 的工作留下過較新的 RAM 盤和韌體，路徑在文件裡寫作 `device-test-20261216/`、`next/`。先問用戶這些檔案在哪台電腦上。

## 6. 環境與指令

- Mac（Apple Silicon）：`adb`、`fastboot` 37.0.3 在 `~/Library/Android/sdk/platform-tools`。腳本需要 Python 3.9 以上。
- 內核只能在 GitHub Actions 的 macOS runner 編譯。`SETUP.md`、`REPRODUCE.md` 是按 Windows 主機加虛擬機寫的；編用戶態的 `userland.yml` 在另一個倉庫 `to-mid/haotian-kernel-ci`（本倉庫的副本在 `github-kernel-repo/`），`build.yml` 的 userland 部分只是範本。
- 手機要在 Android B 槽、已開 USB 偵錯。進 iOS 後 adb 不通是正常的，改用 `fastboot -s xnuloader`。
- 內核運行中可用 `oem log`、`getvar result`、`oem screenshot`、`oem stop`，不能 `stage`。`oem sh` 曾經只被接受、沒有輸出，不要依賴它。

主機測試（不需要手機和韌體，改動前後都要跑）：
```sh
for t in launchd-jobs/test_restore_jobs wifi-peach-20261215/test_preflight \
         wifi-peach-20261215/test_read_firmware_fat sensor-wifi/test_apply_kernel \
         persist-var/loader/test_battery_policy persist-var/loader/test_fault_state \
         persist-var/loader/test_boot_safety persist-var/scripts/test_scripts \
         audio/test_audio_mount display-lock/test_preferences; do
  python3 haotian-port/$t.py || echo "失敗：$t"
done
```
需要內核樹的測試由 `kernel.yml` 執行。

## 7. 之後的任務

- **感測器**：要 `pcie=10`（loader 才會留 `lowdma`）加上本機的感測器設定檔。放進資料卷可參考 `build_ramdisk.py` 的 `WIFI_SKELETON`。`persist` 裡有校準資料，不提交。
- **身份 `v57`**：現在以 iPhone X 身份運行，系統盤卻是 iPhone 17 的。單獨試一次，同時觀察聲音。
- **觸控拖曳、繪圖、截圖**：B2 之後先重測；仍失敗再開 `haotian_input_trace=1`，不要先改觸控解碼。
- **振動（CS40L26）、相機、行動網路**：各是獨立的移植工作，開工前先寫方案給用戶選。
- **真正的 `darwin_var` 分區**：不可逆，只有用戶決定並完成備份後才做。

## 8. 已經試過、不要重走

- USB CDC-ACM 序列埠、UniXNU 啟動鏈、「UFS 認不到 LUN」：見 `README.md`「明确作废的结论」。
- 「387 秒那次重啟是看門狗咬狗」：證據不足，那份記錄來自另一次啟動。
- `sleepd` 缺失、自動鎖屏、電量不足、loader 逾時：都已排除，不是重啟原因。
- 用常亮或防休眠來避免重啟：不是修復，不採用。
- 把 PEACH 當成 WCN7850、把 lane 0 當成喇叭輸出、Wi-Fi 板級檔用 `bd_p81.elf`：都是錯的。

## 9. 回報格式

```
任務：B2 音樂、相簿
結果：音樂能打開；相簿仍崩潰（證據：實機日誌）
改了什麼：…（檔案、提交）
用的檔案：映像／內核／RAM 盤／載荷的 SHA256 前 8 碼
下一步：…
需要你做：…
```
