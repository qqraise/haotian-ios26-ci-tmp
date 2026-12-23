"""Keep haotian's panel brightness under its normal ceiling (0x1554) instead of the K90 factory 0x1a5e.

usage: apply_kernel.py <kernel-tree>

The K90 ceiling 0x1a5e is taken to be high brightness, and the panel only reaches it with the HL7603
boost at 3850 mV. haotian's normal ceiling is 0x1554, so with fb_haotian=1 both the DCS writer and the
backlight stop there. Lowering the floor to 0x0f keeps the bottom of the range within the panel's own
minimum. With fb_haotian=0 (K90) the original 5..0x1a5e stays.

The clamp expressions are not touched: DCS_PANEL_MIN / DCS_PANEL_MAX and kBLValueMin / kBLValueMax are
macros, so every use follows the boot-arg. The startup saved-brightness floor uses DCS_PANEL_MIN instead
of a hard-coded 5. The zero request that turns the panel off is still handled by display-lock.
"""
from pathlib import Path
import sys

DCS_REL = 'iokit/Kernel/MiniFramebufferDCS.inc'
BL_REL = 'iokit/Kernel/MiniAppleARMBacklight.cpp'

DCS_OLD = (
    "#define DCS_PANEL_MIN           5u              /* qcom,mdss-dsi-bl-min-level */\n"
    "#define DCS_PANEL_MAX           0x1a5eu         /* mi,mdss-fac-brightness-max-level: above it taken as high brightness */\n"
)
DCS_NEW = (
    "static TUNABLE(uint32_t, gDCSHaotianRange, \"fb_haotian\", 0);\n"
    "#define DCS_PANEL_MIN           (gDCSHaotianRange == 1 ? 0x0fu : 5u)  /* qcom,mdss-dsi-bl-min-level; haotian 0x0f */\n"
    "#define DCS_PANEL_MAX           (gDCSHaotianRange == 1 ? 0x1554u : 0x1a5eu)  /* mi,mdss-fac-brightness-max-level: above it taken as high brightness; haotian 0x1554 */\n"
)

BL_OLD = (
    "#define kBLValueMin             5u\n"
    "#define kBLValueMax             0x1a5eu\n"
)
BL_NEW = (
    "static TUNABLE(uint32_t, gBLHaotianRange, \"fb_haotian\", 0);\n"
    "#define kBLValueMin             (gBLHaotianRange == 1 ? 0x0fu : 5u)\n"
    "#define kBLValueMax             (gBLHaotianRange == 1 ? 0x1554u : 0x1a5eu)\n"
)


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'display-safety source anchor is not unique: {old!r}')
    return text.replace(old, new, 1)


def dcs(text):
    if 'gDCSHaotianRange' not in text:
        text = once(text, DCS_OLD, DCS_NEW)
    old_floor = 'saved_v < 5 || saved_v > DCS_PANEL_MAX'
    new_floor = 'saved_v < DCS_PANEL_MIN || saved_v > DCS_PANEL_MAX'
    if old_floor in text:
        text = once(text, old_floor, new_floor)
    elif new_floor not in text:
        raise ValueError('display-safety startup brightness anchor is missing')
    return text


def backlight(text):
    if 'gBLHaotianRange' in text:
        return text
    return once(text, BL_OLD, BL_NEW)


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6'):
        dcs_path = root / tree / DCS_REL
        bl_path = root / tree / BL_REL
        changes.append((dcs_path, dcs(dcs_path.read_text(encoding='utf-8'))))
        changes.append((bl_path, backlight(bl_path.read_text(encoding='utf-8'))))
    for path, contents in changes:
        with path.open('w', encoding='utf-8', newline='\n') as handle:
            handle.write(contents)
        print(path)
    return [path for path, _ in changes]


if __name__ == '__main__':
    apply_tree(sys.argv[1])
