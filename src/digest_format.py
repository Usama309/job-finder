import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

MAX_CHARS = 1500
_FIELD_MAX = 120
_URL_MAX = 600
_HEALTH_MAX = 300
_DASHES = str.maketrans({"\u2014": "-", "\u2013": "-"})
_BLOCK_SEP = "\n\n"
_LOCATION_LABELS = {"worldwide": "Remote (Worldwide)", "pakistan": "Remote (Pakistan)"}


def clean_text(s: str | None) -> str:
    """Replace em/en dashes with '-' and collapse all whitespace."""
    return re.sub(r"\s+", " ", (s or "").translate(_DASHES)).strip()


def _field(value: str | None, fallback: str = "-") -> str:
    text = clean_text(value)[:_FIELD_MAX].rstrip()
    return text or fallback


def _url(value: str | None) -> str:
    """Drop query and fragment from over-long URLs so one entry can never blow the limit."""
    url = clean_text(value)
    if len(url) <= _URL_MAX:
        return url
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _age(job: dict, now: datetime) -> str:
    ref = job.get("posted_at") or job.get("scraped_at")
    if ref is None:
        return "recently"
    hours = max(0, int((now - _as_utc(ref)).total_seconds() // 3600))
    if hours < 1:
        return "under 1h ago"
    return f"{hours}h ago" if hours < 24 else f"{hours // 24}d ago"


def _job_block(n: int, job: dict, now: datetime) -> str:
    salary = _field(job.get("salary_range"), "Pay not listed")
    location = _LOCATION_LABELS.get(job.get("location_kind"), "Remote")
    easy = " Easy Apply" if job.get("easy_apply") else ""
    return "\n".join([
        f"{n}. {_field(job.get('title'))}",
        f"{_field(job.get('company'))} | {location} | {salary}",
        f"Posted {_age(job, now)} | {_field(job.get('primary_source'))}{easy}",
        _url(job.get("apply_url")),
    ])


def _study_block(n: int, study: dict) -> str:
    return "\n".join([
        f"{n}. {_field(study.get('title'))}",
        f"{_field(study.get('pay'))} | {_field(study.get('length'))} | {_field(study.get('format'))}",
        _url(study.get("url")),
    ])


def _pack(blocks: list[str]) -> list[str]:
    """Fill messages up to MAX_CHARS; blocks are never split."""
    messages: list[str] = []
    current = ""
    for block in blocks:
        if not current:
            current = block
        elif len(current) + len(_BLOCK_SEP) + len(block) <= MAX_CHARS:
            current += _BLOCK_SEP + block
        else:
            messages.append(current)
            current = "(cont.)" + _BLOCK_SEP + block
    messages.append(current)
    return messages


def format_digest(
    jobs: list[dict], studies: list[dict], slot: str, warnings: list[str], now: datetime
) -> list[str]:
    slot = clean_text(slot)
    if jobs:
        blocks = [f"Fresh jobs ({slot}, {len(jobs)} {'match' if len(jobs) == 1 else 'matches'})"]
        blocks += [_job_block(n, job, now) for n, job in enumerate(jobs, 1)]
    else:
        blocks = [f"Fresh jobs ({slot}): no new matches since the last digest."]
    if studies:
        study_blocks = [_study_block(n, s) for n, s in enumerate(studies, 1)]
        study_blocks[0] = f"Paid studies ({len(studies)})\n{study_blocks[0]}"
        blocks += study_blocks
    if warnings:
        health = "Health: " + ", ".join(clean_text(w) for w in warnings)
        if len(health) > _HEALTH_MAX:
            health = health[: _HEALTH_MAX - 3].rstrip() + "..."
        blocks.append(health)
    return _pack(blocks)
