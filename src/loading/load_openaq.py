"""
Loads cleaned OpenAQ CSVs (real µg/m³ concentration readings) into MySQL.

Key difference from the data.gov.in loader: OpenAQ rows for idle/non-reporting
stations have no sensor_id, pollutant_id, concentration, or timestamps at all.
These rows still register the station (so we know it exists), but produce no
fact-table row, since a fact row represents a measurement at a point in time,
and there is no measurement to record.
"""

import sys
from datetime import datetime, timedelta, timezone
import pandas as pd
from mysql.connector import Error
from src.utils.db_connector import get_connection
from src.utils.logger import get_logger

logger = get_logger("load_openaq")

# OpenAQ's "latest" endpoint returns each sensor's last value ever reported, even
# if the sensor stopped years ago (rows from 2016 to 2022 were found this way).
# A reading older than this is not a current measurement, so it is not loaded.
# 30 days leaves plenty of room for readings that arrive days late.
MAX_READING_AGE_DAYS = 30


def str_to_bool(value):
    return str(value).strip().lower() == "true"


def wall_clock(value):
    """
    Turn a timestamp such as '2026-09-21 21:00:00+05:30' into the plain
    '2026-09-21 21:00:00' it shows on the clock, with no offset.

    The CSVs carry offsets (+05:30 for local, +00:00 for UTC). MySQL 8.0.19+
    converts a value with an offset into the connection's time zone, which
    turned every UTC value into IST. Dropping the offset stores each column
    exactly as written, whatever the server's time zone is.
    """
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def load_file(csv_path):
    df = pd.read_csv(csv_path)
    logger.info(f"Read {len(df)} rows from {csv_path}")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT pollutant_id, pollutant_code FROM dim_pollutant")
    pollutant_lookup = {code: pid for pid, code in cursor.fetchall()}

    station_lookup = {}  # keyed by OpenAQ's own numeric station_id

    stale_cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=MAX_READING_AGE_DAYS)
    skipped_stale = 0
    inserted = 0
    skipped_duplicate = 0
    skipped_idle_station = 0
    skipped_unknown_pollutant = 0
    warned_pollutants = set()   # unknown pollutant codes already reported once

    for _, row in df.iterrows():
        station_key = str(row["station_id"])  # OpenAQ's own numeric ID, as text for consistency

        if station_key not in station_lookup:
            cursor.execute(
                "SELECT station_id FROM dim_station WHERE source_system = 'openaq' AND source_station_key = %s",
                (station_key,),
            )
            result = cursor.fetchone()
            if result:
                station_lookup[station_key] = result[0]
            else:
                # OpenAQ rows are not tied to one of our 11 dim_city rows directly —
                # city matching for OpenAQ is out of scope for this phase (per Phase 1's
                # note that cross-source station matching is deferred), so city_id is left NULL.
                cursor.execute(
                    """INSERT INTO dim_station
                       (source_system, source_station_key, station_name, city_id, latitude, longitude)
                       VALUES ('openaq', %s, %s, NULL, %s, %s)""",
                    (station_key, row["station_name"], row["latitude"], row["longitude"]),
                )
                station_lookup[station_key] = cursor.lastrowid
        station_id = station_lookup[station_key]

        # Idle station: no timestamp means no real measurement to insert.
        if pd.isna(row["timestamp_local"]) or pd.isna(row["pollutant_id"]):
            skipped_idle_station += 1
            continue

        # Stale reading: a sensor's last-ever value from long ago, not a current measurement.
        reading_utc = pd.to_datetime(wall_clock(row["timestamp_utc"]), errors="coerce")
        if pd.notna(reading_utc) and reading_utc < stale_cutoff:
            skipped_stale += 1
            continue

        pollutant_code = row["pollutant_id"]
        if pollutant_code not in pollutant_lookup:
            # Weather sensors report through the pollutant field on every run;
            # report each code once instead of once per row.
            if pollutant_code not in warned_pollutants:
                logger.warning(f"Unknown pollutant '{pollutant_code}' - skipping its rows")
                warned_pollutants.add(pollutant_code)
            skipped_unknown_pollutant += 1
            continue
        pollutant_id = pollutant_lookup[pollutant_code]

        sensor_id = int(row["sensor_id"]) if pd.notna(row["sensor_id"]) else None

        try:
            cursor.execute(
                """INSERT INTO fact_openaq_concentration
                   (station_id, sensor_id, pollutant_id, timestamp_local, timestamp_utc,
                    concentration_value, unit,
                    flag_negative, flag_sentinel, flag_missing, flag_zero, is_suspicious)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    station_id,
                    sensor_id,
                    pollutant_id,
                    wall_clock(row["timestamp_local"]),
                    wall_clock(row["timestamp_utc"]),
                    row["concentration_value"] if pd.notna(row["concentration_value"]) else None,
                    row["unit"],
                    str_to_bool(row["flag_negative"]),
                    str_to_bool(row["flag_sentinel"]),
                    str_to_bool(row["flag_missing"]),
                    str_to_bool(row["flag_zero"]),
                    str_to_bool(row["is_suspicious"]),
                ),
            )
            inserted += 1
        except Error as e:
            if e.errno == 1062:
                skipped_duplicate += 1
            else:
                raise

    conn.commit()
    cursor.close()
    conn.close()

    logger.info(
        f"Done. inserted={inserted}, skipped_duplicate={skipped_duplicate}, "
        f"skipped_idle_station={skipped_idle_station}, skipped_unknown_pollutant={skipped_unknown_pollutant}, "
        f"skipped_stale={skipped_stale}"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python -m src.loading.load_openaq <path_to_csv>")
        sys.exit(1)
    load_file(sys.argv[1])