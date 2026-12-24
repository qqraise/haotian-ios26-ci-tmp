# Android 原廠驅動對照：改之前先看這裡（2026-12-17）

移植的內核來自 Redmi K90（代號 annibale，小米內部 P11）。它和 haotian（小米 15 Pro，內部代號 **O2**）同是 SM8750，但外圍硬體、電池、面板、板級檔案都不同。
**沒有在原廠資料裡查到 haotian 的值之前，不要沿用 K90 的值，也不要猜。**

本文是讀原始碼和設備樹的結果，沒有在手機上驗證。「推斷」另外標明。

## 1. 去哪裡查

依可信度排序：

| 順序 | 來源 | 能回答什麼 |
|---|---|---|
| 1 | 倉庫的 `haotian.dtb`（從這台手機取出） | 腳位、電壓、位址、電流上限、面板指令。`dtc -I dtb -O dts haotian.dtb` |
| 2 | 小米官方原始碼，分支 `dada-v-oss`，提交說明寫明適用小米 15 和 15 Pro | 驅動的實際流程、檔名、順序 |
| 3 | 同分支名 `annibale-w-oss` 的 K90 官方原始碼 | 判斷某個值是 K90 專用還是平台共用 |
| 4 | `anfishes/XiaoMi15pro-Mainline`（同一機型的主線 Linux） | 已在這個機型上跑通的做法 |
| 5 | 一加 SM8750 模組原始碼 | 小米沒公開的高通驅動（藍牙供電、顯示） |

```sh
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/Xiaomi_Kernel_OpenSource          # afb5a488
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/kernel_devicetree                 # 233bd52e，看 qcom/haotian-*.dtsi
git clone --depth 1 -b dada-v-oss https://github.com/MiCode/vendor_qcom_opensource_wlan       # 0e5909a0，Wi-Fi 在 platform/cnss2
git clone --depth 1 -b annibale-w-oss https://github.com/MiCode/kernel_devicetree k90-devicetree
```

小米沒有公開 haotian 的觸控、充電（MCA）、音訊和面板驅動。這些只能靠設備樹、主線移植和手機日誌。
官方分支是 Android 15 時期的，手機現在是更新的系統；兩者不同時以手機上的 `haotian.dtb` 為準。

## 2. 已確認不同，程式還沒改

| # | 項目 | 現在的程式 | 原廠 haotian | 後果 | 建議改法 |
|---|---|---|---|---|---|
| 1 | Wi-Fi 板級資料 | `bdwlan.elf`，找不到用 `bd_p81.elf` | **`bd_o2.elf`**（國行；國際版 `bd_o2gl.elf`） | `bdwlan.elf` 是高通參考板，`bd_p81.elf` 是別的機型；天線和功率參數不對 | 不改程式也行：把 `bd_o2.elf` 以 `bdwlan.elf` 的名字放進 `fw/` |
| 2 | Wi-Fi 監管資料庫 | `regdb.bin` | **`regdb_xiaomi.bin`** | 頻道和功率規則不同 | 以 `regdb.bin` 的名字放進 `fw/` |
| 3 | 螢幕亮度上限 | `0x1a5e`（6750），開機第一筆就寫這個值 | 一般上限 **`0x1554`**（5460），再往上是高亮模式 | 一開機就在高亮範圍：耗電、發熱、加速老化 | `MiniFramebufferDCS.inc` 和 `MiniAppleARMBacklight.cpp` 的上限在 `fb_haotian=1` 時改為 `0x1554`，下限 5 改為 `0x0f` |
| 4 | 手電筒 | 最大 125 mA | `torch_0` 上限 **100 mA** | 超過原廠上限 | 啟動參數加 `torch_ma=100` |
| 5 | 麥克風 | K90 的數位麥克風路徑，會驅動 GPIO182、183 | 有 WCD939x codec；GPIO182 是衛星通訊天線切換 | App 一開麥克風就會動到無關腳位，也收不到聲音（推斷） | 先不測錄音；要做時依 WCD939x 重寫 |
| 6 | 相機 | K90 的感光元件與供電順序 | 感光元件不同 | 打開相機 App 會用錯的順序上電 | 移植相機前加 `cam=0` |
| 7 | Wi-Fi MHI/IPCR（候選 2 核對，2026-12-24） | 手寫 MHI 寄存器（`mhi_pcie_fw.c`） | MiCode `cnss2/pci.c` 的 `cnss_mhi_channels_no_diag`：IPCR 20/21 深度 64、`buf_len=0x8000`、`event_ring=1`、`MHI_DB_BRST_DISABLE`、`ee_mask=0x4`、`m2_no_db=true` | 固件在 37.264 s 固定點 `SYS_ERR`（EE=3 RDDM，`ERRDBG2/3=0xcafecace`），`channel 20: no answer` | **逐項核對已等價滿足，不猜改內核**：`IPCR_BUFFER=0x8000`、`erindex=1`、`chcfg=1|2<<8`（burst off）、step 7 確認 EE=2 才啟動（等價 `ee_mask=0x4`）、`pcie_ipcr64=1` 已實機驗證 64 深度無效；`m2_no_db` 為 Linux `struct mhi_controller` 欄位，本手寫實現無對應且設備未進 M2。待取 RDDM 轉儲／對比 K90 成功日誌再定位固件端斷言 |

第 1、2 項的依據：`cnss2/qmi.c` 的 `cnss_get_bdf_file_name()`。韌體回報板號 `0xff` 時，小米按機型代號選檔；O2 就是 haotian（面板 `o2_42_02_0a`、設備樹註解「O2 changed to use one cp」都對得上）。
手機上可以直接確認，見第 6 節。如果韌體回報的不是 `0xff`，檔名是 `bdwlan.eXX`，以日誌為準。

## 3. 高風險：不要這樣做

- **不要拿掉 `battery_readonly=1`。** 拿掉後內核會開始向 ADSP 寫充電限值，而那張表是照 K90 的電池寫的：溫度分區、充電電壓、截止電流都和 haotian 不同，設計容量是 7040 對 5300。
- **電量計的 I2C 是共用匯流排。** QUP1 SE5（GPIO52/53）在設備樹標為 `qcom,shared`，Android 用帶 LOCK/UNLOCK 的 GSI 傳輸和另一個處理器輪流使用。移植版卻是把腳位切成 GPIO 直接翻轉，沒有上鎖。
  haotian 的這條線上除了電量計 `0x55`，還有電荷泵 `0x6e` 和升壓晶片 HL7603 `0x77`；K90 的 HL7603 在另一條線（SE6）。所以同樣的做法在 haotian 上風險更高。
  它可能和「開電池才重啟」有關，這是推斷，用第 5 節的方法確認。
- **不要超過 `0x1554` 的亮度。** 設備樹給 HL7603 另設了高亮用的電壓（`hbm_vout_threshold` 3850，一般 3400）。推斷 Android 進高亮前會先升壓，移植版沒有這一步。
- **不碰保留腳位 GPIO36～39、48～51、74。** 設備樹把它們保留給安全世界，從內核存取可能直接出錯或重置。
- **不要開這些 K90 參數：** `touchscreen=`（會驅動 GPIO40～43，在 haotian 是 NFC）、`sensors_hw_i2c=`、`sensors_probe=`、`sensors_scan=`（會翻轉 GPIO16，在 haotian 是 Wi-Fi 使能）、`modem=`。
- **關 Wi-Fi 供電前先想到藍牙。** S5F、S4D、S3G、S7I、L2F、L3F、L6K 由兩者共用；S5F 不能低於 876 mV。
- **充電與溫度沒有完整保護。** Android 的充電策略在 AP 端（MCA），移植版沒有；內核只看 CPU/GPU 溫度，不看電池、接頭和機身。測試時人要在場，用電腦 USB 供電，燙手就停。

## 4. 同一腳位，兩台機器用途不同

| GPIO | K90 | haotian |
|---|---|---|
| 32～35 | 34、35 是 NFC | 觸控 SPI |
| 40～43 | 觸控 SPI | 40、41 NFC I2C，42 NFC 重置 |
| 46 | 訊號晶片 | 安全元件重置 |
| 76 | — | 指紋 1.8 V 供電 |
| 111 | — | 指紋重置 |
| 164 | 指紋 1.8 V 供電 | 衛星天線 |
| 2、14、83、109、125、126、171、177、178、182、214 | — | 衛星通訊模組 |
| 69、81、94、196 | — | 無線充電 NU1652 |
| 124 / 122 | I2S 資料 1 / 0 | 喇叭輸出 / 輸入 |

兩台相同：Wi-Fi 使能 16、PCIe 102～104、功放重置 107/108、聽筒切換 67、觸控重置 161／中斷 162／供電 114、電荷泵 68/110、UFS 重置 215。
注意 GPIO114 是觸控供電，高通預設的相機 CCI0 也用它；做相機時不要套用預設的 CCI0 腳位設定。

## 5. 自動重啟：先讀 PMIC 紀錄

PMIC 會記下每次復位的來源，之前沒有人用過這份證據。兩個地方都讀得到，互相核對：

- **Android（重啟後馬上，需要 root）：** `cat /sys/kernel/pmic_pon_log/pon_log_full`，或 `dmesg | grep "PMIC PON log"`。最後一組就是剛才那次。
- **iOS 內核日誌：** 開機就有 `pmic-pon:` 行。掉線後回到 Android、再 `adb reboot bootloader` 進 loader 的話，`this boot` 是 `adb reboot` 造成的，**`boot -1` 才是掉線那次**。紀錄只保留最近約 6 次，要馬上取。

| 看到 | 代表 | 往哪查 |
|---|---|---|
| `fault … UVLO` | 電壓掉太低 | 亮度、喇叭、充電、HL7603 |
| `…_OCP`、`…_BCL_ALARM` | 某路過流 | 供電設定 |
| `OVERTEMP_STAGE3` | PMIC 過熱 | 充電、散熱 |
| `PMIC_WATCHDOG` | PMIC 看門狗 | loader、內核停擺 |
| `PS_HOLD`，`fault none` | 由 SoC 端發起（PSCI、TZ、hypervisor、SoC 看門狗） | loader 的 `UEFI EXCEPTION` 紀錄 |

倉庫裡現有的日誌都沒有 PMIC 故障（來源是 `PS_HOLD` 或長按電源鍵），但沒有一份能確認是自動重啟之後取的，所以還不能下結論。

## 6. 在手機上確認（Android、root、只讀）

```sh
adb shell su -c 'dmesg | grep -i "Downloading"'                              # Wi-Fi 實際用的板級檔、監管檔名和大小
adb shell su -c 'ls -l /vendor/firmware_mnt/image/peach'                     # 韌體清單，是否有 cnss_softsku_peach.pfm
adb shell su -c 'cat /sys/kernel/pmic_pon_log/pon_log_full'                  # 復位來源
adb shell su -c 'cat /sys/kernel/debug/regulator/regulator_summary'          # 各路電壓與使用者
adb shell su -c 'cat /sys/class/backlight/panel0-backlight/brightness'       # 目前亮度值
```

第一條沒有輸出時，重開機後馬上再取（日誌會被蓋掉）。輸出可能含 MAC 和序號，不要原樣提交。

## 7. 已核對、和原廠一致，不用再改

- 記憶體：設備樹的保留區全部在 `MemoryMapLib.c` 標為保留；內核使用的高位記憶體從 `0x8c0000000` 開始，避開了 `0x8b7500000` 之後的空洞。
- 喇叭功放：升壓電流 4 A、電壓保護（VPBR）門檻 4／衰減 6／速度 5、閒置高阻，與設備樹相同。
- Wi-Fi：視窗暫存器 `0x3278`、韌體檔名、下發順序（TME → 監管 → 板級 → M3 → AUX → QDSS）、供電範圍，與小米的 cnss2 相同。
  小米另外會下發 `cnss_softsku_peach.pfm`，檔案不存在時略過；移植版沒有這一步。
- 觸控：腳位和供電相同，上電與重置等待時間不短於原廠。座標範圍 1440×3200。
- CPU：內核在 70 °C 開始降頻，比原廠的 95 °C 保守。

## 8. 改任何驅動前的檢查表

1. 這段程式是 K90 專用還是 SM8750 共用？比對第 1 節的兩份設備樹。
2. haotian 的腳位、位址、電壓、電流上限各是多少？寫出設備樹節點名稱。
3. 同一條匯流排、同一路電源還有誰在用？
4. 原廠的上電和斷電順序、延遲是多少？
5. 值不對時最壞會怎樣？涉及電池、供電、亮度、功放、分區的，先給用戶看方案。
6. 條件限定在 `fb_haotian=1`，K90 行為不變；加上改回舊值會失敗的測試。
7. 提交說明寫明依據（檔案、行或節點）。查不到依據就不改，記進第 2 節。
