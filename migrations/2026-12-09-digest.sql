-- Daily WhatsApp digest support. Purely additive and safe to re-run.
alter table scraped_jobs add column if not exists fit_score integer;
alter table scraped_jobs add column if not exists location_kind text;
alter table scraped_jobs add column if not exists alerted_at timestamptz;

create table if not exists paid_studies (
  id text primary key,
  title text,
  source text,
  pay text,
  length text,
  format text,
  url text,
  first_seen timestamptz default now(),
  alerted_at timestamptz
);

create index if not exists scraped_jobs_digest_idx on scraped_jobs (alerted_at, fit_score);
