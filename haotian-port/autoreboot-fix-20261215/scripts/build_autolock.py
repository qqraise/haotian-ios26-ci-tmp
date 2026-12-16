#!/usr/bin/env python3
"""Rebuild the historical autolock candidate with normal system lock policy.

Inputs (on the VM):
  /home/tomid/haotian-tests/20261215-persist/helper-src/{init.c,init_mount.inc,init_weights.inc}
  /home/tomid/haotian-tests/20261215-sleepd/{sleepd-tree,sleepd-manifest.tsv}
  /home/tomid/haotian-tests/20261215-combined/{kernel-audio-packed,bootstrap.apfs}
  /home/tomid/haotian-tests/20261215-persist/xnuloader/mkpayload.py
  /home/tomid/userland/{tools/apfs/mkapfs.py,userland/obj/{mini.o,start.o},userland/libmini}
"""
import hashlib, json, pathlib, shutil, subprocess, sys, time

W = pathlib.Path('/home/tomid/haotian-tests/20261215-autolock')
PERSIST = pathlib.Path('/home/tomid/haotian-tests/20261215-persist')
SLEEPD = pathlib.Path('/home/tomid/haotian-tests/20261215-sleepd')
COMBINED = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
USERLAND = pathlib.Path('/home/tomid/userland')
XN = PERSIST / 'xnuloader'
LD = '/home/tomid/haotian-tests/20261210-air-arm64e/toolchain/linux/iphone/bin/ld'
LDID = '/home/tomid/haotian-tests/20261210-air-arm64e/ldid'
APPLY = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).with_name('apply_helper.py')

W.mkdir(parents=True, exist_ok=True)
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

# 1. helper source: copy the three sources and patch init_mount.inc
src = W / 'helper-src'
src.mkdir(exist_ok=True)
for name in ('init.c', 'init_mount.inc', 'init_weights.inc'):
    shutil.copy2(PERSIST / 'helper-src' / name, src / name)
subprocess.run([sys.executable, str(APPLY), str(src)], check=True)
assert 'haotian_restore_lock_preferences' in (src / 'init_mount.inc').read_text()

# 2. compile + sign the static helper init (same flags as build_helper.py)
program = W / 'init'
cmd = [
    '/usr/bin/clang-21', '-target', 'arm64-apple-ios16.5', '--ld-path=' + LD,
    '-Qunused-arguments', '-Os', '-static', '-nostdlib', '-ffreestanding',
    '-fno-stack-protector', '-fno-builtin', '-Wall', '-Wextra', '-Werror',
    '-I' + str(USERLAND / 'userland/libmini'),
    '-Wl,-e,_start', '-Wl,-pagezero_size,0x100000000',
    '-o', str(program), str(src / 'init.c'),
    str(USERLAND / 'userland/obj/mini.o'), str(USERLAND / 'userland/obj/start.o'),
]
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0, 'clang failed'
subprocess.run([LDID, '-S', '-Cadhoc', str(program)], check=True)
program.chmod(0o755)
blob = program.read_bytes()
assert b'LOCK-PREFS: restored' in blob and b'PERSIST-MARKER' in blob and b'DATA-VOLUME-MODE' in blob

# 3. RAM disk = sleepd-tree with the new init
tree = W / 'autolock-tree'
if tree.exists():
    shutil.rmtree(tree)
shutil.copytree(SLEEPD / 'sleepd-tree', tree, symlinks=True)
shutil.copy2(program, tree / 'sbin/init')
shutil.copy2(SLEEPD / 'sleepd-manifest.tsv', W / 'autolock-manifest.tsv')
rd = W / 'ramdisk-autolock.apfs'
if rd.exists():
    rd.unlink()
r = subprocess.run([sys.executable, str(USERLAND / 'tools/apfs/mkapfs.py'), '-z', '--plain', 'fw',
                    '-o', str(rd), 'annibale=' + str(tree), 'manifest=' + str(W / 'autolock-manifest.tsv')],
                   capture_output=True, text=True)
print(r.stdout + r.stderr)
assert r.returncode == 0, 'mkapfs failed'

# 4. verify the image
sys.path.insert(0, str(USERLAND / 'tools/apfs'))
from apfs_reader import Container
c = Container(str(rd))
v = c.volumes()[0]
hit = v.lookup('/sbin/init')
assert hit and (v.inode(hit[0]).mode & 0o111)
init_blob = v.inode(hit[0]).contents()
checks = {
    'init_matches': init_blob == blob,
    'init_restores_lock_policy': b'LOCK-PREFS: restored' in init_blob,
    'init_has_persist_marker': b'PERSIST-MARKER' in init_blob,
    'sleepd_stub_present': bool(v.lookup('/bin/sleepd-stub')),
    'sleepd_job_present': bool(v.lookup('/LaunchDaemons/com.apple.sleepd.plist')),
    'audio_hal_mount_present': bool(v.lookup('/bin/audio_hal_mount')),
    'artwork_probe_present': bool(v.lookup('/bin/artwork_probe')),
}
c.close()
print('checks', checks)
assert all(checks.values()), checks

# 5. payload (same cmdline as the sleepd candidate)
kernel = COMBINED / 'kernel-audio-packed'
rdimage = COMBINED / 'bootstrap.apfs'
assert sha(kernel) == 'e4e4478948798695f50440c9cd3c70d014047305d3838d6186921a50d6575a9a'
assert sha(rdimage) == '4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e'
out = W / 'run-payload-autolock.bin'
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
       '--require', 'kernel=' + sha(kernel), '--require', 'ramdisk=' + sha(rd),
       '--require', 'rdimage=' + sha(rdimage),
       '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
       '--require-cmd', 'haotian_audio_play=1', '--require-cmd', 'loader_return_after=0',
       '--forbid-cmd', 'dsu_ramvar',
       '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
       '--forbid-entry', 'physbase', '--forbid-entry', 'usb', '--forbid-entry', 'identity']
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0, 'mkpayload failed'

record = {
    'init_bytes': program.stat().st_size, 'init_sha256': sha(program),
    'ramdisk_bytes': rd.stat().st_size, 'ramdisk_sha256': sha(rd),
    'payload_bytes': out.stat().st_size, 'payload_sha256': sha(out),
    'kernel_sha256': sha(kernel), 'rdimage_sha256': sha(rdimage),
    'source_init_mount_sha256': sha(PERSIST / 'helper-src' / 'init_mount.inc'),
    'patched_init_mount_sha256': sha(src / 'init_mount.inc'),
    'checks': checks, 'cmdline': cmdline, 'loader_version': 'dsu-persist-02',
}
(W / 'autolock-build.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k != 'cmdline'}, indent=2))
