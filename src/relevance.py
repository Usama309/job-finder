"""Niche relevance filter for the dashboard.

The scraper's fetching is unchanged: it still searches every keyword. This
module only decides which jobs reach the Supabase dashboard, so off-niche titles a source returns (e.g. a
LinkedIn search for "automation engineer" surfacing "DevOps Engineer" or a
"QA Test Automation Engineer") are kept out of the team's apply list.

Both lists live in config/keywords.json — the single source of truth, editable
without code changes:
  - "relevance_terms": a title must contain at least one of these to qualify.
  - "exclude_title_terms": a title containing any of these is rejected even if
    it matched a relevance term (e.g. "QA" automation roles vs business automation).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CONFIG = Path(__file__).parent.parent / "config" / "keywords.json"


def load_relevance_terms() -> list[str]:
    data = json.loads(CONFIG.read_text())
    return [t.lower() for t in data.get("relevance_terms", [])]


def load_exclude_terms() -> list[str]:
    data = json.loads(CONFIG.read_text())
    return [t.lower() for t in data.get("exclude_title_terms", [])]


def _matches_any(text: str, terms: list[str]) -> bool:
    # Word-boundary match; allow an optional trailing "s" so plurals match.
    return any(
        re.search(r"(?<!\w)" + re.escape(term) + r"s?(?!\w)", text)
        for term in terms
    )


def is_relevant(title: str | None, terms: list[str], exclude: list[str] = ()) -> bool:
    """True if the title contains a niche term and no excluded term."""
    text = (title or "").lower()
    if not text:
        return False
    if exclude and _matches_any(text, list(exclude)):
        return False
    return _matches_any(text, terms)
