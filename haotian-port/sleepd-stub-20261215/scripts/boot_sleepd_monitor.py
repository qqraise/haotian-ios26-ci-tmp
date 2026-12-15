#!/usr/bin/env python3
"""Temporary boot of the combined+sleepd payload with periodic kernel-log capture.

Enters the bootloader from Android, boots the loader image once (never flashes or
changes slots), issues oem dsu demand / stage / oem run, then requests oem log +
get_staged every --step seconds until the device leaves the loader or --seconds
elapses. Snapshot files are kept for the newest --keep polls; timeline.jsonl and
state.json record every event.
"""
import argparse, json, pathlib, re, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument('--android-serial', required=True, help='phone serial in Android/fastboot mode')
ap.add_argument('--adb', default='adb')
ap.add_argument('--fastboot', default='fastboot')
ap.add_argument('--loader-image', type=pathlib.Path, required=True)
ap.add_argument('--payload', type=pathlib.Path, required=True)
ap.add_argument('--fingerprint', default='aefd51cae6dc43a4')
ap.add_argument('--out', type=pathlib.Path, required=True)
ap.add_argument('--seconds', type=int, default=300)
ap.add_argument('--step', type=float, default=1.0)
ap.add_argument('--keep', type=int, default=90)
a = ap.parse_args()

OUT = a.out
OUT.mkdir(parents=True, exist_ok=False)
LOG = OUT / 'commands.jsonl'
TS = re.compile('2026-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]')

def run(argv, timeout=30):
    t = time.time()
    try:
        p = subprocess.run([str(x) for x in argv], capture_output=True, text=True, timeout=timeout, errors='replace')
        rc, text = p.returncode, (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired as e:
        rc, text = 124, 'TIMEOUT %s' % e
    except Exception as e:
        rc, text = 125, 'EXC %r' % (e,)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': time.time(), 'argv': list(map(str, argv)), 'rc': rc, 'output': text}) + '\n')
    return rc, text

def fb(*words, serial='xnuloader', timeout=20):
    return run([a.fastboot, '-s', serial, *words], timeout)

def fb_devices():
    _, out = run([a.fastboot, 'devices'], timeout=10)
    return [l.split()[0] for l in out.splitlines() if l.split()]

def adb_online():
    _, out = run([a.adb, '-s', a.android_serial, 'get-state'], timeout=8)
    return 'device' in out

def wait_fb(serial, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if serial in fb_devices():
            return True
        time.sleep(1)
    return False

meta = {'started': None, 'loader_image': str(a.loader_image), 'payload': str(a.payload),
        'max_seconds': a.seconds, 'step': a.step}
try:
    if not a.loader_image.exists() or not a.payload.exists():
        raise SystemExit('missing loader image or payload')
    if not adb_online():
        raise SystemExit('phone not visible over adb')
    run([a.adb, '-s', a.android_serial, 'reboot', 'bootloader'], timeout=10)
    if not wait_fb(a.android_serial, 90):
        raise SystemExit('fastboot mode did not appear for ' + a.android_serial)
    rc, out = fb('boot', a.loader_image, serial=a.android_serial, timeout=30)
    if not (rc == 0 and 'FAIL' not in out):
        raise SystemExit('fastboot boot failed: ' + out[:200])
    if not wait_fb('xnuloader', 120):
        raise SystemExit('xnuloader did not enumerate')
    rc, out = fb('getvar', 'version-bootloader')
    if 'dsu-persist-02' not in out:
        raise SystemExit('unexpected loader version: ' + out[:200])
    rc, out = fb('oem', 'dsu', 'demand', a.fingerprint, timeout=25)
    if not (rc == 0 and 'OKAY' in out and 'FAIL' not in out):
        raise SystemExit('dsu demand failed: ' + out[:200])
    rc, out = fb('stage', a.payload, timeout=120)
    if not (rc == 0 and 'FAIL' not in out):
        raise SystemExit('stage failed: ' + out[:200])
    t0 = time.time()
    meta['started'] = t0
    rc, out = fb('oem', 'run', timeout=20)
    if not (rc == 0 and 'OKAY' in out):
        raise SystemExit('oem run failed: ' + out[:200])

    events = []
    polls = int(a.seconds / a.step) + 1
    for k in range(polls):
        wait = k * a.step - (time.time() - t0)
        if wait > 0:
            time.sleep(wait)
        elapsed = int(round(time.time() - t0))
        label = 't%04d' % elapsed
        path = OUT / (label + '.log')
        rc2, out2 = fb('oem', 'log', timeout=8)
        staged, text = False, ''
        if 'OKAY' in out2:
            _, _ = fb('get_staged', path, timeout=25)
            if path.exists():
                text = path.read_bytes().decode('utf-8', 'replace')
                staged = True
        rc, res = fb('getvar', 'result', timeout=5)
        res_line = res.strip().splitlines()[0] if res.strip() else ''
        if not (rc == 0 and 'result:' in res):
            devs = fb_devices()
            events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'left_loader',
                           'fastboot_devices': devs, 'adb_online': adb_online(), 'result_raw': res[-200:]})
            print('[%4ds] LEFT LOADER fastboot=%s adb=%s' % (elapsed, devs, adb_online()), flush=True)
            break
        if staged:
            lines = text.splitlines()
            ts = [TS.search(l).group(0) for l in lines if TS.search(l)]
            stub_n = sum(1 for l in lines if 'sleepd-stub' in l)
            sleep_n = sum(1 for l in lines if 'sleepd.sleepserver' in l)
            audio_n = sum(1 for l in lines if 'haudio:' in l or 'daudio:' in l or 'annibale: audio' in l)
            mem = [l for l in lines if 'memory: free' in l]
            entry = {'at': time.time(), 'elapsed': elapsed, 'result': res_line, 'log_bytes': len(text),
                     'last_ts': ts[-1] if ts else '', 'audio_lines': audio_n,
                     'stub_lines': stub_n, 'sleepd_err': sleep_n,
                     'memory': mem[-1][:160] if mem else '',
                     'tail': [l[:180] for l in lines[-2:]]}
            events.append(entry)
            if elapsed % 5 == 0:
                print('[%4ds] %s bytes=%d last_ts=%s stub=%d sleepd_err=%d' %
                      (elapsed, res_line, len(text), entry['last_ts'], stub_n, sleep_n), flush=True)
            if 'running' not in res_line:
                break
            snaps = sorted(OUT.glob('t*.log'))
            for old in snaps[:-a.keep]:
                old.unlink()
        else:
            print('[%4ds] oem log/get_staged failed: %s' % (elapsed, out2[:120]), flush=True)
        (OUT / 'timeline.jsonl').write_text(
            '\n'.join(json.dumps(e, ensure_ascii=False) for e in events) + '\n', encoding='utf-8')
    meta['events'] = events
    meta['finished'] = time.time()
    meta['fastboot_devices_at_end'] = fb_devices()
    meta['adb_online_at_end'] = adb_online()
    (OUT / 'state.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False) + '\n')
    print('DONE out=' + str(OUT), flush=True)
except Exception as e:
    meta['failure'] = repr(e)
    meta['finished'] = time.time()
    (OUT / 'state.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False) + '\n')
    print('FAILED:', repr(e), flush=True)
    sys.exit(1)
