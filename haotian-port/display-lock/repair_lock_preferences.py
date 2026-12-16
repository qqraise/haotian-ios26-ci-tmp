#!/usr/bin/env python3
"""Offline recovery for the old diagnostic plist, including binary plists.

Run against a mounted iOS Data volume while SpringBoard/cfprefsd are stopped:
  python3 repair_lock_preferences.py /mount/private/var/mobile/Library/Preferences/com.apple.springboard.plist --apply
Without --apply, only report whether the complete diagnostic signature matches.
"""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import tempfile

DIAGNOSTIC = {
    'SBDontLockEver': True,
    'SBDisableAutoDim': True,
    'SBDisableAutoDimOrLockOnAC': True,
    'SBAutoLockTime': -1,
    'SBAutoDimTime': -1,
}


def restore(path, apply=False):
    path = Path(path)
    blob = path.read_bytes()
    data = plistlib.loads(blob)
    if not isinstance(data, dict) or not all(
            type(data.get(key)) is type(value) and data[key] == value
            for key, value in DIAGNOSTIC.items()):
        return False
    if not apply:
        return True
    backup = path.with_name(path.name + '.haotian-autolock-backup')
    # Never overwrite a prior backup, and write the original bytes before editing.
    with backup.open('xb') as file:
        file.write(blob)
        file.flush()
        os.fsync(file.fileno())
    shutil.copystat(path, backup)
    stat = path.stat()
    if os.geteuid() == 0:
        os.chown(backup, stat.st_uid, stat.st_gid)
    for key in DIAGNOSTIC:
        del data[key]
    fmt = plistlib.FMT_BINARY if blob.startswith(b'bplist00') else plistlib.FMT_XML
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(plistlib.dumps(data, fmt=fmt, sort_keys=False))
            file.flush()
            os.fsync(file.fileno())
        os.chmod(name, stat.st_mode & 0o7777)
        if os.geteuid() == 0:
            os.chown(name, stat.st_uid, stat.st_gid)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plist', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    matched = restore(args.plist, args.apply)
    print('diagnostic signature:', matched, 'applied:', matched and args.apply)
