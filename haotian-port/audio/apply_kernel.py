"""Haotian-only CS35L43 identity groundwork; no speaker playback enabled.

Apply after existing overlays. Kernel source copies are validated before any
write. The old K90 audio route is intercepted before its hardware setup.
Optional haotian_audio_probe=1 reads only DEVID/REVID over existing bitbang I2C;
default performs no amp transfers. Does not enable/reset/power the CS35L43.
"""
import hashlib
import json
from pathlib import Path
import sys

INCLUDE = 'haotian_cs35l43.inc'


def transform_amp(text):
    assert INCLUDE not in text, 'haotian audio overlay already applied'
    anchor = '\nbool\nannibale_i2c_xfer('
    assert text.count(anchor) == 1, 'unexpected amplifier transport source'
    marker = '#define say(...) printf("damp: " __VA_ARGS__)\n'
    assert text.count(marker) == 1, 'unexpected amplifier logging source'
    text = text.replace(marker, marker +
        '\n/* Haotian must never use the K90 amp initialization fallback. */\n'
        'static bool haotian_legacy_audio_blocked = true;\n', 1)
    # Separate mapping and mutex setup from legacy GPIO configuration.
    old = '''static void
gpio_init_once(void)
{
\tif (tlmm_base == 0) {
\t\ttlmm_base = ml_io_map(TLMM_PHYS, TLMM_SIZE);
\t\tif (amp_lock_grp == NULL) {
\t\t\tamp_lock_grp = lck_grp_alloc_init("annibale-amp", LCK_GRP_ATTR_NULL);
\t\t\tamp_lock = lck_mtx_alloc_init(amp_lock_grp, LCK_ATTR_NULL);
\t\t}
'''
    lock_start = 'static lck_grp_t *amp_lock_grp;\nstatic lck_mtx_t *amp_lock;'
    assert text.count(lock_start) == 1, 'unexpected amplifier lock declarations'
    text = text.replace(lock_start,
        'static LCK_GRP_DECLARE(amp_lock_group, "annibale-amp");\n'
        'static LCK_MTX_DECLARE(amp_mutex, &amp_lock_group);\n'
        'static lck_mtx_t *const amp_lock = &amp_mutex;', 1)
    new = '''/* Caller holds amp_lock. */
static bool
gpio_map_locked(void)
{
\tif (tlmm_base == 0) {
\t\ttlmm_base = ml_io_map(TLMM_PHYS, TLMM_SIZE);
\t}
\treturn tlmm_base != 0;
}

static bool
gpio_init_once(void)
{
\tstatic bool initialized;
\tlck_mtx_lock(amp_lock);
\tif (!gpio_map_locked()) {
\t\tlck_mtx_unlock(amp_lock);
\t\treturn false;
\t}
\tif (!initialized) {
\t\tinitialized = true;
'''
    assert text.count(old) == 1, 'unexpected GPIO initialization'
    text = text.replace(old, new, 1)
    old = '\t\ttlmm_wr(GPIO_CFG(PIN_SCL), od_input_cfg(PIN_SCL));\n\t}\n}'
    new = old[:-1] + '\tlck_mtx_unlock(amp_lock);\n\treturn true;\n}'
    assert text.count(old) == 1, 'unexpected GPIO initialization tail'
    text = text.replace(old, new, 1)
    old = '''bool
annibale_i2c_xfer(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tbool ok = false;

\tgpio_init_once();
\tlck_mtx_lock(amp_lock);
'''
    new = '''/* Caller holds amp_lock. */
static bool
i2c_xfer_locked(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tbool ok = false;

'''
    assert text.count(old) == 1, 'unexpected I2C entry point'
    text = text.replace(old, new, 1)
    old = '''out:
\tlck_mtx_unlock(amp_lock);
\treturn ok;
}
'''
    new = '''out:
\treturn ok;
}

bool
annibale_i2c_xfer(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tif (!gpio_init_once()) {
\t\treturn false;
\t}
\tlck_mtx_lock(amp_lock);
\tbool ok = i2c_xfer_locked(addr, wbuf, wlen, rbuf, rlen);
\tlck_mtx_unlock(amp_lock);
\treturn ok;
}
'''
    assert text.count(old) == 1, 'unexpected I2C exit'
    text = text.replace(old, new, 1)
    guards = [
        ('annibale_audio_amp_set_volume(uint32_t below_eighths_db, bool muted)\n{\n', '\tif (haotian_legacy_audio_blocked) { return; }\n'),
        ('annibale_audio_amp_probe(void)\n{\n', '\tif (haotian_legacy_audio_blocked) { return false; }\n'),
        ('annibale_audio_amp_power(bool on)\n{\n', '\tif (haotian_legacy_audio_blocked) { return false; }\n'),
        ('annibale_audio_amp_status(const char *when)\n{\n', '\tif (haotian_legacy_audio_blocked) {\n\t\tprintf("haudio: legacy amp status blocked (%s)\\n", when);\n\t\treturn;\n\t}\n'),
    ]
    for entry, guard in guards:
        assert text.count(entry) == 1, 'unexpected legacy amplifier entry point'
        text = text.replace(entry, entry + guard, 1)
    for result in ('', ' false', ' false', ''):
        text = text.replace('\tgpio_init_once();', '\tif (!gpio_init_once()) { return' + result + '; }', 1)
    assert '\tgpio_init_once();' not in text, 'unexpected GPIO callers'
    return text.rstrip() + '\n\n#include "' + INCLUDE + '"\n'


def transform_reach(text):
    assert 'annibale_audio_haotian_init' not in text, 'haotian audio overlay already applied'
    anchor = '\tuint32_t speaker = 1;\n'
    assert text.count(anchor) == 1, 'unexpected AudioReach entry point'
    return text.replace(anchor, anchor +
        '\n\t/* Haotian has CS35L43, not the K90 TFA986x speaker chain. */\n'
        '\textern bool annibale_audio_haotian_init(void);\n'
        '\tif (annibale_audio_haotian_init()) { return; }\n', 1)


def main():
    root = Path(sys.argv[1]).resolve()
    content = Path(__file__).with_name(INCLUDE).read_text(encoding='utf-8')
    trees = [root/'xnu/files', root/'xnu-src/xnu-12377.121.6']
    changes = []
    for tree in trees:
        directory = tree/'bsd/dev/annibale'
        for name, transform in [('annibale_audio_amp.c', transform_amp),
                                ('annibale_audio_reach.c', transform_reach)]:
            path = directory/name
            before = path.read_text(encoding='utf-8')
            changes.append((path, before, transform(before)))
        assert not (directory/INCLUDE).exists(), 'include already present'
    for path, before, after in changes:
        path.write_text(after, encoding='utf-8')
        print(json.dumps({'path': str(path),
                          'before_sha256': hashlib.sha256(before.encode()).hexdigest(),
                          'after_sha256': hashlib.sha256(after.encode()).hexdigest()}))
    for tree in trees:
        (tree/'bsd/dev/annibale'/INCLUDE).write_text(content, encoding='utf-8')


if __name__ == '__main__':
    main()
