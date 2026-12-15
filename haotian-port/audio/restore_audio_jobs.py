#!/usr/bin/env python3
"""Restore only iOS audio services from the target's stock launchd cache.

Apple configuration stays local. This script neither fabricates Mach services
nor changes the stock executable, identity, lifecycle or service attributes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib


def feature_flags(directory):
    flags = {}
    for path in directory.glob('features-*.plist'):
        domain = path.stem.removeprefix('features-')
        for name, entry in plistlib.loads(path.read_bytes()).items():
            enabled = False
            if isinstance(entry, dict):
                enabled = bool(entry['Enabled']) if 'Enabled' in entry else entry.get('DevelopmentPhase') == 'FeatureComplete'
            elif isinstance(entry, bool):
                enabled = entry
            flags[domain + '/' + name] = enabled
    return flags


OMIT = object()


def resolve(node, flags):
    if isinstance(node, dict):
        if '#IfFeatureFlagEnabled' in node or '#IfFeatureFlagDisabled' in node:
            if '#IfFeatureFlagEnabled' in node:
                key = node['#IfFeatureFlagEnabled']
                assert key.split('/')[0] in ('AirPlay', 'CoreAudioServices', 'SoundAnalysis'), key
                enabled = flags.get(key, False)
            else:
                key = node['#IfFeatureFlagDisabled']
                assert key.split('/')[0] in ('AirPlay', 'CoreAudioServices', 'SoundAnalysis'), key
                enabled = not flags.get(key, False)
            branch = '#Then' if enabled else '#Else'
            return resolve(node[branch], flags) if branch in node else OMIT
        result = {}
        for key, value in node.items():
            value = resolve(value, flags)
            if value is not OMIT:
                result[key] = value
        return result
    if isinstance(node, list):
        return [value for child in node if (value := resolve(child, flags)) is not OMIT]
    return node


def restore(stock, destination, diagnostic=False):
    cache = plistlib.loads((stock / 'stock-launchd.plist').read_bytes())
    jobs = cache['LaunchDaemons']
    flags = feature_flags(stock)
    for domain in ('AirPlay', 'CoreAudioServices', 'SoundAnalysis'):
        assert (stock / ('features-' + domain + '.plist')).is_file(), domain
    destination.mkdir(exist_ok=True, parents=True)
    records = []
    for label, program in (
        ('com.apple.audiomxd', '/usr/libexec/audiomxd'),
        ('com.apple.mediaremoted', '/System/Library/PrivateFrameworks/MediaRemote.framework/Support/mediaremoted'),
    ):
        original = jobs['/System/Library/LaunchDaemons/' + label + '.plist']
        job = resolve(original, flags)
        assert job['Label'] == label and job['ProgramArguments'] == [program]
        assert job['UserName'] == 'mobile'
        job['MachServices'] = {key: value for key, value in job['MachServices'].items() if value is not False}
        job['StandardOutPath'] = job['StandardErrorPath'] = '/dev/console'
        if diagnostic and label == 'com.apple.audiomxd':
            job.setdefault('EnvironmentVariables', {})['OS_ACTIVITY_DT_MODE'] = 'YES'
        if label == 'com.apple.audiomxd':
            assert all(key in job['MachServices'] for key in (
                'com.apple.audio.AudioSession', 'com.apple.audio.SystemSoundServer-iOS',
                'com.apple.audio.driver-registrar', 'com.apple.coremedia.volumecontroller.xpc'))
        out = destination / (label + '.plist')
        assert not out.exists(), 'refusing to overwrite existing job: ' + str(out)
        raw = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        out.write_bytes(raw)
        out.chmod(0o644)
        records.append({'label': label, 'program': program,
                        'sha256': hashlib.sha256(raw).hexdigest(),
                        'source_sha256': hashlib.sha256(plistlib.dumps(original)).hexdigest(),
                        'mach_services': len(job['MachServices'])})
    return records


def update_cache(path, destination, records):
    """The port boots with launchd_unsecure_cache=1; files alone are ignored."""
    cached = plistlib.loads(path.read_bytes())
    original_jobs = dict(cached['LaunchDaemons'])
    for item in records:
        name = item['label'] + '.plist'
        key = '/System/Library/LaunchDaemons/' + name
        assert key not in original_jobs, 'audio service already cached: ' + key
        cached['LaunchDaemons'][key] = plistlib.loads((destination / name).read_bytes())
    assert len(cached['LaunchDaemons']) == len(original_jobs) + 2
    assert all(cached['LaunchDaemons'][key] == job for key, job in original_jobs.items())
    path.write_bytes(plistlib.dumps(cached, fmt=plistlib.FMT_BINARY))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stock', type=Path)
    p.add_argument('destination', type=Path)
    p.add_argument('--cache', type=Path, required=True, help='RAM image xpc/launchd.plist; required for cached boot')
    p.add_argument('--diagnostic', action='store_true', help='Enable audiomxd console diagnostics')
    a = p.parse_args()
    records = restore(a.stock, a.destination, a.diagnostic)
    if a.cache:
        update_cache(a.cache, a.destination, records)
    print(json.dumps(records, indent=2))
