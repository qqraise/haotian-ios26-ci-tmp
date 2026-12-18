#!/usr/bin/env python3
"""Provision the empty APFS data volume into the DSU userdata_gsi slot through the dsu-persist loader.

The loader must already be booted with the --loader-version loader and
`oem dsu demand <pinned-metadata-fingerprint>` bound. Only userdata_gsi extents are written.
"""
import argparse, hashlib, json, pathlib, subprocess, sys

ap = argparse.ArgumentParser()
ap.add_argument('--fastboot', default='fastboot')
ap.add_argument('--serial', default='xnuloader')
ap.add_argument('--patches-dir', type=pathlib.Path, required=True)
ap.add_argument('--zero', action='store_true', help='zero all userdata_gsi blocks first')
ap.add_argument('--loader-version', default='dsu-persist-02', help='required version-bootloader')
ap.add_argument('--no-verify', action='store_true', help='skip independent oem dsu varread readback')
a = ap.parse_args()

def fb(*words, timeout=30):
    argv = [a.fastboot, '-s', a.serial, *map(str, words)]
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, errors='replace')
    out = (p.stdout or '') + (p.stderr or '')
    print('$', ' '.join(argv), '->', p.returncode, out.strip().splitlines()[:1])
    if p.returncode != 0 or 'FAIL' in out:
        raise SystemExit('fastboot command failed: ' + out[-500:])
    return out

vb = fb('getvar', 'version-bootloader')
assert a.loader_version in vb, 'not the %s loader: %s' % (a.loader_version, vb)
man = json.loads((a.patches_dir / 'manifest.json').read_text())
if a.zero:
    fb('oem', 'dsu', 'varzero', timeout=300)
for item in man['patches']:
    path = a.patches_dir / item['file']
    data = path.read_bytes()
    assert len(data) == item['length'] and hashlib.sha256(data).hexdigest() == item['sha256'], path
    fb('oem', 'dsu', 'varpatch', format(item['offset'], 'x'))
    fb('stage', path, timeout=120)
if not a.no_verify:
    for item in man['patches']:
        fb('oem', 'dsu', 'varread', format(item['offset'], 'x'), format(item['length'], 'x'))
        out = a.patches_dir / (item['file'] + '.readback')
        fb('get_staged', out, timeout=60)
        got = hashlib.sha256(out.read_bytes()).hexdigest()
        assert got == item['sha256'], (item['file'], got, item['sha256'])
        out.unlink()
print('provisioned and verified %d userdata_gsi patches' % len(man['patches']))
