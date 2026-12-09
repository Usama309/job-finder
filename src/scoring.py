from __future__ import annotations

import json
import re
from pathlib import Path

from src.models import Job

CONFIG_PATH = Path(__file__).parent.parent / "config" / "scoring.json"


def load_scoring_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


def _has_term(text: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE) is not None


def fit_score(job: Job, cfg: dict) -> int:
    """Highest single title weight plus every applicable bonus minus penalties."""
    title = job.title or ""
    score = max((w for t, w in cfg["title_weights"].items() if _has_term(title, t)),
                default=0)

    bonus = cfg["bonus"]
    score += bonus.get(job.location_kind or "unspecified", 0)
    contract_text = f"{title} {job.employment_type or ''}"
    if any(_has_term(contract_text, t) for t in cfg["contract_terms"]):
        score += bonus["contract_freelance"]
    if job.easy_apply:
        score += bonus["easy_apply"]
    if (job.salary_range or "").strip():
        score += bonus["salary_listed"]

    penalty = cfg["penalty"]
    if any(_has_term(title, t) for t in penalty["seniority_terms"]):
        score -= penalty["seniority"]
    return max(score, 0)
