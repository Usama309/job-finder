from datetime import datetime, timezone
from src.daily_report import shift_window_utc, format_report, PKT


def test_shift_window_is_prev_5pm_to_5am_pkt_in_utc():
    # Report fires 2026-05-21 01:00 UTC (06:00 PKT). Shift = 2026-05-20 17:00 PKT
    # .. 2026-05-21 05:00 PKT  = 2026-05-20 12:00 UTC .. 2026-05-21 00:00 UTC.
    now = datetime(2026, 5, 21, 1, 0, tzinfo=timezone.utc)
    start, end = shift_window_utc(now)
    assert start == datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 5, 21, 0, 0, tzinfo=timezone.utc)


def test_shift_label_uses_start_date_not_end_date():
    # A shift ending 05:00 PKT on the 21st STARTED the evening of the 20th,
    # so the report label must read 2026-05-20 (regression: was using end date).
    now = datetime(2026, 5, 21, 1, 0, tzinfo=timezone.utc)
    start, _ = shift_window_utc(now)
    assert start.astimezone(PKT).strftime("%Y-%m-%d") == "2026-05-20"


def test_format_report_lists_each_person():
    rows = [
        {"name": "Ahmer", "active_min": 222, "resumes": 51, "applied": 12, "off_shift": False},
        {"name": "Abdul Moiz", "active_min": 130, "resumes": 28, "applied": 7, "off_shift": True},
    ]
    text = format_report(rows, "2026-05-20")
    assert "Ahmer" in text and "3h 42m" in text
    assert "51 resumes" in text and "12 applied" in text
    assert "off-shift" in text.lower()  # flagged for Abdul Moiz
