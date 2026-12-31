"""v2.2 IE data import, physical-distance and sensitivity extensions."""

from __future__ import annotations

import math

import pandas as pd

from .balance import balance_by_rpw
from .data import Scenario


TIME_STUDY_REQUIRED_COLUMNS = [
    "task_id",
    "observation_id",
    "observed_time_min",
    "rating_factor",
    "allowance_rate",
]


def validate_time_study_frame(frame: pd.DataFrame) -> list[str]:
    errors: list[str] = []
    missing = [c for c in TIME_STUDY_REQUIRED_COLUMNS if c not in frame.columns]
    if missing:
        return [f"missing columns: {', '.join(missing)}"]
    if frame.empty:
        errors.append("time study table is empty")
    if frame["observation_id"].duplicated().any():
        errors.append("observation_id must be unique")
    numeric_rules = {
        "observed_time_min": (0.0, 1e6),
        "rating_factor": (0.5, 1.5),
        "allowance_rate": (0.0, 1.0),
    }
    for column, (lower, upper) in numeric_rules.items():
        values = pd.to_numeric(frame[column], errors="coerce")
        if values.isna().any():
            errors.append(f"{column} contains non-numeric or missing values")
        elif (values < lower).any() or (values > upper).any():
            errors.append(f"{column} contains values outside [{lower}, {upper}]")
    return errors


def summarize_imported_time_study(frame: pd.DataFrame) -> pd.DataFrame:
    """Calculate rated normal time, allowance and IQR outlier flags."""

    errors = validate_time_study_frame(frame)
    if errors:
        raise ValueError("; ".join(errors))
    data = frame.copy()
    for column in ("observed_time_min", "rating_factor", "allowance_rate"):
        data[column] = pd.to_numeric(data[column])
    data["normal_time_min"] = data["observed_time_min"] * data["rating_factor"]
    grouped = data.groupby("task_id")["observed_time_min"]
    q1 = grouped.transform(lambda s: s.quantile(0.25))
    q3 = grouped.transform(lambda s: s.quantile(0.75))
    iqr = q3 - q1
    lower = q1 - 1.5 * iqr
    upper = q3 + 1.5 * iqr
    data["iqr_outlier"] = (data["observed_time_min"] < lower) | (
        data["observed_time_min"] > upper
    )
    rows = []
    for task_id, group in data.groupby("task_id", sort=True):
        valid = group[~group["iqr_outlier"]]
        if valid.empty:
            valid = group
        normal_mean = float(valid["normal_time_min"].mean())
        allowance = float(valid["allowance_rate"].median())
        rows.append(
            {
                "task_id": task_id,
                "samples": int(len(group)),
                "excluded_iqr_outliers": int(group["iqr_outlier"].sum()),
                "observed_mean_min": float(valid["observed_time_min"].mean()),
                "normal_time_min": normal_mean,
                "allowance_rate": allowance,
                "standard_time_min": normal_mean * (1 + allowance),
                "sample_std_min": float(valid["observed_time_min"].std(ddof=1))
                if len(valid) > 1
                else 0.0,
                "data_source": "imported time-study records",
            }
        )
    return pd.DataFrame(rows)


def coordinate_flow_analysis(
    scenario: Scenario,
    coordinates: pd.DataFrame,
    assignment: list[list[str]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute predecessor flow distances using explicit x/y coordinates."""

    if assignment is None:
        assignment = [list(station.task_ids) for station in balance_by_rpw(scenario)]
    required = {"station", "x_m", "y_m"}
    missing = required - set(coordinates.columns)
    if missing:
        raise ValueError(f"coordinates missing columns: {sorted(missing)}")
    coord = coordinates.copy()
    coord["station"] = pd.to_numeric(coord["station"], errors="coerce").astype(int)
    coord = coord.set_index("station")
    station_of = {
        task_id: station
        for station, task_ids in enumerate(assignment, start=1)
        for task_id in task_ids
    }
    flow_rows = []
    demand_weight = float(scenario.demand_per_shift)
    for task in scenario.tasks:
        for predecessor in task.predecessors:
            from_station = station_of[predecessor]
            to_station = station_of[task.task_id]
            if from_station not in coord.index or to_station not in coord.index:
                continue
            start = coord.loc[from_station]
            end = coord.loc[to_station]
            distance = abs(float(end["x_m"]) - float(start["x_m"])) + abs(
                float(end["y_m"]) - float(start["y_m"])
            )
            flow_rows.append(
                {
                    "from_task": predecessor,
                    "to_task": task.task_id,
                    "from_station": from_station,
                    "to_station": to_station,
                    "distance_m": distance,
                    "flow_weight_units_per_shift": demand_weight,
                    "weighted_distance_m_per_shift": distance * demand_weight,
                    "cross_station": from_station != to_station,
                }
            )
    flow = pd.DataFrame(flow_rows)
    if flow.empty:
        summary = pd.DataFrame(
            columns=[
                "flow_links",
                "cross_station_links",
                "total_distance_m",
                "weighted_distance_m_per_shift",
            ]
        )
    else:
        summary = pd.DataFrame(
            [
                {
                    "flow_links": int(len(flow)),
                    "cross_station_links": int(flow["cross_station"].sum()),
                    "total_distance_m": float(flow["distance_m"].sum()),
                    "weighted_distance_m_per_shift": float(
                        flow["weighted_distance_m_per_shift"].sum()
                    ),
                }
            ]
        )
    return summary, flow


def ecrs_sensitivity_actions(
    ecrs_actions: pd.DataFrame,
    factors: tuple[float, ...] = (0.5, 1.0, 1.5),
    max_rate: float = 0.20,
) -> pd.DataFrame:
    """Create conservative/base/aggressive ECRS saving assumptions."""

    rows = []
    for row in ecrs_actions.itertuples():
        base_rate = float(row.estimated_time_saving_rate)
        for factor in factors:
            rate = min(max_rate, base_rate * factor)
            rows.append(
                {
                    "scenario": {0.5: "conservative", 1.0: "base", 1.5: "aggressive"}.get(
                        factor, f"factor_{factor}"
                    ),
                    "factor": factor,
                    "action_id": row.action_id,
                    "task_id": row.task_id,
                    "estimated_time_saving_rate": rate,
                    "estimated_time_saving_min": float(row.estimated_time_saving_min)
                    * (rate / base_rate)
                    if base_rate > 0
                    else 0.0,
                    "status": "sensitivity_assumption_not_measured_result",
                }
            )
    return pd.DataFrame(rows)
