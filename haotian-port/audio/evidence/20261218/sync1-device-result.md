# Sync-mode 1 device result, 2026-12-18

Status: device tested; user confirmed no audible sound. hardware_playback_verified remains false.

Cloud run: https://github.com/to-mid/haotian-ios26-port/actions/runs/50254622442
Built commit: 6654977b90052eb016731a034129328334812389.
Payload SHA256: e0e3cb3d00617dd81f84e7796128cbeb928cb114d78e647ced213d99b915abed.

Last successful capture: 60 seconds. Top AUDIO_IN_MAX [4,0,0,0], bottom [0,0,0,0]; CLOCK_OK=1 and ERROR=0. The guarded PCM stream had L peak 518 and completed DMA without completion errors. Only partial snapshots were saved: USB disappeared between the 60-second snapshot and 90-second query; oem stop timed out. Disconnect cause is unknown. Android B subsequently recovered and boot_completed=1 was verified. Do not attribute the disconnect to sync mode without reset evidence.

## Stock-driver audit

Reference MiCode/vendor_qcom_opensource_audio-kernel commit d2ddef03a379bc82c7bcd08481e29e08bbff80eb, asoc/codecs/cs35l43/cs35l43.c and cs35l43.h.

- set_dai_fmt uses asp_fmt=0 for DSP_A; ASP_FMT_MASK=0x700, shift 8. Current ASP_CONTROL2=0x20200000 has format 0, RX/TX width 32 and normal polarity.
- ASP_RX1_EN_MASK=0x10000 matches current ASP_ENABLES=0x10000.
- Stock playback hw_params sets ASP_RX_WL to params_width; current word length is 32.
- Top and bottom RX slot positions remain 0 and 1; both protection DSP inputs are selected from ASPRX1. No evidence yet justifies changing these fields.
- The TLMM code includes GPIO121-124, including GPIO124; it is not simply omitting the output pin. Actual ownership, mux and live pin state still need comparison.

## Required next evidence

Compare stock Android while playing with the temporary iOS run: GPIO121-124 configuration/ownership, amplifier ASP receive configuration and signal telemetry, and the complete DSP sample path. Current Android has no accessible su; /proc/asound/cards is denied and tinymix cannot open the mixer. Restore Android root before collecting this baseline. Do not increase gain or bypass protection. No third identical sync-mode experiment is scheduled.

Full raw snapshots and proprietary calibration remain on the private test server.
