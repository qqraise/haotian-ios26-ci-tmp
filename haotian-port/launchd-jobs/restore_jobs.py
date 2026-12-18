#!/usr/bin/env python3
"""Register the services iOS's own applications look up, from the target's stock launchd cache.

usage: restore_jobs.py --stock-cache launchd.plist --features DIR [--programs LIST | --rootfs DIR]
                       [--allow WORD]... [--report FILE] RAMDISK_TREE

haotian's RAM disk registers about thirty jobs; 23G90's own cache has 691. An application whose service
nobody registered gets an invalid connection at once, and several of Apple's quit on it. This adds the
others the way the K90 port does (iola1999/hackios-xnu-userland userland/mkjobs.py --rest and
hackios-redmi-k90-annibale tools/k90auto/package.py add_rest_jobs): every LaunchDaemon and LaunchAngel
that has a Mach service, started only when something looks that service up -- RunAtLoad, KeepAlive and the
other start triggers are taken out -- except those in DENY. Jobs that are registered already stay as they
are, and no second job takes a label or a service one of them has.

The stock cache is /System/Library/xpc/launchd.plist and the features are
/System/Library/FeatureFlags/Domain/*.plist of your own 23G90 system volume. Both, and the jobs made from
them, are Apple's: they stay on your machine.
"""
import argparse
import json
from pathlib import Path
import plistlib

JOB_DIRECTORIES = ("/System/Library/LaunchDaemons/", "/System/Library/LaunchAngels/")

# mkjobs.py's DENY, as package.py uses it for iOS 26 with sound (REST_ALLOW: com.apple.dmd, audio), and its
# REST_DENY. Why each is there is written in those two files; in short, they drive hardware that is not
# there, change the system, or start, stop and are asked for again without a pause.
DENY = (
    "watchdog", "wifi", "WiFi", "bluetooth", "BTServer", "softwareupdate", "datamigrator", "backupd",
    "thermalmonitord", "keybagd", "nfcd", "biometrickitd", "pearld", "obliterat", "storage_mounter",
    "com.apple.fud", "sepd", "seputil", "lockdown", "jetsamproperties", "purplebuddy", "restore", "usb",
    "dockaccessoryd", "mobileassetd", "bird", "homed", "routined", "duetexpertd", "syncdefaultsd",
    "photoanalysisd", "nearbyd", "fairplayd.H2",
    "com.apple.PerfPowerServices",
)
# These six go in as Apple ships them, launch events included (package.py ON_DEMAND_JOBS; none has RunAtLoad).
# ReportCrash is the receiver of EXC_CORPSE_NOTIFY: without it an application that dies leaves the line
# "Failed to send exception EXC_CORPSE_NOTIFY. error code: 5" and no report.
AS_SHIPPED = ("com.apple.ReportCrash", "com.apple.appprotectiond", "com.apple.biomed", "com.apple.contextstored",
              "com.apple.dasd", "com.apple.linkd")
START_TRIGGERS = ("RunAtLoad", "KeepAlive", "StartInterval", "StartCalendarInterval", "WatchPaths",
                  "QueueDirectories", "StartOnMount", "LaunchEvents")
# installd's own plist runs it as _installd, whom a data volume made from the template does not know.
RUN_AS_ROOT = {"com.apple.mobile.installd"}
# With the driver up, Settings needs these two; they are named jobs in build.sh and keep their triggers.
WIFI_JOBS = ("com.apple.wifid", "com.apple.wifip2pd")

OMIT = object()


def feature_flags(directory):
    """Domain/Feature -> enabled, as mkjobs.py reads FeatureFlags/Domain/*.plist."""
    flags = {}
    for path in sorted(Path(directory).glob("*.plist")):
        domain = path.stem.removeprefix("features-")
        data = plistlib.loads(path.read_bytes())
        if not isinstance(data, dict):
            continue
        for name, entry in data.items():
            enabled = False
            if isinstance(entry, dict):
                enabled = bool(entry["Enabled"]) if "Enabled" in entry else \
                    entry.get("DevelopmentPhase") == "FeatureComplete"
            elif isinstance(entry, bool):
                enabled = entry
            flags[f"{domain}/{name}"] = enabled
    if not flags:
        raise ValueError(f"{directory}: no feature flags; copy System/Library/FeatureFlags/Domain there")
    return flags


def resolve(node, flags):
    if isinstance(node, dict):
        if "#IfFeatureFlagEnabled" in node or "#IfFeatureFlagDisabled" in node:
            if "#IfFeatureFlagEnabled" in node:
                enabled = flags.get(node["#IfFeatureFlagEnabled"], False)
            else:
                enabled = not flags.get(node["#IfFeatureFlagDisabled"], False)
            branch = "#Then" if enabled else "#Else"
            return resolve(node[branch], flags) if branch in node else OMIT
        pairs = ((key, resolve(value, flags)) for key, value in node.items())
        return {key: value for key, value in pairs if value is not OMIT}
    if isinstance(node, list):
        return [value for child in node if (value := resolve(child, flags)) is not OMIT]
    return node


def kept_events(label, events):
    """The launch events an on-demand job keeps (mkjobs.py --rest)."""
    kept = {}
    if events.get("com.apple.xpc.activity"):
        kept["com.apple.xpc.activity"] = events["com.apple.xpc.activity"]
    if label == "com.apple.weatherd" and events.get("com.apple.nsurlsessiond-events"):
        kept["com.apple.nsurlsessiond-events"] = events["com.apple.nsurlsessiond-events"]
    if label in ("com.apple.cloudphotod", "com.apple.mediaanalysisd"):
        fastpass = {name: task for name, task in events.get("com.apple.bg.system.task", {}).items()
                    if "FastPassTask" in task.get("NonRepeatingTask", {})}
        if fastpass:
            kept["com.apple.bg.system.task"] = fastpass
    return kept


def program_of(job):
    return job.get("Program") or (job.get("ProgramArguments") or [""])[0]


def baseband_twin(job, registered):
    """CommCenter's two plists share a label; launchd loads one of them by the device tree's baseband node."""
    to, off = job.get("_LimitLoadToDeviceTree"), job.get("_LimitLoadFromDeviceTree")
    return any(other.get("Label") == job["Label"] and
               ((to and other.get("_LimitLoadFromDeviceTree") == to) or
                (off and other.get("_LimitLoadToDeviceTree") == off)) for other in registered)


def select(stock, flags, registered, present=None, allow=(), wifi=False):
    """What to add to the {cache key: job} registered, as another such, and {reason: [labels]} of the rest."""
    deny = tuple(word for word in DENY if word not in allow)
    chosen, left = {}, {}
    jobs = list(registered.values())
    labels = {job["Label"] for job in jobs}
    services = {name for job in jobs for name in job.get("MachServices", {})}

    def skip(reason, label):
        left.setdefault(reason, []).append(label)

    for key in sorted(stock):
        directory = next((d for d in JOB_DIRECTORIES if key.startswith(d)), None)
        name = key.rsplit("/", 1)[-1].removesuffix(".plist")
        named = wifi and name in WIFI_JOBS
        if key in registered:
            skip("registered already", name)
            continue
        if directory is None:
            skip("not one of the system volume's own jobs", name)
            continue
        if not named and any(word in name for word in deny):
            skip("denied", name)
            continue
        job = resolve(stock[key], flags)
        if isinstance(job.get("MachServices"), dict):
            job["MachServices"] = {n: v for n, v in job["MachServices"].items() if v is not False}
        if job.get("Disabled") is True or not job.get("MachServices") or not job.get("Label"):
            skip("disabled, or no Mach service could start it", name)
            continue
        if present is not None and not present(program_of(job)):
            skip("its program is not on the system volume", name)
            continue
        twin = baseband_twin(job, jobs)
        if job["Label"] in labels and not twin:
            skip("registered already", name)
            continue
        shared = set() if twin else services & set(job["MachServices"])
        if shared:
            skip("one of its services is registered already", name)
            continue
        if named:
            # the loader's device tree has no "wlan" node to load it by
            job.pop("_LimitLoadToDeviceTree", None)
        elif name not in AS_SHIPPED:
            events = kept_events(job["Label"], job.get("LaunchEvents") or {})
            for trigger in START_TRIGGERS:
                job.pop(trigger, None)
            if events:
                job["LaunchEvents"] = events
        if job["Label"] in RUN_AS_ROOT:
            job["UserName"] = "root"
            job.pop("GroupName", None)
        job["StandardErrorPath"] = job["StandardOutPath"] = "/dev/console"
        chosen[key] = job
        jobs.append(job)
        labels.add(job["Label"])
        services |= set(job["MachServices"])
    return chosen, left


def restore(tree, stock_cache, features, present=None, allow=(), wifi=False):
    """Add the jobs to an extracted RAM disk: LaunchDaemons/ and xpc/launchd.plist, which must agree."""
    tree = Path(tree)
    cache_path = tree / "xpc/launchd.plist"
    cache = plistlib.loads(cache_path.read_bytes())
    stock = plistlib.loads(Path(stock_cache).read_bytes())["LaunchDaemons"]
    before = dict(cache["LaunchDaemons"])
    if len(stock) < 300:
        raise ValueError(f"{stock_cache} has {len(stock)} jobs: that is not the stock cache of 23G90 (691)")
    chosen, left = select(stock, feature_flags(features), before, present, allow, wifi)
    files = {}
    for key, job in chosen.items():
        path = tree / "LaunchDaemons" / key.rsplit("/", 1)[-1]
        if path.exists() or path in files:
            raise ValueError(f"refusing to replace the job {path.name}")
        files[path] = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
    for path, data in files.items():
        path.write_bytes(data)
        path.chmod(0o644)
    cache["LaunchDaemons"].update(chosen)
    if any(cache["LaunchDaemons"][key] != job for key, job in before.items()):
        raise AssertionError("a registered job changed")
    cache_path.write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return {"registered_before": len(before), "added": len(chosen),
            "registered_after": len(cache["LaunchDaemons"]),
            "added_labels": sorted(job["Label"] for job in chosen.values()),
            "left_out": {reason: sorted(names) for reason, names in sorted(left.items())}}


def presence(programs, rootfs):
    if programs is not None:
        paths = {"/" + line.strip().removeprefix("Path = ").lstrip("/")
                 for line in Path(programs).read_text(errors="replace").splitlines() if line.strip()}
        return lambda program: program in paths
    if rootfs is not None:
        return lambda program: (Path(rootfs) / program.lstrip("/")).is_file()
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stock-cache", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--programs", type=Path, help="paths on the system volume, one a line (or a 7z -slt listing)")
    where.add_argument("--rootfs", type=Path, help="the extracted system volume")
    parser.add_argument("--allow", action="append", default=[], metavar="WORD", help="take one word out of DENY")
    parser.add_argument("--wifi", action="store_true", help="also wifid and wifip2pd, if they are not registered")
    parser.add_argument("--report", type=Path)
    parser.add_argument("tree", type=Path, help="the extracted RAM disk")
    args = parser.parse_args()
    report = restore(args.tree, args.stock_cache, args.features, presence(args.programs, args.rootfs),
                     args.allow, args.wifi)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['registered_before']} jobs were registered, {report['added']} added")
    for reason, names in report["left_out"].items():
        print(f"  left out, {reason}: {len(names)}")


if __name__ == "__main__":
    main()
