"""IE/lean v2 analysis modules.

All observations, ratings, allowances and improvement assumptions are
self-built synthetic inputs for a reproducible portfolio project. They are
not claimed to be measured records from a real factory.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .balance import balance_by_rpw
from .data import Scenario, baseline_assignment


def time_study_table(
    scenario: Scenario,
    samples_per_task: int = 30,
    seed: int = 2026,
    allowance_rate: float = 0.10,
) -> pd.DataFrame:
    """Generate deterministic time-study observations and standard times."""

    if samples_per_task < 10:
        raise ValueError("samples_per_task should be at least 10")
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for task in scenario.tasks:
        base = task.time_min
        observations = rng.lognormal(mean=np.log(base), sigma=0.08, size=samples_per_task)
        ratings = np.clip(rng.normal(1.0, 0.03, size=samples_per_task), 0.90, 1.10)
        normal_times = observations * ratings
        observed_mean = float(np.mean(observations))
        rating_mean = float(np.mean(ratings))
        normal_mean = float(np.mean(normal_times))
        std = float(np.std(observations, ddof=1))
        rows.append(
            {
                "task_id": task.task_id,
                "task_name": task.name,
                "family": task.family,
                "samples": samples_per_task,
                "observed_mean_min": round(observed_mean, 4),
                "observed_std_min": round(std, 4),
                "mean_rating": round(rating_mean, 4),
                "normal_time_min": round(normal_mean, 4),
                "allowance_rate": allowance_rate,
                "standard_time_min": round(normal_mean * (1 + allowance_rate), 4),
                "observation_min": round(float(np.min(observations)), 4),
                "observation_max": round(float(np.max(observations)), 4),
                "data_source": "self-built synthetic time study",
            }
        )
    return pd.DataFrame(rows)


def ecrs_action_table(scenario: Scenario, standard_times: pd.DataFrame | None = None) -> pd.DataFrame:
    """Create an auditable ECRS hypothesis table for the longest tasks."""

    if standard_times is None:
        standard_times = time_study_table(scenario)
    top = standard_times.sort_values("standard_time_min", ascending=False).head(5)
    action_bank = [
        ("Rearrange", "将相邻工序的工具、物料和扫码动作合并到同一工位布局", 0.04),
        ("Simplify", "用定位工装和标准作业票减少找正、等待和重复确认", 0.06),
        ("Combine", "合并相邻工位的重复装夹/检查动作并平衡节拍", 0.05),
        ("Eliminate", "取消非增值搬运、重复录入和不必要的等待确认", 0.03),
        ("Rearrange", "按物料流动顺序重排工位并缩短交叉物流路径", 0.04),
    ]
    rows: list[dict[str, object]] = []
    for index, (_, task) in enumerate(top.iterrows()):
        ecrs_type, action, saving_rate = action_bank[index % len(action_bank)]
        standard_time = float(task["standard_time_min"])
        rows.append(
            {
                "action_id": f"ECRS-{index + 1:02d}",
                "task_id": task["task_id"],
                "task_name": task["task_name"],
                "ecrs_type": ecrs_type,
                "problem": f"{task['task_name']}标准工时较高，存在动作浪费和相邻工位协同损失",
                "improvement_action": action,
                "estimated_time_saving_rate": saving_rate,
                "estimated_time_saving_min": round(standard_time * saving_rate, 4),
                "validation_method": "现场测时、线平衡复算、试点班次WIP/周期对比",
                "status": "hypothesis_needs_shop_floor_validation",
                "data_source": "self-built synthetic improvement assumption",
            }
        )
    return pd.DataFrame(rows)


def _station_map(assignment: list[list[str]]) -> dict[str, int]:
    return {task_id: index + 1 for index, tasks in enumerate(assignment) for task_id in tasks}


def layout_logistics_analysis(scenario: Scenario) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare predecessor transport distance for baseline and RPW layout."""

    baseline = baseline_assignment(scenario)
    improved_stations = balance_by_rpw(scenario)
    improved = [list(station.task_ids) for station in improved_stations]

    def distance_rows(layout_name: str, assignment: list[list[str]]) -> list[dict[str, object]]:
        station_of = _station_map(assignment)
        rows: list[dict[str, object]] = []
        for task in scenario.tasks:
            for predecessor in task.predecessors:
                from_station = station_of[predecessor]
                to_station = station_of[task.task_id]
                distance = abs(to_station - from_station) * 2.0
                rows.append(
                    {
                        "layout": layout_name,
                        "from_task": predecessor,
                        "to_task": task.task_id,
                        "from_station": from_station,
                        "to_station": to_station,
                        "transport_distance_m": distance,
                        "cross_station": from_station != to_station,
                    }
                )
        return rows

    flow = pd.DataFrame(distance_rows("baseline", baseline) + distance_rows("rpw_improved", improved))
    summary = (
        flow.groupby("layout")
        .agg(
            transport_links=("transport_distance_m", "size"),
            cross_station_links=("cross_station", "sum"),
            total_distance_m=("transport_distance_m", "sum"),
        )
        .reset_index()
    )
    summary["station_count"] = summary["layout"].map(
        {"baseline": len(baseline), "rpw_improved": len(improved)}
    )
    return summary, flow


def plot_layout_flow(flow: pd.DataFrame, output_path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    for axis, layout in zip(axes, ["baseline", "rpw_improved"]):
        frame = flow[flow["layout"] == layout]
        axis.set_title(layout.replace("_", " ").title())
        axis.set_xlabel("Station")
        axis.grid(alpha=0.2)
        for _, row in frame.iterrows():
            axis.plot(
                [row["from_station"], row["to_station"]],
                [0, 1],
                color="#2c7fb8" if row["cross_station"] else "#999999",
                alpha=0.55,
                marker="o",
                markersize=3,
            )
        axis.set_yticks([])
    fig.suptitle("Predecessor material-flow links by layout")
    fig.tight_layout()
    fig.savefig(output_path, dpi=180)
    plt.close(fig)


def kanban_calculation(
    scenario: Scenario,
    container_capacity: int = 12,
    replenishment_lead_time_min: float = 45.0,
    safety_factor: float = 0.20,
) -> pd.DataFrame:
    demand_rate = scenario.demand_per_shift / scenario.available_time_min
    demand_during_lead = demand_rate * replenishment_lead_time_min
    kanban_count = math.ceil(demand_during_lead * (1 + safety_factor) / container_capacity)
    return pd.DataFrame(
        [
            {
                "demand_per_shift": scenario.demand_per_shift,
                "available_time_min": scenario.available_time_min,
                "demand_rate_per_min": round(demand_rate, 5),
                "lead_time_min": replenishment_lead_time_min,
                "container_capacity": container_capacity,
                "safety_factor": safety_factor,
                "required_kanban_count": max(1, kanban_count),
                "data_source": "illustrative pull-system assumption",
            }
        ]
    )


def smed_improvement_table() -> pd.DataFrame:
    rows = [
        ("模具/工装准备", "内部", "停机后取工具并寻找夹具", "外部", "停机前完成工装预热、齐套检查和定位小车准备", 12.0, 0.0),
        ("定位与夹紧", "内部", "逐颗螺栓调整和紧固", "内部改善", "采用快速夹具、定位销和并行夹紧", 18.0, 9.0),
        ("首件确认", "内部", "停机后填写纸质检验记录", "外部+并行", "检验标准预置、扫码调阅SOP，检验与复位并行", 7.0, 4.0),
    ]
    frame = pd.DataFrame(
        rows,
        columns=[
            "activity",
            "before_type",
            "before_method",
            "after_type",
            "after_method",
            "before_time_min",
            "after_time_min",
        ],
    )
    before_total = float(frame["before_time_min"].sum())
    after_total = float(frame["after_time_min"].sum())
    frame["saving_min"] = frame["before_time_min"] - frame["after_time_min"]
    frame.loc[len(frame)] = [
        "合计", "", "", "", "", before_total, after_total, before_total - after_total
    ]
    return frame


def apply_ecrs_time_savings(
    scenario: Scenario,
    ecrs_actions: pd.DataFrame,
) -> tuple[Scenario, pd.DataFrame]:
    """Apply ECRS hypothesis savings to task times for simulation validation.

    The savings are explicit improvement assumptions, not measured results.
    Returning a modified scenario lets the simulator test whether those
    assumptions improve WIP, lead time and service under variability.
    """

    savings = {
        str(row.task_id): float(row.estimated_time_saving_rate)
        for row in ecrs_actions.itertuples()
    }
    changed_rows: list[dict[str, object]] = []
    new_tasks = []
    for task in scenario.tasks:
        rate = savings.get(task.task_id, 0.0)
        old_time = float(task.time_min)
        new_time = max(0.1, old_time * (1.0 - rate))
        new_tasks.append(replace(task, time_min=new_time))
        if rate > 0:
            changed_rows.append(
                {
                    "task_id": task.task_id,
                    "original_time_min": round(old_time, 4),
                    "assumed_saving_rate": rate,
                    "simulation_time_min": round(new_time, 4),
                    "status": "simulation_hypothesis_not_shop_floor_result",
                }
            )
    updated = replace(
        scenario,
        tasks=tuple(new_tasks),
        name=f"{scenario.name} with ECRS time assumptions",
    )
    return updated, pd.DataFrame(changed_rows)


def layout_coordinate_table(station_count: int, pitch_m: float = 2.0) -> pd.DataFrame:
    """Return a simple one-dimensional aisle-side layout coordinate template."""

    return pd.DataFrame(
        [
            {
                "station": index + 1,
                "x_m": index * pitch_m,
                "y_m": 0.0,
                "aisle_side": "main_flow",
                "coordinate_source": "synthetic_linear_layout_template",
            }
            for index in range(station_count)
        ]
    )


def standard_work_load_table(
    scenario: Scenario,
    standard_times: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate standard time by RPW station for a standard-work balance sheet."""

    stations = balance_by_rpw(scenario)
    std_by_task = dict(
        zip(standard_times["task_id"].astype(str), standard_times["standard_time_min"])
    )
    takt = scenario.available_time_min / max(scenario.demand_per_shift, 1)
    rows = []
    for index, station in enumerate(stations, start=1):
        standard_time = sum(float(std_by_task.get(task_id, 0.0)) for task_id in station.task_ids)
        rows.append(
            {
                "station": index,
                "tasks": ";".join(station.task_ids),
                "task_count": len(station.task_ids),
                "standard_work_min": round(standard_time, 4),
                "takt_time_min": round(takt, 4),
                "utilization_vs_takt": round(standard_time / takt, 4),
            }
        )
    return pd.DataFrame(rows)


def time_study_template() -> pd.DataFrame:
    """Return an import template for real time-study observations."""

    return pd.DataFrame(
        columns=[
            "task_id",
            "observation_id",
            "observed_time_min",
            "rating_factor",
            "allowance_rate",
            "operator_id",
            "date",
            "shift",
        ]
    )


def write_v2_outputs(scenario: Scenario, output_dir: Path) -> dict[str, pd.DataFrame]:
    output_dir.mkdir(parents=True, exist_ok=True)
    tables: dict[str, pd.DataFrame] = {}

    time_study = time_study_table(scenario)
    time_study.to_csv(output_dir / "time_study.csv", index=False, encoding="utf-8-sig")
    tables["time_study"] = time_study

    ecrs = ecrs_action_table(scenario, time_study)
    ecrs.to_csv(output_dir / "ecrs_actions.csv", index=False, encoding="utf-8-sig")
    tables["ecrs"] = ecrs

    layout_summary, flow = layout_logistics_analysis(scenario)
    layout_summary.to_csv(output_dir / "layout_logistics_summary.csv", index=False, encoding="utf-8-sig")
    flow.to_csv(output_dir / "layout_flow_edges.csv", index=False, encoding="utf-8-sig")
    plot_layout_flow(flow, output_dir / "layout_material_flow.png")
    tables["layout_summary"] = layout_summary

    kanban = kanban_calculation(scenario)
    kanban.to_csv(output_dir / "kanban_calculation.csv", index=False, encoding="utf-8-sig")
    tables["kanban"] = kanban

    smed = smed_improvement_table()
    smed.to_csv(output_dir / "smed_improvement.csv", index=False, encoding="utf-8-sig")
    tables["smed"] = smed

    return tables
