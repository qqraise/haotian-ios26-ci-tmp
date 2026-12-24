#!/usr/bin/env python3
"""Stage 3a: link the merged UniXNU Ath12kWifi object into the XNU kernel.

Anchor-replaces build-macos.sh (LX now points to the merged component object,
mk-ath12k.sh disabled) and mhi_pcie.c's step-10 radio_boot (now calls
unixnu_wifi_board_start). No modified kernel source is stored in this repo.

usage: apply_link.py <kernel-tree> --object merged.o
"""
import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from apply_board import replace_once  # noqa: E402

BUILD_ANCHOR = 'LX=$XNU26_ROOT/xnu-deps/build/ath12k/out/ath12k.o'
BUILD_NEW = 'LX=$XNU26_ROOT/xnu-deps/build/unixnu-wifi/out/unixnu-ath12k.o'
MK_ANCHOR = 'bash "$XNU26_ROOT/tools/mk-ath12k.sh" || exit 1'
MK_NEW = ': # UniXNU Ath12kWifi replaces the temporary HakiOS ath12k object'
BOOT_ANCHOR = """int
mhi_pcie_radio_boot(void)
{
	if (!mhi_pcie_radio() || !mhi_pcie_firmware(&radio_card) || !mhi_pcie_ipcr()) {
		return EIO;
	}
	mhi_pcie_wake();
	return 0;
}
"""
BOOT_NEW = """int
mhi_pcie_radio_boot(void)
{
	extern int unixnu_wifi_board_start(void);

	return unixnu_wifi_board_start();
}
"""


def apply_tree(root, obj):
    root, obj = Path(root), Path(obj)
    if not obj.is_file():
        raise ValueError(f"merged object not found: {obj}")
    build = root / "xnu26/build-macos.sh"
    text = build.read_text()
    if BUILD_NEW not in text:
        text = replace_once(text, BUILD_ANCHOR, BUILD_NEW)
        text = replace_once(text, MK_ANCHOR, MK_NEW)
        build.write_text(text)
    for mhi in (root / "xnu/files/bsd/dev/mhi/mhi_pcie.c",
                root / "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie.c"):
        text = mhi.read_text()
        if "unixnu_wifi_board_start()" not in text:
            text = replace_once(text, BOOT_ANCHOR, BOOT_NEW)
            mhi.write_text(text)
    dest = root / "xnu-deps/build/unixnu-wifi/out/unixnu-ath12k.o"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or dest.read_bytes() != obj.read_bytes():
        shutil.copyfile(obj, dest)
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree")
    ap.add_argument("--object", type=Path, required=True)
    a = ap.parse_args()
    print("linked", apply_tree(a.tree, a.object))


if __name__ == "__main__":
    main()
