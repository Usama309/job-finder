from datetime import datetime
from unittest.mock import MagicMock

import pytest

from src import sheet_mirror
from src.sheet_mirror import HEADER, build_rows, sync_sheet
from tests.helpers import FakeConn, FakeCursor

CFG = {"matches_tab": "Matches", "all_tab": "All jobs", "days": 30, "max_rows": 5000}


def _row(**kw):
    row = {
        "title": "GHL Automation Specialist", "company": "Acme", "location": "Remote",
        "location_kind": "worldwide", "fit_score": 45, "primary_source": "LinkedIn",
        "easy_apply": True, "apply_url": "https://example.com/job/1",
        "posted_at": datetime(2026, 12, 10, 4, 0), "scraped_at": datetime(2026, 12, 10, 4, 30),
        "alerted_at": None,
    }
    row.update(kw)
    return row


def test_build_rows_converts_times_to_pkt_and_labels():
    rows = build_rows([_row()])
    assert rows[0] == [
        "2026-12-10 09:30", "2026-12-10 09:00", 45, "GHL Automation Specialist", "Acme",
        "Worldwide", "Remote", "LinkedIn", "Yes", "", "https://example.com/job/1",
    ]
    assert len(HEADER) == len(rows[0])


def test_build_rows_handles_missing_posted_score_and_kind():
    rows = build_rows([_row(posted_at=None, fit_score=None, location_kind=None, easy_apply=False)])
    assert rows[0][1] == ""
    assert rows[0][2] == ""
    assert rows[0][5] == ""
    assert rows[0][8] == ""


def test_build_rows_marks_sent_time():
    rows = build_rows([_row(alerted_at=datetime(2026, 12, 10, 4, 0))])
    assert rows[0][9] == "2026-12-10 09:00"


def test_build_rows_neutralises_formula_text():
    rows = build_rows([_row(title="=IMPORTXML(\"x\")", company="+Corp")])
    assert rows[0][3] == "'=IMPORTXML(\"x\")"
    assert rows[0][4] == "'+Corp"


def test_sync_sheet_writes_both_tabs_with_header():
    conn = FakeConn(FakeCursor(rows=[_row()]))
    sh = MagicMock()
    sh.worksheets.return_value = []
    counts = sync_sheet(conn, sh, CFG, threshold=30)
    assert counts == {"Matches": 1, "All jobs": 1}
    titles = [c.kwargs.get("title") or c.args[0] for c in sh.add_worksheet.call_args_list]
    assert titles == ["Matches", "All jobs"]
    ws = sh.add_worksheet.return_value
    first = ws.update.call_args_list[0]
    values = first.kwargs.get("values") or first.args[0]
    assert values[0] == HEADER


def test_sync_sheet_matches_query_requires_threshold_and_location():
    conn = FakeConn(FakeCursor(rows=[]))
    sh = MagicMock()
    sync_sheet(conn, sh, CFG, threshold=30)
    sqls = [sql for sql, _ in conn.cur.executed]
    assert "fit_score >= %(threshold)s" in sqls[0]
    assert "location_kind IS NOT NULL" in sqls[0]
    assert "fit_score" not in sqls[1].split("WHERE", 1)[1].split("ORDER BY")[0]


def test_main_exits_1_and_alerts_on_failure(monkeypatch, mocker):
    monkeypatch.setenv("SHEET_ID", "abc")
    monkeypatch.setenv("GOOGLE_SHEETS_CREDS", "{}")
    mocker.patch.object(sheet_mirror, "run", side_effect=RuntimeError("boom"))
    send = mocker.patch.object(sheet_mirror.NtfyClient, "send", return_value=True)
    assert sheet_mirror.main() == 1
    assert send.call_args.kwargs["title"] == "Job sheet sync failed"
    assert send.call_args.kwargs["body"].startswith("Google Sheet sync failed (RuntimeError)")
    assert "boom" not in send.call_args.kwargs["body"]


def test_main_skips_when_not_configured(monkeypatch, mocker):
    monkeypatch.delenv("SHEET_ID", raising=False)
    run = mocker.patch.object(sheet_mirror, "run")
    assert sheet_mirror.main() == 0
    run.assert_not_called()
