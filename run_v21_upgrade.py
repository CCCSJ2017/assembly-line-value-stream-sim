from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from assembly_line_sim.data import build_scenario
from assembly_line_sim.report import run_analysis
from assembly_line_sim.v2_ie import (
    apply_ecrs_time_savings,
    layout_coordinate_table,
    standard_work_load_table,
    time_study_template,
    write_v2_outputs,
)


METRICS = (
    "throughput_per_shift",
    "average_wip",
    "average_lead_time_min",
    "demand_service_level",
    "first_pass_yield",
)


def _rpw_means(run_dir: Path) -> dict[str, float]:
    frame = pd.read_csv(run_dir / "replication_summary.csv")
    mask = frame["layout"].astype(str).str.contains("RPW", case=False, na=False)
    if not mask.any():
        mask = frame["layout"].astype(str).str.contains("Improved", case=False, na=False)
    selected = frame[mask].set_index("metric")
    return {metric: float(selected.loc[metric, "mean"]) for metric in METRICS}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="fewer replications for CI smoke test")
    args = parser.parse_args()

    output = ROOT / "outputs_v2_1"
    output.mkdir(exist_ok=True)
    scenario = build_scenario(seed=2026)

    tables = write_v2_outputs(scenario, output / "ie_lean")
    standard_work = standard_work_load_table(scenario, tables["time_study"])
    standard_work.to_csv(output / "ie_lean" / "standard_work_load.csv", index=False, encoding="utf-8-sig")
    coordinates = layout_coordinate_table(station_count=int(standard_work.shape[0]))
    coordinates.to_csv(output / "ie_lean" / "layout_coordinates.csv", index=False, encoding="utf-8-sig")
    time_study_template().to_csv(
        output / "ie_lean" / "time_study_import_template.csv",
        index=False,
        encoding="utf-8-sig",
    )

    ecrs_scenario, ecrs_changes = apply_ecrs_time_savings(scenario, tables["ecrs"])
    ecrs_changes.to_csv(output / "ecrs_simulation_inputs.csv", index=False, encoding="utf-8-sig")

    replications = 8 if args.quick else 30
    sigma = 0.08
    original_dir = output / "validation" / "original_rpw"
    ecrs_dir = output / "validation" / "ecrs_assumption_rpw"
    run_analysis(
        scenario,
        output_dir=original_dir,
        seed=2026,
        replications=replications,
        process_variability=sigma,
    )
    run_analysis(
        ecrs_scenario,
        output_dir=ecrs_dir,
        seed=2026,
        replications=replications,
        process_variability=sigma,
    )

    original = _rpw_means(original_dir)
    ecrs = _rpw_means(ecrs_dir)
    comparison_rows = []
    for metric in METRICS:
        before = original[metric]
        after = ecrs[metric]
        delta = after - before
        pct = delta / before if abs(before) > 1e-12 else None
        comparison_rows.append(
            {
                "metric": metric,
                "original_rpw_mean": before,
                "ecrs_assumption_mean": after,
                "delta": delta,
                "percent_change": pct,
                "replications": replications,
                "sigma": sigma,
                "nature": "synthetic ECRS time-saving assumptions fed back into simulation",
                "interpretation": (
                    "Not a causal quality improvement: ECRS changes task time only; "
                    "treat FPY delta as Monte Carlo path variation."
                    if metric == "first_pass_yield"
                    else "Model-implied operational change under synthetic time-saving assumptions."
                ),
            }
        )
    comparison = pd.DataFrame(comparison_rows)
    comparison.to_csv(output / "ecrs_validation_summary.csv", index=False, encoding="utf-8-sig")

    summary = {
        "version": "2.1.0",
        "quick_mode": args.quick,
        "replications": replications,
        "sigma": sigma,
        "ecrs_changed_tasks": int(len(ecrs_changes)),
        "results": comparison.to_dict(orient="records"),
        "note": "ECRS improvements are simulation hypotheses, not measured shop-floor savings.",
    }
    (output / "v21_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Assembly v2.1 outputs written to", output)
    print(comparison.to_string(index=False))


if __name__ == "__main__":
    main()
