# C1 身份 v57 第一次單變因實機輪次（2026-12-24）

## 檔案與單一變因
- 唯一變因：payload 增加 `identity` entry = `v57\0`（`build_payload.py --identity v57`）。
- 內核：本地 packed `a7ffe6e4428357e50c45ba80d7403f9582b493bd29803dfc5965398666131ca8`
  （本地 CI 源 `7041f81b…`，未改內核）
- RAM 盤：`ramdisk-services-sb26.apfs` `bccf8b326366eb4b11dfe30d0b3549e1986d9445261bdd1bf3f3a6f9a6f31be0`
- 載荷：`payload-c1-v57.bin`
  `2f034c885a3bdfe55feaae180ee58599bcd0d72247f5c4c64ae7f91fdbce4378`
  （`--audio --audio-tone --audio-diag --identity v57 --return-after 0`；
  entries：`cmdline identity kernel memsize ramdisk rdimage`）
- loader：`Mu-haotian-dsu-batt-ab-03.img` `30ee1db2…`；DSU 指紋 `f61fa44841707782`
- 監控：`boot_autolock_monitor.py --seconds 180 --initial-delay 30 --step 10 --keep-every 30`
  output `c1-v57-run1`（快照保留到 `t0120.log`）

## 實機日誌結果
- loader/DeviceTree identity 已生效：
  - `payload entry 'identity' size 4`
  - `identity v57`
  - `GenericARMPE: platform "V57AP"`、`hardware target : v57ap`
  - `Darwin 25.6.0 iPhone18,3`（先前預設為 iPhone10,3/D22）
  - `init: skipping V57 camera resource mount (not present on this system volume)`
- 所有 t0030/t0060/t0090/t0120 快照均無 `Misconfigured` 字樣、無 panic/corpse；SpringBoard 成功起桌面。
- B3 測試音在 v57 身份下仍正常送出 T/B 訊號：
  - `input poll #0 t_ms=49 T=18397/18397 B=0/0 ok=1`
  - `input poll #3 t_ms=502 T=0/18397 B=17515/17515 ok=1`
  - `input poll #4..#11` 後回到 0；雙功放 play→standby，無保護停止。
- 音訊 shim 仍照舊注入 `iPhone16,2 / D84AP / MG 0xaf4ede83`（本輪未改 `audio_identity.c`）；
  系統 `sound_test` 仍是 `route: 0 outputs`、`QueueStart -66680`（與先前系統鈴聲路由缺口一致，非本輪新增）。
- 本輪在約 140 s 時 loader 被外部 `oem stop` 返回（`result: returned 1441823 0`，
  monitor 記為 `LEFT LOADER`，Android `_a` 已自動恢復）；非 kernel panic，另有並行 B4 實驗佔用同一手機。

## 尚未完成
- 180 s 完整窗口與 UI 人工確認（設定頁機型/圖示/狀態列是否正確、是否完全沒有 Misconfigured 對話框）尚未取得；
  本輪只能算「實機日誌初步通過」，C1 不宣稱完成。
