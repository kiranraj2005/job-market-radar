# Job Market Radar

**A RAG-powered career copilot built on a production-style data pipeline for the German tech job market.**

Live postings go in one end; a citation-grounded CV gap analysis, a genuine entry-level detector, and a
filterable job browser come out the other. Built to demonstrate the full stack underneath a real AI
product. It is not just a model call, but the data engineering, retrieval, and judgment calls that make the
model call trustworthy.

[![CI](https://github.com/kiranraj2005/job-market-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/kiranraj2005/job-market-radar/actions/workflows/ci.yml)

**[Live demo →](https://job-market-radar-uunkx88vv4mfizleehjsg3.streamlit.app)** — try the CV gap
analysis against real, live postings, or browse the filtered job list yourself.

## Why this project

German IT hiring data (Bitkom, Hays, Bundesagentur für Arbeit — Sep 2026) shows entry-level demand
shifting away from generalist software development and toward the roles that keep AI systems fed,
secure, and running. Data engineering is one of the only specialisms where entry-level demand is
*rising*, for a simple reason: AI can't be built on bad data structures. This project is a working
demonstration of that pipeline, end to end — not a toy example, a real one, against real live data,
with the messiness that implies.

The entry-level detector (below) came directly out of my own job search: postings labeled "Junior" or
"Entry Level" that, read closely, actually demand 2-4 years of experience. Instead of just complaining
about it, I built the thing that checks for it automatically.

## What it does

### Data pipeline (extract → transform → load)

1. **Extract (two independent sources)** — arbeitnow.com's public job-board API (~600 German-filtered
   postings per run, paginated through the full result set) and the Bundesagentur für Arbeit's own
   Jobsuche API (Germany-wide search plus polite per-posting detail fetching, with its own change
   detection so a repeat run only re-fetches what's actually new or changed). Each source has its own
   extractor; both land in the same pipeline from here on.
2. **Filter & classify** — Restricts to genuinely German-based postings (location data is inconsistent
   in the wild: plain city names, multi-city strings, blank fields. All handled explicitly) and tags
   each posting's role type against a documented, evidence-grown keyword list, including handling for
   German job-title conventions like parenthetical qualifiers (`"AI (Senior) Developer (m/w/d)"`).
3. **Transform** — Strips raw (and inconsistently double-encoded) HTML from job descriptions, decodes
   entities, and extracts specific skill mentions (a 16-entry vocabulary grown from real posting data,
   not guessed in advance).
4. **Deduplicate** — The same real opening frequently appears on both sources (or twice on one), each
   time with differently formatted company names and city strings. `dedupe_key()` normalizes title,
   company (legal-form suffixes stripped), and city (an EN→DE city-alias map so arbeitnow's English
   city names match BA's German ones) into one comparable key, computed and persisted at load time.
5. **Load** — Idempotent, source-aware upserts into a normalized PostgreSQL schema, with foreign-key
   integrity and per-row error handling so one malformed record can't break a run, plus reconnect-and-
   retry-once handling if the database connection itself drops mid-run. The `jobs` table is a genuinely
   accumulating, living dataset — every run adds whatever's newly live from either source, rather than
   replacing the table.

### RAG career-advice copilot

- Every posting's cleaned description is embedded (`gemini-embedding-001`, 3072-dim) into pgvector.
- Paste a CV, and the app retrieves the *k* closest real postings by cosine distance, then asks Gemini
  (`gemini-3.8-flash`) to name specific, concrete skill gaps — each one cited against the exact posting
  number(s) that support it, with a concrete suggestion for how to reword the CV to match the real
  language the market is actually using. No claim the postings don't actually support.

### Genuine entry-level detector (EL-1)

A three-layer pipeline that checks whether a posting that *reads* as entry-level actually is one:

1. **Regex layer** — extracts explicit experience requirements ("3+ years," "mindestens 2 Jahre
   Berufserfahrung") directly from the description, in both English and German.
2. **LLM judgment layer** — for postings regex can't resolve, Gemini reads the description for *implied*
   seniority ("proven track record," "independently led," "mentored other engineers") that doesn't state
   a number but still signals real experience is expected. Runs only on genuinely ambiguous cases, not
   every posting, so the free-tier Gemini quota is spent where it's actually needed.
3. **Resolution layer** — combines both signals into `min_years_required` and `experience_mismatch`,
   persisted per posting and surfaced as a real filter in the web app.

### CV-to-job fit scoring

A second, CV-centric way to use the same embedded dataset — today as a CLI tool (`pipeline/cv.py` +
`pipeline/fit.py`, not yet surfaced in the web app):

- Drop a CV PDF into a gitignored local folder; `cv.py` extracts its text, strips email/phone before any
  of it reaches Gemini or the database, embeds it (`RETRIEVAL_QUERY` — the CV is the query side of the
  same retrieval relationship the RAG copilot already uses, with postings as the documents), and
  extracts the same skill vocabulary the job pipeline uses.
- `fit.py` ranks every embedded posting against that CV by pure cosine similarity, and *separately*
  reports matched/missing skills as an explicit set difference — a fit score and a skill-gap list are
  deliberately kept apart rather than blended into one number, so a future UI can show gaps as a real,
  specific checklist instead of an opaque percentage.
- Run against two real, structurally different CVs (a data-engineering profile and a compliance/AI
  profile), it produces genuinely different top-ranked postings for each, confirming the ranking is
  actually profile-specific rather than just surfacing the same "popular" postings regardless of input.

### Web app

A two-page Streamlit interface on top of all of the above: a filterable job browser (entry-level-only,
remote-only, role-type filters) and the CV gap-analysis tool, both backed by the real pipeline — not a
mockup. **Live and public:** https://job-market-radar-uunkx88vv4mfizleehjsg3.streamlit.app, running
against a hosted PostgreSQL + pgvector instance (Neon), not just locally.

### Trend tracking

Every pipeline run captures a snapshot — total postings, the entry-level mismatch rate, average detected
minimum years required, and skill/role-type demand — into its own `trend_snapshots` table. A third
Streamlit page plots the mismatch rate and minimum-years trend over time, plus the latest skill and
role-type demand breakdown. The dataset isn't just living, it's self-updating: a scheduled GitHub Actions
workflow runs the full pipeline once a day (`DATABASE_URL`/`GEMINI_API_KEY` from repo secrets, no laptop
required), so the trend history keeps growing on its own.

### Infrastructure

6. **Run reproducibly, anywhere** — the data pipeline and database are containerized via Docker Compose,
   with a healthcheck-gated startup and automatic schema initialization, so a fresh clone with zero
   manual setup produces a fully working system in one command.
7. **Prove it, automatically** — every push runs the full pytest suite (150+ tests) and a real integration
   smoke test (build the containers, wipe the database, run the full pipeline — including live Gemini
   calls — against a genuinely empty Postgres) via GitHub Actions, so the badge above reflects the
   pipeline actually working end to end, not just code existing.

## Quickstart

**Data pipeline (Docker, no local Python needed):**

```bash
git clone https://github.com/kiranraj2005/job-market-radar.git
cd job-market-radar
echo "DB_PASSWORD=your_password_here" >> .env
echo "GEMINI_API_KEY=your_gemini_key_here" >> .env
docker compose up --build
```

Postgres initializes its schema automatically, the pipeline builds, waits for the database to be
genuinely ready (not just "container started"), and runs against live data — extracting, embedding, and
running the entry-level detector on everything it finds.

**Web app (local Python, against the same database):**

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your_gemini_key_here
streamlit run app.py
```

Opens at `localhost:8501` with the job browser and CV analysis tool, running against the Postgres
instance from the Docker Compose step above. A live, publicly deployed version is also available at
https://job-market-radar-uunkx88vv4mfizleehjsg3.streamlit.app, running against a hosted Postgres +
pgvector instance (Neon) instead of local Docker.

## Architecture

```
 arbeitnow.com API              BA (Bundesagentur) Jobsuche API
        │                                   │
        ▼                                   ▼
  extract.py                          extract_ba.py
  (filter: German location,           (Germany-wide search, German
   classify role type)                 title matching, change detection)
        │                                   │
        └───────────────┬───────────────────┘
                         ▼
 transform.py ──► strip HTML / decode entities ──► extract skills
        │                                      ├──► extract_min_years (EL-1, Layer 1)
        │                                      └──► dedupe_key (cross-source + within-source)
        ▼
 entry_level.py ──► judge_seniority via Gemini (EL-1, Layer 2, ambiguous cases only)
        │
        ▼
   load.py ──► resolve_experience (EL-1, Layer 3) ──► source-aware idempotent upsert
        │
        ▼
  PostgreSQL + pgvector  (jobs / skills / job_skills / cv_profiles / trend_snapshots)
        │
        ├──► embed.py ──► gemini-embedding-001 ──► embedding column (content-hash change detection)
        │
        ├──► cv.py (PDF CV ──► PII-stripped text ──► RETRIEVAL_QUERY embedding ──► cv_profiles)
        │         └──► fit.py ──► cosine-similarity ranking + skill-gap list per CV (CLI today)
        │
        ├──► trends.py ──► capture_snapshot() ──► trend_snapshots (one row per pipeline run)
        │
        └──► app.py (Streamlit)
                ├─ Browse Jobs ──► browse.py ──► filtered SQL (incl. EL-1 filter, dedupe collapse)
                ├─ CV Gap Analysis ──► retrieve.py (vector search) ──► analyze.py (gemini-3.8-flash,
                │                       citation-grounded generation)
                └─ Trends ──► trends.py (get_trend_history) ──► mismatch-rate / min-years charts,
                              skill & role-type demand

  GitHub Actions (schedule: daily, 06:17 UTC) ──► run_pipeline.py (both sources) + embed.py,
                                                    independent of any laptop
```

The pipeline and database run as separate Docker Compose services (`pipeline`, `db`), with the pipeline
service waiting on the database's healthcheck before connecting. The Streamlit app runs locally against
the same database.

## Tech stack

Python 3.13 · PostgreSQL 16 + pgvector (local via Docker, hosted via Neon for the live deployment) ·
Google Gemini (`gemini-embedding-001`, `gemini-3.8-flash`) · Streamlit · Streamlit Community Cloud ·
Docker & Docker Compose · pandas · pypdf · pytest · GitHub Actions (CI on every push, plus a daily
scheduled pipeline run)

## Real engineering problems found and fixed (not just checkboxes)

This project's data-quality instrumentation (an extraction funnel — raw → German-filtered → classified →
survivors) surfaced two genuine classifier bugs against live data: missing role-title phrasings and a
more general bug where German job titles commonly insert parenthetical qualifiers (`(Senior)`, `(m/w/d)`)
between the words of a phrase, breaking naive substring matching — fixed by stripping parenthetical
content before matching, a fix that protects against the whole pattern, not just the one example found.

Dockerizing the stack surfaced two more: a race condition where `depends_on` only waited for the database
*container* to start, not for Postgres to actually accept connections (fixed with a proper healthcheck);
and a missing schema-initialization step that only "worked" because of a manual, undocumented setup step
weeks earlier (fixed by wiring `schema.sql` into Postgres's own first-boot initialization mechanism).

**Telling a vendor outage apart from a personal quota cap.** The Gemini generation model started failing
with `503 UNAVAILABLE` on effectively every call. Rather than reflexively widening the retry/backoff
settings (the obvious-looking fix), I read the exact error payload, cross-referenced it against Google's
own developer forum, and confirmed it was a known issue specific to that model, not a transient blip.
Widening retries anyway, on a free-tier key, cost me real request quota and produced a genuine
`429 RESOURCE_EXHAUSTED` — a mistake I caught and owned. After three separate days of 100% failure on the
same model, I migrated to a different model with its own separate quota bucket, verified the new model's
output quality on real data before trusting it, and consolidated both Gemini-calling code paths onto the
one proven model.

**Diagnosing a CI failure by reading the actual infrastructure, not guessing.** The first time CI
exercised the full Docker Compose integration step, it failed in under a minute with no visible log text.
Rather than guess, I read `requirements.txt`, `Dockerfile`, and `docker-compose.yml` against what the code
actually imports, and found two real, specific bugs: a dependency (`google-genai`) that was installed
locally but never added to `requirements.txt`, masked because the local virtual environment had it by
hand; and `GEMINI_API_KEY` never being plumbed from GitHub Secrets into the containerized pipeline, the
same class of bug as a fresh terminal not inheriting an exported environment variable, just one layer
further out. Both fixed, CI verified green afterward.

**Catching my own filter logic bug with real output, not code review.** The web app's "genuinely
entry-level only" filter initially used a single boolean column as a shortcut — which turned out to
conflate "verified genuinely entry-level" with "never claimed to be entry-level in the first place,"
letting senior roles leak into the filtered results. Caught by actually looking at what the filter
returned against real data (not by reading the code and assuming it was right), and fixed by requiring
both the original entry-level-title check *and* the absence of a flagged mismatch, reusing the exact same
function the data pipeline uses at write time so the two can never drift apart.

**Diagnosing a missed scheduled job without guessing at a single cause.** After adding a GitHub Actions
workflow to keep the dataset growing automatically, its first scheduled (cron) run simply didn't happen —
only a manually triggered run showed up in the Actions history. Rather than assume one explanation, I
checked two independent signals: GitHub's own status page, which showed several unrelated Actions
incidents in the hours before the missed run (evidence the platform was unusually unstable, though not a
direct cause on its own), and a well-known GitHub Actions anti-pattern independent of any outage —
scheduling a cron job for exactly the top of the hour, when every other "nice round time" workflow on
GitHub fires at once and the platform deprioritizes the resulting pile-up. Fixed by moving the schedule
off the hour mark, and paired it with a manual `workflow_dispatch` trigger specifically so a new cron
schedule's correctness can be verified on demand instead of waiting up to a day for the next real firing.

**Catching a silent type-mismatch bug that never raised an exception.** After the trend-tracking
feature had multiple days of real history, the "average minimum years required" chart started showing
nonsensical axis values (`454`, `527`, `550`) with no error anywhere in the stack. My first hypothesis —
a chart-library formatting quirk — was wrong: switching to an explicit chart spec with a forced decimal
format just revealed the same wrong number with two trailing zeros appended, proving the number itself,
not its display, was the problem. My second hypothesis — corrupted source data — was also wrong, and a
diagnostic query against the live table ruled it out cleanly. The actual bug was one level removed from
where I was looking: that diagnostic had queried the live table, not the historical snapshot table the
chart actually reads from. Querying the right table showed the stored values were completely correct —
just that the database driver returns `NUMERIC` columns as `Decimal` objects rather than plain floats, and
the charting library's JSON serialization of a `Decimal`-typed column silently drops the decimal point
with no exception raised. Fixed by casting to `float` once, right at the database boundary, so nothing
downstream ever has to handle a `Decimal`. Two wrong hypotheses tested and ruled out before the real root
cause, rather than committing to the first plausible-looking explanation.

**Designing for duplicates I already knew existed, then proving the design actually caught them.**
Running two independent job-board sources side by side meant the same real opening could appear twice —
once from arbeitnow with an English city name and a bare company name, once from the Bundesagentur with a
German city name and the company's full legal form. Rather than reach for fuzzy string matching (a real
false-positive risk), I built a `dedupe_key` from stripped legal-form suffixes, an explicit English-to-
German city-alias map, and stripped gender-tag/title normalization — composed rules, not fuzzy matching.
Validated against the real dataset (202 postings at the time): it caught all 5 duplicate groups I already
knew about by eye, plus one new arbeitnow repost that had appeared since the design was agreed — 8 extra
rows across 6 groups, all correctly collapsed to a single canonical posting, with zero same-role-
different-company false positives.

**A real 28-day backfill surfaced three independent failure modes a small test run never would have.**
Backfilling the Bundesagentur source across 28 days and 2459 unique postings hit sustained load the small
daily runs never approach, and it broke in three separate, specific ways: the BA API itself started
closing connections outright rather than returning an error status, which the existing retry logic
didn't catch because it only watched for bad HTTP codes, not dropped connections; a Gemini 503 retry's
backoff sleep ran long enough that Neon closed the database connection for being idle, and rolling back
an already-dead connection raised its own exception, crashing the whole run instead of just that one
record; and the scheduled GitHub Actions workflow had never actually been given `GEMINI_API_KEY`, so
EL-1's Layer 2 judgment had been silently failing on every single scheduled run without anyone noticing,
because a missing env var just makes that layer log a per-posting skip, not a visible failure. All three
fixed, then the full backfill re-run end to end: 2459 unique postings found, fully drained across three
runs with zero detail-fetch failures, growing the dataset from 202 to 882 postings.

**The same vendor, two completely different quota regimes, each needing its own handling.** An earlier
fix (above) had already solved the Gemini *generation* model's per-day request quota by migrating to a
model with its own separate bucket. Running the embedding step against the full 882-posting dataset for
the first time hit a *different* quota entirely — a per-minute token budget on
`embed_content_free_tier_tokens` — that the existing code had no handling for at all, silently and
permanently skipping 78 postings on 429s that the API's own error message said would clear in about 60
seconds. Because this is a per-minute limit, not a per-day one, the right fix was the opposite of the
generation-quota fix: retry with a short backoff instead of giving up for the day. Added retry-with-
backoff catching `ClientError` specifically on code 429, matched to the quota's actual 60-second reset.
Re-run against all 882 postings: 804 already up to date, 78 embedded, 0 skipped.

**Shipping a working feature and still flagging the edge case it doesn't handle yet.** Validating the new
CV-to-job fit-score ranking against two real, structurally different CVs confirmed the core design works
— a data-engineering profile and a compliance/AI profile produce genuinely different top-10 rankings,
with the compliance profile correctly favoring the Azure/Power BI postings only it lists. But the same
validation also surfaced a real limitation: a "Bachelor Data Science und Künstliche Intelligenz" posting
— a real, 1182-character description, not a thin stub — ranked #2 for the data-engineering profile with
zero matched or missing skills, almost certainly because it's a dual-degree study-program advertisement
whose vocabulary overlaps a CV's heavily without naming any concrete tools, a distinction the current
`role_type` classification doesn't make. Logged as a parked, specific future filter rather than quietly
shipped as if it weren't there.

Every fix above is backed by an automated pytest suite and the full Docker Compose integration test, both
of which run automatically on every push.

## Roadmap

- Surface CV-to-job fit scoring in the web app itself (currently a CLI tool: `pipeline/fit.py`)
- EL-1 Layer 2 batching: judge several ambiguous postings per Gemini call instead of one, multiplying
  the free tier's daily generation-quota throughput (in progress)
- A "study program, not a job" badge/filter for postings like the dual-degree one found above
- AWS deployment (App Runner/ECS + RDS), building directly on the containerization work already done

## Data source

[arbeitnow.com](https://www.arbeitnow.com) public job-board API, and the Bundesagentur für Arbeit's own
Jobsuche search API (`rest.arbeitsagentur.de`) — the same public client used by the agency's own
[job-search website](https://www.arbeitsagentur.de/jobsuche).
