#!/usr/bin/env python3
"""Read files out of a DSU's system or data volume through an already idle loader. Read-only.

  --volume system   oem dsu read OFFSET LENGTH      (the iOS system disk, e.g. launchd.plist, FeatureFlags)
  --volume var      oem dsu varread OFFSET LENGTH   (the iOS data volume, e.g. CrashReporter/*.ips)

Remote commands are restricted to getvar, oem dsu demand <fingerprint>, the two read commands above
(hex offset and length, 4 KiB aligned, at most 4 MiB each) and get_staged. No flash, erase, boot, slot
change, varzero/varpatch, patch, logwrite or android. The loader must be freshly started and idle.

Usage:
  read_dsu_apfs.py --serial SERIAL --loader-version VER --size BYTES --volume system --list /System/Library/xpc
  read_dsu_apfs.py ... --volume system --extract /System/Library/xpc/launchd.plist --out NEW_DIR
  read_dsu_apfs.py --image FILE --size BYTES --volume system --list /      (an already dumped raw volume)

Output directories are created new and never overwritten. Crash reports can contain device identifiers:
redact them before anything is committed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apfs_reader import Container  # noqa: E402

ALIGN = 4096
MAX_READ = 4 * 1024 * 1024
CHUNK = 1024 * 1024
CACHE_CHUNKS = 64
READ_BUDGET = 1024 * 1024 * 1024
MAX_FILE = 64 * 1024 * 1024
DSU_FINGERPRINT = 'aefd51cae6dc43a4'
VOLUME_COMMAND = {'system': 'read', 'var': 'varread'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _is_hex(value):
    return isinstance(value, str) and bool(value) and all(c in '0123456789abcdefABCDEF' for c in value)


def _is_fingerprint(value):
    return isinstance(value, str) and len(value) == 16 and _is_hex(value)


def allowed(args, fingerprint=DSU_FINGERPRINT):
    if not args:
        return False
    if args[0] == 'getvar' and len(args) == 2 and isinstance(args[1], str) and args[1]:
        return True
    if args[:3] == ('oem', 'dsu', 'demand') and len(args) == 4:
        return _is_fingerprint(fingerprint) and args[3] == fingerprint
    if args[0] == 'get_staged' and len(args) == 2 and isinstance(args[1], str) and args[1]:
        return True
    if len(args) == 5 and args[:2] == ('oem', 'dsu') and args[2] in VOLUME_COMMAND.values():
        offset_hex, length_hex = args[3], args[4]
        if not (_is_hex(offset_hex) and _is_hex(length_hex)):
            return False
        offset, length = int(offset_hex, 16), int(length_hex, 16)
        return offset % ALIGN == 0 and 0 < length <= MAX_READ and length % ALIGN == 0
    return False


def run_fastboot(fastboot, serial, args, timeout):
    argv = [fastboot, '-s', serial, *map(str, args)]
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


class LoaderImage:
    """Byte-addressed view of one DSU volume, fetched in 1 MiB chunks through the loader."""

    def __init__(self, volume, size, version, run, fingerprint=DSU_FINGERPRINT):
        require(volume in VOLUME_COMMAND, '--volume must be system or var')
        require(size > 0 and size % ALIGN == 0, '--size must be a positive multiple of 4096')
        require(version, 'explicit --loader-version required')
        require(_is_fingerprint(fingerprint), '--fingerprint must be 16 hex characters')
        self.volume = volume
        self.size = size
        self.version = version
        self.fingerprint = fingerprint
        self.run = run
        self.commands = []
        self.transferred = 0
        self.cache = {}
        self.check_idle()
        self.command('oem', 'dsu', 'demand', self.fingerprint)

    def command(self, *args):
        require(allowed(args, self.fingerprint), 'command outside read-only allowlist: ' + ' '.join(map(str, args)))
        rc, out = self.run(args)
        self.commands.append({'args': list(map(str, args)), 'returncode': rc})
        require(rc == 0 and 'FAIL' not in out, 'loader command failed: ' + out[-1000:])
        return out

    def getvar(self, key):
        text = self.command('getvar', key)
        hit = re.search(r'(?m)^(?:\(bootloader\)\s*)?' + re.escape(key) + r':\s*([^\r\n]*)', text)
        require(hit is not None, 'missing loader variable: ' + key)
        return hit[1].strip()

    def check_idle(self):
        require(self.getvar('version-bootloader') == self.version, 'loader version mismatch')
        require(self.getvar('result') == 'idle',
                'require a freshly started idle loader; a kernel may own the storage')
        require(self.getvar('boot-menu') == 'off', 'automatic boot menu must already be off')
        require(self.getvar('watchdog') == 'off', 'watchdog must already be off')

    def fetch(self, start, length):
        require(start % ALIGN == 0 and length % ALIGN == 0 and 0 < length <= MAX_READ,
                'loader reads must be 4 KiB aligned and at most 4 MiB')
        require(start + length <= self.size, 'read beyond the volume size')
        require(self.transferred + length <= READ_BUDGET, 'read budget exhausted')
        self.check_idle()
        self.command('oem', 'dsu', VOLUME_COMMAND[self.volume], f'{start:x}', f'{length:x}')
        with tempfile.TemporaryDirectory(prefix='haotian-dsu-read-') as directory:
            target = Path(directory) / 'staged.bin'
            self.command('get_staged', str(target))
            require(target.exists() and target.stat().st_size == length, 'staged data length mismatch')
            data = target.read_bytes()
        self.transferred += length
        return data

    def chunk(self, index):
        if index not in self.cache:
            if len(self.cache) >= CACHE_CHUNKS:
                self.cache.pop(next(iter(self.cache)))
            start = index * CHUNK
            length = min(CHUNK, (self.size - start + ALIGN - 1) // ALIGN * ALIGN)
            self.cache[index] = self.fetch(start, length)
        return self.cache[index]

    def read(self, offset, length):
        require(offset >= 0 and length >= 0 and offset + length <= self.size, 'image read outside bounds')
        out = bytearray()
        while length:
            index = offset // CHUNK
            data = self.chunk(index)
            start = offset - index * CHUNK
            take = min(length, len(data) - start)
            require(take > 0, 'empty chunk')
            out.extend(data[start:start + take])
            offset += take
            length -= take
        return bytes(out)

    def close(self):
        pass


class FileImage:
    """The same interface over a raw volume dump that is already on disk."""

    def __init__(self, path, size):
        self.path = Path(path)
        self.size = size
        require(self.path.stat().st_size >= size, 'image shorter than --size')

    def read(self, offset, length):
        require(0 <= offset and 0 <= length and offset + length <= self.size, 'image read outside bounds')
        with self.path.open('rb') as f:
            f.seek(offset)
            data = f.read(length)
        require(len(data) == length, 'short image read')
        return data

    def close(self):
        pass


def find(container, path):
    for volume in container.volumes():
        hit = volume.lookup(path)
        if hit is not None:
            return volume, hit
    raise ValueError('not found in this volume: ' + path)


def list_dir(container, path):
    volume, (oid, dtype) = find(container, path)
    require(dtype == 4, '--list needs a directory')
    return [{'name': name, 'type': t} for name, _, t in volume.dir_entries(oid)]


def extract(container, path, out):
    volume, (oid, dtype) = find(container, path)
    require(dtype == 8, '--extract needs a regular file')
    data = volume.inode(oid).contents()
    require(len(data) <= MAX_FILE, 'file larger than 64 MiB')
    name = Path(path).name
    require(name and '/' not in name and name not in ('.', '..'), 'unsafe output name')
    out.mkdir(parents=True)
    (out / name).write_bytes(data)
    return {'source': path, 'file': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--image', type=Path, help='an already dumped raw volume, read-only')
    source.add_argument('--serial', help='explicit loader USB serial; no automatic device selection')
    p.add_argument('--fastboot', default='fastboot')
    p.add_argument('--loader-version', help='exact reviewed loader version')
    p.add_argument('--fingerprint', default=DSU_FINGERPRINT, help='16-hex-char DSU lp_metadata fingerprint')
    p.add_argument('--size', type=lambda x: int(x, 0), required=True, help='volume size in bytes')
    p.add_argument('--volume', choices=sorted(VOLUME_COMMAND), required=True)
    p.add_argument('--timeout', type=int, default=40)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--list', dest='list_path', help='list this directory')
    action.add_argument('--extract', help='extract this regular file')
    p.add_argument('--out', type=Path, help='new output directory for --extract')
    a = p.parse_args(argv)
    require(a.extract is None or (a.out is not None and not a.out.exists()), '--out must be a new directory')

    if a.image:
        image = FileImage(a.image, a.size)
    else:
        image = LoaderImage(a.volume, a.size, a.loader_version,
                            lambda args: run_fastboot(a.fastboot, a.serial, args, a.timeout),
                            fingerprint=a.fingerprint)
    container = Container(str(a.image or a.serial), image=image)
    result = {'volume': a.volume, 'read_only': True, 'hardware_verified': False}
    try:
        if a.list_path is not None:
            result['entries'] = list_dir(container, a.list_path)
        else:
            result['files'] = [extract(container, a.extract, a.out)]
    finally:
        container.close()
    if isinstance(image, LoaderImage):
        result['loader_version'] = image.version
        result['fingerprint'] = image.fingerprint
        result['transferred_bytes'] = image.transferred
        result['commands'] = image.commands
    if a.out is not None:
        a.out.mkdir(exist_ok=True)
        (a.out / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    main()
