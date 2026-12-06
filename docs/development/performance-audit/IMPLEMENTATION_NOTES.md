# Implementation notes

**Status:** Proposed (audit record, 2026-12-04). The starting point for the execution phase. Back to the [summary](EXECUTIVE_SUMMARY.md).

## What was run

All on the developer's Mac. Nothing touched production; nothing in the repository, configuration or development database was changed.

1. **Code review** of `backend/` (settings, ASGI, Gunicorn, middleware, auth, RBAC, appointments, patients, clinical templates, inventory, notifications, messages, reports, subscriptions) and `frontend/` (routing, data loading, WebSocket hooks, build output, `index.html`).
2. **Read-only statistics** on the development database (`pms_Trial_DB`) inside a read-only transaction: table row estimates, size, index count, extensions.
3. **Endpoint measurement** on a scratch copy (`pms_scratch_perf`, cloned with `pg_dump`, `REDIS_URL=` so a local-memory cache was used): 161 GET endpoints as three users (Owner; Branch Manager and Practitioner with a permission group; Practitioner with a group), real JWT tokens through the full middleware stack, three runs each, recording status, query count, repeated SQL, payload and time. GET only.
4. **Journey recording:** a production build (built into the scratchpad with `VITE_API_BASE_URL=/api` and `VITE_WS_URL` pointing at the scratch backend), served by `vite preview`, driven by headless Chromium over the DevTools protocol; API requests and WebSockets recorded per screen. An earlier run on the Vite dev server was discarded because React StrictMode doubles effects in development, and its sockets pointed at port 8000.
5. **Micro-measurements:** local database connection setup (4.3 ms median, no SSL) and one PBKDF2 password check (77 ms median, 1,000,000 iterations).

**Side effects:** during the discarded dev-server run, the app's WebSockets (hard-coded default `ws://127.0.0.1:8000`) attempted connections to the developer's own backend port with a scratch token; consumers only join groups, so nothing was written. The scratch database, servers, build output, symlink and test login file were removed afterwards; the dev database still had its 8 outcome results.

The measurement scripts lived in the session scratchpad and are not kept in the repository. The roadmap's Phase 1 replaces them with maintained tools (timing middleware, query-count tests, a seeding command).

## Phase 0 implementation (2026-12-04)

**Status:** Implemented and reviewed by the owner (2026-12-04); committed locally by the owner as `b24bd8b` on 2026-12-05; ~~not pushed or deployed~~ pushed and deployed 2026-12-06 with the later commits. Approved scope: roadmap tasks 0.1–0.4 only. Phase 1 and later were not started.

**Message badge status:**

| Part | Status |
|---|---|
| Presence socket authentication | Fixed (bearer subprotocol) |
| Presence socket connection | Fixed (accepted with `DEBUG` off; no reconnect loop) |
| Live message-badge updates | **Outstanding.** The server-side fan-out below is proposed, not approved; deferred by the owner on 2026-12-04 and will be reviewed separately |

### Root causes and fixes

| Task | Root cause | Fix |
|---|---|---|
| 0.1 Clinical note logging | Debug logging left in `ClinicalNoteSerializer.to_representation` (the whole response: decrypted content, body charts, author email and phone), in the viewset's `create` / `update` (the plaintext request) and in the serializer's update (encrypted content before and after save) | Removed. The viewset `create` / `update` overrides, which only logged, were removed (DRF defaults run, as they did through `super()`) |
| 0.1 Other log lines (review) | Personal data in messages: user-creation payload, profile update names and phone, patient names in duplicate matching, patient SMS reply text, the first 200 characters of invoice HTML, user emails in removal `print()`s, field values in a consent-validation `print()` | Lines removed or changed to record ids, field names or lengths |
| 0.1 Safety net | `ScrubSensitiveFilter` only redacted `?token=` | Also masks emails (`j***@domain`) and phone numbers in E.164 or Philippine mobile form (last 3 digits kept), on every configured handler |
| 0.2 Debug print and COUNT | `ClinicalNoteViewSet.get_queryset` printed the patient filter and ran `queryset.count()` on every request; two more prints in the note serializer | Removed |
| 0.3 `activity_timeline` 500 | Imported `apps.clinical_template` and `apps.case_documents` (neither exists); read `note.is_locked`, `log.recorded_by`, `log.reason` (no such fields) and session-log action codes that do not exist | Correct imports (`apps.clinical_templates`, `apps.records`); locked = `status == 'finalized'`; session-log author from `user`, real action codes; soft-deleted notes, letters and documents left out; a branch-restricted user sees only notes, letters and documents from their branches (`validate_branch_access`, the clinical note list's rule); a non-numeric `case_id` returns 400. Response shape unchanged |
| 0.4 Presence socket | `useUnreadCount` sent the JWT as `?token=`, which `JWTAuthMiddleware` accepts only when `DEBUG` is on | Token sent as the `bearer` subprotocol, like the other four sockets |

### Files changed
- `backend/apps/clinical_templates/serializers.py`, `backend/apps/clinical_templates/views.py` — logging, prints and the COUNT removed.
- `backend/apps/accounts/views.py` — user-creation payload log removed; profile update logs the user id; three removal `print()`s removed (an existing `logger.info` already records the event).
- `backend/apps/patients/views.py` — `activity_timeline` rewritten as above; consent-validation `print()` → `logger.warning` with field names.
- `backend/apps/patients/services/matching_service.py` — patient ids instead of names.
- `backend/apps/notifications/views_webhook.py` — reply length instead of reply text.
- `backend/apps/billing/views.py` — invoice HTML excerpt no longer logged.
- `backend/apps/common/log_filters.py` — email and phone masking.
- `frontend/src/features/clinic-messages/hooks/useUnreadCount.ts` — subprotocol authentication.
- Tests (new): `backend/apps/clinical_templates/tests_note_privacy.py`, `backend/apps/patients/test_activity_timeline.py`, `backend/apps/messages/test_presence_socket.py`, `backend/apps/common/test_logging_privacy.py`.

### Tests performed (2026-12-04)
- **Baseline before changes** (one app per command, `REDIS_URL=`): clinical_templates 7 (1 error, `test_print_note_displays_creator`), patients 141 OK, accounts 165 OK, billing 6 OK, common 16 OK, notifications 0, messages 0.
- **New tests (21):** `tests_note_privacy` 2, `test_activity_timeline` 5, `test_presence_socket` 4, `test_logging_privacy` 10.
- **Mutation check:** the original HEAD versions of the 8 changed backend files were put back temporarily and the new tests run against them: 15 of the 17 fix tests failed as expected; the 2 that passed pin behaviour that must hold either way (harmless values are not masked; every handler has the filter). The 4 socket tests pin the server contract, which Phase 0 did not change. Files restored and checked byte for byte (SHA-256).
- **Full backend suite after changes**, every app, one per command: **726 tests, 725 passed, 0 failed, 0 skipped, 1 error** — the same pre-existing `test_print_note_displays_creator` (`print_note` reads `note.template_name`; fails on a clean HEAD too, per `CLAUDE.md`). Per app: accounts 165, appointments 30, billing 6, clinical_templates 9 (1 error), common 26, gateway 49, letters 27, messages 4, outcomes 174, patients 146, records 15, smsgateway 22, subscriptions 49, support 4; clinics, contacts, integrations, inventory, notifications and reports have no tests.
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes.
- Frontend: `npm run build` → passed; `npm run lint` → 518 problems, the unchanged baseline (the lint errors in `clinic-messages` are on untouched lines).
- **Browser** (production build served by `vite preview`, scratch copy `pms_scratch_p0`, backend :8001 with `DEBUG` on and `REDIS_URL=`): 4 presence handshakes over sign-in, 45 s idle and 3 in-app navigations; none had a token in the URL, each sent `Sec-WebSocket-Protocol: bearer, <token>` and got 101 with `bearer`; no reconnect while idle; a socket closed only when navigation remounted the layout. Production acceptance (`DEBUG` off) is covered by `test_presence_socket`. Scratch database, servers and build removed; dev database unchanged.
- **Not verified:** behaviour on Render itself (deployed 2026-12-06, not observed), and the absence of contact details in Render's log stream after deployment.

### Decisions
- Staff emails in account and audit log lines (for example failed sign-ins, "archived by …") were **not** rewritten line by line: they serve security investigations. The filter now masks them in every handler; replacing them with user ids is an owner decision.
- `activity_timeline` was given the clinical note list's branch rule because it had never worked, so there was no earlier behaviour to keep, and returning other branches' items would bypass RBAC.
- The live badge fan-out (below) was not built: it changes messaging behaviour and needs a decision.

### New finding: the message badge has no live source
`ChatConsumer` sends each message only to the conversation room (`conversation_<id>`); nothing sends to `user_<id>`, the group `PresenceConsumer` listens to. So the badge updates only when the layout mounts (`conversations/unread_count`), even now that the socket connects. **Proposed fix (not built):** in `ChatConsumer._handle_send`, also send an `unread_message` event to each other participant's `user_<id>` group; handle it in `PresenceConsumer` (forward) and in `ChatConsumer` (ignore, because `ChatConsumer` joins the same user group and would otherwise show the message twice); in `useUnreadCount`, increment on `unread_message` unless that conversation is open. Needs tests for duplicate delivery and the open-conversation case.

### Remaining concerns
- **Existing logs:** Render's stored logs may still contain clinical note content and contact details written before this change. Whether to purge them is an owner and compliance decision.
- The filter does not rewrite tracebacks (`exc_info`), names or free text, nor phone numbers written with spaces or shorter than 10 digits.
- Other `?token=` URLs remain for printing notes and invoices (`clinical-templates.api.ts:207`, `billing.api.ts:226`); out of Phase 0 scope. Gunicorn's access log records paths without query strings.
- Two components open their own presence socket (utility rail and the Messages view); and each page change reopens the sockets (F-06, Phase 4).
- Pre-existing and unrelated: `test_print_note_displays_creator` fails because `print_note` reads `note.template_name`.
- `logger.info` volume in hot views is unchanged (Phase 3 or later).

### Follow-ups after the owner's Phase 0 review (2026-12-04)

| Item | Status | Record |
|---|---|---|
| Phase 0 local commit | Committed by the owner on 2026-12-05 as `b24bd8b` ("New Updates"), together with the 2026-11-30 History fix and these follow-up documents in one commit rather than the separate commits prepared. ~~Not pushed or deployed~~ Pushed and deployed 2026-12-06 | CHANGELOG Phase 0 entry |
| Earlier personal and clinical data in logs | **Pending**, flagged for the Data Protection Officer; no breach conclusion; no log deletion before evidence is preserved | [Log privacy assessment](../security/2026-12-04-log-privacy-assessment.md) |
| Access tokens in print URLs | **Pending** investigation; behaviour unchanged; option A proposed | [Print URL token investigation](../security/2026-12-04-print-url-token-investigation.md) |
| Message badge | Authentication fixed; connection fixed; live updates outstanding; fan-out deferred by the owner | Table above |
| Phase 1 | **Not started**; preparation listed | [Phase 1 preparation](PHASE_1_PREPARATION.md) |

The assessment also found two `print()` calls in `apps/gateway/services.py` (`LocalGatewayProvider`) that would print SMS recipient numbers and text; no caller was found. Listed with the other remaining exposures in the assessment, section 6.

## Assumptions

- Production follows `settings.py` with `DEBUG=False`: Redis cache and channel layer, Cloudinary storage, INFO console logging.
- Render plan sizes come from the owner's 2026-11-14 note, not from the dashboard.
- Local timings understate production; only query counts, payload sizes and request counts are used as evidence of cost.
- The development data (24 appointments, 36 notes, 20 users) is small; per-row patterns were identified from repeated SQL, not from large timings.

## Decisions taken in this audit

- Documents live in `docs/development/performance-audit/` (the project's existing documentation tree) instead of a top-level folder.
- Privacy and completeness defects found along the way are listed first (P0), even though the brief is about performance, because the brief requires that optimisation never lose clinical history or expose patient data.
- No index, cache or plan change is recommended until measured (see "Do not implement" in the summary).

## Open questions

For the owner (needed before or during Phase 1):

1. Render: region of the web service, database and Key Value; plan sizes; CPU and memory graphs; restart history; production log level and log retention.
2. Are a Celery worker and Celery beat deployed? Does anything run the django-crontab jobs?
3. May `pg_stat_statements` be enabled on the production database (read-only analysis)?
4. Is Vercel Speed Insights (or another Core Web Vitals source) available?
5. Typical and peak signed-in users per clinic; largest clinic sizes (patients, practitioners, branches, appointments per day).
6. Is there a staging environment, and may it hold synthetic data?
7. Should existing Render logs that may contain clinical note content be purged? (2026-12-04: not before the DPO decides what evidence to keep; see the [log privacy assessment](../security/2026-12-04-log-privacy-assessment.md). Questions 1–6 are itemised in [Phase 1 preparation](PHASE_1_PREPARATION.md).)
8. Autosave and appointment completion: keep today's timing (first autosave completes the appointment) or change it with "save only on change"?
9. The `session_limit_source` field: is the legacy package-case invoice screen still used?

## Unresolved

- The presence-socket rejection in production is inferred from code (`DEBUG=False` path); confirm in production browser tools.
- Whether reminders currently run twice, once or never depends on the Render services (question 2).
- Real Core Web Vitals and production latency are unknown.

## Final review against the brief

| Check | Result |
|---|---|
| Repository reviewed | Backend and frontend structure, settings, deployment files, all 20 apps sized; deep reads on the modules in the journeys. Android app inventoried, not reviewed |
| Modules inventoried | [Inventory](SYSTEM_ARCHITECTURE_AND_FEATURE_INVENTORY.md) |
| Critical journeys mapped | 7 recorded (sign-in, dashboard, Diary, clients, profile, clinical documentation, idle); the rest mapped by endpoint |
| Evidence separated from assumptions | Labels in every document |
| Production gaps identified | [Summary](EXECUTIVE_SUMMARY.md), question 3; open questions above |
| Database and infrastructure covered | Findings D and G |
| Priorities assigned | P0–P3 in findings and roadmap |
| Security and integrity considered | Findings A and E; [checklist](REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md) |
| Phased roadmap | [Roadmap](OPTIMIZATION_ROADMAP.md), phases 0–6 |
| Regression tests defined | Checklist and roadmap per task |
| Load testing planned safely | [Testing strategy](PERFORMANCE_TESTING_STRATEGY.md), staging only |
| No code or production configuration changed | Confirmed: only these Markdown files and the CHANGELOG and ARCHITECTURE entries were written |

**Stop condition:** implementation waits for explicit approval of the roadmap, task by task.
