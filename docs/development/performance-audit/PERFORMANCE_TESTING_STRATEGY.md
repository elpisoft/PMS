# Performance testing strategy

**Status:** Proposed. Nothing here has been run except the read-only measurements described in [implementation notes](IMPLEMENTATION_NOTES.md#what-was-run). Back to the [summary](EXECUTIVE_SUMMARY.md).

**Ground rules:** load and stress tests run only on staging (or another approved environment) with synthetic or anonymised data. Production gets read-only observation (dashboards, logs without personal data, `pg_stat_statements` if approved). Never run a load test against production without a separately reviewed safety plan and the owner's written approval.

---

## 1. Baseline measurement plan

Record these before any optimisation (roadmap Phase 1), on staging and, read-only, on production:

| Area | Metric | Source |
|---|---|---|
| Frontend | LCP, INP, CLS at p75, mobile and desktop separately | Vercel Speed Insights or `web-vitals` reporting |
| Frontend | JS and CSS transferred on first load; number of requests | Lighthouse, Chrome DevTools, build size report |
| Journeys | API requests, duplicates, sockets opened per step (table in the [inventory](SYSTEM_ARCHITECTURE_AND_FEATURE_INVENTORY.md#5-critical-user-journeys)) | Headless browser recording (method used in this audit) |
| API | p50, p95, p99 response time; error rate; requests per second per endpoint group | Timing middleware (roadmap 1.1), Render metrics |
| API | Queries per request; database time per request | Timing middleware on staging |
| Database | Top statements by total and mean time; calls; rows | `pg_stat_statements` |
| Database | Connections in use against the limit; lock waits; deadlocks; transaction duration | `pg_stat_activity`, `pg_locks`, `pg_stat_database` (read-only) |
| Infrastructure | CPU, memory, restarts, worker count; Redis memory and connections | Render dashboard |
| Network | Round trip from the Philippines to the API; preflight count per journey | Browser timing from a Manila-area connection or WebPageTest location in the region |

Current Core Web Vitals reference targets: **LCP ≤ 2.5 s, INP < 200 ms, CLS ≤ 0.1** at the 75th percentile.

## 2. Frontend testing

- **Bundle:** add a size report to the build (for example `rollup-plugin-visualizer` in a separate analysis config) and record the main chunk size, gzip size and the largest vendors. Today: main chunk 5,546,414 bytes, 1,479,876 gzip.
- **Lab:** Lighthouse (mobile profile, simulated 4G) on landing, login, dashboard, Diary, client profile, clinical documentation. Three runs each, median.
- **Field:** Core Web Vitals at p75 after deployment, at least one week before and after each frontend phase.
- **Requests per journey:** rerun the headless journey recording on a production build after each change; the target is no duplicate URLs and no socket reopen on navigation.

## 3. API testing

- **Query-count guards (CI):** Django tests with `assertNumQueries` or `CaptureQueriesContext` that build 1 and N rows and require the same count. Start with appointments (calendar range), clinical notes list, communication logs, invoices, users, patient cases, `users/me` for a permission-group user. These are deterministic and catch regressions without load tools.
- **Endpoint timings:** the timing middleware on staging, with synthetic data, for the top 20 endpoints.
- **Load tool:** Locust (Python, matches the team's stack) or k6. Scripts authenticate with test accounts on staging only and follow the journeys below.

## 4. Database

- `EXPLAIN (ANALYZE, BUFFERS)` on staging (never `ANALYZE` on production writes; read-only `SELECT` plans only with approval) for: the calendar range query, patient search, clinical notes by patient, invoices by clinic and date, notifications unread count, report aggregates over a year.
- Compare estimated and actual rows, look for sequential scans on large tables, sort spills and nested loops over many rows.
- Watch connections: with `CONN_MAX_AGE=0` each request opens one; under load, count peak connections against the plan limit before and after pooling.

## 5. Synthetic data requirements (staging)

A seeding command, guarded so it refuses any database not named for staging, creating:

- 3 clinic groups: small (1 branch, 3 practitioners), medium (3 branches, 12 practitioners), large (6 branches, 30 practitioners).
- Patients: 2,000 / 10,000 / 40,000 per group; cases per patient 1–3.
- Appointments: 12 months, realistic daily load per practitioner, recurring series, cancellations, block appointments.
- Clinical notes: 1–3 per completed appointment; 20% with body charts at production-like image size; versions and audit rows.
- Invoices and payments for most completed appointments; packages for some cases.
- Notifications, communication logs with replies, conversations and messages.
- Inventory: 300 products, stock movements.
- Users with each role and with permission groups; branch access for managers.

No real names, contacts or clinical text. Volumes above are planning assumptions to be adjusted to real clinic sizes from the owner.

## 6. Load-testing scenarios

User counts are **not** invented here: set `N` from production evidence (peak concurrent signed-in users per clinic, from Render logs or analytics) and test at 1×, 2× and 5× that peak.

| Scenario | Mix | Duration | Watch |
|---|---|---|---|
| Normal day | Front desk 40% (Diary, booking, check-in), practitioners 40% (client profile, notes, autosave), managers 15% (dashboard, reports), portal 5% (booking) | 30 min steady after 5 min ramp | p95 per journey, errors, DB connections |
| Morning peak | Everyone opens Dashboard and Diary within 10 minutes; reminders job running | 15 min | p95 of Diary load, worker saturation |
| Concurrent booking | Many users booking the same practitioner and slots | 5 min bursts | Exactly one success per slot (needs roadmap 2.5 first) |
| Notes | Practitioners with open notes autosaving; finalise and print | 30 min | Request rate from autosave, payload sizes, CPU |
| Real time | Sockets per user × users; calendar edits broadcasting | 30 min | Socket count, Redis memory, reconnects |
| Inventory | Parallel stock adjustments on the same products | 5 min | Final balances equal the movement log (needs 2.6 first) |
| Reports | Year-range reports and exports during normal load | 15 min | Effect on other users' p95 (GIL and worker contention) |

**Success:** no errors beyond baseline; p95 per journey at or below the agreed target; DB connections below 80% of the limit; no worker restarts; integrity checks pass.
**Failure:** any data-integrity check fails; error rate above 1%; p95 worse than baseline; connection exhaustion; memory-driven restarts.

## 7. Before-and-after comparison

1. Same staging data, same build mode (production), same machine size and region, warm caches documented.
2. At least three runs; report the median and the spread.
3. Change one roadmap task at a time where possible; record the commit.
4. For each task, report the metric it targets (named in the [roadmap](OPTIMIZATION_ROADMAP.md)) plus the journey totals.
5. Keep the query-count guards in CI so gains are not lost later.
