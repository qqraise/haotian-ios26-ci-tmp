#!/usr/bin/env python3
"""Add UniXNU's verified QMI fix to our Linux 7.0.14 ath12k source patches.

Source: UniXNU/Ath12kWifi tools/prepare.sh (proven on sheng, SM8550). The WCN7850
firmware takes its MLO peer count from the MLO fields of the host capability
message and fails an allocation in WMI_INIT when they are missing; the PHY
capability reply can also request host memory on demand (TLV 0x17), which the
host capability message must answer (TLV 0x33). Without those fields the
firmware crashes after reaching WMI (also observed on dada / Xiaomi 15).

This only writes a patch into the kernel tree's wifi/lx/ath12k/patches/; the
existing mk-ath12k.sh applies it during the CI build. No Linux source is stored
in this repository.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

NAME = "0004-unixnu-qmi-mlo-ondemand-ddr.patch"
SHA = "de9999b784d2293f00d39c62d8f92a08ab8a54bc4e80ffd250a0c09cb07a0f98"
PATCH = r"""--- a/qmi.c
+++ b/qmi.c
@@ -7,6 +7,9 @@
 #include <linux/elf.h>
 
 #include "qmi.h"
+
+/* the firmware said it takes host memory on demand */
+static u8 nw_on_demand_ddr;
 #include "core.h"
 #include "debug.h"
 #include <linux/of.h>
@@ -507,6 +510,22 @@
 					   feature_list),
 	},
 	{
+		.data_type	= QMI_OPT_FLAG,
+		.elem_len	= 1,
+		.elem_size	= sizeof(u8),
+		.array_type	= NO_ARRAY,
+		.tlv_type	= 0x33,
+		.offset		= offsetof(struct qmi_wlanfw_host_cap_req_msg_v01, nw_on_demand_mem_valid),
+	},
+	{
+		.data_type	= QMI_UNSIGNED_1_BYTE,
+		.elem_len	= 1,
+		.elem_size	= sizeof(u8),
+		.array_type	= NO_ARRAY,
+		.tlv_type	= 0x33,
+		.offset		= offsetof(struct qmi_wlanfw_host_cap_req_msg_v01, nw_on_demand_mem),
+	},
+	{
 		.data_type	= QMI_EOTI,
 		.array_type	= NO_ARRAY,
 		.tlv_type	= QMI_COMMON_TLV_TYPE,
@@ -601,6 +620,22 @@
 		.tlv_type       = 0x13,
 		.offset         = offsetof(struct qmi_wlanfw_phy_cap_resp_msg_v01,
 					   single_chip_mlo_support),
+	},
+	{
+		.data_type	= QMI_OPT_FLAG,
+		.elem_len	= 1,
+		.elem_size	= sizeof(u8),
+		.array_type	= NO_ARRAY,
+		.tlv_type	= 0x17,
+		.offset		= offsetof(struct qmi_wlanfw_phy_cap_resp_msg_v01, nw_on_demand_ddr_valid),
+	},
+	{
+		.data_type	= QMI_UNSIGNED_1_BYTE,
+		.elem_len	= 1,
+		.elem_size	= sizeof(u8),
+		.array_type	= NO_ARRAY,
+		.tlv_type	= 0x17,
+		.offset		= offsetof(struct qmi_wlanfw_phy_cap_resp_msg_v01, nw_on_demand_ddr),
 	},
 	{
 		.data_type	= QMI_EOTI,
@@ -2091,12 +2126,6 @@
 	struct ath12k_base *partner_ab;
 	u8 hw_link_id = 0;
 	int i, j, ret;
-
-	if (!ag->mlo_capable) {
-		ath12k_dbg(ab, ATH12K_DBG_QMI,
-			   "MLO is disabled hence skip QMI MLO cap");
-		return 0;
-	}
 
 	if (!ab->qmi.num_radios || ab->qmi.num_radios == U8_MAX) {
 		ag->mlo_capable = false;
@@ -2244,6 +2273,9 @@
 		req.nm_modem |= PLATFORM_CAP_PCIE_GLOBAL_RESET;
 	}
 
+	req.nw_on_demand_mem_valid = 1;
+	req.nw_on_demand_mem = 1;
+
 	ret = ath12k_host_cap_parse_mlo(ab, &req);
 	if (ret < 0)
 		goto out;
@@ -2311,6 +2343,8 @@
 
 	if (resp.single_chip_mlo_support_valid && resp.single_chip_mlo_support)
 		ab->single_chip_mlo_support = true;
+	nw_on_demand_ddr = resp.nw_on_demand_ddr_valid && resp.nw_on_demand_ddr;
+	ath12k_dbg(ab, ATH12K_DBG_QMI, "phy capability: host memory on demand %u\n", nw_on_demand_ddr);
 
 	if (!resp.num_phy_valid) {
 		ret = -ENODATA;
--- a/qmi.h
+++ b/qmi.h
@@ -159,7 +159,7 @@
 	struct dev_mem_info dev_mem[ATH12K_QMI_WLFW_MAX_DEV_MEM_NUM_V01];
 };
 
-#define QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN		261
+#define QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN		265
 #define QMI_WLANFW_HOST_CAP_REQ_V01			0x0034
 #define QMI_WLANFW_HOST_CAP_RESP_MSG_V01_MAX_LEN	7
 #define QMI_WLFW_HOST_CAP_RESP_V01			0x0034
@@ -259,7 +259,8 @@
 	struct wlfw_host_mlo_chip_info_s_v01 mlo_chip_info[QMI_WLFW_MAX_NUM_MLO_CHIPS_V01];
 	u8 feature_list_valid;
 	u64 feature_list;
-
+	u8 nw_on_demand_mem_valid;
+	u8 nw_on_demand_mem;
 };
 
 struct qmi_wlanfw_host_cap_resp_msg_v01 {
@@ -268,7 +269,7 @@
 
 #define QMI_WLANFW_PHY_CAP_REQ_MSG_V01_MAX_LEN		0
 #define QMI_WLANFW_PHY_CAP_REQ_V01			0x0057
-#define QMI_WLANFW_PHY_CAP_RESP_MSG_V01_MAX_LEN		18
+#define QMI_WLANFW_PHY_CAP_RESP_MSG_V01_MAX_LEN		22
 #define QMI_WLANFW_PHY_CAP_RESP_V01			0x0057
 
 struct qmi_wlanfw_phy_cap_req_msg_v01 {
@@ -282,6 +283,8 @@
 	u32 board_id;
 	u8 single_chip_mlo_support_valid;
 	u8 single_chip_mlo_support;
+	u8 nw_on_demand_ddr_valid;
+	u8 nw_on_demand_ddr;
 };
 
 #define QMI_WLANFW_IND_REGISTER_REQ_MSG_V01_MAX_LEN		54
"""


def apply_tree(root):
    root = Path(root)
    mk = (root / "tools/mk-ath12k.sh").read_text()
    if "VERSION=7.0.14" not in mk or SHA not in mk:
        raise ValueError("mk-ath12k.sh is not pinned to Linux 7.0.14 " + SHA)
    patches = root / "wifi/lx/ath12k/patches"
    target = patches / NAME
    if target.exists():
        if target.read_text() != PATCH:
            raise ValueError(f"{target} differs from the reviewed patch")
        return target
    # Check against the real extracted source when CI has fetched it.
    src = root / "xnu-deps/build/ath12k/src/ath12k"
    if (src / "qmi.c").is_file() and (src / "qmi.h").is_file():
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            for name in ("qmi.c", "qmi.h"):
                shutil.copy2(src / name, work / name)
            p = subprocess.run(["patch", "-p1", "--dry-run", "--fuzz=0"],
                               input=PATCH, text=True, capture_output=True, cwd=work)
            if p.returncode != 0:
                raise ValueError("QMI patch does not apply: " + (p.stdout + p.stderr)[-800:])
    target.write_text(PATCH)
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_unixnu_qmi.py <kernel-tree>")
    print("wrote", apply_tree(sys.argv[1]))
