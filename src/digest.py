from __future__ import annotations

import logging
import sys
import traceback
from datetime import datetime, timedelta, timezone
from dataclasses import asdict

import psycopg2.extras

from src.digest_format import format_digest
from src.health import NOT_RUNNING_WARNING, failing_sources, stale_health
from src.notify import NtfyClient, redact
from src.scoring import load_scoring_config
from src.studies import (
    fetch_userinterviews_html,
    filter_studies,
    load_studies_config,
    parse_userinterviews,
    upsert_new_studies,
)
from src.supabase_sink import SupabaseSink
from src.whatsapp import deliver

log = logging.getLogger(__name__)

STUDIES_UNAVAILABLE = "studies source unavailable"
HEALTH_UNAVAILABLE = "health check unavailable"
MIN_PAGE_CHARS = 2000
CRASH_BODY_CHARS = 800
SOURCES_FAILING_ALERT_PRIORITY = 5

# scraped_at and posted_at are `timestamp without time zone` holding UTC,
# so `since` is passed as a naive UTC datetime.
_SELECT_JOBS = """
SELECT id, title, company, location, location_kind, salary_range, posted_at,
       scraped_at, primary_source, easy_apply, apply_url, fit_score
FROM scraped_jobs
WHERE alerted_at IS NULL
  AND fit_score >= %(threshold)s
  AND coalesce(posted_at, scraped_at) >= %(since)s
  AND NOT EXISTS (
    SELECT 1 FROM applications a
    WHERE a.job_hash = scraped_jobs.id OR a.job_url = scraped_jobs.apply_url
  )
ORDER BY fit_score DESC, coalesce(posted_at, scraped_at) DESC
LIMIT %(limit)s
"""

_MARK_JOBS = "UPDATE scraped_jobs SET alerted_at = %s WHERE id = ANY(%s)"
_MARK_STUDIES = "UPDATE paid_studies SET alerted_at = %s WHERE id = ANY(%s)"


def connect():
    return SupabaseSink().connect()


def select_jobs(conn, now: datetime, threshold: int, limit: int = 40) -> list[dict]:
    since = (now - timedelta(hours=24)).astimezone(timezone.utc).replace(tzinfo=None)
    params = {"threshold": threshold, "since": since, "limit": limit}
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(_SELECT_JOBS, params)
        return [dict(row) for row in cur.fetchall()]


def mark_alerted(conn, job_ids: list, study_ids: list[str], now: datetime) -> None:
    with conn.cursor() as cur:
        if job_ids:
            cur.execute(_MARK_JOBS, (now, list(job_ids)))
        if study_ids:
            cur.execute(_MARK_STUDIES, (now, list(study_ids)))


def _fresh_studies(conn) -> list:
    cfg = load_studies_config()
    html = fetch_userinterviews_html(cfg["url"])
    parsed = parse_userinterviews(html)
    if len(html) > MIN_PAGE_CHARS and not parsed:
        raise RuntimeError("no study cards parsed")
    return upsert_new_studies(conn, filter_studies(parsed, cfg))


def run_digest(now: datetime, slot: str = "update") -> str:
    conn = connect()
    try:
        jobs = select_jobs(conn, now, load_scoring_config()["threshold"])
        warnings: list[str] = []
        try:
            studies = _fresh_studies(conn)
        except Exception as e:
            log.warning("studies fetch failed: %s", redact(str(e)), exc_info=True)
            conn.rollback()
            studies = []
            warnings.append(STUDIES_UNAVAILABLE)

        try:
            failing = failing_sources(conn, now)
            stale = stale_health(conn, now, exclude=failing)
        except Exception as e:
            log.warning("health check failed: %s", redact(str(e)), exc_info=True)
            conn.rollback()
            warnings.append(HEALTH_UNAVAILABLE)
        else:
            warnings += [f"{name} failing 24h" for name in failing] + stale
            if failing:
                alert = f"Job sources failing: {', '.join(failing)}"
                NtfyClient().send(
                    title=alert, body=alert, priority=SOURCES_FAILING_ALERT_PRIORITY
                )
            if NOT_RUNNING_WARNING in stale:
                NtfyClient().send(
                    title="Job scraper not running",
                    body="No scraper runs in the last 24h. "
                         "Check GitHub Actions workflows are enabled.",
                    priority=SOURCES_FAILING_ALERT_PRIORITY,
                )

        messages = format_digest(jobs, [asdict(s) for s in studies], slot, warnings, now)
        channel = deliver(messages)
        if channel != "failed":
            mark_alerted(conn, [j["id"] for j in jobs], [s.id for s in studies], now)
            conn.commit()
        log.info("digest sent via %s: %d jobs, %d studies, %d warnings",
                 channel, len(jobs), len(studies), len(warnings))
        return channel
    finally:
        conn.close()


def slot_for_hour(hour: int) -> str:
    """Map the UTC start hour to a slot; cron can start late, so allow a few hours."""
    if 3 <= hour <= 6:
        return "9 AM"
    if 15 <= hour <= 18:
        return "9 PM"
    return "update"


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    now = datetime.now(timezone.utc)
    try:
        channel = run_digest(now, slot_for_hour(now.hour))
    except Exception:
        NtfyClient().send(
            title="Job digest CRASHED",
            body=redact(traceback.format_exc())[-CRASH_BODY_CHARS:],
            priority=SOURCES_FAILING_ALERT_PRIORITY,
        )
        return 1
    return 1 if channel == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
