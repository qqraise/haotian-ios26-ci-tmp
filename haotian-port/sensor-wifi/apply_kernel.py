"""Apply SSC validation and haotian's PEACH (WCN7860) Wi-Fi support to the pinned kernel tree.

The K90 upstream sources describe the REDMI K90's WCN7850 endpoint (17cb:1107).  haotian's
qcom,cnss-peach node advertises 17cb:110e, so the upstream exact-ID checks and the earlier
sensor-wifi guard silently stopped before BAR0/MSI setup, MHI firmware and ath12k.  This
overlay keeps 0x1107 working and gives 0x110e what it needs of its own:

- the PCI ID is admitted and handed to ath12k; the window register is 0x3278 and the card's
  hot reset 0x1e65304;
- ath12k learns the chip (ath12k/0004-wcn7860-peach.patch, applied by tools/mk-ath12k.sh):
  QCC2072's register map and descriptors, and the TME-Lite, aux ucode and QDSS downloads;
- those files are found in fw/ of the RAM disk under Android's and linux-firmware's names;
- the supplies and the WLAN PDC table are this phone's (fb_haotian=1), not the K90's.
"""
from pathlib import Path
import sys


WCN7850_DEVICE = 0x1107
PEACH_DEVICE = 0x110e
SUPPORTED_WCN_DEVICES = (WCN7850_DEVICE, PEACH_DEVICE)


def is_supported_wcn_device(device):
    """Device-ID compatibility matrix used by the source transforms below."""
    return device in SUPPORTED_WCN_DEVICES


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected XNU/kernel source near {old[:72]!r} (found {text.count(old)})")
    return text.replace(old, new, 1)


def replace_exact_occurrences(text, old, new, count):
    actual = text.count(old)
    if actual != count:
        raise ValueError(f"Unexpected source near {old[:72]!r}: found {actual}, expected {count}")
    return text.replace(old, new)


def ssc(text):
    if "plen % 4u != 0" in text:
        return text
    start = text.index("\nssc_handle_std_sensor_event(")
    end = text.index("\n\tif (n == 0)", start)
    parser = text[start:end]
    # An invalid trailing field must discard the whole sample. A packed float
    # array with a partial word is malformed, even if it contains three axes.
    fixed = replace_once(
        parser,
        "if (!pb_get_varint(&r, &plen) || plen > r.len - r.pos) break;",
        "if (!pb_get_varint(&r, &plen) || plen > r.len - r.pos || plen % 4u != 0) return;",
    ).replace("break;", "return;")
    return text[:start] + fixed + text[end:]


def mhi_radio_files(text):
    """The images only PEACH asks for, by the names ath12k/0004-wcn7860-peach.patch uses."""
    if '"tmel_peach_20.elf"' in text:
        return text
    text = replace_once(
        text,
        "\t} else if (strcmp(last, \"m3.bin\") == 0) {\n",
        "\t} else if (strcmp(last, \"aux_ucode.bin\") == 0) {\n"
        "\t\tfile = \"aux_ucode20.elf\";\n"
        "\t\talt = \"aux_ucode.bin\";\n"
        "\t} else if (strcmp(last, \"tmel_peach_20.elf\") == 0) {\n"
        "\t\tfile = \"tmel_peach_20.elf\";\n"
        "\t\talt = \"tmel.bin\";\n"
        "\t} else if (strcmp(last, \"qdss_trace_config_v2.cfg\") == 0) {\n"
        "\t\tfile = \"qdss_trace_config_v2.cfg\";\n"
        "\t\talt = \"qdss_trace_config.bin\";\n"
        "\t} else if (strcmp(last, \"m3.bin\") == 0 || strcmp(last, \"phy_ucode20.elf\") == 0) {\n",
    )
    return text


def mhi_pcie(text):
    if ("#define PEACH_DEVICE" in text and "wcn7850_family_device" in text and
            "mhi_pcie_radio_device" in text and "uses fw/%s instead" in text):
        return mhi_radio_files(text)

    old_const = (
        "/* the endpoint the device tree expects (wlan_kiwi, line 1005: supported-ids <0x1107>) */\n"
        "#define WCN_VENDOR                0x17cb\n"
        "#define WCN7850_DEVICE            0x1107\n"
    )
    new_const = (
        "/* the endpoints the device trees name: K90 wlan_kiwi (0x1107), haotian cnss-peach (0x110e) */\n"
        "#define WCN_VENDOR                0x17cb\n"
        "#define WCN7850_DEVICE            0x1107\n"
        "#define PEACH_DEVICE              0x110e\n\n"
        "static inline bool\n"
        "wcn7850_family_device(uint32_t device)\n"
        "{\n"
        "\treturn device == WCN7850_DEVICE || device == PEACH_DEVICE;\n"
        "}\n"
    )
    text = replace_once(text, old_const, new_const)

    text = replace_once(
        text,
        "\tprintf(\"pcie: the endpoint answers %#06x:%#06x, class %#08x revision %#x; the device tree expects %#06x:%#06x\\n\",\n"
        "\t    ep_vendor, ep_device, ep_conf(0x08) >> 8, ep_conf(0x08) & 0xff, WCN_VENDOR, WCN7850_DEVICE);\n",
        "\tprintf(\"pcie: the endpoint answers %#06x:%#06x, class %#08x revision %#x; WCN7850/PEACH expects %#06x:%#06x or %#06x:%#06x\\n\",\n"
        "\t    ep_vendor, ep_device, ep_conf(0x08) >> 8, ep_conf(0x08) & 0xff, WCN_VENDOR, WCN7850_DEVICE,\n"
        "\t    WCN_VENDOR, PEACH_DEVICE);\n",
    )

    text = replace_once(
        text,
        "\t\t\tprintf(\"pcie: vendor %04x is Qualcomm; device %#x is %s\\n\", ep_vendor, ep_device,\n"
        "\t\t\t    ep_device == WCN7850_DEVICE ? \"exactly the WCN7850 of the device tree\" :\n"
        "\t\t\t    \"some other Qualcomm function of this card family\");\n",
        "\t\t\tprintf(\"pcie: vendor %04x is Qualcomm; device %#x is %s\\n\", ep_vendor, ep_device,\n"
        "\t\t\t    wcn7850_family_device(ep_device) ?\n"
        "\t\t\t    (ep_device == PEACH_DEVICE ? \"the PEACH (haotian) function of the WCN7850 family\" :\n"
        "\t\t\t    \"exactly the WCN7850 of the K90 device tree\") :\n"
        "\t\t\t    \"some other Qualcomm function of this card family\");\n",
    )

    old_plain_guard = "\t\tif (power && ep_alive && (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {\n"
    old_guarded = (
        "\t\t/* The BAR/MSI setup below is specific to WCN7850. */\n"
        "\t\tif (power && ep_alive && ep_device == WCN7850_DEVICE &&\n"
        "\t\t    (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {\n"
    )
    new_guard = (
        "\t\t/* BAR0/MSI setup applies to the WCN7850 family: K90 0x1107 and haotian PEACH 0x110e. */\n"
        "\t\tif (power && ep_alive && wcn7850_family_device(ep_device) &&\n"
        "\t\t    (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {\n"
    )
    if old_guarded in text:
        text = replace_once(text, old_guarded, new_guard)
    else:
        text = replace_once(text, old_plain_guard, new_guard)

    text = replace_exact_occurrences(
        text,
        "ep_vendor != WCN_VENDOR || ep_device != WCN7850_DEVICE",
        "ep_vendor != WCN_VENDOR || !wcn7850_family_device(ep_device)",
        2,  # step 6 apps SMMU header and step 5 BHI/BHIe/RID read
    )
    text = replace_once(
        text,
        "\tif (steps >= 7 && power && ep_alive && ep_device == WCN7850_DEVICE) {\n",
        "\tif (steps >= 7 && power && ep_alive && wcn7850_family_device(ep_device)) {\n",
    )

    old_regs = (
        "bool\n"
        "mhi_pcie_radio_registers(uint64_t *pa, uint64_t *size)\n"
        "{\n"
        "\t*pa = radio_card.bar0;\n"
        "\t*size = BAR0_SIZE;\n"
        "\treturn mhi_pcie_radio();\n"
        "}\n"
    )
    new_regs = old_regs + (
        "\n"
        "uint32_t\n"
        "mhi_pcie_radio_device(void)\n"
        "{\n"
        "\treturn ep_device;\n"
        "}\n"
    )
    text = replace_once(text, old_regs, new_regs)

    old_file = (
        "const uint8_t *\n"
        "mhi_pcie_radio_file(const char *name, uint64_t *size)\n"
        "{\n"
        "\tstatic char board[32] = \"bdwlan.elf\";\n"
        "\tconst char *last = strrchr(name, '/'), *file = NULL;\n"
        "\tuint32_t firmware = 0;\n"
        "\tint disk = 0;\n"
        "\n"
        "\tlast = last == NULL ? name : last + 1;\n"
        "\tif (strcmp(last, \"board.bin\") == 0) {\n"
        "\t\t(void)PE_parse_boot_argn(\"pcie_bdf\", board, sizeof(board));\n"
        "\t\tfile = board;\n"
        "\t} else if (strcmp(last, \"regdb.bin\") == 0) {\n"
        "\t\tfile = \"regdb.bin\";\n"
        "\t} else if (strcmp(last, \"m3.bin\") == 0) {\n"
        "\t\t(void)PE_parse_boot_argn(\"pcie_fw\", &firmware, sizeof(firmware));\n"
        "\t\tfile = firmware == 3 ? \"lfw-m3.bin\" : \"phy_ucode20.elf\";\n"
        "\t}\n"
        "\tprintf(\"pcie: the driver asks for %s: %s\\n\", last, file == NULL ? \"not there\" : file);\n"
        "\treturn file == NULL ? NULL : annibale_image_file(\"fw\", file, size, &disk);\n"
        "}\n"
    )
    new_file = (
        "const uint8_t *\n"
        "mhi_pcie_radio_file(const char *name, uint64_t *size)\n"
        "{\n"
        "\tstatic char board[32] = \"\";\n"
        "\tconst char *last = strrchr(name, '/'), *file = NULL, *alt = NULL;\n"
        "\tconst uint8_t *image;\n"
        "\tuint32_t firmware = 0;\n"
        "\tint disk = 0;\n"
        "\n"
        "\tlast = last == NULL ? name : last + 1;\n"
        "\tif (strcmp(last, \"board.bin\") == 0) {\n"
        "\t\tif (PE_parse_boot_argn(\"pcie_bdf\", board, sizeof(board))) {\n"
        "\t\t\tfile = board;\n"
        "\t\t} else {\n"
        "\t\t\tfile = \"bdwlan.elf\";\n"
        "\t\t\tif (ep_device == PEACH_DEVICE) {\n"
        "\t\t\t\talt = \"bd_p81.elf\";\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t} else if (strcmp(last, \"regdb.bin\") == 0) {\n"
        "\t\tfile = \"regdb.bin\";\n"
        "\t} else if (strcmp(last, \"m3.bin\") == 0) {\n"
        "\t\t(void)PE_parse_boot_argn(\"pcie_fw\", &firmware, sizeof(firmware));\n"
        "\t\tif (firmware == 3) {\n"
        "\t\t\tfile = \"lfw-m3.bin\";\n"
        "\t\t} else {\n"
        "\t\t\tfile = \"phy_ucode20.elf\";\n"
        "\t\t\talt = \"m3.bin\";\n"
        "\t\t}\n"
        "\t}\n"
        "\tprintf(\"pcie: the driver asks for %s: %s\\n\", last, file == NULL ? \"not there\" : file);\n"
        "\tif (file == NULL) {\n"
        "\t\treturn NULL;\n"
        "\t}\n"
        "\timage = annibale_image_file(\"fw\", file, size, &disk);\n"
        "\tif (image == NULL && alt != NULL) {\n"
        "\t\timage = annibale_image_file(\"fw\", alt, size, &disk);\n"
        "\t\tif (image != NULL) {\n"
        "\t\t\tprintf(\"pcie: fw/%s is absent; the driver's %s uses fw/%s instead\\n\", file, last, alt);\n"
        "\t\t}\n"
        "\t}\n"
        "\treturn image;\n"
        "}\n"
    )
    text = replace_once(text, old_file, new_file)
    return mhi_radio_files(text)


def mhi_power(text):
    """haotian's supplies and WLAN PDC table, from its own device tree (qcom,cnss-peach)."""
    if "haotian_board" in text:
        return text

    # Three facts of haotian's device tree differ from the K90's: S1D is no supply of the card, the
    # ranges of S5F, S4D, S3G, S7I and L6K, and the PDC table. The voltages voted stay: each lies
    # inside haotian's range, and the link trained with them on the phone (SESSION02-MMIO-20261216.md).
    text = replace_once(
        text,
        "static const struct supply {\n"
        "\tconst char *name, *what;\n"
        "\tuint32_t mv, min_uv, max_uv;\n"
        "\tbool ldo;\n"
        "} supplies[] = {\n"
        "\t{ \"ldof1\", \"PHY vdda-phy (L1F)\", 880, 880000, 920000, true },\n"
        "\t{ \"ldog3\", \"PHY vdda-pll (L3G)\", 1200, 1200000, 1256000, true },\n"
        "\t{ \"ldof3\", \"card vdd-wlan-io (L3F)\", 1800, 1800000, 1800000, true },\n"
        "\t{ \"ldof2\", \"card vdd-wlan-io12 (L2F)\", 1200, 1200000, 1200000, true },\n"
        "\t{ \"ldok6\", \"card vdd-wlan-ant-share (L6K)\", 1800, 1800000, 1800000, true },\n"
        "\t{ \"smpf5\", \"card vdd-wlan (S5F)\", 954, 932000, 1000000, false },\n"
        "\t{ \"smpd4\", \"card vdd-wlan-aon (S4D)\", 976, 976000, 1036000, false },\n"
        "\t{ \"smpd1\", \"card vdd-wlan-dig (S1D)\", 976, 916000, 1100000, false },\n"
        "\t{ \"smpg3\", \"card vdd-wlan-rfa1 (S3G)\", 1866, 1864000, 2000000, false },\n"
        "\t{ \"smpi7\", \"card vdd-wlan-rfa2 (S7I)\", 1316, 1316000, 1340000, false },\n"
        "};\n",
        "static const struct supply {\n"
        "\tconst char *name, *what;\n"
        "\tuint32_t mv, min_uv, max_uv;\n"
        "\tbool ldo;\n"
        "\tuint32_t haotian_min_uv, haotian_max_uv;     /* 0: not a supply of haotian's card */\n"
        "} supplies[] = {\n"
        "\t{ \"ldof1\", \"PHY vdda-phy (L1F)\", 880, 880000, 920000, true, 880000, 920000 },\n"
        "\t{ \"ldog3\", \"PHY vdda-pll (L3G)\", 1200, 1200000, 1256000, true, 1200000, 1256000 },\n"
        "\t{ \"ldof3\", \"card vdd-wlan-io (L3F)\", 1800, 1800000, 1800000, true, 1800000, 1800000 },\n"
        "\t{ \"ldof2\", \"card vdd-wlan-io12 (L2F)\", 1200, 1200000, 1200000, true, 1200000, 1200000 },\n"
        "\t{ \"ldok6\", \"card vdd-wlan-ant-share (L6K)\", 1800, 1800000, 1800000, true, 1800000, 1860000 },\n"
        "\t{ \"smpf5\", \"card vdd-wlan (S5F; haotian: dig)\", 954, 932000, 1000000, false, 876000, 1000000 },\n"
        "\t{ \"smpd4\", \"card vdd-wlan-aon (S4D)\", 976, 976000, 1036000, false, 876000, 1036000 },\n"
        "\t{ \"smpd1\", \"card vdd-wlan-dig (S1D; K90 only)\", 976, 916000, 1100000, false, 0, 0 },\n"
        "\t{ \"smpg3\", \"card vdd-wlan-rfa1 (S3G)\", 1866, 1864000, 2000000, false, 1860000, 2000000 },\n"
        "\t{ \"smpi7\", \"card vdd-wlan-rfa2 (S7I)\", 1316, 1316000, 1340000, false, 1312000, 1340000 },\n"
        "};\n"
        "\n"
        "/* Every payload for haotian carries fb_haotian=1 (the panel needs it as well). */\n"
        "static bool\n"
        "haotian_board(void)\n"
        "{\n"
        "\tuint32_t on = 0;\n"
        "\n"
        "\treturn PE_parse_boot_argn(\"fb_haotian\", &on, sizeof(on)) && on == 1;\n"
        "}\n"
        "\n"
        "static bool\n"
        "supply_used(const struct supply *s)\n"
        "{\n"
        "\treturn !haotian_board() || s->haotian_max_uv != 0;\n"
        "}\n",
    )
    text = replace_once(
        text,
        "\tfor (unsigned i = 0; i < sizeof(supplies) / sizeof(supplies[0]); i++) {\n"
        "\t\tfound[i] = rpmh_address(supplies[i].name);\n",
        "\tfor (unsigned i = 0; i < sizeof(supplies) / sizeof(supplies[0]); i++) {\n"
        "\t\tif (!supply_used(&supplies[i])) {\n"
        "\t\t\tfound[i] = 0;\n"
        "\t\t\tprintf(\"pcie: power: %s is no supply of this board's card; left alone\\n\", supplies[i].name);\n"
        "\t\t\tcontinue;\n"
        "\t\t}\n"
        "\t\tfound[i] = rpmh_address(supplies[i].name);\n",
    )
    text = replace_once(
        text,
        "\t\tuint32_t data[3] = { s->mv, 1, VRM_MODE_LDO_HPM };\n"
        "\n"
        "\t\tif (s->mv * 1000 < s->min_uv || s->mv * 1000 > s->max_uv) {\n"
        "\t\t\tprintf(\"pcie: power: %u mV for %s is outside %u-%u uV; refused\\n\", s->mv, s->name, s->min_uv, s->max_uv);\n",
        "\t\tuint32_t data[3] = { s->mv, 1, VRM_MODE_LDO_HPM };\n"
        "\t\tuint32_t min_uv = haotian_board() ? s->haotian_min_uv : s->min_uv;\n"
        "\t\tuint32_t max_uv = haotian_board() ? s->haotian_max_uv : s->max_uv;\n"
        "\n"
        "\t\tif (!supply_used(s)) {\n"
        "\t\t\tcontinue;\n"
        "\t\t}\n"
        "\t\tif (s->mv * 1000 < min_uv || s->mv * 1000 > max_uv) {\n"
        "\t\t\tprintf(\"pcie: power: %u mV for %s is outside %u-%u uV; refused\\n\", s->mv, s->name, min_uv, max_uv);\n",
    )
    text = replace_once(
        text,
        "static vm_offset_t aoss, ipcc;\n",
        "/*\n"
        " * haotian's whole qcom,pdc_init_table. The K90's would let the PDC drop S5F to 414 mV and S4D to 536 mV;\n"
        " * on haotian S5F also feeds the Bluetooth half's always-on domain and is never to go below 876 mV.\n"
        " */\n"
        "static const char *const haotian_pdc_messages[] = {\n"
        "\t\"{class: wlan_pdc, ss: rf, res: s5f.m, enable: 1}\",\n"
        "\t\"{class: wlan_pdc, ss: rf, res: s5f.v, enable: 1}\",\n"
        "\t\"{class: wlan_pdc, ss: rf, res: s5f.v, upval: 876}\",\n"
        "\t\"{class: wlan_pdc, ss: rf, res: s5f.v, dwnval: 876}\",\n"
        "};\n"
        "\n"
        "static vm_offset_t aoss, ipcc;\n",
    )
    text = replace_once(
        text,
        "\tuint32_t box = aop_open(), taken = 0;\n"
        "\n"
        "\tfor (unsigned m = 0; box != 0 && m < sizeof(pdc_messages) / sizeof(pdc_messages[0]); m++) {\n",
        "\tuint32_t box = aop_open(), taken = 0;\n"
        "\tconst char *const *messages = haotian_board() ? haotian_pdc_messages : pdc_messages;\n"
        "\tunsigned count = haotian_board() ? sizeof(haotian_pdc_messages) / sizeof(haotian_pdc_messages[0]) :\n"
        "\t    sizeof(pdc_messages) / sizeof(pdc_messages[0]);\n"
        "\n"
        "\tfor (unsigned m = 0; box != 0 && m < count; m++) {\n",
    )
    text = replace_once(text, "strlcpy((char *)words, pdc_messages[m], sizeof(words));",
                        "strlcpy((char *)words, messages[m], sizeof(words));")
    text = replace_once(text, "rd(aoss + box), pdc_messages[m]);", "rd(aoss + box), messages[m]);")
    return replace_once(
        text,
        "\tprintf(\"pcie: power: AOP took %u of the %u WLAN PDC messages\\n\", taken,\n"
        "\t    (unsigned)(sizeof(pdc_messages) / sizeof(pdc_messages[0])));\n",
        "\tprintf(\"pcie: power: AOP took %u of the %u WLAN PDC messages\\n\", taken, count);\n",
    )


def mhi_private(text):
    if "mhi_pcie_radio_device" in text:
        return text
    old = "bool mhi_pcie_radio_registers(uint64_t *pa, uint64_t *size);    /* BAR0 */\n"
    new = (old +
           "uint32_t mhi_pcie_radio_device(void);                            "
           "/* the endpoint's PCI device id */\n")
    return replace_once(text, old, new)


def mhi_window_registers(text):
    if 'PEACH_REMAP_WINDOW_REG' in text:
        return text
    anchor = 'static uint32_t\ncard_rd(uint32_t off)'
    selection = ('/* Stock cnss2/reg.h: PEACH uses 0x3278, K90 uses 0x310c. */\n'
                 '#define PEACH_REMAP_WINDOW_REG 0x3278u\n'
                 'static uint32_t\ncard_window_register(void)\n{\n'
                 '\treturn mhi_pcie_radio_device() == 0x110e ? PEACH_REMAP_WINDOW_REG : WINDOW_REG;\n'
                 '}\n\n')
    text = replace_once(text, anchor, selection + anchor)
    if text.count('bar + WINDOW_REG') != 4:
        raise ValueError('unexpected firmware window access count')
    return text.replace('bar + WINDOW_REG', 'bar + card_window_register()')


def mhi_hot_reset(text):
    """ath12k's power-up writes the card's GCC hot reset register, which PEACH has elsewhere than WCN7850.

    Linux 7.0.14, wifi7/hal_qcc2072.c and hal_wcn7850.c: gcc_gcc_pcie_hot_rst 0x1e65304 and 0x1e40304. The
    other registers card_power_up() touches are the same for every chip there (pci.h).
    """
    if "PEACH_GCC_PCIE_HOT_RST" in text:
        return text
    anchor = "static uint32_t\ncard_rd(uint32_t off)"
    text = replace_once(text, anchor,
        "#define PEACH_GCC_PCIE_HOT_RST 0x1e65304u\n"
        "static uint32_t\ncard_hot_reset_register(void)\n{\n"
        "\treturn mhi_pcie_radio_device() == 0x110e ? PEACH_GCC_PCIE_HOT_RST : GCC_PCIE_HOT_RST;\n"
        "}\n\n" + anchor)
    return replace_once(text,
        "\tcard_wr(GCC_PCIE_HOT_RST, card_rd(GCC_PCIE_HOT_RST) | 0x10);\n",
        "\tcard_wr(card_hot_reset_register(), card_rd(card_hot_reset_register()) | 0x10);\n")


def mhi_fw(text):
    text = mhi_hot_reset(mhi_window_registers(text))
    if "fw/%s absent; using" in text:
        return text
    old = (
        "\timage = annibale_image_file(\"fw\", names[which], &disk_size, &disk);\n"
        "\tprintf(\"pcie: step 7: SoC version %#llx (major %llu minor %llu): %s, %llu bytes from md%d\\n\", soc_version,\n"
    )
    new = (
        "\timage = annibale_image_file(\"fw\", names[which], &disk_size, &disk);\n"
        "\tif (image == NULL && (which == 1 || which == 2)) {\n"
        "\t\tuint32_t fallback = which == 1 ? 2 : 1;\n"
        "\n"
        "\t\timage = annibale_image_file(\"fw\", names[fallback], &disk_size, &disk);\n"
        "\t\tif (image != NULL) {\n"
        "\t\t\tprintf(\"pcie: step 7: fw/%s absent; using fw/%s instead\\n\", names[which], names[fallback]);\n"
        "\t\t\twhich = fallback;\n"
        "\t\t}\n"
        "\t}\n"
        "\tprintf(\"pcie: step 7: SoC version %#llx (major %llu minor %llu): %s, %llu bytes from md%d\\n\", soc_version,\n"
    )
    return replace_once(text, old, new)


def mhi_wlfw(text):
    if 'mhi_pcie_radio_file("m3.bin"' in text:
        return text
    old = (
        "\timage = annibale_image_file(\"fw\", \"phy_ucode20.elf\", &size, &disk);\n"
        "\tcopy = image != NULL && size != 0 ? mhi_pcie_dma_alloc(size, &m3.addr) : NULL;\n"
        "\tif (copy == NULL) {\n"
        "\t\tprintf(\"pcie: step 9: no fw/phy_ucode20.elf, or no memory for it (%llu bytes)\\n\", size);\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tmemcpy(copy, image, (size_t)size);\n"
        "\tm3.size = (uint32_t)size;\n"
        "\tprintf(\"pcie: step 9: M3 image fw/phy_ucode20.elf, %llu bytes at %#llx\\n\", size, m3.addr);\n"
    )
    new = (
        "\timage = mhi_pcie_radio_file(\"m3.bin\", &size);\n"
        "\tcopy = image != NULL && size != 0 ? mhi_pcie_dma_alloc(size, &m3.addr) : NULL;\n"
        "\tif (copy == NULL) {\n"
        "\t\tprintf(\"pcie: step 9: no M3 image in fw/, or no memory for it (%llu bytes)\\n\", size);\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tmemcpy(copy, image, (size_t)size);\n"
        "\tm3.size = (uint32_t)size;\n"
        "\tprintf(\"pcie: step 9: M3 image, %llu bytes at %#llx\\n\", size, m3.addr);\n"
    )
    return replace_once(text, old, new)


def annibale_lx(text):
    if "lx_os_radio_device" in text:
        return text
    old = (
        "int\n"
        "lx_os_radio_registers(unsigned long long *physical, unsigned long *size)\n"
        "{\n"
        "\tuint64_t pa, length;\n"
        "\n"
        "\tif (!mhi_pcie_radio_registers(&pa, &length)) {\n"
        "\t\treturn ENXIO;\n"
        "\t}\n"
        "\t*physical = pa;\n"
        "\t*size = (unsigned long)length;\n"
        "\treturn 0;\n"
        "}\n"
    )
    new = old + (
        "\n"
        "unsigned\n"
        "lx_os_radio_device(void)\n"
        "{\n"
        "\treturn mhi_pcie_radio_device();\n"
        "}\n"
    )
    return replace_once(text, old, new)


def lx_header(text):
    if "lx_os_radio_device" in text:
        return text
    old = "int\t lx_os_radio_registers(unsigned long long *physical, unsigned long *size);\n"
    new = (old +
           "/* the radio's PCI device id (0x1107 WCN7850, 0x110e PEACH); 0 when there is none */\n"
           "unsigned lx_os_radio_device(void);\n")
    return replace_once(text, old, new)


def lx_window_registers(text):
    if 'static u32 bus_window_reg' in text:
        return text
    anchor = '#define PEACH_DEVICE\t\t0x110e\n'
    text = replace_once(text, anchor, anchor +
        '/* Stock cnss2/reg.h: PEACH remap control differs from K90. */\n'
        'static u32 bus_window_reg = WCN7850_WINDOW_REG;\n')
    text = text.replace('bus.mem + WCN7850_WINDOW_REG', 'bus.mem + bus_window_reg')
    anchor = '\tversion = bus_read32(ab, TCSR_SOC_HW_VERSION);\n'
    return replace_once(text, anchor,
        '\tbus_window_reg = device_id == PEACH_DEVICE ? 0x3278u : WCN7850_WINDOW_REG;\n' + anchor)


def lx_probe_window_evidence(text):
    if 'PEACH unreadable TCSR' in text:
        return text
    anchor = '\tversion = bus_read32(ab, TCSR_SOC_HW_VERSION);\n'
    return replace_once(text, anchor, anchor + '''\t/* An all-ones read is an access failure, not evidence of silicon revision 15.
\t * Inspect only registers already used by the transport; do not guess PEACH
\t * reset/wake offsets or bypass the hardware-version guard below. */
\tif (device_id == PEACH_DEVICE && version == ~0u) {
\t\tlx_tell("lx: PEACH unreadable TCSR: offset=%#x selector_expected=%#x selector_read=%#x "
\t\t    "mhi_len=%#x mhi_ver=%#x mhi_status=%#x before_firmware_boot=1\\n",
\t\t    TCSR_SOC_HW_VERSION, WINDOW_ENABLE_BIT | u32_get_bits(TCSR_SOC_HW_VERSION, WINDOW_VALUE_MASK),
\t\t    ioread32(bus.mem + bus_window_reg), ioread32(bus.mem),
\t\t    ioread32(bus.mem + 8), ioread32(bus.mem + 0x48));
\t}
''')


def lx_hw_rev(text):
    """PEACH says hardware version 2 as WCN7850 does, but is not one: QCC2072's registers and descriptors."""
    if "ATH12K_HW_WCN7860_HW20" in text:
        return text
    old_note = (
        "\t/* The pinned ath12k (Linux 7.0.14) only has WCN7850 hw2.0; PEACH's transport\n"
        "\t   and firmware names are selected through ab->id.device and mhi_pcie_radio_file(). */\n"
    )
    text = text.replace(old_note, "")        # a tree that carries this overlay's earlier version
    text = replace_once(
        text,
        "\tab->hw_rev = ATH12K_HW_WCN7850_HW20;\n",
        "\t/* (ATH12K_HW_WCN7860_HW20: ath12k/patches/0004-wcn7860-peach.patch) */\n"
        "\tab->hw_rev = device_id == PEACH_DEVICE ? ATH12K_HW_WCN7860_HW20 : ATH12K_HW_WCN7850_HW20;\n",
    )
    return text.replace(
        "\tif (lx_os_option(\"wifi_hostcap\") == 1) {\n",
        "\tif (lx_os_option(\"wifi_hostcap\") == 1 && device_id != PEACH_DEVICE) {\n",
    )


def lx_pci(text):
    if "PEACH_DEVICE" in text and "lx_os_radio_device" in text:
        return lx_hw_rev(lx_probe_window_evidence(lx_window_registers(text)))
    old_defs = (
        "#define WCN7850_VENDOR\t\t0x17cb\n"
        "#define WCN7850_DEVICE\t\t0x1107\n"
    )
    new_defs = (
        "#define WCN7850_VENDOR\t\t0x17cb\n"
        "#define WCN7850_DEVICE\t\t0x1107\n"
        "#define PEACH_DEVICE\t\t0x110e\n"
    )
    text = replace_once(text, old_defs, new_defs)

    text = replace_once(
        text,
        "\tunsigned long long physical;\n"
        "\tunsigned long size;\n",
        "\tunsigned long long physical;\n"
        "\tunsigned long size;\n"
        "\tunsigned device_id;\n",
    )
    old_regs_call = (
        "\tif ((ret = lx_os_radio_registers(&physical, &size)) != 0) {\n"
        "\t\tlx_tell(\"lx: the kernel has no card on PCIe for the driver (%d): pcie=10 brings it up\\n\", ret);\n"
        "\t\treturn (ret);\n"
        "\t}\n"
    )
    new_regs_call = old_regs_call + (
        "\tdevice_id = lx_os_radio_device();\n"
        "\tif (device_id == 0) {\n"
        "\t\tdevice_id = WCN7850_DEVICE;\n"
        "\t}\n"
        "\tif (device_id != WCN7850_DEVICE && device_id != PEACH_DEVICE) {\n"
        "\t\tlx_tell(\"lx: PCI device %#x is not a supported WCN7850/PEACH radio\\n\", device_id);\n"
        "\t\treturn (ENODEV);\n"
        "\t}\n"
    )
    text = replace_once(text, old_regs_call, new_regs_call)
    text = replace_once(text, "\tab->id.device = WCN7850_DEVICE;\n", "\tab->id.device = device_id;\n")
    text = replace_once(
        text,
        "\tprintf(\"lx: BAR0 at %#llx (%lu KiB); the chip's hardware version %#x\\n\", physical, size >> 10, version);\n",
        "\tprintf(\"lx: BAR0 at %#llx (%lu KiB); PCI device %#x, the chip's hardware version %#x\\n\",\n"
        "\t    physical, size >> 10, device_id, version);\n",
    )
    return lx_hw_rev(lx_probe_window_evidence(lx_window_registers(text)))


ATH12K_PATCHES = Path(__file__).resolve().parent / "ath12k"
ATH12K_BUILD = "VERSION=7.0.14\n"


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        tree_root = root / tree
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # a bare baseline checkout before xnu26/apply.sh
        sources = {
            "bsd/dev/annibale/annibale_sensors_ssc.inc": ssc,
            "bsd/dev/mhi/mhi_pcie.c": mhi_pcie,
            "bsd/dev/mhi/mhi_pcie_private.h": mhi_private,
            "bsd/dev/mhi/mhi_pcie_fw.c": mhi_fw,
            "bsd/dev/mhi/mhi_pcie_wlfw.c": mhi_wlfw,
            "bsd/dev/mhi/mhi_pcie_power.c": mhi_power,
            "bsd/dev/annibale/annibale_lx.c": annibale_lx,
            "bsd/sys/annibale_lx.h": lx_header,
        }
        for relative, transform in sources.items():
            path = tree_root / relative
            text = path.read_text(encoding="utf-8")
            changes.append((path, transform(text)))
    lx_path = root / "wifi/lx/ath12k/lx_pci.c"
    if lx_path.is_file():
        changes.append((lx_path, lx_pci(lx_path.read_text(encoding="utf-8"))))
        # tools/mk-ath12k.sh applies every wifi/lx/ath12k/patches/0*.patch with no fuzz, in order, to
        # the ath12k of the Linux release it names; these are made against that release.
        builder = (root / "tools/mk-ath12k.sh").read_text(encoding="utf-8")
        if ATH12K_BUILD not in builder:
            raise ValueError("tools/mk-ath12k.sh no longer builds the ath12k of Linux 7.0.14: "
                             "redo haotian-port/sensor-wifi/ath12k/*.patch for its version")
        for patch in sorted(ATH12K_PATCHES.glob("0*.patch")):
            changes.append((root / "wifi/lx/ath12k/patches" / patch.name, patch.read_text(encoding="utf-8")))
    # Validate every path before mutating any of them.
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])


if __name__ == "__main__":
    main()
