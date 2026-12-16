#!/usr/bin/env python3
"""Validate the linked ARM64 EFI and record source hashes, flags and artifact SHA."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


def record(image, commit, version, cflags):
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('source commit must be a full lowercase 40-hex SHA')
    data = image.read_bytes()
    if len(data) < 64 or data[:2] != b'MZ':
        raise ValueError('loader is not a DOS/PE image')
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('invalid PE header')
    machine = struct.unpack_from('<H', data, pe + 4)[0]
    optional_size = struct.unpack_from('<H', data, pe + 20)[0]
    if optional_size < 70 or pe + 24 + optional_size > len(data):
        raise ValueError('invalid PE optional header')
    magic = struct.unpack_from('<H', data, pe + 24)[0]
    subsystem = struct.unpack_from('<H', data, pe + 24 + 68)[0]
    if (machine, magic, subsystem) != (0xaa64, 0x20b, 10):
        raise ValueError('require ARM64 PE32+ EFI application')
    here = Path(__file__).resolve().parent
    sources = {str(path.relative_to(here)): hashlib.sha256(path.read_bytes()).hexdigest()
               for path in sorted(here.rglob('*'))
               if path.is_file() and path.suffix in ('.c', '.h', '.inc', '.sh', '.py')}
    workflow = here.parents[2] / '.github/workflows/loader-battery.yml'
    return {'source_commit': commit, 'loader_version': version, 'cflags': cflags,
            'artifact': image.name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
            'pe_machine': hex(machine), 'pe_magic': hex(magic), 'pe_subsystem': subsystem,
            'workflow_sha256': hashlib.sha256(workflow.read_bytes()).hexdigest(),
            'source_sha256': sources,
            'scope': 'EFI artifact only; no boot-image packaging or device operations'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--cflags', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = record(args.image, args.commit, args.version, args.cflags)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    args.output.with_name(args.image.name + '.sha256').write_text(result['sha256'] + '  ' + args.image.name + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'source_sha256'}, indent=2))
