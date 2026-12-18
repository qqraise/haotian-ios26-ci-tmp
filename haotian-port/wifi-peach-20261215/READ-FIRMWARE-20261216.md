# 本机 PEACH 固件选择性只读提取

脚本：`scripts/read_firmware_fat.py`。它既可读现有本地modem FAT镜像，也可通过
已经启动、全新空闲的loader读取选定文件；不会调用ADB，不启动/重启设备，不刷写、
改槽、挂载分区或写任何手机分区。现场设备命令由主线程独占执行。

## 分区和已核对的实际格式

先前Android验证为B槽，因此本次由主线程明确选择 `modem_b`，不自动探测或改槽。
`device-test-20261216/next/modem-b-header.bin` 为主线程读取的前4096字节。
其BPB为：

- FAT16，sector=4096字节，cluster=4 sectors=16384字节。
- reserved=1 sector，FAT数量2，每张FAT=7 sectors，根目录512项。
- 总51712 sectors=211812352字节；根目录分区偏移0xf000、长度0x4000；
  数据区从偏移0x13000开始。

这证明modem_b是可直接解析的FAT卷，无需下载整个202MiB分区，也不需要先提取vendor。
当前脚本支持FAT16/FAT32、8.3和经过序号/校验核对的LFN、碎片cluster链、FAT32活动表。
不自动猜MBR分区偏移，不支持FAT12；异常布局和链循环会停止。

## 执行方式

先在已审查的新loader中手动进入没有自动启动倒计时的空闲状态。临时启动loader的
标准入口仍是Android bootloader的 `fastboot -s ANDROID_SERIAL boot LOADER_IMAGE`；
此命令**不由提取脚本执行**，应由主线程使用已核对SHA256的实际镜像和设备序列号。
不要复用 `paniclog/read_part.py`：该历史脚本硬编码Windows路径，并自动ADB重启、
临时boot、重启回Android，容易与正在采集的设备会话冲突。

下面命令从项目根目录执行。`xnuloader` 是本次loader USB序列号，
`dsu-persist-02` 是本次实际读取的version；应与主线程的现场记录一致。

```sh
python3 haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py \
  --partition modem_b --serial xnuloader --loader-version dsu-persist-02 --list /

python3 haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py \
  --partition modem_b --serial xnuloader --loader-version dsu-persist-02 --list /image

python3 haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py \
  --partition modem_b --serial xnuloader --loader-version dsu-persist-02 --list /image/peach
```

每步按实际目录继续；`/image/peach` 为既有Android资料中的预期路径，必须先用列表核实，
不能因为期望路径存在于文档就宣称文件已取得。如果实际有peach_v2或多个board文件，
先保留目录与来源，不自动选另一个板级数据。

确认存在后，对**实际列出的精确路径**逐个传 `--file`，例如：

```sh
python3 haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py \
  --partition modem_b --serial xnuloader --loader-version dsu-persist-02 \
  --file /image/peach/amss20.bin --file /image/peach/m3.bin \
  --file /image/peach/bd_p81.elf --file /image/peach/regdb.bin \
  --out /path/to/new-local-peach-directory
```

此例不是目录已核实的声明。若实际列出的名称不同，要先核对对应角色，不能自行把
任意文件改成示例名字。`--out` 必须是新目录，文件按实际basename保存，拒绝覆盖。
生成manifest记录原路径、字节数、SHA256及只读命令摘要。固件保持本地，不加入Git。

对本地已经取得的镜像，所有操作可离线完成：

```sh
python3 haotian-port/wifi-peach-20261215/scripts/read_firmware_fat.py \
  --image /path/to/modem_b.img --list /image/peach
```

## 内核需要的确切打包目标

目标为RAM盘APFS的 `fw/`，不是Android路径。以下来自当前MHI/PEACH源代码：

| 角色 | 内核实际读取的目标 | 选择规则 |
| --- | --- | --- |
| 主固件 | `fw/amss20.bin` 或 `fw/amss.bin` | 默认按硬件主版本选；pcie_fw=2固定amss20，pcie_fw=1固定amss |
| 本机板级数据 | `fw/bdwlan.elf`，PEACH可回退 `fw/bd_p81.elf` | 显式pcie_bdf指定名字后不再偷偷换板 |
| M3 | `fw/phy_ucode20.elf`，缺失时回退 `fw/m3.bin` | Android固件路线 |
| 法规数据库 | `fw/regdb.bin` | 必需 |
| TME-Lite | `fw/tmel_peach_20.elf`，缺失时回退 `fw/tmel.bin` | 必需（2026-12-17 起由驱动下发） |
| AUX ucode | `fw/aux_ucode20.elf`，缺失时回退 `fw/aux_ucode.bin` | 必需 |
| QDSS配置 | `fw/qdss_trace_config_v2.cfg`，缺失时回退 `fw/qdss_trace_config.bin` | 必需；缺失时固件不会报 FW_READY |
| 蓝牙 | `fw/gngbtfw20.mbn`、`fw/gngbtnv20.*` | 在 `bluetooth_b` 的 `/image`，见 `../bluetooth/README.md` |

`board-2.bin` 是Linux容器，不能直接改名当作本机原始board文件。
同代其他设备的BDF也不能替代本机board。目标匹配性、固件版本和运行兼容性不能由
“文件能读出”证明，脚本不会给提取结果标记Wi-Fi已验证。

打包前仍执行 `preflight.py --fw-dir ... --cmdline '... pcie=10 pcie_power=1 ...'`，
同时要求wifi=yes内核及有效lowdma/lowdma_mb。文件提取不等于APFS已经包含它们。

## partread安全审查

`persist-var/loader/loader_dsu_demand.inc` 的 `dsu_part_stage_read`：

- 只调用目标分区BlockIO的 `read_blocks`，没有write/erase/slot操作。
- 要求GPT中精确名字存在、offset/length按设备block_size对齐。
- 限制length为正且不超过4MiB块缓冲，检查范围落在分区内。
- 输出暂存于loader RAM的staged_data，主机随后仅用get_staged下载。

但现有 `fb_command` 中partread分支位于通用生命周期拒绝守卫之前，函数自身也未显式
拒绝running_live/kernel_resources_held/firmware_fault。**不要在iOS运行中调用它。**
未来loader应在该函数入口补齐这三个状态的拒绝检查；本次未修改正在被主线程构建
或使用的loader源码。

脚本作为额外约束，每次真实存储读取前都重新检查：精确version、result必须为idle、
boot-menu和watchdog必须off。连returned也拒绝，要求从全新loader开始。只允许
modem_a/modem_b 与 bluetooth_a/bluetooth_b，命令白名单只有getvar、oem partread、get_staged。读取块始终4096
对齐、最大64KiB，按需缓存；总读预算128MiB，单文件64MiB，目录4MiB，链循环拒绝。
version字符串本身不是密码学身份，应同时保留主线程启动镜像的哈希/构建来源记录。

## 验证

`python3 haotian-port/wifi-peach-20261215/test_read_firmware_fat.py`：5项通过。
包括FAT16/FAT32、LFN、碎片文件、损坏链和路径穿越拒绝、模拟fastboot全过程只读、
运行中loader/非modem分区拒绝，以及与本机相同4096/16384字节geometry的稀疏合成镜像。
测试不调用实际设备，不含真实固件。实机目录和文件提取由主线程执行后另留manifest。
