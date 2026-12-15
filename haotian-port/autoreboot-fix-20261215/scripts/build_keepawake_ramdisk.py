#!/usr/bin/env python3
"""Add libannibale-keepawake.dylib to the auto-lock-fix ramdisk, inject it into SpringBoard, build payload."""
import hashlib, json, pathlib, shutil, subprocess, sys, time

W = pathlib.Path('/home/tomid/haotian-tests/20261215-autolock')
COMBINED = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
XN = pathlib.Path('/home/tomid/haotian-tests/20261215-persist/xnuloader')
LDID = '/home/tomid/haotian-tests/20261210-air-arm64e/ldid'
dylib = W / 'keepawake/libannibale-keepawake.dylib'
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

tree = W / 'autolock-tree'
if not (tree / 'lib/libannibale-sb26.dylib').exists():
    raise SystemExit('autolock-tree missing')

dest = tree / 'lib/libannibale-keepawake.dylib'
shutil.copy2(dylib, dest)
dest.chmod(0o644)

conf = tree / 'etc/inject.conf'
text = conf.read_text()
line = '/annibale/lib/libannibale-keepawake.dylib SpringBoard'
if line not in text:
    if not text.endswith('\n'):
        text += '\n'
    text += line + '\n'
    conf.write_text(text)
print('inject.conf:\n' + conf.read_text())

mf = W / 'autolock-manifest.tsv'
mftext = mf.read_text()
entry = '100644\t0\t0\tlib/libannibale-keepawake.dylib'
if entry not in mftext:
    if not mftext.endswith('\n'):
        mftext += '\n'
    mftext += entry + '\n'
    mf.write_text(mftext)

rd = W / 'ramdisk-keepawake.apfs'
if rd.exists():
    rd.unlink()
r = subprocess.run([sys.executable, '/home/tomid/userland/tools/apfs/mkapfs.py', '-z', '--plain', 'fw',
                    '-o', str(rd), 'annibale=' + str(tree), 'manifest=' + str(mf)], capture_output=True, text=True)
print(r.stdout + r.stderr)
assert r.returncode == 0, 'mkapfs failed'

sys.path.insert(0, '/home/tomid/userland/tools/apfs')
from apfs_reader import Container
c = Container(str(rd)); v = c.volumes()[0]
hit = v.lookup('/lib/libannibale-keepawake.dylib')
ok1 = bool(hit) and v.inode(hit[0]).contents() == dest.read_bytes()
conf_hit = v.lookup('/etc/inject.conf')
ok2 = bool(conf_hit) and b'libannibale-keepawake.dylib SpringBoard' in v.inode(conf_hit[0]).contents()
init_hit = v.lookup('/sbin/init')
ok3 = bool(init_hit) and b'AUTOLOCK: wrote' in v.inode(init_hit[0]).contents()
c.close()
print('checks', ok1, ok2, ok3)
assert ok1 and ok2 and ok3

kernel = COMBINED / 'kernel-audio-packed'
rdimage = COMBINED / 'bootstrap.apfs'
out = W / 'run-payload-keepawake.bin'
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
cmd = [sys.executable, str(XN / 'mkpayload.py'), '-o', str(out),
       f'kernel={kernel}', f'ramdisk={rd}', f'rdimage={rdimage}',
       '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', cmdline,
       '--require', 'kernel=' + sha(kernel), '--require', 'ramdisk=' + sha(rd), '--require', 'rdimage=' + sha(rdimage),
       '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
       '--require-cmd', 'haotian_audio_play=1', '--require-cmd', 'loader_return_after=0',
       '--forbid-cmd', 'dsu_ramvar',
       '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
       '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0, 'mkpayload failed'
rec = {'dylib_sha256': sha(dylib), 'dylib_bytes': dylib.stat().st_size,
       'ramdisk_sha256': sha(rd), 'ramdisk_bytes': rd.stat().st_size,
       'payload_sha256': sha(out), 'payload_bytes': out.stat().st_size,
       'inject_conf': conf.read_text(), 'cmdline': cmdline}
(W / 'keepawake-build.json').write_text(json.dumps(rec, indent=2) + '\n')
print(json.dumps({k: v for k, v in rec.items() if k != 'cmdline'}, indent=2))
