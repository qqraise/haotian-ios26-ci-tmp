# 自动重启复核：K90 保护在 haotian 上静默失效（2026-12-17）

状态：**主机侧测试与 EFI 链接通过，尚未上机**。第 2 节是由源码确定的缺陷；第 3 节是它与重启的关系，仍是待验证的假设。

## 1. 更正：387 s 那次复位没有「看门狗咬狗」的证据

旧结论把 rawdump 里的咬狗记录当成了本次复位类型，以下四点不支持：

1. haotian 上看门狗从未由我们启用。`wdt_arm()` 首行是 `if (PLAT != &platform_annibale) return;`，
   实机日志为 `platform haotian`，因此 `wdt_armed=0`，内核也拿不到 `hv_wdt_pet=1`。
2. 即使启用，期限也对不上。loader 设 30 s，内核运行时设 60 s；rawdump 记录的未喂狗时间是
   `(608239-416854)/32768 = 5.84 s`，且发生在开机后约 21 s，是另一次启动。
3. 掉线前内核仍在推进。最后一次正常应答在 `…792.03`，由 Android uptime 反推其内核约在 `…800.6` 启动，
   间隔约 8.6 s，还要扣掉 XBL/ABL 时间。长期停摆后才咬狗应先看到日志长时间停住，证据里没有。
4. `Abort: … from PC 0xffffff8436c41cb4, FP …` 不能用来定位 XNU。开源 Gunyah 的 `hyp/misc/abort` 用这一格式打印
   **hypervisor 自己**的返回地址和栈帧；该值也不在 XNU 静态映射（`0xFFFFFFF004000000` 起）内。不要拿它去符号化内核。

`boot reason = bootloader` 也没有信息量：每轮都先执行 `adb reboot bootloader`。
掉线前的 `HOST_MANUAL` 约为 10 次/秒（`rate_millihz≈10000`），不是 120 次/秒，
所以「忙等与 8.33 ms 提交窗口争抢」在那一刻也不成立。

## 2. 确定的缺陷

移植时给 loader 加了 `platform_haotian`，但上游按 `PLAT == &platform_annibale` 写的保护没有跟着扩展：

| 位置 | K90 行为 | haotian 原行为 | 本次处理 |
|---|---|---|---|
| `charger_start()` / `charger_poll()` | 不启用 EFI 充电服务 | `battery=1` 就 `initialize(1)`，之后内核运行中每 5 s 调用 | **默认关闭**；`loader_battery=1` 仍可显式开启做对照 |
| `exception_handler()` | 记录故障，USB 保留 300 s 供读取 | 内核运行中直接 `PSCI SYSTEM_RESET`，日志全失 | **与 K90 一致** |
| `run_on_other_cpu()` 事件流 | WFE 有约 1.7 ms 唤醒 | 没有 | **与 K90 一致**（DSU demand 路径目前不走 WFE） |
| `wdt_arm()` | 启用虚拟看门狗 | 不启用 | 不改：会引入新的复位源，干扰本次定位 |
| `run_on_other_cpu()` 起始关中断 | 立即屏蔽 | 前 24 s 不屏蔽 | 不改：涉及启动前段存储日志，需单独实机验证 |
| `reboot()`、LK 重启 | 直接 PSCI / SPMI 标记 | UEFI reset | 不改，未见问题 |
| Boot LUN、常驻镜像上限、`rdfile` | annibale 布局专用 | 不适用 | 不改，**不得**照搬 |

EFI 轮询对 iOS 没有收益：它导出的 `battery_shared_pa` 在固定的内核树中没有任何读取者，
电量来自内核自己的 BQ27Z561 采样。

因此过去的 `battery=0/1` 同时切换了两件事：内核采样线程和 loader 的 EFI 轮询。「关电池就不重启」不能单独归因于内核线程。

## 3. 与重启的关系（假设）

loader 核在屏蔽中断的状态下调用高通 UEFI 充电驱动，而 XNU 同时在使用 ADSP/GLINK。若该调用，或 loader 核上任何
UEFI 代码触发同步异常 / SError，旧代码会立刻 PSCI 复位，表现就是内核日志正常、突然掉线、没有 panic、loader 失联、回到 Android。
现象吻合，但没有取得异常记录，所以不能写成已证实。已知的不利证据：此前反馈「单开电池不触发」，而单开电池时 EFI 轮询同样存在。

## 4. 上机验证

必须使用新 loader（`version-bootloader` 含 `dsu-batt-ab-02`），每组都从完整复位开始。

```bash
export HAOTIAN_SERIAL=<adb devices 显示的序列号>
python3 build_ab_variants.py        # 在构建 VM 上
python3 run_ab_matrix.py --image <dsu-batt-ab-02 镜像> --seconds 900 \
        --variants gauge-only gauge-loader loader-only none
```

| 结果 | 含义 |
|---|---|
| `gauge-only` 稳定，`gauge-loader` 或 `loader-only` 掉线 | EFI 轮询是触发源，保持新默认即可 |
| 掉线后 loader 仍在线，`result: firmware-fault …` | 取 `after-*.log` 中的 `UEFI EXCEPTION … elr/esr/far` |
| 四组都掉线且 loader 失联 | 不是 loader 核异常；查 PMIC/NoC/安全侧复位，重点看 `md_RST_STAT.BIN`、`md_PMIC_PON.BIN` |
| 只有含内核采样的组掉线 | 回到 GPIO52/53：同一总线还有 0x6e 电荷泵，设备树标记为 `qcom,shared` |

`--seconds` 取 900 是为了明显越过 387 s；通过一次仍不代表长期稳定。
