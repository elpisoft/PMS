# Malasakit performance audit: executive summary

**Status:** Proposed (planning only). No application code, configuration, database or infrastructure was changed.
**Update 2026-12-04:** Phase 0 (privacy logging, `activity_timeline`, debug print and COUNT, presence socket connection) is implemented, reviewed and committed locally by the owner as `b24bd8b` on 2026-12-05 (~~not pushed or deployed~~ pushed and deployed 2026-12-06); see the [implementation notes](IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04). Two corrections came out of it: `activity_timeline` is not called by the frontend, and the message badge also lacks a server-side fan-out.
**Update 2026-12-06:** the current status of every finding, and the **order of work**, are now kept in the [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md) (one roadmap for security and performance). Re-verified that day: apart from Phase 0, no finding has been fixed, and the code they describe is unchanged since the audit. This summary and the findings stay as the audit record.
**Date:** 2026-12-04
**Scope:** whole repository (`backend/`, `frontend/`, deployment files), a read-only measurement of 161 API endpoints on a scratch copy of the development database, and a recording of the requests each main screen makes in a production build. Production (Render, Vercel) was **not** accessed.
**Documents:** [Architecture and feature inventory](SYSTEM_ARCHITECTURE_AND_FEATURE_INVENTORY.md) · [Findings](PERFORMANCE_AUDIT_FINDINGS.md) · [Roadmap](OPTIMIZATION_ROADMAP.md) · [Testing strategy](PERFORMANCE_TESTING_STRATEGY.md) · [Regression checklist](REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md) · [Implementation notes](IMPLEMENTATION_NOTES.md) · [Phase 1 preparation](PHASE_1_PREPARATION.md)
**Follow-ups (2026-12-04, Pending):** [log privacy assessment](../security/2026-12-04-log-privacy-assessment.md) for the Data Protection Officer · [print URL token investigation](../security/2026-12-04-print-url-token-investigation.md)

Evidence labels used throughout: **Verified** (read in the code), **Measured** (observed on the scratch copy), **Hypothesis** (likely, needs a measurement), **Not measured** (needs production or staging access).

---

## Overall assessment

Malasakit's architecture is sound for its size: a Django 5.2 / DRF API under Gunicorn with Uvicorn workers, PostgreSQL, Redis for cache, Channels and Celery, and a React 19 single-page app on Vercel. The database is well indexed for its main access paths. The slowness users are likely to feel does not come from one bottleneck but from **work that grows with the data on every screen**:

1. **The app downloads 5.5 MB of JavaScript (1.48 MB compressed) before the first screen**, and an unused, render-blocking Google Fonts stylesheet. *Verified / measured.*
2. **The calendar's appointment list runs about 2 queries per appointment** (44 queries for 17 appointments), and the Diary requests it **twice** per visit. With a busy week this becomes hundreds of queries per calendar load. *Measured.*
3. **Every API call pays a fixed overhead** before doing any work: two identical user lookups, a clinic lookup, a new database connection (closed after every request), and, in production, a cross-origin preflight from `malasakitsystems.com` to `malasakit-webservice.onrender.com`. *Verified; the production cost is not measured.*
4. **Clinical note lists carry full decrypted content, including body-chart images as base64**: 1.1 MB for 4 notes. The client profile loads this to show a list. *Measured.*
5. **Each page change remounts the whole layout**, reopening the notification and presence WebSockets and refetching both unread counts. *Measured.*

The audit also found problems that are **more urgent than speed**, because they risk patient privacy or show incomplete records:

- **P0, privacy:** the clinical note serializer writes the **entire decrypted note** (and the author's email and phone) to the application log at INFO level on every read (`backend/apps/clinical_templates/serializers.py:179`). Production logs at INFO go to Render's log stream. *Verified in code; the production log level is not confirmed.*
- **P0, completeness:** lists are read one page at a time and the rest is silently dropped. A patient with more than **20 clinical notes** sees only 20 in the profile, notes page and workspace (`clinical-templates.api.ts:64`); the calendar shows at most **100 appointments** for the visible range across all branches before filtering by branch (`useAppointments.ts:37-66`). The same pattern appears at **85 call sites**. *Verified.*
- **Broken endpoint:** `/api/patients/{id}/activity_timeline/` fails with a 500 error on every call (wrong module name, `patients/views.py:328`). *Measured.*
- **Concurrency:** appointment booking checks for overlaps without a transaction or lock, and stock adjustment can lose a concurrent update. Neither is a speed issue, but both must be fixed before load testing or optimising those flows. *Verified in code.*

## Answers to the briefing questions

**1. Why might Malasakit feel slow?** A heavy first load (one 5.5 MB bundle plus unused fonts), screens that make 6 to 16 API calls, some of them twice, endpoints whose query count grows with the rows returned, large note payloads, and a per-request fixed cost that is paid again for each of those calls across the internet to Render. Each navigation also tears down and rebuilds the layout and its sockets.

**2. Most likely verified bottlenecks:** appointment list N+1 queries (measured), duplicate Diary fetches (measured), single-bundle frontend (measured), clinical note payload size (measured), per-request duplicate authentication work (measured), layout remount and socket churn (measured), N+1 in communication logs, invoices, users and patient cases (measured).

**3. Not yet measured:** production response times (p50/p95/p99), Render CPU and memory use, the cost of opening an SSL database connection per request, the Render region and its distance from users in the Philippines, database statistics (`pg_stat_statements` is not installed locally; production unknown), Redis memory, real Core Web Vitals, and behaviour with realistic data volumes (the development copy has 24 appointments and 20 users).

**4. Optimise first:** remove the patient-data logging, fix the first-page-only lists, and put basic measurement in place. Then the calendar path (appointment list queries and the double fetch) and the frontend bundle.

**5. Highest expected benefit:** route-level code splitting and removing the unused fonts (every user, every visit); removing per-row queries from the appointment list and fetching it once; a lightweight note list; removing duplicate per-request work. The sizes of these gains must be benchmarked; no percentages are claimed.

**6. Risks to address before optimising:** the logging of decrypted notes, incomplete lists, booking and stock races, the unverified state of background jobs on Render (Celery worker, cron), and the lack of production metrics to prove any improvement.

**7. What the execution phase should accomplish:** in order: safety hotfixes, instrumentation and a baseline, complete and single data loading, query efficiency, frontend delivery, infrastructure tuning based on measurements, then load testing on staging. See the [roadmap](OPTIMIZATION_ROADMAP.md).

**8. Diagnostics or access still needed:** read access to the Render dashboard (plan, region, CPU and memory graphs, worker and cron services, log level), the production `DATABASE_URL` plan details and whether `pg_stat_statements` can be enabled, Redis metrics, Vercel Speed Insights or another Core Web Vitals source, expected peak users per clinic, and a staging environment with synthetic data.

## Top ten tasks, ranked

| # | Task | Priority | Why first |
|---|---|---|---|
| 1 | Stop logging decrypted clinical notes; remove request-path `print()` and its extra COUNT; fix the `activity_timeline` crash | P0 | Patient privacy; trivial change |
| 2 | Make lists complete: clinical notes, calendar appointments, then audit the 85 first-page-only call sites | P0 | Missing clinical history and hidden appointments |
| 3 | Instrument: per-request time and query count (staging), Render metrics review, `pg_stat_statements` if available, Core Web Vitals reporting | P1 | Nothing can be proven without a baseline |
| 4 | Remove per-row queries from the appointment list serializer | P1 | Calendar is the busiest screen; cost grows with every booking |
| 5 | Diary: fetch appointments once, filter by branch on the server | P1 | Halves the heaviest request and shrinks its payload |
| 6 | Route-level code splitting; remove the unused Google Fonts and the 318 KB favicon | P1 | Every user, every first load |
| 7 | Clinical notes: a summary serializer for lists; load full content per note | P1 | 1.1 MB for 4 notes; grows with each body chart |
| 8 | Remove duplicate per-request work (second user lookup); decide on database connection pooling after measuring | P1 | Paid on every API call |
| 9 | One persistent layout; presence socket authentication; poll unread counts only when the socket is down | P2 | Socket churn and repeated requests on each page change |
| 10 | Booking and stock concurrency: transaction and row lock (or constraint) | P1 (integrity) | Must precede load tests of these flows |

## Do not implement

- **A bigger Render plan before measuring.** No evidence yet that CPU or memory is exhausted; much of the cost found is avoidable work.
- **`CONN_MAX_AGE > 0` as a quick fix.** The settings explain that persistent connections leaked under ASGI. Use real pooling (psycopg 3 pool in Django 5.1+, or PgBouncer) after measuring.
- **Raising the global `max_page_size`** to hide truncation. It enlarges every payload and leaves the root cause.
- **Shared caches of patient, note, invoice or appointment data.** Fix the queries first; any cache must be scoped by clinic and user, and invalidated on change.
- **Adding indexes or `pg_trgm` now.** Indexes already cover the main paths; query count, not index use, is the measured problem.
- **Weakening password hashing, token lifetimes or permission checks** to save time.
- **Blanket memoisation or a state-library rewrite.** The repeated requests come from specific effects and the layout, not from rendering.
- **Disabling autosave.** Make it send only when the note changed, and keep the save behaviour it triggers (see the regression checklist).
