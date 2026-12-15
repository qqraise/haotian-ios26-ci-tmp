#!/usr/bin/env python3
import hashlib, json, pathlib, subprocess, sys, time
w = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
kernel = w / 'kernel-audio-packed'
ramdisk = w / 'ramdisk-combined.apfs'
rdimage = w / 'bootstrap.apfs'
if not rdimage.exists():
    # verified bootstrap image from the earlier DSU-demand payload build
    import shutil
    shutil.copy2('/home/tomid/haotian-tests/20261211-dsu-demand/payload-02/bootstrap.apfs', rdimage)
out = w / 'run-payload-combined.bin'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(kernel) == 'e4e4478948798695f50440c9cd3c70d014047305d3838d6186921a50d6575a9a'
assert sha(rdimage) == '4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e'
cmdline = (
    'launchd_unsecure_cache=1 metal=1 adreno8=23 adreno8_keep=1 adreno8_return=0 '
    'adreno8_speed=3 adreno8_secure_preflight=4 adreno8_pause=0 adreno8_fine=0 adreno8_watch=0 '
    'rec_mb=0 rec_scanout=0 rec_ring=1 rec_secs=0 root_apfs=ufs_dsu_system ufs=2 ufs_native=0 '
    'bootcpu=1 haotiantouch=1 cpus=8 cpufreq=1 gpu_coherent=1 fb_threads=2 fb_hz=120 fb_ca_hz=120 '
    'fb_flip=2 fb_beat=0 fb_idle_probe=3 fbwidth=1320 fbheight=2868 '
    'loader_return_after=0 fb_mode=120 epoch=%d fb_haotian=1 fb_haotian_clock_trace=1 '
    'fb_rate_trace=0 fb_haotian_stock_pclk=1 fb_host_ab=0 fb_host_manual=1 '
    'battery=1 battery_readonly=1 buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1 '
    'haotian_audio_play=1 annibale_speaker=1 haotian_audio_pm_verify=0 haotian_audio_tone=0 haotian_audio_diag=0'
) % int(time.time())
assert 'dsu_ramvar' not in cmdline
cmd = [sys.executable, str(w / 'xnuloader/mkpayload.py'), '-o', str(out),
       f'kernel={kernel}', f'ramdisk={ramdisk}', f'rdimage={rdimage}',
       '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
       '--require', 'kernel=' + sha(kernel), '--require', 'ramdisk=' + sha(ramdisk),
       '--require', 'rdimage=' + sha(rdimage),
       '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
       '--require-cmd', 'haotian_audio_play=1', '--require-cmd', 'loader_return_after=0',
       '--forbid-cmd', 'dsu_ramvar',
       '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
       '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
record = {'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out),
          'kernel_sha256': sha(kernel), 'ramdisk_sha256': sha(ramdisk), 'rdimage_sha256': sha(rdimage),
          'cmdline': cmdline, 'loader_version': 'dsu-persist-02', 'dsu_ramvar': False,
          'loader_return_after': 0, 'audio_play': True}
(w / 'payload-manifest.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k != 'cmdline'}, indent=2))
