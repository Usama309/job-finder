# Job Finder - Claude Code Project Router

Inherits all rules from `~/.claude/CLAUDE.md`.

## Project Overview

Free-tier remote job scraper that stores everything in Supabase (Postgres). It pulls from APIs (Remotive, RemoteOK, WeWorkRemotely, Adzuna, JSearch) and HTML sources (LinkedIn, Glassdoor via ScrapingAnt; Glassdoor is the only ScrapingAnt source and there is no Indeed source), dedupes by sha256(title+company), applies a location rule, scores each job, and sends a twice-daily digest of new matches by WhatsApp through Usama's Unified Hub (posted to the private ntfy topic `HUB_TOPIC`, which the Hub forwards to his personal chat) with ntfy as fallback. The digest also includes paid research studies from the public User Interviews page.

## Tech Stack

- Language: Python 3.11
- HTTP: `requests` with rotating User-Agent + exponential-backoff retry
- Parsing: `feedparser` (RSS), `beautifulsoup4` (HTML)
- Browser: Playwright Chromium (studies page, digest run only)
- Storage: Supabase Postgres (source of truth); Google Sheet "Job Finder - Jobs" is a read-only mirror (tabs Matches and All jobs), rewritten by `src/sheet_mirror.py`
- Notifications: WhatsApp via the Unified Hub (ntfy topic `HUB_TOPIC`, Hub setting `FORWARD_TOPICS`), ntfy fallback and health alerts
- CI: GitHub Actions (`ubuntu-latest`, US IP)

## Key Files

- `src/main.py` - scraper CLI entry point (`--window`, `--sources`), orchestration, filtering, dedup, write
- `src/models.py`, `src/filters.py`, `src/relevance.py`, `src/posted_at.py` - job model, filtering helpers, relevance, posted-date parsing
- `src/location.py` + `config/location.json` - location rule (worldwide, Pakistan and plain-remote terms) and `location_kind`
- `src/scoring.py` + `config/scoring.json` - `fit_score` per job
- `src/health.py` - one `scraper_runs` row per run (keyed by `GITHUB_RUN_ID`), failure alerts
- `src/supabase_sink.py` - upserts jobs; `alerted_at` is read and updated by `src/digest.py`
- `src/digest.py` - digest entry point (`python -m src.digest`, exits 1 on failure)
- `src/digest_format.py` - builds the digest message text
- `src/whatsapp.py` - `deliver()`: posts the digest to `HUB_TOPIC` for the Hub, falls back to `NTFY_TOPIC`
- `src/studies.py` + `config/studies.json` - paid studies from the public User Interviews page
- `src/notify.py` - `NtfyClient`
- `src/sheet_mirror.py` + `config/sheet.json` - mirrors the last 30 days of `scraped_jobs` to the Google Sheet (secrets `SHEET_ID`, `GOOGLE_SHEETS_CREDS`, service account scraper@job-scraper-496304); runs as its own `continue-on-error` step after scrape-3h and the digest, so a Sheet failure never stops scraping
- `src/daily_report.py` - legacy daily ntfy report (its workflow is disabled)
- `src/sources/base.py` - `HTTPClient` with UA rotation, retry, jitter; `src/sources/*.py` - one file per source
- `config/keywords.json`, `config/filters.json`, `config/countries.json` - search keywords, salary floor, country data; the source schedule map is `SCHEDULE_TO_SOURCES` in `src/main.py`
- `migrations/` - SQL migrations, applied by hand (currently `2026-12-09-digest.sql`)

## Workflows (`.github/workflows/`)

- `scrape-3h.yml` - cron `0 */3 * * *`, `--window 6h --sources hourly`
- `scrape-6h.yml` - cron `0 */6 * * *`, `--window 24h --sources 6h` (Adzuna)
- `scrape-12h.yml` - cron `0 */12 * * *`, `--window 24h --sources 12h` (JSearch)
- `scrape-daily.yml` - cron `30 6 * * *`, `--window 24h --sources daily` (Glassdoor via ScrapingAnt)
- `scrape-manual.yml` - `workflow_dispatch` with a window choice, `--sources all`
- `digest.yml` - cron `0 4 * * *` and `0 16 * * *` plus `workflow_dispatch`; installs Chromium, runs `python -m src.digest`; `concurrency: digest`, 10 minute timeout
- `daily-report.yml` - legacy, disabled
- Repo: public `Usama309/job-finder` (unlimited Actions minutes). The private `Usama309/job-scraper` is the archive; its workflows are disabled. Never commit personal data (phone, ntfy topic, emails): this repo is public

## Project Governance

- Spec: `docs/superpowers/specs/2026-12-09-daily-job-finder-whatsapp-design.md`
- Plan: `docs/superpowers/plans/2026-12-09-daily-job-finder-whatsapp.md`

## Critical Rules

- Adzuna is capped at 250 calls/month; JSearch at 150 calls/month - never move them to the 3-hourly schedule
- `alerted_at` is set only after a successful delivery, so a failed send is retried at the next digest and never lost or repeated
- No em dashes in digest text (WhatsApp and ntfy output); use hyphens or plain sentences
- The Hub only runs on the Mac: a digest posted while the Mac is off reaches WhatsApp when it wakes, within about 12 hours (ntfy.sh keeps messages that long)
- Studies come only from the public User Interviews page, with no login and no credentials
- Glassdoor may return 0 results (Cloudflare blocks) - this is expected and handled
- Run tests with `.venv/bin/python -m pytest` (220 tests, all pass)
