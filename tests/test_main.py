import pytest
from src.main import parse_args, run, load_keywords, SCHEDULE_TO_SOURCES
from tests.helpers import FakeSource, make_job


def test_parse_args_defaults():
    a = parse_args(["--window", "6h"])
    assert a.window == "6h"
    assert a.sources == "hourly"


def test_parse_args_manual_all():
    a = parse_args(["--window", "24h", "--sources", "all"])
    assert a.sources == "all"


def test_schedule_to_sources_map():
    assert set(SCHEDULE_TO_SOURCES["hourly"]) == {
        "remotive", "remoteok", "weworkremotely", "linkedin",
    }
    assert SCHEDULE_TO_SOURCES["6h"] == ["adzuna"]
    assert SCHEDULE_TO_SOURCES["12h"] == ["jsearch"]
    assert set(SCHEDULE_TO_SOURCES["daily"]) == {"glassdoor"}
    assert set(SCHEDULE_TO_SOURCES["all"]) == {
        "remotive", "remoteok", "weworkremotely", "adzuna", "jsearch",
        "linkedin", "glassdoor",
    }


def test_load_keywords_returns_flat_list():
    kws = load_keywords()
    assert isinstance(kws, list)
    assert "GoHighLevel" in kws
    assert "Vapi" in kws
    assert "Business development" not in kws
    assert len(kws) >= 30


def test_run_writes_only_to_supabase(mocker):
    job = make_job(title="GoHighLevel Specialist", location="Worldwide")
    mocker.patch("src.main._instantiate", return_value=FakeSource([job]))
    sink = mocker.patch("src.main.SupabaseSink")
    sink.return_value.upsert_jobs.return_value = 1
    mocker.patch("src.main.NtfyClient")
    stats = run(window="6h", sources="hourly")
    assert stats["upserted"] == 1
    import src.main as m
    assert not hasattr(m, "SheetsClient")


def test_run_raises_when_supabase_fails(mocker):
    mocker.patch("src.main._instantiate", return_value=FakeSource([make_job()]))
    mocker.patch("src.main.SupabaseSink").return_value.upsert_jobs.side_effect = RuntimeError("db down")
    mocker.patch("src.main.NtfyClient")
    with pytest.raises(RuntimeError):
        run(window="6h", sources="hourly")


def test_main_crash_ntfy_body_has_no_db_password(mocker):
    import src.main as m
    mocker.patch("sys.argv", ["main"])
    mocker.patch("src.main.run", side_effect=RuntimeError(
        "could not connect postgresql://postgres:hunter2pw@db.example.com:5432/postgres"))
    ntfy = mocker.patch("src.main.NtfyClient")
    with pytest.raises(SystemExit):
        m.main()
    body = ntfy.return_value.send.call_args.kwargs["body"]
    assert "hunter2pw" not in body
    assert "db.example.com" in body


def test_run_drops_single_country_jobs_and_tags_location_kind(mocker):
    jobs = [
        make_job(title="GoHighLevel Specialist", company="A", location="Worldwide"),
        make_job(title="HubSpot Consultant", company="B", location="Remote (US)"),
        make_job(title="Zapier Expert", company="C", location="Karachi, Pakistan"),
    ]
    mocker.patch("src.main._instantiate", return_value=FakeSource(jobs))
    sink = mocker.patch("src.main.SupabaseSink")
    sink.return_value.upsert_jobs.return_value = 2
    mocker.patch("src.main.NtfyClient")
    run(window="6h", sources="hourly")
    stored = sink.return_value.upsert_jobs.call_args.args[0]
    assert {(j.company, j.location_kind) for j in stored} == {("A", "worldwide"), ("C", "pakistan")}


def test_run_records_health_row(mocker):
    mocker.patch("src.main._instantiate", return_value=FakeSource([make_job(location="Worldwide")]))
    sink = mocker.patch("src.main.SupabaseSink")
    sink.return_value.upsert_jobs.return_value = 3
    mocker.patch("src.main.NtfyClient")
    rec = mocker.patch("src.main.record_runs")
    run(window="6h", sources="hourly")
    rec.assert_called_once()
    args = rec.call_args.args
    assert args[0] is sink.return_value.connect.return_value
    assert args[1] == "hourly"
    assert isinstance(args[3], dict)
    assert args[6] == 3
    sink.return_value.connect.return_value.close.assert_called_once()


def test_run_survives_health_write_failure(mocker):
    mocker.patch("src.main._instantiate", return_value=FakeSource([make_job()]))
    mocker.patch("src.main.SupabaseSink").return_value.upsert_jobs.return_value = 1
    mocker.patch("src.main.NtfyClient")
    mocker.patch("src.main.record_runs", side_effect=RuntimeError("health down"))
    stats = run(window="6h", sources="hourly")
    assert stats["upserted"] == 1
