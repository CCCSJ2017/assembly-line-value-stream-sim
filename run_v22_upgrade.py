from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from assembly_line_sim.balance import balance_by_rpw
from assembly_line_sim.data import build_scenario
from assembly_line_sim.report import (
    BUFFER_CAPACITY,
    PROCESS_VARIABILITY,
    REWORK_PROBABILITY,
    WARMUP_SHIFTS,
    _replicate_metrics,
    _summarize_paired_deltas,
)
from assembly_line_sim.v2_ie import (
    apply_ecrs_time_savings,
    ecrs_action_table,
    layout_coordinate_table,
    standard_work_load_table,
    time_study_table,
)
from assembly_line_sim.v2_2 import (
    coordinate_flow_analysis,
    ecrs_sensitivity_actions,
    summarize_imported_time_study,
)


def _raw_time_study(scenario: object, seed: int = 2026) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 22)
    rows = []
    for task in scenario.tasks:
        observations = rng.lognormal(mean=np.log(task.time_min), sigma=0.08, size=30)
        ratings = np.clip(rng.normal(1.0, 0.03, size=30), 0.9, 1.1)
        for index, (observed, rating) in enumerate(zip(observations, ratings), start=1):
            rows.append(
                {
                    "task_id": task.task_id,
                    "observation_id": f"{task.task_id}-{index:03d}",
                    "observed_time_min": round(float(observed), 4),
                    "rating_factor": round(float(rating), 4),
                    "allowance_rate": 0.10,
                    "operator_id": "SYNTHETIC",
                    "date": "2026-12-31",
                    "shift": "A",
                }
            )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    output = ROOT / "outputs_v2_2"
    ie_dir = output / "ie_lean"
    output.mkdir(exist_ok=True)
    ie_dir.mkdir(exist_ok=True)

    scenario = build_scenario(seed=2026)
    standard_times = time_study_table(scenario)
    actions = ecrs_action_table(scenario, standard_times)
    standard_work = standard_work_load_table(scenario, standard_times)
    coordinates = layout_coordinate_table(len(standard_work))

    raw_study = _raw_time_study(scenario)
    imported_study = summarize_imported_time_study(raw_study)
    flow_summary, flow_edges = coordinate_flow_analysis(scenario, coordinates)
    sensitivity = ecrs_sensitivity_actions(actions)

    raw_study.to_csv(ie_dir / "time_study_observations.csv", index=False, encoding="utf-8-sig")
    imported_study.to_csv(ie_dir / "time_study_imported_summary.csv", index=False, encoding="utf-8-sig")
    coordinates.to_csv(ie_dir / "layout_coordinates.csv", index=False, encoding="utf-8-sig")
    flow_summary.to_csv(ie_dir / "coordinate_flow_summary.csv", index=False, encoding="utf-8-sig")
    flow_edges.to_csv(ie_dir / "coordinate_flow_edges.csv", index=False, encoding="utf-8-sig")
    sensitivity.to_csv(ie_dir / "ecrs_sensitivity_assumptions.csv", index=False, encoding="utf-8-sig")

    replications = 4 if args.quick else 30
    stations = balance_by_rpw(scenario)
    common_kwargs = dict(
        buffer_capacity=BUFFER_CAPACITY,
        warmup_shifts=WARMUP_SHIFTS,
        process_variability=PROCESS_VARIABILITY,
        rework_probability=REWORK_PROBABILITY,
    )
    _, baseline_runs = _replicate_metrics(
        scenario, stations, "RPW-baseline", 2026, replications, **common_kwargs
    )
    ecrs_scenario, changes = apply_ecrs_time_savings(scenario, actions)
    _, ecrs_runs = _replicate_metrics(
        ecrs_scenario, stations, "RPW-ECRS-assumption", 2026, replications, **common_kwargs
    )
    paired = pd.DataFrame(_summarize_paired_deltas(baseline_runs, ecrs_runs, "ecrs_base_assumption"))
    paired.to_csv(output / "ecrs_paired_statistics.csv", index=False, encoding="utf-8-sig")
    changes.to_csv(output / "ecrs_simulation_inputs.csv", index=False, encoding="utf-8-sig")

    sensitivity_rows = []
    for case_name, factor in (("conservative", 0.5), ("base", 1.0), ("aggressive", 1.5)):
        case_actions = sensitivity[sensitivity["scenario"] == case_name].copy()
        case_actions = case_actions.rename(columns={"estimated_time_saving_rate": "estimated_time_saving_rate"})
        # apply_ecrs_time_savings expects task_id + rate columns.
        rate_table = case_actions[["task_id", "estimated_time_saving_rate"]]
        case_scenario, _ = apply_ecrs_time_savings(scenario, rate_table)
        means, _ = _replicate_metrics(
            case_scenario, stations, f"ECRS-{case_name}", 2026, replications, **common_kwargs
        )
        sensitivity_rows.append(
            {
                "case": case_name,
                "factor": factor,
                "average_wip": means.get("average_wip"),
                "average_lead_time_min": means.get("average_lead_time_min"),
                "throughput_per_shift": means.get("throughput_per_shift"),
                "first_pass_yield": means.get("first_pass_yield"),
                "interpretation": "FPY changes are random-path variation because no quality causal model exists.",
            }
        )
    pd.DataFrame(sensitivity_rows).to_csv(
        output / "ecrs_sensitivity_simulation.csv", index=False, encoding="utf-8-sig"
    )

    summary = {
        "version": "2.2.0",
        "quick_mode": args.quick,
        "replications": replications,
        "time_study": {
            "observations": int(len(raw_study)),
            "tasks": int(imported_study.shape[0]),
            "outliers": int(imported_study["excluded_iqr_outliers"].sum()),
        },
        "layout": flow_summary.iloc[0].to_dict() if not flow_summary.empty else {},
        "statistics": "paired replication mean, std and percentile bootstrap CI",
        "limitations": [
            "Coordinates remain a synthetic one-dimensional template unless replaced by a real layout CSV.",
            "ECRS rates are assumptions and FPY is not causally improved.",
            "Kanban/SMED remain calculators unless separately connected to simulation events.",
        ],
    }
    (output / "v22_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=float), encoding="utf-8"
    )
    print("Assembly v2.2 outputs written to", output)
    print(paired.to_string(index=False))


if __name__ == "__main__":
    main()
