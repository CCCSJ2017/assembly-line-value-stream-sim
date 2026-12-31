from __future__ import annotations

import pandas as pd

from assembly_line_sim.balance import balance_by_rpw
from assembly_line_sim.data import build_scenario
from assembly_line_sim.v2_ie import ecrs_action_table, time_study_table
from assembly_line_sim.v2_2 import (
    coordinate_flow_analysis,
    ecrs_sensitivity_actions,
    summarize_imported_time_study,
    validate_time_study_frame,
)


def test_imported_time_study_validation_and_summary() -> None:
    frame = pd.DataFrame(
        {
            "task_id": ["T1", "T1"],
            "observation_id": ["O1", "O2"],
            "observed_time_min": [1.0, 1.1],
            "rating_factor": [1.0, 1.02],
            "allowance_rate": [0.1, 0.1],
        }
    )
    assert validate_time_study_frame(frame) == []
    summary = summarize_imported_time_study(frame)
    assert summary.loc[0, "samples"] == 2
    assert summary.loc[0, "standard_time_min"] > summary.loc[0, "normal_time_min"]

    bad = frame.copy()
    bad.loc[0, "observed_time_min"] = -1
    assert validate_time_study_frame(bad)


def test_coordinate_flow_uses_xy_distance() -> None:
    scenario = build_scenario(seed=2026)
    stations = balance_by_rpw(scenario)
    coordinates = pd.DataFrame(
        {
            "station": range(1, len(stations) + 1),
            "x_m": [i * 3.0 for i in range(len(stations))],
            "y_m": [0.0] * len(stations),
        }
    )
    summary, edges = coordinate_flow_analysis(
        scenario,
        coordinates,
        [list(station.task_ids) for station in stations],
    )
    assert not edges.empty
    assert (edges["distance_m"] >= 0).all()
    assert summary.loc[0, "weighted_distance_m_per_shift"] > 0


def test_ecrs_sensitivity_is_bounded() -> None:
    scenario = build_scenario(seed=2026)
    actions = ecrs_action_table(scenario, time_study_table(scenario))
    sensitivity = ecrs_sensitivity_actions(actions)
    assert set(sensitivity["scenario"]) == {"conservative", "base", "aggressive"}
    assert sensitivity["estimated_time_saving_rate"].max() <= 0.20
