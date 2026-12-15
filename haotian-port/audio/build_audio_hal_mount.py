#!/usr/bin/env python3
"""Build the small read-only HAL mount helper on macOS without iOS SDK libraries."""
import argparse
import hashlib
from pathlib import Path
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
assert not a.output.exists(), 'refusing to overwrite a build artifact'
source = Path(__file__).resolve().with_name('audio_hal_mount.c')
subprocess.run(['xcrun', 'clang', '-target', 'arm64-apple-ios26.0', '-Os',
    '-ffreestanding', '-fno-stack-protector', '-fno-builtin', '-nostdlib',
    '-Wl,-static', '-Wl,-e,__start', '-Wl,-no_uuid', str(source), '-o', str(a.output)], check=True)
subprocess.run(['codesign', '--force', '--sign', '-', '--timestamp=none', str(a.output)], check=True)
subprocess.run(['codesign', '--verify', '--verbose', str(a.output)], check=True)
print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output)
