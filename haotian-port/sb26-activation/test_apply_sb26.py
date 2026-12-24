#!/usr/bin/env python3
"""Host tests for the D27AP _setupActivationState fix. Run without the phone."""
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import apply_sb26  # noqa: E402

CACHE_DIR = ROOT / ".tmp/ipsw-work/ios26/cryptex/System/Library/Caches/com.apple.dyld"
UPSTREAM_SRC = ROOT / ".tmp/local-inputs/hackios-xnu-userland/userland/src/inject/inject_sb26.c"
FIXED_SRC = ROOT / ".tmp/build-combined/src/inject/inject_sb26.c"
EXPECTED_BYTES = bytes.fromhex("08304039e80700377f2303d5ff4301d1")
BASE = 0x180000000
D27AP = 0x224523dc0
V57AP = 0x22452fdc0


def subcache_vmoffset(main, suffix):
    """Parse dyld4's subcache entries: u64 vmoffset, 32-byte suffix field, 16-byte uuid."""
    data = main.read_bytes()
    needle = ("." + suffix + "\0").encode()
    for off in range(0, len(data) - 56):
        if data[off + 8:off + 8 + len(needle)] == needle and data[off + 8 + len(needle):off + 40] == b"\0" * (32 - len(needle)):
            return struct.unpack_from("<Q", data, off)[0]
    raise AssertionError(f"subcache {suffix} entry not found")


class TestSb26Activation(unittest.TestCase):
    def test_source_anchor_accepts_fixed_rejects_old(self):
        apply_sb26.check_source(FIXED_SRC)
        old = UPSTREAM_SRC.read_text()
        self.assertIn(apply_sb26.V57AP, old)
        self.assertNotIn(apply_sb26.D27AP, old)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "inject_sb26.c"
            p.write_text(old)
            with self.assertRaises(SystemExit):
                apply_sb26.check_source(p)

    def test_cache_prologue_address_matches_log(self):
        main = CACHE_DIR / "dyld_shared_cache_arm64e"
        sub = CACHE_DIR / "dyld_shared_cache_arm64e.42"
        if not (main.is_file() and sub.is_file()):
            self.skipTest("local 23G90 shared cache is not present")
        vmoffset = subcache_vmoffset(main, "42")
        off = sub.read_bytes().find(EXPECTED_BYTES)
        self.assertGreaterEqual(off, 0)
        addr = BASE + vmoffset + off
        self.assertEqual(addr, D27AP)
        self.assertEqual(V57AP - addr, 0xC000)
        # B2 log: address=23eabbdc0 expected=23eac7dc0 match=0 -> slide 0x1c598000
        slide = 0x23eac7dc0 - V57AP
        self.assertEqual(D27AP + slide, 0x23eabbdc0)

    def test_fixed_dylib_is_arm64e_and_differs_from_old(self):
        fixed = ROOT / ".tmp/build-combined/bin/libannibale-sb26.dylib"
        old = Path("/tmp/ramdisk-sb26.dylib")
        if not (fixed.is_file() and old.is_file()):
            self.skipTest("local sb26 dylibs are not present")
        apply_sb26.check_dylib(fixed)
        self.assertNotEqual(hashlib.sha256(fixed.read_bytes()).hexdigest(),
                            hashlib.sha256(old.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
