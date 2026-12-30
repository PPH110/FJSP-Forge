#!/usr/bin/env python3
"""Check a bank and optionally solve each normal case again using trusted renderers."""
import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.config import DATA
from fjsp_forge.common.dataset_io import audit_family
from fjsp_forge.loader import FAMILIES


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, default=DATA)
    p.add_argument("--family", choices=FAMILIES)
    p.add_argument("--execute", action="store_true", help="Recompute optima from the modeling task")
    args = p.parse_args(argv)
    root = args.data_dir.resolve()
    checked = 0
    for name in (args.family,) if args.family else FAMILIES:
        folder = root if root.name == name else root / name
        if not folder.is_dir():
            if args.family:
                p.error(f"Missing dataset: {folder}")
            continue
        if folder.resolve() != folder:
            p.error(f"Refusing redirected dataset: {folder}")
        groups, keys, counts = audit_family(folder, verify=True, replay=args.execute)
        if counts:
            print(f"PASS {name}: {len(groups)} groups, {len(keys)} problems, {sum(counts.values())} records: {dict(counts)}")
            checked += len(keys)
    if not checked:
        p.error("No V1.0 task files found")


if __name__ == "__main__":
    main()
