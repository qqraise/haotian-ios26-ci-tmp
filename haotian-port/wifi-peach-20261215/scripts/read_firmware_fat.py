#!/usr/bin/env python3
"""List/extract selected files from a local FAT image or an already idle loader.

Remote commands are restricted to getvar, oem partread and get_staged. No boot,
reboot, flash, slot change, raw write, mount or automatic partition discovery.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tempfile


# firmware only: /image/peach (Wi-Fi) is on the modem's partition, /image/gngbt* (Bluetooth) on its own
PARTITIONS = ('modem_a', 'modem_b', 'bluetooth_a', 'bluetooth_b')


def require(ok, message):
    if not ok:
        raise ValueError(message)


class ImageReader:
    def __init__(self, path):
        self.path = Path(path)
        self.size = self.path.stat().st_size

    def read(self, offset, size):
        require(0 <= offset <= self.size and 0 <= size <= self.size-offset,
                'image read outside bounds')
        with self.path.open('rb') as f:
            f.seek(offset)
            data = f.read(size)
        require(len(data) == size, 'short image read')
        return data


class LoaderReader:
    def __init__(self, fastboot, serial, partition, version, timeout=30):
        require(partition in PARTITIONS, 'only modem_a/b (Wi-Fi) and bluetooth_a/b are allowed')
        require(serial and version, 'explicit loader serial and exact version required')
        self.fastboot, self.serial, self.partition = fastboot, serial, partition
        self.timeout = timeout
        self.volume_size = None
        self.transferred = 0
        self.cache = {}
        self.commands = []
        self.version = version
        self.check_idle()

    def command(self, *args):
        allowed = (args[0] == 'getvar' and len(args) == 2) or (
            args[:2] == ('oem', 'partread') and len(args) == 5) or (
            args[0] == 'get_staged' and len(args) == 2)
        require(allowed, 'command outside read-only allowlist')
        argv = [self.fastboot, '-s', self.serial, *map(str, args)]
        p = subprocess.run(argv, capture_output=True, text=True,
                           timeout=self.timeout, errors='replace')
        output = (p.stdout or '') + (p.stderr or '')
        self.commands.append({'args': list(map(str, args)), 'returncode': p.returncode})
        require(p.returncode == 0 and 'FAILED' not in output and 'FAIL' not in output,
                'loader command failed: ' + output[-1000:])
        return output

    def getvar(self, key):
        text = self.command('getvar', key)
        hit = re.search(r'(?m)^(?:\(bootloader\)\s*)?' + re.escape(key) + r':\s*([^\r\n]*)', text)
        require(hit is not None, 'missing loader variable: ' + key)
        return hit[1].strip()

    def check_idle(self):
        require(self.getvar('version-bootloader') == self.version,
                'loader version mismatch')
        # Intentionally refuse even returned/returned-held: begin from a fresh,
        # reviewed loader with no prior kernel or active automatic menu.
        require(self.getvar('result') == 'idle', 'require fresh idle loader; kernel may own storage')
        require(self.getvar('boot-menu') == 'off', 'automatic boot menu must already be off')
        require(self.getvar('watchdog') == 'off', 'watchdog must already be off')

    def read(self, offset, size):
        require(offset >= 0 and size > 0, 'invalid read range')
        if self.volume_size is not None:
            require(offset <= self.volume_size and size <= self.volume_size-offset,
                    'FAT read outside volume')
        out = bytearray()
        while size:
            # Before decoding the BPB, request only one physical 4K block.
            chunk = 4096 if self.volume_size is None else 65536
            start = offset // chunk * chunk
            key = (chunk, start)
            if key not in self.cache:
                length = chunk
                if self.volume_size is not None:
                    length = min(length, ((self.volume_size+4095)//4096)*4096-start)
                require(0 < length <= 65536, 'invalid transfer length')
                require(self.transferred+length <= 128*1024*1024, 'read budget exhausted')
                # Recheck before every storage read, not just at startup.
                self.check_idle()
                self.command('oem', 'partread', self.partition, f'{start:x}', f'{length:x}')
                with tempfile.TemporaryDirectory(prefix='haotian-fw-read-') as directory:
                    target = Path(directory)/'staged.bin'
                    self.command('get_staged', str(target))
                    require(target.exists() and target.stat().st_size == length,
                            'staged data length mismatch')
                    data = target.read_bytes()
                self.cache[key] = data
                self.transferred += length
            data = self.cache[key]
            take = min(size, len(data)-(offset-start))
            require(take > 0, 'empty cached range')
            out.extend(data[offset-start:offset-start+take])
            offset += take
            size -= take
        return bytes(out)


class FAT:
    def __init__(self, reader):
        self.reader = reader
        b = reader.read(0, 512)
        require(b[510:512] == b'\x55\xaa', 'not a FAT volume boot sector (no MBR auto-selection)')
        self.bps = struct.unpack_from('<H', b, 11)[0]
        self.spc = b[13]
        self.reserved = struct.unpack_from('<H', b, 14)[0]
        self.fats = b[16]
        self.roots = struct.unpack_from('<H', b, 17)[0]
        total = struct.unpack_from('<H', b, 19)[0] or struct.unpack_from('<I', b, 32)[0]
        self.fat_sectors = struct.unpack_from('<H', b, 22)[0] or struct.unpack_from('<I', b, 36)[0]
        require(self.bps in (512, 1024, 2048, 4096) and self.spc > 0 and
                self.spc & (self.spc-1) == 0 and self.spc <= 128, 'invalid FAT sector/cluster geometry')
        require(self.reserved > 0 and self.fats in (1, 2) and self.fat_sectors > 0,
                'invalid FAT table geometry')
        self.root_sectors = (self.roots*32+self.bps-1)//self.bps
        self.data_sector = self.reserved+self.fats*self.fat_sectors+self.root_sectors
        require(self.data_sector < total and total*self.bps <= 2*1024**3, 'invalid FAT volume size')
        self.clusters = (total-self.data_sector)//self.spc
        require(self.clusters >= 4085, 'FAT12 is not supported')
        self.bits = 16 if self.clusters < 65525 else 32
        self.cluster_size = self.bps*self.spc
        require(self.fat_sectors*self.bps >= (self.clusters+2)*(self.bits//8), 'FAT table too small')
        self.size = total*self.bps
        if isinstance(reader, ImageReader):
            require(self.size <= reader.size, 'FAT volume exceeds local image')
        else:
            reader.volume_size = self.size
        self.fat_offset = self.reserved*self.bps
        if self.bits == 32:
            require(self.roots == 0, 'invalid FAT32 root directory geometry')
            flags = struct.unpack_from('<H', b, 40)[0]
            if flags & 0x80:
                active = flags & 0xf
                require(active < self.fats, 'invalid active FAT index')
                self.fat_offset += active*self.fat_sectors*self.bps
            self.root = struct.unpack_from('<I', b, 44)[0] & 0xfffffff
        else:
            require(self.roots > 0, 'missing FAT16 root directory')
            self.root = 0

    def chain(self, first):
        seen = set()
        while True:
            require(2 <= first < self.clusters+2 and first not in seen, 'invalid/cyclic FAT chain')
            seen.add(first)
            yield first
            data = self.reader.read(self.fat_offset+first*(self.bits//8), self.bits//8)
            first = int.from_bytes(data, 'little') & (0xffff if self.bits == 16 else 0xfffffff)
            if first >= (0xfff8 if self.bits == 16 else 0xffffff8):
                return
            require(len(seen)*self.cluster_size <= 64*1024*1024, 'FAT chain exceeds limit')

    def cluster(self, number):
        return self.reader.read((self.data_sector+(number-2)*self.spc)*self.bps, self.cluster_size)

    def directory_bytes(self, first):
        if first == 0:
            require(self.bits == 16, 'invalid FAT32 root')
            return self.reader.read((self.reserved+self.fats*self.fat_sectors)*self.bps,
                                    self.root_sectors*self.bps)
        data = bytearray()
        for cluster in self.chain(first):
            require(len(data)+self.cluster_size <= 4*1024*1024, 'directory too large')
            data.extend(self.cluster(cluster))
            # A zero first byte terminates the directory; no need to read slack.
            if any(data[i] == 0 for i in range(len(data)-self.cluster_size, len(data), 32)):
                break
        return bytes(data)

    def entries(self, first):
        raw = self.directory_bytes(first)
        lfn = {}
        sequence = 0
        checksum = None
        for offset in range(0, len(raw), 32):
            e = raw[offset:offset+32]
            if e[0] == 0:
                break
            if e[0] == 0xe5:
                lfn = {}; sequence = 0; continue
            if e[11] == 0x0f:
                index = e[0] & 0x1f
                if e[0] & 0x40:
                    lfn = {}; sequence = index; checksum = e[13]
                if index != sequence or not index or e[13] != checksum:
                    lfn = {}; sequence = 0; continue
                lfn[index] = e[1:11]+e[14:26]+e[28:32]
                sequence -= 1
                continue
            check = 0
            for byte in e[:11]:
                check = (((check & 1) << 7)+(check >> 1)+byte) & 0xff
            name = e[:8].decode('ascii', errors='replace').rstrip()
            ext = e[8:11].decode('ascii', errors='replace').rstrip()
            name += '.'+ext if ext else ''
            if lfn and sequence == 0 and check == checksum:
                units = b''.join(lfn[i] for i in sorted(lfn))
                text = units.decode('utf-16le', errors='strict')
                name = text.split('\x00', 1)[0].rstrip('\uffff')
            lfn = {}; sequence = 0
            if e[11] & 8 or name in ('.', '..'):
                continue
            require(name and '/' not in name and '\\' not in name and '\x00' not in name,
                    'unsafe FAT filename')
            cluster = struct.unpack_from('<H', e, 26)[0]
            if self.bits == 32:
                cluster |= struct.unpack_from('<H', e, 20)[0] << 16
            yield {'name': name, 'directory': bool(e[11] & 0x10), 'cluster': cluster,
                   'size': struct.unpack_from('<I', e, 28)[0]}

    def lookup(self, path):
        parts = PurePosixPath('/'+path.lstrip('/')).parts[1:]
        require(all(p not in ('.', '..') and '\\' not in p for p in parts), 'unsafe path')
        item = {'name': '/', 'directory': True, 'cluster': self.root, 'size': 0}
        for part in parts:
            require(item['directory'], 'path component is not a directory')
            matches = [e for e in self.entries(item['cluster']) if e['name'].casefold() == part.casefold()]
            require(len(matches) == 1, 'path missing or ambiguous: '+path)
            item = matches[0]
        return item

    def file(self, item):
        require(not item['directory'] and 0 < item['size'] <= 64*1024*1024, 'invalid/empty firmware file')
        data = bytearray()
        for cluster in self.chain(item['cluster']):
            data.extend(self.cluster(cluster)[:item['size']-len(data)])
            if len(data) == item['size']:
                return bytes(data)
        raise ValueError('truncated file chain')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--image', type=Path, help='existing modem or bluetooth FAT image, read-only')
    source.add_argument('--partition', choices=PARTITIONS, help='already booted idle loader only')
    p.add_argument('--fastboot', default='fastboot')
    p.add_argument('--serial', help='explicit loader USB serial; no automatic device selection')
    p.add_argument('--loader-version', help='exact reviewed loader version')
    p.add_argument('--list', dest='list_path', help='list just this directory, e.g. /image/peach')
    p.add_argument('--file', action='append', default=[], help='exact file to extract; may repeat')
    p.add_argument('--out', type=Path, help='new output directory for selected files and manifest')
    a = p.parse_args()
    require(a.list_path is not None or a.file, 'choose --list or explicit --file paths')
    require(not a.file or (a.out is not None and not a.out.exists()), '--out must be a new directory')
    r = ImageReader(a.image) if a.image else LoaderReader(a.fastboot, a.serial, a.partition, a.loader_version)
    fs = FAT(r)
    result = {'fat_bits': fs.bits, 'volume_bytes': fs.size, 'files': [],
              'partition': a.partition, 'read_only': True, 'hardware_wifi_verified': False}
    if a.list_path is not None:
        entry = fs.lookup(a.list_path)
        require(entry['directory'], '--list requires a directory')
        result['directory'] = list(fs.entries(entry['cluster']))
    selected = [(path, fs.lookup(path)) for path in a.file]
    names = [item['name'].casefold() for _, item in selected]
    require(len(names) == len(set(names)), 'duplicate output basenames')
    if selected:
        a.out.mkdir(parents=True)
        for path, item in selected:
            data = fs.file(item)
            target = a.out/item['name']
            with target.open('xb') as f:
                f.write(data)
            result['files'].append({'source': path, 'file': item['name'], 'bytes': len(data),
                                    'sha256': hashlib.sha256(data).hexdigest()})
    if isinstance(r, LoaderReader):
        result['loader_version'] = r.version
        result['read_bytes'] = r.transferred
        result['commands'] = r.commands
    if selected:
        (a.out/'manifest.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
