#!/usr/bin/env python3
"""Boot a candidate payload, capture the kernel log every second until the device leaves the loader
(or the observation window ends), then wait for Android and report the boot reason.

No files are deleted here: one rolling ``latest.log`` is overwritten each iteration (1.3 MB ring
snapshot) and a copy is kept every --keep-every seconds. Every command/timeout is logged to
commands.jsonl; timeline.jsonl gets one record per snapshot.
"""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, time

ROOT = pathlib.Path(os.environ.get('HAOTIAN_ROOT') or pathlib.Path(__file__).resolve().parents[3])
WORK = pathlib.Path(os.environ.get('HAOTIAN_WORK') or ROOT / '.tmp')
ADB = os.environ.get('ADB') or shutil.which('adb') or 'adb'
FB = os.environ.get('FASTBOOT') or shutil.which('fastboot') or 'fastboot'
IMG = WORK / 'persist/Mu-haotian-dsu-persist-02.img'

ap = argparse.ArgumentParser()
ap.add_argument('--seconds', type=int, default=420)
ap.add_argument('--step', type=float, default=1.0)
ap.add_argument('--initial-delay', type=float, default=0.0,
                help='seconds to wait after oem run before first USB poll so early UFS boot is uncontested')
ap.add_argument('--max-timeouts', type=int, default=3,
                help='consecutive USB poll failures while xnuloader is still present before declaring left_loader')
ap.add_argument('--keep-every', type=int, default=10)
ap.add_argument('--payload', type=pathlib.Path, default=WORK / 'autolock/run-payload-autolock.bin')
ap.add_argument('--image', type=pathlib.Path, default=IMG)
ap.add_argument('--out', type=pathlib.Path, default=None)
ap.add_argument('--stay', action='store_true')
ap.add_argument('--loader-version', action='append',
                help='accepted version-bootloader value; repeat for several')
ap.add_argument('--fingerprint', default='aefd51cae6dc43a4',
                help='16-hex-char DSU lp_metadata fingerprint')
ap.add_argument('--android-slot', default='auto', choices=('auto', '_a', '_b'),
                help='expected Android slot suffix on recovery (auto detects current active slot before reboot)')
a = ap.parse_args()
if not re.fullmatch(r'[0-9a-fA-F]{16}', a.fingerprint):
    sys.exit('--fingerprint must be 16 hex characters')
LOADERS = a.loader_version or ['dsu-persist-02', 'dsu-diag-03', 'dsu-batt-ab-01', 'dsu-batt-ab-02', 'dsu-batt-ab-03']
SERIAL = os.environ.get('HAOTIAN_SERIAL') or sys.exit('set HAOTIAN_SERIAL to the phone serial shown by `adb devices`')
expected_slot = None if a.android_slot == 'auto' else a.android_slot

OUT = a.out or (WORK / 'autolock' / time.strftime('run-%Y%m%d-%H%M%S'))
OUT.mkdir(parents=True, exist_ok=False)
LOG = OUT / 'commands.jsonl'


def run(argv, timeout=20):
    t = time.time()
    try:
        p = subprocess.run(list(map(str, argv)), capture_output=True, text=True, timeout=timeout, errors='replace')
        rc, text = p.returncode, (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired as e:
        rc, text = 124, f'TIMEOUT {e}'
    except Exception as e:  # noqa: BLE001
        rc, text = 125, f'EXC {e!r}'
    with LOG.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': time.time(), 'dt': round(time.time() - t, 3),
                            'argv': list(map(str, argv)), 'rc': rc, 'output': text[:4000]}) + '\n')
    return rc, text


def fb(*words, serial='xnuloader', timeout=15):
    return run([FB, '-s', serial, *map(str, words)], timeout)


def adb(*words, timeout=12):
    return run([ADB, '-s', SERIAL, *map(str, words)], timeout)


def fb_devices():
    _, out = run([FB, 'devices'], timeout=8)
    return [l.split()[0] for l in out.splitlines() if l.split()]


def adb_online():
    _, out = adb('get-state', timeout=6)
    return 'device' in out


def android_ok():
    _, out = adb('shell', 'getprop sys.boot_completed; getprop ro.product.device; getprop ro.boot.slot_suffix')
    return out.splitlines()[:3] == ['1', 'haotian', expected_slot]


def wait_fb(serial, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if serial in fb_devices():
            return True
        time.sleep(1)
    return False


TS = re.compile(r'20[0-9]{2}-[0-9]{2}-[0-9]{2} ([0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]+)\+0000')


def summarize(text):
    lines = text.splitlines()
    ts = TS.findall(text)
    info = {
        'log_bytes': len(text), 'first_ts': ts[0] if ts else '', 'last_ts': ts[-1] if ts else '',
        'autolock': [l[:160] for l in lines if 'AUTOLOCK:' in l][-1:],
        'mem': [l[:100] for l in lines if 'memory: free' in l][-1:],
        'bl0': text.count('Setting minimum brightness level: 0.000000'),
        'locked': text.count('canceling paths'),
        'watchdog_recovery': text.count('WatchdogTimeoutRecovery'),
        'provision_violated': text.count('Provision violated'),
        'stub_listening': 'sleepd-stub: listening' in text,
        'loader_battery': [l[:160] for l in lines if 'battery: loader policy' in l][-1:],
        'firmware_fault': [l[:200] for l in lines if 'UEFI EXCEPTION' in l][-1:],
        'tail': [l[:150] for l in lines[-2:]],
    }
    return info


def capture_after(out, seconds=110, start_at=None):
    """Keep looking at fastboot after the kernel stopped answering: a panic or a hang ends in the
    loader (result returned/hung) with the kernel log staged. Stop early if Android comes back."""
    got = []
    end = time.time() + seconds
    t_start = start_at or time.time()
    skip_until = 0.0
    while time.time() < end:
        if time.time() >= skip_until:
            devs = fb_devices()
            if 'xnuloader' in devs:
                rc, outlog = fb('oem', 'log', timeout=6)
                skip_until = time.time()
                if rc == 0 and 'OKAY' in outlog:
                    stamp = time.strftime('%H%M%S')
                    f = out / ('after-%s.log' % stamp)
                    rc_gs, _ = fb('get_staged', f, timeout=20)
                    rc_r, res = fb('getvar', 'result', timeout=10)
                    res_line = res.strip().splitlines()[0] if res.strip() else ''
                    size = f.stat().st_size if f.exists() else 0
                    rec = {'at': time.time(), 'elapsed': round(time.time() - t_start, 1),
                           'result': res_line, 'log': f.name, 'bytes': size, 'gs_rc': rc_gs}
                    got.append(rec)
                    (out / 'after.json').write_text(json.dumps(got, indent=2) + '\n')
                    print('AFTER +%.0fs loader alive: %s log=%s(%dB)' % (
                        rec['elapsed'], res_line[:90], f.name, size), flush=True)
                    if res_line and 'running' not in res_line:
                        fb('reboot', timeout=10)
                        break
            else:
                if adb_online():
                    print('AFTER: adb online', flush=True)
                    break
        time.sleep(1)
    if not got:
        print('AFTER: no loader response within window (panic reset path)', flush=True)
    return got


meta = {'started_wall': time.time(), 'image': str(a.image), 'payload': str(a.payload),
        'seconds': a.seconds, 'step': a.step, 'out': str(OUT),
        'fingerprint': a.fingerprint, 'android_slot': expected_slot}
try:
    if not a.image.exists() or not a.payload.exists():
        raise SystemExit('missing boot image or payload')
    if not adb_online():
        raise SystemExit('phone not visible over adb: ' + str(adb('devices')[1]))
    if expected_slot is None:
        rc_s, slot_out = adb('shell', 'getprop ro.boot.slot_suffix', timeout=10)
        slot = slot_out.strip()
        if rc_s != 0 or slot not in ('_a', '_b'):
            raise SystemExit('could not determine active Android slot: ' + repr(slot_out))
        expected_slot = slot
        meta['android_slot'] = expected_slot
    adb('reboot', 'bootloader', timeout=10)
    if not wait_fb(SERIAL, 90):
        raise SystemExit('fastboot mode did not appear for ' + SERIAL)
    rc, out = fb('boot', a.image, serial=SERIAL, timeout=30)
    print('fastboot boot:', out.strip().splitlines()[:1], flush=True)
    if rc != 0:
        raise SystemExit('fastboot boot failed: ' + out[:200])
    if not wait_fb('xnuloader', 120):
        raise SystemExit('xnuloader did not enumerate')
    rc, out = fb('getvar', 'version-bootloader')
    print('loader:', out.strip().splitlines()[0] if out.strip() else '?', flush=True)
    if not any(version in out for version in LOADERS):
        raise SystemExit('unexpected loader version: ' + out[:200])
    rc, out = fb('oem', 'dsu', 'demand', a.fingerprint, timeout=25)
    print('dsu demand:', out.strip().splitlines()[:1], flush=True)
    if not (rc == 0 and 'OKAY' in out and 'FAIL' not in out):
        raise SystemExit('dsu demand failed: ' + out[:200])
    rc, out = fb('stage', a.payload, timeout=120)
    print('stage:', out.strip().splitlines()[:2], flush=True)
    if not (rc == 0 and 'FAIL' not in out):
        raise SystemExit('stage failed: ' + out[:200])
    t0 = time.time()
    meta['t0'] = t0
    rc, out = fb('oem', 'run', timeout=20)
    print('oem run:', out.strip().splitlines()[:1], flush=True)
    if not (rc == 0 and 'OKAY' in out):
        raise SystemExit('oem run failed: ' + out[:200])

    latest = OUT / 'latest.log'
    events = []
    left_at = None
    last_result_ok = t0
    last_keep = -999
    last_print = -999
    consec_timeouts = 0
    k = 0
    if a.initial_delay > 0:
        end_delay = t0 + a.initial_delay
        while time.time() < end_delay:
            time.sleep(min(end_delay - time.time(), 0.5))
    while time.time() - t0 < a.seconds:
        target = (t0 + a.initial_delay) + k * a.step
        k += 1
        while target > time.time() and time.time() - t0 < a.seconds:
            time.sleep(min(target - time.time(), 0.5))
        elapsed = int(time.time() - t0)
        rc_log, out_log = fb('oem', 'log', timeout=15)
        if rc_log == 0 and 'OKAY' in out_log:
            rc_gs, out_gs = fb('get_staged', latest, timeout=20)
            if rc_gs == 0 and latest.exists():
                text = latest.read_bytes().decode('utf-8', 'replace')
                rc_res, res = fb('getvar', 'result', timeout=10)
                res_line = res.strip().splitlines()[0] if res.strip() else ''
                if rc_res == 0 and 'result:' in res and 'running' in res_line:
                    consec_timeouts = 0
                    last_result_ok = time.time()
                    info = summarize(text)
                    if elapsed - last_print >= 5:
                        last_print = elapsed
                        print(f'[{elapsed:4d}s] running ts={info["last_ts"]} bl0={info["bl0"]} locked={info["locked"]} '
                              f'wd={info["watchdog_recovery"]} pv={info["provision_violated"]} mem={info["mem"]} '
                              f'tail={info["tail"][-1][:60] if info["tail"] else ""}', flush=True)
                    if elapsed >= last_keep + a.keep_every:
                        last_keep = elapsed
                        keep = OUT / f't{elapsed:04d}.log'
                        shutil.copyfile(latest, keep)
                        events.append({'at': time.time(), 'elapsed': elapsed, 'result': res_line, **info})
                        (OUT / 'timeline.jsonl').write_text(
                            '\n'.join(json.dumps(e, ensure_ascii=False) for e in events) + '\n', encoding='utf-8')
                elif rc_res == 0 and 'result:' in res:
                    left_at = time.time()
                    info = summarize(text)
                    events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'left_loader',
                                   'result': res_line, **info})
                    print(f'[{elapsed:4d}s] LEFT LOADER at {time.strftime("%H:%M:%S")}: {res_line[:100]}', flush=True)
                    break
                else:
                    devs = fb_devices()
                    if 'xnuloader' not in devs:
                        left_at = time.time()
                        print(f'[{elapsed:4d}s] loader gone (fastboot={devs}) at {time.strftime("%H:%M:%S")}', flush=True)
                        events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'loader_gone', 'fastboot': devs})
                        break
                    consec_timeouts += 1
                    print(f'[{elapsed:4d}s] getvar result issue ({consec_timeouts}/{a.max_timeouts}) rc={rc_res} {res_line[:80]}', flush=True)
                    if consec_timeouts >= a.max_timeouts:
                        left_at = time.time()
                        info = summarize(text)
                        events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'left_loader',
                                       'result': res_line, **info})
                        print(f'[{elapsed:4d}s] LEFT LOADER after {consec_timeouts} timeouts: {res_line[:100]}', flush=True)
                        break
            else:
                devs = fb_devices()
                if 'xnuloader' not in devs:
                    left_at = time.time()
                    print(f'[{elapsed:4d}s] loader gone (fastboot={devs}) at {time.strftime("%H:%M:%S")}', flush=True)
                    events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'loader_gone', 'fastboot': devs})
                    break
                consec_timeouts += 1
                print(f'[{elapsed:4d}s] get_staged failed ({consec_timeouts}/{a.max_timeouts}) rc={rc_gs} {out_gs[:80]}', flush=True)
                if consec_timeouts >= a.max_timeouts:
                    left_at = time.time()
                    events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'left_loader',
                                   'result': f'get_staged rc={rc_gs} {out_gs[:100]}'})
                    break
        else:
            # a command failed or timed out: check whether the loader has gone away
            devs = fb_devices()
            if 'xnuloader' not in devs:
                left_at = time.time()
                print(f'[{elapsed:4d}s] loader gone (fastboot={devs}) at {time.strftime("%H:%M:%S")}', flush=True)
                events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'loader_gone', 'fastboot': devs})
                break
            consec_timeouts += 1
            print(f'[{elapsed:4d}s] command issue ({consec_timeouts}/{a.max_timeouts}) rc={rc_log} {out_log[:80]}', flush=True)
            if consec_timeouts >= a.max_timeouts:
                left_at = time.time()
                events.append({'at': time.time(), 'elapsed': elapsed, 'event': 'left_loader',
                               'result': f'oem log rc={rc_log} {out_log[:100]}'})
                break

    meta['events'] = events
    meta['left_loader_at'] = left_at
    meta['last_result_ok_at'] = last_result_ok
    meta['survived_seconds'] = int((left_at or time.time()) - t0)

    if left_at is None and not a.stay:
        # still running after the window: final snapshot, then stop + reboot as the persist-var round did
        rc2, out2 = fb('oem', 'log', timeout=8)
        if rc2 == 0 and 'OKAY' in out2:
            fb('get_staged', OUT / 'final.log', timeout=25)
        fb('oem', 'stop', timeout=15)
        end = time.time() + 120
        result = None
        while time.time() < end:
            rc, out = fb('getvar', 'result', timeout=15)
            if 'running' not in out and 'result:' in out:
                result = out.strip()
                break
            time.sleep(2)
        meta['result_after_stop'] = result
        fb('reboot')
        restored = False
        end = time.time() + 300
        while time.time() < end:
            if android_ok():
                restored = True
                break
            time.sleep(3)
        meta['android_restored'] = restored

    if left_at is not None:
        meta['after'] = capture_after(OUT, 110, start_at=left_at)
        restored = False
        end = time.time() + 180
        while time.time() < end:
            if android_ok():
                restored = True
                break
            time.sleep(2)
        meta['android_restored'] = restored
        _, reason = adb('shell', 'getprop persist.sys.boot.reason.history')
        meta['android_boot_reason_head'] = reason.strip().splitlines()[:3]
        _, up = adb('shell', 'cat /proc/uptime')
        meta['android_uptime'] = up.strip()

    meta['finished_wall'] = time.time()
    (OUT / 'state.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False) + '\n')
    print('DONE out=' + str(OUT) + ' survived=' + str(meta['survived_seconds']) + 's', flush=True)
except Exception as e:  # noqa: BLE001
    meta['failure'] = repr(e)
    meta['finished_wall'] = time.time()
    (OUT / 'state.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False) + '\n')
    print('FAILED:', repr(e), flush=True)
    sys.exit(1)
