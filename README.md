# Energy Operations Intelligence Platform (EOIP)

## Live Demo

**[eoip-ui.onrender.com](https://eoip-ui.onrender.com)** — live, deployed application connected to a hosted PostgreSQL (Neon) database.

*Note: hosted on Render's free tier, which sleeps after inactivity — first load may take 30-60 seconds to wake up.*

## Overview

EOIP is a Python engineering and data platform for renewable-energy operations
intelligence. It connects representative solar telemetry, operational events,
ETL controls, time-series persistence architecture, analytical models,
recommendations, governance contracts, a FastAPI service layer, and a
12-page Streamlit application.

The repository demonstrates how operational signals can move from validated
data contracts into forecasting, anomaly investigation, maintenance attention,
equipment-health views, and governed recommendations. Current empirical
evidence is representative synthetic engineering evidence—not production-scale
performance evidence. The deployed application connects to a live PostgreSQL
(Neon) database. Local development can optionally run against deterministic
demo datasets through `src/eoip/app/data_access.py` for offline testing
without database setup.

## Why EOIP exists

Renewable-energy teams often work across fragmented telemetry, alarms,
incidents, maintenance records, forecasts, and spreadsheets. This makes it hard
to compare actual and expected generation, prioritize investigation, evaluate
models honestly, and trace a recommendation back to evidence and assumptions.
EOIP provides a coherent engineering boundary for those concerns without
claiming commercial outcomes that have not been measured.

## Platform capabilities

| Capability | Implementation | Evidence status |
|---|---|---|
| Synthetic renewable-energy data | Deterministic plants, equipment, telemetry, weather, events, tariffs, and operations data | `REPRESENTATIVE_SYNTHETIC` |
| ETL | Validation, cleaning, incremental-loading, retry, audit, lineage, and Prefect boundaries | `PARTIAL`—production success rate not verified |
| PostgreSQL/TimescaleDB | SQLAlchemy models, Alembic migrations, hypertable and aggregate definitions | `CONFIGURED`; runtime benchmark `NOT VERIFIED` |
| Forecasting | Prophet with expanding-window comparison to Seasonal Naive | `VERIFIED` on representative data; mixed PASS/FAIL |
| Anomaly detection | Isolation Forest, residual, and statistical implementations | False-alert rate `PASS`; effectiveness mostly `NOT VERIFIED` |
| Predictive maintenance | Random Forest failure-risk pipeline | `VERIFIED` evaluation; discrimination criteria `FAIL` |
| Equipment health | Deterministic component score decomposition | Coverage/decomposition `PASS`; confidence `FAIL` |
| Recommendations | Optimization modules plus governed application recommendations | `PARTIAL`; representative source and no durable workflow |
| Governance | Stable IDs, lifecycle, ownership, evidence semantics, audit and financial boundaries | Domain contract `VERIFIED`; persistence `PARTIAL` |
| FastAPI | Typed authenticated read APIs, public health/readiness, and admin status | `VERIFIED` route registration and liveness; database-backed responses require configured persistence |
| Streamlit | 12-page operations, intelligence, and solar demo interface | Existing pages verified; solar demo requires Neon data loaded |
| Testing | Unit, integration, acceptance, end-to-end, performance, security, and UI tests | `VERIFIED` in development environment; DB tests require configuration |

## Architecture

```mermaid
flowchart LR
    S[Representative synthetic sources] --> V[Validation and ETL]
    V --> D[(PostgreSQL / TimescaleDB architecture)]
    V --> A[Analytics and ML]
    D --> A
    D --> API[FastAPI read layer]
    A --> R[Recommendations]
    R --> G[Governance contract]
    G --> UI[Streamlit decision UI]
    DEMO[Deterministic application datasets] --> UI
```

The deployed environment uses the PostgreSQL/TimescaleDB-compatible path shown
above, hosted on Neon. The `data_access.py` demo boundary remains available for
local development without a database connection.
See [system architecture](docs/architecture/SYSTEM_ARCHITECTURE.md).

## Intelligence pipeline

```mermaid
flowchart LR
    F[Forecast context] --> A[Anomaly investigation]
    A --> R[Recommendation review]
    R --> M[Maintenance attention]
```

This is a navigation and decision workflow, not automatic causal lineage.
Shared plant/equipment identity may establish `RELATED_TO`; it does not by
itself establish `DERIVED_FROM`, `TRIGGERED_BY`, or `CAUSED_BY`.

## Application experience

| Group | Page | Purpose |
|---|---|---|
| Overview | Executive Dashboard | Portfolio production, exceptions, and governed priorities |
| Operations | Operations Dashboard | Current operational status and attention queues |
| Operations | Plant Performance | Actual/expected production and plant comparisons |
| Operations | Asset Dashboard | Equipment condition and asset drill-down |
| Operations | Alarms & Incidents | Operational events, response, and downtime context |
| Intelligence | Forecast Dashboard | Forecast series, bounds, and model context |
| Intelligence | Anomaly Dashboard | Detected abnormal behavior and related investigation |
| Intelligence | Maintenance Dashboard | Risk prioritization and equipment-health context |
| Intelligence | Recommendation Center | Governed recommendations, provenance, evidence, and financial availability |
| Platform | Data Quality | Application-dataset validation and quality measures |
| Platform | Administration | Safe platform/configuration information |
| Platform | Solar Performance & Loss Analysis (Demo Data) | India public-data solar performance and estimated loss review |

See the [Streamlit user guide](docs/app/STREAMLIT_USER_GUIDE.md).

## Empirical validation snapshot

| Area | Metric | Actual | Status |
|---|---|---:|---|
| Forecast | MAE improvement vs Seasonal Naive | -66.2719% | `FAIL` |
| Forecast | RMSE improvement | 13.8410% | `PASS` |
| Forecast | WAPE improvement | -66.2719% | `FAIL` |
| Forecast | Absolute bias | 1.8344% | `PASS` |
| Forecast | Interval coverage | 69.0972% | `FAIL` |
| Anomaly | False alerts per asset-day | 0.1667 | `PASS` |
| Anomaly | Precision / recall / F1 / critical recall / delay | No eligible truth events in test scope | `NOT VERIFIED` |
| Maintenance | PR-AUC | 0.007261 | `FAIL` |
| Maintenance | ROC-AUC | 0.515258 | `FAIL` |
| Maintenance | Precision | 0.011364 | `FAIL` |
| Maintenance | Top-5% recall | 0.041667 | `FAIL` |
| Data quality | Completeness / validity | 100% / 99.9573% | `PASS` |
| Data quality | Duplicates / missing records | 0% / 0% | `PASS` |
| Equipment health | Coverage / decomposition | 100% / within 6.94e-18 | `PASS` |
| Equipment health | Confidence | Unsupported | `FAIL` |
| Database | Clean migration and runtime benchmarks | Not executed | `NOT VERIFIED` |

The representative evidence demonstrates engineering and evaluation
infrastructure. It does **not** demonstrate production-scale model performance.

## Quick start

EOIP requires Python 3.12 (`>=3.12,<3.13`). From the repository root on
PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Set a local database password and API token secret in `.env` when exercising
those services. Start the applications with:

```powershell
python -m streamlit run src/eoip/app/main.py
python -m uvicorn eoip.api.app:app --reload --host 127.0.0.1 --port 8000
```

The Streamlit UI can run from its deterministic application data boundary
without PostgreSQL. Database-backed API behavior requires database setup.

## Testing

```powershell
python -m ruff check .
python -m black --check --no-cache --workers 1 .
python -m pytest tests/unit/app -q --basetemp .pytest_tmp_app
python -m pytest tests/ui -q --basetemp .pytest_tmp_ui
python -m pip check
git diff --check
```

For the full suite on Windows, give Prefect a writable repository-local home:

```powershell
$env:PREFECT_HOME = Join-Path (Get-Location) '.prefect_phase_n'
python -m pytest -q --basetemp .pytest_tmp_phase_n
```

Database integration tests skip when `EOIP_DATABASE_URL` is not configured.
See the [testing guide](docs/testing/TESTING_GUIDE.md).

## Solar demo data

The **Solar Performance & Loss Analysis** page uses the public Kaggle dataset
[solar-power-generation-data by Ani Kannal](https://www.kaggle.com/datasets/anikannal/solar-power-generation-data).
It contains generation and weather data from two plants in India over 34 days.
This is not Pakistani plant data; the dashboard applies clearly labeled,
editable Pakistan tariff and operating-threshold assumptions to the Indian
demo dataset.

Set `EOIP_DATABASE_URL` in `.env` (or in the shell) to the Neon/PostgreSQL
connection URL, then run the re-runnable loader from the repository root:

```powershell
python -m pip install -e ".[solar-demo]"
python scripts/load_solar_data.py
python -m streamlit run src/eoip/app/main.py
```

The loader downloads the Kaggle dataset through `kagglehub`, lists the files it
found, prints data-quality information, and replaces the contents of
`solar_generation` and `solar_weather` in one transaction. Configure Kaggle
access for `kagglehub` if prompted. The Streamlit dashboard reads only from
Neon; it does not download source data.

### Assumptions and limitations

- `config/solar_assumptions.py` is the single place to edit assumed values.
  The avoided-grid and export tariff placeholders are PKR 50/kWh and
  PKR 20/kWh; neither is an official Pakistan rate. The other configured
  assumptions are 5% below-median underperformance, daylight irradiation
  above 0.1, a 5% efficiency decline over seven-day first/last windows, module
  temperature above 65 C, and a DC/AC ratio from 8 to 12 for the possible
  tenfold-scale check.
- `AC_POWER` is treated as kW and a 15-minute row represents 0.25 hours;
  reported AC energy is AC power multiplied by that interval.
- Source timestamps have no explicit timezone metadata. They remain naive;
  `local_time_pkt` is intentionally not created because a conversion would
  require guessing the source timezone.
- A plant DC/AC median ratio from 8 to 12 is treated as a possible tenfold DC
  scale issue. Raw DC is retained; only the separate efficiency calculation
  uses the scale factor.
- Downtime is inferred when daylight irradiation exceeds the configured
  threshold and AC output is zero. There are no fault codes in this dataset.
- High-temperature derating and unexplained underperformance are estimates,
  not diagnoses. Unexplained underperformance can include soiling, mismatch,
  shading, or other factors.
- Efficiency decline from the first week to the last week is a soiling-style
  indicator only; it does not confirm dirt or cleaning benefit.
- The input covers only 34 days, does not include Pakistani sites or operating
  conditions, and has no tariff/export settlement or grid-outage attribution.
- Verify the dataset license on Kaggle before reuse.

## Reproducing Phase L evidence

The byte-stable evaluated timestamp command is:

```powershell
.\.venv\Scripts\python.exe scripts\generate_phase_l_evidence.py `
  --evaluated-at 2026-08-27T00:00:00+00:00
```

This writes to `artifacts/evaluation/phase_l/` using seed `20260827`. Do not
regenerate audited artifacts merely to improve results. See
[reproducibility](docs/evaluation/REPRODUCIBILITY.md) and the
[evidence index](docs/evaluation/EVIDENCE_INDEX.md).

## Repository structure

```text
src/eoip/app/          Streamlit application and deterministic data boundary
src/eoip/api/          FastAPI application, schemas, security, and routers
src/eoip/synthetic/    Representative data contracts and generation
src/eoip/etl/          Validation, loading, audit, lineage, and orchestration
src/eoip/database/     SQLAlchemy, repositories, services, and analytics
src/eoip/forecasting/  Forecast models, backtesting, evaluation, and storage
src/eoip/anomaly/      Detection, evaluation, alerts, and storage
src/eoip/maintenance/  Failure risk, health scoring, and prioritization
src/eoip/optimization/ Recommendations and technical/financial boundaries
src/eoip/governance/   Recommendation and financial traceability contracts
scripts/               Evidence and storage verification utilities
tests/                 Unit through end-to-end and performance tests
docs/                  Canonical technical and portfolio documentation
artifacts/evaluation/  Phase K/L evidence artifacts
```

## Current limitations

- Evidence is representative synthetic, not production evidence.
- Prophet failed MAE, WAPE, and interval-coverage criteria.
- Anomaly effectiveness metrics are mostly `NOT VERIFIED` because no eligible
  truth events occurred in the evaluated test period.
- Maintenance discrimination and precision are weak.
- Equipment-health confidence is not calibrated or verified.
- Database migration and query benchmarks remain `NOT VERIFIED`.
- ETL production success rate and recovery behavior remain `NOT VERIFIED`.
- No approved price, currency, cost, or horizon supports monetary conversion.
- Revenue at Risk, ROI, and realized benefit remain `NOT VERIFIED`.
- Recommendation governance writes are not durably persisted.

## Roadmap

- **Phase N — Documentation Closure:** this documentation and portfolio-readiness phase.
- **Phase O — Infrastructure Certification:** clean database, migration, container, API runtime, and performance verification.
- **Phase P — Model Improvement:** improve analytical models without weakening evidence criteria.
- **Phase Q — Final Re-audit:** final end-to-end success-criteria review.

## Documentation

Start with the [documentation index](docs/README.md), or use the
[portfolio case study](docs/portfolio/EOIP_CASE_STUDY.md) and
[interview guide](docs/portfolio/INTERVIEW_GUIDE.md) for a concise walkthrough.
