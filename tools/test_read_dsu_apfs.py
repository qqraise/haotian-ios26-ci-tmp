#!/usr/bin/env python3
"""Host-only checks for read_dsu_apfs.py: a synthetic APFS image and a mocked loader."""
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from apfs_super import (  # noqa: E402
    APFS_MAGIC, BTREE_PHYSICAL, BTNODE_FIXED_KV_SIZE, BTNODE_LEAF, BTNODE_ROOT,
    NX_MAGIC, OBJECT_TYPE_BTREE, OBJECT_TYPE_FS, OBJECT_TYPE_FSTREE,
    OBJECT_TYPE_NX_SUPERBLOCK, OBJECT_TYPE_OMAP, OID_NX_SUPERBLOCK, TYPE_DIR_REC,
    TYPE_FILE_EXTENT, TYPE_INODE, fletcher64,
)

spec = importlib.util.spec_from_file_location('read_dsu', TOOLS / 'read_dsu_apfs.py')
dsu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dsu)

BLOCK = 4096
VOLUME_OID = 1024
ROOT_TREE_OID = 1025


def sealed(block, oid, xid=1, otype=0, subtype=0):
    block[8:32] = struct.pack('<QQII', oid, xid, otype, subtype)
    block[:8] = fletcher64(bytes(block[8:])).to_bytes(8, 'little')
    return bytes(block)


def btree_info(block, flags, key_size, val_size, key_count):
    struct.pack_into('<IIIIIIQQ', block, BLOCK - 40, flags, BLOCK, key_size, val_size,
                     key_size, val_size, key_count, 1)


def inode_value(mode, private_id, nchildren=0, size=None):
    value = bytearray(92)
    struct.pack_into('<QQ', value, 0, 1 if private_id == 2 else 2, private_id)
    struct.pack_into('<Q', value, 48, 0)
    struct.pack_into('<i', value, 56, nchildren)
    struct.pack_into('<Q', value, 84, 0 if size is None else size)
    struct.pack_into('<H', value, 80, mode)
    if size is not None:
        dstream = struct.pack('<QQQQQ', size, size, 0, size, size)
        value += (struct.pack('<HH', 1, len(dstream))
                  + struct.pack('<BBH', 8, 0, len(dstream)) + dstream)
    return bytes(value)


def build_tree(entries, data_blocks):
    """Build directory inodes/records and file inodes/extents from a nested dict."""
    records = []
    next_oid = 3

    def allocate():
        nonlocal next_oid
        oid = next_oid
        next_oid += 1
        return oid

    def walk(node, oid):
        children = []
        for name, item in sorted(node.items()):
            child_oid = allocate()
            if isinstance(item, dict):
                children.append((name, child_oid, 4))
                walk(item, child_oid)
            else:
                children.append((name, child_oid, 8))
                records.append((child_oid, TYPE_INODE,
                                struct.pack('<Q', child_oid | (TYPE_INODE << 60)),
                                inode_value(0o100000 | 0o644, child_oid, size=len(item))))
                if item:
                    phys = 6 + len(data_blocks)
                    data_blocks.append(item)
                    records.append((child_oid, TYPE_FILE_EXTENT,
                                    struct.pack('<QQ', child_oid | (TYPE_FILE_EXTENT << 60), 0),
                                    struct.pack('<QQQ', len(item), phys, 0)))
        if oid == 2:
            records.append((oid, TYPE_INODE,
                            struct.pack('<Q', oid | (TYPE_INODE << 60)),
                            inode_value(0o040000 | 0o755, oid, nchildren=len(children))))
        else:
            records.append((oid, TYPE_INODE,
                            struct.pack('<Q', oid | (TYPE_INODE << 60)),
                            inode_value(0o040000 | 0o755, oid, nchildren=len(children))))
        for name, child_oid, dtype in children:
            raw = name.encode()
            key = struct.pack('<QI', oid | (TYPE_DIR_REC << 60), len(raw)) + raw
            records.append((oid, TYPE_DIR_REC, key, struct.pack('<QQH', child_oid, 0, dtype)))

    walk(entries, 2)
    records.sort(key=lambda r: (r[0], r[1], r[2]))
    return records


def make_apfs(entries):
    data_blocks = []
    records = build_tree(entries, data_blocks)
    block_count = 6 + max(1, len(data_blocks))
    blocks = [bytearray(BLOCK) for _ in range(block_count)]

    # Block 0: container superblock.
    b0 = blocks[0]
    b0[32:36] = NX_MAGIC
    struct.pack_into('<IIQ', b0, 32, int.from_bytes(NX_MAGIC, 'little'), BLOCK, block_count)
    struct.pack_into('<II', b0, 104, 0, 0)             # no extra checkpoints; block 0 is live
    struct.pack_into('<q', b0, 112, 0)
    struct.pack_into('<Q', b0, 160, 2)                  # container object map
    struct.pack_into('<I', b0, 180, 1)
    struct.pack_into('<Q', b0, 184, VOLUME_OID)
    sealed(b0, OID_NX_SUPERBLOCK, otype=OBJECT_TYPE_NX_SUPERBLOCK)

    # Block 2: container/volume object map.
    omap = blocks[2]
    omap[32:36] = b'\0' * 4
    struct.pack_into('<IIII', omap, 32, 0, 0, 0, 0)
    struct.pack_into('<QQ', omap, 48, 5, 0)             # tree object is block 5
    sealed(omap, 2, otype=OBJECT_TYPE_OMAP)

    # Block 3: volume superblock.
    vol = blocks[3]
    vol[32:36] = APFS_MAGIC
    struct.pack_into('<Q', vol, 128, 2)                 # reuse container omap
    struct.pack_into('<Q', vol, 136, ROOT_TREE_OID)
    sealed(vol, VOLUME_OID, otype=OBJECT_TYPE_FS)

    # Block 5: object map b-tree root (fixed keys, two mappings).
    ob = blocks[5]
    struct.pack_into('<HHI', ob, 32, BTNODE_ROOT | BTNODE_LEAF | BTNODE_FIXED_KV_SIZE, 0, 2)
    struct.pack_into('<HH', ob, 40, 0, 8)
    entries_omap = [(VOLUME_OID, 3), (ROOT_TREE_OID, 4)]
    key_base = 56 + 8
    val_end = BLOCK - 40
    val_cursor = val_end
    for i, (oid, addr) in enumerate(entries_omap):
        k = struct.pack('<QQ', oid, 1)
        v = struct.pack('<IIq', 0, 0, addr)
        koff = i * 16
        val_cursor -= len(v)
        ob[key_base + koff:key_base + koff + len(k)] = k
        ob[val_cursor:val_cursor + len(v)] = v
        struct.pack_into('<HH', ob, 56 + i * 4, koff, val_end - val_cursor)
    btree_info(ob, BTREE_PHYSICAL, 16, 16, len(entries_omap))
    sealed(ob, 5, otype=OBJECT_TYPE_BTREE)

    # Block 4: volume file-system tree root (variable keys, one leaf).
    fb = blocks[4]
    struct.pack_into('<HHI', fb, 32, BTNODE_ROOT | BTNODE_LEAF, 0, len(records))
    toc_len = 8 * len(records)
    struct.pack_into('<HH', fb, 40, 0, toc_len)
    key_base = 56 + toc_len
    val_end = BLOCK - 40
    key_cursor = key_base
    val_cursor = val_end
    for i, (_oid, _rtype, key, value) in enumerate(records):
        val_cursor -= len(value)
        fb[val_cursor:val_cursor + len(value)] = value
        fb[key_cursor:key_cursor + len(key)] = key
        koff = key_cursor - key_base
        voff = val_end - val_cursor
        struct.pack_into('<HHHH', fb, 56 + i * 8, koff, len(key), voff, len(value))
        key_cursor += len(key)
    btree_info(fb, 0, 0, 0, len(records))
    sealed(fb, ROOT_TREE_OID, otype=OBJECT_TYPE_FSTREE)

    for i, content in enumerate(data_blocks):
        blocks[6 + i][:len(content)] = content

    return b''.join(bytes(b) for b in blocks), records


class MockLoader:
    def __init__(self, data, version='test-loader', result='idle'):
        self.data = data
        self.version = version
        self.result = result
        self.commands = []
        self.staged = b''

    def command(self, args):
        args = list(map(str, args))
        self.commands.append(args)
        if args[0] == 'getvar':
            values = {'version-bootloader': self.version, 'result': self.result,
                      'boot-menu': 'off', 'watchdog': 'off'}
            return 0, f'{args[1]}: {values.get(args[1], "")}\n'
        if args[:3] == ['oem', 'dsu', 'demand']:
            return 0, 'OKAY\n'
        if args[:3] in (['oem', 'dsu', 'read'], ['oem', 'dsu', 'varread']):
            offset, length = int(args[3], 16), int(args[4], 16)
            self.staged = self.data[offset:offset + length]
            return 0, 'OKAY\n'
        if args[0] == 'get_staged':
            Path(args[1]).write_bytes(self.staged)
            return 0, 'OKAY\n'
        return 1, 'FAIL\n'

    def run(self, args):
        return self.command(args)

    def subprocess_run(self, args, **_kwargs):
        rc, out = self.command(args[3:])
        return types.SimpleNamespace(returncode=rc, stdout='', stderr=out)


TREE = {
    'System': {
        'Library': {
            'xpc': {
                'launchd.plist': b'<plist>synthetic phase0</plist>\n',
                'other.txt': b'other\n',
            }
        }
    }
}


class AllowedTests(unittest.TestCase):
    def test_allowlist_matrix(self):
        self.assertTrue(dsu.allowed(('getvar', 'result')))
        self.assertTrue(dsu.allowed(('oem', 'dsu', 'demand', dsu.DSU_FINGERPRINT)))
        self.assertTrue(dsu.allowed(('get_staged', '/tmp/x')))
        self.assertTrue(dsu.allowed(('oem', 'dsu', 'read', '0', '1000')))
        self.assertTrue(dsu.allowed(('oem', 'dsu', 'varread', '2000', '400000')))
        self.assertTrue(dsu.allowed(('oem', 'dsu', 'read', '10000', '1000')))

        rejected = [
            (), ('getvar',), ('getvar', 'result', 'extra'),
            ('oem', 'dsu', 'demand'), ('oem', 'dsu', 'demand', 'badfingerprint'),
            ('oem', 'dsu', 'demand', dsu.DSU_FINGERPRINT, 'extra'),
            ('get_staged',),
            ('oem', 'dsu', 'read', '0'), ('oem', 'dsu', 'read', '0', '1000', 'extra'),
            ('oem', 'dsu', 'read', '', '1000'), ('oem', 'dsu', 'read', '0', ''),
            ('oem', 'dsu', 'read', '1', '1000'), ('oem', 'dsu', 'read', '0', '800'),
            ('oem', 'dsu', 'read', '0', '0'), ('oem', 'dsu', 'read', '0x1000', '1000'),
            ('oem', 'dsu', 'read', '-1000', '1000'), ('oem', 'dsu', 'read', '+1000', '1000'),
            ('oem', 'dsu', 'read', '0', '0x1000'), ('oem', 'dsu', 'read', '0', '1000g'),
            ('oem', 'dsu', 'read', '0', '400001'), ('oem', 'dsu', 'read', '0', '800000'),
            ('oem', 'dsu', 'varzero', '0', '1000'), ('oem', 'dsu', 'varpatch', '0', '1000'),
            ('oem', 'dsu', 'patch', '0', '1000'), ('flash', 'boot_a', 'file'),
            ('erase', 'userdata'), ('boot', 'payload'), ('oem', 'logwrite', 'x'),
            ('oem', 'android'), ('set_active', 'a'),
        ]
        for args in rejected:
            with self.subTest(args=args):
                self.assertFalse(dsu.allowed(args))

    def test_custom_fingerprint_validation(self):
        custom = 'f61fa44841707782'
        self.assertTrue(dsu.allowed(('oem', 'dsu', 'demand', custom), fingerprint=custom))
        self.assertFalse(dsu.allowed(('oem', 'dsu', 'demand', dsu.DSU_FINGERPRINT), fingerprint=custom))
        for bad in ('bad', 'f61fa4484170778g', '0xf61fa44841707782', 'f61fa4484170778'):
            with self.subTest(fingerprint=bad):
                self.assertFalse(dsu.allowed(('oem', 'dsu', 'demand', bad), fingerprint=bad))


class LoaderTests(unittest.TestCase):
    def test_chunked_read_cache_and_varread(self):
        image, _ = make_apfs(TREE)
        loader = MockLoader(image)
        with patch.object(dsu, 'CHUNK', 2 * BLOCK):
            img = dsu.LoaderImage('system', len(image), 'test-loader', loader.run)
            first = img.read(0, len(image))
            self.assertEqual(first, image)
            transferred = img.transferred
            self.assertEqual(transferred, len(image))
            reads = [c for c in loader.commands if c[:2] == ['oem', 'dsu'] and c[2] == 'read']
            self.assertEqual(len(reads), len(image) // (2 * BLOCK))
            self.assertTrue(all(c[4] == f'{2 * BLOCK:x}' for c in reads))
            self.assertEqual(img.chunk(1), img.chunk(1))
            self.assertEqual(img.read(0, BLOCK), image[:BLOCK])
            self.assertEqual(img.transferred, transferred)
            self.assertIs(img.cache[0], img.cache[0])

            with self.assertRaisesRegex(ValueError, 'allowlist'):
                img.command('oem', 'dsu', 'varzero', '0', '1000')

        loader = MockLoader(image)
        with patch.object(dsu, 'CHUNK', BLOCK):
            var = dsu.LoaderImage('var', len(image), 'test-loader', loader.run)
            var.read(0, 1)
            self.assertIn(['oem', 'dsu', 'varread', '0', '1000'], loader.commands)

    def test_idle_version_and_bounds_checks(self):
        image, _ = make_apfs(TREE)
        with self.assertRaisesRegex(ValueError, 'idle'):
            dsu.LoaderImage('system', len(image), 'test-loader',
                            MockLoader(image, result='running 0 1').run)
        with self.assertRaisesRegex(ValueError, 'version mismatch'):
            dsu.LoaderImage('system', len(image), 'test-loader',
                            MockLoader(image, version='other').run)
        loader = MockLoader(image)
        img = dsu.LoaderImage('system', len(image), 'test-loader', loader.run)
        with self.assertRaisesRegex(ValueError, 'aligned'):
            img.fetch(1, BLOCK)
        with self.assertRaisesRegex(ValueError, 'at most 4 MiB'):
            img.fetch(0, dsu.MAX_READ + BLOCK)
        with self.assertRaisesRegex(ValueError, 'volume size'):
            img.fetch(len(image), BLOCK)
        for bad in ('bad', 'f61fa4484170778g', '0xf61fa44841707782'):
            with self.subTest(fingerprint=bad):
                with self.assertRaisesRegex(ValueError, '16 hex'):
                    dsu.LoaderImage('system', len(image), 'test-loader', loader.run, fingerprint=bad)


class CliTests(unittest.TestCase):
    def run_cli(self, image, argv):
        loader = MockLoader(image)
        with patch.object(dsu.subprocess, 'run', side_effect=loader.subprocess_run), \
                patch('sys.stdout'):
            return dsu.main(argv), loader

    def test_list_extract_and_sha_repeatable(self):
        image, _ = make_apfs(TREE)
        base = ['--serial', 'loader-usb', '--loader-version', 'test-loader',
                '--size', str(len(image)), '--volume', 'system']
        listing, loader = self.run_cli(image, base + ['--list', '/System/Library/xpc'])
        self.assertEqual({(e['name'], e['type']) for e in listing['entries']},
                         {('launchd.plist', 8), ('other.txt', 8)})
        self.assertEqual(listing['loader_version'], 'test-loader')
        self.assertTrue(listing['read_only'])
        self.assertFalse(listing['hardware_verified'])
        self.assertTrue(any(c[:2] == ['oem', 'dsu'] and c[2] == 'read' for c in loader.commands))
        self.assertFalse(any(c[:2] == ['oem', 'dsu'] and c[2] not in ('demand', 'read')
                             for c in loader.commands))

        with tempfile.TemporaryDirectory() as tmp:
            out1, out2 = Path(tmp) / 'one', Path(tmp) / 'two'
            wanted = TREE['System']['Library']['xpc']['launchd.plist']
            first, loader = self.run_cli(
                image, base + ['--extract', '/System/Library/xpc/launchd.plist', '--out', str(out1)])
            second, _ = self.run_cli(
                image, base + ['--extract', '/System/Library/xpc/launchd.plist', '--out', str(out2)])
            digest = hashlib.sha256(wanted).hexdigest()
            self.assertEqual(first['files'][0]['sha256'], digest)
            self.assertEqual(second['files'][0]['sha256'], digest)
            self.assertEqual((out1 / 'launchd.plist').read_bytes(), wanted)
            self.assertEqual((out2 / 'launchd.plist').read_bytes(), wanted)
            self.assertEqual((out1 / 'manifest.json').read_text().count(digest), 1)
            self.assertTrue((out2 / 'manifest.json').exists())
            self.assertTrue(any(c[:5] == ['oem', 'dsu', 'read', '0', '8000'] for c in loader.commands))

    def test_var_cli_uses_varread_and_refuses_existing_output(self):
        image, _ = make_apfs(TREE)
        wanted = TREE['System']['Library']['xpc']['other.txt']
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            result, loader = self.run_cli(
                image, ['--serial', 'loader-usb', '--loader-version', 'test-loader',
                        '--size', str(len(image)), '--volume', 'var',
                        '--extract', '/System/Library/xpc/other.txt', '--out', str(out)])
            self.assertEqual((out / 'other.txt').read_bytes(), wanted)
            self.assertEqual(result['files'][0]['bytes'], len(wanted))
            self.assertTrue(any(c[:3] == ['oem', 'dsu', 'varread'] for c in loader.commands))
            with self.assertRaisesRegex(ValueError, 'new directory'):
                self.run_cli(image, ['--serial', 'loader-usb', '--loader-version', 'test-loader',
                                     '--size', str(len(image)), '--volume', 'system',
                                     '--extract', '/System/Library/xpc/other.txt', '--out', str(out)])

    def test_file_image_extract(self):
        image, _ = make_apfs(TREE)
        wanted = TREE['System']['Library']['xpc']['launchd.plist']
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / 'volume.img'
            raw.write_bytes(image)
            out = Path(tmp) / 'out'
            with patch('sys.stdout'):
                result = dsu.main(['--image', str(raw), '--size', str(len(image)),
                                   '--volume', 'system',
                                   '--extract', '/System/Library/xpc/launchd.plist', '--out', str(out)])
            self.assertEqual(result['files'][0]['sha256'], hashlib.sha256(wanted).hexdigest())
            self.assertEqual((out / 'launchd.plist').read_bytes(), wanted)

    def test_custom_fingerprint_cli(self):
        image, _ = make_apfs(TREE)
        custom = 'f61fa44841707782'
        wanted = TREE['System']['Library']['xpc']['launchd.plist']
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            result, loader = self.run_cli(
                image, ['--serial', 'loader-usb', '--loader-version', 'test-loader',
                        '--fingerprint', custom,
                        '--size', str(len(image)), '--volume', 'system',
                        '--extract', '/System/Library/xpc/launchd.plist', '--out', str(out)])
            self.assertIn(['oem', 'dsu', 'demand', custom], loader.commands)
            self.assertEqual(result['fingerprint'], custom)
            self.assertEqual(json.loads((out / 'manifest.json').read_text())['fingerprint'], custom)
            self.assertEqual((out / 'launchd.plist').read_bytes(), wanted)


if __name__ == '__main__':
    unittest.main()
