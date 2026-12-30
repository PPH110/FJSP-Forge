#!/usr/bin/env python3
"""Generate checked bilingual conversations for shop, yarn flow or yarn network."""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge import __version__
from fjsp_forge.common.dataset_io import parse_json
from fjsp_forge.common.training import TASKS
from fjsp_forge.loader import FAMILIES
from fjsp_forge.pipeline import Options, build


def main(argv=None, *, family=None):
    p = argparse.ArgumentParser(description=__doc__, argument_default=argparse.SUPPRESS)
    p.add_argument("--version", action="version", version=f"FJSP-Forge {__version__}")
    if family is None:
        p.add_argument("family", choices=FAMILIES)
    p.add_argument("--num", type=int, help="Independent source draws, before break pairs and language expansion")
    p.add_argument("--seed", type=int, help="Random by default. Pass a printed seed to reproduce source inputs")
    p.add_argument("--split-seed", type=int, help="Independent partition seed")
    p.add_argument("--output-dir", type=Path, help="Bank root; defaults to generated_data")
    p.add_argument("--write-mode", choices=("new", "append", "overwrite"), help="Default: refuse replacement")
    p.add_argument("--tasks", nargs="+", choices=TASKS, help="Default: all tasks")
    p.add_argument("--repair-format", choices=("both", "full", "local"))
    p.add_argument("--no-error-rate", type=float, help="Fraction of correct control candidates per split")
    p.add_argument("--time-limit", type=float, help="Reference solver time limit in seconds")
    p.add_argument("--examples", type=Path, help="New directory for plot inputs and offline evaluation, outside the bank")
    p.add_argument("--report", type=Path, help="Optional new JSON statistics file outside the bank")
    p.add_argument("--dry-run", action="store_true", help="Check everything without publishing files")
    params = p.add_mutually_exclusive_group()
    params.add_argument("--generator-params", help="JSON parameter overrides, not a second set of defaults")
    params.add_argument("--config", type=Path, help="UTF-8 JSON file with parameter overrides")
    p.add_argument("--paired-breaks", action=argparse.BooleanOptionalAction,
                   help="Publish both versions of a case with global breaks (on by default)")
    p.add_argument("--nl-mode", choices=("template", "auto", "deepseek"), help="Default: offline template")
    p.add_argument("--description-attempts", type=int)
    p.add_argument("--synonyms", type=int)
    if family in (None, "FJSP"):
        shop = p.add_argument_group("FJSP")
        shop.add_argument("--preset", "--curriculum", choices=("basic", "intermediate", "advanced"))
    if family in (None, "YarnFlow"):
        flow = p.add_argument_group("YarnFlow")
        flow.add_argument("--profile", choices=("iid", "ood"))
        flow.add_argument("--tier", help="One tier, or omit to cycle through the five levels")
        flow.add_argument("--resume", action="store_true", help="Reuse checked local YarnFlow checkpoints")
    if family in (None, "YarnNetwork"):
        network = p.add_argument_group("YarnNetwork")
        network.add_argument("--topology", choices=("serial", "parallel", "asymmetric", "optional", "cascade", "multi_raw"))
        network.add_argument("--num-orders", type=int)
    args = vars(p.parse_args(argv))
    if family is not None:
        args["family"] = family
    try:
        raw = args.pop("generator_params", "{}")
        if "config" in args:
            raw = args.pop("config").read_text(encoding="utf-8-sig")
        config = parse_json(raw)
        if not isinstance(config, dict):
            raise ValueError("The configuration must be a JSON object")
        for name in ("preset", "tier", "profile", "topology", "num_orders"):
            if name in args:
                if name in config:
                    raise ValueError(f"Set {name} only once")
                config[name] = args.pop(name)
        opts = Options(parameters=config, **args)
        report = build(opts)
    except (ValueError, RuntimeError, OSError, TimeoutError) as exc:
        p.error(str(exc))
    print("PASS", json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
