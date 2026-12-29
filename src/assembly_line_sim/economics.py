from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .data import Scenario


@dataclass(frozen=True)
class EconomicAssumptions:
    """Illustrative cost assumptions that must be replaced with site data."""

    operator_cost_per_hour: float = 35.0
    shifts_per_year: int = 250

    def validate(self) -> None:
        if self.operator_cost_per_hour < 0:
            raise ValueError("operator_cost_per_hour must be non-negative")
        if self.shifts_per_year < 1:
            raise ValueError("shifts_per_year must be positive")


def labor_economic_rows(
    scenario: Scenario,
    layouts: Iterable[tuple[str, int]],
    assumptions: EconomicAssumptions | None = None,
) -> list[dict[str, float | str]]:
    assumptions = assumptions or EconomicAssumptions()
    assumptions.validate()
    rows: list[dict[str, float | str]] = []
    for layout_name, station_count in layouts:
        labor_hours_per_shift = (
            station_count * scenario.available_time_min / 60.0
        )
        rows.append(
            {
                "layout": layout_name,
                "station_count": station_count,
                "operator_cost_per_hour": assumptions.operator_cost_per_hour,
                "labor_hours_per_shift": labor_hours_per_shift,
                "labor_cost_per_shift": (
                    labor_hours_per_shift * assumptions.operator_cost_per_hour
                ),
                "annual_labor_cost": (
                    labor_hours_per_shift
                    * assumptions.operator_cost_per_hour
                    * assumptions.shifts_per_year
                ),
            }
        )
    return rows

