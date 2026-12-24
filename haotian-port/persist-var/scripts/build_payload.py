#!/usr/bin/env python3
"""Build the combined haotian persistence payload (XNUP) from the verified kernel, RAM disk and bootstrap."""
import argparse, hashlib, importlib.util, json, pathlib, subprocess, sys, tempfile, time

PORT = pathlib.Path(__file__).resolve().parents[2]

KERNEL_SHA = '1e237a595ef003bed38d205da08a9bbe6c3b593dac7c6c382a8b885976dc0823'  # run 49480344111
RDIMAGE_SHA = '4bf011b5fea3ab60775960379f8d9d026321640fc00fa2d8d852166c91bc981e'

ap = argparse.ArgumentParser()
ap.add_argument('--workdir', type=pathlib.Path, required=True,
                help='contains xnuloader/mkpayload.py, mach.development.bcm2837, ramdisk-persist.apfs, bootstrap.apfs')
ap.add_argument('--mkpayload', type=pathlib.Path)
ap.add_argument('--return-after', type=int, default=600)
ap.add_argument('--loader-version', default='dsu-persist-02', help='version recorded in the manifest')
ap.add_argument('--no-verify-inputs', action='store_true')
ap.add_argument('--kernel', type=pathlib.Path, help='another kernel than the workdir\'s (with --no-verify-inputs)')
ap.add_argument('--ramdisk', type=pathlib.Path, help='another RAM disk, e.g. launchd-jobs/build_ramdisk.py\'s')
ap.add_argument('--output', type=pathlib.Path)
ap.add_argument('--audio', action='store_true', help='the speaker arguments of combined-20261215')
ap.add_argument('--audio-tone', action='store_true', help='with --audio: play the 0.6 s test tone (haotian_audio_tone=1)')
ap.add_argument('--audio-diag', action='store_true', help='with --audio: speaker diagnostics (haotian_audio_diag=1)')
ap.add_argument('--battery', type=int, choices=(0, 1), default=1,
                help='kernel battery gauge thread (0 for the reboot-forensics runs); battery_readonly=1 stays')
ap.add_argument('--wifi', action='store_true', help='PEACH Wi-Fi: a wifi=yes kernel and the phone\'s firmware in fw/')
ap.add_argument('--wifi-mac-file', type=pathlib.Path, help='a local file with the radio\'s address; not written to the manifest')
ap.add_argument('--bt', type=int, choices=range(5), default=0,
                help='Bluetooth step (3: a 10 s LE scan by the kernel; adds sleep clock, HPM and AOP PDC flags)')
ap.add_argument('--identity', choices=('', 'd22', 'v57'), default='',
                help='explicit loader device-tree identity entry (v57 = iPhone 17/iOS 26; default: loader D22)')
ap.add_argument('--cmdline-extra', default='', help='extra boot-arg tokens appended to cmdline (single-variable experiments)')
a = ap.parse_args()
if a.kernel and not a.no_verify_inputs:
    ap.error('--kernel is not the pinned one: add --no-verify-inputs')
if (a.bt or a.wifi_mac_file) and not a.wifi:
    ap.error('--bt and --wifi-mac-file need --wifi: the radio is powered up with it')
if (a.audio_tone or a.audio_diag) and not a.audio:
    ap.error('--audio-tone and --audio-diag need --audio')

w = a.workdir.resolve()
mk = (a.mkpayload or w / 'xnuloader/mkpayload.py').resolve()
kernel = (a.kernel or w / 'mach.development.bcm2837').resolve()
ramdisk = (a.ramdisk or w / 'ramdisk-persist.apfs').resolve()
rdimage = w / 'bootstrap.apfs'
out = (a.output or w / 'run-payload-persist.bin').resolve()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
if not a.no_verify_inputs:
    assert sha(kernel) == KERNEL_SHA, 'kernel differs from the verified combined CI artifact'
    assert sha(rdimage) == RDIMAGE_SHA, 'bootstrap differs from the verified rdimage'
ramdisk_sha = sha(ramdisk)
cmdline = (
    'launchd_unsecure_cache=1 metal=1 adreno8=23 adreno8_keep=1 adreno8_return=0 '
    'adreno8_speed=3 adreno8_secure_preflight=4 adreno8_pause=0 adreno8_fine=0 adreno8_watch=0 '
    'rec_mb=0 rec_scanout=0 rec_ring=1 rec_secs=0 root_apfs=ufs_dsu_system ufs=2 ufs_native=0 '
    'bootcpu=1 haotiantouch=1 cpus=8 cpufreq=1 gpu_coherent=1 fb_threads=2 fb_hz=120 fb_ca_hz=120 '
    'fb_flip=2 fb_beat=0 fb_idle_probe=3 fbwidth=1320 fbheight=2868 '
    f'loader_return_after={a.return_after} fb_mode=120 epoch={int(time.time())} fb_haotian=1 '
    'fb_haotian_clock_trace=1 fb_rate_trace=0 fb_haotian_stock_pclk=1 fb_host_ab=0 fb_host_manual=1 '
    f'battery={a.battery} battery_readonly=1 buttons=1 buttons_hv_steps=5 buttons_volup_pullup=1 buttons_trace=1 '
    'torch_ma=100 cam=0'
)
if a.audio:
    cmdline += (f' haotian_audio_play=1 annibale_speaker=1 haotian_audio_pm_verify=0 '
                f'haotian_audio_tone={int(a.audio_tone)} haotian_audio_diag={int(a.audio_diag)}')
if a.wifi:
    cmdline += ' pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1'
if a.bt:
    cmdline += (f' pcie_bt_en=1 bt={a.bt} pcie_sleep_clock=board pcie_smps_hpm=1 '
                'pcie_aop_pdc=1')
if a.cmdline_extra:
    cmdline += ' ' + a.cmdline_extra.strip()
assert 'dsu_ramvar' not in cmdline


def check_radio():
    """The firmware in the RAM disk itself and these arguments, through wifi-peach-20261215/preflight.py."""
    sys.path.insert(0, str(PORT.parent / 'tools'))
    from apfs_reader import Container
    spec = importlib.util.spec_from_file_location('preflight', PORT / 'wifi-peach-20261215/preflight.py')
    preflight = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preflight)
    volume = Container(str(ramdisk)).volumes()[0]
    with tempfile.TemporaryDirectory() as directory:
        fw = volume.lookup('/fw')
        for name, child, kind in volume.dir_entries(fw[0]) if fw else ():
            if kind == 8:
                (pathlib.Path(directory) / name).write_bytes(volume.inode(child).contents()[:16])
        result = preflight.check(pathlib.Path(directory), cmdline + (' wifi_mac=@factory' if a.wifi_mac_file else ''))
    if not result['ok']:
        raise SystemExit('the radio would not come up:\n  ' + '\n  '.join(result['errors']))
    for warning in result['warnings']:
        print('warning:', warning)
    blob = kernel.read_bytes()
    unixnu = b'WCN7850/hw2.0' in blob and b'unixnu-wifi: board ready' in blob
    if b'WCN7860/hw2.0' not in blob and not unixnu:
        raise SystemExit(f'{kernel} has no WCN7860 / UniXNU WCN7850 driver: build it with wifi=yes from this tree')


if a.wifi:
    check_radio()
exact = cmdline + (' wifi_mac=@factory' if a.wifi_mac_file else '')
cmd = [
    sys.executable, str(mk), '-o', str(out),
    f'kernel={kernel}', f'ramdisk={ramdisk}', f'rdimage={rdimage}',
    '--memsize', '2ce000000', '--cmdline', cmdline, '--exact-cmd', exact,
    '--require', 'ramdisk=' + ramdisk_sha,
    '--require-cmd', 'root_apfs=ufs_dsu_system', '--require-cmd', 'ufs_native=0',
    '--forbid-cmd', 'dsu_ramvar',
    '--forbid-cmd', 'touchscreen', '--forbid-cmd', 'sensors_hw_i2c', '--forbid-cmd', 'sensors_probe',
    '--forbid-cmd', 'sensors_scan', '--forbid-cmd', 'modem',
    '--forbid-entry', 'rdfile', '--forbid-entry', 'rdres', '--forbid-entry', 'checkpoint',
    '--forbid-entry', 'physbase', '--forbid-entry', 'usb',
]
if a.identity:
    cmd += ['--identity', a.identity]
else:
    cmd += ['--forbid-entry', 'identity']
if a.battery == 1:
    cmd += ['--require-cmd', 'battery_readonly=1']
if not a.no_verify_inputs:
    cmd += ['--require', 'kernel=' + KERNEL_SHA, '--require', 'rdimage=' + RDIMAGE_SHA]
if a.wifi_mac_file:
    cmd += ['--wifi-mac-file', str(a.wifi_mac_file.resolve())]
p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout + p.stderr)
assert p.returncode == 0
record = {
    'payload': out.name, 'bytes': out.stat().st_size, 'sha256': sha(out),
    'kernel_sha256': sha(kernel), 'ramdisk_sha256': ramdisk_sha, 'rdimage_sha256': sha(rdimage),
    'cmdline': exact, 'loader_version': a.loader_version, 'identity': a.identity or 'default',
    'dsu_ramvar': False,
}
(out.parent / 'payload-manifest.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k != 'cmdline'}, indent=2))
