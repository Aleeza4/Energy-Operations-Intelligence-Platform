"""Unit tests for solar demo loss and efficiency trend calculations."""

from __future__ import annotations

import pandas as pd

from eoip.app.dashboards.solar_performance import (
    _calculate_losses,
    _trend_flags,
)


def _intervals() -> pd.DataFrame:
    timestamps = pd.date_range("2020-05-15", periods=4, freq="15min")
    records = []
    for inverter, ac_values, efficiencies in (
        ("A", [80.0, 0.0, 60.0, 60.0], [0.8, None, 0.6, 0.6]),
        ("B", [80.0, 80.0, 80.0, 80.0], [0.8, 0.8, 0.8, 0.8]),
    ):
        for index, timestamp in enumerate(timestamps):
            records.append(
                {
                    "date_time": timestamp,
                    "source_key": inverter,
                    "dc_power": (None if inverter == "A" and index == 1 else 100.0),
                    "ac_power": ac_values[index],
                    "dc_scale_factor": 1.0,
                    "normalized_efficiency": efficiencies[index],
                    "module_temperature": 70.0 if index == 2 else 55.0,
                    "irradiation": 0.5,
                    "is_daylight": True,
                    "is_inferred_downtime": inverter == "A" and index == 1,
                }
            )
    return pd.DataFrame(records)


def test_loss_categories_are_separate_estimates() -> None:
    losses = _calculate_losses(_intervals()).set_index(["source_key", "loss_category"])

    assert losses.loc[("A", "Inferred downtime"), "loss_kwh"] > 0
    assert losses.loc[("A", "High-temperature estimate"), "loss_kwh"] > 0
    assert losses.loc[("A", "Unexplained underperformance estimate"), "loss_kwh"] > 0
    assert losses.loc[("B", "Inferred downtime"), "loss_kwh"] == 0


def test_efficiency_trend_flags_first_week_to_last_week_drop() -> None:
    daily = pd.DataFrame(
        {
            "source_key": ["A"] * 14 + ["B"] * 14,
            "operating_date": list(pd.date_range("2020-05-15", periods=14)) * 2,
            "dc_to_ac_efficiency": [0.9] * 7 + [0.8] * 7 + [0.8] * 14,
        }
    )

    trends = _trend_flags(daily).set_index("source_key")

    assert trends.loc["A", "efficiency_decline_pct"] > 10
    assert trends.loc["B", "efficiency_decline_pct"] == 0
