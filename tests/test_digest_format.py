from datetime import timedelta

from src.digest_format import MAX_CHARS, clean_text, format_digest
from tests.helpers import NOW, make_job_row


def test_long_digest_splits_without_breaking_entries():
    jobs = [make_job_row(i) for i in range(40)]
    msgs = format_digest(jobs, [], "9 AM", [], NOW)
    assert len(msgs) > 1 and all(len(m) <= 1500 for m in msgs)
    assert sum(m.count("http") for m in msgs) == 40
    for m in msgs:
        for line in m.splitlines():
            assert not line.startswith("http") or line.startswith("https://example.com/jobs/")


def test_split_keeps_each_entry_whole():
    jobs = [make_job_row(i) for i in range(40)]
    msgs = format_digest(jobs, [], "9 AM", [], NOW)
    for i in range(40):
        holders = [m for m in msgs if f"GoHighLevel Specialist {i}\n" in m]
        assert len(holders) == 1
        assert f"https://example.com/jobs/{i}\n" in holders[0] + "\n"


def test_header_first_and_cont_on_later_messages():
    msgs = format_digest([make_job_row(i) for i in range(40)], [], "9 AM", [], NOW)
    assert msgs[0].startswith("Fresh jobs (9 AM, 40 matches)")
    assert all(m.startswith("(cont.)") for m in msgs[1:])


def test_no_dashes_in_output():
    msgs = format_digest(
        [make_job_row(1, location="Remote — Worldwide", title="GHL — Specialist", salary_range="$3k – $5k")],
        [{"id": 1, "title": "Study — A", "pay": "$10 – $20", "length": "", "format": None, "url": "https://x.test/s"}],
        "9 PM",
        ["scraper — down"],
        NOW,
    )
    assert all("—" not in m and "–" not in m for m in msgs)


def test_empty_digest_message():
    assert format_digest([], [], "9 AM", [], NOW) == ["Fresh jobs (9 AM): no new matches since the last digest."]


def test_age_falls_back_to_scraped_at():
    row = make_job_row(1, posted_at=None, scraped_at=NOW - timedelta(hours=5))
    assert "Posted 5h ago" in format_digest([row], [], "9 AM", [], NOW)[0]


def test_age_in_days_and_naive_datetimes_treated_as_utc():
    naive = (NOW - timedelta(days=3)).replace(tzinfo=None)
    row = make_job_row(1, posted_at=naive)
    assert "Posted 3d ago" in format_digest([row], [], "9 AM", [], NOW)[0]


def test_age_under_one_hour_is_zero_hours():
    row = make_job_row(1, posted_at=NOW - timedelta(minutes=10))
    assert "Posted under 1h ago" in format_digest([row], [], "9 AM", [], NOW)[0]


def test_job_entry_exact_format():
    row = make_job_row(1, salary_range="$3000/mo", easy_apply=True, location_kind="pakistan")
    expected = (
        "Fresh jobs (9 AM, 1 match)\n\n"
        "1. GoHighLevel Specialist 1\n"
        "Company 1 | Remote (Pakistan) | $3000/mo\n"
        "Posted 2h ago | Remotive Easy Apply\n"
        "https://example.com/jobs/1"
    )
    assert format_digest([row], [], "9 AM", [], NOW) == [expected]


def test_location_labels_and_missing_salary():
    worldwide = format_digest([make_job_row(1)], [], "9 AM", [], NOW)[0]
    other = format_digest([make_job_row(1, location_kind="unspecified")], [], "9 AM", [], NOW)[0]
    assert "Company 1 | Remote (Worldwide) | Pay not listed" in worldwide
    assert "Company 1 | Remote | Pay not listed" in other


def test_studies_and_warnings():
    studies = [
        {"id": 1, "title": "Survey A", "pay": "$20", "length": "30 min", "format": "Online", "url": "https://s.test/1"},
        {"id": 2, "title": "Survey B", "pay": "", "length": None, "format": "Zoom", "url": "https://s.test/2"},
    ]
    msgs = format_digest([make_job_row(1)], studies, "9 PM", ["Remotive failed", "RemoteOK slow"], NOW)
    text = "\n".join(msgs)
    assert "Paid studies (2)" in text
    assert "1. Survey A\n$20 | 30 min | Online\nhttps://s.test/1" in text
    assert "2. Survey B\n- | - | Zoom\nhttps://s.test/2" in text
    assert msgs[-1].endswith("Health: Remotive failed, RemoteOK slow")


def test_studies_only_digest_has_no_jobs_header_noise():
    studies = [{"id": 1, "title": "S", "pay": "$1", "length": "1m", "format": "f", "url": "https://s.test/1"}]
    msgs = format_digest([], studies, "9 AM", [], NOW)
    assert msgs[0].startswith("Fresh jobs (9 AM): no new matches since the last digest.")
    assert "Paid studies (1)" in "\n".join(msgs)


def test_warnings_only_when_no_jobs():
    msgs = format_digest([], [], "9 AM", ["Remotive failed"], NOW)
    assert msgs == ["Fresh jobs (9 AM): no new matches since the last digest.\n\nHealth: Remotive failed"]


def test_studies_section_header_not_orphaned_and_limits_hold():
    studies = [
        {"id": i, "title": f"Study {i}", "pay": "$5", "length": "10 min", "format": "Online", "url": f"https://s.test/{i}"}
        for i in range(60)
    ]
    msgs = format_digest([make_job_row(i) for i in range(30)], studies, "9 AM", ["w"], NOW)
    assert all(len(m) <= MAX_CHARS for m in msgs)
    for m in msgs:
        assert not m.rstrip().endswith("Paid studies (60)")
    assert sum(m.count("https://s.test/") for m in msgs) == 60


def test_clean_text():
    assert clean_text("a — b – c\n\n  d\te") == "a - b - c d e"
    assert clean_text(None) == ""


def test_header_plural_for_multiple_matches():
    assert format_digest([make_job_row(1), make_job_row(2)], [], "9 AM", [], NOW)[0].startswith("Fresh jobs (9 AM, 2 matches)")


def test_long_url_drops_query_and_stays_under_limit():
    url = "https://example.com/jobs/7?" + "q=" + "x" * 1400
    msgs = format_digest([make_job_row(7, apply_url=url)], [], "9 AM", [], NOW)
    assert all(len(m) <= MAX_CHARS for m in msgs)
    assert "https://example.com/jobs/7\n" in "\n".join(msgs) + "\n"
    assert "q=" not in "".join(msgs)


def test_short_url_keeps_query():
    url = "https://example.com/jobs/7?ref=abc"
    assert url in format_digest([make_job_row(7, apply_url=url)], [], "9 AM", [], NOW)[0]


def test_many_long_warnings_are_clipped():
    warnings = [f"source {i} " + "failure " * 40 for i in range(30)]
    msgs = format_digest([make_job_row(i) for i in range(5)], [], "9 AM", warnings, NOW)
    assert all(len(m) <= MAX_CHARS for m in msgs)
    health = msgs[-1].splitlines()[-1]
    assert health.startswith("Health: ") and health.endswith("...") and len(health) <= 300
    assert sum(m.count("https://example.com/jobs/") for m in msgs) == 5
