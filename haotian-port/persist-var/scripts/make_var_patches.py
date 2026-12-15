#!/usr/bin/env python3
"""Split an empty APFS var image (2 GiB) into its nonzero 4 KiB block runs.

The output files are fed to `fastboot -s xnuloader stage FILE` after
`fastboot -s xnuloader oem dsu varpatch OFFSET` (see provision_var.py).
"""
import argparse, hashlib, json
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument('--image', type=Path, required=True)
ap.add_argument('--out-dir', type=Path, required=True)
ap.add_argument('--block-size', type=int, default=4096)
ap.add_argument('--skip-sha256', action='store_true')
a = ap.parse_args()

a.out_dir.mkdir(parents=True, exist_ok=True)
bs = a.block_size
runs = []
start = prev = None
with open(a.image, 'rb') as f:
    i = 0
    while True:
        b = f.read(bs)
        if not b:
            break
        if any(b):
            if start is None:
                start = i
            prev = i
        elif start is not None:
            runs.append((start, prev + 1))
            start = prev = None
        i += 1
if start is not None:
    runs.append((start, prev + 1))
patches = []
with open(a.image, 'rb') as f:
    for n, (lo, hi) in enumerate(runs):
        f.seek(lo * bs)
        data = f.read((hi - lo) * bs)
        name = 'varpatch-%02d-%x-%x.bin' % (n, lo * bs, len(data))
        (a.out_dir / name).write_bytes(data)
        patches.append({'offset': lo * bs, 'length': len(data), 'file': name,
                        'sha256': hashlib.sha256(data).hexdigest()})
manifest = {
    'container_blocks': i, 'container_bytes': i * bs,
    'source_sha256': None if a.skip_sha256 else hashlib.sha256(a.image.read_bytes()).hexdigest(),
    'patches': patches,
}
(a.out_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print('blocks=%d runs=%d bytes=%d' % (i, len(runs), sum(p['length'] for p in patches)))
print(json.dumps(manifest, indent=2))
