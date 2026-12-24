#!/usr/bin/env python3
"""Reproduction driver: temporary boot of the persistence loader, optional provisioning,
bounded kernel run, full kernel log capture and return to Android slot B.

Never flashes or changes slots. Requires fastboot/adb in PATH or explicit paths.
"""
import argparse, hashlib, json, pathlib, re, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument('--android-serial', required=True, help='phone serial in Android/fastboot mode (e.g. from fastboot devices)')
ap.add_argument('--adb', default='adb')
ap.add_argument('--fastboot', default='fastboot')
ap.add_argument('--loader-image', type=pathlib.Path, required=True)
ap.add_argument('--payload', type=pathlib.Path, required=True)
ap.add_argument('--fingerprint', default='aefd51cae6dc43a4', help='16-hex-char DSU lp_metadata fingerprint')
ap.add_argument('--android-slot', default='auto', choices=('auto', '_a', '_b'),
                help='expected Android slot suffix (auto detects current active slot before reboot)')
ap.add_argument('--loader-version', default='dsu-persist-02', help='required version-bootloader')
ap.add_argument('--seconds', type=int, default=40)
ap.add_argument('--provision-dir', type=pathlib.Path, help='varpatches dir: provision userdata_gsi after demand bind')
ap.add_argument('--zero', action='store_true')
ap.add_argument('--out', type=pathlib.Path, required=True)
a = ap.parse_args()
if not re.fullmatch(r'[0-9a-fA-F]{16}', a.fingerprint):
    sys.exit('--fingerprint must be 16 hex characters')

a.out.mkdir(parents=True, exist_ok=True)
LOG = a.out / 'commands.jsonl'
def run(argv, timeout=30):
    t = time.time()
    p = subprocess.run([str(x) for x in argv], capture_output=True, text=True, timeout=timeout, errors='replace')
    with LOG.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': time.time(), 'argv': list(map(str, argv)), 'rc': p.returncode,
                            'output': (p.stdout or '') + (p.stderr or '')}) + '\n')
    return p.returncode, (p.stdout or '') + (p.stderr or '')
def fb(*words, serial='xnuloader', timeout=30):
    return run([a.fastboot, '-s', serial, *map(str, words)], timeout)
def wait_fb(serial, timeout):
    end = time.time() + timeout
    while time.time() < end:
        rc, out = run([a.fastboot, 'devices'])
        if any(l.split() and l.split()[0] == serial for l in out.splitlines()):
            return
        time.sleep(1)
    raise SystemExit('fastboot device %s not found' % serial)
def android_ok(expected_slot):
    rc, out = run([a.adb, '-s', a.android_serial, 'shell',
                   'getprop sys.boot_completed; getprop ro.product.device; getprop ro.boot.slot_suffix'])
    return out.splitlines()[:3] == ['1', 'haotian', expected_slot]

rc, st = run([a.adb, '-s', a.android_serial, 'shell',
              'getprop sys.boot_completed; getprop ro.product.device; getprop ro.boot.slot_suffix'])
lines = st.splitlines()[:3]
assert len(lines) == 3 and lines[:2] == ['1', 'haotian'] and lines[2] in ('_a', '_b'), st
expected_slot = lines[2] if a.android_slot == 'auto' else a.android_slot
assert lines[2] == expected_slot, st
run([a.adb, '-s', a.android_serial, 'reboot', 'bootloader'], 20)
wait_fb(a.android_serial, 120)
assert 'product: haotian' in fb('getvar', 'product', serial=a.android_serial)[1]
assert f'current-slot: {expected_slot.lstrip("_")}' in fb('getvar', 'current-slot', serial=a.android_serial)[1]
rc, out = fb('boot', a.loader_image, serial=a.android_serial, timeout=25)
assert rc == 0, out
wait_fb('xnuloader', 90)
assert a.loader_version in fb('getvar', 'version-bootloader')[1]
rc, out = fb('oem', 'dsu', 'demand', a.fingerprint, timeout=25)
assert rc == 0 and 'OKAY' in out and 'FAIL' not in out, out
if a.provision_dir:
    subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name('provision_var.py')),
                    '--fastboot', a.fastboot, '--serial', 'xnuloader', '--loader-version', a.loader_version, '--patches-dir', str(a.provision_dir)]
                   + (['--zero'] if a.zero else []), check=True)
rc, out = fb('stage', a.payload, timeout=120)
assert rc == 0 and 'FAIL' not in out, out
rc, out = fb('oem', 'run')
assert rc == 0, out
time.sleep(a.seconds)
fb('oem', 'stop', timeout=15)
end = time.time() + 120
result = None
while time.time() < end:
    rc, out = fb('getvar', 'result', timeout=15)
    if 'running' not in out and 'result:' in out:
        result = out.strip()
        break
    time.sleep(2)
(a.out / 'result.txt').write_text(str(result) + '\n')
fb('oem', 'log')
ring_path = a.out / 'ring.log'
fb('get_staged', ring_path)
m = re.search(r'kernel returned: log at (?:0x)?([0-9a-fA-F]+), (\d+) bytes',
              ring_path.read_bytes().decode('utf-8', 'replace'))
failure = None
if m:
    addr, size = int(m.group(1), 16), int(m.group(2))
    fb('oem', 'stage', format(addr, 'x'), format(size, 'x'))
    full = a.out / 'kernel-full.log'
    fb('get_staged', full, timeout=90)
    assert full.stat().st_size == size
else:
    failure = 'no kernel log address in loader ring log'
rc, out = fb('reboot')
restored = False
end = time.time() + 420
while time.time() < end:
    if android_ok(expected_slot):
        restored = True
        break
    time.sleep(3)
(a.out / 'recovery.json').write_text(json.dumps({'android_restored': restored, 'failure': failure}, indent=2) + '\n')
print('kernel_log=%s android_restored=%s out=%s' % (bool(m), restored, a.out))
if failure or not restored:
    sys.exit(1)
