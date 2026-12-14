#!/usr/bin/env python3
"""Regenerate scripts/ksu_susfs_symbols.h from a build System.map.

The hide list is matched by exact name in scripts/kallsyms.c, so it has to
follow what the compiler actually emitted: ThinLTO internalises static
functions and appends suffixes such as ".llvm.<hash>", ".cfi_jt" or ".tmp".

Usage:
    scripts/gen-ksu-susfs-symbols.py out_haydn/System.map [--check]

--check exits 1 when the checked-in header is out of date.
"""

import argparse
import os
import re
import sys

HIDE_PREFIXES = (
    "ksu_",
    "__ksu_",
    "susfs_",
    "__susfs_",
    "ksud",
    "is_ksu_",
    "is_manager_",
    "escape_to_",
    "setup_selinux",
    "ksu_compat_",
)
EXTRA_SYMBOLS = {
    "kernelsu_init",
    "kernelsu_exit",
    "apply_kernelsu_rules",
}
SUFFIXES = (".cfi_jt", ".tmp")
LLVM_SUFFIX_RE = re.compile(r"\.(llvm|isra|constprop|part|cold|clone)\.[0-9A-Za-z_.]+$")
HEADER = "scripts/ksu_susfs_symbols.h"


def base_name(sym):
    for suffix in SUFFIXES:
        if sym.endswith(suffix):
            sym = sym[: -len(suffix)]
    return LLVM_SUFFIX_RE.sub("", sym)


def load_system_map(path):
    symbols = set()
    with open(path, errors="ignore") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 3:
                symbols.add(parts[2])
    return symbols


def ksu_identifiers(root):
    """Identifiers that appear in KSU/SUSFS sources, used to tell KSU-owned
    unprefixed statics (allowlist_mutex, add_rule, ...) from unrelated kernel
    symbols that happen to share a name."""
    ids = set()
    targets = [
        "KernelSU/kernel",
        "fs/susfs.c",
        "include/linux/susfs.h",
        "include/linux/susfs_def.h",
    ]
    for target in targets:
        path = os.path.join(root, target)
        files = []
        if os.path.isfile(path):
            files = [path]
        else:
            for dirpath, _dirs, names in os.walk(path):
                files += [
                    os.path.join(dirpath, n) for n in names if n.endswith((".c", ".h"))
                ]
        for fp in files:
            try:
                text = open(fp, errors="ignore").read()
            except OSError:
                continue
            ids.update(re.findall(r"\b[A-Za-z_]\w{2,}\b", text))
    return ids


def previous_entries(path):
    if not os.path.exists(path):
        return set()
    text = open(path, errors="ignore").read()
    return set(re.findall(r'^\s*"([^"]+)",\s*$', text, re.M))


def build_list(system_map, root):
    symbols = load_system_map(system_map)
    ids = ksu_identifiers(root)
    old = previous_entries(os.path.join(root, HEADER))

    owned = {name for name in old if name in ids}
    bases = owned | EXTRA_SYMBOLS
    bases |= {
        sym
        for sym in symbols
        if sym.startswith(HIDE_PREFIXES)
        or sym in EXTRA_SYMBOLS
        or ("__kcfi_typeid_" in sym and any(k in sym for k in ("ksu", "susfs", "manager", "sucompat", "escape", "kernelsu")))
    }

    hidden = {sym for sym in symbols if sym in EXTRA_SYMBOLS or base_name(sym) in bases}
    return sorted(hidden)


def render(symbols):
    lines = [
        "#ifndef KSU_SUSFS_SYMBOLS_H",
        "#define KSU_SUSFS_SYMBOLS_H",
        "",
        "\tstatic const char * const ksu_susfs_prefixes[] = {",
    ]
    lines += ['\t\t"%s",' % sym for sym in symbols]
    lines += ["\t\tNULL", "\t};", "", "#endif", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("system_map")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args()

    symbols = build_list(args.system_map, args.root)
    content = render(symbols)
    header = os.path.join(args.root, HEADER)
    current = open(header, errors="ignore").read() if os.path.exists(header) else ""

    if args.check:
        if current != content:
            print("out of date: %s (%d entries in build)" % (HEADER, len(symbols)))
            return 1
        print("up to date: %d entries" % len(symbols))
        return 0

    with open(header, "w") as fh:
        fh.write(content)
    print("wrote %s with %d entries" % (HEADER, len(symbols)))
    return 0


if __name__ == "__main__":
    sys.exit(main())