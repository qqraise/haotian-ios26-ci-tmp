#!/usr/bin/env python3
"""Boot loader-02 (temporary fastboot boot), read a span of one GPT partition read-only with
`oem partread`, save it, then reboot back to Android. Does not flash or touch slots/DSU."""
import argparse, json, os, pathlib, shutil, subprocess, sys, time

ROOT = pathlib.Path(os.environ.get('HAOTIAN_ROOT') or pathlib.Path(__file__).resolve().parents[2])
WORK = pathlib.Path(os.environ.get('HAOTIAN_WORK') or ROOT / '.tmp')
ADB = os.environ.get('ADB') or shutil.which('adb') or 'adb'
FB = os.environ.get('FASTBOOT') or shutil.which('fastboot') or 'fastboot'
IMG = WORK / 'persist/Mu-haotian-dsu-persist-02.img'

ap = argparse.ArgumentParser()
ap.add_argument('--part', required=True)
ap.add_argument('--offset', type=lambda x: int(x, 0), default=0)
ap.add_argument('--length', type=lambda x: int(x, 0), default=0x40000)
ap.add_argument('--out', type=pathlib.Path, required=True)
a = ap.parse_args()
SERIAL = os.environ.get('HAOTIAN_SERIAL') or sys.exit('set HAOTIAN_SERIAL to the phone serial shown by `adb devices`')


def run(argv, timeout=30):
    try:
        p = subprocess.run(list(map(str, argv)), capture_output=True, text=True, timeout=timeout, errors='replace')
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired as e:
        return 124, f'TIMEOUT {e}'


def fb(*w, serial='xnuloader', timeout=20):
    return run([FB, '-s', serial, *w], timeout)


def adb(*w, timeout=10):
    return run([ADB, '-s', SERIAL, *w], timeout)


def adb_ok():
    _, o = adb('shell', 'getprop sys.boot_completed; getprop ro.product.device; getprop ro.boot.slot_suffix')
    return o.splitlines()[:3] == ['1', 'haotian', '_b']


def wait_fb(serial, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if serial in fb('devices')[1]:
            return True
        time.sleep(1)
    return False


assert adb_ok(), 'Android not ready'
adb('reboot', 'bootloader')
assert wait_fb(SERIAL, 90), 'fastboot did not appear'
rc, out = fb('boot', IMG, serial=SERIAL, timeout=30)
assert rc == 0, out
assert wait_fb('xnuloader', 90), 'xnuloader did not appear'
print('loader:', fb('getvar', 'version-bootloader')[1].strip().splitlines()[:1])
rc, out = fb('oem', 'partread', a.part, format(a.offset, 'x'), format(a.length, 'x'), timeout=25)
print('partread:', rc, out.strip().splitlines()[:2])
assert rc == 0 and 'OKAY' in out and 'FAIL' not in out, out
a.out.parent.mkdir(parents=True, exist_ok=True)
rc, out = fb('get_staged', a.out, timeout=40)
print('get_staged:', rc, out.strip().splitlines()[:2], 'bytes:', a.out.stat().st_size if a.out.exists() else None)
assert rc == 0 and a.out.exists() and a.out.stat().st_size == a.length
fb('reboot')
restored = False
end = time.time() + 180
while time.time() < end:
    if adb_ok():
        restored = True
        break
    time.sleep(2)
print('android_restored', restored)
