# UniXNU QMI patch on the K90/HakiOS ath12k tree: negative result (2026-12-24)

## What was tried
Phase 1 of the UniXNU Ath12kWifi alignment (方案 A): port the QMI fixes verified on
sheng (SM8550) from `UniXNU/Ath12kWifi/tools/prepare.sh` into our kernel's
`wifi/lx/ath12k/patches/` as `0004-unixnu-qmi-mlo-ondemand-ddr.patch`:

- remove the `if (!ag->mlo_capable)` skip so the MLO fields always reach the host
  capability message (the WCN7850 firmware fails an allocation in WMI_INIT without them);
- add `nw_on_demand_mem` / `nw_on_demand_ddr` TLV 0x33 / 0x17 and enlarge
  `QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN` 261→265,
  `QMI_WLANFW_PHY_CAP_RESP_MSG_V01_MAX_LEN` 18→22.

Host test: real Linux 7.0.14 `qmi.c`/`qmi.h` (SHA256 `de9999b7`, the same tarball
`tools/mk-ath12k.sh` pins) were patched with `patch -p1 --fuzz=0`; all 10 anchors
unique; re-applying the patch fails (reverting the fix fails the check). CI
`51503025263` (`kernel-xnu12377`, `wifi=yes`, success) applied it cleanly:
CI kernel `29dc6fca`, packed `0ec1c635`.

## Device result: two runs, both wedged with no log
| Payload | Kernel | cmdline | Result |
|---|---|---|---|
| `9f0714f7` | `0ec1c635` | `loader_return_after=0` | stuck at Apple logo / 75%; `oem log`, `getvar result`, `oem stop`, `get_staged` all timeout; `xnuloader` still enumerated |
| `e197d7df` | `0ec1c635` | `loader_return_after=60` | same wedge; the 60 s automatic return to the loader **never fired**, no kernel log |
| `b24f07fc` (control, rollback) | `f1ede8bd` | `loader_return_after=0` | normal boot, logs available, `result: running 0 0`, `step 7 done after 574 ms`, `step 8 SYS_ERR` at 37112 ms as in run A |

PMIC PON log after the forced power-off: no `UVLO` / `OCP` / `OVERTEMP_STAGE3` /
`PMIC_WATCHDOG`; last entry `KPDPWR_N_S2` (`HARD_RESET`) = the manual long-press.
The wedge is not a supply or PMIC-watchdog reset, and even the kernel's
`loader_return_after` timer does not run: an early CPU/interrupt stall.

## Conclusion
The UniXNU QMI patch is **not independently portable**: `prepare.sh` also patches
`wmi.c`, `mac.c`, `dp_rx.c`, `boot.c` and builds the full Linux `mac80211`/`cfg80211`
stack (see [Ath12kWifi](https://unixnu.com/zh/drivers/ath12k-wifi)); our tree uses
HakiOS `wifi/lx` LinuxKPI and `lx_80211.c`. Applying only the QMI part breaks early
initialisation. This is consistent with the independent dada (Xiaomi 15) port
[README](https://github.com/superboyyy/hakios-arm64e-dada/blob/main/README.zh-CN.md)
("WiFi gets as far as WMI, but the firmware dies in most runs") and with haotian's
mainline Linux [XiaoMi15pro-Mainline](https://github.com/anfishes/XiaoMi15pro-Mainline)
where the full `ath12k_wifi7` stack works on this same phone.

Status: B4 Wi-Fi **not passed**; root cause of the step 8 `SYS_ERR` (EE=3 RDDM,
`ERRDBG2/3=0xcafecace`) remains the incomplete hand-written MHI / temporary ath12k
path. The QMI patch, its scripts and the kernel.yml step were reverted; the useful
`build_payload.py --cmdline-extra` and the MHI-field audit in
`ANDROID-DRIVERS-20261217.md` §2 are kept. Next: either the full UniXNU Ath12kWifi
stack (large cross-repo port) or another task with B4 left blocked.
