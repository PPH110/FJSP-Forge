"""Recover cumulative sampling quotas from the staged bank, without sidecar files."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .dataset_io import inventory, read_rows, unpack_id
from .splitting import DIFFICULTIES
from .training import REPAIRS


CONTROL_TASKS = (*REPAIRS, "infeasibility")


@dataclass
class AppendState:
    family: str
    groups: dict[str, str] = field(default_factory=dict)
    tiers: dict[str, str] = field(default_factory=dict)
    eligible: Counter = field(default_factory=Counter)
    controls: Counter = field(default_factory=Counter)

    def advance(self, generator) -> int:
        """Resume curriculum position, not the new batch's random stream."""
        if self.family not in ("YarnFlow", "YarnNetwork"):
            return 0
        ood = generator.parameters.get("profile") == "ood"
        offset = sum((split == "ood_test") == ood for split in self.groups.values())
        generator._index = offset
        return offset


def _control(task, row):
    """Read a trusted English verdict; true source conflicts are not controls."""
    answer = row["messages"][-1]["content"].strip()
    if task == "infeasibility":
        if answer.startswith(("Infeasible. CP-SAT proved", "Infeasible. Both inventory",
                              "Infeasible. The inventory and cumulative-flow models")):
            return None
        return answer.startswith(("Feasible.", "Feasible (FEASIBLE)."))
    # Both local and complete repairs give the same verdict before the code.
    reason = answer.partition("```")[0].lower()
    return "no change is needed." in reason


def append_state(folder: Path, family: str) -> AppendState:
    """Aggregate one observation per problem-task, not per language or format."""
    history = AppendState(family)
    observed = {}
    for path, task, lang, split in inventory(folder):
        # Publication already requires an English partner for every Chinese row.
        if lang != "en":
            continue
        for row in read_rows(path):
            group, key, _ = unpack_id(row, family, task, lang)
            if history.groups.setdefault(group, split) != split:
                raise ValueError(f"Source crosses splits: {group}")
            parts = row["id"].split(".")
            if len(parts) == 8:
                # Keep the more demanding stratum if two related variants differ.
                previous = history.tiers.get(group, "basic")
                history.tiers[group] = max(previous, parts[7], key=DIFFICULTIES.index)
            if task not in CONTROL_TASKS:
                continue
            verdict = _control(task, row)
            if verdict is None:
                continue
            view = (key, task)
            if view in observed:
                if observed[view] != verdict:
                    raise ValueError(f"Conflicting control verdicts for {key}/{task}")
                continue
            observed[view] = verdict
            history.eligible[split, task] += 1
            history.controls[split, task] += int(verdict)
    return history


def assign_controls(items, splits, seed, rate, history=None):
    """Top up no-error controls per task and split, never changing older labels."""
    if not 0 <= rate <= 1:
        raise ValueError("Control rate must lie between zero and one")
    pools = defaultdict(set)
    for item in items:
        if item.repair is None:
            pools[splits[item.group]].add(item.key)
    controls = set()
    for split, pool in pools.items():
        keys = sorted(pool)
        for task in CONTROL_TASKS:
            prior = history.eligible[split, task] if history is not None else 0
            used = history.controls[split, task] if history is not None else 0
            deficit = round(rate * (prior + len(keys))) - used
            quota = min(len(keys), max(0, deficit))
            rng = random.Random(f"{seed}:{split}:{task}")
            controls.update((key, task) for key in rng.sample(keys, quota))
    return controls
