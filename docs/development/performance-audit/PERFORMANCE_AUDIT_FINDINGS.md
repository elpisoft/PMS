# Performance audit findings

**Status:** Proposed (audit, 2026-12-04). **Phase 0 implemented 2026-12-04:** F-01, F-03 and F-07 (connection), plus the `print()`/COUNT parts of F-13 and F-17; each is marked below. Everything else is not implemented. Back to the [summary](EXECUTIVE_SUMMARY.md).
**Re-verified 2026-12-06:** Phase 0 was deployed on 2026-12-06 (owner-reported). Between the audit baseline `7d8fddd` and `aa5efb5` the only code changes are Phase 0, print security Release 1, the session refresh fix, A3a and B1, none of which touches the other findings; spot checks confirmed F-02, F-04, F-05, F-06, F-10, F-12, F-13, F-14, F-22 and F-23 are still present. Current status and priorities: [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md).
**Re-verified 2026-12-07:** the consolidated [performance audit](../PERFORMANCE_AUDIT.md) re-checks every finding here at `c07e8d3` (all open ones still present), adds F-28 to F-47, and ranks everything Critical, High, Medium or Low. Six ranks changed (F-05, F-07, F-17, F-20, F-22, F-23; see its §8). The measurements on this page remain the reference for query counts.

Each finding has an id (F-nn) used by the [roadmap](OPTIMIZATION_ROADMAP.md). Evidence labels: **Verified** (code read), **Measured** (scratch copy), **Hypothesis**, **Not measured**.

**Measurement setup (read this before using the numbers):** a scratch copy of the development database (24 MB: 24 appointments, 36 clinical notes, 20 users, 12 clinics), Django's test client with real JWT tokens, three runs per request, local PostgreSQL 18 on a Mac. Times exclude network, TLS and database connection setup, so they are **far lower than production**; use them only to compare endpoints. Query counts and repeated-query patterns do not depend on the machine and are reliable evidence. The scratch database was dropped afterwards.

---

## Measured endpoint costs

Owner account unless stated. "Repeated" is the same SQL statement run once per row (an N+1 pattern).

| Endpoint | Rows | Queries | Repeated per row | Payload |
|---|---:|---:|---|---:|
| `GET /api/communication-logs/` | 14 | 61 | clinic lookup 15×, reply count 14× | 21 KB |
| `GET /api/appointments/?start_date…&page_size=200` (calendar) | 17 | 44 | case appointment list 17×, session-stats COUNT 13× | 27 KB |
| `GET /api/invoices/` | 7 | 42 | user 7×, payments 7× | 13 KB |
| `GET /api/users/` | 5 | 31 | feature permissions 8×, branch access 5× | 13 KB |
| `GET /api/reports/practitioner_performance/` | 4 | 25 | appointment COUNT 8×, user 6× | 0.4 KB |
| `GET /api/patient-cases/` | 5 | 21 | user 7×, patient 5× | 3.5 KB |
| `GET /api/reports/dashboard_metrics/` | – | 19 | – | 0.3 KB |
| `GET /api/block-appointments/?start_date…` | 2 | 15 | user 4×, practitioner list 4× | 1.6 KB |
| `GET /api/contacts/stats/` | – | 13 | COUNT per contact type 7× | 0.3 KB |
| `GET /api/clinical-templates/notes/` | 4 | 12 | clinic 5× | **1,122 KB** |
| `GET /api/clinical-templates/notes/22/print_note/` | 1 | 7 | – | 277 KB |
| `GET /api/users/me/` | 1 | 6 (Owner) / 13 (Branch Manager) / 11 (Practitioner) | permission lookups | – |
| `GET /api/notifications/unread_count/` | – | 5 | – | 18 B |
| `GET /api/patients/9/activity_timeline/` | – | – | **500 error** | – |

126 of 161 parameter-free GET endpoints answered 200 for the Owner; the rest were 400 (need parameters), 404 or 405, except the timeline above. Most report endpoints use 5–9 queries regardless of data (database aggregation).

---

## A. Privacy and data completeness (fix before optimising)

### F-01 — Decrypted clinical notes written to the log on every read · P0 · **Fixed 2026-12-04 (Phase 0)**
- **Fix:** the serializer and viewset logging removed; other patient-data log lines changed; `ScrubSensitiveFilter` now also masks emails and phone numbers. See [implementation notes](IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04).
- **Evidence (verified):** `ClinicalNoteSerializer.to_representation` calls `logger.info(f'[ClinicalNote] Response: {representation}')` (`backend/apps/clinical_templates/serializers.py:175-180`). The representation includes `decrypted_content` and the author's email and phone. The `apps` logger is at INFO with a console handler (`config/settings.py:467-512`); Gunicorn sends console output to Render's logs. Observed on the scratch copy: one note list printed hundreds of kilobytes, base64 images included.
- **Root cause:** debug logging left in a serializer.
- **Impact:** patient data in hosting logs (privacy and compliance); CPU and log volume proportional to note size on every list, detail and print.
- **Not verified:** the production log level and retention (Render dashboard).
- **Solution:** remove the statement; review the other `logger.info` calls in hot views (43 in `accounts/views.py`, 20 in billing, 17 in appointments, 13 in patients) for personal data; decide whether existing Render logs need purging.

### F-02 — Lists silently stop at the first page · P0
- **Evidence (verified):**
  - Clinical notes: `getNotes` returns `response.data.results` only (`frontend/src/features/clinical-template/clinical-templates.api.ts:64-65`); `ClinicalNoteViewSet` uses the default 20-per-page pagination. Used by the client profile, the notes page and the workspace timeline.
  - Calendar: `useAppointments` asks for `page_size: 200` but `StandardPagination.max_page_size` is 100 (`backend/config/pagination.py`); only `results` is read and `next` is ignored (`frontend/src/features/appointments/hooks/useAppointments.ts:37-66`). The branch filter is applied in the browser **after** the 100-row cut, so other branches use up the slots.
  - Client profile and workspace: `appointments/?patient=…&page_size=100`.
  - 85 call sites read `.results` against 6 references to `.next`.
  - The same defect in Outcome History was fixed on 2026-11-30 (CHANGELOG).
- **Impact:** older clinical notes missing for patients with more than 20; appointments missing from busy calendar weeks, which can mislead staff about free slots; possibly services, staff, packages and other lists over 20.
- **Solution:** per list, either filter on the server so the page is small enough (calendar: send `clinic_branch` and practitioner), or follow `next`, or add real paging in the UI. Audit all 85 call sites and classify by maximum realistic size.

### F-03 — `activity_timeline` endpoint always fails · P1 · **Fixed 2026-12-04 (Phase 0)**
- **Evidence (measured):** `GET /api/patients/{id}/activity_timeline/` → 500 `ModuleNotFoundError: No module named 'apps.clinical_template'` (`backend/apps/patients/views.py:328`). **Correction (2026-12-04):** the frontend defines `getPatientActivityTimeline` (`patient.api.ts`) but no component calls it, so users did not see the error. Fixing it showed further defects: documents imported from a non-existent `apps.case_documents`, a missing `is_locked` field on notes, and session logs read through `recorded_by`, `reason` and action codes that do not exist.
- **Fix:** see [implementation notes](IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04).

---

## B. Frontend

### F-04 — One 5.5 MB JavaScript bundle for every page · P1
- **Evidence (measured):** `dist/assets/index-*.js` 5,546,414 bytes, 1,479,876 gzipped; 67 static imports and no `React.lazy` in `src/app/App.tsx`. Libraries only some screens need are in it: Tiptap (17 files), Recharts (6), Leaflet (3), Konva, jsPDF, both html2canvas and html2canvas-pro, motion, reCAPTCHA. The public landing page and login load the same bundle.
- **Impact:** download, parse and compile before the first screen; worst on mobile and slow networks. **Not measured:** real LCP/INP (no Core Web Vitals data in the repo).
- **Solution:** route-level `React.lazy` with `Suspense` (public site, auth, dashboard, diary, clients, workspace, reports, setup, manage, portal); `build.rollupOptions.output.manualChunks` for large vendors; pick one of html2canvas or html2canvas-pro. Measure with Lighthouse before and after.

### F-05 — Unused render-blocking fonts and an oversized favicon · P1 (quick win)
- **Evidence (verified):** `frontend/index.html` loads Google Fonts *M PLUS Rounded 1c* (7 weights) and *Nunito* (22 weight and italic variants) as a blocking stylesheet; neither name appears anywhere in `src/`. The app's fonts are Inter and Plus Jakarta Sans from `@fontsource` (`src/main.tsx`). The favicon and touch icon are a 318 KB SVG.
- **Solution:** remove the two `preconnect` links and the stylesheet; use a small favicon (PNG or optimised SVG).

### F-06 — The layout remounts on every page change · P2
- **Evidence (measured):** each authenticated page renders its own `<DashboardLayout>` (no layout route in `App.tsx`). In the production build every navigation reopened the notification and presence sockets and refetched both unread counts (journey steps 3, 4, 5 and 7).
- **Solution:** a layout route with `<Outlet />` around authenticated pages; move the notification, presence and occupancy sockets to an app-level provider.

### F-07 — Presence socket rejected in production · P1 (functional) · **Connection fixed 2026-12-04 (Phase 0); live updates still missing**
- **Correction (2026-12-04):** a second cause was found during the fix. No server code sends chat messages to a user's `user_<id>` group (`ChatConsumer` broadcasts only to the conversation room), so the presence socket has nothing to deliver even once connected. The badge refreshes only from `conversations/unread_count` when the layout mounts. A server-side fan-out is proposed in the [implementation notes](IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04); not built.
- **Evidence (verified):** `useUnreadCount.ts:78` opens `/ws/presence/?token=…`; `apps/common/ws_auth.py` accepts URL tokens only when `DEBUG`, so production refuses the connection (`PresenceConsumer.connect` closes with 4001). The hook retries with backoff up to its limit, on every mount. Live unread-message badges therefore do not update in production. **Not verified in production.**
- **Solution:** send the token as the `bearer` subprotocol like the other hooks; one shared presence connection.

### F-08 — Unread-count polling runs even when the socket is connected · P2
- **Evidence (verified, measured):** `useNotifications.ts:269-274` polls `notifications/unread_count` every 60 s unconditionally; observed once per minute while idle.
- **Solution:** poll only while the socket is down.

### F-09 — Duplicate requests on the busiest screens · P1
- **Evidence (measured, production build):** Diary requests `appointments/?start_date…&page_size=200` and `appointments/portal_bookings/…` twice with identical URLs, `appointments/practitioners/` and `calendar-notes/` twice (with and without branch); Clients list requests `patients/?page=1&page_size=10` twice; Clinical documentation requests `clinical-templates/templates/active/` and `appointments/?patient=…` twice and the note list in two variants.
- **Root cause:** effects that re-run when the selected branch resolves (`useAppointments` depends on the branch but does not send it), separate components fetching the same data with `useEffect`, no shared cache (`QueryClient` defaults, 36 `useQuery` against 416 `useEffect`).
- **Solution:** send the branch to the server and wait for it before the first fetch; share requests through TanStack Query keys (de-duplication) on these screens first; set a sensible `staleTime` for reference data (services, branches, templates).

### F-10 — Autosave sends the whole note every 30 seconds, changed or not · P2
- **Evidence (verified):** `useAutoSave.ts:29-39` posts `dataRef.current` on a fixed interval with no change check; the server encrypts and saves it (`clinical_templates/views.py:307-323`), and the note's `post_save` signal runs (`clinical_templates/signals.py`). Notes contain base64 body charts.
- **Solution:** send only when the content changed since the last save. Keep the save signal's behaviour (see the [regression checklist](REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md#clinical-notes)).

### F-11 — Unused components and packages · P3
- `NotificationBell` and `RightSidebarBookmarks` are never mounted; `react-pdf` and `html-to-image` are never imported; `firebase-admin` and `google-api-python-client` are never imported in the backend. Removal shrinks installs and builds, not runtime.

---

## C. Backend and API

### F-12 — Appointment list: about 2 queries per appointment · P1
- **Evidence (measured):** 44 queries for 17 appointments; the same statement per row: `SELECT id FROM appointments WHERE patient_case_id = ? ORDER BY date, start_time` (17×) and a `COUNT(*) FROM (SELECT DISTINCT …)` (13×).
- **Root cause (verified, `backend/apps/appointments/serializers.py`):**
  - `get_case_session_number` (line 148) looks for `patient_case._ordered_case_appointments`, which the list queryset never sets, so it loads every appointment id of the case for each row.
  - `get_is_covered_by_package` (line 96) runs `session_logs.filter(action='USED').exists()` per row.
  - `get_session_limit_source` (line 183) runs `SessionEngine.get_session_stats` per row; the field is documented as retired (line 171) and kept only for a legacy invoice screen.
  - `get_package_invoices_count` (line 121) runs a COUNT per package-case row.
- **Impact:** the calendar requests up to 100 rows, so roughly 200+ queries per load, twice per Diary visit (F-09). Grows with bookings.
- **Solution:** annotate the session number with a window function over the case (`ROW_NUMBER() OVER (PARTITION BY patient_case_id ORDER BY date, start_time, id)`), matching the current ordering and its inclusion of all appointments in the case; prefetch `USED` session logs; drop or defer `session_limit_source` from the list (keep it on detail or the legacy screen). Guard with a query-count test that does not grow with rows.

### F-13 — Clinical note lists return full decrypted content · P1
- **Evidence (measured):** `GET /api/clinical-templates/notes/` 1,122,842 bytes for 4 notes; content includes `body_chart` as `data:image/png;base64`. The client profile requests the patient's notes only to list them. `print_note` 277 KB for one note.
- **Also:** `ClinicalNoteViewSet.get_queryset` printed and ran `queryset.count()` on every request (`clinical_templates/views.py:179-181`). **Fixed 2026-12-04 (Phase 0).**
- **Solution:** a list serializer with summary fields (date, template, status, author, case) and the full note on demand; remove the `print()` and COUNT. Longer term, store chart images as encrypted files instead of inline base64 (needs a data migration plan).

### F-14 — Fixed cost on every API request · P1
- **Evidence (measured):** a trivial endpoint (`notifications/unread_count`) runs 5 queries: the same full `users` row twice (all columns, including the password hash), the user's clinic, then 2 counts. `SubscriptionMiddleware` authenticates the JWT itself (`apps/subscriptions/middleware.py:27-41`), then DRF's `JWTAuthentication` does it again. Plus a cached subscription check (Redis round trip in production) and a database connection opened and closed per request (`CONN_MAX_AGE=0`, SSL). Local connection setup: 4.3 ms without SSL. **Not measured:** production connection time to Render PostgreSQL, preflight round trips.
- **Cross-origin:** the production frontend calls `malasakit-webservice.onrender.com` from `malasakitsystems.com` with an `Authorization` header, so browsers send CORS preflights. The default `CORS_PREFLIGHT_MAX_AGE` is 1 day, but Chrome caps the preflight cache at 2 hours and it is per URL, so date-range and id URLs keep needing new preflights. **Hypothesis:** a noticeable share of perceived latency for users in the Philippines if the Render region is in the US.
- **Solution:** reuse the user the middleware already resolved (set it on the request for DRF, or move the subscription check into a DRF permission); after measuring, add connection pooling (Django 5.1+ native pool needs psycopg 3, currently psycopg2-binary; or PgBouncer); check the Render region; consider serving the API under the same site (for example `api.malasakitsystems.com` with long preflight caching, or a same-origin proxy) and measure.

### F-15 — Permission checks query once per feature for permission-group users · P2
- **Evidence (measured):** `users/me` 6 queries for the Owner, 13 for a Branch Manager with a group, 11 for a Practitioner with a group. `PermissionGroup.get_permission` runs `feature_permissions.get(...)` per check (`apps/accounts/models.py:366-371`); `/api/users/` repeats it per listed user (8×).
- **Solution:** load the group's permissions once per request (`get_permissions_dict`) and memoise on the user object. No cross-request cache is needed; if one is added, invalidate on group change (`permission_events.py` already emits changes).

### F-16 — Other per-row query patterns · P2
- **communication-logs:** clinic per row and reply count per row → `select_related` and `annotate(Count('replies'))`.
- **invoices:** user and payments per row → `select_related` and `prefetch_related('payments')`.
- **users:** permissions and branch access per user → prefetch.
- **patient-cases:** user and patient per row → `select_related`.
- **reports/practitioner_performance:** COUNT per practitioner → one grouped aggregate.
- **contacts/stats:** 7 COUNTs → one `values('contact_type').annotate(Count)`.
- **block-appointments:** user and practitioner lookups repeated → `select_related`.

  Each needs a query-count regression test.

### F-17 — Logging and `print()` in request paths · P2 · **Partly fixed 2026-12-04 (Phase 0)**
- **Fixed:** the prints in the clinical note viewset and serializer, the user-removal prints and the patient-validation print; payload, name and free-text log lines listed in the implementation notes. **Not changed:** other `logger.info` volume in hot views, staff emails in account and audit lines (now masked by the filter), and the prints in `practitioner_deactivation.py`, `letters/services.py` and the unused `LocalGatewayProvider`.
- `print()` in request code: `clinical_templates/views.py:179-181`, `clinical_templates/serializers.py:194,196`, `accounts/views.py:1762-1792` (includes user email), `patients/views.py:941`. Many `logger.info` calls in hot views. Costs CPU and log volume, and some include personal data.

---

## D. Database

### F-18 — Indexes cover the main paths; some are duplicated · P3
- **Evidence (verified on the scratch copy):** appointments `(clinic_id, date, status)`, `(practitioner_id, date)`, `(patient_id, date)`; clinical notes `(patient_id, date)`, `(clinic_id, date)`; invoices `(clinic_id, invoice_date)`, `(patient_id, invoice_date)`; notifications `(clinic_id, created_at)`; notification reads `(user_id, notification_id)`; patients `(clinic_id, last_name, first_name)`, `(clinic_id, is_archived)`.
- **Duplicates:** `clinical_notes_v2` appointment_id and patient_case_id twice each; `invoices.invoice_number` twice; `payments.receipt_number` twice; `user_branch_access` branch_id and (user_id, branch_id) twice; `patients.patient_number` twice. They add write cost and storage. Check which back unique constraints before removing any.
- **Conclusion:** at the measured scale the problem is query count, not missing indexes. No new index is recommended until `EXPLAIN (ANALYZE, BUFFERS)` on staging with realistic volumes shows a sequential scan on a hot query.

### F-19 — Patient search scans the table · P3 (hypothesis at scale)
- `PatientViewSet.search_fields` uses `icontains` on first name, last name, patient number, phone and email. B-tree indexes cannot serve `%term%`. Fine for hundreds or a few thousand patients; at tens of thousands consider `pg_trgm` GIN indexes, **only after measuring**.

### F-20 — Connection management · P1 (needs measurement)
- `CONN_MAX_AGE=0` with SSL means a new connection per request (and per WebSocket database call). The settings comment documents why persistent connections were turned off under ASGI. Pooling is the right fix if the connection cost is significant; see F-14.

### F-21 — Token blacklist tables grow without cleanup · P3
- Refresh rotation with blacklisting is on; no `flushexpiredtokens` job exists in `CRONJOBS` or Celery beat.

### Not measurable here
`pg_stat_statements` is not installed locally, and production query statistics, locks, deadlocks, connection saturation and database CPU are not accessible. See the [testing strategy](PERFORMANCE_TESTING_STRATEGY.md#4-database).

---

## E. Scheduling, inventory and concurrency

### F-22 — Booking overlap check is not protected against concurrent requests · P1 (integrity)
- **Evidence (verified):** `AppointmentSerializer.validate` queries for overlapping appointments (`appointments/serializers.py:307-318`) and `create` saves, with no `transaction.atomic`, no row lock and no database constraint; the appointments app has no `transaction.atomic` at all. Two simultaneous bookings for the same practitioner and time can both pass.
- **Solution:** lock a stable row per practitioner (the pattern already used in `accounts/utils/schedule.py:210`) inside a transaction around validate-and-save, or a PostgreSQL exclusion constraint (needs `btree_gist` and cleanup of existing overlaps). Must come before load tests of booking.

### F-23 — Stock adjustment can lose a concurrent update · P1 (integrity)
- **Evidence (verified):** `adjust_stock` reads `product.quantity_in_stock` from an object loaded outside the transaction and saves a computed value (`inventory/views.py:115-150`) without `select_for_update`.
- **Solution:** lock the product row inside the transaction (or use `F()` updates and re-read), keeping the insufficient-stock check and the movement log consistent.

### F-24 — Calendar data volume and branch filtering · P1
- Covered by F-02, F-09 and F-12: the Diary loads all branches' appointments for the range, cut at 100, twice, then filters in the browser.

---

## F. Messaging and notifications

- Five WebSocket types, all authenticated by user lookup at connect. Keep-alive pings do not touch the database (`notifications/consumers.py:56-61`). Occupancy broadcasts send small events and do not recompute (`appointments/occupancy_events.py`).
- Main costs are client-side churn (F-06, F-07, F-08). Chat saves each message synchronously through `database_sync_to_async` (acceptable).
- **Not measured:** Redis memory, channel-layer message rates, concurrent connection counts.

---

## G. Infrastructure and background work

### F-25 — Capacity and region are unknown · P1 (needs access)
- Gunicorn runs 2 Uvicorn workers, a 120 s timeout and a recycle every 1,000 requests. Render Starter's published size (0.5 CPU, 512 MB) is **not verified** for this account. Region, CPU and memory graphs, restarts and response-time metrics are not accessible. Python's GIL means CPU-heavy work in one request slows others in the same worker. Password hashing measured 77 ms per check on a fast laptop core; expect several times more on a shared 0.5 CPU (acceptable, never weaken).

### F-26 — Background jobs may run twice, or not at all · P1 (needs verification)
- Appointment reminders are scheduled both by Celery beat (`send_appointment_reminders_task`, 8:00) and django-crontab (`send_reminders_cron`, 8:00). django-crontab installs system crontab entries, which a Render web service does not normally run. SMS sending depends on a Celery worker (`dispatch_sms_task.delay`). Emails sent from daemon threads (`patients/views.py:1038,1163`, `letters/views.py:472`, `clinical_templates/views.py:460`) are lost if the worker restarts or recycles mid-send. **Which services exist on Render is not verified.**
- **Solution:** confirm the services; pick one scheduler; send email through Celery with retries.

### F-27 — Sync-only middleware under ASGI · P3
- `SubscriptionMiddleware` is sync-only, which adds a sync-to-async switch per request under ASGI (Django documents roughly a millisecond per switch). Minor; revisit with F-14.

---

## H. Caching

- **Existing:** subscription status per user for 60 s (`sub_active_{user}`); some report or reference endpoints answered with 0 queries on a second call for one user, so view-level caches exist there. Redis is shared by the cache, the Channels layer and the Celery broker.
- **Recommendation:** fix queries first (F-12 to F-16). Safe candidates later: per-request memoisation of permissions (F-15); short-lived, clinic-scoped caches of reference data (services, branches, templates metadata) with explicit invalidation on save. **Do not** cache patient, note, invoice or appointment payloads in shared keys. Note the earlier finding that dev and scratch backends share an un-namespaced Redis: keys must include the clinic and, where relevant, the user.
