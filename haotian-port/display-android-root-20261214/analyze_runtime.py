#!/usr/bin/env python3
"""Validate unlocked command captures and the single-boot panel A/B tests."""
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODES = json.loads((ROOT / "live-panel-modes.json").read_text())


def decode_trace(text):
    markers = {}
    packets = []
    events = []
    for line in text.splitlines():
        timestamp = re.search(r"(\d+\.\d+):", line)
        if not timestamp:
            continue
        timestamp = float(timestamp[1])
        marker = re.search(r"tracing_mark_write: (\S+)", line)
        if marker:
            markers[marker[1]] = timestamp
        if "dsi_tx:" in line:
            length = int(re.search(r"len=(\d+)", line)[1])
            payload = [int(value, 16) for value in re.findall(r"b\d+=(0x[0-9a-f]+)", line)]
            flags = int(re.search(r"msg_flags=(0x[0-9a-f]+)", line)[1], 16)
            packets.append({
                "time_s": timestamp,
                "type": int(re.search(r"msg_type=(\d+)", line)[1]),
                "length": length, "payload_prefix": bytes(payload[:length]).hex(" "),
                "flags_hex": hex(flags), "low_power_flag": bool(flags & 2),
            })
        event = re.search(r"sde_evtlog: \d+\|([^:]+):\d+\|(.+)", line)
        if event:
            data = [int(value, 16) for value in event[2].split("|")]
            if data[0] == 0x42:
                events.append((timestamp, event[1], data))
    return markers, packets, events


def cadence(events, begin, end):
    result = {}
    for tag in ("sde_encoder_phys_cmd_te_rd_ptr_irq", "sde_encoder_phys_cmd_trigger_start",
                "sde_encoder_phys_cmd_wr_ptr_irq", "_sde_encoder_phys_signal_frame_done"):
        timestamps = [t for t, name, _ in events if name == tag and begin + 1 <= t <= end - 0.5]
        intervals = [(b - a) * 1000 for a, b in zip(timestamps, timestamps[1:])]
        result[tag] = {"events": len(timestamps), "median_interval_ms": round(statistics.median(intervals), 6) if intervals else None}
    return result


def sequence_match(packets, mode):
    actual = [(p["type"], p["payload_prefix"]) for p in packets]
    expected = [(p["type"], p["payload"]) for p in MODES[mode]["packets"]]
    return actual == expected


def trace_losses(path):
    text = path.read_text()
    return {
        key: sum(int(n) for n in re.findall(r"^" + key + r": (\d+)", text, re.M))
        for key in ("overrun", "dropped events")
    }


def analyze_unlocked():
    directory = ROOT / "unlocked_commands03"
    markers, packets, events = decode_trace((directory / "commands-trace.txt").read_text())
    result = {"boot_id": (directory / "boot-id.txt").read_text().strip(), "losses": trace_losses(directory / "trace-stats.txt"), "phases": {}}
    for rate, mode in ((60, "auto60"), (120, "auto120")):
        begin, end = markers[f"REQUEST_{rate}"], markers[f"COMPLETE_{rate}"]
        phase_packets = [p for p in packets if begin <= p["time_s"] <= end]
        samples = []
        for index in (1, 2):
            mode_text = (directory / f"mode-{rate}-{index}.txt").read_text()
            fps_text = (directory / f"fps-{rate}-{index}.txt").read_text()
            keyguard = (directory / f"keyguard-{rate}-{index}.txt").read_text()
            samples.append({
                "mode_hz": int(re.search(r'mode: "1440[^\n]+": (\d+)', mode_text)[1]),
                "measured_fps": float(re.search(r"fps: ([\d.]+)", fps_text)[1]),
                "unlocked": "showing=false" in keyguard and "inputRestricted=false" in keyguard,
            })
        result["phases"][str(rate)] = {
            "samples": samples, "exact_live_dt_sequence_match": sequence_match(phase_packets, mode),
            "packets": phase_packets, "cadence": cadence(events, begin, end),
        }
    return result


def analyze_panel(directory_name):
    directory = ROOT / directory_name
    markers, packets, events = decode_trace((directory / "trace.txt").read_text())
    result = {
        "boot_id": (directory / "boot-id.txt").read_text().strip(),
        "losses": trace_losses(directory / "trace-stats.txt"),
        "restoration": (directory / "mode-restoration.txt").read_text().strip(), "stages": {},
    }
    for stage in ("auto120_before", "fixed120", "auto120_after"):
        mode = "fixed120" if stage == "fixed120" else "auto120"
        begin, end = markers[f"BEGIN_{stage}"], markers[f"END_{stage}"]
        phase_packets = [p for p in packets if begin <= p["time_s"] <= end]
        samples = []
        for index in (1, 2, 3):
            fps = (directory / f"{stage}-fps-{index}.txt").read_text()
            vsync = (directory / f"{stage}-hw-vsync-{index}.txt").read_text()
            keyguard = (directory / f"{stage}-keyguard-{index}.txt").read_text()
            registers = (directory / f"{stage}-intf-{index}.txt").read_text()
            # +0x2b4 is the second word on the 0x362b0 output line.
            auto = re.search(r"^0x000362b0: [0-9a-f]+ ([0-9a-f]+)", registers, re.M)
            samples.append({
                "measured_fps": float(re.search(r"fps: ([\d.]+)", fps)[1]),
                "vendor_vsync_hz": float(re.search(r"fps: ([\d.]+)", vsync)[1]),
                "vendor_vsync_period_ns": int(re.search(r"vsync_period_ns:(\d+)", vsync)[1]),
                "unlocked": "showing=false" in keyguard and "inputRestricted=false" in keyguard,
                "dpu_autorefresh_config": "0x" + auto[1],
            })
        result["stages"][stage] = {
            "samples": samples, "exact_live_dt_sequence_match": sequence_match(phase_packets, mode),
            "packets": phase_packets, "all_packets_hs": bool(phase_packets) and all(not p["low_power_flag"] for p in phase_packets),
            "cadence": cadence(events, begin, end),
            "driver_write_result": (directory / f"{stage}-write.txt").read_text().strip(),
        }
    return result


def main():
    result = {"unlocked_mode_switch": analyze_unlocked()}
    for directory in ("panel_fixed_ab02", "panel_fixed_hs03", "panel_fixed_hs04"):
        if (ROOT / directory / "trace.txt").exists():
            result[directory] = analyze_panel(directory)
    (ROOT / "runtime-analysis.json").write_text(json.dumps(result, indent=2) + "\n")
    for directory, test in result.items():
        print(directory, "losses", test["losses"])
        for name, data in test.get("stages", {}).items():
            print(name, "exact_sequence", data["exact_live_dt_sequence_match"], "all_hs", data["all_packets_hs"],
                  "fps", [s["measured_fps"] for s in data["samples"]],
                  "vsync", [s["vendor_vsync_hz"] for s in data["samples"]])


if __name__ == "__main__":
    main()
