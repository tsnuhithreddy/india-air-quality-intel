"""
Pulls one live snapshot from the data.gov.in CPCB Real-Time AQI API
and saves it as raw JSON. No cleaning/transformation happens here.
"""
import sys
import os
import json
import time
import requests
from datetime import datetime

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
}

# Allow imports from src/utils and config, regardless of where this script is run from
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(PROJECT_ROOT, "src", "utils"))
sys.path.append(os.path.join(PROJECT_ROOT, "config"))

from secrets_loader import DATA_GOV_IN_API_KEY, redact_secrets
from logger import get_logger
import config

log = get_logger("fetch_data_gov_in")


REQUEST_LIMIT = 2000        # records asked for per request
MAX_PAGES = 10              # safety stop: never loop more than this many requests
PAGE_PAUSE_SECONDS = 1      # be polite to the API between pages


def _fetch_page(offset):
    """Request one page of up to REQUEST_LIMIT records, starting at `offset`."""
    params = {
        "api-key": DATA_GOV_IN_API_KEY,
        "format": "json",
        "limit": REQUEST_LIMIT,
        "offset": offset,
    }
    response = requests.get(
        config.PRIMARY_API_BASE_URL,
        params=params,
        headers=HEADERS,
        timeout=config.REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def fetch_snapshot():
    """
    Fetch every record the API holds, paging with 'offset'.

    The API caps one response at the requested limit and reports the full size
    in 'total' (4,039 when this was checked, against 2,000 returned by a single
    request). The pages are merged into one response with the same shape as
    before, so the cleaner and loaders need no change.
    """
    log.info("Requesting live snapshot from data.gov.in...")

    all_records = []
    first_page = None
    total = None

    for page in range(MAX_PAGES):
        offset = page * REQUEST_LIMIT
        try:
            data = _fetch_page(offset)
        except (requests.exceptions.RequestException, ValueError) as e:
            # ValueError: a 200 response that was not valid JSON
            log.error(f"API request failed at offset {offset}: {redact_secrets(str(e))}")
            break

        records = data.get("records") if isinstance(data, dict) else None
        if not records:
            break

        if first_page is None:
            first_page = data
            try:
                total = int(data.get("total"))
            except (TypeError, ValueError):
                total = None
        elif records[0] == all_records[0]:
            # Same first record as page 1: the API ignored 'offset'. Stop here
            # rather than save the same page several times over.
            log.error(f"Page at offset {offset} repeated the first page; stopping.")
            break

        all_records.extend(records)
        log.info(f"Page {page + 1}: {len(records)} records (running total {len(all_records)}).")

        if total is None or len(all_records) >= total or len(records) < REQUEST_LIMIT:
            break
        time.sleep(PAGE_PAUSE_SECONDS)

    if first_page is None:
        log.error("No records received.")
        return None

    if total is not None and len(all_records) < total:
        log.warning(
            f"Incomplete snapshot: API reports total={total} but only "
            f"{len(all_records)} records were collected."
        )
    log.info(f"Received {len(all_records)} station records (API reports total={total}).")

    first_page["records"] = all_records
    first_page["count"] = len(all_records)
    return first_page


def save_raw_snapshot(data):
    now = datetime.now()
    date_folder = now.strftime("%Y-%m-%d")
    timestamp = now.strftime("%Y%m%d_%H%M")

    out_dir = os.path.join(PROJECT_ROOT, config.RAW_DATA_DIR, "data_gov_in", date_folder)
    os.makedirs(out_dir, exist_ok=True)

    out_path = os.path.join(out_dir, f"data_gov_in_{timestamp}.json")

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    log.info(f"Saved raw snapshot to {out_path}")
    return out_path


if __name__ == "__main__":
    snapshot = fetch_snapshot()
    if snapshot is not None:
        save_raw_snapshot(snapshot)
    else:
        log.error("No data saved due to failed API request.")
        sys.exit(1)  # non-zero so Task Scheduler shows a real failure