from __future__ import annotations

import importlib.metadata
import json
import math
import platform
from dataclasses import replace
from numbers import Real
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .balance import (
    assignment_records,
    balance_by_rpw,
    optimize_station_partition,
    stations_from_assignment,
    validate_assignment,
)
from .data import Scenario, baseline_assignment, task_records
from .economics import EconomicAssumptions, labor_economic_rows
from .simulation import simulate_line, simulation_metrics
from .vsm import compare_metrics, theoretical_metrics


PROCESS_VARIABILITY = 0.08
REWORK_PROBABILITY = 0.004
BUFFER_CAPACITY = 2
MAX_REWORK_ATTEMPTS = 1
WARMUP_SHIFTS = 1
ROBUST_EXTRA_STATIONS = 1


def _ensure_output_dirs(output_dir: Path) -> Path:
    figures = output_dir / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    return figures


def _write_csvs(
    output_dir: Path,
    scenario: Scenario,
    baseline,
    improved,
    robust,
    metrics: list[dict[str, Any]],
    replication_summary: list[dict[str, Any]],
    paired_summary: list[dict[str, Any]],
    sensitivity_rows: list[dict[str, Any]],
    economic_rows: list[dict[str, Any]],
    benchmark_rows: list[dict[str, Any]],
) -> None:
    pd.DataFrame(task_records(scenario)).to_csv(
        output_dir / "task_master.csv",
        index=False,
    )
    pd.DataFrame(
        [
            {
                "variant_id": variant.variant_id,
                "variant_name": variant.name,
                "share": variant.share,
                "time_multiplier": variant.time_multiplier,
            }
            for variant in scenario.variants
        ]
    ).to_csv(output_dir / "variant_mix.csv", index=False)
    for name, stations in (
        ("baseline", baseline),
        ("improved", improved),
        ("robust", robust),
    ):
        pd.DataFrame(
            assignment_records(scenario, stations, scenario.takt_time_min)
        ).to_csv(
            output_dir / f"station_assignments_{name}.csv",
            index=False,
        )
    pd.DataFrame(metrics).to_csv(output_dir / "metrics_comparison.csv", index=False)
    pd.DataFrame(replication_summary).to_csv(
        output_dir / "replication_summary.csv",
        index=False,
    )
    pd.DataFrame(paired_summary).to_csv(
        output_dir / "paired_replication_summary.csv",
        index=False,
    )
    pd.DataFrame(sensitivity_rows).to_csv(
        output_dir / "sensitivity_analysis.csv",
        index=False,
    )
    pd.DataFrame(economic_rows).to_csv(
        output_dir / "economic_comparison.csv",
        index=False,
    )
    pd.DataFrame(benchmark_rows).to_csv(
        output_dir / "optimization_benchmark.csv",
        index=False,
    )


def _plot_station_loads(
    output_dir: Path,
    scenario: Scenario,
    baseline,
    improved,
    robust,
) -> None:
    fig, ax = plt.subplots(figsize=(11, 5.8))
    layouts = [
        ("Baseline", baseline, "#b85c5c", -0.25),
        ("RPW improved", improved, "#2c7fb8", 0.0),
        ("Robust extra station", robust, "#5a9d6f", 0.25),
    ]
    for label, stations, color, offset in layouts:
        loads = [station.load_min for station in stations]
        x = np.arange(len(loads)) + offset
        ax.bar(x, loads, 0.24, label=label, color=color)
    ax.axhline(
        scenario.takt_time_min,
        color="#333333",
        linestyle="--",
        linewidth=1.5,
        label="Takt time",
    )
    ax.set_title("Station workload versus takt time")
    ax.set_ylabel("Station load (min/unit)")
    ax.set_xlabel("Station index")
    ax.set_xticks(range(max(len(baseline), len(improved), len(robust))))
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "station_loads.png", dpi=180)
    plt.close(fig)


def _plot_kpi_comparison(
    output_dir: Path,
    before: dict[str, Any],
    after: dict[str, Any],
    robust: dict[str, Any],
) -> None:
    metrics = [
        ("Balance efficiency", "line_balance_efficiency", 100),
        ("Average WIP in window", "average_wip", 1),
        ("Average lead time", "average_lead_time_min", 1),
        ("Completed in shift", "throughput_per_shift", 1),
        ("Demand service level", "demand_service_level", 100),
        ("Value-added flow efficiency", "value_added_flow_efficiency", 100),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(14, 7.5))
    labels = ["Baseline", "RPW", "Robust"]
    colors = ["#b85c5c", "#2c7fb8", "#5a9d6f"]
    for axis, (title, key, multiplier) in zip(axes.flat, metrics):
        values = [
            float(before[key]) * multiplier,
            float(after[key]) * multiplier,
            float(robust[key]) * multiplier,
        ]
        bars = axis.bar(labels, values, color=colors)
        axis.set_title(title)
        axis.grid(axis="y", alpha=0.25)
        for bar, value in zip(bars, values):
            axis.text(
                bar.get_x() + bar.get_width() / 2,
                value,
                f"{value:.2f}",
                ha="center",
                va="bottom",
            )
    fig.suptitle("Baseline, RPW, and robustness comparison")
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "kpi_comparison.png", dpi=180)
    plt.close(fig)


def _plot_task_times(output_dir: Path, scenario: Scenario) -> None:
    tasks = list(scenario.tasks)
    fig, ax = plt.subplots(figsize=(9, 8))
    names = [f"{task.task_id} {task.name}" for task in tasks]
    values = [task.time_min for task in tasks]
    colors = ["#2c7fb8" if task.value_added else "#f0a35b" for task in tasks]
    ax.barh(names[::-1], values[::-1], color=colors[::-1])
    ax.set_title("Standard task time by operation")
    ax.set_xlabel("Time (min/unit)")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "task_times.png", dpi=180)
    plt.close(fig)


def _plot_vsm(
    output_dir: Path,
    scenario: Scenario,
    layouts: list[tuple[str, list]],
    buffer_capacity: int | None,
) -> None:
    fig, axes = plt.subplots(len(layouts), 1, figsize=(14, 3.0 * len(layouts)))
    axes = np.atleast_1d(axes)
    for ax, (title, stations) in zip(axes, layouts):
        ax.axis("off")
        ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
        box_left = 0.08
        box_right = 0.88
        box_width = min(0.15, 0.68 / len(stations))
        x_positions = np.linspace(box_left, box_right - box_width, len(stations))
        for i, (x, station) in enumerate(zip(x_positions, stations), start=1):
            rect = plt.Rectangle(
                (x, 0.28),
                box_width,
                0.42,
                facecolor="#dceaf4",
                edgecolor="#2c7fb8",
                linewidth=1.4,
            )
            ax.add_patch(rect)
            ax.text(
                x + box_width / 2,
                0.57,
                f"S{i}",
                ha="center",
                va="center",
                fontweight="bold",
            )
            task_label = "\n".join(station.task_ids[:4])
            if len(station.task_ids) > 4:
                task_label += "\n..."
            ax.text(
                x + box_width / 2,
                0.39,
                task_label,
                ha="center",
                va="center",
                fontsize=8,
            )
            ax.text(
                x + box_width / 2,
                0.21,
                f"{station.load_min:.1f} min",
                ha="center",
                va="center",
                fontsize=8,
            )
            if i < len(stations):
                ax.annotate(
                    "",
                    xy=(x + box_width + 0.018, 0.49),
                    xytext=(x + box_width, 0.49),
                    arrowprops={"arrowstyle": "->", "color": "#444"},
                )
        ax.text(0.01, 0.49, "Input", ha="left", va="center", fontsize=9)
        ax.text(0.95, 0.49, "Output", ha="left", va="center", fontsize=9)
        capacity_text = (
            str(buffer_capacity) if buffer_capacity is not None else "unlimited"
        )
        ax.text(
            0.01,
            0.06,
            f"Takt {scenario.takt_time_min:.3f} min/unit | "
            f"buffer capacity {capacity_text}",
            fontsize=8,
        )
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "value_stream_map.png", dpi=180)
    plt.close(fig)


def _plot_sensitivity(output_dir: Path, sensitivity_rows: list[dict[str, Any]]) -> None:
    frame = pd.DataFrame(sensitivity_rows)
    if frame.empty:
        return
    fig, ax = plt.subplots(figsize=(8.5, 5))
    ax.plot(
        frame["demand_per_shift"],
        frame["station_count"],
        marker="o",
        color="#2c7fb8",
        label="Stations",
    )
    ax.set_xlabel("Demand per shift")
    ax.set_ylabel("RPW station count")
    ax.set_title("Capacity sensitivity of the improved layout")
    ax.grid(alpha=0.25)
    ax2 = ax.twinx()
    ax2.plot(
        frame["demand_per_shift"],
        frame["demand_service_level"],
        marker="s",
        color="#b85c5c",
        label="Demand service level",
    )
    ax2.set_ylabel("Demand service level")
    ax2.set_ylim(0, 1.05)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "capacity_sensitivity.png", dpi=180)
    plt.close(fig)


def _replicate_metrics(
    scenario: Scenario,
    stations,
    layout_name: str,
    seed: int,
    replications: int,
    buffer_capacity: int | None,
    warmup_shifts: int,
    process_variability: float,
    rework_probability: float,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    for replication in range(replications):
        run_seed = seed + replication
        simulation = simulate_line(
            scenario,
            stations,
            layout_name,
            seed=run_seed,
            process_variability=process_variability,
            rework_probability=rework_probability,
            buffer_capacity=buffer_capacity,
            max_rework_attempts=MAX_REWORK_ATTEMPTS,
            warmup_shifts=warmup_shifts,
        )
        row = simulation_metrics(scenario, stations, simulation)
        row["replication"] = replication + 1
        row["seed"] = run_seed
        rows.append(row)
    frame = pd.DataFrame(rows)
    means = {
        key: float(frame[key].mean())
        for key in frame.columns
        if key not in {"layout", "replication", "seed"}
        and pd.api.types.is_numeric_dtype(frame[key])
    }
    return means, rows


def _summarize_replications(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    frame = pd.DataFrame(rows)
    result: list[dict[str, Any]] = []
    value_columns = [
        column
        for column in frame.columns
        if column not in {"layout", "replication", "seed"}
    ]
    for (layout, metric), group in frame.melt(
        id_vars=["layout", "replication", "seed"],
        value_vars=value_columns,
        var_name="metric",
        value_name="value",
    ).groupby(["layout", "metric"]):
        values = pd.to_numeric(group["value"], errors="coerce").dropna()
        if values.empty:
            continue
        mean = float(values.mean())
        std = float(values.std(ddof=1)) if len(values) > 1 else 0.0
        ci_low, ci_high = _bootstrap_ci(values.to_numpy(dtype=float), seed=2026)
        result.append(
            {
                "layout": layout,
                "metric": metric,
                "replications": len(values),
                "mean": mean,
                "std": std,
                "ci95_low": ci_low,
                "ci95_high": ci_high,
                "ci_method": "percentile bootstrap",
            }
        )
    return result


def _summarize_paired_deltas(
    baseline_rows: list[dict[str, Any]],
    comparison_rows: list[dict[str, Any]],
    comparison_name: str,
) -> list[dict[str, Any]]:
    baseline = pd.DataFrame(baseline_rows).set_index("replication")
    comparison = pd.DataFrame(comparison_rows).set_index("replication")
    metrics = [
        column
        for column in baseline.columns
        if column not in {"layout", "seed"}
        and column in comparison.columns
        and pd.api.types.is_numeric_dtype(baseline[column])
    ]
    result: list[dict[str, Any]] = []
    for metric in metrics:
        deltas = pd.to_numeric(
            comparison[metric] - baseline[metric],
            errors="coerce",
        ).dropna()
        if deltas.empty:
            continue
        mean = float(deltas.mean())
        std = float(deltas.std(ddof=1)) if len(deltas) > 1 else 0.0
        ci_low, ci_high = _bootstrap_ci(
            deltas.to_numpy(dtype=float),
            seed=2027,
        )
        result.append(
            {
                "comparison": comparison_name,
                "metric": metric,
                "replications": len(deltas),
                "mean_comparison_minus_baseline": mean,
                "std": std,
                "ci95_low": ci_low,
                "ci95_high": ci_high,
                "ci_method": "percentile bootstrap",
            }
        )
    return result


def _bootstrap_ci(
    values: np.ndarray,
    seed: int,
    samples: int = 2000,
) -> tuple[float, float]:
    if len(values) <= 1:
        value = float(values[0]) if len(values) else math.nan
        return value, value
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(values), size=(samples, len(values)))
    estimates = values[indices].mean(axis=1)
    return float(np.quantile(estimates, 0.025)), float(np.quantile(estimates, 0.975))


def _write_report(
    output_dir: Path,
    scenario: Scenario,
    before: dict[str, Any],
    after: dict[str, Any],
    robust: dict[str, Any],
    comparison: dict[str, dict[str, float]],
    validation_before: list[str],
    validation_after: list[str],
    validation_robust: list[str],
    replications: int,
    warmup_shifts: int,
    buffer_capacity: int | None,
    economic_assumptions: EconomicAssumptions,
) -> None:
    def pct(value: float) -> str:
        return f"{value * 100:.1f}%"

    def direction(old: float, new: float, lower_is_better: bool = False) -> str:
        if not math.isfinite(float(old)) or not math.isfinite(float(new)) or old == 0:
            return "n/a"
        delta = (new - old) / old * 100
        if abs(delta) < 0.05:
            return "0.0%"
        if lower_is_better:
            adjective = "lower" if delta < 0 else "higher"
        else:
            adjective = "higher" if delta > 0 else "lower"
        return f"{abs(delta):.1f}% {adjective}"

    lines = [
        "# Assembly Line Flow, Balance, Capacity, and Simulation Report",
        "",
        f"Scenario: **{scenario.name}**  ",
        f"Product: **{scenario.product_name}**  ",
        f"Demand: **{scenario.demand_per_shift} units/{scenario.shift_name}**  ",
        f"Available time: **{scenario.available_time_min:.0f} min/shift**  ",
        f"Takt time: **{scenario.takt_time_min:.3f} min/unit**  ",
        "",
        "## Executive summary",
        "",
        f"The self-built mixed-model line has {len(scenario.tasks)} precedence-constrained tasks, {scenario.total_time_min:.1f} minutes of nominal work per unit, and {scenario.worst_case_total_time_min:.1f} minutes of worst-case work per unit. The RPW layout uses {after['station_count']} stations and the robustness layout uses {robust['station_count']} stations. The analysis uses a {warmup_shifts}-shift warm-up and {replications} paired replications.",
        "",
        f"The RPW layout completes **{after['throughput_per_shift']:.2f}** of {scenario.demand_per_shift} target units within the analysis shift. Its demand service level is **{pct(after['demand_service_level'])}**. The robust layout completes **{robust['throughput_per_shift']:.2f}** units with a demand service level of **{pct(robust['demand_service_level'])}**.",
        "",
        "## Baseline, RPW, and robustness comparison",
        "",
        "| KPI | Baseline | RPW improved | Robust extra station |",
        "|---|---:|---:|---:|",
        f"| Stations | {before['station_count']:.0f} | {after['station_count']:.0f} | {robust['station_count']:.0f} |",
        f"| Max station load | {before['max_station_load_min']:.2f} min | {after['max_station_load_min']:.2f} min | {robust['max_station_load_min']:.2f} min |",
        f"| Balance efficiency | {pct(before['line_balance_efficiency'])} | {pct(after['line_balance_efficiency'])} | {pct(robust['line_balance_efficiency'])} |",
        f"| Average WIP in analysis window | {before['average_wip']:.2f} | {after['average_wip']:.2f} | {robust['average_wip']:.2f} |",
        f"| Average lead time for analysis cohort | {before['average_lead_time_min']:.2f} min | {after['average_lead_time_min']:.2f} min | {robust['average_lead_time_min']:.2f} min |",
        f"| Completed within shift | {before['throughput_per_shift']:.2f} | {after['throughput_per_shift']:.2f} | {robust['throughput_per_shift']:.2f} |",
        f"| Demand service level | {pct(before['demand_service_level'])} | {pct(after['demand_service_level'])} | {pct(robust['demand_service_level'])} |",
        f"| Probability of meeting demand | {pct(before['demand_met'])} | {pct(after['demand_met'])} | {pct(robust['demand_met'])} |",
        f"| Average wait time | {before['average_wait_time_min']:.2f} min | {after['average_wait_time_min']:.2f} min | {robust['average_wait_time_min']:.2f} min |",
        f"| Value-added flow efficiency | {pct(before['value_added_flow_efficiency'])} | {pct(after['value_added_flow_efficiency'])} | {pct(robust['value_added_flow_efficiency'])} |",
        f"| First-pass yield | {pct(before['first_pass_yield'])} | {pct(after['first_pass_yield'])} | {pct(robust['first_pass_yield'])} |",
        "",
        "The RPW change from the baseline reports average lead time "
        f"{direction(before['average_lead_time_min'], after['average_lead_time_min'], True)} "
        "and WIP "
        f"{direction(before['average_wip'], after['average_wip'], True)}.",
        "",
        "## Capacity interpretation",
        "",
        f"The worst-case work-content lower bound is **{math.ceil(scenario.worst_case_total_time_min / scenario.takt_time_min)} stations**. The RPW layout reaches this count and the stochastic simulation completes **{after['throughput_per_shift']:.2f}/{scenario.demand_per_shift}** units within the analysis shift. The extra-station layout is included to show the trade-off between labor capacity and demand attainment.",
        "",
        "## Flow interpretation",
        "",
        f"Nominal standard processing time is **{scenario.total_time_min:.1f} min/unit** and worst-case processing time is **{scenario.worst_case_total_time_min:.1f} min/unit**. Worst-case value-added work accounts for **{before['value_added_time_min']:.1f} min/unit**, while support work accounts for **{before['support_time_min']:.1f} min/unit**.",
        "",
        "The value-added flow efficiency uses value-added standard work divided by the average lead time of the analysis cohort. Total-processing flow efficiency is reported separately in the CSV outputs.",
        "",
        "## Simulation assumptions",
        "",
        "- One operator works at each station.",
        f"- The simulation warms up for {warmup_shifts} shift before collecting primary metrics.",
        "- Jobs are released at the customer takt interval.",
        "- Each task receives a log-normal service-time draw around its standard time.",
        "- A task may be reworked at most once. Rework consumes another task service time.",
        f"- Inter-station buffers hold at most {buffer_capacity} jobs. A completed job blocks its station until the downstream buffer has room.",
        "- Primary lead-time and processing-time metrics use the input analysis cohort. Throughput and service level use all jobs completed inside the analysis output window after warm-up.",
        "- The scenario is synthetic. All results are simulation outputs and should be labeled as such in a resume.",
        "",
        "## Illustrative economic assumptions",
        "",
        f"- Operator cost is USD {economic_assumptions.operator_cost_per_hour:.2f}/hour.",
        f"- The example uses {economic_assumptions.shifts_per_year} shifts per year.",
        "- These values are placeholders for demonstrating the calculation and are not factory financial results.",
        "",
        "## Validation",
        "",
        f"Baseline precedence validation: {validation_before or 'none'}  ",
        f"RPW validation: {validation_after or 'none'}  ",
        f"Robust layout validation: {validation_robust or 'none'}",
        "",
        "## Generated files",
        "",
        "- task_master.csv contains task times, precedence, value-added classification, and task families.",
        "- variant_mix.csv contains the synthetic product-mix assumptions.",
        "- station_assignments_baseline.csv, station_assignments_improved.csv, and station_assignments_robust.csv contain executable station sequences.",
        "- metrics_comparison.csv contains the baseline, RPW, and robust layout KPI table.",
        "- replication_summary.csv contains per-layout means and percentile-bootstrap confidence intervals.",
        "- paired_replication_summary.csv contains paired percentile-bootstrap confidence intervals for layout deltas.",
        "- sensitivity_analysis.csv contains demand sensitivity and service level.",
        "- economic_comparison.csv contains illustrative labor exposure by layout.",
        "- optimization_benchmark.csv compares the raw RPW sequence with the contiguous-partition dynamic program.",
        "- figures/station_loads.png compares all three layouts with takt time.",
        "- figures/value_stream_map.png shows all three line flows.",
        "- figures/kpi_comparison.png compares flow and capacity KPIs.",
        "- figures/task_times.png shows standard task time by operation.",
        "- figures/capacity_sensitivity.png shows station count and service level as demand changes.",
    ]
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _package_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": platform.python_version()}
    for package in ("numpy", "pandas", "matplotlib"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "unknown"
    return versions


def run_analysis(
    scenario: Scenario,
    output_dir: Path,
    seed: int,
    replications: int = 30,
    buffer_capacity: int | None = BUFFER_CAPACITY,
    warmup_shifts: int = WARMUP_SHIFTS,
    operator_cost_per_hour: float = 35.0,
    shifts_per_year: int = 250,
    process_variability: float = PROCESS_VARIABILITY,
    rework_probability: float = REWORK_PROBABILITY,
) -> dict[str, Any]:
    if replications < 2:
        raise ValueError("replications must be at least 2")
    if warmup_shifts < 0:
        raise ValueError("warmup_shifts must be non-negative")
    if process_variability < 0:
        raise ValueError("process_variability must be non-negative")
    if not 0 <= rework_probability <= 1:
        raise ValueError("rework_probability must be between 0 and 1")
    output_dir.mkdir(parents=True, exist_ok=True)
    _ensure_output_dirs(output_dir)

    baseline = stations_from_assignment(scenario, baseline_assignment(scenario))
    rpw_layout = balance_by_rpw(scenario)
    improved = optimize_station_partition(
        scenario,
        rpw_layout,
        len(rpw_layout),
    )
    robust = optimize_station_partition(
        scenario,
        improved,
        len(improved) + ROBUST_EXTRA_STATIONS,
    )
    validation_before = validate_assignment(scenario, baseline, scenario.takt_time_min)
    validation_after = validate_assignment(scenario, improved, scenario.takt_time_min)
    validation_robust = validate_assignment(scenario, robust, scenario.takt_time_min)
    if validation_after or validation_robust:
        raise ValueError(
            f"Improved layout validation failed: {validation_after or validation_robust}"
        )

    baseline_means, baseline_runs = _replicate_metrics(
        scenario,
        baseline,
        "Baseline",
        seed,
        replications,
        buffer_capacity,
        warmup_shifts,
        process_variability,
        rework_probability,
    )
    improved_means, improved_runs = _replicate_metrics(
        scenario,
        improved,
        "RPW improved",
        seed,
        replications,
        buffer_capacity,
        warmup_shifts,
        process_variability,
        rework_probability,
    )
    robust_means, robust_runs = _replicate_metrics(
        scenario,
        robust,
        "Robust extra station",
        seed,
        replications,
        buffer_capacity,
        warmup_shifts,
        process_variability,
        rework_probability,
    )

    def representative(stations, name):
        return simulate_line(
            scenario,
            stations,
            name,
            seed=seed,
            process_variability=process_variability,
            rework_probability=rework_probability,
            buffer_capacity=buffer_capacity,
            max_rework_attempts=MAX_REWORK_ATTEMPTS,
            warmup_shifts=warmup_shifts,
        )

    before = theoretical_metrics(scenario, baseline, representative(baseline, "Baseline"))
    after = theoretical_metrics(scenario, improved, representative(improved, "RPW improved"))
    robust_metrics = theoretical_metrics(
        scenario,
        robust,
        representative(robust, "Robust extra station"),
    )
    for key, value in baseline_means.items():
        if key in before:
            before[key] = value
    for key, value in improved_means.items():
        if key in after:
            after[key] = value
    for key, value in robust_means.items():
        if key in robust_metrics:
            robust_metrics[key] = value

    value_added_time = before["value_added_time_min"]
    for metrics in (before, after, robust_metrics):
        average_lead_time = metrics["average_lead_time_min"]
        average_lead_time_by_shift = metrics["average_lead_time_by_shift_min"]
        metrics["value_added_flow_efficiency"] = (
            value_added_time / average_lead_time
            if average_lead_time and average_lead_time > 0
            else math.nan
        )
        metrics["value_added_flow_efficiency_by_shift"] = (
            value_added_time / average_lead_time_by_shift
            if average_lead_time_by_shift and average_lead_time_by_shift > 0
            else math.nan
        )
    comparison = compare_metrics(before, after)

    replication_summary = _summarize_replications(
        baseline_runs + improved_runs + robust_runs
    )
    paired_summary = (
        _summarize_paired_deltas(baseline_runs, improved_runs, "RPW improved")
        + _summarize_paired_deltas(
            baseline_runs,
            robust_runs,
            "Robust extra station",
        )
    )

    sensitivity_rows: list[dict[str, Any]] = []
    for demand in (42, 48, 54, 60):
        demand_scenario = replace(scenario, demand_per_shift=demand)
        demand_rpw = balance_by_rpw(demand_scenario)
        demand_layout = optimize_station_partition(
            demand_scenario,
            demand_rpw,
            len(demand_rpw),
        )
        demand_validation = validate_assignment(
            demand_scenario,
            demand_layout,
            demand_scenario.takt_time_min,
        )
        if demand_validation:
            continue
        demand_simulation = simulate_line(
            demand_scenario,
            demand_layout,
            "RPW improved",
            seed=seed + demand,
            process_variability=process_variability,
            rework_probability=rework_probability,
            buffer_capacity=buffer_capacity,
            max_rework_attempts=MAX_REWORK_ATTEMPTS,
            warmup_shifts=warmup_shifts,
        )
        demand_metrics = simulation_metrics(
            demand_scenario,
            demand_layout,
            demand_simulation,
        )
        sensitivity_rows.append(
            {
                "demand_per_shift": demand,
                "takt_time_min": demand_scenario.takt_time_min,
                "station_count": len(demand_layout),
                "balance_efficiency": demand_scenario.worst_case_total_time_min
                / (len(demand_layout) * demand_scenario.takt_time_min),
                "average_lead_time_min": demand_metrics["average_lead_time_min"],
                "throughput_per_shift": demand_metrics["throughput_per_shift"],
                "demand_service_level": demand_metrics["demand_service_level"],
                "demand_shortfall": demand_metrics["demand_shortfall"],
            }
        )

    metric_rows = []
    numeric_keys = sorted(
        key
        for key, value in before.items()
        if key in after
        and key in robust_metrics
        and isinstance(value, Real)
        and not isinstance(value, bool)
    )
    robust_comparison = compare_metrics(before, robust_metrics)
    for key in numeric_keys:
        metric_rows.append(
            {
                "metric": key,
                "baseline": before[key],
                "improved": after[key],
                "robust": robust_metrics[key],
                "improvement_percent_rpw": comparison.get(key, {}).get(
                    "improvement_percent",
                    np.nan,
                ),
                "improvement_percent_robust": robust_comparison.get(key, {}).get(
                    "improvement_percent",
                    np.nan,
                ),
            }
        )

    economic_assumptions = EconomicAssumptions(
        operator_cost_per_hour=operator_cost_per_hour,
        shifts_per_year=shifts_per_year,
    )
    economic_rows = labor_economic_rows(
        scenario,
        [
            ("Baseline", len(baseline)),
            ("RPW improved", len(improved)),
            ("Robust extra station", len(robust)),
        ],
        economic_assumptions,
    )
    benchmark_rows = []
    for name, stations in (("RPW raw", rpw_layout), ("DP partition", improved)):
        loads = np.array([station.load_min for station in stations], dtype=float)
        benchmark_rows.append(
            {
                "layout": name,
                "station_count": len(stations),
                "max_station_load_min": float(loads.max()),
                "load_std_min": float(loads.std(ddof=0)),
                "load_variance_min2": float(loads.var(ddof=0)),
            }
        )
    _write_csvs(
        output_dir,
        scenario,
        baseline,
        improved,
        robust,
        metric_rows,
        replication_summary,
        paired_summary,
        sensitivity_rows,
        economic_rows,
        benchmark_rows,
    )
    _plot_station_loads(output_dir, scenario, baseline, improved, robust)
    _plot_kpi_comparison(output_dir, before, after, robust_metrics)
    _plot_task_times(output_dir, scenario)
    _plot_vsm(
        output_dir,
        scenario,
        [
            ("Current-state line flow", baseline),
            ("RPW future-state line flow", improved),
            ("Robust extra-station line flow", robust),
        ],
        buffer_capacity,
    )
    _plot_sensitivity(output_dir, sensitivity_rows)
    _write_report(
        output_dir,
        scenario,
        before,
        after,
        robust_metrics,
        comparison,
        validation_before,
        validation_after,
        validation_robust,
        replications,
        warmup_shifts,
        buffer_capacity,
        economic_assumptions,
    )

    (output_dir / "run_metadata.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "scenario": scenario.name,
                "product": scenario.product_name,
                "variants": [
                    {
                        "variant_id": variant.variant_id,
                        "name": variant.name,
                        "share": variant.share,
                        "time_multiplier": variant.time_multiplier,
                    }
                    for variant in scenario.variants
                ],
                "demand_per_shift": scenario.demand_per_shift,
                "available_time_min": scenario.available_time_min,
                "takt_time_min": scenario.takt_time_min,
                "baseline_station_count": len(baseline),
                "improved_station_count": len(improved),
                "robust_station_count": len(robust),
                "work_content_station_lower_bound": math.ceil(
                    scenario.worst_case_total_time_min / scenario.takt_time_min
                ),
                "lower_bound_reached": len(improved)
                == math.ceil(scenario.worst_case_total_time_min / scenario.takt_time_min),
                "replications": replications,
                "warmup_shifts": warmup_shifts,
                "analysis_window": {
                    "start_min": warmup_shifts * scenario.available_time_min,
                    "end_min": (warmup_shifts + 1) * scenario.available_time_min,
                    "throughput_definition": "all jobs completed in output window",
                    "lead_time_cohort": "jobs released in analysis input window",
                },
                "confidence_interval_method": "percentile bootstrap",
                "parameters": {
                    "process_variability": process_variability,
                    "rework_probability": rework_probability,
                    "buffer_capacity": buffer_capacity,
                    "max_rework_attempts": MAX_REWORK_ATTEMPTS,
                },
                "economic_assumptions": {
                    "operator_cost_per_hour": economic_assumptions.operator_cost_per_hour,
                    "shifts_per_year": economic_assumptions.shifts_per_year,
                },
                "package_versions": _package_versions(),
                "validation": {
                    "baseline": validation_before,
                    "improved": validation_after,
                    "robust": validation_robust,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "headline": {
            "baseline_balance_efficiency": f"{before['line_balance_efficiency'] * 100:.1f}%",
            "improved_balance_efficiency": f"{after['line_balance_efficiency'] * 100:.1f}%",
            "robust_balance_efficiency": f"{robust_metrics['line_balance_efficiency'] * 100:.1f}%",
            "baseline_demand_service_level": f"{before['demand_service_level'] * 100:.1f}%",
            "improved_demand_service_level": f"{after['demand_service_level'] * 100:.1f}%",
            "robust_demand_service_level": f"{robust_metrics['demand_service_level'] * 100:.1f}%",
            "baseline_average_wip": f"{before['average_wip']:.2f}",
            "improved_average_wip": f"{after['average_wip']:.2f}",
            "robust_average_wip": f"{robust_metrics['average_wip']:.2f}",
            "baseline_average_lead_time_min": f"{before['average_lead_time_min']:.2f}",
            "improved_average_lead_time_min": f"{after['average_lead_time_min']:.2f}",
            "robust_average_lead_time_min": f"{robust_metrics['average_lead_time_min']:.2f}",
        },
        "before": before,
        "after": after,
        "robust": robust_metrics,
        "comparison": comparison,
    }

