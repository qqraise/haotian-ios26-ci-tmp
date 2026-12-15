"""Rebuild this test's local RAM image and verify every original file survives."""
import hashlib
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

p = argparse.ArgumentParser()
p.add_argument('--name', default='audio-services-v2')
p.add_argument('--mount-helper', type=Path)
p.add_argument('--audio-log', action='store_true')
p.add_argument('--audio-identity', type=Path)
p.add_argument('--artwork-probe', type=Path)
a = p.parse_args()
assert a.name.replace('-', '').isalnum()

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[1]
sys.path.insert(0, '/private/tmp/haotian-combined/to-mid-haotian-ios26-port-75c5285/tools')
from apfs_reader import Container
spec = importlib.util.spec_from_file_location('jobs', WORK / 'haotian-port/audio/restore_audio_jobs.py')
jobs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jobs)

source = ROOT.parent / 'host-trigger-ab/payload-inputs/ramdisk'
volume = Container(str(source)).volumes()[0]
tree = ROOT / (a.name + '-tree')
tree.mkdir(exist_ok=False)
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
record = jobs.restore(ROOT / 'stock-ios-jobs', tree / 'LaunchDaemons', a.audio_log)
jobs.update_cache(tree / 'xpc/launchd.plist', tree / 'LaunchDaemons', record)
(tree / 'hal').mkdir()
(tree / 'hal/AnnibaleAudio.driver').symlink_to('/annibale/lib/AnnibaleAudio.driver')
helper = a.mount_helper or ROOT / 'audio_hal_mount'
assert helper.is_file()
subprocess.run(['codesign', '--verify', str(helper)], check=True)
(tree / 'bin/audio_hal_mount').write_bytes(helper.read_bytes())
(tree / 'bin/audio_hal_mount').chmod(0o755)
boot_rc = tree / 'etc/rc'
boot_text = boot_rc.read_text()
assert boot_text.count('exec /sbin/launchd.ios') == 1
boot_rc.write_text(boot_text.replace('exec /sbin/launchd.ios',
    'exec /annibale/bin/audio_hal_mount'))
rc = tree / 'etc/rc.jobs'
rc.write_text(rc.read_text() + '\n/annibale/bin/mg_test ProductType HWModelStr marketing-name AcousticID MGGetProductType ArtworkTraits oPeik/9e8lQWMszEjbPzng\n# One system lock sound through AudioToolbox; no microphone access.\n'
              '/annibale/bin/sound_test --deadline 100 wait 15 activate route level 0.125 tone 0.6 wait 25 route tone 0.6 wait 2 system 1100\n')
if a.audio_identity:
    subprocess.run(['codesign', '--verify', str(a.audio_identity)], check=True)
    (tree / 'lib/libannibale-audio-identity.dylib').write_bytes(a.audio_identity.read_bytes())
    (tree / 'lib/libannibale-audio-identity.dylib').chmod(0o755)
    injection = tree / 'etc/inject.conf'
    injection.write_text(injection.read_text() + '\n/annibale/lib/libannibale-audio-identity.dylib audiomxd mg_test Preferences artwork_probe\n')
if a.artwork_probe:
    assert a.audio_identity
    subprocess.run(['codesign', '--verify', str(a.artwork_probe)], check=True)
    (tree / 'bin/artwork_probe').write_bytes(a.artwork_probe.read_bytes())
    (tree / 'bin/artwork_probe').chmod(0o755)
    rc.write_text(rc.read_text().replace('/annibale/bin/sound_test ',
        '/annibale/bin/artwork_probe\n/annibale/bin/sound_test ', 1))
mf = ROOT / (a.name + '-manifest.tsv')
mf.write_text('\n'.join(manifest) + '\n')
output = ROOT / ('ramdisk-' + a.name + '.apfs')
assert not output.exists()
subprocess.run([sys.executable, str(ROOT / 'source/mkapfs.py'), '-z', '--plain', 'fw',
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
if a.audio_identity:
    hit = rebuilt.lookup('/lib/libannibale-audio-identity.dylib')
    assert hit and rebuilt.inode(hit[0]).contents() == a.audio_identity.read_bytes()
    hit = rebuilt.lookup('/etc/inject.conf')
    assert rebuilt.inode(hit[0]).contents() == (tree / 'etc/inject.conf').read_bytes()
result = {'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
          'ramdisk': str(output), 'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
          'original_entries_verified': len(original), 'audio_jobs': record,
          'stock_build': '23G90', 'microphone_recording': False,
          'launchd_cache_updated': True, 'hal_restricted_before_launchd': True,
          'mount_helper_sha256': hashlib.sha256(helper.read_bytes()).hexdigest()}
if a.audio_identity:
    result['audio_identity'] = {'product': 'iPhone16,2', 'board': 'D84AP',
        'mg_product_type': '0xaf4ede83',
        'processes': ['audiomxd', 'mg_test', 'Preferences', 'artwork_probe'],
        'audio_acoustic_id': 8023,
        'sha256': hashlib.sha256(a.audio_identity.read_bytes()).hexdigest()}
(ROOT / (a.name + '.json')).write_text(json.dumps(result, indent=2) + '\n')
(ROOT / 'audio-ramdisk.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
