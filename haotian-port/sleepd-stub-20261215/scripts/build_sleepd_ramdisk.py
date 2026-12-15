#!/usr/bin/env python3
"""Build ramdisk-sleepd.apfs: combined ramdisk + sleepd XPC stub and its launchd job."""
import hashlib, json, os, pathlib, plistlib, shutil, subprocess, sys

BASE = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
WORK = pathlib.Path('/home/tomid/haotian-tests/20261215-sleepd')
STUB = pathlib.Path('/home/tomid/sleepd-build/sleepd-stub')
sys.path.insert(0, '/home/tomid/userland/tools/apfs')
from apfs_reader import Container

WORK.mkdir(parents=True, exist_ok=True)
src_tree = BASE / 'combined-tree'
src_mf = BASE / 'combined-manifest.tsv'
src_rd = BASE / 'ramdisk-combined.apfs'
tree = WORK / 'sleepd-tree'
if tree.exists():
    shutil.rmtree(tree)
shutil.copytree(src_tree, tree, symlinks=True)
mf_path = WORK / 'sleepd-manifest.tsv'
mf_text = src_mf.read_text()
for rel in ('bin/sleepd-stub', 'LaunchDaemons/com.apple.sleepd.plist'):
    assert rel not in mf_text, rel

# stub binary
stub_dest = tree / 'bin/sleepd-stub'
shutil.copy2(STUB, stub_dest)
stub_dest.chmod(0o755)
assert hashlib.sha256(stub_dest.read_bytes()).hexdigest() == hashlib.sha256(STUB.read_bytes()).hexdigest()

# launchd job
job = {
    'Label': 'com.apple.sleepd',
    'ProgramArguments': ['/annibale/bin/sleepd-stub'],
    'UserName': 'mobile',
    'MachServices': {
        'com.apple.sleepd.sleepserver': True,
        'com.apple.private.alloy.sleep.classd-idswake': True,
    },
    'RunAtLoad': True,
    'EnableTransactions': True,
    'StandardOutPath': '/dev/console',
    'StandardErrorPath': '/dev/console',
}
plist_path = tree / 'LaunchDaemons/com.apple.sleepd.plist'
assert not plist_path.exists()
plist_path.write_bytes(plistlib.dumps(job, fmt=plistlib.FMT_BINARY))
plist_path.chmod(0o644)

# launchd cache
cache_path = tree / 'xpc/launchd.plist'
cache = plistlib.loads(cache_path.read_bytes())
jobs = cache['LaunchDaemons']
key = '/System/Library/LaunchDaemons/com.apple.sleepd.plist'
assert key not in jobs, 'sleepd already cached'
before = len(jobs)
jobs[key] = job
assert len(jobs) == before + 1
cache_path.write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
cache_path.chmod(0o644)

# manifest: append the two new files
mf_text = mf_text.rstrip('\n') + '\n' + '100755\t0\t0\tbin/sleepd-stub\n' + '100644\t0\t0\tLaunchDaemons/com.apple.sleepd.plist\n'
mf_path.write_text(mf_text)

out = WORK / 'ramdisk-sleepd.apfs'
if out.exists():
    out.unlink()
r = subprocess.run([sys.executable, '/home/tomid/userland/tools/apfs/mkapfs.py', '-z', '--plain', 'fw',
                    '-o', str(out), 'annibale=' + str(tree) + ',manifest=' + str(mf_path)], capture_output=True, text=True)
print(r.stdout + r.stderr)
assert r.returncode == 0, 'mkapfs failed'

# verify
old = Container(str(src_rd)).volumes()[0]
new = Container(str(out)).volumes()[0]
checks = {
    'stub_matches': True, 'job_plist_matches': True, 'cache_has_sleepd': True,
    'persistence_init_present': True, 'audio_hal_mount_present': True,
    'audio_identity_present': True, 'audiomxd_job_present': True,
    'artwork_probe_present': True,
}
hit = new.lookup('/bin/sleepd-stub')
assert hit and (new.inode(hit[0]).mode & 0o111)
checks['stub_matches'] = new.inode(hit[0]).contents() == stub_dest.read_bytes()
hit = new.lookup('/LaunchDaemons/com.apple.sleepd.plist')
assert hit
checks['job_plist_matches'] = new.inode(hit[0]).contents() == plist_path.read_bytes()
hit = new.lookup('/xpc/launchd.plist')
cache2 = plistlib.loads(new.inode(hit[0]).contents())
checks['cache_has_sleepd'] = cache2['LaunchDaemons'].get(key) == job
init = new.lookup('/sbin/init')
checks['persistence_init_present'] = bool(init) and b'PERSIST-MARKER' in new.inode(init[0]).contents()
checks['audio_hal_mount_present'] = bool(new.lookup('/bin/audio_hal_mount'))
checks['audio_identity_present'] = bool(new.lookup('/lib/libannibale-audio-identity.dylib'))
checks['audiomxd_job_present'] = '/System/Library/LaunchDaemons/com.apple.audiomxd.plist' in cache2['LaunchDaemons']
checks['artwork_probe_present'] = bool(new.lookup('/bin/artwork_probe'))
print('checks', checks)
assert all(checks.values()), checks
info = {
    'ramdisk': str(out), 'bytes': out.stat().st_size,
    'sha256': hashlib.sha256(out.read_bytes()).hexdigest(),
    'source_ramdisk_sha256': hashlib.sha256(src_rd.read_bytes()).hexdigest(),
    'stub_sha256': hashlib.sha256(stub_dest.read_bytes()).hexdigest(),
    'stub_bytes': stub_dest.stat().st_size,
    'job_sha256': hashlib.sha256(plist_path.read_bytes()).hexdigest(),
    'job': job, 'checks': checks,
}
(WORK / 'ramdisk-sleepd.json').write_text(json.dumps(info, indent=2) + '\n')
print(json.dumps(info, indent=2))
