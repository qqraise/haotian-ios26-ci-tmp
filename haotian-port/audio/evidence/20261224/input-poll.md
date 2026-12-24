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

## 驗證（主機測試，無實機）
- `python3 haotian-port/audio/test_play.py <local cs35-local.bundle>`：14 個模式全部通過（含 ASan/UBSan、
  `diagnostic-window` 與 `diagnostic-off`；用本機生成的 `.tmp/local-inputs/audio-fw/cs35-local.bundle`）。
- `test_tdm.py`、`test_serial.py` 通過。
- 尚未雲端編譯、尚未實機；B3 仍待「T/B 分開聽」與實機 `input poll` 日誌才能更新狀態。
