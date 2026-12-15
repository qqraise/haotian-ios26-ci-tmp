/* Opt-in DSU views. dsu_system is read only; darwin_var (the DSU userdata_gsi slot) is writable. */
#include "extent_read.h"
#include "extent_write.h"

static struct dsu_read_extent dsu_read_map[DSU_MAX_EXTENTS];
static efi_block_io *dsu_backing;
static unsigned dsu_read_count;
static uint64_t dsu_read_bytes, dsu_backing_bytes, dsu_read_calls, dsu_read_total;
static efi_status dsu_backing_status;
static efi_block_media dsu_media;
static efi_block_io dsu_bio;

/* The writable data slot view: logical bytes of userdata_gsi, mapped onto its own extents. */
static struct dsu_read_extent dsu_var_map[DSU_MAX_EXTENTS];
static unsigned dsu_var_count;
static uint64_t dsu_var_logical_bytes, dsu_var_write_calls, dsu_var_write_total, dsu_var_write_errors;
static efi_block_media dsu_var_media;
static efi_block_io dsu_var_bio;
static int dsu_var_patch_armed;
static uint64_t dsu_var_patch_offset;

static int
dsu_backing_read_bytes(void *context, uint64_t offset, uint8_t *dst, uint64_t length)
{
	(void)context;
	uint64_t bs = dsu_backing->media->block_size;
	if (offset % bs || length % bs) return -1;
	dsu_backing_status = dsu_backing->read_blocks(dsu_backing,
	    dsu_backing->media->media_id, offset / bs, length, dst);
	return EFI_ERROR(dsu_backing_status) ? -2 : 0;
}

static int
dsu_backing_write_bytes(void *context, uint64_t offset, const uint8_t *src, uint64_t length)
{
	(void)context;
	uint64_t bs = dsu_backing->media->block_size;
	if (offset % bs || length % bs) return -1;
	dsu_backing_status = dsu_backing->write_blocks(dsu_backing,
	    dsu_backing->media->media_id, offset / bs, length, (void *)src);
	return EFI_ERROR(dsu_backing_status) ? -2 : 0;
}

static efi_status EFIAPI
dsu_read_blocks(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buf)
{
	if (!dsu_demand_on || self != &dsu_bio || media_id != dsu_media.media_id || buf == NULL ||
	    size == 0 || size > BLOCK_BUFFER_SIZE || size % 4096 || lba >= dsu_read_bytes / 4096 ||
	    size / 4096 > dsu_read_bytes / 4096 - lba) return EFI_ERROR_BIT | 2;
	int error = dsu_map_read(dsu_read_map, dsu_read_count, dsu_read_bytes, dsu_backing_bytes,
	    lba * 4096, buf, size, dsu_backing_read_bytes, NULL);
	if (error) return error == -2 ? dsu_backing_status : EFI_ERROR_BIT | 2;
	dsu_read_calls++;
	dsu_read_total += size;
	return 0;
}

static efi_status EFIAPI
dsu_refuse_write(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buf)
{
	(void)self; (void)media_id; (void)lba; (void)size; (void)buf;
	return EFI_ERROR_BIT | 8; /* EFI_WRITE_PROTECTED; no backing method is called. */
}

static efi_status EFIAPI
dsu_var_read_blocks(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buf)
{
	if (!dsu_demand_on || self != &dsu_var_bio || media_id != dsu_var_media.media_id || buf == NULL ||
	    size == 0 || size > BLOCK_BUFFER_SIZE || size % 4096 || lba >= dsu_var_logical_bytes / 4096 ||
	    size / 4096 > dsu_var_logical_bytes / 4096 - lba) return EFI_ERROR_BIT | 2;
	int error = dsu_map_read(dsu_var_map, dsu_var_count, dsu_var_logical_bytes, dsu_backing_bytes,
	    lba * 4096, buf, size, dsu_backing_read_bytes, NULL);
	if (error) return error == -2 ? dsu_backing_status : EFI_ERROR_BIT | 2;
	dsu_read_calls++;
	dsu_read_total += size;
	return 0;
}

static efi_status EFIAPI
dsu_var_write_blocks(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buf)
{
	if (!dsu_demand_on || !dsu_var_count || self != &dsu_var_bio || media_id != dsu_var_media.media_id ||
	    buf == NULL || size == 0 || size > BLOCK_BUFFER_SIZE || size % 4096 ||
	    lba >= dsu_var_logical_bytes / 4096 || size / 4096 > dsu_var_logical_bytes / 4096 - lba) {
		dsu_var_write_errors++;
		return EFI_ERROR_BIT | 2;
	}
	int error = dsu_map_write(dsu_var_map, dsu_var_count, dsu_var_logical_bytes, dsu_backing_bytes,
	    lba * 4096, (const uint8_t *)buf, size, dsu_backing_write_bytes, NULL);
	if (error) {
		dsu_var_write_errors++;
		return error == -2 ? (EFI_ERROR_BIT | 1) : (EFI_ERROR_BIT | 2);
	}
	dsu_var_write_calls++;
	dsu_var_write_total += size;
	return 0;
}

static efi_status EFIAPI
dsu_var_flush_blocks(efi_block_io *self)
{
	(void)self;
	if (dsu_backing != NULL && dsu_backing->flush_blocks != NULL) {
		return dsu_backing->flush_blocks(dsu_backing);
	}
	return 0;
}

/* Append (or confirm) one synthetic entry in the loader's shared block table. -1 on collision/full. */
static int
dsu_register_part(const char *name, uint64_t blocks, efi_block_io *bio)
{
	uint32_t part, n = block_shared.parts;

	if (blocks == 0 || n > BLOCK_MAX_PARTS) return -1;
	for (part = 0; part < n; part++) {
		if (str_eq(block_shared.part[part].name, name)) {
			if (block_bios[part] != bio) return -1;
			goto found;
		}
	}
	if (n >= BLOCK_MAX_PARTS) return -1;
	part = n;
	block_shared.parts = n + 1;
found:
	memset(&block_shared.part[part], 0, sizeof(block_shared.part[part]));
	for (unsigned char x = 0; x < 35 && name[x] != 0; x++) {
		block_shared.part[part].name[x] = name[x];
	}
	block_shared.part[part].blocks = blocks;
	block_shared.part[part].block_size = 4096;
	block_shared.part[part].unit = 0xffff; /* Not contiguous on any UFS LUN; never a native GPT mapping. */
	block_shared.part[part].lun = 0xff;
	block_bios[part] = bio;
	return (int)part;
}

static int
dsu_demand_register(void)
{
	if (!dsu_demand_on) return 1;
	int sys = dsu_register_part("dsu_system", dsu_read_bytes / 4096, &dsu_bio);
	if (sys < 0) return 0;
	int var = -1;
	if (dsu_var_count != 0 && dsu_var_logical_bytes != 0) {
		var = dsu_register_part("darwin_var", dsu_var_logical_bytes / 4096, &dsu_var_bio);
		if (var < 0) return 0;
	}
	/* Only the DSU data slot may take mailbox writes; the system slot and NVRAM never do. */
	block_darwin_var_part = var;
	block_darwin_nvram_part = -1;
	/* This mode exclusively uses the loader's existing mailbox. */
	memset(&block_shared.native, 0, sizeof(block_shared.native));
	clean_dcache((uint64_t)(uintptr_t)&block_shared,
	    (uint64_t)(uintptr_t)&block_shared + sizeof(block_shared));
	print("dsu: demand view %d: %d bytes, %d extents, read only; %d reads, %d bytes served\n",
	    (uint64_t)sys, dsu_read_bytes, (uint64_t)dsu_read_count, dsu_read_calls, dsu_read_total);
	if (var >= 0) {
		print("dsu: darwin_var view %d: %d bytes in %d writable extents (userdata_gsi)\n",
		    (uint64_t)var, dsu_var_logical_bytes, (uint64_t)dsu_var_count);
	}
	return 1;
}

static int
dsu_demand_hex(const char **text, uint64_t *out)
{
	unsigned digits = 0;
	uint64_t n = 0;
	while (**text) {
		char c = **text;
		unsigned v = c >= '0' && c <= '9' ? c - '0' :
		    c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : 16;
		if (v == 16) break;
		if (++digits > 16) return 0;
		n = (n << 4) | v;
		(*text)++;
	}
	*out = n;
	return digits != 0;
}

static void
dsu_demand_command(const char *text)
{
	uint64_t expected;
	efi_block_io *data;
	if (dsu_demand_on || running_live != NULL || kernel_resources_held || !dsu_demand_hex(&text, &expected) ||
	    *text || expected == 0) {
		fb_reply("FAIL", "expected pinned metadata fingerprint, while idle");
		return;
	}
	uint64_t previous = dsu_required_fingerprint;
	dsu_required_fingerprint = expected;
	if (!dsu_find(&data) || data->media->block_size != 4096 || dsu_bytes % 4096 ||
	    dsu_var_bytes % 4096) {
		dsu_required_fingerprint = previous;
		fb_reply("FAIL", "pinned, aligned DSU metadata not found");
		return;
	}
	for (unsigned i = 0; i < dsu_extents; i++) {
		if ((dsu_extent[i].sector & 7) || (dsu_extent[i].count & 7)) {
			dsu_required_fingerprint = previous;
			fb_reply("FAIL", "DSU extents are not 4 KB aligned");
			return;
		}
	}
	for (unsigned i = 0; i < dsu_var_extents; i++) {
		if ((dsu_var_extent[i].sector & 7) || (dsu_var_extent[i].count & 7)) {
			dsu_required_fingerprint = previous;
			fb_reply("FAIL", "DSU userdata extents are not 4 KB aligned");
			return;
		}
	}
	uint64_t at = 0;
	for (unsigned i = 0; i < dsu_extents; i++) {
		dsu_read_map[i].first = at;
		dsu_read_map[i].bytes = dsu_extent[i].count * 512;
		dsu_read_map[i].userdata_offset = dsu_extent[i].sector * 512;
		at += dsu_read_map[i].bytes;
	}
	if (at != dsu_bytes) {
		dsu_required_fingerprint = previous;
		fb_reply("FAIL", "DSU system size mismatch");
		return;
	}
	uint64_t var_at = 0;
	for (unsigned i = 0; i < dsu_var_extents; i++) {
		dsu_var_map[i].first = var_at;
		dsu_var_map[i].bytes = dsu_var_extent[i].count * 512;
		dsu_var_map[i].userdata_offset = dsu_var_extent[i].sector * 512;
		var_at += dsu_var_map[i].bytes;
	}
	if (var_at != dsu_var_bytes) {
		dsu_required_fingerprint = previous;
		fb_reply("FAIL", "DSU userdata size mismatch");
		return;
	}
	dsu_backing = data;
	dsu_backing_bytes = (data->media->last_block + 1) * 4096;
	dsu_read_count = dsu_extents;
	dsu_read_bytes = at;
	memset(&dsu_media, 0, sizeof(dsu_media));
	dsu_media.media_id = 0x44535531;
	dsu_media.present = dsu_media.logical = dsu_media.read_only = 1;
	dsu_media.block_size = dsu_media.io_align = 4096;
	dsu_media.last_block = at / 4096 - 1;
	memset(&dsu_bio, 0, sizeof(dsu_bio));
	dsu_bio.media = &dsu_media;
	dsu_bio.read_blocks = dsu_read_blocks;
	dsu_bio.write_blocks = dsu_refuse_write;

	dsu_var_count = dsu_var_extents;
	dsu_var_logical_bytes = var_at;
	dsu_var_write_calls = dsu_var_write_total = dsu_var_write_errors = 0;
	memset(&dsu_var_media, 0, sizeof(dsu_var_media));
	memset(&dsu_var_bio, 0, sizeof(dsu_var_bio));
	if (var_at != 0) {
		dsu_var_media.media_id = 0x44535532;
		dsu_var_media.present = dsu_var_media.logical = 1;
		dsu_var_media.read_only = 0;
		dsu_var_media.block_size = dsu_var_media.io_align = 4096;
		dsu_var_media.last_block = var_at / 4096 - 1;
		dsu_var_bio.media = &dsu_var_media;
		dsu_var_bio.read_blocks = dsu_var_read_blocks;
		dsu_var_bio.write_blocks = dsu_var_write_blocks;
		dsu_var_bio.flush_blocks = dsu_var_flush_blocks;
	}
	dsu_demand_on = 1;
	resident_rd_size = 0; /* No system image is resident; the small bootstrap is a payload entry. */
	if (!block_enabled || !dsu_demand_register()) {
		dsu_demand_on = 0;
		fb_reply("FAIL", "no room for DSU virtual device");
		return;
	}
	fb_reply("OKAY", var_at != 0 ? "DSU demand reads enabled; darwin_var writable" : "DSU demand reads enabled, read only");
}

static void
dsu_demand_stage_read(const char *text)
{
	uint64_t offset, length;
	staged_len = 0;
	if (running_live != NULL || kernel_resources_held || !dsu_demand_on ||
	    !dsu_demand_hex(&text, &offset) || *text++ != ' ' ||
	    !dsu_demand_hex(&text, &length) || *text || offset % 4096 || length % 4096) {
		fb_reply("FAIL", "expected aligned OFFSET LENGTH after demand bind");
		return;
	}
	efi_status s = dsu_read_blocks(&dsu_bio, dsu_media.media_id, offset / 4096, length, block_buffer);
	if (EFI_ERROR(s)) {
		fb_reply("FAIL", "DSU read failed or outside image");
		return;
	}
	flush_dcache((uint64_t)(uintptr_t)block_buffer, (uint64_t)(uintptr_t)block_buffer + length);
	staged_data = (const char *)block_buffer;
	staged_len = length;
	fb_reply("OKAY", "");
}

/*
 * "oem dsu varpatch OFFSET" (hex): the next download (whole 4 KB blocks) replaces those bytes of
 * userdata_gsi and nowhere else. Every piece is read back and compared before OKAY.
 */
static void
dsu_var_patch_command(const char *text)
{
	uint64_t offset;
	if (running_live != NULL || kernel_resources_held || !dsu_demand_on || dsu_var_count == 0 ||
	    !dsu_demand_hex(&text, &offset) || *text || offset % 4096 || offset >= dsu_var_logical_bytes) {
		fb_reply("FAIL", "expected aligned OFFSET inside the bound userdata_gsi view");
		return;
	}
	dsu_var_patch_offset = offset;
	dsu_var_patch_armed = 1;
	fb_reply("OKAY", "");
}

/* Called from the download path for an armed "oem dsu varpatch"; 1 if all went in and read back. */
static int
dsu_var_write_image(uint64_t offset, const uint8_t *src, uint64_t n)
{
	if (!dsu_demand_on || dsu_var_count == 0 || src == NULL || n == 0 || offset % 4096 || n % 4096 ||
	    offset > dsu_var_logical_bytes || n > dsu_var_logical_bytes - offset) {
		print("dsu: var patch at %x of %d bytes: not whole blocks inside userdata_gsi\n", offset, n);
		return 0;
	}
	flush_dcache((uint64_t)(uintptr_t)src, (uint64_t)(uintptr_t)src + n);
	efi_status s = dsu_var_write_blocks(&dsu_var_bio, dsu_var_media.media_id, offset / 4096, n, (void *)src);
	if (!EFI_ERROR(s)) {
		s = dsu_var_flush_blocks(&dsu_var_bio);
	}
	if (EFI_ERROR(s)) {
		print("dsu: var patch: write at %x of %d bytes failed (status %x)\n", offset, n, (uint64_t)s);
		return 0;
	}
	uint64_t done = 0;
	while (done < n) {
		uint64_t piece = n - done;
		if (piece > sizeof(ufs_buffer)) piece = sizeof(ufs_buffer);
		piece -= piece % 4096;
		s = dsu_var_read_blocks(&dsu_var_bio, dsu_var_media.media_id, (offset + done) / 4096, piece, ufs_buffer);
		if (EFI_ERROR(s) || memcmp(ufs_buffer, src + done, (size_t)piece) != 0) {
			print("dsu: var patch: read back differs at %x of %d bytes\n", offset + done, piece);
			return 0;
		}
		done += piece;
	}
	print("dsu: userdata_gsi patched %d bytes at %x, read back the same; %d writes, %d bytes total\n",
	    n, offset, dsu_var_write_calls, dsu_var_write_total);
	return 1;
}

/* "oem dsu varzero": zero every block of the bound userdata_gsi slot, nothing else. */
static void
dsu_var_zero_command(void)
{
	if (running_live != NULL || kernel_resources_held || !dsu_demand_on || dsu_var_count == 0 ||
	    dsu_backing == NULL || dsu_backing->media->block_size != 4096) {
		fb_reply("FAIL", "bind a writable DSU demand view while idle first");
		return;
	}
	memset(block_buffer, 0, BLOCK_BUFFER_SIZE);
	flush_dcache((uint64_t)(uintptr_t)block_buffer, (uint64_t)(uintptr_t)block_buffer + BLOCK_BUFFER_SIZE);
	uint64_t t0 = READ_SYSREG(CNTVCT_EL0), total = 0;
	for (unsigned x = 0; x < dsu_var_extents; x++) {
		uint64_t start = dsu_var_extent[x].sector * 512, left = dsu_var_extent[x].count * 512;
		while (left > 0) {
			uint64_t piece = left < BLOCK_BUFFER_SIZE ? left : BLOCK_BUFFER_SIZE;
			efi_status s = dsu_backing->write_blocks(dsu_backing, dsu_backing->media->media_id,
			    start / 4096, piece, block_buffer);
			if (EFI_ERROR(s)) {
				print("dsu: var zero failed at sector %x (%d bytes, status %x)\n", start, piece, (uint64_t)s);
				fb_reply("FAIL", "userdata_gsi zero failed");
				return;
			}
			start += piece;
			left -= piece;
			total += piece;
		}
	}
	efi_status fs = dsu_backing->flush_blocks != NULL ? dsu_backing->flush_blocks(dsu_backing) : 0;
	if (EFI_ERROR(fs)) {
		fb_reply("FAIL", "userdata_gsi flush failed");
		return;
	}
	print("dsu: userdata_gsi zeroed: %d bytes in %d extents in %d ms\n", total, (uint64_t)dsu_var_extents,
	    (READ_SYSREG(CNTVCT_EL0) - t0) / (READ_SYSREG(CNTFRQ_EL0) / 1000));
	fb_reply("OKAY", "userdata_gsi zeroed");
}

static void
dsu_var_stage_read(const char *text)
{
	uint64_t offset, length;
	staged_len = 0;
	if (running_live != NULL || kernel_resources_held || !dsu_demand_on || dsu_var_count == 0 ||
	    !dsu_demand_hex(&text, &offset) || *text++ != ' ' ||
	    !dsu_demand_hex(&text, &length) || *text || offset % 4096 || length == 0 ||
	    length > BLOCK_BUFFER_SIZE || offset > dsu_var_logical_bytes ||
	    length > dsu_var_logical_bytes - offset) {
		fb_reply("FAIL", "expected aligned OFFSET LENGTH inside userdata_gsi");
		return;
	}
	efi_status s = dsu_var_read_blocks(&dsu_var_bio, dsu_var_media.media_id, offset / 4096, length, block_buffer);
	if (EFI_ERROR(s)) {
		fb_reply("FAIL", "DSU userdata read failed");
		return;
	}
	flush_dcache((uint64_t)(uintptr_t)block_buffer, (uint64_t)(uintptr_t)block_buffer + length);
	staged_data = (const char *)block_buffer;
	staged_len = length;
	fb_reply("OKAY", "");
}

/* "oem partread NAME OFFSET LENGTH" (hex): stage a read-only span of one GPT/loader partition. */
static void
dsu_part_stage_read(const char *text)
{
	char name[36];
	unsigned n = 0;
	uint64_t offset, length;
	while (*text != 0 && *text != ' ' && n + 1 < sizeof(name)) name[n++] = *text++;
	name[n] = 0;
	if (n == 0 || *text++ != ' ' || !dsu_demand_hex(&text, &offset) || *text++ != ' ' ||
	    !dsu_demand_hex(&text, &length) || *text || !block_enabled || length == 0 ||
	    length > BLOCK_BUFFER_SIZE) {
		fb_reply("FAIL", "expected NAME OFFSET LENGTH (hex) for one partition");
		return;
	}
	staged_len = 0;
	uint32_t part;
	for (part = 0; part < block_shared.parts; part++) {
		if (str_eq(block_shared.part[part].name, name)) break;
	}
	if (part >= block_shared.parts || block_bios[part] == NULL) {
		fb_reply("FAIL", "no such partition");
		return;
	}
	uint64_t bs = block_shared.part[part].block_size, total = block_shared.part[part].blocks * bs;
	if (bs == 0 || offset % bs || length % bs || offset > total || length > total - offset) {
		fb_reply("FAIL", "unaligned or out of partition");
		return;
	}
	if (EFI_ERROR(block_bios[part]->read_blocks(block_bios[part], block_bios[part]->media->media_id,
	    offset / bs, length, block_buffer))) {
		fb_reply("FAIL", "partition read failed");
		return;
	}
	flush_dcache((uint64_t)(uintptr_t)block_buffer, (uint64_t)(uintptr_t)block_buffer + length);
	staged_data = (const char *)block_buffer;
	staged_len = length;
	fb_reply("OKAY", "");
}

static void
dsu_var_status_command(void)
{
	print("dsu: var status: bound=%d, extents=%d, bytes=%d, writes=%d, bytes_written=%d, errors=%d, backing=%d\n",
	    (uint64_t)(dsu_demand_on && dsu_var_count != 0), (uint64_t)dsu_var_count, dsu_var_logical_bytes,
	    dsu_var_write_calls, dsu_var_write_total, dsu_var_write_errors, (uint64_t)(dsu_backing != NULL));
	fb_reply("OKAY", "");
}
