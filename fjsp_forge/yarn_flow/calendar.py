"""Calendar and search limits for the seven-machine minute model."""

from __future__ import annotations

import math


def explicit_horizon(x: dict) -> int | None:
    """Only a user-specified horizon is a physical constraint."""
    h = x.get("horizon_slots")
    if x.get("auto_horizon") and h == x.get("_auto_bound"):
        return None
    return h


def policy(x: dict) -> str:
    if x["assumptions"]["machines_can_pause_between_slots"]:
        return "flexible"
    return x.get("pause_policy", "calendar_only")


def closures(x: dict, stage: str, horizon: int) -> set[int]:
    windows = [*x.get("shift_calendar", []), *x.get("downtimes", {}).get(stage, [])]
    return {t for a, b in windows for t in range(a, min(horizon, b))}


def preparation_slots(x: dict, result: dict) -> dict[str, set[int]]:
    """Backward reconstruction is unique: setup/restart ends at the first dose."""
    occupied = {}
    for s, rows in result["processing_kg_per_slot"].items():
        slots = sorted(row["slot"] for row in rows if row["kg"] > 0)
        occupied[s] = set()
        for i, t in enumerate(slots):
            if i and slots[i - 1] == t - 1:
                continue
            length = x.get("restart_times" if i else "setup_times", {}).get(s, 0)
            occupied[s].update(range(t - length, t))
    return occupied


def horizon_limits(x: dict) -> tuple[int, int]:
    """Return an economical first attempt and a proof-safe final search limit.

    After all dated restrictions, an optimal plan needs no totally idle slot
    except to wait for ITI or preserve a zero-duration restart boundary. Each
    quantum visits five machines and crosses four edges. Charge every positive
    operation, dispatch, transit minute and preparation to its quanta. A slot
    with nothing in transit and no events can be deleted without breaking
    stock, capacities or parallelism. Keep one slot per possible run boundary.
    """
    h = explicit_horizon(x)
    deadline = x.get("deadline_minutes")
    if h is not None:
        return h, h
    quantity = round(10 * x["lot"]["quantity_kg"])
    lag = math.ceil(x["iti"].get("min_start_lag_minutes", 0))
    windows = [*x.get("shift_calendar", []),
               *(w for seq in x.get("downtimes", {}).values() for w in seq)]
    release = max([x.get("release_time_minutes", 0), *x.get("machine_available_from", {}).values()])
    last_date = max([release, *(end for _, end in windows)])
    setup = sum(x.get("setup_times", {}).values())
    restart = sum(x.get("restart_times", {}).values())
    delays = {(e["source"], e["target"]): math.ceil(e["transfer_delay_minutes"]) for e in x["edges"]}
    route = max(delays["stage1", "stage2"] + delays["stage2", f"branch_{b}_stage3"]
                + delays[f"branch_{b}_stage3", f"branch_{b}_stage4"]
                + delays[f"branch_{b}_stage4", "stage5"] for b in ("a", "b"))
    limit = last_date + lag + setup + quantity * (14 + route + restart)
    if deadline is not None:
        limit = min(limit, max(1, deadline))
    work = max(math.ceil(quantity * 6 / v["rate_kg_per_hour"]) for v in x["stages"].values())
    for edge in x["edges"]:
        if rate := edge.get("transport_rate_kg_per_hour"):
            work = max(work, math.ceil(quantity * 6 / rate))
    if rate := x.get("shared_resources", {}).get("transport_rate_kg_per_hour"):
        work = max(work, math.ceil(4 * quantity * 6 / rate))
    padding = sum(end - start for start, end in windows) + len(windows) * restart
    attempt = release + lag + route + setup + work + padding + 10
    return min(attempt, limit), limit


def search_horizon(x: dict) -> int:
    """Compute the initial bounded model size; an unsuccessful attempt is not a proof."""
    return horizon_limits(x)[0]
