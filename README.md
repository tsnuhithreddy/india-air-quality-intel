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


## Setup and Run

This is how to get the live pipeline running on a fresh machine. It was built and run on Windows with Python 3.13 and MySQL 8.0, and the scheduler launchers are Windows `.bat` files. You need Python 3.13, MySQL 8.0, and free API keys for data.gov.in and OpenAQ (Open-Meteo needs no key). Power BI Desktop is only needed to open the dashboard.

### 1. Get the code and install the packages

```powershell
git clone https://github.com/tsnuhithreddy/india-air-quality-intel.git
cd india-air-quality-intel
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The notebooks need a few more packages: `python -m pip install -r requirements-notebooks.txt`.

On the machine this was built on, `python -m venv venv` failed at the pip step. If that happens to you, create the environment without pip and add pip with the official script:

```powershell
python -m venv venv --without-pip
Invoke-WebRequest https://bootstrap.pypa.io/get-pip.py -OutFile get-pip.py
.\venv\Scripts\python.exe get-pip.py
```

### 2. Add your keys and database settings

Copy `.env.example` to `.env` and fill it in. Keep one line per variable: if a name appears twice, the last one wins without any warning, which has caused trouble in this project before. Use the restricted `aqi_loader` user from step 3, not `root`. `.env` is git-ignored.

### 3. Create the database and the loader user

Run both files as the MySQL root user, for example by opening them in MySQL Workbench:

1. `sql/create_schema.sql` builds the empty database, 3 dimension tables and 8 fact tables. It is meant for an empty database and is not safe to re-run.
2. `sql/create_loader_user.template.sql` creates the restricted user. Copy it to `sql/create_loader_user.sql` (git-ignored), replace the placeholder password, run it, and put the same password in `.env`. The user can read, insert and update rows but cannot drop or delete anything.

Then check the connection from the project folder:

```powershell
python -c "from src.utils.db_connector import get_connection; c=get_connection(); cur=c.cursor(); cur.execute('SELECT DATABASE(), CURRENT_USER()'); print(cur.fetchone()); c.close()"
```

It should print `('india_air_quality', 'aqi_loader@localhost')`.

### 4. Run the pipeline once by hand

```powershell
python src\ingestion\fetch_data_gov_in.py
python src\ingestion\fetch_openaq.py
python src\ingestion\fetch_open_meteo.py
python -m src.loading.run_clean_and_load
python src\monitoring\check_pipeline_health.py
```

Each fetch saves a raw JSON file under `data/raw/`. OpenAQ takes under a minute because it asks for its stations one at a time. If a fetch fails, the script exits with code 1 and saves nothing. The loader cleans the newest raw file of each source and loads it, and ends with `run finished OK`. Running it again on the same files inserts nothing new. The health check exits with code 1 if a source is missing, older than 3 hours, or holds a damaged or empty file.

### 5. Schedule it

Four hourly Windows Task Scheduler tasks run the launchers in `scripts/`: Open-Meteo at xx:06, OpenAQ at xx:10, clean-and-load at xx:38 and data.gov.in at xx:52. Create each with **Create Task** (not Basic Task), untick "Start the task only if the computer is on AC power", and choose "Run whether user is logged on or not". The launchers have the path `C:\Dev\india-air-quality-intel` written into them, so edit the `.bat` files if you cloned the project somewhere else. Phases 3 and 12 in `docs/phases/` explain these settings and the problems they caused. The tasks only run while the computer is on, and hours missed while it is off are not recovered.

### 6. Historical data and analysis (optional)

The Kaggle dataset "Air Quality Data in India" is downloaded by hand into `data/external/kaggle_air_quality_india/`. The commands are:

```powershell
python -m src.processing.clean_kaggle
python -m src.loading.load_kaggle data\processed\kaggle\kaggle_daily_aqi.csv
python -m src.loading.load_kaggle data\processed\kaggle\kaggle_historical_readings.csv
python -m src.processing.detect_anomalies_kaggle
python -m src.loading.load_kaggle_anomalies <path to the CSV that detect_anomalies_kaggle prints>
```

The readings file takes about 20 minutes to load. Forecasting and the early-warning table (Phases 10 and 11) are built in the notebooks, in order, and the early-warning results are loaded with `src/loading/load_early_warnings.py`. Phases 6, 9, 10 and 11 in `docs/phases/` have the details. These history steps are documented from earlier phases and were not re-run for this README.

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

