"""Use the stock PEACH BHI/BHIe image split (after sensor-wifi's overlay)."""
from pathlib import Path
import sys


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected MHI source near {old[:80]!r}")
    return text.replace(old, new, 1)


def peach_layout(text):
    """Match this phone's CNSS IPCR depth and Xiaomi MHI ring alignment."""
    if "PEACH_MHI_LAYOUT" in text:
        return text
    text = replace_once(
        text, "\t\tev_base[i] = ev_pa[i] = pa + cur;\n",
        "\t\t/* PEACH_MHI_LAYOUT: Xiaomi mhi_alloc_aligned_ring aligns by ring length. */\n"
        "\t\tif (mhi_pcie_radio_device() == 0x110e) {\n"
        "\t\t\tcur = (cur + ev_len[i] - 1) & ~(ev_len[i] - 1);\n"
        "\t\t}\n"
        "\t\tev_base[i] = ev_pa[i] = pa + cur;\n",
    )
    text = replace_once(
        text, "#define IPCR_ELEMENTS           16u\n",
        "#define IPCR_MAX_ELEMENTS       64u\n"
        "#define IPCR_ELEMENTS           ipcr_elements()\n"
        "/* Separate from alignment so the two native-MHI changes can be tested independently. */\n"
        "static uint32_t\n"
        "ipcr_elements(void)\n"
        "{\n"
        "\tuint32_t native = 0;\n"
        "\treturn mhi_pcie_radio_device() == 0x110e &&\n"
        "\t    PE_parse_boot_argn(\"pcie_ipcr64\", &native, sizeof(native)) && native == 1 ?\n"
        "\t    IPCR_MAX_ELEMENTS : 16u;\n"
        "}\n",
    )
    # The storage must have a constant bound even though the active depth is per device.
    if text.count("[IPCR_ELEMENTS]") != 5:
        raise ValueError("Unexpected IPCR backing array declarations")
    return text.replace("[IPCR_ELEMENTS]", "[IPCR_MAX_ELEMENTS]")


def firmware(text):
    text = peach_layout(text)
    if "PEACH_BHIE_PAYLOAD" in text:
        return text
    # Stock cnss2 sets tme_supported_image for PEACH. Its MHI host sends the
    # first sbl_size bytes through BHI and excludes those bytes from BHIe.
    # Source and exact commits: BOOT-SPLIT-20261221.md.
    text = replace_once(
        text,
        "\tentries = mhi_bhie_table(table, 4096 / sizeof(MhiBhieEntry), seg_pa, size, SEGMENT);\n",
        "\t/* PEACH_BHIE_PAYLOAD: BHI carries SBL; BHIe carries only the remainder. */\n"
        "\tuint32_t image_first = mhi_pcie_radio_device() == 0x110e ? 1u : 0u;\n"
        "\tif (image_first != 0 && size <= SEGMENT) {\n"
        "\t\tprintf(\"pcie: step 7: PEACH image has no payload after its 512 KiB SBL; refused\\n\");\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tuint32_t image_size = size - image_first * SEGMENT;\n"
        "\tentries = mhi_bhie_table(table, 4096 / sizeof(MhiBhieEntry), seg_pa + image_first, image_size, SEGMENT);\n"
        "\tif (entries == 0) {\n"
        "\t\tprintf(\"pcie: step 7: empty or invalid BHIe image table; refused\\n\");\n"
        "\t\treturn false;\n"
        "\t}\n"
        "\tprintf(\"pcie: step 7: BHIe payload offset %#x, %u bytes in %u entries\\n\",\n"
        "\t    image_first * SEGMENT, image_size, entries);\n",
    )
    return text


def apply_tree(root):
    root = Path(root)
    paths = [root / "xnu/files/bsd/dev/mhi/mhi_pcie_fw.c"]
    if (root / "xnu-src").exists():
        paths.append(root / "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_fw.c")
    changes = []
    for path in paths:
        source = path.read_text()
        if "mhi_pcie_radio_device" not in source:
            raise ValueError("Apply haotian-port/sensor-wifi/apply_kernel.py first")
        changes.append((path, firmware(source)))
    for path, source in changes:
        path.write_text(source)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
