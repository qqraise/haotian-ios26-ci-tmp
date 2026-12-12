"""Apply SSC sample validation and PCIe endpoint matching to the pinned XNU tree."""
from pathlib import Path
import sys


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected XNU source near {old[:72]!r}")
    return text.replace(old, new, 1)


def ssc(text):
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


def pcie(text):
    return replace_once(
        text,
        "\t\tif (power && ep_alive && (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {",
        "\t\t/* The BAR/MSI setup below is specific to WCN7850. */\n"
        "\t\tif (power && ep_alive && ep_device == WCN7850_DEVICE &&\n"
        "\t\t    (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {",
    )


def main():
    root = Path(sys.argv[1])
    sources = {
        "bsd/dev/annibale/annibale_sensors_ssc.inc": ssc,
        "bsd/dev/mhi/mhi_pcie.c": pcie,
    }
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        for relative, transform in sources.items():
            path = root / tree / relative
            changes.append((path, transform(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        path.write_text(contents, encoding="utf-8")


if __name__ == "__main__":
    main()
