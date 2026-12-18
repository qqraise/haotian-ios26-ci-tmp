# 2026-12-11 第21–26轮操作与复现边界

目标设备为 Xiaomi 15 Pro / haotian / SM8750，Android B槽。本批已完成：S3910供电与SPI识别 → 标准触控包、抬手与多点解码 → XNU独立驱动 → iOS真实触控操作桌面和设置。这里只记录已经执行、验证的路径。

## 构建

固定上游 `iola1999/hackios-xnu-kernel@3a77e8eb653c7dbd963e6906dda98da72abe9629`。云构建使用本仓库 `kernel.yml`，先执行上游 `xnu26/apply.sh`，再执行本目录 `apply_kernel.py <checkout>`，然后 exporthdrs、依赖stage2、完整内核编译。`NO_WIFI=1`，不启用可选Wi-Fi构建。GitHub Actions run `48738509476` 是验收所用内核；其head为 `39757dfb71f30f94c44218cf8651ccd8b1e6db68`。

内核SHA256：`f1d5e4612138da997220ddcce8f9ad94f645651d62b1ad6ebc71c38b9f824458`。

## 临时启动

使用已在该手机验证的 `dsu-demand-01` loader 和既有按需DSU载荷；仅替换内核、增加 `haotiantouch=1`、刷新epoch。保留启动参数：`root_apfs=ufs_dsu_system ufs=2 ufs_native=0 bootcpu=1 dsu_ramvar=1`，以及已验证的Adreno/录帧参数。ramdisk、rdimage哈希保持不变，完整参数与SHA见验收JSON。

先读取 `product=haotian`、`current-slot=b`，然后仅执行 `fastboot -s <device-serial> boot <已验证的Mu-haotian-dsu-demand.img>`。新loader的序列号为 `xnuloader`；校验版本后，用 `oem dsu demand aefd51cae6dc43a4` 绑定本机已有元数据，并对首个4KB样本做SHA256校验，才stage约31MB启动载荷并 `oem run`。这里的指纹仅适用于当前实机已有DSU状态；其他设备必须重新生成并验证，不能直接套用。

系统盘由只读DSU按需读取，RAM中保留内核/小型引导盘和临时var；没有全量把约11GB系统镜像装入RAM。本批未刷分区、改槽、重分区或写触控固件。禁止用 `oem dsu load` 替换该路径，禁止 `oem android` 改变启动槽。

## 实机验收与取证

启动后读取日志确认 `fixed IOVDD vote completed=1 retained=0 slot=2`、S3910身份及 `ready`，并确认 input26 注册输入服务、读取 `/dev/annibale-touch`。由用户真实触摸屏幕；本轮未注入合成手势。保存按下/移动/抬起日志，抓取活动面板BGRA缓冲1440×3200作为PNG。

用户点按/滑动后，截图显示SpringBoard翻页、设置/关于本机，用户确认“正常了”。内核解码器ASan/UBSan、AArch64 freestanding编译和基线源码overlay注册/拒绝重复应用测试均已通过。第23轮多点/抬手是在loader采集，本轮iOS验收只声明已观察的单指UI操作。

实时 `oem log` 是有界视图，可能省略中段；因此保留含触控事件的122秒原始采样及其SHA，不能仅用后期日志没出现事件断言触控失效。早期截图有占位图标，134秒已绘出完整图标。截图中的iPhone型号/序列号/容量为兼容层值，不是小米硬件识别结果。

## 收尾与存储

测试包有 `loader_return_after=600`，十分钟自动返回loader；这是临时测试，不是持久双系统安装。运行时可用 `oem stop` 正常返回再取证。只有日志明确出现 `kernel returned: log at ...` 后，才按记录地址和长度（不超过4MB）读取内核日志。然后使用普通fastboot reboot恢复；若电脑枚举为问号FASTBOOT，需用户回安卓后用ADB重新进入FASTBOOT。没有执行清除数据。

大产物保存在构建机，完整截图和日志按SHA256读回校验；本地仅保留必要载荷与证据，归档后的本轮原始帧缓存可清理。仓库不包含系统镜像、SDK、触控固件、PAT或SSH凭据。尚未验收的Wi-Fi、音频、相机、基带及长期稳定性继续保持未完成状态。
