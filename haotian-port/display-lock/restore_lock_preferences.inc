/* Before launchd: back up only the exact file written by the old autolock diagnostic.
 * Do not overwrite user preferences or disable manual/automatic lock.
 */
static void
haotian_restore_lock_preferences(void)
{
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
	static const char backup[] = "/private/var/mobile/Library/Preferences/com.apple.springboard.plist.haotian-autolock-backup";
	char data[sizeof(plist)];
	struct stat st;
	int fd = open(path, O_RDONLY, 0);
	if (fd < 0) return;
	/* One extra byte prevents matching a file with appended user settings. */
	ssize_t n = read(fd, data, sizeof(data));
	close(fd);
	if (n != (ssize_t)(sizeof(plist) - 1) || memcmp(data, plist, sizeof(plist) - 1) != 0) return;
	if (stat(backup, &st) == 0 || errno != ENOENT) {
		printf("  LOCK-PREFS: existing backup; manual recovery required\n");
		return;
	}
	if (rename(path, backup) != 0) {
		printf("  LOCK-PREFS: restore failed: %s\n", strerror(errno));
		return;
	}
	printf("  LOCK-PREFS: restored system lock defaults; diagnostic plist backed up\n");
}

