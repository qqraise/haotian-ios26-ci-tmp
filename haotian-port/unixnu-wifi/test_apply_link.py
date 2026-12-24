#!/usr/bin/env python3
"""Host test for stage-3a kernel linking (no phone, no kernel rebuild)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_link  # noqa: E402

ROOT = HERE.parents[1]


def main():
    assert apply_link.BUILD_ANCHOR.endswith("ath12k.o")
    assert apply_link.BUILD_NEW.endswith("unixnu-ath12k.o")
    assert "mk-ath12k.sh" in apply_link.MK_ANCHOR
    assert "unixnu_wifi_board_start()" in apply_link.BOOT_NEW
    assert "unixnu_wifi_sta_attach()" in apply_link.BOOT_NEW
    assert "annibale_lx_start()" in apply_link.STEP10_ANCHOR
    assert "mhi_pcie_radio_boot()" in apply_link.STEP10_NEW
    assert apply_link.STA.is_file()
    assert "bsd/dev/unixnu/unixnu_wifi_sta.c" in apply_link.STA_ENTRY
    for anchor in (apply_link.BUILD_ANCHOR, apply_link.MK_ANCHOR, apply_link.BOOT_ANCHOR):
        try:
            apply_link.replace_once("nothing here\n", anchor, "x")
            raise AssertionError("missing anchor was accepted")
        except ValueError:
            pass
        try:
            apply_link.replace_once(anchor * 2, anchor, "x")
            raise AssertionError("duplicate anchor was accepted")
        except ValueError:
            pass
    board = (HERE / "board/unixnu_wifi_board.c").read_text()
    for sym in ("nw_wifi_set_platform(&u_platform)", "nw_wifi_start(&u_platform, &u_board)", "nw_wifi_step()"):
        assert sym in board, f"board lacks {sym}"
    print("PASS stage-3a link anchors, board calls and reverted-anchor rejection")


if __name__ == "__main__":
    main()
