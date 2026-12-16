# Session03 诊断可观测性与本地 trace 文件

分析范围：session03 的 t060、t085、live-input、live-input2 日志；未调用设备。用户反馈/截图表明可进入设置并交互；这与缺少输入诊断行一起说明，不能以日志缺失推断无触摸事件。

所保留的证据：

- input26 pid34 首次注册失败，随后 pid61 注册成功并读取 /dev/annibale-touch。
- 两次均输出 `trace=1 ... latency=0`，说明独立诊断 bootarg 已生效且没有开启 touch_lat。
- live-input2 留存4条 TouchEvents，均为设备注册/初始化；12条 input26 启动/注册日志；无 `it:recv`、`it:hid`、`ib:recv`、`ib:hid`。早期模式为0xff，但没有保存后续模式变化，不能判定它始终0xff。
- 同一文件包含3484次 sleepd.sleepserver 字样，console输出密集。日志含早期启动片段及后期尾部，活动窗口中部是否保留不能保证。
- 固定上游 `annibale_threads.c` 的 `kern.annibale.say` 有200行/秒全局限流。但 input26 的本地 say 是直接 `write(STDERR_FILENO)`，不调用该sysctl；故不能将此限流直接认定为 input26 诊断消失的原因。

## 修正观测方法

已更新 `input26-diagnostics/apply.py`，仍以 `haotian_input_trace=1` 启用。启用时启动创建/截断 `/var/tmp/haotian-input26.trace`：

- 使用 O_NOFOLLOW、O_CLOEXEC，强制 root:wheel、0600；失败则header中file=0。
- 文件header包含当前pid、24条触摸及16条按键预算、latency状态及file成功标记。
- `say` 在输出stderr之前，将同一缓冲区中的header、it、ib诊断完整写入文件；普通日志不写入。
- 触摸及按键预算仍有限且互相独立；重启进程可重置预算并截断旧文件。没有修改事件构造、坐标、身份、过滤或派发协议。

这样可以用重启后的短测试排除“启动期间预算消耗”，并直接取文件避免环形console覆盖，得到收到→过滤→派发三段的实际证据。仅文件header而无事件行时，再结合进程/线程状态判断服务是否运行、是否读到队列；收到但gate不为0则定位模式过滤；收到和派发都有且ok=1则继续查看backboardd/UIKit下游。

主机验证：从实际生成的C源码提取say及trace限额函数，以clang ASan/UBSan运行。确认文件header/it/ib与stderr逐字一致，普通日志不入文件，默认关闭、24+16硬限额均成立。新生成的完整C源码交给主智能体编译签名/hot push；现场执行与提取仍由主智能体独占。

此轮修正解决的是诊断不可观测性，尚不构成触摸或截图功能修复。

## 不依赖 annsh 的 outbox 快照版

现场 loader 禁止 live download/recording，annsh 命令被接受但未见执行输出，因此文件本身仍不足以形成可读取证据。诊断进一步加入固定8192字节内存快照，并在每条有限诊断后以 `{ uint64_t total=8192, offset=0; char data[8192]; }` 完整写入 root `kern.annibale.outbox`。首个header触发内核打印物理地址，后续相同大小更新复用分配；可由主智能体按该地址做只读 `oem stage`，不再依赖 annsh 或 live recording。

快照初始全零，文本最多8191字节且保留终止NUL；关闭诊断时不写outbox。文件创建失败时快照仍工作。24条触摸加16条按键限额不变，协议和HID路径不变。outbox是共享槽，其他程序若写入可覆盖内容，若扩大容量还会改变物理地址；因此提取时应避免其他outbox写者，也应验证取回数据的header/pid。

已通过指定iPhoneOS SDK本地构建arm64e，严格警告编译、ad-hoc签名、严格签名验证及HID event-dispatch entitlement核对。`next/input26-service-outboxtrace` SHA256 `71dc8d6b249b398d540f01965d200db95ab06ad739622b4db29c6117597d3df3`。

基于wifi-inputdiag-tree仅替换输入服务生成 `next/ramdisk-wifi-outboxtrace.dmg`（21,110,784字节），SHA256 `c971b8655887c194f8fcd8a34dd6c025c0631927bf4eddc11ae2cf9949bdded6`。167条manifest权限/UID/GID及174个staged路径文件内容/符号链接独立APFS回读通过。完整来源记录见相邻的 `ramdisk-wifi-outboxtrace-provenance.json`。

从生成源直接提取实际helper，以mock sysctl检查真实提交的ABI和全部快照数据，经ASan/UBSan确认8192固定长度、16字节头、初始关闭无写入、零填充、字节溢出截断、文件fd无效仍提交、24+16日志限额。未做设备调用，尚待主智能体运行和stage提取。
