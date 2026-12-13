"""Add the opt-in haotian stock pixel-clock experiment after display-clocks."""
from pathlib import Path
import sys


def replace_once(s, old, new):
    if s.count(old) != 1:
        raise ValueError(f"missing or duplicate pixel-clock hook: {old!r}")
    return s.replace(old, new, 1)


def main():
    root = Path(sys.argv[1])
    name = "haotian_pixel_clock.inc"
    overlay = Path(__file__).with_name(name).read_bytes()
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        directory = root / tree / "iokit/Kernel"
        mode = directory / "haotian_panel_mode.inc"
        flip = directory / "MiniFramebufferFlip.inc"
        out = directory / name
        if out.exists():
            raise ValueError(f"pixel-clock overlay already applied at {out}")
        f = replace_once(flip.read_text(), "if (gHaotianDisplayClocks == 1) {",
                         "if (gHaotianDisplayClocks == 1 || gHaotianStockPixelClock == 1) {")
        f = replace_once(f, '#include "haotian_display_clocks.inc"',
            '#include "haotian_display_clocks.inc"\n'
            'static TUNABLE(uint32_t, gHaotianStockPixelClock, "fb_haotian_stock_pclk", 0);')
        m = replace_once(mode.read_text(), "static bool\nhaotian_panel_mode_120(void)",
                         f'#include "{name}"\n\nstatic bool\nhaotian_panel_mode_120(void)')
        m = replace_once(m, "\tIOSleep(20);\n\tbefore = dcs_frames();",
                         "\tif (!haotian_apply_stock_pixel_clock()) { return false; }\n"
                         "\tIOSleep(20);\n\tbefore = dcs_frames();")
        m = replace_once(m, "\tif (frames == 0) {",
                         "\tif (frames == 0) {\n\t\thaotian_restore_stock_pixel_experiment();")
        changes.extend(((flip, f.encode()), (mode, m.encode()), (out, overlay)))
    for path, content in changes:
        path.write_bytes(content)


if __name__ == "__main__":
    main()
