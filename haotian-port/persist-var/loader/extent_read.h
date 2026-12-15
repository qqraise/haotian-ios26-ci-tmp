/* Read-only logical-to-userdata mapping. No allocation or firmware dependencies. */
#ifndef DSU_EXTENT_READ_H
#define DSU_EXTENT_READ_H
#include <stdint.h>
#include <stddef.h>

struct dsu_read_extent {
	uint64_t first, bytes, userdata_offset;
};

typedef int (*dsu_backing_read)(void *, uint64_t, uint8_t *, uint64_t);

/* A backing error is propagated; -1 means invalid logical/physical bounds. */
static int
dsu_map_read(const struct dsu_read_extent *map, unsigned count, uint64_t image_bytes,
    uint64_t backing_bytes, uint64_t offset, uint8_t *dst, uint64_t length,
    dsu_backing_read read, void *context)
{
	if (map == NULL || count == 0 || read == NULL || dst == NULL ||
	    offset > image_bytes || length > image_bytes - offset) {
		return -1;
	}
	while (length != 0) {
		unsigned lo = 0, hi = count;
		while (lo < hi) {
			unsigned mid = lo + (hi - lo) / 2;
			if (map[mid].first <= offset) lo = mid + 1;
			else hi = mid;
		}
		if (lo == 0) return -1;
		const struct dsu_read_extent *e = &map[lo - 1];
		uint64_t within = offset - e->first;
		if (within >= e->bytes || e->userdata_offset > backing_bytes ||
		    within > backing_bytes - e->userdata_offset) return -1;
		uint64_t physical = e->userdata_offset + within;
		uint64_t take = e->bytes - within;
		if (take > length) take = length;
		if (take > backing_bytes - physical) return -1;
		int error = read(context, physical, dst, take);
		if (error) return error;
		offset += take;
		dst += take;
		length -= take;
	}
	return 0;
}
#endif
