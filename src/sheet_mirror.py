"""Mirror scraped_jobs into a Google Sheet with a "Matches" tab and an "All jobs" tab.

Runs as its own workflow step so a Sheet problem never stops the scraper or the digest.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2.extras

from src.notify import NtfyClient
from src.scoring import load_scoring_config
from src.supabase_sink import SupabaseSink

log = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sheet.json"
PKT = timezone(timedelta(hours=5))
FORMULA_PREFIXES = ("=", "+", "-", "@")
KIND_LABELS = {"worldwide": "Worldwide", "pakistan": "Pakistan", "unspecified": "Remote"}

HEADER = [
    "First seen (PKT)", "Posted (PKT)", "Score", "Title", "Company", "Open to",
    "Location", "Source", "Easy Apply", "Sent to WhatsApp (PKT)", "Apply link",
]

_COLUMNS = """
SELECT title, company, location, location_kind, fit_score, primary_source,
       easy_apply, apply_url, posted_at, scraped_at, alerted_at
FROM scraped_jobs
"""
_ORDER = "ORDER BY coalesce(posted_at, scraped_at) DESC LIMIT %(limit)s"
_MATCHES_SQL = (
    _COLUMNS
    + "WHERE scraped_at >= %(since)s AND fit_score >= %(threshold)s"
    " AND location_kind IS NOT NULL\n"
    + _ORDER
)
_ALL_SQL = _COLUMNS + "WHERE scraped_at >= %(since)s\n" + _ORDER


def load_sheet_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


def _pkt(value) -> str:
    # posted_at/scraped_at are naive UTC; alerted_at is timezone-aware.
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PKT).strftime("%Y-%m-%d %H:%M")


def _text(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text


def build_rows(rows: list[dict]) -> list[list]:
    return [
        [
            _pkt(r["scraped_at"]),
            _pkt(r["posted_at"]),
            "" if r["fit_score"] is None else r["fit_score"],
            _text(r["title"]),
            _text(r["company"]),
            KIND_LABELS.get(r["location_kind"], ""),
            _text(r["location"]),
            _text(r["primary_source"]),
            "Yes" if r["easy_apply"] else "",
            _pkt(r["alerted_at"]),
            _text(r["apply_url"]),
        ]
        for r in rows
    ]


def _fetch(conn, sql: str, params: dict) -> list[dict]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]


def _write_tab(sh, title: str, rows: list[list]) -> None:
    existing = {ws.title: ws for ws in sh.worksheets()}
    ws = existing.get(title) or sh.add_worksheet(title=title, rows=len(rows) + 1, cols=len(HEADER))
    ws.clear()
    ws.update(values=[HEADER] + rows, range_name="A1")
    ws.freeze(rows=1)


def sync_sheet(conn, sh, cfg: dict, threshold: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=cfg["days"])).astimezone(timezone.utc).replace(tzinfo=None)
    params = {"since": since, "threshold": threshold, "limit": cfg["max_rows"]}
    counts = {}
    for title, sql in ((cfg["matches_tab"], _MATCHES_SQL), (cfg["all_tab"], _ALL_SQL)):
        rows = build_rows(_fetch(conn, sql, params))
        _write_tab(sh, title, rows)
        counts[title] = len(rows)
    return counts


def run(sheet_id: str, creds_json: str) -> dict:
    import gspread

    sh = gspread.service_account_from_dict(json.loads(creds_json)).open_by_key(sheet_id)
    conn = SupabaseSink().connect()
    try:
        return sync_sheet(conn, sh, load_sheet_config(), load_scoring_config()["threshold"])
    finally:
        conn.close()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sheet_id = os.environ.get("SHEET_ID", "")
    if not sheet_id:
        log.warning("SHEET_ID not set, skipping sheet sync")
        return 0
    try:
        counts = run(sheet_id, os.environ.get("GOOGLE_SHEETS_CREDS", ""))
    except Exception as e:
        # Only the error type goes out: tracebacks here can carry service-account details.
        log.error("sheet sync failed: %s", type(e).__name__)
        NtfyClient().send(
            title="Job sheet sync failed",
            body=f"Google Sheet sync failed ({type(e).__name__}). Jobs are still saved; see the GitHub Actions log.",
            priority=3,
        )
        return 1
    log.info("sheet synced: %s", counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
