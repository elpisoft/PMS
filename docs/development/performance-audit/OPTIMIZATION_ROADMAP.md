# Optimization roadmap

**Status:** Proposed. Nothing here is approved or implemented. **Update 2026-12-06:** the *sequence* of work is superseded by the unified [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md), which merges these phases with the security tasks; the task tables below remain the detailed specification. Each task refers to findings (F-nn) in [PERFORMANCE_AUDIT_FINDINGS.md](PERFORMANCE_AUDIT_FINDINGS.md). Back to the [summary](EXECUTIVE_SUMMARY.md).

**Priorities:** P0 critical (privacy, data completeness, stability) · P1 high (main journeys) · P2 medium (growth, waste) · P3 low (cleanup, later).
**Complexity:** S (hours), M (a day or two), L (several days, design needed).
No percentage gains are promised: each task names what to benchmark.

Phases follow dependencies: safety first, then measurement, so every later change can be proven; correctness of data loading before making it faster; integrity before load tests.

---

## Phase 0 — Safety hotfixes (no performance trade-off)

**Status:** Implemented 2026-12-04 (0.1–0.4), reviewed by the owner, committed locally by the owner as `b24bd8b` on 2026-12-05; ~~not pushed or deployed~~ pushed and deployed 2026-12-06. 0.4 fixed the connection only: live badge updates need a server-side fan-out, proposed in the [implementation notes](IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04). Phases 1–6 are not started.

| Task | P | Findings | Change | Cx | Regression risk | Tests | Rollback |
|---|---|---|---|---|---|---|---|
| 0.1 Stop logging clinical notes | P0 | F-01, F-17 | Remove `logger.info` in `ClinicalNoteSerializer.to_representation`; remove request-path `print()` (notes viewset, note serializer, user removal, patient validation); review hot-path `logger.info` for personal data | S | None functional | Note list, detail, print, create still return the same JSON | Revert commit |
| 0.2 Remove per-request note COUNT | P1 | F-13 | Delete `print(...count())` in `ClinicalNoteViewSet.get_queryset` | S | None | Query count of note list drops by 1 | Revert |
| 0.3 Fix `activity_timeline` | P1 | F-03 | Correct import to `apps.clinical_templates`; add an API test | S | Low: endpoint returns data again, check branch scoping | Timeline 200 for own patient, 404/403 for another clinic's | Revert |
| 0.4 Presence socket auth | P1 | F-07 | Send token as `bearer` subprotocol in `useUnreadCount`; one shared connection | S | Badge updates start working; check no double counting | Unread badge increments on new message; socket accepted with `DEBUG=False` | Revert |

**Decision needed:** whether to purge existing Render logs that may contain note content (owner and compliance). 2026-12-04: no purge before the Data Protection Officer decides what evidence to keep; see the [log privacy assessment](../security/2026-12-04-log-privacy-assessment.md). The print URL tokens are tracked separately in the [token investigation](../security/2026-12-04-print-url-token-investigation.md).

---

## Phase 1 — Instrumentation and baseline

**Status:** Not started. What it needs first (metrics, access, configuration, staging, decisions) is in [Phase 1 preparation](PHASE_1_PREPARATION.md) (Proposed, 2026-12-04).

| Task | P | Change | Cx | Notes |
|---|---|---|---|---|
| 1.1 Request timing and query count | P1 | Middleware that adds `Server-Timing` (total, DB time, query count) and logs a one-line summary per request **without** URLs' query strings or bodies; on staging, a debug toggle to dump repeated SQL | M | Must not log tokens or personal data (reuse `ScrubSensitiveFilter`) |
| 1.2 Production metrics review | P1 | Read Render CPU, memory, restarts, response times, region; database plan and connection limit; Redis memory | S | Needs dashboard access (owner) |
| 1.3 Database statistics | P1 | Enable `pg_stat_statements` on staging; on production only if the Render plan allows and the owner approves | S | Read-only analysis afterwards |
| 1.4 Core Web Vitals | P1 | Vercel Speed Insights or `web-vitals` reporting (LCP, INP, CLS at p75, mobile and desktop separately) | S | Privacy: no patient data in URLs sent to analytics |
| 1.5 Staging with synthetic data | P1 | A seeding command for staging only: realistic clinics, branches, practitioners, patients, appointments over a year, notes with charts, invoices | M | Never runs against production; guarded by database name |
| 1.6 Baseline report | P1 | Record the journeys and endpoints in the [testing strategy](PERFORMANCE_TESTING_STRATEGY.md) before any optimisation | S | The before figures for every later task |

**Acceptance:** baseline numbers exist for every journey and for the top 20 endpoints, on staging and (read-only) production.

---

## Phase 2 — Complete, single data loading (correctness first)

| Task | P | Findings | Change | Cx | Benefit to benchmark | Regression risk | Tests |
|---|---|---|---|---|---|---|---|
| 2.1 Clinical notes complete | P0 | F-02 | Notes lists load every note (follow `next`, or paginate in the UI); profile and workspace use summary data (with 3.3) | M | Correctness; payload size | Missing or reordered notes; branch scope | Patient with 25+ notes shows all; other clinic sees none |
| 2.2 Calendar complete and filtered on the server | P0 | F-02, F-09, F-24 | Send `clinic_branch` (and practitioner) from the Diary; wait for the branch before the first fetch; follow `next` or set a dedicated, documented page size for the calendar range | M | Correctness; one appointment request per visit; smaller payload | Branch permissions (`validate_diary_branch`), extra-diary branches, portal bookings | Week with 150 appointments across 2 branches shows every one in the right branch; Branch Manager limits respected |
| 2.3 Audit the 85 first-page-only call sites | P0/P2 | F-02 | Classify each list by realistic maximum; fix those that can exceed one page (services, staff, cases, packages, inventory, letters, documents, invoices) | L | Correctness | Changes per screen | One test per fixed list |
| 2.4 Remove duplicate fetches | P1 | F-09 | Clients list, clinical documentation, Diary: share requests through TanStack Query keys; `staleTime` for reference data | M | Requests per journey | Stale reference data after edits: invalidate on save | Journey recording shows no duplicate URLs |
| 2.5 Booking concurrency | P1 | F-22 | Transaction plus practitioner row lock around overlap check and save (or exclusion constraint after data cleanup) | M | Integrity | Slightly longer booking under contention; recurring bookings | Two parallel bookings for the same slot: exactly one succeeds |
| 2.6 Stock concurrency | P1 | F-23 | Lock the product row inside the transaction; keep the insufficient-stock rule and movement log | S | Integrity | None expected | Parallel adjustments keep the correct balance and log |

---

## Phase 3 — Backend query efficiency

| Task | P | Findings | Change | Cx | Benefit to benchmark | Regression risk | Tests |
|---|---|---|---|---|---|---|---|
| 3.1 Appointment list without per-row queries | P1 | F-12 | Window-function session number; prefetch `USED` session logs; remove `session_limit_source` from the list (keep where the legacy invoice screen needs it); handle package counts in bulk | M | Queries per calendar load constant in rows; response time at 100 rows | Session numbers must match today's ordering (date, start time, id, all appointments in the case); package badge; invoice flags | Query count equal for 10 and 100 appointments; session numbers equal before and after on staging data |
| 3.2 Fixed per-request cost | P1 | F-14, F-27 | Resolve the user once (middleware sets it for DRF, or the subscription check becomes a DRF permission); fetch only needed user columns where safe | M | Queries per request (−1 at least) | Subscription block on writes must still apply to every `/api/` path; WebSocket auth unchanged | Expired subscription still blocks POST everywhere; query count of a trivial endpoint |
| 3.3 Note list summary serializer | P1 | F-13 | List returns metadata; detail returns decrypted content; print unchanged | M | Payload size, decryption CPU | Screens that read content from the list must switch to detail | Workspace, profile and notes page render the same notes |
| 3.4 Permission checks once per request | P2 | F-15 | Memoise the group's permission map on the user for the request | S | Queries for non-Owner users | Permission changes take effect on the next request (unchanged) | RBAC test suites (`apps.accounts` permission tests) |
| 3.5 Remaining N+1 endpoints | P2 | F-16 | communication-logs, invoices, users, patient-cases, practitioner_performance, contacts/stats, block-appointments | M | Query counts constant in rows | Field values identical | `assertNumQueries` per endpoint with 1 and N rows |

---

## Phase 4 — Frontend delivery

| Task | P | Findings | Change | Cx | Benefit to benchmark | Regression risk | Tests |
|---|---|---|---|---|---|---|---|
| 4.1 Remove unused fonts and shrink the favicon | P1 | F-05 | Delete the Google Fonts links in `index.html`; small favicon | S | LCP, blocking requests | None (fonts unused) | Visual check of landing, login, app |
| 4.2 Route-level code splitting | P1 | F-04 | `React.lazy` + `Suspense` per route group; vendor `manualChunks`; one html2canvas | M | First-load JS size; LCP; time to interactive | Loading states; chunk load failure after deploy (add retry/reload) | Every route loads; build size report |
| 4.3 Persistent layout | P2 | F-06 | Layout route with `<Outlet />`; sockets in an app-level provider | M | Requests and sockets per navigation | Pages that render without the layout; logout must close sockets | Journey recording: no socket reopen on navigation |
| 4.4 Poll only when the socket is down | P2 | F-08 | Stop the 60 s poll while connected | S | Requests per idle minute | Badge staleness if a socket silently dies: keep the ping | Badge updates with socket up and down |
| 4.5 Autosave only on change | P2 | F-10 | Dirty check before each autosave | S | Requests and bytes per open note | The appointment-completion behaviour triggered by the first save (see checklist) | Unchanged note sends nothing; edited note saves within 30 s |
| 4.6 Cleanup | P3 | F-11 | Remove unused components and packages | S | Install and build size | None | Build and lint |

---

## Phase 5 — Infrastructure, background work and caching (driven by Phase 1 numbers)

| Task | P | Findings | Change | Cx | Condition to start |
|---|---|---|---|---|---|
| 5.1 Connection pooling | P1 | F-14, F-20 | psycopg 3 with Django's pool, or PgBouncer; keep `CONN_MAX_AGE=0` semantics safe under ASGI | M | Phase 1 shows connection setup is a significant share of request time |
| 5.2 Region and origin | P1 | F-14, F-25 | Align web, database and Redis regions with users; consider an API host under the same site and measure preflight cost | M | Region confirmed; latency measured from the Philippines |
| 5.3 Workers and memory | P2 | F-25 | Tune `WEB_CONCURRENCY` against measured memory and the database connection limit | S | Render metrics show saturation |
| 5.4 Background jobs | P1 | F-26 | Confirm Celery worker and beat on Render; choose one scheduler for reminders; move email from threads to Celery with retries | M | Services confirmed |
| 5.5 Token blacklist cleanup | P3 | F-21 | Scheduled `flushexpiredtokens` | S | Any time |
| 5.6 Duplicate index cleanup | P3 | F-18 | Drop duplicates not backing constraints | S | After staging `EXPLAIN` review |
| 5.7 Scoped reference-data cache | P3 | Caching | Clinic-scoped cache of services, branches, template metadata with invalidation on save | M | Only if Phase 3 measurements still show these as hot |

---

## Phase 6 — Load testing and regression validation

Run the scenarios in the [testing strategy](PERFORMANCE_TESTING_STRATEGY.md) on staging with synthetic data, compare with the Phase 1 baseline, and walk the [regression checklist](REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md). Booking and stock concurrency tests require Phase 2 tasks 2.5 and 2.6.

---

## Ranked top ten (for planning)

1. 0.1–0.3 Safety hotfixes (P0).
2. 2.1–2.3 Complete lists (P0).
3. Phase 1 instrumentation and baseline (P1).
4. 3.1 Appointment list queries (P1).
5. 2.2 + 2.4 Diary single, server-filtered fetch (P1).
6. 4.1 + 4.2 Fonts and code splitting (P1).
7. 3.3 Note list summary (P1).
8. 3.2 + 5.1 Per-request cost and pooling (P1, pooling after measuring).
9. 0.4 + 4.3 + 4.4 Sockets and layout (P1/P2).
10. 2.5 + 2.6 Booking and stock concurrency (P1 integrity).

## Monitoring per phase

- Response time p50/p95 per endpoint group, error rate, queries per request (from 1.1).
- Database: top statements by total time, connections in use, lock waits.
- Frontend: LCP, INP, CLS at p75 (mobile and desktop), JS transferred per first load, requests per journey.
- Real time: open sockets, reconnects per user per hour.
- Background: reminder and SMS counts per day (to catch duplicates or silence).
