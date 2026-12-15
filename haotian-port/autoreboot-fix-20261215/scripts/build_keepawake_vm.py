#!/usr/bin/env python3
"""Compile keepawake.m into an arm64e iOS dylib on the Linux build VM (clang-21 + ld64 + ldid)."""
import hashlib, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1])
out = Path(sys.argv[2])
CLANG = '/usr/bin/clang-21'
LD = '/home/tomid/haotian-tests/20261210-air-arm64e/toolchain/linux/iphone/bin/ld'
LDID = '/home/tomid/haotian-tests/20261210-air-arm64e/ldid'

SYSTEM = '''--- !tapi-tbd
tbd-version: 4
targets: [ arm64e-ios ]
install-name: '/usr/lib/libSystem.B.dylib'
exports:
  - targets: [ arm64e-ios ]
    symbols: [ _getprogname, _strcmp ]
...
'''
OBJC = '''--- !tapi-tbd
tbd-version: 4
targets: [ arm64e-ios ]
install-name: '/usr/lib/libobjc.A.dylib'
exports:
  - targets: [ arm64e-ios ]
    symbols: [ _objc_getClass, _sel_registerName, _objc_msgSend, __objc_empty_cache, _objc_autoreleasePoolPush, _objc_autoreleasePoolPop, _objc_alloc ]
...
'''
DISPATCH = '''--- !tapi-tbd
tbd-version: 4
targets: [ arm64e-ios ]
install-name: '/usr/lib/libdispatch.dylib'
exports:
  - targets: [ arm64e-ios ]
    symbols: [ _dispatch_get_main_queue, _dispatch_time, _dispatch_after_f ]
...
'''
CF = '''--- !tapi-tbd
tbd-version: 4
targets: [ arm64e-ios ]
install-name: '/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation'
exports:
  - targets: [ arm64e-ios ]
    symbols: [ _CFStringCreateWithCString, _CFRelease ]
...
'''
with tempfile.TemporaryDirectory(prefix='keepawake-') as td:
    d = Path(td)
    (d / 'libSystem.tbd').write_text(SYSTEM)
    (d / 'libobjc.tbd').write_text(OBJC)
    (d / 'libCoreFoundation.tbd').write_text(CF)
    (d / 'libdispatch.tbd').write_text(DISPATCH)
    cmd = [CLANG, '-target', 'arm64e-apple-ios26.0', '-Os', '-fno-stack-protector', '-nostdlib',
           '-dynamiclib', '-Wl,-install_name,/annibale/lib/libannibale-keepawake.dylib',
           '--ld-path=' + LD, '-L' + td, '-lSystem', '-lobjc', '-lCoreFoundation', '-ldispatch',
           '-Wno-objc-method-access', '-Wno-objc-root-class', '-Wall', '-Wextra',
           str(src), '-o', str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    print(p.stdout + p.stderr)
    if p.returncode != 0:
        sys.exit(p.returncode)
subprocess.run([LDID, '-S', '-Cadhoc', str(out)], check=True)
data = out.read_bytes()
print('size', len(data), 'sha256', hashlib.sha256(data).hexdigest())
