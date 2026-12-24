# Haotian protected CS35L43 / secondary TDM candidate

The target path is opt-in with `haotian_audio_play=1`. Without this argument the
identity/power/ASP probes retain their previous behavior and playback stays off.
`annibale_speaker=0` skips the entire initialization, including reset and firmware.

The implementation loads the stock HALO WMFW, reads its runtime algorithm table,
resolves WMDR coefficients and named controls, applies T/B base/music tuning and
device calibration, then configures secondary LPAIF TDM at 48 kHz, four 32-bit
slots (6.144 MHz). Stereo slots 0/1 feed the T/B DSP paths. The codec runs DSP_A
slave mode. The AudioReach path uses the TDM sink module, not the K90 I2S sink.
Unused receive slots and amplifier ASPTX outputs stay disabled.

Both amps start muted; HALO readiness and calibration readback precede output.
The feeder primes zero PCM before power-on. User volume is applied to PCM with a
minimum 18 dB attenuation; hardware digital gain uses this device's observed
stock setting. Protection firmware, current/voltage/temperature monitors, DC
watchdog and brownout settings remain enabled. I2C, firmware, startup or monitored
faults latch the path off and hold both amplifiers in hardware reset. The driver
also drains the DSP notification queue and checks for stalled HALO heartbeat.
Playback completion stalls stop the feeder after one second rather than retaining powered
outputs indefinitely. Idle output goes into muted standby after draining.

## Firmware stays local

Cloud builds contain a 96 KiB file-backed `__DATA,__cs35fw` placeholder only.
Populate it locally using this phone's stock images and factory calibration:

```sh
python3 haotian-port/audio/pack_kernel.py kernel firmware-directory \
  --output kernel-haotian-audio --manifest kernel-haotian-audio.json
```

Required files: `cs35l43-dsp1-spk-prot.wmfw`, `T-cs35l43-dsp1-spk-prot.bin`,
`B-cs35l43-dsp1-spk-prot.bin`, `T-cs35l43-delta-music-spk-prot.bin`,
`B-cs35l43-delta-music-spk-prot.bin`, `crus_calr.bin` (two little-endian uint32
factory values, T then B). The input kernel is preserved. Image length, Mach-O
section layout, CRCs and SHA256 manifest are checked. A missing or invalid bundle
prevents hardware access. No firmware blobs or calibration data belong in Git.
The packager pins each program/tuning file's SHA256 to the captured haotian
profile; matching version numbers alone do not permit different-device tuning.

## Verification boundary

Host tests exercise real-image packed/unpacked HALO loading and address
resolution, golden TDM packets, disabled initialization, warmup, startup failure,
health failure and DMA timeouts. They do not replace full XNU compilation or
physical playback tests. This is a candidate until a target boot demonstrates
HALO readiness, GPR completions, audible stereo, volume/mute and repeatable
startup/shutdown without protection faults.

Protocol references: MiCode `vendor_qcom_opensource_audio-kernel` commit
`d2ddef03a379bc82c7bcd08481e29e08bbff80eb`, and AudioReach graphservices
`pcm_tdm_api.h`, `hw_intf_cmn_api.h`, `audio_hw_clk_api.h`. Pin mappings, clocks,
identities and calibration order were checked against the actual haotian stock
device tree, logs, resource manager and ALSA controls.

## Cold-start evidence and diagnostic switches

Build 81c10c01 on the target verified 4975 PM words per amplifier and used the
vendor cold-load CORE_CONTROL values (0x80 before loading, 0x281 to start).
Both AUDIO_PLAY acknowledgements reached state 2, without the prior MPU bit,
and both returned to standby. This establishes amplifier startup, not audible
system playback: ringtone and Control Center still failed and no userspace PCM
or volume ioctl appeared in the captured kernel log.

Full physical PM readback costs about a minute and is now opt-in with
`haotian_audio_pm_verify=1`. Firmware validation and fault checks remain mandatory.
`haotian_audio_tone=1` opts into one 0.6-second, faded, low-level 1500 Hz
sequence (T, B, both), through the ordinary ring, guard and feeder. Both switches
default to zero. The tone does not overwrite queued system audio.

## iOS 26 system audio services

The baseline RAM image includes AnnibaleAudio.driver but only 29 launchd jobs.
On the target's iOS 26.6.2 (23G90), `/usr/libexec/audiomxd` serves AudioSession,
SystemSoundServer-iOS, driver registration and the volume controller. Its stock
definition is in `/System/Library/xpc/launchd.plist` under `LaunchDaemons`; the
standalone LaunchDaemons directory on the prepared system image is empty.
`mediaremoted` supplies the corresponding media control services. Both executables
were verified present on the target, but both jobs were absent from the RAM image.

`restore_audio_jobs.py STOCK_DIRECTORY DESTINATION --cache RAM_XPC_CACHE` restores
just those two jobs from a locally extracted stock-launchd.plist and
features-{AirPlay,CoreAudioServices,SoundAnalysis}.plist. It resolves the stock
feature conditions as the upstream job generator does, keeps the executable,
user and Mach service attributes, and directs diagnostics to the console. The
existing cached jobs and all other cache sections are preserved. Both the
standalone plist and its entry in the RAM image's xpc/launchd.plist are required
for this launchd_unsecure_cache=1 boot. Apple plists remain local.

Rebuilding the test RAM image verified all 162 original entries, including
unchanged bytes and mode/ownership except for two intentional edits: the
launchd cache gains the two jobs, and rc.jobs runs a bounded AudioToolbox test
(session activation, route, low-level AudioQueue tone and a lock sound).
No microphone recording is requested.

Kernel 6ed67fdf compiled in run 49441602201. The first on-device tone test
queued 28800 frames through the normal guard and feeder, completed all 288
periods including stabilization and silence drain, and returned both amplifiers
to standby without a protection stop. This verifies PCM transport, not audible
output. Its RAM image contained the two standalone jobs but had not yet updated
the central cache; consequently it did not start the audio mixer. The follow-up
RAM image updates both and is under target verification.

The target's bindfs explicitly allows PID 1 (or its private entitlement).
`audio_hal_mount.c` therefore replaces init as PID 1, performs one read-only
bind of `/annibale/hal` over the system HAL directory, and execs the original
`/sbin/launchd.ios` when present (the prepared image's original Apple binary),
falling back to `/sbin/launchd` only on ENOENT, with init's same PATH/HOME/TERM environment. The RAM HAL directory
contains only a link to AnnibaleAudio.driver. Compile and ad-hoc sign it with
`build_audio_hal_mount.py --output FILE`, put it at bin/audio_hal_mount in the
RAM image, and make etc/rc's final command `exec /annibale/bin/audio_hal_mount`.
It uses only getpid, mount, write and execve/exit syscalls and has no SDK library
dependencies. A failed mount is logged before handing control to launchd.

This restriction is necessary on this target image: after cached jobs were
restored, audiomxd successfully opened the kernel audio device and delivered the
initial volume ioctl, but also loaded Apple's other HAL drivers. The BTAudio
plugin repeatedly retried an unavailable service (2881 captured errors), and no
system PCM reached the driver. A child-process mount attempt was rejected by
the existing PID 1 restriction; the PID 1 handoff is the corrected candidate.

The PID 1 mount and corrected launchd handoff both passed on the target. The
following session activation, 28800-frame AudioQueue tone and system sound 1100
all returned success. However, AVAudioSession reported zero outputs and the
system AVOutputContext had zero devices; the HAL did not start PCM I/O. This is
a null-route result, not proof of audible system playback. The routing layer
is still under investigation. Five sanitizer-backed handoff regression cases
cover prepared and untouched roots, ENOENT fallback, other exec errors, mount
failure and refusal to run outside PID 1.

The verbose routing capture identifies the current profile as iPhone10,3 /
D22AP. VirtualAudio discovers the connected Speaker HAL port, but reports
unsupported product ID 16 and cannot construct a routing database. The user's
selected compatibility experiment is iPhone 15 Pro Max (iPhone16,2 / D84AP).
`audio_identity.c` interposes identity string getters, read-only hardware
model sysctls, and MGGetProductType within audiomxd and the mg_test diagnostic
process. The numeric D84 value 0xaf4ede83 was resolved by matching the official
23G90 D84 device tree's /product/product-id to this phone's MobileGestalt table.
The observed D22 value 0x669eebc5 and its device-tree ID validate the table layout.
Apple device-tree and cache bytes are kept only in the local boot-test directory.
`build_audio_identity.py --output FILE` builds and signs the arm64e library
against locally authored symbol interfaces; no Apple binary or SDK is bundled.
The test RAM builder adds it to inject.conf only for those two processes.
The first candidate crashed; explicit library dependencies and removal of an
early numeric query allowed the second candidate to pass its string identity
probe. The second candidate still returned the D22 enum and had a null route.
The third candidate passed all three identity probes, and VirtualAudio reported
product ID 41 instead of 16 without unsupported-product errors. It exposed a
second problem: the loader's default identity had no AcousticID/audio node,
although this system image contains AID8023 tunings. In audio/probe processes,
the shim supplies AcousticID 8023 through MobileGestalt. For the missing audio
IORegistry path it obtains a real product entry and supplies acoustic-id CFData
only for that bridged entry; ordinary paths and non-audio processes pass through.

Target v5 reports VA Init Status 0, one Speaker output, one system output-context
device and AudioQueueStart 0. Nonzero system PCM reaches the protected feeder;
the final drain completes 1125/1125 periods with no backlog, inflight periods or
completion error, and both amplifiers return to standby. Optional EDT properties
still produce missing-data diagnostics, without preventing initialization or
playback. Physical audibility and Control Center interaction need human review.

Preferences is included in the identity allowlist. User review confirmed that
volume adjustment now works, but physical audio remains silent and Settings still
shows iPhone X. A marketing-name answer alone did not fix that page.
The new candidate patches ArtworkTraits (including its obfuscated question name)
at ArtworkDeviceProductDescription through both individual and bulk query APIs.
It copies the dictionaries and preserves every other artwork field. This path
does not depend on constructor globals, so early UIKit queries are covered.
`build_audio_identity.py --probe --output FILE` builds a local probe that checks
the exact nested string through all four combinations of question name/API.
Preferences retains its existing sb26 injection; SpringBoard is not added.

`haotian_audio_diag=1` enables bounded read-only amplifier snapshots during
protected playback and peak-only post-guard PCM diagnostics (no sample capture).
Optional firmware control addresses are resolved by name from validated WMFW
metadata and the live algorithm table. Diagnostics do not increase gain, disable
protection, or change the serial format. Physical audibility remains unverified
until an actual listening test passes.

## B3 fast `AUDIO_IN_MAX` input polling (2026-12-24, host-tested)

`haotian_audio_diag=1` now reads only `AUDIO_IN_MAX` once per 100 ms health poll for
both amplifiers (up to 12 polls) and prints
`haudio: input poll #N t_ms=... T=<current>/<peak> B=<current>/<peak> ok=...`,
so the 0.6 s tone (T 0.2 s, B 0.2 s, both 0.2 s) is captured instead of falling
between the slow full snapshots. Full snapshots gain a `#count t_ms=...` header
and still run at their previous cadence (4 snapshots). No writable control,
gain, or protection setting is changed. The host state-machine modes
`diagnostic-window` and `diagnostic-off` cover the new polling bounds and read
counts. Device log (2026-12-24) captured both channels: T peak 18397 and B
peak 17555 (replay T 18407 / B 17515), matching T→B→both; the user confirmed
the replay with 「可以了」, completing B3's listening requirement. See
`evidence/20261224/input-poll.md`.
