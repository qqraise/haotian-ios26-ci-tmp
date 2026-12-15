# Audio and model diagnostics, 2026-12-15

User review of v6: volume adjustment works; physical speaker output remains silent;
Settings still displayed iPhone X. This upload does not claim a completed audio fix.

- v5/v6 snapshots show VA Init Status=0 and working system output routing. v5 PCM
  drains completed without backlog or DMA errors; these do not establish audibility.
- v8 individual ArtworkTraits queries (clear/obfuscated names) returned the new
  ArtworkDeviceProductDescription. The actual Settings page has not been verified.
- v8 final log explicitly discarded its middle, retaining the first 256 KB and last
  1 MB. Missing later sound_test/probe lines cannot establish that either stalled or
  failed to execute. The earlier "wait stalled" interpretation was withdrawn.
- The v8 VA initialization evidence is the 050 snapshot; it is absent from the final
  log because of truncation. No post-guard/live playback register results survived.
- Android, haotian and B slot were verified after the recovery script timed out.
- v9 moves the independent artwork probe before sound_test and enables an attenuated,
  protected driver test tone for a 150-second temporary test. It has not been booted.

Build: [49480344111](https://github.com/to-mid/haotian-ios26-port/actions/runs/49480344111),
kernel source commit 43ab9f0104822bfd9a0dd7d282e8d137fc2fccf8, full compile passed.
Twelve amplifier state-machine modes passed ASan/UBSan; TDM packet/failure tests
passed. Identity library and independent probe compiled as arm64e and passed ad-hoc
signature verification. Each rebuilt RAM image checked 162 original entries.
Runtime bulk-query and audible-output verification remain pending.

Published logs are selected audio diagnostic lines with original line numbers and
SHA256 references. Unrelated app/OS output and register/memory dumps are excluded.
Raw logs remain local. No Apple cache/device-tree/configuration data, firmware,
speaker calibration, ramdisks, loader images, payload binaries or microphone audio
are included. No partition was flashed.

The scripts under boot-test/audio-fix-20261214 require local, hash-checked device
artifacts and the original host-trigger baseline. Those dependencies are deliberately
not bundled. Source scripts are supplied to review the exact preparation and boot
procedure; they are not a standalone distributable phone image.

The boot runner requires --serial DEVICE or HAOTIAN_ADB_SERIAL; no device serial
is embedded in the published source.
