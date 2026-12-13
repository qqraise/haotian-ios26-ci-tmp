"""Attach the opt-in, read-only haotian clock snapshots to the DCS mode switch."""
from pathlib import Path
import sys


def replace_once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError(f"expected one clock hook near {anchor!r}")
    return text.replace(anchor, replacement, 1)


def main():
    root = Path(sys.argv[1])
    include_name = "haotian_display_clocks.inc"
    include = Path(__file__).with_name(include_name).read_bytes()
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        directory = root / tree / "iokit/Kernel"
        flip = directory / "MiniFramebufferFlip.inc"
        mode = directory / "haotian_panel_mode.inc"
        header = directory / include_name
        if header.exists():
            raise ValueError(f"clock overlay already applied at {header}")
        flip_text = replace_once(
            flip.read_text(), "static bool\nflip_clocks(void)",
            f'#include "{include_name}"\n\nstatic bool\nflip_clocks(void)',
        )
        flip_text = replace_once(
            flip_text, "\tgdsc = *(volatile uint32_t *) (dispcc + 0x9000);",
            "\tif (gHaotianDisplayClocks == 1) {\n\t\thaotian_dispcc = dispcc;\n\t}\n"
            "\tgdsc = *(volatile uint32_t *) (dispcc + 0x9000);",
        )
        mode_text = mode.read_text()
        for phase in ("before DCS", "after DCS"):
            line = f'\thaotian_panel_timing_snapshot("{phase}");'
            mode_text = replace_once(
                mode_text, line,
                f'\tif (gPanelHaotianConfirmed == 1) {{\n\t\thaotian_clock_snapshot("{phase}");\n\t}}\n{line}',
            )
        changes.extend(((flip, flip_text.encode()), (mode, mode_text.encode()), (header, include)))
    for path, content in changes:
        path.write_bytes(content)


if __name__ == "__main__":
    main()
