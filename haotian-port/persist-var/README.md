# 用户数据目录固化（/private/var → DSU userdata_gsi）与合并启动

> 2026-12-15 实机验证：DSU 的 `userdata_gsi`（2 GiB，315 个 extent）被加载器暴露为可写
> `darwin_var` 分区，内核按既有路径挂载 `/private/var` 的 APFS 数据卷；连续 3 次完整重启
> 启动标记 `1 → 2 → 3`。同一次启动中触控、120 Hz 手动主机触发、电量采样、电源/音量键驱动
> 路径全部启用；未刷写、未改槽，Android B 槽每次都正常恢复。

## 结论

| 项目 | 结果 | 证据 |
|---|---|---|
| `/private/var` 固化 | ✅ APFS on DSU `userdata_gsi`，重启后数据保留 | `evidence/20261215/kernel-combined-boot.log`：`DATA-VOLUME-MODE: PERSISTENT APFS`、`PERSIST-MARKER: /private/var/db/.haotian-persist-boots = 3` |
| 连续重启 | ✅ boot1 写入 1，boot2 读到并写 2，combined3 写 3 | `verification.json`、`kernel-boot2.log` |
| 120 Hz 修复 | ✅ 合并内核包含 host-manual 修复并在启动参数开启 | 日志：`HOST_MANUAL enabled ctl=0 intf=1 auto=00000001 vsync=00180031 posted_start_per_present=1` |
| 触控 | ✅ Synaptics S3910 驱动就绪 | 日志：`haotian-syna: ready: S3910 1439x3199, max10; posting to annibale-touch` |
| 电源/电池 | ✅ 只读电量采样启用 | 日志：`battery: BQ27Z561 SOC=100% V=4354 mV I=60 mA ...` |
| 按键 | ✅ 驱动轮询 + 音量加 GPIO6 上拉修正生效 | 日志：`GPIO6 bias: ... 05 -> 00 (30uA)`、`readback verified` |
| 音频 | ⚠️ 内核侧 CS35L43/TDM 候选已在合并内核中；本包未打本地固件、未启用 | 日志：`haudio: ... playback unavailable: HALO firmware, tuning/calibration and transport pending` |

**边界**：`darwin_nvram` 不存在（NVRAM 与 panic log 仍不落盘）；2 GiB 的 `userdata_gsi` 只是
临时固化方案，容量有限，不等于从 `userdata` 划出 `darwin_var` 的最终分区方案；未做刷写或
分区修改。音频出声、机型显示页面与实体按键交互听感/界面验收仍需人工复测。

## 原理

原有 DSU demand 模式只把 `system_gsi` 映射成只读 `/dev/ufs_dsu_system`，`/private/var` 走
`dsu_ramvar=1` 的 RAM 临时盘。本次改动全部在加载器与 helper init 侧，内核无需改动：

1. **解析两个 DSU 分区**：`lp_metadata` 里有 `system_gsi`（16 GiB / 1089 extents）与
   `userdata_gsi`（2 GiB / 315 extents）。两者都校验为线性、4 KB 对齐、位于 `userdata` 内，
   并互相校验不重叠。
2. **虚拟块设备**：加载器共享块表里除只读 `dsu_system` 外新增可写 `darwin_var`（由
   `userdata_gsi` 的后备 extent 支撑）。写请求只允许落在 `userdata_gsi` 的 extent 内；
   `dsu_system` 的写入口仍返回 `EFI_WRITE_PROTECTED`。加载器每个写请求回读校验。
3. **内核既有路径直接复用**：内核 `annibale_ufs.c` 看到名为 `darwin_var` 的分区后自动设置
   `kern.annibale.darwin_var_bytes`、创建 `/dev/disk1s2` 与 `/dev/ufs/rufs_darwin_var`，并允许
   写该分区；helper init 的 `var_is_apfs()` 读取 `/dev/rdisk1s2` 块 0 的 `NXSB` 后执行
   `mount("apfs", "/private/var", ... /dev/disk1s2)`。
4. **启动参数**：去掉 `dsu_ramvar=1`。若分区尚未格式化/挂载失败，init 回退到 RAM 临时盘并打印
   `PERSISTENT VAR UNAVAILABLE`，不会卡死启动。
5. **首次准备**：在 VM 用 `mkapfs.py --blocks 524288 Data=empty,role=data` 生成 2 GiB 空 APFS
   Data 卷（只有 18 个 4 KB 非零块 / 4 段 / 73,728 字节），加载器新增命令：
   - `oem dsu varzero`：清零整个 `userdata_gsi`（2 GiB，约 0.8 s）；
   - `oem dsu varpatch OFFSET`：下一次 `fastboot stage` 的内容写入该偏移并回读比对；
   - `oem dsu varread OFFSET LENGTH`：读回 host 做独立校验；
   - `oem dsu varstatus`：状态报告。
6. **固化验证标记**：helper init 挂载持久卷后自增并打印
   `/private/var/db/.haotian-persist-boots`，跨重启计数。

## 合并的功能（同一次启动）

内核为 CI 构建产物（`to-mid/haotian-ios26-port` 运行 `49480344111`，提交 `43ab9f0`，
kernel SHA256 `1e237a59…`）；随后提交 `ddb240f` 只改了音频兼容源码与文档，内核代码相同。
工作流 `.github/workflows/kernel.yml` 依次应用了：Synaptics 触控、120 Hz DDIC 模式、
电量采样隔离、音量加 GPIO6 上拉、按键路径观测、显示计数/MAFR/时钟/主机触发实验、
host-manual 呈现修复、Wi-Fi SSC、CS35L43 音频候选。

组合启动参数要点（完整参数见 `evidence/20261215/payload-manifest.json`）：

```
root_apfs=ufs_dsu_system ufs=2 ufs_native=0 bootcpu=1        # 不再有 dsu_ramvar=1
haotiantouch=1
fb_host_manual=1 fb_host_ab=0 fb_haotian=1 fb_mode=120 fb_flip=2
battery=1 battery_readonly=1
buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1
```

音频内核候选保留在镜像里，但本包未设置 `haotian_audio_play=1`：CI 内核只有 96 KiB 固件占位，
原厂 CS35L43 固件/校准需要本地 `pack_kernel.py` 打包，且 12-14/15 的音频用户态兼容库
（audio_hal_mount、identity/ArtworkTraits 注入、launchd 音频服务缓存）不在本次重建的 RAM 盘里。

## 产物与校验

| 文件 | SHA256 |
|---|---|
| `Mu-haotian-dsu-persist.img`（2,373,632 B，loader `dsu-persist-02`，新增只读 `oem partread`） | `f18ca580188facafc2a67e0e136b97aa5ff829b6b80aa5c3138982ad3e981859` |
| `loader-phone.efi`（173,568 B） | `13cd9859b8b95eeb976e5ca4d4f22e5b7c5d1d939fd942f9d31906b31be55163` |
| 内核 `mach.development.bcm2837`（20,964,680 B） | `1e237a595ef003bed38d205da08a9bbe6c3b593dac7c6c382a8b885976dc0823` |
| `ramdisk-persist.apfs`（6,414,336 B，脚本重建） | `6325b45d4248544f254b6bfb7acf8959a09c17c16a2e4eec32d2cdc6ab27816b` |
| `run-payload-persist.bin`（31,574,168 B，脚本重建） | `411fb4a8216ef5ed3487df61e17f00fa72951e85921c99119c501302ac661da3` |
| `bootstrap.apfs`（rdimage，4 MiB） | `4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e` |

`Mu-haotian-dsu-persist.img` 由已验证的 `Mu-haotian-dsu.img`（SHA256 `a179e659…`）仅替换
XNUP 里的 `loader.efi` 重新装配，BootShim/FD 前缀与 DTB 尾保持不变。内核、`ramdisk-persist.apfs`、
`run-payload-persist.bin` 不在 Git（体积/可由下方脚本重建），哈希与构建记录在 evidence 中。

## 复现步骤

```sh
# 1. 构建加载器（VM：clang 21 + lld-link）
cd loader
EXTRA_CFLAGS="-DDIRECT_PHONE_PLAT -DPHONE_PLAT_HAOTIAN" LOADER_VERSION=dsu-persist-02 bash build.sh
clang -std=c11 -Wall -Wextra -Werror -Wno-unused-function -fsanitize=address,undefined \
      test_extent_write.c -o /tmp/test_extent_write && /tmp/test_extent_write

# 2. 重装 boot 镜像（保留校验过的参考镜像前缀/尾）
python3 scripts/build_loader_image.py --reference <Mu-haotian-dsu.img> \
        --loader loader/loader-phone.efi --output Mu-haotian-dsu-persist.img

# 3. 生成空 APFS data 卷并切成非零块补丁（需要本地 userland 工具 mkapfs.py）
mkdir -p empty-var && python3 <userland>/tools/apfs/mkapfs.py -o var.apfs --blocks 524288 Data=empty-var,role=data
python3 scripts/make_var_patches.py --image var.apfs --out-dir varpatches

# 4. 重建 helper init 与 RAM 盘：把 helper/init_mount.inc 覆盖到本机 helper-04 的 init_mount.inc，
#    并保留 helper-04/helper 目录树（sbin/init 会在其内重新编译）；另外需要 helper-04/init.c。
python3 scripts/build_helper.py --helper-src <helper-src-dir> --output work/ramdisk-persist.apfs

# 5. 组装载荷（需要 CI 产物 mach.development.bcm2837 与 bootstrap.apfs）
python3 scripts/build_payload.py --workdir <workdir>

# 6. 临时启动加载器并绑定 DSU（Android B 槽 -> bootloader -> fastboot boot）
fastboot -s <device-serial> boot Mu-haotian-dsu-persist.img
fastboot -s xnuloader getvar version-bootloader          # 期望包含 dsu-persist-01
fastboot -s xnuloader oem dsu demand aefd51cae6dc43a4

# 7. 首次准备 userdata_gsi（仅第一次；写入范围被加载器限制在 userdata_gsi extents 内）
python3 scripts/provision_var.py --patches-dir varpatches --zero

# 8. 启动合并载荷并取回日志，最后回 Android
python3 scripts/run_boot.py --android-serial <device-serial> \
        --loader-image Mu-haotian-dsu-persist.img --payload work/run-payload-persist.bin \
        --out logs/boot1
```

说明：`provision_var.py` 也可以在已绑定 demand 的同一 loader 会话里单独执行；`run_boot.py`
每次都会重新 `fastboot boot` 加载器和绑定 demand，再启动载荷、`oem stop`、从 loader ring log
解析内核日志地址、取回完整内核日志并等待 Android 恢复。

## 目录

| 路径 | 内容 |
|---|---|
| `loader/` | 加载器源码快照（含本次修改：`loader_06_usb_entry.inc` 解析双分区与命令分发、`loader_dsu_demand.inc` 虚拟可写 `darwin_var`、`extent_write.h`、`test_extent_write.c`） |
| `helper/init_mount.inc` | 修改后的 helper 挂载逻辑：持久 APFS 挂载、失败回退 RAM、`DATA-VOLUME-MODE` 与 `PERSIST-MARKER` |
| `scripts/` | 重装镜像、helper 重建、var 补丁生成、载荷组装、首次准备、启动取证脚本 |
| `varpatches/` | 2 GiB 空 APFS 容器的 4 段非零块补丁与 `manifest.json` |
| `evidence/20261215/` | `verification.json`、启动日志、构建/载荷 manifest |
| `Mu-haotian-dsu-persist.img` | 已装好的加载器 boot 镜像 |

## 未完成/注意

- `darwin_nvram`（NVRAM/panic log 持久化）与 swap 不在本次范围；`/private/var` 容量 2 GiB，
  后续要扩大需走真实分区 `darwin_var`（不可逆，需用户确认与备份）。
- 当前 `/private/var` 首次格式化为空卷；旧 RAM var 中的临时数据（每次重启清空）不会迁移。
- 交互式验收（按键界面反馈、音频听感、设置页面机型显示）尚未由本次自动化日志覆盖。
