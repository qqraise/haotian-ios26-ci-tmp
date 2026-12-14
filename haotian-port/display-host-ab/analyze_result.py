#!/usr/bin/env python3
"""Report only a complete, internally consistent on-device comparison."""
import json
from pathlib import Path
import re
import argparse

ROOT = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument('--run-dir', type=Path, default=ROOT / 'device-run')
OUT = ap.parse_args().run_dir.resolve()
files = sorted(OUT.glob('*.log'))
lines = list(dict.fromkeys('HOST_AB' + line.split('HOST_AB', 1)[1] for path in files
                         for line in path.read_bytes().decode('utf-8', 'replace').splitlines()
                         if 'HOST_AB' in line))
(OUT / 'host-ab-lines.txt').write_text('\n'.join(lines) + '\n')

def fields(line):
    return dict(re.findall(r'([a-zA-Z_][a-zA-Z_0-9]*)=([^\s]+)', line))

phases = {}
results = []
restore = []
samples = []
for line in lines:
    item = fields(line)
    if 'HOST_AB phase_end ' in line:
        phases[item['name']] = item
    elif 'HOST_AB result ' in line:
        results.append(item)
    elif 'HOST_AB restore ' in line:
        restore.append(item)
    elif 'HOST_AB sample ' in line:
        samples.append(item)
recovery = json.loads((OUT / 'recovery.json').read_text()) if (OUT / 'recovery.json').exists() else {}
complete = set(phases) == {'auto_before', 'manual120', 'auto_after'} and len(results) == 1
checks = {}
if complete:
    result = results[0]
    checks['kernel_valid'] = result.get('valid') == '1'
    checks['registers_restored'] = any(r.get('drained') == r.get('registers_same') == '1' for r in restore)
    checks['rate_consistent'] = all(abs(int(p['rate_millihz']) - int(p['ac_delta']) * 1e12 / int(p['elapsed_ns'])) < 2
                                   for p in phases.values())
    checks['result_matches_phases'] = all(result[key] == phases[name]['rate_millihz'] for key, name in
        [('before_millihz', 'auto_before'), ('manual_millihz', 'manual120'), ('after_millihz', 'auto_after')])
    checks['request_accounting'] = int(phases['manual120']['attempts']) == (
        int(phases['manual120']['starts']) + int(phases['manual120']['pending_skips']))
    valid = all(checks.values())
    rates = [int(phases[name]['rate_millihz']) / 1000 for name in ('auto_before', 'manual120', 'auto_after')]
    if valid and 50 < rates[0] < 70 and 110 < rates[1] < 130 and 50 < rates[2] < 70:
        conclusion = 'host_trigger_causal_60_to_120_to_60'
    elif valid and all(50 < rate < 70 for rate in rates):
        conclusion = 'manual_posted_starts_did_not_raise_transport_rate'
    elif valid:
        conclusion = 'valid_comparison_requires_rate_and_timing_review'
    else:
        conclusion = 'invalid_comparison_no_causal_conclusion'
else:
    valid, rates, conclusion = False, [], 'incomplete_comparison_no_causal_conclusion'
report = {'complete': complete, 'valid': valid, 'checks': checks, 'rates_hz': rates,
          'session_complete': valid and recovery.get('android_restored') is True,
          'conclusion': conclusion, 'phases': phases, 'results': results, 'restore': restore,
          'recovery': recovery, 'samples': samples, 'evidence_files': [str(f) for f in files]}
(OUT / 'analysis.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({k: v for k, v in report.items() if k not in ('samples', 'evidence_files')}, indent=2))
