# Phase 12: Loader Automation, Dashboard Page 5 and Pipeline Incident

**Project:** India Urban Air Quality Intelligence & Early-Warning System
**Status:** Complete, with open items listed at the end
**Period:** 2026-09-20 to 2026-11-18

## Contents

- [Part A: Loader automation](#part-a-loader-automation)
- [Part B: Dashboard completion, pipeline incident and housekeeping](#part-b-dashboard-completion-pipeline-incident-and-housekeeping)
- [Files added or changed](#files-added-or-changed)
- [Limitations](#limitations)
- [Open items](#open-items)

---

# Part A: Loader automation

## A1. Overview

Ingestion of the three live sources (data.gov.in, OpenAQ, Open-Meteo) has been scheduled since Phase 3. Cleaning and loading into MySQL had remained a manual step since Phase 5. This part adds a single script that carries the newest raw file of each source through cleaning and loading, and registers it as an hourly scheduled task.

## A2. Motivation

A check of the Power BI dashboard showed the "Hours Since Last Update" measure at 595 hours (about 25 days). Task Scheduler status and raw file timestamps showed that all three ingestion tasks had been running throughout. The cause was the manual cleaning and loading step, which had not been run for several weeks. Ingestion was working, but its output was not reaching MySQL.

## A3. Design: `src/loading/run_clean_and_load.py`

For each source the script runs: newest raw JSON, clean, write processed CSV, load into MySQL.

Run from the project root:

```
python -m src.loading.run_clean_and_load
```

Design decisions:

**Existing functions are reused unchanged.** The script imports the cleaning functions from `clean_data_gov_in`, `clean_openaq` and `clean_open_meteo`, and each source's `load_file` from the loader modules. It contains no cleaning or loading logic of its own, so the only new code is orchestration.

**Only the newest raw file is processed.** Each run takes the newest raw file per source, as the cleaners' own `__main__` blocks do, and loads exactly the CSV path the cleaner returns. There is no date argument, so a run that starts just before midnight cannot look in the wrong date folder. For OpenAQ the newest `openaq_latest_*.json` is used; for Open-Meteo the current-conditions CSV is loaded first, then the forecast CSV.

**Each source is isolated.** Each source runs in its own `try/except`. `SystemExit` is caught as well as `Exception`, because a loader that calls `sys.exit()` would otherwise end the whole process and skip the sources after it. A failure is recorded and the remaining sources still run.

**A stale raw file is a failure.** Before processing, the script checks the age of the newest raw file against `STALE_RAW_HOURS = 3`. If the file is older, an `ERROR` is logged and the source is added to the failure list, even if cleaning and loading succeed. A run that succeeds on old input does not show that the pipeline is healthy. The threshold is three hours because ingestion is hourly and occasional late or missed runs are expected.

**Exit codes are propagated.** `main()` returns 0 only if no source failed and no raw file was stale, otherwise 1. The launcher ends with `exit /b %ERRORLEVEL%`, so Task Scheduler's `LastTaskResult` reflects the script's result.

`config/` is inserted first on `sys.path` so that `import config` resolves to `config/config.py` and not to the `config` directory, which Python can treat as a namespace package when the project root is on the path.

### Launcher: `scripts/run_clean_and_load.bat`

```bat
@echo off
cd /d C:\Dev\india-air-quality-intel
set PYTHONUTF8=1
"C:\Dev\india-air-quality-intel\venv\Scripts\python.exe" -m src.loading.run_clean_and_load >> "C:\Dev\india-air-quality-intel\logs\task_scheduler_clean_and_load.log" 2>&1
exit /b %ERRORLEVEL%
```

## A4. Task Scheduler registration

Task name: `AQI - clean and load hourly`.

1. Task Scheduler, then **Create Task...** (not Create Basic Task).
2. General: set the name.
3. Triggers: New, Daily, repeat every 1 hour, duration Indefinitely. Start a few minutes after the ingestion tasks so the newest raw files have already landed.
4. Actions: Start a program, `C:\Dev\india-air-quality-intel\scripts\run_clean_and_load.bat`.
5. Conditions: uncheck **Start the task only if the computer is on AC power**. This is enabled by default on new tasks and prevents the task from starting on battery without reporting an error (see Phase 3).
6. Save.

## A5. Verification

### Log

`logs/task_scheduler_clean_and_load.log` records, for each source, the age of the newest raw file, the cleaning counts and the loader summary. Excerpt from a run:

```
=== clean + load run starting ===
[data_gov_in] newest raw file is 2.1h old: data_gov_in_20260921_1420.json
Done. inserted=0, skipped_duplicate=514, skipped_unknown_city=1486, skipped_unknown_pollutant=0
[openaq] newest raw file is 2.1h old: openaq_latest_20260921_1421.json
Done. inserted=0, skipped_duplicate=127, skipped_idle_station=3, skipped_unknown_pollutant=20
[open_meteo] newest raw file is 2.0h old: open_meteo_20260921_1431.json
=== run finished OK ===
```

`inserted=0` does not by itself indicate a fault. The counts are checked by adding them up: 514 + 1486 = 2000 rows for data.gov.in, and 127 + 3 + 20 = 150 rows for OpenAQ. Every row is accounted for as either a duplicate of an already-loaded reading or a documented exclusion (a city outside the target set, an idle station, or OpenAQ weather readings delivered through the pollutant field).

### Database freshness

Run against the `india_air_quality` database:

```sql
USE india_air_quality;
SELECT 'fact_cpcb_subindex' AS tbl, MAX(timestamp_local) AS max_ts, COUNT(*) AS n FROM fact_cpcb_subindex
UNION ALL SELECT 'fact_openaq_concentration', MAX(timestamp_local), COUNT(*) FROM fact_openaq_concentration
UNION ALL SELECT 'fact_weather_observations', MAX(timestamp_local), COUNT(*) FROM fact_weather_observations
UNION ALL SELECT 'fact_weather_forecast', MAX(forecast_timestamp_local), COUNT(*) FROM fact_weather_forecast;
```

Results at two points:

| Table | 2026-09-21 | | 2026-09-22 | |
|---|---|---|---|---|
| | Max timestamp | Rows | Max timestamp | Rows |
| `fact_cpcb_subindex` | 2026-09-21 13:00 | 2,110 | 2026-09-22 09:00 | 2,665 |
| `fact_openaq_concentration` | 2026-09-17 20:00 | 167 | 2026-09-21 21:00 | 207 |
| `fact_weather_observations` | 2026-09-21 14:30 | 44 | 2026-09-22 15:00 | 77 |
| `fact_weather_forecast` | 2026-09-21 23:00 | 792 | 2026-09-22 23:00 | 1,056 |

`fact_weather_forecast` holds future forecast hours, so its maximum timestamp is later than the load time.

### Unattended execution

Two `Get-ScheduledTaskInfo` checks both reported `NextRunTime` as 15:38:21 on 2026-09-22. The log then showed a complete run at 15:38:34, which was not started manually.

## A6. Issues found during verification

### Stale ingestion detected on 2026-09-22

The 15:38 run ended with:

```
=== run finished WITH FAILURES: data_gov_in (stale raw input); openaq (stale raw input) ===
```

The raw folders showed data.gov.in files at 09:52, 09:56 and 09:59 and none after, and OpenAQ files at 10:11 and 10:12 plus a locations-only file at 13:11. `LastTaskResult` for both ingestion tasks was `3221225786` (`0xC000013A`, process terminated externally). Open-Meteo was current and its data loaded (11 observation rows and 264 forecast rows inserted).

The pattern is consistent with the machine being asleep or logged off, which is the known limitation recorded in Phase 3. The sleep or logoff itself was not confirmed from system logs. The stale-input check reported the gap as designed.

### Log encoding

Warnings containing an em dash (for example `Unknown pollutant 'WIND_SPEED' - skipping row`) appeared as `'WIND_SPEED' ? skipping row` in the redirected log. When Python runs under Task Scheduler with no console, it uses the system's legacy code page for standard output. Adding `set PYTHONUTF8=1` to the launcher fixed this; later log output showed the dash correctly. No cleaning or loading code was changed.

### Query run against the wrong database

A freshness query returned zero rows for all four fact tables a few minutes after the log had reported 275 rows inserted. Because the two results contradicted each other, the connection was checked rather than the pipeline. `SELECT DATABASE()` showed the session was not using `india_air_quality`. After `USE india_air_quality;` the query returned the figures in the table above. This is the same kind of problem as the database-name mismatch in Phase 8.

### OpenAQ staleness: revised conclusion

On 2026-09-21 `fact_openaq_concentration` had a maximum timestamp of 2026-09-17 20:00, even though the newest raw OpenAQ file was only about two hours old and loading it produced 127 duplicates and no inserts. That was first read as the 20-station sample having stopped reporting.

A later check showed the maximum timestamp had advanced to 2026-09-21 21:00 (40 new rows), so the sample reports intermittently and had not stopped. The staleness seen on 2026-09-22 coincides with the ingestion gap described above. The earlier conclusion was too strong. No change to `SAMPLE_STATION_COUNT` is planned. Freshness will continue to be monitored through the existing checks.

---

# Part B: Dashboard completion, pipeline incident and housekeeping

Part B covers the remaining Phase 12 work: a fifth Power BI page for the early-warning results, fixes to the existing pages, a multi-week interruption of the live pipeline, and cleanup of the SQL files, scheduled-task accounts and repository.

## B1. Power BI Page 5: Early Warning & Model Governance

### Data and relationships

`fact_early_warnings` (2,115 rows, Phase 11) was imported into the existing model. `fact_kaggle_anomaly_flags` (74,826 rows, Phase 9) was imported at first and removed later, because no visual or measure used it (see B2).

| From | To | Cardinality | Filter direction |
|---|---|---|---|
| `fact_early_warnings[city_id]` | `dim_city[city_id]` | Many-to-one | Single |
| `fact_early_warnings[target_date]` | `DateTable[Date]` | Many-to-one | Single |

- `target_date` is the active date relationship, since the page describes when a warning applies and not when it was issued. `reading_date` is not related to `DateTable`. A second, inactive relationship can be added later with `USERELATIONSHIP` if issue-date views are needed.

### Page contents

| Element | Purpose |
|---|---|
| Banner | States that the page is a retrospective view of the Jan to Jul 2020 test window, not a live feed |
| KPI cards | Triggered warnings, new episodes (onsets), continuing days |
| Reliability donut | Triggered warnings by reliability tier |
| Episode chart | New episodes and continuing days by city |
| Warning grid | Triggered warnings only, coloured by reliability tier, newest first |
| Governance table | Model used per city and Phase 10 Alert-tier recall |
| Horizon slicer | 1-day / 3-day tiles, default 1-day |

The page reuses the existing synced `city_name` slicer. The horizon slicer is new.

### Measures

```dax
EW Triggered Days =
CALCULATE(COUNTROWS(fact_early_warnings), fact_early_warnings[triggered] = TRUE())

EW New Episodes =
CALCULATE(COUNTROWS(fact_early_warnings),
    fact_early_warnings[triggered] = TRUE(),
    fact_early_warnings[is_new_episode] = TRUE())

EW Continuing Days =
CALCULATE(COUNTROWS(fact_early_warnings),
    fact_early_warnings[triggered] = TRUE(),
    fact_early_warnings[is_new_episode] = FALSE())

Warning Reliability Color =
VAR t = SELECTEDVALUE(fact_early_warnings[reliability_tier])
RETURN SWITCH(TRUE(),
    t = "reliable",         "#2E7D32",
    t = "known_unreliable", "#F9A825",
    t = "unvalidated",      "#9E9E9E",
    "#FFFFFF")

Reliability Tier Display =
VAR t = SELECTEDVALUE(fact_early_warnings[reliability_tier])
RETURN SWITCH(TRUE(),
    t = "reliable",         "Reliable",
    t = "known_unreliable", "Known Unreliable — Review",
    t = "unvalidated",      "Unvalidated — No Severe History",
    BLANK())
```

Also added: `EW Reliable Triggered`, `EW Known Unreliable Triggered` and `EW Unvalidated Triggered`, which count triggered rows per tier for the donut, and a `Horizon Label` calculated column (`1-day` / `3-day`).

### Design decisions

- **Three reliability colours.** Green is reliable (Patna). Amber is known unreliable (Delhi, Lucknow), meaning recall was measured and found weak. Grey is unvalidated (Bengaluru, Chennai, Hyderabad, Mumbai), meaning no severe days occurred in the test window, so recall could not be measured. These are different kinds of uncertainty and are not merged into one colour.
- **NULL handling.** Six rows have a NULL `warning_label` (a known Mumbai 3-day gap). The grid shows the raw column, and the tier text falls through to `BLANK()`. No branch returns a default label, which avoids the NULL-to-default errors found in Phase 7 and Phase 11.
- **Governance table is static.** It is a manually entered table (`Model Governance Reference`) holding the Phase 10 results. Recomputing Alert-tier recall in DAX would duplicate logic that had already produced two default-case defects. A caption on the page states that the figures are Phase 10 results and not live calculations.
- **Visuals already present elsewhere were not repeated.** The existing Alerts page (live data.gov.in threshold alerts) is separate from this page (forecast-based warnings), and the two are titled differently.

### Verification against Phase 11

With the horizon slicer set to 1-day:

| Check | Phase 11 | Page 5 |
|---|---|---|
| Triggered | 26 + 11 + 38 = 75 | 75 |
| New episodes | 9 + 6 + 6 = 21 | 21 |
| Continuing days | 17 + 5 + 32 = 54 | 54 |
| Reliable / known unreliable | 38 / 37 | 38 / 37 |
| Patna onsets / continuing | 6 / 32 | 6 / 32 |
| Delhi onsets / continuing | 9 / 17 | 9 / 17 |
| Lucknow onsets / continuing | 6 / 5 | 6 / 5 |

With the slicer cleared, the page shows 144 triggered, 34 new episodes and 110 continuing days, matching Phase 11. Exact agreement also indicates the relationships are not producing duplicate matches. Before a default horizon was set, all visuals showed both horizons combined.

## B2. Changes to the existing pages

| Page | Change |
|---|---|
| Overview | `Cities Monitored` changed from `DISTINCTCOUNT` to `DISTINCTCOUNTNOBLANK` on `dim_station[city_id]`. It showed 12 because a NULL `city_id` (OpenAQ stations) was counted as a value, and now shows 11. |
| Overview | Added a data-quality note: Ahmedabad's average comes from one station (Maninagar, GPCB, `GJ001`) with values above the 0-500 scale. The note is a text box and does not link to the Data Quality page. |
| Live Snapshot | Removed the subtitle on the sub-index / wind chart. It said the two sources had no overlapping dates because of manual loading, which no longer held after Part A. |
| Live Snapshot | Limited the same chart to a recent date window, since it gained a bar per day without bound. The line uses linear interpolation. |
| Live Snapshot | Severity donut recoloured on the AQI scale (Good dark green through Severe purple). It had Good in blue and Poor in green. |
| Overview | The readings card reads "Readings (last 7 days)". `Hours Since Last Update` is coloured by age, green at or below the 3-hour stale limit. |
| Overview | The Ahmedabad note now also covers the Avg Historical Daily AQI card: 185.85 with GJ001, 181.10 without it. GJ001 contributes 1,334 of 76,160 daily readings, with a mean of 452 and a maximum of 2,049. |
| Overview | Removed the `Total Historical Records` measure. The card had already gone from the page. |
| Alerts | The active-alerts table shows the top stations by maximum sub-index (one row per station) instead of every reading above the threshold, which ran to about 14,000 rows. The other visuals carry "(last 7 days)" in their titles and "Alert readings" on their axes. |
| All | Navigation button labels now have spaces around the ampersand. The Page 5 banner punctuation was fixed. |

`Hours Since Last Update` is unchanged. It is based on `Latest Data Timestamp = MAX(fact_cpcb_subindex[timestamp_local])`, so it measures data.gov.in only and does not reflect OpenAQ or Open-Meteo freshness. Per-source freshness measures have not been built.

### Dashboard size and the 7-day window

By November the report file was about 22 MB, and each refresh reloaded all of `fact_cpcb_subindex`: 95,420 rows, growing by about 570 rows per hourly load. The severity donut, the alert table and the alert counts therefore described everything ever loaded, although their titles said "today" or "active".

Changes:

- `fact_cpcb_subindex` keeps only the latest 7 days of data, measured back from its newest row. Measuring from the newest row means the report does not go empty if the laptop is off for several days. A 30-day window was considered and rejected: at about 570 rows an hour it could hold more rows than the table did before.
- `fact_kaggle_anomaly_flags` and `fact_weather_forecast` were removed from the report. No visual or measure used them. The data stays in MySQL.
- Unique ID columns that no visual used were removed. The largest was `reading_id` in `fact_kaggle_historical` (1.14 million distinct values).
- Live-page titles say "(last 7 days)".

Result: the report file went from about 22 MB to 5.7 MB, and the live totals stay near 30,000 readings instead of growing. The OpenAQ table in the report is not windowed (about 6,600 rows, growing by roughly 600 to 700 a day on recent refreshes), so the file size should be checked monthly.

## B3. Pipeline incident, 2026-09-25 to 2026-10-26

The `Hours Since Last Update` card rose from 24 to 279 hours over about two weeks. Several separate problems contributed, and further interruptions followed after the data.gov.in feed recovered. The full record is in `docs/DATA_SOURCES_LOG.md`.

### B3.1 Task Scheduler configuration and accounts (resolved)

The three ingestion tasks were set to "Run only when user is logged on". `LastTaskResult` was `0x800710E0` for the ingestion tasks and `0xC000013A` for the clean-and-load task. Changing a task to "Run whether user is logged on or not" failed with "One or more of the specified arguments are not valid." Setting "Configure for" to Windows 10 did not help, and a blank account password was ruled out.

Phase 3 saw the same message when saving "restart on failure" and "wake the computer to run". So the fault may have been saving any change to a task under that account, but this was not verified.

**First fix (temporary).** A local Windows account named `aqi_loader` was created and the tasks were set to run as that account. Windows then reported that the account needed the "Log on as a batch job" right. This is Windows Home, so `secpol.msc` is not installed and the "Backup Operators" group does not exist (`net localgroup` error 1376). Making `aqi_loader` an Administrator, which holds the right by default, let the tasks save, and `LastTaskResult` returned to `0x0`. The Windows account shared a name with the MySQL user `aqi_loader` but was unrelated to it.

**Second fix (final).** The tasks were later moved back to the regular account:

- `Get-LocalUser` showed `SNUHITH` is a local account (`PrincipalSource: Local`), not a Microsoft account.
- `runas /user:SNUHITH cmd` returned error 1326 with the wrong password, and a later attempt to save a task returned "Task Scheduler cannot apply your changes: the user account is unknown, the password is incorrect, or the user account does not have permission to modify the task." Both are consistent with the wrong password being entered. The cause of the first "arguments not valid" error was not established.
- With the correct Windows sign-in password, Open-Meteo was switched first and produced a scheduled file. The other three tasks followed one at a time on 2026-10-25.
- All four tasks now run as `SNUHITH` with "Run whether user is logged on or not" (`LogonType: Password`). The Windows `aqi_loader` account was deleted on 2026-10-25. The MySQL user `aqi_loader` and `.env` were not affected, and clean-and-load runs after the deletion connected to the database without error.

**Battery conditions.** `StopIfGoingOnBatteries` was `True` on all four tasks although the Conditions tab showed the box unticked. The box is greyed out while "Start the task only if the computer is on AC power" is off, but the stored value stays `True`. After the account switch, `Get-ScheduledTask` showed `Stop=False Disallow=False` on all four tasks.

### B3.2 data.gov.in API unreachable (resolved, cause unknown)

The last good file before the outage is `data_gov_in_20260925_0952.json`.

Connectivity checks from the host during the outage:

| Target | Result |
|---|---|
| `api.data.gov.in:443` (164.100.61.198) | TCP connect and ping failed |
| `www.data.gov.in:443` | Connected |
| `cpcb.nic.in:443` | Connected |

The Windows proxy settings were off and no outbound firewall rule blocked the host, which limits the fault to the API host. The error returned by `fetch_data_gov_in.py` changed over time:

| Date | Error |
|---|---|
| 2026-09-25 to 2026-10-05 | Connection refused (`WinError 10061`) |
| 2026-10-06 00:09 | DNS resolution failure (same second as an Open-Meteo failure; OpenAQ succeeded 14 minutes later) |
| 2026-10-06 01:47 | `502 Bad Gateway` |
| 2026-10-06 06:27 | Read timeout (30 s) |
| 2026-10-07 and 2026-10-09 | Connection refused |
| 2026-10-12 20:56 | First successful fetch (full response, about 735 KB) |

A connection-level failure occurs before the API key is evaluated, so the outage was not caused by credentials. The outage lasted about 17.5 days. A connection test also succeeded from the home network after recovery, so the failures were not specific to the other network used for some tests. The server-side cause is not known.

From 2026-10-13 the scheduled task wrote full responses again (for example `data_gov_in_20261013_2252.json`, written five seconds after the 22:52:17 trigger). `fact_cpcb_subindex` has no rows for 2026-09-26 to 2026-10-11, and the gap is not back-filled, because only the newest raw file is processed and the API has no history endpoint.

### B3.3 Interruptions caused by the laptop (not pipeline faults)

The stale-input check flagged all three sources at the same time on several occasions. Three independent APIs stalling together points at the host. System log events identified the cause for some of them:

| When | What the logs show | Cause |
|---|---|---|
| 2026-10-08 23:20 to 2026-10-09 11:45 (12.6 h) | Event 1074 at 23:20:23; sleep intervals that day were 2 to 3 seconds | Laptop shut down |
| 2026-10-13 17:21 to about 20:05 | Event 1074 at 17:21:11; scheduled runs at 17:06 and 17:10 also left no files | Laptop shut down; the earlier misses were not checked |
| 2026-10-13 about 23:30 to 2026-10-14 09:31 | Stale at 09:38; newest raw files 23:26 to 23:27 | Laptop not running; cause not checked |
| 2026-10-26 03:35 to about 12:59 | Event 1074 at 03:34:58 | Laptop shut down |
| 2026-10-17 about 17:00 to 20:00 | All four tasks missed several hourly triggers; no Kernel-Power sleep events in the window | Cause not established |

The 2026-10-17 interruption also hit the three tasks that were still running as `aqi_loader`, so the account switch cannot explain it. The task counts are from raw file times: Open-Meteo missed 18:06 and 20:06, OpenAQ missed 18:11, data.gov.in missed 17:52, 18:52 and 19:52, and clean-and-load missed 17:38 and 18:38.

Task Scheduler history was disabled during these events, so the scheduler log held nothing for these windows.

The laptop was also off for part of most days, not only on the days above. Between 8 and 15 November `fact_weather_observations` holds 88, 99, 121, 121, 121, 77, 99 and 110 rows per day. With 11 cities per snapshot, that is 7 to 11 of the 24 hourly snapshots a day. On 16 November the raw Open-Meteo files show no snapshot between 03:06 and 19:36. Daily averages on the dashboard are therefore built from part of each day, and the latest day is always partial.

### B3.4 OpenAQ sample irregular (source side, cause not established)

`fact_openaq_concentration` held 359 rows with a maximum timestamp of 2026-10-02 14:00 on 2026-10-07, and 399 rows with a maximum of 2026-10-07 20:00 after the next load. By 2026-10-13 it held 487 rows with readings dated 7, 8, 10 and 12 October (40, 40, 8 and 40 rows; none for 9 and 11 October).

- The 20-station sample did not change: 20 unique station IDs appear across the October logs.
- A search of the raw files for 8 October readings found them only in the two files fetched on 2026-10-13, about five days after their timestamps. The search pattern was a guess and covered only `openaq_latest_*` files, so this is indicative.
- The loader and its duplicate check worked throughout. A fresh raw file with no new readings loads as `inserted=0, skipped_duplicate=127`.

Whether OpenAQ publishes late, or the stations report in bursts, was not established. Readings missed while the laptop was off are lost, because only the newest reading per sensor is kept.

OpenAQ logs `skipped_unknown_pollutant=20` on every run. These are the weather readings (temperature, humidity, wind) OpenAQ delivers through the pollutant field, excluded since Phase 5.

### B3.5 `.env` duplicate keys

| Variable | Finding | Action |
|---|---|---|
| `DATA_GOV_IN_API_KEY` | Defined twice with the same value | Removed the duplicate. No functional effect. |
| `MYSQL_USER`, `MYSQL_PASSWORD` | Defined twice, once for `root` and once for `aqi_loader` | Removed the `root` pair |

`python-dotenv` uses the last occurrence of a repeated key. The loaders were connecting as `aqi_loader` only because that block appeared second. Reordering the file would have switched every loader to `root` without an error and removed the least-privilege restriction from Phase 5. This is the same fault found in Phase 8 for the MySQL variables.

### B3.6 Task refusals (cause not established)

Some task attempts returned `0x800710E0` (2147946720) and left no log line, so Windows refused the task before the script started:

| When | Task | Note |
|---|---|---|
| 2026-10-13 20:06 | clean-and-load | Off its xx:38 schedule; laptop had just come back on |
| 2026-10-14 10:13 | clean-and-load | Off schedule; no log line at that time |
| 2026-10-26 13:10:16 and 14:10:16 | data.gov.in | Off its xx:52:17 trigger |

Scheduled runs worked around each refusal: clean-and-load returned `1` at 10:39 on 14 October (data.gov.in stale) and `run finished OK` at 13:51, 14:38 and 14:39; the data.gov.in task wrote a full file at 13:52:22 on 26 October. The failed attempts cost no data.

What was checked: the two tasks' battery settings were identical, each task has a single trigger, and the two ingestion tasks launch separate `.bat` files (`run_data_gov_in.bat`, `run_openaq.bat`). The earlier refusals each followed a power-on, but the 14 October case is not tight, and the cause remains unproven.

The ingestion scripts exit `0` even when a fetch fails (for example the `getaddrinfo failed` DNS error at 20:11 on 2026-10-17), so a `0` result on an ingestion task shows only that the script ran. The raw files and the log are the reliable evidence.

### B3.7 Verification

`python -m src.loading.run_clean_and_load` was run on 2026-10-09 at 12:18 after the `.env` edit. All three sources loaded without database errors, Open-Meteo inserted 11 current-weather rows and overwrote 264 forecast rows, and the only failure in the summary was data.gov.in (stale raw input). A second load showed the duplicate constraints intact: `fact_weather_observations` went from 759 to 770 rows after a real run.

After the data.gov.in recovery, a manual run at 10:31 on 2026-10-13 inserted 569 rows (`inserted=569, skipped_duplicate=0, skipped_unknown_city=1431`) and the dashboard's freshness card dropped to 1 hour.

After the account switch, the scheduled runs on 2026-10-25 produced these files, at the following times and sizes:

| Task | Trigger | File written | Size |
|---|---|---|---|
| Open-Meteo | xx:06:35 | 22:06:37 | 36,193 B |
| OpenAQ | xx:10:58 | 22:11:12 and 22:12:03 | 1.3 MB and 55 KB |
| data.gov.in | xx:52:17 | 22:52:23 | 735,525 B |
| clean-and-load | xx:38:22 | `run finished OK` at 22:38:24 | n/a |

A repeat check on 2026-10-26 found the same pattern at 13:06, 13:11, 13:38 and 13:52, and clean-and-load finished OK at 14:38 after the Windows account was deleted. The log continued to show the data.gov.in API key as `***REDACTED***`. The signed-out case was not tested.

## B4. SQL and repository housekeeping

### `sql/create_schema.sql`

The file already contained `fact_kaggle_anomaly_flags` and `fact_early_warnings`, taken from `SHOW CREATE TABLE` output. Changes made:

- `dim_station.city_id` changed from `NOT NULL` to `NULL`, matching the live schema. The old definition would have failed on the first OpenAQ station.
- The `ALTER TABLE` statements (OpenAQ `sensor_id`, `source_system` widening) folded into the `CREATE TABLE` statements, so the file reads top to bottom.
- Pollutant seed inserts merged into one statement in the live order (14 codes).
- Comments rewritten, and a header added stating the file is for an empty database and is not re-runnable.

The two derived tables were checked against `SHOW CREATE TABLE` output for the live database. The older tables were carried over from the previous file. A rebuild comparison against the live schema has not been run (see open items).

Live table counts confirmed through `INFORMATION_SCHEMA`: 3 `dim_` tables and 8 `fact_` tables.

### `sql/analysis.sql`

Comments shortened, leading tabs and a duplicate `USE` removed, a typo in a column alias corrected, and the trailing queries labelled (rows loaded per day, and a freshness check across the four live tables).

### Files removed and files checked

- Deleted untracked scratch files: `scratch_agg.py`, `scratch_verify.py`, `test.py` and `sql/sql file.sql`. A search of the three scripts found no hardcoded credentials. They read secrets from the environment, and none had been committed.
- `sql/create_loader_user.sql` contains a real password. `git check-ignore` confirmed it is covered by `.gitignore` (line 32), `git ls-files` does not list it, and `git log` shows it has never been committed.
- `git ls-files sql` lists only `analysis.sql` and `create_schema.sql`.

### Documentation

- `docs/DATA_SOURCES_LOG.md`: incident entry added (114 lines, no deletions). A search of the file for password, key and token terms returned descriptions only, with no values.
- `docs/EXECUTIVE_INSIGHTS_REPORT.md`: summary of findings across the project for readers who will not read the phase documents.
- `docs/phases/`: phase documents 1 to 12, without the interview-style material of the earlier versions, which are kept locally and not committed.

---

# Files added or changed

| File | Change |
|---|---|
| `src/loading/run_clean_and_load.py` | New (Part A) |
| `scripts/run_clean_and_load.bat` | New (Part A) |
| `dashboard/India Urban Air Quality Intelligence & Early-Warning System.pbix` | Page 5 added, fixes applied, report slimmed to the latest 7 days of live data (Part B) |
| `sql/create_schema.sql` | Synced with live schema |
| `sql/analysis.sql` | Comments and queries tidied |
| `docs/DATA_SOURCES_LOG.md` | Staleness and OpenAQ findings (Part A), pipeline incident (Part B) |
| `docs/EXECUTIVE_INSIGHTS_REPORT.md` | New |
| `docs/phases/` | Phase documents 1 to 12 |
| `PROJECT_STATE.md` | Kept locally in `files/`, not committed |

# Limitations

- Only the newest raw file per source is processed on each run. Raw snapshots from before the automation, and any hour missed by ingestion, are not backfilled.
- `fact_cpcb_subindex` has no rows for 2026-09-26 to 2026-10-11 (the API outage).
- Polling and loading run only while the host is powered on and awake. The laptop has been shut down overnight or in the evening on several days (8, 13 and 26 October), leaving gaps in all three live sources, and interrupted runs are lost.
- The scheduled tasks run as the regular `SNUHITH` account and store its password. If that password changes, each task must be re-saved with the new one.
- Some task attempts are refused with `0x800710E0` at off-schedule times. Scheduled runs have succeeded around each, but the cause was not established.
- An ingestion task's `LastTaskResult` of `0` does not show that a fetch succeeded.
- Nothing is sent when a run fails. Failures are visible in the log, in the exit code and in Task Scheduler's last result.
- A rerun against an already-loaded raw file inserts nothing. This is safe because of the duplicate constraints, but the log distinguishes it from a source that has stopped updating only through the three-hour stale-input check.
- `Hours Since Last Update` measures data.gov.in only.
- Page 5 is a retrospective view of the 2020 test window. It is not connected to live data.
- The live pages show only the latest 7 days of data.gov.in readings. The OpenAQ table in the report is not windowed.
- The laptop captures only part of each day (7 to 11 of 24 hourly weather snapshots a day in early November), so daily averages are built from part of the day and the latest day is partial.
- Task Scheduler history was disabled during the incident, so gaps in scheduled runs are not recorded by the scheduler.

# Open items

| Item | Status |
|---|---|
| Task refusals (`0x800710E0`) | Cause not established. Enable task history so the next refusal records a reason. |
| OpenAQ sample | Reports irregularly, with readings arriving late. Cause not established. |
| Signed-out test | Not run. Whether the tasks run while no user is signed in has not been verified. |
| PDF export and `.pbix` commit | Pending. The report is 5.7 MB now. Check the size before committing. |
| `create_schema.sql` rebuild check | Build the file into an empty database and compare columns with the live schema. Not yet run. |
| `create_loader_user.template.sql` | Optional public template with a placeholder password. Not yet created. |
| Windows Update active hours | Set, but not confirmed as saved |
| Per-source freshness measures | Not built |
| Repository clean-up | Items found in a read-through of the repo: the UTF-8 setting is missing from the launcher scripts, a hardcoded `.env` path in one script and the notebooks, a too-low size threshold in the health check, ingestion scripts exiting 0 on a failed fetch, doc links into the ignored folder, a trimmed `requirements.txt` and a setup section in the README. Not yet done. |
