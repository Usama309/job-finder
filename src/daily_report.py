from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import List

import psycopg2
import psycopg2.extras

from src.notify import NtfyClient

PKT = timezone(timedelta(hours=5))


def shift_window_utc(now: datetime) -> tuple[datetime, datetime]:
    """The just-ended 17:00->05:00 PKT shift, as a [start, end) UTC range.
    `now` is the ~06:00 PKT report time."""
    now_pkt = now.astimezone(PKT)
    # 05:00 PKT today = shift end
    end_pkt = now_pkt.replace(hour=5, minute=0, second=0, microsecond=0)
    start_pkt = end_pkt - timedelta(hours=12)  # 17:00 PKT previous day
    return start_pkt.astimezone(timezone.utc), end_pkt.astimezone(timezone.utc)


def _fmt_minutes(m: int) -> str:
    h, mm = divmod(int(m), 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


def format_report(rows: List[dict], shift_date: str) -> str:
    lines = [f"Team Report - {shift_date} shift (5PM-5AM PKT)", ""]
    if not rows:
        lines.append("No activity recorded.")
    for r in rows:
        flag = "  (had off-shift activity)" if r.get("off_shift") else ""
        lines.append(
            f"{r['name']}: {_fmt_minutes(r['active_min'])} active | "
            f"{r['resumes']} resumes | {r['applied']} applied{flag}"
        )
    return "\n".join(lines)


def _active_minutes(pings: list[datetime]) -> int:
    if len(pings) < 2:
        return 0
    pings = sorted(pings)
    ms = 0
    for a, b in zip(pings, pings[1:]):
        gap = (b - a).total_seconds()
        if 0 < gap <= 60:
            ms += gap
    return round(ms / 60)


def build_rows(conn, start_utc: datetime, end_utc: datetime) -> List[dict]:
    rows: List[dict] = []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT id, name FROM users ORDER BY name")
        users = cur.fetchall()
        for u in users:
            cur.execute(
                "SELECT ping_at FROM activity_pings WHERE user_id=%s AND ping_at>=%s AND ping_at<%s ORDER BY ping_at",
                (u["id"], start_utc, end_utc),
            )
            pings = [r["ping_at"] for r in cur.fetchall()]
            # Real applications = status changes to 'applied' (the team applies via
            # the resume flow, not /jobs Mark Applied — job_events is unused here).
            cur.execute(
                "SELECT count(*) c FROM application_status_events "
                "WHERE user_id=%s AND to_status='applied' AND changed_at>=%s AND changed_at<%s",
                (u["id"], start_utc, end_utc),
            )
            applied = cur.fetchone()["c"]
            # Resumes generated in the shift window (the team's main output).
            cur.execute(
                "SELECT count(*) c FROM resume_generations WHERE user_id=%s AND created_at>=%s AND created_at<%s",
                (u["id"], start_utc, end_utc),
            )
            resumes = cur.fetchone()["c"]
            # off-shift = any activity in the 24h ending now but outside the shift window
            cur.execute(
                "SELECT count(*) c FROM activity_pings WHERE user_id=%s AND ping_at>=%s AND (ping_at<%s OR ping_at>=%s)",
                (u["id"], end_utc - timedelta(hours=24), start_utc, end_utc),
            )
            off = cur.fetchone()["c"] > 0
            active = _active_minutes(pings)
            if active or applied or resumes:
                rows.append({
                    "name": u["name"], "active_min": active,
                    "resumes": resumes, "applied": applied,
                    "off_shift": off,
                })
    return rows


def main():
    now = datetime.now(timezone.utc)
    start, end = shift_window_utc(now)
    db = os.environ["SUPABASE_DB_URL"]
    conn = psycopg2.connect(db)
    try:
        rows = build_rows(conn, start, end)
    finally:
        conn.close()
    # Label the report with the date the shift STARTED (17:00 PKT the prior evening).
    shift_date = start.astimezone(PKT).strftime("%Y-%m-%d")
    body = format_report(rows, shift_date)
    NtfyClient().send(title="Team Daily Report", body=body, priority=3)
    print(body)


if __name__ == "__main__":
    main()
