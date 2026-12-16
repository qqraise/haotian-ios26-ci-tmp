#!/usr/bin/env python3
"""Repack the verified haotian DSU-demand boot image with a rebuilt loader-phone.efi.

Only the appended XNUP loader entry changes; BootShim/FD (kernel prefix), DTB (kernel tail),
ramdisk and second areas are preserved and checked.
"""
import argparse, hashlib, json, struct, zlib
from pathlib import Path

REF_SHA = 'a179e659bd9f149a056d2bd6a168f6b896aa9717c412aa9cfd0cc292599b710f'

ap = argparse.ArgumentParser()
ap.add_argument('--reference', type=Path, required=True, help='Mu-haotian-dsu.img (SHA256 %s)' % REF_SHA[:16])
ap.add_argument('--reference-sha256', default=REF_SHA, help='explicitly pinned reference image SHA256')
ap.add_argument('--loader', type=Path, required=True, help='loader-phone.efi (dsu-persist-01)')
ap.add_argument('--loader-version', default='dsu-persist-01', help='version recorded in the manifest')
ap.add_argument('--output', type=Path, required=True)
ap.add_argument('--manifest', type=Path)
a = ap.parse_args()

ref = a.reference.read_bytes()
if len(a.reference_sha256) != 64 or any(c not in '0123456789abcdef' for c in a.reference_sha256):
    raise SystemExit('reference SHA256 must be 64 lowercase hexadecimal characters')
if hashlib.sha256(ref).hexdigest() != a.reference_sha256:
    raise SystemExit('reference boot image does not match the verified SHA256')
page = struct.unpack_from('<I', ref, 36)[0]
ks = struct.unpack_from('<I', ref, 8)[0]
assert struct.unpack_from('<I', ref, 40)[0] == 1
rs = struct.unpack_from('<I', ref, 16)[0]
ss = struct.unpack_from('<I', ref, 24)[0]
rpos = page + ((ks + page - 1) // page) * page
spos = rpos + ((rs + page - 1) // page) * page
ramdisk = ref[rpos:rpos + rs]
second = ref[spos:spos + ss]
sha1 = hashlib.sha1()
for section in (ref[page:page + ks], ramdisk, second, b''):
    sha1.update(section)
    sha1.update(struct.pack('<I', len(section)))
assert ref[576:608] == sha1.digest() + bytes(12), 'reference v1 image id mismatch'
stream = zlib.decompressobj(31)
raw = stream.decompress(ref[page:page + ks])
tail = stream.unused_data
at = raw.find(b'XNUP')
assert at > 0
efi = a.loader.read_bytes()
body = struct.pack('<16sII', b'loader.efi', len(efi), 0) + efi + bytes(-len(efi) % 16) + bytes(24)
payload = b'XNUP' + struct.pack('<I', len(body)) + body
packer = zlib.compressobj(9, zlib.DEFLATED, 31, 8)
kernel = packer.compress(raw[:at] + payload) + packer.flush() + tail
header = bytearray(ref[:page])
struct.pack_into('<I', header, 8, len(kernel))
h1 = hashlib.sha1()
for section in (kernel, ramdisk, second, b''):
    h1.update(section)
    h1.update(struct.pack('<I', len(section)))
header[576:608] = h1.digest() + bytes(12)
image = bytes(header) + kernel + bytes(-len(kernel) % page)
for section in (ramdisk, second):
    image += section + bytes(-len(section) % page)
check = zlib.decompressobj(31).decompress(image[page:page + len(kernel)])
assert check[:at] == raw[:at] and check[at:] == payload
a.output.write_bytes(image)
manifest = {
    'image': a.output.name, 'bytes': len(image),
    'sha256': hashlib.sha256(image).hexdigest(),
    'loader_bytes': len(efi), 'loader_sha256': hashlib.sha256(efi).hexdigest(),
    'loader_version': a.loader_version,
    'reference_sha256': a.reference_sha256,
    'firmware_prefix_sha256': hashlib.sha256(raw[:at]).hexdigest(),
    'dtb_sha256': hashlib.sha256(tail).hexdigest(),
}
if a.manifest:
    a.manifest.write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps(manifest, indent=2))
