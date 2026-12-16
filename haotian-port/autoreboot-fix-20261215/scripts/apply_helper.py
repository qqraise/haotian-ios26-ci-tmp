#!/usr/bin/env python3
"""Restore normal lock policy in helper init; never seed Don't Lock Ever.

Usage: apply_helper.py HELPER_SRC_DIR
The old diagnostic replaced persistent SpringBoard preferences. Remove its hook
and add conservative recovery before launchd starts.
"""
from pathlib import Path
import sys

ANCHOR_FUNC = "static int\nmount_writable(void)\n{\n"
ANCHOR_CALL = "\tif (ok && persist) {\n\t\tpersist_boot_marker();\n\t}\n"
CALL = "\thaotian_restore_lock_preferences();\n"


def transform(text):
    if "static void\nspringboard_disable_autolock(void)" in text:
        start = text.index("static void\nspringboard_disable_autolock(void)")
        end = text.index(ANCHOR_FUNC, start)
        text = text[:start] + text[end:]
        text = text.replace("\tspringboard_disable_autolock();\n", "")
    if "static void\nhaotian_restore_lock_preferences(void)" in text:
        return text
    recovery = Path(__file__).resolve().parents[2] / "display-lock/restore_lock_preferences.inc"
    if text.count(ANCHOR_FUNC) != 1 or text.count(ANCHOR_CALL) != 1:
        raise ValueError("mount_writable/persist_boot_marker anchor is not unique")
    text = text.replace(ANCHOR_FUNC, recovery.read_text() + "\n" + ANCHOR_FUNC, 1)
    return text.replace(ANCHOR_CALL, ANCHOR_CALL + CALL, 1)


def main():
    path = Path(sys.argv[1]) / "init_mount.inc"
    path.write_text(transform(path.read_text()))
    print("normal lock policy + conservative recovery:", path)


if __name__ == "__main__":
    main()
