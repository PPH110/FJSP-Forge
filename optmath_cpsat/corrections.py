"""Fault-injection helpers for CP-SAT FJSP repair training data.

The correction task starts from a natural-language problem and a candidate
(faulty) mathematical model/program.  This module reconstructs the instance
from the target code, mutates one aspect of it, renders a coherent faulty
candidate, and produces a deterministic repair explanation.
"""

from __future__ import annotations

import ast
import copy
import json
import random

from .modeling import (
    OBJECTIVE_MAKESPAN,
    OBJECTIVE_TOTAL_TARDINESS,
    build_python_code,
)
from .texts import build_mathematical_model


FAULT_TYPES = [
    "ignore_fixture",
    "ignore_multi_fixture_capacity",
    "ignore_downtime",
    "ignore_shift_calendar",
    "ignore_setup",
    "ignore_release",
    "wrong_objective_makespan",
    "wrong_objective_tardiness",
    "restrict_eligibility",
    "change_processing_time",
    "change_setup_time",
    "change_release_time",
    "change_due_date",
    "drop_fixture_from_operation",
]

FAULT_SUMMARIES = {
    "ignore_fixture": "Omitted all shared fixture requirements",
    "ignore_multi_fixture_capacity": "Reduced a fixture capacity greater than one to one",
    "ignore_downtime": "Ignored machine availability / downtime windows",
    "ignore_shift_calendar": "Ignored the global shift calendar",
    "ignore_setup": "Set all setup times to zero",
    "ignore_release": "Set all release times to zero",
    "wrong_objective_makespan": "Replaced total-tardiness minimization with makespan minimization",
    "wrong_objective_tardiness": "Added due dates and replaced makespan minimization with total tardiness",
    "restrict_eligibility": "Removed an eligible machine from an operation",
    "change_processing_time": "Changed one processing time",
    "change_setup_time": "Changed one setup time",
    "change_release_time": "Changed one release time",
    "change_due_date": "Changed one due date",
    "drop_fixture_from_operation": "Omitted the fixture requirement of one operation",
}


def _all_operations(instance: dict) -> list[tuple[dict, dict]]:
    return [
        (job, operation)
        for job in instance["jobs"]
        for operation in job["operations"]
    ]


def _fixture_capacities(instance: dict) -> dict[str, int]:
    capacities = instance.get("fixture_capacities", {})
    return {
        fixture: int(capacities.get(fixture, 1))
        for fixture in instance.get("fixtures", [])
    }


def _features(instance: dict) -> list[str]:
    features = []
    if instance.get("fixtures"):
        features.append("fixture")
        if any(capacity > 1 for capacity in _fixture_capacities(instance).values()):
            features.append("multi_fixture")
    if instance.get("downtimes"):
        features.append("downtime")
    if instance.get("shift_calendar"):
        features.append("shift_calendar")
    if instance.get("objective") == OBJECTIVE_TOTAL_TARDINESS:
        features.append("tardiness")
    return features


def parse_instance_from_code(code: str) -> dict:
    """Reconstruct the instance dictionary from a generated target program."""
    data_names = {
        "machines",
        "jobs",
        "fixtures",
        "fixture_capacities",
        "downtimes",
        "shift_calendar",
        "objective",
    }
    data: dict = {}
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in data_names:
                try:
                    data[target.id] = ast.literal_eval(node.value)
                except (ValueError, SyntaxError) as exc:
                    raise ValueError(
                        f"Could not literal-evaluate {target.id}: {exc}"
                    ) from exc
    if "machines" not in data or "jobs" not in data:
        raise ValueError("Target code does not contain machine/job data")

    machines = [str(machine) for machine in data["machines"]]
    fixtures = [str(fixture) for fixture in data.get("fixtures", [])]
    raw_capacities = data.get("fixture_capacities", {})
    fixture_capacities = {
        fixture: int(raw_capacities.get(fixture, 1))
        for fixture in fixtures
    }

    jobs_out = []
    for job in data["jobs"]:
        operations = []
        for task in job["tasks"]:
            eligible: dict[str, int] = {}
            setup: dict[str, int] = {}
            for alternative in task["alternatives"]:
                if len(alternative) == 3:
                    setup_time, processing_time, machine_id = alternative
                elif len(alternative) == 2:
                    setup_time = 0
                    processing_time, machine_id = alternative
                else:
                    raise ValueError(
                        f"Unsupported alternative in {task.get('name')}: "
                        f"{alternative!r}"
                    )
                machine = machines[int(machine_id)]
                eligible[machine] = int(processing_time)
                setup[machine] = int(setup_time)
            operations.append(
                {
                    "name": str(task["name"]),
                    "eligible": eligible,
                    "setup": setup,
                    "fixture": task.get("fixture"),
                }
            )
        jobs_out.append(
            {
                "name": str(job["name"]),
                "release": int(job["release"]),
                "due": (
                    None if job.get("due") is None else int(job["due"])
                ),
                "operations": operations,
            }
        )

    downtimes: dict[str, list[tuple[int, int]]] = {}
    for machine_id, windows in data.get("downtimes", {}).items():
        machine = machines[int(machine_id)]
        downtimes[machine] = [
            (int(start), int(end)) for start, end in windows
        ]
    shift_calendar = [
        (int(start), int(end))
        for start, end in data.get("shift_calendar", [])
    ]
    instance = {
        "machines": machines,
        "jobs": jobs_out,
        "fixtures": fixtures,
        "fixture_capacities": fixture_capacities,
        "downtimes": downtimes,
        "shift_calendar": shift_calendar,
        "objective": str(
            data.get("objective", OBJECTIVE_MAKESPAN)
        ),
    }
    instance["features"] = _features(instance)
    return instance


def applicable_faults(instance: dict) -> list[str]:
    fixtures = instance.get("fixtures", [])
    capacities = _fixture_capacities(instance)
    jobs = instance["jobs"]
    operations = _all_operations(instance)
    objective = instance.get("objective", OBJECTIVE_MAKESPAN)
    faults: list[str] = []
    if fixtures:
        faults.append("ignore_fixture")
        if any(capacity > 1 for capacity in capacities.values()):
            faults.append("ignore_multi_fixture_capacity")
        if any(operation["fixture"] is not None for _, operation in operations):
            faults.append("drop_fixture_from_operation")
    if instance.get("downtimes"):
        faults.append("ignore_downtime")
    if instance.get("shift_calendar"):
        faults.append("ignore_shift_calendar")
    if any(
        setup_time > 0
        for _, operation in operations
        for setup_time in operation.get("setup", {}).values()
    ):
        faults.append("ignore_setup")
    if any(job["release"] > 0 for job in jobs):
        faults.append("ignore_release")
    if objective == OBJECTIVE_TOTAL_TARDINESS:
        faults.append("wrong_objective_makespan")
    else:
        faults.append("wrong_objective_tardiness")
    if any(len(operation["eligible"]) > 1 for _, operation in operations):
        faults.append("restrict_eligibility")
    faults.extend(
        [
            "change_processing_time",
            "change_setup_time",
            "change_release_time",
        ]
    )
    if objective == OBJECTIVE_TOTAL_TARDINESS:
        faults.append("change_due_date")
    return [fault for fault in FAULT_TYPES if fault in set(faults)]


def _positive_setup_examples(
    instance: dict, limit: int = 5
) -> list[tuple[str, str, int]]:
    examples = []
    for job, operation in _all_operations(instance):
        for machine, setup_time in operation.get("setup", {}).items():
            if setup_time > 0:
                examples.append((operation["name"], machine, int(setup_time)))
                if len(examples) >= limit:
                    return examples
    return examples


def _setup_examples_text(examples: list[tuple[str, str, int]]) -> str:
    return "; ".join(
        f"{operation} on {machine} has setup {setup_time}"
        for operation, machine, setup_time in examples
    )


def _windows_text(windows: list[tuple[int, int]] | list[list[int]]) -> str:
    return ", ".join(f"[{start}, {end})" for start, end in windows)


def _release_jobs_text(instance: dict) -> str:
    return ", ".join(
        f"{job['name']} (release {job['release']})"
        for job in instance["jobs"]
        if job["release"] > 0
    )


def _due_jobs_text(instance: dict) -> str:
    return ", ".join(
        f"{job['name']} (due {job['due']})"
        for job in instance["jobs"]
        if job.get("due") is not None
    )


def _fixture_ops_text(instance: dict, fixture: str) -> str:
    return ", ".join(
        operation["name"]
        for _, operation in _all_operations(instance)
        if operation.get("fixture") == fixture
    )


def _choose_job(instance: dict, rng: random.Random) -> dict:
    return rng.choice(instance["jobs"])


def _choose_operation(
    instance: dict, rng: random.Random
) -> tuple[dict, dict]:
    return rng.choice(_all_operations(instance))


def apply_fault(
    instance: dict, fault_type: str, rng: random.Random
) -> tuple[dict, dict]:
    """Return a mutated instance and structured details for the fault."""
    mutated = copy.deepcopy(instance)
    jobs = mutated["jobs"]
    operations = _all_operations(mutated)
    details: dict = {"fault_type": fault_type}

    if fault_type == "ignore_fixture":
        details["fixtures"] = list(mutated.get("fixtures", []))
        details["capacities"] = _fixture_capacities(mutated)
        details["operations"] = {
            fixture: _fixture_ops_text(mutated, fixture)
            for fixture in mutated.get("fixtures", [])
        }
        for _, operation in operations:
            operation["fixture"] = None
        mutated["fixtures"] = []
        mutated["fixture_capacities"] = {}
        return mutated, details

    if fault_type == "ignore_multi_fixture_capacity":
        capacities = _fixture_capacities(mutated)
        affected = {
            fixture: capacity
            for fixture, capacity in capacities.items()
            if capacity > 1
        }
        if not affected:
            raise ValueError("No fixture has capacity greater than one")
        details["capacities"] = affected
        details["operations"] = {
            fixture: _fixture_ops_text(mutated, fixture)
            for fixture in affected
        }
        for fixture in affected:
            mutated["fixture_capacities"][fixture] = 1
        return mutated, details

    if fault_type == "ignore_downtime":
        if not mutated.get("downtimes"):
            raise ValueError("No downtime windows to ignore")
        details["downtimes"] = {
            machine: [list(window) for window in windows]
            for machine, windows in mutated["downtimes"].items()
        }
        mutated["downtimes"] = {}
        return mutated, details

    if fault_type == "ignore_shift_calendar":
        if not mutated.get("shift_calendar"):
            raise ValueError("No shift calendar to ignore")
        details["shift_calendar"] = [
            list(window) for window in mutated["shift_calendar"]
        ]
        mutated["shift_calendar"] = []
        return mutated, details

    if fault_type == "ignore_setup":
        examples = _positive_setup_examples(instance)
        if not examples:
            raise ValueError("No positive setup time to omit")
        details["positive_setup_examples"] = [
            {
                "operation": operation,
                "machine": machine,
                "setup": setup_time,
            }
            for operation, machine, setup_time in examples
        ]
        details["positive_setup_count"] = sum(
            1
            for _, operation in operations
            for setup_time in operation.get("setup", {}).values()
            if setup_time > 0
        )
        for _, operation in operations:
            operation["setup"] = {
                machine: 0 for machine in operation["eligible"]
            }
        return mutated, details

    if fault_type == "ignore_release":
        if not any(job["release"] > 0 for job in jobs):
            raise ValueError("No positive release time to ignore")
        details["releases"] = {
            job["name"]: job["release"]
            for job in jobs
            if job["release"] > 0
        }
        for job in jobs:
            job["release"] = 0
        return mutated, details

    if fault_type == "wrong_objective_makespan":
        if mutated.get("objective") != OBJECTIVE_TOTAL_TARDINESS:
            raise ValueError("Instance is not a tardiness instance")
        details["original_objective"] = OBJECTIVE_TOTAL_TARDINESS
        details["due_dates"] = {
            job["name"]: job["due"] for job in jobs
        }
        mutated["objective"] = OBJECTIVE_MAKESPAN
        for job in jobs:
            job["due"] = None
        return mutated, details

    if fault_type == "wrong_objective_tardiness":
        if mutated.get("objective") != OBJECTIVE_MAKESPAN:
            raise ValueError("Instance is not a makespan instance")
        details["original_objective"] = OBJECTIVE_MAKESPAN
        due_dates = {}
        for job in jobs:
            min_job_duration = sum(
                min(
                    operation["setup"][machine]
                    + operation["eligible"][machine]
                    for machine in operation["eligible"]
                )
                for operation in job["operations"]
            )
            job["due"] = (
                job["release"] + min_job_duration + rng.randint(0, 4)
            )
            due_dates[job["name"]] = job["due"]
        mutated["objective"] = OBJECTIVE_TOTAL_TARDINESS
        details["invented_due_dates"] = due_dates
        return mutated, details

    if fault_type == "restrict_eligibility":
        candidates = [
            (job, operation)
            for job, operation in operations
            if len(operation["eligible"]) > 1
        ]
        if not candidates:
            raise ValueError("No operation with multiple eligible machines")
        job, operation = rng.choice(candidates)
        machine = rng.choice(sorted(operation["eligible"]))
        original_setup = operation["setup"][machine]
        original_processing = operation["eligible"][machine]
        remaining = sorted(
            name for name in operation["eligible"] if name != machine
        )
        details.update(
            {
                "job": job["name"],
                "operation": operation["name"],
                "removed_machine": machine,
                "removed_setup": original_setup,
                "removed_processing": original_processing,
                "remaining_machines": remaining,
            }
        )
        del operation["eligible"][machine]
        del operation["setup"][machine]
        return mutated, details

    if fault_type == "change_processing_time":
        job, operation = _choose_operation(mutated, rng)
        machine = rng.choice(sorted(operation["eligible"]))
        original = operation["eligible"][machine]
        delta = rng.choice([-1, 1])
        if original + delta <= 0:
            delta = 1
        new_value = original + delta
        details.update(
            {
                "job": job["name"],
                "operation": operation["name"],
                "machine": machine,
                "original_processing": original,
                "mutated_processing": new_value,
            }
        )
        operation["eligible"][machine] = new_value
        return mutated, details

    if fault_type == "change_setup_time":
        job, operation = _choose_operation(mutated, rng)
        machine = rng.choice(sorted(operation["setup"]))
        original = operation["setup"][machine]
        delta = rng.choice([-1, 1])
        if original + delta < 0:
            delta = 1
        new_value = original + delta
        details.update(
            {
                "job": job["name"],
                "operation": operation["name"],
                "machine": machine,
                "original_setup": original,
                "mutated_setup": new_value,
            }
        )
        operation["setup"][machine] = new_value
        return mutated, details

    if fault_type == "change_release_time":
        job = _choose_job(mutated, rng)
        original = job["release"]
        delta = rng.choice([-1, 1])
        if original + delta < 0:
            delta = 1
        new_value = original + delta
        details.update(
            {
                "job": job["name"],
                "original_release": original,
                "mutated_release": new_value,
            }
        )
        job["release"] = new_value
        return mutated, details

    if fault_type == "change_due_date":
        if mutated.get("objective") != OBJECTIVE_TOTAL_TARDINESS:
            raise ValueError("Due dates exist only for tardiness instances")
        job = _choose_job(mutated, rng)
        original = job["due"]
        delta = rng.choice([-1, 1])
        if original + delta < 0:
            delta = 1
        new_value = original + delta
        details.update(
            {
                "job": job["name"],
                "original_due": original,
                "mutated_due": new_value,
            }
        )
        job["due"] = new_value
        return mutated, details

    if fault_type == "drop_fixture_from_operation":
        candidates = [
            (job, operation)
            for job, operation in operations
            if operation["fixture"] is not None
        ]
        if not candidates:
            raise ValueError("No operation requires a fixture")
        job, operation = rng.choice(candidates)
        fixture = operation["fixture"]
        remaining = [
            other["name"]
            for _, other in operations
            if other is not operation and other["fixture"] == fixture
        ]
        details.update(
            {
                "job": job["name"],
                "operation": operation["name"],
                "fixture": fixture,
                "capacity": _fixture_capacities(mutated).get(fixture, 1),
                "remaining_fixture_operations": remaining,
            }
        )
        operation["fixture"] = None
        if not remaining:
            mutated["fixtures"] = [
                item for item in mutated["fixtures"] if item != fixture
            ]
            mutated["fixture_capacities"].pop(fixture, None)
        return mutated, details

    raise ValueError(f"Unsupported fault type: {fault_type}")


def build_candidate_body(instance: dict) -> str:
    return (
        f"{build_mathematical_model(instance)}\n\n"
        "## Program using CP-SAT solver:\n"
        f"```python\n{build_python_code(instance)}\n```"
    )


def build_correct_body(instance: dict) -> str:
    return (
        f"{build_mathematical_model(instance)}\n\n"
        "## Program using CP-SAT solver:\n"
        f"```python\n{build_python_code(instance)}\n```"
    )


def build_fault_prompt(original_prompt: str, candidate_body: str) -> str:
    return (
        f"{original_prompt.rstrip()}\n\n"
        "Input - Candidate (Faulty) Mathematical Model and Program:\n\n"
        f"{candidate_body}"
    )


def build_correction_completion(
    correct_body: str, advice: str, language: str
) -> str:
    if language == "zh":
        heading = "## 修复建议与方法："
    else:
        heading = "## Repair Advice and Method:"
    return (
        "Target - Corrected Mathematical Model and Program:\n\n"
        f"{correct_body}\n\n"
        f"{heading}\n\n"
        f"{advice}"
    )


def _advice_en(
    original: dict, mutated: dict, fault_type: str, details: dict
) -> tuple[str, str]:
    """Return (diagnosis, repair_method) in English."""
    if fault_type == "ignore_fixture":
        fixtures = details["fixtures"]
        pieces = []
        for fixture in fixtures:
            ops = details["operations"].get(fixture, "")
            capacity = details["capacities"].get(fixture, 1)
            pieces.append(
                f"fixture {fixture} (capacity {capacity}) is required by "
                f"operations {ops}"
            )
        diagnosis = (
            "The candidate removes all shared-fixture information from the "
            "instance. In the original problem, "
            + "; ".join(pieces)
            + ", but the candidate's model and program contain no fixture "
            "constraint."
        )
        method = (
            "Restore the fixture requirements in the job/task data and the "
            "fixture capacities. Add the primary intervals of fixture-using "
            "operations to the fixture interval list, and enforce the "
            "capacity with `AddNoOverlap` when the capacity is 1 or "
            "`AddCumulative` when it is greater than 1."
        )
    elif fault_type == "ignore_multi_fixture_capacity":
        fixture = next(iter(details["capacities"]))
        capacity = details["capacities"][fixture]
        ops = details["operations"].get(fixture, "")
        diagnosis = (
            f"The candidate keeps fixture {fixture} but reduces its "
            f"capacity from {capacity} to 1. The original problem allows at "
            f"most {capacity} operations requiring {fixture} simultaneously "
            f"({ops})."
        )
        method = (
            f"Set the capacity of {fixture} back to {capacity} and use "
            f"`AddCumulative` with unit demands and capacity {capacity} for "
            "the fixture intervals."
        )
    elif fault_type == "ignore_downtime":
        windows = "; ".join(
            f"{machine}: {_windows_text(windows)}"
            for machine, windows in details["downtimes"].items()
        )
        diagnosis = (
            "The candidate ignores the machine availability calendar. The "
            f"original instance has unavailable windows: {windows}."
        )
        method = (
            "Restore the downtime data and create a fixed-size interval for "
            "each window on the corresponding machine; append those intervals "
            "to the machine's interval list before `AddNoOverlap`."
        )
    elif fault_type == "ignore_shift_calendar":
        windows = _windows_text(details["shift_calendar"])
        diagnosis = (
            "The candidate ignores the global shift calendar. The original "
            f"problem has shared unavailable breaks at {windows}."
        )
        method = (
            "Restore the shift calendar and add a fixed-size interval for "
            "every break to the interval list of every machine before the "
            "machine no-overlap constraints."
        )
    elif fault_type == "ignore_setup":
        examples = "; ".join(
            f"{item['operation']} on {item['machine']} has setup "
            f"{item['setup']}"
            for item in details["positive_setup_examples"]
        )
        diagnosis = (
            "The candidate sets all setup times to zero. The original "
            f"problem has {details['positive_setup_count']} positive setup "
            f"values (for example: {examples})."
        )
        method = (
            "Restore `operation['setup'][machine]` for every operation and "
            "eligible machine. An alternative's duration is setup plus "
            "processing; rebuild machine alternatives as "
            "`(setup, processing, machine_id)` and enforce precedence and "
            "machine capacity on those setup-inclusive durations."
        )
    elif fault_type == "ignore_release":
        releases = ", ".join(
            f"{job} (release {value})"
            for job, value in details["releases"].items()
        )
        diagnosis = (
            "The candidate sets all release times to zero, but the original "
            f"problem has positive release times: {releases}."
        )
        method = (
            "Restore each job's release time and add the constraint "
            "`start >= release` for the first operation of that job."
        )
    elif fault_type == "wrong_objective_makespan":
        dues = ", ".join(
            f"{job} (due {value})"
            for job, value in details["due_dates"].items()
        )
        diagnosis = (
            "The original problem asks to minimize total tardiness with "
            f"due dates {dues}. The candidate removes the due dates and "
            "minimizes makespan instead."
        )
        method = (
            "Restore the due date of every job. Add tardiness variables "
            "`T_j >= end_last_j - due_j` and `T_j >= 0`, and minimize "
            "`sum_j T_j`. The makespan may still be printed, but it must not "
            "be the objective."
        )
    elif fault_type == "wrong_objective_tardiness":
        dues = ", ".join(
            f"{job} (due {value})"
            for job, value in details["invented_due_dates"].items()
        )
        diagnosis = (
            "The original problem has no due dates and minimizes the "
            "makespan. The candidate invents due dates "
            f"({dues}) and minimizes total tardiness instead."
        )
        method = (
            "Remove the due-date fields and the tardiness variables. Set the "
            "objective to makespan, define "
            "`C_max >= end_last_j` for every job, and minimize `C_max`."
        )
    elif fault_type == "restrict_eligibility":
        diagnosis = (
            f"For operation {details['operation']}, the candidate omits "
            f"eligible machine {details['removed_machine']}. In the original "
            f"problem that machine has setup {details['removed_setup']} and "
            f"processing time {details['removed_processing']}; the remaining "
            f"options are {', '.join(details['remaining_machines'])}."
        )
        method = (
            f"Restore {details['removed_machine']} in the operation's "
            "`eligible` and `setup` dictionaries and restore the "
            f"alternative `({details['removed_setup']}, "
            f"{details['removed_processing']}, machine_id)` in the generated "
            "program."
        )
    elif fault_type == "change_processing_time":
        diagnosis = (
            f"For operation {details['operation']} on "
            f"{details['machine']}, the original processing time is "
            f"{details['original_processing']}, but the candidate uses "
            f"{details['mutated_processing']}."
        )
        method = (
            f"Restore the processing time of {details['operation']} on "
            f"{details['machine']} to {details['original_processing']}; keep "
            "the corresponding setup time unchanged."
        )
    elif fault_type == "change_setup_time":
        diagnosis = (
            f"For operation {details['operation']} on "
            f"{details['machine']}, the original setup time is "
            f"{details['original_setup']}, but the candidate uses "
            f"{details['mutated_setup']}."
        )
        method = (
            f"Restore the setup time of {details['operation']} on "
            f"{details['machine']} to {details['original_setup']}; the "
            "alternative duration must again equal setup plus processing."
        )
    elif fault_type == "change_release_time":
        diagnosis = (
            f"Job {details['job']} has release time "
            f"{details['original_release']}, but the candidate uses "
            f"{details['mutated_release']}."
        )
        method = (
            f"Restore the release time of {details['job']} to "
            f"{details['original_release']} and keep the first-operation "
            "constraint `start >= release`."
        )
    elif fault_type == "change_due_date":
        diagnosis = (
            f"Job {details['job']} has due date {details['original_due']}, "
            f"but the candidate uses {details['mutated_due']}."
        )
        method = (
            f"Restore the due date of {details['job']} to "
            f"{details['original_due']} and re-solve the total-tardiness "
            "objective."
        )
    elif fault_type == "drop_fixture_from_operation":
        diagnosis = (
            f"Operation {details['operation']} requires shared fixture "
            f"{details['fixture']} (capacity {details['capacity']}), but the "
            "candidate omits that requirement."
        )
        method = (
            f"Restore `fixture=\"{details['fixture']}\"` for "
            f"{details['operation']} and keep the fixture capacity constraint "
            "for that fixture."
        )
    else:
        raise ValueError(f"Unsupported fault type: {fault_type}")

    common = (
        "After restoring the data, rebuild the CP-SAT model, solve it, and "
        "verify `Status: OPTIMAL` and the expected objective."
    )
    return diagnosis, f"{method} {common}"


def _advice_zh(
    original: dict, mutated: dict, fault_type: str, details: dict
) -> tuple[str, str]:
    """Return (diagnosis, repair_method) in Chinese."""
    if fault_type == "ignore_fixture":
        pieces = []
        for fixture in details["fixtures"]:
            ops = details["operations"].get(fixture, "")
            capacity = details["capacities"].get(fixture, 1)
            pieces.append(
                f"共享夹具 {fixture}（容量 {capacity}）被工序 {ops} 使用"
            )
        diagnosis = (
            "候选模型/代码删除了所有共享夹具信息。原问题中，"
            + "；".join(pieces)
            + "，但候选模型和程序没有任何夹具约束。"
        )
        method = (
            "恢复工序数据中的夹具字段以及夹具容量；将需要夹具的工序的主区间"
            "加入夹具区间列表，容量为 1 时使用 `AddNoOverlap`，容量大于 1 时"
            "使用 `AddCumulative` 限制同时加工数量。"
        )
    elif fault_type == "ignore_multi_fixture_capacity":
        fixture = next(iter(details["capacities"]))
        capacity = details["capacities"][fixture]
        ops = details["operations"].get(fixture, "")
        diagnosis = (
            f"候选保留了夹具 {fixture}，但把容量从 {capacity} 改成了 1。"
            f"原问题允许最多 {capacity} 道需要 {fixture} 的工序同时加工"
            f"（{ops}）。"
        )
        method = (
            f"将夹具 {fixture} 的容量恢复为 {capacity}，并在夹具区间上使用"
            f"单位需求、容量为 {capacity} 的 `AddCumulative` 约束。"
        )
    elif fault_type == "ignore_downtime":
        windows = "；".join(
            f"{machine}: {_windows_text(windows)}"
            for machine, windows in details["downtimes"].items()
        )
        diagnosis = (
            "候选忽略了设备可用日历。原问题中机器不可用时间窗为："
            f"{windows}。"
        )
        method = (
            "恢复停机/不可用时间窗数据，为每个时间窗创建固定长度区间并加入对应"
            "机器的区间列表，再统一执行 `AddNoOverlap`。"
        )
    elif fault_type == "ignore_shift_calendar":
        windows = _windows_text(details["shift_calendar"])
        diagnosis = (
            "候选忽略了全局班次日历。原问题中所有机器共享的班次间隔为："
            f"{windows}。"
        )
        method = (
            "恢复班次日历数据，为每个班次间隔创建固定长度区间并加入每一台机器"
            "的区间列表，再进行机器不重叠约束。"
        )
    elif fault_type == "ignore_setup":
        examples = "；".join(
            f"{item['operation']} 在 {item['machine']} 上的准备时间为 "
            f"{item['setup']}"
            for item in details["positive_setup_examples"]
        )
        diagnosis = (
            "候选把所有准备时间都设成了 0。原问题中有 "
            f"{details['positive_setup_count']} 个正的准备时间（例如："
            f"{examples}）。"
        )
        method = (
            "恢复每道工序在每个可选机器上的 `setup` 值；工序占用机器的时长"
            "应为准备时间加加工时间，代码中的机器可选方案应写为 "
            "`(setup, processing, machine_id)`，并据此计算完工时间、工序"
            "先后关系和机器容量。"
        )
    elif fault_type == "ignore_release":
        releases = "；".join(
            f"{job}（释放时间 {value}）"
            for job, value in details["releases"].items()
        )
        diagnosis = (
            "候选把所有工件的释放时间都设成了 0，但原问题中存在正的释放时间："
            f"{releases}。"
        )
        method = (
            "恢复每个工件的释放时间，并对该工件的第一道工序添加 "
            "`start >= release` 约束。"
        )
    elif fault_type == "wrong_objective_makespan":
        dues = "；".join(
            f"{job}（到期时间 {value}）"
            for job, value in details["due_dates"].items()
        )
        diagnosis = (
            "原问题要求最小化总拖期，且各工件到期时间为："
            f"{dues}。候选删除了到期时间并把目标改成了最小化 makespan。"
        )
        method = (
            "恢复每个工件的到期时间；增加拖期变量 `T_j`，满足 "
            "`T_j >= 最后一道工序完工时间 - 到期时间` 且 `T_j >= 0`，"
            "目标改为最小化 `sum_j T_j`。makespan 可以继续作为输出统计量，"
            "但不应该成为优化目标。"
        )
    elif fault_type == "wrong_objective_tardiness":
        dues = "；".join(
            f"{job}（到期时间 {value}）"
            for job, value in details["invented_due_dates"].items()
        )
        diagnosis = (
            "原问题没有到期时间，目标是最小化 makespan。候选自行构造了"
            f"到期时间（{dues}），并把目标改成了最小化总拖期。"
        )
        method = (
            "删除所有到期时间字段和拖期变量，将目标恢复为 makespan；"
            "对每个工件定义 `C_max >= 最后一道工序完工时间`，并最小化 "
            "`C_max`。"
        )
    elif fault_type == "restrict_eligibility":
        diagnosis = (
            f"工序 {details['operation']} 在原问题中还可以在机器 "
            f"{details['removed_machine']} 上加工（准备时间 "
            f"{details['removed_setup']}，加工时间 "
            f"{details['removed_processing']}），但候选删除了这个可选机器。"
            f"候选只保留了 {('、'.join(details['remaining_machines']))}。"
        )
        method = (
            f"在 `{details['operation']}` 的 `eligible` 和 `setup` 中恢复 "
            f"{details['removed_machine']}，并在目标代码中恢复对应的机器"
            f"可选方案 `({details['removed_setup']}, "
            f"{details['removed_processing']}, machine_id)`。"
        )
    elif fault_type == "change_processing_time":
        diagnosis = (
            f"工序 {details['operation']} 在机器 {details['machine']} 上的"
            f"原加工时间为 {details['original_processing']}，候选改成了 "
            f"{details['mutated_processing']}。"
        )
        method = (
            f"将工序 {details['operation']} 在 {details['machine']} 上的"
            f"加工时间恢复为 {details['original_processing']}，准备时间保持"
            "不变。"
        )
    elif fault_type == "change_setup_time":
        diagnosis = (
            f"工序 {details['operation']} 在机器 {details['machine']} 上的"
            f"原准备时间为 {details['original_setup']}，候选改成了 "
            f"{details['mutated_setup']}。"
        )
        method = (
            f"将工序 {details['operation']} 在 {details['machine']} 上的"
            f"准备时间恢复为 {details['original_setup']}，并使机器占用时长"
            "继续等于准备时间加加工时间。"
        )
    elif fault_type == "change_release_time":
        diagnosis = (
            f"工件 {details['job']} 的原释放时间为 "
            f"{details['original_release']}，候选改成了 "
            f"{details['mutated_release']}。"
        )
        method = (
            f"将工件 {details['job']} 的释放时间恢复为 "
            f"{details['original_release']}，并保留第一道工序的 "
            "`start >= release` 约束。"
        )
    elif fault_type == "change_due_date":
        diagnosis = (
            f"工件 {details['job']} 的原到期时间为 "
            f"{details['original_due']}，候选改成了 {details['mutated_due']}。"
        )
        method = (
            f"将工件 {details['job']} 的到期时间恢复为 "
            f"{details['original_due']}，然后重新求解总拖期目标。"
        )
    elif fault_type == "drop_fixture_from_operation":
        diagnosis = (
            f"工序 {details['operation']} 需要使用共享夹具 "
            f"{details['fixture']}（容量 {details['capacity']}），但候选"
            "漏掉了这个需求。"
        )
        method = (
            f"为工序 {details['operation']} 恢复 "
            f"`fixture=\"{details['fixture']}\"`，并保留该夹具的容量约束。"
        )
    else:
        raise ValueError(f"Unsupported fault type: {fault_type}")

    common = (
        "恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` "
        "且目标值符合原问题。"
    )
    return diagnosis, f"{method} {common}"


def build_repair_advice(
    original: dict,
    mutated: dict,
    fault_type: str,
    details: dict,
    language: str,
) -> str:
    """Return Markdown repair advice for a fault in the requested language."""
    if language == "zh":
        diagnosis, method = _advice_zh(
            original, mutated, fault_type, details
        )
        return (
            "### 错误诊断\n\n"
            f"{diagnosis}\n\n"
            "### 修复方法\n\n"
            f"{method}"
        )
    if language == "en":
        diagnosis, method = _advice_en(
            original, mutated, fault_type, details
        )
        return (
            "### Diagnosis\n\n"
            f"{diagnosis}\n\n"
            "### Repair Method\n\n"
            f"{method}"
        )
    raise ValueError(f"Unsupported language: {language}")


def fault_summary(fault_type: str) -> str:
    return FAULT_SUMMARIES.get(fault_type, fault_type)
