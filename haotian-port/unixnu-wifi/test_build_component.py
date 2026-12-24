#!/usr/bin/env python3
"""Host test for the stage-1 UniXNU component build wiring (no phone, no kernel tree)."""
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_component  # noqa: E402
import kernel_target  # noqa: E402

ROOT = HERE.parents[1]


def main():
    assert build_component.ATH12KWIFI_REPO == "https://github.com/UniXNU/Ath12kWifi.git"
    assert build_component.ATH12KWIFI_COMMIT == "aa9a1b024ffb5ca782fda6a4f43c23e32f5383af"
    assert build_component.SHENG_REPO == "https://github.com/UniXNU/UniXNU-sheng.git"
    assert build_component.SHENG_COMMIT == "7ef60815836d540da312697b89712956094d2a77"
    assert build_component.MIRROR == "https://mirrors.tuna.tsinghua.edu.cn/git/linux-stable.git"
    assert build_component.KERNELORG.endswith("/stable/linux.git")
    assert build_component.BUILD_SCRIPT == "scripts/build-ath12k-wifi.py"
    assert kernel_target.TRIPLE == "arm64-apple-ios17.0"

    # A checkout whose HEAD is not the reviewed commit is refused: reverting
    # the pin (or checking out anything else) fails this stage.
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp) / "checkout"
        subprocess.run(["git", "init", "-q", str(p)], check=True)
        subprocess.run(["git", "-C", str(p), "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        try:
            build_component.ensure_checkout(p, build_component.ATH12KWIFI_REPO,
                                            "0" * 40)
            raise AssertionError("wrong commit was accepted")
        except SystemExit:
            pass
        assert build_component.head(p) != "0" * 40

    builder = ROOT / ".tmp/local-inputs/UniXNU-sheng/scripts/build-ath12k-wifi.py"
    if builder.is_file():
        text = builder.read_text()
        for anchor in ("from kernel_target import TRIPLE", "-mkernel", "-nostdinc",
                       "-DCONFIG_ATH12K_DEBUG", "-DCONFIG_MAC80211=1", "-DCONFIG_CFG80211=1",
                       "tools/fetch-sources.sh", "tools/prepare.sh"):
            assert anchor in text, f"build-ath12k-wifi.py lacks {anchor}"
        print("PASS pinned commits, mirror, TRIPLE and build-script anchors")
    else:
        print("PASS pinned commits, mirror and TRIPLE (build script not present for anchor check)")


if __name__ == "__main__":
    main()
