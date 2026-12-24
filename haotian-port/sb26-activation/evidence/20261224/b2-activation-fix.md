# B2 白屏修复：sb26 `_setupActivationState` 地址对齐（2026-12-24）

## 结果
`實機日誌` ＋ `用戶確認`：B2 补回 529 个按需服务后出现白屏（只有状态栏电量与 home indicator），原因是 `libannibale-sb26.dylib` 只校验 V57AP（iPhone18,3）的 `_setupActivationState` 地址 `0x22452fdc0`，而本机 23G90 D27AP（iPhone14,7）共享缓存的实际地址是 `0x224523dc0`（差 `0xc000`）。`checked_method()` 拒绝安装激活 hook，SpringBoard 走真实激活流程，被 `mobileactivationd` 拉起 `Setup` 白屏。

换成同时校验 V57AP 与 D27AP 的 `libannibale-sb26.dylib` 后，`activation_installed=1`、`activation call=1 previous=0 applied=2`，白屏消失并进入桌面，560 个服务全部保留，`mobileactivationd` 仍在运行但不再触发 `Setup`。

## 根因证据
- B2 原运行日志：`sb26: validate _setupActivationState address=23eabbdc0 expected=23eac7dc0 encoding=v16@0:8 match=0`，无 `activation_installed` 行，存在 `say 249 Setup: annibalemetal[Setup 249]` 持续渲染。
- 从本机 23G90 dyld 共享缓存独立推导：`expected_bytes`（16 字节 prologue）在 `.42` 分卷唯一命中；`.42` 的 `vmoffset=0x9f484000`、文件偏移 `0x509fdc0`、base `0x180000000` ⇒ unslid `0x224523dc0`；与 `V57AP - D27AP = 0xc000` 及日志 `slide=0x1c598000` 完全吻合。

## 修复与单变因
| 项目 | 旧 | 新 |
|---|---|---|
| `/lib/libannibale-sb26.dylib` | `5b92f18f`（仅 V57AP） | `8e13a2d6`（V57AP → D27AP 回退） |
| RAM 盘 | `9bbee97e` | `bccf8b32`（仅上述文件变化） |
| 载荷 | `466ceabe` | `3b9787f8`（kernel `f1ede8bd`、bootstrap `4bf011b5`、cmdline、loader `dsu-batt-ab-03` 不变） |

脚本：`haotian-port/sb26-activation/apply_sb26.py`；测试：`test_apply_sb26.py`（3/3 通过，改回旧源码会失败）。

## 上机验收（`.tmp/local-inputs/work/b2-sb26-run1`，本地证据不提交）
- `sb26: validate _setupActivationState address=231423dc0 expected=23142fdc0 ... match=0`
- `sb26: validate _setupActivationState address=231423dc0 expected=231423dc0 ... match=1`
- `sb26: build=23G90 activation_installed=1`
- `sb26: activation call=1 previous=0 applied=2`
- `sb26: boot unlock done after 4 attempts`、`sb26: wallpaper resumed (unlock)`
- 无 `Setup[...]` 渲染行、无 Corpse、无 panic；monitor 180 s 全存活、`result: returned 1441823 0`、`android_restored: true`
- 残余 `Code=4099` 仅为 DENY 中 `com.apple.notifications.logging` 与 `com.apple.routined.registration`，属预期

## 开源依据
- `Evsio0n/instantnoodle-xnu` `docs/subsystems/userland.md` / `docs/research/ios-userland.md`：上游保留 `mobileactivationd`，靠 SpringBoard 注入伪装已激活；不同 iOS build 须重推共享缓存地址表。
- `iola1999/hackios-redmi-k90-annibale` `docs/analysis/2026-11-09-crash-reports.md`：K90 全量按需服务登记后仍到可用桌面，关键是 SpringBoard hook 匹配 23G90。
