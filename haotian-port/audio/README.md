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
