#!/usr/bin/env python3
"""Put the D27AP-aware libannibale-sb26.dylib into an existing B2 RAM disk.

On the 23G90 D27AP (iPhone14,7) shared cache, SBLockdownManager's
_setupActivationState sits at 0x224523dc0, not the V57AP (iPhone18,3) address
0x22452fdc0. A dylib that only checks the V57AP address fails checked_method(),
leaves SpringBoard unactivated, and B2's mobileactivationd shows the Setup screen
instead of the home screen. The fixed dylib checks both addresses; the 16-byte
prologue and the _state ivar at +8 are the same in both caches.

Nothing is written to the phone and no Apple or vendor file is stored here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "launchd-jobs"))
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import build_ramdisk  # noqa: E402
from apfs_reader import Container  # noqa: E402

TARGET = "/lib/libannibale-sb26.dylib"
V57AP = "0x22452fdc0UL + slide"
D27AP = "0x224523dc0UL + slide"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_source(source):
    text = Path(source).read_text()
    if V57AP not in text or D27AP not in text:
        raise SystemExit(f"{source}: inject_sb26.c must check both V57AP and D27AP addresses")


def check_dylib(dylib):
    data = Path(dylib).read_bytes()
    if not data.startswith(b"\xcf\xfa\xed\xfe"):
        raise SystemExit(f"{dylib}: not a Mach-O 64-bit image")
    arch = subprocess.check_output(["lipo", "-archs", str(dylib)], text=True).strip()
    if arch != "arm64e":
        raise SystemExit(f"{dylib}: expected arm64e, got {arch}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ramdisk", type=Path, required=True, help="existing B2 RAM disk")
    ap.add_argument("--dylib", type=Path, required=True, help="D27AP-aware libannibale-sb26.dylib")
    ap.add_argument("--source", type=Path, required=True, help="inject_sb26.c the dylib was built from")
    ap.add_argument("--mkapfs", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--report", type=Path)
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit(f"refusing to overwrite {a.output}")
    check_source(a.source)
    check_dylib(a.dylib)
    replacement = a.dylib.read_bytes()

    volume = Container(str(a.ramdisk)).volumes()[0]
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        tree = tmp / "tree"
        tree.mkdir()
        before, manifest = build_ramdisk.extract(volume, tree)
        if TARGET not in before:
            raise SystemExit(f"{a.ramdisk}: {TARGET} is missing")
        kind, mode, owner, group, old_data = before[TARGET]
        if kind != build_ramdisk.FILE:
            raise SystemExit(f"{a.ramdisk}: {TARGET} is not a regular file")
        if old_data == replacement:
            raise SystemExit(f"{a.ramdisk}: {TARGET} is already the replacement")

        path = tree / TARGET.lstrip("/")
        path.write_bytes(replacement)
        path.chmod(mode & 0o7777)

        listing = tmp / "manifest.tsv"
        listing.write_text("\n".join(manifest.values()) + "\n")
        image = tmp / "ramdisk.apfs"
        subprocess.run([sys.executable, str(a.mkapfs), "-z", "--plain", "fw", "-o", str(image),
                        f"annibale={tree},manifest={listing}"],
                       check=True, stdout=subprocess.DEVNULL)

        after = {p: (k, i.mode, i.owner, i.group,
                     None if k == build_ramdisk.DIRECTORY else
                     i.symlink_target_bytes() if k == build_ramdisk.LINK else i.contents())
                 for p, k, i in build_ramdisk.walk(Container(str(image)).volumes()[0])}
        if set(after) != set(before):
            raise AssertionError("file set changed")
        for p, entry in before.items():
            if after[p][:4] != entry[:4]:
                raise AssertionError(f"metadata changed for {p}")
            expected = replacement if p == TARGET else entry[4]
            if after[p][4] != expected:
                raise AssertionError(f"content mismatch for {p}")
        a.output.write_bytes(image.read_bytes())

    report = {
        "ramdisk_in": {"path": str(a.ramdisk), "sha256": sha256(a.ramdisk)},
        "dylib": {"path": str(a.dylib), "sha256": sha256(a.dylib),
                  "replaces_sha256": hashlib.sha256(old_data).hexdigest()},
        "source": {"path": str(a.source), "sha256": sha256(a.source)},
        "ramdisk_out": {"path": str(a.output), "sha256": sha256(a.output)},
        "changed": [TARGET],
    }
    if a.report:
        a.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
