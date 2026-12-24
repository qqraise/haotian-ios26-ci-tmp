# B2 系統服務驗收（2026-12-24）

## 結果
`實機日誌` ＋ `用戶確認`：音樂、相簿、電話、圖示拖曳、備忘錄繪圖、截圖全部可正常執行。B2 完成標準達成。

## 修復鏈
1. `ramdisk-services.apfs`（`9bbee97e`）在 `ramdisk-combined.apfs`（`2a278fa9`，31 個服務）基礎上從本機 23G90 原廠 launchd 快取補回 529 個按需服務，共 560 個；`ReportCrash` 一併登記，因此崩潰會留 `.ips`。
2. 首輪白屏（只見電量與 home indicator）由 `libannibale-sb26.dylib` 的 V57AP 地址 `0x22452fdc0` 與本機 D27AP `0x224523dc0` 不符造成，激活 hook 未安裝而拉起 `Setup`。換成雙地址回退 dylib（`8e13a2d6`）後白屏消失，見 [sb26 證據](../../sb26-activation/evidence/20261224/b2-activation-fix.md)。
3. 用 `ramdisk-services-sb26.apfs`（`bccf8b32`）與 `payload-b2-sb26.bin`（`3b9787f8`）跑 300 秒 App 驗收輪。

## 上機證據（`.tmp/local-inputs/work/b2-app-run1/`，本地證據不提交）
- `sceneID:com.apple.Music-default`、`com.apple.mobileslideshow-default`、`com.apple.mobilephone-default` 均進入 `foreground` 後正常轉 `inactive`
- `bootdiag: pid=267 name=MobilePhone`、`bootdiag: pid=215 name=ReportCrash`、`MobileNotes[336]`
- `druid; drag-and-drop` touch stream 建立與釋放
- `Corpse: 0`、`EXC_CORPSE_NOTIFY: 0`、`Snapshot generation resulted in an error: 0`、`THE KERNEL HUNG: 0`
- 殘餘 `Code=4099` 為 DENY 中已排除的 `com.apple.notifications.logging` 與 `com.apple.routined.registration`，屬預期
- monitor：`survived_seconds: 300`、`left_loader_at: null`、`result: returned 1441823 0`、`android_restored: true`

## 下一步
B3 喇叭（`--audio --audio-tone` 先播 0.6 秒測試音，看 `AUDIO_IN_MAX`，兩個喇叭分開聽；首次出聲前音量調最低並在場）。
