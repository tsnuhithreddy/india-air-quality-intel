"""
Health check for the automated ingestion pipeline. Run it any time to see
whether valid data is really landing on schedule. Task Scheduler saying
"success" proves very little, so this looks at the files themselves.

Per source (data.gov.in, OpenAQ latest readings, Open-Meteo):
1. Freshness: how old is the newest raw file (across all dates)?
2. Today's files: big enough, valid JSON, and holding what a real response
   holds (records, station responses, one entry per city).
3. Gaps between today's snapshots.
Plus: any ERROR lines in today's log.

Problems (missing, stale, bad file) make the script exit 1. Warnings (gaps,
incomplete snapshots, ERROR lines in the log) are printed but exit 0, because
a laptop that was switched off causes gaps that are not a fault in the code.
"""
import sys
import os
import json
import glob
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(PROJECT_ROOT, "src", "utils"))
sys.path.append(os.path.join(PROJECT_ROOT, "config"))

import config

NOW = datetime.now()
TODAY = NOW.strftime("%Y-%m-%d")

MAX_GAP_MINUTES = 90        # hourly schedule plus slack; a longer gap is a warning
STALE_AFTER_MINUTES = 180   # same 3-hour rule as run_clean_and_load.py; older is a problem


def validate_data_gov_in(data):
    records = data.get("records") if isinstance(data, dict) else None
    if not records:
        return "problem", "no records in file"
    try:
        total = int(data.get("total"))
    except (TypeError, ValueError):
        total = None
    if total is not None and len(records) < total:
        return "warning", f"holds {len(records)} of {total} records (incomplete snapshot)"
    return None, None


def validate_openaq_latest(data):
    readings = data.get("readings") if isinstance(data, dict) else None
    if not readings:
        return "problem", "no station responses in file"
    return None, None


def validate_open_meteo(data):
    expected = len(config.CITY_COORDINATES)
    if not isinstance(data, list) or len(data) != expected:
        return "problem", f"expected a list of {expected} cities"
    return None, None


# min_bytes are well under what a real file weighs (data.gov.in about 1.4 MB,
# OpenAQ latest about 55 KB, Open-Meteo about 36 KB) but far above an error page.
SOURCES = [
    {"label": "data_gov_in", "folder": "data_gov_in", "glob": "data_gov_in_*.json",
     "min_bytes": 100_000, "validate": validate_data_gov_in},
    {"label": "openaq (latest readings)", "folder": "openaq", "glob": "openaq_latest_*.json",
     "min_bytes": 5_000, "validate": validate_openaq_latest},
    {"label": "open_meteo", "folder": "open_meteo", "glob": "open_meteo_*.json",
     "min_bytes": 10_000, "validate": validate_open_meteo},
]


def parse_timestamp(path):
    """Read the YYYYMMDD_HHMM stamp from the end of a raw file name."""
    parts = os.path.basename(path).replace(".json", "").split("_")
    try:
        return datetime.strptime(parts[-2] + parts[-1], "%Y%m%d%H%M")
    except (ValueError, IndexError):
        return None


def check_source(src):
    """Print the checks for one source and return the number of problems."""
    print(f"\n--- {src['label']} ---")
    problems = 0

    base = os.path.join(PROJECT_ROOT, config.RAW_DATA_DIR, src["folder"])
    stamped = []
    for f in glob.glob(os.path.join(base, "*", src["glob"])):
        ts = parse_timestamp(f)
        if ts is not None:
            stamped.append((ts, f))
    stamped.sort()

    if not stamped:
        print("  [MISSING] No raw files found at all.")
        return 1

    # 1. Freshness: newest file across all dates, so it also works just after midnight.
    newest_ts = stamped[-1][0]
    age_min = (NOW - newest_ts).total_seconds() / 60
    if age_min > STALE_AFTER_MINUTES:
        print(f"  [STALE] Newest file is {age_min / 60:.1f} h old ({newest_ts:%Y-%m-%d %H:%M}).")
        problems += 1
    else:
        print(f"  [OK] Newest file is {age_min:.0f} min old ({newest_ts:%H:%M}).")

    # 2. Today's files.
    todays = [(ts, f) for ts, f in stamped if ts.strftime("%Y-%m-%d") == TODAY]
    if not todays:
        print(f"  [NOTE] No files yet today ({TODAY}).")
        return problems

    print(f"  {len(todays)} file(s) today.")
    bad, warned = [], []
    for ts, f in todays:
        name = os.path.basename(f)
        size = os.path.getsize(f)
        if size < src["min_bytes"]:
            bad.append((name, f"too small ({size} bytes, expected over {src['min_bytes']})"))
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
        except (json.JSONDecodeError, UnicodeDecodeError):
            bad.append((name, "invalid or corrupted JSON"))
            continue
        kind, message = src["validate"](data)
        if kind == "problem":
            bad.append((name, message))
        elif kind == "warning":
            warned.append((name, message))

    if bad:
        print(f"  [PROBLEM] {len(bad)} bad file(s):")
        for name, reason in bad:
            print(f"      {name} - {reason}")
        problems += 1
    if warned:
        print(f"  [WARNING] {len(warned)} file(s) look incomplete (showing last 3):")
        for name, reason in warned[-3:]:
            print(f"      {name} - {reason}")
    if not bad and not warned:
        print("  [OK] Every file parses, is a sensible size and holds real content.")

    # 3. Gaps between today's snapshots.
    stamps = [ts for ts, _ in todays]
    gaps = [(a, b, (b - a).total_seconds() / 60)
            for a, b in zip(stamps, stamps[1:])
            if (b - a).total_seconds() / 60 > MAX_GAP_MINUTES]
    if gaps:
        print(f"  [WARNING] {len(gaps)} gap(s) over {MAX_GAP_MINUTES} min:")
        for a, b, g in gaps:
            print(f"      {a:%H:%M} -> {b:%H:%M} ({g:.0f} min gap)")
    else:
        print(f"  [OK] No gaps over {MAX_GAP_MINUTES} minutes today.")

    return problems


def check_todays_log_for_errors():
    print(f"\n--- Today's log ({TODAY}.log) ---")
    log_path = os.path.join(PROJECT_ROOT, config.LOG_DIR, f"{TODAY}.log")
    if not os.path.exists(log_path):
        print("  [MISSING] No log file found for today.")
        return

    with open(log_path, encoding="utf-8", errors="replace") as f:
        error_lines = [line.strip() for line in f if "| ERROR" in line]

    if error_lines:
        print(f"  [WARNING] {len(error_lines)} ERROR line(s) found (showing last 5):")
        for line in error_lines[-5:]:
            print(f"      {line}")
    else:
        print("  [OK] No ERROR lines today.")


if __name__ == "__main__":
    print(f"=== Pipeline Health Check - {NOW:%Y-%m-%d %H:%M} ===")
    total_problems = sum(check_source(src) for src in SOURCES)
    check_todays_log_for_errors()
    print('\nAlso check separately: Get-ScheduledTaskInfo -TaskName "<your task name>"')
    if total_problems:
        print(f"\nRESULT: {total_problems} source(s) with problems.")
        sys.exit(1)
    print("\nRESULT: no problems found (warnings above, if any, are informational).")
