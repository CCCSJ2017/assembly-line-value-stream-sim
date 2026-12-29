from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from assembly_line_sim.data import build_scenario_from_config
from assembly_line_sim.report import run_analysis


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the assembly-line value-stream simulation")
    parser.add_argument("--output", default="outputs", help="Output directory")
    parser.add_argument("--seed", type=int, default=2026, help="Random seed")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional JSON file containing scenario assumptions",
    )
    parser.add_argument(
        "--replications",
        type=int,
        default=30,
        help="Number of paired simulation replications",
    )
    parser.add_argument(
        "--buffer-capacity",
        type=int,
        default=2,
        help="Maximum jobs in each inter-station buffer",
    )
    parser.add_argument(
        "--warmup-shifts",
        type=int,
        default=1,
        help="Warm-up shifts before collecting primary metrics",
    )
    parser.add_argument(
        "--operator-cost-per-hour",
        type=float,
        default=35.0,
        help="Illustrative operator cost used by the economics output",
    )
    parser.add_argument(
        "--shifts-per-year",
        type=int,
        default=250,
        help="Illustrative shifts per year used by the economics output",
    )
    parser.add_argument(
        "--process-variability",
        type=float,
        default=0.08,
        help="Log-normal service-time sigma",
    )
    parser.add_argument(
        "--rework-probability",
        type=float,
        default=0.004,
        help="Per-task rework probability",
    )
    args = parser.parse_args()

    scenario_config: dict[str, object] = {}
    if args.config is not None:
        scenario_config = json.loads(args.config.read_text(encoding="utf-8"))
        if not isinstance(scenario_config, dict):
            raise ValueError("Scenario configuration must be a JSON object")
    scenario_config["seed"] = args.seed
    scenario = build_scenario_from_config(scenario_config)
    output_dir = Path(args.output)
    result = run_analysis(
        scenario,
        output_dir=output_dir,
        seed=args.seed,
        replications=args.replications,
        buffer_capacity=args.buffer_capacity,
        warmup_shifts=args.warmup_shifts,
        operator_cost_per_hour=args.operator_cost_per_hour,
        shifts_per_year=args.shifts_per_year,
        process_variability=args.process_variability,
        rework_probability=args.rework_probability,
    )

    print("Assembly-line simulation complete")
    print(f"Output directory: {output_dir.resolve()}")
    for name, value in result["headline"].items():
        print(f"{name}: {value}")


if __name__ == "__main__":
    main()

