from pathlib import Path

import pandas as pd

from assembly_line_sim.calibration import fit_service_time_parameters


def test_calibration_fits_positive_observations(tmp_path: Path) -> None:
    path = tmp_path / "observed.csv"
    pd.DataFrame(
        {
            "task_id": ["T01", "T01", "T02"],
            "variant_id": ["STD", "STD", "EXP"],
            "observed_time_min": [1.0, 1.2, 2.0],
        }
    ).to_csv(path, index=False)
    frame = fit_service_time_parameters(path)
    assert len(frame) == 2
    assert (frame["lognormal_sigma"] >= 0).all()
