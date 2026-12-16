"""Apply SSC validation and haotian/K90 WCN7850-family Wi-Fi fixes to the pinned kernel tree.

The K90 upstream sources describe the REDMI K90's WCN7850 endpoint (17cb:1107).  haotian's
qcom,cnss-peach node advertises 17cb:110e, so the upstream exact-ID checks and the earlier
sensor-wifi guard silently stopped before BAR0/MSI setup, MHI firmware and ath12k.  This
overlay keeps 0x1107 working, admits 0x110e through the same WCN7850/PEACH family, passes the
detected PCI ID to ath12k, and adds firmware-name fallbacks for both Android and Linux naming.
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


def mhi_pcie(text):
    if ("#define PEACH_DEVICE" in text and "wcn7850_family_device" in text and
            "mhi_pcie_radio_device" in text and "uses fw/%s instead" in text):
        return text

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
    return text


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


def mhi_fw(text):
    text = mhi_window_registers(text)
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


def lx_pci(text):
    if "PEACH_DEVICE" in text and "lx_os_radio_device" in text:
        return lx_probe_window_evidence(lx_window_registers(text))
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
    text = replace_once(
        text,
        "\tab->hw_rev = ATH12K_HW_WCN7850_HW20;\n",
        "\t/* The pinned ath12k (Linux 7.0.14) only has WCN7850 hw2.0; PEACH's transport\n"
        "\t   and firmware names are selected through ab->id.device and mhi_pcie_radio_file(). */\n"
        "\tab->hw_rev = ATH12K_HW_WCN7850_HW20;\n",
    )
    return lx_probe_window_evidence(lx_window_registers(text))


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
