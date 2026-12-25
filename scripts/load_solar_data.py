"""Download, clean, report, and load the public solar demo dataset."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from config.solar_assumptions import (  # noqa: E402
    DAYLIGHT_IRRADIATION_MIN,
    DC_AC_SCALE_RATIO_MAX,
    DC_AC_SCALE_RATIO_MIN,
    INTERVAL_HOURS,
)

TIMESTAMP_FORMATS = (
    "%d-%m-%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%Y-%m-%d %H:%M",
    "%m/%d/%Y %H:%M",
    "%d/%m/%Y %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
)
GENERATION_COLUMNS = (
    "date_time",
    "plant_id",
    "source_key",
    "dc_power",
    "ac_power",
    "daily_yield",
    "total_yield",
)
WEATHER_COLUMNS = (
    "date_time",
    "plant_id",
    "source_key",
    "ambient_temperature",
    "module_temperature",
    "irradiation",
)


def snake_case(value: str) -> str:
    """Normalize a CSV column heading to snake_case."""
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value.strip())
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()


def parse_timestamps(values: pd.Series, file_name: str) -> pd.Series:
    """Choose the supported timestamp format that parses the most rows."""
    best_format: str | None = None
    best_values: pd.Series | None = None
    best_count = -1
    for timestamp_format in TIMESTAMP_FORMATS:
        parsed = pd.to_datetime(values, format=timestamp_format, errors="coerce")
        count = int(parsed.notna().sum())
        if count > best_count:
            best_format, best_values, best_count = timestamp_format, parsed, count

    if best_values is None or best_count == 0:
        raise ValueError(f"No supported timestamps found in {file_name}.")
    if best_count < len(values):
        flexible = pd.to_datetime(values, format="mixed", errors="coerce")
        if flexible.notna().sum() > best_count:
            best_format, best_values = "mixed", flexible
            best_count = int(flexible.notna().sum())

    print(
        f"{file_name}: timestamp format {best_format!r}; "
        f"unparsed timestamps {len(values) - best_count:,}"
    )
    return best_values


def find_dataset_files(dataset_dir: Path) -> dict[tuple[int, str], Path]:
    """List downloaded files and match the four expected CSVs."""
    all_files = sorted(path for path in dataset_dir.rglob("*") if path.is_file())
    print("Downloaded files:")
    for path in all_files:
        print(f"  {path.relative_to(dataset_dir)}")

    matches: dict[tuple[int, str], Path] = {}
    for path in all_files:
        if path.suffix.lower() != ".csv":
            continue
        relative_path = path.relative_to(dataset_dir)
        normalized_path = re.sub(r"[^a-z0-9]+", "_", str(relative_path).lower())
        plant_match = re.search(r"plant_?([12])", normalized_path)
        if plant_match is None:
            continue
        if "generation" in normalized_path:
            kind = "generation"
        elif "weather" in normalized_path or "sensor" in normalized_path:
            kind = "weather"
        else:
            continue
        key = (int(plant_match.group(1)), kind)
        if key in matches:
            raise ValueError(
                f"Multiple {kind} CSVs found for Plant {key[0]}: "
                f"{matches[key].name}, {path.name}"
            )
        matches[key] = path

    expected = {(plant, kind) for plant in (1, 2) for kind in ("generation", "weather")}
    missing = expected - matches.keys()
    if missing:
        raise FileNotFoundError(
            "Expected Plant 1/Plant 2 generation and weather CSVs; missing "
            + ", ".join(f"Plant {plant} {kind}" for plant, kind in sorted(missing))
        )
    return matches


def _clean_file(path: Path, expected_columns: tuple[str, ...]) -> pd.DataFrame:
    """Read and clean one CSV while retaining missing measurements for reporting."""
    frame = pd.read_csv(path)
    frame.columns = [snake_case(str(column)) for column in frame.columns]
    missing_columns = set(expected_columns) - set(frame.columns)
    if missing_columns:
        raise ValueError(f"{path.name} is missing columns: {sorted(missing_columns)}")

    frame["date_time"] = parse_timestamps(frame["date_time"], path.name)
    for column in ("plant_id", "source_key"):
        frame[column] = frame[column].astype("string").str.strip()
    frame["plant_id"] = frame["plant_id"].str.replace(r"\.0$", "", regex=True)
    for column in expected_columns:
        if column not in {"date_time", "plant_id", "source_key"}:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    before = len(frame)
    frame = frame.dropna(subset=["date_time", "plant_id", "source_key"])
    print(f"{path.name}: dropped {before - len(frame):,} rows with missing keys/time")
    before = len(frame)
    frame = frame.drop_duplicates(
        subset=["date_time", "plant_id", "source_key"], keep="first"
    )
    print(f"{path.name}: removed {before - len(frame):,} duplicate rows")
    return frame.loc[:, expected_columns].reset_index(drop=True)


def _quality_report(path: Path, frame: pd.DataFrame) -> None:
    """Print cleaned row counts, null counts, date range, and interval gaps."""
    print(f"\nData quality: {path.name}")
    print(f"  Rows after cleaning: {len(frame):,}")
    print(f"  Missing values: {frame.isna().sum().to_dict()}")
    print(f"  Date range: {frame['date_time'].min()} to {frame['date_time'].max()}")
    if "source_key" not in frame or "dc_power" not in frame:
        return

    expected = pd.date_range(
        start=frame["date_time"].min().floor("15min"),
        end=frame["date_time"].max().ceil("15min"),
        freq="15min",
    )
    for (plant_id, source_key), inverter in frame.groupby(
        ["plant_id", "source_key"], sort=True
    ):
        timestamps = pd.DatetimeIndex(
            inverter["date_time"].dropna().unique()
        ).sort_values()
        if timestamps.empty:
            continue
        missing = len(expected.difference(timestamps))
        print(
            f"  Plant {plant_id}, inverter {source_key}: "
            f"{missing:,} missing 15-minute intervals of {len(expected):,}"
        )


def _apply_dc_scale_check(generation: pd.DataFrame) -> pd.DataFrame:
    """Add a separate efficiency column when raw DC appears tenfold scaled."""
    result = generation.copy()
    result["dc_scale_factor"] = 1.0
    for plant_id, plant_rows in result.groupby("plant_id"):
        valid = plant_rows.loc[
            (plant_rows["dc_power"] > 0) & (plant_rows["ac_power"] > 0)
        ]
        ratio = (
            float((valid["dc_power"] / valid["ac_power"]).median())
            if not valid.empty
            else float("nan")
        )
        scale = 10.0 if DC_AC_SCALE_RATIO_MIN <= ratio <= DC_AC_SCALE_RATIO_MAX else 1.0
        if scale == 10.0:
            # Keep dc_power unchanged; only the derived efficiency uses this scale.
            print(
                f"WARNING: Plant {plant_id} median DC/AC ratio is {ratio:.2f}; "
                "DC appears about 10x AC. Raw DC values are unchanged."
            )
        else:
            print(f"Plant {plant_id} median DC/AC ratio: {ratio:.2f}; no scale flag.")
        result.loc[plant_rows.index, "dc_scale_factor"] = scale

    normalized_dc = result["dc_power"] / result["dc_scale_factor"]
    result["normalized_efficiency"] = result["ac_power"] / normalized_dc.where(
        normalized_dc.ne(0)
    )
    return result


def _create_tables_and_views(connection) -> None:
    """Create solar tables and idempotent analytics views."""
    connection.execute(text("""
            CREATE TABLE IF NOT EXISTS solar_generation (
                date_time TIMESTAMP NOT NULL,
                plant_id TEXT NOT NULL,
                source_key TEXT NOT NULL,
                dc_power DOUBLE PRECISION,
                ac_power DOUBLE PRECISION,
                daily_yield DOUBLE PRECISION,
                total_yield DOUBLE PRECISION,
                dc_scale_factor DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                normalized_efficiency DOUBLE PRECISION,
                PRIMARY KEY (date_time, plant_id, source_key)
            )
            """))
    connection.execute(text("""
            CREATE TABLE IF NOT EXISTS solar_weather (
                date_time TIMESTAMP NOT NULL,
                plant_id TEXT NOT NULL,
                source_key TEXT NOT NULL,
                ambient_temperature DOUBLE PRECISION,
                module_temperature DOUBLE PRECISION,
                irradiation DOUBLE PRECISION,
                PRIMARY KEY (date_time, plant_id, source_key)
            )
            """))
    connection.execute(text(f"""
            CREATE OR REPLACE VIEW solar_interval_analysis AS
            WITH weather_at_interval AS (
                SELECT date_time, plant_id,
                       AVG(module_temperature) AS module_temperature,
                       AVG(irradiation) AS irradiation
                FROM solar_weather
                GROUP BY date_time, plant_id
            )
            SELECT g.date_time, g.plant_id, g.source_key,
                   g.dc_power, g.ac_power, g.dc_scale_factor,
                   g.normalized_efficiency,
                   w.module_temperature, w.irradiation,
                   COALESCE(w.irradiation, 0) >= {DAYLIGHT_IRRADIATION_MIN}
                       AS is_daylight,
                   (w.irradiation >= {DAYLIGHT_IRRADIATION_MIN}
                       AND g.ac_power = 0) AS is_inferred_downtime
            FROM solar_generation AS g
            LEFT JOIN weather_at_interval AS w
              ON w.date_time = g.date_time AND w.plant_id = g.plant_id
            """))
    connection.execute(text(f"""
            CREATE OR REPLACE VIEW inverter_daily_summary AS
            SELECT plant_id, source_key, date_time::date AS operating_date,
                   SUM(ac_power * {INTERVAL_HOURS}) AS ac_energy_kwh,
                   MAX(ac_power) AS peak_ac_power,
                   AVG(normalized_efficiency) FILTER (WHERE dc_power > 0)
                       AS dc_to_ac_efficiency,
                   COUNT(*) FILTER (WHERE is_inferred_downtime) * {INTERVAL_HOURS}
                       AS daylight_zero_output_hours
            FROM solar_interval_analysis
            GROUP BY plant_id, source_key, date_time::date
            """))
    connection.execute(text("""
            CREATE OR REPLACE VIEW inverter_performance_ranking AS
            WITH inverter_efficiency AS (
                SELECT plant_id, source_key,
                       AVG(normalized_efficiency) AS average_efficiency
                FROM solar_interval_analysis
                WHERE is_daylight AND dc_power > 0
                GROUP BY plant_id, source_key
            ),
            plant_medians AS (
                SELECT plant_id,
                       percentile_cont(0.5) WITHIN GROUP
                           (ORDER BY average_efficiency) AS plant_median_efficiency
                FROM inverter_efficiency
                GROUP BY plant_id
            )
            SELECT e.plant_id, e.source_key, e.average_efficiency,
                   m.plant_median_efficiency
            FROM inverter_efficiency AS e
            JOIN plant_medians AS m USING (plant_id)
            """))


def main() -> None:
    """Download, validate, and atomically replace the solar demo tables."""
    load_dotenv(REPOSITORY_ROOT / ".env")
    database_url = os.environ.get("EOIP_DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "EOIP_DATABASE_URL is required. Set it in .env or the environment."
        )

    try:
        import kagglehub
    except ImportError as exc:
        raise RuntimeError(
            "Install the solar-demo extra to download the Kaggle dataset: "
            'python -m pip install -e ".[solar-demo]"'
        ) from exc

    dataset_path = Path(
        kagglehub.dataset_download("anikannal/solar-power-generation-data")
    )
    files = find_dataset_files(dataset_path)
    generation_frames = []
    weather_frames = []
    for (_, kind), path in sorted(files.items()):
        columns = GENERATION_COLUMNS if kind == "generation" else WEATHER_COLUMNS
        frame = _clean_file(path, columns)
        _quality_report(path, frame)
        (generation_frames if kind == "generation" else weather_frames).append(frame)

    generation = pd.concat(generation_frames, ignore_index=True)
    before = len(generation)
    generation = generation.drop_duplicates(
        subset=["date_time", "plant_id", "source_key"], keep="first"
    )
    print(
        f"Generation data: removed "
        f"{before - len(generation):,} cross-file duplicates"
    )
    generation = _apply_dc_scale_check(generation)
    weather = pd.concat(weather_frames, ignore_index=True)
    before = len(weather)
    weather = weather.drop_duplicates(
        subset=["date_time", "plant_id", "source_key"], keep="first"
    )
    print(f"Weather data: removed {before - len(weather):,} cross-file duplicates")

    # The Kaggle timestamps have no explicit timezone metadata. Keep source
    # timestamps naive and do not guess a timezone or create local_time_pkt.
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            _create_tables_and_views(connection)
            connection.execute(text("DELETE FROM solar_generation"))
            connection.execute(text("DELETE FROM solar_weather"))
            generation.to_sql(
                "solar_generation", connection, if_exists="append", index=False
            )
            weather.to_sql("solar_weather", connection, if_exists="append", index=False)
    finally:
        engine.dispose()

    print(
        f"\nLoaded {len(generation):,} generation rows and {len(weather):,} "
        "weather rows. Existing solar rows were replaced atomically."
    )


if __name__ == "__main__":
    main()
