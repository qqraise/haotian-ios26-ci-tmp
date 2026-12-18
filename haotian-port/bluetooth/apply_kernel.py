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
        return text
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
    return replace_once(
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


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        base = root / tree
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # a bare baseline checkout before xnu26/apply.sh
        if "mhi_pcie_radio_device" not in (base / "bsd/dev/mhi/mhi_pcie_private.h").read_text(encoding="utf-8"):
            raise ValueError(f"{tree}: apply haotian-port/sensor-wifi/apply_kernel.py first (it declares "
                             "mhi_pcie_radio_device)")
        path = base / "bsd/dev/annibale/annibale_bt_hci.c"
        changes.append((path, bt_hci(path.read_text(encoding="utf-8"))))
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
