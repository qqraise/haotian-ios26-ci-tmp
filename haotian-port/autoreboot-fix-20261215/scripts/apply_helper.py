#!/usr/bin/env python3
"""Patch the helper init source (init_mount.inc) to disable SpringBoard auto-lock and idle sleep.

Inserted into mount_writable() right after the data volume is mounted: before launchd starts,
write the SpringBoard preference domain (mobile uid 501) with Auto-Lock "Never", auto-dim off
and "don't lock ever" set, so the idle screen-off path (which resets this port to Android) is
not entered.

usage: apply_helper.py HELPER_SRC_DIR
"""
import pathlib
import sys

FUNC = r'''/*
 * Auto-lock / idle sleep: this port has no working system sleep path, so when SpringBoard's idle
 * timer locks the screen (backlight -> 0) the following sleep resets the phone to Android ~30 s
 * later. Seed the SpringBoard preference domain before launchd starts: Auto-Lock Never
 * (SBAutoLockTime = -1), no auto-dim, SBDontLockEver. The file is owned by mobile (501).
 */
static void
springboard_disable_autolock(void)
{
	static const char dir[] = "/private/var/mobile/Library/Preferences";
	static const char path[] = "/private/var/mobile/Library/Preferences/com.apple.springboard.plist";
	static const char plist[] =
	    "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
	    "<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n"
	    "<plist version=\"1.0\">\n"
	    "<dict>\n"
	    "\t<key>SBDontLockEver</key><true/>\n"
	    "\t<key>SBDisableAutoDim</key><true/>\n"
	    "\t<key>SBDisableAutoDimOrLockOnAC</key><true/>\n"
	    "\t<key>SBAutoLockTime</key><integer>-1</integer>\n"
	    "\t<key>SBAutoDimTime</key><integer>-1</integer>\n"
	    "</dict>\n"
	    "</plist>\n";
	int fd;
	ssize_t n;

	(void)mkdir(dir, 0755);
	(void)chown(dir, 501, 501);
	(void)unlink(path);
	fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if (fd < 0) {
		printf("  AUTOLOCK: cannot write %s: %s\n", path, strerror(errno));
		return;
	}
	n = write(fd, plist, sizeof(plist) - 1);
	close(fd);
	(void)chown(path, 501, 501);
	(void)chmod(path, 0644);
	printf("  AUTOLOCK: wrote %s (%zd bytes; SBDontLockEver=1 SBAutoLockTime=-1)\n", path, n);
}

'''

ANCHOR_FUNC = "static int\nmount_writable(void)\n{\n"
ANCHOR_CALL = "\tif (ok && persist) {\n\t\tpersist_boot_marker();\n\t}\n"
CALL = "\tspringboard_disable_autolock();\n"


def main():
    root = pathlib.Path(sys.argv[1])
    path = root / "init_mount.inc"
    text = path.read_text(encoding="utf-8")
    if "springboard_disable_autolock" in text:
        print("already patched:", path)
        return
    if text.count(ANCHOR_FUNC) != 1:
        raise SystemExit("mount_writable anchor not found exactly once")
    if text.count(ANCHOR_CALL) != 1:
        raise SystemExit("persist_boot_marker call anchor not found exactly once")
    text = text.replace(ANCHOR_FUNC, FUNC + ANCHOR_FUNC, 1)
    text = text.replace(ANCHOR_CALL, ANCHOR_CALL + CALL, 1)
    path.write_text(text, encoding="utf-8")
    print("patched:", path, "bytes:", len(text))


if __name__ == "__main__":
    main()
