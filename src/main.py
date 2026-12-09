from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from src.health import record_runs
from src.filters import is_within_window, is_remote, meets_salary
from src.location import classify_location, load_location_config
from src.notify import NtfyClient, redact
from src.scoring import fit_score, load_scoring_config
from src.relevance import is_relevant, load_exclude_terms, load_relevance_terms
from src.supabase_sink import SupabaseSink


log = logging.getLogger("scraper")
ROOT = Path(__file__).parent.parent
CONFIG_DIR = ROOT / "config"

WINDOW_TO_HOURS = {"1h": 1, "6h": 6, "24h": 24, "3d": 72, "7d": 168, "30d": 720}

# All schedules run in GitHub Actions cloud — zero impact on the user's PC.
#   hourly : free, unlimited global sources
#   6h     : Adzuna (250 calls/month quota)
#   12h    : JSearch (150/month quota; aggregates LinkedIn+Indeed+Glassdoor+ZipRecruiter)
#   daily  : Glassdoor via ScrapingAnt (CF-bypass, ~1000 fetches/month budget)
SCHEDULE_TO_SOURCES = {
    "hourly": ["remotive", "remoteok", "weworkremotely", "linkedin"],
    "6h":    ["adzuna"],
    "12h":   ["jsearch"],
    "daily": ["glassdoor"],
    "all":   ["remotive", "remoteok", "weworkremotely", "adzuna", "jsearch",
              "linkedin", "glassdoor"],
}

# Canonical source NAME per lowercase key — used on error path so counts align.
# These MUST match each source class's NAME attribute exactly.
SOURCE_NAMES = {
    "remotive": "Remotive",
    "remoteok": "RemoteOK",
    "weworkremotely": "WeWorkRemotely",
    "adzuna": "Adzuna",
    "jsearch": "JSearch",
    "linkedin": "LinkedIn",
    "glassdoor": "Glassdoor",
}

# Sources that hit ScrapingAnt's credit budget — keyword count is capped for
# these so a daily run stays inside the free tier.
SCRAPINGANT_SOURCES = {"glassdoor"}


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--window", default="6h", choices=list(WINDOW_TO_HOURS))
    p.add_argument("--sources", default="hourly",
                   choices=list(SCHEDULE_TO_SOURCES))
    return p.parse_args(argv)


def load_keywords() -> list[str]:
    data = json.loads((CONFIG_DIR / "keywords.json").read_text())
    return [k for cat in data["categories"].values() for k in cat]


def load_filters() -> dict:
    return json.loads((CONFIG_DIR / "filters.json").read_text())


def _instantiate(name: str):
    if name == "remotive":
        from src.sources.remotive import RemotiveSource; return RemotiveSource()
    if name == "remoteok":
        from src.sources.remoteok import RemoteOKSource; return RemoteOKSource()
    if name == "weworkremotely":
        from src.sources.weworkremotely import WeWorkRemotelySource; return WeWorkRemotelySource()
    if name == "adzuna":
        from src.sources.adzuna import AdzunaSource; return AdzunaSource()
    if name == "jsearch":
        from src.sources.jsearch import JSearchSource; return JSearchSource()
    if name == "linkedin":
        from src.sources.linkedin import LinkedInSource; return LinkedInSource()
    if name == "glassdoor":
        from src.sources.glassdoor import GlassdoorSource; return GlassdoorSource()
    raise ValueError(f"Unknown source: {name}")


def _keywords_for(src_name: str, all_keywords: list[str]) -> list[str]:
    """ScrapingAnt sources get a capped keyword list to respect the credit
    budget; everything else uses the full list."""
    if src_name in SCRAPINGANT_SOURCES:
        cfg = json.loads((CONFIG_DIR / "countries.json").read_text())
        cap = cfg.get("scrapingant", {}).get("daily_keyword_cap", 2)
        return all_keywords[:cap]
    return all_keywords


def _write_health(sink, workflow, counts, errors, started, ended, upserted):
    """Record the run's health row. Never raises: monitoring must not fail a run."""
    if not sink.db_url:
        return
    try:
        conn = sink.connect()
        try:
            record_runs(conn, workflow, counts, errors, started, ended, upserted)
        finally:
            conn.close()
    except Exception as e:
        log.warning(f"health write failed: {redact(f'{type(e).__name__}: {e}')}")


def run(window: str, sources: str, trigger: str = "manual"):
    started = datetime.now(timezone.utc)
    t0 = time.time()
    hours = WINDOW_TO_HOURS[window]
    keywords = load_keywords()
    filters_cfg = load_filters()
    salary_floor = filters_cfg["salary"]["min_monthly_usd"]
    location_cfg = load_location_config()
    scoring_cfg = load_scoring_config()

    counts: dict[str, int] = {}
    errors: dict[str, str] = {}
    all_jobs = []

    for src_name in SCHEDULE_TO_SOURCES[sources]:
        try:
            src = _instantiate(src_name)
            src_keywords = _keywords_for(src_name, keywords)
            if hasattr(src, "fetch_combined"):
                fetched = src.fetch_combined(keywords=src_keywords, time_window_hours=hours)
            else:
                fetched = []
                for kw in src_keywords:
                    fetched.extend(src.fetch(keyword=kw, time_window_hours=hours))
                    if hasattr(src, "http") and hasattr(src.http, "jitter"):
                        src.http.jitter(low=0.5, high=1.5)
            counts[src.NAME] = len(fetched)
            all_jobs.extend(fetched)
        except Exception as e:
            source_name = SOURCE_NAMES[src_name]
            msg = redact(f"{type(e).__name__}: {e}")
            log.warning(f"{src_name}: {msg}")
            errors[source_name] = msg
            counts[source_name] = 0

    # Filter — time window, remote, salary floor, and the worldwide/Pakistan
    # location rule (which also tags each kept job with its location_kind).
    filtered = []
    for j in all_jobs:
        if not (is_within_window(j, hours) and is_remote(j)
                and meets_salary(j, salary_floor)):
            continue
        j.location_kind = classify_location(j, location_cfg)
        if j.location_kind is not None:
            j.fit_score = fit_score(j, scoring_cfg)
            filtered.append(j)

    # Dedup by job_id
    by_id: dict[str, list] = {}
    for j in filtered:
        by_id.setdefault(j.job_id, []).append(j)
    deduped = [grp[0] for grp in by_id.values()]

    # Only niche-relevant jobs are stored. A Supabase failure raises so main()
    # reports the crash.
    terms = load_relevance_terms()
    exclude = load_exclude_terms()
    niche = [j for j in deduped if is_relevant(j.title, terms, exclude)]
    sink = SupabaseSink()
    upserted = sink.upsert_jobs(niche)
    log.info(f"supabase sink: upserted {upserted}/{len(deduped)} niche jobs")

    ended = datetime.now(timezone.utc)
    _write_health(sink, sources, counts, errors, started, ended, upserted)
    status = "Failed" if (errors and not deduped) else ("Partial" if errors else "OK")
    stats = {
        "started": started.strftime("%Y-%m-%d %H:%M UTC"),
        "ended": ended.strftime("%Y-%m-%d %H:%M UTC"),
        "duration_sec": int(time.time() - t0),
        "trigger": trigger,
        "time_window": window,
        "counts": counts,
        "after_dedup": len(deduped),
        "upserted": upserted,
        "errors": "; ".join(f"{k}: {v}" for k, v in errors.items())[:500],
        "status": status,
    }
    # Per-platform report — pushed to the user's iPhone from GitHub Actions
    # (cloud), so it lands even when the Mac is off.
    ALL_PLATFORMS = ["LinkedIn", "Remotive", "RemoteOK", "WeWorkRemotely",
                     "Adzuna", "JSearch", "Glassdoor"]
    lines = []
    for name in ALL_PLATFORMS:
        if name in counts:
            lines.append(f"{name+':':<16}{counts[name]}")
        else:
            lines.append(f"{name+':':<16}(not in this run)")
    report = (
        f"Trigger: {trigger}  |  Window: {window}\n"
        f"Duration: {stats['duration_sec']}s\n\n"
        "Jobs found per platform:\n"
        + "\n".join(lines)
        + f"\n\nUpserted: {upserted}\n"
        f"Unique after dedup: {len(deduped)}\n"
        f"Errors: {stats['errors'] or 'none'}"
    )
    priority = 5 if status == "Failed" else 3
    NtfyClient().send(
        title=f"Job Scraper {status}: {upserted} upserted",
        body=report, priority=priority,
    )
    return stats


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    args = parse_args()
    trigger = os.environ.get("GITHUB_EVENT_NAME", "manual")
    try:
        run(window=args.window, sources=args.sources, trigger=trigger)
    except Exception:
        traceback.print_exc()
        NtfyClient().send(title="Scraper CRASHED", body=redact(traceback.format_exc())[-800:], priority=5)
        sys.exit(1)


if __name__ == "__main__":
    main()
