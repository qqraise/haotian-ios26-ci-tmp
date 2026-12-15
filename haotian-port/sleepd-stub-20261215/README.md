# sleepd XPC stub 放 ramdisk 的尝试与“约 3–5 分钟自动回 Android”排查（2026-12-15）

## 结论先说

1. **sleepd stub 成功工作**：`com.apple.sleepd` launchd job + `/annibale/bin/sleepd-stub` 已放入 ramdisk；日志出现
   `sleepd-stub: starting, service com.apple.sleepd.sleepserver` → `sleepd-stub: listening`，`bootdiag` 记录 `pid=37 name=sleepd-stub`。
   SpringBoard 的 `HKSPSleepStore ... sleepd.sleepserver ... invalidated` 报错从单次快照 1742 条降到 **0** 条。
2. **但自动回 Android 仍在发生**：带持续日志监控的多次临时启动里，iOS 仍在约 3–5 分钟后**静默重启**回 Android B 槽
   （Android `persist.sys.boot.reason.history` 最新均为 `bootloader,...`）。所以 sleepd 报错风暴不是重启根因。
3. **新线索（最可能方向）**：1 秒轮询抓到最后时刻的日志，三次运行在掉线前都出现同一序列：
   - `backboardd [Backlight] Setting minimum brightness level: 0.000000`（背光降到 0）
   - `SpringBoard [IdleTimer] attention client ... cannot reset ... Socket is not connected`
   - `backboardd [TouchEvents] canceling paths contacts: [... touching; locked; ...]`

   随后 1–10 秒内设备静默复位（无 panic、无 `THE KERNEL HUNG`、无 watchdog 超时文本）。下一步应验证**空闲自动锁屏/熄屏→睡眠路径**（禁用自动锁屏或持有防止 idle sleep 的断言）。

证据与哈希：[evidence/20261215/verification.json](evidence/20261215/verification.json)、摘录日志 [evidence/20261215/sleepd-monitor-selected.log](evidence/20261215/sleepd-monitor-selected.log)。`ramdisk-sleepd.apfs`（6.4 MB）和 `run-payload-sleepd.bin`（31.6 MB）不提交，按下面脚本可重建并核对哈希。

## 做了什么

- 自写最小 XPC stub：[src/sleepd_stub.c](src/sleepd_stub.c)
  - 以 `xpc_connection_create_mach_service("com.apple.sleepd.sleepserver", NULL, XPC_CONNECTION_MACH_SERVICE_LISTENER)` 监听；
  - 每个连接的消息回一个空 reply（带 `"error": "sleepd-stub: unavailable"`），不保存任何状态；
  - 入口 `__start` → `stub_start` → `dispatch_main()`。
- 链接脚本桩 [src/libSystem.tbd](src/libSystem.tbd)（iOS 26 的 XPC C API 符号在 `/usr/lib/libSystem.B.dylib` 里，系统里**没有** `/usr/lib/libxpc.dylib`）。
- ramdisk 增加：
  - `/annibale/bin/sleepd-stub`（arm64 Mach-O，`ldid -S -Cadhoc`，只依赖 `libSystem.B.dylib`）；
  - `/LaunchDaemons/com.apple.sleepd.plist`（[job/com.apple.sleepd.plist](job/com.apple.sleepd.plist)，Label `com.apple.sleepd`，`UserName=mobile`，`RunAtLoad`，`MachServices` 含 `com.apple.sleepd.sleepserver` 与 `com.apple.private.alloy.sleep.classd-idswake`，stdout/stderr `/dev/console`）；
  - 同步写入 `/xpc/launchd.plist` 的 `LaunchDaemons` 缓存（`launchd_unsecure_cache=1` 下文件本身不够）。
- 重建 ramdisk 与 payload：
  - [scripts/build_sleepd_stub.py](scripts/build_sleepd_stub.py)：在 VM 上用 clang-21 + iOS ld + ldid 编译并校验 `LC_UUID`/依赖；
  - [scripts/build_sleepd_ramdisk.py](scripts/build_sleepd_ramdisk.py)：基于 `combined-tree` 复制并加 stub/job、更新缓存、`mkapfs.py` 重打包、逐项校验；输出 `ramdisk-sleepd.apfs`；
  - [scripts/build_sleepd_payload.py](scripts/build_sleepd_payload.py)：用固定 kernel（`e4e44789…`）、`ramdisk-sleepd.apfs`、`rdimage` 打包 `run-payload-sleepd.bin`；
  - [scripts/boot_sleepd_monitor.py](scripts/boot_sleepd_monitor.py)：`adb reboot bootloader` → `fastboot boot Mu-haotian-dsu-persist-02.img` → `oem dsu demand` → `stage` → `oem run`，然后按 `--step`（本次最终 1 秒）先抓 `oem log`/`get_staged` 再查 `result`，直到设备离开 loader；不刷写、不改槽、不发 `oem stop`/重启。

最终产物（机器可读见 verification.json）：

| 对象 | 大小 | SHA256 |
| --- | --- | --- |
| `ramdisk-sleepd.apfs`（未提交） | 6,434,816 | `e60df76b1947cfb3cc63aff9f8d401b5a12d4d80720701a1b1c452be54c4f311` |
| `/annibale/bin/sleepd-stub` | 68,320 | `b58b154e7e312e158b4fdc5285b66dc7747894c5250a70f8ba97e6151a20bb8e` |
| `com.apple.sleepd.plist` | 362 | `c5f693e022cf730381cb6c4806fc621a179751724b822792d11d1e83329bb2a6` |
| `run-payload-sleepd.bin`（未提交） | 31,594,760 | `89ac58cf0bd50201010f3aa9f2b0f0611a3702dd326c91f3d14b28131a9428e4` |
| 固定内核 `kernel-audio-packed` | 20,964,680 | `e4e4478948798695f50440c9cd3c70d014047305d3838d6186921a50d6575a9a` |
| `rdimage`（bootstrap.apfs） | 4,194,304 | `4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e` |
| 加载器镜像 `haotian-port/persist-var/Mu-haotian-dsu-persist.img`（`dsu-persist-02`） | 2,373,632 | `f18ca580188facafc2a67e0e136b97aa5ff829b6b80aa5c3138982ad3e981859` |

## 上机验证（全部为临时 `fastboot boot`，每次实验后回 Android B 槽，无刷写/改槽）

| 运行 | stub 版本 | 轮询 | 结果 | 设备离开 loader（kernel 启动后） | Android boot reason |
| --- | --- | --- | --- | --- | --- |
| `monitor-20261215-172301`（pre-stub 对照） | 无 sleepd job | 10 s | SpringBoard 狂刷 `sleepd.sleepserver`（最后快照 1742 条），重启 | 290 s | `bootloader,1797326952` = 17:29:12 |
| `monitor-20261215-173649` | attempt 1（`-no_uuid` + `-lxpc`） | 5 s | dyld：`missing LC_UUID load command`；sleepd 报错 0；仍重启 | 265 s | `bootloader,1797327760` = 17:42:40 |
| `monitor2-20261215-174356` | attempt 2（去掉 `-no_uuid`，仍 `-lxpc`） | 3 s | dyld：`Library not loaded: /usr/lib/libxpc.dylib (not in dyld cache)`；仍重启 | 225 s | `bootloader,1797328148` = 17:49:08 |
| `monitor3-20261215-174951` | attempt 3（只链 libSystem，`pause()` 主循环） | 3 s | **stub 启动/listening（pid 37）**，sleepd 报错 0；仍重启 | 186 s | `bootloader,1797328465` = 17:54:25 |
| `monitor4-20261215-180501` | attempt 4（只链 libSystem + `dispatch_main()`） | **1 s** | **stub 启动/listening（pid 37）**，sleepd 报错 0；最后快照抓到熄屏/IdleTimer/locked 后立即掉线；仍重启 | 251 s | `bootloader,1797329440` = 18:10:40 |

最终一次（attempt 4）最后快照 `t0250.log` 的关键行（完整摘录见 `sleepd-monitor-selected.log`）：

```
sleepd-stub: starting, service com.apple.sleepd.sleepserver
sleepd-stub: listening
bootdiag: pid=37 name=sleepd-stub
2026-12-15 10:10:22.627247+0000 backboardd[33:798] [Backlight] Setting minimum brightness level: 0.000000 with fade duration 0.400000
2026-12-15 10:10:22.645673+0000 SpringBoard[28:893] [IdleTimer] attention client com.apple.SpringBoard.HomeGrabberView-6 cannot reset; error:Error Domain=NSPOSIXErrorDomain Code=57 "Socket is not connected" ...
2026-12-15 10:10:23.354738+0000 backboardd[33:799] [TouchEvents] canceling paths contacts: [pathIndex: 1; touchIdentifier: 16; touching; locked; destinations: ((hitTest); ...
2026-12-15 10:10:24.370394+0000 backboardd[33:887] [Backlight] Setting minimum brightness level: 0.000000 with fade duration 0.400000
... last line 10:10:24.820665 SpringBoard[28:525] [Motion] [CLIoHidInterface] Could not set all properties after too many retries. Giving up.
```

无 `panic`、无 `THE KERNEL HUNG`、无 watchdog 超时；`oem log` 在下一个 1 秒轮询即失败，随后 Android 上线。

## 踩过的坑（iOS 26 / 本移植环境）

1. **动态可执行必须有 `LC_UUID`**：之前 `audio_hal_mount` 是 freestanding 静态可执行可以用 `-Wl,-no_uuid`；动态链接 `sleepd-stub` 必须保留 `LC_UUID`，否则 dyld 直接拒绝（`missing LC_UUID load command`）。
2. **iOS 26 没有 `/usr/lib/libxpc.dylib`**：dyld 报 `not in dyld cache`。XPC C API 符号由 `/usr/lib/libSystem.B.dylib` 导出（仓库旁证：`attn_test` 只链接 libSystem 却引用 `_xpc_connection_create_mach_service` 等）；把所需 `xpc_*` / `__xpc_type_*` 写进 `src/libSystem.tbd`，只链接 `-lSystem`。
3. **XPC 事件回调需要主队列/runloop**：最初主线程 `for(;;) pause()`，XPC 的 block handler 没有机会运行；改为 `dispatch_main()`（仍在 `libSystem.B.dylib`）后事件循环正常。stub 里 `xpc_connection_set_event_handler` 为新连接设置 handler 并 `xpc_connection_resume`。
4. **launchd 缓存**：只放 `/LaunchDaemons/*.plist` 不够，必须同时更新 `/xpc/launchd.plist` 的 `LaunchDaemons` 字典（与 `combined-20261215` 的 audio 服务同一机制）。
5. **触发器的执行**：`com.apple.sleepd` job 有 `RunAtLoad=true`，launchd 在启动时就拉起 stub（日志 pid=37），无需等待按需连接。

## 仍未解释/下一步

- **自动回 Android 的根因尚未修复**：`loader_return_after=0` 在代码中是“不设返回时限”（加载器 `budget==0` 持续喂 Haven 看门狗），且内核心跳/日志一直活跃到最后一份快照；因此不是 loader 超时。也没有电池/接触异常（Android 侧电量 100%、`battery: BQ27Z561 SOC≈96–100% V≈4.2 V`，掉线前 `cpufreq` 温度 ~50 °C）。
- 三次运行（含 pre-stub 之外的所有 sleepd 运行）在最后 1–60 秒都出现背光降到 0 / `IdleTimer` / `TouchEvents ... locked`，紧接着静默复位；**下一步**尝试：
  - 写 SpringBoard 偏好禁用自动锁屏（例如 `SBAutoLockTime`），或
  - 在 ramdisk 放一个持有 `PreventUserIdleDisplaySleep`/`NoIdleSleep` 断言的 helper，或周期性重置 IdleTimer，
  - 然后再用 `boot_sleepd_monitor.py --seconds 600 --step 1` 观察能否越过 5 分钟并留在 iOS。
- stub 目前不实现真正的睡眠状态，也未观察到 SpringBoard 的连接/请求到达 handler（只有 starting/listening 行）；若后续需要完整 `HKSPSleepStore` 行为可再扩展。
- 其它边界同 `combined-20261215`：无 `darwin_nvram`（NVRAM/panic log 不落盘），2 GiB `userdata_gsi` 为过渡数据卷，所有启动仍是临时 `fastboot boot`。
