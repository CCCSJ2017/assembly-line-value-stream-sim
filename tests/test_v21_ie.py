from assembly_line_sim.data import build_scenario
from assembly_line_sim.v2_ie import (
    apply_ecrs_time_savings,
    ecrs_action_table,
    layout_coordinate_table,
    standard_work_load_table,
    time_study_table,
)


def test_ecrs_savings_change_task_times():
    scenario = build_scenario(seed=2026)
    actions = ecrs_action_table(scenario)
    updated, changes = apply_ecrs_time_savings(scenario, actions)
    assert len(changes) == len(actions)
    assert len(updated.tasks) == len(scenario.tasks)
    original = {task.task_id: task.time_min for task in scenario.tasks}
    for task in updated.tasks:
        assert task.time_min <= original[task.task_id]


def test_standard_work_and_coordinates():
    scenario = build_scenario(seed=2026)
    times = time_study_table(scenario)
    load = standard_work_load_table(scenario, times)
    coords = layout_coordinate_table(len(load))
    assert load["standard_work_min"].sum() > 0
    assert len(coords) == len(load)
    assert coords["x_m"].is_monotonic_increasing
