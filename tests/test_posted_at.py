from datetime import datetime, timezone, timedelta
from src.posted_at import is_date_only, normalize_posted_at


def _approx(dt, target, tol_sec=120):
    return abs((dt - target).total_seconds()) <= tol_sec


def test_iso_8601():
    out = normalize_posted_at("2026-05-13T10:00:00")
    assert out == datetime(2026, 5, 13, 10, 0, tzinfo=timezone.utc)


def test_iso_with_z():
    out = normalize_posted_at("2026-05-13T10:00:00Z")
    assert out == datetime(2026, 5, 13, 10, 0, tzinfo=timezone.utc)


def test_date_only_has_no_instant():
    assert normalize_posted_at("2026-05-13") is None
    assert is_date_only("2026-05-13") and is_date_only(" 2026-05-13 ")
    assert not is_date_only("2026-05-13T10:00:00") and not is_date_only(None)


def test_rfc_2822():
    out = normalize_posted_at("Mon, 13 May 2026 10:00:00 +0000")
    assert out == datetime(2026, 5, 13, 10, 0, tzinfo=timezone.utc)


def test_relative_days():
    now = datetime.now(timezone.utc)
    assert _approx(normalize_posted_at("7 days ago"), now - timedelta(days=7))


def test_relative_hours():
    now = datetime.now(timezone.utc)
    assert _approx(normalize_posted_at("3 hours ago"), now - timedelta(hours=3))


def test_today_keyword():
    now = datetime.now(timezone.utc)
    assert _approx(normalize_posted_at("Today"), now, tol_sec=86400)


def test_unparseable_returns_none():
    assert normalize_posted_at("") is None
    assert normalize_posted_at(None) is None
    assert normalize_posted_at("sometime soon") is None
