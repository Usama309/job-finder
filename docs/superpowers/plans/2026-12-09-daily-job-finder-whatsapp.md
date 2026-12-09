# Daily Job Finder with WhatsApp Digest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Revive the job scraper. Retarget it to worldwide-remote GHL/HubSpot/CRM/AI-automation jobs. Send Usama a WhatsApp digest of fresh matches plus paid research studies at 9 AM and 9 PM Pakistan time.

**Architecture:** The scraper runs on GitHub Actions every 3 hours and writes only to Supabase `scraped_jobs` (the Google Sheet is removed). A location rule and a fit score are applied before the write. A separate digest workflow runs twice a day:
- selects jobs that were posted in the last 24h, score at or above the threshold, and not yet sent;
- reads the public User Interviews study list;
- sends both through CallMeBot WhatsApp, with ntfy as the fallback;
- marks what was sent.

**Tech Stack:** Python 3.11, requests, BeautifulSoup, psycopg2, Playwright (Chromium, studies only), pytest, GitHub Actions, Supabase Postgres, CallMeBot, ntfy.

**Spec:** `docs/superpowers/specs/2026-12-09-daily-job-finder-whatsapp-design.md` (approved 2026-12-09, including the paid-studies addendum).

## Global Constraints

- Work in `~/Documents/GitHub/job-scraper` (a symlink to `~/WORK/Projects/Career Tools/Active Job Systems/Atlas Pipeline/Job Scraper`). Branch: `feat/daily-digest`.
- Free tiers only. GitHub Actions minutes are shared across the account (2,000/month), and JobTracker-NextJS also uses them.
- No em dashes (U+2014) or en dashes (U+2013) in any text sent to Usama. Source data contains them (Adzuna/Glassdoor locations use " — "), so strip them at format time.
- All tunable values live in `config/` (single source of truth): keywords, location phrases, score weights, threshold, study tool list.
- Secrets only in GitHub Actions secrets: `SUPABASE_DB_URL`, `NTFY_TOPIC`, `NTFY_TOKEN`, `CALLMEBOT_PHONE`, `CALLMEBOT_APIKEY` (plus existing source keys).
- The digest runs at 04:00 and 16:00 UTC (9:00 AM / 9:00 PM PKT).
- Leave Atlas Auto Apply off (`apply_settings.enabled = false`). Never touch LinkedIn/Indeed accounts; sources read public listings only.
- Never run bare tests that hit a real DB. DB code is tested with a mocked connection; live DB checks are read-only or wrapped in a rolled-back transaction.
- Adzuna stays at or below 250 calls/month and JSearch at or below 150 calls/month: never move them to a faster schedule.

## Review Focus

1. **Location strings with an em dash or a country suffix** (Adzuna "Remote — US", JSearch "Remote (US)", Glassdoor "X — United Kingdom") must be treated as single-country and dropped, never kept as "Remote". Pinned in Task 2.
2. **A job with no `posted_at`** must still be eligible for the digest using `scraped_at` (first seen), not silently excluded or sent forever. Pinned in Task 7.
3. **A long digest** (40 jobs) must split into several WhatsApp messages, each under the per-message limit, without cutting a job entry in half. Pinned in Task 6.
4. **CallMeBot returns HTTP 200 with an error body** (bad API key). This must count as a failure and fall back to ntfy, not be marked as sent. Pinned in Task 6.
5. **The User Interviews page changes or times out.** The jobs digest must still go out, with studies omitted and a one-line warning in the health note. Pinned in Task 7.

---

### Task 1: Remove the Google Sheet and make Supabase the only store

**Files:**
- Delete: `src/sheets.py`, `tests/test_sheets.py`
- Modify: `src/main.py` (remove Sheets client, tab writes, `upsert_to_master`, `write_run_log`; Supabase write becomes required), `src/models.py` (remove `to_sheet_row`), `tests/test_models.py` (remove `test_job_to_sheet_row_order`), `tests/test_source_name_consistency.py` (docstring: drop "sheets.py"), `requirements.txt` (remove `gspread`, `google-auth`)
- Modify: `.github/workflows/scrape-*.yml` (remove `GOOGLE_SHEETS_CREDS`, `GOOGLE_SHEET_ID` env)
- Test: `tests/test_main.py`

**Interfaces:**
- Produces: `run(window: str, sources: str, trigger: str = "manual") -> dict` (same stats dict keys minus `new_jobs`; adds `upserted: int`). Any failure in the Supabase upsert raises, so `main()` sends the existing "Scraper CRASHED" ntfy and exits 1.

- [ ] **Step 1: Write the failing test** in `tests/test_main.py`:

```python
def test_run_writes_only_to_supabase(mocker):
    job = make_job(title="GoHighLevel Specialist", location="Worldwide")  # helper in test file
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
```

- [ ] **Step 2: Run and see it fail.** Run `source .venv/bin/activate && python -m pytest tests/test_main.py -v`. Expected: FAIL (Sheets still imported / `upserted` missing). The `.venv` is x86_64 and broken on this arm64 Mac (psycopg2 import fails), so first recreate it: `rm -rf .venv && python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
- [ ] **Step 3: Implement.** Import `SupabaseSink` and the relevance helpers at module top in `src/main.py` and remove all Sheet code.
- [ ] **Step 4: Run the full suite.** `python -m pytest -q`. Expected: all pass, with test_sheets gone.
- [ ] **Step 5: Commit.** `git commit -am "refactor: drop deleted Google Sheet, Supabase is the only store"`

---

### Task 2: Worldwide-only location rule

**Files:**
- Create: `src/location.py`, `config/location.json`, `tests/test_location.py`
- Modify: `src/main.py` (replace `is_excluded_region` use with `classify_location`), `src/filters.py` (delete `is_excluded_region`), `config/filters.json` (delete `exclude_regions`), `tests/test_filters.py` (delete its tests), `src/sources/linkedin.py` (second search with `location=Pakistan`), `src/main.py` + `tests/test_main.py` + `tests/test_source_name_consistency.py` (remove `bayt` from `SCHEDULE_TO_SOURCES`, `SOURCE_NAMES`, `_instantiate`), delete `src/sources/bayt.py` and `tests/fixtures/bayt_response.html`

**Interfaces:**
- Produces: `classify_location(job: Job, cfg: dict) -> str | None`. It returns `"worldwide"`, `"pakistan"` or `"unspecified"` to keep the job, or `None` to drop it. Also `load_location_config() -> dict` reading `config/location.json`.
- `config/location.json` keys:
  - `worldwide_terms`: `["worldwide", "anywhere", "global", "work from anywhere"]`
  - `pakistan_terms`: `["pakistan", "karachi", "lahore", "islamabad", "rawalpindi", "asia", "apac"]`
  - `plain_remote_terms`: `["remote", "fully remote", "100% remote"]`
  - `restriction_phrases`: `["us only", "usa only", "united states only", "must be located in", "must reside in", "authorized to work in", "work authorization", "w2", "citizens only", "us citizen", "uk only", "eu only", "canada only"]`
  - `onsite_terms`: `["on-site", "onsite", "in-office", "hybrid"]`

**Rule (in this order):**
1. Any restriction phrase in title, location or description_snippet: `None`.
2. Location has an onsite term and no remote term: `None`.
3. Location has a worldwide term: `"worldwide"`.
4. Location has a Pakistan term: `"pakistan"`.
5. After removing remote words and punctuation (including " — " and parentheses), the location is empty: `"unspecified"`.
6. Anything else (a country, city or region such as "United States", "Remote — US", "Remote (US)", "Europe", "LATAM"): `None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_location.py`, one assertion per case:

```python
@pytest.mark.parametrize("loc,snippet,expected", [
    ("Worldwide", "", "worldwide"),
    ("Anywhere in the World", "", "worldwide"),
    ("Pakistan", "", "pakistan"),
    ("Karachi, Sindh, Pakistan", "", "pakistan"),
    ("APAC", "", "pakistan"),
    ("Remote", "", "unspecified"),
    ("United States", "", None),
    ("Remote, UK", "", None),
    ("Remote — US", "", None),          # Adzuna style, em dash
    ("Remote (US)", "", None),          # JSearch style
    ("London — United Kingdom", "", None),
    ("Europe", "", None),
    ("LATAM", "", None),
    ("Worldwide", "Applicants must be authorized to work in the US", None),
    ("Remote", "USA only. W2 contract.", None),
    ("Hybrid - Lahore", "", None),
])
def test_classify_location(loc, snippet, expected):
    job = make_job(location=loc, description_snippet=snippet)
    assert classify_location(job, load_location_config()) == expected

def test_linkedin_fetch_runs_worldwide_and_pakistan_searches(mocker, load_fixture):
    src = LinkedInSource()
    get = mocker.patch.object(src.http, "get", return_value=mocker.Mock(status_code=200, text=load_fixture("linkedin_response.html")))
    mocker.patch.object(src.http, "jitter")
    src.fetch(keyword="HubSpot", time_window_hours=6)
    locations = {c.kwargs["params"]["location"] for c in get.call_args_list}
    assert locations == {"Worldwide", "Pakistan"}
```

- [ ] **Step 2: Run** `python -m pytest tests/test_location.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `classify_location` and `load_location_config` in `src/location.py`. Match terms with word boundaries. In `LinkedInSource.fetch`, loop the existing two passes over `location in ("Worldwide", "Pakistan")`, sharing `seen_ids`/`easy_ids`. In `main.run`, filter with `classify_location(...) is not None` and keep the returned kind on the job (add the field `location_kind: str | None = None` to `Job` in `src/models.py`).
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -am "feat: worldwide-only location rule, LinkedIn Pakistan search, drop Bayt"`

---

### Task 3: Retarget keywords and title relevance

**Files:**
- Modify: `config/keywords.json`, `tests/test_relevance.py`, `tests/test_main.py::test_load_keywords_returns_flat_list`

**Interfaces:**
- Consumes/produces: same as today, `load_keywords()`, `load_relevance_terms()`, `load_exclude_terms()`, `is_relevant(title, terms, exclude)`.

**Exact config values (from the spec):**
- `categories.crm_platforms`: GoHighLevel, GHL, HighLevel, HubSpot, HubSpot admin, HubSpot specialist, HubSpot consultant, HubSpot onboarding, Salesforce admin, Pipedrive, Zoho CRM, Keap, ActiveCampaign
- `categories.automation_tools`: Zapier, Make.com, n8n, Workato, Power Automate
- `categories.roles`: CRM automation, CRM specialist, CRM administrator, CRM implementation, CRM consultant, marketing automation, workflow automation, automation specialist, automation engineer, AI automation, AI implementation, AI agent developer, AI engineer automation, Voice AI, Vapi, Retell, conversational AI, chatbot developer, RevOps, revenue operations, implementation specialist
- `categories.industry_specific`: Legal CRM, Real estate CRM
- `relevance_terms`: crm, gohighlevel, highlevel, ghl, hubspot, salesforce, pipedrive, zoho, keap, activecampaign, zapier, n8n, make.com, workato, power automate, automation, automate, workflow, revops, revenue operations, marketing automation, implementation, onboarding specialist, chatbot, voicebot, voice ai, vapi, retell, conversational ai, ai agent, ai automation, ai implementation, ai engineer
- `exclude_title_terms`: qa, tester, test automation, sdet, quality assurance, sales representative, sales rep, sales development, sales engineer, sales operations, account executive, bdr, sdr, business development, closer, appointment setter, commission, data entry, virtual assistant, customer success, solutions engineer, .net developer, java developer, director, vice president, vp

- [ ] **Step 1: Write the failing tests** in `tests/test_relevance.py`:

```python
@pytest.mark.parametrize("title,expected", [
    ("GoHighLevel Automation Specialist", True),
    ("HubSpot Onboarding Specialist", True),
    ("AI Implementation Specialist", True),
    ("Voice AI Engineer (Vapi)", True),
    ("Business Development Representative", False),
    ("Sales Engineer - CRM", False),
    ("QA Test Automation Engineer", False),
    ("Senior .NET Developer", False),
    ("Director of Revenue Operations", False),
])
def test_retargeted_relevance(title, expected):
    assert is_relevant(title, load_relevance_terms(), load_exclude_terms()) is expected
```

Update `test_load_keywords_returns_flat_list` to assert `"GoHighLevel" in kws and "Vapi" in kws and "Business development" not in kws`.

- [ ] **Step 2: Run** `python -m pytest tests/test_relevance.py -v`. Expected: FAIL.
- [ ] **Step 3: Edit** `config/keywords.json` to the exact values above.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -am "feat: retarget keywords to GHL/HubSpot/CRM/AI automation"`

---

### Task 4: Fit score, schema changes and sink update

**Files:**
- Create: `src/scoring.py`, `config/scoring.json`, `tests/test_scoring.py`, `migrations/2026-12-09-digest.sql`
- Modify: `src/models.py` (add `fit_score: int = 0`), `src/supabase_sink.py` (write `fit_score`), `src/main.py` (score before upsert), `tests/test_supabase_sink.py`

**Interfaces:**
- Produces: `fit_score(job: Job, cfg: dict) -> int` and `load_scoring_config() -> dict`. `scraped_jobs` gets the columns `fit_score integer`, `location_kind text` and `alerted_at timestamptz`. There is a new table `paid_studies(id text primary key, title text, source text, pay text, length text, format text, url text, first_seen timestamptz default now(), alerted_at timestamptz)`, and an index `scraped_jobs_digest_idx on scraped_jobs (alerted_at, fit_score)`.
- `config/scoring.json`:
  - `title_weights`: gohighlevel/highlevel/ghl 40, hubspot 35, crm automation/marketing automation 30, ai implementation/voice ai/vapi/retell/conversational ai 30, crm 20, automation/workflow/zapier/make.com/n8n 15, ai engineer/ai agent 15
  - `bonus`: worldwide 15, pakistan 15, unspecified 0, contract/freelance in title or employment_type 5, easy_apply 5, salary listed 5
  - `penalty`: senior/lead/head in title 5
  - `threshold`: 30
- Score = the highest single title weight + every bonus that applies − penalties.

- [ ] **Step 1: Write the failing tests** in `tests/test_scoring.py`:

```python
def test_ghl_worldwide_scores_high():
    j = make_job(title="GoHighLevel Specialist", location_kind="worldwide", easy_apply=True)
    assert fit_score(j, load_scoring_config()) == 40 + 15 + 5

def test_generic_automation_unspecified_below_threshold():
    j = make_job(title="Automation Specialist", location_kind="unspecified")
    cfg = load_scoring_config()
    assert fit_score(j, cfg) == 15
    assert fit_score(j, cfg) < cfg["threshold"]

def test_senior_penalty():
    j = make_job(title="Senior HubSpot Consultant", location_kind="pakistan")
    assert fit_score(j, load_scoring_config()) == 35 + 15 - 5
```

In `tests/test_supabase_sink.py`, assert `job_to_row(job)["fit_score"] == job.fit_score`, `job_to_row(job)["location_kind"] == job.location_kind`, and that the upsert SQL updates `fit_score = EXCLUDED.fit_score` on conflict and never touches `alerted_at`.

- [ ] **Step 2: Run** `python -m pytest tests/test_scoring.py tests/test_supabase_sink.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `src/scoring.py`, set `job.fit_score` in `main.run` after the location rule, and extend `job_to_row` and `_UPSERT`. Write the migration SQL with `add column if not exists` / `create table if not exists`.
- [ ] **Step 4: Apply the migration to Supabase.** Use a one-off psycopg2 command reading the URL from `~/Documents/GitHub/job-scraper-secrets/scraper-supabase-db-url.txt` (never print it). Verify with a read-only `information_schema.columns` query showing the 3 new columns and the `paid_studies` table.
- [ ] **Step 5: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit.** `git add -A && git commit -m "feat: fit score, digest columns and paid_studies table"`

---

### Task 5: Run health rows

**Files:**
- Create: `src/health.py`, `tests/test_health.py`
- Modify: `src/main.py` (write one row per source per run)

**Interfaces:**
- Produces:
  - `record_runs(conn, workflow: str, counts: dict[str, int], errors: dict[str, str], started_at: datetime, finished_at: datetime) -> None`. It inserts into the existing `scraper_runs` (columns `workflow, source, run_id, started_at, finished_at, status, event, jobs_new`); status is `"ok"` or `"error"`, `event` holds the error text, and `run_id` is `GITHUB_RUN_ID` or `"local"`.
  - `failing_sources(conn, now: datetime, hours: int = 24) -> list[str]`, which returns sources that have at least one row in the window and no `"ok"` row.
- `main.run` changes `errors` to a `dict[source_name, message]` and calls `record_runs` after the upsert. A health-write failure is logged, not raised.

- [ ] **Step 1: Write the failing tests** with a mocked cursor: `record_runs` issues one INSERT per source, with status "error" for sources in `errors`. `failing_sources` builds SQL filtering `started_at > now - 24h` and returns the names from the mocked rows.
- [ ] **Step 2: Run** `python -m pytest tests/test_health.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `src/health.py` and wire it into `main.run`.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -am "feat: per-source run health rows"`

---

### Task 6: WhatsApp sender and digest formatting

**Files:**
- Create: `src/whatsapp.py`, `src/digest_format.py`, `tests/test_whatsapp.py`, `tests/test_digest_format.py`

**Interfaces:**
- Produces:
  - `class CallMeBotClient: __init__(phone: str | None = None, apikey: str | None = None)`. It reads `CALLMEBOT_PHONE` / `CALLMEBOT_APIKEY` from the environment. `send(text: str) -> bool` makes a GET to `https://api.callmebot.com/whatsapp.php` with params `phone`, `text`, `apikey` and a timeout of 30. It returns True only when the status is 200 and the lowercased body contains `"message queued"` or `"message sent"`; otherwise False. It waits 3 seconds between consecutive sends.
  - `deliver(messages: list[str]) -> str`. It tries CallMeBot for every message; if any send fails, it sends all of them via `NtfyClient` (title "Job digest") and returns `"ntfy"`; otherwise it returns `"whatsapp"`.
  - `format_digest(jobs: list[dict], studies: list[dict], slot: str, warnings: list[str], now: datetime) -> list[str]`. Messages are each at most `MAX_CHARS = 1500`, and no job or study entry is split across messages.
- Job entry (exact copy):

```
{n}. {title}
{company} | {location_label} | {salary or "Pay not listed"}
Posted {age} | {source}{" Easy Apply" if easy_apply}
{apply_url}
```

  - `location_label` is "Remote (Worldwide)", "Remote (Pakistan)" or "Remote".
  - `age` is "Xh ago" or "Xd ago", from `posted_at`, else `scraped_at`.
- Header: `Fresh jobs ({slot}, {count} matches)`. The slot is "9 AM" or "9 PM".
- With no jobs: `Fresh jobs ({slot}): no new matches since the last digest.`
- Studies section header: `Paid studies ({count})`. Each entry is `{n}. {title}` / `{pay} | {length} | {format}` / `{url}`. The section is omitted when empty.
- Warnings line, when there are any: `Health: {", ".join(warnings)}`.
- All text passes through `clean_text(s: str) -> str`, which replaces em/en dashes with "-" and collapses whitespace.

- [ ] **Step 1: Write the failing tests:**

```python
def test_callmebot_200_with_error_body_is_failure(responses):
    responses.get("https://api.callmebot.com/whatsapp.php", body="APIKey is invalid", status=200)
    assert CallMeBotClient("+920000000000", "bad").send("hi") is False

def test_callmebot_queued_is_success(responses):
    responses.get("https://api.callmebot.com/whatsapp.php", body="Message queued. You will receive it in a few seconds.", status=200)
    assert CallMeBotClient("+920000000000", "k").send("hi") is True

def test_deliver_falls_back_to_ntfy(mocker):
    mocker.patch.object(CallMeBotClient, "send", return_value=False)
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    assert deliver(["a", "b"]) == "ntfy"
    assert ntfy.return_value.send.call_count == 2

def test_long_digest_splits_without_breaking_entries():
    jobs = [make_job_row(i) for i in range(40)]
    msgs = format_digest(jobs, [], "9 AM", [], NOW)
    assert len(msgs) > 1 and all(len(m) <= 1500 for m in msgs)
    assert sum(m.count("http") for m in msgs) == 40

def test_no_dashes_in_output():
    msgs = format_digest([make_job_row(1, location="Remote — Worldwide", title="GHL — Specialist")], [], "9 PM", [], NOW)
    assert all("—" not in m and "–" not in m for m in msgs)

def test_empty_digest_message():
    assert format_digest([], [], "9 AM", [], NOW) == ["Fresh jobs (9 AM): no new matches since the last digest."]

def test_age_falls_back_to_scraped_at():
    row = make_job_row(1, posted_at=None, scraped_at=NOW - timedelta(hours=5))
    assert "Posted 5h ago" in format_digest([row], [], "9 AM", [], NOW)[0]
```

- [ ] **Step 2: Run** `python -m pytest tests/test_whatsapp.py tests/test_digest_format.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** both modules.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -am "feat: CallMeBot sender with ntfy fallback and digest formatting"`

---

### Task 7: Paid studies reader and the digest job

**Files:**
- Create: `src/studies.py`, `config/studies.json`, `src/digest.py`, `tests/test_studies.py`, `tests/test_digest.py`, `tests/fixtures/userinterviews_studies.html`
- Modify: `requirements.txt` (add `playwright==1.49.1`)

**Interfaces:**
- `config/studies.json`:
  - `tools`: gohighlevel, highlevel, hubspot, zapier, make.com, n8n, vapi, retell, elevenlabs, salesforce, zoho, pipedrive, activecampaign, crm, marketing automation, workflow automation, ai agent, chatbot, claude, chatgpt, notion, slack, google workspace, karbon, laravel, next.js, supabase
  - `raffle_terms`: chance to win, raffle, sweepstakes, entered to win
  - `restricted_terms`: us only, united states only, uk only, us residents, must live in
  - `url`: `https://www.userinterviews.com/studies`
- Produces:
  - `@dataclass Study(id: str, title: str, description: str, pay: str, length: str, format: str, location: str, url: str)`.
  - `parse_userinterviews(html: str) -> list[Study]` (pure, fixture-tested). `id` is the study URL's last path segment.
  - `fetch_userinterviews_html(url: str, timeout_ms: int = 30000) -> str`, which loads the public page with Playwright Chromium and waits for the network to go idle. No login, no other endpoints.
  - `filter_studies(studies: list[Study], cfg: dict) -> list[Study]`. It keeps a study only when a tool term is in title+description, the pay has a number greater than 0 and no raffle term, and no restricted term appears in location+description.
  - `upsert_new_studies(conn, studies: list[Study]) -> list[Study]`, which inserts into `paid_studies` and returns the studies where `alerted_at is null`.
  - In `src/digest.py`:
    - `select_jobs(conn, now: datetime, threshold: int, limit: int = 40) -> list[dict]` selects rows from `scraped_jobs` where:
      - `alerted_at is null`;
      - `fit_score >= threshold`;
      - `coalesce(posted_at, scraped_at) >= now - 24h`;
      - the row is not in Atlas `applications`, matched as `applications.job_hash = scraped_jobs.id or applications.job_url = scraped_jobs.apply_url`.
      Order by `fit_score desc, coalesce(posted_at, scraped_at) desc`.
    - `mark_alerted(conn, job_ids: list[str], study_ids: list[str], now: datetime) -> None`.
    - `run_digest(now: datetime) -> str`. It:
      1. selects jobs;
      2. fetches and filters studies; on any exception it sets studies = [] and adds the warning "studies source unavailable";
      3. adds a warning per failing source from `health.failing_sources`, and when that list is not empty also sends a priority-5 ntfy "Job sources failing: {names}";
      4. calls `format_digest` and `deliver`;
      5. calls `mark_alerted` only after delivery returns (whether via WhatsApp or ntfy);
      6. returns the channel used.
    - `__main__` derives the slot from the UTC hour (04 → "9 AM", 16 → "9 PM", otherwise "update").

- [ ] **Step 1: Capture the fixture.** Run the Playwright fetch once locally against the public page (`.venv/bin/python -m playwright install chromium` first). Save the rendered HTML to `tests/fixtures/userinterviews_studies.html`, then open it and pick card selectors for title, pay, length, format, location and link.
- [ ] **Step 2: Write the failing tests:**

```python
def test_parse_userinterviews_fixture(load_fixture):
    studies = parse_userinterviews(load_fixture("userinterviews_studies.html"))
    assert len(studies) > 0 and all(s.url.startswith("https://") and s.title for s in studies)

def test_filter_keeps_small_paid_tool_study():
    s = Study("a", "Tell us how you use HubSpot", "", "$5", "10 min", "Survey", "Worldwide", "https://x/a")
    assert filter_studies([s], load_studies_config()) == [s]

def test_filter_drops_raffle_and_us_only_and_off_topic():
    cfg = load_studies_config()
    raffle = Study("b", "Zapier survey", "chance to win a $100 gift card", "$0", "", "", "", "https://x/b")
    us = Study("c", "HubSpot admins", "US residents only", "$100", "", "", "United States", "https://x/c")
    off = Study("d", "Pet food habits", "", "$50", "", "", "Worldwide", "https://x/d")
    assert filter_studies([raffle, us, off], cfg) == []

def test_run_digest_sends_jobs_when_studies_fail(mocker):
    mocker.patch("src.digest.connect", return_value=FakeConn())
    mocker.patch("src.digest.select_jobs", return_value=[make_job_row(1)])
    mocker.patch("src.digest.fetch_userinterviews_html", side_effect=TimeoutError())
    mocker.patch("src.digest.failing_sources", return_value=[])
    deliver = mocker.patch("src.digest.deliver", return_value="whatsapp")
    mark = mocker.patch("src.digest.mark_alerted")
    assert run_digest(NOW) == "whatsapp"
    sent = "\n".join(deliver.call_args[0][0])
    assert "studies source unavailable" in sent
    mark.assert_called_once()

def test_run_digest_alerts_on_failing_sources(mocker):
    mocker.patch("src.digest.connect", return_value=FakeConn())
    mocker.patch("src.digest.select_jobs", return_value=[])
    mocker.patch("src.digest.fetch_userinterviews_html", return_value="<html></html>")
    mocker.patch("src.digest.failing_sources", return_value=["LinkedIn"])
    mocker.patch("src.digest.deliver", return_value="whatsapp")
    mocker.patch("src.digest.mark_alerted")
    ntfy = mocker.patch("src.digest.NtfyClient")
    run_digest(NOW)
    assert ntfy.return_value.send.call_args.kwargs["priority"] == 5

def test_select_jobs_sql_uses_first_seen_fallback_and_skips_applied():
    cur = FakeCursor(); select_jobs(FakeConn(cur), NOW, 30)
    assert "coalesce(posted_at, scraped_at)" in cur.sql.lower()
    assert "applications" in cur.sql.lower() and "alerted_at is null" in cur.sql.lower()
```

- [ ] **Step 3: Run** `python -m pytest tests/test_studies.py tests/test_digest.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement** `src/studies.py` and `src/digest.py`.
- [ ] **Step 5: Run** `python -m pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit.** `git add -A && git commit -m "feat: paid studies reader and twice-daily digest job"`

---

### Task 8: Workflows, setup and live verification

**Files:**
- Create: `.github/workflows/digest.yml`
- Modify:
  - `.github/workflows/scrape-hourly.yml`: rename to `scrape-3h.yml`, cron `'0 */3 * * *'`, `--window 6h` (the overlap gives the 4h look-back the spec asks for).
  - `scrape-6h.yml`, `scrape-12h.yml`, `scrape-daily.yml`: unchanged schedules; remove Sheet env.
  - All workflows: `actions/checkout@v5`, `actions/setup-python@v6`.
  - `CLAUDE.md`: replace the Sheets description with the Supabase + digest flow and the new files.
- `digest.yml`: on cron `'0 4 * * *'` and `'0 16 * * *'` plus `workflow_dispatch`. Steps: checkout, setup-python 3.11 with pip cache, `pip install -r requirements.txt`, `python -m playwright install --with-deps chromium`, `python -m src.digest`. Env: `SUPABASE_DB_URL`, `NTFY_TOPIC`, `NTFY_TOKEN`, `CALLMEBOT_PHONE`, `CALLMEBOT_APIKEY`. Add `timeout-minutes: 10`.

- [ ] **Step 1: Usama activates CallMeBot.** He sends the activation message from his WhatsApp to CallMeBot's number, as described on callmebot.com, and receives an API key. Then add the secrets: `gh secret set CALLMEBOT_PHONE -R Usama309/job-scraper` (value `<his WhatsApp number>`) and `gh secret set CALLMEBOT_APIKEY` (he pastes the key; never echo it in chat). If activation fails, continue: the digest falls back to ntfy.
- [ ] **Step 2: Push the branch and run the scraper once.** `git push -u origin feat/daily-digest`, then `gh workflow run scrape-manual.yml --ref feat/daily-digest` (update `scrape-manual.yml` to the new env first). Read the run log: expect exit 0, per-source counts, `upserted` > 0. Check with a read-only query that new rows have `fit_score` and `location_kind` set, and count rows at or above the threshold in the last 24h.
- [ ] **Step 3: Run the digest once.** Run `gh workflow run digest.yml --ref feat/daily-digest`. Expect exit 0 and channel "whatsapp" in the log. Usama confirms the message on his phone, or ntfy if CallMeBot is not active yet. Confirm `alerted_at` is now set on the sent rows (read-only query). Then run it again and expect "no new matches" (no repeats).
- [ ] **Step 4: Check minutes.** Read the run durations from `gh run list --json` for both workflows and project the monthly minutes (8 scrape runs/day plus 2 digest runs/day plus the existing slow schedules). If over 1,500, change the cron to `'0 */4 * * *'`.
- [ ] **Step 5: Merge and enable.**
  1. Open a PR, review it, and merge to `main` once Usama says go.
  2. Run `gh workflow enable` for `scrape-3h.yml`, `scrape-6h.yml`, `scrape-12h.yml` and `scrape-daily.yml`.
  3. Run `gh workflow disable daily-report.yml`.
  4. Confirm with `gh workflow list --all`.
- [ ] **Step 6: Commit** any doc and config fixes found during verification.

---

## After Phase 1 ships

- After 1 week, review the daily volume and the threshold with Usama (the spec expects possibly fewer than 5 jobs on some days).
- Usama creates his participant profiles on User Interviews and Respondent himself and picks the virtual Visa payout.

## Deviation from the spec (flag to Usama)

- The spec says to check studies every 3 hours with the scraper. This plan fetches them in the digest run instead, twice a day. They are only sent at 9 AM and 9 PM anyway, so the result is the same, and it saves about 60 Actions minutes a month by not installing Chromium 8 times a day.
