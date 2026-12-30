"""Group physical siblings before any language or task is rendered."""

import hashlib
import json
import math
import random
from collections import Counter, defaultdict

from .training import physical_ir

SPLITS = ("train", "val", "test", "ood_test")
DIFFICULTIES = ("basic", "intermediate", "advanced")


def digest(value) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()[:24]


def _normalized(value):
    if isinstance(value, dict):
        return {k: _normalized(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_normalized(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _union(windows):
    """Canonical half-open intervals, including touching and nested windows."""
    merged = []
    for start, end in sorted(windows):
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(end, merged[-1][1])
    return merged


def _flow_fields(ir):
    ir["edges"].sort(key=lambda e: (e["source"], e["target"]))
    split = ir["split"]
    if split["mode"] == "bounded":
        split.pop("branch_a_fixed_percent", None)
    else:
        split.pop("branch_a_min_percent", None)
        split.pop("branch_a_max_percent", None)


def legacy_source_keys(family, instance):
    """Recompute V1 lineage for read-only audits of old seven-part IDs."""
    if family == "FJSP":
        ir = physical_ir(family, instance)
        ir.pop("pause_policy", None)
        key = digest(ir)
        ir["shift_calendar"] = []
        for job in ir["jobs"]:
            job.pop("deadline", None)
        return digest(ir), key
    if family == "YarnFlow":
        ir = _normalized(physical_ir(family, instance))
        ir = {k: ir[k] for k in ("schema_version", "time_unit", "slot_minutes", "mass_unit",
                                 "mass_quantum_kg", "lot", "stages", "edges", "iti", "split",
                                 "merge", "assumptions", "objective")}
        _flow_fields(ir)
        return digest(ir), digest({**ir, "horizon_slots": instance["horizon_slots"]})
    raise ValueError(f"No legacy lineage for {family}")


def source_keys(family, instance):
    """Return (counterfactual group, physical problem) without modifying the source."""
    ir = _normalized(physical_ir(family, instance))
    # All three models apply the union per machine. Only normalize the copy
    # used to identify the problem; the original reasons stay in the prompt.
    breaks = ir.pop("shift_calendar", [])
    outages = ir.pop("downtimes", {})
    machines = ir["machines"] if family == "FJSP" else ir["stages"]
    ir["closures"] = {m: _union([*breaks, *outages.get(m, [])]) for m in machines}
    if family == "FJSP":
        ir.setdefault("pause_policy", "non_interruptible")
        ir["machines"].sort()
        ir["fixtures"].sort()
        # A job list is unordered, but each operation chain is meaningful.
        ir["jobs"].sort(key=lambda j: j["name"])
    elif family == "YarnNetwork":
        ir["orders"].sort(key=lambda order: order["id"])
        ir["edges"].sort(key=lambda e: (e["source"], e["target"]))
    else:
        _flow_fields(ir)
        ratio = ir["merge"].get("blend_ratio")
        if ratio:
            divisor = math.gcd(ratio["branch_a_parts"], ratio["branch_b_parts"])
            for name in ("branch_a_parts", "branch_b_parts"):
                ratio[name] //= divisor
        for field in ("setup_times", "restart_times", "machine_available_from", "shared_resources"):
            if field in ir:
                ir[field] = {k: v for k, v in ir[field].items() if v}

    # An automatic search bound never enters the IR as a user deadline.
    key = digest(ir)
    for field in ("closures", "pause_policy", "horizon_slots", "deadline_minutes"):
        ir.pop(field, None)
    if "assumptions" in ir:
        ir["assumptions"].pop("machines_can_pause_between_slots", None)
    for job in ir.get("jobs", []) + ir.get("orders", []):
        job.pop("deadline", None)
    return digest(ir), key


def difficulty(family, instance):
    """Map source curricula to the three common training strata."""
    if family == "FJSP":
        preset = instance.get("difficulty")
        if preset in DIFFICULTIES:
            return preset
        jobs = instance.get("jobs", [])
        size = sum(len(job["operations"]) for job in jobs)
        if size >= 25 or len(jobs) >= 8:
            return "advanced"
        if (size <= 12 and not instance.get("fixtures") and not instance.get("downtimes")
                and instance.get("objective", "makespan") == "makespan"):
            return "basic"
        return "intermediate"
    if family == "YarnNetwork":
        topology = instance.get("tier", instance.get("topology"))
        if topology in ("optional", "cascade", "multi_raw") or len(instance.get("orders", [])) >= 3:
            return "advanced"
        return "basic" if topology == "serial" else "intermediate"
    if family != "YarnFlow":
        raise ValueError(f"Unknown family {family}")
    tier = instance.get("tier")
    if tier in ("transport", "blend"):
        return "advanced"
    if tier in ("buffered", "transfer"):
        return "intermediate"
    if tier is None:
        edges = instance.get("edges", [])
        if (instance.get("merge", {}).get("blend_ratio")
                or any(e.get("transport_rate_kg_per_hour") for e in edges)):
            return "advanced"
        if any(e.get("transfer_delay_minutes") for e in edges) or instance.get("split", {}).get("mode") == "bounded":
            return "intermediate"
    return "basic"


def assign_splits(sources, seed, existing=None, *, family=None, tiers=None):
    """Fill cumulative group quotas using only new groups, never moving old rows."""
    choices = dict(existing or {})
    if any(s not in SPLITS for s in choices.values()):
        raise ValueError("Invalid existing split")
    sources = list(sources)
    if family is None:
        family = ("YarnNetwork" if any("orders" in i.instance for i in sources) else
                  "YarnFlow" if any("tier" in i.instance or "lot" in i.instance for i in sources) else "FJSP")
    pools = defaultdict(list)
    levels = {}
    seen = {}
    for item in sources:
        k = item.group
        if k in seen and seen[k] != item.ood:
            raise ValueError("IID and OOD sources overlap")
        if k in choices and (choices[k] == "ood_test") != item.ood:
            raise ValueError("A held-out example would cross splits")
        if k not in choices:
            if item.ood:
                choices[k] = "ood_test"
            else:
                level = difficulty(family, item.instance)
                levels[k] = max(levels.get(k, level), level, key=DIFFICULTIES.index)
        seen[k] = item.ood
    for group, name in levels.items():
        pools[name].append(group)
    if not pools:
        return choices

    # Tiny appends may not have enough fresh groups to satisfy both deficits.
    # Keep a training group, then prefer the least represented held-out split.
    counts = Counter(s for s in choices.values() if s != "ood_test")
    by_tier = defaultdict(Counter)
    for group, split in choices.items():
        if split != "ood_test":
            by_tier[(tiers or {}).get(group, "unknown")][split] += 1
    sizes = {name: len(keys) + by_tier[name].total() for name, keys in pools.items()}
    remaining = sum(map(len, pools.values()))
    total = counts.total() + remaining
    fraction = 0.15 if family == "FJSP" else 0.1
    quota = max(1, round(total * fraction)) if total >= 3 else 0
    # On the next quota step both validation and test would need a new group.
    # Reserve one a little earlier in append mode so even single additions can
    # catch up without moving published groups. Keep one- and two-group pilots.
    reserve = bool(counts.total() and total >= 3 and round((total + 1) * fraction) > quota)
    holdouts = 2 * quota + int(reserve)
    for name, keys in sorted(pools.items()):
        keys.sort()
        random.Random(f"{seed}/{name}").shuffle(keys)
    # Largest unmet proportional need; ties favor strata with fewer held-out
    # examples. The order of input rows does not break ties.
    def priority(pair):
        split, name = pair
        allocation = by_tier[name]
        return (-counts[split], sizes[name] * quota - allocation[split] * total,
                -allocation["val"] - allocation["test"], name)

    single = remaining == 1 and tiers and total >= 3
    while remaining > int(counts["train"] == 0):
        pairs = ((s, n) for s in ("val", "test") for n in sorted(pools) if pools[n])
        split, name = max(pairs, key=priority)
        if counts[split] >= quota and counts["val"] + counts["test"] >= holdouts:
            # A deterministic five-tier cycle aliases a 10% quota. On single
            # appends, admit a missing tier up to half a quota cycle early.
            if not single or counts[split] >= round(total * fraction + 0.5):
                break
            if by_tier[name][split] >= round(sizes[name] * fraction):
                break
        choices[pools[name].pop()] = split
        counts[split] += 1
        by_tier[name][split] += 1
        remaining -= 1
    for keys in pools.values():
        choices.update(dict.fromkeys(keys, "train"))
    return choices
