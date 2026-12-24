#!/usr/bin/env python3
"""Check a PEACH firmware staging directory and final boot arguments before packing.

This checks inputs only: it neither builds an APFS image nor proves driver/hardware support.
"""
import argparse
import json
from pathlib import Path
import shlex


def check(fw, cmdline):
    options = {}
    errors = []
    selected = {}
    for token in shlex.split(cmdline):
        if '=' in token:
            key, value = token.split('=', 1)
            if key in options:
                errors.append(f'duplicate boot argument: {key}')
            options[key] = value
    for key, expected in [('pcie', '10'), ('pcie_power', '1')]:
        if options.get(key) != expected:
            errors.append(f'require {key}={expected}: PCIe probing alone does not boot ath12k')
    if options.get('wifi', '0') != '0':
        errors.append("wifi=1 is the old phone's radio and sets options of its own: leave it out")
    mode = options.get('pcie_fw', '0')
    if mode == '3':
        errors.append("pcie_fw=3 is linux-firmware's image for the K90's WCN7850, not for PEACH")
    elif mode not in ('0', '1', '2'):
        errors.append('pcie_fw must be 0, 1 or 2')
    board = [options['pcie_bdf']] if options.get('pcie_bdf') else ['bdwlan.elf', 'bd_p81.elf']
    # What the driver asks for (sensor-wifi/ath12k/0004-wcn7860-peach.patch), by Android's name and by
    # linux-firmware's. The host tells the firmware that a QDSS configuration comes, and FW_READY waits for it.
    requirements = {
        'main firmware': ['amss20.bin', 'amss.bin'],
        'TME-Lite': ['tmel_peach_20.elf', 'tmel.bin'],
        'M3': ['phy_ucode20.elf', 'm3.bin'],
        'aux ucode': ['aux_ucode20.elf', 'aux_ucode.bin'],
        'QDSS': ['qdss_trace_config_v2.cfg', 'qdss_trace_config.bin'],
        'board data': board,
        'regdb': ['regdb.bin'],
    }
    warnings = [f'{key}={value} is not given: {why}' for key, value, why in (
        ('wifi_mlo', '1', "cnss2 always sends this chip family the MLO fields; the K90's firmware crashes without"),
        ('wifi_station', '1', 'without it the radio is registered, but Settings cannot scan or join'),
        ('fb_haotian', '1', "the K90's supply ranges and PDC table are used then, not this phone's"),
    ) if options.get(key) != value]
    if 'wifi_mac' not in options:
        warnings.append('wifi_mac= is not given: needed when the firmware reports no address of its own')
    if options.get('bt', '0') != '0':
        if options.get('pcie_bt_en') != '1':
            errors.append('bt= needs pcie_bt_en=1')
        for key, value, why in (
            ('pcie_sleep_clock', 'board', 'WCN7861/Peach AON needs the PMK8550 32.768 kHz sleep clock'),
            ('pcie_smps_hpm', '1', 'WCN7861/Peach needs the switching supplies in HPM mode'),
            ('pcie_aop_pdc', '1', 'WCN7861/Peach needs the haotian wlan_pdc s5f AOP messages'),
        ):
            if options.get(key) != value:
                errors.append(f'bt= needs {key}={value}: {why}')
        legacy = (fw / 'gngbtfw20.mbn').is_file() and any(fw.glob('gngbtnv20.*'))
        peri_marker = ['brhperifw20.tlv', 'brhperinv20.bin', 'brhbtfw20.tlv']
        peri_required = peri_marker + ['tmel_peach_20.elf']
        peri = any((fw / name).is_file() for name in peri_marker) or any(fw.glob('brhbtnv20.*'))
        if peri:
            for name in peri_required:
                if not (fw / name).is_file() or (fw / name).stat().st_size == 0:
                    errors.append(f'missing/nonempty fw file for Bluetooth PERI: {name}')
            if not any((fw / name).is_file() and (fw / name).stat().st_size for name in
                       ('brhbtnv20.bin', 'brhbtnv20.b02') + tuple(p.name for p in fw.glob('brhbtnv20.*'))):
                errors.append('missing fw file for Bluetooth PERI NVM: brhbtnv20.bin or brhbtnv20.b<board>')
            if not any(error.startswith('missing') for error in errors):
                selected['Bluetooth'] = 'WCN7861 PERI (brh*)'
        elif legacy:
            selected['Bluetooth'] = 'gng* ELF (H4 fallback)'
        else:
            errors.append('missing fw files for Bluetooth: need WCN7861 PERI brhperifw20.tlv/brhperinv20.bin/'
                          'tmel_peach_20.elf/brhbtfw20.tlv/brhbtnv20.* or legacy gngbtfw20.mbn/gngbtnv20.*')
    for purpose, names in requirements.items():
        found = next((name for name in names if (fw / name).is_file() and (fw / name).stat().st_size), None)
        if found is None:
            errors.append(f'missing/nonempty fw file for {purpose}: {" or ".join(names)}')
        else:
            selected[purpose] = found
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'selected': selected,
            'limitations': ['does not validate PEACH firmware/BDF compatibility or APFS image contents',
                            'require wifi=yes kernel build and loader-provided lowdma/lowdma_mb',
                            'requires real hardware scan, association and traffic tests']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fw-dir', required=True, type=Path, help='staged fw directory to pack into md0/md1')
    parser.add_argument('--cmdline', required=True, help='final kernel command line')
    args = parser.parse_args()
    result = check(args.fw_dir, args.cmdline)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['ok'] else 1)


if __name__ == '__main__':
    main()
