#!/usr/bin/env python3
"""Build the modified helper init (persistence fallback + boot marker) and package the RAM disk.

Expects a helper source tree with:
  --helper-src/init.c          (unchanged helper-04 init.c; includes init_mount.inc)
  --helper-src/init_mount.inc  (haotian-port/persist-var/helper/init_mount.inc)
  --helper-src/init_weights.inc
  --helper-src/helper/...      (the helper root tree from helper-04/helper)
The local cross toolchain paths below are the ones used on the build VM; override with --clang/--ld/--ldid.
"""
import argparse, hashlib, json, pathlib, subprocess, sys

ap = argparse.ArgumentParser()
ap.add_argument('--helper-src', type=pathlib.Path, required=True)
ap.add_argument('--userland', type=pathlib.Path, default=pathlib.Path('/home/tomid/userland/userland'))
ap.add_argument('--mkapfs', type=pathlib.Path, default=pathlib.Path('/home/tomid/userland/tools/apfs/mkapfs.py'))
ap.add_argument('--clang', default='/usr/bin/clang-21')
ap.add_argument('--ld', default='/home/tomid/haotian-tests/20261210-air-arm64e/toolchain/linux/iphone/bin/ld')
ap.add_argument('--ldid', default='/home/tomid/haotian-tests/20261210-air-arm64e/ldid')
ap.add_argument('--output', type=pathlib.Path, required=True)
a = ap.parse_args()

src = a.helper_src.resolve()
helper = src / 'helper'
program = helper / 'sbin/init'
cmd = [
    a.clang, '-target', 'arm64-apple-ios16.5', '--ld-path=' + a.ld,
    '-Qunused-arguments', '-Os', '-static', '-nostdlib', '-ffreestanding',
    '-fno-stack-protector', '-fno-builtin', '-Wall', '-Wextra', '-Werror',
    '-I' + str(a.userland / 'libmini'),
    '-Wl,-e,_start', '-Wl,-pagezero_size,0x100000000',
    '-o', str(program), str(src / 'init.c'),
    str(a.userland / 'obj/mini.o'), str(a.userland / 'obj/start.o'),
]
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
subprocess.run([a.ldid, '-S', '-Cadhoc', str(program)], check=True)
program.chmod(0o755)
if a.output.exists():
    a.output.unlink()
subprocess.run([sys.executable, str(a.mkapfs), '-z', '--plain', 'fw', '-o', str(a.output),
                'annibale=' + str(helper)], check=True)
sys.path.insert(0, str(a.mkapfs.parent))
from apfs_reader import Container
c = Container(str(a.output))
v = c.volumes()[0]
hit = v.lookup('/sbin/init')
assert hit and (v.inode(hit[0]).mode & 0o111)
blob = v.inode(hit[0]).contents()
assert b'PERSIST-MARKER' in blob and b'DATA-VOLUME-MODE' in blob and b'PERSISTENT VAR UNAVAILABLE' in blob
c.close()
print(json.dumps({
    'image': str(a.output), 'bytes': a.output.stat().st_size,
    'sha256': hashlib.sha256(a.output.read_bytes()).hexdigest(),
    'init_sha256': hashlib.sha256(program.read_bytes()).hexdigest(),
    'init_bytes': program.stat().st_size,
}, indent=2))
