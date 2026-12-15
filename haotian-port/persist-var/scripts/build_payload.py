#!/usr/bin/env python3
"""Build the combined haotian persistence payload (XNUP) from the verified kernel, RAM disk and bootstrap."""
import argparse, hashlib, json, pathlib, subprocess, sys, time

KERNEL_SHA = '1e237a595ef003bed38d205da08a9bbe6c3b593dac7c6c382a8b885976dc0823'  # run 49480344111
RDIMAGE_SHA = '4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e'

ap = argparse.ArgumentParser()
ap.add_argument('--workdir', type=Path, required=True,
                help='contains xnuloader/mkpayload.py, mach.development.bcm2837, ramdisk-persist.apfs, bootstrap.apfs')
ap.add_argument('--mkpayload', type=Path)
ap.add_argument('--return-after', type=int, default=600)
ap.add_argument('--no-verify-inputs', action='store_true')
a = ap.parse_args()

w = a.workdir.resolve()
mk = (a.mkpayload or w / 'xnuloader/mkpayload.py').resolve()
kernel = w / 'mach.development.bcm2837'
ramdisk = w / 'ramdisk-persist.apfs'
rdimage = w / 'bootstrap.apfs'
out = w / 'run-payload-persist.bin'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
if not a.no_verify_inputs:
    assert sha(kernel) == KERNEL_SHA, 'kernel differs from the verified combined CI artifact'
    assert sha(rdimage) == RDIMAGE_SHA, 'bootstrap differs from the verified rdimage'
ramdisk_sha = sha(ramdisk)
cmdline = (
    'launchd_unsecure_cache=1 metal=1 adreno8=23 adreno8_keep=1 adreno8_return=0 '
    'adreno8_speed=3 adreno8_secure_preflight=4 adreno8_pause=0 adreno8_fine=0 adreno8_watch=0 '
    'rec_mb=0 rec_scanout=0 rec_ring=1 rec_secs=0 root_apfs=ufs_dsu_system ufs=2 ufs_native=0 '
    'bootcpu=1 haotiantouch=1 cpus=8 cpufreq=1 gpu_coherent=1 fb_threads=2 fb_hz=120 fb_ca_hz=120 '
    'fb_flip=2 fb_beat=0 fb_idle_probe=3 fbwidth=1320 fbheight=2868 '
    f'loader_return_after={a.return_after} fb_mode=120 epoch={int(time.time())} fb_haotian=1 '
    'fb_haotian_clock_trace=1 fb_rate_trace=0 fb_haotian_stock_pclk=1 fb_host_ab=0 fb_host_manual=1 '
    'battery=1 battery_readonly=1 buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1'
)
assert 'dsu_ramvar' not in cmdline
cmd = [
    sys.executable, str(mk), '-o', str(out),
    f'kernel={kernel}', f'ramdisk={ramdisk}', f'rdimage={rdimage}',
    '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
    '--require', 'ramdisk=' + ramdisk_sha,
    '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
    '--forbid-cmd', 'dsu_ramvar',
    '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
    '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity',
]
if not a.no_verify_inputs:
    cmd += ['--require', 'kernel=' + KERNEL_SHA, '--require', 'rdimage=' + RDIMAGE_SHA]
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
record = {
    'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out),
    'kernel_sha256': sha(kernel), 'ramdisk_sha256': ramdisk_sha, 'rdimage_sha256': sha(rdimage),
    'cmdline': cmdline, 'loader_version': 'dsu-persist-01', 'dsu_ramvar': False,
}
(w / 'payload-manifest.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k != 'cmdline'}, indent=2))
