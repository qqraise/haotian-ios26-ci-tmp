# 实机证据：2026-12-16 `ab-both` 首轮 A/B

来源目录（本机，不进仓库）：`.tmp/autolock/abmatrix-20261216-095856/`。
复现命令：

```bash
python3 haotian-port/autoreboot-fix-20261215/scripts/run_ab_matrix.py --variants ab-both --seconds 420
```

| 文件 | 内容 |
|---|---|
| `ab-both-summary.json` | 矩阵汇总：存活 387 s、`panic_text_bytes=8`、panic 关键字全 0 |
| `ab-both-state-summary.json` | `monitor/state.json` 的非 events 字段 + 最后 4 个事件摘要（`android_restored=True`、`boot reason=bootloader,...`、掉线前 `result: running 0 0`） |
| `ab-both-rawdump-watchdog.txt` | 从 `rawdump` 前 256 KiB 提取的 APSS 看门狗咬狗 / reset 关键行（含咬狗时 PC 与 FP） |
| `ab-both-tail-log.txt` | 掉线前最后一次内核日志快照里 `battery:` / `HOST_MANUAL` / `tl: cf` 相关行，证明两个驱动同时运行 |

## 结论要点

- 复位是 CPU 停摆型硬件看门狗复位（rawdump minidump 中 `APSS Non Secure watchdog bite triggered`、
  `WDT: Triggering NS Watchdog Bite`、`Abort: Watchdog bite from PC 0xffffff8436c41cb4`），
  **不是内核 panic**——rawdump 前 256 KiB 无任何 panic 文本。
- 因此 `haotian-port/paniclog/` 的「panic 文本落盘」诊断对这条路径无效；
  后续需要改用内核进度心跳写入 loader mailbox / rawdump 自定义标记来定位停摆点。
- 详见上级 [README.md](../README.md) 第 5 节。

日志均已在前期脱敏（不含设备序列号、面板标识、内网网段）。每次轮询的完整快照
`monitor/t*.log` 为同一份 1.3 MB 内核日志的重复快照，未收录，只保留上述摘录。
