from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from assembly_line_sim.data import build_scenario
from assembly_line_sim.report import run_analysis
from assembly_line_sim.v2_ie import write_v2_outputs


def main() -> None:
    output = ROOT / "outputs_v2"
    output.mkdir(exist_ok=True)
    scenario = build_scenario(seed=2026)

    ie_tables = write_v2_outputs(scenario, output / "ie_lean")

    robust_rows: list[dict[str, object]] = []
    variability_levels = [0.05, 0.08, 0.12]
    for sigma in variability_levels:
        run_dir = output / "robustness" / f"sigma_{sigma:.2f}"
        result = run_analysis(
            scenario,
            output_dir=run_dir,
            seed=2026,
            replications=30,
            process_variability=sigma,
        )
        replication_path = run_dir / "replication_summary.csv"
        frame = pd.read_csv(replication_path)
        improved = frame[frame["layout"].astype(str).str.contains("RPW", case=False, na=False)]
        if improved.empty:
            improved = frame[frame["layout"].astype(str).str.contains("Improved", case=False, na=False)]
        selected = improved.set_index("metric")
        robust_rows.append(
            {
                "process_variability_sigma": sigma,
                "replications": 30,
                "layout": improved["layout"].iloc[0] if not improved.empty else "unknown",
                "throughput_per_shift": selected.loc["throughput_per_shift", "mean"],
                "wip": selected.loc["average_wip", "mean"],
                "average_lead_time_min": selected.loc["average_lead_time_min", "mean"],
                "demand_service_level": selected.loc["demand_service_level", "mean"],
                "first_pass_yield": selected.loc["first_pass_yield", "mean"],
                "lead_time_ci95_low": selected.loc["average_lead_time_min", "ci95_low"],
                "lead_time_ci95_high": selected.loc["average_lead_time_min", "ci95_high"],
                "headline": json.dumps(result.get("headline", {}), ensure_ascii=False),
            }
        )

    robust = pd.DataFrame(robust_rows)
    robust.to_csv(output / "robustness_summary.csv", index=False, encoding="utf-8-sig")

    summary = {
        "version": "2.0.0",
        "data_nature": "self-built synthetic scenario and assumptions",
        "modules": [
            "standard_time_study",
            "ecrs_actions",
            "layout_logistics",
            "kanban_pull",
            "smed_changeover",
            "thirty_replication_robustness",
        ],
        "time_study_tasks": int(len(ie_tables["time_study"])),
        "ecrs_actions": int(len(ie_tables["ecrs"])),
        "layout_distance": ie_tables["layout_summary"].to_dict(orient="records"),
        "kanban": ie_tables["kanban"].iloc[0].to_dict(),
        "smed_total_saving_min": float(
            ie_tables["smed"].loc[ie_tables["smed"]["activity"] == "合计", "saving_min"].iloc[0]
        ),
    }
    (output / "v2_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Assembly IE/lean v2 outputs written to", output)


if __name__ == "__main__":
    main()
