#!/usr/bin/env python3
"""Build pinned UniXNU Ath12kWifi component objects (stage 1: CI only).

Fetches UniXNU/Ath12kWifi and UniXNU/UniXNU-sheng at reviewed commits, runs the
component's own fetch-sources.sh / prepare.sh / build-ath12k-wifi.py, and writes
a manifest of the resulting objects with their SHA256. The objects are NOT
linked into the XNU kernel at this stage; the existing mk-ath12k.sh and the
kernel build are untouched. No Apple, Qualcomm or Xiaomi binary or firmware is
stored in this repository; generated sources stay in the work directory.

usage: build_component.py --work WORK --out OUT [--cache CACHE]
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ATH12KWIFI_REPO = "https://github.com/UniXNU/Ath12kWifi.git"
ATH12KWIFI_COMMIT = "aa9a1b024ffb5ca782fda6a4f43c23e32f5383af"
SHENG_REPO = "https://github.com/UniXNU/UniXNU-sheng.git"
SHENG_COMMIT = "7ef60815836d540da312697b89712956094d2a77"
KERNELORG = "https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git"
MIRROR = "https://mirrors.tuna.tsinghua.edu.cn/git/linux-stable.git"
BUILD_SCRIPT = "scripts/build-ath12k-wifi.py"


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def head(path):
    return run(["git", "-C", str(path), "rev-parse", "HEAD"],
               capture_output=True, text=True).stdout.strip()


def ensure_checkout(path, repo, commit):
    """Reuse a checkout only when its HEAD is the reviewed commit."""
    if (path / ".git").exists():
        if head(path) != commit:
            raise SystemExit(f"{path}: HEAD differs from reviewed {commit}")
        return
    if path.exists():
        raise SystemExit(f"{path} exists but is not a git checkout; refusing to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "clone", "--depth", "1", repo, str(path)])
    if head(path) != commit:
        run(["git", "-C", str(path), "fetch", "--depth", "1", "origin", commit])
        run(["git", "-C", str(path), "checkout", "--detach", commit])
    if head(path) != commit:
        raise SystemExit(f"{path}: could not pin {commit}")


def mirror():
    run(["git", "config", "--global", f"url.{MIRROR}.insteadOf", KERNELORG])


def sync_cache(module, cache):
    """Restore/refresh the pinned Linux/FreeBSD/supplicant sources and generated trees."""
    if cache is None:
        return
    for name in ("deps", "out"):
        src, dst = cache / name, module / name
        if src.is_dir() and not dst.exists():
            shutil.copytree(src, dst)
            print(f"build_component: restored {name} from cache")
    for name in ("deps", "out"):
        src, dst = module / name, cache / name
        if src.is_dir():
            cache.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, required=True, help="directory for the two checkouts")
    ap.add_argument("--out", type=Path, required=True, help="new directory for component objects")
    ap.add_argument("--cache", type=Path, help="optional directory to cache deps/ and out/")
    a = ap.parse_args()
    work, out = a.work.resolve(), a.out.resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    mirror()
    module = work / "Ath12kWifi"
    sheng = work / "UniXNU-sheng"
    ensure_checkout(module, ATH12KWIFI_REPO, ATH12KWIFI_COMMIT)
    ensure_checkout(sheng, SHENG_REPO, SHENG_COMMIT)
    sync_cache(module, a.cache.resolve() if a.cache else None)

    run(["bash", "tools/fetch-sources.sh"], cwd=module)
    run(["bash", "tools/prepare.sh"], cwd=module)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(HERE) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    run([sys.executable, str(sheng / BUILD_SCRIPT), str(module), str(out)], env=env)
    sync_cache(module, a.cache.resolve() if a.cache else None)

    report = json.loads((out / "build-report.json").read_text())
    objects = report["objects"]
    if not objects:
        raise SystemExit("build-report.json contains no objects")
    manifest = {
        "stage": 1,
        "component_repo": ATH12KWIFI_REPO,
        "component_commit": ATH12KWIFI_COMMIT,
        "build_script_repo": SHENG_REPO,
        "build_script_commit": SHENG_COMMIT,
        "mirror": MIRROR,
        "build_report_sha256": sha256(out / "build-report.json"),
        "objects": len(objects),
        "objects_sha256": [o["object_sha256"] for o in objects],
        "linked_into_kernel": False,
    }
    (out / "component-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({k: v for k, v in manifest.items() if k != "objects_sha256"}, indent=2))


if __name__ == "__main__":
    main()
