from pathlib import Path

import numpy as np
import pytest

from assembly_line_sim.balance import (
    balance_by_rpw,
    optimize_station_partition,
    positional_weights,
    stations_from_assignment,
    validate_assignment,
)
from assembly_line_sim.data import (
    baseline_assignment,
    build_scenario,
    build_scenario_from_config,
)
from assembly_line_sim.report import run_analysis
from assembly_line_sim.simulation import simulate_line, simulation_metrics


def _intra_station_precedence_violations(scenario, stations):
    task_position = {
        task_id: position
        for station in stations
        for position, task_id in enumerate(station.task_ids)
    }
    task_station = {
        task_id: station.station_id
        for station in stations
        for task_id in station.task_ids
    }
    violations = []
    for task in scenario.tasks:
        for predecessor in task.predecessors:
            if (
                task_station[predecessor] == task_station[task.task_id]
                and task_position[predecessor] > task_position[task.task_id]
            ):
                violations.append((predecessor, task.task_id))
    return violations


def test_scenario_and_takt_time() -> None:
    scenario = build_scenario()
    assert len(scenario.tasks) == 20
    assert scenario.name == "Mixed-model actuator assembly line"
    assert round(scenario.takt_time_min, 3) == 9.375
    assert scenario.total_time_min == pytest.approx(30.1, abs=1e-9)
    assert {variant.variant_id for variant in scenario.variants} == {"STD", "EXP"}
    assert scenario.worst_case_total_time_min > scenario.total_time_min


def test_scenario_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="demand_per_shift"):
        build_scenario(demand_per_shift=0)
    with pytest.raises(ValueError, match="available_time_min"):
        build_scenario(available_time_min=0)
    with pytest.raises(ValueError, match="Unknown scenario"):
        build_scenario_from_config({"unsupported": 1})
    configured = build_scenario_from_config(
        {
            "seed": 7,
            "demand_per_shift": 40,
            "export_time_multiplier": 1.10,
            "task_time_overrides": {"T06": 3.0},
        }
    )
    assert configured.demand_per_shift == 40
    assert configured.task_time_min("T06", "EXP") == pytest.approx(3.3)


def test_baseline_is_complete_and_precedence_feasible() -> None:
    scenario = build_scenario()
    stations = stations_from_assignment(scenario, baseline_assignment(scenario))
    messages = validate_assignment(scenario, stations, scenario.takt_time_min)
    assert any("exceeds cycle time" in message for message in messages)
    assert not _intra_station_precedence_violations(scenario, stations)


def test_rpw_assignment_is_valid_and_reaches_work_content_lower_bound() -> None:
    scenario = build_scenario()
    baseline = stations_from_assignment(scenario, baseline_assignment(scenario))
    improved = balance_by_rpw(scenario)
    assert validate_assignment(scenario, improved, scenario.takt_time_min) == []
    assert not _intra_station_precedence_violations(scenario, improved)
    assert len(improved) < len(baseline)
    assert len(improved) == int(np.ceil(scenario.worst_case_total_time_min / scenario.takt_time_min))
    weights = positional_weights(scenario)
    np.testing.assert_allclose(weights["T01"], scenario.worst_case_total_time_min)
    assert sum(weights.values()) > 0


def test_sequence_partition_benchmark_and_robust_layout() -> None:
    scenario = build_scenario()
    improved = balance_by_rpw(scenario)
    optimized = optimize_station_partition(scenario, improved, 4)
    robust = optimize_station_partition(scenario, optimized, 5)
    assert len(optimized) == 4
    assert len(robust) == 5
    assert validate_assignment(scenario, optimized, scenario.takt_time_min) == []
    assert validate_assignment(scenario, robust, scenario.takt_time_min) == []
    assert max(station.load_min for station in robust) <= scenario.takt_time_min


def test_validator_catches_intra_station_order_error() -> None:
    scenario = build_scenario()
    stations = stations_from_assignment(scenario, baseline_assignment(scenario))
    invalid = list(stations)
    station = invalid[3]
    invalid[3] = type(station)(
        station.station_id,
        tuple(reversed(station.task_ids)),
        station.load_min,
    )
    messages = validate_assignment(scenario, invalid, scenario.takt_time_min)
    assert any("Intra-station precedence violation" in message for message in messages)


def test_simulator_rejects_invalid_station_order() -> None:
    scenario = build_scenario()
    stations = stations_from_assignment(scenario, baseline_assignment(scenario))
    invalid = list(stations)
    station = invalid[3]
    invalid[3] = type(station)(
        station.station_id,
        tuple(reversed(station.task_ids)),
        station.load_min,
    )
    try:
        simulate_line(scenario, invalid, "invalid", seed=1)
    except ValueError as error:
        assert "Invalid station precedence" in str(error)
    else:
        raise AssertionError("simulate_line accepted an invalid station order")


def test_zero_variability_is_deterministic() -> None:
    scenario = build_scenario()
    stations = balance_by_rpw(scenario)
    first = simulate_line(
        scenario,
        stations,
        "RPW improved",
        seed=1,
        process_variability=0.0,
        rework_probability=0.0,
        buffer_capacity=None,
    )
    second = simulate_line(
        scenario,
        stations,
        "RPW improved",
        seed=2,
        process_variability=0.0,
        rework_probability=0.0,
        buffer_capacity=None,
    )
    assert first.jobs[0].finish_time == second.jobs[0].finish_time


def test_task_level_rework_is_bounded_and_buffers_complete() -> None:
    scenario = build_scenario()
    stations = balance_by_rpw(scenario)
    result = simulate_line(
        scenario,
        stations,
        "RPW improved",
        seed=123,
        process_variability=0.0,
        rework_probability=1.0,
        buffer_capacity=1,
        max_rework_attempts=1,
    )
    assert len(result.completed_jobs) == scenario.demand_per_shift
    assert result.rework_events <= scenario.demand_per_shift * len(scenario.tasks)
    assert all(job.rework_count <= len(scenario.tasks) for job in result.completed_jobs)
    metrics = simulation_metrics(scenario, stations, result)
    assert 0 <= metrics["throughput_per_shift"] <= scenario.demand_per_shift
    assert metrics["average_wip"] >= 0


def test_warmup_defines_one_analysis_cohort() -> None:
    scenario = build_scenario()
    stations = balance_by_rpw(scenario)
    result = simulate_line(
        scenario,
        stations,
        "RPW improved",
        seed=2026,
        warmup_shifts=1,
    )
    assert len(result.jobs) == scenario.demand_per_shift * 2
    assert len(result.analysis_jobs) == scenario.demand_per_shift
    assert sum(job.variant_id == "STD" for job in result.analysis_jobs) == 34
    assert sum(job.variant_id == "EXP" for job in result.analysis_jobs) == 14
    metrics = simulation_metrics(scenario, stations, result)
    assert metrics["analysis_job_count"] == scenario.demand_per_shift
    assert metrics["warmup_shifts"] == 1


def test_end_to_end_outputs(tmp_path: Path) -> None:
    result = run_analysis(
        build_scenario(),
        tmp_path / "outputs",
        seed=2026,
        replications=4,
        warmup_shifts=1,
    )
    assert result["after"]["analysis_completed_jobs"] == 48
    assert result["robust"]["station_count"] == 5
    assert result["after"]["demand_service_level"] <= 1
    assert (tmp_path / "outputs" / "report.md").exists()
    assert (tmp_path / "outputs" / "metrics_comparison.csv").exists()
    assert (tmp_path / "outputs" / "variant_mix.csv").exists()
    assert (tmp_path / "outputs" / "station_assignments_robust.csv").exists()
    assert (tmp_path / "outputs" / "economic_comparison.csv").exists()
    assert (tmp_path / "outputs" / "paired_replication_summary.csv").exists()
    assert (tmp_path / "outputs" / "figures" / "value_stream_map.png").exists()

