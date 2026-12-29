# Malasakit performance audit (2026-12-07)

**Status:** Proposed. Read-only audit, 2026-12-07. Nothing in this document is implemented or approved; implementation waits for the owner's review.
**Code baseline:** `c07e8d3` (`main`, same as `origin/main`). The working tree had documentation changes only.
**Relationship to earlier notes:** this document consolidates and re-verifies the [2026-12-04 performance audit](performance-audit/PERFORMANCE_AUDIT_FINDINGS.md). Earlier findings keep their ids (F-01 to F-27); new findings start at F-28. The 2026-12-04 measurements stay valid where the code has not changed. Current status and order of work: [PROJECT_STATUS_AND_ROADMAP.md](PROJECT_STATUS_AND_ROADMAP.md) §7 and §10.
**Update (2026-12-08):** F-12, F-24 and F-35 were revalidated on the current tree, with Diary batches and targets, in the [P2 Diary optimization proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) (Proposed). All three are still present. The proposal adds that following `next` under the current appointment ordering repeats and skips rows.
**Update (2026-12-08, P2-0):** that ordering defect is fixed and tested locally; committed as `28a5aec` (2026-12-09 check), deployment not confirmed. Superseded (2026-12-09): "in the working tree … not committed or deployed". `GET /api/appointments/` now always ends its order with the appointment id, through the new `StableOrderingFilter`. 16 new tests pass; the same tests fail with the old ordering. F-02, F-12, F-24 and F-35 themselves are unchanged: the Diary still reads one page, and the per-row queries remain.
**Update (2026-12-09, P2 implementation):** F-12, F-24, F-35, F-48, F-49, F-50 and F-54, plus the practitioner-list parts of F-17 and F-44, are fixed in the working tree and tested locally on synthetic data; not committed, deployed or production-verified. Appointment list page 209 → 11 queries; new Diary calendar endpoint 8 queries for a complete branch week or month (week 86,557 B, was 152,866 B); arrivals 149 → 5 queries and 38,987 → 8,524 B; blocks calendar 36 → 7; notes 5 queries for the whole range. Details and the targets table: [P2 proposal §14](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md). The print list (309 queries per page) is unchanged.

**Method**
- Read the backend, frontend and deployment configuration at the baseline commit.
- Ran a throwaway, read-only static scan (a Python `ast` script in a scratch folder) for ORM calls inside serializer methods and loops. It found 30 serializer-method and 37 loop candidates, each checked by hand; only confirmed cases are reported.
- Built a copy of the frontend in a scratch folder to measure bundle sizes (§5).
- **Not done:**
  - no database was touched (development, scratch or production);
  - no `.env` file was read;
  - no request was sent to production;
  - no source or configuration file was changed, no dependency added and no migration run;
  - no Git command was run except `git status`.
- Query counts marked *Measured (scratch, 2026-12-04)* come from the earlier audit's scratch database (24 appointments, 36 notes, 20 users, 12 clinics) and were not re-run. Query counts do not depend on the machine. The earlier timings do, so they are not used here.

**Evidence labels**

| Label | Meaning | Equivalent in PROJECT_STATUS |
|---|---|---|
| **Confirmed (code)** | Follows directly from the current code | Verified / Code review |
| **Measured (build, 2026-12-07)** | Measured in this audit's scratch production build | Verified |
| **Measured (scratch, 2026-12-04)** | Measured by the earlier audit; the code involved is unchanged | Reproduced |
| **Potential** | Plausible from the code, but the production cost depends on data, traffic or settings not visible here. **Needs production profiling or an owner check before work starts** | Suspected / Requires production confirmation |
| **Unverified** | A hosting fact this audit could not check | Requires production confirmation |

**Priority scale**
- **Critical:** users see wrong or missing data, or there is a likely path to an outage, at today's scale.
- **High:** a confirmed large cost on the busiest screens, on every request or on first load; or a production risk with a wide blast radius.
- **Medium:** a confirmed cost that grows with data or sits on less-used screens; or a potential issue worth measuring soon.
- **Low:** hygiene, small gains, or speculative.

The 2026-12-04 audit used P0 to P3. Roughly, P0 = Critical, P1 = High, P2 = Medium and P3 = Low. §8 lists the findings whose rank changed.

---

## 1. Executive summary

- **There is still no production performance number.** Response times, CPU, memory, database connections, Redis memory and Core Web Vitals are all unmeasured. Every *Potential* finding needs that data, so measurement (R-07) is an early step of the roadmap.
- **The most serious problem is missing data, not speed (F-02, Critical).** Several screens read only the first page of a list.
  - The calendar asks for 200 appointments, but the API returns at most 100. The branch filter runs in the browser after that cut, so on a busy week or in a multi-branch clinic, booked slots can look free.
  - Clinical-note lists stop at 20.
  - The new-invoice product picker asks for 500, and the appointment modal's patient list and the patient invoices page ask for 1,000. All of them get at most 100.
- **The largest server costs (Confirmed):**
  - the appointment serializer runs about two queries per appointment (F-12). The calendar uses it, and so does the arrivals list, which the Diary polls every 30 seconds (F-35);
  - note lists return the full decrypted note content (F-13);
  - invoices, messaging and notifications get more expensive as history grows (F-16, F-28, F-29);
  - reports aggregate in Python, and nothing in the reports app is cached (F-30).
- **The largest browser costs:**
  - every page loads one 5.55 MB JavaScript file (1.48 MB compressed), with no route splitting (F-04, Measured 2026-12-07);
  - the public landing page's hero image is a 15.4 MB, 6000×4000 PNG (F-37);
  - web fonts block rendering (F-05), and the loading screen waits for every image, then adds 0.8 s (F-34).
- **Production risks:**
  - booking, cancellation and patient-creation requests send email synchronously, with no SMTP timeout (F-32);
  - if Redis is unreachable, every authenticated API request fails, because the subscription middleware does not guard its cache read (F-33);
  - appointment reminders have three triggers (Celery beat, django-crontab and an HTTP webhook), and which of them actually run is unknown (F-26);
  - the Render region is unknown, and every API call crosses origins, so network round trips may dominate (F-25, F-14).
- **Quick wins that need no new dependency:**
  - skip the subscription middleware's user lookup on read requests, and guard its cache calls (F-14, F-33);
  - resize and convert the hero image (F-37);
  - serve the arrivals poll with a light serializer (F-35);
  - set an SMTP timeout (F-32);
  - poll notifications only while the socket is down (F-08);
  - autosave only when the note changed (F-10);
  - remove the loading screen's extra 0.8 s (F-34);
  - enable Django's built-in GZip after checking what Render already does (F-39).
- **Outside this audit's scope, but fix it first:** a new cross-clinic gap in archived clinical notes, **SEC-26** (High, code review; §1.1). Proposed fix: **R-29**, before any optimisation.

**Findings by priority** (47 ids; F-01 and F-03 were already fixed):

| Priority | Count | Ids |
|---|---:|---|
| Critical | 1 | F-02 |
| High | 12 | F-04, F-09, F-12, F-13, F-14, F-24, F-25, F-26, F-32, F-33, F-35, F-37 |
| Medium | 20 | F-05, F-06, F-07, F-08, F-10, F-15, F-16, F-20, F-22, F-23, F-28, F-29, F-30, F-31, F-34, F-36, F-38, F-39, F-40, F-42 |
| Low | 12 | F-11, F-17, F-18, F-19, F-21, F-27, F-41, F-43, F-44, F-45, F-46, F-47 |
| Fixed | 2 | F-01, F-03 (Phase 0, deployed 2026-12-06, owner-reported) |

### 1.1 Outside the performance scope: security and correctness observations

These were found while reading code for performance. They are recorded here and in PROJECT_STATUS; none was fixed.

**SEC-26 (new): archived clinical notes are not scoped to the clinic.** High. Code review; not reproduced.

**Update (2026-12-07):** fixed by R-29 (tests pass on a scratch test database; committed as `4d298c8` and pushed; production deployment not confirmed). The new tests fail against the old code, which confirms the behaviour described below. Details: [PROJECT_STATUS R-29](PROJECT_STATUS_AND_ROADMAP.md#10-prioritized-roadmap) and [FEATURES.md](FEATURES.md#clinical-notes-archive-and-restore-r-29-2026-12-07).
- **Archived list.** `ClinicalNoteViewSet.archived` (`backend/apps/clinical_templates/views.py:263-288`, `GET /api/clinical-templates/notes/archived/?patient=<id>`, called by `frontend/src/features/clinical-template/clinical-templates.api.ts:144`):
  - filters only on `is_deleted=True` and `patient_id`, with `IsAuthenticated` and no clinic or branch scope;
  - so any signed-in user of any clinic can list another clinic's archived notes by patient id, and patient ids are sequential integers.
- **What another clinic sees.** The note text is **not** returned: `get_decrypted_content` (`backend/apps/clinical_templates/serializers.py:283-304`) checks the clinic family, and `content` is write-only (line 83). The response still includes:
  - the patient's name;
  - the appointment date, time, service and practitioner;
  - the template name, status and amendment reason;
  - the body-chart annotation strokes (`chart_annotation_data`, stored unencrypted, `models.py:236-238`);
  - the author's name, email and phone.
- **Branches.** Inside one clinic family, the action also ignores branch restrictions, and there the note text is returned.
- **Restore.** `ClinicalNoteViewSet.restore` (`views.py:213-261`) loads `ClinicalNote.objects.get(pk=pk, is_deleted=True)` with no scope and checks only `is_owner` or superuser. Any clinic's Owner can therefore restore another clinic's archived note by id, and an audit-log row is written against that note.
- **Why it was missed.** R-27 covered the legacy `records` viewset, not this one.
- **Proposed fix: R-29.** Route both actions through the viewset's scoped `get_queryset()` logic (clinic family plus branch restrictions), and add R-27-style sentinel tests. Small; no migration.

**Other observations**

| Observation | Severity | Evidence | Proposed |
|---|---|---|---|
| **"Today" in UTC.** There are 23 uses of `timezone.now().date()` in 10 non-test files, 12 of them in `backend/apps/reports/views.py`, against 6 uses of `timezone.localdate()`. With `TIME_ZONE = 'Asia/Manila'` and `USE_TZ = True`, `timezone.now()` is UTC. From midnight to 8:00 AM Manila time, these lines therefore compute yesterday as "today". Affected: dashboard counts, report defaults, the reminders command, billing and the gateway | Medium (correctness) | Confirmed (code) | Use `timezone.localdate()`; add tests at 7:30 AM Manila time. Do it with F-30 |
| **Notification badge counts the whole clinic.** `NotificationViewSet.unread_count` (`backend/apps/notifications/views.py:153-167`) counts all of the clinic's notifications minus the user's reads. It ignores the recipient and role filters that `get_queryset` applies, so non-Owners see an inflated number | Low (correctness) | Confirmed (code) | Fix with F-29 |
| **Arrivals list ignores branch restrictions.** `AppointmentViewSet.today_arrivals` (`backend/apps/appointments/views.py:1353-1387`) returns every branch of the clinic family, including to branch-restricted users. This stays within one customer | Low (needs a product decision) | Confirmed (code) | Decide the intended scope; fix with F-35 |
| **Clinician performance reads the legacy role.** `ReportViewSet.clinician_performance` (`backend/apps/reports/views.py:2833+`) checks `getattr(user, 'role', '') == 'PRACTITIONER'`, not the multi-role `roles` list. Users with several roles may get the wrong view | Low (needs review) | Confirmed (code) | Review with F-30 |
| **Reminder webhook takes its secret in the URL.** `TriggerRemindersWebhookView` (`backend/apps/appointments/views.py:2625-2683`) accepts the cron secret as `?secret=` as well as in the `Authorization` header. Query strings are written to access logs | Low | Confirmed (code) | Accept the header only, once the caller is known (F-26) |

---

## 2. Current application architecture

### 2.1 Request path

```
Browser: React single-page app, served by Vercel
   |  HTTPS, cross-origin. Every API call carries an Authorization header,
   |  so browsers send a CORS preflight for each new URL.
   v
Render web service (Starter plan, owner-confirmed; region Unverified)
   Gunicorn 23 -> 2 UvicornWorker processes (ASGI). timeout 120 s, max_requests 1000 +/- 100
   Sync Django middleware -> SubscriptionMiddleware (authenticates the JWT itself) -> DRF view
   Sync views run in a thread per request (asgiref ThreadSensitiveContext)
   |                |                       |                    |
   v                v                       v                    v
PostgreSQL       Redis (Key Value          Cloudinary           SMTP and the SMS gateway
(Basic-256mb).   Starter): cache,          (media files;        (some are called
New TLS          Channels layer, Celery    R-26 deferred)       synchronously inside
connection per   broker and results,                            requests)
request          OTP and throttle state
```

### 2.2 Components

| Layer | Current state | Performance notes | Evidence |
|---|---|---|---|
| Web server | `backend/gunicorn.conf.py`: `workers` from `WEB_CONCURRENCY`, default 2 (:25); `UvicornWorker`; `timeout = 120` (:35); `graceful_timeout = 30` (:41); `max_requests = 1000`, jitter 100 (:59-60). The repository has no `Procfile`, `render.yaml` or build script, so the start command lives in the Render dashboard | The 2 processes serve HTTP and WebSockets together. The 120 s timeout is a worker heartbeat; it probably does not stop a blocked view thread (F-32) | Confirmed; start command Unverified |
| Django and API | Django 5.2.7, DRF, SimpleJWT (access 10 h, refresh 7 days, rotation with blacklist), Channels 4.3.2 with `channels_redis`. Size: 20 apps, 51,548 lines of Python excluding migrations and tests; `reports/views.py` alone is 3,125 lines | — | Confirmed |
| Middleware | `backend/config/settings.py:112-123`. No `GZipMiddleware`. `SubscriptionMiddleware` resolves the user for every `/api/` request | F-14, F-39 | Confirmed |
| Database | PostgreSQL through `psycopg2-binary` 2.9.10. `CONN_MAX_AGE = 0` (required under ASGI without a pool), `CONN_HEALTH_CHECKS`, SSL, `connect_timeout` 10 s, TCP keepalives. No `statement_timeout` | A new TLS connection per request (F-20); no query time limit (F-45) | Confirmed |
| Cache | Django's built-in `RedisCache`, 5 s socket timeouts (`settings.py:126-146`). Cached: services list, branches (per user) and practitioners, 5 min each; subscription status, 60 s | Callers do not catch cache errors (F-33). The existing caches are clinic-scoped and invalidated on writes; keep them | Confirmed |
| Background work | Celery 5.6.3 (Redis broker and results) with django-celery-beat; django-crontab with 7 jobs (`settings.py:235-251`); the HTTP reminder webhook; 4 daemon-thread email sends | Which schedulers run on Render is unknown (F-26) | Confirmed (code); Render services Unverified |
| PDF and file work | WeasyPrint 63.1 (invoices), xhtml2pdf 0.2.17 (letters), openpyxl (patient import), all inside web requests | CPU- and memory-heavy (F-40) | Confirmed |
| Pagination | `config.pagination.StandardPagination`: 20 per page, `max_page_size = 100` (`settings.py:351-352`). `PatientPagination`: 10, maximum 100 | A caller that asks for more silently gets 100 (F-02) | Confirmed |
| Throttling | `ScopedRateThrottle`, with rates only for `user_sms` and `public_ai_chat` | Other public endpoints have no rate limit (F-46) | Confirmed |
| Frontend | React 19.2, Vite 7.2, TypeScript 5.9, Tailwind 4.1, React Router 7.13, TanStack Query 5.90 with a default `QueryClient` (`src/lib/queryClient.ts`), Zustand, axios. Heavy libraries: Tiptap, Recharts, Leaflet, Konva, jsPDF, html2canvas and html2canvas-pro, motion. Size: 561 TypeScript files, 121,185 lines; 49 dependencies and 20 dev dependencies | No route splitting (F-04). Most data loading is `useEffect` plus axios (302 `useEffect`, 36 `useQuery`), not TanStack Query (F-09) | Confirmed; Measured (build) |
| Static hosting | Vercel. `vercel.json` has only the single-page-app rewrite; `@vercel/analytics` records page views | No cache-header rules (F-38). `frontend/public/` is 287 MB (videos, a 10.7 MB Android APK, images) | Confirmed; edge behaviour Unverified |
| Real time | 5 WebSocket hooks. Polling: notification badge every 60 s, arrivals every 30 s, SMS gateway device page every 15 s, pairing modal every 2 s, plus socket pings | Sockets reopen when the layout remounts (F-06) | Confirmed |

### 2.3 Constraints every optimisation must respect

- **R-27 tenant isolation stays intact.**
  - `record_clinic_scope` and `user_clinic_family` (`backend/apps/common/clinic_scope.py`) return lazy querysets that run as SQL subqueries, so they cost no extra round trips.
  - `limit_related_fields` builds its querysets lazily; they are evaluated only on writes.
  - Query optimisations go after the scope filter in `get_queryset()`, never instead of it. Every changed endpoint keeps, or gains, a cross-clinic sentinel test.
  - The same applies to the clinic-family and branch scoping in appointments, billing and clinical notes (`validate_branch_access`, `validate_diary_branch`, the `main_clinic` filters).
- **R-26 stays deferred:** no change to Cloudinary storage or delivery in this phase.
- **No new dependency without approval.** Built-in options come first:
  - backend: Django `GZipMiddleware`, `timezone.localdate()`, `assertNumQueries` and a `Server-Timing` header;
  - frontend: the browser's `PerformanceObserver`, Vite `build.rollupOptions.output.manualChunks` and `React.lazy`.
  Options that need a new package are marked **(needs approval)**.
- Times shown to users stay in 12-hour format.

---

## 3. Backend findings

The 2026-12-04 measured costs (Owner account, scratch database) remain the reference: [measured endpoint costs](performance-audit/PERFORMANCE_AUDIT_FINDINGS.md#measured-endpoint-costs). The code behind each of them is unchanged.

### F-12: Appointment serializer runs about two queries per appointment
**High · Confirmed (code); Measured (scratch, 2026-12-04) · Fixed locally 2026-12-09 (P2b; not committed or deployed)**. Superseded (2026-12-09): "Open, re-verified 2026-12-07"
- **File:** `backend/apps/appointments/serializers.py`, used by `AppointmentViewSet` (`backend/apps/appointments/views.py:71-195`).
- **Function / component:** `AppointmentSerializer`:
  - `get_case_session_number` (148-160);
  - `_get_session_stats` (163) and `get_session_limit_source` (183);
  - `get_is_covered_by_package` (96-100);
  - `get_package_invoices_count` (121-124).
- **Evidence:**
  - `get_case_session_number` looks for `patient_case._ordered_case_appointments`, which nothing sets, so it falls back to one query per row for the case's appointment ids.
  - `_get_session_stats` calls `SessionEngine.get_session_stats` per row.
  - Measured: 44 queries for 17 calendar rows (case appointment list 17×, session-stats COUNT 13×). At the 100-row cap this is roughly 200 or more queries per calendar load.
  - `get_has_invoice` (126-146) already uses the prefetched invoices; it is not part of the problem.
- **Recommended solution:**
  - Compute session numbers for every case on the page in one query, over all of each case's appointments (a window function or ordered ids), with the same status rules as today. Pass the result to the serializer through its context.
  - Compute session stats per case once per page.
  - Remove `session_limit_source` from list responses if no list screen shows it (check the frontend first).
  - **Tests:** the same `assertNumQueries` count for 10 and 100 appointments; identical session numbers before and after; R-27 and branch sentinel tests unchanged.
  - **Roadmap:** R-09, coordinated with R-05 (same code).

### F-13: Clinical note lists return full decrypted content
**High · Confirmed (code); Measured (scratch, 2026-12-04) · Open, re-verified 2026-12-07**
- **Files:** `backend/apps/clinical_templates/views.py`, `backend/apps/clinical_templates/serializers.py`.
- **Function / component:**
  - `ClinicalNoteViewSet` (views 119-177) uses `ClinicalNoteSerializer` for both list and detail; it has no `get_serializer_class`.
  - `get_decrypted_content` (serializers 283-304) decrypts every note in every list.
  - The list queryset prefetches `versions` and `versions__created_by` for every row.
- **Evidence:** measured 1,122 KB for 4 notes (`GET /api/clinical-templates/notes/`), because note content can include base64 images. Phase 0 removed the logging and the extra COUNT query, not the payload.
- **Recommended solution:**
  - A summary serializer for `list`: id, patient, practitioner, date, status, template name and signature fields, with no content and no versions. Keep the full serializer for `retrieve`.
  - The frontend loads the full note when one is opened. First check which fields each list caller shows: the client profile, the notes page and the workspace timeline.
  - Result: less decryption work, smaller responses and less patient data on the wire.
  - **Roadmap:** R-09.

### F-15: Permission checks run one query per feature
**Medium · Confirmed (code); Measured (scratch, 2026-12-04) · Open**
- **File:** `backend/apps/accounts/models.py`.
- **Function / component:** `User.get_permission` (366-371), `get_permissions_dict` (373), `has_feature_permission` (681-712), `get_managed_branches` (732-756).
- **Evidence:**
  - For users in a permission group, each feature check runs its own query.
  - `GET /api/users/me/` used 6 queries for an Owner, 13 for a Branch Manager and 11 for a Practitioner.
  - The users list repeated feature-permission lookups 8 times.
- **Recommended solution:**
  - Load the user's permission rows once per request, memoised on the user object, and reuse them in `has_feature_permission`.
  - Optionally, cache per permission group with a version key that changes when the group is edited.
  - **Roadmap:** R-19.

### F-16: Other per-row query patterns
**Medium · Measured (scratch, 2026-12-04); causes Confirmed (code) · Open**
- **Files and functions:**
  - **Invoices.** `backend/apps/billing/serializers.py`, `InvoiceSerializer`:
    - `get_is_package_invoice` (70) runs `exists()` per row;
    - `get_payments` (79) re-orders the prefetched `payments`, which throws the prefetch away;
    - `case_name` (30) reads `patient_case`, which the viewset does not `select_related` (`backend/apps/billing/views.py:72-77`);
    - `get_previous_outstanding_balances` (108) and `get_patient_previous_outstanding_total` (131) query the patient's other invoices for every row and read each item's `appointment`, so the cost grows with the square of the patient's invoice count.
  - **Users.** `backend/apps/accounts/serializers.py`, `UserSerializer`: per-row permission and branch methods at 246, 300, 305, 321 and 339.
  - **Communication logs.** `backend/apps/notifications/serializers.py`, `CommunicationLogSerializer`: `reply_count` and `attachment_count` (183-184) and `get_clinic_name` (252), each per row.
  - **Clinics.** `backend/apps/clinics/serializers.py`: `get_patient_count` (29-35), per clinic.
  - **Clinical notes and letters (added 2026-12-29).**
    - Notes: `backend/apps/common/clinic_scope.py`, `limit_related_fields` (158), reached through `customer_patients` (57) and `user_customer_clinics` (49). It runs once per note and loads the customer's clinics each time.
    - Letters: `backend/apps/letters/serializers.py`, `get_clinic_profile` (164, 166). It calls `LetterGeneratorService.letterhead_clinic` (`services.py` 226) and `get_clinic_profile` (`services.py` 291), which reads `InvoicePrintSettings.get_for_clinic` (`billing/models.py` 691), once per letter.
- **Evidence:** measured query counts:
  - communication logs: 61 queries for 14 rows;
  - invoices: 42 for 7;
  - users: 31 for 5;
  - patient cases: 21 for 5;
  - block appointments: 15 for 2;
  - contact stats: 13 (one COUNT per contact type).
  - clinical notes list (2026-12-29, scratch, 56 notes): 118 queries on the committed code, 113 of them on `clinics` (two per note);
  - letters list (same data, 29 letters): 118 queries, 58 on `clinics` and 58 on `invoice_print_settings` (two of each per letter). The working tree of the same date gives 120 for each list: client concern 12 adds a fixed two queries (the requests and the revision-period setting), not one per record: the committed code and the working tree were measured on the same 56 notes and 29 letters, and the difference is two queries per list.
- **Recommended solution:**
  - use `annotate(Count(...))` and `Exists(...)` for counts and flags;
  - use `Prefetch('payments', queryset=...order_by(...))`;
  - add `select_related('patient_case')`;
  - compute the previous-outstanding figures once per patient per page, with one grouped aggregate passed through the context;
  - use one `GROUP BY` query for contact stats;
  - add an `assertNumQueries` test for each endpoint;
  - for notes, pass the customer's clinic scope once through the serializer context instead of building it per note; for letters, resolve the letterhead and the print settings once per clinic and branch for the whole page.
  - **Roadmap:** R-19.

### F-17: `print()` and debug logging in request paths
**Low · Confirmed (code) · Partly fixed in Phase 0**
- **Files:**
  - `backend/apps/letters/services.py:277`;
  - `backend/apps/accounts/services/practitioner_deactivation.py:160, 187, 191, 219, 228`;
  - `backend/apps/gateway/services.py:35, 50`;
  - the `[DEBUG Backend]` INFO lines in `AppointmentViewSet.create_recurring` (`backend/apps/appointments/views.py:937+`).
- **Evidence:** these `print()` calls remain after Phase 0. `print()` bypasses the logging configuration and its `ScrubSensitiveFilter`.
- **Recommended solution:** replace them with `logger.debug` and no personal data, and remove the `[DEBUG Backend]` lines. **Roadmap:** R-24, or with the code each one sits in.

### F-28: Messaging runs queries per conversation and loads whole lists and histories
**Medium · Confirmed (code); cost depends on conversation counts (Potential) · New**
- **Files:** `backend/apps/messages/views.py`, `backend/apps/messages/serializers.py`, `backend/apps/messages/models.py`; `frontend/src/features/clinic-messages/hooks/useMessages.ts`.
- **Function / component:**
  - `ConversationViewSet.list` (views 54) and `messages` (114-121) return unpaginated arrays.
  - `unread_count` (169-186) loops over every conversation. For each one it runs `conv.memberships.get(user=...)`, which bypasses the prefetch, and `conv.messages.filter(...).exclude(sender=...).count()`.
  - The serializer's `get_last_message` (74-76) and `get_unread_count` (78-90) query per row.
  - `Conversation.get_other_participant` (models 28-29) runs `participants.exclude(pk=...).first()` per row.
- **Evidence:**
  - With C conversations, the unread count takes about 1 + 2C queries, and the list about 4 queries per conversation.
  - `messages` returns the whole history when a conversation opens; the hook then appends new messages.
- **Recommended solution:**
  - compute unread counts in one annotated query (a filtered `Count`, or a subquery per membership) with the same unread rule;
  - fetch the last message through a `Subquery` or `Prefetch`;
  - paginate `messages` by cursor (newest first, older ones loaded on scroll);
  - paginate or cap the conversation list.
  - Check production conversation counts first.
  - **Roadmap:** R-19 (R-20 for live badges).

### F-29: Notification read state grows without limit
**Medium · Confirmed (code); growth Potential · New**
- **Files:** `backend/apps/notifications/views.py`, `backend/apps/notifications/serializers.py`, `backend/apps/notifications/models.py`.
- **Function / component:**
  - `NotificationViewSet.get_queryset` (views 42-105): the `is_read` filter (95) loads every id the user has ever read.
  - `mark_all_read` (121-149) loads every notification id and every read id into Python sets, then `bulk_create`s the difference.
  - `unread_count` (153-167) counts every notification the clinic has ever had, minus the user's read rows.
  - The serializer's `_get_read_map` (67-83) loads all of the user's read rows on every list request.
  - Indexes exist (models 96-98, 126-128, 295-300). No retention or clean-up job exists.
- **Evidence:**
  - Every one of these operations scales with the clinic's whole notification history, not with what is shown.
  - The badge endpoint is polled every 60 s per open tab and again on every page change (F-06, F-08).
  - The count also ignores the recipient and role filters (§1.1).
- **Recommended solution:**
  - limit the read map to the ids on the current page;
  - compute unread with `~Exists(read row)` over the same filtered queryset as the list, which also fixes the badge;
  - make `mark_all_read` a chunked insert from a queryset, or keep a per-user "read up to" timestamp;
  - add a retention rule, for example deleting notifications and read rows older than N months. The period is an owner decision.
  - **Roadmap:** R-19.

### F-30: Reports and the dashboard aggregate in Python, load full rows and cache nothing
**Medium · Confirmed (code); Measured (scratch, 2026-12-04) for two endpoints; cost at production volume Potential · New**
- **File:** `backend/apps/reports/views.py` (3,125 lines). No cache is used anywhere in the reports app.
- **Function / component:** `ReportViewSet`:
  - `dashboard_metrics` (778-858) runs about 12 separate COUNT queries;
  - `dashboard_analytics` (860+);
  - `clinician_performance` (2833-2990) loops in Python and selects `patient` rows it never uses;
  - `live_occupancy` (3030+);
  - exports and reports that loop in Python, for example `financial_bulk_export` (1676+) and the occupancy reports (about 2163-2360).
- **Evidence:**
  - measured `dashboard_metrics` at 19 queries and `practitioner_performance` at 25 (appointment COUNT 8×, user 6×);
  - about four report endpoints load on each dashboard visit;
  - 12 of the 23 UTC "today" lines are in this file (§1.1).
- **Recommended solution:**
  - combine the counts into one `aggregate()` with `Count(..., filter=Q(...))`;
  - move per-practitioner loops into `values('practitioner').annotate(...)`;
  - drop unused `select_related`;
  - cache dashboard figures per clinic for 60-120 s, with keys that include the clinic family and the branch, so R-27 scoping is preserved;
  - use `timezone.localdate()`;
  - profile the slowest reports on production-like data first (R-07).
  - **Roadmap:** R-19.

### F-31: Recurring bookings repeat the full booking work for every occurrence
**Medium · Confirmed (code) · New**
- **File:** `backend/apps/appointments/views.py`.
- **Function / component:**
  - `AppointmentViewSet.check_recurring_availability` (811-935) queries per date.
  - `create_recurring` (937-1084) works one occurrence at a time. For each one it:
    - creates the appointment, whose `post_save` signal publishes an occupancy update (F-43);
    - serializes it with the full serializer;
    - emits a calendar event (1071).
  - After the loop it serializes the whole series again. There is no `transaction.atomic`.
- **Evidence:** the cost grows with the number of occurrences, with a large constant per occurrence: F-12's per-row queries twice, plus one Redis publish. A failure part-way leaves a partial series.
- **Recommended solution:**
  - validate all dates with one range query per practitioner;
  - create the series inside `transaction.atomic()`, together with R-08's overlap lock;
  - serialize once;
  - send one "series created" calendar event after commit.
  - **Roadmap:** R-08 (integrity) together with R-19.

### F-32: Email is sent synchronously inside requests, with no SMTP timeout
**High · Confirmed (code); latency impact Potential · New**
- **Files:** `backend/apps/appointments/views.py`, `backend/apps/patients/views.py`, `backend/apps/notifications/services/communication_service.py`, `backend/config/settings.py`.
- **Function / component:**
  - `AppointmentViewSet.perform_create` (198-221) calls `send_booking_confirmation` (210) before it responds;
  - `cancel` (398+) sends the cancellation email (445);
  - `bulk_cancel` (478+) sends one email per appointment, in a loop (534);
  - `send_reminder` (1258+) sends at 1283;
  - patient creation sends the welcome email (`patients/views.py:503-504`);
  - the public portal booking sends a confirmation (`patients/views.py:1659-1660`);
  - `_send_email` calls `email.send(fail_silently=False)` (`communication_service.py:136`).
  - `EMAIL_TIMEOUT` is not set, so the SMTP connection has no timeout.
- **Evidence:**
  - Each of these requests waits for the whole SMTP exchange (connect, TLS, send). A slow or unreachable mail server makes booking slow, and `bulk_cancel` multiplies the wait by the number of appointments.
  - Under `UvicornWorker`, Gunicorn's 120 s `timeout` checks the worker's heartbeat, which keeps running while a view thread is blocked. It probably does not bound such a request (Potential; verify on staging).
- **Recommended solution:**
  - set `EMAIL_TIMEOUT` now, for example to 10 s;
  - send email from a Celery task queued with `transaction.on_commit`, with retries. Celery is already installed and configured;
  - make `bulk_cancel` queue one task per email;
  - keep the response independent of whether the email succeeded.
  - This depends on F-26 (confirm a Celery worker runs in production).
  - **Roadmap:** R-11; the timeout can go in step A.

### F-43: Occupancy broadcast on appointment saves, before commit
**Low · Confirmed (code) · New**
- **Files:**
  - `backend/apps/appointments/signals.py`: `broadcast_occupancy_on_status_change` (16-39);
  - `backend/apps/appointments/occupancy_events.py`: `emit_occupancy_update` (36+), with `async_to_sync(channel_layer.group_send)` at 95.
- **Evidence:**
  - Every save of an appointment in an occupancy-relevant status makes a synchronous Redis publish inside the request, not in `transaction.on_commit`.
  - A save that is rolled back still broadcasts.
  - A recurring series publishes once per occurrence.
  - Publish failures are caught and logged (107).
- **Recommended solution:** publish in `transaction.on_commit`, and combine publishes for bulk operations. **Roadmap:** R-19.

### F-44: INFO-level logging in hot paths
**Low · Confirmed (counts); volume Potential · New**
- **Files:**
  - `backend/config/settings.py`, `LOGGING` (467-512): the `apps` logger is at INFO, with a console handler;
  - 195 `logger.info(` calls in application code, including 42 in `accounts/views.py`, 19 in `billing/views.py`, 17 in `appointments/views.py` and 13 in `patients/views.py`.
- **Evidence:** every INFO line is formatted, scrubbed and written to Render's log stream. The volume per request was not measured.
- **Recommended solution:** move routine success messages to DEBUG and keep INFO for business events. Review together with R-25 (staff emails in logs), and check Render's log volume first.

---

## 4. Database findings

No database was queried in this audit. Index findings come from the model definitions and the 2026-12-04 review.

### F-20: A new database connection for every request
**Medium · Confirmed (code); cost Potential · Open**
- **File:** `backend/config/settings.py`, `DATABASES` (about 272-313).
- **Function / component:** `CONN_MAX_AGE = 0`, with `CONN_HEALTH_CHECKS`, SSL required and `connect_timeout` 10 s.
- **Evidence:** every request, including every poll (F-08, F-35), opens and closes a TLS connection to PostgreSQL. The comment in the settings file is right that persistent connections are unsafe under ASGI without a pool. The setup cost per request has not been measured.
- **Recommended solution:**
  - Measure first: R-07 records database time and connection time per request.
  - If the cost is significant, there are two options:
    - Django's built-in pool for psycopg 3 (`"OPTIONS": {"pool": True}`, Django 5.1 and later). **Needs approval:** it replaces `psycopg2-binary` with `psycopg[binary,pool]`.
    - A PgBouncer service. This is an infrastructure change and an owner decision.
  - Check the database plan's connection limit before raising concurrency.
  - **Roadmap:** R-12.

### F-22: The booking overlap check is not safe under concurrent requests
**Medium (integrity) · Confirmed (code) · Open (SEC-12)**
- **Files:** `backend/apps/appointments/serializers.py` (overlap validation); `backend/apps/appointments/views.py` (no `transaction.atomic` or `select_for_update` anywhere in appointments).
- **Evidence:** the code checks for an overlap, then inserts, with no lock. Two simultaneous bookings for one slot can both pass, for example from two receptionists, or two patients on the public booking page.
- **Recommended solution:** a transaction plus a practitioner row lock around the check and the save. Alternatively, an exclusion constraint after existing overlaps are cleaned up (migration; owner approval). **Roadmap:** R-08.

### F-23: A stock adjustment can lose a concurrent update
**Medium (integrity) · Confirmed (code) · Open (SEC-12)**
- **File:** `backend/apps/inventory/views.py`, `ProductViewSet.adjust_stock` (116+).
- **Evidence:** a read-modify-write with no `select_for_update` and no `F()` expression.
- **Recommended solution:** `select_for_update()` on the product row inside `transaction.atomic()`, or an update with `F('quantity_in_stock') + delta`. **Roadmap:** R-08.

### F-18: Indexes cover the main paths; some are duplicated
**Low · Confirmed (code, 2026-12-04 review) · Open**
- **Files:** model `Meta.indexes` across the apps, for example `backend/apps/notifications/models.py:96-98, 126-128, 295-300`.
- **Evidence:** the 2026-12-04 review found the main filters indexed, and some indexes duplicated by unique constraints or foreign-key indexes. The models have not changed since. Without `EXPLAIN` on production-sized data, adding indexes would be guesswork.
- **Recommended solution:** run `pg_stat_statements` and `EXPLAIN (ANALYZE, BUFFERS)` on a staging copy (R-07, step 1.3), then remove duplicates through migrations. **Roadmap:** R-24.

### F-19: Patient search scans the table
**Low · Potential · Open**
- **File:** `backend/apps/patients/views.py`, `PatientViewSet.search_fields` (265).
- **Evidence:** DRF's `SearchFilter` uses `icontains` (`ILIKE '%term%'`), which a B-tree index cannot serve. That is fine at today's sizes, and the cost grows linearly with the number of patients.
- **Recommended solution:** measure first. If needed, add a `pg_trgm` GIN index (an extension plus a migration; owner approval). **Roadmap:** R-24.

### F-21: Token blacklist tables grow without clean-up
**Low · Confirmed (code) · Open (SEC-19)**
- **Evidence:** refresh rotation with blacklisting adds rows on every refresh, and nothing schedules SimpleJWT's built-in `flushexpiredtokens` command.
- **Recommended solution:** schedule `flushexpiredtokens` daily, using the single scheduler chosen in F-26. **Roadmap:** R-23.

### F-45: No query time limit
**Low · Potential · New**
- **File:** `backend/config/settings.py`, `DATABASES["default"]["OPTIONS"]` (about 292-298).
- **Evidence:** only `connect_timeout` and keepalives are set; there is no `statement_timeout`. If the client gives up, a slow report query keeps running on the database and keeps its view thread. The database's own default on Render was not checked.
- **Recommended solution:** once R-07 shows normal query times, set a statement timeout (for example `'-c statement_timeout=30000'` in `OPTIONS['options']`), with a higher limit for exports. **Roadmap:** R-12.

**Cross-references.**
- Data that grows without retention: notifications (F-29) and the token blacklist (F-21).
- Aggregation done in Python that belongs in SQL: reports (F-30), messaging (F-28) and invoices (F-16).

---

## 5. Frontend findings

**Build measurement (2026-12-07)**

The frontend was copied to a scratch folder outside the repository and built there:
1. `rsync -a --exclude '.env*' --exclude 'node_modules' --exclude 'dist' frontend/ <scratch>/fe/`. The copy contained no `.env` file; `node_modules` was a symbolic link to the repository's.
2. `cd <scratch>/fe && npx vite build --outDir <scratch>/dist --emptyOutDir`.

Result: `✓ built in 6.64s`, with Vite's chunk-size warning.

| Output | Files | Bytes | Gzip, level 9 |
|---|---:|---:|---:|
| Main chunk `index-*.js` | 1 | 5,551,131 | 1,475,778 |
| All JavaScript | 39 | 6,205,644 | not measured |
| CSS | — | 270,131 | 44,665 |
| Images under `assets/` | 180 | 14,803,658 | not measured |
| Fonts | 68 | 1,022,508 | not measured |

- The main chunk references:
  - the landing hero `/assets/hero-bg/hero-bg.png` (15.4 MB, served from `public/`);
  - `login-hands-care.jpg` (160 KB);
  - the primary logo PNG (89 KB);
  - the body-chart WebP images (about 30-65 KB each).
- The repository's own `dist/` (6 December, 6:25 PM) predates the last two frontend commits, so these numbers come from the fresh build.

### F-04: One 5.55 MB JavaScript file for every page
**High · Measured (build, 2026-12-07) · Open, re-measured**
- **Files:**
  - `frontend/src/app/App.tsx`: 368 lines, 67 imports, 65 `<Route>` elements, no `lazy(`;
  - `frontend/vite.config.ts`: no `rollupOptions` or `manualChunks`.
- **Evidence:**
  - The main chunk is 5,551,131 bytes (1,475,778 gzipped), 89% of all JavaScript; the other 38 files total 0.65 MB.
  - Every visitor downloads, parses and compiles every screen before anything renders, including the public landing page and the patient portal. That means the calendar, reports with Recharts, maps with Leaflet, the Konva canvas, the Tiptap editor and the PDF tools.
  - How long this takes on typical phones is not measured (Potential; Web Vitals in R-07).
- **Recommended solution:**
  - `React.lazy` with `Suspense` per route group: public pages, portal, sign-in and each app section;
  - lazy-load heavy libraries where they are used (jsPDF, html2canvas, Konva, Leaflet, Recharts, Tiptap);
  - optionally, `manualChunks` for stable vendor chunks, which cache better between releases;
  - aim for well under 1 MB of JavaScript on the landing and sign-in pages.
  - All of this is built in. **Roadmap:** R-18.
- **A2 investigation (Proposed, 2026-12-07):**
  - **Production transfer, measured:** the live entry file is 5,551,811 bytes raw and 1,521,530 bytes over the wire with Vercel brotli.
  - **Prototype, measured in the scratchpad:** with lazy route pages, the landing page's initial JavaScript falls to 631,481 bytes raw (175,316 brotli), and local Lighthouse LCP improves on desktop and mobile.
  - **Found during the investigation:** `jspdf` and `html2canvas-pro` are imported statically in three files, which cancels the dynamic imports in two others; and `html2canvas` and `html2canvas-pro` are both bundled.
  - Ranked proposal and verification plan: [PERFORMANCE_A2_BUNDLE_PROPOSAL.md](PERFORMANCE_A2_BUNDLE_PROPOSAL.md).
- **A2-1 and A2-2 implemented locally (2026-12-07; not committed or deployed):**
  - **What changed:** `App.tsx` loads all 54 route pages lazily; only `LandingPage` stays static.
  - **Chunk recovery:**
    - A chunk that fails to load triggers one guarded reload.
    - If that reload fails, a "Reload page" screen appears.
    - Implemented in `chunkLoadRecovery.ts` and `RouteChunkBoundary.tsx`.
  - **Measured, local build:**
    - Landing entry: 5,551,799 → 633,458 bytes raw (−88.6%); 1,122,641 → 175,767 with brotli at quality 11 (−84.3%).
    - 212 chunks.
    - The largest chunk is now the entry. It is still above the 500 kB warning because of `react-dom` and `motion`.
  - **Estimated, not measured:** Vercel brotli for the new entry, about 176–238 KB.
  - **Status:** F-04 is **partly addressed**; it stays open until production is measured and A2-3 (dynamic PDF imports) is decided.
  - **Final regression verification (2026-12-07; local, Measured):**
    - **Lighthouse on `/`, medians of 3 runs, baseline → A2:**
      - desktop LCP 2.16 → 1.50 s;
      - mobile LCP 9.95 → 4.12 s, TBT 951 → 307 ms, TTI 13.31 → 4.29 s;
      - JS transferred 1,124,562 → 177,677 bytes.
    - **No regressions** in Firefox, in map and phone-input CSS, or in the PDF, email, editor and body-chart workflows.
    - **New trade-off:** on Slow 4G, opening a page for the first time takes 1.8 to 6.3 s with no visible progress.
    - Details: [A2 proposal §13](PERFORMANCE_A2_BUNDLE_PROPOSAL.md#13-final-regression-verification-2026-12-07).
  - Details: §12 of the [A2 proposal](PERFORMANCE_A2_BUNDLE_PROPOSAL.md).

### F-37: A 15.4 MB hero image on the landing page, and very large public media
**High · Measured (file sizes, 2026-12-07); Confirmed (markup) · New**
- **Files:**
  - `frontend/src/features/landing/components/Hero.tsx`: lines 36-46, `<img src="/assets/hero-bg/hero-bg.png">` with no `width`, `height`, `srcset`, `sizes` or `fetchpriority`; lines 170-178, the landing video with `preload="metadata"`;
  - `frontend/public/assets/hero-bg/hero-bg.png`;
  - `frontend/public/videos/`;
  - `frontend/src/features/landing/DemoPage.tsx` (guide videos).
- **Evidence:**
  - `hero-bg.png` is 15,424,565 bytes, a 6000×4000 PNG shown as a full-width background. On mobile connections it alone takes many seconds, and it is likely the page's Largest Contentful Paint element (Potential; confirm with Web Vitals).
  - The landing video "Malasakit -Landing.mp4" is 48.9 MB. With `preload="metadata"` it downloads only when played.
  - The demo page's guide videos are 7-48 MB each.
  - The social preview image is a 1.39 MB PNG.
- **Recommended solution:**
  - export the hero at about 1920, 1280 and 768 px wide as WebP or AVIF (typically a few hundred KB or less);
  - add `srcset` and `sizes`, explicit `width` and `height`, and `fetchpriority="high"`;
  - re-encode the videos at 720p or 1080p H.264, or host them on a video platform (owner decision);
  - make the social preview a JPEG of roughly 100-300 KB.
  - This is one-time asset work, with no app dependency. **Roadmap:** step A.
- **Hero image: baseline and refined proposal (Proposed, 2026-12-07; awaiting approval):**
  - **Baseline:** 15,424,565 bytes; PNG, 6000×4000, RGB, no alpha or profile. Its only reference is `Hero.tsx`. It loads eagerly with no `srcset`. Superseded (2026-12-07, measured): "and it holds the `window.load` loading screen on `/`". The hero request starts about 50 ms after `load`, so the loading screen never waited for it (see F-34).
  - **Trial encodes** (scratchpad only): WebP q90 at 1280, 1920, 2560 and 3840 px comes to 127 KB, 326 KB, 496 KB and 978 KB (SSIM 0.958 to 0.978 at 1:1). No visible difference in a 1:1 crop.
  - **Proposal:** use those four WebP files with `sizes="(max-aspect-ratio: 3/2) 150vh, 100vw"`, `width`/`height`, `decoding="async"` and `fetchPriority="high"`. `className`, the mask and the veil stay unchanged. Delete the PNG after the visual check (owner decision).
  - **Superseded (2026-12-07):** the 1920/1280/768 widths above. That set is too small for portrait phones (height-bound cover) and for 4K screens.
  - Full detail: [CHANGELOG, 2026-12-07, Quick win A1](CHANGELOG.md).
- **Hero image: implemented (2026-12-07, working tree; not committed or deployed):**
  - The four WebP files (1,927,484 bytes in total) and the `<img>` attributes are in place, as proposed.
  - The PNG is kept and unreferenced (owner decision), so it still ships in `dist/`.
  - Build passes. `Hero.tsx` has no lint problems; the full `npm run lint` fails on 515 problems in other files.
  - Visual comparison and Lighthouse are pending. Superseded (2026-12-07): done locally, see the next item.
  - Still open in F-37: the videos and the social preview image.
- **Hero image: local verification (2026-12-07; Measured on local `vite preview` builds, not production):**
  - **Network:** one hero request per page load, always a WebP, `200 image/webp`, with no PNG request.
    - 1920×1080 → 1920 file (325,788 bytes on the wire);
    - 2560×1440 → 2560 (496,480);
    - 1440×900 @2× → 3840 (978,730);
    - iPad 820×1180 @2× → 3840;
    - iPhone 390×844 @3× → 3840;
    - iPhone SE 375×667 @2× → 2560.
  - **Look:** desktop and Retina match the PNG version at 1:1 (SSIM 0.984 to 0.995; mean photo difference about 1 level in 255). Crop, position, mask and tint match at every viewport.
  - **Visual issue (open):** on phones the hero is 1.3 to 1.6 times the viewport height (1088 px on 390×844, 1075 px on 375×667), so `sizes` (150vh) underestimates the width needed. The chosen file is shown about 1.26 to 1.27 times enlarged. The fabric weave is visibly softer on the iPhone SE at 1:1, and slightly softer on the iPhone.
  - **Lighthouse 12.8.2 (Brave 158, local, uncompressed preview server):**
    - Desktop preset: LCP 14.2 to 14.3 s → 2.4 to 2.5 s; score 59 to 66 → 77 to 78; total bytes 17.6 MB → 2.51 MB.
    - Mobile, applied throttling: LCP 11.3 s in both builds; score 52 in both. The baseline run hit the time limit with 5.6 MB of the PNG downloaded; the WebP finished at about 17.0 s.
    - Mobile, simulated throttling: not usable here. The baseline gave 12.2, 12.2 and 87.8 s; the current build gave 14.6 to 14.7 s.
    - The LCP element is the hero paragraph in every run, never the image.
  - Full detail: [CHANGELOG, 2026-12-07, Quick win A1 verification](CHANGELOG.md).
- **Hero image: phone refinement (2026-12-07, working tree; not committed or deployed):**
  - Added `hero-bg-6000.webp` (6000×4000, 1,713,704 bytes) and changed `sizes` to `(max-width: 480px) 200vh, (max-aspect-ratio: 3/2) 150vh, 100vw`.
  - **Measured locally:**
    - iPhone 390×844 @3 → 6000 file (1,713,976 bytes);
    - iPhone SE 375×667 @2 → 3840 file (978,730);
    - desktop, Retina, 2560 and iPad keep their earlier files;
    - one hero request per load and no PNG request.
  - Phone SSIM against the PNG rose to 0.997 (iPhone) and 0.995 (SE), and the fabric weave matches at 1:1. This resolves the "Visual issue (open)" above. Superseded (2026-12-07): that issue's open status.
  - Details: [CHANGELOG, Quick win A1 refinement](CHANGELOG.md).

### F-09: Duplicate requests on the busiest screens
**High · Measured (production build, 2026-12-04); code unchanged · Open**
- **Files:** `frontend/src/features/appointments/Diary.tsx`, the Clients screens and the clinical documentation workspace (details in the [2026-12-04 findings](performance-audit/PERFORMANCE_AUDIT_FINDINGS.md), F-09); `frontend/src/lib/queryClient.ts`.
- **Evidence:**
  - The earlier audit counted the same request sent two or more times per screen load on Diary, Clients and Clinical documentation.
  - Most data loading is a component-level `useEffect` plus axios (302 `useEffect`, 36 `useQuery`, 19 `useMutation`), so screens that need the same data each fetch it separately.
  - The `QueryClient` uses the defaults (`staleTime` 0), so even TanStack queries refetch on every mount and window focus.
- **Recommended solution:**
  - move shared data (practitioners, services, branches, the current user, the patient header) into TanStack Query hooks with shared keys and a sensible `staleTime`, for example 60 s for reference data;
  - remove the duplicate effects.
  - **Roadmap:** R-18.

### F-24: The calendar fetches the whole date range for all branches and filters in the browser
**High · Confirmed (code) · Fixed locally 2026-12-09 (P2a; not committed or deployed)**. Superseded (2026-12-09): "Open"
- **File:** `frontend/src/features/appointments/hooks/useAppointments.ts` (25-75).
- **Function / component:** `useAppointments`, `fetchAppointments`:
  - requests `page_size: 200` (42). The comment at 37 says the cap is 200; the server's maximum is 100;
  - reads only `results`, then filters by branch in the browser (`apt.branch_id ?? apt.clinic`);
  - fetches portal bookings in parallel and filters them in the browser too.
- **Evidence:** the server returns every branch's appointments for the range, up to 100, each through the heavy serializer (F-12). The branch filter runs after that cut (F-02).
- **Recommended solution:**
  - send the branch and practitioner to the server, and wait for the branch to be known before the first fetch;
  - fetch complete data for the visible range, by following `next` or with a calendar-specific page size that has a documented maximum;
  - keep `validate_diary_branch` and R-27 scoping on the server.
  - **Roadmap:** R-05 (with F-02) and R-09 (F-12).

### F-05: Render-blocking web fonts and a 318 KB favicon
**Medium · Confirmed (code) · Open**
- **Files:** `frontend/index.html` (the Google Fonts stylesheet for M PLUS Rounded 1c and Nunito; the SVG favicon); `frontend/src/main.tsx` (fontsource Inter 600-900 and Plus Jakarta Sans 400/500).
- **Evidence:**
  - The Google Fonts stylesheet is a render-blocking request to a third-party origin before the first paint, and the 2026-12-04 audit found both families unused.
  - The favicon SVG is 318 KB.
  - The build ships 68 font files (1.02 MB), of which a page downloads only the files it uses.
- **Recommended solution:**
  - remove the unused Google Fonts link, then check visually;
  - replace the favicon with a small SVG, PNG or ICO under 10 KB;
  - keep only the fontsource weights that are used.
  - **Roadmap:** step A (R-09 lists the font part).

### F-34: The loading screen waits for every resource, then 0.8 s more
**Medium · Confirmed (code); delay Potential · New**
- **File:** `frontend/index.html` (141-152).
- **Function / component:** an inline script. On the `window` `load` event it waits 500 ms, fades out over 300 ms and removes the overlay. A 5 s fallback removes it regardless.
- **Evidence:**
  - The `load` event waits for every image and script that has started loading by then, including the 5.5 MB bundle (F-04) everywhere.
  - Superseded (2026-12-07, measured): "and the 15.4 MB hero (F-37) on the landing page". In CDP and Lighthouse runs the hero request starts about 50 ms after `load`. The landing page is not lazy-loaded (`App.tsx:221`); the exact reason was not traced, and `PublicRoute` rendering after an async check is a likely cause. So the hero never delayed the loading screen; it hid at the same time in both builds (about 2.5 s at 10 Mbps).
  - So the overlay hides content that may already be ready and adds a fixed 0.8 s.
  - On slow connections it stays up until the 5 s fallback.
- **Recommended solution:** remove the overlay as soon as React's first render is committed (a call from `main.tsx`), with no fixed delay. Or drop it entirely once F-04 and F-37 are fixed. **Roadmap:** step A.

### F-06: The layout remounts on every page change
**Medium · Measured (2026-12-04); Confirmed (code) · Open**
- **Files:**
  - `frontend/src/app/App.tsx`: no layout route and no `Outlet`;
  - `frontend/src/features/dashboard/components/DashboardLayout.tsx`, wrapped around each page.
- **Evidence:**
  - Navigation unmounts and remounts the layout with its sockets and data fetches; the earlier audit measured sockets reopening on each navigation.
  - The layout includes `RightUtilityRail` (`DashboardLayout.tsx:21`), whose notification hook requests the unread count as soon as it mounts. Every page change therefore also costs a badge request and a new socket (F-08, F-29).
- **Recommended solution:** a layout route that renders `<Outlet />`, with app-level socket providers mounted once. **Roadmap:** R-18.

### F-07 and F-08: Unread badges get no live updates, and the poll runs even while the socket is connected
**Medium · Confirmed (code) · Open (F-07: connection fixed in Phase 0, live updates still missing)**
- **Files:**
  - `frontend/src/features/notifications/hooks/useNotifications.ts`: `POLL_INTERVAL_MS = 60_000` (7), socket ping (223), poll started on mount (270-274);
  - mounted through `frontend/src/components/layout/RightUtilityRail.tsx:74`.
  - `NotificationBell.tsx` and `RightSidebarBookmarks.tsx` also call the hook, but nothing imports them (F-11).
- **Evidence:**
  - The 60 s poll runs whether or not the socket is connected (F-08).
  - The socket connects, but the server does not push unread-count changes, so the badge changes only on a poll or a reload (F-07).
  - Each poll runs F-29's whole-history count.
- **Recommended solution:**
  - the server pushes unread changes over the existing socket (R-20);
  - poll only while the socket is down, and pause in hidden tabs (`document.visibilityState`).
  - **Roadmap:** step A (polling), R-18, R-20.

### F-10: Autosave sends the whole note every 30 seconds, changed or not
**Medium · Confirmed (code) · Open**
- **File:** `frontend/src/features/clinical-template/hooks/useAutoSave.ts` (interval 30000 at 14, `setInterval` at 29).
- **Evidence:** while a note is open, the timer posts its full content every 30 s with no change check. The content can include base64 images (F-13), and each post runs encryption and a database write.
- **Recommended solution:** keep a hash of the last saved content and skip unchanged saves, and save on a debounce after edits instead of a fixed timer. **Roadmap:** step A or R-18.

### F-36: The patient invoices page downloads every invoice to compute balances
**Medium · Confirmed (code) · New**
- **File:** `frontend/src/features/patients/pages/PatientInvoicesPage.tsx` (74-90).
- **Function / component:** a second fetch with `page_size: 1000` "to calculate global outstanding balances", read as `response.results`.
- **Evidence:**
  - The API caps the page at 100, so the totals are wrong for patients with more than 100 invoices (F-02).
  - Each invoice goes through `InvoiceSerializer`, whose previous-outstanding fields re-read the patient's other invoices for every row (F-16). The server's work therefore grows with the square of the patient's invoice count.
- **Recommended solution:** a small server endpoint, or a field on the patient, that returns the outstanding totals with one aggregate, scoped like the invoice list. The page then fetches only the visible page of invoices. **Roadmap:** R-05 with R-19.

### F-41: Large screen components re-render broadly
**Low · Potential (needs the React Profiler) · New**
- **Files:**
  - `frontend/src/features/appointments/Calendar.tsx`: 3,392 lines, 13 `useState`, 20 `useCallback`;
  - `frontend/src/features/appointments/Diary.tsx`: 1,622 lines, 32 `useState`;
  - `frontend/src/store/auth.store.ts`.
- **Evidence:**
  - The whole app has one `React.memo`.
  - 29 `useAuthStore()` calls have no selector, against 3 that have one, so any change to the auth store re-renders all 29 subscribers.
  - Whether this costs visible time is unknown.
- **Recommended solution:** profile the Diary and Calendar interactions first. Then add selectors to `useAuthStore`, `memo` on appointment cells, and separate the state that changes often. **Roadmap:** R-18, after measurement.

### F-11: Unused packages and components
**Low · Confirmed (code) · Open**
- **Files:** `backend/requirements.txt`; `frontend/package.json`; `frontend/src/features/notifications/NotificationBell.tsx`; `frontend/src/components/layout/RightSidebarBookmarks.tsx`.
- **Evidence:**
  - The backend has no imports of `reportlab`, `boto3`, `django-storages`, `firebase-admin` or `google-api-python-client`.
  - `frontend/src` has no imports of `react-pdf` or `html-to-image`.
  - Both `html2canvas` (1 file) and `html2canvas-pro` (5 files) are imported.
  - Nothing imports the two components listed above.
  - Unused packages lengthen installs and builds and widen the dependency audit; they cost nothing at runtime unless imported.
- **Recommended solution:** remove them after checking dynamic imports and build scripts (removals only, no new dependency), and settle on one html2canvas package. **Roadmap:** R-24, with R-10's dependency triage.

---

## 6. API findings

### F-02: Lists silently stop at the first page
**Critical · Confirmed (code) · Open, re-verified 2026-12-07**
- **Files:**
  - `backend/config/pagination.py` (`StandardPagination.max_page_size = 100`; 20 per page by default);
  - `backend/apps/patients/views.py:248-251` (`PatientPagination`, 10 per page, maximum 100);
  - the frontend callers below.
- **Function / component and evidence:**
  - **Calendar:** `useAppointments.ts:42` asks for 200 (F-24).
  - **Clinical notes:** `getNotes` returns `results` only, 20 per page (`clinical-templates.api.ts`).
  - **New-invoice product picker:** `generateNewInvoice.tsx:173` asks `/inventory/products/` for 500 and reads `results`. `ProductViewSet` uses the default paginator, so at most 100 products appear.
  - **Appointment modal:** `AppointmentModal.tsx:191` asks for 1,000 active patients when no booking-lookup branch is set, and reads `results`. At most 100 appear.
  - **Patient invoices:** `PatientInvoicesPage.tsx:81` asks for 1,000 (F-36).
  - **Requests for exactly 100:** a patient's appointments in the profile, workspace and note modals, and contacts in the send-email modals. All read only `results`.
  - **Overall:** 85 `.results` reads against 6 references to `.next`.
- **Impact:**
  - appointments missing from busy calendar weeks, so booked slots can look free;
  - older notes missing;
  - products and patients missing from pickers;
  - wrong outstanding totals.
- **Recommended solution:** classify each of the 85 call sites by realistic size, then:
  - filter on the server so that one page is enough (calendar branch and practitioner);
  - follow `next` for bounded reference lists;
  - use server-side search in pickers (patients, products) instead of loading everything;
  - page through long histories in the UI.
  - Add a frontend helper that fetches every page up to a safety limit and logs when it hits the limit.
  - **Roadmap:** R-05.

### F-14: A fixed cost on every API request
**High · Measured (scratch, 2026-12-04); Confirmed (code); preflight share Potential · Open**
- **Files:** `backend/apps/subscriptions/middleware.py`; `backend/config/settings.py` (`MIDDLEWARE` 112-123, CORS settings); `frontend/src/lib/axios.ts:10-11` (the cross-origin base URL).
- **Function / component:**
  - `SubscriptionMiddleware.__call__` resolves the user through `JWTAuthentication().authenticate` (`_resolve_user`, 27-42) for every `/api/` request outside `EXEMPT_PATHS`.
  - It then reads the subscription status (`_is_subscription_active`, 44-63, cached 60 s), but blocks only unsafe methods.
  - DRF authenticates the same token again in the view.
- **Evidence:**
  - Measured: 5 queries for a trivial authenticated endpoint, with the user row loaded twice.
  - For `GET`, `HEAD` and `OPTIONS` requests, the middleware's result is never used.
  - Every API request is cross-origin and carries an `Authorization` header, so browsers send a CORS preflight before each new URL.
  - `CORS_PREFLIGHT_MAX_AGE` is not set, so django-cors-headers' default applies (one day, according to its documentation; not checked in an installed copy). But browsers cap the cache (Chrome at 2 hours) and cache per exact URL, so changing query strings (dates, pages, searches) still trigger preflights.
  - The share of preflights is unmeasured.
- **Recommended solution:**
  - **Quick win:** return early for safe methods before `_resolve_user`. Behaviour is identical, and each read request saves one user query.
  - Then move the subscription check into a DRF permission class, so each request authenticates once.
  - Measure the preflight share (R-07). If it is high, consider serving the API from the frontend's own origin through a Vercel rewrite. That works for HTTP only (WebSockets stay direct) and adds a hop, so it is an owner decision.
  - **Roadmap:** step A (quick win), R-19.

### F-35: The arrivals list is polled every 30 seconds through the full appointment serializer
**High · Confirmed (code) · Fixed locally 2026-12-09 (P2d; 30-second poll kept; not committed or deployed)**. Superseded (2026-12-09): "New"
- **Files:**
  - `frontend/src/features/appointments/components/ArrivalsList.tsx`: query key `['today-arrivals']` (30), `refetchInterval: 30000` (72); mounted in `Diary.tsx:1039`;
  - `backend/apps/appointments/views.py`: `AppointmentViewSet.today_arrivals` (1353-1387).
- **Evidence:**
  - Every open Diary tab asks for today's arrivals twice a minute. TanStack Query pauses `refetchInterval` while the tab is hidden, by default.
  - The endpoint serializes with `AppointmentSerializer`, so each poll costs about two queries per arrival (F-12), plus a new database connection (F-20).
  - It covers every branch of the clinic family (§1.1).
- **Recommended solution:**
  - a slim arrivals serializer (patient name, time, status, practitioner);
  - push arrival changes over the existing calendar socket, and poll only as a fallback, for example every 2-5 minutes;
  - apply the branch scope once it is decided.
  - **Roadmap:** step A (slim serializer, longer interval); R-18 (socket).
- **Update (2026-12-09, final completion; working tree, tested locally):** re-measured at 5 queries and 8,528 B on fresh scratch data. The branch scope is now applied (S3-D): the Owner sees every branch, everyone else only the branches whose Diary they may open. Cancelled appointments are excluded (O-5). The 30-second poll is kept. Superseded (2026-12-09): "It covers every branch of the clinic family". See the [readiness report](P2_PRODUCTION_READINESS_REPORT.md) §2 and §6.

### F-39: The application does not compress responses
**Medium · Confirmed (code); edge behaviour Unverified · New**
- **File:** `backend/config/settings.py`, `MIDDLEWARE` (112-123).
- **Evidence:** there is no `GZipMiddleware`. JSON compresses well; the 1.1 MB note list (F-13) would shrink several-fold. Whether Render's edge compresses responses was not checked.
- **Recommended solution:**
  - **Owner check:** in the browser's developer tools (Network tab), open a large API response and look for a `content-encoding` header.
  - If it is absent, add Django's `GZipMiddleware` near the top of the middleware stack (built in).
  - **BREACH:** the risk is low here, because API authentication uses a header, not cookies. Exclude the token-issuing endpoints anyway.
  - **Roadmap:** step B (check), then step A or R-12.

### F-42: List-style actions return unpaginated arrays
**Medium · Confirmed (pattern); size Potential · New**
- **Files:** 29 `many=True` serializations in view code, which bypass the paginator:
  - `patients/views.py`: 6;
  - `outcomes/views.py`, `clinical_templates/views.py`: 4 each;
  - `messages/views.py`, `appointments/views.py`: 3 each;
  - `notifications/views.py`, `clinics/services/views.py`, `billing/views.py`: 2 each;
  - `records`, `letters`, `clinics`: 1 each.
- **Evidence:** most are naturally bounded, such as a patient's cases. The ones that grow with history are:
  - `ConversationViewSet.list` and `messages` (F-28);
  - `ClinicalNoteViewSet.archived` (`clinical_templates/views.py:263-288`, also SEC-26);
  - `ClinicalTemplateViewSet.active` (107-116);
  - the block-appointment calendar action (`appointments/views.py`, about line 1661).
- **Recommended solution:** classify the 29 by realistic size. Paginate the ones that grow, using cursor pagination for chronological feeds, and leave the bounded ones. **Roadmap:** R-19.

### F-46: Public endpoints mostly have no rate limit
**Low · Confirmed (code); impact Potential · New**
- **Files:**
  - 33 `AllowAny` permission declarations in 5 files (38 occurrences counting imports, matching SEC-13);
  - `REST_FRAMEWORK` throttle rates only for `user_sms` and `public_ai_chat` (`throttle_scope` in `backend/apps/common/views_ai.py:40` and `backend/apps/smsgateway/views.py:18`).
- **Evidence:** the public booking, slot, rebooking and confirmation endpoints query the database on every call with no throttle. An aggressive crawler or a client stuck in a retry loop would load the 2 workers and the database.
- **Recommended solution:** add `ScopedRateThrottle` scopes, with per-IP rates, to the public endpoints (built in), after looking at real traffic. The security review of these endpoints is R-21. **Roadmap:** R-21.

---

## 7. Production findings

Hosting facts, owner-confirmed on 2026-11-14: Render Web Service Starter, PostgreSQL Basic-256mb, Key Value Starter.

**Unverified:**
- the region;
- the start command;
- whether separate Celery worker or beat services exist;
- the Redis eviction policy;
- the database connection limit;
- edge compression and the cache headers.

### F-25: Region and capacity are unknown
**High · Unverified · Open**
- **Files:** none in the repository (Render dashboard).
- **Evidence:**
  - Users are in the Philippines. If the web service, database and Redis are not in Render's Singapore region, every API call pays a long round trip (Potential).
  - That cost is multiplied by duplicate and sequential requests (F-09) and by preflights (F-14).
  - One Starter instance (Render describes it as 512 MB and 0.5 CPU) runs 2 workers, the WebSockets, PDF rendering and email sending.
- **Recommended solution:**
  - **Owner check:** the region of all three services, and the web service's metrics (CPU, memory, restarts) for the last 7 days.
  - If they are not in Singapore, plan a move. That includes a database migration and is an owner decision; the DigitalOcean Singapore comparison is in ARCHITECTURE.md.
  - **Roadmap:** R-12, with R-07's numbers.

### F-26: Reminder jobs have three triggers, and which of them run is unknown
**High · Confirmed (code); production Unverified · Open (extended)**
- **Files:**
  - `backend/config/settings.py`: Celery beat `send-appointment-reminders-daily` (162-163); `CRONJOBS` (235-251), with two 8:00 AM jobs in `config/cron.py`;
  - `backend/apps/appointments/views.py`: `TriggerRemindersWebhookView` (2625-2683; `GET` and `POST /api/appointments/trigger-reminders/`; `AllowAny` plus a cron secret);
  - `backend/apps/appointments/management/commands/send_appointment_reminders.py`;
  - four daemon-thread email sends: `patients/views.py:1041, 1166`, `letters/views.py:472`, `clinical_templates/views.py:444`.
- **Evidence:**
  - Celery beat and django-crontab both schedule the reminders for 8:00 AM. django-crontab needs a system crontab, which a Render web service does not run by default. Whether a beat or worker service exists is unknown.
  - The webhook runs the whole reminder command synchronously inside a web request (`call_command(..., email_only=True)`). It holds a worker thread for the whole batch, with synchronous email (F-32).
  - The command skips appointments already marked `reminder_sent`, so two runs one after the other are mostly harmless, but two runs at the same moment can both send.
  - Daemon threads die with their worker (for example when `max_requests` recycles it, F-47), losing email in flight.
- **Recommended solution:**
  - **Owner check:** which Render services and external schedulers exist.
  - Keep one scheduler.
  - Make the webhook queue a Celery task and return `202`.
  - Move the thread-based sends to Celery, with retries.
  - Schedule `flushexpiredtokens` in the same place (F-21).
  - **Roadmap:** R-11.

### F-33: Redis is one shared dependency, and its errors are not contained
**High · Confirmed (code); likelihood Potential · New**
- **Files:** `backend/config/settings.py` (`CACHES` 126-146, `CHANNEL_LAYERS` 96-110, Celery 149-167); `backend/apps/subscriptions/middleware.py` (`_is_subscription_active`, 44-63).
- **Evidence:**
  - One Key Value instance carries the cache, the Channels layer, the Celery broker and results, and the OTP and throttle state.
  - Django's built-in `RedisCache` raises on connection errors. `_is_subscription_active` calls `cache.get` and `cache.set` with no `try`.
  - So if Redis is unreachable, every authenticated API request fails, after waiting up to the 5 s socket timeout.
  - The eviction policy is unknown:
    - an LRU policy can evict Celery messages and Channels groups under memory pressure;
    - `noeviction` makes cache writes fail when memory is full.
- **Recommended solution:**
  - wrap the middleware's cache calls and fall back to the database lookup on error;
  - **Owner check:** the Key Value memory use and eviction policy;
  - consider separate logical databases, or separate instances, for the broker and the cache.
  - **Roadmap:** step A (middleware guard), R-12.

### F-40: PDF rendering runs inside web requests on a small instance
**Medium · Potential (needs memory metrics) · New**
- **Files:** `backend/apps/billing/views.py` (WeasyPrint at 801-802, 917-918, 949-950); `backend/apps/letters/services.py:264` (xhtml2pdf).
- **Evidence:** both libraries render synchronously in the web worker. WeasyPrint is CPU- and memory-heavy (fonts, layout). Two concurrent invoice renders on 0.5 CPU and 512 MB, beside the rest of the app, may slow every other request or restart the instance. There are no metrics yet.
- **Recommended solution:**
  - measure memory and time per render on staging;
  - then cap concurrent renders (a semaphore), cache the PDF of a finalized invoice, or render in a Celery worker and return a link. The R-26 deferral applies to where any stored files go.
  - **Roadmap:** R-12.

### F-38: Cache headers for static assets, and no Web Vitals
**Medium · Unverified · New**
- **Files:** `frontend/vercel.json` (only the single-page-app rewrite); `frontend/src/app/App.tsx` (`<Analytics />` from `@vercel/analytics`, page views only).
- **Evidence:** there are no header rules for the hashed `/assets/*` files, so their caching depends on Vercel's defaults (not checked). No Core Web Vitals are collected, so LCP, INP and CLS are unknown.
- **Recommended solution:**
  - **Owner check:** the `cache-control` header on an `/assets/index-*.js` response, in the developer tools.
  - If it is not `immutable`, add a `headers` rule for `/assets/(.*)` with `public, max-age=31536000, immutable`, and keep `index.html` revalidating.
  - Collect Web Vitals with a small `PerformanceObserver` reporter (built in), or with Vercel Speed Insights **(needs approval)**.
  - **Roadmap:** R-07 (vitals), R-18 (headers).

### F-27: Sync-only middleware under ASGI
**Low · Confirmed (code) · Open**
- **File:** `backend/config/settings.py`, `MIDDLEWARE`.
- **Evidence:** each request crosses from the async server into a thread for the sync middleware and views, a small fixed overhead.
- **Recommended solution:** nothing now. Revisit only if R-07 shows request time spent outside the views. **Roadmap:** R-12.

### F-47: Worker recycling also drops WebSockets
**Low · Potential · New**
- **File:** `backend/gunicorn.conf.py` (`max_requests = 1000` and `max_requests_jitter = 100` at 59-60; `graceful_timeout = 30` at 41).
- **Evidence:**
  - Each worker restarts after about 1,000 requests. With the current polling (F-08, F-35), a busy clinic may reach that within an hour (Potential).
  - Each restart closes that worker's WebSockets (clients reconnect) and ends its daemon threads (F-26).
- **Recommended solution:** after polling is reduced, raise `max_requests` (for example to 5,000) if memory stays flat in Render's metrics. **Roadmap:** R-12.

---

## 8. Performance issues ranked by priority

Within each priority, ranked by expected user impact.

**Type:**
- **C:** a confirmed problem; it can be fixed and verified locally, with query-count tests and builds.
- **P:** potential; it needs production profiling or an owner check before work starts.

### Critical

| # | Id | Problem | Type | Area | Roadmap step |
|---|---|---|---|---|---|
| 1 | F-02 | Lists stop at the first page: calendar 100, notes 20, pickers and invoices 100 | C | API, frontend | C (R-05) |

### High

| # | Id | Problem | Type | Area | Roadmap step |
|---|---|---|---|---|---|
| 2 | F-24 | Calendar fetches all branches and filters in the browser | C | Frontend | C |
| 3 | F-12 | Appointment serializer: about 2 queries per row | C | Backend | D |
| 4 | F-35 | Arrivals polled every 30 s through the heavy serializer | C | API | A, D |
| 5 | F-32 | Email sent inside requests, with no SMTP timeout | C | Backend | A (timeout), F |
| 6 | F-04 | One 5.55 MB JavaScript file | C | Frontend | E |
| 7 | F-37 | 15.4 MB landing hero image | C | Frontend | A |
| 8 | F-13 | Note lists return full decrypted content | C | Backend | D |
| 9 | F-09 | Duplicate requests on the busiest screens | C | Frontend | E |
| 10 | F-14 | Fixed cost per request: double authentication, preflights | C (preflights P) | API | A, D |
| 11 | F-33 | Redis errors fail every authenticated request | C (likelihood P) | Production | A (guard), F |
| 12 | F-26 | Three reminder triggers; unknown which run | P | Production | B (owner check), F |
| 13 | F-25 | Region and capacity unknown | P | Production | B, F |

### Medium

| # | Id | Problem | Type | Area | Roadmap step |
|---|---|---|---|---|---|
| 14 | F-16 | Per-row queries in invoices, users, communication logs | C | Backend | D |
| 15 | F-29 | Notification read state grows; badge counts the whole clinic | C | Backend | D |
| 16 | F-28 | Messaging queries per conversation; whole history loaded | C | Backend | D |
| 17 | F-36 | Patient invoices page loads every invoice | C | Frontend | C |
| 18 | F-30 | Reports aggregate in Python, uncached | C (volume P) | Backend | D |
| 19 | F-08 | Badge polling while the socket is connected | C | Frontend | A |
| 20 | F-07 | No live badge updates | C | Frontend, backend | F (R-20) |
| 21 | F-05 | Render-blocking fonts; 318 KB favicon | C | Frontend | A |
| 22 | F-34 | Loading screen waits for `load`, then 0.8 s | C | Frontend | A |
| 23 | F-10 | Autosave with no change check | C | Frontend | A |
| 24 | F-06 | Layout remounts on every navigation | C | Frontend | E |
| 25 | F-15 | One permission query per feature | C | Backend | D |
| 26 | F-31 | Recurring bookings: work per occurrence, no transaction | C | Backend | D |
| 27 | F-22 | Booking overlap race | C | Database | D (R-08) |
| 28 | F-23 | Stock adjustment race | C | Database | D (R-08) |
| 29 | F-42 | Unpaginated list actions | C (size P) | API | D |
| 30 | F-39 | No response compression | C (edge P) | API | B (check), then A or F |
| 31 | F-38 | Asset cache headers; no Web Vitals | P | Production | B, E |
| 32 | F-20 | New database connection per request | P | Database | B, F |
| 33 | F-40 | PDF rendering inside web workers | P | Production | B, F |

### Low

| # | Id | Problem | Type | Area | Roadmap step |
|---|---|---|---|---|---|
| 34 | F-41 | Broad re-renders in large screens | P | Frontend | E (after profiling) |
| 35 | F-46 | Public endpoints without rate limits | C (impact P) | API | R-21 |
| 36 | F-43 | Occupancy broadcast before commit | C | Backend | D |
| 37 | F-17 | `print()` and debug logging | C | Backend | D |
| 38 | F-44 | INFO logging volume | C (volume P) | Backend | D |
| 39 | F-21 | Token blacklist growth | C | Database | F (R-23) |
| 40 | F-45 | No statement timeout | P | Database | F |
| 41 | F-47 | Worker recycling drops sockets | P | Production | F |
| 42 | F-19 | Patient search scans the table | P | Database | F (R-24) |
| 43 | F-18 | Duplicate indexes | P | Database | F (R-24) |
| 44 | F-11 | Unused packages and components | C | Both | F (R-24) |
| 45 | F-27 | Sync middleware under ASGI | C (minor) | Production | none for now |

**Rank changes against 2026-12-04:**
- **F-05** (P1 → Medium): small next to F-04 and F-37, but still a quick win.
- **F-07** (P1 → Medium): the connection is fixed; what remains is live badges.
- **F-17** (P2 → Low): the patient-data part was fixed in Phase 0.
- **F-20** (P1 → Medium, Potential): its cost has not been measured.
- **F-22 and F-23** (P1 → Medium): now match SEC-12 in PROJECT_STATUS (unlikely at clinic scale, but an integrity impact).
- All other earlier findings keep their equivalent rank.

### What needs production data or an owner check before work starts

- **Owner checks (no code):**
  - F-25: region, and instance metrics;
  - F-26: which services and schedulers exist;
  - F-33: Key Value memory and eviction policy;
  - F-38: `cache-control` on assets;
  - F-39: `content-encoding` on API responses;
  - F-20: the database connection limit.
- **Measurements (R-07):**
  - F-20: connection time per request;
  - F-40: memory and time per PDF;
  - F-30: the slowest reports at real volume;
  - F-41: a React Profiler run on Diary and Calendar;
  - F-45: normal query times;
  - F-47: how often workers restart;
  - F-14: the preflight share;
  - Web Vitals before and after F-04, F-34 and F-37.
- **Everything else** is confirmed in the code and can be fixed and verified locally.

---

## 9. Recommended optimizations

**Effort:** S is up to a day, M is 2-5 days, L is longer; rough estimates for one developer. Every backend change ships with a query-count test and keeps the R-27 scope tests passing.

| # | Optimization | Findings | What changes | Effort | New dependency | How to verify |
|---|---|---|---|---|---|---|
| O-1 | Complete lists | F-02, F-24, F-36 | Server-side branch and practitioner filters for the calendar; follow `next` for bounded lists; server search in the patient and product pickers; an endpoint for outstanding totals | M | No | R-05 tests: 150 appointments across 2 branches, 25 or more notes; Branch Manager limits; cross-clinic sentinels |
| O-2 | Batch the appointment serializer | F-12, F-35 | Session numbers and stats per page, through the context; a slim arrivals serializer | M | No | Same `assertNumQueries` count for 10 and 100 rows; identical session numbers |
| O-3 | Summary serializer for note lists | F-13 | Separate list and detail serializers | S | No | Payload size before and after; note screens unchanged |
| O-4 | Cut the per-request cost | F-14, F-33 | Early return for safe methods; guarded cache calls; later, a DRF permission | S | No | One query fewer for a trivial GET; requests still served with Redis stopped (local test) |
| O-5 | Remove per-row queries | F-15, F-16, F-28, F-29, F-42 | `annotate`, `Exists`, ordered `Prefetch`; permissions memoised per request; read map per page; cursor pagination | M | No | `assertNumQueries` per endpoint, constant in the number of rows |
| O-6 | Reports | F-30 | Conditional aggregates; grouping in SQL; per-clinic cache of 60-120 s; `localdate` | M | No | Same figures before and after on a fixed dataset; query counts; a test at 7:30 AM Manila time |
| O-7 | Email out of the request | F-32, F-26 | `EMAIL_TIMEOUT`; a Celery task queued on commit; `bulk_cancel` queues one task per email | S-M | No (Celery is installed) | Request time independent of a slow mock SMTP server; each email sent once |
| O-8 | Recurring bookings | F-31, F-43, F-22 | One transaction; one range check; one broadcast after commit | M | No | R-08 parallel booking test; the series is all or nothing |
| O-9 | Route splitting | F-04, F-06 | `React.lazy` per route group; a layout route; heavy libraries lazy-loaded | M | No | Main chunk size; Web Vitals before and after |
| O-10 | Static assets | F-37, F-05, F-34 | Resized and converted hero; small favicon; unused fonts removed; loader removed on first render | S | No | File sizes; LCP |
| O-11 | Data fetching | F-09, F-08, F-10 | Shared TanStack Query hooks with a `staleTime`; poll only while the socket is down; autosave on change | M | No | Requests per screen in the developer tools |
| O-12 | Compression and cache headers | F-39, F-38 | `GZipMiddleware` if Render does not compress; `immutable` headers in `vercel.json` | S | No | `content-encoding` and `cache-control` present |
| O-13 | Measurement | R-07 | Timing middleware with `Server-Timing`; Web Vitals through `PerformanceObserver`; a slow-request log with no personal data | S-M | No (Speed Insights would need approval) | Baseline report |
| O-14 | Database connections | F-20, F-45 | A connection pool or PgBouncer; a statement timeout | M | **Yes for psycopg 3 (needs approval)**; PgBouncer is infrastructure | Connection time in `Server-Timing` |
| O-15 | Background jobs | F-26, F-21, F-47 | One scheduler; the webhook queues a task; Celery instead of threads; token flush | M | No | Reminders sent once; no email lost on a worker restart |
| O-16 | Redis configuration | F-33 | Eviction policy; separate databases or instances | S | No | Key Value metrics |
| O-17 | PDF rendering | F-40 | A concurrency cap; cached PDFs for finalized invoices; or Celery | M | No | Memory per render; no restarts with 3 renders in parallel |
| O-18 | Clean-up | F-11, F-17, F-18, F-19, F-44 | Remove unused packages and components; fix logging; indexes after `EXPLAIN` | S | No (removals only) | Build; tests; `EXPLAIN` |
| O-19 | Rate limits | F-46 | Throttle scopes on the public endpoints | S | No | 429 after the limit |

---

## 10. Proposed implementation roadmap

Nothing below is started. Each step needs the owner's approval. The steps map onto the existing tasks in [PROJECT_STATUS §10](PROJECT_STATUS_AND_ROADMAP.md#10-prioritized-roadmap): new findings join existing tasks, and the only new task is R-29 (security).

**Step 0: R-29, archived clinical notes scope (security; before any optimisation).** Implemented and tested 2026-12-07, committed as `4d298c8` and pushed; production verification pending.
- SEC-26: `archived` and `restore` go through the viewset's scoped queryset (clinic family plus branch restrictions).
- **Tests, in the R-27 style:**
  - foreign sentinels are absent from the list;
  - foreign ids return 404 on restore, and the database is unchanged;
  - an Owner's own branches stay visible;
  - branch-restricted staff are limited to their branches.
- Small; no migration. Commit and deploy it on its own.

**Step A: Quick wins (no new dependency, low risk)**
1. Hero image resized, converted and marked up with `srcset`, sizes and `fetchpriority` (F-37); favicon replaced; unused Google Fonts removed (F-05); loader removed on first render (F-34).
2. `SubscriptionMiddleware`: early return for safe methods, and cache errors caught (F-14, F-33).
3. `EMAIL_TIMEOUT` set (F-32, first part).
4. Arrivals: slim serializer and a longer interval (F-35).
5. Notification badge polled only while the socket is down, and paused in hidden tabs (F-08).
6. Autosave only when the note changed (F-10).
- **Verify:** build sizes, query counts, and a manual check of landing, sign-in, Diary and notes.
- **Rollback:** revert the individual commit.

**Step B: Measurement baseline (R-07)**
- Timing middleware with `Server-Timing` (route pattern, database time, query count; no personal data) and a Web Vitals reporter.
- **Owner checks:** region and metrics; Key Value memory and policy; asset headers; compression; database connection limit; schedulers and services.
- **Output:** a baseline report. Steps F and G wait for it.

**Step C: Complete lists (R-05)**
- F-02, F-24, F-36.
- The calendar is filtered on the server and loads the whole range; notes load completely; the pickers use server search; outstanding totals come from a new endpoint; the 85 call sites are classified.
- Coordinate with step D (same appointment code).

**Step D: Backend queries (R-09, R-19, R-08)**
- **R-09:** F-12 and F-13 first.
- **R-19:** then F-15, F-16, F-28, F-29, F-30, F-42, F-43, F-17 and F-44.
- **R-08:** F-22, F-23 and F-31.
- Every endpoint gets an `assertNumQueries` test, and the R-27 sentinel tests keep passing.

**Step E: Frontend delivery (R-18)**
- F-04 route splitting, F-06 layout route, F-09 shared queries, F-38 cache headers.
- F-41 only after profiling.

**Step F: Infrastructure and background work (R-11, R-12, R-20, R-21, R-23, R-24)**
- **Email and jobs:** email through Celery (F-32); one scheduler, and a webhook that queues (F-26).
- **Platform:**
  - Redis configuration (F-33);
  - compression if Render does not provide it (F-39);
  - a PDF concurrency cap (F-40);
  - the pooling decision (F-20; psycopg 3 needs approval);
  - a statement timeout (F-45);
  - the worker recycling limit (F-47).
- **Other:** token flush (F-21); live badges (F-07); throttles (F-46); clean-up (F-11, F-18, F-19).

**Step G: Load tests and regression (R-17)**
- After steps B, C and D, using the scenarios in the [testing strategy](performance-audit/PERFORMANCE_TESTING_STRATEGY.md).

**Order:** step 0 first. Then steps A and B in parallel, then C, then D, then E. Step F follows B, and step G follows B, C and D.

**Owner decisions needed:**
1. Approve R-29 (SEC-26) ahead of everything else.
2. Approve step A.
3. Do the step B checks, or authorize someone to.
4. A retention period for notifications (F-29).
5. Where the guide and landing videos are hosted (F-37).
6. The pooling approach (F-20): a new dependency, or PgBouncer.
7. A region move, if the services are not in Singapore (F-25).
8. The branch scope of the arrivals list (§1.1).

---

**Document history**
- 2026-12-07: created (Proposed). Read-only audit; no implementation.
