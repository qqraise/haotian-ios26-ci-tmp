#!/usr/bin/env python3
"""Compile and ad-hoc sign the arm64 sleepd XPC stub on the build VM.

Requires clang-21 with the iOS ld64 toolchain and ldid. On iOS 26 the XPC C API
lives in /usr/lib/libSystem.B.dylib (there is no /usr/lib/libxpc.dylib in the
dyld shared cache); src/libSystem.tbd declares the symbols used by the stub.
A dynamic executable must keep an LC_UUID, so do not pass -Wl,-no_uuid.
"""
import argparse, hashlib, pathlib, subprocess

ap = argparse.ArgumentParser()
ap.add_argument('--source', type=pathlib.Path,
                default=pathlib.Path(__file__).resolve().parent.parent / 'src' / 'sleepd_stub.c')
ap.add_argument('--tbd-dir', type=pathlib.Path,
                default=pathlib.Path(__file__).resolve().parent.parent / 'src')
ap.add_argument('--output', type=pathlib.Path, required=True)
ap.add_argument('--clang', default='/usr/bin/clang-21')
ap.add_argument('--ld', default='/home/tomid/haotian-tests/20261210-air-arm64e/toolchain/linux/iphone/bin/ld')
ap.add_argument('--ldid', default='/home/tomid/haotian-tests/20261210-air-arm64e/ldid')
a = ap.parse_args()
assert not a.output.exists(), 'refusing to overwrite ' + str(a.output)
cmd = [a.clang, '-target', 'arm64-apple-ios26.0', '-Os', '-ffreestanding',
       '-fno-stack-protector', '-fno-builtin', '-fblocks', '-nostdlib',
       '--ld-path=' + a.ld, '-Wl,-e,__start', '-L' + str(a.tbd_dir),
       str(a.source), '-lSystem', '-o', str(a.output)]
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
subprocess.run([a.ldid, '-S', '-Cadhoc', str(a.output)], check=True)
data = a.output.read_bytes()
assert data[:4] == b'\xcf\xfa\xed\xfe', 'not a Mach-O 64-bit binary'
# LC_UUID is required by dyld for dynamic executables; LC_LOAD_DYLIB must only name libSystem
import struct
ncmds = struct.unpack_from('<I', data, 16)[0]
off, dylibs, has_uuid = 32, [], False
for _ in range(ncmds):
    cmd_id, size = struct.unpack_from('<II', data, off)
    if cmd_id == 0x1b:
        has_uuid = True
    if cmd_id == 0x0c:
        noff = struct.unpack_from('<I', data, off + 8)[0]
        dylibs.append(data[off + noff:off + size].split(b'\0')[0].decode())
    off += size
assert has_uuid, 'missing LC_UUID'
assert dylibs == ['/usr/lib/libSystem.B.dylib'], dylibs
print(hashlib.sha256(data).hexdigest(), a.output, len(data))
