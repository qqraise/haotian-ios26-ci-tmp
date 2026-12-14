# Android root 显示定位记录 — 2026-12-14

## 本次结论

手机已具备 KernelSU root，`su -c id` 返回 uid=0；本次没有安装 root、刷写镜像或重启。
已完成同一次 Android 启动中的有效 120 → 60 → 120 Hz 对照，并得到无丢记录的驱动事件时间线。

定位优先级已收紧到 **iOS 继承的硬件自动刷新路径，与 Android 正常逐帧 CTL_START 路径之间的差异**。
这是有实测支持的首要假设，还没有通过单变量修改证明因果，不能宣称已修复。

用户解锁后已补齐活动界面命令对照，并完成 **Android 内自动120 → 固定120 → 自动120** 的运行时单变量测试。
最终 HS 组严格匹配本机设备树命令，未锁屏、未丢记录；发送与 iOS 相同的固定120五条命令后，
Android 仍记录到 119.2–119.8 fps，厂商硬件同步信息约 120.16 Hz。
这支持把后续定位集中到 iOS 主机触发／继承状态，而不是继续猜测固定120模式命令是否本身只能运行60。
该试验使用 Android 正常主机链路，不能替代对 iOS 命令发送实现、面板实际接收和光学刷新率的验证。

## 用户解锁后完成的验证

### 活动画面真实切档：`unlocked_commands03/`

- 四次采样均确认 `showing=false`、`inputRestricted=false`。
- 60 档实测 59.9 / 58.2 fps；120 档实测 119.7 / 118.6 fps。
- 实际发出的命令序列分别逐条匹配本机实时设备树的 auto60 与 auto120；没有额外切档命令混入。
- 60 档启动间隔中位数 16.636 ms，120 档 8.324 ms；trace 丢记录为零。

### 固定／自动120单变量测试：`panel_fixed_hs04/`

这次使用驱动原有、带锁保护的 debugfs 命令接口，仅发送实时设备树中已有的模式命令；
DPU、DSI 原始寄存器没有被写入。Android 的主机端仍由正常驱动逐帧发起传输。

| 面板命令组 | measured_fps 三次采样 | 厂商同步信息 Hz | 逐包核验 | DPU +0x2b4 |
|---|---|---|---|---|
| 自动120，前对照 | 119.2 / 119.6 / 118.3 | 120.180 / 120.175 / 120.172 | 九包一致，全部 HS | 0 |
| 固定120，与 iOS 相同的五条命令 | 119.2 / 119.8 / 119.3 | 120.161 / 120.167 / 120.155 | 五包一致，全部 HS | 0 |
| 自动120，恢复对照 | 120.3 / 119.9 / 119.2 | 120.151 / 120.157 / 120.149 | 九包一致，全部 HS | 0 |

所有采样均未锁屏，trace overrun / dropped events 均为零。
读取到的 `last_cmd_tx_sts:0x1`、内核函数入口逐包记录和恢复组实际发包一起用于确认发送，未仅凭 sysfs 写入返回值判断。
`panel_fixed_hs04/mode-restoration.txt` 另保存最终恢复的逐包驱动状态。

**两个“自动刷新”需要区分**：

- DDIC 面板自动降档模式：本次 auto120 使用 `6d0c`，固定120使用 `6d00`。
- DPU 硬件 autorefresh：由 INTF +0x2b4 bit31 控制。本次 Android 三组都为关闭；iOS 历史日志为开启。

固定与自动的完整命令见 `live-panel-modes.json`；它们从手机当时运行的设备树直接读取，源归档为 `source/live-panel.tar.gz`。
运行 `python3 analyze_runtime.py` 重建 `runtime-analysis.json`，定量验收只使用匹配通过的 `unlocked_commands03` 和 `panel_fixed_hs04`。

### 诊断接口本身的限制

- `panel_fixed_ab02/` 为完整 LP 对照：厂商 mipi_rw 接口虽然填写 HS 选择参数，实际跟踪显示包带 LPM 标志，故未将它当作 HS 验收。
- `panel_fixed_hs03/` 的整组 debugfs 写入发生批处理暂存，阶段边界与实际发包不一致，严格序列匹配失败；不计入最终 HS 对照。
  后续改成逐包独立结束传输，并在 `panel_fixed_hs04` 开始前排出暂存的已知自动120命令。
- 最终 HS04 三个阶段均严格匹配预期包序列，且包数非零；分析脚本不会把“没有观测到包”误判为“全部 HS”。

## 有效数据

定量结论仅使用 `focused/`。运行 `python3 analyze.py` 重建 `analysis.json` 和三份 `timeline-*.csv`。

| 样本 | DRM 实际模式 | measured_fps 三次采样 | 逐帧启动间隔中位数 | TE/read-pointer IRQ 间隔中位数 | trace 丢记录 |
|---|---|---|---|---|---|
| 第一组 120 | 1440×3200，120cmd@120x30auto | 118.8 / 119.1 / 119.7 | 8.321 ms | 8.321 ms | 0 |
| 60 | 1440×3200，60cmd@60x10auto | 59.6 / 59.6 / 58.5 | 16.639 ms | 16.640 ms | 0 |
| 重复 120 | 1440×3200，120cmd@120x30auto | 119.7 / 118.5 / 118.4 | 8.321 ms | 8.322 ms | 0 |

有效采集 uptime 从 2481.91 秒到 2500.08 秒，boot id 记录在 `focused/boot-id.txt`。
采样同时记录了 trigger_start、TE/read-pointer IRQ、write-pointer IRQ、frame_done。
中断名称来自驱动，不等同于独立测量到的外部 TE 电气边沿或屏幕光学刷新率。

按硬件帧编号匹配，trigger_start → frame_done 的驱动观测间隔中位数：两组 120 为 1.844 / 1.850 ms，60 为 10.168 ms。
这个间隔包含触发相位和等待语义，**不能直接解释成 DSI 线上的纯传输耗时**。

## 能解释排查方向的寄存器对照

Android 数据为本次 `focused/*-2.txt` 的快照；iOS 数据来自此前 `display-rearm/fb-rearm/0036.17.log`。
INTF1 在 MDSS 映射中的基址已通过两边寄存器布局交叉核对为偏移 `0x36000`。

| 项目 | Android 活动 120 | Android 活动 60 | iOS 旧样本 |
|---|---|---|---|
| INTF1 +0x284，TE 配置 | 0x00000009 | 0x00000009 | 0x00000009 |
| INTF1 +0x288，TE 计数配置 | 0x00180031 | 0x00180062 | 0x00180031 |
| INTF1 +0x28c，同步高度 | 0xfffffff0 | 0xfffffff0 | 0xfffffff0 |
| INTF1 +0x29c，同步阈值 | 0x00040004 | 0x00040004 | 0x00040004 |
| INTF1 +0x2b4，硬件自动刷新 | 0x00000000 | 0x00000000 | 0x80000001 |
| 每帧显式启动 | trace 中存在 | trace 中存在 | flip 启动日志未进入 “a start each” 分支 |

Android 的 120 和 60 样本中，报告的 pixel clock 均为 171466666 Hz，byte clock 均为 160750000 Hz。
这说明本次正常切档不依赖这两个时钟翻倍；不能据此排除 iOS 的所有其他时钟或链路配置差异。

iOS 的同步计数值已经与 Android 120 档相同，因而“把这里从 60 档分频改成 120 档分频”不是当前数据支持的修复。
另一方面，iOS 硬件计数约 60 次／秒的采样发生在 `dcs_start()` 内，早于 `flip_start()` 完成和正常提交路径，
它已经反映出继承显示链路的问题，不能仅靠提高 SpringBoard 的软件请求帧率解决。

## 源码核对

Android 同平台参考源码：`MiCode/vendor_opensource_display-drivers`，`dada-v-oss`，固定提交
`edef4355ea99e442683a28609e16a51c6d3b3212`。它用于解释寄存器和路径，不宣称与手机当前 Android 模块逐字相同。

- `source/sde_hw_intf.c` 的 `sde_hw_intf_setup_autorefresh_config()`：+0x2b4 bit31 是 enable，低位是 frame_count。
- `source/sde_encoder_phys_cmd.c` 的 `sde_encoder_phys_cmd_trigger_start()`：autorefresh 为零时，走显式 `sde_encoder_helper_trigger_start()`；否则配置 autorefresh。
- 同文件 `_sde_encoder_phys_disable_autorefresh()`：退出自动刷新有断开 TE、停自动刷新、确认状态、再接回 TE 的处理，不应只盲写一个 enable 位。
- `source/MiniFramebufferFlip.inc`：iOS 当前先尝试仅 flush；只有 flush 不被接收时才启用 `flip.needStart`。已有日志显示它继续沿用自动刷新。
- 手机实际 `vmlinux` BTF 确认 `mipi_dsi_msg` 的大小为 40，type / flags / tx_len / tx_buf 的偏移为 1 / 2 / 8 / 16。

## 无效或用途受限的数据

- `raw/`：前期探查。驱动拒绝了部分窗口，导致脚本提前结束；手机未重启，刷新设置已恢复。
- `capture/`：首次广泛事件采样有 ring buffer overrun，且名为 `active60` 的请求实际上仍在 120 档。不可作为有效 60 档对照。
- `commands/`、`commands02/`：只读 kprobe 确实捕获到了 Android 自己发送的 DSI 命令，但后续界面已锁定，样本包括锁屏省电切档，不能冒充活动画面的稳定 60／120 档命令对照。
  在该数据中可以观察到 `6d00 → 6f14 → 3566 → 6f04 → 3500`，与已有 iOS 五条模式命令一致；
  这只确认 Android 也会发送该序列，不证明 iOS 已满足完整前置条件或整个显示路径正确。

## 接下来的最小验证

1. 已完成活动界面的 DSI 命令与相关事件同步捕获，并完成固定120的 HS 单变量对照。
2. 将 iOS 候选修复限制为一个因素：按官方路径正确退出继承自动刷新，并切到显式逐帧启动。
   保持面板命令、分辨率和时钟配置固定，记录切换前后触发／完成计数。
3. 下一次内核只构建一次，准备同一启动内切换、状态验证和失败恢复入口，避免每个参数重新启动。
   若显式启动达到约 120 次／秒而完成仍为约 60，则继续追查 DSI 门控和单帧传输；若完成也翻倍，才把自动刷新路径确认为原因。

本次没有把原始寄存器值写回正在运行的 Android 显示硬件；后续主动对照通过驱动已有的带锁命令接口完成，
使用的均为本机设备树已声明的120模式命令，并在结束时恢复自动模式。

## 操作恢复

采样结束自动恢复 system 的 peak_refresh_rate / min_refresh_rate / screen_off_timeout，
以及 secure 的 user_refresh_rate / miui_refresh_rate。
只使用独立 trace instance；未改动既有跟踪实例。临时 DSI kprobe 已删除；调试读窗口已恢复。
最终清理状态另存为 `cleanup.txt`。原始数据和脚本保留在项目内以便复查。
用户解锁后这一阶段的清理与设置恢复另见 `cleanup-unlocked.txt`。
