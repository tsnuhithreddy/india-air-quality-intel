# India Urban Air Quality Intelligence & Early-Warning System

An end-to-end data engineering and analytics project for collecting, cleaning, storing, analyzing, and forecasting urban air-quality data across major Indian cities.

## Project Status

**Core pipeline, analytics, and early-warning layers complete** 

Ingestion, cleaning and MySQL storage are built for all four data sources, and automated for the three live ones. Exploratory analysis, anomaly detection, short-term forecasting, and a rule-based early-warning system have all been built, verified against real data, and are documented below. Live-source scoring, a notification layer, and web-published dashboarding remain open extensions (see Roadmap).

## Objective

The project builds a reliable air-quality intelligence pipeline that:

- Collects near-real-time air-quality observations from public data sources.
- Builds a structured historical dataset through scheduled ingestion.
- Cleans and standardizes observations from different sources.
- Stores processed data in a relational MySQL database.
- Identifies unusual air-quality conditions and potential pollution events.
- Forecasts short-term air-quality trends (1-day and 3-day ahead).
- Translates forecasts into an early-warning system with city-specific reliability labeling.
- Provides an analytical Power BI dashboard for monitoring cities and stations.

## Data Sources

### Primary — data.gov.in / CPCB

The primary source is the CPCB real-time air-quality API available through data.gov.in. It provides current observations from monitoring stations across India, polled hourly via an automated scheduled task. Its values are AQI sub-index scores (0–500 health-severity scale), not raw pollutant concentrations — kept in a physically separate database table from OpenAQ's real concentration readings so the two are never confused.

### OpenAQ

OpenAQ v3 is a supporting source, also polled hourly. It reports real concentrations (mostly µg/m³) for a fixed sample of 20 stations. Those numbers can't be compared with data.gov.in's sub-index scores, so the two are stored in separate tables and never merged. OpenAQ's coverage of Indian stations has a known multi-year gap, so it isn't used as historical ground truth.

### Open-Meteo

Open-Meteo provides weather for the 11 cities (current conditions and an hourly forecast), pulled every hour, plus historical daily weather from its Archive API for the Delhi analysis. In Delhi, windier days go with lower AQI, and the link holds inside a single season (correlation about -0.21 over the full year, -0.28 in winter). Temperature looks strongly related over the full year, but that is mostly the calendar: the sign flips inside winter. These are correlations from one city, not proof of cause.

### Kaggle Historical Dataset

A historical Kaggle dataset (2015–2020, verified — not the originally assumed 2015–2024) bootstraps historical analysis, anomaly detection, and forecasting, while the live ingestion pipeline continues collecting new observations. Covers 10 of 11 target cities (Pune has no historical bootstrap).

## Cities in Scope

The initial monitoring scope includes major Indian cities: Delhi, Mumbai, Bengaluru, Hyderabad, Chennai, Kolkata, Pune, Ahmedabad, Lucknow, Jaipur, and Patna.

Downstream analysis layers each work from a validated subset of these 11, for documented, source-specific reasons — e.g. forecasting and the early-warning system operate on 7 cities (a "stable panel" of stations with 6 full years of Kaggle history), excluding Ahmedabad (one known-inconsistent station), Jaipur/Kolkata (no stable-panel stations), and Pune (no Kaggle data at all).

## Architecture

```text
[data.gov.in API]  ──hourly poll (automated)──┐
[Open-Meteo API]   ──hourly poll (automated)──┼──> Raw JSON ──> Cleaning (CSV) ──> Python Loaders ──┐
[OpenAQ API]        ──hourly poll (automated)─┘                                                      │
[Kaggle historical] ──clean_kaggle.py──> 2 CSVs ──> load_kaggle.py ─────────────────────────────────┤
                                                                                                       ▼
                                                                                          MySQL: india_air_quality
                                                                                    (3 dimension + 8 fact tables)
                                                                                                       │
                                                        ┌──────────────────┬──────────────────────────┼──────────────────────────┐
                                                        ▼                  ▼                          ▼                          ▼
                                                  Power BI Dashboard   Jupyter EDA          Anomaly Detection          Forecasting + Early Warning
                                                  (5 pages)            (seasonality,        (median/MAD per city/     (Ridge/persistence router,
                                                                        weather effects)     month, 2.68% flagged)     fact_early_warnings)
```

## Technology Stack

- **Language:** Python 3.13
- **Database:** MySQL 8.0
- **Data & Analysis:** Pandas, NumPy, SQLAlchemy, scikit-learn, statsmodels
- **Visualization:** Matplotlib
- **BI:** Power BI
- **APIs:** data.gov.in/CPCB, OpenAQ, Open-Meteo
- **Automation:** Windows Task Scheduler
- **Version Control:** Git & GitHub

## Repository Structure

```text
india-air-quality-intel/
├── config/              # Project configuration
├── data/                # Local raw, processed, and external data (not committed)
├── dashboard/           # Power BI (.pbix) dashboard file
├── docs/
│   ├── phases/          # Phase-by-phase documentation (Phase 1 to 12)
│   ├── DATA_SOURCES_LOG.md
│   └── EXECUTIVE_INSIGHTS_REPORT.md
├── logs/                # Local pipeline logs
├── notebooks/           # EDA, anomaly detection, forecasting, and early-warning notebooks
├── scripts/             # Task Scheduler launcher scripts
├── sql/                 # Database schema and committed analytical queries
├── src/
│   ├── ingestion/       # API and historical-data ingestion
│   ├── loading/         # Database loading modules (one per source, plus anomaly/warning loaders)
│   ├── monitoring/      # Pipeline health checks
│   ├── processing/      # Data cleaning, anomaly detection, and transformation
│   └── utils/           # Shared utilities (secrets, logging, DB connection)
├── .env.example         # Template for API keys and database settings
├── .gitignore
├── LICENSE
├── requirements.txt           # Packages the pipeline needs
├── requirements-notebooks.txt # Extra packages for the notebooks
└── README.md
```

## Dashboard

`dashboard/` holds the Power BI report (`.pbix`) and a PDF export. Open the `.pbix` in Power BI Desktop (free) to use the slicers and pages. The data inside is a snapshot from the last refresh. Refresh will fail unless you have this project's MySQL database, because the report reads from `localhost:3306`. The map page needs an internet connection.

## Key Design Decisions

- **Scheduled ingestion:** builds historical data from live sources that don't expose the required historical records directly.
- **Source separation:** observations from different providers retain their source-specific meaning — sub-index scores and physical concentrations are never merged into one column.
- **Relational storage:** MySQL provides structured dimensions, facts, keys, and constraints for downstream analysis, with a real least-privilege database user for all loaders.
- **Flag, don't drop:** bad or missing values get boolean flag columns rather than being deleted, preserving the ability to make an informed decision downstream.
- **Check results against the data:** row counts, flag rates and model results were compared with the database or a direct query wherever possible. Several early findings turned out to be wrong (the Kaggle date range, the 2017 Delhi spike) and were corrected in the phase notes, not quietly fixed.
- **Robust statistics over classical decomposition for anomaly detection:** median/MAD per city per calendar month, chosen specifically to avoid distortion from a single already-known bad station and to handle real data gaps without added complexity.
- **Baselines before models:** a naive "tomorrow = today" forecast was proven surprisingly strong before any regression model was built, setting a real, honest bar to beat rather than reporting model accuracy in isolation.
- **Explicit reliability labeling in the early-warning layer:** forecast trust level is reported per city, based on real backtested recall — not presented as uniformly confident across cities with very different amounts of supporting evidence.

## Development Roadmap

- [x] Validate available data sources
- [x] Set up local Python environment and configuration
- [x] Implement live-source ingestion (data.gov.in) with automated scheduling
- [x] Add supporting API ingestion (OpenAQ, Open-Meteo) with automated scheduling
- [x] Build data-cleaning pipelines for all four sources
- [x] Design and build the MySQL relational schema
- [x] Load and verify historical Kaggle data (1.14M+ rows)
- [x] Build the Power BI analytics dashboard
- [x] Exploratory data analysis & time-series analysis
- [x] Build and load a seasonal-baseline anomaly detector
- [x] Build and evaluate short-term (1-day/3-day) AQI forecasting
- [x] Build and load an early-warning system on top of validated forecasts
- [x] Automate cleaning and loading into MySQL via Task Scheduler
- [ ] Extend anomaly/warning scoring to live hourly sources
- [ ] Add a real notification mechanism (the warning table is currently a queryable backtest record, not a live-firing system)
- [ ] Publish the Power BI dashboard to the web

## Important Note on Data

Raw and processed datasets are intentionally excluded from version control. API credentials and other secrets are also kept outside the repository.

## Current Direction

The original roadmap (EDA, anomaly detection, forecasting, early warning) is complete end to end, and the loaders are automated. Open work includes live-source scoring, a notification layer on top of the warning table, and publishing the dashboard. Phase-by-phase documentation is in `docs/phases/`, and a summary of findings is in `docs/EXECUTIVE_INSIGHTS_REPORT.md`.

