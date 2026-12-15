#!/usr/bin/env python3
"""Build a panic-diagnostic payload on the VM (rawdump-panic kernel + clean combined ramdisk).

Variants let us A/B the user's finding (120Hz host-manual + battery sampling together reboot):
  both     - fb_host_manual=1 battery=1 battery_readonly=1 (combined-equivalent)
  nomanual - fb_host_manual=0 (battery still on)
  nobatt   - battery=0        (120Hz host-manual still on)
"""
import argparse, hashlib, json, pathlib, subprocess, sys, time

BASE = pathlib.Path('/home/tomid/haotian-tests/20261215-panicdiag')
COMBINED = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')

ap = argparse.ArgumentParser()
ap.add_argument('--kernel', type=pathlib.Path, default=BASE / 'kernel-rawdump-packed')
ap.add_argument('--ramdisk', type=pathlib.Path, default=COMBINED / 'ramdisk-combined.apfs')
ap.add_argument('--rdimage', type=pathlib.Path, default=COMBINED / 'bootstrap.apfs')
ap.add_argument('--variant', choices=('both', 'nomanual', 'nobatt'), default='both')
ap.add_argument('--output', type=pathlib.Path)
ap.add_argument('--manifest', type=pathlib.Path)
a = ap.parse_args()

out = a.output or (BASE / ('run-payload-rawdump-%s.bin' % a.variant))
manifest = a.manifest or (BASE / ('rawdump-payload-%s.json' % a.variant))
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

host_manual = '0' if a.variant == 'nomanual' else '1'
battery = '0' if a.variant == 'nobatt' else '1'
cmdline = (
    'launchd_unsecure_cache=1 metal=1 adreno8=23 adreno8_keep=1 adreno8_return=0 '
    'adreno8_speed=3 adreno8_secure_preflight=4 adreno8_pause=0 adreno8_fine=0 adreno8_watch=0 '
    'rec_mb=0 rec_scanout=0 rec_ring=1 rec_secs=0 root_apfs=ufs_dsu_system ufs=2 ufs_native=0 '
    'bootcpu=1 haotiantouch=1 cpus=8 cpufreq=1 gpu_coherent=1 fb_threads=2 fb_hz=120 fb_ca_hz=120 '
    'fb_flip=2 fb_beat=0 fb_idle_probe=3 fbwidth=1320 fbheight=2868 '
    'loader_return_after=0 fb_mode=120 epoch=%d fb_haotian=1 fb_haotian_clock_trace=1 '
    'fb_rate_trace=0 fb_haotian_stock_pclk=1 fb_host_ab=0 fb_host_manual=%s '
    'battery=%s battery_readonly=1 buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1 '
    'haotian_audio_play=1 annibale_speaker=1 haotian_audio_pm_verify=0 haotian_audio_tone=0 haotian_audio_diag=0'
) % (int(time.time()), host_manual, battery)
assert 'dsu_ramvar' not in cmdline
cmd = [sys.executable, str(COMBINED / 'xnuloader/mkpayload.py'), '-o', str(out),
       'kernel=%s' % a.kernel, 'ramdisk=%s' % a.ramdisk, 'rdimage=%s' % a.rdimage,
       '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
       '--require', 'kernel=' + sha(a.kernel), '--require', 'ramdisk=' + sha(a.ramdisk),
       '--require', 'rdimage=' + sha(a.rdimage),
       '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
       '--require-cmd', 'haotian_audio_play=1', '--require-cmd', 'loader_return_after=0',
       '--forbid-cmd', 'dsu_ramvar',
       '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
       '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
rec = {'variant': a.variant, 'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out),
       'kernel_sha256': sha(a.kernel), 'ramdisk_sha256': sha(a.ramdisk), 'rdimage_sha256': sha(a.rdimage),
       'cmdline': cmdline, 'loader_version': 'dsu-diag-03'}
manifest.write_text(json.dumps(rec, indent=2) + '\n')
print(json.dumps({k: v for k, v in rec.items() if k != 'cmdline'}, indent=2))
