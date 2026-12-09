# Core workflow performance and security audit (2026-12-07)

**Status:** Proposed. Read-only investigation and plan. Measured on the evening of 2026-12-07 (Manila time); written 2026-12-08. Implementation waits for the owner's approval, one batch at a time (§11).

**Update (2026-12-08): S1 (SEC-27, R-30 part 1) is implemented and tested locally, in the working tree.** It is not deployed or verified in production. **Update (2026-12-08):** committed locally by the owner as `9a1afa0` (2026-12-08, 7:58 AM; the six backend files and the two test files), not pushed or deployed. Superseded (2026-12-08): "not committed". Results: [§11 S1, Outcome](#s1-outcome-2026-12-08). Every other batch is still Proposed. Superseded (2026-12-08): "Nothing in this document is implemented or approved".

**Update (2026-12-08, later): R-30 pre-release review, [§14](#14-r-30-pre-release-security-review-2026-12-08).** Read-only. It contains:
- the count-only production check, validated locally and not run on production;
- invoice, letter, case-document and template-note findings, reproduced on scratch data;
- new ids **SEC-33 to SEC-35**;
- proposed batches **S5 to S7**;
- the deployment blockers.

**Update (2026-12-08): S5 (billing, SEC-33) and S6 (template notes, SEC-35) are implemented and tested locally, in the working tree.** They are not committed, deployed or verified in production. Results: [§14.8](#148-s5-and-s6-outcome-2026-12-08). The same-day follow-up (template references, broadcast after commit, invoice recalculation on moves) is in [§14.9](#149-s5-and-s6-final-hardening-2026-12-08). S7 (letters) is still Proposed. **Superseded (2026-12-08):** S7 (letters, SEC-34) is implemented and tested locally, not committed ([§14.12](#1412-s7-letters-outcome-2026-12-08)).

**Afterwards:** the scratch database `pms_scratch_a2` was dropped, and the scratch servers were stopped, on 2026-12-08.

**Scope:** the four core workflows: sign-in, Dashboard, Diary (Calendar) and Clients. They share authentication, permissions, clinic and branch scope, queries, API requests and frontend state, so they are audited together.

**Code baseline:**
- `main` at `5a3b4ec`.
- The backend has no uncommitted changes.
- The frontend working tree holds the uncommitted quick wins A1 (hero image) and A2 (route splitting). The browser runs used a build of that working tree, so they include A1 and A2.
- This audit changed no application file.

**Related documents:**
- [PROJECT_STATUS_AND_ROADMAP.md](PROJECT_STATUS_AND_ROADMAP.md): SEC and R ids, order of work.
- [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md): F-01 to F-47.
- New ids in this document: **SEC-27 to SEC-32** and **F-48 to F-55**; proposed roadmap items **R-30 to R-32**. Added 2026-12-08 in §14: **SEC-33 to SEC-35** and batches **S5 to S7** (part of R-30).

### Method

- **Scratch backend:**
  - the current backend code on a disposable database (`pms_scratch_a2`) on local PostgreSQL;
  - Gunicorn with 2 Uvicorn workers (as in production), `DEBUG` off;
  - local-memory cache (`REDIS_URL` empty);
  - email to an in-memory outbox.
  - A scratch-only middleware logged each API request: status, SQL query count, repeated query shapes, database time, total time and response size. It is not in the repository.
- **Synthetic data** (no real patient data):
  - **Clinic family X:** a main clinic and 2 branches.
    - 9 users: Owner, Branch Manager of branch 1, Staff at branch 1, 6 practitioners.
    - 900 patients (300 per clinic), one case each.
    - About 3,100 appointments from 2026-10-12 to 2027-01-06: 288 in the week of 2026-12-07 and 1,130 in the month view.
    - 425 invoices.
    - 30 block events in the measured week (10 per clinic).
    - 30 calendar notes (24 of them at branch 1 in the measured week).
  - **Clinic family Y:** one clinic with 19 patients and 49 appointments, used as "another customer".
  - Each family's records carry a unique sentinel text.
  - The seeded practitioners have no duty days, so occupancy figures read 0 (§4, DB-5).
- **API matrix:** every endpoint the four workflows call, using the exact URLs the web app sends.
  - Called in-process with real access tokens for four roles: Owner X, Branch Manager (branch 1), Staff (branch 1), Practitioner (branch 2).
  - Recorded: status; SQL queries with a cold cache, and warm (median of 5); median warm time; bytes; rows.
- **Browser runs:** Brave headless, driven over the DevTools protocol, against a local build of the working-tree frontend. The API was proxied to the scratch backend on the same origin, so there were no CORS preflights locally.
  - A 22-step script covered: login, reload, opening the Diary, date, view and branch changes, focus, 65 s idle, the Clients list, search, a client profile and its tabs, and a page loop.
  - It ran for the Owner and for the Practitioner.
  - Each step's server log rows were matched to it by wall-clock time. Browser and server counts agree for every step (139 and 104 requests).
- **Security matrix:** 34 checks: reads and writes across families X and Y, branch restrictions inside X, feature permissions and input handling.
  - Each check records the expected and actual result.
  - The scratch database was checked afterwards to confirm which writes were saved (§7).
- **Production:** 18 read-only requests without credentials (§9.5). No sign-in, no write, no load test. Render logs and metrics were not available to this session.
- **Not done:**
  - no source, configuration, dependency, model or migration change;
  - `.env` was not opened or shown. The scratch backend and the scratch database helper load the local database credentials from it in code, as the backend always does, and never print them;
  - the development database (`pms_Trial_DB`) was not touched;
  - R-26 (Cloudinary) was not touched;
  - no commit, push or deploy.
- **Disclosure:** early in the run, three unauthenticated `GET` requests reached the owner's own development server on port 8000 (already running) instead of the scratch server. They were `/api/subscription/plans/`, `/api/auth/me/` and one more through a proxy. All three returned 401 and changed nothing. The scratch server was then moved to port 8100.

**Evidence labels** (as in PROJECT_STATUS, plus **Estimate**):

| Label | Meaning |
|---|---|
| **Reproduced** | Observed on the scratch backend or in the browser runs (synthetic data) |
| **Verified** | Confirmed from code, configuration or a direct check, including the production header checks in §9.5 |
| **Code review** | Found by reading code; not exercised |
| **Suspected** | Follows from code or measurements; not tested |
| **Estimate** | Calculated from measured numbers; not itself measured |
| **Requires production confirmation** | Only the deployed system can answer it |

**About the numbers:**
- All timings in §3 to §9 are **local** unless marked production. They come from one development machine and do not predict production times.
- Query counts, request counts and payload sizes do not depend on the machine.
- KB and MB are binary: 1 KB = 1,024 bytes.

---

## 1. Executive summary

### 1.1 Security comes first (§7)

The tests reproduced write paths that cross customers. R-27 did not cover them.

- **SEC-27 (Critical, Reproduced): an Owner can write into another clinic family.** Owner Y did each of the following, and all eight were saved (checked in the database):
  - created an appointment in clinic X's branch for X's patient. It appeared in X's Diary, and booking emails were queued to X's patient;
  - booked X's patient and X's case inside Y, after which Y could read X's patient name and case title;
  - pointed one of Y's own appointments at an X patient;
  - created a block event in X's Diary;
  - created a calendar note in X's Diary;
  - registered a patient in X;
  - moved one of Y's patients into X;
  - opened a case on X's patient.
  - **Root cause:** the writable related fields (`clinic`, `home_branch`, `patient`, `practitioner`, `patient_case`) are not limited to the caller's clinic family. R-27's `limit_related_fields` is used only in `records` and `reports`.
  - Proposed fix: R-30.
  - **Update (2026-12-08):** fixed by S1 in the working tree and tested locally (0 of 8 accepted); not deployed or production-verified. See [§11 S1 Outcome](#s1-outcome-2026-12-08).
- **SEC-28 (High, Reproduced): branch restrictions inside a family are applied in some places and not in others.**
  - Respected: patient detail, and the Diary list.
  - Not respected: patient cases, invoices, today's arrivals, daily statistics and the Dashboard.
  - A Staff user of branch 1 can book at branch 2. FEATURES already lists this as a known issue.
- **SEC-29 (High, Reproduced): role permissions are enforced in the menus, not on the server, for billing and reports.**
  - A Practitioner (billing: none) gets all 425 invoices, the month's revenue and the appointment-cost report.
  - Any signed-in user gets the staff list with emails, phone numbers and permission maps.
- **SEC-30 (Medium, Reproduced):** `daily_stats` returns any clinic's practitioner occupancy and client counts by clinic id. It has no scope check and no date-range limit.
- **SEC-31 (Low, Reproduced):** a malformed date on the Diary list returns a 500 error.
- **SEC-32 (Medium, Verified in code):** practitioner schedules and appointment-reminder records list every clinic's rows to any Owner. FEATURES lists this; the roadmap does not yet.
- **Update (2026-12-08):** SEC-30, SEC-31 and SEC-32 are fixed locally by S2 and tested on synthetic data ([§14.13](#1413-s2-outcome-2026-12-08)). Not deployed or verified in production.
- **What holds:**
  - cross-family reads of appointments, patients, cases, invoices, clinical notes, blocks, calendar notes, practitioners, users and the uninvoiced-bookings report (11 checks);
  - R-29's archived notes (404 for another clinic);
  - patient detail and Diary edits across branches.
- **R-29 is not production-verified:** its two-clinic check is still outstanding. **R-26 was not touched.**

### 1.2 Performance at realistic volume (local; §3 to §6, §9)

**The Diary is incomplete before it is slow.** An Owner with 3 clinics has 288 appointments in the week.
- The week request returns only the latest 100.
- After the browser's branch filter, branch 1 shows 32 of its 96 appointments, and Monday to Wednesday look empty.
- A month returns 100 of 1,130.
- Block events stop at 20 (30 existed) and calendar notes at 20 (24 existed).
- Booking over a block is allowed by design (FEATURES), so a block that is not drawn makes blocked time look free.
- A patient's appointment history in the profile stops at 100 (155 existed).

**The Diary is the main cost.**
- One week request costs 209 SQL queries and 157 KB for 100 rows (F-12).
- Opening the Diary as Owner: 16 requests (2 duplicates), 732 queries, 400 KB.
- In the Owner session, `/api/appointments/` alone was 69% of the 6,243 queries and 85% of the 3.7 MB of JSON.
- The arrivals list adds 149 queries every 30 seconds for each open Diary.

**Duplicates come from the fetch logic, not from users.**
- The Diary fetches before the branch is chosen, then again after.
- On each view or branch change, the identical URL for the whole clinic family is fetched 2–3 times, because the branch filter runs in the browser.
- 20 of the Owner's 69 Diary requests (29%) were duplicates.
- Every profile tab click refetches the patient, the history (212 queries), notes and cases.

**Sign-in and the Dashboard are light per request but run in sequence.**
- Login to Dashboard data: about 0.6 s locally.
- A reload runs three calls one after another before any data (verify token, current user, subscription), then waits for the page code.
- The clinician card waits a fixed 350 ms.
- `dashboard_metrics` runs 21 queries.

**Production network (read-only, §9.5):**
- From this machine, even a trivial API request answers 0.15–0.24 s after the connection is set up.
- Each new URL needs a CORS preflight first. The server allows 24 h preflight caching, but browsers cache per exact URL and cap the time.
- **Estimate:** each sequential step and each new Diary URL adds about one or two such round trips in production.

**Production static files:** the hashed JavaScript files are served with `max-age=0, must-revalidate` (F-38, now Verified), so returning visitors revalidate every file.

### 1.3 Plan (§10, §11)

Each batch is approved separately.
1. **S1** cross-family write checks (SEC-27), and **S2** `daily_stats` scope, date validation and the Owner-unscoped viewsets (SEC-30, SEC-31, SEC-32): R-30, P0.
2. **S3** branch consistency (SEC-28) and **S4** server-side role permissions (SEC-29): R-31 and R-32, after the owner's decisions.
3. **P1** sign-in and Dashboard.
4. **P2** Diary: completeness first (P2a, together with the serializer work P2b), then duplicates, arrivals and the staff list.
5. **P3** Clients.
6. **P4** database and infrastructure, once production numbers exist.

---

## 2. Architecture and request flows

### 2.1 Components on the four workflows

- **Browser:** React 19 single-page app on Vercel.
  - Server data loads mostly through component effects plus axios. Some screens use TanStack Query, with the default `staleTime` of 0.
  - The signed-in user and tokens live in a Zustand store and in `localStorage`.
- **API:** `https://malasakit-webservice.onrender.com` (Render, behind Cloudflare). It is a different origin from the web app, so every authenticated request needs a CORS preflight unless the browser has cached one for that exact URL.
- **Server:** Django 5.2, DRF and SimpleJWT, under Gunicorn with 2 Uvicorn workers.
  - `SubscriptionMiddleware` authenticates the JWT on every non-exempt `/api/` request, then DRF authenticates it again (F-14).
  - PostgreSQL with `CONN_MAX_AGE=0`, so every request opens a new connection (F-20).
  - Redis cache.
- **Live updates:**
  - the layout opens notification, presence and calendar sockets;
  - the Diary polls arrivals every 30 s;
  - the layout polls notifications every 60 s.

### 2.2 Tenant, branch and role model (as implemented)

- **Clinic family:** a main clinic and its branches make up one customer. On read, appointments, patients, cases, invoices, blocks and calendar notes are filtered to the caller's family (`main_clinic.get_all_branches()`).
- **Owner:** sees the whole family (`get_allowed_branches` returns `None`).
- **Other roles:** see their assigned branches (`get_assigned_branch_ids`, otherwise `clinic_branch`).
  - In the Diary, a Branch Manager also gets the extra branches the Owner granted (`validate_diary_branch`; the `diary_other_branches` feature key, at view or edit level).
  - `backend/apps/accounts/utils/rbac.py` states that "patients, invoices and reports keep using `get_allowed_branches`".
- **Patients:** restricted roles see the patients whose `home_branch` is one of their branches (`PatientViewSet.get_queryset`).
- **Feature permissions:** each feature key is none, view or edit (`User.has_feature_permission`).
  - The server checks them through `HasFeaturePermission` only in the records, outcomes, gateway, support and package views.
  - The Practitioner defaults include billing, financial reports and administration reports set to none.
- **R-27 helpers** (`backend/apps/common/clinic_scope.py`): `record_clinic_scope`, `user_clinic_family`, `limit_related_fields`.

### 2.3 Request flows (measured, Owner, local)

Times are milliseconds from the start of the step. Requests on the same line ran in parallel.

**Sign-in to Dashboard** (8 requests, no duplicates, 74 SQL queries, 10.5 KB):
```
    7 -   199  POST /api/auth/login/
  208 -   284  GET  /api/subscription/status/            (waits for login)
               ... page code and first render, about 300 ms ...
  590 -   663  GET  reports/live_occupancy, reports/dashboard_metrics, reports/dashboard_analytics,
               conversations/unread_count, notifications/unread_count
  944 - 1,133  GET  reports/clinician_performance (30 days)   (starts 350 ms later: fixed debounce)
```

**Reload of the Dashboard, restoring the session** (9 requests, 62 queries):
```
    0 -   313  document and script start
  313 -   332  POST /api/auth/verify-token/
  333 -   356  GET  /api/auth/me/                         (waits for verify-token)
  360 -   406  GET  /api/subscription/status/             (waits for auth/me)
               ... page code and render, about 300 ms ...
  713 -   784  the 5 Dashboard requests
1,066 - 1,252  reports/clinician_performance
```

**Opening the Diary** (16 requests, 2 duplicates, 732 queries, 400 KB):
```
  123 -   605  practitioners, clinic-services, clinics/branches, users (181 ms),
               appointments for the week (457 ms; 209 queries; 157 KB),
               portal_bookings, block-appointments (whole family, page 1 only),
               calendar-notes (whole family), today-arrivals (275 ms; 149 queries),
               2 unread counts
  182 -   605  after the branch is auto-selected:
               practitioners?clinic_branch=1,
               appointments for the week AGAIN (same URL; 422 ms),
               portal_bookings AGAIN,
               calendar-notes?clinic_branch=1,
               daily_stats?clinic_branch=1
```

**Diary navigation:**
- Next week: 7 requests (2 duplicates).
- Day view: 9 requests (4 duplicates).
- Month view: 9 requests (4 duplicates).
- Branch switch: 7–9 requests.
  - The identical month request for the whole family is refetched 2–3 times (305–434 ms each).
  - Practitioners, notes and daily statistics are refetched for the new branch.
  - Blocks are never refetched.
- Window focus: no request.
- Idle: arrivals every 30 s, notifications every 60 s.

**Clients:**
- List: 5 requests. The same page is requested twice, and the subscription status is refetched.
- Search: one request per typing burst.
- Profile: 6 requests. The history request (`page_size=100`) alone costs 212 queries and 157 KB.
- Each tab: 4–7 requests that repeat the profile set.
- Invoices tab: the same page twice, plus a 1,000-row request.

**Every page change:**
- the layout remounts;
- both unread counts are requested again;
- 3 new sockets open (26 sockets in the Owner session; F-06).

---

## 3. Authentication and sign-in findings

| Id | Finding | Evidence | Proposed |
|---|---|---|---|
| AU-1 | **Login itself is not a bottleneck.** 7–8 SQL queries, about 160 ms locally (400 ms on the first call after start). Password hashing is probably most of that time; not profiled | Reproduced; cause Suspected | No change |
| AU-2 | **Session restore is a chain of three sequential calls (F-52, new):** verify-token, then `auth/me`, then `subscription/status`, then the page code, then data. Locally the three calls take about 95 ms. In production each is a separate round trip, and needs a preflight when its URL is not cached. `auth/me` already rejects an invalid token, so the separate check adds a round trip without adding protection | Reproduced; production cost Estimate (§9.5: about 0.5–1.0 s before the first Dashboard request) | P1b: merge or parallelise these calls. Keep the A3a refresh hand-off and B1 single-use refresh behaviour |
| AU-3 | **Subscription status is refetched.** It costs 7 queries, and runs after login and again on every visit to Clients. The server already caches the status for 60 s | Reproduced | P1b: cache it in the browser |
| AU-4 | **Fixed cost on every request (F-14).** The middleware and DRF each authenticate the token. A trivial request (the conversation unread count) costs 3 queries | Reproduced | P1a: the existing quick win, returning early for safe methods |
| AU-5 | **Layout remount (F-06).** Each page change refetches both unread counts and opens 3 sockets | Reproduced | R-18 (layout route) |
| AU-6 | **Route guards are not server rules.** The menus hide billing and reports from Practitioners, but the API returns them (SEC-29). Branch scope also varies by endpoint (SEC-28) | Reproduced | S3, S4 |
| AU-7 | **Sessions and tokens:** nothing new. The open items stay in PROJECT_STATUS (SEC-01 to SEC-11) | — | — |

---

## 4. Dashboard findings

| Id | Finding | Evidence | Proposed |
|---|---|---|---|
| DB-1 | **6 requests per visit** (5 in parallel, then the clinician card), with no duplicates. All 6 are fetched again on every visit, because nothing is cached in the browser | Reproduced | P1c: cache for a short time, for example 60 s; keep a manual refresh |
| DB-2 | **The clinician card waits a fixed 350 ms on first load (F-53, new).** The debounce in `ClinicianPerformance.tsx:88-110` applies to the first load as well as to range edits. Its default range uses `toISOString()` (`:67`, `:70`), which gives the UTC date: from 12:00 AM to 7:59 AM Manila time the range ends yesterday. The server call takes 150–160 ms (Python aggregation over 30 days, 7 queries; F-30) | Reproduced (debounce); Verified in code (UTC dates) | P1c: no debounce on first load; local dates |
| DB-3 | **`dashboard_metrics` runs 21 queries** (23 with a cold cache). Seven of them repeat an earlier query shape, mostly one `COUNT` per status. The occupancy calculation adds more. About 22–29 ms locally | Reproduced | P1c: one conditional aggregate, with identical numbers |
| DB-4 | **Every role gets the family totals.** This includes the revenue and pending-invoice figures for a Practitioner and for the branch-1 Branch Manager | Reproduced | S3, S4 (owner decisions) |
| DB-5 | **Occupancy covers one clinic (F-55, new).** `dashboard_metrics` passes `clinic.id` (the user's own clinic) to `get_occupancy_stats`, which filters practitioners and appointments to that clinic only. The other cards count the whole family. So an Owner at the main clinic sees main-clinic occupancy only, and a Branch Manager sees their own clinic only. Separately, a practitioner with no duty days counts as unavailable here (0 minutes) but as available every day in the booking check (`availability_service.py:132`). The scratch figure of 0% came from the seed (no duty days), so this is **not reproduced** | Code review | Owner decision on the intended figure, then P1c |
| DB-6 | **"Today" is the UTC date** in `dashboard_metrics`, `dashboard_analytics` and `live_occupancy` (`timezone.now().date()`), so from 12:00 AM to 7:59 AM Manila time they show yesterday ([PERFORMANCE_AUDIT](PERFORMANCE_AUDIT.md) §1.1). The runs were at 10 PM Manila time, so they did not show it | Verified in code | With F-30, after owner approval (visible change) |

**Preserve:** the Dashboard's information, calculations, permissions and appearance. Changing a figure (DB-5, DB-6, SEC-28, SEC-29) is a visible behaviour change and needs the owner's approval.

---

## 5. Diary (Calendar) findings

### 5.1 Completeness, before speed

| Data | Exists | Shown | Cause | Evidence |
|---|---:|---:|---|---|
| Owner, week, all 3 clinics | 288 | 100 returned, the latest dates only (Thursday 4, Friday 48, Saturday 48). Per branch: 32 or 34 of 96; Monday to Wednesday empty | `page_size=200` is capped at 100 by the server; the branch filter runs in the browser after the cut (F-02, F-24) | Reproduced |
| Owner, month | 1,130 | 100 (December 24–26 only) | Same | Reproduced |
| Branch Manager or Staff, week, own branch | 96 | 96 | Under the cap at this volume. A branch with more than 100 in the visible range would be cut | Reproduced (count) |
| Block events, week | 30 | 20 | The Diary uses the paginated `/block-appointments/` list (20 per page) for the whole family. The unpaginated, branch-aware `/block-appointments/calendar/` exists (`appointment.api.ts:369`) but is unused **(F-48, new)** | Reproduced |
| Calendar notes, week, branch 1 | 24 | 20 | Paginated list; first page only **(F-49, new)** | Reproduced |
| A patient's appointment history (profile) | 155 | 100 | `page_size=100`; first page only (F-02) | Reproduced |
| A patient's clinical notes (profile) | 30 | 20 | F-02 | Reproduced |

**Consequences:**
- Booked slots can look free.
- Blocked time can look free. Staff bookings over a block are allowed by design (FEATURES, "Block Appointments", owner decision 2026-10-26), so the drawn block is the only signal staff get.
- The block conflict warning (`useBlockConflictDetection`) checks only the appointments loaded on screen, so it can miss conflicts when the list is cut (Code review).
- **Constraint for the fix:** never solve this by returning fewer rows. Every booked slot and block in the visible range must load, or the screen must say that it is incomplete.

### 5.2 Cost per request, as the Diary sends it (warm, local)

| Request | Queries | Time | Size | Rows |
|---|---:|---:|---:|---|
| appointments, week, Owner | 209 | 174 ms | 157 KB | 100 of 288 |
| appointments, week, Branch Manager (branch 1) | 204 | 166 ms | 150 KB | 96 |
| appointments, day, Owner | 112 | 106 ms | 75 KB | 48 |
| appointments, week, one practitioner | 105 | 103 ms | 75 KB | 48 |
| portal_bookings | 5 | 6 ms | < 1 KB | 0 |
| block-appointments (list, as sent) | 27 | 22 ms | 13 KB | 20 of 30 |
| block-appointments/calendar (branch 1) | 16 | 21 ms | 6 KB | 10 |
| calendar-notes (branch 1) | 26 | 20 ms | 6 KB | 20 of 24 |
| daily_stats (branch 1) | 6 | 13 ms | 1 KB | — |
| today-arrivals | 149 | 90–98 ms | 38 KB | 24 |
| users (staff list) | 33 | 78–126 ms (browser runs) | 18 KB | 9 |
| practitioners | 21 cold, 3 warm (5-minute server cache) | 2 ms warm | 3 KB | 7 |
| clinics/branches | 11 cold, 3 warm | 2 ms warm | 1 KB | 3 |

- **F-12:** about 2 queries per appointment row, from the case session number and the session statistics computed per row.
- **Payload:** about 1.6 KB per appointment row. Which of those fields the grid actually uses still needs to be audited (P2b).
- **Session share:** in the Owner session, `/api/appointments/` (22 calls) was 4,301 of 6,243 queries (69%) and 3.1 MB of 3.7 MB (85%). `today-arrivals` (5 calls) was another 747 queries (12%).

### 5.3 Request pattern (browser runs)

| Step (Owner) | Requests (extra duplicates) | Last response ends | SQL queries | JSON |
|---|---|---:|---:|---:|
| Open the Diary (week) | 16 (2) | 605 ms | 732 | 400 KB |
| Next week | 7 (2) | 473 ms | 444 | 315 KB |
| Day view | 9 (4) | 302 ms | 346 | 226 KB |
| Month view | 9 (4) | 532 ms | 684 | 492 KB |
| Switch to branch 2 (month) | 7 (2) | 442 ms | 455 | 323 KB |
| Switch to branch 1 (month) | 9 (4) | 538 ms | 687 | 486 KB |
| Return to the Diary from another page (month) | 12 (2) | 355 ms | 671 | 382 KB |
| Idle 65 s | 4 (arrivals ×3, notifications ×1) | — | 456 | 114 KB |

**Practitioner (branch 2) observations:**
- The first week request goes out without the practitioner filter (205 queries, 151 KB). It is then replaced by the filtered request (108 queries, 75 KB), so the first one is wasted.
- On returning to the Diary from another page, the practitioner filter was **not** re-applied: two identical unfiltered month requests ran, 470–480 ms each on the server.

### 5.4 Root causes

**Frontend** (Code review, matching the reproduced behaviour):
- `useAppointments` (`frontend/src/features/appointments/hooks/useAppointments.ts`):
  - sends `page_size: 200` (line 42), against a server maximum of 100;
  - reads only `results` (59);
  - filters by branch in the browser (`apt.branch_id ?? apt.clinic`, 64);
  - lists `clinicBranchId` as a dependency of the fetch (95) although it is not sent, so a branch change refetches the identical URL;
  - the first fetch runs before the branch is auto-selected;
  - stale responses are ignored through `fetchIdRef`, but nothing is cancelled, so superseded requests still run in full on the server.
- `useBlockAppointments` calls `getBlockAppointments` (paginated list, no branch). It is not refetched when the branch changes.
- `useNotes` calls `getCalendarNotes`, which returns the first page only.
- `ArrivalsList` polls every 30 s through the full appointment serializer for the whole family (F-35).
- `useClinicUsers` loads `/api/users/` (the whole staff list, with contact details) when the Diary opens, although only the event modals use it.

**Backend:**
- `AppointmentViewSet.get_queryset` (`backend/apps/appointments/views.py:104-195`):
  - filters to the family, applies `validate_diary_branch`, and runs an active-practitioner subquery on every request;
  - applies the date filters from raw strings, so a bad date raises a 500 (SEC-31).
- `today_arrivals` (`:1352-1387`) covers the whole family and uses the full serializer.
- `daily_stats` (`:1389-1417`) has no scope (SEC-30) and no range limit, and loops in Python over each day and practitioner.
- **Indexes:** not assessed at production volume. F-18 says the main paths are covered. Requires production confirmation (`EXPLAIN` on production-size data).
- **Time zone:**
  - the Diary formats dates in the browser's local time (date-fns `format`);
  - arrivals use the Manila date;
  - the Dashboard uses UTC (DB-6).

### 5.5 What must be preserved

- availability and conflict rules, which are server-side (`availability_service`) and unchanged by any batch here;
- practitioner schedules and split shifts;
- each branch's view, and the Branch Manager's extra Diary branches at view or edit level;
- block visibility (`BlockAppointment.affecting`, `blockAffects`) and the rule that a block never refuses a staff booking;
- portal bookings;
- the calendar socket updates, and the filter helpers that apply them (`useAppointments.ts`, from line 104);
- drag, resize, recurring bookings and rebooking;
- dates in the clinic's local time.

---

## 6. Clients findings

| Id | Finding | Evidence | Proposed |
|---|---|---|---|
| CL-1 | **The list itself is efficient:** 6–7 queries, 10 KB per page of 10, 12–20 ms. Search sends one request per typing burst. However, the list page is requested twice on mount (the search effect fires again about 500 ms later with the same URL), and the subscription status is refetched on every visit (F-09) | Reproduced | P3 |
| CL-2 | **Profile:** 6 requests. The history (`page_size=100`; 212 queries, 157 KB) is the main cost (F-12) and is cut at 100 (F-02). Notes: 47 queries for 20 rows, returning the full note content (F-13). Cases: 10 queries. Invoices: 24 queries for 3 rows | Reproduced | P2b, P3 |
| CL-3 | **Every tab click refetches the profile set (F-51, new):** patient, history, notes and cases. That is 4–7 requests, 275–347 queries and 185–196 KB per click. The Cases tab also loads practitioners. The Invoices tab sends the same page request twice, plus `page_size=1000` (F-36) | Reproduced | P3 |
| CL-4 | **Security:** cases and invoices of a patient outside the user's branches are returned (SEC-28). For example, the branch-2 Practitioner received the case of a patient whose profile returned 404 (browser run, 1,476 bytes). Invoices are returned to Practitioners (SEC-29). Patient create and edit accept another family's clinic (SEC-27) | Reproduced | S1, S3, S4 |
| CL-5 | **Search scans the table (F-19).** Fast at 900 patients locally | Requires production confirmation at real volume | P4 |

---

## 7. Security findings

### 7.1 New findings

| Id | Finding | Severity | Evidence | Root cause | Fix |
|---|---|---|---|---|---|
| SEC-27 | **Cross-family writes.** Through `/api/appointments/`, `/api/block-appointments/`, `/api/calendar-notes/`, `/api/patients/` and `/api/patient-cases/`, a user of one clinic family can create or change rows that reference another family's clinic, patient, practitioner or case (C-W1 to C-W8) | **Critical** | Reproduced as Owner (8 of 8 saved; database checked). Other roles use the same serializers, so they are probably affected too (Suspected) | Writable related fields accept any id. `perform_create` checks only the Branch Manager's view-only extra branches (`_check_diary_write_branch`). `PatientSerializer` uses `fields='__all__'` with a writable `clinic` and `home_branch`. `PatientCaseViewSet` scopes reads, not the `patient` written | S1 (R-30) |
| SEC-28 | **Branch restrictions are inconsistent.** Staff at branch 1 can book at branch 2 (B-6; FEATURES known issue). Patient cases (B-2) and invoices (B-3) of patients from other branches are returned. Arrivals (B-4) and `daily_stats` (B-5) ignore branches. The Branch Manager's Dashboard shows the family totals (B-8) | High | Reproduced | `PatientCaseViewSet` and `InvoiceViewSet` filter by family only. `perform_create` does not call `validate_diary_branch(..., write=True)`. Arrivals, `daily_stats` and the report endpoints ignore branches | S3 (R-31), after owner decisions. **Update (2026-12-08):** D-1, D-2, D-3, D-4 and D-7 approved; the B-6 / B-9 part fixed locally by S3-A (§14.14); live updates (B-11, B-13) fixed locally by S3-F (§14.15); the rest open |
| SEC-29 | **Feature permissions are not enforced on the server.** A Practitioner (billing: none; financial reports: none) reads `/api/invoices/` (425 rows), the Dashboard's `month_revenue` and `reports/appointment_costs`. Any signed-in user reads `/api/users/`, which includes emails, phone numbers and `permissions_map` | High | Reproduced (F-1 to F-4) | `IsAuthenticated` only. `HasFeaturePermission` is used in a few modules only | S4 (R-32), after owner decisions |
| SEC-30 | **`daily_stats` reads any clinic.** `GET /api/appointments/daily_stats/?clinic_branch=<any id>` returns that clinic's practitioner ids, available and occupied minutes, and client counts. The date range is unlimited | Medium (another customer's business data; no patient identifiers seen) | Reproduced (C-R1, B-5) | The `clinic_branch` value goes straight to `get_occupancy_stats` (`views.py:1400-1416`) | S2 (R-30) |
| SEC-31 | **Malformed dates cause 500 errors.** `/api/appointments/?start_date=not-a-date` returns 500 | Low | Reproduced (Q-1) | Raw strings in `.filter(date__gte=...)` (`views.py:190-193`); the block and note list views were not run | S2 |
| SEC-32 | **Two viewsets are unscoped for Owners.** `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` return every clinic's rows when `user.is_owner` (`views.py:1430-1434`, `1444-1448`). The data is schedules, reminder types, times, success flags and `error_message`. FEATURES lists this under Roles known issues | Medium | Verified in code (the same pattern as SEC-23, which was reproduced) | `if user.is_owner: return self.queryset` | S2 (R-30) |

**Update (2026-12-08):** SEC-30, SEC-31 and SEC-32 are fixed locally by S2 ([§14.13](#1413-s2-outcome-2026-12-08)); open until deployed and verified. The line references above are to the pre-S2 code.

### 7.2 Side effects of SEC-27

- **Emails to another customer's patient.** Owner Y's booking into X sent a booking confirmation to X's patient. The in-memory outbox held 3 messages across the test bookings (Reproduced).
- **Socket broadcast to the wrong family.** `AppointmentViewSet.perform_create` sends the new appointment to the **caller's** family socket group (`get_main_clinic_id(self.request.user)`). Clinic Y's open Diaries would therefore receive clinic X's patient data (Code review).
- **Patient's home branch.** If the patient had no `home_branch`, it is set to the caller's clinic (`views.py:203-205`; Code review).

### 7.3 Results of the security matrix

| Check | Actor | Request | Expected | Result |
|---|---|---|---|---|
| C-R1 | Owner Y | `daily_stats?clinic_branch=<X branch>` | 403, 404 or empty | **Gap:** 200, X practitioner ids |
| C-R2 to C-R13 | Owner Y (C-R12: Owner X) | appointment and patient detail; cases, invoices and clinical notes by X patient; archived notes (R-29); blocks, calendar notes, practitioners and users by X branch; uninvoiced report by X branch; patient search for Y's sentinel | 404 or no foreign rows | Holds (all 12; C-R7, archived notes: 404) |
| C-W1 | Owner Y | `POST /appointments/` into X branch 1, with X's patient, practitioner and case | 400 or 403 | **Gap:** 201; shown in X's Diary; emails queued |
| C-W2 | Owner Y | `POST /appointments/` in Y, with X's patient and case | 400 | **Gap:** 201; Y then reads X's patient name and case title |
| C-W3 | Owner Y | `PATCH` its own appointment to an X patient | 400 | **Gap:** 200; saved |
| C-W4 | Owner Y | `POST /block-appointments/` into X branch 1 | 400 or 403 | **Gap:** 201; shown in X's Diary |
| C-W5 | Owner Y | `POST /calendar-notes/` into X branch 1 | 400 or 403 | **Gap:** 201 |
| C-W6 | Owner Y | `POST /patients/` with `clinic`: X main | 400, or saved in Y | **Gap:** 201; listed in X |
| C-W7 | Owner Y | `PATCH` its own patient to `clinic`: X main | 400 | **Gap:** 200; the patient moved to X |
| C-W8 | Owner Y | `POST /patient-cases/` for an X patient | 400 | **Gap:** 201; X sees the case |
| B-1 | Staff, branch 1 | `GET /patients/<branch-2 patient>/` | 404 | Holds |
| B-2 | Staff, branch 1 | `/patient-cases/?patient=<branch-2 patient>` | no rows | **Gap:** 1 row |
| B-3 | Staff, branch 1 | `/invoices/?patient=<branch-2 patient>` | no rows | **Gap:** 1 row |
| B-4 | Practitioner, branch 2 | `today-arrivals` | own branch only | **Gap:** 24 rows, 16 from other branches |
| B-5 | Practitioner, branch 2 | `daily_stats` for branch 1 | 403 (as the Diary list) | **Gap:** 200 |
| B-6 | Staff, branch 1 | `POST /appointments/` at branch 2 | 403 | **Gap:** 201 (FEATURES known issue). **Update (2026-12-08): 403 with S3-A in the working tree, tested locally; §14.14** |
| B-7 | Practitioner, branch 2 | `PATCH` a branch-1 appointment | 404 or 403 | Holds (404) |
| B-8 | Branch Manager, branch 1 | `dashboard_metrics` | branch-1 figures | **Gap:** the family totals |
| B-9 to B-12 | various | see the [S3 branch access proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md), §4 (added 2026-12-08) | | moving an own appointment into another branch; letters and documents across branches; realtime events; helper inconsistencies |
| F-1 | Practitioner | `/invoices/` (billing: none) | 403 | **Gap:** 200, 425 rows |
| F-2 | Practitioner | `dashboard_metrics` (billing: none) | no revenue | **Gap:** `month_revenue` returned |
| F-3 | Practitioner | `reports/appointment_costs` (financial reports: none) | 403 | **Gap:** 200 |
| F-4 | Practitioner | `/users/` | names only | **Gap:** 9 users with email, phone and `permissions_map` |
| Q-1 | Owner X | `/appointments/?start_date=not-a-date` | 400 | **Gap:** 500 |

- The first run reported C-W1, C-W2 and B-6 as holding. That was wrong: the payload was invalid (an appointment type that does not exist, then a time outside working hours). They were re-run with a valid payload (2027-01-06, 10:00 AM and 2:00 PM, type THERAPY), and the saved rows were confirmed in the database. The table shows the corrected results.
- Q-2 (block list with a bad date) and Q-3 (an oversized `page_size`) did not run, because Q-1's exception stopped the script.

### 7.4 R-27, R-29 and R-26

- **R-27's endpoints:** attachments, reports and legacy notes were not re-tested here. The related reads that were tested (C-R2 to C-R13) hold.
- **R-29:** archived notes return 404 to another clinic (C-R7). Production verification is still outstanding ([checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md)); nothing here verifies production.
- **R-26:** deferred by owner decision and not touched. S1 must not change attachments or Cloudinary storage.

### 7.5 Is there already cross-family data in production? (proposal, not run)

S1 should begin with a **read-only check that reports counts only**. It would count:
- appointments whose patient, practitioner, case or service belongs to another family than the appointment's clinic;
- patients whose `home_branch` is outside their clinic's family;
- cases whose patient is in another family;
- blocks and notes whose practitioner or selected users are in another family.

The owner runs it in a Render shell before and after the deploy. Any non-zero count goes to the privacy contact before cleanup. Rows like that would also fail validation once S1 is live, so they need a plan first.

**Update (2026-12-08):** the exact check is now written and validated locally: 30 counts, which also cover invoices, letters, case documents, clinical notes and user branch links. See [§14.1](#141-count-only-production-check-for-the-owner-to-run-not-run-by-claude). It has not been run on production.

---

## 8. Database and API bottlenecks

| Rank | Endpoint | Cost per call (local) | Share of the Owner session | Root cause | Batch |
|---|---|---|---|---|---|
| 1 | `GET /api/appointments/` (Diary range, profile history) | 105–212 queries, 75–157 KB | 69% of queries, 85% of bytes (22 calls) | Per-row queries (F-12); full serializer; duplicate and superseded fetches (F-50); browser-side branch filter (F-24) | P2a, P2b, P2c, P3 |
| 2 | `GET /api/appointments/today-arrivals/` | 149 queries, 38 KB | 12% (5 calls) | Full serializer, polled every 30 s, whole family (F-35) | P2d |
| 3 | `GET /api/clinical-templates/notes/?patient=` | 47 queries for 20 rows, 26 KB | 4% | Per-row work and full content (F-13, F-16) | P3 / R-09 |
| 4 | `GET /api/calendar-notes/`, `/api/block-appointments/` | 14–27 queries for up to 20 rows | 3.5% | Per-row queries; incomplete (F-48, F-49) | P2a |
| 5 | `GET /api/reports/dashboard_metrics/` | 21 queries | 1.4% | One count per status (F-30) | P1c |
| 6 | `GET /api/users/` | 33 queries, 18 KB for 9 users | 0.5% | Per-user permission data; loaded at Diary open | S4, P2e |
| 7 | `GET /api/invoices/?patient=` | 24 queries for 3 rows | 1.2% | Fixed cost; `page_size=1000` call (F-36) | P3 |
| 8 | `GET /api/reports/clinician_performance/` | 7 queries, 150–160 ms CPU | small | Python aggregation (F-30) | P1c / P4 |
| — | Every request | 2–3 queries for authentication; a new database connection (F-20) | — | Double authentication (F-14) | P1a, P4 |

**Network (production; §9.5):**
- every request answers about 0.15–0.24 s after the connection is set up;
- each new URL waits for a preflight first;
- responses are compressed (`br`);
- hashed static files must be revalidated on every visit (F-38).

---

## 9. Measured baseline

### 9.1 Environment

| Item | Value |
|---|---|
| Machine | The owner's development Mac. Local PostgreSQL. Brave headless for the browser runs |
| Backend | `5a3b4ec` on scratch database `pms_scratch_a2`; Gunicorn with 2 Uvicorn workers; `DEBUG` off; local-memory cache; query-log middleware (scratch only) |
| Frontend | Production build of the working tree (A1 and A2 included), served on the same origin as the API proxy |
| Data | See the Method section. Family X has about 3,100 appointments (288 in the measured week), 900 patients and 425 invoices |
| Date | 2026-12-07, about 10:00 PM Manila time (UTC date = local date) |

### 9.2 API matrix (warm queries; median of 5 warm runs; local)

| Endpoint | Owner | Branch Manager (b1) | Staff (b1) | Practitioner (b2) |
|---|---|---|---|---|
| `POST auth/login` (cold) | 8 q, 400 ms (first call) | 8 q, 161 ms | 7 q, 158 ms | 8 q, 160 ms |
| `POST auth/verify-token` | 1 q | 1 q | 1 q | 1 q |
| `GET auth/me` | 6 q | 6 q | 5 q | 6 q |
| `GET users/me` | 7 q | 7 q | 6 q | 7 q |
| `GET subscription/status` | 7 q, 16 ms | 7 q | 7 q | 7 q |
| `GET notifications/unread_count` | 5 q | 5 q | 5 q | 5 q |
| `GET conversations/unread_count` | 3 q | 3 q | 3 q | 3 q |
| `GET reports/dashboard_metrics` | 21 q, 29 ms | 21 q | 21 q | 21 q (revenue included) |
| `GET reports/dashboard_analytics` | 7 q | 7 q | 7 q | 7 q |
| `GET reports/clinician_performance` (30 days) | 7 q, 153 ms | 7 q, 161 ms | 7 q, 151 ms | 8 q, 39 ms (own data) |
| `GET reports/live_occupancy` | 6 q | 6 q | 6 q | 7 q |
| `GET clinics/branches` | 11 cold, 3 warm | same | same | same |
| `GET appointments/practitioners` | 21 cold, 3 warm | same | same | same |
| `GET appointments` week (as sent) | 209 q, 174 ms, 156 KB, 100 of 288 | 204 q, 96 of 96 | 204 q, 96 of 96 | 205 q, 96 of 96 |
| `GET appointments` week, branch 1 (server filter) | 203 q, 96 of 96 | 204 q | 204 q | 403 (not their branch) |
| `GET appointments` day (as sent) | 112 q, 48 rows | 44 q, 16 rows | 44 q, 16 rows | 45 q, 16 rows |
| `GET block-appointments` (as sent) | 27 q, 20 of 30 | 18 q, 10 of 10 | 18 q, 10 of 10 | 18 q, 10 of 10 |
| `GET block-appointments/calendar` (branch 1) | 16 q, 10 rows | 17 q | 17 q | 403 |
| `GET calendar-notes` (branch 1) | 26 q, 20 of 24 | 27 q, 20 of 24 | 27 q, 20 of 24 | 403 |
| `GET appointments/daily_stats` (branch 1) | 6 q | 6 q | 6 q | 6 q (**should be 403**) |
| `GET appointments/today-arrivals` | 149 q, 92 ms, 38 KB, 24 rows | same | same | same (**whole family**) |
| `GET patients` page 1 | 6 q, 20 ms, of 900 | 7 q, of 300 | 7 q, of 300 | 7 q, of 300 |
| `GET patients?search=` | 6 q, 110 matches | 7 q, 42 | 7 q, 42 | 7 q, 34 |
| `GET patients/<id>` | 5 q | 6 q | 6 q | 404 (not their branch) |
| `GET appointments?patient=&page_size=100` | 212 q, 180 ms, 157 KB, 100 of 155 | 213 q | 213 q | 7 q, 0 rows |
| `GET clinical-templates/notes?patient=` | 47 q, 53 ms, 20 of 30 | 48 q | 48 q | 5 q, 0 rows |
| `GET patient-cases?patient=` | 10 q, 1 row | 10 q, 1 row | 10 q, 1 row | 10 q, **1 row** |
| `GET invoices?patient=&page_size=1000` | 24 q, 35 ms, 3 rows | 24 q, 3 rows | 24 q, 3 rows | 24 q, **3 rows** |

### 9.3 Browser runs (local, same origin)

**Owner:**

| # | Step | Requests (extra duplicates) | Last response ends | SQL queries | JSON KB |
|---|---|---|---:|---:|---:|
| 1 | Login to Dashboard | 8 (0) | 1,133 ms | 74 | 10.5 |
| 2 | Reload Dashboard | 9 (0) | 1,252 ms | 62 | 9.9 |
| 3 | Open the Diary (week) | 16 (2) | 605 ms | 732 | 400.3 |
| 4 | Next week | 7 (2) | 473 ms | 444 | 315.1 |
| 5 | Day view | 9 (4) | 302 ms | 346 | 226.0 |
| 6 | Month view | 9 (4) | 532 ms | 684 | 492.3 |
| 7 | Week view | the click did not register; not measured | — | — | — |
| 8 | Switch to branch 2 | 7 (2) | 442 ms | 455 | 323.2 |
| 9 | Switch to branch 1 | 9 (4) | 538 ms | 687 | 486.1 |
| 10 | Window regains focus | 0 | — | 0 | 0 |
| 11 | Idle 65 s on the Diary | 4 (2) | — | 456 | 114.3 |
| 12 | Open Clients | 5 (1) | 597 ms | 27 | 21.4 |
| 13 | Type "Family1" (120 ms per key) | 1 (0) | 1,310 ms (typing included) | 6 | 10.4 |
| 14 | Open a client profile (155 appointments) | 6 (0) | 258 ms | 283 | 185.4 |
| 15 | Tab: Appointments | 4 (0) | 246 ms | 275 | 185.4 |
| 16 | Tab: Cases | 5 (0) | 243 ms | 294 | 189.4 |
| 17 | Tab: Invoices | 7 (1) | 348 ms | 347 | 196.3 |
| 18 | Tab: Profile | 4 (0) | 245 ms | 275 | 185.4 |
| 19 | Go to Dashboard | 6 (0) | 552 ms | 49 | 7.5 |
| 20 | Go to Diary (month) | 12 (2) | 355 ms | 671 | 381.5 |
| 21 | Go to Clients | 5 (1) | 561 ms | 27 | 21.4 |
| 22 | Go to Dashboard | 6 (0) | 543 ms | 49 | 7.5 |
| | **Session** | **139** | | **6,243** | **3,769** |

Sockets opened in the session: 26 (3 per page change).

**Practitioner (branch 2):**
- Session: 104 requests, 2,929 queries, 1,469 KB; 27 sockets.
- Login: 8 requests, 993 ms. Reload: 9 requests, 1,138 ms.
- Diary open: 16 requests, 578 queries (one superseded unfiltered request).
- Month view: 9 requests (4 duplicates), 679 queries.
- Idle 65 s: 454 queries.
- Profile: the patient was outside branch 2, so the detail returned 404 and the app went back to the list. The case request still returned the case (SEC-28).
- Branch buttons were not shown for this role, so steps 8 and 9 sent no requests.
- `/api/appointments/` and arrivals were 78% of the session's queries.

Two console errors appeared in every run: `Unexpected token '<'`. They come from `/_vercel/insights/script.js`. That script exists only on Vercel's hosting, so the local server answered with the HTML page. This is a local-setup artifact.

### 9.4 Derived figures (Estimate, from the measurements above)

- **An open Diary tab**, from arrivals alone: about 300 SQL queries and 76 KB per minute (149 queries every 30 s), plus the notification poll.
- **A busy month for one branch** (about 377 rows) needs 4 pages of 100. Today that would cost about 4 × 200 queries. So completing the lists (P2a) without the serializer fix (P2b) would make month views heavier.

### 9.5 Production, read-only and unauthenticated (2026-12-07, about 10:45 PM Manila time)

Sent from the owner's development machine with `curl`. These are new connections each time, so the time to first byte includes TCP and TLS setup. "After TLS" is the time to first byte minus the TLS-complete time: roughly one request round trip plus server time.

| Request | Samples | Result |
|---|---:|---|
| `GET https://www.malasakitsystems.com/` | 3 | 200. First byte at 0.53–1.08 s; after TLS 0.27–0.50 s. `x-vercel-cache: HIT`, `content-encoding: br`, `cache-control: public, max-age=0, must-revalidate` (normal for HTML) |
| `GET /assets/index-<hash>.js` (body discarded; headers read) | 1 | `cache-control: public, max-age=0, must-revalidate` on a **hashed** file, so it is revalidated on every visit (**F-38 Verified**); `content-encoding: br`; Vercel cache HIT |
| `OPTIONS https://malasakit-webservice.onrender.com/api/appointments/` (CORS preflight with `Authorization`) | 5 | 200. After TLS 0.15–0.24 s (median 0.18 s). `access-control-max-age: 86400`; allowed origin is the web app; `server: cloudflare` |
| `GET .../api/auth/me/` without a token | 5 | 401. After TLS 0.15–0.23 s (median 0.17 s; the first sample was 1.32 s). `content-encoding: br`, `x-frame-options: DENY`; no `strict-transport-security` header on this response |

**Interpretation:**
- TCP connect to the edge took about 0.07 s. A 401 involves almost no server work, so most of the 0.15–0.24 s is the network path to the origin. The origin region is still unknown (F-25).
- **Estimate:** each extra sequential API step costs at least about 0.17 s in production from this machine. A new URL costs about 0.18 s more for its preflight.
- So the reload chain (3 sequential calls) costs roughly 0.5–1.0 s before Dashboard data starts.
- Each Diary navigation (5–9 new URLs, all needing preflights) adds about one round trip per request.
- These are estimates. Real users' numbers need Render metrics and browser timing from production (§9.6).

### 9.6 Not measured yet (Requires production confirmation)

| Item | How to measure (owner; read-only) |
|---|---|
| Server time per endpoint (p50, p95) for the Diary, arrivals, Dashboard and profile endpoints | Render metrics, and request logs for those paths, over one clinic day |
| CPU, memory, restarts; database connections against the limit | Render dashboards |
| Real data volumes: appointments per branch per week, notes per patient, blocks per week, patients per clinic | A read-only counts query in a Render shell (counts only) |
| Browser timing and CORS preflight share on the Diary | One HAR recording on production with the owner's own account, read-only navigation |
| Core Web Vitals | Vercel Analytics, if enabled, or Lighthouse on production |
| Index use for the Diary query | `EXPLAIN` (without `ANALYZE` writes) on production-size data |

### 9.7 Targets per batch (proposed acceptance numbers; not results)

| Batch | Measure | Baseline (local) | Target |
|---|---|---|---|
| S1, S2 | Cross-family writes accepted (C-W1 to C-W8) | 8 of 8 | 0 |
| S1, S2 | `daily_stats` for another family; bad date | 200; 500 | 403 or 404; 400 |
| S3, S4 | B-2 to B-6, B-8, F-1 to F-4 | 10 gaps | As decided by the owner; 0 unintended |
| P1b | Sequential calls before Dashboard data on reload | 3 | 1 (with the others in parallel) |
| P1c | `dashboard_metrics` queries; clinician card delay | 21; 350 ms | ≤ 8; 0 ms on first load |
| P2a | Owner week shown per branch; blocks; notes | 32–34 of 96; 20 of 30; 20 of 24 | 96 of 96; 30 of 30; 24 of 24 |
| P2b | Queries per appointment-list request | 209 (100 rows) | ≤ 15, independent of row count |
| P2c | Duplicate requests on Diary open, date, view and branch changes | 20 of 69 | 0 |
| P2d | Arrivals: queries per call; calls per hour per open Diary | 149; 120 | ≤ 10; ≤ 30 (with socket updates) |
| P3 | Requests on a profile tab click | 4–7 (275–347 queries) | 0 within the cache window |

---

## 10. Prioritized roadmap

Order: critical security first, then sign-in and Dashboard, Diary, Clients, and finally database and infrastructure. Security work comes before any performance work on the same files.

| Order | Batch | Findings | Priority | Evidence | Size | Depends on | Roadmap |
|---|---|---|---|---|---|---|---|
| 1 | **S1** Cross-family write validation | SEC-27 | P0 Critical | Reproduced | M | Read-only production check (§7.5) | **R-30** (new) |
| 2 | **S2** `daily_stats` scope and range; date validation; Owner-unscoped schedules and reminders. **Implemented locally 2026-12-08** ([§14.13](#1413-s2-outcome-2026-12-08)) | SEC-30, SEC-31, SEC-32 | P0 | Reproduced / Verified | S | — | **R-30** |
| 3 | **S3** Branch restriction consistency | SEC-28 | P1 High | Reproduced | M | Owner decisions (§13) | **R-31** (new) |
| 4 | **S4** Server-side role permissions | SEC-29 | P1 High | Reproduced | M | Owner decisions (§13) | **R-32** (new) |
| 5 | **P1a** Per-request authentication cost | F-14 | P1 | Reproduced | S | — | Step A / R-19 |
| 6 | **P1b** Session restore and subscription cache | F-52, AU-3 | P1 | Reproduced | S | A2 committed (shared `App.tsx`) | R-18 |
| 7 | **P1c** Dashboard: debounce, local dates, caching, aggregation | F-53, DB-3; DB-5 and DB-6 after decisions | P1 | Reproduced / Code review | S–M | Owner decisions for figures | R-09 / F-30 |
| 8 | **P2a + P2b** Diary completeness, with the serializer cost | F-02, F-24, F-48, F-49, F-12 | P0 (completeness) | Reproduced | L | S1 (same serializer) | **R-05**, **R-09** |
| 9 | **P2c** Diary duplicates, cascade, cancellation, cache | F-09, F-50 | P1 | Reproduced | M | P2a | R-18 |
| 10 | **P2d** Arrivals | F-35, SEC-28 (scope) | P1 | Reproduced | S | P2b (slim serializer); S3 decision | Step A / R-18 |
| 11 | **P2e** Staff list at Diary open | F-54, SEC-29 | P2 | Reproduced | S | S4 | R-18 |
| 12 | **P3** Clients: profile cache, history paging, invoices tab, list duplicate | F-51, F-02, F-13, F-36, F-09 | P1 | Reproduced | M | P2b | R-05, R-18 |
| 13 | **P4** Static file caching; preflights; indexes; connections | F-38, F-14, F-18, F-19, F-20, F-25 | P2 | Verified (F-38) / Requires production confirmation | S each | R-07 production baseline | R-07, R-12, R-24 |

**Update (2026-12-09): P2 implemented locally.** F-48, F-49, F-50 and F-54 (and F-02, F-12, F-24, F-35 from the performance audit) are fixed in the working tree and tested locally on synthetic data; not committed, deployed or production-verified. F-51, F-52, F-53 and F-55 are unchanged. Details: [P2 proposal §14](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md).

**New performance ids** (continuing [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md)):

| Id | Finding | Priority |
|---|---|---|
| F-48 | Diary block events: the paginated list (20 rows) for the whole family, never refetched on a branch change | Critical (completeness) |
| F-49 | Diary calendar notes stop at 20 | High (completeness) |
| F-50 | Diary fetch cascade and identical refetches: before and after the branch auto-select, on view and branch changes, and the practitioner's superseded first request | High |
| F-51 | The client profile refetches the patient, history, notes and cases on every tab | Medium |
| F-52 | Session restore runs three sequential calls before any data | Medium |
| F-53 | The Dashboard clinician card waits 350 ms on first load and uses UTC dates | Low |
| F-54 | The Diary loads the full staff list, with contact data, on open | Low (performance) / see SEC-29 |
| F-55 | Dashboard occupancy covers the user's own clinic only, while the other cards cover the family; empty duty days are treated differently from the booking check | Medium (correctness; owner decision) |

---

## 11. Implementation batches

Each batch is one reviewable change, with its own approval, tests, CHANGELOG entry and release. Security batches go first. Inside a batch, the backend ships before a frontend that depends on it.

### S1: Cross-family write validation (SEC-27): R-30, P0

- **Problem and root cause:** the writable related fields of five serializers accept ids from any clinic family. The view hooks check only the Branch Manager's view-only extra branches. Reads are scoped; writes are not.
- **Backend files:**
  - `backend/apps/appointments/serializers.py`: `AppointmentSerializer` (from line 9), `BlockAppointmentSerializer` (497) and the block create serializer, `CalendarNoteSerializer` (773);
  - `backend/apps/patients/serializers.py`: `PatientSerializer` (14–45, `fields='__all__'`), `PatientCaseSerializer` (781);
  - `backend/apps/common/clinic_scope.py`: reuse `user_clinic_family` and `limit_related_fields`, and add small queryset helpers for patients, practitioners, cases and services in the family;
  - `backend/apps/appointments/views.py`: `perform_create` and `perform_update` (198–260, 1615–1640, 1729–1750) stay as they are, except for any cross-field check that does not fit in the serializer.
- **Frontend files:** none expected. The web app sends ids from its own family.
- **Endpoints:** `POST`, `PUT` and `PATCH` on `/api/appointments/`, `/api/block-appointments/`, `/api/calendar-notes/`, `/api/patients/`, `/api/patient-cases/`.
- **Models and queries:** no model or migration change. Each limited field validates against a family subquery: about one extra query per related field per write, and no N+1.
- **Change:**
  - call `limit_related_fields` in each serializer's `__init__`:
    - `clinic` and `home_branch`: the caller's family;
    - `patient`: patients of the family;
    - `practitioner`: practitioners of the family;
    - `patient_case`: cases whose patient is in the family;
    - `service`: services of the family;
    - selected users on blocks: users of the family;
  - add consistency checks: the case belongs to the patient; the patient and the appointment's clinic are in the same family;
  - time-boxed sweep: check the other writable serializers these workflows use (invoices, payments, letters, case documents, clinical notes) for the same pattern, and fix them here or list them for a follow-up.
- **Security implications:**
  - closes the cross-customer writes and their side effects (emails, socket broadcast, `home_branch`);
  - an out-of-scope id gets the same "does not exist" error as an unknown id, so nothing leaks;
  - Owner access across the family stays;
  - branch rules are not changed here (S3).
- **Regression risks:**
  - bookings at a branch with a main-clinic service, patient or practitioner. These stay allowed, because the scope is the whole family;
  - portal booking and rebooking (check which serializers they use);
  - recurring bookings, imports, the Android app;
  - existing cross-family rows would fail to save on edit (§7.5).
- **Automated tests:**
  - new `test_sec27_cross_family_writes.py` in `apps.appointments` and in `apps.patients`. Two families with sentinels. For every endpoint and every related field, as Owner, Branch Manager, Staff and Practitioner of family Y, using X's ids: 400, nothing saved, no email in the outbox, no socket event;
  - the same requests inside the family across branches (Owner): allowed;
  - existing suites, one app per command: `apps.appointments`, `apps.patients`, `apps.records`, `apps.clinical_templates`, `apps.accounts`;
  - `check` and `makemigrations --check --dry-run`.
- **Manual scenarios:** as Owner, book, edit, drag and cancel at each branch; create a clinic-wide block and a selected-users block; add a calendar note; register a patient at a branch; open a case; make a portal booking; make a recurring booking.
- **Expected measurable improvement:** C-W1 to C-W8 go from 8 accepted to 0. Write latency unchanged, apart from about one query per related field.
- **Grouping:** S1 alone, with separate approval. It can share a release with S2. It must ship before P2b, which changes `AppointmentSerializer`.

#### S1 outcome (2026-12-08)

**Status:** Implemented in the working tree and tested locally on test databases (synthetic data). **Not committed, deployed or verified in production.** The read-only production check (§7.5) has not been run; run it before deploying.

**What changed (backend only; no migration, no frontend change):**
- `apps/common/clinic_scope.py`:
  - new `user_customer_clinics(user)`: the main clinic and every branch, inactive ones included. The plan said `user_clinic_family` (active branches only). It was not used because an edit that re-sends an existing reference to a deactivated branch's practitioner, patient or user would start failing; the tenant boundary is the main clinic, not the active flag;
  - new `customer_patients`, `customer_cases`, `customer_practitioners`, `customer_services`, `customer_locations`, `customer_users`;
  - `limit_related_fields` now also limits `many=True` fields (the block's selected users). R-27's callers use no such field, so R-27 behaviour is unchanged.
- `apps/appointments/serializers.py`: `limit_related_fields` in `AppointmentSerializer`, `AppointmentEditSerializer`, `BlockAppointmentSerializer`, `BlockAppointmentCreateSerializer` and `CalendarNoteSerializer`. The case must belong to the patient on updates as well as creates. The clinic filled in from the practitioner's branch must be in the caller's customer.
- `apps/appointments/views.py`: the `/edit/` action passes the request to its serializer. `create_recurring` looks up the patient, clinic, practitioner, service and case inside the caller's customer and checks that the case belongs to the patient, all before the first appointment is created.
- `apps/patients/serializers.py`: `PatientSerializer` (`clinic`, `home_branch`) and `PatientCaseSerializer` (`patient`, `primary_practitioner`).
- `apps/patients/views.py`: patient merge, preview and execute, require both patients to be in the caller's customer (sweep finding; the service only checked that the two share a customer).
- `apps/patients/test_pre_approved_sessions.py`: one existing test now passes a request to `AppointmentSerializer`, which the scoped fields need.
- New tests: `apps/appointments/test_r30_cross_family_writes.py` (27) and `apps/patients/test_r30_patient_writes.py` (15).

**How rejection works:** an out-of-scope id fails field validation with DRF's usual "Invalid pk … object does not exist", the same as an unknown id. Validation runs before `perform_create` / `perform_update`, so a refused request saves no row and sends no booking email, welcome email or calendar socket event. `create_recurring` answers 404 "Patient not found" / "Clinic not found" for another customer's patient or clinic, as for unknown ids, and ignores another customer's practitioner, service or case, as it already ignored unknown ones. Merge answers 400 "One or both patients could not be found."

**The eight original writes (Owner Y against family X; tests `OriginalExploitsTests` in both files):**

| Check | Before (audit) | After S1 |
|---|---|---|
| C-W1 book into X's branch with X's patient, practitioner and case | 201, saved, emails queued | 400 (`clinic`, `patient`, `patient_case`, `practitioner`, `service`); X's rows unchanged; no confirmation, email or socket event |
| C-W2 book X's patient and case inside Y | 201; Y reads X's patient name | 400 (`patient`, `patient_case`); X's name not in the response; nothing sent |
| C-W3 `PATCH` Y's appointment to an X patient | 200, saved | 400 (`patient`); appointment unchanged |
| C-W4 block in X's Diary | 201 | 400 (`clinic`); no block |
| C-W5 calendar note in X's Diary | 201 | 400 (`clinic`); no note |
| C-W6 register a patient in X | 201 | 400 (`clinic`); no patient; no welcome email |
| C-W7 move Y's patient into X (`clinic` or `home_branch`) | 200, moved | 400 for each; patient unchanged |
| C-W8 open a case on X's patient | 201 | 400 (`patient`); no case |

**Run against the old code:** the two new test files were run on an unmodified export of `HEAD` (`5a3b4ec`). All eight C-W tests failed there (the writes succeeded), with 42 failing checks in total (32 Diary, 10 clients). Every test of allowed behaviour (Owner, Staff, Branch Manager and Practitioner writes inside their family, and the unchanged branch rules) passed on the old code and passes on the new.

**Other checks in the new tests (all pass after S1):**
- each foreign related field alone inside an otherwise valid Y request, on create and on update (`clinic`, `patient`, `patient_case`, `practitioner`, `service`, `created_by`, `cancelled_by`), and on `/edit/` (`practitioner`, `service`, `patient_case`);
- foreign appointment, patient and case ids: 404, nothing changed;
- mixed requests: Y's own patient with X's case; a case of another patient in the same family (now 400 on `PATCH` and `/edit/`);
- blocks: X's practitioner, X's selected user, moving a block into X; calendar notes: X's practitioner, moving a note into X;
- recurring bookings: X's patient or clinic 404 and nothing created; X's practitioner, service and case never stored; a case of another patient 400;
- patients and cases: X `home_branch`; X practitioner on a case; moving a case to X's patient; merge and preview of X's patients, and a mixed Y/X pair: 400, nothing merged;
- Staff, Branch Manager and Practitioner of Y: the same writes into X refused;
- **RBAC cannot cross customers:** a Y Branch Manager with Diary edit on "other branches", misconfigured to list an X branch, is refused (`clinic`) for an appointment and a block.

**Owner access kept (Owner X):** bookings at the main clinic and both branches (201, confirmation and socket event sent once each); a booking at branch X2 with the main clinic's patient, case and service and a branch X1 practitioner; reschedule and `/edit/` across branches; the case-resolution `PATCH`; blocks with selected users from two branches, and notes, at all three clinics; moving a block between branches; registering patients with each home branch; moving a patient between own clinics; cases with practitioners of other branches; merge across own branches; CSV import; a recurring booking at a branch.

**Other roles kept:** Staff (Diary edit), Branch Manager and Practitioner of X book, register patients and open cases in their own scope. Branch rules are unchanged: Staff at X1 can still book at X2 (SEC-28 / B-6, decided in S3), and a Branch Manager's extra branch at "view" still answers 403.

**Suites after S1** (one app per command; commands in the CHANGELOG entry "S1 — R-30: cross-family write protection"): `apps.appointments` 57 OK, `apps.patients` 161 OK, `apps.records` 35 OK (R-27 tests included), `apps.clinical_templates` 53 OK (R-29 tests included), `apps.accounts` 183 OK, `apps.common` 35 OK, `apps.gateway` 49 OK. `check`: no issues. `makemigrations --check --dry-run`: no changes.

**Not done in S1:**
- S2 to S4 (SEC-28 to SEC-32) and all performance work;
- the invoice serializers (`InvoiceSerializer` and the invoice-from-appointment serializer accept any `clinic`, `patient` and `appointment`; Code review, not tested), letters, case documents and template clinical notes: listed for a follow-up, needing approval. **Update (2026-12-08):** reviewed and reproduced in [§14](#14-r-30-pre-release-security-review-2026-12-08). Billing (SEC-33), letters (SEC-34) and template notes (SEC-35) have gaps; case documents hold. Superseded (2026-12-08): "Code review, not tested";
- `create_recurring` still skips the Branch Manager's view-only extra-branch check that single bookings apply (a branch rule, S3);
- no production check, cleanup or repair of existing cross-family rows. Such rows would now fail validation when an edit re-sends the foreign reference.

### S2: `daily_stats`, date validation, Owner-unscoped viewsets (SEC-30, SEC-31, SEC-32): R-30, P0

- **Problem:**
  - `daily_stats` trusts any clinic id and any date range;
  - the list views pass raw date strings to the ORM;
  - two viewsets return every clinic's rows to Owners.
- **Backend files:** `backend/apps/appointments/views.py`:
  - `daily_stats` (1389–1417);
  - `AppointmentViewSet.get_queryset` (182–193), plus the block and note `get_queryset` date handling;
  - `PractitionerScheduleViewSet` (1430–1434);
  - `AppointmentReminderViewSet` (1444–1448).
- **Frontend files:** none (the Diary already sends valid dates and its own branch).
- **Change:**
  - `daily_stats`: the branch must be in the caller's family, and in their Diary read branches when restricted (`validate_diary_branch`). Limit the range to 62 days (a month grid needs up to 42), and return 400 otherwise;
  - dates: parse them with `date.fromisoformat` and return 400 on error;
  - the two viewsets: the family scope (`record_clinic_scope`), as in R-27.
- **Security implications:** closes a cross-customer read and a cheap path to heavy computation; no other behaviour changes.
- **Regression risks:**
  - the Diary footers (`useDailyStats`) for each role, including a Branch Manager's extra branches;
  - any screen that lists schedules or reminders for an Owner with several clinics in one family.
- **Automated tests:** sentinel tests for each endpoint across families and across branches; a bad date returns 400; a 400-day range returns 400.
- **Manual scenarios:** the Diary footers in week, day and month view for each role.
- **Expected improvement:** C-R1 and B-5 return 403 or 404; Q-1 returns 400.
- **Grouping:** can ship with S1, as separate commits. Small.
- **Update (2026-12-08): implemented locally; see [§14.13](#1413-s2-outcome-2026-12-08).** Two points of this plan were changed. Superseded (2026-12-08):
  - "and in their Diary read branches when restricted (`validate_diary_branch`)": not done. That is the B-5 branch rule, which belongs to SEC-28 / S3. S2 checks the customer boundary only.
  - "the family scope (`record_clinic_scope`)": S2 uses `user_customer_clinics` (the main clinic and every branch, inactive ones included), the boundary S1, S5, S6 and S7 use. Non-Owners keep their existing own-clinic rule.
  - "C-R1 and B-5 return 403 or 404": C-R1 now returns 404; B-5 is unchanged until S3.

### S3: Branch restriction consistency (SEC-28): R-31, P1

- **Owner decisions first (§13):** whether restricted roles may see:
  - cases and invoices of patients outside their branches;
  - other branches' arrivals;
  - Dashboard figures beyond their branches;
  - and whether Staff may book at a branch they cannot view.
- **Proposed default:** mirror the patient rule. Restricted roles see records of patients whose `home_branch` is in their branches (invoices: the invoice's clinic is in their branches). Arrivals and `daily_stats` follow the Diary read branches. Writes in the Diary use `validate_diary_branch(user, clinic_id, write=True)`. Branch Managers' granted extra branches keep working at view or edit.
- **Backend files:**
  - `backend/apps/patients/views.py`: `PatientCaseViewSet.get_queryset` (2199–2206);
  - `backend/apps/billing/views.py`: `InvoiceViewSet.get_queryset` (from line 87);
  - `backend/apps/appointments/views.py`: `perform_create` and `perform_update` for appointments, blocks and notes; `today_arrivals`;
  - `backend/apps/reports/views.py`: `_get_clinic_and_branch_ids` (120–131), which the Dashboard endpoints use;
  - `backend/apps/accounts/utils/rbac.py`: reuse its helpers.
- **Frontend files:** probably none. Check that the screens handle 403 and empty results cleanly.
- **Security implications:** consistent branch isolation, as FEATURES and `rbac.py` describe.
- **Regression risks:**
  - Frontdesk or Finance working at several clinics (`work_branch_ids`);
  - booking lookup in granted branches;
  - Branch Managers of several clinics;
  - a Branch Manager with only `clinic_branch`.
- **Automated tests:** a per-role matrix (Owner, Branch Manager with and without extra branches, Staff, Practitioner, multi-clinic Frontdesk) for each endpoint above; the existing `apps.accounts` permission suites.
- **Manual scenarios:** each role signs in and checks the Diary, a client profile, invoices and the Dashboard at their own branch and at another branch.
- **Expected improvement:** B-2 to B-6 and B-8 behave as decided.
- **Grouping:** separate approval, after the decisions. Not mixed with performance work.
- **Update (2026-12-08):** investigated in depth in the [S3 branch access proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md) (Proposed). New findings B-9 to B-12. Superseded (2026-12-08): "invoices: the invoice's clinic is in their branches" in the Proposed default above. Invoices, letters and case documents store `clinic` = the writer's clinic, which is the main clinic for every user, so the proposal anchors them on the patient's home branch.
- **Update (2026-12-08, S3-A):** the Owner approved D-1, D-2, D-3, D-4 and D-7 ([proposal §10](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#10-decisions-owner)). S3-A (Diary writes, D-2) is fixed in the working tree and tested locally, not committed or deployed (§14.14). Superseded (2026-12-08): "Writes in the Diary use `validate_diary_branch(user, clinic_id, write=True)`" in the Proposed default above; they use `require_diary_write_branch` plus related-record checks. Batches S3-0 and S3-B to S3-G are not started. **Update (2026-12-08, S3-F):** live updates (B-11) and notification pushes (B-13) now follow the user's Diary read branches and the notification list, fixed in the working tree and tested locally (§14.15). Superseded (2026-12-08): "S3-F not started". S3-0, S3-B to S3-E and S3-G are not started.

### S4: Server-side role permissions (SEC-29): R-32, P1

- **Owner decisions first:**
  - which roles may read invoices, revenue figures and financial or administration reports;
  - which staff details each role may see.
- **Proposed default:**
  - `HasFeaturePermission`: billing view for `/api/invoices/`, and the matching report keys for report endpoints;
  - the Dashboard leaves out `month_revenue` and `pending_invoices` without billing view (the frontend hides those cards);
  - `/api/users/` returns a slim directory (id, name, roles, branch) to everyone. Contact details and `permissions_map` go only to users who can manage staff.
- **Backend files:**
  - `backend/apps/billing/views.py` (`InvoiceViewSet`);
  - `backend/apps/reports/views.py` (report actions, `dashboard_metrics`);
  - `backend/apps/accounts/views.py` (`UserViewSet`, 1174–1219) and its serializer;
  - `backend/apps/common/permissions.py`.
- **Frontend files:**
  - the Dashboard cards (`frontend/src/features/dashboard/`);
  - `useClinicUsers` (`frontend/src/features/appointments/hooks/useClinicUsers.ts`), which only needs names;
  - any screen that reads contact details from `/users/`.
- **Security implications:** the server enforces the same rules as the menus.
- **Regression risks:**
  - appointment rows still show invoice badges (`has_invoice`), which are appointment data;
  - messaging and user pickers;
  - the setup screens for staff;
  - the Android app.
- **Automated tests:** 403 for `none`, 200 for `view`, per endpoint; field-level tests for the slim directory; the Dashboard response per role.
- **Manual scenarios:** a Practitioner, Staff, Finance and a Branch Manager each sign in and check every menu, the Dashboard and the Diary modals.
- **Expected improvement:** F-1 to F-4 behave as decided. `/api/users/` falls from 33 queries and 18 KB to about 3 queries and a few KB for non-managers (Estimate).
- **Grouping:** separate approval, after the decisions.

### P1: Sign-in and Dashboard

- **P1a, per-request cost (F-14 quick win):**
  - `SubscriptionMiddleware` returns early for `GET`, `HEAD` and `OPTIONS` before `_resolve_user`. It blocks only unsafe methods today, so reads behave the same.
  - File: `backend/apps/subscriptions/middleware.py`.
  - Tests: the subscription tests, and `assertNumQueries` for one read endpoint.
  - Expected: 1 query fewer on every read request (Estimate from F-14).
  - Can ship alone.
- **P1b, session restore (F-52):**
  - after a reload, call `auth/me` straight away (it fails with 401 when the token is invalid, which starts the existing refresh path);
  - request `subscription/status` in parallel;
  - cache the subscription status in the browser for 60 s, matching the server.
  - Files: `frontend/src/store/auth.store.ts`, `frontend/src/services/authService.ts`, `frontend/src/app/App.tsx`, `frontend/src/features/setup/hooks/useSubscription.ts`.
  - `App.tsx` has uncommitted A2 changes, so this waits until A2 is committed.
  - **Security implications:** the subscription gate stays in front of protected pages. A3a (cross-tab hand-off) and B1 (single-use refresh) must behave exactly as before.
  - **Tests:** the existing `npm test` suites (auth store); new tests for an expired token on reload, a refresh race across two tabs, and an expired subscription; the A3a browser scenarios.
  - **Expected:** 3 sequential calls become 1 plus a parallel call. Estimate: about 0.2–0.4 s saved before Dashboard data in production.
- **P1c, Dashboard:**
  - the clinician card skips its debounce on first load and uses local dates (`ClinicianPerformance.tsx:67-110`);
  - the Dashboard requests are cached for a short time, with the existing refresh behaviour kept;
  - `dashboard_metrics` computes its counts in one conditional aggregate with identical output.
  - DB-5 (occupancy scope) and DB-6 (UTC "today") change figures, so they are done only after the owner approves the definitions.
  - Files: `frontend/src/features/dashboard/components/ClinicianPerformance.tsx`, the Dashboard hooks, `backend/apps/reports/views.py` (778–857).
  - **Tests:** identical `dashboard_metrics` output on fixtures before and after; `assertNumQueries`; a 7:30 AM Manila test once DB-6 is approved.
  - **Expected:** the card starts 350 ms earlier; 21 queries become ≤ 8; return visits within the cache window send 0 Dashboard requests.
- **Grouping:** P1a, P1b and P1c are independent; each can be approved alone.

### P2: Diary

**Update (2026-12-08):** revalidated and planned in detail in the [P2 Diary optimization proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) (Proposed). That plan adds P2-0 (a stable ordering, needed before `next` can be followed), P2f (practitioner cache invalidation and small N+1s), and owner questions Q1 to Q7. The blocks fix uses `/block-appointments/calendar/` without `clinic_branch` (see that document's §6). The line references in §5.4 have moved since S2 and S3-A; see that document's §3.

**P2a, completeness (F-02, F-24, F-48, F-49): R-05.**
- **Frontend files:**
  - `useAppointments.ts`:
    - send `clinic_branch` (and `practitioner`) to the server;
    - wait until the branch and practitioner selection is settled;
    - follow `next` until done. If a safety limit is reached, show a visible "not all appointments are shown" notice. Never drop rows silently;
  - `useBlockAppointments.ts`: use `getBlockAppointmentsCalendar` (unpaginated), with the branch and date range, and refetch on branch change;
  - `useNotes.ts` and `getCalendarNotes`: follow `next`.
- **Backend files:**
  - `AppointmentViewSet`: a stable `ordering` (date, start time, id) so that pages do not skip or repeat rows;
  - optionally a larger page size for date-bounded calendar requests, with a documented maximum;
  - keep `validate_diary_branch` and the active-practitioner filter.
- **Security implications:** none new. The server filter is the one that already exists and is already validated. A branch the user may not open still returns 403.
- **Regression risks:**
  - Branch Managers' extra branches;
  - the Owner switching branches;
  - socket-injected items;
  - portal bookings;
  - the month view's cost before P2b (§9.4).
- **Tests:**
  - backend: a 3-branch family with 150 or more appointments per branch per week returns every row, in the right branch, across pages, with a stable order;
  - a week with 30 blocks returns 30;
  - another family sees nothing;
  - frontend hook tests with paged mocks;
  - the browser run, with counts per day.
- **Expected:** Owner week 96 of 96 per branch; blocks 30 of 30; notes 24 of 24.
- **Grouping:** ship together with P2b, or after it.

**P2b, appointment serializer cost (F-12): R-09.**
- Compute case session numbers and session statistics once per page, and pass them through the serializer context. Use the same status rules as today.
- Add a slim list serializer for the Diary grid, holding the fields that the grid, hover card and badges use (needs a field audit). The full record is fetched when an appointment is opened.
- Files: `backend/apps/appointments/serializers.py`, `backend/apps/appointments/views.py`, `backend/apps/patients/services/session_engine.py`; frontend types if fields move.
- **Tests:** `assertNumQueries` constant for 10 and 100 rows; session numbers identical before and after on fixtures; R-27, R-29 and S1 tests unchanged.
- **Expected:** 209 queries per 100 rows becomes ≤ 15; payload down by an estimated 40–60%, depending on the field audit.
- **Grouping:** after S1, which touches the same serializer.

**P2c, duplicates and caching (F-09, F-50): R-18.**
- Move the Diary loaders to TanStack Query, with keys of start, end, branch and practitioner:
  - pass the request `signal`, so superseded requests are cancelled;
  - `staleTime` of 30–60 s;
  - invalidate on calendar socket events (`useCalendarSocket`) and after edits;
  - remove the dependency on a branch that is not sent;
  - fix the practitioner filter's first request, and re-apply it when returning to the Diary (§13, question 7).
- **Tests:** hook tests; the browser run must show 0 duplicate URLs on open and on date, view and branch changes.
- **Expected:** 20 of 69 duplicate requests become 0. Revisiting a week or branch within the cache window sends 0 requests.

**P2d, arrivals (F-35).**
- A slim arrivals serializer.
- The scope decided in S3.
- Updates from the calendar socket, with a 2–5 minute fallback poll.
- Files: `backend/apps/appointments/views.py` (`today_arrivals`), `frontend/src/features/appointments/components/ArrivalsList.tsx`.
- **Expected:** 149 queries and 38 KB per call become ≤ 10 queries and about 5 KB (Estimate). 120 calls per hour per open Diary become ≤ 30.

**P2e, staff list (F-54).**
- Load the slim directory (S4) only when an event modal opens.
- **Expected:** one request fewer (33 queries, 18 KB) per Diary open.

**What every P2 batch must preserve:** §5.5.

### P3: Clients

- **Profile:** shared TanStack queries keyed by patient id for the patient, history, notes and cases. Tabs read from the cache, which is invalidated after edits. Files: `frontend/src/features/patients/context/PatientProfileContext.tsx`, `PatientProfileLayout.tsx`, the tab pages.
- **History:** paged on the server with "Load more", or `next` followed. Uses P2b's serializer work.
- **Notes:** all pages, or paging in the UI (F-02); a list response without full content (F-13, R-09).
- **Invoices tab:** one request; totals from the server (F-36).
- **Clients list:** remove the duplicate request on mount; reuse the cached subscription status.
- **Security:** S3 and S4 decide what the profile shows to restricted roles. P3 changes no scope.
- **Tests:**
  - a patient with 155 appointments and 30 notes shows all of them;
  - tab clicks send no request within the cache window;
  - edits refresh the right tab;
  - the browser run.
- **Expected:**
  - a tab click goes from 4–7 requests (275–347 queries) to 0;
  - the history drops from 212 queries to ≤ 15 per page;
  - the Invoices tab goes from 3 requests to 1.

### P4: Database and infrastructure (after the R-07 production baseline)

- **Static files (F-38, Verified):** a long-lived, immutable cache for hashed `/assets/*` on Vercel (`vercel.json` headers). This is a configuration change and needs separate approval. Expected: returning visitors skip one revalidation round trip per file.
- **Preflights (F-14):** measure the share from a production HAR. The option of serving the API from the web app's origin through a Vercel rewrite is an owner decision.
- **Indexes (F-18, F-19):** `EXPLAIN` on production-size data for the Diary query, arrivals, invoices by patient and notes by patient. Add only what the measurements justify (R-24).
- **Connections (F-20):** `CONN_MAX_AGE` or pooling, after measuring the cost of setting up a connection (R-12).
- **Server time:** Render p50 and p95 per endpoint, before and after each batch.

---

## 12. Regression and security verification strategy

**For every batch:**
- **Backend tests, one app per command** (several apps in one command fail with a duplicate `tests` module error):
  - the apps the batch touches;
  - always `apps.records` (R-27) and `apps.clinical_templates` (R-29) when scope code changes;
  - `python manage.py check` and `python manage.py makemigrations --check --dry-run`.
- **Frontend:** `npm run build`, `npm run lint` (compare with the recorded baseline), `npm test`.
- **Security matrix:** re-run all 34 checks in §7.3 on a scratch copy. Every **Gap** must turn into the decided result, and every **Holds** must stay.
- **Browser runs:**
  - re-run the 22 steps for the Owner, Branch Manager, Staff and Practitioner;
  - compare requests, duplicates, server queries and bytes with §9.3;
  - take screenshots of the Diary week, day and month views per role, before and after, to check that nothing looks different.
- **Records:** a CHANGELOG entry, FEATURES and ARCHITECTURE updated, and PROJECT_STATUS updated with the real test commands and results.

**Diary checks before any P2 change is accepted:**
- availability and conflicts: a booking over another booking is still refused; over a block it is allowed, both are shown, and the warning still appears;
- split shifts and lunch;
- the Branch Manager's extra branches at view (read-only) and edit;
- portal bookings;
- drag, resize, recurring bookings and rebooking;
- socket updates from a second tab;
- dates around midnight Manila time.

**Production (owner, after each deploy):**
- the two-clinic checks in the style of the R-29 checklist, for the endpoints the batch changed;
- Render p50 and p95 for the same endpoints, before and after.
- R-29's own checklist is still outstanding and should run first.

---

## 13. Risks, dependencies and unresolved questions

**Owner decisions needed:**
1. Branch visibility for restricted roles: cases, invoices, arrivals, daily statistics, Dashboard figures (S3).
2. Whether Staff may book at a branch they cannot view (S3; FEATURES known issue).
3. Which roles may see invoices, revenue, financial and administration reports, and staff contact details (S4).
4. The Dashboard occupancy definition: whole family or own clinic; how to treat empty duty days (DB-5).
5. Whether the Owner needs an all-branches Diary view. Today one branch is auto-selected.
6. How stale the Diary may be between socket updates (the cache window in P2c).
7. Whether the Diary should re-apply a Practitioner's own filter after navigation (observed once: not re-applied).

**Dependencies:**
- R-27 deployment confirmation, and R-29's production verification, are both outstanding.
- A1 and A2 are uncommitted. P1b touches `App.tsx`, which A2 changed, so commit A2 first.
- R-05 and R-09 overlap with P2 and P3. This document extends them rather than replacing them.
- R-26 is deferred. S1 to S4 must not change attachment or Cloudinary storage paths.
- R-28 (self-registered Owners) makes SEC-27 easier to reach: anyone who registers a clinic gets an Owner account.

**Risks:**
- Tightening scopes (S3, S4) can hide data users rely on today. Decide first, then roll out one batch at a time and watch for support requests.
- Rows that already cross families would fail validation after S1. Run the read-only check (§7.5, exact command in §14.1) first.
- Billing, letters and template clinical notes still accept cross-customer writes (SEC-33 to SEC-35, §14) until S5 to S7 ship.
- Completing the lists before the serializer fix makes month views heavier (§9.4), so ship P2a with P2b.
- Following `next` without a stable order can skip or repeat rows.
- Caching can show stale data when socket events are missed. Keep the existing reloads after edits.

**Unknowns** (Requires production confirmation):
- production volumes, and whether any branch has more than 100 appointments in a week (this changes how urgent P2a is for non-Owners);
- server times per endpoint, the Render region (F-25), the preflight share, index use and connection setup cost.

**Not covered by this audit:** other modules (messaging, letters, outcomes, inventory, the portal in depth), the Android app, and load behaviour. No load test was run.

---

## 14. R-30 pre-release security review (2026-12-08)

**Status:** Proposed. Read-only review; nothing here is implemented. No application code, test, migration, frontend or configuration file was changed, and the S1 implementation and its tests were left as they are. Nothing ran against production. Reproductions used a throwaway test database with synthetic data only. It was created and destroyed by a scratch script outside the repository, with outbound network blocked, in-memory file storage, local-memory cache (`REDIS_URL=` empty) and the in-memory email backend. Afterwards no scratch database was left (`pg_database` count 0).

**Evidence labels:** **Reproduced (scratch)** = done through the API as a signed-in user, with real tokens, on synthetic data. **Code-inspected** = read in the source, not executed. **Requires test** = plausible from the code, not yet proven either way.

### 14.1 Count-only production check (for the owner to run; not run by Claude)

**What it is:** 30 `SELECT COUNT(*)` queries, run inside a transaction set to `READ ONLY` and rolled back at the end. Each line prints a label and a number. No names, emails, notes, ids or other row data are printed. There is no `INSERT`, `UPDATE`, `DELETE` or schema change.

**Validated locally (2026-12-08):**
- On a migrated, empty scratch database through the exact `python manage.py shell <<'PY' … PY` form below: all 30 lines printed 0, then "Done. Nothing was written."
- In the same transaction mode, an `UPDATE` was refused by PostgreSQL ("cannot execute UPDATE in a read-only transaction").
- On a synthetic two-customer seed: all 30 counts 0. After the reproductions in §14.4 and five planted rows matching C-W1, C-W2, C-W4, C-W5 and C-W7, the counts that should rise did (D1, D3, D6, D7, P1, B2, N2, I1, I2, I4, I6, I7, I8, L1, L2, L3, CN1), and the others stayed 0.

**How to run it (Render):**
1. Open the Render dashboard, then the backend web service, then the **Shell** tab.
2. Type `ls manage.py`. If it is not found, type `cd backend` and try again.
3. Paste the whole block below, from `python manage.py shell <<'PY'` to the final `PY`, and press Enter.
4. Expected output: an "objects imported automatically" line from Django, then "R-30 preflight: counts only, read-only transaction", 30 lines that each end in a number, then "Done. Nothing was written."
5. Copy the 30 lines (labels and numbers only) into the release note. Don't paste anything else from the shell.

If any line shows an error instead of a number, stop and report the label. Don't edit the query in the shell.

```bash
python manage.py shell <<'PY'
from django.db import connection, transaction

FAM = """WITH RECURSIVE fam(id, root) AS (
  SELECT id, id FROM clinics WHERE parent_clinic_id IS NULL
  UNION ALL
  SELECT c.id, f.root FROM clinics c JOIN fam f ON c.parent_clinic_id = f.id
) """

CHECKS = [
    ("D1 appointments: patient of another customer", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
JOIN patients p ON p.id = a.patient_id JOIN fam fp ON fp.id = p.clinic_id
WHERE fp.root <> fa.root"""),
    ("D2 appointments: practitioner of another customer", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
JOIN practitioners pr ON pr.id = a.practitioner_id JOIN fam fr ON fr.id = pr.clinic_id
WHERE fr.root <> fa.root"""),
    ("D3 appointments: case of another customer", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
JOIN patient_cases pc ON pc.id = a.patient_case_id JOIN patients p ON p.id = pc.patient_id
JOIN fam fp ON fp.id = p.clinic_id WHERE fp.root <> fa.root"""),
    ("D4 appointments: service of another customer", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
JOIN clinic_services s ON s.id = a.service_id JOIN fam fs ON fs.id = s.clinic_id
WHERE fs.root <> fa.root"""),
    ("D5 appointments: location of another customer", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
JOIN clinic_locations l ON l.id = a.location_id JOIN fam fl ON fl.id = l.clinic_id
WHERE fl.root <> fa.root"""),
    ("D6 appointments: created, updated or cancelled by another customer's user", """
SELECT COUNT(*) FROM appointments a JOIN fam fa ON fa.id = a.clinic_id
LEFT JOIN users u1 ON u1.id = a.created_by_id LEFT JOIN fam f1 ON f1.id = u1.clinic_id
LEFT JOIN users u2 ON u2.id = a.updated_by_id LEFT JOIN fam f2 ON f2.id = u2.clinic_id
LEFT JOIN users u3 ON u3.id = a.cancelled_by_id LEFT JOIN fam f3 ON f3.id = u3.clinic_id
WHERE f1.root <> fa.root OR f2.root <> fa.root OR f3.root <> fa.root"""),
    ("D7 appointments: case belongs to a different patient", """
SELECT COUNT(*) FROM appointments a JOIN patient_cases pc ON pc.id = a.patient_case_id
WHERE pc.patient_id <> a.patient_id"""),
    ("P1 patients: home branch in another customer", """
SELECT COUNT(*) FROM patients p JOIN fam fc ON fc.id = p.clinic_id
JOIN fam fh ON fh.id = p.home_branch_id WHERE fh.root <> fc.root"""),
    ("C1 cases: primary practitioner of another customer", """
SELECT COUNT(*) FROM patient_cases pc JOIN patients p ON p.id = pc.patient_id
JOIN fam fp ON fp.id = p.clinic_id JOIN practitioners pr ON pr.id = pc.primary_practitioner_id
JOIN fam fr ON fr.id = pr.clinic_id WHERE fr.root <> fp.root"""),
    ("B1 blocks: practitioner of another customer", """
SELECT COUNT(*) FROM block_appointments b JOIN fam fb ON fb.id = b.clinic_id
JOIN practitioners pr ON pr.id = b.practitioner_id JOIN fam fr ON fr.id = pr.clinic_id
WHERE fr.root <> fb.root"""),
    ("B2 blocks: created or modified by another customer's user", """
SELECT COUNT(*) FROM block_appointments b JOIN fam fb ON fb.id = b.clinic_id
LEFT JOIN users u1 ON u1.id = b.created_by_id LEFT JOIN fam f1 ON f1.id = u1.clinic_id
LEFT JOIN users u2 ON u2.id = b.modified_by_id LEFT JOIN fam f2 ON f2.id = u2.clinic_id
WHERE f1.root <> fb.root OR f2.root <> fb.root"""),
    ("B3 blocks: a selected user of another customer", """
SELECT COUNT(DISTINCT b.id) FROM block_appointments b JOIN fam fb ON fb.id = b.clinic_id
JOIN block_appointments_visible_to_users v ON v.blockappointment_id = b.id
JOIN users u ON u.id = v.user_id JOIN fam fu ON fu.id = u.clinic_id WHERE fu.root <> fb.root"""),
    ("N1 calendar notes: practitioner of another customer", """
SELECT COUNT(*) FROM calendar_notes n JOIN fam fn ON fn.id = n.clinic_id
JOIN practitioners pr ON pr.id = n.practitioner_id JOIN fam fr ON fr.id = pr.clinic_id
WHERE fr.root <> fn.root"""),
    ("N2 calendar notes: created or modified by another customer's user", """
SELECT COUNT(*) FROM calendar_notes n JOIN fam fn ON fn.id = n.clinic_id
LEFT JOIN users u1 ON u1.id = n.created_by_id LEFT JOIN fam f1 ON f1.id = u1.clinic_id
LEFT JOIN users u2 ON u2.id = n.modified_by_id LEFT JOIN fam f2 ON f2.id = u2.clinic_id
WHERE f1.root <> fn.root OR f2.root <> fn.root"""),
    ("I1 invoices: patient of another customer", """
SELECT COUNT(*) FROM invoices i JOIN fam fi ON fi.id = i.clinic_id
JOIN patients p ON p.id = i.patient_id JOIN fam fp ON fp.id = p.clinic_id WHERE fp.root <> fi.root"""),
    ("I2 invoices: appointment of another customer", """
SELECT COUNT(*) FROM invoices i JOIN fam fi ON fi.id = i.clinic_id
JOIN appointments a ON a.id = i.appointment_id JOIN fam fa ON fa.id = a.clinic_id WHERE fa.root <> fi.root"""),
    ("I3 invoices: case of another customer", """
SELECT COUNT(*) FROM invoices i JOIN fam fi ON fi.id = i.clinic_id
JOIN patient_cases pc ON pc.id = i.patient_case_id JOIN patients p ON p.id = pc.patient_id
JOIN fam fp ON fp.id = p.clinic_id WHERE fp.root <> fi.root"""),
    ("I4 invoices: created or modified by another customer's user", """
SELECT COUNT(*) FROM invoices i JOIN fam fi ON fi.id = i.clinic_id
LEFT JOIN users u1 ON u1.id = i.created_by_id LEFT JOIN fam f1 ON f1.id = u1.clinic_id
LEFT JOIN users u2 ON u2.id = i.modified_by_id LEFT JOIN fam f2 ON f2.id = u2.clinic_id
WHERE f1.root <> fi.root OR f2.root <> fi.root"""),
    ("I5 invoices: appointment of a different patient", """
SELECT COUNT(*) FROM invoices i JOIN appointments a ON a.id = i.appointment_id
WHERE a.patient_id <> i.patient_id"""),
    ("I6 invoice versions: appointment or author of another customer", """
SELECT COUNT(*) FROM invoice_versions v JOIN invoices i ON i.id = v.invoice_id JOIN fam fi ON fi.id = i.clinic_id
LEFT JOIN appointments a ON a.id = v.appointment_id LEFT JOIN fam fa ON fa.id = a.clinic_id
LEFT JOIN users u ON u.id = v.created_by_id LEFT JOIN fam fu ON fu.id = u.clinic_id
WHERE fa.root <> fi.root OR fu.root <> fi.root"""),
    ("I7 payments: received by another customer's user", """
SELECT COUNT(*) FROM payments y JOIN invoices i ON i.id = y.invoice_id JOIN fam fi ON fi.id = i.clinic_id
JOIN users u ON u.id = y.received_by_id JOIN fam fu ON fu.id = u.clinic_id WHERE fu.root <> fi.root"""),
    ("I8 ageing debt entries: patient, author or payer of another customer", """
SELECT COUNT(*) FROM ageing_debt_entries d JOIN fam fd ON fd.id = d.clinic_id
LEFT JOIN patients p ON p.id = d.patient_id LEFT JOIN fam fp ON fp.id = p.clinic_id
LEFT JOIN users u1 ON u1.id = d.created_by_id LEFT JOIN fam f1 ON f1.id = u1.clinic_id
LEFT JOIN users u2 ON u2.id = d.paid_by_id LEFT JOIN fam f2 ON f2.id = u2.clinic_id
WHERE fp.root <> fd.root OR f1.root <> fd.root OR f2.root <> fd.root"""),
    ("L1 letters: patient, case, appointment or practitioner of another customer", """
SELECT COUNT(*) FROM letters l JOIN fam fl ON fl.id = l.clinic_id
LEFT JOIN patients p ON p.id = l.patient_id LEFT JOIN fam fp ON fp.id = p.clinic_id
LEFT JOIN patient_cases pc ON pc.id = l.patient_case_id LEFT JOIN patients cp ON cp.id = pc.patient_id
LEFT JOIN fam fc ON fc.id = cp.clinic_id
LEFT JOIN appointments a ON a.id = l.appointment_id LEFT JOIN fam fa ON fa.id = a.clinic_id
LEFT JOIN practitioners pr ON pr.id = l.practitioner_id LEFT JOIN fam fr ON fr.id = pr.clinic_id
WHERE fp.root <> fl.root OR fc.root <> fl.root OR fa.root <> fl.root OR fr.root <> fl.root"""),
    ("L2 case documents: patient, case or uploader of another customer", """
SELECT COUNT(*) FROM case_documents d JOIN fam fd ON fd.id = d.clinic_id
LEFT JOIN patients p ON p.id = d.patient_id LEFT JOIN fam fp ON fp.id = p.clinic_id
LEFT JOIN patient_cases pc ON pc.id = d.patient_case_id LEFT JOIN patients cp ON cp.id = pc.patient_id
LEFT JOIN fam fc ON fc.id = cp.clinic_id
LEFT JOIN users u ON u.id = d.uploaded_by_id LEFT JOIN fam fu ON fu.id = u.clinic_id
WHERE fp.root <> fd.root OR fc.root <> fd.root OR fu.root <> fd.root"""),
    ("L3 case documents: case belongs to a different patient", """
SELECT COUNT(*) FROM case_documents d JOIN patient_cases pc ON pc.id = d.patient_case_id
WHERE pc.patient_id <> d.patient_id"""),
    ("CN1 clinical notes: patient, appointment, practitioner, case or author of another customer", """
SELECT COUNT(*) FROM clinical_notes_v2 n JOIN fam fn ON fn.id = n.clinic_id
LEFT JOIN patients p ON p.id = n.patient_id LEFT JOIN fam fp ON fp.id = p.clinic_id
LEFT JOIN appointments a ON a.id = n.appointment_id LEFT JOIN fam fa ON fa.id = a.clinic_id
LEFT JOIN practitioners pr ON pr.id = n.practitioner_id LEFT JOIN fam fr ON fr.id = pr.clinic_id
LEFT JOIN patient_cases pc ON pc.id = n.patient_case_id LEFT JOIN patients cp ON cp.id = pc.patient_id
LEFT JOIN fam fc ON fc.id = cp.clinic_id
LEFT JOIN users u ON u.id = n.created_by_id LEFT JOIN fam fu ON fu.id = u.clinic_id
WHERE fp.root <> fn.root OR fa.root <> fn.root OR fr.root <> fn.root OR fc.root <> fn.root OR fu.root <> fn.root"""),
    ("CN2 legacy clinical notes: patient, appointment or practitioner of another customer", """
SELECT COUNT(*) FROM clinical_notes n JOIN fam fn ON fn.id = n.clinic_id
LEFT JOIN patients p ON p.id = n.patient_id LEFT JOIN fam fp ON fp.id = p.clinic_id
LEFT JOIN appointments a ON a.id = n.appointment_id LEFT JOIN fam fa ON fa.id = a.clinic_id
LEFT JOIN practitioners pr ON pr.id = n.practitioner_id LEFT JOIN fam fr ON fr.id = pr.clinic_id
WHERE fp.root <> fn.root OR fa.root <> fn.root OR fr.root <> fn.root"""),
    ("CN3 attachments: uploaded by another customer's user than the patient's", """
SELECT COUNT(*) FROM clinical_attachments t JOIN patients p ON p.id = t.patient_id
JOIN fam fp ON fp.id = p.clinic_id JOIN users u ON u.id = t.uploaded_by_id
JOIN fam fu ON fu.id = u.clinic_id WHERE fu.root <> fp.root"""),
    ("U1 users: extra Diary branch in another customer", """
SELECT COUNT(*) FROM users_extra_diary_branches e JOIN users u ON u.id = e.user_id
JOIN fam fu ON fu.id = u.clinic_id JOIN fam fb ON fb.id = e.clinic_id WHERE fb.root <> fu.root"""),
    ("U2 users: branch access in another customer", """
SELECT COUNT(*) FROM user_branch_access x JOIN users u ON u.id = x.user_id
JOIN fam fu ON fu.id = u.clinic_id JOIN fam fb ON fb.id = x.branch_id WHERE fb.root <> fu.root"""),
]

with transaction.atomic():
    with connection.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        print("R-30 preflight: counts only, read-only transaction")
        for label, sql in CHECKS:
            cur.execute(FAM + sql)
            print(f"{label}: {cur.fetchone()[0]}")
    transaction.set_rollback(True)
print("Done. Nothing was written.")
PY
```

**What the counts mean:** "customer" is a main clinic and all its branches. A clinic's customer is found by following `parent_clinic` to the top, so inactive and deleted branches count too. A row is counted when one of its links points into a different customer from the row's own clinic.

| Lines | What a non-zero count means | Related path |
|---|---|---|
| D1 to D7 | Appointments linked to another customer's patient, practitioner, case, service, location or user, or to a case of another patient | SEC-27 (fixed by S1); D3 and D7 also catch SEC-35's appointment write |
| P1, C1 | Patients with a home branch in another customer; cases with another customer's practitioner | SEC-27 (S1) |
| B1 to B3, N1, N2 | Diary blocks and calendar notes linked to another customer | SEC-27 (S1) |
| U1, U2 | Users whose extra Diary branch or branch access points into another customer | Configuration; RBAC itself cannot cause this (S1 test) |
| I1 to I8 | Invoices, invoice versions, payments and debt entries linked to another customer | SEC-33 (open) |
| L1 to L3 | Letters and case documents linked to another customer; case documents whose case belongs to another patient | SEC-34 (open) |
| CN1 to CN3 | Template clinical notes, legacy notes and attachments linked to another customer | SEC-35 (open); CN2 and CN3 relate to R-27 / SEC-24 |

**Action for each result:**
- **All 30 are 0:** no cross-customer row exists in the paths checked. S1 can deploy as far as existing data is concerned. Record the date, time (12-hour) and the 30 lines in the release note.
- **Any of D, P, C, B, N or U is not 0:** do not deploy S1 yet. Editing such a row after S1 would fail, because the edit re-sends the foreign reference. Report the label and count to the privacy contact first; they decide whether it is a breach. Then plan, separately and with approval, an investigation that lists the affected row ids (no patient data). Cleanup is a separate, approved task. Nothing is deleted or edited from this check.
- **Any of I, L or CN is not 0:** S1 doesn't touch these tables, so S1 can still deploy. But someone may have exploited SEC-33 to SEC-35 (or SEC-24), so report the label and count to the privacy contact the same day. Ship the matching fix batch (§14.6) before any cleanup.
- **An error instead of a number:** stop. A table or column differs from the code that was reviewed (for example, an older deploy). Report the label and don't retry with edits.

**What the check cannot see:**
- Patient records and cases that one customer registered inside another (C-W6, C-W8). Patients and cases have no "created by" field, so nothing links them to the other customer.
- Line items added to another customer's invoice (ITEM-1, ITEM-2). Invoice items record no user.
- Data that was only read, or emailed (INV-5, INV-6, LET-2, the response leaks).
- Users with no clinic, such as platform staff. Their writes are not counted.

**Possible innocent causes:**
- A user later moved to another customer (D6, B2, N2, I4, I6, I7, I8, CN1, CN3).
- A patient or clinic moved by support.

The privacy contact should know about these before deciding.

### 14.2 Invoice findings (SEC-33, Critical)

**Code path** (`apps/billing`):
- **Serializers.** `InvoiceSerializer` (`serializers.py` lines 25 to 145) and `InvoiceCreateSerializer` (147 to 175) declare `clinic`, `patient` and `appointment` (and `patient_case`, through `fields='__all__'`) with `objects.all()`. Nothing limits them to the caller's customer.
  - `PaymentSerializer` and `InvoiceItemSerializer` (`__all__`) accept any `invoice`.
  - `AgeingDebtEntrySerializer` (`__all__`) accepts any `clinic` and `patient`.
- **`InvoiceViewSet`.** The list and detail queryset is limited to the caller's family (`views.py` lines 87 to 105), so a foreign invoice id answers 404 on retrieve, `PATCH` and the detail actions. This holds.
  - `perform_create` forces `clinic=user.clinic` but keeps any patient and appointment.
  - `perform_update` writes `account_notes` onto `instance.patient`. After a `PATCH` that changes `patient`, that is another customer's patient.
- **`create_from_appointment`** (lines 197 to 383):
  - takes any appointment and `clinic = data.get('clinic') or user.clinic`;
  - writes the patient's `account_notes`;
  - sets the case's `package_invoice` for package cases;
  - creates invoice versions.
- **`patient_outstanding`** (lines 167 to 194) reads any `patient_id`.
- **`PaymentViewSet` and `InvoiceItemViewSet`.** Their querysets are scoped, so foreign rows answer 404 on detail. But create, and changing `invoice` on update, are not.
  - The payment's `perform_create` makes an invoice version.
  - The invoice `post_save` signal syncs a PACKAGE case's `amount_paid`.
- **`AgeingDebtEntryViewSet`.** `perform_create` sets `clinic=user.clinic` but accepts any patient. There is no `perform_update`, so `PATCH` may change `clinic`.
- **Bulk invoicing** (`bulk_invoice_service._resolve_target_ids`) is scoped. This holds (Code-inspected).
- **`send_email`** acts on a scoped invoice and needs an explicit `to_email` (Code-inspected; no cross-customer path found).

**Can an authenticated user create or change invoice records of another customer?** Yes. It was reproduced (§14.4): an Owner of customer Y wrote invoices, payments, line items and debt entries tied to customer X, and moved records into X. Any signed-in role that reaches these endpoints is likely affected the same way. Only Owner was reproduced; other roles are **Requires test** (and see SEC-29 for billing permissions).

### 14.3 Letters, case documents and template clinical notes

**Letters (SEC-34, High):**
- **The `LetterSerializer` writable fields** (`patient`, `patient_case`, `appointment`, `practitioner`, `template`) use `objects.all()`. `LetterViewSet.get_queryset` is `clinic=user.clinic`, so foreign letters answer 404. **Confirmed gap:** a `PATCH` on one's own letter can point it at another customer's patient, case, appointment and practitioner (LET-1). `send_email` then defaults the recipient to that patient's email and sends the PDF to them (LET-2). `perform_update` also regenerates the PDF.
- **`generate`** looks up the template (own clinic), patient, case and appointment within the caller's family, and refuses another customer's patient (LET-4 holds). **Confirmed gap:** it then creates the synced `CaseDocument` with the raw request `patient_case_id`, not the scoped case (`views.py` line 291), so the document links to any case id, including another customer's (LET-3). The same line also allows a case of a different patient in the caller's own family.
- **Existing protections (Code-inspected):** `preview` uses the same scoped lookups. `sign`, `send_email` and `replicate` use `get_object()` (own clinic).
- **Requires test:** `template` on `PATCH` (another clinic's letter template); `layout` fields.

**Case documents (no gap found):** `CaseDocumentSerializer.validate` checks that the patient belongs to the caller's main clinic and that the case belongs to the patient. `create` sets the clinic and uploader. Four write attempts were refused with 400 (DOC-1 to DOC-4). `get_queryset` is `clinic=user.clinic`. Only the letter path above (LET-3) creates case documents that bypass this validation.

**Template clinical notes, `clinical_notes_v2` (SEC-35, Critical):**
- **`ClinicalNoteSerializer`** (`clinical_templates/serializers.py` from line 70) accepts `patient`, `practitioner`, `appointment`, `clinic`, `template` and `patient_case` with no customer limit.
  - `validate` (line 178) fills the clinic, practitioner and patient from the appointment.
  - If the appointment has no case and one is given, it **saves the appointment** with that case (line 210). This happens during validation, before any other check passes. There is no `ATOMIC_REQUESTS`, so the change is not undone if a later step fails.
  - `create` (line 318) and `update` (line 396) have no scope check.
- **Confirmed gaps:**
  - a note created on another customer's appointment is stored in that customer's clinic, and their Owner sees it (NOTE-1);
  - the `post_save` signal `complete_appointment_on_note_save` then marks their scheduled appointment COMPLETED (reproduced);
  - another customer's appointment can be linked to the caller's case (NOTE-2);
  - one's own note can be moved to another customer's patient and clinic (NOTE-3).
- **Existing protections:**
  - the viewset queryset is limited by branch and family, so foreign note ids answer 404 on detail;
  - the archived list and `restore` are limited to the caller's scope by R-29 (tests pass, §11 S1 outcome);
  - `archive`, `email_note`, `sign` and the history actions use `get_object()` (Code-inspected).
- **Requires test:** `template` set to another clinic's template (it may expose that template's structure through the note).

### 14.4 Reproduction results (scratch, synthetic, Owner of customer Y against customer X)

| Check | Request | Status | Effect | Verdict |
|---|---|---|---|---|
| INV-1 | `POST /api/invoices/` with X's patient and appointment | 201 | Invoice saved in Y for X's patient; the response contained X's patient name and X's other invoice number (outstanding balances) | Gap |
| INV-2 | `PATCH` own invoice `clinic` = X | 200 | Invoice moved into X; X's Owner can open it | Gap |
| INV-3 | `PATCH` own invoice `patient` = X's patient, with `account_notes` | 200 | Re-pointed; **X's patient's account notes overwritten** | Gap |
| INV-4 | `POST /api/invoices/create-from-appointment/` with X's appointment and `clinic` = X | 201 | Invoice created in X's clinic for X's appointment; X's patient's account notes overwritten | Gap |
| INV-5 | Same, for an X appointment that already has an invoice | 400 | The error message names X's invoice number | Gap (disclosure) |
| INV-6 | `GET /api/invoices/patient-outstanding/?patient_id=<X>` | 200 | X's outstanding invoice numbers returned | Gap (read) |
| PAY-1 | `POST /api/payments/` on X's invoice | 201 | Payment saved; X's invoice `amount_paid` changed; a version snapshot added | Gap |
| ITEM-1 | `POST /api/invoice-items/` on X's invoice | 201 | Line added to X's invoice | Gap |
| ITEM-2 | `PATCH` own line item `invoice` = X's invoice | 200 | Line moved onto X's invoice | Gap |
| DEBT-1 | `POST /api/ageing-debt-entries/` with X's patient | 201 | Debt entry saved in Y for X's patient; X's patient name in the response | Gap |
| DEBT-2 | `PATCH` that entry `clinic` = X | 200 | Entry moved into X | Gap |
| LET-1 | `PATCH /api/letters/letters/<own>/` with X's patient, case, appointment, practitioner | 200 | All four re-pointed; X's patient name in the response | Gap |
| LET-2 | `POST …/send_email/` on that letter, default recipient | 200 | Email (in-memory backend) addressed to X's patient | Gap |
| LET-3 | `POST /api/letters/letters/generate/` for own patient with X's `patient_case_id` | 201 | Case document linked to X's case | Gap |
| LET-4 | `generate` for X's patient | 404 | Refused | Holds |
| DOC-1, DOC-3 | `POST`, `PATCH` case document with X's patient | 400 | "You do not have permission to attach documents to this patient." | Holds |
| DOC-2, DOC-4 | Own patient with X's case | 400 | "The selected case does not belong to this patient." | Holds |
| NOTE-1 | `POST /api/clinical-templates/notes/` on X's scheduled appointment | 201 | Note stored in X's clinic and visible to X's Owner; X's appointment set to COMPLETED | Gap |
| NOTE-2 | Note for own patient on X's appointment that has no case, with own case | 201 | X's appointment now linked to Y's case (written during validation) | Gap |
| NOTE-3 | `PATCH` own note `patient` and `clinic` = X | 200 | Moved to X's patient and clinic | Gap |

17 gaps, 6 protections that hold. The harness, data and database were throwaway. No real data, production system or external service was touched.

### 14.5 Newly identified risks

| Id | Finding | Severity | Evidence |
|---|---|---|---|
| SEC-33 | Billing writes and reads across customers: invoices (create, `PATCH` of `clinic` and `patient`, invoice from appointment), the overwrite of another customer's patient `account_notes`, payments, line items, ageing debt entries; `patient-outstanding` and the response's outstanding balances read another customer's invoices; the "already has invoice" error discloses invoice numbers | Critical | Reproduced (scratch) |
| SEC-34 | Letters: a `PATCH` re-points a letter to another customer's patient, case, appointment and practitioner, and the default email then goes to that patient. `generate` links the synced case document to any case id | High | Reproduced (scratch) |
| SEC-35 | Template clinical notes: create and update accept another customer's appointment, patient and clinic. The note lands in their records and completes their appointment. Validation writes the appointment's case before checks finish | Critical | Reproduced (scratch) |

All three predate S1 and are not caused by it. S1's helpers (`user_customer_clinics`, `limit_related_fields`) are the intended fix pattern.

### 14.6 Recommended remediation batches (Proposed; each needs separate approval)

**Update (2026-12-08):** S5 and S6 were approved and implemented (§14.8), with one addition from the sweep: `create-version`. S7 is still Proposed.

Each batch uses S1's approach:
- limit related fields to `user_customer_clinics(user)`, inactive branches included;
- refuse out-of-scope ids as unknown;
- validate before any write.

Owner access to the whole family is unchanged. RBAC, branch rules (S3) and R-26 are not touched, and there are no migrations.

1. **S5: Billing (SEC-33), P0.**
   - Scope `clinic`, `patient`, `appointment` and `patient_case` in `InvoiceSerializer` and `InvoiceCreateSerializer`.
   - In `create_from_appointment`, check the appointment and clinic before the existing-invoice check, so the error can't disclose another customer's invoice.
   - Scope `invoice` in `PaymentSerializer` and `InvoiceItemSerializer`, on create and update.
   - Scope `clinic` and `patient` in `AgeingDebtEntrySerializer`; make `clinic` read-only or scoped on update.
   - Scope `patient_outstanding` and the serializer's outstanding-balance field.
   - Tests: INV-1 to DEBT-2 refused; Owner invoicing across own branches, package master invoices, bulk invoicing and payments unchanged.
2. **S6: Template clinical notes (SEC-35), P0.**
   - Scope `patient`, `appointment`, `practitioner`, `clinic`, `patient_case` and `template` in `ClinicalNoteSerializer`.
   - Require the case to belong to the patient.
   - Move the appointment-case link out of `validate`, into `create` after all checks, inside a transaction.
   - Tests: NOTE-1 to NOTE-3 refused, the foreign appointment unchanged (status and case); an Owner writing notes at any own branch unchanged; R-29 tests still pass.
3. **S7: Letters (SEC-34), P1.**
   - Scope the `LetterSerializer` related fields.
   - In `generate`, store the scoped `patient_case` and require it to belong to the patient.
   - Tests: LET-1 to LET-3 refused, LET-4 still 404, and own-family letters, generation and email unchanged.

**Recommended order:**
- Run the §14.1 check.
- Deploy S1 if D, P, C, B, N and U are 0. S1 closes eight paths, and holding it back does not protect billing or notes.
- Then build S5 and S6 together as the next P0 release, and S7 after them.

S2 to S4 keep their places.

### 14.7 Production deployment blockers

**For deploying S1:**
1. The §14.1 check must be run on production by the owner. Any non-zero D, P, C, B, N or U count blocks the deploy until the privacy contact has decided (§14.1, Action).
2. S1 is committed locally by the owner as `9a1afa0` (2026-12-08, 7:58 AM; the six backend files and the two test files), not pushed or deployed. Push it, then deploy the backend to Render (elpisoft/PMS). It has no migration and no frontend change.
3. After the deploy, re-run C-W1 to C-W8 against production. Claude did not do this: production writes need the owner's approval and a test customer of their own.

**Not blockers for S1, but blockers before R-30 can be called complete:**
4. SEC-33 and SEC-35 (Critical) stay open until S5 and S6 ship.
5. SEC-34 (High) stays open until S7. **Update (2026-12-08):** fixed locally by S7 ([§14.12](#1412-s7-letters-outcome-2026-12-08)); open until deployed and verified.
6. S2 (SEC-30 to SEC-32) is still open. Superseded (2026-12-08): fixed locally by S2 ([§14.13](#1413-s2-outcome-2026-12-08)); open until deployed and verified.
7. Any non-zero I, L or CN count needs the privacy contact's decision, whatever the deploy timing.

**Unchanged by this review:**
- R-27 and R-29 protections (their tests pass with S1);
- R-29's production verification, still outstanding;
- R-26, still deferred.

**Update (2026-12-08):** S5 and S6 are implemented and tested locally ([§14.8](#148-s5-and-s6-outcome-2026-12-08)), so blocker 4 is now a deployment and production-verification item. Superseded (2026-12-08): "SEC-33 and SEC-35 (Critical) stay open until S5 and S6 ship" means "until S5 and S6 are deployed and verified".

### 14.8 S5 and S6 outcome (2026-12-08)

**Status:** Implemented in the working tree and tested locally on test databases with synthetic data. **Not committed, deployed or verified in production.** S7 (letters, SEC-34), S2, S3 and S4 were not started.

**Approach:** the same as S1, reusing `apps/common/clinic_scope.py`:
- Every related id a billing or template-note write refers to must belong to the caller's **customer**. That is `user_customer_clinics`: the main clinic and every branch, inactive ones included.
- An out-of-scope id fails field validation as "Invalid pk … object does not exist", the same as an unknown id. Validation runs before any write, so a refused request saves nothing and sends nothing.
- Owners keep their whole customer. RBAC, branch rules (S3) and feature permissions (S4) are unchanged.
- There is no migration and no frontend change.

**What changed:**
- **`apps/common/clinic_scope.py`.** New helpers only; the R-27 and R-30 functions are unchanged:
  - `customer_appointments`, `customer_invoices`, `customer_invoice_batches`;
  - `customer_clinical_templates` (the customer's templates plus the shared system templates);
  - `clinic_customer_clinics(clinic)`, the customer of a stored record, for code without a request user.
- **`apps/billing/serializers.py`** (S5):
  - `InvoiceSerializer` scopes `clinic`, `patient`, `appointment`, `patient_case`, `bulk_batch`, `created_by` and `modified_by`.
  - `InvoiceCreateSerializer` scopes `appointment`, `patient` and `clinic`.
  - `PaymentSerializer` scopes `invoice` and `received_by`; `InvoiceItemSerializer` scopes `invoice`.
  - `AgeingDebtEntrySerializer` and the unused `AgeingDebtEntryCreateSerializer` scope `clinic`, `patient`, `created_by` and `paid_by`.
  - The appointment and case must belong to the invoice's patient. This is checked only when the request sends one of the three fields, so editing other fields of an older row still works.
  - "Appointment already has invoice …" names the number only when that invoice is the caller's own. Another customer's id fails earlier, in the field, so it is never named.
  - The outstanding-balance fields stay inside the invoice's own customer.
- **`apps/billing/views.py`** (S5):
  - `create-from-appointment` passes the request to its serializer, and only the caller's own invoices count as "existing".
  - `patient-outstanding` answers 404 for another customer's patient and for a malformed id (that was a 500 before), and lists only the caller's customer's invoices.
  - **Sweep finding:** `create-version` looked the invoice up with no scope (`Invoice.objects…get(pk=pk)`). Any signed-in user could version another customer's invoice, replace its lines and overwrite that patient's account notes. It now resolves the invoice through the scoped queryset first (404).
  - Invoice create and update, payment create and line-item update are each wrapped in one transaction.
  - The printed invoice's "next appointment" and "previous outstanding" stay inside the invoice's customer.
- **`apps/clinical_templates/serializers.py`** (S6):
  - `ClinicalNoteSerializer` scopes `patient`, `practitioner`, `appointment`, `clinic`, `patient_case` and `template`.
  - The appointment must belong to the note's patient (checked when either field is sent).
  - A case given for an appointment that has none must belong to that appointment's patient.
  - **`validate()` no longer writes.** The appointment's case link is stored, then written in `create()` / `update()` inside the note's transaction, after every check. That transaction also covers the note, its version and its audit line.
  - Nothing else in the note flow changed: the auto-filled clinic, practitioner, patient and date; the case override when the appointment already has a case; the save signal that completes the appointment.
- **New tests:**
  - `apps/billing/test_s5_billing_cross_customer.py`: 35 tests;
  - `apps/clinical_templates/test_s6_note_cross_customer.py`: 18 tests.

**The reproduced exploits (Owner Y against customer X):**

| Check | Before (§14.4) | After S5 / S6 |
|---|---|---|
| INV-1 invoice for X's patient and appointment | 201; X's name and another X invoice number in the response | 400 (`patient`, `appointment`); no invoice; nothing of X in the response |
| INV-2 move own invoice into X | 200 | 400 (`clinic`); unchanged; X's Owner gets 404 |
| INV-3 re-point own invoice to X's patient, with account notes | 200; X's notes overwritten | 400 (`patient`); invoice and both patients' notes unchanged |
| INV-4 invoice from X's appointment in X's clinic | 201; X's notes overwritten | 400 (`appointment`, `clinic`); nothing created |
| INV-5 X's already-invoiced appointment | 400 naming X's invoice number | 400 (`appointment`, unknown id); no number |
| INV-6 `patient-outstanding` for X's patient | 200 with X's invoices | 404 |
| PAY-1 payment on X's invoice | 201; X's paid amount changed; version added | 400 (`invoice`); no payment; X's paid amount and versions unchanged |
| ITEM-1, ITEM-2 line on, or moved onto, X's invoice | 201, 200 | 400 (`invoice`); unchanged |
| DEBT-1, DEBT-2 debt entry for X's patient, moved into X | 201, 200 | 400 (`patient`, `clinic`); nothing saved or moved |
| `create-version` on X's invoice (sweep) | not tested before | 404; X's invoice, lines and notes unchanged |
| NOTE-1 note on X's scheduled appointment | 201; note in X's records; X's appointment COMPLETED | 400 (`patient`, `appointment`); no note; X's appointment still SCHEDULED; no occupancy broadcast |
| NOTE-2 own case linked to X's appointment | 201; X's appointment got Y's case | 400 (`appointment`); X's appointment has no case |
| NOTE-3 move own note to X (each of `patient`, `clinic`, `appointment`, `practitioner`, `patient_case`, `template`) | 200 | 400 on each field; note unchanged |

The scratch harness from §14.4 was re-run on the working tree:
- every invoice, payment, line, debt and note check holds, with nothing saved;
- LET-1 to LET-3 still succeed. That is expected: letters are S7.

**Other checks in the new tests** (all pass after S5 and S6):
- **Foreign ids alone.** Each foreign id alone inside an otherwise valid request (create; `PATCH` and `PUT`) is refused:
  - invoices: `patient`, `appointment`, `clinic`, `patient_case`, `created_by`, `modified_by`;
  - invoice-from-appointment: `appointment`, `patient`, `clinic`;
  - payments: `invoice`, `received_by`;
  - debt entries: `created_by`, `paid_by`;
  - notes: `patient`, `appointment`, `practitioner`, `clinic`, `patient_case`, `template`.
- **Foreign record ids answer 404:**
  - an invoice's detail, edit, delete, `mark-paid`, `update-status`, `add-item`, `send-email` and `versions`;
  - payments, lines and debt entries, plus the debt actions;
  - a note's detail, `PATCH`, `PUT`, delete, `archive`, `autosave` and `email_note`.
- **Mixed records inside one customer are refused:** an appointment or case of another patient, on invoices and on notes. A case of another patient is never linked to the appointment.
- **Validation writes nothing.** A note edit that fails validation after the case check (a finalized note set back to draft) leaves the appointment without a case, still SCHEDULED, with no broadcast. Before S6 the case was already saved at that point.
- **Rollback.** A failure after the first write leaves nothing behind:
  - payment: no payment, paid amount unchanged;
  - invoice create: no invoice, no lines;
  - invoice edit: invoice unchanged;
  - note: no note, no case link, appointment still SCHEDULED.
- **Outstanding balances:** only the caller's customer's invoices are listed, even for a patient that another customer billed before S5. Unknown or malformed ids answer 404.
- **Other roles:** Staff, Branch Manager and Practitioner of Y get the same refusals.

**Access kept** (tests pass before and after):
- **Owner X:**
  - invoices for branch patients, moving an invoice between own clinics, and writing own account notes;
  - invoice-from-appointment at a branch; asking again still names the caller's own invoice;
  - payments, lines, a new version, and debt entries moved between branches;
  - notes at a branch, which complete the appointment;
  - a note that links a case to an appointment without one;
  - "assign to case", content edits, and re-selecting another appointment of the same patient;
  - system templates.
- **Staff and Branch Manager of X1:** invoice-from-appointment and payments.
- **Practitioner, Staff and Branch Manager of X1:** notes.
- **Deactivated branch:** its patients can still be billed and get notes.
- **Older rows:** editing other fields of an older mismatched invoice or note still works.

**Run against the old code:** the two new test files were run on an unmodified export of `HEAD` (`9a1afa0`, which includes S1).
- Billing: 27 of 35 tests failed (89 failing checks, 1 error: the malformed id's 500).
- Notes: 10 of 18 tests failed (33 failing checks).
- The 16 allowed-behaviour tests passed on both the old and the new code.

**Suites after S5 and S6** (one app per command; commands in the CHANGELOG entry): `apps.billing` 62 OK (S5's 35 included), `apps.clinical_templates` 71 OK (S6's 18 and R-29's tests included), `apps.appointments` 57 OK (R-30 Diary), `apps.patients` 161 OK (R-30 clients), `apps.records` 35 OK (R-27), `apps.letters` 27 OK, `apps.accounts` 183 OK, `apps.common` 35 OK, `apps.gateway` 49 OK. `apps.reports` and `apps.clinics` ran 0 tests (none exist there). `check`: no issues. `makemigrations --check --dry-run`: exit 0, "No changes detected". No test database was left behind.

**Not done (needs separate approval):**
- S7 letters (SEC-34; LET-1 to LET-3 still reproduce); **Superseded (2026-12-08):** done, [§14.12](#1412-s7-letters-outcome-2026-12-08);
- S2 to S4;
- ~~the `ClinicalTemplateSerializer` writable `clinic_branch` and `parent_template` (unscoped; noticed, not tested)~~ **Superseded (2026-12-08):** scoped and tested in the follow-up, [§14.9](#149-s5-and-s6-final-hardening-2026-12-08);
- deploying or verifying S1, S5 or S6 in production;
- any cleanup of existing cross-customer rows. The §14.1 check covers billing (I1 to I8) and notes (CN1).

**Known limitations:**
- ~~The occupancy socket broadcast from the note's save signal is sent inside the transaction. A database failure after that point would roll the rows back but not the broadcast. Validation failures happen before it, so no refused request sends one.~~ **Superseded (2026-12-08):** the broadcast is now sent after commit ([§14.9](#149-s5-and-s6-final-hardening-2026-12-08)).
- ~~`PaymentViewSet` update and `InvoiceItemViewSet` update recalculate only the invoice the row ends up on, not the one it left. This is unchanged and limited to the caller's own invoices.~~ **Superseded (2026-12-08):** both invoices are now recalculated in one transaction ([§14.9](#149-s5-and-s6-final-hardening-2026-12-08)).
- **Pre-existing, unrelated:** `POST /api/invoices/` with `inline_items` fails with a 500 (`Invoice()` receives `inline_items`). Found while testing; not fixed here. Root cause reproduced in [§14.9](#149-s5-and-s6-final-hardening-2026-12-08); still not fixed.

### 14.9 S5 and S6 final hardening (2026-12-08)

**Status:** Implemented in the working tree and tested locally on test databases with synthetic data. **Not committed, deployed or verified in production.** S7, S2, S3, S4 and performance work were not started. No migration, no frontend change. `.claude/settings.json` was not touched.

**A. Note-template relationships (`ClinicalTemplateSerializer`).**
- **Confirmed gap.** `clinic_branch` and `parent_template` were writable and unscoped. Any signed-in user of customer Y could do both of the following:
  - Create a template naming one of X's branches (the response then showed that branch's name in `clinic_branch_name`).
  - Name X's private template, or a shared system template, as the parent. A child under another template changes that template's `is_latest_version`, for X or for every clinic.
- **Second gap.** A template could be made its own parent, or the child of its own later version (a cycle).
- **Fix:**
  - `clinic_branch` is limited to `user_customer_clinics` (inactive branches included).
  - `parent_template` is limited to the new `customer_private_clinical_templates`: the customer's own templates, no system templates.
  - `validate_parent_template` refuses self-parenting and cycles.
- **Unchanged:**
  - System templates stay visible to every clinic and read-only.
  - `create_version` stays Owner only.
  - The frontend sends `clinic_branch` and never `parent_template`.
- **Tests (`apps/clinical_templates/test_s6_followup_templates_broadcast.py`):**
  - Owner Y create, and Owner Y `PATCH` and `PUT`, with X's branch, X's template or the system template as parent: 400 on the field, and no row created or changed.
  - Self-parent and cycle: 400.
  - Staff, Branch Manager and Practitioner of Y: refused the same way.
  - X's template ids: 404. The system template: 403 on edit.
  - Allowed:
    - Owner X creates with an own branch (also an inactive one) and an own parent.
    - Staff of X creates for an own branch.
    - `create_version` works; system templates are listed and readable.
    - X's `is_latest_version` is unchanged after every refused attempt.

**B. Occupancy broadcast timing.**
- The appointment `post_save` handler (`apps/appointments/signals.py`) now queues the socket push with `transaction.on_commit`.
  - In autocommit (most appointment saves) it runs at once, as before.
  - Inside the note transaction (a note that completes the appointment) it runs only after commit.
  - Callbacks from a rolled-back transaction or savepoint are discarded.
- **Tests (`captureOnCommitCallbacks`):**
  - A saved note sends nothing before commit and exactly one broadcast after it, for the completed appointment.
  - A failure after the note is written (synthetic error in the version write) answers 500. No callback is queued, nothing is broadcast, and the appointment stays SCHEDULED with no case.
  - A refused note (another customer's appointment; a mismatched appointment) queues nothing.
  - A note edit that links a case still works and bumps the version.
  - A plain appointment status change still broadcasts once.
  - R-29 archive and restore tests pass unchanged (in `apps.clinical_templates`, below).

**C. Invoice recalculation when a payment or line item moves.**
- **Before:**
  - `Payment.save()` recalculated only the invoice a payment ended up on. A payment moved from A to B left A showing it as paid.
  - `InvoiceItemViewSet.perform_update` recalculated only the new invoice, so A kept the moved line in its total.
  - A line created through `/api/invoice-items/` did not update its invoice's total.
- **Now:**
  - The original invoice id is captured before the save. Both invoices are recalculated in one `transaction.atomic()`.
  - Line-item create and delete, and payment delete (with its version snapshot), are atomic too.
- **Tests (`apps/billing/test_s5_followup_recalculation.py`):**
  - Payment A→B: A's paid amount 400→0 and balance 600→1000; B gains 400.
  - Line A→B: A's total 1000→0; B's total 500→1500.
  - Amount and price changes on the same invoice.
  - Failures, each injected for the original invoice only, answer 500 and leave the row and both invoices exactly as before:
    - the original invoice's recalculation on a payment move;
    - its total update on a line move;
    - the version snapshot on payment create and delete;
    - the total update on line create and delete.
  - Moving a payment to another customer's invoice: 400.
- **Remaining behaviour, unchanged.** When an invoice's paid amount drops to 0 (a payment moved away or deleted), `Invoice.save()` keeps its PAID or PARTIALLY_PAID status. It changes status only when something is paid. The balance is correct. This is pre-existing (payment delete behaves the same) and was not changed here. **Superseded (2026-12-08):** fixed, see [§14.11](#1411-invoice-payment-status-recalculation-2026-12-08).

**Run against the code without this follow-up:**
- **Setup:** the working tree with `signals.py` set back to HEAD, the template `__init__` and `validate_parent_template` removed, and HEAD's `InvoiceItemViewSet` and `PaymentViewSet`.
- **Template and broadcast file:** 9 failures and 11 errors out of 15 tests.
- **Recalculation file:** 8 of 12 tests failed.
- **Passed on both:** the allowed-behaviour checks.

**D. `inline_items` 500 (read-only; not fixed).**
- **Reproduced** in a throwaway copy of the working tree with a test database, Owner X, synthetic data:
  - `POST /api/invoices/` with `inline_items`: 500, nothing written. The same body without `inline_items`: 201.
  - Invalid `inline_items` (`quantity: "abc"`): 400, so the nested serializer validates.
  - `PATCH` with `inline_items`: 200, items silently ignored.
- **Root cause:**
  - `InvoiceSerializer` declares `inline_items = InvoiceItemWriteSerializer(many=True, write_only=True)` but has no `create()` or `update()`.
  - DRF's nested-write guard only checks fields that are model relations, so `inline_items` stays in `validated_data`.
  - `ModelSerializer.create()` then calls `Invoice.objects.create(**validated_data)`, which raises `TypeError: Invoice() got unexpected keyword arguments: 'inline_items'`. DRF re-raises it as a TypeError, so the request answers 500.
  - On update, `ModelSerializer.update()` just sets the attribute on the instance, so it is ignored.
  - `InvoiceViewSet._create_invoice` reads `self.request.data['inline_items']` (raw, unvalidated) to create the lines. That code is never reached when the list is sent.
- **Reach:**
  - No frontend or Android code sends `inline_items`; only the type `frontend/src/types/billing.ts:226` declares it.
  - Invoices are built through `create-from-appointment` and `add-item`.
  - `apps/patients/test_private_package_billing.py:110` already notes the crash.
- **Recommended separate fix:**
  1. In `InvoiceSerializer`, pop `inline_items` in `create()`, and in `update()` if updates should support it (otherwise mark it create-only).
  2. In `_create_invoice`, build the lines from the **validated** list, not `request.data`. Keep `package_service.cover_service_line`, inside the existing transaction.
  3. Add tests for create with lines, package-covered lines, and invalid lines.

**New finding (pre-existing): note-template edits answer 500.** **Superseded (2026-12-08): fixed, see [§14.10](#1410-note-template-edit-fix-2026-12-08).** That section also corrects this entry: a `PATCH` failed, but a full `PUT` worked.
- **Reproduced:** on an unmodified export of HEAD `9a1afa0`, validating any update of a template raises `KeyError: 'is_system_template'`.
- **Cause:** DRF 3.16.1 (pinned in `requirements.txt`) builds a validator from the model's conditional `UniqueConstraint` `unique_system_template_version` (condition `is_system_template=True`). It reads that field from the validated data, but the serializer marks it read-only, so it is never there.
- **Effect:**
  - The app's template edit (`clinical-templates.api.ts:36`, `PATCH`) fails with a 500, unless a field error stops validation first (that is why the refused references above answer 400).
  - Create, `create_version` and `archive` work.
- **Recommended separate fix:** give the serializer an explicit `validators` list that keeps the clinic/name/version check, or supply `is_system_template` to validation as a hidden default of `False`. Then turn the `expectedFailure` test `test_owner_updates_own_template` into a normal test.

**Suites after this follow-up** (one app per command, `REDIS_URL=` empty, scratch `DB_NAME`):

| Suite | Result |
|---|---|
| `apps.billing` | 74 OK (S5's 35 and this follow-up's 12 included) |
| `apps.clinical_templates` | 86 OK, 1 expected failure (the template-edit bug above); S6's 18, R-29's tests and this follow-up's 15 included. Superseded (2026-12-08): 95 OK, no expected failure, after §14.10 |
| `apps.appointments` | 57 OK (R-30 Diary) |
| `apps.patients` | 161 OK (R-30 clients) |
| `apps.records` | 35 OK (R-27) |
| `apps.letters` | 27 OK |
| `apps.accounts` | 183 OK |
| `apps.common` | 35 OK |
| `apps.gateway` | 49 OK |

- `check`: no issues.
- `makemigrations --check --dry-run`: "No changes detected", exit 0. It warned that it could not check migration history because the scratch database name does not exist; that check is unrelated to model changes.
- No test or scratch database was left behind.

### 14.10 Note-template edit fix (2026-12-08)

**Status:** Implemented in the working tree and tested locally (synthetic data, test databases). **Not committed, deployed or production-verified.** No migration, no frontend change. `inline_items`, invoice payment status, S7 and S2 to S4 were not touched.

**Root cause.** `ClinicalTemplate` has two `UniqueConstraint`s:
- `unique_template_version_per_clinic`: `(clinic, name, version)`;
- `unique_system_template_version`: `(name, version)` where `is_system_template=True`.

DRF 3.16.1 (pinned) builds a `UniqueTogetherValidator` from each. The serializer marks `clinic`, `version` and `is_system_template` read-only, so DRF gives them their model defaults (`None`, `1`, `False`) and passes those defaults to the validators:
- **`PATCH` (partial update), which the app's template edit uses.** DRF skips read-only defaults on partial updates. It refills the constrained fields from the instance but not the condition field (`is_system_template`). The validator then reads `attrs['is_system_template']`: `KeyError`, a 500 on every `PATCH`.
- **Create and full `PUT`.** `clinic` comes in as `None`, so the validator skips the per-clinic check ("ignore if any field is None"). A duplicate name reached the database constraint as an `IntegrityError` (500), not a 400.
- **Correction to §14.9.** A full `PUT` without a duplicate name worked (200). The baseline probe on the working tree before this fix gave: `PATCH` 500, `PUT` 200, create with a duplicate name 500.

**Fix (`apps/clinical_templates/serializers.py`):**
- `ClinicalTemplateSerializer.run_validators` passes the validators the values the row really has: `clinic`, `version` and `is_system_template`.
  - On update: the instance's values.
  - On create: what `create()` saves (the caller's clinic, version 1, not a system template).
- Only the dict the validators see is changed. `validated_data` is not, so nothing new is written and the fields stay read-only.
- Both DRF uniqueness validators still run, and the uniqueness rules are unchanged.
- The S5/S6 scoping of `clinic_branch` and `parent_template`, the cycle check, and the permissions (`IsAdminOrReadOnly`, `IsSameClinic`, system templates read-only) are untouched.

**Behaviour now:**

| Request | Before | After |
|---|---|---|
| `PATCH` own template (any field; Owner, Staff, Branch Manager, Practitioner of the clinic) | 500 | 200 |
| Full `PUT` | 200 | 200 |
| Create, `PATCH` or `PUT` to a name already used by the same clinic at the same version | 500 (`IntegrityError`) on create and `PUT`; 500 (`KeyError`) on `PATCH` | 400, nothing saved |
| The same name in another customer, or a clinic template named like a system template | 201 | 201 (rules unchanged) |
| System template `PATCH`, `PUT` or delete | 403 | 403 |

The duplicate message is DRF's standard one: "The fields clinic, name, version must make a unique set." A clearer wording would be a small follow-up, if wanted.

**Tests** (`apps/clinical_templates/test_s6_followup_templates_broadcast.py`):
- The former `expectedFailure` test `test_owner_updates_own_template` is now a normal test, and passes.
- **New `TemplateEditTests` (9 tests):**
  - partial updates of each field, including an own branch, clearing the branch, and an inactive own branch;
  - a full `PUT`;
  - Staff, Branch Manager and Practitioner edits (200); Owner Y gets 404; Staff delete gets 403;
  - duplicates refused on create, `PATCH` and `PUT`, while re-sending a template's own name is allowed;
  - the same name allowed in another customer and next to a system template;
  - system templates read-only, and `is_system_template` cannot be set;
  - `create_version`, then editing v1 and v2; a new template named like v1 is a duplicate;
  - archive, the archived template still retrievable and editable and left out of `active/`; Staff archive gets 403.
- **Without the fix** (scratch copy with only `run_validators` and its helper removed): 10 of the 24 tests in the file fail (1 failure, 17 errors). The full-`PUT` test passes on both, as expected.

**Suites** (from `backend/`, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`):

| Command | Result |
|---|---|
| `apps.clinical_templates` | 95 OK |
| `apps.clinical_templates.test_r29_archived_notes_scope` | 11 OK |
| `apps.clinical_templates.test_s6_note_cross_customer` | 18 OK |
| `apps.clinical_templates.test_s6_followup_templates_broadcast` | 24 OK |

- `check`: no issues.
- `makemigrations --check --dry-run`: "No changes detected", exit 0.
- No test or scratch database left behind.

### 14.11 Invoice payment status recalculation (2026-12-08)

**Status:** Implemented in the working tree and tested locally (synthetic data, test databases). **Not committed, deployed or production-verified.** No migration, no frontend change, no new status. `inline_items`, clinical templates, S7 and S2 to S4 were not touched.

**Existing status rules (checked before the change):**
- Statuses: `DRAFT` (default), `PENDING`, `PAID`, `PARTIALLY_PAID`, `OVERDUE`, `CANCELLED`.
- `Invoice.save()` sets `PAID` when the paid amount is at least a positive total (or anything is paid on a zero total), and `PARTIALLY_PAID` when less is paid. It never changes `CANCELLED` or `OVERDUE`. It leaves the status alone when nothing is paid.
- An unpaid invoice is `DRAFT`:
  - both creation paths set it (`create-from-appointment`, bulk invoicing);
  - the frontend's own preview uses the same rule (`generateNewInvoice.tsx:369`).
- `PENDING` is only ever set by hand (`update-status`).
- Reports count `PENDING`, `PARTIALLY_PAID` and `OVERDUE` as outstanding; `DRAFT` counts as not yet invoiced.
- **Manual "mark as paid" without a payment row.**
  - `mark-paid` sets the paid amount to the total.
  - The patient invoices page sends `PATCH status=PAID`, leaving the paid amount at 0 (`PatientInvoicesPage.tsx:132`).

**The bug:** when payments were deleted, reduced to 0 or moved to another invoice, the paid amount and balance were recalculated, but the status stayed `PAID` or `PARTIALLY_PAID` with nothing paid.

**Fix (`apps/billing/models.py`, `Invoice.recalculate_amount_paid`):**
- When the paid amount recalculated from the payment rows drops from above 0 to 0, the total is positive and the status is `PAID` or `PARTIALLY_PAID`, the status returns to `DRAFT`.
- Every other transition stays with the existing `save()` rules.
- The fix is in the payment recalculation, not in `save()`, so that:
  - the manual `PATCH status=PAID` on the patient invoices page keeps working (a `save()`-wide rule would have reset it to `DRAFT`);
  - zero-total invoices, `CANCELLED` and `OVERDUE` are untouched.
- All payment and line-item paths reach this through `Payment.save()` / `delete()` and the S5 move code. The S5 transactions are unchanged, so a failure rolls back the paid amount and the status together.

**Decision to confirm:** an invoice set to `PENDING` by hand before it was paid returns to `DRAFT`, not `PENDING`, when its payments are removed. The earlier status is not stored. An Owner can set it again with `update-status`.

**Tests (`apps/billing/test_s5_followup_payment_status.py`, 21 tests):**

| Case | Result |
|---|---|
| Full payment (PAID) reduced to 400, then deleted | PARTIALLY_PAID 400 / balance 600, then DRAFT 0 / 1000 |
| Full payment deleted | DRAFT, 0, 1000 |
| Partial payment reduced to 0 | DRAFT, 0, 1000 |
| Partial payment deleted | DRAFT, 0, 1000 |
| One of two payments deleted (700 left of 1000) | PARTIALLY_PAID, 700, 300 |
| DRAFT, then 400 paid, then raised to 1000 | PARTIALLY_PAID, then PAID |
| Second payment completes the invoice | PAID |
| Only payment moved to invoice B (500) | A: DRAFT 0 / 1000; B: PAID 500 / 0 |
| One of two payments moved | A: PARTIALLY_PAID 600 / 400; B: PARTIALLY_PAID 400 / 100 |
| Line price 1000→400 with 400 paid, then →900 | PAID, then PARTIALLY_PAID (400 / 500) |
| New line on a PAID invoice | PARTIALLY_PAID |
| Unpaid invoice's total changes | stays DRAFT |
| Payment removed from a CANCELLED or OVERDUE invoice | status kept |
| Manual `PATCH status=PAID` (no payment), then a line edit and a 0.00 payment | stays PAID |
| `mark-paid` action | PAID, paid = total |
| PENDING invoice paid, then payment deleted | DRAFT (the decision above) |
| Zero-total PAID invoice loses its payment | stays PAID |
| Failed move (synthetic error on the original invoice) | 500; payment, paid amounts and statuses of both invoices unchanged |
| Failed delete (synthetic error in the version snapshot) | 500; payment kept; still PAID |
| Owner Y: payment on X's invoice, delete or move X's payment, move own payment onto X's invoice, `update-status` on X's invoice; Owner X: move own payment onto Y's invoice | 400 (`invoice`) or 404; X's status, paid amount and payments unchanged |
| Owner X moves a payment from the main clinic's invoice to a branch invoice | A: DRAFT; branch invoice: PAID |

**Without the fix** (scratch copy with HEAD's `billing/models.py`):
- 7 of 21 tests fail: exactly the cases where the paid amount drops to 0 (delete, reduce to 0, move away, the PENDING case, the branch move).
- The other 14 pass on both versions, which shows the existing rules are kept.

**Suites** (from `backend/`, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`):

| Command | Result |
|---|---|
| `apps.billing` | 95 OK |
| `apps.billing.test_s5_billing_cross_customer` | 35 OK |
| `apps.billing.test_s5_followup_recalculation` | 12 OK |
| `apps.billing.test_s5_followup_payment_status` | 21 OK |
| `apps.patients` | 161 OK (includes the private package billing tests) |
| `apps.appointments` | 57 OK |
| `apps.reports` | 0 tests (none exist) |

- `check`: no issues.
- `makemigrations --check --dry-run`: "No changes detected", exit 0, with the usual warning that the scratch database does not exist for the history check.
- No test or scratch database left behind.

**Still open, pre-existing, not changed:**
- **`mark-paid` writes no payment row.** It sets the paid amount to the total without one. A later payment change on that invoice recalculates the paid amount from the payment rows, which overrides the marked amount.
- **Overdue invoices stay Overdue** when fully paid, because `save()` never changes OVERDUE.
- **`inline_items` 500** on invoice create.

### 14.12 S7 letters outcome (2026-12-08)

**Status:** SEC-34 is **fixed in the working tree and tested locally** on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change. S2, S3, S4, billing, clinical templates, R-26 and performance work were not touched.

**Approach:** the same as S1, S5 and S6, reusing `apps/common/clinic_scope.py`:
- Every id a letter or letter template refers to must belong to the caller's customer (`user_customer_clinics`: the main clinic and every branch, inactive ones included).
- A foreign id fails field validation as "Invalid pk … does not exist", the same as an unknown id, before anything is saved, rendered, stored or sent.
- RBAC and branch rules are unchanged. Practitioners still see only their own letters, and `generate` still finds clients of active branches only.

**What changed:**
- **`apps/common/clinic_scope.py`.** Two new helpers:
  - `customer_letter_templates(user)`;
  - `foreign_letter_references(letter, user)`: the stored letter's patient, case, appointment, practitioner or template that lies outside the caller's customer.
- **`apps/letters/serializers.py`:**
  - `LetterSerializer` scopes `patient`, `patient_case`, `appointment`, `practitioner` and `template`.
  - `validate` requires the case and the appointment to be the letter's own patient's. This is checked when the request sends any of the three, so editing other fields of an older letter still works.
  - `LetterTemplateSerializer` scopes `clinic_branch` and `parent_template`. This is a sweep finding: the same unscoped pattern S6 fixed for note templates.
- **`apps/letters/views.py`:**
  - **`generate`:**
    - A given `patient_case_id` must be a case of the (already scoped) patient, and a given `appointment_id` an appointment of that patient at one of the caller's customer's clinics. Otherwise the answer is 400 (`patient_case_id` / `appointment_id`), before anything is rendered or saved. A malformed id is refused too, not a 500.
    - The case document stores the checked case, not the raw request id (the LET-3 cause).
    - The letter, its PDF file field and the case document are written in one `transaction.atomic()`.
  - **`send_email`:**
    - Refuses with 400 a letter whose references are not all the caller's customer's, whatever the recipients. This happens before recipients are resolved and before anything is saved or sent, and the answer names no record.
    - The email thread starts only after the "sent" status is committed (`transaction.on_commit`).
    - The thread uses the recipients and PDF resolved after the check. No task re-reads ids later, so there is no second, unchecked lookup.
  - **`replicate`:** refuses the same way, since a copy keeps every reference.
- **New tests:** `apps/letters/test_s7_letters_cross_customer.py`, 27 tests.
  - It uses S6's synthetic customers, an in-memory storage that records every file save, and a synchronous stand-in for the email thread.
  - One test is an expected failure; see "Found, not fixed" below.

**The reproduced exploits (Owner Y against customer X):**

| Check | Before (§14.4) | After S7 |
|---|---|---|
| LET-1 `PATCH` own letter with X's patient, case, appointment, practitioner | 200; all four re-pointed; X's patient name in the response | 400 on all four fields; letter unchanged; nothing of X in the response |
| LET-2 `send_email` after that | 200; email to X's patient | The edit was refused, so the email goes to Y's own patient only |
| LET-2b `send_email` on a letter that already points at X (a row written before S7), default or custom recipients | (not tested before) email to X's patient | 400; no email; the thread never starts; status, recipients and references unchanged; no X data in the answer |
| LET-3 `generate` for own patient with X's case | 201; case document linked to X's case | 400; no letter, no case document, no file saved, no email |
| LET-4 `generate` for X's patient | 404 | 404 (unchanged) |

**Other checks** (all refused with nothing saved, unless stated otherwise):
- **Foreign ids on edit and create.** Each of `patient`, `patient_case`, `appointment`, `practitioner` and `template`, alone, on `PATCH`, `PUT` and create: 400 on that field.
- **Mixed references:**
  - own patient with X's case;
  - X's patient with own case;
  - own case or appointment of another of Y's own clients;
  - a new own patient while the old case is kept.
- **`generate`:**
  - X's case or appointment;
  - an own case or appointment of another client;
  - an unknown or malformed case id;
  - X's letter template (404);
  - an authorised case with X's patient (404).
  - Each leaves letters, case documents, stored files and outbox unchanged.
- **Rollback.** A failure while creating the case document answers 500 and leaves no letter row and no case document. Before S7, the letter row stayed.
- **Replicate.** A letter that points at X is refused; no copy is made.
- **Other roles.** Staff and Branch Manager of Y, and Practitioner of Y1 (own letter), get the same refusals on edit and `generate`.
- **X's letter ids answer 404 to Y:** read, edit, `send_email`, `replicate`, `sign` and delete. Nothing changed, no email.
- **Letter templates.** X's branch or X's letter template as parent, on create and `PATCH`: 400.
- **Run against the old code** (scratch copy with HEAD's `letters/views.py` and `serializers.py`): 12 of the 27 tests fail. They are every exploit, refusal and rollback test. The access-kept tests and LET-4 pass on both versions.

**Access kept** (tests pass before and after):
- **Owner X:**
  - `generate` at branch X1 with case and appointment. The case document has clinic X (the writer's clinic, as before), patient X1, case X1, uploader the Owner, and the same file as the letter.
  - `generate` without case or appointment.
  - Editing an own letter: another case of the same client, another appointment, another branch's practitioner, subject and content, moving to a branch client with that client's case and appointment, clearing case and appointment, and a full `PUT`.
  - Creating a letter directly, and `sign`.
  - Letter templates on an own (also inactive) branch, with an own parent, and `create_version`.
- **Email:** the default recipient is the client's own address and the letter becomes SENT with `sent_to`. Custom recipients still work, and "no recipient" still answers 400.
- **Staff and Branch Manager of X1:** `generate`, edit and email.
- **Practitioner of X1:** generates, edits and emails their own letters. Another practitioner's letter still answers 404.
- **Inactive branch:** `generate` for a client of a deactivated branch answers 404, the existing rule (`get_all_branches` lists active branches only). Editing an existing letter of that client still works (customer scope, as S1/S5/S6).

**Suites after S7** (from `backend/`, one per command, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`):

| Command | Result |
|---|---|
| `apps.letters` | 54 OK, 1 expected failure (S7's 27 included) |
| `apps.appointments` | 57 OK (R-30 Diary) |
| `apps.patients` | 161 OK (R-30 clients) |
| `apps.billing` | 95 OK (S5 and follow-ups) |
| `apps.clinical_templates` | 95 OK |
| `apps.clinical_templates.test_s6_note_cross_customer` | 18 OK (S6) |
| `apps.clinical_templates.test_r29_archived_notes_scope` | 11 OK (R-29) |
| `apps.records` | 35 OK (R-27) |
| `apps.accounts` | 183 OK |
| `apps.common` | 35 OK |
| `apps.gateway` | 49 OK |

- `check`: no issues.
- `makemigrations --check --dry-run`: "No changes detected", exit 0, with the usual scratch-database history warning.
- No test or scratch database left behind.

**Found, not fixed (pre-existing; separate fixes):**
- **Replicate always fails.** `replicate` sets `signature_data = None` on a NOT NULL column, so every replicate answers 500 (`IntegrityError`). The app's Replicate button (`ViewClinicalLetterModal.tsx:107`) is affected. The S7 check runs before that point, so the refusal works. The legitimate case is marked `expectedFailure` (`test_replicate_own_letter`). **Fix:** set `''` instead of `None`.
- **The PDF is never regenerated after an edit or replicate.** `perform_update` and `replicate` call `LetterGeneratorService(letter).generate_pdf()`, but the class has no constructor and `generate_pdf` takes HTML. The `TypeError` is caught and logged. The stored PDF (and the emailed attachment) keeps the content from when it was generated.
- **`generate` answers 500 with the exception text** for unexpected errors (`{'error': str(e)}`).

**Read-only checks (not changed):**
- **Preview.** Patient, template, case and appointment are limited to the caller's clinic group, so there is no cross-customer read. Inside one group, a case or appointment of another client of the same group is accepted. It only affects the merged text and letterhead of the preview.
- **Letter list, detail and email history** (`sent_to`): limited to `clinic=user.clinic` (and the practitioner's own letters). A letter Y re-pointed at X before S7 still shows X's patient name to Y, and still sits in Y's list.
- **Patient activity timeline** (`patients/views.py:349`): for users without a branch restriction it lists letters by patient only. A letter of Y pointing at X's patient (a pre-S7 row) would appear in X's timeline.
- **Case deletion** (`patients/views.py:2311`) deletes every letter on that case, including such a Y letter.
- **Case documents:** limited to `clinic=user.clinic`. A pre-S7 LET-3 document stays linked to the foreign case.
- **PDF and document downloads** are Cloudinary URLs (R-26, deferred; unchanged).
- **All of these concern only rows written before S7.** The §14.1 production check counts them (L1 to L3); any non-zero count goes to the privacy contact.

**Production verification (not done):**
1. Run the §14.1 L1 to L3 counts (read-only).
2. Deploy S1, S5, S6 and S7.
3. With an owner-approved test customer, repeat LET-1 to LET-4 and one legitimate generate-and-email.

### 14.13 S2 outcome (2026-12-08)

**Status:** SEC-30, SEC-31 and SEC-32 are **fixed in the working tree and tested locally** on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change. S3 (SEC-28), S4 (SEC-29), availability and booking rules, SMS and reminder delivery, A1/A2 and R-26 were not touched.

**Approach:** reuse `user_customer_clinics` from `apps/common/clinic_scope.py`, the customer boundary S1, S5, S6 and S7 use: the main clinic and every branch, inactive ones included. No new scope helper.

**What changed:**
- **`apps/appointments/views.py`:**
  - **`daily_stats` (SEC-30):**
    - after the existing format checks, a reversed range answers 400, and so does a range over 62 days (`DAILY_STATS_MAX_DAYS`; the Diary's month grid asks for at most 42);
    - the `clinic_branch` must be one of the caller's customer's clinics; otherwise 404 `{"error": "Clinic branch not found."}`, the same answer for another customer's id and an id that does not exist. The check runs before `get_occupancy_stats`, so nothing is computed for a refused id.
  - **Diary dates (SEC-31):** `query_date_range` replaces the raw strings on the appointment list (`start_date`/`date_from`, `end_date`/`date_to`), portal bookings (`start_date`, `end_date`), Diary blocks and calendar notes.
    - It uses `django.utils.dateparse.parse_date`, the parser the ORM used, so every date that worked before still works (including unpadded forms such as `2027-1-6`).
    - A malformed or impossible date answers 400 `{"<parameter>": "Enter a valid date in YYYY-MM-DD format."}`; a reversed range answers 400 on `end_date`. No stack trace or HTML error page.
    - Missing dates still mean "no date filter".
  - **`PractitionerScheduleViewSet` and `AppointmentReminderViewSet` (SEC-32):**
    - every role is first limited to the caller's customer: the schedule's practitioner and location, the reminder's appointment and that appointment's patient;
    - Owners then see the whole customer (inactive branches included); other roles keep their existing own-clinic rule (`user.clinic`);
    - a row that links two customers (an X practitioner at a Y location, or an X appointment of a Y patient, which only older data can hold) reaches nobody.
- **`apps/appointments/filters.py`:** `PractitionerScheduleFilter` and `AppointmentReminderFilter`. The `practitioner`, `location` and `appointment` filters take their choices from the caller's customer, so another customer's id gets the same 400 ("Select a valid choice") as an unknown id and cannot be used to probe which ids exist.
- **New tests:** `apps/appointments/test_s2_scope_dates.py`, 25 tests. Two synthetic customers: X (main, branch X1 and an inactive branch X9) and Y (main and Y1), each with Owner, Staff, Branch Manager and a practitioner per clinic; locations, schedules, patients with contact details, appointments, reminders with a sentinel text, blocks and calendar notes; plus the two mixed rows above.

**Exploit results (run with HEAD's `views.py` and `filters.py` in a scratch copy, then with S2):**

| Check | Before S2 | After S2 |
|---|---|---|
| C-R1: Owner Y `daily_stats` for X main, X1 and inactive X9 (and Owner X for Y1) | 200 with X's practitioner ids, minutes and client counts | 404, no data |
| `daily_stats` with an unknown id | 200 (empty statistics) | 404, the same body as a foreign id |
| Staff, Branch Manager and Practitioner of one customer for the other's branch | 200 | 404 |
| `daily_stats` reversed range | 200 `{}` | 400 |
| `daily_stats` 63-day and 10-year ranges | No limit in the code (Code-inspected; the old-code test stopped at the reversed-range assertion) | 400 |
| Q-1: malformed or impossible dates (`garbage`, `2027-02-30`, `2027-13-01`, `2027-1-32`, a quoted SQL fragment, `06/01/2027`) on each date parameter of the appointment, block, calendar-note and portal-booking lists | 500 HTML error page (84 sub-checks) | 400 with the parameter name; no trace |
| Reversed range on the same four lists | 200 with an empty list | 400 on `end_date` |
| Owner lists schedules / reminders | every customer's rows, including the other customer's location names and reminder sentinels | own customer only |
| Owner detail on the other customer's schedule or reminder id | 200 | 404 |
| Schedule and reminder filters with the other customer's id | 200 (the Owner was unscoped, so the filter returned the other customer's rows); an unknown id 400 | 400, identical to an unknown id |
| Mixed rows (X practitioner at a Y location; X appointment of a Y patient) | shown to Owners, and to X's own-clinic Staff and Branch Manager | shown to nobody |

20 of the 25 tests (126 sub-checks) fail on the old code. The five that pass on both are the access-kept and unchanged-rule tests.

**Access kept** (tests pass before and after):
- **Owner X:** `daily_stats` for the main clinic, X1 and the inactive X9; a foreign practitioner filter on an own branch returns empty statistics, as before; schedules and reminders of all three clinics, X9 included; own-id filters.
- **Ranges:** day, week (7 days), month grid (42 days) and 62 days on `daily_stats`; day, week, month grid and ranges starting or ending on the appointment day on all four lists, with both parameter spellings; a range ending the day before or starting the day after leaves the day out; one-sided ranges and missing dates.
- **Other roles:** Staff, Branch Manager and Practitioner get the same date validation and the same results for valid ranges; their schedule and reminder lists are the existing own-clinic lists (minus the mixed rows).
- **Branch rules unchanged:** a Practitioner of X1 still reads `daily_stats` for X main (B-5, SEC-28 / S3). Diary lists still cover active branches only.
- **Read-only:** `POST` and `DELETE` on both viewsets still answer 405.

**Suites after S2** (from `backend/`, one per command, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`):

| Command | Result |
|---|---|
| `apps.appointments.test_s2_scope_dates` | 25 OK |
| `apps.appointments` | 82 OK (57 before plus S2's 25; R-30 Diary/S1) |
| `apps.patients` | 161 OK (R-30 clients/S1) |
| `apps.clinical_templates` | 95 OK |
| `apps.clinical_templates.test_s6_note_cross_customer` | 18 OK (S6) |
| `apps.clinical_templates.test_s6_followup_templates_broadcast` | 24 OK (S6 follow-up) |
| `apps.clinical_templates.test_r29_archived_notes_scope` | 11 OK (R-29) |
| `apps.billing` | 95 OK (S5 and follow-ups) |
| `apps.letters` | 54 OK, 1 expected failure (S7; the pre-existing replicate 500) |
| `apps.letters.test_s7_letters_cross_customer` | 27 OK, 1 expected failure (S7) |
| `apps.records` | 35 OK (R-27) |
| `apps.accounts` | 183 OK |
| `apps.common` | 35 OK |
| `apps.gateway` | 49 OK |

- `check`: no issues. `makemigrations --check --dry-run`: "No changes detected", exit 0, with the usual scratch-database history warning.
- No test or scratch database left behind.

**Deliberately not done (separate tasks):**
- The Diary branch restriction on `daily_stats` (`validate_diary_branch`; B-5). It is a branch rule inside one customer: SEC-28 / S3. This departs from the §11 S2 plan, which is marked Superseded there.
- Feature permissions on these endpoints (SEC-29 / S4).
- The appointment list's own `patient` and `practitioner` id filters were not changed; they are already limited to the family by the queryset.

**Remaining risks:**
- **Error shape.** `daily_stats` keeps its `{"error": ...}` body. The list endpoints answer `{"<parameter>": [...]}`, DRF's usual validation shape. The app sends `yyyy-MM-dd` dates from date pickers, so neither should appear in normal use.
- **A reversed range now fails** where it used to return an empty list. No screen is known to send one; watch the logs for 400s on these endpoints after deploy.
- **Non-Owners' schedule and reminder lists** still follow `user.clinic`, not their Diary branches. That is the existing rule (S3 territory). Neither endpoint is used by the app's screens.

**Production verification (not done):**
1. Deploy with S1, S5, S6 and S7 (backend only).
2. With an owner-approved test customer: C-R1 against another customer's branch answers 404; `/api/appointments/?start_date=not-a-date` answers 400; the Diary footers show figures in day, week and month view for an Owner, a Branch Manager and a Practitioner.
3. Check the logs for unexpected 400s on `daily_stats` and the Diary lists in the first days.

### 14.14 S3-A outcome (2026-12-08)

**Status:** SEC-28 findings B-6 and B-9 are **fixed in the working tree and tested locally** on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change, no RBAC configuration change. Other SEC-28 findings stay open. Full detail: [S3 proposal §11](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#11-s3-a-outcome-2026-12-08).

**Policy:** D-2, approved 2026-12-08: "No user except the Owner may create or move records into a branch they are not authorized to edit." View-only branch access gives no write or booking right. D-1, D-3, D-4 and D-7 were approved at the same time and wait for their batches.

**What changed:**
- `rbac.require_diary_write_branch` checks the destination branch (403) on appointment, block and calendar-note create, update and move, the `edit` action, `create_recurring` and both portal-booking status routes.
- `rbac.diary_write_reference_errors` checks a set or changed client, practitioner and location (400, naming the field).
- Two unscoped lookups found on the way are closed:
  - `bulk_cancel` loaded any id of any customer and emailed their clients;
  - the legacy `portal_bookings/<id>/update/` loaded any customer's booking.
  Both now use the caller's customer and editable branches.
- The block create pre-check no longer looks up any customer's clinic, so a foreign clinic answers 400 (R-30), not 403.

**Before / after (synthetic data):**

| Case | Before (pre-S3-A code, same tests) | After |
|---|---|---|
| Staff at B1 books, blocks or adds a note at B2 or the main clinic | 201 | 403, nothing saved, no email or socket event |
| `PATCH clinic` B1 → B2 by Staff, view-only Branch Manager or Practitioner | 200, row moved | 403, unchanged |
| Recurring series at B2 by Staff at B1 | created | 403, no row |
| Client homed at B2 booked at B1 by Staff at B1 | 201 | 400 `patient` (a client already seen at B1 is still bookable) |
| Practitioner of B2 put on a B1 appointment or note | 200 / 201 | 400 `practitioner` |
| `bulk_cancel` of another branch's and another customer's ids | cancelled | skipped, no email |
| Portal booking at B2 confirmed by Staff at B1 | allowed | 403, still pending, no appointment or client |
| Owner, multi-clinic Frontdesk, Branch Manager edit-level extra branch | allowed | unchanged |

**Tests run (one app per command, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`, in-memory email):**
- `apps.appointments.test_s3a_diary_branch_writes`: 27 tests OK. On a scratch copy with the pre-S3-A code: 27 failures in 14 of the 27 methods; the other 13 are controls that already held.
- Regression all OK: `apps.appointments` 109 (includes R-30 27 and S2 25), `apps.patients` 161, `apps.clinical_templates` 95, S6 notes 18, S6 follow-up 24, R-29 11, `apps.billing` 95, `apps.letters` 54 (1 expected failure, unchanged), S7 27 (1 expected failure, unchanged), `apps.records` 35, `apps.accounts` 183, `apps.common` 35, `apps.gateway` 49.
- `check`: no issues. `makemigrations --check --dry-run`: No changes detected. Leftover test or scratch databases: 0.

**Changed test:** `test_r30_cross_family_writes.py::test_branch_rules_inside_the_family_are_unchanged` pinned the old B-6 result (201). It now expects 403, and the old expectation is marked Superseded (2026-12-08) in the test.

**Not changed, and still open:**
- ~~**Realtime events (B-11):** every Diary and occupancy event still goes to every connected user of the customer~~ Superseded (2026-12-08): fixed locally by S3-F (§14.15). (`clinic_<main id>`, `occupancy_<main id>`). S3-A adds no new broadcast path, and refused requests emit nothing. The event types and recipients are listed in [proposal §11.3](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#113-live-updates-inspected-not-changed-for-s3-f) for S3-F.
- **Diary feature permission on the server:** the Diary viewsets use `IsAuthenticated` only. Finance (Diary "None") still writes blocks and notes, and "View" is not read-only in a user's own branch (SEC-29, S4).
- **Unscoped practitioner reads:** `available_slots` and `check_recurring_availability` load any practitioner id (free times only; Code-inspected).
- **Other SEC-28 findings:** B-2 to B-5, B-8, B-10 and B-12 (S3-B to S3-E, S3-G).

### 14.15 S3-F outcome (2026-12-08)

**Status:** SEC-28 finding B-11 (live Diary and occupancy events reach every branch) and the related notification-push leak B-13 are **fixed in the working tree and tested locally** on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change, no RBAC configuration change; WebSocket URLs, authentication and browser message formats are unchanged. Full detail: [S3 proposal §12](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#12-s3-f-outcome-2026-12-08).

**Rule:** a socket receives an event only for a branch whose Diary the user may open (the Diary read list, `get_diary_branch_ids(user, write=False)`, limited to the user's customer). The Owner gets their whole customer. View-only extra branches receive events; edit rights are not the visibility rule.

**What changed:**
- **Groups:** calendar events (appointment, block, note and new-client) and occupancy updates go to one group per branch (`diary_branch_<id>`, `occupancy_branch_<id>`) instead of one per customer. The send waits for the commit.
- **Moves:** on a move, the old branch receives only `*_DELETED` with the id.
- **Joining groups:** sockets join their branches' groups on connect and reload them when the user's access changes (signals on assignments, extra Diary branches, the "Other Branches' Diary" level, user role, branch, group or active state). A deactivated or deleted user is disconnected.
- **Re-checks:** a 60-second re-check before delivery catches changes that bypass signals. Every event is checked against the socket's current branches.
- **Notifications:** pushes (new booking, online booking, new client, daily summary) go only to users whose notification list shows them. Before, they went to every user of the customer (B-13).

**Before / after (synthetic data):**

| Case | Before (pre-S3-F code, same tests) | After |
|---|---|---|
| Appointment events through the API | Staff B1 received a B2 appointment's events with the client's name; the main clinic's Branch Manager received B1's | each event only to its branch's users |
| Occupancy update at any branch | every user of the customer | only that branch's users |
| Notification at B2 about Practitioner B2 | every user of the customer | Owner and Practitioner B2, exactly as the notification list |
| Branch Manager loses an extra branch while connected | kept receiving (one group for all) | stops at once |
| Customer Y | not reached (groups were per customer) | not reached |

**Tests:** `apps.appointments.test_s3f_live_update_branches`, 20 tests, passed on the final code. All regression suites passed: `apps.appointments` 129 (with S3-A, R-30, S2), patients 161, messages 4, records 35 (R-27), accounts 183, clinical_templates 95, S6 18 + 24, R-29 11, billing 95 (S5), letters 54 and S7 27 (1 expected failure each, unchanged), common 35, gateway 49. `check` and `makemigrations --check` were clean, with 0 leftover databases. **Not tested:** some emitters through their own endpoints (code-inspected), the Redis channel layer, the browser. **Production verification pending.** Detail and scenario coverage: proposal §12.4.

**Query overhead:**
- Socket connect: 2 to 6 queries.
- Broadcast: 0 queries.
- Delivery: 0 queries per recipient, plus one reload per socket at most every 60 seconds or after an access change.
- Notification recipients: 4 queries, constant in the number of users.

**Still open:**
- **Communication-log updates:** customer-wide in the list and the push (needs a read-rule decision; S3-C / S3-G).
- **Dashboard occupancy:** the snapshot is still customer-wide (B-8; S3-E, D-7), so other branches' tiles no longer update live for branch users.
- **Grant latency:** a newly granted branch starts a moment after the change.
- **Socket lifetime:** not bound to token expiry (pre-existing).
- **No Diary feature-permission check on sockets:** SEC-29, S4.

### 14.16 S3-B patient case access: readiness audit (2026-12-08)

**Status: Proposed (analysis only).**
- No application code, RBAC, branch permission, migration or data was changed.
- Full document: [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md).
- **Naming:** the Owner's brief calls this work S3-B. The [S3 proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md) §7 files cases under S3-C. The labels are unchanged until the Owner decides.

**Findings:**
- **B-2 re-confirmed** (scratch database, synthetic data, then dropped). Staff at B1 gets 404 on a B2 patient, but can still:
  - list the B2 patient's case, and filter by that patient;
  - read the case, its payment summary, session logs and deletion impact;
  - edit and archive the case;
  - **create** a case on that patient;
  - **move** an own case onto that patient.

  Only delete is refused, and it is refused for every role.
- **B-14 (new, Code-inspected):** patient create and edit accept any `home_branch` in the customer, so a branch user can register a patient in a branch they cannot use, or move one there.
- **B-15 (new, Code-inspected):** inactive branches are handled inconsistently between the read and write scopes.

**Reuse:** the patient-branch rule already exists in three copies: the patient list, outcomes and Private Package Sessions. The proposal moves it into `rbac.py` and applies it to cases, with no new permission system.

**Production counts:**
- A 29-line count-only query (H, F, M and C lines), read-only transaction. It covers patients without a home branch, multi-clinic Frontdesk and Finance users, Branch Managers with extra or several branches, and cross-branch cases.
- Validated locally: all 0 on an empty database; every line matched the expected value on a synthetic seed; an `UPDATE` was refused.
- **Not run on production.** Instructions are in the proposal §4.3.

**Open decisions:** D-6, D-8 and D-9 (existing); D-14 to D-17 (new); N-1 (naming).

### 14.17 O-1 and O-4 release counts (2026-12-09)

**Status:** Prepared and validated locally. **Not run on production.** For the Owner to run before Deploy 2 of the [readiness report](P2_PRODUCTION_READINESS_REPORT.md) §14. It is separate from the 30-line check in §14.1, which stays unchanged.

**What it is:** 5 `SELECT COUNT(*)` queries in a `READ ONLY` transaction that is rolled back. Each line prints a label and a number. No names, ids or other row data are printed, and nothing is written.

**Validated locally (2026-12-09, scratch database `pms_scratch_a2`, synthetic data):**
- On the seeded data, all 5 lines printed 0. The same counts computed through the application's own rules (`practitioner_branch_eligibility` and the O-4 filters) were also 0.
- **After planting rows**, the SQL matched the application's rules on every line: O1a 126, O1b 1, O4a 2, O4b 666. The planted rows were an appointment of a Branch 1 practitioner at Branch 2, one practitioner's assignment set inactive, one practitioner's user deactivated, and an archived client's future appointment.
- O1c (legacy schedule rows) stayed 0; nothing in the app writes that table.

**How to run it (Render):** the same steps as §14.1. Open the backend service's **Shell**, `cd backend` if `manage.py` is not found, then paste the block below. Expected output: "O-1 / O-4 release counts: counts only, read-only transaction", then 5 lines that each end in a number, then "Done. Nothing was written." Copy the 5 lines (labels and numbers only) into the release note.

```bash
python manage.py shell <<'PY'
from django.db import connection, transaction

CHECKS = [
    ("O1a future active appointments whose practitioner may not work at the appointment's branch", """
SELECT COUNT(*) FROM appointments a
JOIN practitioners pr ON pr.id = a.practitioner_id JOIN users u ON u.id = pr.user_id
WHERE a.is_deleted = FALSE AND a.date >= (now() AT TIME ZONE 'Asia/Manila')::date
  AND a.status IN ('SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS')
  AND NOT EXISTS (SELECT 1 FROM user_branch_access x
                  WHERE x.user_id = pr.user_id AND x.branch_id = a.clinic_id AND x.is_active = TRUE)
  AND NOT (COALESCE(u.clinic_branch_id, pr.clinic_id) = a.clinic_id
           AND NOT EXISTS (SELECT 1 FROM user_branch_access x
                           WHERE x.user_id = pr.user_id AND x.branch_id = a.clinic_id))"""),
    ("O1b active practitioner profiles with no active branch assignment row", """
SELECT COUNT(*) FROM practitioners pr JOIN users u ON u.id = pr.user_id
WHERE pr.is_deleted = FALSE AND u.is_active = TRUE AND u.is_deleted = FALSE
  AND NOT EXISTS (SELECT 1 FROM user_branch_access x WHERE x.user_id = pr.user_id AND x.is_active = TRUE)"""),
    ("O1c legacy practitioner schedule rows (any branch)", """
SELECT COUNT(*) FROM practitioner_schedules WHERE is_available = TRUE"""),
    ("O4a future active appointments of archived clients (now shown in the Diary)", """
SELECT COUNT(*) FROM appointments a JOIN patients p ON p.id = a.patient_id
WHERE a.is_deleted = FALSE AND a.date >= (now() AT TIME ZONE 'Asia/Manila')::date
  AND a.status IN ('SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS') AND p.is_archived = TRUE"""),
    ("O4b future active appointments of inactive or deleted practitioners (now shown in the Diary)", """
SELECT COUNT(*) FROM appointments a JOIN practitioners pr ON pr.id = a.practitioner_id
JOIN users u ON u.id = pr.user_id
WHERE a.is_deleted = FALSE AND a.date >= (now() AT TIME ZONE 'Asia/Manila')::date
  AND a.status IN ('SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS')
  AND (pr.is_deleted = TRUE OR u.is_active = FALSE OR u.is_deleted = TRUE)"""),
]

with transaction.atomic():
    with connection.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        print("O-1 / O-4 release counts: counts only, read-only transaction")
        for label, sql in CHECKS:
            cur.execute(sql)
            print(f"{label}: {cur.fetchone()[0]}")
    transaction.set_rollback(True)
print("Done. Nothing was written.")
PY
```

**What each line means and what to do:**

| Line | Meaning | Action when not 0 |
|---|---|---|
| O1a | Future active appointments whose practitioner has no active assignment at the appointment's branch (and it is not their home branch without a row) | After Deploy 2 these appointments still show and can be edited, but moving them, changing their time, or giving them a new practitioner is refused until the practitioner gets an assignment at that branch. Review them before Deploy 2: add the assignment (Permissions → Clinics for Practitioners) or reassign. A later, approved task can list the ids without patient data |
| O1b | Active practitioners with no active assignment row at all | They stay bookable at their home branch only. Give them their clinics if they work elsewhere |
| O1c | Legacy practitioner schedule rows | Tell Claude before deploying: those rows set hours at every branch the practitioner is assigned to |
| O4a | Future active appointments of archived clients | Information: they reappear in the Diary after Deploy 2 |
| O4b | Future active appointments of inactive or deleted practitioners | Information: they reappear in the week and month views and the lists |

**Dates:** "future" means today or later in Asia/Manila (`now() AT TIME ZONE 'Asia/Manila'`). Active statuses are SCHEDULED, CONFIRMED, CHECKED_IN and IN_PROGRESS.

**S3-D (B-4, B-5) outcome, same day:** arrivals and `daily_stats` now follow the Diary read list, implemented and tested locally ([readiness report](P2_PRODUCTION_READINESS_REPORT.md) §6). Superseded (2026-12-09): B-4 and B-5 as accepted exceptions.
