#!/usr/bin/env python3
"""Bind the cloud kernel to the checked, unchanged baseline root images."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument('kernel', type=Path)
ap.add_argument('checksum', type=Path)
ap.add_argument('--no-recording', action='store_true')
args = ap.parse_args()
manifest = json.loads((ROOT.parent / 'display-host-ab/input-manifest.json').read_text())
sha = lambda data: hashlib.sha256(data).hexdigest()
kernel = args.kernel.resolve()
data = kernel.read_bytes()
digest = sha(data)
assert args.checksum.read_text().split()[0] == digest, 'cloud kernel checksum mismatch'
assert data[:4] == bytes.fromhex('cffaedfe'), 'expected ARM64 Mach-O'
assert struct.unpack_from('<I', data, 4)[0] == 0x100000c, 'expected ARM64 CPU'
for marker in (b'HOST_MANUAL enabled', b'HOST_MANUAL present_window', b'fb_host_manual'):
    assert marker in data, f'missing experiment marker {marker!r}'
old = {entry['name']: entry for entry in manifest['entries']}
tokens = old['cmdline']['text'].split()
changes = {'rec_secs': '135', 'loader_return_after': '150', 'epoch': str(int(time.time())),
           'fb_rate_trace': '0'}
if args.no_recording:
    changes.update(rec_secs='0', rec_mb='0', rec_scanout='0')
tokens = [t.split('=')[0] + '=' + changes[t.split('=')[0]]
          if t.split('=')[0] in changes else t for t in tokens]
tokens += ['fb_host_ab=0', 'fb_host_manual=1']
assert len(tokens) == len({t.split('=')[0] for t in tokens}), 'duplicate argument key'
cmdline = ' '.join(tokens)
output = ROOT / ('fb-host-manual-lean.bin' if args.no_recording else 'fb-host-manual.bin')
command = [sys.executable, str(ROOT.parent / 'display-host-ab/source/mkpayload.py'), '-o', str(output),
           f'kernel={kernel}', f'ramdisk={ROOT.parent / "display-host-ab/payload-inputs/ramdisk"}',
           f'rdimage={ROOT.parent / "display-host-ab/payload-inputs/rdimage"}', '--memsize', '2ce000000',
           '--cmdline', cmdline, '--exact-cmd', cmdline, '--require', f'kernel={digest}']
for name in ('ramdisk', 'rdimage'):
    command += ['--require', f'{name}={old[name]["sha256"]}']
for token in ('fb_host_manual=1', 'fb_haotian=1', 'fb_mode=120', 'fb_flip=2',
              'root_apfs=ufs_dsu_system', 'dsu_ramvar=1', 'ufs_native=0',
              'fb_haotian_stock_pclk=1', 'loader_return_after=150'):
    command += ['--require-cmd', token]
for name in ('rdfile', 'rdres', 'checkpoint', 'physbase', 'usb', 'identity'):
    command += ['--forbid-entry', name]
subprocess.run(command, check=True)
payload = output.read_bytes()
magic, bodylen = struct.unpack_from('<II', payload)
assert magic == 0x50554e58 and bodylen == len(payload) - 8
assert len(payload) < 32 * 1024 * 1024, 'USB payload budget exceeded'
entries = {}
pos = 8
while True:
    name, size, reserved = struct.unpack_from('<16sII', payload, pos)
    pos += 24
    if not name.strip(b'\0'):
        assert size == reserved == 0 and pos == len(payload)
        break
    name = name.rstrip(b'\0').decode('ascii')
    assert name not in entries and reserved == 0
    blob = payload[pos:pos + size]
    entries[name] = {'bytes': size, 'sha256': sha(blob)}
    if name == 'kernel':
        assert blob == data
    elif name in ('ramdisk', 'rdimage', 'memsize'):
        assert sha(blob) == old[name]['sha256']
    elif name == 'cmdline':
        assert blob == cmdline.encode() + b'\0'
    pos += size + (-size % 16)
assert set(entries) == {'kernel', 'ramdisk', 'rdimage', 'cmdline', 'memsize'}
record = {'cloud_run': 49263132939, 'commit': 'e80e8ddf25f8f9deec395210dd2a4da26be06916',
          'payload': str(output), 'bytes': len(payload), 'sha256': sha(payload),
          'entries': entries, 'cmdline': cmdline,
          'loader_sha256': manifest['loader_sha256']}
(ROOT / 'payload-manifest.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
