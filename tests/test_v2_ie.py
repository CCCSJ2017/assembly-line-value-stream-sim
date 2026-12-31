from assembly_line_sim.data import build_scenario
from assembly_line_sim.v2_ie import (
    ecrs_action_table,
    kanban_calculation,
    layout_logistics_analysis,
    smed_improvement_table,
    time_study_table,
)


def test_time_study_contains_standard_time_formula():
    scenario = build_scenario()
    table = time_study_table(scenario, samples_per_task=12)
    row = table.iloc[0]
    assert len(table) == len(scenario.tasks)
    assert row["standard_time_min"] > row["normal_time_min"]
    assert abs(row["allowance_rate"] - 0.10) < 1e-9


def test_ecrs_actions_are_auditable():
    scenario = build_scenario()
    table = ecrs_action_table(scenario)
    assert {"ecrs_type", "improvement_action", "estimated_time_saving_min"}.issubset(table.columns)
    assert (table["estimated_time_saving_min"] > 0).all()
    assert set(table["ecrs_type"]).issubset({"Eliminate", "Combine", "Rearrange", "Simplify"})


def test_layout_summary_and_flow():
    scenario = build_scenario()
    summary, flow = layout_logistics_analysis(scenario)
    assert set(summary["layout"]) == {"baseline", "rpw_improved"}
    assert flow["transport_distance_m"].min() >= 0
    improved = summary.loc[summary["layout"] == "rpw_improved", "total_distance_m"].iloc[0]
    baseline = summary.loc[summary["layout"] == "baseline", "total_distance_m"].iloc[0]
    assert improved <= baseline


def test_kanban_and_smed():
    scenario = build_scenario()
    kanban = kanban_calculation(scenario)
    assert kanban["required_kanban_count"].iloc[0] >= 1
    smed = smed_improvement_table()
    total = smed[smed["activity"] == "合计"].iloc[0]
    assert total["after_time_min"] < total["before_time_min"]
