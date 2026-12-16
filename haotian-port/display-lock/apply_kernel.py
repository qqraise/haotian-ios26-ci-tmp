"""Preserve explicit zero-brightness requests without blanking on startup."""
from pathlib import Path
import sys


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'display-lock source anchor is not unique: {old!r}')
    return text.replace(old, new, 1)


def transform(text):
    text = once(text, 'uint32_t        want;           /* the last value asked for, 0 none (atomic) */',
                'uint32_t        want;           /* requested brightness, including zero (atomic) */\n'
                '\tbool            want_valid;     /* distinguishes no request from panel off (atomic) */')
    text = once(text,
                'value = value < DCS_PANEL_MIN ? DCS_PANEL_MIN : value > DCS_PANEL_MAX ? DCS_PANEL_MAX : value;',
                'value = value == 0 ? 0 : value < DCS_PANEL_MIN ? DCS_PANEL_MIN : value > DCS_PANEL_MAX ? DCS_PANEL_MAX : value;')
    text = once(text, 'want = __atomic_load_n(&dcs.want, __ATOMIC_ACQUIRE);',
                'bool want_valid = __atomic_load_n(&dcs.want_valid, __ATOMIC_ACQUIRE);\n'
                '\twant = __atomic_load_n(&dcs.want, __ATOMIC_ACQUIRE);')
    text = once(text, 'dcs.state == DCS_READY && want != 0 && want != dcs.sent',
                'dcs.state == DCS_READY && want_valid && want != dcs.sent')
    text = once(text, '__atomic_store_n(&dcs.want, value, __ATOMIC_RELEASE);',
                '__atomic_store_n(&dcs.want, value, __ATOMIC_RELEASE);\n'
                '\t__atomic_store_n(&dcs.want_valid, true, __ATOMIC_RELEASE);')
    text = once(text, '/* The value last asked for, 0 none:',
                '/* The value last asked for, 0 also denotes panel off:')
    return text


def main():
    root = Path(sys.argv[1]).resolve()
    paths = [root / tree / 'iokit/Kernel/MiniFramebufferDCS.inc'
             for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6')]
    changes = [(path, transform(path.read_text())) for path in paths]
    for path, text in changes:
        path.write_text(text)
        print(path)


if __name__ == '__main__':
    main()
