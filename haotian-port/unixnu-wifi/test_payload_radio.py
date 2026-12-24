#!/usr/bin/env python3
"""Host test for build_payload.py's two accepted Wi-Fi kernel stacks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
SRC = (ROOT / "haotian-port/persist-var/scripts/build_payload.py").read_text()
KERNEL = ROOT / ".tmp/local-inputs/work/kernel-packed-unixnu"


def main():
    assert "b'WCN7860/hw2.0'" in SRC, "legacy HakiOS stack check removed"
    assert "b'WCN7850/hw2.0' in blob and b'unixnu-wifi: board ready' in blob" in SRC, \
        "UniXNU stack check missing"
    # Reverting the UniXNU check to the old single-marker form fails this test.
    assert "unixnu =" in SRC
    if KERNEL.is_file():
        blob = KERNEL.read_bytes()
        assert b'WCN7850/hw2.0' in blob and b'unixnu-wifi: board ready' in blob
        assert b'WCN7860/hw2.0' not in blob
    print("PASS both Wi-Fi kernel stack checks in build_payload.py")


if __name__ == "__main__":
    main()
