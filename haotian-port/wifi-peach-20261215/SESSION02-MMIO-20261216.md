# session02：PEACH 枚举成功，TCSR 动态窗口读失败

依据本地 `device-test-20261216/session02/t050.log`（未对设备进行新操作）：

- PCIe LTSSM `0x11` / L0、DLL up，端点真实返回 `17cb:110e`，revision 1。
- BAR0 经 sizing 为 2 MiB、64-bit，分配到 `0x40400000`，高 32 位为零。
- PCI command 为 `0x0406`，Memory Space、Bus Master、INTx Disable 已启用。
- outbound iATU region 1 覆盖 `0x40400000..0x405fffff`，同址转换且 enable 置位。
- BAR 低页可读：MHI register length `0x100`，BHI offset `0x100`、BHIe offset `0x224`。
  MHI version 返回 `0xdeadbeef`，状态 RESET，BHI execution environment 为 PBL。
- 驱动 probe 对 `TCSR_SOC_HW_VERSION=0x1b00000` 读取 `0xffffffff`，版本守卫因此返回 ENODEV（19）。
  尚未走进 `mhi_pcie_radio_boot()` / firmware stage / mission mode。

这证明固件“已经打包且预检通过”并不等于固件已加载。也不能把 `0xffffffff` 解码成实际 silicon
revision 15，然后放开 major=2 的检查。PCI command 和低页可读证据不支持简单归因为“忘开总线主控”。

现有 K90 访问方法：写 BAR+`0x310c` 的 selector 为 `0x40000036`，然后从 BAR+`0x80000`
读取目标 TCSR。PEACH 的非 AON 域访问前置、该窗口是否可写/是否需先唤醒、TCSR 布局与 K90 是否完全一致，
目前都缺少 stock PEACH 驱动证据；设备树只确认设备身份/资源，不能证明芯片内部寄存器兼容。

已交叉核对本轮取得的 Linux 公共 `drivers/net/wireless/ath/ath12k/pci.c`：动态窗口步长、掩码及
enable 位与当前 shim 相同；公共层对非 AON 地址调用 MHI wake 的条件包含
`ATH12K_PCI_FLAG_INIT_DONE`，因此“初始版本读之前必需先启动 MHI”不能从该代码推出。
设备专属 `wifi7/pci.c` / PEACH stock cnss2 的 window register 和初始 probe 尚需核对。

## 本次最小修改

在 `sensor-wifi/apply_kernel.py` 的 ath12k shim 变换增加失败时只读诊断：仅当 PEACH 的
TCSR 读为全 1，打印：

- selector 预期值与实际读回值；
- 同时刻的 MHI register length、version、status；
- `before_firmware_boot=1`，避免将此失败误当作固件启动后的问题。

不增加寄存器写、不重排上电/固件启动、不猜 PEACH wake/reset 偏移，不修改硬件版本守卫。
这是定位补丁，尚无有证据的联网功能修复。

如果 selector 全 1 但 MHI 低页仍可读，应优先核对非 AON 域访问/唤醒前置；如果 selector 正确但
TCSR 全 1，则继续核对目标域和地址布局。两者均需 stock 驱动/寄存器定义支持，不能凭日志直接定案。

## 验证

`sensor-wifi/test_apply_kernel.py` 7 项通过，新增测试严格编译执行真实生成的 C 诊断块：仅失败时
读取已知四个寄存器，正确计算 selector，正常 PEACH/K90 不执行额外读取。固定 K90 的真实
`wifi/lx/ath12k/lx_pci.c` 变换成功、二次幂等，major=2 的原守卫完整保留。

尚未编译/启动含本诊断的内核，未进行新的 PCIe MMIO、扫描、关联或流量实机验收。
