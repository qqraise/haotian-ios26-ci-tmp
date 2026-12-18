"""Keep the K90's vibration driver off haotian's PMIC.

usage: apply_kernel.py <kernel-tree>

annibale_haptic.c runs by default (hv_haptic=4): it enables the PMIH010X haptics module and its boost
converter with the K90 motor's numbers and leaves both on until the run ends. haotian's device tree has that
block (qcom,hv-haptics@f000) with status "disabled"; its motor hangs off a Cirrus CS40L26 at 0x43 on the
amplifiers' I2C bus (cs40l26@43, status "ok"), which nothing here drives yet. So on haotian the module fed
nothing for the whole session, and Android never turns it on there. Every recorded haotian run shows
"haptic: boost converter ready" and, at the end, "0 streams played".

With fb_haotian=1 the block is left alone; hv_haptic=1, a look that only reads, still works there.
"""
from pathlib import Path
import sys

OLD = (
    "\tif (level > 4) {\n"
    "\t\tlevel = 4;\n"
    "\t}\n"
    "\tPE_parse_boot_argn(\"haptic_amp\", &amplitude, sizeof(amplitude));\n"
)
NEW = (
    "\tif (level > 4) {\n"
    "\t\tlevel = 4;\n"
    "\t}\n"
    "\t{\n"
    "\t\tuint32_t haotian = 0;\n"
    "\n"
    "\t\t/* haotian's motor is a CS40L26's: the PMIC's haptics block drives nothing there and stays off */\n"
    "\t\tif (PE_parse_boot_argn(\"fb_haotian\", &haotian, sizeof(haotian)) && haotian == 1 && level != 1) {\n"
    "\t\t\tprintf(\"haptic: haotian has no motor on the PMIC's haptics block (its CS40L26 has no driver yet): left off\\n\");\n"
    "\t\t\treturn;\n"
    "\t\t}\n"
    "\t}\n"
    "\tPE_parse_boot_argn(\"haptic_amp\", &amplitude, sizeof(amplitude));\n"
)


def haptic(text):
    if "its CS40L26 has no driver yet" in text:
        return text
    if text.count(OLD) != 1:
        raise ValueError("annibale_haptic_init() is not as expected")
    return text.replace(OLD, NEW, 1)


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # a bare baseline checkout before xnu26/apply.sh
        path = root / tree / "bsd/dev/annibale/annibale_haptic.c"
        changes.append((path, haptic(path.read_text(encoding="utf-8"))))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
