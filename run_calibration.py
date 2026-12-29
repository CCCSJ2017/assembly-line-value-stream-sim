from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from assembly_line_sim.calibration import write_calibration_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Fit task-time distributions from an observed CSV")
    parser.add_argument("input", type=Path, help="CSV with task_id, observed_time_min and optional variant_id")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "outputs/calibration_summary.csv")
    args = parser.parse_args()
    write_calibration_report(args.input, args.output)
    print(f"Wrote {args.output.resolve()}")


if __name__ == "__main__":
    main()
