#!/usr/bin/env python3
"""Build the A/B payloads for the "120 Hz + battery" reboot isolation test.

Usage (inputs under $HAOTIAN_WORK, default <repo>/.tmp):
    python3 build_ab_variants.py --help
    python3 build_ab_variants.py

All payloads share exactly the same rawdump diagnostic kernel, the same
autolock ramdisk and the same bootstrap image. Only the kernel command line
differs, so a difference in survival time can be attributed to the toggled
feature rather than to a different build.

  ab-both      fb_host_manual=1 battery=1   (reproduces the reboot)
  ab-nomanual  fb_host_manual=0 battery=1   (120 Hz fix off)
  ab-nobatt    fb_host_manual=1 battery=0   (battery gauge thread off)

Note: with the loaders used until 2026-12-16, battery= switched two things at once, the kernel
gauge thread and the loader's EFI charger polling. gauge-only, gauge-loader, loader-only and
none separate them through loader_battery=.

The kernel is built by CI run 49556410709 (panic text -> rawdump offset 0) and
packed locally with the CS35L43 firmware/calibration by pack_kernel.py.
"""
import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

ap = argparse.ArgumentParser(description='Build the 120 Hz / battery A/B payloads (see module docstring).')
ap.parse_args()

WORK = pathlib.Path(os.environ.get('HAOTIAN_WORK') or pathlib.Path(__file__).resolve().parents[3] / '.tmp')
W = WORK / '20261215-autolock'
COMBINED = WORK / '20261215-combined'
XN = WORK / '20261215-persist/xnuloader'
kernel = W / 'kernel-rawdump-packed'
rd = W / 'ramdisk-autolock.apfs'
rdimage = COMBINED / 'bootstrap.apfs'
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

BASE = {
    'launchd_unsecure_cache': '1', 'metal': '1', 'adreno8': '23', 'adreno8_keep': '1',
    'adreno8_return': '0', 'adreno8_speed': '3', 'adreno8_secure_preflight': '4',
    'adreno8_pause': '0', 'adreno8_fine': '0', 'adreno8_watch': '0',
    'rec_mb': '0', 'rec_scanout': '0', 'rec_ring': '1', 'rec_secs': '0',
    'root_apfs': 'ufs_dsu_system', 'ufs': '2', 'ufs_native': '0', 'bootcpu': '1',
    'haotiantouch': '1', 'cpus': '8', 'cpufreq': '1', 'gpu_coherent': '1',
    'fb_threads': '2', 'fb_hz': '120', 'fb_ca_hz': '120', 'fb_flip': '2', 'fb_beat': '0',
    'fb_idle_probe': '3', 'fbwidth': '1320', 'fbheight': '2868', 'loader_return_after': '0',
    'fb_mode': '120', 'fb_haotian': '1', 'fb_haotian_clock_trace': '1', 'fb_rate_trace': '0',
    'fb_haotian_stock_pclk': '1', 'fb_host_ab': '0', 'fb_host_manual': '1',
    'battery': '1', 'battery_readonly': '1', 'buttons': '1', 'buttons_hv_steps': '5',
    'buttons_volup_pullup': '1', 'buttons_trace': '1',
    'haotian_audio_play': '1', 'annibale_speaker': '1', 'haotian_audio_pm_verify': '0',
    'haotian_audio_tone': '0', 'haotian_audio_diag': '0',
}

# Explicit "=0" keeps the token in the command line, which makes the A/B
# difference visible in the recorded cmdline instead of hiding it as an absent
# token (a missing tunable already defaults to 0 in the kernel).
VARIANTS = {
    'ab-both': {},
    'ab-nomanual': {'fb_host_manual': '0'},
    'ab-nobatt': {'battery': '0'},
    # Kernel gauge thread x loader EFI battery service, 120 Hz fix on throughout. Needs a loader
    # with loader_battery= (dsu-batt-ab-01 or later); older ones ignore it and poll on battery=1.
    'gauge-only': {'battery': '1', 'loader_battery': '0'},
    'gauge-loader': {'battery': '1', 'loader_battery': '1'},
    'loader-only': {'battery': '0', 'loader_battery': '1'},
    'none': {'battery': '0', 'loader_battery': '0'},
}

for path in (kernel, rd, rdimage, XN / 'mkpayload.py'):
    if not path.exists():
        sys.exit(f'missing input: {path}')

records = {}
for name, overrides in VARIANTS.items():
    args = dict(BASE)
    args.update(overrides)
    args['epoch'] = str(int(time.time()))
    cmdline = ' '.join(f'{k}={v}' for k, v in args.items())
    out = W / f'run-payload-{name}.bin'
    cmd = [sys.executable, str(XN / 'mkpayload.py'), '-o', str(out),
           f'kernel={kernel}', f'ramdisk={rd}', f'rdimage={rdimage}',
           '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
           '--require', 'kernel=' + sha(kernel), '--require', 'ramdisk=' + sha(rd),
           '--require', 'rdimage=' + sha(rdimage),
           '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
           '--require-cmd', 'loader_return_after=0', '--forbid-cmd', 'dsu_ramvar',
           '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
           '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
    p = subprocess.run(cmd, capture_output=True, text=True)
    print(p.stdout + p.stderr)
    assert p.returncode == 0, f'mkpayload failed for {name}'
    rec = {'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out),
           'kernel_sha256': sha(kernel), 'ramdisk_sha256': sha(rd),
           'overrides': overrides, 'cmdline': cmdline}
    (W / f'payload-{name}.json').write_text(json.dumps(rec, indent=2) + '\n')
    records[name] = rec
    print(name, rec['bytes'], rec['sha256'])

(W / 'ab-variants.json').write_text(json.dumps({
    'kernel': str(kernel), 'kernel_sha256': sha(kernel),
    'variants': {k: {kk: vv for kk, vv in v.items() if kk != 'cmdline'} for k, v in records.items()},
}, indent=2) + '\n')
print('wrote ab-variants.json')
