from __future__ import annotations

import json
import os
from collections.abc import Collection
from datetime import datetime, timedelta

_INSERT = """
INSERT INTO scraper_runs
  (workflow, source, run_id, started_at, finished_at, status, event, jobs_new)
VALUES
  (%(workflow)s, %(source)s, %(run_id)s, %(started_at)s, %(finished_at)s,
   %(status)s, %(event)s, %(jobs_new)s)
"""

_SELECT_EVENTS = "SELECT event FROM scraper_runs WHERE started_at > %s"
NOT_RUNNING_WARNING = "scraper has not run in 24h"
_MIN_RUNS_FOR_ZERO_WARNING = 2


def _run_status(counts: dict[str, int], errors: dict[str, str]) -> str:
    if not errors:
        return "success"
    return "failure" if set(counts) | set(errors) <= set(errors) else "partial"


def record_runs(conn, workflow: str, counts: dict[str, int],
                errors: dict[str, str], started_at: datetime,
                finished_at: datetime, upserted: int) -> None:
    """Write ONE scraper_runs row for the whole run; per-source detail is
    stored as JSON in `event` so run-level consumers keep counting runs."""
    params = {
        "workflow": workflow,
        "source": "all",
        "run_id": os.environ.get("GITHUB_RUN_ID") or "local",
        "started_at": started_at,
        "finished_at": finished_at,
        "status": _run_status(counts, errors),
        "event": json.dumps({"counts": counts, "errors": errors}),
        "jobs_new": upserted,
    }
    with conn.cursor() as cur:
        cur.execute(_INSERT, params)
    conn.commit()


def failing_sources(conn, now: datetime, hours: int = 24) -> list[str]:
    """Sources that errored in the window and never succeeded in it."""
    with conn.cursor() as cur:
        cur.execute(_SELECT_EVENTS, (now - timedelta(hours=hours),))
        rows = cur.fetchall()
    errored: set[str] = set()
    succeeded: set[str] = set()
    for (event,) in rows:
        try:
            data = event if isinstance(event, dict) else json.loads(event)
            counts, errors = data["counts"], data["errors"]
            if not isinstance(counts, dict) or not isinstance(errors, dict):
                continue
        except (TypeError, ValueError, KeyError):
            continue
        errored.update(errors)
        succeeded.update(s for s in counts if s not in errors)
    return sorted(errored - succeeded)


def stale_health(conn, now: datetime, hours: int = 24,
                 exclude: Collection[str] = ()) -> list[str]:
    """Warnings for a scraper that is not running, or sources that return nothing.

    Sources in `exclude` (already reported as failing) get no zero-jobs warning."""
    with conn.cursor() as cur:
        cur.execute(_SELECT_EVENTS, (now - timedelta(hours=hours),))
        rows = cur.fetchall()
    if not rows:
        return [NOT_RUNNING_WARNING]
    totals: dict[str, int] = {}
    runs: dict[str, int] = {}
    for (event,) in rows:
        try:
            data = event if isinstance(event, dict) else json.loads(event)
            counts = data["counts"]
            if not isinstance(counts, dict):
                continue
            for source, n in counts.items():
                totals[source] = totals.get(source, 0) + int(n)
                runs[source] = runs.get(source, 0) + 1
        except (TypeError, ValueError, KeyError):
            continue
    return [
        f"{source} returned 0 jobs in 24h"
        for source in sorted(totals)
        if totals[source] == 0 and runs[source] >= _MIN_RUNS_FOR_ZERO_WARNING
        and source not in exclude
    ]
