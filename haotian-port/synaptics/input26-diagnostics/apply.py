"""Bounded standalone input26 trace, enabled by haotian_input_trace=1.

No dependency on touch_lat. Does not change HID protocol or wake gating.
Import apply_text(source), or pass a K90 userland checkout to this CLI.
"""
from pathlib import Path
import sys


def apply_text(source):
    def once(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'input26 diagnostic source anchor changed: {old[:80]!r}')
        source = source.replace(old, new, 1)

    if 'haotian_input_trace' in source:
        raise ValueError('input26 diagnostic already applied')
    once('#include <sys/sysctl.h>', '#include <sys/sysctl.h>\n#include <sys/stat.h>')
    once('static void say(const char *format, ...)', '''/* Enabled only after the exact diagnostic boot argument is parsed. */
static int haotian_trace_fd = -1;
static bool haotian_trace_snapshot_enabled;
static struct {
    uint64_t total, offset;
    char data[8192];
} haotian_trace_snapshot = {8192, 0, {0}};
static size_t haotian_trace_used;
static void
haotian_trace_publish(const char *line, size_t bytes)
{
    if (!haotian_trace_snapshot_enabled) return;
    size_t remaining = sizeof(haotian_trace_snapshot.data) - 1 - haotian_trace_used;
    size_t copy = bytes < remaining ? bytes : remaining;
    if (copy) {
        memcpy(haotian_trace_snapshot.data + haotian_trace_used, line, copy);
        haotian_trace_used += copy;
    }
    /* BSS starts zeroed, and each update is the full zero-padded snapshot.
     * Offset zero resets the outbox transfer but reuses its existing allocation. */
    haotian_trace_snapshot.total = sizeof(haotian_trace_snapshot.data);
    haotian_trace_snapshot.offset = 0;
    (void)sysctlbyname("kern.annibale.outbox", NULL, NULL,
        &haotian_trace_snapshot, sizeof(haotian_trace_snapshot));
}
static void say(const char *format, ...)''')
    once('    if (n > 0) write(STDERR_FILENO, line, (size_t)n < sizeof(line) ? (size_t)n : sizeof(line) - 1);', '''    if (n > 0) {
        size_t bytes = (size_t)n < sizeof(line) ? (size_t)n : sizeof(line) - 1;
        /* The identical bounded trace survives console wrap and global say drops. */
        if (haotian_trace_snapshot_enabled && (!strncmp(line, "it:", 3) || !strncmp(line, "ib:", 3) ||
            !strncmp(line, "input26: trace=", 15))) {
            if (haotian_trace_fd >= 0) {
                size_t done = 0;
                while (done < bytes) {
                    ssize_t wrote = write(haotian_trace_fd, line + done, bytes - done);
                    if (wrote < 0 && errno == EINTR) continue;
                    if (wrote <= 0) break;
                    done += (size_t)wrote;
                }
            }
            haotian_trace_publish(line, bytes);
        }
        write(STDERR_FILENO, line, bytes);
    }''')
    once('static bool touch_latency;', '''static bool touch_latency;
/* Separate bounded budgets retain key combinations after a long touch test.
 * At most 24 touch + 16 button lines per process; all timestamps are ticks. */
static bool haotian_input_trace;
static unsigned haotian_touch_lines, haotian_button_lines;
static bool
haotian_trace_touch(uint32_t type)
{
    static unsigned moves;
    if (!haotian_input_trace || haotian_touch_lines >= 24) return false;
    if (type == ANNIBALE_TOUCH_MOVE && ++moves > 8 && moves % 128) return false;
    haotian_touch_lines++;
    return true;
}
static bool
haotian_trace_button(void)
{
    if (!haotian_input_trace || haotian_button_lines >= 16) return false;
    haotian_button_lines++;
    return true;
}''')
    once('touch_latency = strstr(arguments, "touch_lat=1") != NULL;', '''touch_latency = strstr(arguments, "touch_lat=1") != NULL;
            const char *trace = arguments;
            while ((trace = strstr(trace, "haotian_input_trace=1")) != NULL) {
                char after = trace[sizeof("haotian_input_trace=1") - 1];
                if ((trace == arguments || trace[-1] == ' ' || trace[-1] == '\\t') &&
                    (!after || after == ' ' || after == '\\t')) {
                    haotian_input_trace = true;
                    break;
                }
                trace++;
            }''')
    once('    sleep(3);', '''    if (haotian_input_trace) {
        haotian_trace_snapshot_enabled = true;
        int fd = open("/var/tmp/haotian-input26.trace", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW | O_CLOEXEC, 0600);
        if (fd >= 0 && (fchmod(fd, 0600) != 0 || fchown(fd, 0, 0) != 0)) {
            close(fd);
            fd = -1;
        }
        haotian_trace_fd = fd;
        say("input26: trace=1 pid=%d touch_budget=24 button_budget=16 latency=%u file=%d\\n",
            getpid(), touch_latency, fd >= 0);
    }
    sleep(3);''')
    once('\t\tint mode_low = touch_mode & 0xff;', '''\t\tint mode_low = touch_mode & 0xff;
        /* This runs before the wake/off filter, unlike existing tl:i. */
        unsigned gate = mode_low == TOUCH_MODE_WAKE || mode_low == 0xff ? 1 :
            fingers[t.finger].state == ANN_FINGER_WAKE_SWALLOWED && t.type != ANNIBALE_TOUCH_DOWN ? 2 : 0;
        if (haotian_trace_touch(t.type))
            say("it:recv t=%llu ty=%u id=%u xy=%u/%u mode=%#x st=%u gate=%u\\n",
                t.time, t.type, t.finger, t.x, t.y, touch_mode,
                (unsigned)fingers[t.finger].state, gate);''')
    once('    Boolean dispatched = dispatch_input_event(screen, hand, sample);', '''    Boolean dispatched = dispatch_input_event(screen, hand, sample);
    if (haotian_trace_touch(type)) {
        unsigned active = 0;
        for (unsigned i = 0; i < MAX_FINGERS; i++)
            if (fingers[i].state >= ANN_FINGER_ACTIVE_INNER) active |= 1u << i;
        say("it:hid t=%llu ty=%u id=%u active=%#x hm=%#x fm=%#x ok=%u\\n",
            t->time, type, f, active, hand_change, change, dispatched);
    }''')
    once('''		if (t.type > ANNIBALE_TOUCH_UP) {
			send_button(buttons, &t);''', '''		if (t.type > ANNIBALE_TOUCH_UP) {
            if (haotian_trace_button())
                say("ib:recv t=%llu ty=%u id=%u down=%u now=%llu\\n",
                    t.time, t.type, t.finger, t.type == ANNIBALE_BUTTON_DOWN, read_at);
			send_button(buttons, &t);''')
    once('\tdispatch_input_event(buttons, event, NULL);', '''    Boolean button_sent = dispatch_input_event(buttons, event, NULL);
    if (haotian_trace_button())
        say("ib:hid t=%llu ty=%u id=%u down=%u usage=%#x ok=%u now=%llu\\n",
            t->time, t->type, t->finger, t->type == ANNIBALE_BUTTON_DOWN,
            usage, button_sent, mach_absolute_time());''')
    return source


def main():
    root = Path(sys.argv[1]).resolve()
    path = root / 'userland/src/services/input26_service.c'
    path.write_text(apply_text(path.read_text()))
    print('input26 independent bounded trace applied; rebuild and repack required')


if __name__ == '__main__':
    main()
