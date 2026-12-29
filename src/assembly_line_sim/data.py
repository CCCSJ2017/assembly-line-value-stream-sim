from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping


@dataclass(frozen=True)
class Task:
    task_id: str
    name: str
    time_min: float
    predecessors: tuple[str, ...]
    value_added: bool
    family: str


@dataclass(frozen=True)
class ProductVariant:
    variant_id: str
    name: str
    share: float
    time_multiplier: float


@dataclass(frozen=True)
class Scenario:
    name: str
    product_name: str
    tasks: tuple[Task, ...]
    demand_per_shift: int
    available_time_min: float
    shift_name: str
    seed: int
    variants: tuple[ProductVariant, ...]

    def __post_init__(self) -> None:
        if self.demand_per_shift <= 0:
            raise ValueError("demand_per_shift must be positive")
        if self.available_time_min <= 0:
            raise ValueError("available_time_min must be positive")
        if not self.tasks:
            raise ValueError("At least one task is required")
        task_ids = [task.task_id for task in self.tasks]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Task IDs must be unique")
        task_id_set = set(task_ids)
        for task in self.tasks:
            if task.time_min <= 0:
                raise ValueError(f"Task {task.task_id} must have positive time_min")
            unknown = set(task.predecessors) - task_id_set
            if unknown:
                raise ValueError(
                    f"Task {task.task_id} references unknown predecessors: "
                    + ", ".join(sorted(unknown))
                )
        if not self.variants:
            raise ValueError("At least one product variant is required")
        if any(variant.share <= 0 for variant in self.variants):
            raise ValueError("Variant shares must be positive")
        if any(variant.time_multiplier <= 0 for variant in self.variants):
            raise ValueError("Variant time multipliers must be positive")
        if abs(sum(variant.share for variant in self.variants) - 1.0) > 1e-9:
            raise ValueError("Variant shares must sum to 1")

    @property
    def task_map(self) -> dict[str, Task]:
        return {task.task_id: task for task in self.tasks}

    @property
    def takt_time_min(self) -> float:
        return self.available_time_min / self.demand_per_shift

    @property
    def total_time_min(self) -> float:
        return sum(task.time_min for task in self.tasks)

    @property
    def worst_case_total_time_min(self) -> float:
        return sum(self.max_task_time_min(task.task_id) for task in self.tasks)

    def variant_map(self) -> dict[str, ProductVariant]:
        return {variant.variant_id: variant for variant in self.variants}

    def task_time_min(self, task_id: str, variant_id: str) -> float:
        return self.task_map[task_id].time_min * self.variant_map()[variant_id].time_multiplier

    def max_task_time_min(self, task_id: str) -> float:
        return max(
            self.task_time_min(task_id, variant.variant_id)
            for variant in self.variants
        )

    def variant_for_job(self, job_index: int) -> ProductVariant:
        position = (job_index % self.demand_per_shift) / self.demand_per_shift
        cumulative = 0.0
        for variant in self.variants:
            cumulative += variant.share
            if position < cumulative:
                return variant
        return self.variants[-1]


def build_scenario(
    seed: int = 2026,
    demand_per_shift: int = 48,
    available_time_min: float = 450.0,
    standard_share: float = 0.70,
    export_share: float = 0.30,
    export_time_multiplier: float = 1.03,
    task_time_overrides: Mapping[str, float] | None = None,
) -> Scenario:
    """Create a deterministic, self-built mixed-model scenario.

    The task times are engineering assumptions for a portfolio simulation.
    They are intentionally kept in one place so a user can replace them with
    measured observations later. The variant mix is deterministic by job index,
    while the seed is retained as run metadata for stochastic simulation.
    """

    tasks = (
        Task("T01", "Kit components", 0.8, (), False, "material"),
        Task("T02", "Prepare housing", 1.4, ("T01",), True, "housing"),
        Task("T03", "Install bearing", 2.2, ("T02",), True, "mechanical"),
        Task("T04", "Install shaft", 1.8, ("T03",), True, "mechanical"),
        Task("T05", "Fit sensor bracket", 1.2, ("T02",), True, "mechanical"),
        Task("T06", "Connect wiring harness", 2.4, ("T05",), True, "electrical"),
        Task("T07", "Install motor mount", 1.7, ("T02",), True, "mechanical"),
        Task("T08", "Mount gearbox", 2.1, ("T03", "T07"), True, "mechanical"),
        Task("T09", "Install controller", 1.8, ("T06", "T08"), True, "electrical"),
        Task("T10", "Route cables", 1.6, ("T09",), True, "electrical"),
        Task("T11", "Torque fasteners", 1.3, ("T04", "T10"), True, "mechanical"),
        Task("T12", "Assemble cover", 1.5, ("T11",), True, "mechanical"),
        Task("T13", "Flash firmware", 2.0, ("T09",), False, "test"),
        Task("T14", "Functional test", 2.4, ("T12", "T13"), True, "test"),
        Task("T15", "Leak test", 1.4, ("T14",), True, "test"),
        Task("T16", "Apply traceability label", 0.7, ("T15",), False, "traceability"),
        Task("T17", "Final visual inspection", 1.0, ("T16",), True, "quality"),
        Task("T18", "Pack accessories", 1.1, ("T17",), False, "packaging"),
        Task("T19", "Carton pack", 1.2, ("T18",), False, "packaging"),
        Task("T20", "Dispatch scan", 0.5, ("T19",), False, "logistics"),
    )
    if task_time_overrides:
        overrides = {
            str(task_id): float(time_min)
            for task_id, time_min in task_time_overrides.items()
        }
        unknown = set(overrides) - {task.task_id for task in tasks}
        if unknown:
            raise ValueError(
                "Unknown task_time_overrides: " + ", ".join(sorted(unknown))
            )
        tasks = tuple(
            replace(task, time_min=overrides.get(task.task_id, task.time_min))
            for task in tasks
        )
    return Scenario(
        name="Mixed-model actuator assembly line",
        product_name="Actuator",
        tasks=tasks,
        demand_per_shift=demand_per_shift,
        available_time_min=available_time_min,
        shift_name="Day shift",
        seed=seed,
        variants=(
            ProductVariant("STD", "Standard actuator", standard_share, 1.00),
            ProductVariant("EXP", "Export actuator", export_share, export_time_multiplier),
        ),
    )


SCENARIO_CONFIG_KEYS = {
    "seed",
    "demand_per_shift",
    "available_time_min",
    "standard_share",
    "export_share",
    "export_time_multiplier",
    "task_time_overrides",
}


def build_scenario_from_config(config: Mapping[str, object]) -> Scenario:
    """Build a scenario from a JSON-compatible mapping.

    The configuration deliberately exposes assumptions rather than pretending
    that the default scenario is measured plant data.
    """

    unknown = set(config) - SCENARIO_CONFIG_KEYS
    if unknown:
        raise ValueError("Unknown scenario configuration keys: " + ", ".join(sorted(unknown)))
    values = dict(config)
    if "task_time_overrides" in values and values["task_time_overrides"] is not None:
        if not isinstance(values["task_time_overrides"], Mapping):
            raise ValueError("task_time_overrides must be an object")
        values["task_time_overrides"] = dict(values["task_time_overrides"])
    return build_scenario(**values)


def baseline_assignment(scenario: Scenario) -> list[list[str]]:
    """Return a deliberately imbalanced functional layout.

    This layout is still precedence-feasible and is used as the current-state
    comparison in the value-stream map.
    """

    return [
        ["T01", "T02", "T03"],
        ["T04", "T05", "T06", "T07", "T08", "T09"],
        ["T10", "T11"],
        ["T12", "T13", "T14"],
        ["T15", "T16", "T17"],
        ["T18", "T19", "T20"],
    ]


def task_records(scenario: Scenario) -> list[dict[str, object]]:
    return [
        {
            "task_id": task.task_id,
            "task_name": task.name,
            "time_min": task.time_min,
            "worst_case_time_min": scenario.max_task_time_min(task.task_id),
            "predecessors": ",".join(task.predecessors),
            "value_added": task.value_added,
            "family": task.family,
        }
        for task in scenario.tasks
    ]

