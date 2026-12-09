from datetime import datetime, timezone
from src.models import Job
from src.supabase_sink import job_to_row


def _job(**kw):
    base = dict(
        job_id="abc123", scraped_at=datetime(2026, 5, 13, 14, 0, tzinfo=timezone.utc),
        posted_date="2026-05-13T10:00:00", title="CRM Engineer", company="Acme",
        location="Remote (US)", remote_type="Remote", employment_type="Full-time",
        salary_range="$90k", skills_tags=["HubSpot"], keyword_matched="HubSpot",
        description_snippet="snippet", source="LinkedIn", url="https://li/1",
    )
    base.update(kw)
    return Job(**base)


def test_job_to_row_maps_all_columns():
    row = job_to_row(_job())
    assert row["id"] == "abc123"
    assert row["title"] == "CRM Engineer"
    assert row["company"] == "Acme"
    assert row["source_platforms"] == "LinkedIn"
    assert row["primary_source"] == "LinkedIn"
    assert row["apply_url"] == "https://li/1"
    assert row["linkedin_url"] == "https://li/1"
    # posted_date parsed to a real UTC datetime
    assert row["posted_at"] == datetime(2026, 5, 13, 10, 0, tzinfo=timezone.utc)


def test_job_to_row_unparseable_posted_at_is_none():
    row = job_to_row(_job(posted_date="sometime"))
    assert row["posted_at"] is None


def test_job_to_row_includes_fit_score_and_location_kind():
    job = _job(fit_score=55, location_kind="worldwide")
    row = job_to_row(job)
    assert row["fit_score"] == job.fit_score == 55
    assert row["location_kind"] == job.location_kind == "worldwide"


def test_upsert_refreshes_score_and_never_touches_alerted_at():
    from src.supabase_sink import _UPSERT
    assert "fit_score = EXCLUDED.fit_score" in _UPSERT
    assert "location_kind = EXCLUDED.location_kind" in _UPSERT
    assert "alerted_at" not in _UPSERT


def test_job_to_row_date_only_posted_at_is_none():
    row = job_to_row(_job(posted_date="2026-05-13"))
    assert row["posted_at"] is None


def test_job_to_row_full_timestamp_posted_at_kept():
    row = job_to_row(_job(posted_date="2026-05-13T10:00:00Z"))
    assert row["posted_at"] == datetime(2026, 5, 13, 10, 0, tzinfo=timezone.utc)
