#!/usr/bin/env python3
"""Force portable scalar SHA-512/384 in minicrypto (local-CI built kernel).

The ARMv8 CE path mc_ce_sha512_compress() compiled by Apple Silicon clang for
this kernel fails minicrypto's sha384 self-test on haotian (SM8750):
  panic: minicrypto: sha384 self-test failed @mc_provider.c:505
The scalar C implementation sha512_compress_scalar() is algorithmically
identical and passes. Anchor-replaces the fixed upstream file only; no modified
kernel source is stored in this repository.

usage: apply_minicrypto.py <kernel-tree>
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from apply_board import replace_once  # noqa: E402

ANCHOR = "\tif (mc_ce_has_sha512() && !ml_at_interrupt_context() && nblocks >= 1) {\n"
REPLACEMENT = (
	"\t/* haotian: the CE SHA-512 path built by Apple Silicon clang fails the\n"
	"\t * sha384 self-test on SM8750; use the portable scalar compress. */\n"
	"\tif (0 && mc_ce_has_sha512() && !ml_at_interrupt_context() && nblocks >= 1) {\n"
)


def apply_tree(root):
    root = Path(root)
    paths = [root / "xnu/files/osfmk/minicrypto/mc_digests.c",
             root / "xnu-src/xnu-12377.121.6/osfmk/minicrypto/mc_digests.c"]
    changed = []
    for path in paths:
        text = path.read_text()
        if "haotian: the CE SHA-512 path" not in text:
            text = replace_once(text, ANCHOR, REPLACEMENT)
            path.write_text(text)
        changed.append(path)
    return changed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_minicrypto.py <kernel-tree>")
    for p in apply_tree(sys.argv[1]):
        print("wrote", p)
