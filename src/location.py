from __future__ import annotations

import json
import re
from pathlib import Path

from src.models import Job

CONFIG_PATH = Path(__file__).parent.parent / "config" / "location.json"
_EXCEPT_CLAUSE = re.compile(r"(?<!\w)(?:except|excluding)(?!\w).*$", re.IGNORECASE)


def load_location_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


def _term_pattern(terms: list[str]) -> re.Pattern:
    """Case-insensitive whole-term match; longest terms first."""
    alts = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.IGNORECASE)


def _leftover(text: str, *term_groups: list[str]) -> str:
    """Text remaining after removing the given terms, punctuation and dashes."""
    for terms in term_groups:
        text = _term_pattern(terms).sub(" ", text)
    return re.sub(r"[\W_]+", "", text)


def classify_location(job: Job, cfg: dict) -> str | None:
    """Keep only jobs open worldwide or to Pakistan.

    Returns "worldwide", "pakistan" or "unspecified" to keep the job, or None
    to drop it.
    """
    location = job.location or ""
    searchable = f"{job.title or ''} {location} {job.description_snippet or ''}"

    if _term_pattern(cfg["restriction_phrases"]).search(searchable):
        return None
    if _term_pattern(cfg["onsite_terms"]).search(location):
        return None

    pakistan = _term_pattern(cfg["pakistan_terms"])
    clause = _EXCEPT_CLAUSE.search(location)
    if clause:
        if pakistan.search(clause.group()):
            return None
        location = location[:clause.start()]

    remote, filler = cfg["plain_remote_terms"], cfg["filler_words"]
    if _term_pattern(cfg["worldwide_terms"]).search(location) and not _leftover(
            location, remote, cfg["worldwide_terms"], filler):
        return "worldwide"
    if pakistan.search(location):
        return "pakistan"
    if _term_pattern(cfg["region_terms"]).search(location) and not _leftover(
            location, remote, cfg["worldwide_terms"], filler, cfg["region_terms"]):
        return "pakistan"
    return "unspecified" if not _leftover(location, remote, filler) else None
