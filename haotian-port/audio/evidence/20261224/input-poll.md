# B3 `AUDIO_IN_MAX` 快速輪詢（2026-12-24，主機測試）

## 問題
`b3-diag-run1` 的完整 diagnostic snapshot 太慢，0.6 s 測試音可能在兩次 snapshot 之間結束，導致只看到
T 的一次 `AUDIO_IN_MAX=0xc`、B 全程 `0`，無法建立 T/B 兩聲道的 100 ms 時間線，也無法判斷 0.6 s
測試音（T 0.2 s、B 0.2 s、雙聲道 0.2 s）在保護輸入端的實際峰值。

## 改動
- `haotian-port/audio/haotian_cs35l43_play.inc`：
  - 新增 `haotian_play_input_poll()`：從已驗證 WMFW metadata 與 live algorithm table 解析一次
    `AUDIO_IN_MAX` 位址，之後每次 health poll 只讀 T/B 兩個 `AUDIO_IN_MAX`；最多 12 次（約 1.2 s）。
    不改任何可寫控制、不改保護或增益。
  - 每次印出 `haudio: input poll #N t_ms=... T=<current>/<peak> B=<current>/<peak> ok=...`。
  - 全量 snapshot 加 `#count t_ms=...` 標題。
  - power-on 時重設輪詢狀態與 start time。
- `haotian-port/audio/test_play_host.c`：更新 `diagnostic-window`/`diagnostic-off` 期望，檢查 poll 次數與
  `AUDIO_IN_MAX` 讀取次數（含失敗路徑不讀）。
- `haotian-port/wifi-peach-20261215/preflight.py`：B5 前檢加入 `pcie_sleep_clock=board pcie_smps_hpm=1
  pcie_aop_pdc=1` 與 `brh*`/`gng*` 模擬韌體集檢查；`haotian-port/persist-var/scripts/build_payload.py --bt`
  自動追加這些開機參數。

## 驗證
### 主機測試
- `python3 haotian-port/audio/test_play.py <local cs35-local.bundle>`：14 個模式全部通過（含 ASan/UBSan、
  `diagnostic-window` 與 `diagnostic-off`；用本機生成的 `.tmp/local-inputs/audio-fw/cs35-local.bundle`）。
- `test_tdm.py`、`test_serial.py` 通過。

### 實機日誌（2026-12-24，本地 CI 內核）
- 本地 CI 修正 minicrypto clobber 後內核 `7041f81b…`，`pack_kernel.py` 打入本地音頻固件 →
  `a7ffe6e4…`；RAM 盤 `ramdisk-services-sb26.apfs` `bccf8b32…`；B3 載荷
  `payload-b3-inputpoll-fixed.bin` `6f357758…`（`--audio --audio-tone --audio-diag --return-after 0`）。
- 監控 output `b3-inputpoll-run2`：`survived_seconds=45`、`result_after_stop=returned 21706…`、
  `android_restored: true`；無 protection stop。
- 關鍵輸入端時間線（`b3-inputpoll-run2/final.log`）：
  ```
  haudio: dual protected amplifiers playing
  daudio: haotian test tone queued 28800 frames (T, B, both; normal PCM guard)
  haudio: input poll #0 t_ms=50 T=18397/18397 B=0/0 ok=1
  haudio: input poll #1 t_ms=237 T=18397/18397 B=0/0 ok=1
  haudio: input poll #2 t_ms=340 T=1/18397 B=17515/17515 ok=1
  haudio: input poll #3 t_ms=445 T=0/18397 B=17515/17515 ok=1
  haudio: input poll #4 t_ms=636 T=13051/18397 B=17555/17555 ok=1
  haudio: input poll #5 t_ms=738 T=18397/18397 B=17515/17555 ok=1
  haudio: input poll #6 t_ms=839 T=15/18397 B=18/17555 ok=1
  haudio: input poll #7 t_ms=1026 T=0/18397 B=0/17555 ok=1
  ...（至 #11，t_ms=1535）
  ```
  T 峰值 18397、B 峰值 17555，序列符合測試音 `T 0.2 s → B 0.2 s → both 0.2 s`；兩顆功放保護後
  `AUDIO_IN_MAX` 都收到非零輸入。
- **完成**：2026-12-24 再播 `b3-tone-listen2`（同樣 T→B→both，T 峰值 18407、B 峰值 17515），用戶在聽完後確認「可以了」，B3 完成標準（用戶確認兩顆喇叭有聲）達成。
  先前 `b3-tone-run1` 已由用戶確認測試音有聲；`b3-tone-listen2` 為獨立重播輪次。
