"""Use the proven trigger path for actual buffer presentation, after host A/B overlay."""
from pathlib import Path
import sys

def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'manual trigger hook is not unique: {old!r}')
    return text.replace(old, new, 1)

root = Path(sys.argv[1])
changes = []
for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6'):
    directory = root / tree / 'iokit/Kernel'
    mode = directory / 'haotian_panel_mode.inc'
    dcs = directory / 'MiniFramebufferDCS.inc'
    flip = directory / 'MiniFramebufferFlip.inc'
    target = directory / 'haotian_host_manual.inc'
    if target.exists():
        raise ValueError('manual trigger overlay already applied')
    m = once(mode.read_text(), '#include "haotian_host_trigger.inc"',
        '#include "haotian_host_trigger.inc"\n#include "haotian_host_manual.inc"')
    d = once(dcs.read_text(), 'if (gHaotianHostAB == 1 && gPanelHaotianConfirmed == 1 && gPanelMode == 120)',
        'if ((gHaotianHostAB == 1 || gHaotianHostManual == 1) && gPanelHaotianConfirmed == 1 && gPanelMode == 120)')
    d = once(d, 'IOLog("HOST_AB startup synchronous=1 presenter_not_started=1\\n");',
        'IOLog("HOST_START synchronous=1 presenter_not_started=1 ab=%u manual=%u\\n", gHaotianHostAB, gHaotianHostManual);')
    f = once(flip.read_text(), '\t\tflip_wr(FLIP_CTL(flip.ctl) + FLIP_CTL_START, 1);\n',
        '\t\tflip_wr(FLIP_CTL(flip.ctl) + FLIP_CTL_START, 1);\n'
        '\t\thaotian_host_manual_note(which);\n')
    # flip_point is above the DCS includes; declare its later-defined helper.
    f = once(f, 'static void\nflip_point(int which)',
        'static void haotian_host_manual_note(int which);\n\nstatic void\nflip_point(int which)')
    f = once(f, '\tdpu_scale_init();\n',
        '\tdpu_scale_init();\n'
        '\tif (gHaotianHostManual == 1) {\n'
        '\t\tif (dcs.state != DCS_READY || !haotian_host_manual_prepare()) { return; }\n'
        '\t\tflip.needStart = true;\n\t}\n')
    f = once(f, '\t\t\tIOLog("MiniIOMobileFramebuffer: flip: CTL does not take a flush (flush %08x)\\n",',
        '\t\t\thaotian_host_manual_abort();\n'
        '\t\t\tIOLog("MiniIOMobileFramebuffer: flip: CTL does not take a flush (flush %08x)\\n",')
    changes += [(mode, m.encode()), (dcs, d.encode()), (flip, f.encode()),
                (target, Path(__file__).with_name(target.name).read_bytes())]
for path, data in changes:
    path.write_bytes(data)
    print(path)
