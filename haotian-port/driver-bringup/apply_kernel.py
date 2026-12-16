"""Add opt-in gauge sampling without K90 charging writes or QBG assumptions.

Run after the existing Synaptics/display overlays. battery=1 battery_readonly=1
selects the new path. This is an unverified bring-up candidate, not a device fix.
"""
import hashlib
import json
from pathlib import Path
import sys


def transform(text):
    marker = 'static bool haotian_battery_readonly;'
    assert marker not in text, 'battery isolation overlay already applied'
    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, f'upstream anchor changed: {old[:70]!r}'
        text = text.replace(old, new, 1)

    replace('extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);',
            '/* Keep target gauge telemetry independent of K90 charger policy. */\n'
            + marker + '\n\nextern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);')
    replace('\tstruct pmic_mca_request req;\n',
            '\t/* Final transport guard: sampling mode permits read requests only. */\n'
            '\tif (haotian_battery_readonly && opcode != BATTMGR_OP_BAT_INFO) { return; }\n'
            '\tstruct pmic_mca_request req;\n')
    replace('\tbool voltage = false, changed = false;\n',
            '\tbool voltage = false, changed = false;\n'
            '\tif (haotian_battery_readonly) { limits = NULL; }\n')
    replace('\t\tif (qbg_read_fallback(&fb_soc, &fb_mv, &fb_ma)) {',
            '\t\tif (!haotian_battery_readonly && qbg_read_fallback(&fb_soc, &fb_mv, &fb_ma)) {')
    replace('\tint percent = shown_percent(values[4], values[5], values[0]);',
            '\t/* Do not apply annibale\'s 97% calibration to haotian. */\n'
            '\tint percent = haotian_battery_readonly ? (int)values[0] : shown_percent(values[4], values[5], values[0]);')
    replace('\tstate.charge_uah = values[4] * 1000;',
            '\tif (haotian_battery_readonly) {\n'
            '\t\t/* A USB link does not establish an input-current limit or measured VBUS. */\n'
            '\t\tstate.usb_current_ua = 0;\n'
            '\t\tstate.usb_voltage_uv = vbus_known ? vbus_uv : 0;\n'
            '\t}\n\tstate.charge_uah = values[4] * 1000;')
    replace('\tspmi_probe();\n', '\tif (!haotian_battery_readonly) { spmi_probe(); }\n')
    # Keep precise bit edges; only replace long waits on the dedicated gauge
    # thread. These changes are a watchdog mitigation candidate, not a root-cause claim.
    wait_helpers = Path(__file__).with_name('haotian_battery_wait.inc').read_text()
    replace('static bool\nclock_high(void)\n{\n',
            wait_helpers + '\nstatic bool\nclock_high(void)\n{\n'
            '\tif (haotian_battery_readonly) { return haotian_battery_clock_high(); }\n')
    replace('\tdelay_for_interval(100, NSEC_PER_MSEC);\n',
            '\tif (haotian_battery_readonly) { haotian_battery_sleep_ms(100); }\n'
            '\telse { delay_for_interval(100, NSEC_PER_MSEC); }\n')
    replace('\tdelay_for_interval(SAMPLE_GAP_MS, NSEC_PER_MSEC);\n',
            '\tif (haotian_battery_readonly) { haotian_battery_sleep_ms(SAMPLE_GAP_MS); }\n'
            '\telse { delay_for_interval(SAMPLE_GAP_MS, NSEC_PER_MSEC); }\n')
    replace('\tbattery_trace_boot();\n',
            '\tuint32_t readonly = 0;\n'
            '\tPE_parse_boot_argn("battery_readonly", &readonly, sizeof(readonly));\n'
            '\thaotian_battery_readonly = readonly != 0;\n'
            '\tprintf("battery: gauge sampling %s; hardware validation pending\\n",\n'
            '\t    haotian_battery_readonly ? "without charging writes/QBG fallback" : "with annibale charger policy");\n'
            '\tbattery_trace_boot();\n')
    return text


def main():
    root = Path(sys.argv[1]).resolve()
    trees = [root/'xnu/files', root/'xnu-src/xnu-12377.121.6']
    paths = [tree/'bsd/dev/annibale/annibale_battery.c' for tree in trees]
    # Validate both before mutating either copy.
    changes = [(p, p.read_text(), transform(p.read_text())) for p in paths]
    for path, before, after in changes:
        path.write_text(after)
        print(json.dumps({'path':str(path), 'before_sha256':hashlib.sha256(before.encode()).hexdigest(),
                          'after_sha256':hashlib.sha256(after.encode()).hexdigest()}))


if __name__ == '__main__':
    main()
