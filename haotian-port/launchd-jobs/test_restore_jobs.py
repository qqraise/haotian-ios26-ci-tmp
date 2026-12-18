#!/usr/bin/env python3
"""Host tests with invented jobs (no Apple file is needed).

usage: test_restore_jobs.py [mkapfs.py]      with upstream's mkapfs.py the whole RAM disk is built and read back
"""
import json
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest

import build_ramdisk
import restore_jobs

HERE = Path(__file__).resolve().parent
MKAPFS = None
DAEMONS, ANGELS = restore_jobs.JOB_DIRECTORIES


def job(label, *services, **keys):
    return {"Label": label, "ProgramArguments": [f"/usr/libexec/{label.rsplit('.', 1)[-1]}"],
            "MachServices": {name: True for name in services}, "UserName": "mobile", **keys}


def stock_cache():
    jobs = {f"{DAEMONS}com.example.filler{i}.plist": job(f"com.example.filler{i}", f"com.example.filler{i}.xpc")
            for i in range(320)}

    def add(directory, entry, name=None):
        jobs[f"{directory}{name or entry['Label']}.plist"] = entry

    add(DAEMONS, job("com.apple.library", "com.apple.library.xpc", RunAtLoad=True, KeepAlive=True, LaunchEvents={
        "com.apple.xpc.activity": {"daily": {"Interval": 86400}}, "com.apple.notifyd.matching": {"x": {}}}))
    add(ANGELS, job("com.apple.angel", "com.apple.angel.xpc", KeepAlive=True))
    add(DAEMONS, job("com.apple.ReportCrash", "com.apple.ReportCrash", EnablePressuredExit=True))
    add(DAEMONS, job("com.apple.linkd", "com.apple.linkd.registry", LaunchEvents={"com.apple.distnoted.matching": {"a": 1}}))
    add(DAEMONS, job("com.apple.mobile.installd", "com.apple.mobile.installd", UserName="_installd", GroupName="_installd"))
    add(DAEMONS, job("com.apple.sleepd", "com.apple.sleepd.sleepserver"))                # the stub has the label
    add(DAEMONS, job("com.apple.other", "com.apple.audioserver"))                       # ... this one's service
    add(DAEMONS, job("com.apple.PerfPowerServices", "com.apple.perfpower"))
    add(DAEMONS, job("com.apple.wifid", "com.apple.wifi.manager", RunAtLoad=True, _LimitLoadToDeviceTree="wlan"))
    add(DAEMONS, job("com.apple.off", "com.apple.off", Disabled=True))
    add(DAEMONS, {"Label": "com.apple.silent", "ProgramArguments": ["/usr/libexec/silent"]})
    add(DAEMONS, job("com.apple.flagged", "com.apple.flagged.always"))
    jobs[DAEMONS + "com.apple.flagged.plist"]["MachServices"].update({
        "com.apple.flagged.on": {"#IfFeatureFlagEnabled": "Demo/New", "#Then": True, "#Else": False},
        "com.apple.flagged.off": {"#IfFeatureFlagEnabled": "Demo/Old", "#Then": True, "#Else": False},
        "com.apple.flagged.none": {"#IfFeatureFlagEnabled": "Demo/Missing", "#Then": True}})
    add(DAEMONS, job("com.apple.CommCenter", "com.apple.commcenter", _LimitLoadToDeviceTree="baseband"))
    add(DAEMONS, job("com.apple.CommCenter", "com.apple.commcenter", _LimitLoadFromDeviceTree="baseband"),
        "com.apple.CommCenter-noncellular")
    jobs["/System/Cryptexes/App/System/Library/LaunchDaemons/com.apple.web.plist"] = job("com.apple.web", "com.apple.web")
    return {"LaunchDaemons": jobs, "AppExtensions": {"kept": {"as": "it is"}}}


def ramdisk_tree(root):
    registered = [job("com.apple.sleepd", "com.apple.sleepd.sleepserver", KeepAlive=True),
                  job("com.apple.audiomxd", "com.apple.audioserver", RunAtLoad=True)]
    for name in ("LaunchDaemons", "xpc", "etc", "sbin", "fw"):
        (root / name).mkdir(parents=True)
    cache = {"LaunchDaemons": {f"{DAEMONS}{j['Label']}.plist": j for j in registered}, "AppExtensions": {"a": 1}}
    for j in registered:
        (root / "LaunchDaemons" / f"{j['Label']}.plist").write_bytes(plistlib.dumps(j, fmt=plistlib.FMT_BINARY))
    (root / "xpc/launchd.plist").write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    (root / "etc/var.skel").write_text("d\t755\t501\t501\t/private/var/mobile/Library\n"
                                       "d\t700\t501\t501\t/private/var/mobile/Library/SpringBoard\n"
                                       "l\tlocal\t/private/var/x\n")
    (root / "sbin/init").write_bytes(b"\xcf\xfa\xed\xfe" + bytes(70000))
    (root / "sbin/init").chmod(0o755)
    (root / "fw/gpu.bin").write_bytes(bytes(range(256)) * 40)
    (root / "etc/link").symlink_to("/private/etc/target")
    return registered


class RestoreTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.registered = ramdisk_tree(self.root / "tree")
        self.stock = self.root / "launchd.plist"
        self.stock.write_bytes(plistlib.dumps(stock_cache(), fmt=plistlib.FMT_BINARY))
        self.features = self.root / "Domain"
        self.features.mkdir()
        (self.features / "Demo.plist").write_bytes(plistlib.dumps(
            {"New": {"DevelopmentPhase": "FeatureComplete"}, "Old": {"Enabled": False}}))

    def cache(self):
        return plistlib.loads((self.root / "tree/xpc/launchd.plist").read_bytes())

    def test_what_is_added_and_how(self):
        report = restore_jobs.restore(self.root / "tree", self.stock, self.features)
        cache = self.cache()
        jobs = cache["LaunchDaemons"]
        self.assertEqual(cache["AppExtensions"], {"a": 1})
        self.assertEqual(report["registered_after"], len(jobs))
        library = jobs[DAEMONS + "com.apple.library.plist"]
        self.assertNotIn("RunAtLoad", library)
        self.assertNotIn("KeepAlive", library)
        self.assertEqual(library["LaunchEvents"], {"com.apple.xpc.activity": {"daily": {"Interval": 86400}}})
        self.assertIn(ANGELS + "com.apple.angel.plist", jobs)           # an angel keeps its own directory in the key
        self.assertEqual(jobs[DAEMONS + "com.apple.linkd.plist"]["LaunchEvents"], {"com.apple.distnoted.matching": {"a": 1}})
        self.assertIn(DAEMONS + "com.apple.ReportCrash.plist", jobs)
        installd = jobs[DAEMONS + "com.apple.mobile.installd.plist"]
        self.assertEqual((installd["UserName"], "GroupName" in installd), ("root", False))
        self.assertEqual(set(jobs[DAEMONS + "com.apple.flagged.plist"]["MachServices"]),
                         {"com.apple.flagged.always", "com.apple.flagged.on"})
        self.assertIn(DAEMONS + "com.apple.CommCenter.plist", jobs)
        self.assertIn(DAEMONS + "com.apple.CommCenter-noncellular.plist", jobs)
        for label in ("other", "PerfPowerServices", "wifid", "off", "silent"):
            self.assertNotIn(f"{DAEMONS}com.apple.{label}.plist", jobs)
        # each job's file and the cache agree, and what was registered has not changed
        for key, entry in jobs.items():
            path = self.root / "tree/LaunchDaemons" / key.rsplit("/", 1)[-1]
            self.assertEqual(plistlib.loads(path.read_bytes()), entry)
        for entry in self.registered:
            self.assertEqual(jobs[f"{DAEMONS}{entry['Label']}.plist"], entry)
        self.assertEqual(report["left_out"]["registered already"], ["com.apple.sleepd"])

    def test_a_second_run_adds_nothing(self):
        restore_jobs.restore(self.root / "tree", self.stock, self.features)
        first = (self.root / "tree/xpc/launchd.plist").read_bytes()
        self.assertEqual(restore_jobs.restore(self.root / "tree", self.stock, self.features)["added"], 0)
        self.assertEqual(first, (self.root / "tree/xpc/launchd.plist").read_bytes())

    def test_wifi_jobs_and_programs(self):
        programs = self.root / "paths.txt"
        programs.write_text("Path = usr/libexec/library\nPath = usr/libexec/wifid\n")
        report = restore_jobs.restore(self.root / "tree", self.stock, self.features,
                                      restore_jobs.presence(programs, None), wifi=True)
        self.assertEqual(report["added_labels"], ["com.apple.library", "com.apple.wifid"])
        wifid = self.cache()["LaunchDaemons"][DAEMONS + "com.apple.wifid.plist"]
        self.assertTrue(wifid["RunAtLoad"])
        self.assertNotIn("_LimitLoadToDeviceTree", wifid)

    def test_wrong_inputs_are_refused(self):
        small = self.root / "small.plist"
        small.write_bytes(plistlib.dumps({"LaunchDaemons": {}}))
        before = (self.root / "tree/xpc/launchd.plist").read_bytes()
        with self.assertRaisesRegex(ValueError, "not the stock cache"):
            restore_jobs.restore(self.root / "tree", small, self.features)
        (self.root / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "no feature flags"):
            restore_jobs.restore(self.root / "tree", self.stock, self.root / "empty")
        self.assertEqual(before, (self.root / "tree/xpc/launchd.plist").read_bytes())

    def test_whole_ramdisk(self):
        if MKAPFS is None:
            self.skipTest("no mkapfs.py given")
        source, output, firmware = self.root / "in.apfs", self.root / "out.apfs", self.root / "fw"
        listing = self.root / "in.tsv"
        listing.write_text("100755\t0\t0\tsbin/init\n100640\t25\t25\tfw/gpu.bin\n")
        subprocess.run([sys.executable, str(MKAPFS), "-z", "--plain", "fw", "-o", str(source),
                        f"annibale={self.root / 'tree'},manifest={listing}"], check=True, stdout=subprocess.DEVNULL)
        firmware.mkdir()
        for name in ("amss20.bin", "phy_ucode20.elf", "tmel_peach_20.elf", "aux_ucode20.elf", "bdwlan.elf",
                     "qdss_trace_config_v2.cfg", "regdb.bin"):
            (firmware / name).write_bytes(name.encode() * 3000)
        command = [sys.executable, str(HERE / "build_ramdisk.py"), "--ramdisk", str(source), "--stock-cache",
                   str(self.stock), "--features", str(self.features), "--mkapfs", str(MKAPFS), "--output", str(output)]
        bad = subprocess.run([*command, "--fw-dir", str(firmware), "--cmdline", "pcie=10"], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("pcie_power=1", bad.stderr)
        self.assertFalse(output.exists())
        subprocess.run([*command, "--fw-dir", str(firmware), "--cmdline",
                        "pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1 fb_haotian=1"], check=True, capture_output=True)
        report = json.loads(output.with_suffix(".json").read_text())
        self.assertFalse(report["tested_on_device"])
        files = {path: (kind, inode) for path, kind, inode in
                 build_ramdisk.walk(build_ramdisk.Container(str(output)).volumes()[0])}
        self.assertEqual(files["/sbin/init"][1].mode & 0o7777, 0o755)
        self.assertEqual((files["/fw/gpu.bin"][1].mode & 0o7777, files["/fw/gpu.bin"][1].owner), (0o640, 25))
        self.assertEqual(files["/fw/amss20.bin"][1].contents(), b"amss20.bin" * 3000)
        self.assertEqual(plistlib.loads(files["/fw/com.apple.InterfaceNamer.control.plist"][1].contents()),
                         {"ConfigureNewInterfaces": True})
        skeleton = files["/etc/var.skel"][1].contents().decode()
        self.assertEqual(skeleton.count("/private/var/mobile/Library/SpringBoard\n"), 1)
        self.assertIn("/private/var/preferences/SystemConfiguration/com.apple.InterfaceNamer.control.plist\t/fw/", skeleton)
        self.assertEqual(files["/etc/link"][1].symlink_target_bytes().rstrip(b"\0"), b"/private/etc/target")
        self.assertIn("/LaunchDaemons/com.apple.wifid.plist", files)
        again = subprocess.run(command, capture_output=True, text=True)
        self.assertIn("refusing to overwrite", again.stderr)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
        MKAPFS = Path(sys.argv.pop(1)).resolve()
    unittest.main()
