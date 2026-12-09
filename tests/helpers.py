from datetime import datetime, timedelta, timezone

from src.filters import compute_job_id
from src.models import Job


def make_job(**overrides) -> Job:
    """Build a Job that passes the window, remote, salary and region filters."""
    now = datetime.now(timezone.utc)
    title = overrides.get("title", "GoHighLevel Specialist")
    company = overrides.get("company", "Acme")
    fields = dict(
        job_id=compute_job_id(title, company),
        scraped_at=now,
        posted_date=now.isoformat(),
        title=title,
        company=company,
        location="Worldwide",
        remote_type="Remote",
        employment_type="Full-time",
        salary_range=None,
        skills_tags=[],
        keyword_matched="GoHighLevel",
        description_snippet="Build CRM automations.",
        source="Remotive",
        url="https://example.com/job/1",
    )
    fields.update(overrides)
    return Job(**fields)


class FakeSource:
    NAME = "Remotive"

    def __init__(self, jobs):
        self.jobs = jobs

    def fetch_combined(self, keywords, time_window_hours):
        return list(self.jobs)


NOW = datetime(2026, 12, 9, 4, 0, tzinfo=timezone.utc)


def make_job_row(n: int, **overrides) -> dict:
    """A scraped_jobs row as the digest selector returns it."""
    row = dict(
        id=n,
        title=f"GoHighLevel Specialist {n}",
        company=f"Company {n}",
        location="Remote",
        location_kind="worldwide",
        salary_range=None,
        posted_at=NOW - timedelta(hours=2),
        scraped_at=NOW - timedelta(hours=1),
        primary_source="Remotive",
        easy_apply=False,
        apply_url=f"https://example.com/jobs/{n}",
        fit_score=80,
    )
    row.update(overrides)
    return row


class FakeCursor:
    """Records the last SQL and params; returns canned rows."""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.sql = ""
        self.params = None
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params
        self.executed.append((sql, params))

    def fetchall(self):
        return list(self.rows)


class FakeConn:
    def __init__(self, cursor: FakeCursor | None = None):
        self.cur = cursor or FakeCursor()
        self.commits = 0
        self.closed = False
        self.rollbacks = 0

    def cursor(self, **kwargs):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True
