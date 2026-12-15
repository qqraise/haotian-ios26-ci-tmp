"""Loader diagnostic-write whitelist for capturing a kernel panic in the `rawdump` partition.

The dsu-persist-02 loader's block mailbox only lets the kernel write `darwin_var` and
`darwin_nvram`. This phone has no darwin_nvram, so a panic log written to `oops` is refused by
the loader (and that partition is overwritten by Android's oops report on the next boot).

This patch lets the kernel write up to 2 MiB at the start of the writable GPT partition named
`rawdump` (37.5 MiB, never touched on a normal Android boot). Everything else stays refused.
Pair with haotian-port/paniclog/apply_kernel.py (panic text -> rawdump, offset 0).
"""
from pathlib import Path
import sys


def once(text, old, new, what):
    if text.count(old) != 1:
        raise ValueError(f"{what}: expected 1 occurrence, found {text.count(old)}")
    return text.replace(old, new, 1)


def patch(text):
    if "block_diag_part" in text:
        return text
    text = once(text,
        "static int block_darwin_nvram_part = -1;        /* darwin_nvram's, the same way */",
        "static int block_darwin_nvram_part = -1;        /* darwin_nvram's, the same way */\n"
        "static int block_diag_part = -1;                /* diagnostic: rawdump, first 2 MiB writable */",
        "diag part declaration")
    text = once(text,
        "\tblock_darwin_var_part = -1;\n\tblock_darwin_nvram_part = -1;",
        "\tblock_darwin_var_part = -1;\n\tblock_darwin_nvram_part = -1;\n\tblock_diag_part = -1;",
        "diag part reset")
    text = once(text,
        '\t\tif (memcmp(bp->name, "darwin_nvram", sizeof("darwin_nvram")) == 0 && !bio->media->read_only) {\n'
        "\t\t\tblock_darwin_nvram_part = (int)(block_shared.parts - 1);\n"
        "\t\t}\n",
        '\t\tif (memcmp(bp->name, "darwin_nvram", sizeof("darwin_nvram")) == 0 && !bio->media->read_only) {\n'
        "\t\t\tblock_darwin_nvram_part = (int)(block_shared.parts - 1);\n"
        "\t\t}\n"
        '\t\tif (memcmp(bp->name, "rawdump", sizeof("rawdump")) == 0 && !bio->media->read_only) {\n'
        "\t\t\tblock_diag_part = (int)(block_shared.parts - 1);\n"
        "\t\t}\n",
        "diag part classification")
    text = once(text,
        "\t\t\tif (bio == NULL || ((block_darwin_var_part < 0 || part != (uint32_t)block_darwin_var_part) &&\n"
        "\t\t\t    (block_darwin_nvram_part < 0 || part != (uint32_t)block_darwin_nvram_part))) {\n",
        "\t\t\tif (bio == NULL || ((block_darwin_var_part < 0 || part != (uint32_t)block_darwin_var_part) &&\n"
        "\t\t\t    (block_darwin_nvram_part < 0 || part != (uint32_t)block_darwin_nvram_part) &&\n"
        "\t\t\t    (block_diag_part < 0 || part != (uint32_t)block_diag_part || lba != 0 ||\n"
        "\t\t\t     bytes > (2ULL << 20)))) {\n",
        "diag write gate")
    return text


def main():
    d = Path(sys.argv[1])
    p = d / "loader_03_ufs_block_watch.inc"
    text = p.read_text(encoding="utf-8")
    new = patch(text)
    if new == text:
        print("already patched:", p)
    else:
        p.write_text(new, encoding="utf-8")
        print("patched:", p)


if __name__ == "__main__":
    main()
