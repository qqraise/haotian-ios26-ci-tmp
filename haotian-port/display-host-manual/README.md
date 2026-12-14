# haotian normal presentation through explicit CTL start

Opt-in: fb_host_manual=1 fb_host_ab=0 fb_haotian=1 fb_mode=120 fb_flip=2 (normal fb_dcs=4).

Hardware A/B e5f9b9a701260006a10c12b19d5fb769ade5b6ca measured 60.471 -> 119.998 -> 60.490 Hz with unchanged panel packets, clocks and framebuffer addresses. Recovery matched the original registers.

This overlay runs DCS startup synchronously, then disables inherited autorefresh only after the framebuffer buffers and route are ready. It forces the existing presenter to issue CTL_START after every flush. It has no synthetic frame-generation loop. Initialization failure restores the trigger registers. Presenter windows report submitted buffers, actual INTF+0xac completions, buffer changes and elapsed time separately; a quiet UI is allowed to stop submitting.

13 local behavioral cases pass, including disabled path, incompatible A/B flags, invalid route, normal alternating-buffer submissions, and bounded failed-disable rollback. Full-kernel and on-device normal-presentation acceptance are pending. The previously tested transport is not proof of distinct content or optical 120 Hz.
