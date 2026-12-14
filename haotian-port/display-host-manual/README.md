# haotian 正常显示提交：解除约 60 Hz 的继承触发上限

正常界面已记录 **119.972 Hz** 的两秒窗口：提交 240、接口完成 240、换缓冲 240 次。另一个窗口为 **117.870 Hz**。
复杂界面仍有波动；尚未通过分析器要求的连续三个活动窗口稳定 120 Hz 验收。这不是光学刷新率测量。

## 修复

开启 `fb_host_manual=1 fb_host_ab=0 fb_haotian=1 fb_mode=120 fb_flip=2`，保留正常 `fb_dcs=4`。
DCS 初始化同步完成；缓冲区与路由就绪后，按已验证的退出流程停止继承的 DPU autorefresh。
现有 presenter 对每次换缓冲发送 flush 与 CTL_START，不运行额外的合成帧循环。
初始化失败会尝试恢复原始触发配置。默认不加 `fb_host_manual=1` 时行为不变。

**性能验收关闭同步录屏：`rec_mb=0 rec_secs=0 rec_scanout=0`。**
`recordFrame()` 在提交线程中回读 write-combining scanout，其耗时被计入驱动统计。上一轮开启录屏时约 22.3 ms/帧，
关闭后活动窗口按帧数加权约 4.9 ms/帧。两轮操作不是同轨迹回放，这个差值不代表录屏成本的精确估计。

## 证据链

| 数据 | 结论 |
|---|---|
| [Android 解锁模式与固定120 HS 对照](../display-android-root-20261214/) | 与 iOS 相同的五条 DDIC 命令在正常 Android 主机路径保持约 120；有效数据无 trace 丢失 |
| [同次启动主机触发 A/B](../display-host-ab/evidence/2026-12-14/host-ab/) | 自动 60.471 → 手动 119.998 → 恢复自动 60.490 Hz；寄存器恢复一致 |
| [有录屏正常提交](evidence/2026-12-14/recorded/) | 实际完成超过 60，但同步录屏明显污染正常性能统计 |
| [无录屏正常提交](evidence/2026-12-14/no-recording/) | 正常换缓冲达到 119.972 与 117.870 Hz 的完整计数窗口 |

[详细结果及设备恢复边界](RESULTS-20261214.md)。无录屏完整日志中两条关键记录位于原始第 7699、7775 行。
最后一次运行的 USB 恢复未验证成功，保留 `android_restored=false`，未将先前用户恢复 root 的状态套用于后续启动。
日志中的设备序列号与工作区路径已替换；[清单](SUBMISSION-MANIFEST.json)同时记录原文件与公开文件 SHA256。
计数、寄存器、时间和测量结果未改写。Android 的报告是该阶段历史记录，最终结论以本页和详细结果为准。
未公开早期失效、锁屏、丢记录及错误批处理样本，避免与有效数据混用。

## 源码与复现

- 基础 XNU：`iola1999/hackios-xnu-kernel`，`3a77e8eb653c7dbd963e6906dda98da72abe9629`。
- 修复提交：`e80e8ddf25f8f9deec395210dd2a4da26be06916`；[完整构建及测试](https://github.com/to-mid/haotian-ios26-port/actions/runs/49263132939)。
- `apply_kernel.py` 在 host-ab overlay 后应用；`haotian_host_manual.inc` 是实际呈现修复，`test_host_manual.cpp` 覆盖 13 项行为。
- 工作流 `.github/workflows/kernel.yml` 保留固定的源版本、overlay 顺序与完整构建。
- `build_payload.py --no-recording` 复用已核验的内核与根盘输入，生成关闭录屏的启动包；`run_once.py` 只进行临时启动与取日志。
  本地必须已有脚本所列的 baseline loader、DSU 头与匹配校验和的 ramdisk/rdimage；镜像不在本次日志和源码提交内。
  将根盘输入放在相邻 `display-host-ab/payload-inputs/`，由 `input-manifest.json` 核验。脚本不刷写或切换槽位。

在仓库根目录复算（只读原日志，生成分析 JSON）：

```sh
python3 haotian-port/display-host-manual/analyze_result.py --run-name evidence/2026-12-14/no-recording
python3 haotian-port/display-host-manual/analyze_result.py --run-name evidence/2026-12-14/recorded
python3 haotian-port/display-host-ab/analyze_result.py --run-dir haotian-port/display-host-ab/evidence/2026-12-14/host-ab
python3 haotian-port/display-android-root-20261214/analyze_runtime.py
clang++ -std=c++17 -Wall -Wextra -Werror haotian-port/display-host-manual/test_host_manual.cpp -o /tmp/haotian-host-manual-test
/tmp/haotian-host-manual-test
```

`extracted-snapshot-lines.log` 是采集快照中规范化、去重的 HOST 日志，补充完整日志，保留其源文件校验和。
分析器按累计换缓冲计数排序，对缺口窗口不作 120 Hz 验收；两个有效窗口均可在完整日志中直接核对。
