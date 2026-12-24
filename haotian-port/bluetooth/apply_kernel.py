"""haotian's Bluetooth half (WCN7860, "peach") for the K90 kernel's own bring-up (boot-arg bt=1..4).

usage: apply_kernel.py <kernel-tree>          (after haotian-port/sensor-wifi/apply_kernel.py)

annibale_bt_hci.c knows the K90's WCN7850: rampatch hmtbtfw<rom>.tlv, NVM hmtnv<rom>.b<board>. haotian's
bluetooth partition has gngbtfw<rom>.mbn and gngbtnv<rom>.*, so the upstream code stops at "hmtbtfw20.tlv:
not in fw/". SE14 (0x898000, GPIO24-27, SPI 0x1cd), BT_EN (PM8550VE-F GPIO3), SW_CTRL (GPIO18) and the
supplies are the same on both phones (haotian.dtb: qcom,qup_uart@898000 and bt_peach).

What PEACH gets, after Linux's "Bluetooth: qca: add WCN7860 support" (Teguh Sobirin, Martin Lund):
- the two file names;
- its rampatch is an ELF image: sent whole, no piece but the last is answered (btqca.c ELF_TYPE_PATCH);
- before the download rate changes, the peripheral (UWB) core behind the same UART is told the rate too.
"""
from pathlib import Path
import sys


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected kernel source near {old[:72]!r} (found {text.count(old)})")
    return text.replace(old, new, 1)


def bt_hci(text):
    if "bt_peach" in text:
        return bt_hci_peri(text)
    text = replace_once(
        text,
        "static void\nms(uint32_t n)\n{\n",
        "/* haotian's WCN7860: PCI 17cb:110e beside it, read before bring-up starts (mhi_pcie.c) */\n"
        "static bool\n"
        "bt_peach(void)\n"
        "{\n"
        "\treturn mhi_pcie_radio_device() == 0x110e;\n"
        "}\n"
        "\n"
        "/* what the rampatch's and the NVM's names start with */\n"
        "static const char *\n"
        "bt_patch_stem(void)\n"
        "{\n"
        "\treturn bt_peach() ? \"gngbtfw\" : \"hmtbtfw\";\n"
        "}\n"
        "\n"
        "static const char *\n"
        "bt_nvm_stem(void)\n"
        "{\n"
        "\treturn bt_peach() ? \"gngbtnv\" : \"hmtnv\";\n"
        "}\n"
        "\n"
        "static void\nms(uint32_t n)\n{\n",
    )

    # an ELF rampatch (btqca.c qca_tlv_check_data: QCA_SKIP_EVT_VSE_CC, which is 3)
    text = replace_once(
        text,
        "\t\tif (data[0] != 1) {\n"
        "\t\t\tbt_say(\"bt: stop: %s: TLV type %u, not a patch (1)\\n\", name, data[0]);\n"
        "\t\t\treturn false;\n"
        "\t\t}\n"
        "\t\tmode = data[14];\n",
        "\t\tif (data[0] == 0x7f && data[1] == 'E' && data[2] == 'L' && data[3] == 'F') {\n"
        "\t\t\tmode = 3;\n"
        "\t\t} else if (data[0] == 1) {\n"
        "\t\t\tmode = data[14];\n"
        "\t\t} else {\n"
        "\t\t\tbt_say(\"bt: stop: %s: starts with %#x: neither a TLV patch (1) nor an ELF\\n\", name, data[0]);\n"
        "\t\t\treturn false;\n"
        "\t\t}\n",
    )

    # the NVM by board id
    text = replace_once(
        text,
        "\t\tsnprintf(names[count++], sizeof(names[0]), (chip.board & 0xff00) ? \"hmtnv%02x.b%x\" : \"hmtnv%02x.b%02x\",\n"
        "\t\t    chip.rom_ver, chip.board);\n"
        "\t\tsnprintf(names[count], sizeof(names[0]), \"hmtnv%02x.b%04x\", chip.rom_ver, chip.board);\n",
        "\t\tsnprintf(names[count++], sizeof(names[0]), (chip.board & 0xff00) ? \"%s%02x.b%x\" : \"%s%02x.b%02x\",\n"
        "\t\t    bt_nvm_stem(), chip.rom_ver, chip.board);\n"
        "\t\tsnprintf(names[count], sizeof(names[0]), \"%s%02x.b%04x\", bt_nvm_stem(), chip.rom_ver, chip.board);\n",
    )
    text = replace_once(
        text,
        "\tsnprintf(names[count++], sizeof(names[0]), \"hmtnv%02x.bin\", chip.rom_ver);\n",
        "\tsnprintf(names[count++], sizeof(names[0]), \"%s%02x.bin\", bt_nvm_stem(), chip.rom_ver);\n",
    )
    text = replace_once(
        text,
        "\tsnprintf(name, sizeof(name), \"hmtbtfw%02x.ver\", chip.rom_ver);\n",
        "\tsnprintf(name, sizeof(name), \"%s%02x.ver\", bt_patch_stem(), chip.rom_ver);\n",
    )
    text = replace_once(
        text,
        "\tsnprintf(patch, sizeof(patch), \"hmtbtfw%02x.tlv\", chip.rom_ver);\n",
        "\tsnprintf(patch, sizeof(patch), \"%s%02x.%s\", bt_patch_stem(), chip.rom_ver, bt_peach() ? \"mbn\" : \"tlv\");\n",
    )

    # the rate, for the peripheral core as well (hci_qca.c qca_peri_set_baudrate; 0xfd: in-band wake)
    text = replace_once(
        text,
        "/* WCN7850 changes speed after TX drains. Confirm the link with an EDL version request at the new rate. */\n",
        "/*\n"
        " * WCN7860 has a second core behind the same UART. Linux tells it the rate with this packet before the\n"
        " * Bluetooth core's own command; without it the change does not take. Nothing answers it.\n"
        " */\n"
        "static bool\n"
        "peripheral_rate(uint8_t code)\n"
        "{\n"
        "\tuint8_t wake = 0xfd, packet[7] = { 0x31, 0x00, 0xf1, 0xff, 0x02, 0x02, code };\n"
        "\n"
        "\tif (!annibale_bt_uart_write(&wake, 1)) {\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tms(10);\n"
        "\tif (!annibale_bt_uart_write(packet, sizeof(packet))) {\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tms(100);\n"
        "\treturn true;\n"
        "}\n"
        "\n"
        "/* WCN7850 changes speed after TX drains. Confirm the link with an EDL version request at the new rate. */\n",
    )
    text = replace_once(
        text,
        "\tuint16_t rom = chip.rom;\n"
        "\tannibale_bt_uart_flow_control(false);\n",
        "\tuint16_t rom = chip.rom;\n"
        "\tif (bt_peach() && !peripheral_rate(param)) {\n"
        "\t\tbt_say(\"bt: stop: the peripheral core's rate packet was not sent\\n\");\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tannibale_bt_uart_flow_control(false);\n",
    )
    return bt_hci_peri(text)


def bt_hci_peri(text):
    """Add the WCN7861/Peach PERI bring-up dispatch and IBS hooks (idempotent)."""
    if "ANNIBALE_BT_PERI" in text:
        return text
    text = replace_once(
        text,
        '#include "annibale_bt_private.h"\n',
        '#include "annibale_bt_private.h"\n\n'
        '/* ANNIBALE_BT_PERI: WCN7861 PERI/8Mbps transport hooks. */\n'
        'static bool bt_peri_ibs_enabled, bt_peri_ibs_sleeping;\n'
        'static unsigned int bt_peri_notified;\n'
        'static bool bt_peri_wake(void);\n'
        'static bool bt_peri_selected(void);\n'
        'static bool bt_peri_run(uint32_t steps);\n',
    )
    text = replace_once(
        text,
        "\t\twhile (skip < have && rx[skip] != H4_EVENT && rx[skip] != H4_ACL && rx[skip] != H4_SCO) {\n"
        "\t\t\tif (rx[skip] == 0xfd) {\n"
        "\t\t\t\tuint8_t ack = 0xfc;\n"
        "\n"
        "\t\t\t\t(void)annibale_bt_uart_write(&ack, 1);\n"
        "\t\t\t}\n"
        "\t\t\tskip++;\n"
        "\t\t}\n",
        "\t\twhile (skip < have && rx[skip] != H4_EVENT && rx[skip] != H4_ACL && rx[skip] != H4_SCO) {\n"
        "\t\t\tif (rx[skip] == 0xfd) {\n"
        "\t\t\t\tuint8_t ack = 0xfc;\n"
        "\n"
        "\t\t\t\tbt_peri_ibs_sleeping = false;\n"
        "\t\t\t\t(void)annibale_bt_uart_write(&ack, 1);\n"
        "\t\t\t} else if (rx[skip] == 0xfc) {\n"
        "\t\t\t\tbt_peri_ibs_sleeping = false;\n"
        "\t\t\t} else if (rx[skip] == 0xfe) {\n"
        "\t\t\t\tbt_peri_ibs_sleeping = true;\n"
        "\t\t\t}\n"
        "\t\t\tskip++;\n"
        "\t\t}\n",
    )
    text = replace_once(
        text,
        "static bool\nhci_send(uint16_t op, const uint8_t *param, uint32_t n)\n{\n"
        "\tuint8_t packet[4 + 255];\n",
        "static bool\nhci_send(uint16_t op, const uint8_t *param, uint32_t n)\n{\n"
        "\tuint8_t packet[4 + 255];\n"
        "\n"
        "\tif (bt_peri_ibs_enabled && bt_peri_ibs_sleeping && !bt_peri_wake()) {\n"
        "\t\tbt_say(\"bt: IBS wake failed before command %#06x\\n\", op);\n"
        "\t\treturn false;\n"
        "\t}\n",
    )
    text = replace_once(
        text,
        "static void\nbring_up(uint32_t steps)\n{",
        "#define ANNIBALE_BT_PERI 1\n"
        '#include "annibale_bt_peri.inc"\n\n'
        "static void\nbring_up(uint32_t steps)\n{",
    )
    text = replace_once(
        text,
        "\tif (!annibale_bt_uart_open() || steps < 2) {\n"
        "\t\tbt_say(\"bt: end after step 1\\n\");\n"
        "\t\treturn;\n"
        "\t}\n"
        "\tif (!rom_answers() || steps < 3) {\n",
        "\tif (!annibale_bt_uart_open() || steps < 2) {\n"
        "\t\tbt_say(\"bt: end after step 1\\n\");\n"
        "\t\treturn;\n"
        "\t}\n"
        "\tif (bt_peri_selected()) {\n"
        "\t\t(void)bt_peri_run(steps);\n"
        "\t\treturn;\n"
        "\t}\n"
        "\tif (!rom_answers() || steps < 3) {\n",
    )
    return text


def bt_uart(text):
    """Prepare the UART for PERI mode and add the 8 Mbps clock switch."""
    if "ANNIBALE_BT_UART_PERI" in text:
        return text
    text = replace_once(
        text,
        "#define PIN_PULL_UP             3u\n",
        "#define PIN_PULL_UP             3u\n#define PIN_PULL_DOWN           1u\n",
    )
    text = replace_once(
        text,
        "static void\npins(void)\n{\n"
        "\tstatic const uint32_t config[PIN_COUNT] = {\n"
        "\t\tPIN_FUNC1,                      /* 24 CTS */\n"
        "\t\tPIN_FUNC1,                      /* 25 RFR */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 26 TX */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 27 RX */\n"
        "\t};\n",
        "/* ANNIBALE_BT_UART_PERI: per-mode UART pins and 8 Mbps clock. */\n"
        "static void\npins_mode(bool peri)\n{\n"
        "\tstatic const uint32_t config_normal[PIN_COUNT] = {\n"
        "\t\tPIN_FUNC1,                      /* 24 CTS */\n"
        "\t\tPIN_FUNC1,                      /* 25 RFR */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 26 TX */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 27 RX */\n"
        "\t};\n"
        "\tstatic const uint32_t config_peri[PIN_COUNT] = {\n"
        "\t\tPIN_FUNC1 | PIN_PULL_DOWN,      /* 24 CTS */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_DOWN,      /* 25 RFR */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 26 TX */\n"
        "\t\tPIN_FUNC1 | PIN_PULL_UP,        /* 27 RX */\n"
        "\t};\n"
        "\tconst uint32_t *config = peri ? config_peri : config_normal;\n",
    )
    text = replace_once(
        text,
        "\tpins();\n\treturn true;\n}\n\nstatic bool tx_stop_pending;",
        "\tpins_mode(false);\n\treturn true;\n}\n\nstatic bool tx_stop_pending;",
    )
    text = replace_once(
        text,
        "bool\nannibale_bt_uart_config(uint32_t oversampling)\n{",
        "bool\nannibale_bt_uart_config_mode(uint32_t oversampling, bool peri)\n{",
    )
    text = replace_once(
        text,
        "\tif (!stop_uart_commands()) {\n\t\treturn false;\n\t}\n"
        "\t/* geni_se_init and FIFO mode */",
        "\tif (!stop_uart_commands()) {\n\t\treturn false;\n\t}\n"
        "\tif (peri) {\n\t\tpins_mode(true);\n\t}\n"
        "\t/* geni_se_init and FIFO mode */",
    )
    text = replace_once(
        text,
        "\tpacking(BT_BAUD);\n"
        "\twr(se + SE_GENI_RX_WATERMARK, 2);\n"
        "\twr(se + SE_GENI_RX_RFR_WM, rx_depth - 2);\n",
        "\tpacking(BT_BAUD);\n"
        "\twr(se + SE_GENI_RX_WATERMARK, 2);\n"
        "\twr(se + SE_GENI_RX_RFR_WM, peri && rx_depth > 4 ? rx_depth - 4 : rx_depth - 2);\n",
    )
    text = replace_once(
        text,
        "\twr(se + SE_UART_RX_STALE, 10 * 16);\n",
        "\twr(se + SE_UART_RX_STALE, peri ? 220 : 10 * 16);\n",
    )
    text = replace_once(
        text,
        "void\nannibale_bt_uart_flow_control(bool enabled)\n",
        "bool\nannibale_bt_uart_config(uint32_t oversampling)\n{\n"
        "\treturn annibale_bt_uart_config_mode(oversampling, false);\n"
        "}\n\n"
        "void\nannibale_bt_uart_flow_control(bool enabled)\n",
    )
    return text.rstrip() + '\n\n#include "annibale_bt_uart_peri.inc"\n'


def bt_private(text):
    if "BT_BAUD_8M" in text:
        return text
    text = replace_once(
        text,
        "#define BT_BAUD_HIGH            3000000u\n",
        "#define BT_BAUD_HIGH            3000000u\n#define BT_BAUD_8M              8000000u\n",
    )
    return replace_once(
        text,
        "bool annibale_bt_uart_config(uint32_t oversampling);\n",
        "bool annibale_bt_uart_config(uint32_t oversampling);\n"
        "bool annibale_bt_uart_config_mode(uint32_t oversampling, bool peri);\n"
        "bool annibale_bt_uart_set_baud_8m(void);\n"
        "void annibale_bt_uart_rfr_hold(bool hold);\n",
    )


def mhi_power_bt(text):
    """Enable v1 WCN7861 BT pins/timing when pcie_bt_en is requested on haotian."""
    if "ANNIBALE_BT_POWER" in text:
        return text
    anchor = "bool\nmhi_pcie_power_up(const struct mhi_pcie_windows *windows)\n{"
    helper = (
        "/* ANNIBALE_BT_POWER: haotian WCN7861/Peach wcn_sw pins and BT_EN timing. */\n"
        "static void\nhaotian_wcn_sw_pins(void)\n{\n"
        "\tuint32_t cfg;\n\n"
        "\tcfg = rd(PIN_CTL(18));\n"
        "\tcfg = (cfg & ~((0xfu << 2) | (1u << 9))) | (1u << 2);\n"
        "\tif (cfg & (1u << 11)) {\n"
        "\t\tcfg |= 1u << 12;\n"
        "\t}\n"
        "\twr(PIN_CTL(18), cfg);\n"
        "\tcfg = rd(PIN_CTL(19));\n"
        "\tcfg = (cfg & ~((0xfu << 2) | (1u << 9))) | (1u << 2);\n"
        "\tif (cfg & (1u << 11)) {\n"
        "\t\tcfg |= 1u << 12;\n"
        "\t}\n"
        "\twr(PIN_CTL(19), cfg);\n"
        "\tprintf(\"pcie: power: haotian wcn_sw GPIO18/19 -> func1 (%#x %#x)\\n\", rd(PIN_CTL(18)), rd(PIN_CTL(19)));\n"
        "}\n\n"
    )
    text = replace_once(text, anchor, helper + anchor)
    old = (
        "\t\tif (bt_en != 0) {\n"
        "\t\t\t/* Pulse BT_EN low before WLAN_EN so warm reboots reset WCN7850 BT back to ROM 115200. */\n"
        "\t\t\tpmic_gpio(&bt_en_pin_low, true);\n"
        "\t\t\tdelay_for_interval(20, NSEC_PER_MSEC);\n"
        "\t\t\tpmic_gpio(&bt_en_pin, true);\n"
        "\t\t} else {\n"
    )
    new = (
        "\t\tif (bt_en != 0) {\n"
        "\t\t\tif (haotian_board()) {\n"
        "\t\t\t\t/* WCN7861/Peach: wcn_sw func1, 150 ms discharge, then 150 ms settle. */\n"
        "\t\t\t\thaotian_wcn_sw_pins();\n"
        "\t\t\t\tpmic_gpio(&bt_en_pin_low, true);\n"
        "\t\t\t\tdelay_for_interval(150, NSEC_PER_MSEC);\n"
        "\t\t\t\tpmic_gpio(&bt_en_pin, true);\n"
        "\t\t\t\tfor (unsigned i = 0; i < 200 && !(rd(PIN_IO(18)) & 1); i++) {\n"
        "\t\t\t\t\tdelay_for_interval(1, NSEC_PER_MSEC);\n"
        "\t\t\t\t}\n"
        "\t\t\t\tdelay_for_interval(150, NSEC_PER_MSEC);\n"
        "\t\t\t} else {\n"
        "\t\t\t\t/* Pulse BT_EN low before WLAN_EN so warm reboots reset WCN7850 BT back to ROM 115200. */\n"
        "\t\t\t\tpmic_gpio(&bt_en_pin_low, true);\n"
        "\t\t\t\tdelay_for_interval(20, NSEC_PER_MSEC);\n"
        "\t\t\t\tpmic_gpio(&bt_en_pin, true);\n"
        "\t\t\t}\n"
        "\t\t} else {\n"
    )
    return replace_once(text, old, new)


def apply_tree(root):
    root = Path(root)
    changes = []
    includes = {
        "annibale_bt_peri.inc": (Path(__file__).with_name("annibale_bt_peri.inc")).read_text(encoding="utf-8"),
        "annibale_bt_uart_peri.inc": (Path(__file__).with_name("annibale_bt_uart_peri.inc")).read_text(encoding="utf-8"),
    }
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        base = root / tree
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # a bare baseline checkout before xnu26/apply.sh
        if "mhi_pcie_radio_device" not in (base / "bsd/dev/mhi/mhi_pcie_private.h").read_text(encoding="utf-8"):
            raise ValueError(f"{tree}: apply haotian-port/sensor-wifi/apply_kernel.py first (it declares "
                             "mhi_pcie_radio_device)")
        annibale = base / "bsd/dev/annibale"
        for name, content in includes.items():
            path = annibale / name
            if path.exists() and path.read_text(encoding="utf-8") != content:
                raise ValueError(f"{path}: existing include differs")
            changes.append((path, content if not path.exists() else path.read_text(encoding="utf-8")))
        for rel, transform in (
            ("bsd/dev/annibale/annibale_bt_hci.c", bt_hci),
            ("bsd/dev/annibale/annibale_bt_uart.c", bt_uart),
            ("bsd/dev/annibale/annibale_bt_private.h", bt_private),
            ("bsd/dev/mhi/mhi_pcie_power.c", mhi_power_bt),
        ):
            path = base / rel
            changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])


if __name__ == "__main__":
    main()
