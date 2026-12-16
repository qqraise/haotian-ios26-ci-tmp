# 新现场与真实 input26 二进制复核

## 范围及方法

本轮收到实际新内核启动后的反馈：可唤醒、能点击，但图标不能拖动、笔记绘图失败，电源加音量不能截图。只分析本地现场文件及实际打包二进制，没有发送 adb/fastboot、没有操作正在运行的手机。

使用 reverse-engineer-anything 技能的“区分已发货制品、参考源码与运行证据”流程。当前没有可用 REA 工具/CLI，未安装或联网；以下明确为 macOS `nm`/`otool -tvV` 普通工具证据，不是 REA Evidence。

实际候选制品：`boot-test/audio-fix-20261214/artwork-v9-probe-first-tree/bin/input26-service`，SHA256 `42ecde0b54f0f0904bc6a5341253963314a8e17352563525c71a358996df3779`。仍需由当前 ramdisk 制品清单确认它就是现场所执行的完全相同字节。

## 确认结果：不能把“未看到 tl:i”直接归为 MOVE 丢失

- `session01/t060.log` 2218～2432：input26 pid34 首次注册失败。
- 同一文件 5892～6403：随后 pid60 启动，服务成功注册并读取输入队列，初始 TouchDetectionMode 为 `0xff`。因此初次注册失败不能当作整个启动期间都没有输入服务。
- **`session01/t085.log` 3729/3732/3733**：内核 MOVE `tl:p 2 ... at 122410243`，用户态对应 `tl:i 2 posted 122410243 read 122410249 sent 122410343`，并有 `tl:split ...ok 1`。
- 后续 3861～4184 还有另外三条 MOVE 及 UP 的对应读入/派发，返回均 `ok 1`。这说明至少这些现场事件已通过内核队列、用户态事件构造和 MIG 派发。
- **较晚 `user-feedback.log` 的约 520.65～520.76 秒手势确有坐标变化 MOVE，但没有保留下对应 tl:i**。两段现场不是同一时间，不能用前段证明后段成功，也不能在音频大量输出、日志环形覆盖/交织的前提下，仅凭缺失将后段断定为队列丢失或输入门控。
- MIG 返回成功仍不等于 backboardd/UIKit 接受完整手势；当前缺少后半段 UI 触摸路径证据。

## 实际二进制中的 HID 构造

`otool -tvV` 证实 send_touch 被内联进 main，而不是独立符号消失就代表该函数未运行：

- `0x100004564..4574`：MOVE 的 child change=4；DOWN/UP=3。
- `0x100004774..47b8`：MOVE hand mask=4；DOWN/UP hand mask=`0x23`（RANGE|TOUCH|IDENTITY），调用真实 `_IOHIDEventCreateDigitizerEvent`。
- `0x1000047f8..48b0`：遍历 10 个状态槽，活动手指全部附加；index 从 1 起、identity 从 2 起，与稳定槽号关联。
- `0x10000482c..4868`：调用真实 `_IOHIDEventCreateDigitizerFingerEvent`，active range/touch 保持为真，UP 时清除；有 edge 标志保留。
- `0x1000048b4` 之后：调用 `_dispatch_input_event`；二进制包含 tl:i 与 tl:split 诊断字符串及路径。

这些相关结构与所查 K90 standalone reference 一致。**没有发现能据此定案的“MOVE 被构造成 UP”“每次换 identity”或“只提交当前一指”的二进制差异。** 旧 `inject_touch.inc` 的不同函数声明/hand mask 不能替代当前二进制证据。

## 本轮变更

新增 `input26-diagnostics/apply.py`，向 standalone 源码加入既有 `touch_lat=1` 控制的有界日志：

1. 收到触摸记录后、wake/off 门控之前记录 type、ID、坐标、完整 detection mode、既有 finger state 和 gate 原因；即使没有进入 send_touch，也可证明是否已消费。
2. HID 派发后记录活动指 mask、hand/child change mask、dispatch 返回。

每一路只记录前64条、此后每128条，避免持续逐帧增加日志。该补丁**不改变坐标、ID、HID mask、唤醒过滤或派发行为，是下一步定位补丁，不是拖拽修复**。它需要重建、签名并重新打包 input26-service 才会生效。

脚本已对固定 K90 源码临时副本验证成功应用，重复应用明确拒绝。未编译这份用户态服务、未打入启动镜像、未现场验收。

## 截图组合键

所查 standalone send_button 与实际二进制均使用 consumer power `0x30` 和 volume up `0xe9`。旧 inject 实现另发布 `com.annibale.button.lock`，注释供旧 SpringBoard lock_long_press 使用；当前完整用户态树搜索只发现发布端，没有发现当前 inject_sb26 读取端，因此不能把缺少该 notify 直接认定为截图失败原因，也没有据此增加无效发布逻辑。

组合键仍需核对两路实体键 DOWN 是否在同一时间段保持，以及 SpringBoard 的组合识别/机型设置；当前仅凭单键唤醒正常无法验证组合时序。

## 结论与剩余工作

当前可确认：内核有移动坐标、部分现场 MOVE 成功到达用户态并返回派发成功、实际二进制支持稳定身份及全活动手指。**图标拖动/绘图失败的最终根因仍未定位，生产修复尚未完成。** 不应将主机解码测试通过或 reference 支持多指写成现场功能恢复。

下一次短现场运行应同时保留：收到/过滤/派发三段输入诊断、TouchDetectionMode、backboardd TouchEvents 及较少音频噪声。若输入派发完整而 UI 仍无法拖动，应查 hand/child 被下游接收后的路径和 UI/显示提交，而非盲改 Synaptics 解码器。现场多指先用两指，避免上游五指持续1500毫秒退出 loader 的保留手势。

## 后续诊断降噪修订

`input26-diagnostics/apply.py` 已改用独立 bootarg **`haotian_input_trace=1`**，不需要 `touch_lat=1`，从而可以关闭原有大量逐帧 latency 日志。可以导入 `apply_text(source)`，也可对隔离的 userland 副本执行 CLI；上游参考目录未修改。

单个 input26 进程最多输出24条触摸路径日志及独立保留的16条按键日志，不会周期性无限输出。`it:recv` 记录接收/过滤原因，`it:hid` 记录构造与派发；`ib:recv`/`ib:hid` 记录按键 type、ID、down、内核事件时间、接收/派发时刻及返回值，供核对电源和音量 DOWN 重叠。字段中的时间为 mach absolute ticks，可关联同一事件，无需误当作微秒。

验证：导入与CLI输出一致、重复应用拒绝；从实际生成源提取诊断限额函数，用 clang ASan/UBSan 主机运行，确认默认关闭零日志，连续20000次 MOVE 请求仍严格受24条限制，按键单独16条预算不被触摸耗尽。完整 iOS 服务编译及镜像整合由主智能体继续；这些仍是诊断变更，不改变触摸/按键协议、不声称故障已修复。
