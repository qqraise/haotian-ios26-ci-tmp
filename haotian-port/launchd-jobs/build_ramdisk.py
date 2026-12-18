#!/usr/bin/env python3
"""A RAM disk for haotian with iOS's own services registered and, if given, the radio's firmware in fw/.

usage: build_ramdisk.py --ramdisk IN.apfs --stock-cache launchd.plist --features DIR --mkapfs mkapfs.py
                        [--programs LIST | --rootfs DIR] [--fw-dir DIR --cmdline "..."] --output OUT.apfs

Everything of IN.apfs is kept byte for byte, modes and owners too, except what this has to change: the jobs
(restore_jobs.py), with --fw-dir the fw/ files, and the data volume template's lines for both. The result is
read back and compared before it is left in place. mkapfs.py is upstream's
(iola1999/hackios-xnu-userland tools/apfs/mkapfs.py). Inputs and output hold Apple's and the vendor's files:
keep them local. Nothing here touches the phone.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from apfs_reader import Container           # noqa: E402
import restore_jobs                         # noqa: E402

DIRECTORY, FILE, LINK = 4, 8, 10

# What installd, SpringBoard and the containers of applications need on the data volume (upstream's
# userland/var.skel.extra). init makes a missing directory and leaves one that is there as it is.
SKELETON = [
    "d\t755\t501\t501\t/private/var/mobile/Library/MobileInstallation",
    "d\t755\t501\t501\t/private/var/mobile/Library/SpringBoard",
    "d\t755\t501\t501\t/private/var/mobile/Containers/Data/Application",
    "d\t755\t501\t501\t/private/var/mobile/Containers/Shared/AppGroup",
    "d\t755\t501\t501\t/private/var/mobile/Library/SyncedPreferences",
    "d\t755\t205\t205\t/private/var/db/locationd",
    "d\t755\t501\t501\t/private/var/mobile/Library/Location",
]
# configd gives an interface that appears after the first boot a network service only with this preference
# set (upstream package.py WIFI_CONTROL): without it en0 never asks for an address.
WIFI_CONTROL = "com.apple.InterfaceNamer.control.plist"
WIFI_SKELETON = [
    "d\t755\t0\t0\t/private/var/preferences",
    "d\t755\t0\t0\t/private/var/preferences/SystemConfiguration",
    f"f\t644\t0\t0\t/private/var/preferences/SystemConfiguration/{WIFI_CONTROL}\t/fw/{WIFI_CONTROL}",
]
SKELETON_LIMIT = 16384                      # init_mount.inc: static char skeleton[16384], read once


def preflight():
    spec = importlib.util.spec_from_file_location("preflight", HERE.parent / "wifi-peach-20261215/preflight.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def walk(volume, oid=None, prefix=""):
    """(path, kind, inode) of everything on the volume, a directory before what is in it."""
    if oid is None:
        oid = volume.lookup("/")[0]
    for name, child, kind in volume.dir_entries(oid):
        path = f"{prefix}/{name}"
        yield path, kind, volume.inode(child)
        if kind == DIRECTORY:
            yield from walk(volume, child, path)


def extract(volume, tree):
    before, manifest = {}, {}
    for path, kind, inode in walk(volume):
        out = tree / path.lstrip("/")
        line = f"{inode.mode:o}\t{inode.owner}\t{inode.group}\t{path.lstrip('/')}"
        if kind == DIRECTORY:
            out.mkdir()
            data = None
        elif kind == LINK:
            data = inode.symlink_target_bytes()
            out.symlink_to(os.fsdecode(data))
            line += "\t" + os.fsdecode(data)
        elif kind == FILE:
            data = inode.contents()
            out.write_bytes(data)
            out.chmod(inode.mode & 0o7777)
        else:
            raise ValueError(f"{path}: kind {kind} is not one a RAM disk of this port has")
        before[path] = (kind, inode.mode, inode.owner, inode.group, data)
        manifest[path] = line
    return before, manifest


def add_skeleton(path, wanted):
    """Lines the template lacks, by their target; returns those added."""
    text = path.read_text()
    have = {line.split("\t")[4] for line in text.splitlines() if line[:2] in ("d\t", "f\t") and line.count("\t") >= 4}
    added = [line for line in wanted if line.split("\t")[4] not in have]
    if added:
        text += ("" if text.endswith("\n") else "\n") + "\n".join(added) + "\n"
        if len(text.encode()) >= SKELETON_LIMIT:
            raise ValueError(f"etc/var.skel would be {len(text.encode())} bytes; init reads {SKELETON_LIMIT - 1}")
        path.write_text(text)
    return added


def build(args):
    if args.output.exists():
        raise SystemExit(f"refusing to overwrite {args.output}")
    firmware = {}
    if args.fw_dir is not None:
        result = preflight().check(args.fw_dir, args.cmdline or "")
        if not result["ok"]:
            raise SystemExit("the radio would not come up with these files and arguments:\n  " +
                             "\n  ".join(result["errors"]))
        for warning in result["warnings"]:
            print("warning:", warning)
        firmware = {path.name: path.read_bytes() for path in sorted(args.fw_dir.iterdir())
                    if path.is_file() and path.name != "manifest.json"}     # read_firmware_fat.py's own record
        firmware[WIFI_CONTROL] = plistlib.dumps({"ConfigureNewInterfaces": True})

    volume = Container(str(args.ramdisk)).volumes()[0]
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory) / "tree"
        tree.mkdir()
        before, manifest = extract(volume, tree)
        report = restore_jobs.restore(tree, args.stock_cache, args.features,
                                      restore_jobs.presence(args.programs, args.rootfs), args.allow,
                                      wifi=bool(firmware))
        changed = {"/xpc/launchd.plist", "/etc/var.skel"}
        (tree / "fw").mkdir(exist_ok=True)
        for name, data in firmware.items():
            path = tree / "fw" / name
            if path.exists() and path.read_bytes() != data:
                raise SystemExit(f"the RAM disk has another fw/{name} already")
            path.write_bytes(data)
            path.chmod(0o644)
        skeleton = add_skeleton(tree / "etc/var.skel", SKELETON + (WIFI_SKELETON if firmware else []))

        listing = Path(directory) / "manifest.tsv"
        listing.write_text("\n".join(manifest.values()) + "\n")
        image = Path(directory) / "ramdisk.apfs"
        subprocess.run([sys.executable, str(args.mkapfs), "-z", "--plain", "fw", "-o", str(image),
                        f"annibale={tree},manifest={listing}"], check=True, stdout=subprocess.DEVNULL)

        after = {path: (kind, inode.mode, inode.owner, inode.group,
                        None if kind == DIRECTORY else inode.symlink_target_bytes() if kind == LINK else inode.contents())
                 for path, kind, inode in walk(Container(str(image)).volumes()[0])}
        for path, entry in before.items():
            if path not in after:
                raise AssertionError(f"{path} is gone")
            if after[path][:4] != entry[:4] or (path not in changed and after[path][4] != entry[4]):
                raise AssertionError(f"{path} changed")
        new = set(after) - set(before)
        expected = {f"/LaunchDaemons/{key.rsplit('/', 1)[-1]}" for key in
                    plistlib.loads(after["/xpc/launchd.plist"][4])["LaunchDaemons"]} | \
                   {f"/fw/{name}" for name in firmware} | {"/fw"}
        if new - expected:
            raise AssertionError(f"unexpected new files: {sorted(new - expected)[:5]}")
        for key, job in plistlib.loads(after["/xpc/launchd.plist"][4])["LaunchDaemons"].items():
            name = f"/LaunchDaemons/{key.rsplit('/', 1)[-1]}"
            if name in new and plistlib.loads(after[name][4]) != job:
                raise AssertionError(f"{name} and the launchd cache disagree")
        for name, data in firmware.items():
            if after[f"/fw/{name}"][4] != data:
                raise AssertionError(f"fw/{name} did not survive")
        args.output.write_bytes(image.read_bytes())

    report.update({
        "source": {"bytes": args.ramdisk.stat().st_size, "sha256": digest(args.ramdisk)},
        "output": {"bytes": args.output.stat().st_size, "sha256": digest(args.output)},
        "entries_kept": len(before), "skeleton_added": skeleton,
        "firmware": {name: hashlib.sha256(data).hexdigest() for name, data in firmware.items()},
        "tested_on_device": False,
    })
    return report


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ramdisk", type=Path, required=True)
    parser.add_argument("--stock-cache", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--mkapfs", type=Path, required=True)
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--programs", type=Path)
    where.add_argument("--rootfs", type=Path)
    parser.add_argument("--allow", action="append", default=[], metavar="WORD")
    parser.add_argument("--fw-dir", type=Path, help="the phone's own PEACH files (read_firmware_fat.py)")
    parser.add_argument("--cmdline", help="with --fw-dir: the payload's kernel arguments, checked against the files")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.fw_dir is not None and not args.cmdline:
        parser.error("--fw-dir needs --cmdline")
    report = build(args)
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{args.output}: {report['output']['bytes']} bytes, sha256 {report['output']['sha256']}; "
          f"{report['registered_before']} jobs were registered, {report['added']} added, "
          f"{len(report['firmware'])} firmware files")


if __name__ == "__main__":
    main()
