#!/usr/bin/env python3
"""Host test for the stage-2 haotian board inputs (no phone, no kernel rebuild)."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_board  # noqa: E402

ROOT = HERE.parents[1]


def main():
    board = apply_board.BOARD.read_text()
    for anchor in ("struct lx_platform", "struct nw_board", "unixnu_wifi_board_start",
                   "mhi_pcie_power_up(&windows)", "mhi_pcie_firmware(&card)",
                   "mhi_pcie_radio_registers", "mhi_pcie_radio_file",
                   "mhi_pcie_radio_memory", "mhi_pcie_ep_conf_read",
                   "mhi_pcie_ep_conf_write", "0x110e"):
        assert anchor in board, f"board source lacks {anchor}"
    assert apply_board.FILES_ANCHOR.strip() == "bsd/dev/mhi/mhi_boot.c\t\tstandard"
    assert "ep_conf(unsigned where)" in apply_board.CONF_ANCHOR
    assert "mhi_pcie_ep_conf_write" in apply_board.CONF_EXTRA

    # Reverting an anchor must fail: replace_once refuses a missing or duplicated anchor.
    try:
        apply_board.replace_once("nothing here\n", apply_board.FILES_ANCHOR, "x")
        raise AssertionError("missing anchor was accepted")
    except ValueError:
        pass
    try:
        apply_board.replace_once(apply_board.FILES_ANCHOR * 2, apply_board.FILES_ANCHOR, "x")
        raise AssertionError("duplicate anchor was accepted")
    except ValueError:
        pass

    tree = ROOT / ".tmp/local-inputs/hackios-xnu-kernel-local"
    if (tree / "xnu-src/xnu-12377.121.6/bsd/conf/files").is_file():
        target = apply_board.apply_tree(tree)
        assert target.is_file()
        assert apply_board.apply_tree(tree) == target
        print("PASS stage-2 board anchors and idempotent apply on real tree")
    else:
        print("PASS stage-2 board anchors (expanded kernel tree not present)")


if __name__ == "__main__":
    main()
