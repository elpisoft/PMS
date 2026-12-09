# Malasakit Calendar/Diary: final completion, hardening and production readiness

**Status:** Implemented and tested locally (working tree, 2026-12-09). Not committed, pushed or deployed. Production was not accessed.
- Superseded (2026-12-09, evening): the afternoon version of this report ("final pre-production audit", 18 sections). Its decisions D-1 to D-5 are kept below, and its open owner decisions O-1, O-4 to O-6 and SEC-36 are now approved and implemented.
- Superseded (2026-12-09, morning): the first readiness run ("verification and assessment only").

**Scope:** the brief "Malasakit — final completion, Calendar/Diary hardening and production readiness":
- revalidate P2 with real measurements;
- implement the approved fixes: D-1 to D-5, O-1, SEC-36, O-4 to O-6, and S3-D (arrivals and statistics);
- full regression on synthetic scratch data, a security regression, and release preparation.

**Related:** [P2 proposal and outcome](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) · [CHANGELOG](CHANGELOG.md), 2026-12-09 entries · [S3 proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md) · [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §14.1 and §14.17 · [performance audit](PERFORMANCE_AUDIT.md) · [status and roadmap](PROJECT_STATUS_AND_ROADMAP.md).

**Result labels:** Passed · Failed · Not tested · Pending.

**Evidence labels:**

| Label | Meaning |
|---|---|
| **Tested (local)** | Django test suite on a throwaway test database, synthetic data |
| **Measured (local)** | Against the scratch database `pms_scratch_a2` (synthetic data; dropped afterwards) |
| **Browser (local)** | Separate headless Brave (Chromium) processes over the DevTools protocol, against a local production build |
| **Code-inspected** | Read in the source; not executed |
| **Requires production confirmation** | Only the deployed system can answer it |

**Environment (this run, 2026-12-09, about 4:30 PM to 8:05 PM, machine clock):**
- **Test suites:** run from `backend/` with `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test <label> --noinput`, one app per command.
- **Scratch stack:**
  - **Database:** `pms_scratch_a2`, created fresh, migrated and seeded with synthetic customers X (Main, Branch 1, Branch 2, every role, 3,168 appointments, plus a 3,100-appointment month) and Y. Dropped at the end.
  - **Backend:** Gunicorn with **two** Uvicorn workers, `DEBUG` off. Channel layer: a throwaway Redis on 127.0.0.1:6390 (approved earlier), shut down at the end.
  - **Settings:** SMS off, Twilio blank, email to memory.
  - **Frontend:** a local production build.
- **Not used:** the shared development Redis, `pms_Trial_DB`, production, `.env` values, real patient data.

---

## 1. Executive summary

- **Everything the brief approved is implemented and tested locally:**
  - D-1 to D-5 (from the afternoon audit);
  - **O-1:** a practitioner only at branches where they are assigned, with that branch's hours;
  - **SEC-36:** personal sockets close on deactivation;
  - **O-4:** archived and inactive records visible, new bookings refused;
  - **O-5:** cancelled appointments leave Arrivals;
  - **O-6:** public rebooking uses the shared rules;
  - **S3-D:** arrivals and statistics follow branch access.
- **P2 is revalidated with fresh measurements.** Every query target is met or beaten: the paginated list 10 queries, branch month 40, all-branch month 120, calendar 7, arrivals 5, blocks 7, notes 5. Completeness holds up to 3,000, and the notice appears above it.
- **Tests:**
  - **Backend:** `apps.appointments` 229 OK, with 38 new tests (34 hardening, 4 SEC-36). Every other suite passes, and so does `check`; there are no migrations.
  - **The new tests catch the defects:** with each fix disabled, they fail (§3, §5, §6).
  - **Frontend:** build OK, 31 tests pass, lint unchanged at 511.
- **Browser and live runs:**
  - Browser (local) and live stack: 87 checks; 84 passed and 3 failed. The 3 failures are the same as in the morning and are explained in §7: one test-harness check, one information-only check, and one cosmetic attribute.
  - Redis with two workers: 13 of 13 live checks and 7 of 7 cross-process socket checks passed.
- **Not tested:**
  - Safari, iPad, Firefox and Edge (manual checklist in §15);
  - production;
  - the old-frontend compatibility run. It passed this morning and was not repeated; the API shapes it uses are unchanged.
- **Behaviour changes users will notice:**
  - the API now refuses a practitioner at a branch where they have no assignment;
  - archived clients' and former practitioners' appointments reappear in the Diary;
  - branch users see only their own branches' arrivals;
  - deactivated users lose their notification and chat connections at once.
- **Before Deploy 2, the Owner runs two count-only checks:** the existing 30-line check, and the new 5-line O-1 / O-4 counts (§16).
- **Decision: READY SUBJECT TO SPECIFIED RELEASE CHECKS** (conclusion).

---

## 2. P2 status

**Commits:** P2-0 is committed (`28a5aec`). P2a to P2f, Q5 and every fix in this report are in the working tree, not committed.

**Measured (local), `p2_bench.py`, warm median of 7, on the fresh scratch database (5:05 PM).** The seed is random, so row counts differ slightly from earlier runs.

| Measure | Brief's target | Before P2 | Measured now | Result |
|---|---|---|---|---|
| Appointment list page (week, as sent) | 209 → 11 queries | 209 | **10** (100 rows, 64 ms) | Passed |
| Branch month, all pages | 827 → 44 | 827 | **40** (376 rows) | Passed |
| All-branch month, all pages | 2,485 → 132 | 2,485 | **120** (1,121 rows, 907 ms) | Passed |
| Calendar endpoint (day, week, month) | 8 queries | — | **7** (month: 376 rows, 341,850 B, 93 ms) | Passed |
| Arrivals | 149 → 5 | 149 | **5** (24 rows, 8,528 B, 11 ms) | Passed |
| Blocks (calendar) | 36 → 7 | 36 | **7** (30 rows) | Passed |
| Calendar notes | 5 | 4 | **5** (24 rows) | Passed |
| Arrivals poll / cache lifetime | 30 s / 30 s | — | `refetchInterval: 30000`; `staleTime` 30 s (Code-inspected, unchanged) | Passed |
| Completeness | up to 3,000 | — | 378 of 378 (month), 1,296 of 1,296 (busy week), 3,000 of 3,100 with the notice | Passed |

**Why one query fewer than the morning:** O-4 removed the archived and active-practitioner filters from the appointment queryset. The rows did not get fewer: they now include archived clients' appointments.

**Verification items:**

| Item | Result | Evidence |
|---|---|---|
| Stable ordering (date, start, id) | Passed | `test_p2_calendar`, P2-0 tests (Tested); C1 to C6 (Browser) |
| Completeness and limit warning | Passed | C3 to C6: "Showing the first 3,000 of 3,100 appointments in this range…" |
| Light grid, details on open | Passed | P4: details open in 88 to 205 ms (Browser, local) |
| Duplicate requests | Passed | P1: Diary open, 12 requests, 0 same-URL duplicates; P2: branch switch, 5 requests, 0 duplicates; P3: switch back within 30 s, 0 requests |
| Filter persistence | Passed | E5 and the morning's Q5 run |
| Staff list loaded only on demand | Passed | D-group checks (Browser) |
| Cache invalidation, focus refresh | Passed | L11: returning after 30 s refetches and shows a change made without an event |
| WebSocket reconnect | Passed | L9/L10: server restart, sockets reconnect, the Diary refetches, later events arrive once |
| `available_slots` removed | Passed | Route absent; no caller in frontend, backend or Android (§12) |

**Over target (accepted earlier):** Diary open is 12 requests (target 11) and branch switch is 5 (target 4). Arrivals are 8,528 B, about 0.5 KB over 8 KB.

---

## 3. O-1 and SEC-36

### O-1: practitioner assignment across branches

**Rule implemented (owner rule, 2026-12-09):**
- A practitioner may hold an appointment only at a branch where they are assigned and working at that time.
- **"Assigned"** means an active `UserBranchAccess` row for the branch. The practitioner's home branch (their user's `clinic_branch`, else the profile clinic) also counts when **no** row exists for it. An inactive row refuses, even at home.
- **The time check** uses that row's own hours. When the row has none, it uses the periods of the combined `duty_schedule` whose `branch_id` is that branch; periods without a branch belong to the home branch. A practitioner's global hours no longer apply at other branches.
- **Where it applies:**
  - create;
  - `PATCH`/`PUT` that changes the branch, date, time, duration, service or practitioner;
  - `/edit/` practitioner changes, which also gained the overlap check;
  - recurring series;
  - public rebooking.
- **Refused with 400 and a field message:** "This practitioner is not assigned to work at <branch>."
- **Why the data model is enough:** branch assignment rows with per-branch hours already exist, are kept in sync with the combined schedule by `UserSerializer._sync_practitioner_branch_schedules`, and were backfilled by migration 0023. No owner question was needed.
- **Edge cases, documented rather than changed:**
  - **Practitioners with no assignment rows** (for example created through the roles endpoint) are bookable only at their home branch.
  - **The legacy `practitioner_schedules` table:** if it holds rows, they set hours at every branch the practitioner is assigned to. Nothing writes the table. Count O1c checks that it is empty.
  - **The practitioner list endpoint is unchanged.** It may still list someone the booking refuses; the refusal message explains why.
  - **Check order:** for a user without write access, the serializer's O-1 check runs before the S3-A branch check. Such a request may get a 400 instead of a 403. Both refuse, and nothing is saved.

**Side fix: needless re-checks on PATCH.** Every `PATCH` re-ran the hours and overlap checks, because the duration auto-fill ran on updates. This turned a notes edit on an older appointment into a booking re-check. Duration is now filled only on create or a service change.

**Code:**
- `availability_service.py`: `practitioner_home_branch_id`, `schedule_for_branch`, `practitioner_branch_eligibility`, and changes in `get_practitioner_working_windows` and `is_appointment_within_availability`;
- `serializers.py`: `AppointmentSerializer.validate` and `AppointmentEditSerializer._check_new_practitioner`;
- frontend: `useAppointmentEdit.ts` and `AppointmentView.tsx` now show field errors.

**Evidence:**

| Check | Result |
|---|---|
| `test_final_diary_hardening.BranchAssignmentTests`: home without a row, another branch, active row, inactive row, per-branch periods of the combined schedule, `/edit/` (assignment and overlap), move refused and note edit allowed, drag to a new time, recurring | Passed (10 tests, Tested) |
| Existing suites adjusted to O-1 (R-30, S2, S3-A, S3-F fixtures give the moving practitioner a real assignment; S3-A asserts the Owner's refusal first) | Passed |
| With O-1 disabled (eligibility always true and the windows rule removed) | **Failed as expected:** 5 O-1 tests fail. With only the `/edit/` check disabled, 3 tests fail |
| Live stack (two workers): Owner books a Branch 1 practitioner at Branch 2 → 400 "not assigned"; at Branch 1 → 201; moving it → 400, a notes edit → 200; `/edit/` with a Branch 2 practitioner → 400 with a `practitioner` message | Passed (Measured, local) |

### SEC-36: personal sockets after deactivation

**Implemented:**
- `UserLiveAccessMixin` in `live_access.py`, used by `NotificationConsumer`, `ChatConsumer` and `PresenceConsumer`.
- On connect they join `live_access_<user id>`, the S3-F control group. The existing signals (user saved or deleted) send `live_access_changed`, and the sockets close with 4001.
- Before forwarding a message, a socket whose last check is older than 60 s checks the user again. This covers queryset updates that send no signal.
- The handshake (`apps.common.ws_auth`) already refused inactive users; that is unchanged.
- S3-F is unchanged.

| Check | Result |
|---|---|
| `test_sec36_personal_sockets`: deactivation closes all three sockets with 4001 and spares another user; reconnect refused (4001); re-check catches an `update()`; active user keeps receiving | Passed (4 tests) |
| With the control group join removed | **Failed as expected:** 2 of 4 |
| Redis, two workers, deactivation from a **separate process**: all three sockets closed 4001; the other user kept their sockets and received a notification pushed from another process; reconnecting as the deactivated user was refused | Passed (Measured, local, `final_redis.mjs`) |
| S3-F regression: `test_s3f_live_update_branches` (20) and live L12b | Passed |

---

## 4. D-1 to D-5

From the afternoon audit (approved; not re-asked). The detail is in CHANGELOG, "Final pre-production audit: Calendar/Diary fixes D-1 to D-5".

| Id | Fix | Status | Evidence now |
|---|---|---|---|
| **D-1** | Private block events reach only the people the block list shows them to | Implemented locally | `test_block_event_visibility` (8) passed. **Redis, two workers (new):** a "Myself only" block reached its creator only, not the Branch Manager or the Owner; an "All users" block reached all three |
| **D-2** | A recurring series is all-or-nothing: any refused date refuses the series, the dates are listed, nothing is saved, emailed or sent live | Implemented locally; **all-or-nothing approved by the Owner** | `test_recurring_booking_checks` (14) passed. New: `RecurringSideEffectTests` asserts no live event and no email. Live stack: a 3-date series with one busy date → 400 with the date listed, calendar count unchanged |
| **D-3** | The preview stays in the customer and uses the booking branch's hours | Implemented locally | Tests passed |
| **D-4** | 12-hour messages | Kept | Tests passed |
| **D-5** | A bad duration is 400 | Kept | Tests passed |

D-2 now also refuses an archived client, an inactive practitioner (O-4) and an unassigned branch (O-1).

---

## 5. O-4 to O-6

### O-4: archived clients and inactive practitioners

**Owner answers (2026-12-09), as implemented:**
- The Diary day view keeps columns only for current practitioners (Practitioner role, including multi-role users). Appointments of former practitioners show in the week and month views, the list and the detail.
- **Existing appointments stay visible and editable** to users who may open their branch: archived clients, archived cases (owner answer: show them), and inactive, deleted or role-removed practitioners. Their client data stays on record.
- **New bookings refuse them:** single, recurring and public rebooking. So does changing an existing appointment to another archived client or inactive practitioner.
- **Their appointments keep holding time** in every booking check, the online-booking slot list included.
- **Removing a practitioner** still warns the Owner about upcoming appointments (unchanged).
- **Out of scope, unchanged:** the Print appointments list (Manage, billing) still leaves out archived clients.

**Code:**
- `AppointmentViewSet.get_queryset`: filters removed;
- `availability_service.new_booking_party_errors` and `practitioner_is_active`;
- the serializer, `create_recurring` and both rebooking views;
- the portal slot and conflict queries (`patients/serializers.py`, `patients/views.py`);
- the `Patient.archive()` and `restore()` docstrings.

| Check | Result |
|---|---|
| `ArchivedAndInactiveTests` (8): calendar, list and detail show all three kinds; other customer still 404; create refused (archived, inactive, role removed); notes PATCH, `/edit/` and cancel still work; reassigning to an inactive practitioner refused; an archived client's appointment still blocks; recurring refused | Passed |
| With the old archived filter put back | **Failed as expected:** 2 tests |
| Live stack: the archived client's appointment shows to the Owner and to Branch 1 Staff; booking them → 400 "This client is archived…"; their time still refuses another booking; their appointment stays editable | Passed (Measured, local) |

### O-5: cancelled appointments leave Arrivals

`today_arrivals` excludes CANCELLED rows. The record keeps `arrival_status = ARRIVED` and its history.

| Check | Result |
|---|---|
| `ArrivalsTests.test_cancelled_after_arrival…` | Passed; **failed as expected** with the exclusion removed |
| Live stack: Owner cancels an arrived Branch 1 appointment; it leaves the Branch 1 list; the record shows CANCELLED and ARRIVED | Passed |

### O-6: public rebooking uses the shared rules

- **One busy-time rule for the slot list and the POST:** `public_booking_busy_ranges`. It covers:
  - the practitioner's active appointments at any branch, archived clients included;
  - blocks through `BlockAppointment.affecting`, inside the clinic family;
  - online bookings that are pending or confirmed.
- **Hours** are those of the appointment's branch (O-1); split shifts and lunch are kept.
- **Dates** are clinic-local (`timezone.localdate()`, Asia/Manila).
- **The POST:**
  - the server computes the end time from the appointment's length;
  - a past date, or an end before the start, gets 400 `invalid_time`;
  - an archived client or an inactive practitioner gets 400 `not_bookable`, with the clinic's email and phone;
  - a taken time gets 409 as before.

| Check | Result |
|---|---|
| `PublicRebookingTests` (10): SELECTED block refuses; another user's SELF block does not; the practitioner's own SELF block does; an archived client's appointment at another branch conflicts; COMPLETED does not; past date 400; outside branch hours 400; not bookable; slot list and POST agree | Passed |
| With `affecting()` replaced by the practitioner's blocks only | **Failed as expected:** 3 tests |
| Live stack: slot list for a future date (26 slots); past date → `invalid_time`; the archived client's time → 409; an offered slot → 201 with the end set by the server (8:00 AM to 9:00 AM although the browser sent 11:59 PM) | Passed |

---

## 6. S3-D: arrivals and statistics

**Label mapping:** the brief's "S3-D, Diary portion" is B-4 (arrivals) and B-5 (daily statistics). Those are part of S3-B in the [S3 proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md). Billing (the proposal's S3-D), cases, Dashboard and clean-ups are unchanged.

**Implemented:**
- **Arrivals:** the Owner sees every branch of the family. Everyone else sees `get_diary_branch_ids(user, write=False)`: own branches plus a Branch Manager's extra branches at View or Edit. The filtering is done on the backend.
- **`daily_stats`:** `validate_diary_branch(user, branch, write=False)` runs after the S2 customer 404, so other branches get 403.
- **Unchanged:** S2, S3-A, S3-F, the P2 arrivals payload (15 fields, 5 queries) and the 30 s poll.
- **Not changed:**
  - **The Dashboard:** no redesign.
  - **SEC-29:** stays the documented exception.

| Check | Result |
|---|---|
| `ArrivalsTests` (5, including `daily_stats`): Owner all; Staff B1 and Practitioner B1 only B1; Branch Manager B1 plus the View-level extra B2; other customer separate; stats 200 own, 403 other branch, 404 other customer | Passed |
| With the arrivals filter removed | **Failed as expected:** 2 tests |
| Live stack: Owner X 24 rows in 3 branches; Staff B1 8 rows, B1 only; Staff B2 B2 only; Branch Manager B1 and B2; Owner Y none of X; stats 200, 403, 200, 404 | Passed |
| Browser: the arrivals panel of Owner X and of Staff B1 shows only rows the server returned for that user (3 cards each; the panel shows the first 3) | Passed |
| Arrivals query count after S3-D | 5 (unchanged) |

---

## 7. Browser tests

**Browser (local), 5:07 PM to 5:15 PM; the final checks about 7:50 PM:** separate headless Brave profiles against the production build and the two-worker Redis backend. The same scripts as the morning run.

| Group | What it covers | Result | Notes |
|---|---|---|---|
| A (11) | Create from the slot menu, details, edit, drag, resize, drag to another day, conflict, recurring, bulk cancel, cancel, branch authorization | **11 passed** | |
| B (11) | Blocks and notes: create, drag, edit, delete, branch tabs | **11 passed** | |
| C (6) | Day, week, month, over 100, over 3,000 with notice, busy week of 1,296 | **6 passed** | |
| D/E (8) | Event windows, staff list, navigation, stale responses, accounts | **6 passed, 2 failed** | D3 is information only (the staff list scope, SEC-29). E4 in this script is a known harness check; it is replaced by the dedicated `ui_e4` run, which passed. Same as the morning |
| E4 (1) | A slow details response does not replace a newer selection | **Passed** | |
| F (6) | Roles: Owner, Staff, Branch Manager, Practitioner, Finance, Read-only | **5 passed, 1 failed** | F1 fails only because cards in a view-only branch still carry the HTML `draggable` attribute (O-2, cosmetic). The slot menu is hidden, and the API write is refused with 403. F1b in the next row shows that dragging sends no write. Same as the morning |
| F2 (2) | Fast branch switch with a slow response; view-only dragging sends no write | **2 passed** | |
| Performance (6) | Diary open, branch switch, switch back, details timing (Owner and Staff) | **6 passed** | |
| Live, Redis (13) | §8 | **13 passed** | |
| Final checks (23) | 21 API checks on the live stack (§3 to §6) and 2 arrivals-panel checks | **23 passed** | |

**Total:** 87 browser and live-stack checks; 84 passed, 3 failed (all three explained above, none new). The 7 cross-process socket checks (§3, §4) are counted separately: 7 passed.

**Not tested:**
- **Safari, iPad, Firefox and Edge:** no device or browser here. The manual checklist is in §15.
- **The old frontend against the new backend:** this morning's run passed and was not repeated. The changes since add field errors and refusals but no new request or response shapes.
- **The recurring refusal toast on screen:** covered by the API and tests; the toast code (`error`) is unchanged.

---

## 8. Redis and live updates

**Measured (local):** Redis on 6390, two Gunicorn workers, five separate browsers:
- **A:** Owner X;
- **B:** Staff Branch 1;
- **C:** Staff Branch 2;
- **D:** Owner Y, the other customer;
- **E:** Branch Manager of Branch 1, with Branch 2 at View.

| Check | Result |
|---|---|
| Group membership after connect | Passed: `diary_branch_*`, `live_access_*` and `notifications_*` as expected |
| Create, edit, check-in (with occupancy), cancel | Passed: each event once to Branch 1 viewers (A, B, E); none to C or D |
| Blocks and notes: create, edit, delete | Passed: once each to A, B and E; none elsewhere |
| Move Branch 1 → Branch 2 | Passed: Branch 1 gets only `{id, clinic}`; Branch 2 gets the record |
| Server restart | Passed: sockets close, reconnect and refetch; the change made while down appears |
| Branch Manager loses Branch 2 | Passed: events stop at once; Branch 2 Staff still receive them |
| Staff deactivated | Passed: sockets closed, no later events, no reconnect |
| Other customer, whole run | Passed: 0 calendar or occupancy events |
| D-1 private block across workers | Passed (§4) |
| SEC-36 across processes | Passed (§3) |

**The same console error in every browser:** "SyntaxError: Unexpected token '<'". It was also present in the morning run. It comes from the planned server-restart step: while the backend is down, the scratch web server answers API calls with `index.html`.

**Not tested:**
- production Redis under load;
- Redis restarts;
- group expiry on long-lived sockets.

These are **Requires production confirmation**.

---

## 9. Performance

- **P2 targets:** see §2. All met.
- **Cost of this round's fixes:**
  - **O-1:** one assignment lookup per booking check (about 1 to 2 queries). On a recurring series this is per date, on top of D-2's lookups.
  - **O-4:** one query fewer on the calendar and list.
  - **S3-D:** none measurable; arrivals stay at 5 queries.
  - **SEC-36:** one user lookup per socket connect, then at most one every 60 s per socket.
  - **O-6:** the rebooking slot list now runs one blocks query and one portal-bookings query per request.
- **Other measurements on this run (unchanged code, for the record):**
  - **The staff list (`/api/users/`):** 60 queries.
  - **The print list:** 309 queries per page.
  - Both are outside P2 scope (F-12 and the print list's invoice check).
- **Production:** not measured. **Requires production confirmation** (§15, timing check).

---

## 10. Security regression

**Tested (local), this run:**

| Item | Suite or check | Result |
|---|---|---|
| R-27 (SEC-23, SEC-24) | `apps.records` | 35 OK |
| R-29 (SEC-26) | `apps.clinical_templates` | 95 OK |
| R-30 S1 (SEC-27) | `test_r30_cross_family_writes` (in `apps.appointments`), `apps.patients` | OK; 161 OK |
| S2 (SEC-30 to SEC-32) | `test_s2_scope_dates` | OK |
| S3-A (Diary writes) | `test_s3a_diary_branch_writes` | 27 OK |
| S3-F (live updates) | `test_s3f_live_update_branches`; live L1 to L13 on Redis | 20 OK; 13 passed |
| S5 (SEC-33, billing) | `apps.billing` | 95 OK |
| S6 (SEC-35, template notes) | `apps.clinical_templates` | 95 OK |
| S7 (SEC-34, letters) | `apps.letters` | 54 OK (1 expected failure, pre-existing and marked) |
| Customer scope helpers | `apps.common` | 35 OK |
| Accounts, messages | `apps.accounts`, `apps.messages` | 183 OK; 4 OK |

**Other areas, reviewed only (the brief's labels, then the S3 proposal's):**

| Brief's label | S3 proposal label | Status | Diary-affecting? |
|---|---|---|---|
| S3-B (patient cases) | S3-C | Open, documented exception (Owner, 2026-12-09) | Indirect: the case picker |
| S3-C (billing) | S3-D | Open, documented exception | No |
| S3-E (letters, documents) | S3-C | Open, documented exception | No |
| S3-G (clean-ups) | S3-G | Open, documented exception | No |
| S4 (SEC-29) | S4 | Open, documented exception: Diary None/View users can still write through the API inside their own branch | **Yes** |
| S3-D Diary portion (arrivals, stats) | S3-B (B-4, B-5) | **Implemented locally** (§6) | Yes |

None of the open items crosses customers; S1, S2 and S5 to S7 hold that boundary. No fix in this report widens any scope.

---

## 11. Build, lint and migrations

| Check | Command (from the app folder) | Result |
|---|---|---|
| Django system check | `manage.py check` | Passed: no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | Passed: No changes detected. **No new migration** |
| Backend suites | One app per command (§10), 4:36 PM to 4:58 PM; `apps.appointments` rerun after the last test change: **229 OK (8:01 PM)**; `apps.notifications` and `apps.clinics` have 0 tests | Passed |
| New tests | `test_final_diary_hardening` 34 OK, `test_sec36_personal_sockets` 4 OK | Passed |
| Frontend build and typecheck | `npm run build` (`tsc -b` then `vite build`) | Passed |
| Frontend tests | `npm test` | Passed: 31 of 31 |
| Lint | `npm run lint` | 511 problems (475 errors, 36 warnings), the same as before. The two frontend files changed in this round have the same counts as at `HEAD` (2 and 18, all pre-existing) |
| Whitespace | `git diff --check` | Clean |

**Log lines in the runs:** "Migration complete! Created 0 Practitioner profiles." (a data migration message), the staticfiles manifest notice in `apps.patients`, and the injected-failure lines in `apps.patients` and `apps.billing`. All are pre-existing and expected.

---

## 12. Integrations

**Code search (2026-12-09)** of `frontend/src`, `backend/apps`, `backend/config` and `android/` for `available_slots`, `appointments/calendar`, `today-arrivals`, `daily_stats`, `check_recurring_availability`, `create_recurring`, `rebook/`, `/edit/` and the portal slot paths:

| Consumer | Finding |
|---|---|
| Frontend | Uses the calendar, arrivals, stats, recurring, edit and rebook endpoints from `appointment.api.ts`, `rebook.api.ts`, `ArrivalsList.tsx`, `RebookCalendar.tsx` and the portal calendar. No `available_slots` caller |
| Backend | `generate_available_slots` (a function, not the removed endpoint) is used by the portal and rebooking slot views. Rebooking links are generated in emails, SMS and the gateway service |
| Android | Calls only `gateway/…` endpoints (queue, devices, webhooks). No appointment, calendar or availability calls |
| External scripts, other services, saved Postman collections, partner integrations | **Not verifiable from the repositories.** Owner confirmation item (§16) |

**API changes an external caller could notice:**
- a practitioner at an unassigned branch is now 400;
- archived and inactive records appear in lists;
- arrivals and `daily_stats` are branch-scoped for non-Owners;
- rebooking may answer `invalid_time` or `not_bookable`.

---

## 13. Remaining security issues

| Item | Severity | Status | Blocks this release? |
|---|---|---|---|
| SEC-29 / S4: feature permissions not enforced on the server (Diary None/View writes inside the own branch) | High | Documented exception (Owner, 2026-12-09) | No (Owner decision) |
| S3-C, S3-D billing, S3-E, S3-G (proposal's labels) | Low to Medium, inside one customer | Documented exceptions | No |
| Account switch (A1), sign-out across tabs, sessions after a password change | Critical / High | Open, outside the Diary | Not by this release; tracked in the roadmap |
| Cloudinary public delivery (R-26) | High | Deferred (Owner, 2026-12-07) | No |
| Concurrent booking of one slot (R-08) | Medium | Open: two simultaneous requests can both pass the overlap check | No |

**Diary-affecting:** SEC-29 (Diary writes by None/View users) and R-08. Both are pre-existing and unchanged.

**Not described as fixed:** everything in this table.

---

## 14. Deployment order

Owner decision (2026-12-09): **security first, then P2, backend before frontend.**
- **Repositories:** backend on Render from `elpisoft/PMS`; frontend on Vercel from `jeremiahpantaras/PMS`.
- **No migrations and no new environment variables.**
- **Redis:** the same channel layer. SEC-36 uses the existing `live_access_<user>` groups.

**Deploy 1: security backend**
- **Contents:**
  - the four local commits (`9a1afa0`, `6b13fbb`, `ded3d69`, `28a5aec`);
  - a D-1 commit: `calendar_events.py`, `appointments/consumers.py`, `test_block_event_visibility.py`, `test_s3f_live_update_branches.py`;
  - a SEC-36 commit: `live_access.py`, `notifications/consumers.py`, `messages/consumers.py`, `test_sec36_personal_sockets.py`.
- **Why these split cleanly:** these files hold no P2 change. The O-1 fixture line in the S3-F test is harmless without O-1.
- **Steps:**
  1. **Preflight:** the Owner runs the 30-line check (audit §14.1); Claude does not run it.
     - Any D, P, C, B, N or U line not 0: stop.
     - Any I, L or CN line not 0: report it to the privacy contact the same day.
  2. Commit D-1 and SEC-36 (Git steps below). Push `main` to `elpisoft/PMS`, wait for Render, then push to `jeremiahpantaras/PMS`.
  3. Verify with smoke parts 1 and 2 (§15) and the R-27 and R-29 checks.

**Deploy 2: P2 plus the Diary hardening (backend, then frontend)**
1. **O-1 / O-4 counts:** the Owner runs the 5-line check (audit §14.17).
   - O1a not 0: those future appointments will refuse moves and time changes until the practitioner is given an assignment at that branch, or the appointment is reassigned. Review them first.
   - O1b not 0: those practitioners stay bookable only at their home branch.
   - O1c not 0: legacy schedule rows exist. Tell Claude before deploying.
   - O4a and O4b are information: that many appointments will reappear in the Diary.
2. **Backend commit:**
   - `apps.py`, `availability_service.py`, `practitioner_cache.py`, `serializers.py`, `views.py` (appointments);
   - `accounts/utils/schedule.py`, `billing/views.py`;
   - `patients/models.py`, `patients/serializers.py`, `patients/views.py`;
   - tests: `test_p2_calendar.py`, `test_recurring_booking_checks.py`, `test_final_diary_hardening.py`, `test_r30_cross_family_writes.py`, `test_s2_scope_dates.py`, `test_s3a_diary_branch_writes.py`.
3. Push to `elpisoft/PMS` and wait for Render.
4. **Endpoint smoke with the old frontend:**
   - the Diary opens;
   - arrivals show only the user's branches;
   - a recurring series over a booked date is refused, and nothing is created.
5. **Frontend commit:**
   - the 15 P2 files: `Calendar.tsx`, `Diary.tsx`, `appointment.api.ts`, `AddDragEventModal.tsx`, `AddEventModal.tsx`, `EventViewModal.tsx`, `useAppointments.ts`, `useBlockAppointments.ts`, `useCalendarData.ts`, `useCalendarSocket.ts`, `useClinicUsers.ts`, `useDailyStats.ts`, `useNotes.ts`, `diaryQueries.ts`, `store/auth.store.ts`;
   - plus `AddRecurringAppointments.tsx`, `AppointmentModal.tsx`, `AppointmentView.tsx`, `useAppointmentEdit.ts`.
   - **Not the A2 files:** `App.tsx`, `RouteChunkBoundary.tsx`, `chunkLoadRecovery.ts`, `Hero.tsx`, `manual-registry.ts`, `public/assets/hero-bg/`.
   - Push to `jeremiahpantaras/PMS` and wait for Vercel.
6. Run smoke parts 1 to 4 and the timing check (§15).

**Rollback:** revert in Render or Vercel. Roll back the frontend before the backend for Deploy 2. No data migration is involved.

**Copy-paste Git steps for the Owner (one check each):**
1. `git status --short` — check: nothing staged; `.claude/settings.json` untracked.
2. `git log --oneline origin/main..main` — check: exactly `28a5aec`, `ded3d69`, `6b13fbb`, `9a1afa0`.
3. `git add backend/apps/appointments/calendar_events.py backend/apps/appointments/consumers.py backend/apps/appointments/test_block_event_visibility.py backend/apps/appointments/test_s3f_live_update_branches.py` — check: `git diff --cached --name-only` lists exactly these 4 files.
4. `git commit -m "Live Diary: block events follow block visibility (D-1)"` — check: `git show --stat HEAD` lists those 4 files only.
5. `git add backend/apps/appointments/live_access.py backend/apps/notifications/consumers.py backend/apps/messages/consumers.py backend/apps/appointments/test_sec36_personal_sockets.py` — check: `git diff --cached --name-only` lists exactly these 4 files.
6. `git commit -m "Close personal sockets on deactivation (SEC-36)"` — check: `git show --stat HEAD` lists those 4 files only.
7. After a clean preflight: `git push origin main` (backend repository), then push the same `main` to the frontend repository. Check: `git ls-remote origin refs/heads/main` prints the new commit id.
8. **For Deploy 2:** stage the backend list above, commit ("P2 and Diary hardening: backend"), push, smoke. Then stage the frontend list, commit ("P2 and Diary hardening: frontend"), push. Before each commit, check that `git diff --cached --name-only` shows no A2 file and not `.claude/settings.json`.
9. **The docs** (`docs/development/*`) can go in their own commit after Deploy 2.

---

## 15. Smoke procedures

**Production smoke conditions (from the brief):**
- only a dedicated test account or test clinic;
- no real patient information;
- SMS and email disabled or redirected to a test inbox;
- nothing deleted or cleaned up in production without separate approval;
- Claude does not access production.

**Part 1, roles:**
- **Owner:** every branch.
- **Staff:** create and cancel in the own branch; another branch is not offered.
- **Branch Manager:** a view-only branch has no slot menu or drag.
- **Practitioner:** the Diary opens on their own column.
- **Finance / Read-only:** current behaviour (documented exception).

**Part 2, security:**
- Staff cannot book in another branch (403).
- **Two browsers:**
  - a Branch 1 booking appears for Branch 1 Staff within about 2 s; a Branch 2 booking does not;
  - a "Myself only" block by user A does not appear for user B of the same branch; an "All users" block does.
- **Deactivating a test user** signs out their open Diary, notifications and chat (no new notifications arrive).

**Part 3, P2:**
- a busy week and month are complete; the notice appears only over 3,000;
- details open in about half a second (Estimate);
- live create, edit, cancel, check-in, block and note;
- catch-up after a dropped connection;
- sign-out isolation.

**Part 4, hardening:**
- **Arrivals:** Branch 1 Staff see only Branch 1 arrivals; the Owner sees all. A test appointment marked arrived and then cancelled leaves the list.
- **O-1:**
  - booking a test practitioner at a branch where they have no hours is refused with "not assigned to work at …";
  - changing the practitioner in the appointment panel shows the same message;
  - a notes edit still saves.
- **O-4:** archive a **test** client with a future test appointment. The appointment stays visible, a new booking for that client is refused, and restoring the client allows booking again.
- **Recurring:** a test series over a booked date is refused, and the toast says nothing was booked.
- **Rebooking:** open a **test** rebooking link. The slots respect blocks, and a past date is refused.

**Timing:** in the browser's Network tab, record the calendar request time and size for a busy week, with the date and a 12-hour time.

**Manual browser and device checklist (not run here; result Pending):** on Safari (macOS), iPad Safari, Firefox and Edge, do the following and note the browser version:
- open the Diary;
- switch branch and week;
- open details;
- drag one test appointment;
- watch one live update from a second device;
- check the arrivals panel;
- check that times show as 12-hour (for example 4:27 PM).

---

## 16. Owner actions

| # | Action or decision | Status |
|---|---|---|
| 1 | Run the 30-line count-only preflight before Deploy 1 ([audit §14.1](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#141-count-only-production-check-for-the-owner-to-run-not-run-by-claude)) | **Open** |
| 2 | Run the 5-line O-1 / O-4 counts before Deploy 2 ([audit §14.17](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1417-o-1-and-o-4-release-counts-2026-12-09)); review O1a and O1b | **Open** |
| 3 | Confirm that no external script or service calls `available_slots`, the block calendar without dates, or relies on whole-family arrivals or `daily_stats` | **Open** |
| 4 | Run the manual browser and device checklist (§15) | **Open** |
| 5 | Production smoke with a test account or clinic, SMS and email off or redirected | **Open** (conditions approved in the brief) |
| 6 | Commit and push in the order of §14 | **Open** |
| 7 | O-2 (drag tooltip in view-only tabs) and O-3 (a refused drag shows only "Failed to reschedule.") | Optional follow-up; not in this brief |
| 8 | SEC-29 / S4 schedule | Documented exception; recommended next security item |
| — | D-2 all-or-nothing, O-1 rule, SEC-36, O-4 to O-6, S3-D, SEC-29 exception, security-first order | **Decided 2026-12-09** |

---

## 17. Risks

- **Nothing is verified in production.** That includes R-27 and R-29, which are already pushed.
- **O-1 can refuse work that used to be accepted.** If production holds appointments or habits that rely on a practitioner working at a branch without an assignment, staff will see "not assigned" on moves and new bookings there. Mitigation: the O1a and O1b counts before Deploy 2, then add assignments.
- **O-4 brings back appointments that were hidden.** Clinics may see appointments of archived clients or former practitioners they had forgotten. O4a and O4b give the numbers in advance.
- **S3-D narrows arrivals for branch users.** A front desk that watched other branches' arrivals will no longer see them, unless it is given those branches.
- **SEC-36 closes chat and notifications at once** for a deactivated user. That is intended.
- **Safari and iPad are not tested.**
- **Production Redis** under load is not tested.
- **Concurrent bookings (R-08)** can still double-book within the same instant.
- **The legacy schedule table:** if O1c is not 0, its rows give hours at every assigned branch.

---

## Conclusion

**READY SUBJECT TO SPECIFIED RELEASE CHECKS.**

**Why not "Ready":**
- the count-only checks, the production smoke and the Safari/iPad checks have not run;
- nothing is committed or deployed yet.

**Why not "Not ready":**
- every approved fix is implemented, and covered by tests that fail without it;
- every P2 target is met on fresh measurements;
- the full regression passed on a two-worker Redis stack, apart from three known, explained items;
- the remaining security gaps are pre-existing, inside one customer, and accepted by the Owner.

**The checks:**
1. Both count-only checks are run by the Owner. They are clean, or their non-zero results are reviewed as described in §14.
2. Deploy 1 (with D-1 and SEC-36) is live and verified before Deploy 2.
3. Deploy 2 goes backend first, then frontend, without the A2 files.
4. Smoke parts 1 to 4, the timing check and the manual browser checklist pass.

Nothing was committed, pushed or deployed. Production was not accessed.
