# System architecture and feature inventory

**Status:** Proposed (audit). Verified against the code on 2026-12-04 unless marked otherwise. Back to the [summary](EXECUTIVE_SUMMARY.md).

## 1. Verified stack

| Layer | Technology (verified) | Evidence |
|---|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind 4, React Router 7, Zustand (auth store), TanStack Query 5 (36 uses), Axios; Tiptap editor, Recharts, Leaflet, Konva, jsPDF, html2canvas and html2canvas-pro | `frontend/package.json`, `src/main.tsx`, `src/lib/queryClient.ts` |
| Frontend hosting | Vercel, single-page rewrite to `index.html` | `frontend/vercel.json`; `@vercel/analytics` in dependencies |
| API base in production | `https://malasakit-webservice.onrender.com/api` when the page is on `malasakitsystems.com` or `*.vercel.app`, so cross-origin | `frontend/src/lib/axios.ts:5-14` |
| Backend | Django 5.2.7, Django REST Framework 3.16, SimpleJWT 5.5, django-filter, Channels 4.3 with channels-redis | `backend/requirements.txt`, `config/settings.py` |
| App server | Gunicorn 23 with `uvicorn.workers.UvicornWorker`; 2 workers (`WEB_CONCURRENCY`), timeout 120 s, `max_requests` 1000 ± 100 | `backend/gunicorn.conf.py` |
| Request handling | ASGI; sync views run in a thread per request (`ThreadSensitiveContext`); no async views | Django `core/handlers/asgi.py:161`; no `async def` in app views |
| Database | PostgreSQL (dev: 18.4 local). Production via `DATABASE_URL`, SSL required, `CONN_MAX_AGE=0`, `CONN_HEALTH_CHECKS` | `config/settings.py:272-313` |
| Cache | Redis `RedisCache` when `REDIS_URL` is set, else local memory | `config/settings.py:126-146` |
| WebSockets | Channels, Redis channel layer in production (in-memory when `DEBUG`) | `config/settings.py:96-110`, `config/asgi.py` |
| Background jobs | Celery 5.6 (Redis broker); one beat schedule (8:00 reminders). django-crontab with 7 jobs (reminders, communication reminders, follow-ups, subscription expiry, password rotation). SMS dispatch uses `dispatch_sms_task.delay` | `config/settings.py:149-167, 235-251`, `apps/*/tasks.py` |
| Files | Cloudinary (`AutoMediaCloudinaryStorage`) in production; WhiteNoise for static files | `config/settings.py:414-433` |
| Auth | JWT (access 10 h, refresh 7 days, rotation and blacklist), PBKDF2-SHA256 with 1,000,000 iterations, email login backend | `config/settings.py:336-394`, `apps/accounts/backend.py` |
| RBAC | Roles (Owner, Branch Manager, Practitioner, Staff, Read-only), permission groups with per-feature levels (none / view / edit), branch access table | `apps/accounts/models.py:668-710`, `apps/accounts/utils/rbac.py`, `apps/common/permissions.py` |
| Logging | `apps` and `django` loggers at INFO to the console and ERROR to `logs/django.log` | `config/settings.py:467-512` |

**Hosting (owner-confirmed 2026-11-14, not visible in the code; not re-verified in this audit):** Render Web Service Starter, PostgreSQL Basic-256mb, Key Value Starter. The Render region, the presence of Celery worker and beat services, and whether django-crontab runs at all on Render are **not verified**. See [implementation notes](IMPLEMENTATION_NOTES.md#open-questions).

## 2. External integrations

| Integration | Used in | Synchronous in a request? |
|---|---|---|
| SMTP email (Gmail by default) | appointments, notifications, common, accounts services | Mostly from views; four places start a daemon thread (`patients/views.py:1038, 1163`, `letters/views.py:472`, `clinical_templates/views.py:460`) |
| Twilio SMS | notifications | Through Celery `dispatch_sms_task` |
| Android SMS gateway (`android/` app) | `apps/gateway`, `apps/smsgateway` | Device polls the API; dispatch via Celery |
| PayMongo | subscriptions | Checkout and webhook |
| Cloudinary | media storage | Uploads in requests |
| Google reCAPTCHA | registration and public forms | Verification call in requests |
| Google Gemini | public AI chat (`apps/common/services/gemini_service.py`) | Yes, throttled 15/min |
| firebase-admin, google-api-python-client | installed, **no import found** | Not used (deployment weight only) |

## 3. Backend modules

Sizes exclude migrations and tests.

| App | Code lines | Views lines | Main responsibility |
|---|---:|---:|---|
| accounts | 7,893 | 2,903 | Users, auth, roles, permission groups, branch access, practitioner schedules across clinics |
| appointments | 6,823 | 2,693 | Appointments, recurring, block appointments, calendar notes, schedules, reminders, portal bookings, WebSockets (calendar, occupancy) |
| patients | 6,006 | 2,450 | Patients, cases, intake and consent, merge, private package sessions, portal |
| reports | 3,330 | 3,126 | Dashboard metrics, analytics, occupancy, revenue, performance and other reports |
| billing | 3,289 | 1,584 | Invoices, versions, payments, services, bulk invoicing, PhilHealth and HMO claims |
| notifications | 2,868 | 683 | Notifications, communication logs and replies, reminders, WebSocket |
| outcomes | 2,065 | 313 | Outcome measure library, assessments, builder |
| gateway | 2,039 | 1,114 | Android SMS gateway devices and pairing |
| clinical_templates | 1,973 | 736 | Note templates, clinical notes (encrypted), versions, audit, autosave, print |
| subscriptions | 1,920 | 340 | Subscription, invoices, PayMongo, middleware |
| clinics | 1,618 | 626 | Clinics and branches, practitioners, locations, services, consent forms |
| common | 1,247 | 204 | Encryption, permissions, email, AI, WebSocket auth |
| letters | 1,222 | 514 | Letter templates, letters, PDF |
| support, records, inventory, messages, smsgateway, contacts, integrations | 272–693 each | | Feedback, legacy records, stock, staff messaging, SMS, contacts, integrations |

115 tables and 587 indexes in the development copy.

**WebSockets** (`config/asgi.py`): `/ws/notifications/`, `/ws/messages/<id>/`, `/ws/presence/`, `/ws/calendar/`, `/ws/occupancy/`, all behind `JWTAuthMiddleware`, which reads the token from the `Sec-WebSocket-Protocol` header (from the URL only when `DEBUG`).

**Signals with side effects** (`post_save`): Appointment → occupancy broadcast; ClinicalNote → marks the appointment Completed; Invoice; Patient and PortalBooking → notifications; User and Clinic → subscription and permission setup.

## 4. Frontend modules

22 feature folders under `frontend/src/features/`: appointments (Calendar 3,392 lines, Diary 1,622), auth, billing, clinic-messages, clinic-setup, clinical-documentation, clinical-template, clinics, contacts, dashboard, landing (public site and user manual), manage, notifications, outcomes, patient-portal, patients, profile, records, reports, settings, setup, support.

- **Routing:** 65 routes in `src/app/App.tsx`, all statically imported (no `React.lazy`). Each authenticated page renders its own `<DashboardLayout>` (no layout route).
- **Data loading:** mostly `useEffect` plus service functions (416 `useEffect` in `.tsx` files, 36 `useQuery`). Default `QueryClient` (no `staleTime`).
- **Real time:** five WebSocket hooks (notifications, presence, chat, calendar, occupancy) and a 60-second unread-count poll.
- **Build output:** one main chunk `index-*.js` of 5,546,414 bytes (1,479,876 gzip); CSS 270 KB; manual chapters are separate chunks.

## 5. Critical user journeys

Recorded in a production build against the scratch copy (Owner, one patient with one case). Counts are API requests per step; WS are WebSocket connections opened.

| Journey step | API requests | Duplicates | WS opened | Requests |
|---|---:|---:|---:|---|
| Sign in → Dashboard | 8 | 0 | 3 | `POST auth/login`, `subscription/status`, `reports/live_occupancy`, `reports/dashboard_metrics`, `reports/dashboard_analytics`, `conversations/unread_count`, `notifications/unread_count`, `reports/clinician_performance` |
| Dashboard → Diary | 16 | 2 | 3 | `appointments/practitioners` (×2 forms), `clinic-services`, `clinics/branches`, **`appointments/?start_date…&page_size=200` ×2**, **`appointments/portal_bookings` ×2**, `block-appointments`, `calendar-notes` (×2 forms), `users`, `appointments/today-arrivals`, `appointments/daily_stats`, both unread counts |
| Diary → Clients list | 4 | 1 | 3 | **`patients/?page=1&page_size=10` ×2**, both unread counts |
| Clients → Client profile | 6 | 0 | 2 | `patients/9`, `appointments/?patient=9&page_size=100`, `clinical-templates/notes/?patient=9` (full content), `patient-cases/?patient=9`, both unread counts |
| Profile → Clinical documentation | 13 | 2 | 0 | **`clinical-templates/templates/active` ×2**, **`appointments/?patient=9&page_size=100` ×2**, notes by patient and by case, case documents, consent documents, outcome assessments and trend, patient, cases, `clinics/my_clinic` |
| Back to Dashboard (in-app) | 6 | 0 | 3 | Dashboard reports again, both unread counts |
| Idle on Dashboard, 65 s | 1 | 0 | 0 | `notifications/unread_count` (poll) |

Not recorded (no data or would send messages): messaging send, notifications mark-as-read, inventory transaction, staff branch assignment, report export, patient portal booking, invoice and payment. Their endpoints are covered by the per-endpoint measurement in the [findings](PERFORMANCE_AUDIT_FINDINGS.md#measured-endpoint-costs).

## 6. Module dependencies that matter for performance

- **Every API request:** `SubscriptionMiddleware` (JWT decode, user lookup, cached subscription check) → DRF `JWTAuthentication` (second user lookup) → view permission classes (`HasFeaturePermission` → `User.has_feature_permission` → `PermissionGroup.get_permission`, one query per check for group users) → branch scope (`get_all_branches`, `validate_diary_branch`).
- **Calendar:** `AppointmentViewSet` + `AppointmentSerializer` (session number, package coverage, session stats per row), `BlockAppointmentViewSet`, `CalendarNoteViewSet`, `appointments/practitioners`, `daily_stats`, `portal_bookings`; real-time updates through `/ws/calendar/`.
- **Clinical documentation:** `ClinicalNoteViewSet` (`clinical-templates/notes/`) + `ClinicalNoteSerializer` (decrypts `encrypted_content`), templates, letters, case documents, outcome assessments.
- **Patient data isolation:** branch scoping in each viewset `get_queryset` (`DiaryBranchScopeMixin`, `get_assigned_branch_ids`, clinic `main_clinic` → `get_all_branches`). Any optimisation of these querysets must keep the same filters.
