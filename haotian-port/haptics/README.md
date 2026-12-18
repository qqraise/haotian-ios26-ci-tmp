# haotian 的振动马达

K90 的马达接在 PMIC（PMIH010X）的 haptics 模块上，内核默认 `hv_haptic=4`，开机就打开该模块和它的升压电路，直到关机。

haotian 的设备树里，这个模块是 `status = "disabled"`；真正的马达芯片是 Cirrus **CS40L26**（I2C `0x43`，与两颗 CS35L43 功放同一总线）。
所以此前每次启动都在给一个没有接马达的模块供电：日志有 `haptic: boost converter ready`，结束时是 `0 streams played`。Android 在这台手机上从不打开它。

`apply_kernel.py`：带 `fb_haotian=1` 时不再碰这个模块；`hv_haptic=1`（只读）仍可用。K90 行为不变。

没有做的：CS40L26 驱动。它需要自己的固件和波形文件（在手机的 vendor 分区），是一项独立的移植工作，目前 haotian **没有振动**。
