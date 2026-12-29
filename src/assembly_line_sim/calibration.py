from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = {"task_id", "observed_time_min"}


def fit_service_time_parameters(path: Path) -> pd.DataFrame:
    """Fit empirical task-time summaries from a timestamped observation export.

    The CSV must contain ``task_id`` and ``observed_time_min``. An optional
    ``variant_id`` column is retained in the grouping keys. The fitted sigma is
    the log-scale standard deviation used by the simulator's log-normal model.
    """

    frame = pd.read_csv(path)
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"Missing calibration columns: {sorted(missing)}")
    frame["observed_time_min"] = pd.to_numeric(frame["observed_time_min"], errors="raise")
    if (frame["observed_time_min"] <= 0).any():
        raise ValueError("observed_time_min must be positive")
    group_columns = ["task_id"] + (["variant_id"] if "variant_id" in frame.columns else [])
    rows: list[dict[str, object]] = []
    for keys, group in frame.groupby(group_columns, sort=True):
        if not isinstance(keys, tuple):
            keys = (keys,)
        values = group["observed_time_min"].to_numpy(dtype=float)
        log_values = np.log(values)
        row = {
            column: value for column, value in zip(group_columns, keys)
        }
        row.update(
            {
                "observations": int(len(values)),
                "mean_time_min": float(values.mean()),
                "median_time_min": float(np.median(values)),
                "std_time_min": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                "lognormal_sigma": float(log_values.std(ddof=1)) if len(values) > 1 else 0.0,
                "p05_time_min": float(np.percentile(values, 5)),
                "p95_time_min": float(np.percentile(values, 95)),
            }
        )
        rows.append(row)
    return pd.DataFrame(rows)


def write_calibration_report(input_path: Path, output_path: Path) -> None:
    frame = fit_service_time_parameters(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
