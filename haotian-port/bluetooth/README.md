# haotian 蓝牙（WCN7860）

K90 内核自带蓝牙启动代码（`annibale_bt_hci.c`，`bt=1..4`），但只认 K90 的 WCN7850：固件名 `hmtbtfw20.tlv`、`hmtnv20.*`。
haotian 的 `bluetooth` 分区里是 `gngbtfw20.mbn` 与 `gngbtnv20.*`，原代码会停在 `hmtbtfw20.tlv: not in fw/`。

`apply_kernel.py` 按 PCI ID `0x110e` 选择 haotian 的做法，K90 不变：

- 固件与 NVM 换成 `gngbt*`；
- rampatch 是 ELF 文件，整份下发，除最后一段外不逐段应答；
- 切到 3 Mbaud 之前，先把速率告诉同一条串口后面的另一个核心（Linux 的 WCN7860 支持也要这一步）。

串口（SE14，`0x898000`，GPIO24–27，SPI `0x1cd`）、BT_EN（PM8550VE-F GPIO3）、SW_CTRL（GPIO18）和供电与 K90 相同，已对照 `haotian.dtb`。

依据：Linux 补丁 “Bluetooth: qca: add WCN7860 support”（Teguh Sobirin、Martin Lund）。同一台手机的主线移植
（`anfishes/XiaoMi15pro-Mainline`）使用同样的文件名并标注蓝牙可用。

## 试用

1. 从 `bluetooth_b` 取 `/image/gngbtfw20.mbn` 和 `/image/gngbtnv20.*`（`read_firmware_fat.py --partition bluetooth_b`），与 Wi-Fi 固件放在同一目录。
2. 先用 `bt=3`：只由内核启动芯片并做 10 秒 BLE 扫描，不需要用户态配合。成功标志是 `bt: done: … LE devices in 10 s`。
3. `bt=4` 才交给 iOS 的 `bluetoothd`，需要上游 `package.py` 的 `BLUETOOTH=1` 用户态部件，当前 RAM 盘没有。

`test_apply_kernel.py` 把整个 C 文件编到主机上，对着模拟芯片跑完启动流程；**没有上机**。
