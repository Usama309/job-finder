from __future__ import annotations

import logging
import os
from typing import List

import psycopg2
import psycopg2.extras

from src.models import Job
from src.posted_at import normalize_posted_at

log = logging.getLogger(__name__)


def job_to_row(job: Job) -> dict:
    """Map a Job to a scraped_jobs DB row dict."""
    url = job.url or ""
    return {
        "id": job.job_id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "remote_type": job.remote_type,
        "employment_type": job.employment_type,
        "salary_range": job.salary_range,
        "skills_tags": job.skills_tags or [],
        "keyword_matched": job.keyword_matched,
        "description_snippet": job.description_snippet,
        "source_platforms": job.source,
        "primary_source": job.source,
        "linkedin_url": url if job.source == "LinkedIn" else None,
        "indeed_url": url if job.source == "Indeed" else None,
        "glassdoor_url": url if job.source == "Glassdoor" else None,
        "apply_url": url,
        "posted_at": normalize_posted_at(job.posted_date),
        "scraped_at": job.scraped_at,
        "easy_apply": bool(getattr(job, "easy_apply", False)),
        "fit_score": job.fit_score,
        "location_kind": job.location_kind,
    }


_UPSERT = """
INSERT INTO scraped_jobs
  (id, title, company, location, remote_type, employment_type, salary_range,
   skills_tags, keyword_matched, description_snippet, source_platforms,
   primary_source, linkedin_url, indeed_url, glassdoor_url, apply_url,
   posted_at, scraped_at, easy_apply, fit_score, location_kind, created_at)
VALUES
  (%(id)s, %(title)s, %(company)s, %(location)s, %(remote_type)s,
   %(employment_type)s, %(salary_range)s, %(skills_tags)s, %(keyword_matched)s,
   %(description_snippet)s, %(source_platforms)s, %(primary_source)s,
   %(linkedin_url)s, %(indeed_url)s, %(glassdoor_url)s, %(apply_url)s,
   %(posted_at)s, %(scraped_at)s, %(easy_apply)s,
   %(fit_score)s, %(location_kind)s, now())
-- On re-scrape we keep the first-seen posted_at/apply_url (COALESCE) and
-- intentionally do NOT touch scraped_at, so it reflects when the job was
-- first discovered rather than the latest re-scrape. easy_apply is sticky:
-- once a job is confirmed Easy-Apply it stays tagged. fit_score and
-- location_kind are refreshed so scores follow config changes; the alert
-- marker column is never written here so a job is only alerted once.
ON CONFLICT (id) DO UPDATE SET
  source_platforms = scraped_jobs.source_platforms,
  posted_at = COALESCE(scraped_jobs.posted_at, EXCLUDED.posted_at),
  apply_url = COALESCE(scraped_jobs.apply_url, EXCLUDED.apply_url),
  easy_apply = scraped_jobs.easy_apply OR EXCLUDED.easy_apply,
  fit_score = EXCLUDED.fit_score,
  location_kind = EXCLUDED.location_kind;
"""


class SupabaseSink:
    """Upserts jobs into the scraped_jobs table. No-op if SUPABASE_DB_URL unset."""

    def __init__(self, db_url: str | None = None):
        self.db_url = db_url or os.environ.get("SUPABASE_DB_URL", "")

    def connect(self):
        return psycopg2.connect(self.db_url)

    def upsert_jobs(self, jobs: List[Job]) -> int:
        if not self.db_url:
            log.warning("SUPABASE_DB_URL not set — skipping Postgres sink")
            return 0
        if not jobs:
            return 0
        rows = [job_to_row(j) for j in jobs]
        conn = self.connect()
        try:
            with conn, conn.cursor() as cur:
                psycopg2.extras.execute_batch(cur, _UPSERT, rows, page_size=100)
            return len(rows)
        finally:
            conn.close()
