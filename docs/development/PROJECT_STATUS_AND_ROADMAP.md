# Malasakit: project status and roadmap (security and performance)

**Status:** Proposed (status review and roadmap, 2026-12-06, 8:03 PM; updated 2026-12-06, 9:21 PM with the [Cloudinary patient file security investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md): SEC-22 refined, SEC-23 to SEC-25 and R-27 added, R-26 split into phases; updated again about 10 PM: R-27 implemented and tested in the working tree, not deployed; R-28 added; updated 2026-12-07: R-27 committed and pushed (Owner-reported), [Cloudinary file security audit](security/CLOUDINARY_FILE_SECURITY_AUDIT.md) added to R-26; updated again 2026-12-07 with the [performance audit](PERFORMANCE_AUDIT.md): §7 re-verified and re-ranked, F-28 to F-47 added, SEC-26 and R-29 added; later on 2026-12-07: R-29 implemented and tested in the working tree, not committed or deployed). Nothing in the roadmap is approved or started unless its row says so.
**Role of this document:** the primary status reference for security and performance work. Detailed evidence stays in the documents it links to; this file reconciles them, records what is actually committed and deployed, and sets one order of work. Update it whenever a task changes state.
**Sources:** Git history (`git log`, `git show`, `git diff`), `git ls-remote` of both GitHub repositories, the code at `aa5efb5`, and the documents in `performance-audit/` and `security/`. Production was **not** accessed.

**Evidence labels** (as in the authentication plan):

| Label | Meaning |
|---|---|
| **Reproduced** | Observed in a scratch run (synthetic data) |
| **Verified** | Confirmed from code, configuration, Git history or an in-process check |
| **Code review** | Found by reading code; not exercised |
| **Suspected** | Follows from the code; not tested |
| **Owner-reported** | Stated by the owner; not independently checked |
| **Requires production confirmation** | Only the deployed system can answer it |
| **Not assessed** | Not looked at in any review so far |

---

## 1. Executive summary

- **Shipped on 2026-12-06** (owner-reported): Phase 0 privacy fixes, print security Release 1 with the session refresh fix, A3a (cross-tab refresh hand-off) and B1 (single-use refresh tokens). Both GitHub repositories are at the same commit. Nothing has been verified in production yet. Render's database isolation level, which B1 relies on, is still unconfirmed.
- **The most serious open risk is unchanged: the account switch (Critical, Reproduced).** A tab left open after one person signs out and another signs in shows the first person's patient screens while acting as the second. The fix (A1) is designed but not built. The only mitigation is a notice to clinics, and whether it was sent is unconfirmed.
- **Other open security gaps:**
  - sign-out does not reach other tabs (High);
  - a password change or reset ends no sessions (High);
  - logout can revoke another user's session (Medium);
  - print `?token=` is still accepted (Medium);
  - the web app sends no Content Security Policy, while tokens sit in `localStorage` (Medium, code review).
- **Any Owner can read, change and delete other clinics' records** through `/api/attachments/`, `/api/reports/` and the legacy `/api/clinical-notes/` (Critical, Reproduced on a scratch copy, 2026-12-06). Owner accounts can be self-registered (code review). Any signed-in user can also attach a file to another clinic's patient (High, Reproduced). The web app does not call these endpoints, but the API answers. Fix first (R-27, P0). Production row counts unknown. **Update (2026-12-06):** R-27 is implemented and tested in the working tree (scratch database), but not committed or deployed, so production is still exposed until then. Self-registration is a separate review (R-28).
- **Patient files on Cloudinary are stored for public delivery** (High; storage options and URL shapes Verified offline, 2026-12-06):
  - no delivery type, so the default public `upload` type;
  - URLs with no signature and no expiry;
  - PDF "signed" links that never expire;
  - patient names in letter PDF names;
  - files never deleted.
  Whether the real account serves each file type without restriction is not tested (Requires production confirmation). Phased plan: R-26a to R-26e. Superseded (2026-12-06): "reachable by anyone with their URL (code review) … investigation first".
- **Archived clinical notes are not scoped to the clinic (SEC-26, High, code review, found 2026-12-07).**
  - `GET /api/clinical-templates/notes/archived/?patient=<id>` lists any patient's archived notes to any signed-in user. Note text is withheld from other clinics, but patient name, appointment details, body-chart annotations and the author's contact details are returned.
  - Any clinic's Owner can restore another clinic's archived note.
  - R-27 did not cover this viewset. Proposed fix: R-29, before optimisation work.
  - **Update (2026-12-07):** R-29 is implemented and tested in the working tree (scratch test database). The new tests fail against the old code, and the existing clinical-templates and R-27 suites pass. It is **not committed or deployed**, so production is still exposed until then.
- **Historical log exposure is not closed.** Phase 0 stopped new patient data reaching the logs. Lines written before 2026-12-06 may still be in Render's logs. The privacy contact has not been named, and the evidence decision has not been made. **This is time-sensitive:** Render keeps logs only 7–30 days, depending on the workspace plan.
- **Performance:**
  - only Phase 0 has been done;
  - every other audit finding is still present in the code (Verified: nothing else in those areas changed since the audit);
  - two of them are **data-completeness defects**, not speed: clinical-note lists stop at 20 and the calendar at 100 rows;
  - no production performance number exists yet: response times, resource use and Core Web Vitals are all unmeasured.
  - **Re-verified 2026-12-07** ([performance audit](PERFORMANCE_AUDIT.md), read-only): every open finding is still present at `c07e8d3`.
  - The audit adds F-28 to F-47. The main ones:
    - email sent synchronously inside booking and cancellation requests, with no SMTP timeout;
    - Redis errors failing every authenticated request;
    - three reminder triggers;
    - the arrivals list polled every 30 s through the heavy serializer;
    - a 15.4 MB landing-page image.
  - Ranking: 1 Critical (F-02), 12 High, 20 Medium, 12 Low.
- **Next:**
  1. Verify the deployment, and settle the log evidence and the clinic notice (owner, this week).
  2. Confirm the R-27 deployment and run its post-deployment check (cross-clinic Owner access; committed as `c07e8d3` and pushed, Owner-reported 2026-12-07). Superseded (2026-12-07): "Commit and deploy R-27 … alongside A1".
     - R-29 (SEC-26, archived clinical notes scope): implemented and tested in the working tree 2026-12-07. Next: owner review, commit and deployment alongside it. Superseded (2026-12-07): "Proposed … next to it".
  3. Build A1.
  4. Fix the incomplete lists.
  5. Server session controls (B3 and B2).
  6. Phase 1 instrumentation and baseline.

---

## 2. Current application architecture (summary)

Full detail: [ARCHITECTURE.md](ARCHITECTURE.md).

| Part | Current state | Evidence |
|---|---|---|
| Backend | Django 5 + DRF, served by Gunicorn with 2 Uvicorn workers (ASGI, Channels for WebSockets), on Render | Verified (repository); worker count in production Requires production confirmation |
| Frontend | React + TypeScript + Vite single-page app on Vercel; one 5.5 MB JavaScript bundle (1.48 MB gzipped), no route splitting | Verified (build, 2026-12-04; unchanged since) |
| Database | PostgreSQL on Render (Basic-256mb, owner-confirmed 2026-11-14). `CONN_MAX_AGE=0`: a new connection per request. No isolation level set in code | Verified (code); plan owner-confirmed; isolation level Requires production confirmation |
| Redis | One `REDIS_URL` for the cache, the Channels layer and the Celery broker (Key Value Starter, owner-confirmed) | Verified (code) |
| Media | Cloudinary | Verified (code) |
| Authentication | JWT (SimpleJWT): access 10 h, refresh 7 days, rotation with blacklist, **single-use refresh tokens (B1)**. Tokens in `localStorage`, shared by all tabs. Cross-tab hand-off after a refused refresh (A3a) | Verified (code) |
| Background work | Celery beat **and** django-crontab both schedule the 8:00 AM reminders; SMS needs a Celery worker; four `threading.Thread` email senders | Verified (code); which services run on Render Requires production confirmation |
| Monitoring | No error-tracking or APM library in the repository (no Sentry or similar) | Verified (code) |
| Staging | None exists | Verified (no configuration; Phase 1 preparation) |
| Mobile | `android/` project | Not assessed |

**Deployment** (owner-confirmed 2026-12-06):
- One codebase is pushed to two GitHub repositories. The backend deploys on Render from `elpisoft/PMS` (moved from `cosdevsph/PMS`). The frontend deploys on Vercel from `jeremiahpantaras/PMS`.
- The local folder has one `origin`, and its URL is switched between them. So `git status` ahead/behind reflects only the last repository used: check each with `git ls-remote <url> refs/heads/main`.

---

## 3. Git and release status (verified 2026-12-06, 8:03 PM)

- **Branch:** `main` at `aa5efb5`.
- **Working tree:** clean, apart from one untracked file, `.claude/settings.json` (Claude Code permission settings, one rule, no secrets). It is deliberately not committed and should stay out of every release.
- **Both GitHub repositories:** `refs/heads/main` = `aa5efb5`.
- **Staging environment:** none, so no task has ever been "deployed to staging".

| Work | Planned | Implemented | Tested (local / scratch) | Committed | Pushed (both repos) | Production | Verified in production |
|---|---|---|---|---|---|---|---|
| Phase 0: log privacy, `activity_timeline`, debug print and COUNT, presence socket | Yes | Yes | Yes (backend tests; CHANGELOG 2026-12-04) | `b24bd8b` (2026-12-05, with the History fix) | Yes | Deployed 2026-12-06 (owner-reported) | **No.** New log lines not checked; presence socket not observed |
| 2026-11-30 History fix (outcomes) | Yes | Yes | Yes | `b24bd8b` | Yes | Deployed 2026-12-06 (owner-reported) | No |
| Print security Release 1 + session refresh fix | Yes | Yes | Yes: 63 backend tests (`apps.common` 9, `apps.billing` 21, `apps.clinical_templates` 33); 21 frontend tests; Chrome, Brave, Firefox | `5f561be` | Yes | Deployed 2026-12-06 (owner-reported) | **No.** Checklist post-deployment checks not recorded |
| A3a cross-tab hand-off | Yes | Yes | Yes: 31 frontend tests; 40 browser runs | `3cf4149` | Yes | Deployed 2026-12-06 (owner-reported) | No |
| B1 single-use refresh tokens | Yes | Yes | Yes: 18 new tests; 807 backend tests at implementation; 183 `apps.accounts` with A3a | `bee4b4e` | Yes | Deployed 2026-12-06 (owner-reported) | **No. READ COMMITTED not confirmed** |
| Documentation for the above | — | — | — | `ffb9351`, `aa5efb5` | Yes | n/a | n/a |
| Print Release 2 (remove `?token=`) | Yes | **No** | — | — | — | — | — |
| A1–A5, B2–B6, C, D (axios) | Yes (plan §14) | **No** | Prototypes only (scratch) | — | — | — | — |
| Performance Phases 1–6 | Yes (roadmap) | **No** | — | — | — | — | — |

**How the 2026-12-06 deployment differed from the plan** (Verified from the reflog and `git ls-remote`; details in [plan 8.5](security/AUTHENTICATION_HARDENING_PLAN.md#85-deployment-2026-12-06)):
- A3a and B1 went live together instead of about a day apart.
- The isolation check was skipped.
- The backend repository got B1 a few minutes before the frontend repository got A3a.

---

## 4. Completed security work

| Work | What it fixed | Evidence |
|---|---|---|
| Phase 0 (0.1) | Decrypted clinical notes and personal data no longer logged; `ScrubSensitiveFilter` masks emails and phone numbers | Verified (code, tests). Production logs not checked |
| Phase 0 (0.4) | Presence socket authenticates with the `bearer` subprotocol (URL tokens are refused unless `DEBUG`) | Verified (code) |
| Release 1 | Print preview fetched with the `Authorization` header in a sandboxed frame (no token in any address); `Cache-Control: no-store, private`; `Referrer-Policy: no-referrer`; `script-src 'none'` CSP on print pages; fixed error messages; custom-template print fix; absolute body-chart URL | Verified (63 tests); Reproduced in 3 browsers |
| Session refresh fix | One refresh per tab; rotated refresh token stored; network errors no longer sign out; axios 1.13.3 retry defect worked around (`synchronous: true`) | Verified (21 tests) |
| A3a | A tab that loses a refresh race waits up to 3 s for the winner's tokens and never deletes them | Verified (31 tests); Reproduced: 0 whole-session sign-outs in 30 rounds per browser |
| B1 | One refresh token yields exactly one new pair under concurrency (row lock) | Verified (18 tests); Reproduced (40 of 40 HTTP race trials, one success each) |
| Investigations | Cross-tab, revocation, rotation, axios advisories and upgrade trial | [Authentication hardening plan](security/AUTHENTICATION_HARDENING_PLAN.md) |

**Holds as intended** (Reproduced or Verified):
- Server-side clinic scoping: another clinic's record returns 404.
- Deactivation refuses both tokens.
- New records take their clinic and author from the token's user.

---

## 5. Remaining security risks

**ID note:** the authentication plan uses **B1** both for a *finding* (password change) and for a *task* (atomic rotation). This document uses SEC-nn ids and names the plan's ids in the Source column.

| Id | Finding | Severity | Evidence | Status | Source |
|---|---|---|---|---|---|
| SEC-01 | **Account switch:** a stale tab shows user X's identity and patient screens while sending user Y's token. Owner → Owner (different clinics) and Owner → staff (same clinic) | **Critical** | Reproduced (Chrome, Brave, Firefox) | Open. Fix A1 designed; interim notice (delivery unconfirmed) | Plan F1 |
| SEC-23 | **Cross-clinic Owner access:** `AttachmentViewSet`, `ReportViewSet` and the legacy `records.ClinicalNoteViewSet` return every clinic's rows when `user.is_owner`. Another clinic's Owner can list, retrieve (legacy SOAP text returned decrypted), `PATCH` and `DELETE` (hard delete) them. Owner accounts can be self-registered (`register-admin`, `AllowAny` after email verification). The `appointment` filter on legacy notes is ignored. No frontend caller; reachable by direct API calls | **Critical** | Reproduced (scratch, synthetic sentinels, both directions); self-registration Code review; production row counts Require production confirmation | Fixed in the working tree by R-27 (2026-12-06; tests pass on scratch); **open in production until the owner commits and deploys**. Self-registration tracked as R-28 | [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) CF-01, CF-02, CF-03, CF-05 |
| SEC-02 | Sign-out does not reach other tabs: patient data stays on screen and WebSockets stay open as the signed-out user | High | Reproduced | Open (A1 + A5) | Plan F2, B7 |
| SEC-03 | A password change or reset (in-app, forgot-password, first-login; Owner's staff email reset) ends no session; old refresh and access tokens keep working | High | Reproduced (3 flows), Verified (2) | Open (B3). Interim: deactivate and reactivate | Plan finding B1 |
| SEC-04 | Patient data written to Render logs before 2026-12-06 may still be retained | High (privacy; DPO to assess) | Verified (code history); log contents not checked | Open: privacy contact not named, evidence decision pending, **retention window running** | [Log privacy assessment](security/2026-12-04-log-privacy-assessment.md) |
| SEC-22 | **Patient files are stored for public delivery.** Case documents, attachments, letter PDFs, patient avatars and report files go to Cloudinary through `config.storage.AutoMediaCloudinaryStorage`. Problems: no delivery type sent (default public `upload`); URLs unsigned with no expiry; the PDF links built with `sign_url=True` have a permanent, deterministic signature; server reads use the public URL. Serializers hand these URLs to the browser and the frontend opens them directly. No patient-file URL logging found | High | Upload options and URL shapes Verified (offline SDK run, fake credentials, network blocked, 2026-12-06); frontend and logging Code review. Whether the real account serves each type without restriction Requires production confirmation | Open (R-26a to R-26e). Superseded (2026-12-06): "Not reproduced; how URLs reach the browser not traced" | [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) CF-10 to CF-15 |
| SEC-24 | **Attachment write to any patient:** any signed-in user (Owner or staff) can `POST /api/attachments/` with another clinic's patient. The row is saved and that clinic's users see it. No file type or size check, and the file goes to public Cloudinary delivery | High | Reproduced (scratch); missing checks Code review | Fixed in the working tree by R-27 (2026-12-06; tests pass on scratch); open in production until deployed. File type and size checks still missing (SEC-14) | Cloudinary investigation CF-04 |
| SEC-26 | **Archived clinical notes, across clinics.** `clinical_templates.ClinicalNoteViewSet.archived` (`GET /api/clinical-templates/notes/archived/?patient=<id>`) filters only on `is_deleted` and the patient id, with `IsAuthenticated` and no clinic or branch scope. Patient ids are sequential. Another clinic gets the patient's name, appointment date, time, service and practitioner, the template, status, amendment reason, body-chart annotation strokes (stored unencrypted), and the author's name, email and phone. The note text is withheld (`get_decrypted_content` checks the clinic family; `content` is write-only). Within one clinic family, branch restrictions are ignored and the text is returned. `restore` loads any archived note by id with no scope and checks only `is_owner`, so any clinic's Owner can restore another clinic's note. R-27 did not cover this viewset | High | Code review (2026-12-07). The old behaviour is confirmed by the new tests run against the `HEAD` methods on a scratch test database (37 sub-test failures, 1 error) | Fixed in the working tree by R-29 (2026-12-07; tests pass on scratch); **open in production until the owner commits and deploys**. Superseded (2026-12-07): "Open; fix proposed as R-29" | [Performance audit](PERFORMANCE_AUDIT.md) §1.1 |
| SEC-25 | **Patient file hygiene:** letter PDFs are named `Letter_<id>_<Patient_Full_Name>.pdf` (also in `CaseDocument.file_name`). No code path deletes a patient file (document, letter, attachment and patient deletes, soft delete, avatar replacement all leave it). One letter PDF is shared by two rows. Editing a letter does not regenerate its PDF, and `replicate` returns 500 | Medium | Reproduced (scratch, storage spy: 20 saves, 0 deletes) | Open (R-26b, R-26c) | Cloudinary investigation CF-12, CF-20 to CF-23 |
| SEC-05 | Logout blacklists any refresh token it is sent (one Owner ended another's session); logout needs a valid access token | Medium | Reproduced | Open (B2) | Plan B3, B4 |
| SEC-06 | Access tokens work up to 10 h after logout; no sign-out-everywhere; the app's sign-out never calls the server (refresh token valid 7 days) | Medium | Reproduced / Verified | Open (B5; B4 needs a migration) | Plan B5, B6 |
| SEC-07 | Print endpoints still accept `?token=` (kept for cached old frontends) | Medium | Verified (code: `QueryParamJWTAuthentication`) | Open (Release 2, not started) | [Remediation plan](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md) |
| SEC-08 | No Content Security Policy or other security headers for the web app itself (`vercel.json` has only a rewrite). Tokens are in `localStorage`, so any XSS can read them | Medium | Code review | Open; not in any plan until now | New (this review) |
| SEC-09 | Browser dependencies with XSS or prototype-pollution advisories (DOMPurify, `prosemirror-view` paste handling, `react-router`); 57 `npm audit` findings remain after an axios upgrade | Medium (reachability not assessed) | Verified (`npm audit`, scratch copy) | Open; not triaged | Plan 11 |
| SEC-10 | B1 deployed without confirming READ COMMITTED: under REPEATABLE READ the losing refresh returns 500 instead of 401 | Medium until confirmed | Reproduced (scratch, REPEATABLE READ) | **Requires production confirmation** | Plan 8.2, 8.3 Task B |
| SEC-11 | Cross-tab session lifecycle: a new tab from a bookmark wipes the session (F4); an idle tab's own 10 h limit signs out every tab (F5); an ended tab keeps sending unauthenticated requests (F6); store updates write stale tokens back (F7) | Medium | Reproduced | Open (A2, A4, A5) | Plan F4–F7 |
| SEC-12 | Booking overlap check and stock adjustment are not protected against concurrent requests (double booking, lost stock update) | Medium (integrity) | Code review | Open | Audit F-22, F-23 |
| SEC-13 | Public endpoints: 38 `AllowAny` uses in 5 modules (public booking and rebooking, AI chat, gateway, account flows) | Unknown | Not assessed | Review needed | New (this review) |
| SEC-14 | File uploads: size and type checks found in case documents (5 MB, type list), outcomes and support attachments. `Attachment` uploads have none (see SEC-24); other upload paths not reviewed | Unknown | Partly code review | Review needed | New (this review) |
| SEC-15 | axios 1.13.3: 35 advisories; none exploitable as used today | Low | Verified | Open (D: pin 1.21.1) | Plan L1 |
| SEC-16 | No `SECURE_HSTS_SECONDS` in Django; HTTPS redirect, secure cookies, `nosniff` and `X-Frame-Options: DENY` are set when `DEBUG` is off. Render or Vercel may add HSTS at the edge | Low | Code review; edge headers Require production confirmation | Open | New (this review) |
| SEC-17 | Production CORS still allows `localhost`, `127.0.0.1` and private-LAN origins (not gated by `DEBUG`). Impact limited because API auth uses a header, not cookies | Low | Code review | Open | New (this review) |
| SEC-18 | Leftover browser data: previous clinic's user list in module memory (F8); deprecated case keys in `localStorage` never cleared (F9) | Low | Verified (code) | Open (A5, C) | Plan F8, F9 |
| SEC-19 | Expired tokens never flushed; outstanding-token rows store full token strings | Low | Verified | Open (B6) | Plan B8, audit F-21 |
| SEC-20 | Staff emails partly visible (masked) in account and audit log lines | Low | Verified | Owner decision pending | Log privacy assessment §6 |
| SEC-21 | Django admin served at `/admin/`; the app's login lockout does not cover it | Low | Code review | Open | New (this review) |
| — | Clinic scoping (for the endpoints the authentication work exercised; not attachments, reports or legacy notes for Owners, see SEC-23; not archived clinical notes before R-29, see SEC-26), deactivation, Release 1 print controls, WebSocket URL tokens refused in production | Informational | Reproduced / Verified | Holding | Plan 5 |

**Not assessed anywhere yet:**
- RBAC beyond the existing permission test suites;
- the patient portal and online booking in depth;
- PostgreSQL and Redis network exposure and roles;
- backup restore (owner-confirmed Render backups, no runbook, Cloudinary outside backups);
- log retention and streams (owner);
- the Android app;
- Safari, Edge and mobile browsers.

---

## 6. Completed performance investigations

- **Full-system audit** (2026-12-04): [findings](performance-audit/PERFORMANCE_AUDIT_FINDINGS.md), [roadmap](performance-audit/OPTIMIZATION_ROADMAP.md), [testing strategy](performance-audit/PERFORMANCE_TESTING_STRATEGY.md), [Phase 1 preparation](performance-audit/PHASE_1_PREPARATION.md), [regression checklist](performance-audit/REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md), [inventory](performance-audit/SYSTEM_ARCHITECTURE_AND_FEATURE_INVENTORY.md).
- **Measurements:** query counts and payload sizes from a scratch copy (24 appointments, 36 notes). Query counts are machine-independent and reliable. The times are local and not comparable to production.
- **Phase 0** (F-01, F-03, F-07 connection; the `print()` and COUNT parts of F-13 and F-17): implemented, deployed 2026-12-06 (owner-reported).
- **Performance audit** (2026-12-07, read-only, Proposed): [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md).
  - Re-verified F-01 to F-27 at `c07e8d3` and added F-28 to F-47.
  - Measured a fresh production build of a scratch copy: main chunk 5,551,131 bytes, 1,475,778 gzipped.
  - Found SEC-26 on the way.
  - No database touched.

## 7. Remaining performance findings

**Re-verified 2026-12-07** in the [performance audit](PERFORMANCE_AUDIT.md):
- Read-only; code at `c07e8d3`; no database touched and no `.env` read.
- Every open finding from F-02 to F-27 is still present. F-01 and F-03 stay fixed.
- New findings: F-28 to F-47.
- Evidence, the full ranking (audit §8) and the step plan (audit §10) are in the audit.

Superseded (2026-12-07): the 2026-12-06 spot-check list and top-10 table that stood here.
- Its order was F-02, F-12, F-13, F-09, F-04 with F-05, F-14, F-06 with F-08, F-16 with F-15, F-10, then F-07.
- Its count of "85 `.results` reads against 1 `next`" was wrong. The recount found 6 `.next` references, the same as the 2026-12-04 audit.

**Ranking (Proposed, 2026-12-07):**
- **Critical: F-02.** Lists stop at the first page:
  - the calendar at 100, with the branch filter applied in the browser after the cut;
  - notes at 20;
  - the product picker, the appointment modal's patient list and the patient invoices page at 100.
- **High**, in rank order:
  - F-24: calendar fetch;
  - F-12: appointment serializer, about 2 queries per row;
  - F-35: arrivals polled every 30 s through that serializer;
  - F-32: synchronous email with no SMTP timeout;
  - F-04: 5.55 MB bundle (Measured 2026-12-07);
  - F-37: 15.4 MB landing hero image;
  - F-13: note list content;
  - F-09: duplicate requests;
  - F-14: per-request cost;
  - F-33: Redis errors fail every authenticated request;
  - F-26: three reminder triggers (owner check);
  - F-25: region and capacity (owner check).
- **Medium and Low:** see audit §8.
- **Rank changes against the 2026-12-04 P-levels:** F-05, F-07, F-20, F-22 and F-23 move to Medium. F-17 moves to Low. F-22 and F-23 now match SEC-12.

**Unmeasured (needs production or staging data):**
- production response times (p50, p95, p99);
- CPU, memory and restarts;
- database connection count against the limit;
- connection setup cost (F-20);
- Render region and user latency (F-25);
- CORS preflight share (F-14);
- Redis memory and eviction policy (F-33);
- Core Web Vitals (LCP, INP, CLS);
- real data volumes and peak concurrent users;
- which reminder triggers run: Celery beat, django-crontab, the HTTP webhook (F-26);
- memory and time per PDF render (F-40);
- asset `cache-control` and API `content-encoding` (F-38, F-39);
- index needs (F-18, F-19).

**Source-code fixes, no production data needed:** F-02, F-05, F-06, F-08, F-09, F-10, F-11, F-12, F-13, F-15, F-16, F-17, F-24, F-28, F-29, F-31, F-32 (code part), F-34, F-35, F-36, F-37, F-42 and F-43. Before and after are shown with query-count tests and local builds. Superseded (2026-12-07): the same list without F-17, F-24 and the new findings.
**Need production measurement or an owner check first:** F-14 (preflight part), F-18, F-19, F-20, F-25, F-26, F-30 (at volume), F-33 (policy), F-38, F-39, F-40, F-41, F-45, F-47, and worker tuning. Superseded (2026-12-07): "F-14 (pooling part), F-20, F-25, F-26, F-18, F-19, worker tuning".

---

## 8. Production deployment status

| Commit | Content | Render (backend) | Vercel (frontend) |
|---|---|---|---|
| `aa5efb5` | Deployment record (docs) | At this commit (Verified, GitHub) | At this commit (Verified, GitHub) |
| `bee4b4e` … `b24bd8b` | B1, docs, A3a, Release 1, Phase 0 | Deployed 2026-12-06 (owner-reported) | Deployed 2026-12-06 (owner-reported) |
| Earlier | Up to `7d8fddd` (2026-11-30) | Was production before 2026-12-06 | Same |

**Open checks on the deployment:**
1. Isolation level: run the two read-only checks in plan 8.3, Task B.
2. Release 1 post-deployment checks: print a note and an invoice; sign out and in.
3. Watch for unexpected sign-outs and 500s on `/api/auth/token/refresh/` for a day.
4. Check that new log lines carry no patient data (Phase 0).
5. Check that the presence socket connects in production.

---

## 9. Current known issues (user-visible)

- **Account switch (SEC-01).** Interim advice: sign out and close every Malasakit tab before someone else signs in; one browser profile per person.
- **Incomplete lists (F-02).** Patients with more than 20 notes; busy calendar weeks over 100 appointments.
- **Unexpected sign-outs:**
  - opening Malasakit from a bookmark while another tab is open (F4);
  - an idle tab's 10 h limit (F5);
  - tabs open from before the 2026-12-06 deployment, once at their first expiry (Suspected).
- **A password change does not sign out other devices (SEC-03).** Interim: deactivate and reactivate the account.
- **Live unread-message badges do not update** until the page is reloaded (F-07).
- **Detailed lists:** [FEATURES.md](FEATURES.md) (authentication, printing).

---

## 10. Prioritized roadmap

Re-assessed with all evidence to date; the older orderings in the [optimization roadmap](performance-audit/OPTIMIZATION_ROADMAP.md) and [plan §16](security/AUTHENTICATION_HARDENING_PLAN.md#16-test-requirements-and-deployment-priorities) are superseded for **sequence** only. Their task cards remain the detailed specification and are linked rather than copied.

**Priority model:**
- **P0:** patient data exposure, cross-account effects, data corruption or loss, authentication undermined.
- **P1:** significant impact on clinic operations, reliability or performance.
- **P2:** scalability and maintainability.
- **P3:** longer term and cleanup.

**Principles for the order:**
- Close what was just deployed before building more.
- Security P0 and list completeness before speed.
- Instrument before optimising anything that needs production numbers.
- Integrity fixes before load tests.
- One task per release, frontend repository before backend when the backend depends on it.

**Two tracks can run in parallel:**
- the security track: A1, then B3 and B2;
- the correctness and performance track: F-02, then Phase 1.

They touch different files.

### P0

**R-01 Verify the 2026-12-06 deployment** · Owner, this week · Status: not started
- **Finding:** B1 is live without the isolation check (SEC-10); Release 1, A3a and Phase 0 are live but not verified.
- **Solution:**
  - run the two read-only isolation queries (plan 8.3, Task B);
  - do the Release 1 checklist post-deployment checks;
  - watch sign-outs and refresh 500s for 24 h;
  - confirm the presence socket connects.
- **Files:** none.
- **Dependencies:** none.
- **Acceptance:** `transaction_isolation = read committed` from the app's connection; prints work; no refresh 500s.
- **Rollback:** if the isolation level is not READ COMMITTED, `git revert bee4b4e`, then push to both repositories (no migration).
- **Blocks:** B2/B3 deployment (same view area); confidence in everything below.

**R-02 Log privacy follow-up** · Owner and privacy contact · **Time-sensitive** · Status: pending since 2026-12-04
- **Finding:** SEC-04.
- **Root cause:** debug logging (fixed); historical lines remain under Render retention.
- **Solution:**
  - name the privacy contact (DPO);
  - decide evidence preservation **before** pre-deployment logs age out (7, 14 or 30 days by plan);
  - check log streams;
  - decide on notification;
  - confirm new lines are clean.
- **Files:** none (assessment §8 actions).
- **Acceptance:** actions 1–6 in the assessment recorded with dates.
- **Rollback:** n/a.
- **Blocks:** Phase 1 log reading (staff should not browse old logs).

**R-03 Interim account-switch notice to clinics** · Owner · Status: delivery unconfirmed
- **Finding:** SEC-01, SEC-03.
- **Solution:** send plan §15 to clinics: close all tabs before another person signs in; one browser profile per person; deactivate and reactivate after a suspected compromise.
- **Acceptance:** sent, with a date recorded.
- **Blocks:** nothing; reduces exposure until R-04.

**R-04 A1 tab guard + server tab check, with A5's page replacement on sign-out** · Status: designed, prototyped in scratch, not built
- **Finding:** SEC-01 (Critical), SEC-02.
- **Root cause:** tabs share `localStorage`, and nothing tells a tab that the user changed or signed out.
- **Solution:**
  - each tab is bound to a user id; `X-Tab-User` header; 409 `tab_user_mismatch` from a DRF authentication wrapper;
  - BroadcastChannel events (never tokens), with `storage` fallback;
  - page replacement (`location.replace`) on sign-out or switch closes sockets and module caches.
- **Files:** new `frontend/src/lib/tabSession.ts`; `lib/axios.ts`, `store/auth.store.ts`; new backend authentication class; `config/settings.py` (`CORS_ALLOW_HEADERS`, authentication classes).
- **Dependencies:** none (A3a is live).
- **Tests:**
  - frontend unit tests with fakes;
  - backend: match 200, mismatch 409, no header 200, print views unaffected, CORS preflight;
  - the **account-switch matrix** (plan §16) in Chrome, Brave and Firefox.
- **Regression risks:** CORS preflight for the new header from the production origin; print views; users with two accounts in one profile.
- **Acceptance:** within 2 s of a sign-out or switch in any tab, every other tab of the old user shows `/login` (or `/dashboard` as the new user); no request leaves with the new token under an old screen; no old socket stays open.
- **Rollback:** revert the frontend (the backend accepts requests without the header).
- **Release order:**
  1. backend first (it is inert without the header);
  2. then the frontend repository.
- **Blocks:** nothing deployed; it is the top security task.

**R-05 Complete lists: calendar and clinical notes, then the 85 call sites** · Status: not started · Audit 2.1–2.3
- **Finding:** F-02 (data completeness), with F-24.
- **Root cause:** the frontend reads `results` only; the calendar asks for more than the server maximum; the branch filter runs in the browser after the cut.
- **Solution:**
  - Diary: send the branch (and practitioner) to the server and wait for the branch before the first fetch; follow `next` or use a documented calendar page size;
  - notes: load all, or paginate in the UI;
  - then classify the other call sites by realistic size.
- **Files:** `features/appointments/hooks/useAppointments.ts`, `features/clinical-template/clinical-templates.api.ts`, `config/pagination.py`, appointment view filters.
- **Dependencies:** none. Coordinate with R-09 (both touch the appointment list).
- **Tests:**
  - a patient with 25+ notes shows all of them;
  - a week with 150 appointments across 2 branches shows every one in the right branch;
  - Branch Manager limits are respected;
  - another clinic sees nothing.
- **Regression risks:** branch permissions (`validate_diary_branch`), portal bookings, ordering.
- **Acceptance:** as the tests.
- **Rollback:** revert.
- **Blocks:** load testing (R-17).

**R-27 Cross-clinic Owner access and attachment writes** · Status: **implemented and tested on a scratch database 2026-12-06; committed as `c07e8d3` and pushed to both repositories (Owner-reported, 2026-12-07). Deployment and post-deployment check not yet confirmed.** Superseded (2026-12-07): "implemented in the working tree …; not committed, not deployed". Superseded (2026-12-06): "not started". Added 2026-12-06 (Cloudinary investigation).
- **Implemented:**
  - `apps/common/clinic_scope.py`: Owner = clinic family via `User.get_managed_branches()`; other roles = own clinic, unchanged.
  - Scoped querysets in `AttachmentViewSet`, `ReportViewSet` and the legacy `ClinicalNoteViewSet`.
  - Serializer related fields limited to the same scope or customer. Foreign IDs fail like unknown IDs, before any save.
  - `ClinicalNoteFilter` with `appointment`.
  - The file checks and endpoint retirement were **not** done; they stay with SEC-14 and an owner decision.
  - Details: [investigation §15](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md#15-implementation-follow-up-r-27-2026-12-06).
- **Tests run** (scratch, one app per command):
  - `apps.records`: Ran 35, OK (15 existing + 20 new). The new tests fail on the unfixed HEAD copy (53 subtest failures in 16 tests).
  - Related apps all OK: `apps.common` 35, `apps.appointments` 30, `apps.patients` 146, `apps.accounts` 183, `apps.clinical_templates` 42, `apps.letters` 27, `apps.billing` 27.
  - `check` and `makemigrations --check` clean.
- **Remaining:**
  - owner commit and deployment (backend repository only; no frontend change);
  - post-deployment check;
  - production row counts are still unknown.
- **Finding:** SEC-23, SEC-24.
- **Root cause:** three viewsets return the unfiltered queryset when `user.is_owner`. `AttachmentSerializer` (`fields='__all__'`) accepts any patient and any file.
- **Solution:**
  - scope `AttachmentViewSet`, `ReportViewSet` and the legacy `records.ClinicalNoteViewSet` to the caller's clinic family for Owners (`main_clinic.get_all_branches()`, the rule used by appointments and billing) and to the caller's clinic for others;
  - validate the attachment's patient and note against that scope, and add the case-document file checks;
  - add `appointment` to the legacy notes' filters, or retire the legacy endpoints if production counts show they are unused (owner decision).
- **Files:** `apps/records/views.py`, `apps/records/serializers.py`, `apps/reports/views.py`, tests.
- **Dependencies:** none. Owner confirms that no role should see several unrelated clinic families. Production row counts (owner) decide whether retirement is possible.
- **Tests:** investigation §14 (authorization): foreign sentinels absent from list and retrieve; foreign IDs 404 for GET, PATCH and DELETE with the database unchanged; foreign-patient attachment write refused and not saved; own branches still visible; the appointment filter restricts results.
- **Regression risks:** any Owner workflow that relied on seeing other clinics; branch visibility of these three endpoints.
- **Acceptance:** as the tests.
- **Rollback:** revert (no migration).
- **Blocks:** nothing. Ahead of R-26, because it is an authorization hole independent of storage.

**R-28 Owner self-registration review** · Status: not started · Added 2026-12-06 (separate from R-27)
- **Finding:** CF-03 in the [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) (code review only). `POST /api/auth/register-admin/` is `AllowAny`. With an email-OTP verification token (`verify-admin-otp`) it creates a main clinic and an `OWNER` user, then the password is set through `setup-onboarding-password`. Anyone who controls an email address can therefore become an Owner of a new, empty clinic.
- **Why it matters:** combined with any tenant-isolation gap (as SEC-23 was before R-27), self-registered Owners are the most likely abusers. On its own it may be intended product behaviour (self-service trial sign-up).
- **Next step:** owner decision on whether public sign-up is intended. If it is, check rate limits, reCAPTCHA, trial abuse and what a new Owner can reach. Not run against production; no code change.
- **Dependencies:** none.

**R-29 Archived clinical notes scope** · Status: **implemented and tested on a scratch test database 2026-12-07; not committed, not deployed.** Superseded (2026-12-07): "not started (Proposed)". Added 2026-12-07 ([performance audit](PERFORMANCE_AUDIT.md) §1.1)
- **Implemented:**
  - `ClinicalNoteViewSet._scope_to_user()` holds the scope rule that used to sit inside `get_queryset()`, unchanged; `get_queryset()`, `archived` and `restore` all use it.
  - `restore` looks up the archived note inside that scope, so an id outside it gets 404.
  - `archived` returns 404 when the patient is not in the caller's clinic family (inactive branches included), does not exist, or the id is malformed. Within the family, it lists only the archived notes in the caller's scope.
  - No migration; no frontend change (the web app does not call `archived`).
  - Details: [FEATURES.md, "Clinical notes: archive and restore"](FEATURES.md#clinical-notes-archive-and-restore-r-29-2026-12-07).
- **Tests run** (scratch test database `test_pms_scratch_r29`, `REDIS_URL=` empty, one app per command):
  - new `apps/clinical_templates/test_r29_archived_notes_scope.py`: 11 tests, OK;
  - the same tests against the old `HEAD` methods, patched in at runtime: 6 of 11 fail (37 sub-test failures, 1 error). The 5 that pass check preserved behaviour;
  - `apps.clinical_templates`: Ran 53, OK (42 existing + 11 new);
  - `apps.records` (R-27): Ran 35, OK;
  - `check`: no issues. `makemigrations --check --dry-run`: no changes.
- **Remaining:** owner review, commit and deployment (backend repository only); then a post-deployment check.
- **Finding:** SEC-26.
- **Root cause:** the `archived` and `restore` actions of `clinical_templates.ClinicalNoteViewSet` query `ClinicalNote.objects` directly instead of the viewset's scoped queryset.
- **Solution:** build both from the same scope as `get_queryset()`, with `is_deleted=True`:
  - the clinic family for Owners;
  - `validate_branch_access` for branch-restricted users.
  A foreign id then returns 404, like an unknown id.
- **Files:** `apps/clinical_templates/views.py`; tests in `apps/clinical_templates`.
- **Tests** (R-27 style sentinels):
  - another clinic's archived notes are absent from `archived`;
  - `restore` on a foreign id returns 404 and leaves the database unchanged;
  - the Owner's own branches stay visible;
  - branch-restricted staff see only their branches;
  - the existing `apps.clinical_templates` tests pass (one app per command).
- **Regression risks:** branch-restricted users will see fewer archived notes, which is the intended result.
- **Rollback:** revert (no migration).
- **Blocks:** nothing. It goes before R-09, which changes the same viewset.

### P1

**R-06 Server session controls: B3 revocation on credential change, then B2 logout ownership** · Status: designed, prototyped in scratch · Plan §14 B
- **Finding:** SEC-03 (High), SEC-05.
- **Root cause:** password paths never touch tokens; logout trusts any refresh token.
- **Solution:**
  - B3: revoke all refresh tokens and set `last_password_change` on every password change or reset and on the Owner's staff reset; an authentication class refuses older access tokens; WebSocket check;
  - B2: the refresh token is the credential; a valid access token must match its owner (403); idempotent.
- **Files:** `apps/accounts/views.py` (logout, update-password, first-login, reset-password, staff email change), `services/password_service.py`, a revocation helper, `apps/common/ws_auth.py`, settings authentication classes.
- **Dependencies:** R-01 (isolation confirmed). B3 and B2 are independent of each other; ship and revert separately.
- **Tests:** plan §9 rows A–H "with the prototypes"; deactivation unchanged.
- **Regression risks:** users signed out after their own password change (expected; say so in the release note); WebSocket authentication.
- **Acceptance:** plan §9 table, prototype column.
- **Rollback:** revert each; already revoked tokens stay revoked (users sign in again).
- **Blocks:** nothing.

**R-07 Phase 1: instrumentation and baseline** · Status: preparation done ([Phase 1 preparation](performance-audit/PHASE_1_PREPARATION.md)); owner inputs pending
- **Finding:** no production performance data.
- **Solution:**
  - 1.1 timing middleware (route pattern, status, total and database time, query count; no query strings, bodies or tokens);
  - 1.2 production metrics review;
  - 1.3 `pg_stat_statements` on staging;
  - 1.4 Core Web Vitals;
  - 1.5 staging with synthetic data;
  - 1.6 baseline report.
- **Files:** new middleware in `apps/common`; settings; a guarded seeding command; frontend vitals reporting.
- **Dependencies:** owner decisions (section 13); R-02 for log access.
- **Tests:** middleware overhead measured on staging; no personal data in its output.
- **Acceptance:** baseline for every journey and the top 20 endpoints.
- **Rollback:** disable the middleware by setting.
- **Blocks:** R-12 (pooling, region), R-17 (load tests).

**R-08 Booking and stock concurrency** · Status: not started · Audit 2.5, 2.6
- **Finding:** SEC-12 (F-22, F-23).
- **Solution:**
  - transaction plus a practitioner row lock around the overlap check and save (or an exclusion constraint after cleanup);
  - lock the product row in `adjust_stock`.
- **Files:** `apps/appointments/serializers.py`, `apps/inventory/views.py`.
- **Tests:** two parallel bookings for one slot give exactly one success; parallel stock adjustments keep the balance and log.
- **Regression risks:** recurring bookings; a slightly longer booking under contention.
- **Acceptance:** as the tests.
- **Rollback:** revert.
- **Blocks:** R-17.

**R-09 Query efficiency where the numbers already exist: F-12, F-13, then F-05** · Status: not started · Audit 3.1, 3.3, 4.1
- **Solution:**
  - F-12: window-function session number, prefetched session logs, `session_limit_source` off the list;
  - F-13: summary serializer for note lists (also less decrypted data on the wire);
  - F-05: remove the unused Google Fonts.
- **Dependencies:** R-05 for the calendar list (same code); R-07's middleware is helpful but not required (query counts are already measured).
- **Tests:**
  - query count equal for 10 and 100 appointments;
  - session numbers identical before and after;
  - note screens render the same notes;
  - visual check after the font removal.
- **Rollback:** revert.

**R-10 Dependency triage, then axios 1.21.1** · Status: audit numbers exist; triage not started · Plan D, §11
- **Finding:** SEC-09, SEC-15.
- **Solution:**
  - assess the reachability of the browser advisories (DOMPurify, `prosemirror-view`, `react-router`) first, because tokens in `localStorage` make XSS-class bugs the most serious;
  - upgrade those that apply;
  - pin axios 1.21.1 in its own release.
- **Files:** `frontend/package.json`, `package-lock.json`.
- **Tests:** build, `npm test`, lint baseline, `npm audit`, editor paste and links, uploads, downloads, print, refresh.
- **Rollback:** revert the two files.

**R-26 Patient file access control (Cloudinary)** · Status: investigation done 2026-12-06 ([investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md)); **deferred by owner decision 2026-12-07** (findings stay open; see R-26a below); read-only audit done 2026-12-07 ([audit](security/CLOUDINARY_FILE_SECURITY_AUDIT.md): upload and delivery inventory, findings AF-01 to AF-15 with risk levels, detailed phase plan), Proposed, awaiting owner review; phases below not started. The audit adds, within SEC-22 and SEC-25: the support attachment API returns the raw file URL beside its authorized download (AF-06); patient photos are public (AF-07); uploaded file names are kept in public IDs (AF-05); the letters API returns an unsigned PDF URL. Superseded (2026-12-06): the single "investigate, then protect" card.
- **Finding:** SEC-22, SEC-25.
- **Root cause:**
  - patient files are uploaded with Cloudinary's default public type;
  - links have no expiry;
  - names come from user and patient names;
  - no code deletes files.
- **Phases:**
  - **R-26a: owner and disposable-account checks.** Read-only owner checks: plan and features (authenticated delivery, token access), folder mode, strict delivery settings. Then a disposable-account test with synthetic files: `private_download_url` expiry for PDF, DOCX and image; preview vs download; `rename` with `to_type`; invalidation timing. Output: the delivery mechanism decision (investigation §8). **Status (2026-12-07): stopped; R-26 deferred by owner decision.**
    - Owner-confirmed: the account is the owner's **personal** account on the **Free** plan, with **one API key** in the backend `.env`.
    - Consequences: token access is unavailable; patient-data ownership and continuity is a governance risk; the single key is shared across environments.
    - Every SEC-22, SEC-24 and SEC-25 finding stays open.
    - No-code steps recommended meanwhile: two-factor sign-in, separate production and local keys, plan a company-owned account ([audit §11.0](security/CLOUDINARY_FILE_SECURITY_AUDIT.md)).
    - Superseded (2026-12-07): "Pending", as recorded below.
    - Vendor documentation reviewed.
    - Test account skipped by owner decision.
    - Owner dashboard checklist issued, answers not yet reported ([audit §11](security/CLOUDINARY_FILE_SECURITY_AUDIT.md)).
    - Proposed R-26b default, awaiting approval: backend proxy for patient documents, because inline PDF preview through `private_download_url` could not be tested.
  - **R-26b: new uploads protected.**
    - a patient-file storage class (`type='authenticated'`, UUID public IDs) for case documents, attachments, letter PDFs, patient avatars and reports;
    - short-lived links only for rows in the scoped querysets;
    - server reads and `delete` use the asset type;
    - neutral display names;
    - frontend opens files only through the new links;
    - fix letter regeneration and `replicate` (SEC-25).
    - Depends on R-26a and R-27.
  - **R-26c: lifecycle.** Reference-counted deletion in `on_commit`; replacement cleanup; patient-delete handling; retention period (owner and privacy contact).
  - **R-26d: inventory.** Database references first, then Cloudinary by prefix for every resource and delivery type, folder-mode aware; counts only; separate owner authorization for production.
  - **R-26e: migration of existing assets.** Dry-run-first, resumable manifest (outside Git and logs): rename to UUID IDs with `to_type='authenticated'` and invalidation; update every reference in one transaction; verify the new link works and the old URL fails before marking an asset migrated; stop on any unexpected result. Orphans are made authenticated first, deleted only after the privacy contact's decision.
- **Files:** `config/storage.py`, `config/settings.py` (`STORAGES`), `apps/records`, `apps/letters`, `apps/patients`, `apps/reports` serializers and views, a new management command, frontend document links.
- **Dependencies:** R-27 first. The owner may need to approve a Cloudinary plan change.
- **Tests:** investigation §14 (delivery, storage, lifecycle, migration command).
- **Regression risks:** document preview and download, letter email attachments, patient portal and avatar images, previously shared links (they break by design).
- **Acceptance:** no patient file is retrievable without a short-lived authorized link; existing assets migrated and verified; no names in public IDs.
- **Rollback:** code changes revert. Migrated assets can be renamed back from the manifest, so keep the manifest until the owner accepts the migration.
- **Blocks:** nothing deployed.

**R-11 Background jobs (F-26)** · Owner input first
- **Solution:**
  - confirm which Render services exist (worker, beat, cron);
  - keep one reminder scheduler;
  - move the four thread-based email sends to Celery with retries.
- **Tests:** reminders sent once per appointment.
- **Rollback:** revert.

### P2

| Id | Work | Findings | Dependencies | Tests / acceptance | Rollback | Card |
|---|---|---|---|---|---|---|
| R-12 | Connection pooling, region alignment, worker tuning | F-14, F-20, F-25, F-27 | R-07 numbers | Baseline comparison | Revert config | Roadmap 5.1–5.3 |
| R-13 | A2 token module, A3 Web Locks, C helper cleanup, B5 app calls server logout | SEC-06, SEC-11, SEC-18 | R-04 | Plan §14 A2, A3, C, B5 | Revert per task | Plan §14 |
| R-14 | A4 shared lifecycle (new tabs, shared inactivity) | SEC-11 (F4, F5) | R-04; **product decision** on close-browser sign-out | S2, S3 scenarios | Revert | Plan §14 A4 |
| R-15 | Web app security headers: CSP (report-only first), HSTS at the edge, frame and referrer policy in `vercel.json`; review CORS origins and `/admin/` | SEC-08, SEC-16, SEC-17, SEC-21 | R-10 (know the third-party origins) | No CSP violations in report-only for a week, then enforce | Remove the headers | New |
| R-16 | Print Release 2: stop accepting `?token=` | SEC-07 | Release 1 live long enough for cached old frontends to expire (suggest 2 weeks); separate approval | Tests that pin acceptance are inverted | Revert | Remediation plan, chunk 4 |
| R-17 | Load testing and regression validation | Phase 6 | R-05, R-07, R-08 | Testing strategy scenarios; regression checklist | n/a | Roadmap Phase 6 |
| R-18 | Frontend delivery: route splitting, persistent layout with app-level sockets, poll only when the socket is down, autosave on change, duplicate fetches | F-04, F-06, F-08, F-09, F-10 | R-07 (Web Vitals before and after) | Roadmap 4.2–4.5, 2.4 | Revert | Roadmap Phases 2 and 4 |
| R-19 | Backend efficiency: per-request cost, permissions once per request, remaining N+1 | F-14, F-15, F-16 | R-07 | `assertNumQueries` per endpoint | Revert | Roadmap 3.2, 3.4, 3.5 |
| R-20 | Messaging: server fan-out for live unread badges | F-07 | R-18 (one socket provider) | Badge updates without reload | Revert | Phase 0 implementation notes |
| R-21 | Security review of public endpoints and uploads | SEC-13, SEC-14 | None | Findings recorded; fixes prioritised then | n/a | New |

### P3

| Id | Work | Findings | Notes |
|---|---|---|---|
| R-22 | B4 session epoch and token families (migration) | SEC-06 | After B3 |
| R-23 | B6 schedule `flushexpiredtokens` | SEC-19, F-21 | Small; can be pulled forward any time |
| R-24 | Cleanup and indexes: unused packages and components, duplicate indexes, trigram search only after measuring | F-11, F-18, F-19 | After staging `EXPLAIN` |
| R-25 | Staff email masking decision in logs | SEC-20 | Owner |

**New performance findings (2026-12-07) mapped onto existing tasks** (Proposed). Apart from R-29, no new task ids were created; full detail is in [audit §10](PERFORMANCE_AUDIT.md#10-proposed-implementation-roadmap).
- R-05 takes F-36.
- R-08 takes F-31.
- R-11 takes F-32 (email through Celery; `EMAIL_TIMEOUT` can go first).
- R-12 takes F-33, F-39, F-40, F-45 and F-47.
- R-18 takes F-34, F-37, F-38 and F-41.
- R-19 takes F-28, F-29, F-30, F-42, F-43, F-44, and F-35's slim serializer.
- R-21 takes F-46.
- R-24 takes F-17, plus the unused components added to F-11.

The audit's step A (quick wins) pulls the small, low-risk parts of R-09, R-11, R-12, R-18 and R-19 ahead of the rest:
- the hero image and the fonts;
- the loading screen;
- the middleware early return and cache guard;
- `EMAIL_TIMEOUT`;
- the arrivals poll;
- the notification poll;
- autosave.

**Next tasks and their dependencies** (R-27 added 2026-12-06; Superseded: the earlier five-task list without it):

| # | Task | Depends on | Can run alongside |
|---|---|---|---|
| 1 | R-01 + R-02 + R-03 (owner checks, privacy decision, clinic notice) | — | Everything |
| 2 | R-27 cross-clinic Owner access and attachment writes: committed (`c07e8d3`) and pushed (Owner-reported, 2026-12-07); confirm deployment and run the post-deployment check | — | 3, 4, 6 |
| 3 | R-04 A1 tab guard | — | 2, 4, 6 |
| 4 | R-05 complete lists | — | 2, 3 |
| 5 | R-06 B3 then B2 | R-01 | 6 |
| 6 | R-07 Phase 1 instrumentation and baseline | Owner decisions (section 13), R-02 | 2, 3, 4, 5 |

**R-27** (cross-clinic Owner access, P0) is small, touches different files from R-04 and R-05, and should be scheduled with them, ahead of R-06. **R-29** (SEC-26) is implemented and tested in the working tree (2026-12-07), but not committed or deployed. It can ship with task 2's deployment check, before any performance work on clinical notes. Superseded (2026-12-07): "Proposed … should run next to task 2". R-26a (owner and disposable-account checks) can run alongside anything; R-26b onwards follows R-27. Superseded (2026-12-06): "The R-26 investigation (read-only) is small and can run alongside any of them. If it confirms that patient documents are exposed, it moves ahead of R-06." The investigation is done; the real-account exposure still needs owner confirmation.

---

## 11. Testing and acceptance criteria (standing rules)

- **Frontend:** `npm run build` exits 0; `npm run lint` total does not rise above the baseline (515 on 2026-12-06); `npm test` all pass (31 on 2026-12-06).
- **Backend:**
  - `python manage.py check`;
  - `makemigrations --check --dry-run`;
  - tests one app per command with `REDIS_URL=` empty and a scratch database (see CLAUDE.md).
- **Authentication changes:** the browser scenarios (S1–S9) and the account-switch matrix in Chrome, Brave and Firefox. Safari, Edge and mobile are not covered until a device is available; never claim them.
- **Performance changes:** a query-count test that does not grow with rows; before and after numbers from the same environment; the regression checklist for the affected module.
- **Integrity changes:** a parallel-request test that shows exactly one winner.
- **Evidence rule:** a result is recorded only with the command and its real output; production claims need production evidence.

## 12. Infrastructure requirements

| Item | Known | Needed |
|---|---|---|
| Render web service | Starter (owner-confirmed 2026-11-14); 2 Uvicorn workers in the repository | Region, metrics, restarts, start command, `WEB_CONCURRENCY` |
| PostgreSQL | Basic-256mb (owner-confirmed) | Region, `max_connections`, isolation level, `pg_stat_statements` support, size |
| Redis / Key Value | Starter (owner-confirmed); shared by cache, Channels and Celery | Memory limit, eviction policy, peak use |
| Celery and cron | Both schedulers in code | Which services exist on Render |
| Vercel | Hosts the frontend | Plan; Speed Insights availability |
| Cloudinary | Media storage | Outside database backups; retention; plan features (authenticated delivery, token access), folder mode, strict delivery settings (R-26a) |
| Staging | None | Creation, plan and cost (owner) |
| Monitoring | None in the repository | Error tracking decision (later; not required for Phase 1) |
| Logs | Render retention 7–30 days by workspace plan | Workspace plan; log streams (for R-02) |

## 13. Pending owner decisions and actions

**Decisions:**
1. **Privacy contact and log evidence** (R-02). Time-sensitive, because of Render's log retention.
2. **Staging environment:** create it, choose the plan, approve the cost (R-07).
3. **Read-only production observation:** who, which access, for how long; `pg_stat_statements`; Web Vitals source; `Server-Timing` in production (R-07).
4. **Close-browser sign-out:** keep it or not (R-14).
5. **Print Release 2 timing** (R-16).
6. **Staff email masking in logs** (R-25).
7. **Adopting a browser test framework** for the authentication suite (otherwise scripts stay in scratch).
8. **Patient file protection** (R-26): the delivery mechanism after R-26a, any Cloudinary plan change, retention period, orphan handling, maintenance window or fallback for the migration, neutral display names, and whether support attachments count as patient data.
9. **Cross-clinic access** (R-27): confirm that no role should see several unrelated clinic families, and whether the legacy notes, attachments and reports endpoints can be retired.
10. **Performance phase** ([performance audit](PERFORMANCE_AUDIT.md) §10, added 2026-12-07):
    - review, commit and deploy R-29 (implemented 2026-12-07), then approve step A (quick wins). Superseded (2026-12-07): "approve R-29 first";
    - a retention period for notifications (F-29);
    - where the landing and guide videos are hosted (F-37);
    - the connection pooling approach: a new dependency or PgBouncer (F-20);
    - a region move, if the services are not in Singapore (F-25);
    - the branch scope of the arrivals list.

**Actions (no decision needed, owner access required):**
- the isolation checks and post-deployment checks (R-01);
- the clinic notice (R-03);
- Render services and plan facts (R-11, section 12);
- Cloudinary dashboard checks, read-only (R-26a), and production counts only: assets per folder and delivery type, orphans, legacy `clinical_notes`, `clinical_attachments` and `reports` rows (R-26d, R-27). Each needs explicit authorization;
- real clinic sizes and peak users;
- performance owner checks (performance audit §8, added 2026-12-07):
  - the region and the last 7 days of web-service metrics;
  - Key Value memory and eviction policy;
  - which Celery services and external schedulers exist, including what calls `trigger-reminders`;
  - `cache-control` on frontend assets and `content-encoding` on API responses;
  - the database connection limit.

## 14. Release and rollback strategy

1. **One task per release, one commit per task.** Code and its documentation are committed separately only when they cannot be split.
2. **Two repositories:**
   - push the **frontend repository first** when the backend change needs new frontend code;
   - push the **backend first** when the backend change is inert without the frontend (A1).
   - Confirm both with `git ls-remote` after pushing.
3. **Push a specific commit** (`git push origin <sha>:main`) to stage releases. A plain push sends everything.
4. **Deploy outside clinic hours** (Asia/Manila). Run the post-deployment checks and record the result in the CHANGELOG.
5. **Rollback:**
   - `git revert <sha>` and push to both repositories;
   - none of the deployed work has a migration;
   - B4 will (additive, with the check switched off first).
6. **No commit, push or deploy by Claude**; the owner runs every Git operation.
7. **Record each deployment** in the CHANGELOG (commit, both repositories, time, checks done).
