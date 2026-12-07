# Architecture

Current architecture of Malasakit PMS. Only facts confirmed in the code go here. Last verified: 2026-10-20.

When something changes, update this file in place and add a CHANGELOG entry. Record significant decisions in the [Decisions](#decisions) log.

## Repository layout

| Path | Contents |
|------|----------|
| `backend/` | Django project (`config/`) and apps (`apps/`) |
| `frontend/` | React + TypeScript single-page app built with Vite |
| `android/` | Android project (Gradle Kotlin DSL) |
| `docs/development/` | Development notes (this folder) |
| `docs/research/` | Research notes: outcome measures, anatomical charts, competitor apps |
| `.claude/skills/` | Project Claude Code skills, listed in [SKILLS.md](SKILLS.md) |

## Backend

**Stack** (pinned in `backend/requirements.txt`): Django 5.2.7, Django REST Framework 3.16.1, `rest_framework_simplejwt` (JWT auth with token blacklist), Celery 5.6.3 + django-celery-beat 2.9.0, Channels 4.3.2 + channels_redis 4.3.0, Daphne 4.2.1 / Uvicorn 0.30.6 / Gunicorn 23.0.0, PostgreSQL via psycopg2-binary 2.9.10, WeasyPrint 63.1 (PDF), WhiteNoise 6.11.0, Cloudinary 1.44.1, django-storages 1.14.6, boto3. Installed but never imported (performance audit F-11, 2026-12-07): django-storages, boto3, reportlab, firebase-admin and google-api-python-client.

**Config entry points** (`backend/config/`):
- `settings.py` — all settings. Custom user model: `accounts.User`.
- `urls.py` — root URL routing.
- `asgi.py` / `wsgi.py` — server entry points (`ASGI_APPLICATION = 'config.asgi.application'`).
- `celery.py` — Celery app. `cron.py` — scheduled jobs.
- `storage.py` — `AutoMediaCloudinaryStorage`, the media storage used when `DEBUG` is off.
- `pagination.py` — shared DRF pagination.

**Environment-dependent behavior** (from `settings.py`):

| Concern | `DEBUG` on (local) | Production |
|---------|-------------------|------------|
| Database | PostgreSQL from `DB_*` env vars | `DATABASE_URL`, SSL required, `conn_max_age=0` (ASGI-safe), health checks and TCP keepalives |
| Channel layer | In-memory | Redis (`REDIS_URL`) |
| Media storage | Local filesystem (`backend/media`) | Cloudinary (`config.storage.AutoMediaCloudinaryStorage`) |
| Static files | WhiteNoise (compressed manifest) | WhiteNoise (compressed manifest) |

**Apps** (`backend/apps/`): accounts, appointments, billing, clinical_templates, clinics, common, contacts, gateway, integrations, inventory, letters, messages, notifications, outcomes, patients, records, reports, smsgateway, subscriptions, support.

### Security controls

As verified 2026-10-31. The open gaps and proposed fixes are in the CHANGELOG entry "Security controls checklist review" (2026-10-31, Proposed). **Current consolidated risk list and roadmap (2026-12-06):** [PROJECT_STATUS_AND_ROADMAP.md](PROJECT_STATUS_AND_ROADMAP.md), sections 5 and 10.

| Concern | Current implementation |
|---------|------------------------|
| Authentication | Email + password (`apps.accounts.backend.EmailBackend`), JWT via `rest_framework_simplejwt` with rotation and blacklist. Refresh (`/api/auth/token/refresh/`) is served by `AtomicTokenRefreshView` (`apps/accounts/token_refresh.py`; task B1, deployed 2026-12-06). SimpleJWT's checks and rotation run in one transaction that holds a row lock (`SELECT … FOR UPDATE`) on the presented token's `OutstandingToken` row. So a refresh token is used once even when several requests carry it at the same time; the others get 401. It relies on READ COMMITTED (PostgreSQL's default; the project sets no isolation level; Render's level Requires production confirmation). **Deployment dependency (verified 2026-12-06):** B1 must not deploy before the Release 1 frontend and a small frontend change (A3a) are live. A3a makes a tab wait briefly for another tab's new token before a refused refresh ends the session. Against B1, the current frontends sign users out. The Release 1 frontend ended every tab's session in 19 of 30 simultaneous two-tab refreshes in Firefox. Its page-load check (`verifyAuth` → `silentRefresh`, unchanged since `HEAD`) has no check for another tab's newer token and signed every tab out in 28 of 30 simultaneous two-tab reloads (13 of 30 against the stock refresh). The `HEAD` frontend signed one tab out at every first expiry when the page sent several requests ([plan 8.3](security/AUTHENTICATION_HARDENING_PLAN.md#83-b1-pre-deployment-verification-2026-12-06)). **A3a is deployed (2026-12-06, together with B1; see Sessions):** with it, those sign-outs were 0 in every browser against B1 ([plan 8.4](security/AUTHENTICATION_HARDENING_PLAN.md#84-task-a3a-cross-tab-hand-off-after-a-refused-refresh-2026-12-06)). ~~Order: Release 1 → confirm READ COMMITTED on Render → A3a → about a day later, B1.~~ Superseded (2026-12-06): all three were deployed the same evening, and Render's isolation level is not yet confirmed (plan 8.5). No MFA; OTP only for Owner sign-up and password reset. Lockout: 5 failures per IP+email per 15 min, 50 per IP (`accounts/services/login_throttle_service.py`). |
| Passwords | Django default PBKDF2-SHA256; validators: min length 8, common, numeric, user-attribute similarity. Staff temporary passwords expire in 48 h with forced change. |
| Sessions | Access token 10 h, refresh token 7 days, both in `localStorage`. Inactivity logout (10 h) and close-browser logout are browser-side only (`hooks/useInactivityLogout.ts`, `store/auth.store.ts`). The store's `logout()` does not call `/auth/logout/`, so refresh tokens are not blacklisted on logout. Silent refresh on a 401 (`frontend/src/lib/axios.ts`, 2026-12-05): one refresh at a time per tab; the rotated refresh token is stored; only a refused refresh (400/401, or no access token in the answer) signs the user out, while a network or server error keeps the session and the caller gets a retryable error. Superseded (2026-12-05): every 401 started its own refresh, the rotated refresh token was discarded, and any refresh failure signed the user out.<br><br>**Hand-off after a refused refresh (task A3a, deployed 2026-12-06):** a tab whose refresh is refused waits up to 3 s for another tab's newer refresh token (`waitForRefreshTokenReplacement` in `lib/axios.ts`: the `storage` event plus a re-read every 100 ms; settings in `REFRESH_HANDOFF`). It carries on with that token and never deletes it (`endSession(refused)`); it signs out only if none appears, or at once if the tokens were removed. The page-load check (`silentRefresh` in `store/auth.store.ts`) uses the same wait after a refusal and returns the other tab's access token. This is the minimal first part of A3: tabs still do not lock or message each other.<br><br>**Cross-tab and revocation (verified 2026-12-06; all pre-existing):** every tab of a browser profile shares these tokens, but nothing coordinates the tabs: no BroadcastChannel or Web Lock, and no `storage` listener apart from A3a's brief wait after a refused refresh. Sign-out (`logout()`) clears the session and the React Query cache in its own tab only. Reproduced in Chrome, Brave and Firefox: <br>• other tabs keep patient screens and WebSockets after sign-out;<br>• after another user signs in, a stale tab keeps the first user's screens while sending the second user's token;<br>• a tab opened without an opener, an idle background tab or a lost refresh race can end the session for every tab (the lost-race case is handled by A3a, deployed 2026-12-06: 0 sign-outs in the scratch runs);<br>• store updates write stale tokens back to `auth-storage`.<br>Server, reproduced on a scratch copy: <br>• ~~simultaneous refreshes of one refresh token all succeed (rotation is not atomic)~~ Superseded (2026-12-06): fixed by task B1 (deployed 2026-12-06); exactly one succeeds and the others get 401 (see Authentication);<br>• `/auth/logout/` blacklists any refresh token it is sent and refuses a request without a valid access token;<br>• password changes and resets revoke no session;<br>• access tokens keep working up to 10 h after logout.<br>Server-side clinic scoping holds for the endpoints that work exercised. Not for Owners on `/api/attachments/`, `/api/reports/` and the legacy `/api/clinical-notes/`: reproduced 2026-12-06, SEC-23 in the project status, [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) CF-01. **Fixed in the code by R-27 (2026-12-06; committed as `c07e8d3` and pushed, owner-reported 2026-12-07; deployment not confirmed. Superseded (2026-12-07): "uncommitted and not deployed"):** the three viewsets and their serializers use `apps/common/clinic_scope.py`. Owners are limited to their clinic family (`User.get_managed_branches()`), and other roles to their own clinic. Related fields on writes are limited to the same scope or the same customer. **Archived clinical notes (R-29, 2026-12-07; in the working tree, not committed or deployed):** the `archived` and `restore` actions of `clinical_templates.ClinicalNoteViewSet` now use the viewset's own scope (`_scope_to_user`, shared with `get_queryset()`): clinic family for Owners, allowed branches for others. A patient or note outside that scope answers 404. Superseded (2026-12-07): "Not covered: … no clinic or branch scope (SEC-26)". Plan and evidence: [authentication hardening plan](security/AUTHENTICATION_HARDENING_PLAN.md) (tasks B1 and A3a deployed on 2026-12-06; the other tasks Proposed). |
| Authorization | `IsAuthenticated` default; permission groups (None/View/Edit per feature) and clinic/branch scoping in `accounts/utils/rbac.py`. Open gaps F5–F7 (see FEATURES.md, Roles & permissions). |
| Audit | Per-domain audit models: `ClinicalNoteAuditLog`, `InvoiceAuditLog`, `UserRoleChangeLog`, `PrivatePackageSessionAuditLog`, `PatientMergeLog`, `OutcomeAssessmentAuditLog`, plus notification logs. No login or record-view log (except outcome measures). |
| In transit | Production: SSL redirect, secure session/CSRF cookies, nosniff, `X_FRAME_OPTIONS=DENY`; database `ssl_require=True`. No HSTS. **Web app (2026-12-06 review, code):** Vercel serves the single-page app with no Content Security Policy or other security headers (`vercel.json` has only a rewrite), while tokens live in `localStorage`; production CORS still allows `localhost`, `127.0.0.1` and private-LAN origins (not gated by `DEBUG`). |
| At rest | Fernet field encryption (`apps/common/encryption.py`, key `FIELD_ENCRYPTION_KEY`, required in production) for clinical note content and outcome answers. Everything else relies on Render (PostgreSQL) and Cloudinary (files) disk encryption. Cloudinary uploads use the default public delivery type. **2026-12-06 review (code):** this includes patient attachments, case documents, rendered letter PDFs and report files (`config.storage.AutoMediaCloudinaryStorage`; no private or authenticated delivery anywhere), so a file URL opens without sign-in or expiry. Tracked as SEC-22 / R-26 in the project status.<br><br>**2026-12-06 investigation** ([Cloudinary file security investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md)).<br>Verified offline with the installed SDK and fake credentials:<br>• uploads send `use_filename`, `folder`, `resource_type` and `tags`, but no delivery `type`;<br>• delivery URLs are unsigned with no expiry; the PDF `sign_url=True` links carry a permanent, deterministic signature;<br>• server reads (`_open`, `exists`, `size`, the letter email) fetch the public URL;<br>• `delete` sends no `type`.<br>Reproduced on a scratch copy with a storage spy:<br>• letter PDF names contain the patient's name;<br>• one letter PDF is shared by `Letter.rendered_pdf` and its `CaseDocument.file`;<br>• no code path deletes a patient file.<br>Whether the real account serves each file type without restriction is not tested. The proposed target (authenticated assets, UUID public IDs, short-lived links issued after queryset authorization, reference-counted deletion) is in the investigation, not built. |
| Logs (2026-12-04) | `ScrubSensitiveFilter` on every handler redacts `?token=` and masks email addresses and phone numbers. Code must not log clinical content, payloads, names or free text; `apps/common/test_logging_privacy.py` guards the patterns removed in Phase 0. All five WebSockets authenticate with the `bearer` subprotocol; a `?token=` query string is accepted only when `DEBUG` is on. Earlier personal and clinical data in logs: [assessment](security/2026-12-04-log-privacy-assessment.md) (Pending, for the DPO). |
| Print pages (2026-12-05, Release 1 deployed 2026-12-06) | Server-rendered print pages (clinical note `print_note_html`, invoice `print`) are fetched by the app with the normal `Authorization` header and shown in the shared `PrintPreviewModal` (`frontend/src/components/print/`): an `<iframe srcdoc>` with `sandbox="allow-same-origin allow-modals"` (no `allow-scripts`); the parent calls the frame's `print()`. Never add `allow-scripts` to it. All four print responses (`print_note`, `print_note_html`, invoice `print`, `download-pdf`) go through `apps/common/print_security.secure_print_response`: `Cache-Control: no-store, private`, `Referrer-Policy: no-referrer`. HTML pages also get a per-response CSP from `build_print_csp` (`script-src 'none'`, styles inline only, images and fonts from the exact origins the view computed), repeated in a `<meta>` tag because headers do not apply to `srcdoc`. Adding an external image, stylesheet or font to a print template means adding its origin to the view's CSP. Still accepted until Release 2: `?token=` through `QueryParamJWTAuthentication` (`apps/billing/authentication.py`) on `print_note_html`, invoice `print` and `download-pdf`, for an old cached frontend; no current frontend code builds such a URL (`billingApi.print` is dead and deprecated). Superseded (2026-12-05): the note editor opened `print_note_html/?token=` in a new tab. [Remediation plan](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md) · [investigation](security/2026-12-04-print-url-token-investigation.md) (Pending until Release 2). |
| Backups / DR | Render-managed database backups and restore (owner-confirmed, not in code). Cloudinary files are outside Render backups. No written runbook. |

### Hosting (current and proposed)

**Current (owner-confirmed, not in code):** Render Web Service Starter, PostgreSQL Basic-256mb and Key Value Starter, about $24 a month ($7 web, $7 database including 1 GB of storage, $10 Key Value). The web process is Gunicorn with Uvicorn workers (`backend/gunicorn.conf.py`).

**Performance audit (2026-12-04, Proposed):** measured facts and a phased plan are in [performance-audit/](performance-audit/EXECUTIVE_SUMMARY.md). Verified there: production frontend calls the API cross-origin (`malasakitsystems.com` → `malasakit-webservice.onrender.com`, `frontend/src/lib/axios.ts`); every API request opens a new database connection (`CONN_MAX_AGE=0`) and loads the user twice (subscription middleware and DRF JWT authentication); the frontend ships as one 5.5 MB JavaScript chunk (1.48 MB gzip) with no route splitting, and each authenticated page renders its own layout (no layout route). The Render region and resource use were not verified.

**Performance audit (2026-12-07, Proposed):** [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md) re-verifies the findings above at `c07e8d3` and adds F-28 to F-47. Architecture facts it records (code-confirmed; the production side is Unverified):
- **Reminders have three triggers:**
  - Celery beat (`send-appointment-reminders-daily`);
  - django-crontab (`CRONJOBS`, 8:00 AM);
  - an HTTP webhook, `TriggerRemindersWebhookView` at `/api/appointments/trigger-reminders/`, which runs the reminder command inside the web request.
  Which of them run on Render is unknown.
- **Email in requests:** four email sends run in daemon threads. Several request paths send email synchronously: booking create, cancel, bulk cancel, new patient, portal booking. `EMAIL_TIMEOUT` is not set.
- **One Redis instance** carries the cache, the Channels layer, Celery and the OTP and throttle state. `SubscriptionMiddleware` reads the cache without catching errors.
- **No compression or cache headers:** no `GZipMiddleware`, and `vercel.json` has no cache-header rules.
- **PDFs** (WeasyPrint, xhtml2pdf) render inside web requests.

**Proposed, not adopted (2026-11-10):** DigitalOcean in Singapore, with App Platform, Managed PostgreSQL and Managed Valkey. Recommended starting configuration is $42.15 a month; the performance option is $70.45. See the CHANGELOG entry "Hosting comparison: Render vs DigitalOcean" (Proposed). Nothing in the code or deployment has changed.

## Frontend

**Stack** (from `frontend/package.json`): React 19, TypeScript 5.9, Vite 7, Tailwind CSS 4, React Router 7, TanStack React Query 5, Zustand 5, Axios, React Hook Form + Zod, Tiptap 3 (rich-text editor), Recharts, Leaflet, Konva, jsPDF / react-pdf.

**Structure** (`frontend/src/`):
- `app/` — `App.tsx`, `providers.tsx`, `router.tsx`.
- `features/<area>/` — feature modules: appointments, auth, billing, clinic-messages, clinic-setup, clinical-documentation, clinical-template, clinics, contacts, dashboard, landing, manage, notifications, patient-portal, patients, profile, records, reports, settings, setup, support.
- Shared: `components/`, `hooks/`, `lib/`, `services/`, `store/`, `types/`, `utils/`, `config/`, `events/`, `data/`.

**Dev and deploy:** `vite.config.ts` proxies API requests to `http://127.0.0.1:8000` in development. `vercel.json` rewrites every path to `index.html` (SPA routing on Vercel). **Two GitHub repositories, one codebase (owner-confirmed 2026-12-06):** the backend deploys on Render from `elpisoft/PMS` (moved from `cosdevsph/PMS`), and the frontend on Vercel from `jeremiahpantaras/PMS`. The same commits are pushed to both. A change that needs the backend and frontend together must reach both before either is relied on: on 2026-12-06, B1 reached the backend repository a few minutes before the frontend repository.

**HTTP client** (`lib/axios.ts`): one shared `axiosInstance` attaches the access token and handles the silent refresh (see Security controls, Sessions). The lockfile pins axios **1.13.3**. That release discards the value a response interceptor recovers with whenever a request interceptor is asynchronous, so the instance's request interceptor is declared `synchronous: true`. Keep every request interceptor on it synchronous while 1.13.3 is installed ([remediation plan, 11.7](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md#117-session-refresh-follow-up-2026-12-05)).

**axios upgrade (2026-12-06, scratch copies only, Proposed).** None of the 35 unique advisories against 1.13.3 is exploitable in the browser bundle as used: most are Node-only, and the rest need attacker-controlled options or a separate prototype-pollution bug. 1.21.1 matches its registry integrity and has verified SLSA provenance. It builds, type-checks and passes the session tests with or without `synchronous: true`, and the lint baseline is unchanged. Recommended: 1.21.1 pinned exactly, as its own release, keeping `synchronous: true` with an updated comment ([authentication hardening plan, sections 11–12](security/AUTHENTICATION_HARDENING_PLAN.md#11-investigation-f-axios-advisories)).

**Tests:** `npm test` (from `frontend/`) runs `tests/*.test.mjs` with Node's built-in test runner. The tests load the real modules through Vite's SSR loader (so the `@/` alias and `import.meta.env` work) and replace only the network, with an axios adapter. No test framework dependency. Added 2026-12-05 with `tests/session-refresh.test.mjs`.

## Decisions

Architecture Decision Records, newest first. Each one: date, decision, context, alternatives considered, consequences, status (`Accepted` / `Superseded (YYYY-MM-DD)`).

### ADR-009: User manual chapter ids are permanent URL keys; chapter numbers are display-only

**Date:** 2026-11-01 · **Status:** Accepted and implemented. No migration.
**Decision:** In `landing/data/manual-registry.ts`, `id` is the URL hash and never changes; `chapterNumber` is only what readers see and is allowed to change. Existing chapters keep their original `chapter-N` ids when new chapters are inserted and the rest are renumbered; new chapters get descriptive ids (`inventory`, `audit-logs`). Prev / next links and the sidebar follow the registry order, not the numbers.
**Context:** The client asked for nine new chapters placed in their matching parts, which renumbered 21 of 26 chapters. Using the number as the id would have made every old `#chapter-N` link, such as one shared with a customer by support, open a different chapter.
**Alternatives considered:** append new chapters as 27+ (no renumbering, but related topics end up far apart); id equals number (breaks old links).
**Consequences:** an id such as `chapter-19` can now belong to chapter 24; the registry comment says so. Numbers typed inside each chapter file (section headings, captions, image names) still have to be renumbered by hand or by script when chapters move. Nothing outside the manual links to chapter numbers.

### ADR-008: Outcome measures live in a separate `outcomes` app with immutable versioned definitions

**Status:** Accepted and implemented (2026-10-31); see the CHANGELOG entry of the same date for what differs from the first proposal.
**Decision:** Master definitions are version-controlled JSON loaded into immutable rows keyed by code and version. Each patient assessment stores the version, its answers (encrypted with `FieldEncryptor`), server-computed scores and a snapshot of the scoring rules, so editing a master never changes past results. Clinics enable or disable platform measures. Scoring runs on the server with a fixed set of methods; no formula text from JSON is executed. Chart annotations extend `ClinicalNote.chart_annotation_data` additively with an asset id, version and normalised coordinates.
**Context:** `records.OutcomeMeasure` holds only a free-text name and a score, with no definition, version or answers. Most standard instruments need a licence, so the library must be able to hold definitions that are not yet enabled.
**Alternatives considered:** extending `records.OutcomeMeasure` (no place for items or versions); storing definitions only in code (no clinic-level control).
**Consequences:** four new tables (`outcomes.0001`); the patient merge moves assessments (done); the legacy table stays but is now clinic-scoped. **Differences from the proposal:** no `DRAFT` status; chart markers are kept in the existing `doodle_data` list (no new `points` key, so no backend or note-reload changes); no region IDs. Visibility of a patient's assessments reuses the patients-list branch rule (`outcomes/services.py` `visible_patients`).

**Amendment (2026-11-26):** two additive, data-only features. (1) Options of a choice item may carry ids, so several options can share a score; the saved answer is then the id. (2) A definition may name result bands (`interpretation`): ordered conditions on the total or a subscale, first match wins. The band is computed on the server and stored in the result's `scores`, outside `scoring`, so the scoring snapshot and graph grouping are unaffected and history keeps the band it was given.

**Amendment (2026-11-26, library):** the client's approved list lives in `catalogue.py` (`APPROVED`: code, name, section, order). The library API merges it with the published definitions, so an approved measure is listed before it is built; only published definitions can be switched on or used.

**Amendment (2026-11-27, purpose text):** what each built-in measure is for is kept in `catalogue.PURPOSES` (text, source, link), not in the definition files, so published versions stay unchanged and the text can be corrected without a new version. `GET /api/outcomes/library/<code>/` adds it as `purpose` (null for custom measures). The "How it works" lines are worked out in the frontend from the definition (`scoringFacts`, `bandRules`).

**Amendment (2026-11-27, answer types and hidden measures):** the definition format gained the item type `multi_choice`, the numeric-item property `not_applicable` (saved as the answer `not_applicable`, counted as missing) and the item text `lead`. All additive; earlier definitions and results are unaffected, and no migration is needed. A library measure may be shipped hidden (`licence.approved_for_production` false while it stays in `NEEDS_PERMISSION`). The flag is part of the definition's checksum, so releasing it means publishing a new version.

**Amendment (2026-11-29, whole library released; scoring options):** all 26 approved measures are now library files and released; `NEEDS_PERMISSION` is empty. The definition format gained, all data only and validated in `validation.py`: the missing rule `answered_only` (score from the answered items alone; mean or percentage only); a per-subscale `missing` rule; `scoring.total_needs_subscales`; `scoring.weights` (item multipliers); `scoring.total_from_subscales` (total = sum of subscale scores); `scoring.total_name` (saved with each result as `scores.total.name`); an option `group` heading; `not_applicable` on single-choice items; and `licence.client_decision`, which lets a category B measure be approved without confirmed permission when the decision is recorded. Results gain `scores.total.prorated` or `answered_only` when answers were missing, so the score summary can say which; older results carry neither and keep the old wording. Saved results and earlier versions are unchanged. The full Örebro moved from 1.0.0 (hidden) to 1.0.1 (released); a database that loaded 1.0.0 keeps it as a hidden row.

**Amendment (2026-11-26, custom measures):** `OutcomeDefinition` gained a nullable `clinic` (empty = platform) and `created_by` (migration `outcomes.0003`). The builder writes the same definition format, built and validated on the server (`outcomes/custom.py`), so there is no second engine and no formulas. Tenant isolation is by one query, `visible_definitions(clinic)`, which every list of measures starts from.

### ADR-007: A Branch Manager delegates only inside their clinics and their own level

**Date:** 2026-10-23 · **Status:** Accepted and implemented. No migration.

**Context.** Client feedback: only Owners and Branch Managers grant access; a clinic added to a user widens where they work, not what they may do; a Branch Manager delegates only within their clinics and their own role. Permission groups are one set per clinic group, not per clinic, and a Branch Manager could set any level and reach any user.

**Decision.** Keep the shared groups and enforce the limits where they are written: a ceiling (`ceiling_violations`) on every Branch Manager create / update, a copy lowered to the copier's level, and a "members fit" lock (`group_lock_reason`) that makes a group read-only for a Branch Manager when any member also works outside their clinics. `assign_user` and the staff list use one helper (`users_managed_by`) based on active assignments. Frontdesk and Finance get several clinics through the existing assignment rows (`work_branch_ids`), with the same scope rule as Practitioner schedules. A Branch Manager always manages the three groups; the Owner switch ("Permissions: Edit") is dropped.

**Alternatives considered.**
- *Groups owned per clinic or per Branch Manager:* rejected for now; it needs a data model change and a migration, and the lock plus Duplicate gives the same safety.
- *Keep the Owner switch and add only the ceiling:* rejected by the owner; the ceiling already prevents escalation.

**Consequences.** Every new place that lets a Branch Manager change access must apply `ceiling_violations` and the clinic scope helpers. A shared group can be changed only by the Owner or by copying it.

### ADR-006: A Practitioner's clinics are changed through one schedule write, and access follows active rows

**Date:** 2026-10-23 · **Status:** Accepted and implemented. No migration.

**Context.** A Practitioner works at several clinics through one `UserBranchAccess` row per clinic (the clinic's slice of the combined `duty_schedule`). Three separate write paths existed (user update, `assign_branch`, `update_branch_assignment`), the seat pre-checks counted per clinic while the seat counter counted people, and access helpers ignored `is_active`, so removing a clinic did not remove access.

**Decision.** The user update with the combined `duty_schedule` is the one path for changing a Practitioner's clinics (the Permissions panel and the Staff form both use it); the single-clinic endpoints stay but share the overlap check and re-sync the combined schedule. Seats are charged only when someone newly becomes a clinician. Access helpers use `get_assigned_branch_ids` (active rows plus managed clinics). A Branch Manager's write scope on a schedule is enforced by comparing the blocks outside their clinics with what is stored.

**Alternatives considered.**
- *A new endpoint for adding a clinic:* rejected; it would be a fourth path to keep consistent with validation and seat rules.
- *Count a seat per clinic:* rejected by the owner (one person in different places is one clinician).
- *Let a Branch Manager also move hours at other managers' clinics:* rejected; each manager controls only their clinics.

**Consequences.** Anything that asks "which clinics does this person work at" must use active rows (`get_assigned_branch_ids`), not all rows. The seat counter still reads all rows (an archived or inactive Practitioner still counts).

**Amendment (2026-11-10): the overlap rule is enforced on every write and under a lock.**
- The per-clinic rows (`UserBranchAccess`) are the source of truth for a practitioner's hours; the combined `duty_schedule` on the profile is a mirror. The Branch Manager scope check and the Diary "All branches" availability now read the rows (`schedule_from_accesses`).
- `assign_branch`, `update_branch_assignment` and `deactivate_branch_assignment` take `lock_person` (a row lock on the user) inside a transaction before reading the other clinics, so two simultaneous saves cannot both pass the overlap check. The user update's check is on the submitted payload, which is the whole schedule, so it needs no lock beyond the sync.
- `PractitionerSerializer` no longer accepts the schedule fields and `PractitionerScheduleViewSet` is read-only, so the user update is the only writer of hours.
- Changes that would put upcoming appointments outside the practitioner's hours answer 409 until `confirm_appointment_impact` is sent; nothing is ever cancelled or moved by a schedule change.
- *Alternatives rejected:* a whole-day rule (owner chose time overlap); a database constraint (hours are JSON on several rows, so it cannot express an overlap); a merge tool for duplicate accounts (advisory name warning only).

### ADR-005: A Branch Manager's clinics are flagged rows, and the database enforces one manager per clinic

**Date:** 2026-10-22 · **Status:** Accepted and implemented. **Not yet deployed:** `accounts.0026` and `0027` are unapplied on the development database.

**Context.** `UserBranchAccess` holds every kind of branch link: manager scope, practitioner schedules and plain assignments, and it drives seat counts and schedules. Treating all of a Branch Manager's rows as "clinics they manage" let a practitioner assignment count as management, and "one Branch Manager per clinic" was only checked on one save path with no database backing.

**Decision.** Add `is_managed` to `UserBranchAccess`; a Branch Manager manages exactly their managed rows, and any number of them is allowed. A partial unique constraint (`branch` where `is_managed`) enforces one manager per clinic, and a single helper produces the same message on every path (it names the current manager). The migration backfills existing manager rows and stops, changing nothing, if a clinic already has two. A Branch Manager's staff-management access is fixed in code (`BRANCH_MANAGER_ALWAYS_EDIT`) rather than left to a permission group, and the Owner group is hidden and locked because the Owner has no permission settings.

**Alternatives considered.**
- *A separate table of managed clinics:* rejected; it would duplicate rows that already exist and every reader of `branch_accesses` would need two sources.
- *A foreign key `Clinic.branch_manager`:* not chosen; it would move manager scope out of the table that every current reader already uses, while the flag is a smaller change that keeps one source of truth.
- *Let the permission group decide staff access:* rejected by the owner (Rule 2: always).

**Consequences.** Every place that reads "the clinics a Branch Manager manages" must use `get_managed_branch_ids()` / `get_managed_branches()`, not `branch_accesses`. Access-style checks that ask "which clinics may this user open" still use all rows. Production data with two managers on one clinic must be fixed before migrating.

### ADR-004: Role codes are OWNER and BRANCH_MANAGER; legacy codes are input aliases only

**Date:** 2026-10-22 · **Status:** Accepted and implemented. **Not yet deployed:** migrations `accounts.0025`, `support.0004` and `appointments.0023` are unapplied on the development database.

**Context.** The same two roles were called Admin / Administrator / Owner and Admin Assistant / Manager / Branch Manager in different places, and the stored codes (`ADMIN`, `ADMIN_ASSISTANT`, plus a duplicate `MANAGER` permission-group template) did not match what the owner calls them. The codes were used in about 180 places and stored in users, permission groups, the role-change audit log and support tickets.

**Decision.** One vocabulary everywhere: Owner (`OWNER`) and Branch Manager (`BRANCH_MANAGER`). Codes live in `accounts/roles.py` (backend) and `lib/roles.ts` (frontend). Data migrations convert users (`role`, `roles`), permission-group templates (the `MANAGER` and `ADMIN_ASSISTANT` templates are merged), the seeded group name "Admin Assistant", the audit log, support tickets and the appointment booking source `admin`; each has a reverse. Legacy codes are accepted as **input** (serializers, `User.save()`, role endpoints, and the frontend auth store for cached logins) so a tab or script from before the deploy keeps working, and are never returned. The frontend is deployed first. `manage.py report_role_codes` counts stored codes before and after.

**Alternatives considered.**
- *Labels only:* rejected; the database and API would keep saying ADMIN.
- *No aliases:* rejected; any open browser tab would break at deploy time.
- *Renaming API paths and the `unlimited_admins` field too:* deferred; no user-visible gain and it would break older frontends during the rollout.

**Consequences.** Four old checks compared against codes nobody held (support-feedback "see all", comment visibility, permanent case delete); the rename would have switched them on, so they were made explicitly inert (`FEEDBACK_ADMIN_ROLES`, `CASE_HARD_DELETE_ROLES`, both empty) and recorded as findings. Practitioner list cache keys moved to `practitioners_v2_*` so cached lists with old codes are not served. The aliases are to be removed in a later release. Legacy codes are also converted on **read** (`User.get_effective_roles()`, the user serializer output, and the frontend's response normalizer) so rows that have not been migrated yet still behave as Owner / Branch Manager; only database-level lookups need the migration.

### ADR-003: Other-branch Diary access is a per-user list plus a permission-group level

**Date:** 2026-10-22 · **Status:** Accepted and implemented. **Not yet deployed:** `accounts.0024` is unapplied on the development database.

**Context.** Managers were limited to their `UserBranchAccess` branches. The owner wanted a setting on the Permission Groups page to let Managers open other branches' Diary, with the Owner choosing which branches. `UserBranchAccess` also drives clinician seat counts, practitioner lists, schedules and the one-Manager-per-branch rule, and permission groups are shared by many users.

**Decision.** Two parts. The **level** (none / view / edit) is a new permission-group feature key, `diary_other_branches`. The **branches** are a new many-to-many `User.extra_diary_branches`, set only by the Owner and kept only for Managers. A helper (`get_diary_branch_ids(user, write)`) returns own branches plus the extra ones when the level allows (view for reads, edit for writes); only the Diary, Calendar notes and blocks use it. Patients, invoices and reports keep using the user's own branches, and booking reaches other-branch patients through a narrow lookup endpoint.

**Alternatives considered.**
- *Reuse `UserBranchAccess` with a flag:* rejected; it would change seat counts, schedules and the manager-per-branch rule.
- *A branch list on the permission group:* rejected; groups are shared, but the branches differ per Manager.
- *Full branch access (patients, invoices, reports):* rejected by the owner; too much data exposure for a Diary need.

**Consequences.** One additive migration. A branch granted this way is not a managed branch. Read and write lists differ, so any new Diary-like endpoint must use `DiaryBranchScopeMixin` or the helper. The Diary "View" level is read-only only for granted branches; own-branch read-only is not built (CHANGELOG F7).

### ADR-002: Subscriptions track a 12-month term; cancellation is scheduled for term end

**Date:** 2026-10-21 · **Status:** Accepted and implemented. **Not yet deployed:** `subscriptions.0004` and `0005` are unapplied on the development database.

**Context.** Plans carry a 12-month minimum commitment, but the code stored it without using it: each payment reset `start_date` and extended `end_date` by 30 or 365 days, so the term could not be known, and no cancellation existed. Public copy said "cancel anytime".

**Decision.** Add `term_start` and `term_end` to `Subscription`, set when a paid plan is activated and no term is running. Add a cancellation request that always resolves to `cancellation_effective_at = term_end`. When that date passes, the status becomes `CANCELLED` the next time the subscription is read (the same lazy approach as expiry). Requests, withdrawals and the effective moment are recorded in `SubscriptionEvent`. Prices stay in `plans.py`; the public site mirrors them in one frontend data file.

**Alternatives considered.**
- *Cancel at the end of the billing period:* rejected; for monthly payers it means month-to-month, which contradicts the 12-month term.
- *Immediate cancellation with a fee:* rejected by the owner; end of term, no refund.
- *Celery beat job to enforce cancellation:* deferred; lazy enforcement matches how expiry already works and needs no new infrastructure.
- *Fetch public prices from the API:* not possible without a login-free endpoint, so the mirror file is kept and documented.

**Consequences.** Two additive migrations. `start_date` keeps its old meaning (last payment) and must not be read as the term start. Existing paid subscriptions need `backfill_subscription_terms`. Renewal after the first term is not automated.

### ADR-001: Prepaid packages are patient-level Private Package Sessions

**Date:** 2026-10-20 · **Status:** Accepted and implemented (data model, service layer, API, Patient Profile UI, appointment assignment, covered billing, retirement of Case session limits, conversion command). **Not yet deployed:** migrations `patients.0042` and `0043` are unapplied on the development database. Transfers are not built (undecided).

**Context.** Prepaid packages currently exist as a mode of `PatientCase` (stored `completed_sessions` counter, `package_cost`, `package_invoice`), plus an unused `Service.is_package` flag. The balance belongs to one Case, is not visible at patient level, is consumed at booking, and has no controlled correction workflow. Details: [features/private-package-sessions.md §7](features/private-package-sessions.md).

**Decision.** Add a separate patient-level feature, **Private Package Sessions**. A package belongs to the patient, lists clinic services with quantities, has its own price and a single package invoice, and is used by appointments across any Case. Used sessions are derived from links to non-cancelled appointments; remaining sessions are computed, not stored. Changes are recorded in an audit log. It is managed from a new Patient Profile sidebar page and is never exposed in Online Booking. Clinic Services and Cases keep their clinical role; new Cases stop offering package options, and existing package Cases are kept.

**Alternatives considered.**
- *Keep packages on the Case and add a patient summary:* rejected; it shows balances at patient level but ownership stays with one Case, so it cannot cover appointments across Cases.
- *Revive `Service.is_package`:* rejected; it mixes the per-visit service catalogue with prepaid accounting and was already removed from the service form on purpose.
- *Reusable package-definition catalogue:* deferred; packages are negotiated individually, so each package stores its own services and price.

**Consequences.** Four new tables plus one nullable link column (additive; no existing table altered). Case session limits were retired as part of this decision (old columns and logs kept as history). Package visibility follows patient visibility.  Billing, appointment and booking code gain a package hook. Two session concepts coexist and must be labelled clearly: the Case's pre-approved session cap and the patient's prepaid package. Legacy package Cases and `Service.is_package` stay until separately retired.

**Open:** the meaning of "transfer sessions" (Q6) is undecided, so no transfer feature is part of this decision.
