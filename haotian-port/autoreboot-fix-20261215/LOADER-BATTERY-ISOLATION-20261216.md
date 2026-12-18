# 独立隔离 loader EFI 电池服务

> **2026-12-17 起（`dsu-batt-ab-02`）**：annibale / haotian 未指定 `loader_battery` 时默认不启动、不查询、不导出。下文「未指定」一行只适用于 `dsu-batt-ab-01`。

## 当前证据

session02 同时启用 kernel `battery=1 battery_readonly=1` 和 120 Hz 后约两分钟返回 Android；
session03 使用同一内核而 `battery=0` 时继续运行。长等待改为线程睡眠尚未解除复位现象，不能认为
看门狗的根因已经确定。

当前 loader 也读取 `battery=1`：它在 haotian 上会定位本机 ChargerEx/QcomCharger 协议并调用
`initialize(1)`，之后每约五秒同步查询状态。kernel 的 `battery_readonly=1` 不约束这些调用。
没有发现 loader 直接使用 K90 PMIC 地址写充电限值，也没有 `take_action()` 调用；但初始化的
副作用和 EFI 调用耗时不能由“后续是 getter”排除。

因此 `battery=0/1` 不是只改变 kernel 采样线程的一维实验。需要独立控制两个服务，再决定后续修复。

## 候选：`loader_battery=0/1`

新 loader 版本 `dsu-batt-ab-01` 增加明确启动参数，不需要修改或重编 kernel：

| 参数 | loader 初始化/查询 | 周期 loader 查询 | 导出 loader 电池缓存 | kernel 采样 |
|---|---|---|---|---|
| 未指定 | 保持原 `battery=1` 触发规则 | 保持原行为 | 保持原 `battery=1` 规则 | 仍由 `battery=` 控制 |
| `loader_battery=0` | 不调用 | 本轮禁止 | 本轮不导出 | 不受影响 |
| `loader_battery=1` | 独立请求，即使 kernel `battery=0` | 可执行 | 独立导出 | 不受影响 |

严格拒绝非法值、空值、重复参数；不用 `battery=01` 等语法技巧。原 `battery=` token 解析没有变化。
新参数仅控制 loader 主动发起的 EFI 电池调用，**不是关闭固件自身所有充电管理**。

实现范围：独立 `battery_policy.h`、每轮 start/cache 控制、`charger_poll_allowed` 及周期查询守卫。
无 PMIC 写、无新增初始化/反初始化 ABI、无 kernel 改动。

**必须使用新的 loader 并核对版本/日志**：旧 loader 会忽略新参数。运行日志应出现
`battery: loader policy disabled, kernel battery=1, EFI queries allowed=0` 等对应状态。

## 最小 2×2 对照

同一 kernel、同一 ramdisk、同一 loader 二进制和同一组其他参数，仅改变下列两个 token：

| 组别 | kernel | loader | 主要用途 |
|---|---|---|---|
| A | `battery=1 battery_readonly=1` | `loader_battery=0` | 只开 kernel 采样，排除 loader 主动 EFI 服务 |
| B | `battery=1 battery_readonly=1` | `loader_battery=1` | 两者同开，尝试复现 |
| C | `battery=0 battery_readonly=1` | `loader_battery=1` | 只开 loader EFI 服务 |
| D | `battery=0 battery_readonly=1` | `loader_battery=0` | 两者都关，对照 |

保留 `fb_host_manual=1`。Wi-Fi、音频、锁/唤醒操作等在所有组保持一致，避免使用不同 kernel
或不同固件状态的结果进行比较。至少观察越过原先两分钟和 387 秒窗口，并记录实际存活时间、
loader policy 日志、kernel gauge 首次/后续采样及最后进度日志；通过一个窗口仍不代表长期稳定。

每组应从已知的完整复位环境重新启动 loader；不要仅在同一个常驻 loader 中反复 `oem run`。
`loader_battery=0` 能停止后续主动调用，却不能撤销前一轮已经执行的 `initialize(1)` 或固件状态。
缺省模式刻意保留原行为，亦不清理历史初始化状态。

## 构建与产物

独立 workflow：`.github/workflows/loader-battery.yml`，名称 `loader-battery-isolation`，
只有手动 `workflow_dispatch`，无输入。Ubuntu 24.04 原生安装 clang/lld，不需要 Apple SDK、kernel
构建或任何固件文件。

编译宏为 `-DDIRECT_PHONE_PLAT -DPHONE_PLAT_HAOTIAN`，`BUILD_ID=github.sha`，版本固定
`dsu-batt-ab-01`。产物名 `loader-dsu-batt-ab-01-<source commit>`，包含：

- `loader-phone.efi`；
- `loader-phone.efi.sha256`；
- `build-manifest.json`：source commit、loader version、编译宏、所有 loader 源文件 SHA-256、
  workflow SHA-256、EFI 字节数和 SHA-256，及 ARM64/PE32+/EFI subsystem 检查结果。

此 workflow 只生成 EFI，不自动重打 boot image 或操作手机。主线程应使用已核验的当前 haotian
启动镜像封装路径替换 loader entry，保留其 BootShim/FD/DTB 等其他内容，并重新记录镜像 SHA。
不要为了快速构建改用不匹配的其他机型固件。

## 本机验证

- `test_battery_policy.py`：抽取真实每轮 start/cache/poll 代码块，连同实际 parser 严格编译执行；
  ASan/UBSan 通过，覆盖 2×2、默认行为、非法/重复参数、显式关闭已初始化服务的后续查询和缓存导出。
- `test_boot_safety.py`：12 项既有测试通过。
- 完整 `loader.c` 本机可交叉编译为 AArch64 Windows COFF object；只有既有
  `ramfb_phone_screen` unused warning。本机缺 `lld-link`，未本地完成 EFI 链接；由独立 workflow 完成。
- 未执行新 loader 或电池矩阵实机测试，未发布 branch。本方案用于隔离变量，不是已验证的重启修复。
