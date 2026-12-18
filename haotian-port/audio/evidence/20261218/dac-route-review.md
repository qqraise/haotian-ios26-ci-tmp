# Stock DSP output selection mismatch, 2026-12-18

Status: corrected in source and host-tested; not yet compiled/device-verified.

After restoring Android root, three read-only playback snapshots showed both amplifiers enabled and PCM Source set to DSP. Both had DACPCM1_INPUT (0x4c00)=0x36. iOS sync0 and sync1 diagnostics reported 0x32. GPIO121-124 were muxed to i2s1_sck/data0/ws/data1 on stock Android. No mixer or amplifier values were changed during capture; debugfs was temporarily mounted read-only and unmounted after each capture.

Stock source: MiCode/vendor_qcom_opensource_audio-kernel at d2ddef03a379bc82c7bcd08481e29e08bbff80eb:
- asoc/codecs/cs35l43/cs35l43.h defines DSP_TX1=0x32 and DSP_TX5=0x36.
- cs35l43.c, cs35l43_tx_input_texts / cs35l43_tx_input_values, maps the user-facing DSP choice to DSP_TX5, not DSP_TX1.
- cs35l43_dacpcm_enum applies that mapping to DACPCM1_INPUT.

## Change

Route DACPCM1_INPUT to 0x36, matching this phone's factory DSP playback output. Preserve lane mask=2, frame sync=1, slots, clocks, gain, attenuation, calibration, HALO protection and power sequencing. The serial-register helper is extracted unchanged except for this DAC selector to make the actual production routing testable without firmware.

The other observed differences (ASP_TX1 enable, extra frame-control bits, AMP_CTRL and IRQ state) are not copied as a group. Their roles need separate evidence.

## Validation

The production serial helper is executed with a register model: both amp channels select DSP_TX5, all 16 transfer failure points short-circuit, and gain/attenuation/global-enable registers are preserved. Mutating the DAC selector back to 0x32 fails the independent route assertion. This test is added to kernel.yml. Existing private-firmware amplifier state-machine cases pass on the server, including fault shutdown and diagnostics. Ten required host test commands pass; launchd has one existing skip.

Raw Android snapshots and device calibration remain private on the test server. Working sound is not yet claimed.
