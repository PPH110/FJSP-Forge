"""Strict integer-grid instance validation for the FJSP model."""

from __future__ import annotations

TIME_UNITS = ("second", "minute", "hour")
PAUSE_POLICIES = ("calendar_only", "non_interruptible", "flexible")


def pause_policy(instance: dict) -> str:
    """A missing policy denotes a V1 instance, never the new sampler default."""
    value = instance.get("pause_policy", "non_interruptible")
    if value not in PAUSE_POLICIES:
        raise ValueError(f"pause_policy must be one of {PAUSE_POLICIES}")
    return value


def _identifier(value: object) -> bool:
    # These characters delimit records in the standalone solver's text output.
    return (isinstance(value, str) and bool(value) and value.strip() == value
            and not any(c in value for c in ":,\r\n"))


def validate_fjsp_instance(instance: dict) -> None:
    """Check the input contract, not its feasibility: deadlines may conflict."""
    def integer(value, name: str, minimum: int = 0) -> None:
        if type(value) is not int or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")

    if not isinstance(instance, dict):
        raise ValueError("FJSP input must be an object")
    if instance.get("time_unit") not in TIME_UNITS:
        raise ValueError("time_unit must be second, minute or hour")
    pause_policy(instance)
    machines = instance.get("machines")
    if (not isinstance(machines, list) or not machines or not all(map(_identifier, machines))
            or len(set(machines)) != len(machines)):
        raise ValueError("machines must be a nonempty list of unique identifiers")
    fixtures = instance.get("fixtures", [])
    if (not isinstance(fixtures, list) or not all(map(_identifier, fixtures))
            or len(set(fixtures)) != len(fixtures)):
        raise ValueError("fixtures must be a list of unique identifiers")
    capacities = instance.get("fixture_capacities", {})
    if not isinstance(capacities, dict) or set(capacities) - set(fixtures):
        raise ValueError("fixture capacities refer to unknown fixtures")
    for fixture in fixtures:
        integer(capacities.get(fixture, 1), f"fixture {fixture} capacity", 1)
    objective = instance.get("objective", "makespan")
    if objective not in ("makespan", "total_tardiness"):
        raise ValueError("unsupported FJSP objective")
    jobs = instance.get("jobs")
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("jobs must be a nonempty list")
    job_names, operation_names = set(), set()
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError("each job must be an object")
        name = job.get("name")
        if not _identifier(name) or name in job_names:
            raise ValueError("job names must be unique nonempty identifiers")
        job_names.add(name)
        integer(job.get("release"), f"{name} release")
        if job.get("deadline") is not None:
            integer(job["deadline"], f"{name} deadline")
        due = job.get("due")
        if due is not None:
            integer(due, f"{name} due date")
        if objective == "total_tardiness" and due is None:
            raise ValueError("total_tardiness needs every job's due date")
        operations = job.get("operations")
        if not isinstance(operations, list) or not operations:
            raise ValueError(f"{name} needs at least one operation")
        for operation in operations:
            if not isinstance(operation, dict):
                raise ValueError(f"{name} operations must be objects")
            operation_name = operation.get("name")
            if not _identifier(operation_name) or operation_name in operation_names:
                raise ValueError("operation names must be globally unique nonempty identifiers")
            operation_names.add(operation_name)
            eligible = operation.get("eligible")
            if not isinstance(eligible, dict) or not eligible or set(eligible) - set(machines):
                raise ValueError(f"{operation_name} has invalid eligible machines")
            setup = operation.get("setup", {})
            if not isinstance(setup, dict) or set(setup) - set(eligible):
                raise ValueError(f"{operation_name} setup keys must be eligible machines")
            for machine, duration in eligible.items():
                integer(duration, f"{operation_name}/{machine} processing", 1)
                integer(setup.get(machine, 0), f"{operation_name}/{machine} setup")
            fixture = operation.get("fixture")
            if fixture is not None and fixture not in fixtures:
                raise ValueError(f"{operation_name} refers to an unknown fixture")

    def windows(values, label: str) -> None:
        if not isinstance(values, (list, tuple)):
            raise ValueError(f"{label} windows must be a list")
        for window in values:
            if not isinstance(window, (list, tuple)) or len(window) != 2:
                raise ValueError(f"{label} windows must have two integer endpoints")
            start, end = window
            integer(start, f"{label} start")
            integer(end, f"{label} end")
            if end <= start:
                raise ValueError(f"{label} windows must have positive length")
    downtimes = instance.get("downtimes", {})
    if not isinstance(downtimes, dict):
        raise ValueError("downtimes must be a machine-to-window mapping")
    for machine, values in downtimes.items():
        if machine not in machines:
            raise ValueError("downtime refers to an unknown machine")
        windows(values, f"{machine} downtime")
    windows(instance.get("shift_calendar", []), "shift calendar")


def physical_ir(instance: dict) -> dict:
    """Return an independent JSON-ready copy of the scheduling inputs only."""
    validate_fjsp_instance(instance)
    jobs = []
    for job in instance["jobs"]:
        operations = []
        for op in job["operations"]:
            operations.append({
                "name": op["name"], "eligible": dict(op["eligible"]),
                "setup": {m: op.get("setup", {}).get(m, 0) for m in op["eligible"]},
                "fixture": op.get("fixture"),
            })
        entry = {"name": job["name"], "release": job["release"], "due": job.get("due"),
                 "operations": operations}
        if job.get("deadline") is not None:
            entry["deadline"] = job["deadline"]
        jobs.append(entry)
    fixtures = list(instance.get("fixtures", []))
    return {
        "machines": list(instance["machines"]), "jobs": jobs, "fixtures": fixtures,
        **({"pause_policy": instance["pause_policy"]} if "pause_policy" in instance else {}),
        "fixture_capacities": {f: instance.get("fixture_capacities", {}).get(f, 1) for f in fixtures},
        "downtimes": {m: [list(w) for w in windows] for m, windows in instance.get("downtimes", {}).items()},
        "shift_calendar": [list(w) for w in instance.get("shift_calendar", [])],
        "objective": instance.get("objective", "makespan"), "time_unit": instance["time_unit"],
    }
