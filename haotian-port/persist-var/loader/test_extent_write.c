/* Host test for extent_write.h: logical writes land only in their mapped userdata ranges. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "extent_write.h"

struct fake_disk {
	uint8_t *bytes;
	uint64_t size;
	uint64_t writes;
	int fail_at;
};

static int
fake_write(void *ctx, uint64_t off, const uint8_t *src, uint64_t len)
{
	struct fake_disk *d = ctx;
	if (d->fail_at >= 0 && off == (uint64_t)d->fail_at) return -2;
	if (off > d->size || len > d->size - off) return -1;
	memcpy(d->bytes + off, src, (size_t)len);
	d->writes++;
	return 0;
}

int
main(void)
{
	uint8_t backing[64 * 1024];
	uint8_t src[12288];
	struct fake_disk disk = { backing, sizeof(backing), 0, -1 };
	struct dsu_read_extent map[] = {
		{ 0, 8192, 4096 },
		{ 8192, 4096, 12288 },
		{ 12288, 4096, 0 },
	};
	for (unsigned i = 0; i < sizeof(src); i++) src[i] = (uint8_t)(i * 7 + 3);

	/* in-extent write: logical 4096 of extent 0 maps to physical 4096 + 4096 */
	memset(backing, 0, sizeof(backing));
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 4096, src, 4096, fake_write, &disk) == 0);
	assert(memcmp(backing + 8192, src, 4096) == 0);
	/* crossing an extent boundary writes two backing spans */
	memset(backing, 0, sizeof(backing));
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 6144, src, 6144, fake_write, &disk) == 0);
	assert(memcmp(backing + 10240, src, 2048) == 0);      /* tail of extent 0 */
	assert(memcmp(backing + 12288, src + 2048, 4096) == 0); /* all of extent 1 */
	/* last extent maps to physical 0 */
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 12288, src, 4096, fake_write, &disk) == 0);
	assert(memcmp(backing, src, 4096) == 0);
	/* bounds and arguments */
	uint64_t before = disk.writes;
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 16384, src, 4096, fake_write, &disk) == -1);
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 16385, src, 1, fake_write, &disk) == -1);
	assert(dsu_map_write(map, 3, 16384, 4096, 0, src, 4096, fake_write, &disk) == -1);
	assert(dsu_map_write(NULL, 3, 16384, sizeof(backing), 0, src, 4096, fake_write, &disk) == -1);
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 0, NULL, 4096, fake_write, &disk) == -1);
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 0, src, 4096, NULL, &disk) == -1);
	assert(disk.writes == before);
	/* a backing error is propagated */
	disk.fail_at = 12288;
	assert(dsu_map_write(map, 3, 16384, sizeof(backing), 8192, src, 4096, fake_write, &disk) == -2);
	puts("test_extent_write: ok");
	return 0;
}
