from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .balance import balance_by_rpw, optimize_station_partition, validate_assignment
from .data import ProductVariant, Scenario, Task


@dataclass(frozen=True)
class SALBPInstance:
    """A public simple assembly-line balancing instance."""

    name: str
    cycle_time: float
    tasks: tuple[Task, ...]


def load_salbp_instance(path: Path) -> SALBPInstance:
    """Load the Scholl/Otto SALBP text format used by the public instances."""

    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]

    def value_after(tag: str) -> str:
        try:
            index = lines.index(tag)
        except ValueError as exc:
            raise ValueError(f"Missing {tag} in {path.name}") from exc
        return lines[index + 1]

    task_count = int(value_after("<number of tasks>"))
    cycle_time = float(value_after("<cycle time>"))
    try:
        time_start = lines.index("<task times>") + 1
        precedence_start = lines.index("<precedence relations>")
    except ValueError as exc:
        raise ValueError(f"Missing task sections in {path.name}") from exc

    task_times: dict[int, float] = {}
    for line in lines[time_start:precedence_start]:
        if not line or line.startswith("<"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            task_times[int(parts[0])] = float(parts[1])
    if set(task_times) != set(range(1, task_count + 1)):
        raise ValueError(f"Task-time section is incomplete in {path.name}")

    predecessors: dict[int, list[int]] = {task_id: [] for task_id in task_times}
    for line in lines[precedence_start + 1 :]:
        if not line or line.startswith("<"):
            continue
        match = re.match(r"^(\d+)\s*,\s*(\d+)", line)
        if not match:
            continue
        predecessor, successor = map(int, match.groups())
        if predecessor not in predecessors or successor not in predecessors:
            raise ValueError(f"Unknown precedence endpoint in {path.name}: {line}")
        predecessors[successor].append(predecessor)

    tasks = tuple(
        Task(
            task_id=f"T{task_id:03d}",
            name=f"Public task {task_id}",
            time_min=task_times[task_id],
            predecessors=tuple(f"T{predecessor:03d}" for predecessor in predecessors[task_id]),
            value_added=True,
            family="public_salbp",
        )
        for task_id in range(1, task_count + 1)
    )
    return SALBPInstance(path.stem, cycle_time, tasks)


def scenario_from_salbp(instance: SALBPInstance) -> Scenario:
    """Adapt a SALBP instance to the project's validated balancing model."""

    return Scenario(
        name=f"Public SALBP {instance.name}",
        product_name="Public SALBP instance",
        tasks=instance.tasks,
        demand_per_shift=1,
        available_time_min=instance.cycle_time,
        shift_name="Benchmark cycle",
        seed=0,
        variants=(ProductVariant("PUBLIC", "Public benchmark", 1.0, 1.0),),
    )


def evaluate_salbp_directory(directory: Path) -> pd.DataFrame:
    """Evaluate RPW and contiguous partitioning on every bundled public instance."""

    rows: list[dict[str, object]] = []
    for path in sorted(directory.glob("*.txt")):
        instance = load_salbp_instance(path)
        scenario = scenario_from_salbp(instance)
        layout = balance_by_rpw(scenario, cycle_time_min=instance.cycle_time)
        partitioned = optimize_station_partition(
            scenario,
            layout,
            len(layout),
            cycle_time_min=instance.cycle_time,
        )
        validation = validate_assignment(scenario, partitioned, instance.cycle_time)
        work_content_lower_bound = -(-sum(task.time_min for task in instance.tasks) // instance.cycle_time)
        rows.append(
            {
                "instance": instance.name,
                "tasks": len(instance.tasks),
                "cycle_time": instance.cycle_time,
                "work_content_lower_bound": int(work_content_lower_bound),
                "rpw_station_count": len(layout),
                "partitioned_station_count": len(partitioned),
                "station_gap_to_lower_bound": len(partitioned) - int(work_content_lower_bound),
                "max_station_load": max(station.load_min for station in partitioned),
                "valid": not validation,
            }
        )
    return pd.DataFrame(rows).sort_values("instance").reset_index(drop=True)
