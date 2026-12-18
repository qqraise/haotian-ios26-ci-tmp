#!/usr/bin/env python3
"""Synthetic FAT and mocked fastboot only: no connected-device commands."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import types
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('read_fw', Path(__file__).parent/'scripts/read_firmware_fat.py')
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)


def entry(name, cluster, size=0, directory=False):
    e = bytearray(32)
    assert len(name) == 11
    e[:11] = name
    e[11] = 16 if directory else 32
    struct.pack_into('<H', e, 26, cluster & 0xffff)
    struct.pack_into('<H', e, 20, cluster >> 16)
    struct.pack_into('<I', e, 28, size)
    return e


def long_entries(name, short):
    checksum = 0
    for byte in short:
        checksum = (((checksum & 1) << 7)+(checksum >> 1)+byte) & 0xff
    units = name.encode('utf-16le')+b'\x00\x00'
    units += b'\xff\xff' * ((-len(units)//2) % 13)
    parts = [units[i:i+26] for i in range(0, len(units), 26)]
    out = []
    for i in range(len(parts), 0, -1):
        e = bytearray(32)
        e[0] = i | (0x40 if i == len(parts) else 0)
        e[11] = 0xf; e[13] = checksum
        e[1:11] = parts[i-1][:10]
        e[14:26] = parts[i-1][10:22]
        e[28:32] = parts[i-1][22:26]
        out.append(e)
    return b''.join(out)


def image(bits=16):
    bps, spc, reserved, fatsectors, rootentries = (512, 1, 1, 20, 32) if bits == 16 else (512, 1, 32, 513, 0)
    data_sector = reserved+fatsectors+(rootentries*32+511)//512
    total = data_sector+(4977 if bits == 16 else 65530)
    data = bytearray(total*512)
    struct.pack_into('<HBHBHH', data, 11, bps, spc, reserved, 1, rootentries,
                     total if bits == 16 else 0)
    data[21] = 0xf8
    struct.pack_into('<H', data, 22, fatsectors if bits == 16 else 0)
    struct.pack_into('<I', data, 32, total)
    if bits == 32:
        struct.pack_into('<I', data, 36, fatsectors)
        struct.pack_into('<I', data, 44, 2)
    data[510:512] = b'\x55\xaa'
    def fat(cluster, value):
        struct.pack_into('<H' if bits == 16 else '<I', data, reserved*512+cluster*(bits//8), value)
    end = 0xffff if bits == 16 else 0xfffffff
    for c in (0, 1, 2, 3, 5, 6, 7): fat(c, end)
    fat(4, 6)
    def put(cluster, raw):
        off = (data_sector+(cluster-2))*512
        data[off:off+len(raw)] = raw
    root = entry(b'IMAGE      ', 3, directory=True)
    if bits == 16:
        data[(reserved+fatsectors)*512:(reserved+fatsectors)*512+32] = root
    else:
        put(2, root)
    put(3, entry(b'PEACH      ', 5, directory=True))
    payload = (b'synthetic-fragmented-file-'*40)[:900]
    short = b'QDSS_T~1CFG'
    put(5, entry(b'AMSS20  BIN', 4, len(payload))+
        long_entries('qdss_trace_config_v2.cfg', short)+entry(short, 7, 3))
    put(4, payload[:512]); put(6, payload[512:]); put(7, b'cfg')
    return data, payload, reserved, data_sector


class ReaderTests(unittest.TestCase):
    def local(self, data, directory):
        p = Path(directory)/'modem.img'; p.write_bytes(data)
        return fw.FAT(fw.ImageReader(p))

    def test_fat16_and_fat32_fragmented_files_and_lfn(self):
        for bits in (16, 32):
            data, wanted, _, _ = image(bits)
            with tempfile.TemporaryDirectory() as d:
                fs = self.local(data, d)
                self.assertEqual(fs.bits, bits)
                self.assertEqual(fs.file(fs.lookup('/image/peach/amss20.bin')), wanted)
                self.assertEqual(fs.file(fs.lookup('/IMAGE/PEACH/qdss_trace_config_v2.cfg')), b'cfg')

    def test_corruption_and_traversal_rejected(self):
        data, _, reserved, _ = image()
        struct.pack_into('<H', data, reserved*512+4*2, 4)  # cyclic fragmented file
        with tempfile.TemporaryDirectory() as d:
            fs = self.local(data, d)
            with self.assertRaisesRegex(ValueError, 'cyclic'):
                fs.file(fs.lookup('/image/peach/amss20.bin'))
            with self.assertRaisesRegex(ValueError, 'unsafe'):
                fs.lookup('/image/../peach')
        data[510] = 0
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(ValueError, 'boot sector'):
            self.local(data, d)

    def test_target_4096_sector_16384_cluster_geometry(self):
        # Same BPB geometry as the independently read modem_b header. Sparse
        # synthetic image; no proprietary firmware or connected phone needed.
        b = bytearray(4096)
        struct.pack_into('<H', b, 11, 4096); b[13] = 4
        struct.pack_into('<H', b, 14, 1); b[16] = 2
        struct.pack_into('<H', b, 17, 512)
        struct.pack_into('<H', b, 22, 7)
        struct.pack_into('<I', b, 32, 0xca00)
        b[510:512] = b'\x55\xaa'
        fat = bytearray(7*4096)
        for c in (0, 1, 2, 3, 6): struct.pack_into('<H', fat, c*2, 0xffff)
        struct.pack_into('<H', fat, 4*2, 6)
        wanted = b'synthetic-target-sector-geometry'*700
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'modem.img'
            with p.open('wb') as f:
                f.truncate(0xca00*4096)
                f.write(b); f.write(fat); f.write(fat)
                f.seek(0xf000); f.write(entry(b'IMAGE      ', 2, directory=True))
                f.seek(19*4096); f.write(entry(b'PEACH      ', 3, directory=True))
                f.seek(19*4096+16384); f.write(entry(b'AMSS20  BIN', 4, len(wanted)))
                f.seek(19*4096+2*16384); f.write(wanted[:16384])
                f.seek(19*4096+4*16384); f.write(wanted[16384:])
            fs = fw.FAT(fw.ImageReader(p))
            self.assertEqual(fs.bits, 16)
            self.assertEqual(fs.cluster_size, 16384)
            self.assertEqual(fs.file(fs.lookup('/image/peach/amss20.bin')), wanted)

    def test_mock_loader_only_reads_and_exact_staged_lengths(self):
        data, wanted, _, _ = image()
        commands = []
        staged = b''
        def run(argv, **kwargs):
            nonlocal staged
            args = argv[3:]; commands.append(args)
            if args[0] == 'getvar':
                value = {'version-bootloader': 'review-loader', 'result': 'idle',
                         'boot-menu': 'off', 'watchdog': 'off'}[args[1]]
                output = f'{args[1]}: {value}\nFinished. Total time: 0.001s\n'
            elif args[:2] == ['oem', 'partread']:
                self.assertEqual(args[2], 'modem_b')
                offset, length = int(args[3], 16), int(args[4], 16)
                self.assertEqual(offset % 4096, 0); self.assertEqual(length % 4096, 0)
                staged = bytes(data[offset:offset+length]); output = 'OKAY\n'
            else:
                self.assertEqual(args[0], 'get_staged')
                Path(args[1]).write_bytes(staged); output = 'OKAY\n'
            return types.SimpleNamespace(returncode=0, stdout='', stderr=output)
        with patch.object(fw.subprocess, 'run', side_effect=run):
            reader = fw.LoaderReader('fastboot', 'loader-usb', 'modem_b', 'review-loader')
            fs = fw.FAT(reader)
            self.assertEqual(fs.file(fs.lookup('/image/peach/amss20.bin')), wanted)
            with self.assertRaisesRegex(ValueError, 'allowlist'):
                reader.command('flash', 'modem_b', 'file')
        self.assertTrue(all(c[0] in ('getvar', 'oem', 'get_staged') for c in commands))
        self.assertLess(reader.transferred, len(data))

    def test_running_loader_and_wrong_partition_refused_before_reads(self):
        with self.assertRaisesRegex(ValueError, 'only modem_a/b'):
            fw.LoaderReader('fastboot', 'loader-usb', 'persist', 'review-loader')
        def run(argv, **kwargs):
            key = argv[-1]
            value = 'review-loader' if key == 'version-bootloader' else 'running 0 0'
            return types.SimpleNamespace(returncode=0, stdout='', stderr=f'{key}: {value}\n')
        with patch.object(fw.subprocess, 'run', side_effect=run), self.assertRaisesRegex(ValueError, 'idle'):
            fw.LoaderReader('fastboot', 'loader-usb', 'modem_b', 'review-loader')


if __name__ == '__main__':
    unittest.main()
