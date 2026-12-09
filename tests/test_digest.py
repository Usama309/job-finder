from datetime import datetime, timezone

from src.digest import main, mark_alerted, run_digest, select_jobs, slot_for_hour
from tests.helpers import NOW, FakeConn, FakeCursor, make_job_row

SAMPLE_JOB_COLUMNS = {
    "id", "title", "company", "location", "location_kind", "salary_range",
    "posted_at", "scraped_at", "primary_source", "easy_apply", "apply_url", "fit_score",
}


def _patch_common(mocker, jobs=(), failing=(), stale=(), html="<html></html>", delivered="whatsapp"):
    conn = FakeConn()
    mocker.patch("src.digest.connect", return_value=conn)
    mocker.patch("src.digest.select_jobs", return_value=list(jobs))
    mocker.patch("src.digest.fetch_userinterviews_html", return_value=html)
    mocker.patch("src.digest.failing_sources", return_value=list(failing))
    mocker.patch("src.digest.stale_health", return_value=list(stale))
    deliver = mocker.patch("src.digest.deliver", return_value=delivered)
    mark = mocker.patch("src.digest.mark_alerted")
    return conn, deliver, mark


def test_run_digest_sends_jobs_when_studies_fail(mocker):
    conn, deliver, mark = _patch_common(mocker, jobs=[make_job_row(1)])
    mocker.patch("src.digest.fetch_userinterviews_html", side_effect=TimeoutError())
    assert run_digest(NOW) == "whatsapp"
    sent = "\n".join(deliver.call_args[0][0])
    assert "studies source unavailable" in sent
    mark.assert_called_once()
    assert conn.closed


def test_run_digest_alerts_on_failing_sources(mocker):
    _, deliver, _ = _patch_common(mocker, failing=["LinkedIn"])
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    assert ntfy.return_value.send.call_args.kwargs["priority"] == 5
    assert "LinkedIn" in ntfy.return_value.send.call_args.kwargs["title"]
    assert "LinkedIn failing 24h" in "\n".join(deliver.call_args[0][0])


def test_run_digest_no_ntfy_when_no_failing_sources(mocker):
    _patch_common(mocker)
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    ntfy.return_value.send.assert_not_called()


def test_run_digest_failed_delivery_does_not_mark_alerted(mocker):
    conn, _, mark = _patch_common(mocker, jobs=[make_job_row(1)], delivered="failed")
    assert run_digest(NOW) == "failed"
    mark.assert_not_called()
    assert conn.closed


def test_run_digest_marks_job_ids_and_commits_on_ntfy_fallback(mocker):
    conn, _, mark = _patch_common(mocker, jobs=[make_job_row(1), make_job_row(2)], delivered="ntfy")
    assert run_digest(NOW) == "ntfy"
    args = mark.call_args[0]
    assert args[1] == [1, 2] and args[2] == [] and args[3] == NOW
    assert conn.commits == 1


def test_run_digest_closes_connection_when_select_raises(mocker):
    conn, _, _ = _patch_common(mocker)
    mocker.patch("src.digest.select_jobs", side_effect=RuntimeError("db down"))
    try:
        run_digest(NOW)
    except RuntimeError:
        pass
    assert conn.closed


def test_select_jobs_sql_uses_first_seen_fallback_and_skips_applied():
    cur = FakeCursor()
    select_jobs(FakeConn(cur), NOW, 30)
    sql = cur.sql.lower()
    assert "coalesce(posted_at, scraped_at)" in sql
    assert "applications" in sql and "alerted_at is null" in sql
    assert "job_hash" in sql and "job_url" in sql


def test_select_jobs_never_selects_null_scores():
    cur = FakeCursor()
    select_jobs(FakeConn(cur), NOW, 30)
    sql = cur.sql.lower()
    assert "fit_score >= %(threshold)s" in sql
    assert "coalesce(fit_score" not in sql
    assert cur.params["threshold"] == 30


def test_select_jobs_params_and_columns():
    cur = FakeCursor(rows=[make_job_row(1)])
    rows = select_jobs(FakeConn(cur), NOW, 30, limit=5)
    assert cur.params["limit"] == 5
    assert cur.params["since"] == datetime(2026, 12, 8, 4, 0)
    assert set(rows[0]) == SAMPLE_JOB_COLUMNS
    for col in SAMPLE_JOB_COLUMNS - {"id"}:
        assert col in cur.sql


def test_mark_alerted_updates_both_tables_and_skips_empty():
    cur = FakeCursor()
    mark_alerted(FakeConn(cur), [1, 2], ["ui:a"], NOW)
    assert len(cur.executed) == 2
    assert "scraped_jobs" in cur.executed[0][0] and "paid_studies" in cur.executed[1][0]
    cur2 = FakeCursor()
    mark_alerted(FakeConn(cur2), [], [], NOW)
    assert cur2.executed == []


def test_slot_for_hour():
    assert [slot_for_hour(h) for h in (3, 4, 6, 7, 15, 16, 18, 19, 0)] == [
        "9 AM", "9 AM", "9 AM", "update", "9 PM", "9 PM", "9 PM", "update", "update"]


def test_run_digest_warns_when_page_has_no_parsable_cards(mocker):
    _, deliver, _ = _patch_common(mocker, html="<html><body>" + "x" * 2500 + "</body></html>")
    run_digest(NOW)
    assert "studies source unavailable" in "\n".join(deliver.call_args[0][0])


def test_run_digest_small_empty_page_is_not_a_warning(mocker):
    _, deliver, _ = _patch_common(mocker, jobs=[make_job_row(1)])
    run_digest(NOW)
    assert "studies source unavailable" not in "\n".join(deliver.call_args[0][0])


def test_run_digest_db_error_in_studies_rolls_back_and_still_delivers(mocker):
    html = open("tests/fixtures/userinterviews_studies.html").read()
    conn, deliver, mark = _patch_common(mocker, jobs=[make_job_row(1)], html=html)
    mocker.patch("src.digest.filter_studies", side_effect=lambda s, c: s)
    mocker.patch("src.digest.upsert_new_studies", side_effect=RuntimeError("aborted"))
    assert run_digest(NOW) == "whatsapp"
    assert conn.rollbacks == 1
    sent = "\n".join(deliver.call_args[0][0])
    assert "GoHighLevel Specialist 1" in sent and "studies source unavailable" in sent
    mark.assert_called_once()


def test_main_exits_1_and_alerts_on_crash(mocker):
    mocker.patch("src.digest.run_digest", side_effect=RuntimeError("boom"))
    ntfy = mocker.patch("src.digest.NtfyClient")
    assert main() == 1
    kw = ntfy.return_value.send.call_args.kwargs
    assert kw["title"] == "Job digest CRASHED" and kw["priority"] == 5
    assert "boom" in kw["body"] and len(kw["body"]) <= 800


def test_main_exit_codes_for_delivery(mocker):
    ntfy = mocker.patch("src.digest.NtfyClient")
    mocker.patch("src.digest.run_digest", return_value="failed")
    assert main() == 1
    mocker.patch("src.digest.run_digest", return_value="ntfy")
    assert main() == 0
    ntfy.return_value.send.assert_not_called()


def test_run_digest_not_running_sends_one_priority_ntfy_and_warns(mocker):
    _, deliver, _ = _patch_common(mocker, stale=["scraper has not run in 24h"])
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    send = ntfy.return_value.send
    send.assert_called_once()
    kw = send.call_args.kwargs
    assert kw["title"] == "Job scraper not running" and kw["priority"] == 5
    assert kw["body"] == ("No scraper runs in the last 24h. "
                          "Check GitHub Actions workflows are enabled.")
    assert "scraper has not run in 24h" in "\n".join(deliver.call_args[0][0])


def test_run_digest_failing_and_not_running_send_one_alert_each(mocker):
    _patch_common(mocker, failing=["LinkedIn"], stale=["scraper has not run in 24h"])
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    titles = [c.kwargs["title"] for c in ntfy.return_value.send.call_args_list]
    assert titles == ["Job sources failing: LinkedIn", "Job scraper not running"]


def test_run_digest_zero_job_warning_has_no_ntfy(mocker):
    _, deliver, _ = _patch_common(mocker, stale=["RemoteOK returned 0 jobs in 24h"])
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    ntfy.return_value.send.assert_not_called()
    assert "RemoteOK returned 0 jobs in 24h" in "\n".join(deliver.call_args[0][0])


def test_run_digest_health_error_rolls_back_warns_and_still_delivers(mocker):
    conn, deliver, mark = _patch_common(mocker, jobs=[make_job_row(1)])
    mocker.patch("src.digest.failing_sources", side_effect=RuntimeError("aborted"))
    assert run_digest(NOW) == "whatsapp"
    assert conn.rollbacks == 1
    sent = "\n".join(deliver.call_args[0][0])
    assert "GoHighLevel Specialist 1" in sent and "health check unavailable" in sent
    mark.assert_called_once()


def test_run_digest_logs_summary_without_urls(mocker, caplog):
    import logging
    _patch_common(mocker, jobs=[make_job_row(1)])
    with caplog.at_level(logging.INFO, logger="src.digest"):
        run_digest(NOW)
    line = next(r.getMessage() for r in caplog.records if "digest sent via" in r.getMessage())
    assert line == "digest sent via whatsapp: 1 jobs, 0 studies, 0 warnings"
