from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from assembly_line_sim.benchmarks import evaluate_salbp_directory


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate public SALBP instances")
    parser.add_argument(
        "--data",
        type=Path,
        default=PROJECT_ROOT / "data" / "public" / "salbp",
        help="Directory containing public SALBP text instances",
    )
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "outputs" / "public_salbp_benchmark.csv")
    args = parser.parse_args()
    frame = evaluate_salbp_directory(args.data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    print(frame.to_string(index=False))
    print(f"Wrote {args.output.resolve()}")


if __name__ == "__main__":
    main()
