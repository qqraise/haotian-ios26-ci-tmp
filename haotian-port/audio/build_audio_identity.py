#!/usr/bin/env python3
"""Build the process-local routing identity shim without redistributing Apple SDKs."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--output', required=True, type=Path)
p.add_argument('--probe', action='store_true')
a = p.parse_args()
assert not a.output.exists(), 'refusing to overwrite an artifact'
source = Path(__file__).with_name('artwork_probe.c' if a.probe else 'audio_identity.c')
with tempfile.TemporaryDirectory(prefix='haotian-audio-link-') as link_dir:
    # Link-time interface only, authored here; no library code is copied.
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
    subprocess.run(['xcrun', 'clang', '-target', 'arm64e-apple-ios26.0', '-Os',
        '-ffreestanding', '-fno-stack-protector', '-fno-builtin', '-nostdlib',
        *([] if a.probe else ['-dynamiclib', '-Wl,-install_name,/annibale/lib/libannibale-audio-identity.dylib']),
        '-L' + link_dir, '-lSystem', '-lMobileGestalt', '-lAudioIdentityCF', '-lAudioIdentityIOKit',
        '-Wall', '-Wextra', '-Werror', '-Wno-incompatible-sysroot',
        str(source), '-o', str(a.output)], check=True)
data = a.output.read_bytes()
assert struct.unpack_from('<I', data)[0] == 0xfeedfacf
assert struct.unpack_from('<I', data, 8)[0] & 0xffffff == 2, 'requires arm64e'
subprocess.run(['codesign', '--force', '--sign', '-', '--timestamp=none', str(a.output)], check=True)
subprocess.run(['codesign', '--verify', str(a.output)], check=True)
print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output)
