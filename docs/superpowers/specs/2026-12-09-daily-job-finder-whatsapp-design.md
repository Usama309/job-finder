# Daily Job Finder with WhatsApp Delivery (Phase 1)

Date: 2026-12-09. Status: approved by Usama on 2026-12-09.

## Intent and why

Usama is job hunting from Pakistan for remote work only. He wants a system that finds fresh jobs every day (posted in the last 24 hours) and sends the good ones to his WhatsApp, so he can open each link and apply quickly. Auto-applying is Phase 2 and is out of scope here.

The targeting comes from evidence. On 2026-12-09 we analyzed all 455 of his Indeed applications and 30 employer conversations (`~/WORK/Projects/Career Tools/Indeed Analysis 2026-12/indeed-results-report.md`):
- Every genuine next step (interviews, screening, hiring managers writing back) came from fully remote GoHighLevel, HubSpot, CRM-automation and AI-implementation roles.
- US-city jobs got a 5% view rate and generic developer jobs 8%. Sales/BDR replies were commission-only offers or scams.
- Two real leads died because he replied late, so the alerts must arrive while jobs are fresh.

## Goals

1. Every day, Usama receives on WhatsApp the remote jobs posted in the last 24 hours that fit his target, each with a direct link.
2. Delivery works with his Mac off (it runs in the cloud).
3. Only jobs he can actually get: remote, open to Pakistan or worldwide, in his niche.
4. No job is sent twice.
5. He finds out if the system breaks, instead of it going silent for two months like it did in October.

## Non-goals

- Auto-applying (Phase 2).
- Tracking applications, or a new dashboard (the existing JobTracker `/jobs` page keeps working off the same table).
- Team features (the team is gone).
- Rebuilding sources that already work.

## Anti-goals (would make this a failure even if it runs)

- Sending a firehose. Sending 80 links a day recreates the spray-and-pray pattern that failed. Aim for roughly 5 to 25 strong matches a day.
- Letting US-city, "US only", sales/BDR, commission-only, admin or generic developer roles through.
- Breaking silently.
- Any automation of his LinkedIn or Indeed accounts (ban risk). Sources only read public job listings.

## Constraints

- Free tiers only.
- The repo `Usama309/job-scraper` is private, so GitHub Actions gets 2,000 free minutes a month.
- No em dashes in any message text (his formatting rule).
- Secrets live in GitHub Actions secrets only, never in the repo.

## What exists today (job-scraper repo)

- Sources: Remotive, RemoteOK, WeWorkRemotely, LinkedIn (public guest search, worldwide, remote filter, with an Easy Apply tag), Adzuna, JSearch, Glassdoor and Bayt (via ScrapingAnt). Each has a free quota, noted in `src/main.py`.
- Flow in `src/main.py`: fetch, filter (`src/filters.py`: time window, remote, salary floor $1,200/month, region exclusion), dedup, write to a Google Sheet, upsert niche jobs into Supabase `scraped_jobs` (`src/supabase_sink.py`, relevance in `src/relevance.py`), send an ntfy run report.
- **Why it stopped:** the Google Sheet was deleted. The last job reached `scraped_jobs` on 2026-09-04 (13,068 rows in total). Since 2026-10-05 every run crashes with `SpreadsheetNotFound`, and the four scrape workflows were then disabled manually. Only `daily-report` (the team shift report) is still active.
- Targeting was built for a team: `config/filters.json` excludes all of Asia **including Pakistan**, and `relevance_terms` in `config/keywords.json` include sales, BDR, SDR and account executive roles.

### Other systems on the same table (Atlas pipeline)

`scraped_jobs` is also read by three things:
- Atlas Auto Apply (`~/Documents/GitHub/atlas-apply`).
- The Atlas Jobs Dashboard.
- JobTracker `/jobs`.

Atlas Auto Apply runs on the Mac through launchd: `com.atlas.watcher` is always running, and `com.atlas.autoapply` runs every 15 minutes. It submits **LinkedIn Easy Apply applications live** through Comet whenever `apply_settings.enabled` is true.

Today `enabled = false` (since 2026-08-26). By then it had applied to 125 jobs, and its `applications` table also holds 393 offsite links, 193 needing review and 132 failures.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **A. Revive job-scraper on GitHub Actions, retarget it, send the WhatsApp digest via CallMeBot** | Free, works with the Mac off, reuses 8 working sources. Messages are plain text, and CallMeBot is a small free service | **Chosen by Usama** |
| B. Run on the Mac through Unified Hub (already linked to WhatsApp) | Richer messages, but it only works while the Mac is awake, so overnight jobs get missed | Rejected |
| C. New n8n flow or paid job API | Costs money and starts over for no gain | Rejected |

## Design

### 1. Repair: drop the Google Sheet

- Remove the Google Sheets dependency from `src/main.py` (the tab writes, master upsert and run log). Supabase `scraped_jobs` becomes the single store.
- Delete `src/sheets.py`, the Sheet-specific code in `src/models.py` (`to_sheet_row`), the related tests and the `GOOGLE_SHEETS_CREDS` / `GOOGLE_SHEET_ID` workflow env entries.
- The Supabase write becomes required: if it fails, the run fails and alerts (today it is "non-fatal").
- Repoint `daily_report.py`'s Sheet write-back if it has one; otherwise leave it (see section 6).

### 2. Retarget to Usama's niche

All of this is edited in `config/` (single source of truth), not hard-coded.

**Search keywords** (`keywords.json` categories): GoHighLevel, GHL, HighLevel, HubSpot (admin, specialist, consultant, onboarding), CRM automation, CRM specialist, marketing automation, workflow automation, automation specialist, automation engineer, Zapier, Make.com, n8n, AI automation, AI implementation, AI agent, AI engineer (automation), Voice AI, Vapi, Retell, conversational AI, chatbot developer, RevOps / revenue operations.
Drop: sales, BDR, SDR, account executive, business development, generic customer support.

**Location rule** (`filters.json`), decided by Usama on 2026-12-09: **worldwide only**.
- Keep: the job is remote and its location or restriction says worldwide, anywhere, global or "work from anywhere", or it names Pakistan, Asia or APAC.
- Keep, with a lower score (my call): plain "Remote" with no country or region at all. Remotive and RemoteOK expose a candidate-location field, so use that field when present.
- Drop: any job listed under a single country other than Pakistan (for example "United States", "Remote, UK", "Remote, Canada") and any job listed under a region that excludes Pakistan ("Americas", "LATAM", "Europe", "EU", "North America").
- Drop: on-site and hybrid jobs.
- Drop: restriction phrases anywhere in the title, location or description ("US only", "must be located in", "authorized to work in", "W2", "citizens only"). Keep this phrase list in config.
- Remove Pakistan, Karachi, Lahore, Islamabad and Rawalpindi from `exclude_regions`.
- **LinkedIn:** most LinkedIn remote jobs are tagged with one country, so the current `location=Worldwide` search will mostly be dropped. Add a second LinkedIn search with `location=Pakistan` plus the remote filter, which returns remote jobs LinkedIn shows to Pakistan-based people. Results still pass the rules above.
- **Expected volume:** this is strict, so expect fewer jobs, possibly under 5 on some days. The digest still arrives (with "no new matches" if empty). After the first week, review the volume with Usama.

**Title filter** (`relevance_terms` / `exclude_title_terms`): include the niche terms above. Exclude sales, BDR, SDR, account executive, closer, appointment setter, commission, data entry, virtual assistant, QA/test automation, and generic developer titles without automation/CRM/AI words (for example ".NET developer", "Java developer").

Keep the existing tool-specific niche terms: Salesforce admin, Pipedrive, Zoho CRM, Keap, ActiveCampaign, Workato, Power Automate, implementation specialist, Legal CRM and Real estate CRM. Drop customer success, solutions engineer, sales engineer, sales operations and the bare term "sales".

**Sources**: keep every source and its existing quota. Drop Bayt, since Gulf jobs are mostly on-site and need local residency. Adzuna and Glassdoor stay, and their results pass through the same location rule.

**Salary**: keep the $1,200/month floor; keep jobs with no salary listed.

### 3. Fit score

A simple rule-based score (no paid AI calls), defined as weights in config:
- Title hits: GHL/HighLevel and HubSpot score highest; then CRM/marketing automation, AI implementation and Voice AI; then generic automation.
- Bonus: "worldwide/anywhere", "contract" or "freelance", Easy Apply, salary listed.
- Penalty: senior management titles (director, VP), "on-site", single-country remote.

Only jobs at or above a threshold go into the digest. The threshold and weights are tuned on the first real day of data, aiming at 5 to 25 jobs a day.

### 4. Schedule (fits the free minutes)

- GitHub's 2,000 free minutes are shared across the account. JobTracker-NextJS also runs Actions (about 50 runs in the last month). Measure the real run length on the first runs; if the monthly total heads past about 1,500 minutes, drop to every 4 hours.
- Scraping: every 3 hours with a 4-hour look-back window (overlap so nothing is missed), not hourly. About 240 runs a month at about 3 minutes each, roughly 720 of the 2,000 free minutes. Quota-limited sources (Adzuna, JSearch, Glassdoor/Bayt) keep their slower schedules.
- Digest: a new workflow at **9:00 AM and 9:00 PM Pakistan time** (04:00 and 16:00 UTC).

### 5. WhatsApp digest

- New `src/digest.py`: select from `scraped_jobs` where posted in the last 24 hours (fall back to first-seen time when the post time is unknown), fit score at or above threshold, and not already sent. Order by score.
- Skip jobs already present in the Atlas `applications` table (he has applied to them or handled them).
- Mark each sent job with a new `alerted_at` column on `scraped_jobs` (a migration) so nothing is sent twice.
- Message format, one entry per job, split into several WhatsApp messages if long:

  ```
  Fresh jobs (9 PM, 12 matches)

  1. GoHighLevel Automation Specialist
  Acme Agency | Remote (Worldwide) | $1,500-2,500/mo
  Posted 3h ago | LinkedIn Easy Apply
  https://...
  ```

- Sender: CallMeBot WhatsApp API to his own number. One-time setup: Usama sends CallMeBot's activation message from his WhatsApp and receives an API key; the number and key go in GitHub secrets (`CALLMEBOT_PHONE`, `CALLMEBOT_APIKEY`). CallMeBot takes the number and key as URL parameters on its HTTPS endpoint; that is how the service works.
- If no jobs match, send a one-line "No new matches since 9 AM" so silence never means "broken".
- If CallMeBot fails, or activation never works, send the same digest to the existing ntfy topic instead. ntfy alone is acceptable for Phase 1; no second WhatsApp sender is planned.

### 6. Health and cleanup

- Any scrape crash, any source failing for 24 hours, or a digest send failure triggers a high-priority ntfy alert to his phone (ntfy already exists: `NTFY_TOPIC`).
- Re-enable the scrape workflows only after the repair passes.
- `daily-report` reports on the team shift, and the team no longer exists. **My call: disable it** (reversible with one click).
- Leave Atlas Auto Apply switched off (`apply_settings.enabled = false`) during Phase 1. Its LinkedIn auto-submit is a Phase 2 decision.
- Build in `~/Documents/GitHub/job-scraper`, which is a symlink to `~/WORK/Projects/Career Tools/Active Job Systems/Atlas Pipeline/Job Scraper` (one checkout, not two).
- Bump the GitHub Actions versions that warn about Node 20 deprecation.

## Addendum: paid research studies section (approved 2026-12-09)

**Why:** extra income. Usama wants to know about any paid survey or user-research study about tools he uses, and he wants to receive payment even when it is small.

**What he decided:**
- Payment as a Tremendous virtual Visa card is acceptable. Respondent and User Interviews both pay through Tremendous, not PayPal or Payoneer.
- No minimum pay. A $5 survey counts.

**Design:**
- Add a "Paid studies" section to the same 9 AM and 9 PM WhatsApp digest, listed after the jobs.
- Source 1, **User Interviews**: the public study listing at `userinterviews.com/studies`. The page is rendered by JavaScript, so read it with a headless browser in the GitHub Actions run. The builder decides the exact reading method; it must use only the public page, with no login and no undocumented endpoints.
- Source 2, **Respondent**: its study browser requires a login, so it is **not scraped**. Usama creates a participant profile himself, and Respondent emails him studies that match his profile. The digest only mentions this once, at setup.
- Filter (in config, single source of truth):
  - The study mentions a tool or topic he uses: GoHighLevel/HighLevel, HubSpot, Zapier, Make, n8n, Vapi, Retell, ElevenLabs, Salesforce, Zoho, Pipedrive, ActiveCampaign, CRM, marketing automation, workflow automation, AI agents or chatbots, Claude, ChatGPT, Notion, Slack, Google Workspace, Karbon, Laravel, Next.js, Supabase.
  - It is paid (any amount). Raffle-only or "chance to win" studies are dropped.
  - It is open to Pakistan or worldwide, or has no country limit shown. US-only, UK-only and similar are dropped.
- Each entry shows: study title, pay, length, format (survey, call, diary) and link.
- Store sent studies in a new `paid_studies` table (id, title, source, pay, url, first_seen, alerted_at) so nothing repeats.
- Check every 3 hours together with the scraper; studies fill up fast.
- If no studies match, the section is left out, with no "no studies" line. The jobs section already proves the digest is alive.
- Out of scope: signing up on any platform for him, filling in screeners, and other survey sites (Prolific is not open to Pakistan). Adding more sources later is a separate request.

**Setup Usama does himself:** create free participant profiles on User Interviews and Respondent, choosing the virtual Visa / Tremendous payout when paid.

## Testing

- Unit tests for paid studies: tool match, paid vs raffle, country filter, no repeats.
- Unit tests (pytest, already in `tests/`): location rule (Pakistan kept, worldwide kept, "United States" and "Remote, UK" dropped, "US only" dropped, plain "Remote" kept at lower score), title filter, fit score, digest selection (24-hour window, not-yet-sent), message formatting and splitting, no em dashes in output.
- Live check: run the scraper once by hand, then run the digest by hand and confirm the message arrives on his WhatsApp, with screenshots or the delivery response as evidence.
- Review the first day's digest with Usama and tune the threshold.

## Decided by Usama

- Approach A, Phase 1 only, auto-apply later (2026-12-09).
- Target remote GHL, HubSpot and AI-automation roles, based on the Indeed analysis (2026-12-09).
- WhatsApp to his own number.
- Worldwide-only location rule: drop remote jobs tied to a single country or a region that excludes Pakistan (2026-12-09).

## My calls (Usama can overrule)

- CallMeBot as the WhatsApp sender, with ntfy fallback.
- 9 AM and 9 PM Pakistan time digests.
- Scrape every 3 hours instead of hourly, to stay inside free GitHub minutes.
- Keep plain "Remote" jobs with no geography, at a lower score.
- Add a LinkedIn search with location Pakistan plus remote.
- Keep the tool-specific CRM/automation keywords; drop sales-type roles.
- Drop Bayt (Gulf on-site).
- ntfy as the fallback if CallMeBot cannot be activated.
- Keep Atlas Auto Apply off and skip jobs already in its `applications` table.
- Disable the team `daily-report` workflow.
- Rule-based score, no paid AI.

## Left to the builder

- Exact keyword weights and threshold (tune on real data).
- Whether to fetch the full job description for borderline jobs to catch "US only" wording that is not in the snippet (LinkedIn guest listings carry no description).
- Exact message splitting length.
- How to read the User Interviews public page (headless browser method and selectors).
