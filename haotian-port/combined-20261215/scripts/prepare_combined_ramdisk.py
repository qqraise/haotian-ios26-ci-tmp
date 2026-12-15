#!/usr/bin/env python3
"""Build the combined persistence + audio-services RAM disk from the verified persistence RAM disk."""
import hashlib, json, os, pathlib, subprocess, sys

ROOT = pathlib.Path('/home/tomid/haotian-tests/20261215-combined')
WORK = ROOT.parent
sys.path.insert(0, '/home/tomid/userland/tools/apfs')
from apfs_reader import Container
import importlib.util
spec = importlib.util.spec_from_file_location('jobs', ROOT / 'audio/restore_audio_jobs.py')
jobs = importlib.util.module_from_spec(spec); spec.loader.exec_module(jobs)

source = WORK / '20261215-persist/ramdisk-persist.apfs'
tree = ROOT / 'combined-tree'
if tree.exists():
    raise SystemExit('refusing to overwrite ' + str(tree))
tree.mkdir(parents=True)
volume = Container(str(source)).volumes()[0]
manifest = []
original = {}

def extract(oid, prefix=''):
    for name, child, kind in volume.dir_entries(oid):
        path = prefix + '/' + name
        inode = volume.inode(child)
        output = tree / path.lstrip('/')
        manifest.append(f'{inode.mode:o}\t{inode.owner}\t{inode.group}\t{path.lstrip("/")}')
        original[path] = (kind, inode.mode, inode.owner, inode.group)
        if kind == 4:
            output.mkdir()
            extract(child, path)
        elif kind == 10:
            target = os.fsdecode(inode.symlink_target_bytes())
            output.symlink_to(target)
            manifest[-1] += '\t' + target
        else:
            assert kind == 8, (path, kind)
            output.write_bytes(inode.contents())
            output.chmod(inode.mode & 0o7777)

extract(volume.lookup('/')[0])
print('extracted entries', len(original))
record = jobs.restore(ROOT / 'stock-ios-jobs', tree / 'LaunchDaemons', False)
jobs.update_cache(tree / 'xpc/launchd.plist', tree / 'LaunchDaemons', record)
(tree / 'hal').mkdir()
(tree / 'hal/AnnibaleAudio.driver').symlink_to('/annibale/lib/AnnibaleAudio.driver')
helper_bin = ROOT / 'audio/audio_hal_mount'
tree.joinpath('bin/audio_hal_mount').write_bytes(helper_bin.read_bytes())
tree.joinpath('bin/audio_hal_mount').chmod(0o755)
boot_rc = tree / 'etc/rc'
boot_text = boot_rc.read_text()
assert boot_text.count('exec /sbin/launchd.ios') == 1
boot_rc.write_text(boot_text.replace('exec /sbin/launchd.ios', 'exec /annibale/bin/audio_hal_mount'))
rc = tree / 'etc/rc.jobs'
rc.write_text(rc.read_text() + '\n/annibale/bin/mg_test ProductType HWModelStr marketing-name AcousticID MGGetProductType ArtworkTraits oPeik/9e8lQWMszEjbPzng\n# One system lock sound through AudioToolbox; no microphone access.\n'
              '/annibale/bin/sound_test --deadline 100 wait 15 activate route level 0.125 tone 0.6 wait 25 route tone 0.6 wait 2 system 1100\n')
identity = ROOT / 'audio/libannibale-audio-identity.dylib'
tree.joinpath('lib/libannibale-audio-identity.dylib').write_bytes(identity.read_bytes())
tree.joinpath('lib/libannibale-audio-identity.dylib').chmod(0o755)
injection = tree / 'etc/inject.conf'
injection.write_text(injection.read_text() + '\n/annibale/lib/libannibale-audio-identity.dylib audiomxd mg_test Preferences artwork_probe\n')
probe = ROOT / 'audio/artwork_probe'
tree.joinpath('bin/artwork_probe').write_bytes(probe.read_bytes())
tree.joinpath('bin/artwork_probe').chmod(0o755)
rc.write_text(rc.read_text().replace('/annibale/bin/sound_test ', '/annibale/bin/artwork_probe\n/annibale/bin/sound_test ', 1))

mf = ROOT / 'combined-manifest.tsv'
mf.write_text('\n'.join(manifest) + '\n')
output = ROOT / 'ramdisk-combined.apfs'
if output.exists():
    output.unlink()
subprocess.run([sys.executable, '/home/tomid/userland/tools/apfs/mkapfs.py', '-z', '--plain', 'fw',
                '-o', str(output), 'annibale=' + str(tree) + ',manifest=' + str(mf)], check=True)
rebuilt = Container(str(output)).volumes()[0]
for path, expected in original.items():
    hit = rebuilt.lookup(path)
    assert hit and hit[1] == expected[0], path
    inode = rebuilt.inode(hit[0])
    assert (inode.mode, inode.owner, inode.group) == expected[1:], path
    if expected[0] == 8 and path not in ('/etc/rc', '/etc/rc.jobs', '/xpc/launchd.plist', '/etc/inject.conf'):
        old = volume.inode(volume.lookup(path)[0]).contents()
        assert inode.contents() == old, path
    if expected[0] == 10:
        assert inode.symlink_target_bytes() == volume.inode(volume.lookup(path)[0]).symlink_target_bytes(), path
for item in record:
    hit = rebuilt.lookup('/LaunchDaemons/' + item['label'] + '.plist')
    assert hit and hashlib.sha256(rebuilt.inode(hit[0]).contents()).hexdigest() == item['sha256']
init = rebuilt.lookup('/sbin/init')
assert init and (rebuilt.inode(init[0]).mode & 0o111)
blob = rebuilt.inode(init[0]).contents()
assert b'PERSIST-MARKER' in blob and b'DATA-VOLUME-MODE' in blob, 'persistence init missing'
for p, src in [('/bin/audio_hal_mount', helper_bin), ('/lib/libannibale-audio-identity.dylib', identity), ('/bin/artwork_probe', probe)]:
    hit = rebuilt.lookup(p)
    assert hit and rebuilt.inode(hit[0]).contents() == src.read_bytes(), p
res = {
    'source_ramdisk_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
    'ramdisk': str(output), 'bytes': output.stat().st_size,
    'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
    'original_entries_verified': len(original),
    'audio_jobs': record,
    'stock_build': '23G90',
    'launchd_cache_updated': True,
    'hal_restricted_before_launchd': True,
    'persistence_init': True,
    'mount_helper_sha256': hashlib.sha256(helper_bin.read_bytes()).hexdigest(),
    'audio_identity_sha256': hashlib.sha256(identity.read_bytes()).hexdigest(),
    'artwork_probe_sha256': hashlib.sha256(probe.read_bytes()).hexdigest(),
    'microphone_recording': False,
}
(ROOT / 'audio-ramdisk.json').write_text(json.dumps(res, indent=2) + '\n')
print(json.dumps(res, indent=2))
