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
    mode = options.get('pcie_fw', '0')
    if mode not in ('0', '1', '2', '3'):
        errors.append('pcie_fw must be 0, 1, 2 or 3')
    main = ['lfw-amss.bin'] if mode == '3' else ['amss.bin', 'amss20.bin']
    m3 = ['lfw-m3.bin'] if mode == '3' else ['phy_ucode20.elf', 'm3.bin']
    board = [options['pcie_bdf']] if options.get('pcie_bdf') else ['bdwlan.elf', 'bd_p81.elf']
    requirements = {'main firmware': main, 'M3': m3, 'board data': board, 'regdb': ['regdb.bin']}
    if options.get('pcie_qdss', '0') != '0':
        requirements['QDSS'] = ['qdss_trace_config_v2.cfg']
    for purpose, names in requirements.items():
        found = next((name for name in names if (fw / name).is_file() and (fw / name).stat().st_size), None)
        if found is None:
            errors.append(f'missing/nonempty fw file for {purpose}: {" or ".join(names)}')
        else:
            selected[purpose] = found
    return {'ok': not errors, 'errors': errors, 'selected': selected,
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
