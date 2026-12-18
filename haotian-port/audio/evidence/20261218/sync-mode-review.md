# Audio frame-sync candidate, 2026-12-18

Status: host validation only; not yet compiled or tested on the phone.

Two runs of cloud commit 7a5ce24c12b1fbde78f991c7b01faebb63aa8974 were silent (the second explicitly confirmed by the user). Top AUDIO_IN_MAX samples were [10,0,0,0] and [3,0,0,0]; bottom samples were all zero. CLOCK_OK was 1 and ERROR was 0 in all recorded snapshots. DMA completed without completion errors. These results do not establish working playback or prove the small top peaks carried the intended signal.

## External reference

Repository: https://github.com/anfishes/XiaoMi15pro-Mainline/tree/8e983efe753f3e9e5806de58d8eeaa0c2b00cdd6

Files: audio/topology/Xiaomi-15-Pro.m4, audio/topology/Xiaomi-15-Pro-tplg.bin. The public audioreach/device-subgraph.m4 maps argument 23 to DEVICE_AUDIO_IF_FRAME_SYNC_MODE. The haotian call sets that argument to 1; the compiled topology independently has token 267=1. The compiled topology SHA256 is c1c5d045b3c0a7d351d2a76a6f164dbd72c58bc1034eb2beb22567f549829255.

Decoded tuples at byte offsets: 0x998 token 262=1 (internal sync); 0x9a0 token 263=1 (data OE); 0x9a8 token 264=3 (slot mask); 0x9b0 token 265=4 (slots); 0x9b8 token 266=32 (slot width); 0x9c0 token 267=1 (frame sync mode); 0x9c8 token 268=0 (invert); 0x9d0 token 269=1 (data delay); 0x9d8 token 272=2 (lane mask).

## Candidate

Change only frame_sync_mode from 0 to 1, packed at byte offset 20 in PARAM_ID_TDM_CONFIG (0x0800101b). Keep lane 1, internal sync, OE=1, four 32-bit slots, slot mask=3, 6.144 MHz BCLK, inversion, data delay, gain, attenuation, calibration, fault monitoring and test-tone duration unchanged.

The production transform passes test_tdm.py under ASan/UBSan. Mutating the transformed frame_sync_mode back to 0 makes the golden-packet assertion fail. The workflow already runs this test on its transformed pinned upstream source.

Diagnostic source was rechecked against the exact cloud branch: its early capture and bounded three-poll cadence are already fixed. No diagnostic behavior change is included. Full device logs and calibration remain private on the test server.
