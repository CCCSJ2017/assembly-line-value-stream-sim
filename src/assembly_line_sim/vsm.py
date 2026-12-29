from __future__ import annotations

import math
from typing import Any

from .balance import Station
from .data import Scenario
from .simulation import SimulationResult, simulation_metrics


def theoretical_metrics(
    scenario: Scenario,
    stations: list[Station],
    simulation: SimulationResult,
) -> dict[str, Any]:
    value_added = sum(
        scenario.max_task_time_min(task.task_id)
        for task in scenario.tasks
        if task.value_added
    )
    support_time = scenario.worst_case_total_time_min - value_added
    station_loads = [station.load_min for station in stations]
    cycle_time = max(station_loads)
    line_balance_efficiency = scenario.worst_case_total_time_min / (
        len(stations) * scenario.takt_time_min
    )
    theoretical_flow_efficiency = scenario.worst_case_total_time_min / (
        scenario.worst_case_total_time_min
        + scenario.takt_time_min * (len(stations) - 1)
    )
    metrics = simulation_metrics(scenario, stations, simulation)
    average_lead_time = metrics["average_lead_time_min"]
    average_processing_time = metrics["average_processing_time_min"]
    observed_flow_efficiency = (
        min(1.0, average_processing_time / average_lead_time)
        if average_lead_time and average_lead_time > 0
        else 0.0
    )
    return {
        "layout": simulation.layout_name,
        "takt_time_min": scenario.takt_time_min,
        "total_process_time_min": scenario.total_time_min,
        "worst_case_total_process_time_min": scenario.worst_case_total_time_min,
        "value_added_time_min": value_added,
        "support_time_min": support_time,
        "station_count": len(stations),
        "station_count_lower_bound": math.ceil(
            scenario.worst_case_total_time_min / scenario.takt_time_min
        ),
        "max_station_load_min": cycle_time,
        "line_balance_efficiency": line_balance_efficiency,
        "theoretical_flow_efficiency": theoretical_flow_efficiency,
        "observed_flow_efficiency": observed_flow_efficiency,
        "balance_loss_percent": (1 - line_balance_efficiency) * 100,
        **metrics,
    }


def compare_metrics(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, float]]:
    comparison: dict[str, dict[str, float]] = {}
    lower_is_better = {
        "max_station_load_min",
        "balance_loss_percent",
        "average_lead_time_min",
        "p95_lead_time_min",
        "average_wip",
        "rework_events",
        "demand_shortfall",
        "average_wait_time_min",
        "average_wait_time_by_shift_min",
        "total_blocked_time_min",
    }
    for key in before:
        if key not in after or not isinstance(before[key], (int, float)):
            continue
        old = float(before[key])
        new = float(after[key])
        if not math.isfinite(old) or not math.isfinite(new):
            continue
        if old == 0:
            improvement = 0.0
        elif key in lower_is_better:
            improvement = (old - new) / old * 100
        else:
            improvement = (new - old) / old * 100
        comparison[key] = {"before": old, "after": new, "improvement_percent": improvement}
    return comparison

