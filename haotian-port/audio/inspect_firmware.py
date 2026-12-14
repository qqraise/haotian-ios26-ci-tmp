#!/usr/bin/env python3
"""Validate the stock haotian HALO bundle without programming either amplifier.

Format reference: MiCode/vendor_qcom_opensource_audio-kernel, commit
d2ddef03a379bc82c7bcd08481e29e08bbff80eb, cs35l43/{wmfw.h,wm_adsp.c}.
The manifest is preparation for a loader, not evidence of firmware execution.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct


FILES = (
    'cs35l43-dsp1-spk-prot.wmfw',
    'T-cs35l43-dsp1-spk-prot.bin', 'B-cs35l43-dsp1-spk-prot.bin',
    'T-cs35l43-delta-music-spk-prot.bin',
    'B-cs35l43-delta-music-spk-prot.bin',
)
# type: base, exclusive limit, address stride in bytes per DSP word
MEMORY = {
    5: (0x2800000, 0x2808000, 4),
    6: (0x3400000, 0x3402000, 4),
    0x10: (0x3800000, 0x3804fec, 5),
    0x11: (0x2000000, 0x2006000, 3),
    0x12: (0x2c00000, 0x2c017f4, 3),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def firmware(data):
    require(len(data) >= 40 and data[:4] == b'WMFW', 'invalid WMFW header')
    size, revision, core, version = struct.unpack_from('<IHBB', data, 4)
    require((size, core, version) == (40, 4, 3), 'expected HALO WMFW v3, 40-byte header')
    regions = Counter()
    pos = size
    writes = []
    while pos < len(data):
        require(len(data) - pos >= 8, 'truncated WMFW region header')
        encoded, length = struct.unpack_from('<II', data, pos)
        kind, offset = encoded >> 24, encoded & 0xffffff
        require(length <= len(data) - pos - 8, 'truncated WMFW region data')
        if kind in MEMORY:
            base, limit, stride = MEMORY[kind]
            address = base + offset * stride
            if kind in (0x11, 0x12):
                address &= ~3
            require(length > 0 and length % 4 == 0 and address % 4 == 0,
                    'unaligned/empty WMFW memory write')
            require(base <= address < limit and length <= limit - address,
                    'WMFW memory write exceeds CS35L43 memory window')
            writes.append({'type': kind, 'address': address, 'bytes': length})
        else:
            require(kind in (0xf2, 0xfe, 0xff), 'unsupported WMFW region type')
        regions[kind] += 1
        pos += 8 + length
    require(regions[0x10] and regions[0x11] and regions[0xf2],
            'incomplete HALO program, X memory or algorithm metadata')
    return {'format': 'WMFW', 'core': core, 'version': version,
            'revision': revision, 'regions': dict(regions), 'memory_writes': writes}


def coefficients(data):
    require(len(data) >= 16 and data[:4] == b'WMDR', 'invalid WMDR header')
    size = struct.unpack_from('<I', data, 4)[0]
    revision = struct.unpack_from('>I', data, 8)[0] & 0xff
    core = struct.unpack_from('>I', data, 12)[0] & 0xff
    version = struct.unpack_from('<I', data, 8)[0] & 0xffffff
    require(16 <= size <= len(data) and size % 4 == 0, 'invalid WMDR header length')
    require(revision == 1 and core == 4, 'expected HALO WMDR revision 1')
    kinds = Counter()
    algorithms = set()
    pos = size
    while pos < len(data):
        require(len(data) - pos >= 20, 'truncated WMDR block header')
        offset, kind, algorithm, block_version, rate, length = struct.unpack_from('<HHIIII', data, pos)
        require(length <= len(data) - pos - 20, 'truncated WMDR block data')
        end = pos + ((20 + length + 3) & ~3)
        require(end <= len(data), 'missing WMDR padding')
        if kind in MEMORY:
            require(length > 0 and offset % 4 == 0 and length % 4 == 0,
                    'unaligned/empty WMDR memory write')
            require(algorithm != 0, 'missing coefficient algorithm ID')
            algorithms.add(algorithm)
        else:
            require(kind in (0xfc00, 0xfe00, 0xff00), 'unsupported WMDR block type')
        kinds[kind] += 1
        pos = end
    require(algorithms, 'missing coefficient payloads')
    return {'format': 'WMDR', 'core': core, 'revision': revision,
            'version': '%d.%d.%d' % (version >> 16, version >> 8 & 255, version & 255),
            'blocks': dict(kinds), 'algorithm_ids': sorted(algorithms),
            'requires_runtime_algorithm_bases': True}


def inspect(directory):
    result = {'playback_ready': False, 'files': {}}
    for name in FILES:
        data = (directory / name).read_bytes()
        parsed = firmware(data) if name.endswith('.wmfw') else coefficients(data)
        parsed.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        result['files'][name] = parsed
    versions = {f['version'] for f in result['files'].values() if f['format'] == 'WMDR'}
    require(len(versions) == 1, 'T/B tuning and music delta firmware versions differ')
    result['runtime_requirements'] = [
        'HALO memory loading and runtime algorithm-base resolution',
        'T/B calibration and protected amplifier startup/shutdown',
        'AudioReach secondary TDM graph and PCM channel mapping',
    ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = inspect(args.directory)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('Validated five stock HALO images; playback is not implemented.')


if __name__ == '__main__':
    main()
