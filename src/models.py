from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Job:
    job_id: str
    scraped_at: datetime
    posted_date: Optional[str]
    title: str
    company: str
    location: str
    remote_type: Optional[str]
    employment_type: Optional[str]
    salary_range: Optional[str]
    skills_tags: list[str]
    keyword_matched: str
    description_snippet: str
    source: str
    url: str
    company_website: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_contact: Optional[str] = None
    easy_apply: bool = False
    location_kind: Optional[str] = None
    fit_score: int = 0

