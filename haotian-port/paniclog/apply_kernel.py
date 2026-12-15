"""Persist this kernel's panic log into the `rawdump` partition when darwin_nvram is absent.

The port has no darwin_nvram partition, so a panic's text (written by loader_return.c through
annibale_klog_write -> ufs_part_io with interrupts off) is lost on the reset. The phone does have
the 37.5 MiB `rawdump` GPT partition (its first 2 MiB are allowed by the diagnostic loader).
When no darwin_nvram exists:
  - klog_place() places the panic log at offset 0 of the partition named "rawdump";
  - ufs_write_allowed() accepts whole-block writes to that partition only at offset 0 and <= 2 MiB;
  - ufs_part_io() in an interrupts-off context polls the loader's shared UFS mailbox (the loader
    core keeps serving block_poll while XNU runs) instead of requiring the native controller.
The payload read is a diagnostic: after the reset, `oem partread rawdump 0 <len>` shows the text.
Boot-arg/darwin_nvram behavior is unchanged whenever darwin_nvram exists.
"""
from pathlib import Path
import sys


def once(text, old, new, what):
    if text.count(old) != 1:
        raise ValueError(f"{what}: expected 1 occurrence, found {text.count(old)}")
    return text.replace(old, new, 1)


def patch_ufs(text):
    text = once(text,
        "static int ufs_darwin_part = -1, ufs_darwin_var_part = -1, ufs_darwin_nvram_part = -1;",
        "static int ufs_darwin_part = -1, ufs_darwin_var_part = -1, ufs_darwin_nvram_part = -1, ufs_panic_part = -1;",
        "ufs partition declaration")
    helper = r'''
/* A polled whole-block write into the rawdump partition from an interrupts-off panic context:
 * no mutex and no IOSleep, just the loader's shared mailbox answered by the other core. */
static int
ufs_request_polled_write(uint32_t part, uint64_t offset, const uint8_t *src, uint64_t len)
{
	uint64_t nbs = ufs_page->part[part].block_size, per, started, waited_ns, bytes = len;
	int err;

	if (ufs_dead || len == 0 || offset % nbs != 0 || len % nbs != 0) {
		return EIO;
	}
	if (offset > ufs_page->part[part].blocks * nbs || len > ufs_page->part[part].blocks * nbs - offset) {
		return EFBIG;
	}
	per = ufs_buffer_size / nbs;
	while (len > 0) {
		uint64_t count = len / nbs;
		uint32_t seq;

		if (count > per) {
			count = per;
		}
		if (count == 0) {
			return EINVAL;
		}
		memcpy(ufs_buffer, src, (size_t)(count * nbs));
		FlushPoC_DcacheRegion((vm_offset_t)ufs_buffer, (size_t)(count * nbs));
		seq = ++ufs_seq;
		ufs_page->ask.part = part;
		ufs_page->ask.lba = offset / nbs;
		ufs_page->ask.count = count;
		ufs_page->ask.op = BLOCK_OP_WRITE;
		__asm__ volatile ("dmb sy" ::: "memory");
		ufs_page->ask.request = seq;
		__asm__ volatile ("dmb sy" ::: "memory");
		started = mach_absolute_time();
		while (ufs_page->answer.answered != seq) {
			absolutetime_to_nanoseconds(mach_absolute_time() - started, &waited_ns);
			if (waited_ns > 1500000000ULL) {
				ufs_dead = true;
				ufs_write_errors++;
				return EIO;
			}
			__builtin_arm_yield();
		}
		__asm__ volatile ("dmb sy" ::: "memory");
		err = (int)ufs_page->answer.status;
		if (err != 0) {
			ufs_write_errors++;
			return EIO;
		}
		offset += count * nbs;
		src += count * nbs;
		len -= count * nbs;
	}
	ufs_writes++;
	ufs_write_bytes += bytes;
	return 0;
}

'''
    anchor = "/* One of this driver's devices (block or character): a request to it costs tens of microseconds */\nbool\nannibale_ufs_dev(dev_t dev)"
    text = once(text, anchor, helper + anchor, "annibale_ufs_dev anchor")
    old = '''\t\tif (strcmp((const char *)ufs_page->part[i].name, "darwin_nvram") == 0 &&
\t\t    ufs_part_bytes(i) >= NVRAM_KLOG_AT + NVRAM_KLOG_MAX) {
\t\t\tufs_darwin_nvram_part = (int)i;
\t\t}
'''
    new = old + '''\t\t/* Without darwin_nvram the panic log goes to the rawdump partition instead. */
\t\tif (strcmp((const char *)ufs_page->part[i].name, "rawdump") == 0 && ufs_part_bytes(i) >= 4096u) {
\t\t\tufs_panic_part = (int)i;
\t\t}
'''
    text = once(text, old, new, "darwin_nvram scan block")
    return text


def patch_rw(text):
    old = '''\tif (!ufs_ready || part >= ufs_parts ||
\t    ((int)part != ufs_darwin_var_part && (int)part != ufs_darwin_nvram_part)) {
\t\tufs_write_refused++;
\t\treturn EROFS;
\t}
'''
    new = '''\tif (!ufs_ready || part >= ufs_parts ||
\t    ((int)part != ufs_darwin_var_part && (int)part != ufs_darwin_nvram_part &&
\t     ((int)part != ufs_panic_part || ufs_darwin_nvram_part >= 0 || offset != 0 || len > (2ULL << 20)))) {
\t\tufs_write_refused++;
\t\treturn EROFS;
\t}
'''
    text = once(text, old, new, "ufs_write_allowed gate")
    old = '''\t\tint error = write ? ufs_write_allowed(part, offset, len) : EBUSY;

\t\tif (error == 0 && !(ufs_native_on && ufs_lun[part] != 0xff)) {
\t\t\terror = EBUSY;
\t\t}
\t\treturn error != 0 ? error :
\t\t       ufshc_write_polled(ufs_lun[part], ufs_lun_offset[part] + offset, (const uint8_t *)buf, len);
'''
    new = '''\t\tint error = write ? ufs_write_allowed(part, offset, len) : EBUSY;

\t\tif (error != 0) {
\t\t\treturn error;
\t\t}
\t\tif (ufs_native_on && ufs_lun[part] != 0xff) {
\t\t\treturn ufshc_write_polled(ufs_lun[part], ufs_lun_offset[part] + offset, (const uint8_t *)buf, len);
\t\t}
\t\tif ((int)part == ufs_panic_part) {
\t\t\treturn ufs_request_polled_write(part, offset, (const uint8_t *)buf, len);
\t\t}
\t\treturn EBUSY;
'''
    text = once(text, old, new, "ufs_part_io interrupts-off branch")
    return text


def patch_nvram(text):
    old = '''\tif (!ufs_ready || ufs_darwin_nvram_part < 0) {
\t\treturn false;
\t}
\t*part = (uint32_t)ufs_darwin_nvram_part;
\t*at = NVRAM_KLOG_AT;
\treturn true;
'''
    new = '''\tif (!ufs_ready) {
\t\treturn false;
\t}
\tif (ufs_darwin_nvram_part >= 0) {
\t\t*part = (uint32_t)ufs_darwin_nvram_part;
\t\t*at = NVRAM_KLOG_AT;
\t\treturn true;
\t}
\t/* No darwin_nvram: the panic text is kept in the rawdump partition, at its start. */
\tif (ufs_panic_part >= 0) {
\t\t*part = (uint32_t)ufs_panic_part;
\t\t*at = 0;
\t\treturn true;
\t}
\treturn false;
'''
    return once(text, old, new, "klog_place fallback")


def main():
    root = Path(sys.argv[1])
    changed = []
    for tree in ("xnu/files/bsd/dev/annibale", "xnu-src/xnu-12377.121.6/bsd/dev/annibale"):
        d = root / tree
        if not d.is_dir():
            continue
        for name, fn in (("annibale_ufs.c", patch_ufs), ("annibale_ufs_rw.inc", patch_rw), ("annibale_nvram.inc", patch_nvram)):
            p = d / name
            text = p.read_text(encoding="utf-8")
            if "ufs_panic_part" in text and name == "annibale_ufs.c" or (
                    name == "annibale_ufs_rw.inc" and "part != ufs_panic_part" in text) or (
                    name == "annibale_nvram.inc" and "ufs_panic_part >= 0" in text):
                print("already patched:", p)
                continue
            p.write_text(fn(text), encoding="utf-8")
            changed.append(str(p))
    if len(changed) != 6:
        raise SystemExit(f"expected 6 changed files (two trees x 3), got {len(changed)}: {changed}")
    for c in changed:
        print(c)


if __name__ == "__main__":
    main()
