# session02：PEACH 动态窗口选错寄存器

依据本地 `device-test-20261216/session02/t050.log`（本专项未对设备进行新操作）：

- PCIe LTSSM `0x11` / L0、DLL up，端点真实返回 `17cb:110e`，revision 1。
- BAR0 经 sizing 为 2 MiB、64-bit，分配到 `0x40400000`，高 32 位为零。
- PCI command 为 `0x0406`，Memory Space、Bus Master、INTx Disable 已启用。
- outbound iATU region 1 覆盖 `0x40400000..0x405fffff`，同址转换且 enable 置位。
- BAR 低页可读：MHI register length `0x100`，BHI offset `0x100`、BHIe offset `0x224`。
  MHI version 返回 `0xdeadbeef`，状态 RESET，BHI execution environment 为 PBL。
- probe 对 `TCSR_SOC_HW_VERSION=0x1b00000` 读取 `0xffffffff`，版本守卫返回 ENODEV（19）。
  尚未走进 `mhi_pcie_radio_boot()` / firmware stage / mission mode。

固件打包及预检通过并不等于固件已加载。PCI command 和低页可读证据不支持简单归因为“忘开总线主控”。

## 已找到的设备差异及最小修复

取得原厂同平台开源 CNSS 实现并核验精确提交：

- 仓库 `OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750`
- 分支 `oneplus/sm8750_b_16.0.0_oneplus_13`
- 提交 `d50b305f7da9e14715a25120a4ac7b1a4b8b97c3`
- [reg.h 第 10/11 行](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/wlan/platform/cnss2/reg.h#L10)：
  `QCA6390_PCIE_REMAP_BAR_CTRL_OFFSET = 0x310c`，`PEACH_PCIE_REMAP_BAR_CTRL_OFFSET = 0x3278`。
- [pci.c 第 1255 行](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/wlan/platform/cnss2/pci.c#L1255)：
  `cnss_pci_select_window()` 对 PEACH 单独选择 `0x3278`，写入并读回同一地址；窗口步长/enable/mask 仍相同。
- 文件 Git blob SHA 与本地下载字节计算值完全一致，SHA-256、精确行引用见
  `evidence/cnss-window-source.json`；完整来源副本保存在本地 review 根 `stock-cnss-reference/`。

现有 K90 shim 和内核 MHI firmware 的所有动态窗口读写均硬编码 BAR+`0x310c`。对 PEACH 应当写
BAR+`0x3278` 后再读取 BAR+`0x80000` 的 TCSR；当前写错 selector 与全 1 读数一致。这个明确的
设备差异应修复，是否为实机失败的唯一原因仍需新内核确认。

`haotian-port/sensor-wifi/apply_kernel.py` 现按实际 PCI device ID 选择：

1. ath12k 的 `reach()`、probe 前版本读取及失败诊断：PEACH `0x110e` 使用 `0x3278`，K90 使用 `0x310c`。
2. 内核 `mhi_pcie_fw.c` 的 `card_rd()` / `card_wr()`：同样按真实 PCI ID 选择，覆盖后续固件准备、
   card power-up/reset 及其他动态窗口寄存器读写。直接 BAR 低地址访问不变。
3. 保留 major=2 的版本守卫，不将 `0xffffffff` 当成真实版本，不更改 TCSR 地址、不新增猜测的 wake/reset。
4. 若 PEACH TCSR 仍全 1，仅此失败路径打印 selector 预期/实际读回、MHI len/ver/status 及
   `before_firmware_boot=1`，供区分 selector 写失败和目标域不可读。

已交叉核对本轮取得的 Linux 公共 `pci.c` 及 `wifi7/pci.c`：K90 的 `0x310c` 与其 WCN7850 定义一致；
主线另有 QCC2072 使用 `0x3278`，但主线设备表未声明 PEACH，因此本修复的 PEACH 依据采用上面
stock CNSS 的显式设备分支，而不是把另一个芯片的定义套用过来。

## 验证

- `python3 haotian-port/sensor-wifi/test_apply_kernel.py`：7 项通过，含实际生成 C 诊断块的严格编译运行。
- `python3 haotian-port/sensor-wifi/test_peach_window.py <pinned-kernel-tree>`：抽取真实变换后的
  ath12k `reach()` / probe selector 语句，以及内核 `card_window_register()` / `card_rd()` / `card_wr()`。
  clang++ C++17 `-Wall -Wextra -Werror -fsanitize=address,undefined` 编译运行通过。
- 覆盖 PEACH/K90 的实际 selector MMIO 地址、TCSR 选择值 `0x40000036`、窗口缓存、窗口切换、
  直接低页访问、MHI 特殊区间以及内核窗口写入目标。K90 继续使用 `0x310c`。
- 固定上游真实源码变换成功、二次幂等，版本守卫逐字保留；不以复制实现的断言代替真实函数执行。

## 仍需验收

尚未启动含本窗口修复的新内核。需要观察 TCSR 实际值是否变为可接受 major=2，然后确认 MHI 固件
启动、QMI/QRTR、扫描、关联和流量。PEACH 使用 WCN7850 hw2.0 的其他寄存器/复位/CE/DP 表仍是
兼容性假设；若读出真实版本不匹配，必须保留守卫并继续适配，不能强行选 2.0。
