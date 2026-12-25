"""Unit tests for solar CSV parsing and non-destructive DC normalization."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from scripts.load_solar_data import (
    GENERATION_COLUMNS,
    _apply_dc_scale_check,
    _clean_file,
    _quality_report,
    find_dataset_files,
    parse_timestamps,
)


def test_timestamp_formats_are_detected_per_file() -> None:
    day_first = parse_timestamps(pd.Series(["15-05-2020 00:00"]), "plant-one.csv")
    iso = parse_timestamps(pd.Series(["2020-06-17 23:45:00"]), "plant-two.csv")

    assert str(day_first.iloc[0]) == "2020-05-15 00:00:00"
    assert str(iso.iloc[0]) == "2020-06-17 23:45:00"


def test_file_discovery_lists_files_and_matches_four_expected_csvs(
    tmp_path, capsys
) -> None:
    dataset_dir = tmp_path / "solar-power-generation-data"
    dataset_dir.mkdir()
    expected_names = (
        "Plant_1_Generation_Data.csv",
        "Plant_1_Weather_Sensor_Data.csv",
        "Plant_2_Generation_Data.csv",
        "Plant_2_Weather_Sensor_Data.csv",
    )
    for file_name in expected_names:
        (dataset_dir / file_name).write_text("", encoding="utf-8")

    files = find_dataset_files(dataset_dir)

    assert len(files) == 4
    assert "Downloaded files:" in capsys.readouterr().out


def test_clean_file_normalizes_columns_types_and_removes_duplicates(tmp_path) -> None:
    csv_path = tmp_path / "Plant_1_Generation_Data.csv"
    csv_path.write_text(
        "DATE_TIME,PLANT_ID,SOURCE_KEY,DC_POWER,AC_POWER,DAILY_YIELD,TOTAL_YIELD\n"
        "15-05-2020 00:00,4135001,inv-a,1000,100,0,10\n"
        "15-05-2020 00:00,4135001,inv-a,1000,100,0,10\n",
        encoding="utf-8",
    )

    cleaned = _clean_file(csv_path, GENERATION_COLUMNS)

    assert len(cleaned) == 1
    assert tuple(cleaned.columns) == GENERATION_COLUMNS
    assert cleaned.loc[0, "plant_id"] == "4135001"
    assert cleaned.loc[0, "dc_power"] == 1000


def test_dc_scale_flag_preserves_raw_power_and_stores_normalized_efficiency(
    capsys,
) -> None:
    frame = pd.DataFrame(
        {
            "plant_id": ["4135001", "4135001", "4135002"],
            "dc_power": [1000.0, 2000.0, 100.0],
            "ac_power": [100.0, 200.0, 80.0],
        }
    )

    normalized = _apply_dc_scale_check(frame)

    assert normalized["dc_power"].tolist() == [1000.0, 2000.0, 100.0]
    assert normalized["dc_scale_factor"].tolist() == [10.0, 10.0, 1.0]
    assert normalized["normalized_efficiency"].tolist() == [1.0, 1.0, 0.8]
    assert "DC appears about 10x AC" in capsys.readouterr().out


def test_interval_report_counts_missing_start_and_end_intervals(capsys) -> None:
    start = pd.Timestamp("2020-05-15 00:00")
    frame = pd.DataFrame(
        {
            "date_time": [
                start,
                start + pd.Timedelta(minutes=15),
                start,
                start + pd.Timedelta(minutes=15),
                start + pd.Timedelta(minutes=30),
                start + pd.Timedelta(minutes=45),
            ],
            "plant_id": ["1"] * 6,
            "source_key": [
                "partial",
                "partial",
                "complete",
                "complete",
                "complete",
                "complete",
            ],
            "dc_power": [1.0] * 6,
            "ac_power": [1.0] * 6,
        }
    )

    _quality_report(Path("plant.csv"), frame)

    report = capsys.readouterr().out
    assert "inverter partial: 2 missing 15-minute intervals of 4" in report
    assert "inverter complete: 0 missing 15-minute intervals of 4" in report
