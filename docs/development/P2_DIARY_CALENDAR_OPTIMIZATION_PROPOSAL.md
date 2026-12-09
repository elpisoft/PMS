# P2: Diary (Calendar) performance and completeness proposal

**Status:** Implemented locally (2026-12-09), not committed or deployed. P2-0 is committed (`28a5aec`); its deployment is not confirmed here.
- **P2b, P2a, P2c, P2d, P2e and P2f:** implemented in the working tree and tested locally on synthetic data. Outcomes, results against the targets, and what is still untested are in **§14**.
- **Owner decisions:** all of §12 is decided (Q1 to Q7).

Superseded (2026-12-09): "**Status:** Proposed (investigation and plan, 2026-12-08)", with "P2-0 implemented in the working tree, not committed" and "P2a to P2f: not started".
Superseded (2026-12-08): "Nothing is implemented or approved."
**Scope:** the staff Diary (`frontend/src/features/appointments/`) and the endpoints it calls: appointments, portal bookings, block events, calendar notes, daily statistics, arrivals, practitioners, branches, staff list and the calendar socket.
**Extends:**
- [CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §5 (Diary findings) and §11 P2 (batches P2a to P2e);
- [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md) F-12, F-24 and F-35;
- roadmap items R-05, R-09 and R-18 in [PROJECT_STATUS_AND_ROADMAP.md](PROJECT_STATUS_AND_ROADMAP.md).

This document revalidates those findings against the current tree and adds the measurements behind each batch. It does not replace them.

**Evidence labels:**

| Label | Meaning |
|---|---|
| **Measured (local)** | Run on 2026-12-08 against the current working tree, on the scratch database `pms_scratch_a2` with synthetic data. In-process Django test client: no network, no TLS, no browser. Warm runs, median of 3 to 5 |
| **Prototype (local)** | A scratch-only, in-memory patch of the serializer, measured the same way. Not a repository change |
| **Code-identical** | A browser measurement from 2026-12-07 whose frontend code has not changed since (verified with `git diff 5a3b4ec -- frontend/src/features/appointments`: no changes) |
| **Code-inspected** | Read in the source; not executed |
| **Requires production confirmation** | Only production volumes and timings can answer it. No production request, load test or write was made |

**Times:** local timings show relative change only. They exclude network, TLS, the Render instance and the Vercel edge. Production timings are unknown.

---

## 1. Executive summary

**Completeness comes first. The Diary can show booked or blocked time as free.**
- **Appointments.** An Owner's week returns 100 of 283 appointments. The browser then filters by branch, so a branch shows about a third of its bookings.
  - Following `next`, which is the obvious fix, is not safe on its own. Across a 12-page month it returned **5 duplicate rows and silently skipped 5 others** (Measured (local)).
  - The cause is the sort order (`-date, -start_time`), which is not unique: the month had 192 groups of appointments sharing a date and start time.
- **Blocks.** The Diary loads 20 of 30 blocks for the week.
- **Notes.** The Diary loads 20 of 24 notes.

**Cost.** One page of 100 appointments costs 207 to 209 SQL queries, two per row (F-12). Making the month view complete today would cost:
- 827 queries for one branch;
- 2,485 queries and 1.8 MB for all branches.

**Batching works.** Two per-row serializer lookups were replaced, in a scratch-only prototype, by one lookup per page. The result:
- queries per page fall to **11–19**, whatever the row count;
- the values are identical on 300 rows;
- a complete branch month falls from 827 to 81 queries.

Completeness and the serializer fix therefore ship together.

**Payload.** The Diary grid reads 37 of the 64 fields in each appointment row. A grid-only list would be **44.6% smaller** (153 KB to 85 KB per branch-week). The trade-off: opening an appointment would then need one detail request.

**Arrivals.** Each poll costs 149 queries for 24 arrivals, every 30 seconds, per open Diary. The causes:
- the full serializer;
- a missing `select_related('patient_case')`;
- per-row lookups.

A slim serializer gets this to 10 queries or fewer with **no change to the 30-second interval**. The interval is an owner decision (Q2).

**Duplicate requests.** These are unchanged since the 2026-12-07 browser runs (Code-identical): 16 requests on Diary open, 2 of them duplicates, and 20 duplicates in 69 requests while navigating. The causes:
- the first fetch runs before the branch is chosen;
- a branch dependency is never sent to the server;
- a "count changed, refetch everything" effect;
- a statistics refetch on every socket event;
- no request cancellation.

**Live updates.** The S3-F guarantees are kept unchanged: branch-aware groups, 60-second revalidation and zero queries per broadcast. One reliability gap is new: after a reconnect the Diary does not reload, so events missed while disconnected never appear. After 5 failed retries the socket stops trying.

**Security.** No batch widens access. Every batch reuses the server filters that already exist (`validate_diary_branch`, the customer-family scope, S2 date validation), and every one has regression tests for R-27, R-29, R-30, S2, S3-A, S3-F and S5 to S7.

**Recommended order:**
1. **P2-0:** stable ordering.
2. **P2b:** serializer batching.
3. **P2a:** completeness.
4. **P2c:** request discipline.
5. **P2d:** arrivals.
6. **P2e and P2f:** staff list, practitioner cache and small N+1s.

**Owner decisions** are in §12. Seven questions; Q2 is the only one that changes what users see minute to minute.

---

## 2. Current architecture

### 2.1 Frontend (Code-inspected)

| Piece | File | What it does today |
|---|---|---|
| Page shell | `Diary.tsx` | Owns the branch and practitioner selection. Restores them from `localStorage` (`diary_practitioner_<user>_<branch>`, `diary_view_<user>`) and auto-selects a branch after practitioners load (lines 256–373). Keeps `appointmentRefreshKey` (621), which is bumped by edits and by a count-change effect (686–695) |
| Grid | `Calendar.tsx` | Computes the range: day; week Monday to Sunday; month from the Monday before the 1st to the Sunday after month end. Calls `useCalendarData`. Draws blocks by `visibility_type` (679–690): ALL and SELECTED blocks appear in every branch tab, SELF blocks only in their own clinic. Calls `refetchStats()` on every socket event (609–634) |
| Appointments | `hooks/useAppointments.ts` | Sends `start_date`, `end_date`, `practitioner` and `page_size: 200`; the server caps this at 100. Reads `results` only, then filters branches in the browser (`branch_id ?? clinic`, line 61). `clinicBranchId` is a dependency but is never sent. `fetchIdRef` drops stale responses but cancels nothing. Fetches `portal_bookings` in parallel |
| Blocks | `hooks/useBlockAppointments.ts` | Paginated `/block-appointments/` list (20 per page), first page only. `blockClinicBranchId` is null, so the whole family is requested |
| Notes | `hooks/useNotes.ts` | `/calendar-notes/`, first page only, filtered by branch and practitioner |
| Statistics | `hooks/useDailyStats.ts` | `/appointments/daily_stats/`, only when a branch is set |
| Arrivals | `components/ArrivalsList.tsx` | `useQuery(['today-arrivals'])` with `refetchInterval: 30000`, then a browser-side filter for ARRIVED today |
| Staff list | `hooks/useClinicUsers.ts` | Loads `/users/` on Diary open, through a module-level cache. Only the event modals use it |
| Live updates | `hooks/useCalendarSocket.ts` | `/ws/calendar/` with a bearer subprotocol. Backoff from 3 to 48 s, `MAX_RETRIES = 5`, then gives up. No refetch after reconnect |
| Opening an appointment | `AppointmentView` | Uses the grid row object as is; there is no detail fetch |

TanStack Query is used for arrivals only. Calls elsewhere to `invalidateQueries(['appointments'])` and `(['diary-appointments'])` have no effect on the Diary.

### 2.2 Backend (Code-inspected)

| Endpoint | Code | Notes |
|---|---|---|
| `GET /api/appointments/` | `AppointmentViewSet.get_queryset` (`views.py` 167–251) | **Filters:** customer family (active branches); archived cases and patients excluded; `clinic_branch` through `validate_diary_branch`; active-practitioner subquery; CANCELLED excluded on list; `query_date_range` (S2). **Loading:** wide `select_related`, plus prefetched `_active_invoices` and `_invoice_versions`. **Paging and order:** `StandardPagination` (20, max 100); model ordering `-date, -start_time`, which is **not unique** |
| `AppointmentSerializer` | `serializers.py` 55–380 | Per row: `get_case_session_number` runs one query; `get_is_covered_by_package` runs one `session_logs` exists query; `get_package_invoices_count` runs for PACKAGE cases only |
| `portal_bookings` | `views.py` 643 | 5 queries; loops in Python |
| `today_arrivals` | `views.py` 1436 | Whole family, Manila date. `select_related` misses `patient_case`. Full serializer |
| `daily_stats` | `views.py` 1473 | S2 customer check; no Diary branch check (S3-B, B-5 open). Calls `get_occupancy_stats` |
| `practitioners` | `views.py` 1171–1337 | Cached for 5 minutes under `practitioners_v4_<main>_<branch>`, never invalidated. One `branch_accesses` query per practitioner on a cold load. Debug INFO logging loops the queryset |
| `/block-appointments/` and `/calendar/` | `views.py` 1601–1760 | Visibility filter plus `.distinct()`. `?clinic_branch=` restricts to that clinic, including ALL and SELECTED blocks. The `calendar` action is unpaginated. `visible_to_users` is queried per row |
| `/calendar-notes/` | `views.py` 1765 | Paginated. Users are queried per row |
| `available_slots` | `views.py` 806 | The staff frontend does not call it; FEATURES records a 500. Without a practitioner it reads appointments and blocks across customers (Code-inspected) |

**Indexes:**
- appointments: `(clinic, date, status)`, `(practitioner, date)`, `(patient, date)`, `(service, date)`;
- blocks and notes: `(clinic, date)` and `(date)`.

These cover every Diary filter. Whether the planner uses them at production volume Requires production confirmation (`EXPLAIN`).

### 2.3 Availability and conflicts (Code-inspected)
- `is_appointment_within_availability` (`availability_service.py` 179) runs on every staff save: in the serializer `validate`, in `Appointment.clean`, in rebook and recurring flows, and in the patient serializer.
- A practitioner with no duty schedule for a day falls back to clinic hours, 6:00 AM to 9:00 PM minus 12:00 PM to 1:00 PM (`get_practitioner_working_windows`, around line 155). This rule is unchanged by P2.
- The overlap check runs against the practitioner's active appointments that day, without a lock (F-22).
- Blocks never refuse a staff booking (owner decision, 2026-10-26).

**The Diary's grey "off duty" shading** comes from the cached `practitioners` response. It can lag a schedule change by up to 5 minutes. Server validation stays correct throughout, so an unavailable slot is never *saved*; it can only be *drawn* as available for up to 5 minutes.

---

## 3. Revalidated findings

| Id | Finding (original) | Status on the current tree, 2026-12-08 | Evidence |
|---|---|---|---|
| **F-48** | Block events: paginated list, whole family, 20 per page, not refetched on a branch change | **Still present.** Week: 20 of 30 on the first page; following `next` gives 30 over 2 pages and 44 queries. The `calendar` action without `clinic_branch` returns all 30 in one request (36 queries). With `clinic_branch` it returns 10, which **drops ALL and SELECTED blocks created at other branches**. Those blocks show in every tab today, so P2a must keep the family-wide call | Measured (local) |
| **F-49** | Calendar notes stop at 20 | **Still present.** Branch 1: 20 of 24; following `next` gives 24 over 2 pages and 36 queries | Measured (local) |
| **F-12** | Appointment serializer: about 2 queries per row | **Still present.** Week, as sent: 209 queries per 100 rows. A practitioner's week: 109 per 48. A day: 113 per 48. The repeated shapes are 100× the session-number query and 100× the `session_consumption_logs` exists query | Measured (local) |
| **F-50** | Fetch cascade and identical refetches | **Still present.** Diary frontend code unchanged since 5a3b4ec. Causes confirmed: branch auto-select after the first fetch; `clinicBranchId` dependency not sent; count-change effect (`Diary.tsx` 686–695); `refetchStats` on every socket event; no `AbortSignal` | Code-identical; Code-inspected |
| **F-35** | Arrivals polled every 30 s through the full serializer | **Still present.** 149 queries, 48 ms, 39 KB for 24 rows, polled every 30 s. Repeated shapes: 24× `patient_cases` (missing `select_related`), 24× session number, 24× `session_logs` | Measured (local) |
| **F-54** | Staff list loaded at Diary open | **Still present.** `useClinicUsers` runs on mount; the module cache only saves repeat loads within the page session | Code-inspected |
| F-02 and F-24 (related) | Page cap of 100, browser branch filter | **Still present.** Week, Owner: 100 of 283. With the server branch filter: b1 returns 95 of 95. **New:** following `next` under the current ordering repeated 5 rows and skipped 5 in a 1,125-row month | Measured (local) |

**Notes that are out of date** (flagged per the workflow rule, not edited elsewhere):
- Core audit §5.4 cites `views.py:104-195`, `:1352-1387` and `:1389-1417`. S2, S3-A and R-30 have moved these to roughly 167–251, 1436 and 1473.
- The core audit's 209-query figure was measured on a slightly smaller seed (288 appointments a week; 283 today). The per-row cost is unchanged.

---

## 4. Frontend bottlenecks

| # | Bottleneck | Effect | File and line |
|---|---|---|---|
| FE-1 | The first appointment fetch runs before the branch auto-select; the select then refetches | One superseded full request on every open | `Diary.tsx` 256–373; `useAppointments.ts` |
| FE-2 | `clinicBranchId` is a fetch dependency but is not sent | A branch switch refetches **the identical URL** | `useAppointments.ts` 12–65 |
| FE-3 | The count-change effect bumps `appointmentRefreshKey` whenever the number of grid appointments changes | A branch switch, or a socket create or delete, triggers a second full refetch | `Diary.tsx` 686–695 |
| FE-4 | `refetchStats()` on every socket event | Each live event costs a `daily_stats` call (8 queries) per open Diary. A recurring series of N bookings causes N calls | `Calendar.tsx` 609–634 |
| FE-5 | No cancellation; stale responses are ignored only after the server has done the work | Fast date or view navigation runs every superseded request in full on the server | `useAppointments.ts` 25–57 |
| FE-6 | No cache per range | Returning to a week just seen refetches everything | all hooks |
| FE-7 | Blocks and notes stop at the first page | Missing blocks and notes (§6) | `useBlockAppointments.ts`, `useNotes.ts` |
| FE-8 | The staff list is fetched on open | 1 request, 33 queries, 18 KB, plus contact data the grid never shows (SEC-29 overlap) | `useClinicUsers.ts` |
| FE-9 | No refetch after a socket reconnect; the socket gives up after 5 retries | Missed events stay missing until the user navigates | `useCalendarSocket.ts` 17, 137–175 |
| FE-10 | Arrivals filter for ARRIVED in the browser over the whole family | Downloads every arrival row, then discards most | `ArrivalsList.tsx` |

**Re-renders:** `Calendar.tsx` is about 3,100 lines and recomputes its by-date maps whenever any data array changes (F-41). P2c's stable query results reduce how often this happens. P2 proposes no component split.

---

## 5. Backend and database bottlenecks

| # | Bottleneck | Measured | Fix (batch) |
|---|---|---|---|
| BE-1 | Per-row `get_case_session_number`, one query per row | 100 queries per page | One page-level query, `patient_case_id IN (…)` ordered by case, date, start time and id; numbered in Python. Prototype: identical values (P2b) |
| BE-2 | Per-row `get_is_covered_by_package`, one exists query per row | 100 queries per page | One page-level `SessionConsumptionLog` query: `appointment_id IN (…)`, `action='USED'` (P2b) |
| BE-3 | Non-unique ordering `-date, -start_time` | 5 duplicates and 5 skipped rows in a 12-page month | Add `-id` as the last tie-breaker on the list (P2-0) |
| BE-4 | Full serializer for grid lists | 1.6 KB per row, 64 fields | Slim list serializer of about 37 fields; full record on open (P2b, Q3) |
| BE-5 | Arrivals: full serializer, no `select_related('patient_case')` | 149 queries per poll | Slim arrivals serializer and `select_related` (P2d) |
| BE-6 | Blocks: `visible_to_users` queried per row | 20 repeats on 20 rows; 36 queries for 30 rows | `prefetch_related('visible_to_users')` (P2f) |
| BE-7 | Notes: user names queried per row | 22 repeats | `select_related` on the user foreign keys (P2f) |
| BE-8 | Practitioners: 5-minute cache never invalidated; per-practitioner `branch_accesses` query when cold; debug loop logging | 21 queries cold, 3 warm | Invalidate on schedule, access or practitioner change; prefetch accesses; remove the debug loop (P2f) |
| BE-9 | `calendar` block action has no date-range guard | Without dates, returns every block of the family | Require both dates (S2's `query_date_range` already validates them) (P2a) |
| BE-10 | `daily_stats` loops over days and practitioners in Python | 8 queries (10 cold) for a branch-day | Unchanged in P2. Its scope is S3-B (B-5); its definition is D-7 (S3-E) |
| BE-11 | `available_slots` unscoped across customers; unused by the staff frontend; records a 500 | Not measured | Q7 |

**The database is not the bottleneck locally.** Every Diary query is index-backed, and each runs in under 1 ms on 3,168 appointments. The cost is the **number** of round trips. On production (Render to a managed PostgreSQL, with a new TLS connection per request, F-20), each round trip costs more than locally, so the query count matters even more there (Requires production confirmation).

---

## 6. Data completeness

**Rule for every P2 batch:** every booked slot, block and note in the visible range loads, or the screen says plainly that it is incomplete. Never return fewer rows to save time.

| Data | Exists (week unless stated) | Loaded today | Cause | P2 fix |
|---|---:|---:|---|---|
| Appointments, Owner, all branches | 283 | 100 | Page cap of 100; branch filter in the browser after the cut | Send `clinic_branch`; follow `next` under a stable order (P2-0, P2a) |
| Appointments, Owner, branch 1 | 95 | about 32 after the browser filter | Same | Same. Measured with the server filter: 95 of 95 |
| Appointments, month, all branches | 1,125 rows reported by `count` | 100 today. Following `next`: 1,120 unique, **5 duplicates, 5 missing** | Non-unique ordering | P2-0 tie-breaker, then follow `next` |
| Blocks, family | 30 | 20 | Paginated list, first page | Unpaginated `calendar` action, **without** `clinic_branch` so the ALL and SELECTED rule holds; refetch on branch change |
| Notes, branch 1 | 24 | 20 | First page only | Follow `next` (2 pages here) |
| Arrivals today | 24 | 24 | Unpaginated action | No change needed for completeness |

**Branch Managers and Staff** of one branch load their whole week today (95 of 95) only because their branch is under the 100 cap at this volume. A branch with more than 100 bookings in a week, or in a month view, would be cut the same way. Requires production confirmation of real weekly volumes.

**Safety limit:** P2a follows `next` until it is null. If a range ever exceeds a ceiling (Q4), the Diary shows a visible banner: "Not all appointments are shown for this range. Switch to week or day view." Rows are never dropped silently.

**Block conflict warnings** (`useBlockConflictDetection`) check only loaded appointments. They become correct as soon as P2a loads every row.

---

## 7. Arrivals and live updates

### 7.1 Why arrivals cost 149 queries (Measured (local))
For 24 arrivals:
- 24× `patient_cases`: `patient_case` is not in the `select_related`;
- 24× session number;
- 24× `session_logs`;
- the rest are per-row invoice and package lookups.

The arrivals list shows patient, time, practitioner, service and arrival status. It needs none of the session or invoice fields.

### 7.2 Frequency
`refetchInterval: 30000` gives 120 calls an hour per open Diary, about 17,900 queries an hour at this volume. With a slim serializer, 120 calls an hour cost about 1,200 queries an hour **without changing the interval**. Whether to rely on socket events and lengthen the poll is Q2. The interval is not changed without approval.

### 7.3 Live updates (S3-F, kept as is)
- **Delivery:** per-branch channel groups; membership follows `validate_diary_branch`.
- **Revalidation:** `live_access` checks access again every 60 s; a revoked or deactivated user is dropped.
- **Owner:** joins every branch of the family.
- **Costs:** a broadcast costs 0 queries; a connect 2–6 queries; notification recipients 4 queries.
- **No duplicate events.**

### 7.4 Gaps P2c addresses (Code-inspected)
- **No refetch after reconnect:** events during the gap are lost. Fix: on `onopen` after a reconnect, invalidate the visible range's appointments, blocks, notes and arrivals once.
- **Gives up after 5 retries** (about 93 s in total). Fix: keep retrying with the backoff capped at 48 s while the tab is visible; reconnect at once when it becomes visible again.
- **`refetchStats` storm:** debounce to one call per 2 s, and only for events in the selected branch and date.
- **Count-change cascade:** apply socket creates and deletes in place (the existing filter helpers in `useAppointments.ts` from line 104), with no full refetch.
- **Arrivals:** invalidate `['today-arrivals']` on arrival-status and create or delete events for today.

**Live-update overhead after P2c:**
- no extra request per event, apart from the debounced statistics call;
- one refetch per reconnect;
- S3-F server costs unchanged.

---

## 8. Security and branch access

**S3 status, checked against the docs and the tree, 2026-12-08:**
- **S3-A** (Diary branch writes) and **S3-F** (live-update branch isolation): implemented in the working tree, tested locally, **not committed** (`live_access.py` and the S3-A and S3-F tests are untracked).
- **S3-0, S3-B (arrivals and daily statistics: B-4, B-5), S3-C to S3-E and S3-G:** not started.
- **Approved decisions:** D-1, D-2, D-3, D-4, D-7.
- **Open decisions:** D-5, D-6, D-8 to D-13 and D-14 to D-17.

**What every P2 batch keeps:**

| Guarantee | How P2 keeps it |
|---|---|
| Customer isolation (R-27, R-30, S5 to S7) | P2 adds no new queryset. Page-level lookups take their ids from the already-scoped page, so they cannot reach another customer's rows |
| Owner has every branch | The Owner's `clinic_branch` choices and family-wide queries are unchanged |
| Branch users only see authorized branches (S3-A, D-2) | P2a moves the branch filter from the browser to the server, where `validate_diary_branch` already returns 403 for an unauthorized branch. Measured: a branch-2 Practitioner gets 403 for branch 1. This is **stricter** than today, where the browser receives other branches' rows and hides them |
| View-only never grants edit or booking | P2 touches only read paths. Writes keep `_diary_write()` and the S3-A checks |
| Booking and availability respect branches | `is_appointment_within_availability` and the overlap check are untouched. P2f's practitioner-cache invalidation makes the drawn shading match the server sooner |
| S2 date validation | Every list keeps `query_date_range`. P2a additionally requires dates on the block `calendar` action |
| S3-F live delivery | Unchanged on the server. Client changes only decide what to refetch after an authorized event |
| Arrivals and daily statistics scope | **Not changed by P2.** They stay whole-family until S3-B (B-4, B-5) ships; P2d makes arrivals cheaper, not wider |

**Observations for S3, not P2 scope:**
- `practitioners` (Code-inspected) returns its cached list for any `clinic_branch` of the caller's own family, without `validate_diary_branch`. It stays inside one customer (names and duty hours). It belongs with S3-B or S3-D, not P2.
- `available_slots` reads across customers when called without a practitioner (BE-11, Q7).

---

## 9. Measured baseline

**Environment:**
- scratch database `pms_scratch_a2` (PostgreSQL, local), `REDIS_URL=` empty, `DEBUG=False`;
- synthetic seed: family X with 3 clinics, 6 practitioners, 900 patients, 3,168 appointments, 425 invoices, 30 blocks this week and 30 notes; family Y with 1 clinic;
- run through the Django test client in process, with JWT bearer tokens.

**Scripts:** `p2_measure.py` and `p2_extra.py`, in the session scratchpad, outside the repository.

### 9.1 API (Owner unless stated; queries warm, cold in brackets)

| Request | Queries | Time | Size | Rows |
|---|---:|---:|---:|---|
| Appointments, week, as the Diary sends it | 209 | 109 ms | 160 KB | 100 of 283 |
| Appointments, week, `clinic_branch` = b1 | 207 | 91 ms | 153 KB | 95 of 95 |
| Appointments, week, one practitioner | 109 | — | 77 KB | 48 |
| Appointments, day | 113 | — | — | 48 |
| Appointments, month, b1, all pages | 827 (4 pages) | 396 ms | 605 KB | 376 |
| Appointments, month, all branches, all pages | 2,485 (12 pages) | 1,274 ms | 1.8 MB | 1,125 received, 1,120 unique |
| `portal_bookings` | 5 | — | < 1 KB | 0 |
| Blocks, as sent (first page) | 27 | — | — | 20 of 30 |
| Blocks, list, all pages | 44 (2 pages) | — | — | 30 |
| Blocks, `calendar`, family | 36 | — | — | 30 |
| Blocks, `calendar`, b1 | 16 | — | — | 10 (ALL and SELECTED from other branches dropped) |
| Notes, b1, first page | 26 | — | — | 20 of 24 |
| Notes, b1, all pages | 36 (2 pages) | — | — | 24 |
| `daily_stats`, b1 | 8 (10) | — | — | — |
| `today-arrivals` | 149 | 48 ms | 39 KB | 24 |
| `practitioners` | 3 (21) | — | — | — |
| Branches | 3 (11) | — | — | — |

**Branch Manager and Staff of b1:**
- week: 208 queries, 95 of 95;
- day: 45 queries;
- blocks as sent: 18 queries, 10 rows.

**Practitioner of b2:**
- `clinic_branch` = b1 returns 403;
- `daily_stats` for b1 returns 200 (B-5 open);
- arrivals cover the whole family (B-4 open).

### 9.2 Prototype (local): page-level lookups instead of two per-row queries

| Request | Today | Prototype | Values identical |
|---|---:|---:|---|
| Week, as sent (100 rows) | 209 queries | 11 queries, 60 ms | Yes |
| Week, b1 (95 rows) | 207 queries, 91 ms | 19 queries, 51 ms | Yes |
| Day (48 rows) | 113 queries | 19 queries, 41 ms | Yes |
| Month, b1, all pages (376 rows) | 827 queries, 396 ms | 81 queries, 244 ms | Yes (checked on 300 rows) |

The remaining queries per page are constant: authentication, scope, `validate_diary_branch`, the page query and the prefetches.

### 9.3 Payload (local)
- A branch-week of 95 rows: 152.8 KB compact JSON, 64 fields per row.
- Keeping only the 37 fields the grid, hover card, badges, conflict detection and reminder badges read: **84.6 KB (−44.6%)**.
- The field list came from a code search of `Calendar.tsx`, `AppointmentHoverCard`, `DraggableEventButton`, `useAppointments` filters, `AppointmentView`, `reminderResponse.tsx` and `ViewAllAppointmentModal`.
- Fields used only after opening an appointment or generating an invoice (`case_session_number`, `is_covered_by_package`, `package_invoices_count`, `session_limit_source`, `private_package_*`, `cancellation_reason`, `dna_followup_*`) move to the detail request.

### 9.4 Browser request patterns (Code-identical, 2026-12-07, Owner, local)

| Step | Requests (duplicates) | SQL queries | JSON |
|---|---|---:|---:|
| Open the Diary (week) | 16 (2) | 732 | 400 KB |
| Next week | 7 (2) | 444 | 315 KB |
| Day view | 9 (4) | 346 | 226 KB |
| Month view | 9 (4) | 684 | 492 KB |
| Branch switch (month) | 7 to 9 (2 to 4) | 455 to 687 | 323 to 486 KB |
| Idle 65 s | 4 (arrivals ×3) | 456 | 114 KB |

**Totals:** 20 duplicates in 69 Diary requests.

**Not re-run in a browser for P2**, because the frontend code is unchanged. A new browser run is part of each batch's after-measurement.

### 9.5 Production
Not measured. Production volumes, endpoint timings, index use and connection cost all Require production confirmation. The core audit's §9.5 (2026-12-07, unauthenticated) gave a 0.15–0.24 s API round trip from the owner's machine. Each Diary open sends 16 requests, many of them in sequence, so the request count matters more than local milliseconds suggest.

---

## 10. Recommended batches

Each batch is separately approvable, implemented in small chunks, documented in the CHANGELOG and measured before and after with the same scripts.

### P2-0: stable ordering (prerequisite for P2a)
- **Problem:** following `next` repeats and skips rows (§6).
- **Root cause:** ordering `-date, -start_time` is not unique.
- **Backend:** `AppointmentViewSet` list ordering becomes `-date, -start_time, -id`. The model `Meta.ordering` is not changed, so there is no migration. ~~Blocks and notes get the same `-id` tie-breaker.~~ Superseded (2026-12-08): the P2-0 brief excluded blocks and notes. They get the tie-breaker in P2a, when their lists are first paged through.
- **Frontend:** none.
- **Endpoints:** `/api/appointments/`, `/api/block-appointments/`, `/api/calendar-notes/`.
- **Benefit:** paging becomes exact. It also fixes the profile history and any other paged consumer.
- **Security:** none.
- **Regression risk:** very low. Only rows that share a date and time change their relative order. The patient profile history shows them by id within equal times.
- **Tests:** 250 appointments in 5 time slots, paged at 20, 50 and 100. Every id appears exactly once, and the order is identical across two runs.
- **Before → after:** 5 duplicates and 5 missing in the month → 0 and 0.
- **Depends on:** nothing.

**P2-0 outcome (2026-12-08): implemented in the working tree and tested locally. Not committed or deployed.**
- **Root cause, confirmed:**
  - `AppointmentViewSet` used DRF's `OrderingFilter` with no view `ordering`, so the list fell back to the model's `Meta.ordering` (`-date, -start_time`);
  - a supported `?ordering=` (`date`, `start_time`, `created_at`) replaced it, again without a unique key;
  - `StandardPagination` is page-number (`OFFSET`/`LIMIT`) pagination, one query per page, so PostgreSQL could order tied rows differently on each page query.
- **Affected retrieval paths:**
  - every caller of `GET /api/appointments/`: the Diary day, week and month views (`useAppointments`, through `getAppointments`), the client profile history (`?patient=`), `getUpcomingAppointments` and the appointment detail modal's "next appointment" (`ordering=date,start_time`);
  - the Diary still reads only the first page until P2a;
  - **not changed (out of scope):** `/api/appointments-print/` (Manage → Print appointments; `ordering = ['date', 'start_time']`, paged, same tie issue), blocks and calendar notes.
- **Change:**
  - new `backend/apps/common/ordering.py`: `StableOrderingFilter` and `with_tiebreaker()`. They keep the requested or default order and append the primary key, in the direction of the first sort key, unless the ordering already contains `id` or `pk`;
  - `backend/apps/appointments/views.py`: `AppointmentViewSet.filter_backends` uses `StableOrderingFilter`, and `ordering = ['-date', '-start_time']` (the model default, made explicit);
  - resulting orders: default `-date, -start_time, -id`; `?ordering=date,start_time` gives `date, start_time, id`; an unsupported `?ordering=` value falls back to the default, as before;
  - no change to the page size (20), the maximum (100), filters, scope, the serializer, the model or migrations.
- **Tests:** new `backend/apps/appointments/test_p2_0_stable_ordering.py`, 16 tests on synthetic data.
  - **Data:** customer X has 3 clinics and 216 visible appointments in January 2027: 4 per clinic at 8:00 AM and 4 at 9:00 AM every day of one week, plus 2 at 10:00 AM on every other day. Customer Y has the same times. Rows are inserted in a shuffled order, so ids do not follow time.
  - **Checks:** default and custom orderings, unsupported orderings, page sizes 3 to 100, repeated traversals, day, week and month ranges, branch and practitioner filters, restricted Staff scope (403 for another branch), customer isolation, cancelled rows, the SQL `ORDER BY`, the unchanged page size and maximum.
  - **Result:** 16 tests OK.
  - **The tests detect the bug:** the same module run with the pre-P2-0 ordering restored in memory (a scratch runner outside the repository) failed 22 subtests. For example, the month at 7 per page returned 216 rows but only 199 distinct ids.
- **Not prevented:** offset pagination reads each page at a different moment. A row created, deleted or moved between two page requests can still shift later pages. P2a should follow `next` quickly and refetch on socket events; a single-response calendar endpoint (P2a option) would remove this window.
- **Found by the tests (pre-existing, unchanged):** with `?practitioner=` the list includes CANCELLED rows (the exclusion only runs without a practitioner). The grid hides them in the browser. P2a should decide whether the server excludes them, since they count toward the page cap.

### P2b: serializer cost (F-12), with R-09
- **Problem:** 2 queries per row; 64 fields per row.
- **Root cause:** `get_case_session_number` and `get_is_covered_by_package` query per row; one serializer serves every use.
- **Backend:**
  - `AppointmentSerializer` reads both values from a per-request lookup computed once over the page's ids: case numbering by `(patient_case_id, date, start_time, id)` and `USED` consumption logs, with the same status rules as today. The lookup is built in `list()` and `today_arrivals()` and passed through the serializer context. Without it, the per-row methods run as today, so retrieve and write responses are unchanged.
  - A new `AppointmentListSerializer` with the ~37 grid fields, chosen by `?view=calendar` or a dedicated action (Q3).
- **Frontend:** if Q3 is accepted, `AppointmentView` fetches `GET /api/appointments/<id>/` on open and shows the grid row's data while loading. Types are split into `AppointmentListItem` and `Appointment`.
- **Files:**
  - `backend/apps/appointments/serializers.py` and `views.py`;
  - `frontend/src/features/appointments/types`, `AppointmentView` and `appointment.api.ts`.
- **Benefit:** 207 → about 19 queries per page (Prototype); payload −44.6% with the slim list.
- **Security:** the lookups use ids from the already-scoped page, so there is no new scope. The detail fetch uses the existing scoped `retrieve`, which returns 404 for another customer (R-27, R-30).
- **Regression risk:** session numbers on clinical documentation and invoices. Mitigated by keeping the full serializer for retrieve and by fixture-equality tests.
- **Tests:**
  - `assertNumQueries` constant for 10 and 100 rows;
  - session numbers and the `is_covered_by_package` flag identical before and after on fixtures with PACKAGE, PRIVATE_PACKAGE and plain cases;
  - the R-27, R-29, R-30, S5, S6 and S7 suites unchanged.
- **Before → after:** week 209 → ≤ 20 queries; branch month 827 → ≤ 90; branch-week payload 153 KB → ≤ 90 KB with the slim list.
- **Depends on:** S1 (done, `9a1afa0`); S3-A and S3-F committed first, because they share `views.py`.

### P2a: completeness (F-02, F-24, F-48, F-49), with R-05
- **Problem:** §6.
- **Root cause:** page cap, browser-side branch filter, first page only for blocks and notes.
- **Frontend:**
  - `useAppointments` sends `clinic_branch` (and `practitioner`) and stops filtering branches in the browser.
  - It follows `next` until null, under a ceiling with a visible banner (Q4).
  - Requests are held until the branch selection has settled (fixes FE-1).
  - `useBlockAppointments` calls `getBlockAppointmentsCalendar` **without** `clinic_branch`, with the date range, and refetches on branch change. The `visibility_type` drawing rule in `Calendar.tsx` 679–690 stays unchanged.
  - `useNotes` follows `next`.
- **Backend:**
  - P2-0;
  - the block `calendar` action requires both dates and adds `prefetch_related('visible_to_users')`;
  - optional: an unpaginated, date-bounded calendar list for appointments (`/appointments/calendar/?start_date&end_date&clinic_branch`) with a hard row limit and an `incomplete: true` flag. This returns one response instead of 4 to 12 pages. **Recommended** once P2b is in, because P2b's per-page constant makes one big page cheaper than many small ones.
- **Endpoints:** `/api/appointments/`, `/api/block-appointments/calendar/`, `/api/calendar-notes/`.
- **Benefit:** every booked slot, block and note is drawn.
- **Security:** stricter than today (§8). Restricted users stop receiving other branches' rows.
- **Regression risk:**
  - Branch Managers' extra branches;
  - the Owner switching branches;
  - socket-injected rows;
  - portal bookings;
  - month cost if P2b is not in first.
- **Tests:**
  - backend: a 3-branch family with more than 150 appointments per branch per week returns every row of the selected branch across pages; 30 blocks return 30; another customer sees 0; a restricted user requesting another branch gets 403;
  - frontend: hook tests with paged mocks, the banner at the ceiling, and the block drawing rule per tab;
  - a browser run with per-day counts.
- **Before → after:**
  - Owner week, b1: about 32 → 95 of 95;
  - month, b1: 100 → 376 of 376;
  - blocks: 20 → 30 of 30;
  - notes: 20 → 24 of 24.
- **Depends on:** P2-0. P2b first, or in the same release.

### P2c: request discipline and caching (F-09, F-50), with R-18
- **Problem:** duplicates, cascades, no cancellation, no cache.
- **Root cause:** §4, FE-1 to FE-6 and FE-9.
- **Frontend:**
  - appointments, blocks, notes, portal bookings and statistics move to TanStack Query, keyed by `[kind, start, end, branch, practitioner]`, with the request `signal` passed to axios so that superseded requests are cancelled;
  - `staleTime` per Q2;
  - `placeholderData` is **not** used across branches or ranges: a switch shows a loading state, never the previous branch's rows under the new tab;
  - the count-change effect (`Diary.tsx` 686–695) is removed;
  - socket events update the cache in place; statistics are debounced;
  - refetch once after a socket reconnect; retry while the tab is visible;
  - edits invalidate the affected keys. This replaces `appointmentRefreshKey`.
- **Files:**
  - `Diary.tsx`, `Calendar.tsx` (data wiring only);
  - `hooks/useAppointments.ts`, `useBlockAppointments.ts`, `useNotes.ts`, `useDailyStats.ts`, `useCalendarData.ts`, `useCalendarSocket.ts`;
  - `appointment.api.ts` (accepts `signal`).
- **Benefit:** 0 duplicate URLs; revisits within the cache window send 0 requests; events missed during a disconnect are recovered.
- **Security:** cache keys include the branch, and the cache is cleared on logout: `frontend/src/store/auth.store.ts` already calls `queryClient.clear()` (Code-inspected). The S3-F server side is unchanged.
- **Regression risk:** live updates are the main risk: creates, edits, drags and resizes, recurring series, cancellations and arrivals. Also stale data if invalidation misses a path.
- **Tests:**
  - hook tests: cancellation, keys, debounce, refetch on reconnect;
  - a browser run: open, next week, day, month, branch switch and return, each showing 0 duplicate URLs;
  - two-browser live test: user A books, user B sees it without reload; B disconnects, A books, B reconnects and sees it.
- **Before → after:**
  - open: 16 requests (2 duplicates) → ≤ 11 (0 duplicates);
  - navigation: 20 duplicates in 69 → 0;
  - stats calls per socket event: 1 → ≤ 1 per 2 s.
- **Depends on:** P2a (the new hook shapes); the D-11 / Q2 decision; S3-F committed.

### P2d: arrivals (F-35)
- **Problem:** 149 queries per poll, every 30 s.
- **Root cause:** §7.1.
- **Backend:** `today_arrivals` uses a slim `ArrivalSerializer` (id, patient name, time, practitioner, service, colour, arrival status and time, branch) with `select_related` for `patient`, `patient_case`, `practitioner__user`, `service` and `clinic`. Optional `?status=ARRIVED` server-side filter, to replace the browser filter.
- **Frontend:** `ArrivalsList.tsx` reads the slim shape, is invalidated by socket arrival events, and polls on the interval decided in Q2.
- **Benefit:** 149 → ≤ 10 queries and 39 KB → about 5 KB per call (Estimate, from 24 rows × about 200 bytes).
- **Security:** the scope stays whole-family until S3-B (B-4). P2d does not widen it; when S3-B ships, it narrows it.
- **Regression risk:** the arrivals panel's fields, and the "Arrived" badge counts.
- **Tests:** `assertNumQueries` ≤ 10 for 5 and 50 arrivals; field-equality for the displayed fields; Manila date at 7:30 AM and 11:30 PM.
- **Before → after:** about 17,900 → ≤ 1,200 queries per hour per open Diary at a 30 s interval.
- **Depends on:** P2b (shared lookup code) optional; S3-B for scope.

### P2e: staff list (F-54)
- **Problem:** the `/users/` list, with contact data, loads on every Diary open.
- **Frontend:** `useClinicUsers` is called only when an event modal opens (`EventViewModal` and the block form), and the module cache is kept.
- **Backend:** none now. S4 (SEC-29) later adds a slim directory.
- **Benefit:** 1 request, 33 queries and 18 KB fewer per open.
- **Security:** fewer contact details sent to the browser.
- **Risk:** a short load in the event modal's user picker. Tests: modal opens and lists users; Diary open shows no `/users/` call.
- **Depends on:** nothing. S4 later.

### P2f: availability shading and small N+1s
- **Practitioner cache (Priority E):**
  - delete `practitioners_v4_<main>_*` whenever a practitioner's duty schedule, branch access, lunch or active state changes, using a signal or an explicit call in the save paths;
  - prefetch `branch_accesses`;
  - remove the debug loop logging (F-17, F-44).
- **Blocks:** `prefetch_related('visible_to_users')`.
- **Notes:** `select_related` on the user foreign keys.
- **Benefit:**
  - shading matches the server immediately after a schedule change (today, up to 5 minutes later);
  - blocks drop from 36 to about 16 queries;
  - notes drop from 26 to about 6 per page.
- **Security:** none new. The server-side availability check is unchanged, so no unavailable slot can be saved, before or after.
- **Tests:** change a duty schedule, and the next `practitioners` call reflects it; `assertNumQueries` constant for blocks and notes at 10 and 30 rows.
- **Depends on:** nothing.

---

## 11. Targets

**Proposed acceptance numbers, not results.** Measured locally on the same seed and scripts; production confirmed separately (read-only) after deployment.

| Measure | Baseline (Measured (local) or Code-identical) | Target |
|---|---|---|
| Appointment API, branch-week | 207 queries, 91 ms, 153 KB | ≤ 20 queries; ≤ 90 KB with the slim list |
| Appointment API, branch-month, complete | 827 queries, 396 ms, 605 KB (4 pages) | ≤ 90 queries; every row exactly once |
| Rows shown, Owner branch-week | about 32 of 95 | 95 of 95 |
| Duplicates or skips when paging | 5 and 5 in 1,125 | 0 and 0. **Met in tests, 2026-12-08 (P2-0, local)** |
| Blocks, week | 20 of 30; 27 queries | 30 of 30 in one request; ≤ 18 queries |
| Notes, branch-week | 20 of 24; 26 queries | 24 of 24; ≤ 12 queries in total |
| Arrivals | 149 queries, 39 KB, every 30 s | ≤ 10 queries, ≤ 8 KB; interval per Q2 |
| Diary open (browser) | 16 requests, 2 duplicates, 732 queries | ≤ 11 requests, 0 duplicates, ≤ 150 queries |
| Navigation (browser) | 20 duplicates in 69 requests | 0 duplicates; 0 requests on a revisit within the cache window |
| Branch switch | 7 to 9 requests (2 to 4 duplicates), 455 to 687 queries | ≤ 4 requests, 0 duplicates, ≤ 80 queries |
| Live update, per socket event | Up to 1 full appointment refetch plus 1 `daily_stats` | 0 refetches; ≤ 1 debounced stats call per 2 s |
| Live update, missed events after a reconnect | Lost until navigation | Recovered with one refetch |
| Availability shading after a schedule change | Up to 5 minutes stale | Next request |

---

## 12. Owner decisions

These are only the questions the docs do not already answer. D-10, D-11 and D-12 are open in the [S3 proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md) §10; Q1, Q2 and Q5 below are those decisions, with the P2 facts added.

**Q1 (D-10). Does the Owner need an "All branches" Diary view?** **Decided (2026-12-08): No.** The Diary keeps one branch at a time.
- **Why it matters:** today one branch is always auto-selected. An all-branches month is 1,125 rows: 2,485 queries today, about 250 after P2b, and a much denser grid.
- **Recommended:** **No, not in P2.** Keep one branch at a time; the Owner switches tabs.
- **If Yes:** a later batch adds an "All" tab, with branch colour or labels on each event, after P2a to P2c are done.

**Q2 (D-11). How fresh must the Diary and the arrivals list be, and may the arrivals poll be lengthened?** **Decided (2026-12-09): the recommendation.** A 30-second cache for appointments, blocks and notes, refetch on window focus and on socket reconnect; arrivals keep the 30-second poll. Implemented in P2c and P2d (§14).
- **Why it matters:** this sets the cache window and the poll interval. Users see changes made by others within this window if a socket event is ever missed.
- **Recommended:**
  - appointments, blocks and notes: a 30-second cache, refetch on window focus, and live socket updates; plus one reload after every socket reconnect;
  - arrivals: **keep the 30-second poll** in P2d (it becomes about 15 times cheaper). Revisit a 2-minute fallback only after the reconnect reload has run in production for a few weeks.
- **Alternative A, a 2-minute arrivals poll in P2d:** fewer requests. A missed socket event can leave an arrival unseen for up to 2 minutes.
- **Alternative B, no cache:** every view or date change refetches. Duplicates are still removed, but revisits cost requests.

**Q3. May the Diary grid use a slimmer appointment list, with the full record loaded when an appointment is opened?** **Decided (2026-12-09): Yes.** An older detail request must never overwrite a newer selection. Implemented in P2b (§14).
- **Why it matters:** the payload drops by 44.6%. Opening an appointment then makes one extra request, about 0.2–0.3 s on production (Estimate). The grid row's data shows at once, and the remaining details (session number, package and invoice details, cancellation and follow-up info) fill in.
- **Recommended:** **Yes.**
- **If No:** P2b does only the query batching (same row count, no payload saving), and opening stays instant.

**Q4. What should the Diary do if a range has more appointments than a safety ceiling?** **Decided (2026-12-08): 3,000 appointments per date range**, with the visible banner above that; implemented in P2a.
- **Why it matters:** "load everything" must still be bounded, so a very busy month cannot make the Diary unusably slow.
- **Recommended:** load every row up to **3,000 per range**, which is about 2.7 times the synthetic all-branch month. Above that, draw what loaded and show a banner: "Not all appointments are shown for this range. Switch to week or day view."
- **Alternatives:**
  - no ceiling: always complete, but possibly slow;
  - a lower ceiling such as 1,000: faster, and the banner shows sooner.

**Q5 (D-12). Should a Practitioner's own Diary filter be kept when they navigate away and back?** **Decided (2026-12-09): Yes, while signed in, for every role.** The choice stays in `localStorage`, keyed by user and branch, and is cleared for that user at sign-out. Implemented (§14).
- **Why it matters:** today, on return, it was not re-applied (observed 2026-12-07), so the Diary sent two unfiltered month requests.
- **Recommended:** **Yes, for the browser session**, as already recommended in the S3 proposal.
- **If No:** the Diary always opens on the branch's full view.

**Q6. Are there Diary workflows that must not change, beyond this list?** **Decided (2026-12-09):** the list below, plus portal booking, public reschedule and cancel links, portal confirmation, SMS and email reminders, arrival statuses, bulk cancel and Owner family access.
- The list (core audit §5.5):
  - availability and conflict rules;
  - schedules and split shifts;
  - each branch's view, and Branch Manager extra branches at view or edit level;
  - block visibility, and the rule that a block never refuses a staff booking;
  - portal bookings;
  - the socket updates;
  - drag, resize, recurring bookings and rebooking;
  - clinic-local dates.
- **Recommended:** confirm the list as is.
- **Effect:** anything added becomes a regression test for every P2 batch.

**Q7. The unused `GET /api/appointments/available_slots/`: remove it, or fix and scope it?** **Decided (2026-12-09): remove it.** Removed in P2f; the URL now returns 404 (§14).
- **Why it matters:**
  - the staff frontend and the Android app do not call it (code search);
  - FEATURES records that it returns a server error;
  - without a practitioner it reads appointments and blocks across customers (Code-inspected).
- **Recommended:** **remove it** in P2f. The rebook screen uses its own rebooking-slots endpoint (`getRebookingSlots`), and the recurring form uses `checkRecurringAvailability`, so neither is affected.
- **If kept:** scope it to the caller's customer and Diary branches and fix the error, with tests, as a security batch.

**Decided without asking, because the docs or the code already settle them:**
- **Blocks stay family-wide in every branch tab, by `visibility_type`.** P2a uses the `calendar` action without `clinic_branch`, so today's drawing rule is unchanged. Moving to a per-branch fetch would hide ALL and SELECTED blocks from other branches, which is a behaviour change. Not proposed.
- **A branch switch while data is loading** cancels the old request and shows a loading state. The previous branch's rows are never shown under the new tab. This is a correctness rule, not a preference.
- **Arrivals and daily-statistics scope** stay as they are until S3-B. The policy is already approved (D-1, D-3, D-4); the change belongs to S3-B.
- **A practitioner with no duty schedule** falls back to clinic hours for booking (current code). P2 does not change it. D-7 covers occupancy only.

---

## 13. Risks and dependencies

**Dependencies:**
- **Uncommitted work in the same files:**
  - S3-A and S3-F (`appointments/views.py`, `consumers.py`, `live_access.py`, `useCalendarSocket.ts` area) should be committed before P2b, P2a or P2c start;
  - A2 (`App.tsx` and the bundle) is uncommitted, but P2 does not touch `App.tsx`.
- **S3-B (B-4, B-5):** arrivals and daily-statistics scope. P2d is designed to accept the narrower scope later without rework.
- **S4 (SEC-29):** the slim staff directory, which follows P2e.
- **R-09 and R-05:** P2b and P2a implement them. R-18 covers P2c.
- **F-22 (overlap lock):** not in P2. Faster lists do not change the race. It stays a separate P0 or P1 database item.
- **Production confirmation (read-only, by the Owner):**
  - weekly and monthly appointment counts per branch, which set how urgent P2a is for non-Owners and the Q4 ceiling;
  - endpoint timings after deployment.

**Risks:**
- **Completeness before batching.** P2a without P2b makes a complete month cost 827 to 2,485 queries. **Mitigation:** ship P2b first or together.
- **Caching and missed socket events.** Stale data within the cache window. **Mitigation:** reload on reconnect, refetch on focus, invalidate after edits, and the Q2 window.
- **Live-update regressions in P2c.** **Mitigation:** the two-browser test matrix in §10; ship P2c alone.
- **Session numbers and package flags in P2b.** **Mitigation:** fixture-equality tests; retrieve and write keep the per-row path.
- **Detail fetch on open (Q3).** A slow network delays the details panel. **Mitigation:** show the row's data at once.
- **Ordering change (P2-0).** Equal-time rows reorder by id. **Mitigation:** the tests, and a CHANGELOG note.
- **Local measurements only.** Production gains may differ. **Mitigation:** a read-only before-and-after timing check by the Owner after each deployment.

**Not covered:**
- the patient portal calendar;
- the Android app;
- the Dashboard (P1);
- profile history paging (P3; P2-0 helps it);
- any load test.

**Cleanup for this investigation:** the scratch database `pms_scratch_a2` was dropped after measuring (§9). No repository file other than the documentation listed in the CHANGELOG entry was changed.

---

## 14. Implementation outcome (2026-12-09)

**Status:** Implemented locally, in the working tree. Not committed, deployed or production-verified. Every number below is **Measured (local)** on the scratch database `pms_scratch_a2` (synthetic data), unless it is marked otherwise. Production timings remain **Requires production confirmation**. Change record: CHANGELOG, "2026-12-09 — P2 — Diary (Calendar) performance and completeness: implementation".

### 14.1 What each batch did

| Batch | Outcome |
|---|---|
| **P2b** | `AppointmentListSerializer` computes session numbers, the package-coverage flag and package invoice counts once per page (`AppointmentPageLookups`). Retrieve and write keep the per-row path. Blocks get the same treatment for affected and participant practitioners (`BlockAppointmentListSerializer`). Invoice prefetch limited to `id, appointment_id`, which fixed a deferred-field query per row |
| **P2a** | New unpaginated, date-bounded reads: `GET /api/appointments/calendar/` (38 grid fields, CANCELLED excluded, order date, start time, id, ceiling 3,000 with `{count, limit, truncated, results}`), `GET /api/calendar-notes/calendar/`, and the existing block `calendar` action now requiring both dates. The Diary sends the branch and practitioner to the server, draws every row, and shows a notice above the ceiling: "Showing the first {shown} of {total} appointments in this range. Choose a shorter range or a practitioner to see them all." Blocks stay family-wide in every tab |
| **P2c** | Appointments, blocks, notes, portal bookings and daily statistics run on TanStack Query, keyed by user, kind, range, branch and practitioner, with a 30-second `staleTime`, abort signals, refetch on focus and on socket reconnect. No `placeholderData`: a branch switch shows a loading state. The count-change refetch effect is removed. Socket events update the cache in place; statistics are debounced (2 s). Opening an appointment fetches `GET /api/appointments/<id>/`; an older detail request cannot overwrite a newer selection. The socket reconnects without a retry limit (backoff to 48 s), waits while the tab is hidden, and stops on close code 4001 |
| **P2d** | `today_arrivals` uses `ArrivalSerializer` (15 fields) ordered by start time and id. The 30-second poll is unchanged |
| **P2e** | `/api/users/` loads only when an event modal opens; the module cache is cleared at sign-out |
| **P2f** | Practitioner list: versioned cache key invalidated by signals on practitioner, user (not on login-only saves), branch access and clinic changes; branch accesses prefetched; the debug logging loop removed. Blocks and notes: `select_related`, stable ordering. The routed print list (`/api/appointments-print/`, served from `billing/views.py`) gets the stable tie-breaker without other change. `available_slots` removed (404) |
| **Q5** | The practitioner filter is kept per user and branch while signed in, and is re-applied when returning to the Diary. Sign-out removes that user's saved keys. A pre-existing bug that sent unfiltered requests on return was fixed in `Diary.tsx` |

**Cancelled appointments and the practitioner filter:** the old list returns CANCELLED rows when `?practitioner=` is given and hides them otherwise (pre-existing, not changed). The Diary already hid cancelled appointments in the browser, so the calendar endpoint's server-side exclusion changes nothing on screen. The list endpoint's behaviour is left as it was; it is recorded, not fixed.

### 14.2 Targets against results (§11)

| Measure | Target | Result | Met |
|---|---|---|---|
| Appointment API, branch-week | ≤ 20 queries; ≤ 90 KB | Calendar endpoint: 8 queries, 86,557 B, 77 ms (was 207 queries, 152,866 B). The paginated list: 11 queries per page, payload unchanged | Yes |
| Appointment API, branch-month, complete | ≤ 90 queries; every row once | Calendar endpoint: 8 queries, 376 of 376 rows, 341,865 B in one response (was 827 queries, 605,137 B in 4 pages) | Yes |
| Rows shown, Owner branch-week | 95 of 95 | 95 of 95 | Yes |
| Duplicates or skips | 0 and 0 | 0 and 0 (P2-0 tests; one ordered response) | Yes |
| Blocks, week | 30 of 30; ≤ 18 queries | 30 of 30; calendar 7 queries (was 36) | Yes |
| Notes, branch-week | 24 of 24; ≤ 12 queries | 24 of 24; calendar 5 queries | Yes |
| Arrivals | ≤ 10 queries, ≤ 8 KB | 5 queries, 8,524 B, 14 ms (was 149 queries, 38,987 B, 90 ms) | Queries yes; size about 0.3 KB over |
| Diary open (browser) | ≤ 11 requests, 0 duplicates, ≤ 150 queries | 12 to 13 requests (two `practitioners` calls with different parameters), 0 same-URL duplicates; total queries not measured in the browser | Duplicates yes; request count no; queries not measured |
| Navigation (browser) | 0 duplicates; 0 requests on a revisit within the window | 0 duplicates; next week 5 requests, back 0, day 5, month 5, week again 0 | Yes |
| Branch switch | ≤ 4 requests, 0 duplicates | 5 requests (appointments, blocks, notes, portal bookings, statistics), 0 duplicates; switching back within 30 s: 0 | Duplicates yes; count no |
| Live update per socket event | 0 refetches; ≤ 1 stats call per 2 s | 0 calendar refetches, 1 debounced statistics call | Yes |
| Missed events after a reconnect | Recovered with one refetch | After a backend restart the socket reconnected and the Diary refetched appointments, blocks and notes once each | Yes |
| Availability shading after a schedule change | Next request | Cache key changes on save (tests) | Yes (tests) |

**Other measured changes (paginated list, kept for other callers):** week as sent 209 → 11 queries (169 → 100 ms); month, b1, all pages 827 → 44; all-branch month 2,485 → 132 (2,257 → 1,350 ms); profile history 210 → 11; Branch Manager week 208 → 12. Practitioners (cold) 14 → 9 queries. **Response identity (snapshots before and after):** the appointment list (week and month), detail, notes list and print list are identical. Arrivals return the same appointments with a subset of the fields, each with the same value; the order is now start time, then id. Blocks return the same values per block; their order changed only among ties (the new id tie-breaker), which also changes which tied blocks fall on the first page of the paginated list. The new calendar endpoints have no "before"; their fields are tested equal to the full serializer. The print list still costs 309 queries per page: a per-row invoice check, out of P2 scope.

### 14.3 Not done or not tested
- **Browser, not exercised:** drag, resize, create, cancel, bulk cancel and recurring flows in the browser (covered only by the unchanged backend suites); the truncation notice on screen (the backend flag is tested); the user picker loading in an event modal; a two-browser live booking test. **Superseded (2026-12-09):** the final verification exercised all of these, plus a multi-browser live-update matrix on the in-memory and Redis channel layers. All passed and no P2 defect was found. See the [P2 production readiness report](P2_PRODUCTION_READINESS_REPORT.md) (decision: ready subject to specified release checks).
- **Request count targets:** Diary open and branch switch are one request over their targets. Closing them would mean merging endpoints (portal bookings into the calendar, or two practitioner calls into one), which was out of scope.
- **Production:** no production measurement. A read-only before-and-after timing check by the Owner after deployment is still needed.
- **S3-B, S3-C, S3-D, S3-E, S3-G and S4** are not done; P2 does not depend on them and does not widen any scope.

### 14.4 Revalidation at final completion (2026-12-09, evening)

**Measured (local)** with the same benchmark (`p2_bench.py`, warm median of 7) on a freshly created and re-seeded `pms_scratch_a2`, after the D-1 to D-5, O-1, O-4 to O-6, S3-D and SEC-36 changes:

| Measure | Before P2 | §14.2 (morning) | Now |
|---|---|---|---|
| Appointment list page, week as sent | 209 | 11 | **10** |
| Branch month, all pages | 827 | 44 | **40** |
| All-branch month, all pages | 2,485 | 132 | **120** |
| Calendar endpoint (day, week, month) | — | 8 | **7** |
| Arrivals | 149 | 5 | **5** |
| Blocks calendar | 36 | 7 | **7** |
| Notes calendar | 4 | 5 | **5** |

- **One query fewer** comes from O-4, which removed the archived-client and active-practitioner filters from the appointment queryset. Rows now include archived clients' appointments.
- **Completeness (Browser, local):**
  - month 378 of 378;
  - busy week 1,296 of 1,296;
  - 3,000 of 3,100 with the notice, which returns from cache within 30 s.
- **Requests:** Diary open 12 requests with 0 duplicates; branch switch 5; switching back within 30 s, 0. Details open in 88 to 205 ms.
- **Live updates on Redis with two workers:** 13 of 13 passed.
- **Full results:** [readiness report](P2_PRODUCTION_READINESS_REPORT.md) §2, §7 and §8.

**Arrivals scope:** branch-scoped since 2026-12-09 (S3-D). Superseded (2026-12-09): "whole family until S3-B" in §14.1 and §14.3.

**After this milestone the Owner intends to pause performance optimization.** The remaining items are: the print list per-row invoice check, the staff list (60 queries), and Diary open and branch switch each one request over target.
