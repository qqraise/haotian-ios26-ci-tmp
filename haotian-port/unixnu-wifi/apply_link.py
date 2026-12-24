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

STA = HERE / "board/unixnu_wifi_sta.c"
STA_ENTRY = "bsd/dev/unixnu/unixnu_wifi_sta.c\t\tstandard\n"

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
	extern void unixnu_wifi_sta_attach(void);
	int err = unixnu_wifi_board_start();

	if (!err) {
		unixnu_wifi_sta_attach();
	}
	return err;
}
"""
STEP10_ANCHOR = 'printf("pcie: step 10: the driver starts (annibale_lx.c): %d\\n", annibale_lx_start());'
STEP10_NEW = 'printf("pcie: step 10: the driver starts (UniXNU Ath12kWifi): %d\\n", mhi_pcie_radio_boot());'


def apply_tree(root, obj):
    root, obj = Path(root), Path(obj)
    if not obj.is_file():
        raise ValueError(f"merged object not found: {obj}")
    src = root / "xnu-src/xnu-12377.121.6"
    if not (src / "bsd/conf/files").is_file():
        raise ValueError(f"{src}: xnu26/apply.sh has not been run")
    build = root / "xnu26/build-macos.sh"
    text = build.read_text()
    if BUILD_NEW not in text:
        text = replace_once(text, BUILD_ANCHOR, BUILD_NEW)
        text = replace_once(text, MK_ANCHOR, MK_NEW)
        build.write_text(text)
    for dest in (root / "xnu/files/bsd/dev/unixnu", src / "bsd/dev/unixnu"):
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / "unixnu_wifi_sta.c"
        data = STA.read_bytes()
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    files = src / "bsd/conf/files"
    text = files.read_text()
    if STA_ENTRY not in text:
        text = replace_once(text, "bsd/dev/unixnu/unixnu_wifi_board.c\t\tstandard\n",
                            "bsd/dev/unixnu/unixnu_wifi_board.c\t\tstandard\n" + STA_ENTRY)
        files.write_text(text)

    old_boot = """int
mhi_pcie_radio_boot(void)
{
	extern int unixnu_wifi_board_start(void);

	return unixnu_wifi_board_start();
}
"""
    for mhi in (root / "xnu/files/bsd/dev/mhi/mhi_pcie.c",
                root / "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie.c"):
        text = mhi.read_text()
        if "unixnu_wifi_sta_attach" not in text:
            anchor = old_boot if old_boot in text else BOOT_ANCHOR
            text = replace_once(text, anchor, BOOT_NEW)
            mhi.write_text(text)
        if STEP10_ANCHOR in text:
            text = replace_once(text, STEP10_ANCHOR, STEP10_NEW)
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
