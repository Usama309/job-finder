from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

_REL_RE = re.compile(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s*ago", re.I)
_DATE_ONLY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def is_date_only(raw: Optional[str]) -> bool:
    """True for a bare YYYY-MM-DD value: a calendar date, not an instant."""
    return bool(raw) and _DATE_ONLY_RE.fullmatch(raw.strip()) is not None


def normalize_posted_at(raw: Optional[str]) -> Optional[datetime]:
    """Parse a source's posted-date string into a UTC datetime, or None.

    Handles ISO 8601 (with/without Z), RFC 2822, relative ('7 days ago',
    '3 hours ago'), and 'today'/'just posted'. A bare YYYY-MM-DD date has no
    time of day, so it returns None (the digest then uses first-seen time).
    Anything else also returns None."""
    if not raw or is_date_only(raw):
        return None
    s = raw.strip()
    low = s.lower()

    if low in ("today", "just posted", "just now", "new"):
        return datetime.now(timezone.utc)
    if low == "yesterday":
        return datetime.now(timezone.utc) - timedelta(days=1)

    m = _REL_RE.search(low)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        delta = {
            "minute": timedelta(minutes=n),
            "hour": timedelta(hours=n),
            "day": timedelta(days=n),
            "week": timedelta(weeks=n),
            "month": timedelta(days=30 * n),
        }[unit]
        return datetime.now(timezone.utc) - delta

    # ISO 8601 datetime
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # RFC 2822
    try:
        return parsedate_to_datetime(s).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None
