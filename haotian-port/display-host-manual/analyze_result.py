#!/usr/bin/env python3
"""Summarize normal presentation without treating requested Hz as measured Hz."""
from pathlib import Path
import json
import re
import argparse

ROOT = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument('--run-name', default='device-run')
OUT = ROOT / ap.parse_args().run_name
raw_lines = [line for path in sorted(OUT.glob('*.log'))
             for line in path.read_bytes().decode('utf-8', 'replace').splitlines()]
lines = list(dict.fromkeys('HOST_MANUAL' + line.split('HOST_MANUAL', 1)[1]
                          for line in raw_lines if 'HOST_MANUAL' in line))
windows = []
for line in lines:
    if 'present_window ' not in line:
        continue
    f = dict(re.findall(r'(\w+)=([^\s]+)', line))
    row = {k: int(f[k]) for k in ('elapsed_ns', 'submitted', 'completed', 'rate_millihz', 'buffer_changes_total')}
    row['auto'] = f['auto']
    windows.append(row)
# Snapshots can preserve a late window before the full log supplies earlier
# ones. The cumulative buffer-switch counter gives their chronological order.
windows.sort(key=lambda w: w['buffer_changes_total'])
previous_changes = 0
for row in windows:
    row['buffer_changes'] = row['buffer_changes_total'] - previous_changes
    previous_changes = row['buffer_changes_total']
    row['counter_window_complete'] = 0 <= row['buffer_changes'] <= row['submitted']
    row['active_120_window'] = (110000 <= row['rate_millihz'] <= 130000 and
        row['counter_window_complete'] and
        row['buffer_changes'] * 1e9 / row['elapsed_ns'] >= 100 and
        abs(row['completed'] - row['submitted']) <= 2 and row['auto'] == '00000001')
good = [w for w in windows if w['active_120_window']]
streak = longest = 0
for w in windows:
    streak = streak + 1 if w['active_120_window'] else 0
    longest = max(longest, streak)
driver = []
seen = set()
pattern = re.compile(r'MiniIOMobileFramebuffer: (\d+) frames in (\d+) ms \((\d+) a second\), '
                     r'(\d+) us each in the driver, after (\d+) us waiting for the GPU')
for line in raw_lines:
    match = pattern.search(line)
    if match and match.group(0) not in seen:
        seen.add(match.group(0))
        driver.append(dict(zip(('frames', 'elapsed_ms', 'fps', 'driver_us', 'gpu_wait_us'),
                               map(int, match.groups()))))
recovery = json.loads((OUT / 'recovery.json').read_text()) if (OUT / 'recovery.json').exists() else {}
report = {'manual_enabled': any('HOST_MANUAL enabled ' in l for l in lines),
          'initialization_failed': any('rejected ' in l or 'initialization_failed ' in l for l in lines),
          'active_120_windows': len(good), 'longest_120_streak': longest,
          'counter_gaps': sum(not w['counter_window_complete'] for w in windows),
          'normal_presentation_120_verified': longest >= 3,
          'windows': windows, 'driver_windows': driver, 'recovery': recovery,
          'limit': 'Buffer switches and interface completion counters; optical refresh is not measured.'}
(OUT / 'host-manual-lines.txt').write_text('\n'.join(lines) + '\n')
(OUT / 'analysis.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
