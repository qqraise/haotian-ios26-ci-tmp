#!/usr/bin/env python3
"""Populate the compiled CS35 firmware slot locally, preserving Mach-O layout.

No proprietary firmware or device calibration is required in the source/CI repo.
The output is a new unsigned development kernel; the source input is preserved.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

from inspect_firmware import FILES, inspect, require

CAPACITY = 98304
SIGNATURE = b'HCS35SLOTv1' + bytes(5)
STOCK_SHA256 = {
    'cs35l43-dsp1-spk-prot.wmfw': '4209102fce0221033b7a546f64c2c0ae97583ac8632a1b3034ff65830142032f',
    'T-cs35l43-dsp1-spk-prot.bin': '98633affa3cb39b1e9fae5cc079670699ef40df3b1078808736abb35620cf759',
    'B-cs35l43-dsp1-spk-prot.bin': 'd5f56764111292601270e524f69736cb1a4a32be4bda717e043e509c105decd4',
    'T-cs35l43-delta-music-spk-prot.bin': 'f7b08ec98f18bf616cc10a5bb01503bc9ed7f4a599db4c77cf8b7573416f39a9',
    'B-cs35l43-delta-music-spk-prot.bin': '6ee5fe523ed477e4897adb5d9720352fc54b0de295ab61ec5b4f448656693509',
}


def make_bundle(directory):
    report = inspect(directory)
    for name, expected in STOCK_SHA256.items():
        require(report['files'][name]['sha256'] == expected,
                f'{name}: different tuning/program; review the hardware profile before packaging')
    cal = (directory / 'crus_calr.bin').read_bytes()
    require(len(cal) == 8, 'factory calibration must contain T and B uint32 values')
    require(all(2793 <= v <= 22340 for v in struct.unpack('<II', cal)),
            'absent/implausible factory calibration')
    images = [(directory / name).read_bytes() for name in FILES] + [cal]
    data = bytearray(128)
    for index, image in enumerate(images):
        data.extend(bytes(-len(data) % 4))
        offset = len(data)
        data.extend(image)
        struct.pack_into('<IIII', data, 32 + index * 16, index + 1, offset,
                         len(image), zlib.crc32(image))
    require(len(data) <= CAPACITY, 'firmware bundle exceeds compiled reservation')
    data[:8] = b'HCS35FW1'
    struct.pack_into('<III', data, 8, len(data), 6, zlib.crc32(data[32:]))
    report['bundle_bytes'] = len(data)
    report['bundle_sha256'] = hashlib.sha256(data).hexdigest()
    report['calibration_sha256'] = hashlib.sha256(cal).hexdigest()
    return bytes(data).ljust(CAPACITY, b'\0'), report


def slot_offset(kernel):
    require(kernel[:8] == bytes.fromhex('cffaedfe0c000001'), 'expected ARM64 Mach-O kernel')
    require(kernel.count(SIGNATURE) == 1, 'expected one unpopulated CS35 firmware slot')
    found = kernel.index(SIGNATURE)
    require(found + CAPACITY <= len(kernel), 'truncated firmware slot')
    require(kernel[found:found + CAPACITY] == SIGNATURE + bytes(CAPACITY - len(SIGNATURE)),
            'slot is already populated or its padding differs')
    count, size = struct.unpack_from('<II', kernel, 16)
    require(32 + size <= len(kernel), 'truncated Mach-O commands')
    at = 32
    for _ in range(count):
        require(at + 8 <= 32 + size, 'invalid Mach-O command count')
        command, length = struct.unpack_from('<II', kernel, at)
        require(length >= 8 and length <= 32 + size - at, 'invalid Mach-O command length')
        if command == 0x19:
            require(length >= 72, 'invalid LC_SEGMENT_64')
            nsects = struct.unpack_from('<I', kernel, at + 64)[0]
            require(nsects <= (length - 72) // 80, 'truncated section headers')
            for i in range(nsects):
                section = at + 72 + 80 * i
                name = kernel[section:section + 16].rstrip(b'\0')
                size_in_section, file_offset = struct.unpack_from('<QI', kernel, section + 40)
                if name == b'__cs35fw':
                    require(file_offset == found and size_in_section == CAPACITY,
                            'CS35 reservation differs from Mach-O section')
                    require(file_offset + size_in_section <= len(kernel), 'section is not file-backed')
                    return found
        at += length
    raise ValueError('missing __cs35fw Mach-O section')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('firmware_directory', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    args = parser.parse_args()
    require(args.output.resolve() != args.kernel.resolve(), 'preserve the unpopulated input kernel')
    kernel = args.kernel.read_bytes()
    offset = slot_offset(kernel)
    blob, report = make_bundle(args.firmware_directory)
    output = kernel[:offset] + blob + kernel[offset + CAPACITY:]
    require(len(output) == len(kernel), 'Mach-O layout changed')
    report.update(source_kernel_sha256=hashlib.sha256(kernel).hexdigest(),
                  kernel_sha256=hashlib.sha256(output).hexdigest(), slot_offset=offset,
                  kernel_bytes=len(output), hardware_playback_verified=False)
    with args.output.open('xb') as stream:
        stream.write(output)
    args.manifest.write_text(json.dumps(report, indent=2) + '\n')
    print(f'Created {args.output}; SHA256 {report["kernel_sha256"]}')


if __name__ == '__main__':
    main()
