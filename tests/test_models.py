from datetime import datetime
from src.models import Job


def test_job_required_fields():
    job = Job(
        job_id="abc123def456",
        scraped_at=datetime(2026, 5, 13, 14, 0),
        posted_date="2026-05-13",
        title="CRM Engineer",
        company="Acme",
        location="Remote (US)",
        remote_type="Remote",
        employment_type="Full-time",
        salary_range="$90k-$110k",
        skills_tags=["HubSpot", "Zapier"],
        keyword_matched="HubSpot",
        description_snippet="We are looking for...",
        source="LinkedIn",
        url="https://linkedin.com/jobs/123",
    )
    assert job.title == "CRM Engineer"
    assert job.skills_tags == ["HubSpot", "Zapier"]
    assert job.company_website is None
    assert job.recruiter_name is None

