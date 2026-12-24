#!/usr/bin/env python3
"""Host test for the UniXNU QMI fix: run the real patch on Linux 7.0.14 sources."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_unixnu_qmi  # noqa: E402

ROOT = HERE.parents[1]
LINUX = ROOT / ".tmp/local-inputs/linux7014-ath12k/drivers/net/wireless/ath/ath12k"
MARKERS = (
    "nw_on_demand_mem_valid", "nw_on_demand_mem",
    "nw_on_demand_ddr_valid", "nw_on_demand_ddr",
    "QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN",
    "QMI_WLANFW_PHY_CAP_RESP_MSG_V01_MAX_LEN",
)


def main():
    patch = apply_unixnu_qmi.PATCH
    for marker in MARKERS:
        assert marker in patch, f"patch lacks {marker}"
    assert any(line.startswith("-") and "if (!ag->mlo_capable)" in line
               for line in patch.splitlines()), "MLO skip was not removed"
    if not (LINUX / "qmi.c").is_file() or not (LINUX / "qmi.h").is_file():
        print("PASS patch markers (Linux 7.0.14 source tree not present for full apply)")
        return
    # The unpatched upstream source must lack the new fields: reverting the fix fails.
    assert "nw_on_demand_mem_valid" not in (LINUX / "qmi.h").read_text()

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for name in ("qmi.c", "qmi.h"):
            shutil.copy2(LINUX / name, work / name)
        p = subprocess.run(["patch", "-p1", "--fuzz=0", "--forward"],
                           input=patch, text=True, capture_output=True, cwd=work)
        assert p.returncode == 0, (p.stdout + p.stderr)[-1000:]
        c, h = (work / "qmi.c").read_text(), (work / "qmi.h").read_text()
        assert "if (!ag->mlo_capable)" not in c
        assert "req.nw_on_demand_mem_valid = 1;" in c
        assert "nw_on_demand_ddr = resp.nw_on_demand_ddr_valid" in c
        for marker in MARKERS:
            assert marker in h, f"qmi.h lacks {marker}"
        assert "QMI_WLANFW_HOST_CAP_REQ_MSG_V01_MAX_LEN\t\t265" in h
        assert "QMI_WLANFW_PHY_CAP_RESP_MSG_V01_MAX_LEN\t\t22" in h
        # Applying the same patch a second time must fail (old value restored is rejected).
        p2 = subprocess.run(["patch", "-p1", "--fuzz=0", "--forward"],
                            input=patch, text=True, capture_output=True, cwd=work)
        assert p2.returncode != 0, "patch is not idempotent / anchor check is too weak"
    print("PASS real Linux 7.0.14 qmi.c/qmi.h apply; MLO + on-demand DDR TLV present")


if __name__ == "__main__":
    main()
