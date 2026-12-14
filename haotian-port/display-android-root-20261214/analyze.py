#!/usr/bin/env python3
"""Reproduce the quantitative findings from the validated Android captures."""
import csv
import hashlib
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVENT_RE = re.compile(r"(\d+\.\d+): sde_evtlog: \d+\|([^:]+):\d+\|(.+)")
TAGS = {
    "te_read_pointer_irq": "sde_encoder_phys_cmd_te_rd_ptr_irq",
    "trigger_start": "sde_encoder_phys_cmd_trigger_start",
    "write_pointer_irq": "sde_encoder_phys_cmd_wr_ptr_irq",
    "frame_done": "_sde_encoder_phys_signal_frame_done",
}


def quantiles(values):
    values = sorted(values)
    if not values:
        return None
    return {
        "count": len(values),
        "median": round(statistics.median(values), 6),
        "p10": round(values[int((len(values) - 1) * 0.1)], 6),
        "p90": round(values[int((len(values) - 1) * 0.9)], 6),
        "min": round(values[0], 6),
        "max": round(values[-1], 6),
    }


def read_regs(path):
    result = {}
    block = None
    for line in path.read_text().splitlines():
        if line.startswith("["):
            block = line.split()[0].lstrip("[").rstrip("]")
        match = re.match(r"0x([0-9a-f]+): ((?:[0-9a-f]{8} ?)+)", line)
        if match:
            for index, value in enumerate(match[2].split()):
                result[f"{block}:0x{int(match[1], 16) + 4 * index:05x}"] = f"0x{int(value, 16):08x}"
    return result


def analyze_phase(phase, expected_hz):
    directory = ROOT / "focused"
    text = (directory / f"{phase}-trace.txt").read_text()
    events = []
    markers = []
    for line in text.splitlines():
        match = EVENT_RE.search(line)
        if match:
            data = [int(value, 16) for value in match[3].split("|")]
            if data[0] == 0x42:  # This capture's physical DSI encoder.
                events.append((float(match[1]), match[2], data))
        marker = re.search(r"(\d+\.\d+): tracing_mark_write: (.+)", line)
        if marker:
            markers.append({"time_s": float(marker[1]), "name": marker[2]})
    lower = next(m["time_s"] for m in markers if m["name"].startswith("BEGIN_")) + 1
    upper = next(m["time_s"] for m in markers if m["name"].startswith("END_")) - 0.5
    steady = [e for e in events if lower <= e[0] <= upper]
    stats = (directory / f"{phase}-trace-stats.txt").read_text()
    lost = sum(int(v) for v in re.findall(r"^overrun: (\d+)", stats, re.M))
    dropped = sum(int(v) for v in re.findall(r"^dropped events: (\d+)", stats, re.M))
    samples = []
    for index in (1, 2, 3):
        path = directory / f"{phase}-{index}.txt"
        snapshot = path.read_text()
        mode = re.search(r'mode: "(1440[^\"]+)": (\d+)', snapshot)
        fps = re.search(r"^fps: ([\d.]+)", snapshot, re.M)
        samples.append({
            "file": str(path.relative_to(ROOT)),
            "mode": mode[1], "mode_hz": int(mode[2]), "measured_fps": float(fps[1]),
            "registers": read_regs(path),
        })
    cadence = {}
    for name, tag in TAGS.items():
        times = [e[0] for e in steady if e[1] == tag]
        cadence[name] = quantiles([(b - a) * 1000 for a, b in zip(times, times[1:])])
    # Pair by the hardware frame number, not by the closest IRQ of any kind.
    starts = {}
    durations = []
    for timestamp, tag, data in steady:
        if tag == TAGS["trigger_start"] and data[1] == 0:
            starts[data[4]] = timestamp
        elif tag == TAGS["frame_done"] and data[3] == 9 and data[7] == 1:
            key = (data[8] - 1) & 0xFFFFFFFF
            if key in starts:
                elapsed = (timestamp - starts.pop(key)) * 1000
                if 0 <= elapsed < 50:
                    durations.append(elapsed)
    with (ROOT / f"timeline-{phase}.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["monotonic_seconds", "tag", "data_hex"])
        for timestamp, tag, data in steady:
            writer.writerow([f"{timestamp:.6f}", tag, " ".join(hex(v) for v in data)])
    return {
        "expected_hz": expected_hz,
        "valid_mode_comparison": all(s["mode_hz"] == expected_hz for s in samples) and lost == 0 and dropped == 0,
        "steady_window_seconds": [lower, upper],
        "trace_overruns": lost, "trace_dropped_events": dropped,
        "cadence_ms": cadence,
        "trigger_to_frame_done_ms": quantiles(durations),
        "samples": samples,
    }


def main():
    phases = {
        phase: analyze_phase(phase, hz)
        for phase, hz in [("active120_first", 120), ("active60", 60), ("active120_repeat", 120)]
    }
    result = {
        "date": "2026-12-14", "device": "haotian",
        "boot_id": (ROOT / "focused/boot-id.txt").read_text().strip(),
        "kernel": (ROOT / "focused/kernel.txt").read_text().strip(),
        "uptime_before": (ROOT / "focused/uptime-before.txt").read_text().strip(),
        "uptime_after": (ROOT / "focused/uptime-after.txt").read_text().strip(),
        "phases": phases,
        "interpretation_limits": [
            "TE/read-pointer IRQ is a driver event; it is not an independent optical panel measurement.",
            "Trigger-to-frame-done is the observed driver interval, not an oscilloscope measurement of DSI wire occupancy.",
            "Android explicitly starts frames with hardware autorefresh disabled in these samples; iOS inherited autorefresh is enabled.",
            "This difference is a prioritized causal hypothesis, not a verified fix.",
            "capture/ contains an earlier overrun trace and an ineffective 60 Hz request; use focused/ for quantitative conclusions.",
        ],
        "official_source": {
            "repository": "MiCode/vendor_opensource_display-drivers",
            "branch": "dada-v-oss", "commit": "edef4355ea99e442683a28609e16a51c6d3b3212",
            "limit": "Same-platform reference source; not asserted to be the exact source of the phone's current Android module.",
        },
    }
    (ROOT / "analysis.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    manifest = {}
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and path.name not in {"sha256.json"}:
            manifest[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / "sha256.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for phase, data in phases.items():
        print(phase, "valid=", data["valid_mode_comparison"],
              "fps=", [s["measured_fps"] for s in data["samples"]],
              "trigger_period_ms=", data["cadence_ms"]["trigger_start"]["median"],
              "start_to_done_ms=", data["trigger_to_frame_done_ms"]["median"])


if __name__ == "__main__":
    main()
