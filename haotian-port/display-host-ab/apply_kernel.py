"""Attach synchronous, opt-in host-trigger A/B after the pixel-clock overlay."""
from pathlib import Path
import hashlib
import json
import sys


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError(f"expected one host A/B hook: {anchor!r}")
    return text.replace(anchor, replacement, 1)


def main():
    root = Path(sys.argv[1])
    include = Path(__file__).with_name("haotian_host_trigger.inc").read_bytes()
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        directory = root / tree / "iokit/Kernel"
        mode, dcs, flip = (directory / name for name in
                           ("haotian_panel_mode.inc", "MiniFramebufferDCS.inc", "MiniFramebufferFlip.inc"))
        header = directory / "haotian_host_trigger.inc"
        if header.exists():
            raise ValueError(f"host A/B overlay already exists: {header}")
        m = once(mode.read_text(), '#include "haotian_pixel_clock.inc"',
                 '#include "haotian_pixel_clock.inc"\n#include "haotian_host_trigger.inc"')
        d = once(dcs.read_text(), "\tdcs.canRead = true;\n",
                 '\tif (!haotian_host_trigger_ab()) {\n'
                 '\t\tdcs_fail("host A/B failed to restore the inherited path");\n'
                 '\t\treturn;\n\t}\n\tdcs.canRead = true;\n')
        d = once(d, "\tthread_call_enter(dcs.call);\n}",
                 '\tif (gHaotianHostAB == 1 && gPanelHaotianConfirmed == 1 && gPanelMode == 120) {\n'
                 '\t\tIOLog("HOST_AB startup synchronous=1 presenter_not_started=1\\n");\n'
                 '\t\tdcs_run(NULL, NULL);\n'
                 '\t} else {\n\t\tthread_call_enter(dcs.call);\n\t}\n}')
        f = once(flip.read_text(), "\tdcs_start();\n\tif (gFlip == 0)",
                 '\tdcs_start();\n'
                 '\tif (gHaotianHostAB == 1 && gHaotianHostABState == HOST_AB_RESTORE_FAILED) {\n'
                 '\t\tIOLog("HOST_AB framebuffer flip disabled after restoration failure\\n");\n'
                 '\t\treturn;\n\t}\n\tif (gFlip == 0)')
        changes.extend(((mode, m.encode()), (dcs, d.encode()), (flip, f.encode()), (header, include)))
    for path, content in changes:
        path.write_bytes(content)
        print(json.dumps({"path": str(path), "sha256": hashlib.sha256(content).hexdigest()}))


if __name__ == "__main__":
    main()
