#!/usr/bin/env python3
"""Merge the 128 compiled UniXNU Ath12kWifi objects into one relocatable object.

usage: merge_component.py OBJECT_DIR OUTPUT.o
"""
from pathlib import Path
import subprocess
import sys


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: merge_component.py OBJECT_DIR OUTPUT.o")
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    objects = sorted(src.glob("*.o"))
    if len(objects) < 100:
        raise SystemExit(f"{src}: expected ~128 objects, found {len(objects)}")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ld", "-r", "-arch", "arm64", "-o", str(out), *map(str, objects)], check=True)
    print(f"merged {len(objects)} objects -> {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
