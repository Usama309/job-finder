import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from src.health import failing_sources, record_runs, stale_health

T0 = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(minutes=2)


def _conn():
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    return conn, cur


def _inserted(cur):
    assert cur.execute.call_count == 1
    sql, params = cur.execute.call_args.args
    assert "INSERT INTO scraper_runs" in sql
    return params


def test_record_runs_ok_single_row(mocker):
    mocker.patch.dict("os.environ", {"GITHUB_RUN_ID": "999"})
    conn, cur = _conn()
    record_runs(conn, "hourly", {"Remotive": 4, "RemoteOK": 2}, {}, T0, T1, 5)
    p = _inserted(cur)
    assert p["workflow"] == "hourly"
    assert p["source"] == "all"
    assert p["run_id"] == "999"
    assert p["status"] == "success"
    assert p["jobs_new"] == 5
    assert p["started_at"] == T0 and p["finished_at"] == T1


def test_record_runs_run_id_defaults_to_local(mocker):
    mocker.patch.dict("os.environ", {}, clear=True)
    conn, cur = _conn()
    record_runs(conn, "hourly", {"Remotive": 1}, {}, T0, T1, 0)
    assert _inserted(cur)["run_id"] == "local"


def test_record_runs_partial_status():
    conn, cur = _conn()
    record_runs(conn, "hourly", {"Remotive": 4, "RemoteOK": 0},
                {"RemoteOK": "boom"}, T0, T1, 1)
    assert _inserted(cur)["status"] == "partial"


def test_record_runs_all_error_status():
    conn, cur = _conn()
    record_runs(conn, "hourly", {"RemoteOK": 0}, {"RemoteOK": "boom"}, T0, T1, 0)
    assert _inserted(cur)["status"] == "failure"


def test_record_runs_event_round_trips():
    conn, cur = _conn()
    counts = {"Remotive": 4, "RemoteOK": 0}
    errors = {"RemoteOK": "ValueError: bad"}
    record_runs(conn, "hourly", counts, errors, T0, T1, 1)
    assert json.loads(_inserted(cur)["event"]) == {"counts": counts, "errors": errors}


def test_record_runs_commits():
    conn, _ = _conn()
    record_runs(conn, "hourly", {"A": 1}, {}, T0, T1, 0)
    conn.commit.assert_called_once()


def _ev(counts, errors):
    return (json.dumps({"counts": counts, "errors": errors}),)


def _failing(rows):
    conn, cur = _conn()
    cur.fetchall.return_value = rows
    result = failing_sources(conn, T1, hours=24)
    sql, params = cur.execute.call_args.args
    assert "started_at >" in sql
    assert params[0] == T1 - timedelta(hours=24)
    return result


def test_failing_source_with_error_and_no_success_is_returned():
    rows = [_ev({"A": 1, "B": 0}, {"B": "x"}), _ev({"A": 2, "B": 0}, {"B": "y"})]
    assert _failing(rows) == ["B"]


def test_source_that_recovered_is_not_failing():
    rows = [_ev({"B": 0}, {"B": "x"}), _ev({"B": 3}, {})]
    assert _failing(rows) == []


def test_malformed_event_rows_ignored():
    rows = [("schedule",), (None,), ("{}",), ('{"counts": 1}',),
            _ev({"B": 0}, {"B": "x"})]
    assert _failing(rows) == ["B"]


def test_failing_sources_sorted():
    rows = [_ev({"Z": 0, "A": 0}, {"Z": "x", "A": "y"})]
    assert _failing(rows) == ["A", "Z"]


def test_event_given_as_dict_is_accepted():
    rows = [({"counts": {"B": 0}, "errors": {"B": "x"}},)]
    assert _failing(rows) == ["B"]


def _stale(rows, **kw):
    conn, cur = _conn()
    cur.fetchall.return_value = rows
    result = stale_health(conn, T1, **kw)
    assert cur.execute.call_args.args[1][0] == T1 - timedelta(hours=24)
    return result


def test_stale_health_no_runs_means_scraper_not_running():
    assert _stale([]) == ["scraper has not run in 24h"]


def test_stale_health_flags_source_with_zero_in_two_runs():
    rows = [_ev({"A": 3, "B": 0}, {}), _ev({"A": 1, "B": 0}, {})]
    assert _stale(rows) == ["B returned 0 jobs in 24h"]


def test_stale_health_single_run_zero_is_not_flagged():
    assert _stale([_ev({"A": 3, "B": 0}, {})]) == []


def test_stale_health_nonzero_sum_is_healthy():
    assert _stale([_ev({"B": 0}, {}), _ev({"B": 2}, {})]) == []


def test_stale_health_accepts_dict_events_and_skips_malformed():
    rows = [({"counts": {"B": 0}, "errors": {}},), ("schedule",), (None,),
            _ev({"B": 0}, {})]
    assert _stale(rows) == ["B returned 0 jobs in 24h"]


def test_stale_health_excludes_already_failing_sources():
    rows = [_ev({"B": 0}, {"B": "x"}), _ev({"B": 0}, {"B": "y"})]
    assert _stale(rows, exclude={"B"}) == []
