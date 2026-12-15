#!/usr/bin/env python3
"""Build a payload variant on the VM from the same kernel/ramdisk with a modified cmdline.

usage: build_variant.py NAME "token1=0 token2=0"   (overrides/removals: token=0 removes or sets 0)
The base cmdline is the autolock candidate's; tokens are replaced by key if present, or appended.
"""
import hashlib, json, pathlib, subprocess, sys, time

W = pathlib.Path('/home/tomid/haotian-tests/20261215-autolock')
COMBINED = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
XN = pathlib.Path('/home/tomid/haotian-tests/20261215-persist/xnuloader')
kernel = COMBINED / 'kernel-audio-packed'
rd = W / 'ramdisk-autolock.apfs'
rdimage = COMBINED / 'bootstrap.apfs'
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

name = sys.argv[1]
overrides = sys.argv[2] if len(sys.argv) > 2 else ''
base = {
    'launchd_unsecure_cache': '1', 'metal': '1', 'adreno8': '23', 'adreno8_keep': '1', 'adreno8_return': '0',
    'adreno8_speed': '3', 'adreno8_secure_preflight': '4', 'adreno8_pause': '0', 'adreno8_fine': '0', 'adreno8_watch': '0',
    'rec_mb': '0', 'rec_scanout': '0', 'rec_ring': '1', 'rec_secs': '0',
    'root_apfs': 'ufs_dsu_system', 'ufs': '2', 'ufs_native': '0', 'bootcpu': '1', 'haotiantouch': '1', 'cpus': '8',
    'cpufreq': '1', 'gpu_coherent': '1', 'fb_threads': '2', 'fb_hz': '120', 'fb_ca_hz': '120', 'fb_flip': '2',
    'fb_beat': '0', 'fb_idle_probe': '3', 'fbwidth': '1320', 'fbheight': '2868', 'loader_return_after': '0',
    'fb_mode': '120', 'fb_haotian': '1', 'fb_haotian_clock_trace': '1', 'fb_rate_trace': '0',
    'fb_haotian_stock_pclk': '1', 'fb_host_ab': '0', 'fb_host_manual': '1',
    'battery': '1', 'battery_readonly': '1', 'buttons': '1', 'buttons_hv_steps': '5', 'buttons_volup_pullup': '1',
    'buttons_trace': '1', 'haotian_audio_play': '1', 'annibale_speaker': '1', 'haotian_audio_pm_verify': '0',
    'haotian_audio_tone': '0', 'haotian_audio_diag': '0',
}
removed = set()
for tok in overrides.split():
    k, _, v = tok.partition('=')
    if v == '0':
        base.pop(k, None); removed.add(k)
    else:
        base[k] = v
base['epoch'] = str(int(time.time()))
cmdline = ' '.join(f'{k}={v}' for k, v in base.items())
out = W / f'run-payload-{name}.bin'
cmd = [sys.executable, str(XN / 'mkpayload.py'), '-o', str(out),
       f'kernel={kernel}', f'ramdisk={rd}', f'rdimage={rdimage}',
       '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
       '--require', 'kernel=' + sha(kernel), '--require', 'ramdisk=' + sha(rd), '--require', 'rdimage=' + sha(rdimage),
       '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
       '--require-cmd', 'loader_return_after=0', '--forbid-cmd', 'dsu_ramvar',
       '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
       '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0, 'mkpayload failed'
rec = {'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out), 'cmdline': cmdline,
       'overrides': overrides, 'removed': sorted(removed)}
(W / f'payload-{name}.json').write_text(json.dumps(rec, indent=2) + '\n')
print(json.dumps({k: rec[k] for k in ('payload', 'bytes', 'sha256', 'removed')}, indent=2))
