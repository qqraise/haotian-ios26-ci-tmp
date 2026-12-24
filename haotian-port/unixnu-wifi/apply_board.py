#!/usr/bin/env python3
"""Stage 2: inject haotian's UniXNU board inputs into the kernel tree.

Anchor-replaces the fixed upstream kernel tree only; no modified kernel source
is stored in this repository. Stage 2a adds the board file to bsd/conf/files and
exports the endpoint's config-space access from mhi_pcie.c; it does not link the
128 module objects or call nw_wifi_start (stage 2b).
"""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
BOARD = HERE / "board/unixnu_wifi_board.c"
ABI = HERE / "board/nw_abi.h"
FILES_ANCHOR = "bsd/dev/mhi/mhi_boot.c\t\tstandard\n"
FILES_ENTRY = "bsd/dev/unixnu/unixnu_wifi_board.c\t\tstandard\n"
CONF_ANCHOR = "static uint32_t\nep_conf(unsigned where)\n{\n\treturn rd(conf + (where & ~3u));\n}\n"
CONF_EXTRA = """
uint32_t
mhi_pcie_ep_conf_read(unsigned where)
{
	return ep_conf(where);
}

void
mhi_pcie_ep_conf_write(unsigned where, uint32_t value)
{
	wr(conf + (where & ~3u), value);
}
"""


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"anchor is not unique (count={text.count(old)}): {old[:80]!r}")
    return text.replace(old, new, 1)


def apply_tree(root):
    root = Path(root)
    src = root / "xnu-src/xnu-12377.121.6"
    if not (src / "bsd/conf/files").is_file():
        raise ValueError(f"{src}: xnu26/apply.sh has not been run")

    # The board file lives in xnu/files (reproducible from apply.sh) and in the
    # expanded tree (for local builds).
    for dest in (root / "xnu/files/bsd/dev/unixnu", src / "bsd/dev/unixnu"):
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / "unixnu_wifi_board.c"
        data = BOARD.read_bytes()
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
        abi = dest / "nw_abi.h"
        abi_data = ABI.read_bytes()
        if not abi.exists() or abi.read_bytes() != abi_data:
            abi.write_bytes(abi_data)

    files = src / "bsd/conf/files"
    text = files.read_text()
    if FILES_ENTRY not in text:
        text = replace_once(text, FILES_ANCHOR, FILES_ANCHOR + FILES_ENTRY)
        files.write_text(text)

    for mhi in (root / "xnu/files/bsd/dev/mhi/mhi_pcie.c", src / "bsd/dev/mhi/mhi_pcie.c"):
        text = mhi.read_text()
        if "mhi_pcie_ep_conf_read" not in text:
            text = replace_once(text, CONF_ANCHOR, CONF_ANCHOR + CONF_EXTRA)
            mhi.write_text(text)
    return src / "bsd/dev/unixnu/unixnu_wifi_board.c"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_board.py <kernel-tree>")
    print("wrote", apply_tree(sys.argv[1]))
