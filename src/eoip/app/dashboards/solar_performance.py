"""Solar demo data performance and loss analysis dashboard."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from config.solar_assumptions import (
    AC_POWER_UNIT,
    DAYLIGHT_IRRADIATION_MIN,
    DC_AC_SCALE_RATIO_MAX,
    DC_AC_SCALE_RATIO_MIN,
    EXPORT_TARIFF_PKR_PER_KWH,
    HIGH_TEMP_THRESHOLD_C,
    INTERVAL_HOURS,
    SOILING_COMPARISON_WINDOW_DAYS,
    SOILING_FLAG_THRESHOLD,
    TARIFF_PKR_PER_KWH,
    UNDERPERFORMANCE_THRESHOLD,
)
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from eoip.app.components import render_page_intro, render_plotly_chart
from eoip.app.theme import EOIP_DANGER, EOIP_PRIMARY, EOIP_SUCCESS
from eoip.config.settings import settings

DEMO_FOOTER = (
    "Demo dashboard built with public Kaggle solar PV data (Ani Kannal, "
    "solar-power-generation-data), from plants in India over 34 days. "
    "Analysis uses assumed Pakistan tariffs and thresholds. Verify the dataset "
    "license on Kaggle before reuse."
)


@st.cache_data(ttl="15m", max_entries=2, show_spinner=False)
def _load_solar_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read solar intervals and views from the configured Neon database."""
    if not settings.database_url:
        raise RuntimeError("EOIP_DATABASE_URL is not configured.")

    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            intervals = pd.read_sql(
                text("SELECT * FROM solar_interval_analysis ORDER BY date_time"),
                connection,
            )
            daily = pd.read_sql(
                text("SELECT * FROM inverter_daily_summary ORDER BY operating_date"),
                connection,
            )
            ranking = pd.read_sql(
                text("SELECT * FROM inverter_performance_ranking"), connection
            )
    finally:
        engine.dispose()
    return intervals, daily, ranking


def _calculate_losses(intervals: pd.DataFrame) -> pd.DataFrame:
    """Estimate non-overlapping downtime, heat, and unexplained energy losses."""
    if intervals.empty:
        return pd.DataFrame(
            columns=["source_key", "loss_category", "loss_kwh", "loss_pkr"]
        )

    frame = intervals.copy()
    frame["normalized_dc_power"] = frame["dc_power"] / frame["dc_scale_factor"]
    frame["is_daylight"] = frame["is_daylight"].fillna(False).astype(bool)
    frame["is_inferred_downtime"] = (
        frame["is_inferred_downtime"].fillna(False).astype(bool)
    )
    frame["module_temperature"] = pd.to_numeric(
        frame["module_temperature"], errors="coerce"
    )
    positive_output = frame.loc[
        frame["is_daylight"]
        & frame["ac_power"].gt(0)
        & frame["normalized_dc_power"].gt(0)
        & frame["module_temperature"].le(HIGH_TEMP_THRESHOLD_C)
    ]
    baseline_efficiency = positive_output.groupby("source_key")[
        "normalized_efficiency"
    ].median()

    frame["baseline_efficiency"] = frame["source_key"].map(baseline_efficiency)
    frame["expected_ac_power"] = (
        frame["normalized_dc_power"] * frame["baseline_efficiency"]
    )
    peer_efficiency = frame.groupby("date_time")["normalized_efficiency"].median()
    frame["plant_median_efficiency"] = frame["date_time"].map(peer_efficiency)
    peer_output = (
        frame.loc[frame["ac_power"].gt(0)].groupby("date_time")["ac_power"].median()
    )
    frame["plant_peer_ac_power"] = frame["date_time"].map(peer_output)
    frame["median_expected_ac_power"] = (
        frame["normalized_dc_power"] * frame["plant_median_efficiency"]
    )

    downtime = frame["is_inferred_downtime"]
    # Use the inverter's cooler-hour baseline; peer output is a fallback when
    # the failed inverter has no usable DC measurement in that interval.
    downtime_expected = frame["expected_ac_power"].where(
        frame["expected_ac_power"].gt(0), frame["plant_peer_ac_power"]
    )
    frame["downtime_loss_kwh"] = (
        downtime_expected.where(downtime, 0).clip(lower=0) * INTERVAL_HOURS
    )

    hot = (
        frame["is_daylight"]
        & frame["module_temperature"].gt(HIGH_TEMP_THRESHOLD_C)
        & ~downtime
    )
    frame["heat_loss_kwh"] = (frame["expected_ac_power"] - frame["ac_power"]).where(
        hot, 0
    ).clip(lower=0) * INTERVAL_HOURS

    unexplained = (
        frame["is_daylight"]
        & frame["ac_power"].gt(0)
        & frame["module_temperature"].le(HIGH_TEMP_THRESHOLD_C)
        & ~downtime
    )
    frame["unexplained_loss_kwh"] = (
        frame["median_expected_ac_power"] - frame["ac_power"]
    ).where(unexplained, 0).clip(lower=0) * INTERVAL_HOURS

    values = frame.groupby("source_key")[
        ["downtime_loss_kwh", "heat_loss_kwh", "unexplained_loss_kwh"]
    ].sum()
    result = (
        values.rename(
            columns={
                "downtime_loss_kwh": "Inferred downtime",
                "heat_loss_kwh": "High-temperature estimate",
                "unexplained_loss_kwh": "Unexplained underperformance estimate",
            }
        )
        .stack()
        .rename_axis(["source_key", "loss_category"])
        .reset_index(name="loss_kwh")
    )
    result["loss_pkr"] = result["loss_kwh"] * TARIFF_PKR_PER_KWH
    return result


def _trend_flags(daily: pd.DataFrame) -> pd.DataFrame:
    """Compare first- and last-week efficiency as a cautious soiling indicator."""
    if daily.empty:
        return pd.DataFrame(columns=["source_key", "efficiency_decline_pct"])

    ordered = daily.sort_values("operating_date")
    first_date = ordered["operating_date"].min()
    last_date = ordered["operating_date"].max()
    early = (
        ordered.loc[
            ordered["operating_date"]
            <= first_date + pd.Timedelta(days=SOILING_COMPARISON_WINDOW_DAYS - 1)
        ]
        .groupby("source_key")["dc_to_ac_efficiency"]
        .mean()
    )
    late = (
        ordered.loc[
            ordered["operating_date"]
            >= last_date - pd.Timedelta(days=SOILING_COMPARISON_WINDOW_DAYS - 1)
        ]
        .groupby("source_key")["dc_to_ac_efficiency"]
        .mean()
    )
    result = pd.concat(
        [early.rename("early_efficiency"), late.rename("late_efficiency")], axis=1
    ).reset_index()
    result["efficiency_decline_pct"] = (
        (result["early_efficiency"] - result["late_efficiency"])
        / result["early_efficiency"].replace(0, pd.NA)
        * 100
    )
    return result


def _make_inverter_summary(
    intervals: pd.DataFrame, daily: pd.DataFrame, ranking: pd.DataFrame
) -> pd.DataFrame:
    """Combine energy, efficiency, downtime, losses, and suggested actions."""
    energy = daily.groupby("source_key", as_index=False).agg(
        energy_kwh=("ac_energy_kwh", "sum"),
        downtime_hours=("daylight_zero_output_hours", "sum"),
    )
    summary = energy.merge(
        ranking[["source_key", "average_efficiency", "is_underperformer"]],
        on="source_key",
        how="left",
    )
    summary = summary.merge(
        _calculate_losses(intervals)
        .groupby("source_key", as_index=False)["loss_pkr"]
        .sum(),
        on="source_key",
        how="left",
    )
    trend = _trend_flags(daily)
    summary = summary.merge(trend, on="source_key", how="left")
    summary["loss_pkr"] = summary["loss_pkr"].fillna(0)
    summary["is_underperformer"] = summary["is_underperformer"].fillna(False)
    summary["soiling_style_flag"] = (
        summary["efficiency_decline_pct"] >= SOILING_FLAG_THRESHOLD
    )

    def action(row: pd.Series) -> str:
        if row["downtime_hours"] > 0:
            return (
                "Consider checking the inverter if daylight zero-output "
                "intervals recur"
            )
        if row["soiling_style_flag"]:
            return "Consider checking for dust and comparing cleaned-string output"
        if row["is_underperformer"]:
            return "Review string balance and compare output with plant peers"
        return "Continue monitoring output and efficiency trends"

    summary["action"] = summary.apply(action, axis=1)
    return summary.sort_values("average_efficiency")


def render() -> None:
    """Render the India public-data solar performance demo."""
    render_page_intro(
        title="Solar Performance & Loss Analysis (Demo Data)",
        icon="plant_performance",
        description=(
            "Public PV telemetry from two plants in India, viewed through "
            "editable Pakistan operating and tariff assumptions."
        ),
    )
    st.warning(
        "Demo data from India — this is not a Pakistani plant. Outages and "
        "losses are inferred estimates, not verified fault diagnoses."
    )

    try:
        intervals, daily, ranking = _load_solar_data()
    except (RuntimeError, SQLAlchemyError, pd.errors.DatabaseError) as exc:
        st.error(
            "Solar demo data could not be read from Neon. Run "
            "`python scripts/load_solar_data.py` with EOIP_DATABASE_URL set, "
            f"then reload this page. ({type(exc).__name__})"
        )
        st.caption(DEMO_FOOTER)
        return

    if intervals.empty or daily.empty or ranking.empty:
        st.info("No solar demo data is loaded in Neon yet.")
        st.caption(DEMO_FOOTER)
        return

    plant_ids = sorted(
        intervals["plant_id"].astype(str).unique(),
        key=lambda plant_id: (
            (
                0,
                float(plant_id),
            )
            if plant_id.replace(".", "", 1).isdigit()
            else (1, plant_id)
        ),
    )
    plant_labels = {
        f"Plant {index}": plant_id for index, plant_id in enumerate(plant_ids, start=1)
    }
    labels = list(plant_labels)
    default_index = 0
    selected_label = st.selectbox("Plant", labels, index=default_index)
    selected_plant = plant_labels[selected_label]

    plant_intervals = intervals.loc[
        intervals["plant_id"].astype(str).eq(selected_plant)
    ].copy()
    plant_daily = daily.loc[daily["plant_id"].astype(str).eq(selected_plant)].copy()
    plant_ranking = ranking.loc[
        ranking["plant_id"].astype(str).eq(selected_plant)
    ].copy()
    plant_ranking["is_underperformer"] = plant_ranking[
        "average_efficiency"
    ] < plant_ranking["plant_median_efficiency"] * (
        1 - UNDERPERFORMANCE_THRESHOLD / 100
    )
    inverter_summary = _make_inverter_summary(
        plant_intervals, plant_daily, plant_ranking
    )
    loss_breakdown = _calculate_losses(plant_intervals)

    total_energy = float(plant_daily["ac_energy_kwh"].sum())
    average_efficiency = float(plant_ranking["average_efficiency"].mean() * 100)
    underperformer_count = int(plant_ranking["is_underperformer"].sum())
    estimated_loss = float(loss_breakdown["loss_pkr"].sum())
    worst = inverter_summary.iloc[0]
    loss_categories = (
        loss_breakdown.groupby("loss_category", as_index=False)[
            ["loss_kwh", "loss_pkr"]
        ]
        .sum()
        .sort_values("loss_pkr", ascending=False)
    )
    largest_loss = loss_categories.iloc[0]
    st.info(
        f"**Manager insight — {selected_label} (India demo):** "
        f"{worst['source_key']} has the lowest average DC-to-AC efficiency "
        f"({worst['average_efficiency'] * 100:.1f}%). The largest estimated "
        f"loss category is {largest_loss['loss_category'].lower()} at "
        f"PKR {largest_loss['loss_pkr']:,.0f}; total estimated impact is "
        f"PKR {estimated_loss:,.0f} using the assumed avoided-grid tariff."
    )

    with st.container(horizontal=True):
        st.metric("Total energy", f"{total_energy:,.1f} kWh", border=True)
        st.metric(
            "Average DC-to-AC efficiency",
            f"{average_efficiency:.1f}%",
            border=True,
        )
        st.metric("Underperforming inverters", underperformer_count, border=True)
        st.metric("Total estimated loss", f"PKR {estimated_loss:,.0f}", border=True)

    st.caption(
        "Assumptions (not official Pakistan rates): avoided-grid tariff "
        f"PKR {TARIFF_PKR_PER_KWH:,.2f}/kWh; export tariff "
        f"PKR {EXPORT_TARIFF_PKR_PER_KWH:,.2f}/kWh; underperformance "
        f"{UNDERPERFORMANCE_THRESHOLD:.1f}% below plant median; daylight "
        f"irradiation > {DAYLIGHT_IRRADIATION_MIN}; high module temperature "
        f"> {HIGH_TEMP_THRESHOLD_C:.0f} C; soiling-style weekly decline "
        f">= {SOILING_FLAG_THRESHOLD:.1f}% over {SOILING_COMPARISON_WINDOW_DAYS} "
        f"days; DC/AC scaling check {DC_AC_SCALE_RATIO_MIN:g}-"
        f"{DC_AC_SCALE_RATIO_MAX:g}; AC_POWER assumed in {AC_POWER_UNIT}."
    )

    daily_generation = plant_daily.groupby("operating_date", as_index=False)[
        "ac_energy_kwh"
    ].sum()
    daily_figure = px.line(
        daily_generation,
        x="operating_date",
        y="ac_energy_kwh",
        markers=True,
        labels={
            "operating_date": "Date",
            "ac_energy_kwh": "AC energy (kWh)",
        },
        title="Daily generation",
    )
    daily_figure.update_traces(line_color=EOIP_PRIMARY)
    render_plotly_chart(daily_figure, data=daily_generation, time_series=True)

    ranking_plot = plant_ranking.copy()
    ranking_plot["Efficiency (%)"] = ranking_plot["average_efficiency"] * 100
    ranking_plot["Status"] = ranking_plot["is_underperformer"].map(
        {True: "Underperformer", False: "At/above plant median"}
    )
    ranking_figure = px.bar(
        ranking_plot.sort_values("Efficiency (%)"),
        x="Efficiency (%)",
        y="source_key",
        color="Status",
        orientation="h",
        color_discrete_map={
            "Underperformer": EOIP_DANGER,
            "At/above plant median": EOIP_SUCCESS,
        },
        labels={"source_key": "Inverter", "Efficiency (%)": "Efficiency (%)"},
        title="Inverter ranking vs plant median",
    )
    render_plotly_chart(ranking_figure, data=ranking_plot)

    loss_figure = px.bar(
        loss_categories,
        x="loss_category",
        y="loss_pkr",
        color="loss_category",
        labels={"loss_category": "Estimated loss", "loss_pkr": "PKR"},
        title="Estimated loss breakdown (PKR)",
    )
    render_plotly_chart(loss_figure, data=loss_categories)
    st.dataframe(
        loss_categories.rename(
            columns={
                "loss_category": "Loss category",
                "loss_kwh": "Estimated loss (kWh)",
                "loss_pkr": "Estimated loss (PKR)",
            }
        ),
        hide_index=True,
        column_config={
            "Estimated loss (kWh)": st.column_config.NumberColumn(format="%.2f"),
            "Estimated loss (PKR)": st.column_config.NumberColumn(format="PKR %.0f"),
        },
    )

    efficiency_trend = plant_daily.copy()
    efficiency_trend["Efficiency (%)"] = efficiency_trend["dc_to_ac_efficiency"] * 100
    trend_figure = px.line(
        efficiency_trend,
        x="operating_date",
        y="Efficiency (%)",
        color="source_key",
        labels={
            "operating_date": "Date",
            "source_key": "Inverter",
            "Efficiency (%)": "DC-to-AC efficiency (%)",
        },
        title="Daily efficiency trend (soiling-style indicator)",
    )
    render_plotly_chart(trend_figure, data=efficiency_trend, time_series=True)

    display_summary = inverter_summary.rename(
        columns={
            "source_key": "Inverter",
            "energy_kwh": "Energy (kWh)",
            "average_efficiency": "Efficiency",
            "downtime_hours": "Downtime hours",
            "loss_pkr": "Estimated loss (PKR)",
            "action": "Suggested action",
        }
    )
    display_summary["Efficiency"] *= 100
    st.dataframe(
        display_summary[
            [
                "Inverter",
                "Energy (kWh)",
                "Efficiency",
                "Downtime hours",
                "Estimated loss (PKR)",
                "Suggested action",
            ]
        ],
        hide_index=True,
        column_config={
            "Energy (kWh)": st.column_config.NumberColumn(format="%.1f"),
            "Efficiency": st.column_config.NumberColumn(format="%.1f%%"),
            "Downtime hours": st.column_config.NumberColumn(format="%.2f"),
            "Estimated loss (PKR)": st.column_config.NumberColumn(format="PKR %.0f"),
        },
    )
    st.caption(
        "Downtime is inferred from daylight irradiation and zero AC output. "
        "Heat and unexplained underperformance are estimates, not diagnoses; "
        "no fault codes are available. Losses are valued at the assumed "
        "avoided-grid tariff; no export/import split is present in this dataset."
    )
    st.caption(DEMO_FOOTER)
