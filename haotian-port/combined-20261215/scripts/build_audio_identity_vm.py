#!/usr/bin/env python3
"""Linux adaptation of build_audio_identity.py for the VM (clang-21 + iOS ld + ldid)."""
import argparse, hashlib, struct, subprocess, tempfile
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument('--source-dir', type=Path, required=True)
ap.add_argument('--output', type=Path, required=True)
ap.add_argument('--probe', action='store_true')
a = ap.parse_args()
assert not a.output.exists(), 'refusing to overwrite'
source = a.source_dir / ('artwork_probe.c' if a.probe else 'audio_identity.c')
CLANG = '/usr/bin/clang-21'
LD = '/home/tomid/haotian-tests/20261210-air-arm64e/toolchain/linux/iphone/bin/ld'
LDID = '/home/tomid/haotian-tests/20261210-air-arm64e/ldid'
with tempfile.TemporaryDirectory(prefix='audio-link-') as link_dir:
    Path(link_dir, 'libSystem.tbd').write_text('''--- !tapi-tbd
tbd-version: 4
targets: [ arm64e-ios ]
install-name: '/usr/lib/libSystem.B.dylib'
exports:
  - targets: [ arm64e-ios ]
    symbols: [ ___error, _printf, _memcpy, _strcmp, _strlen, _sysctl, _sysctlbyname, _getprogname ]
...
''')
    for library, install_name, symbols in (
        ('MobileGestalt', '/usr/lib/libMobileGestalt.dylib',
         '_MGCopyAnswer, _MGCopyMultipleAnswers, _MGGetStringAnswer, _MGGetProductType, _MGCopyAnswerWithError, _MGGetSInt32Answer'),
        ('AudioIdentityCF', '/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation',
         '_CFEqual, _CFStringCreateWithCString, _CFNumberCreate, _CFDataCreate, '
         '_CFGetTypeID, _CFDictionaryGetTypeID, _CFDictionaryCreateMutableCopy, '
         '_CFDictionarySetValue, _CFDictionaryGetValue, _CFStringGetCString, _CFRelease, '
         '_CFArrayCreate, _kCFTypeArrayCallBacks, _CFStringGetTypeID'),
        ('AudioIdentityIOKit', '/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit',
         '_IORegistryEntryFromPath, _IORegistryEntryCreateCFProperty, _IORegistryEntrySearchCFProperty'),
    ):
        Path(link_dir, 'lib' + library + '.tbd').write_text(
            '--- !tapi-tbd\ntbd-version: 4\ntargets: [ arm64e-ios ]\n'
            f"install-name: '{install_name}'\nexports:\n  - targets: [ arm64e-ios ]\n"
            f'    symbols: [ {symbols} ]\n...\n')
    cmd = [CLANG, '-target', 'arm64e-apple-ios26.0', '-Os',
        '-ffreestanding', '-fno-stack-protector', '-fno-builtin', '-nostdlib',
        '--ld-path=' + LD,
        *([] if a.probe else ['-dynamiclib', '-Wl,-install_name,/annibale/lib/libannibale-audio-identity.dylib']),
        '-L' + link_dir, '-lSystem', '-lMobileGestalt', '-lAudioIdentityCF', '-lAudioIdentityIOKit',
        '-Wall', '-Wextra', '-Werror', '-Wno-incompatible-sysroot',
        str(source), '-o', str(a.output)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    print(p.stdout + p.stderr)
    assert p.returncode == 0
data = a.output.read_bytes()
assert struct.unpack_from('<I', data)[0] == 0xfeedfacf
assert struct.unpack_from('<I', data, 8)[0] & 0xffffff == 2, 'requires arm64e'
subprocess.run([LDID, '-S', str(a.output)], check=True)
print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output, len(data))
