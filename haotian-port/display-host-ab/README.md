# haotian host-trigger A/B (opt-in)

This experiment tests transport causality in one temporary boot. Android root measurements verified that the live-DT fixed-120 HS sequence can retain ~120 updates/s on the normal Android host path. The iOS inherited autorefresh path still reports ~60 transport frames/s.

Enable with `fb_host_ab=1 fb_haotian=1 fb_mode=120 fb_flip=2`. Omit `fb_host_ab` for the existing asynchronous path. The code runs synchronously before framebuffer presentation starts, under the DCS start lock. It records auto-before (2 s), a posted CTL_START experiment at 120 requests/s (2 s), and auto-after (2 s). It restores the inherited trigger and tear-counter configuration before normal startup continues. A restoration failure disables framebuffer flipping for that boot and marks the run invalid.

The target mapping, inherited configuration, DSI version and exclusive CTL0/INTF1 route are checked before mutation. The opt-in test changes TE/autorefresh trigger state and repeats a CTL flush/start on the existing two VIG pipes. It does not change pixel/PHY clocks, DSI packets, DSC, source addresses, dimensions or buffers. The MDP top is at MDSS+0x1000, confirmed by the live target DT. Autorefresh status uses the official MDP debug-bus selector, saving and restoring both muxes; INTF+0x2c0 is not decoded as MDP-top status.

Disable/drain/tear-count recovery follows MiCode/vendor_opensource_display-drivers edef4355ea99e442683a28609e16a51c6d3b3212. Every wait is bounded. Manual CTL starts support posting while a DSI transfer is busy, avoiding an artificial alternate-frame drop in the experiment itself. Logs report requested starts, posted starts, pending skips, missed schedule slots, transport counts, TE timestamps and restoration consistency.

A `HOST_AB result valid=1` means the comparison and recovery completed; it does not mean that 120 Hz was achieved. Establish causality from the three measured transport rates and their timing/skip data. Optical refresh and distinct frame content are separate acceptance steps.

Validation: the host harness covers disabled/invalid routes, presenter concurrency guard, successful restoration, counter wraparound, and bounded busy/stuck-autorefresh faults. The workflow also builds the complete XNU kernel. Hardware acceptance requires a complete on-device HOST_AB result and auto-after recovery.
