#!/usr/bin/env python3
"""Patch userland inject_sb26.c: keep SpringBoard's global idle timer reset forever.

On this port, SpringBoard's idle auto-lock/display-off path (backlight -> 0, IdleTimer) is followed
by a reset to Android within seconds. Calling SBIdleTimerGlobalCoordinator's
resetIdleTimerForReason: every few seconds from SpringBoard's main queue keeps the screen awake so
that path is never entered.

usage: apply_sb26.py USERLAND_DIR [--revert]
"""
import pathlib
import sys

HELPER = r'''
/*
 * annibale keep-awake: the display-off path (backlight 0 with the idle lock) resets this port
 * within seconds, so reset SpringBoard's global idle timer from the main queue forever.
 */
#define SB26_KEEP_AWAKE_SECONDS 5
static void
sb26_keep_awake(void *context)
{
    sb26_reset_idle_timer("annibale-keep-awake");
    dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, SB26_KEEP_AWAKE_SECONDS * NSEC_PER_SEC),
        dispatch_get_main_queue(), context, sb26_keep_awake);
}

'''
HOOK_OLD = '''    if (!strcmp(prog, "SpringBoard")) {
        sb26_ensure_chinese_preferences();
        sb26_sync_initial_brightness(0);
    }
'''
HOOK_NEW = HOOK_OLD + '''    if (!strcmp(prog, "SpringBoard")) {
        dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC),
            dispatch_get_main_queue(), NULL, sb26_keep_awake);
    }
'''
ANCHOR_INSTALL = '__attribute__((constructor)) static void\ninstall_sb26(void)\n'


def main():
    root = pathlib.Path(sys.argv[1])
    path = root / 'src/inject/inject_sb26.c'
    text = path.read_text(encoding='utf-8')
    if '--revert' in sys.argv:
        if 'annibale keep-awake' in text:
            a = text.index('\n/*\n * annibale keep-awake:')
            b = text.index(ANCHOR_INSTALL, a)
            text = text[:a] + '\n' + text[b:]
            text = text.replace(HOOK_NEW, HOOK_OLD, 1)
            path.write_text(text, encoding='utf-8')
            print('reverted', path)
        return
    if 'sb26_keep_awake' in text:
        print('already patched', path)
        return
    assert text.count(ANCHOR_INSTALL) == 1, 'install_sb26 anchor not unique'
    assert text.count(HOOK_OLD) == 1, 'SpringBoard constructor block not unique'
    text = text.replace(ANCHOR_INSTALL, HELPER + ANCHOR_INSTALL, 1)
    text = text.replace(HOOK_OLD, HOOK_NEW, 1)
    path.write_text(text, encoding='utf-8')
    print('patched', path, len(text))


if __name__ == '__main__':
    main()
