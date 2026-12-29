# Malasakit: project status and roadmap (security and performance)

**Status:** Proposed (status review and roadmap, 2026-12-06, 8:03 PM; updated 2026-12-06, 9:21 PM with the [Cloudinary patient file security investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md): SEC-22 refined, SEC-23 to SEC-25 and R-27 added, R-26 split into phases; updated again about 10 PM: R-27 implemented and tested in the working tree, not deployed; R-28 added; updated 2026-12-07: R-27 committed and pushed (Owner-reported), [Cloudinary file security audit](security/CLOUDINARY_FILE_SECURITY_AUDIT.md) added to R-26; updated again 2026-12-07 with the [performance audit](PERFORMANCE_AUDIT.md): §7 re-verified and re-ranked, F-28 to F-47 added, SEC-26 and R-29 added; later on 2026-12-07: R-29 implemented and tested in the working tree, not committed or deployed; updated 2026-12-08 with the [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md): SEC-27 to SEC-32 and R-30 to R-32 added, R-05 extended, all Proposed; updated again 2026-12-08: S2 (SEC-30 to SEC-32) implemented and tested locally, not committed; updated again 2026-12-08: Owner approved S3 decisions D-1, D-2, D-3, D-4 and D-7, and S3-A (R-31, Diary writes) implemented and tested locally, not committed; updated again 2026-12-08: S3-F (R-31, live updates) implemented and tested locally, not committed; updated again 2026-12-08: [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md) added (R-31, Proposed, analysis only); updated again 2026-12-08: [P2 Diary optimization proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) added (R-05, R-09, R-18; Proposed, analysis only); updated again 2026-12-08: P2-0 (stable appointment ordering, part of R-05) implemented and tested locally, not committed; updated 2026-12-09: P2-0 found committed as `28a5aec`, and the rest of P2 (P2b, P2a, P2c to P2f, R-05 Diary part, R-09 F-12, R-18 Diary fetches) implemented and tested locally on synthetic data, not committed or deployed; updated again 2026-12-09: [P2 production readiness report](P2_PRODUCTION_READINESS_REPORT.md), decision "ready subject to specified release checks", release order security first then P2, S3-B to S3-G and S4 accepted by the Owner as documented exceptions, SEC-36 proposed; updated again 2026-12-09: final pre-production audit, Diary defects D-1 to D-5 (private block events, recurring booking checks, 12-hour messages) fixed and tested locally, not committed or deployed; decision unchanged; updated again 2026-12-09 (evening): final completion, with the Owner-approved O-1, SEC-36, O-4, O-5, O-6 and S3-D (arrivals and statistics, B-4 and B-5) implemented and tested locally, P2 re-measured, full regression on a two-worker Redis scratch stack, not committed or deployed; decision still "ready subject to specified release checks"). Nothing in the roadmap is approved or started unless its row says so.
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
  - **Update (2026-12-07):** R-29 is implemented and tested in the working tree (scratch test database). The new tests fail against the old code, and the existing clinical-templates and R-27 suites pass. It is committed (`4d298c8`) and pushed to both repositories (checked with `git ls-remote`). The Render deployment and the production check are **not confirmed yet** ([checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md)). Superseded (2026-12-07): "not committed or deployed".
- **A user of one clinic family can write into another (SEC-27, Critical; Reproduced on a scratch copy, 2026-12-07).** Found by the [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md), which is read-only and Proposed.
  - Owner Y created an appointment for clinic X's patient in X's Diary (booking emails were queued to that patient), and booked X's patient and case inside Y.
  - Owner Y also created a block event and a calendar note in X's Diary, registered a patient in X, moved a patient into X, and opened a case on X's patient. All were saved.
  - **Root cause:** the writable related fields of the appointment, block, calendar-note, patient and patient-case serializers are not limited to the caller's clinic family. R-27 did not cover them.
  - **Also reproduced:**
    - branch restrictions applied inconsistently (SEC-28, High);
    - billing, report and staff-contact permissions not enforced on the server (SEC-29, High);
    - `daily_stats` readable for any clinic (SEC-30, Medium).
  - **Fix:** R-30 (P0, before any performance work on the same serializers); then R-31 and R-32, after the owner's decisions.
  - **Update (2026-12-08):** S1 (the SEC-27 part of R-30) is implemented and tested locally; since then committed locally by the owner as `9a1afa0` (not pushed). Superseded (2026-12-08): "in the working tree". All eight original writes are now refused with nothing saved or sent, and Owners keep their whole family. It is **not committed, deployed or production-verified**. The read-only production check for existing cross-family rows (audit §7.5) has **not** been run yet; run it before deploying. SEC-28 to SEC-32 are unchanged. See R-30.
  - **Update (2026-12-08, pre-release review; read-only):** the [audit's §14](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#14-r-30-pre-release-security-review-2026-12-08) now holds the exact count-only production check (30 counts, validated locally, **not run on production**).
    - The same cross-customer write problem was **reproduced on scratch data** in three more areas, which S1 did not cover:
      - billing (**SEC-33, Critical**): invoices, payments, line items, debt entries, and the overwrite of another customer's patient account notes;
      - letters (**SEC-34, High**): re-pointing, and email to another customer's patient;
      - template clinical notes (**SEC-35, Critical**): a note lands in another customer's records and completes their appointment.
    - Case documents hold.
    - Proposed fixes: batches S5 to S7. S1 is not caused by these and can still deploy once the check is clean.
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
     - R-29 (SEC-26, archived clinical notes scope): implemented, tested, committed (`4d298c8`) and pushed. Next: confirm the Render deploy and run the [verification checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md). Superseded (2026-12-07): "Proposed … next to it".
     - R-30 (SEC-27, SEC-30 to SEC-32; Proposed 2026-12-08): approve and build next. Before that, run the read-only cross-family check ([core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §7.5).
       - **Update (2026-12-08):** S1 (SEC-27) is built and tested locally, not committed. Next: run the read-only cross-family check (§7.5) on production, then commit, deploy and verify S1. **Update (2026-12-08):** committed locally by the owner as `9a1afa0` (2026-12-08, 7:58 AM; the six backend files and the two test files), not pushed or deployed. S2 (SEC-30 to SEC-32) is still Proposed. **Update (2026-12-08):** S2 is implemented and tested locally, not committed ([audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)). Superseded (2026-12-08): "S2 … is still Proposed".
       - **Update (2026-12-08, pre-release review):** order:
         1. The owner runs the check in the [audit, §14.1](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#141-count-only-production-check-for-the-owner-to-run-not-run-by-claude) in the Render shell.
         2. If the D, P, C, B, N and U counts are 0, push and deploy S1 (`9a1afa0`).
         3. Approve and build S5 (billing, SEC-33) and S6 (template notes, SEC-35) as the next P0 release, then S7 (letters, SEC-34). **Update (2026-12-08):** S5 and S6 are built and tested locally, not committed. Next: commit them, deploy them with or after S1, and verify. S7 is still Proposed. **Update (2026-12-08):** S7 (letters, SEC-34) is implemented and tested locally, not committed ([audit §14.12](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1412-s7-letters-outcome-2026-12-08)). Next: commit S5, S6, S7 and their follow-ups, run the §14.1 check, deploy with S1 and verify. Superseded (2026-12-08): "S7 is still Proposed". **Follow-up (2026-12-08, working tree, tested locally, not committed):** note-template branch and parent references are scoped; the occupancy broadcast waits for commit; payment and line-item moves recalculate both invoices ([audit §14.9](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#149-s5-and-s6-final-hardening-2026-12-08)). Two pre-existing bugs were found and left for separate fixes: the `inline_items` 500 on invoice create, and a 500 on every note-template edit. **Update (2026-12-08):** the template-edit 500 is fixed in the working tree and tested locally ([audit §14.10](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1410-note-template-edit-fix-2026-12-08)), not committed; it ships with S5/S6. A duplicate template name now answers 400, not 500. `inline_items` is still open. **Update (2026-12-08):** invoices whose payments drop to zero now return to Draft instead of keeping Paid or Partially paid. Fixed in the working tree and tested locally, not committed; ships with S5 ([audit §14.11](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1411-invoice-payment-status-recalculation-2026-12-08)). Superseded (2026-12-08): "left for separate fixes" for the template edit.
         4. Any non-zero count goes to the privacy contact first.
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
| SEC-27 | **Cross-family writes.** Through `/api/appointments/`, `/api/block-appointments/`, `/api/calendar-notes/`, `/api/patients/` and `/api/patient-cases/`, a user of one clinic family can create or change rows that reference another family's clinic, patient, practitioner or case. Reproduced as Owner Y: an appointment in X's Diary for X's patient, with booking emails queued to that patient; X's patient and case booked in Y, with Y then reading X's patient name and case title; Y's appointment pointed at an X patient; a block and a calendar note in X's Diary; a patient registered in X; a patient moved into X; a case on X's patient. Also (code review): the new appointment is broadcast to the caller's own family socket group. Root cause: writable related fields not limited to the caller's family (R-27's `limit_related_fields` is used only in `records` and `reports`) | **Critical** | Reproduced (scratch, synthetic sentinels; 8 of 8 saved, database checked); other roles Suspected (same serializers) | **Fixed by S1 (2026-12-08), tested locally: 0 of 8 accepted, other roles refused too. Committed locally as `9a1afa0`; not pushed, deployed or production-verified.** Superseded (2026-12-08): "in the working tree … not committed". Superseded (2026-12-08): "Open. Fix R-30 (Proposed)" | [Core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §7 |
| SEC-33 | **Billing writes and reads across customers.** Owner Y did the following against customer X:<br>• `POST /api/invoices/` with X's patient and appointment (saved; the response showed X's patient name and another X invoice number);<br>• `PATCH` its own invoice's `clinic` or `patient` into X, which also **overwrote X's patient's account notes**;<br>• created an invoice in X's clinic through `create-from-appointment`;<br>• added payments (X's `amount_paid` changed) and line items to X's invoice, and moved its own line onto it;<br>• saved a debt entry for X's patient, then moved it into X.<br>`patient-outstanding` returns X's invoices, and the "already has invoice" error names X's invoice number. Root cause: `clinic`, `patient`, `appointment`, `invoice` fields not limited to the caller's customer | **Critical** | Reproduced (scratch, synthetic, 2026-12-08); other roles Requires test | **Fixed in the working tree by S5 (2026-12-08), tested locally:** every reproduced write refused with nothing saved; Staff, Branch Manager and Practitioner refused too. The sweep also found and fixed an unscoped `create-version`. **Not committed, deployed or production-verified** ([audit §14.8](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#148-s5-and-s6-outcome-2026-12-08)). Superseded (2026-12-08): "Open. Fix S5 (R-30; Proposed)". **Follow-up (2026-12-08, working tree, tested locally):** a payment or line item moved between two of the caller's invoices now recalculates both in one transaction ([audit §14.9](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#149-s5-and-s6-final-hardening-2026-12-08)). Their statuses follow too: an invoice left with nothing paid returns to Draft ([§14.11](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1411-invoice-payment-status-recalculation-2026-12-08)). Still open, pre-existing: `POST /api/invoices/` with `inline_items` answers 500 (root cause in §14.9; separate fix) | [Core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §14 |
| SEC-35 | **Template clinical notes across customers.** `POST /api/clinical-templates/notes/` on another customer's appointment saves the note into that customer's clinic, where their Owner sees it, and the save signal marks their scheduled appointment COMPLETED. `validate` also writes a case onto another customer's appointment before checks finish. A `PATCH` moves an own note to another customer's patient and clinic | **Critical** | Reproduced (scratch, synthetic, 2026-12-08) | **Fixed in the working tree by S6 (2026-12-08), tested locally:** every reproduced write refused; validation no longer writes to the appointment; note, case link and status change are one transaction. **Not committed, deployed or production-verified** ([audit §14.8](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#148-s5-and-s6-outcome-2026-12-08)). R-29 protections hold. Superseded (2026-12-08): "Open. Fix S6 (R-30; Proposed)". **Follow-up (2026-12-08, working tree, tested locally):** note-template `clinic_branch` and `parent_template` are scoped to the caller's customer (no system or foreign parent, no cycles), and the occupancy broadcast is sent only after commit ([audit §14.9](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#149-s5-and-s6-final-hardening-2026-12-08)). The pre-existing template-edit 500 is fixed too ([§14.10](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1410-note-template-edit-fix-2026-12-08)) | Core workflow audit §14 |
| SEC-34 | **Letters across customers.** A `PATCH` re-points one's own letter to another customer's patient, case, appointment and practitioner, and `send_email` then defaults to that patient's address. `generate` stores the raw `patient_case_id` on the synced case document, so it links to any case. Case-document upload and edit hold | High | Reproduced (scratch, synthetic, 2026-12-08) | **Fixed in the working tree by S7 (2026-12-08), tested locally:** LET-1 to LET-3 refused with nothing saved, sent or stored; LET-4 still refused; a letter that already points at another customer's records is not emailed or copied; letter templates' branch and parent are scoped too. **Not committed, deployed or production-verified** ([audit §14.12](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1412-s7-letters-outcome-2026-12-08)). Superseded (2026-12-08): "Open. Fix S7 (R-30; Proposed)" | Core workflow audit §14 |
| SEC-02 | Sign-out does not reach other tabs: patient data stays on screen and WebSockets stay open as the signed-out user | High | Reproduced | Open (A1 + A5) | Plan F2, B7 |
| SEC-03 | A password change or reset (in-app, forgot-password, first-login; Owner's staff email reset) ends no session; old refresh and access tokens keep working | High | Reproduced (3 flows), Verified (2) | Open (B3). Interim: deactivate and reactivate | Plan finding B1 |
| SEC-04 | Patient data written to Render logs before 2026-12-06 may still be retained | High (privacy; DPO to assess) | Verified (code history); log contents not checked | Open: privacy contact not named, evidence decision pending, **retention window running** | [Log privacy assessment](security/2026-12-04-log-privacy-assessment.md) |
| SEC-22 | **Patient files are stored for public delivery.** Case documents, attachments, letter PDFs, patient avatars and report files go to Cloudinary through `config.storage.AutoMediaCloudinaryStorage`. Problems: no delivery type sent (default public `upload`); URLs unsigned with no expiry; the PDF links built with `sign_url=True` have a permanent, deterministic signature; server reads use the public URL. Serializers hand these URLs to the browser and the frontend opens them directly. No patient-file URL logging found | High | Upload options and URL shapes Verified (offline SDK run, fake credentials, network blocked, 2026-12-06); frontend and logging Code review. Whether the real account serves each type without restriction Requires production confirmation | Open (R-26a to R-26e). Superseded (2026-12-06): "Not reproduced; how URLs reach the browser not traced" | [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) CF-10 to CF-15 |
| SEC-24 | **Attachment write to any patient:** any signed-in user (Owner or staff) can `POST /api/attachments/` with another clinic's patient. The row is saved and that clinic's users see it. No file type or size check, and the file goes to public Cloudinary delivery | High | Reproduced (scratch); missing checks Code review | Fixed in the working tree by R-27 (2026-12-06; tests pass on scratch); open in production until deployed. File type and size checks still missing (SEC-14) | Cloudinary investigation CF-04 |
| SEC-26 | **Archived clinical notes, across clinics.** `clinical_templates.ClinicalNoteViewSet.archived` (`GET /api/clinical-templates/notes/archived/?patient=<id>`) filters only on `is_deleted` and the patient id, with `IsAuthenticated` and no clinic or branch scope. Patient ids are sequential. Another clinic gets the patient's name, appointment date, time, service and practitioner, the template, status, amendment reason, body-chart annotation strokes (stored unencrypted), and the author's name, email and phone. The note text is withheld (`get_decrypted_content` checks the clinic family; `content` is write-only). Within one clinic family, branch restrictions are ignored and the text is returned. `restore` loads any archived note by id with no scope and checks only `is_owner`, so any clinic's Owner can restore another clinic's note. R-27 did not cover this viewset | High | Code review (2026-12-07). The old behaviour is confirmed by the new tests run against the `HEAD` methods on a scratch test database (37 sub-test failures, 1 error) | Fixed by R-29 (2026-12-07; tests pass on scratch). Committed as `4d298c8` and pushed to both repositories. **Production deployment and verification not confirmed** ([checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md)). Superseded (2026-12-07): "open in production until the owner commits and deploys". Superseded (2026-12-07): "Open; fix proposed as R-29" | [Performance audit](PERFORMANCE_AUDIT.md) §1.1 |
| SEC-28 | **Branch restrictions applied inconsistently inside a clinic family.** Patient detail and the Diary list respect them, but patient cases and invoices of patients from other branches are returned to branch-restricted users. Today's arrivals and `daily_stats` ignore branches. The Branch Manager's Dashboard shows the family totals. Staff of branch 1 can book at branch 2 (already a FEATURES known issue). **Update (2026-12-08, [S3 branch access proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md), re-probed on scratch data):** also cases are editable and every invoice, payment, letter and case document is readable across branches; an own appointment can be moved into another branch (B-9); the timeline hides letters and documents from branch users (B-10); realtime Diary events reach every branch (B-11, Code-inspected) | High | Reproduced (scratch) | Open. Fix R-31 after owner decisions D-1 to D-13 in the proposal (Proposed). **Update (2026-12-08):** D-1, D-2, D-3, D-4 and D-7 approved. B-6 and B-9 (Diary creates and moves into another branch) fixed in the working tree by S3-A, tested locally, not committed or deployed ([proposal §11](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#11-s3-a-outcome-2026-12-08)). The other SEC-28 findings stay open. Superseded (2026-12-08): "after owner decisions D-1 to D-13" for D-1 to D-4 and D-7. **Update (2026-12-08):** B-11 (live Diary and occupancy events to every branch) and B-13 (notification pushes to every branch) fixed in the working tree by S3-F, tested locally, not committed or deployed ([proposal §12](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#12-s3-f-outcome-2026-12-08)). **Update (2026-12-09):** S3-A and S3-F are committed locally in `6b13fbb` (not pushed). Superseded (2026-12-09): "not committed" for S3-A and S3-F. Re-verified in the P2 final verification ([readiness report](P2_PRODUCTION_READINESS_REPORT.md) §4 to §6) with separate browsers and on Redis with two workers. The Owner accepted the still-open S3-B to S3-E and S3-G findings (arrivals and daily statistics, cases, billing, Dashboard, clean-ups) as documented exceptions for the release (2026-12-09). **Update (2026-12-09, final completion; working tree, tested locally, not committed or deployed):** B-4 and B-5 (arrivals and daily statistics; the brief calls them S3-D) are fixed at the Owner's request. Arrivals list only the branches whose Diary the user may open (Owner: every branch); `daily_stats` answers 403 for other branches. Superseded (2026-12-09): B-4 and B-5 in the accepted exceptions. Cases, billing, Dashboard and clean-ups (S3-C, S3-D billing, S3-E, S3-G in the proposal's naming) stay documented exceptions | Core workflow audit §7; S3 proposal |
| SEC-29 | **Role permissions are not enforced on the server for billing, reports and staff contact data.** A Practitioner (billing: none) reads `/api/invoices/` (425 rows in the scratch copy), the Dashboard's month revenue and `reports/appointment_costs`. Any signed-in user reads `/api/users/` with emails, phone numbers and permission maps. **Diary (reproduced again 2026-12-09):** Finance (Diary: none) opens and reads the Diary and created an appointment and a block through the API. Read-only (Diary: view) sees the slot menu and created a block. Both stayed inside their own branch, because S3-A still refuses other branches | High | Reproduced (scratch) | Open. Fix R-32 after owner decisions (Proposed). **Update (2026-12-09):** accepted by the Owner as a documented exception for the P2 release ([readiness report](P2_PRODUCTION_READINESS_REPORT.md) §7.2) | Core workflow audit §7 |
| SEC-25 | **Patient file hygiene:** letter PDFs are named `Letter_<id>_<Patient_Full_Name>.pdf` (also in `CaseDocument.file_name`). No code path deletes a patient file (document, letter, attachment and patient deletes, soft delete, avatar replacement all leave it). One letter PDF is shared by two rows. Editing a letter does not regenerate its PDF, and `replicate` returns 500 | Medium | Reproduced (scratch, storage spy: 20 saves, 0 deletes) | Open (R-26b, R-26c) | Cloudinary investigation CF-12, CF-20 to CF-23 |
| SEC-30 | **`daily_stats` reads any clinic.** `GET /api/appointments/daily_stats/?clinic_branch=<id>` returns that clinic's practitioner ids, available and occupied minutes and client counts, for any id and any date range | Medium (another customer's business data; no patient identifiers seen) | Reproduced (scratch) | **Fixed in the working tree by S2 (2026-12-08), tested locally:** the branch must be one of the caller's customer's clinics (inactive ones included); another customer's id and an unknown id both get 404 with no data; reversed ranges and ranges over 62 days get 400. Branch rules inside a customer (B-5) are unchanged (SEC-28 / S3). **Not committed, deployed or production-verified** ([audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)). Superseded (2026-12-08): "Open. Fix R-30 (Proposed)" | Core workflow audit §7, §14.13 |
| SEC-32 | **Practitioner schedules and appointment-reminder records are unscoped for Owners.** `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` return every clinic's rows when `user.is_owner` (same pattern as SEC-23; already listed in FEATURES, Roles known issues) | Medium | Verified (code); reproduced 2026-12-08 (scratch, synthetic) | **Fixed in the working tree by S2 (2026-12-08), tested locally:** Owners get their own customer's rows only (inactive branches included); other roles keep their own-clinic rule; rows whose location or patient belongs to another customer reach nobody; detail on a foreign id is 404; the id filters answer a foreign id like an unknown one. **Not committed, deployed or production-verified** ([audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)). Superseded (2026-12-08): "Open. Fix R-30 (Proposed)" | Core workflow audit §7, §14.13 |
| SEC-05 | Logout blacklists any refresh token it is sent (one Owner ended another's session); logout needs a valid access token | Medium | Reproduced | Open (B2) | Plan B3, B4 |
| SEC-06 | Access tokens work up to 10 h after logout; no sign-out-everywhere; the app's sign-out never calls the server (refresh token valid 7 days) | Medium | Reproduced / Verified | Open (B5; B4 needs a migration) | Plan B5, B6 |
| SEC-07 | Print endpoints still accept `?token=` (kept for cached old frontends) | Medium | Verified (code: `QueryParamJWTAuthentication`) | Open (Release 2, not started) | [Remediation plan](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md) |
| SEC-08 | No Content Security Policy or other security headers for the web app itself (`vercel.json` has only a rewrite). Tokens are in `localStorage`, so any XSS can read them | Medium | Code review | Open; not in any plan until now | New (this review) |
| SEC-09 | Browser dependencies with XSS or prototype-pollution advisories (DOMPurify, `prosemirror-view` paste handling, `react-router`); 57 `npm audit` findings remain after an axios upgrade | Medium (reachability not assessed) | Verified (`npm audit`, scratch copy) | Open; not triaged | Plan 11 |
| SEC-10 | B1 deployed without confirming READ COMMITTED: under REPEATABLE READ the losing refresh returns 500 instead of 401 | Medium until confirmed | Reproduced (scratch, REPEATABLE READ) | **Requires production confirmation** | Plan 8.2, 8.3 Task B |
| SEC-11 | Cross-tab session lifecycle: a new tab from a bookmark wipes the session (F4); an idle tab's own 10 h limit signs out every tab (F5); an ended tab keeps sending unauthenticated requests (F6); store updates write stale tokens back (F7) | Medium | Reproduced | Open (A2, A4 second part, A5). **F4 partly fixed in the working tree 2026-12-25 (client concern 7, not deployed):** a public page never wipes the session; an app page opened in a new tab still does and now tells the other tabs. F5 to F7 are open. ~~Open (A2, A4, A5)~~ Superseded (2026-12-25) | Plan F4–F7 |
| SEC-12 | Booking overlap check and stock adjustment are not protected against concurrent requests (double booking, lost stock update) | Medium (integrity) | Code review | Open | Audit F-22, F-23 |
| SEC-13 | Public endpoints: 38 `AllowAny` uses in 5 modules (public booking and rebooking, AI chat, gateway, account flows) | Unknown | Not assessed | Review needed | New (this review) |
| SEC-14 | File uploads: size and type checks found in case documents (5 MB, type list), outcomes and support attachments. `Attachment` uploads have none (see SEC-24); other upload paths not reviewed | Unknown | Partly code review | Review needed | New (this review) |
| SEC-15 | axios 1.13.3: 35 advisories; none exploitable as used today | Low | Verified | Open (D: pin 1.21.1) | Plan L1 |
| SEC-31 | A malformed date on the Diary list (`/api/appointments/?start_date=not-a-date`) returns a 500 error instead of 400 | Low | Reproduced (scratch) | **Fixed in the working tree by S2 (2026-12-08), tested locally:** malformed, impossible and reversed dates get 400 with a short message on the appointment, portal-booking, block and calendar-note lists; valid day, week and month ranges are unchanged. **Not committed, deployed or production-verified** ([audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)). Superseded (2026-12-08): "Open. Fix R-30 (Proposed)" | Core workflow audit §7, §14.13 |
| SEC-16 | No `SECURE_HSTS_SECONDS` in Django; HTTPS redirect, secure cookies, `nosniff` and `X-Frame-Options: DENY` are set when `DEBUG` is off. Render or Vercel may add HSTS at the edge | Low | Code review; edge headers Require production confirmation | Open | New (this review) |
| SEC-17 | Production CORS still allows `localhost`, `127.0.0.1` and private-LAN origins (not gated by `DEBUG`). Impact limited because API auth uses a header, not cookies | Low | Code review | Open | New (this review) |
| SEC-18 | Leftover browser data: previous clinic's user list in module memory (F8); deprecated case keys in `localStorage` never cleared (F9) | Low | Verified (code) | Open (A5, C) | Plan F8, F9 |
| SEC-19 | Expired tokens never flushed; outstanding-token rows store full token strings | Low | Verified | Open (B6) | Plan B8, audit F-21 |
| SEC-20 | Staff emails partly visible (masked) in account and audit log lines | Low | Verified | Owner decision pending | Log privacy assessment §6 |
| SEC-21 | Django admin served at `/admin/`; the app's login lockout does not cover it | Low | Code review | Open | New (this review) |
| SEC-36 | **A deactivated user's notifications socket stays open.** Deactivation closes the calendar and occupancy sockets (S3-F, code 4001), but the notifications and presence sockets stay connected until the browser disconnects. New notifications addressed to that user can still be pushed there. The HTTP API and new socket connections refuse the user | Low (the user's own notifications only) | Reproduced (scratch, Redis layer, 2026-12-09) | **Fixed in the working tree (2026-12-09, Owner-approved), tested locally, not committed or deployed:** the notification, chat and presence sockets join the `live_access_<user>` control group and close with 4001 on deactivation or deletion, on every worker; a 60-second re-check covers changes that bypass signals; reconnecting is refused. Superseded (2026-12-09): "Open (Proposed)" | [P2 readiness report](P2_PRODUCTION_READINESS_REPORT.md) §3, §8 |
| SEC-37 | **Practitioner and clinic service endpoints are open to every signed-in user, and an Owner lists every clinic's practitioners.** `PractitionerViewSet` (`/api/practitioners/`) and `ServiceViewSet` (`/api/clinic-services/`) have only `IsAuthenticated`, so any signed-in user of a clinic, front desk included, can create, change or delete the clinic's services and create, change or archive practitioners (archiving cancels their future appointments). The permission groups limit what the screens show, but these endpoints do not check them (the SEC-29 pattern). `PractitionerViewSet.get_queryset` also returns **every clinic's** practitioners when `user.is_owner` (the SEC-23 pattern; Owner accounts can be self-registered). The services list is scoped to the user's own clinic | Medium (role enforcement; cross-clinic read for Owners) | Code review (read while working client concern 6, 2026-12-25; present at the last commit; not exercised) | Open. **Not changed by client concern 6**, which only made both endpoints refuse a discipline the clinic does not have (a practitioner is checked against its own clinic's list). Needs an Owner decision on roles before it is closed. **Not changed by the clinic-services fix of 2026-12-29** either: the services list is now one unpaginated answer, cached only when unfiltered, and a removed service's name can be reused, but writes still need only a sign-in | New (2026-12-25) |
| SEC-38 | **The staff form logs the whole staff payload to the browser console.** `StaffService.createStaff` and `updateStaff` (7 `console.log` calls) and `CreateStaffAccountModal` (3) print the request and response, which now include date of birth and address (client concerns 1 and 5) and the staff member's contact details. Only someone using that browser can read the console | Low (privacy hygiene; staff data, not patient data) | Code review (present at the last commit; unchanged by this work) | Open; not changed. Remove the calls, or guard them with `import.meta.env.DEV`, in a small frontend change | New (2026-12-25) |
| SEC-39 | **The online-booking email and date-of-birth step has no attempt limit and shows part of a client's details.** `POST /api/public/portal/{token}/check-email/` is open to anyone with a clinic's booking link. For a client it identifies, it answers with their initials and the last four digits of their phone number, and nothing limits the number of attempts, so a script can test emails and birth dates. Found in client concern 8.C (2026-12-26). | Medium (a guesser learns initials and four phone digits of one clinic's clients; the booking reply no longer returns more) | Reproduced (scratch, 2026-12-26: the check answers for any email and birth date) | **Partly fixed in the working tree (2026-12-26), tested locally, not committed or deployed:** the booking reply no longer returns the internal client number or, for a returning client, the full last name and phone. **Still open:** the attempt limit and the masked details at the check; Proposed with the other public endpoints (O-19, F-46, SEC-13). | [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) §8.C, [online-booking-existing-clients.md](features/online-booking-existing-clients.md) §8 |
| SEC-40 | **A public booking whose confirmation fails still tells the patient it is confirmed.** `PublicPortalBookView` saves the booking as CONFIRMED, then creates the client and the Diary appointment in a `try` whose `except Exception` only logs the error; the view then answers HTTP 201 with the reference number. If the second step fails for any reason, the patient sees "Booking Confirmed!" and nothing is in the Diary, while the clinic sees a confirmed online booking with no appointment and a "New Portal Booking" notification. Found in client concern 8.C (2026-12-26); older than 8.C. | Medium (a patient could turn up for an appointment that does not exist; a failure is rare, but nobody is told) | Reproduced (scratch probe, 2026-12-26: a simulated failure in the confirmation step returned 201, status CONFIRMED, no appointment) | **Proposed, not changed** (Owner to decide): on a failure, delete or mark the booking and answer with an error that asks the patient to contact the clinic, and alert staff; add a test. | [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) §8.C, [online-booking-existing-clients.md](features/online-booking-existing-clients.md) §8 |
| SEC-41 | **Any signed-in user can create a payment through the ordinary payments API.** `PaymentViewSet` and `InvoiceViewSet` (`apps/billing/views.py`) use `permission_classes = [IsAuthenticated]`, so the caller needs only to be signed in: no `invoices` permission is checked. The serializer checks that the invoice belongs to the caller's clinic group, so another customer's invoice is safe, but within one clinic group a Practitioner or any other role can post a payment to an invoice. The package screens added in 8.E check the `invoices` permission and make refunds and write-offs Owner only, and edit and delete of a refund or of package money are now guarded, but create on the ordinary route is not. Found in client concern 8.E (2026-12-27); older than 8.E. | Medium (money; needs a signed-in account in the same clinic group; every payment is recorded with who made it) | Reproduced (scratch probe, 2026-12-27: a Practitioner posted a payment to `/api/payments/` and got HTTP 201) | **Narrowed (2026-12-28, 8.G): closed for a package's invoice, still open for ordinary invoices.** For a package's invoice, its lines and its payments, the ordinary routes now refuse every change with HTTP 403 for everyone (the Owner included) and hide them from a person without `invoices: edit` (Implemented locally, tested, not committed or deployed; see SEC-42). **Proposed, not changed for ordinary invoices** (Superseded 2026-12-28: this row said "belongs with the client's role table, 8.G"; the Owner decided that 8.G covers a package's invoice only, so ordinary invoices need a separate billing-permissions release): require `invoices` edit for create, update and delete (and `invoices` view to read) on `PaymentViewSet`, `InvoiceViewSet` and `InvoiceItemViewSet`, with tests for each role. Risk to plan for: a Practitioner has `invoices: view` by default, so a Practitioner who creates invoices today would be stopped. | [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) §8.E, §8.G |
| SEC-42 | **A Practitioner can still read a package's invoice and payments outside the package screens.** The package screens now leave prices, invoice figures and payment entries out of what a clinician receives (8.F), but `InvoiceViewSet` and `PaymentViewSet` (`apps/billing/views.py`) use `permission_classes = [IsAuthenticated]` and their `get_queryset` filters only by the caller's clinic group, with no role check. Any signed-in user in the clinic group can therefore list and open every invoice and payment, a package's included, at `/api/invoices/` and `/api/payments/`; by default a Practitioner also has `invoices: view`, so the Invoices screens are open to them. Same cause as SEC-41 (that row is about creating, this one about reading). Found in client concern 8.F (2026-12-27); older than 8.F. | Medium (billing detail of patients in the same clinic group; needs a signed-in account) | Code-inspected (2026-12-27: both viewsets and their `get_queryset`; reading was not probed with a request). Superseded (2026-12-28): fixed and tested for package invoices (`test_package_invoice_guard.py`, 18 tests, and a scratch browser run in which a Practitioner's invoices page listed only the ordinary invoice and the outstanding total left the package invoice out). | **Closed for package invoices (Implemented locally 2026-12-28, 8.G; not committed or deployed).** A package's invoice, its lines and its payments are left out of `/api/invoices/`, `/api/invoice-items/` and `/api/payments/` (HTTP 404 on a direct address), and out of the invoice statistics and the outstanding list, for a person without `invoices: edit`; every change to them from those routes answers HTTP 403 for everyone. Superseded (2026-12-28): "**Proposed, not changed** (belongs with the client's role table, 8.G, and SEC-41)". **Still open:** ordinary invoices stay readable by anyone signed in within the clinic group (SEC-41 family, a separate billing-permissions release), and the Reports module's totals still add up package payments (no package is named there). | [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) §8.F, §8.G |
| — | Clinic scoping (for the endpoints the authentication work exercised; not attachments, reports or legacy notes for Owners, see SEC-23; not archived clinical notes before R-29, see SEC-26; not writes through appointments, blocks, calendar notes, patients and patient cases, see SEC-27; not branch scope for cases, invoices, arrivals, daily statistics and the Dashboard, see SEC-28), deactivation, Release 1 print controls, WebSocket URL tokens refused in production. Cross-family **reads** of appointments, patients, cases, invoices, notes, blocks, calendar notes, practitioners, users and the uninvoiced report held in the core workflow audit (12 checks, 2026-12-07) | Informational | Reproduced / Verified | Holding | Plan 5; core workflow audit §7 |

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
- **Core workflow audit** (measured 2026-12-07, written 2026-12-08; read-only, Proposed): [CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md).
  - Covers sign-in, Dashboard, Diary and Clients, at realistic synthetic volume: a 3-clinic family, 288 appointments in a week, 900 patients.
  - Method: an in-process API matrix for 4 roles; a 22-step browser run for the Owner and the Practitioner, with server query counts matched to each step; 34 security checks; 18 read-only, unauthenticated production requests.
  - Adds F-48 to F-55 and SEC-27 to SEC-32. Scratch database dropped afterwards.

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

**Update (2026-12-08, [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md); measured locally on synthetic data):**
- **F-02 and F-24 at realistic volume (Reproduced):**
  - an Owner's week of 288 appointments returns the latest 100;
  - after the browser's branch filter, a branch shows 32–34 of its 96 appointments, and Monday to Wednesday look empty;
  - a month returns 100 of 1,130;
  - a patient's history stops at 100 (155 existed).
- **New, Diary blocks and notes:**
  - block events stop at 20, use the whole-family list and are never refetched on a branch change (F-48, Critical for completeness);
  - calendar notes stop at 20 (F-49).
  - Staff bookings over a block are allowed by design, so a block that is not drawn makes blocked time look free.
- **Costs measured:**
  - one week request: 209 queries, 157 KB (F-12);
  - opening the Diary as Owner: 16 requests, 732 queries;
  - `/api/appointments/` was 69% of the Owner session's 6,243 queries;
  - arrivals: 149 queries every 30 s (F-35).
- **Other new findings:**
  - duplicate and superseded Diary fetches: 20 of 69 Diary requests (F-50);
  - profile tabs refetch everything (F-51);
  - three sequential calls on session restore (F-52);
  - a 350 ms first-load delay and UTC dates on the clinician card (F-53);
  - the staff list loaded at Diary open (F-54);
  - Dashboard occupancy covers one clinic (F-55, code review).
- **Production, read-only and unauthenticated (2026-12-07):**
  - hashed JavaScript files are served with `cache-control: public, max-age=0, must-revalidate` (F-38 Verified);
  - API and web responses are `br`-compressed (F-39 answered for an unauthenticated response; authenticated JSON not checked);
  - CORS preflights carry `access-control-max-age: 86400`;
  - an API round trip from the owner's machine is about 0.15–0.24 s after the connection is set up.
- **Order:** completeness (R-05) ships together with the serializer fix (R-09), because complete month views cost about 4 × 200 queries before it (Estimate).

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
- API `content-encoding` for authenticated JSON (F-39). Superseded (2026-12-08): "asset `cache-control` and API `content-encoding` (F-38, F-39)". Asset caching is now measured (F-38 Verified), and an unauthenticated API response is `br`-compressed (core workflow audit §9.5);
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
  - ~~opening Malasakit from a bookmark while another tab is open (F4);~~ Superseded (2026-12-25, working tree, not deployed): a public page (user manual, video guides, landing, booking) no longer signs anyone out. An app page opened in a new tab still ends the session, and the other tabs now show a one-button dialog that says so;
  - an idle tab's 10 h limit (F5);
  - tabs open from before the 2026-12-06 deployment, once at their first expiry (Suspected).
- **A password change does not sign out other devices (SEC-03).** Interim: deactivate and reactivate the account.
- **Live unread-message badges do not update** until the page is reloaded (F-07).
- **Client concerns, 2026-12-23** ([notes](CLIENT_CONCERNS_2026-12-23.md)): eight reports from a client clinic. Item 1 (staff title and gender not saving) is fixed in the working tree and tested, not yet deployed. Item 5 (staff date of birth, with middle name, nickname and address, lost for the same reason) is also fixed in the working tree and tested, not yet deployed; both need migrations `accounts.0028` and `0029` and the backend deployed first. Item 5 was re-verified and tightened on 2026-12-25: the client's four steps pass in a browser as an Owner and as a Branch Manager, and a wrong date (a two-digit year typed as `12/12/90` reaches the form as the year 0090, or a year before 1900) is now explained beside the field instead of failing with "Request failed with status code 400" (frontend only, 19 new frontend tests, 4 new backend tests; no migration). Item 2 (consent form setup: Not configured / Enabled / Disabled states, PDF upload stored in the database, Set up now / Set up later, and a stored-script risk in the consent header fixed) is also fixed in the working tree and tested (40 clinics tests, 161 patients tests, three scratch browser runs), not yet deployed; it needs `clinics.0024` and `patients.0044` migrated before the frontend. Item 3 (profile photo: an always-visible camera button that saves at once, an upload / remove dialog, a square crop to 1080 × 1080, and server checks that did not exist before: type, size, re-encode, metadata removed, save before delete, and no second way in through the staff edit endpoint) is also fixed in the working tree and tested (42 new backend tests, 32 new frontend tests, three scratch browser runs), not yet deployed; it has no migration, and the production file store (Cloudinary) has not been exercised, so a test-account upload is the first production check. Item 4 (wrong staff discipline: the staff form no longer sends a hidden Occupational Therapy default, the server no longer substitutes one when it reads, creates or updates, only practitioners have a discipline, a new practitioner must choose one, and a saved custom discipline now shows on every computer) is also fixed in the working tree and tested (40 new backend tests, 17 new frontend tests; browser checks 11 of 28 passing before the fix, 28 of 28 after, plus 15 of 15 on other paths and 6 of 6 on the new-discipline box; all 15 backend apps with tests pass on the final code, 1,332 tests), not yet deployed; it needs `clinics.0025` (it runs no SQL) and the backend deployed first. The Owner can run `python manage.py repair_staff_discipline` (report only) before or after release to count practitioners saved as Occupational Therapy, whose real choice cannot be told from the old default, so they are not reset automatically. Item 6 (custom disciplines and specialties: a clinic's own disciplines are now kept on the server, one list per clinic shared by its branches, created in the staff form or in the new Manage → Clinical → Disciplines page by an Owner or Branch Manager, and usable in Clinic Services, the Diary, online booking and letters; plus an optional Specialty field on the practitioner) is also fixed in the working tree and tested (70 and 25 new backend tests, 23 new frontend tests, four scratch browser runs of 88 checks; all 15 backend apps with tests pass on the final code, 1,431 tests), not yet deployed. It needs `clinics.0026`, `clinics.0027` and `clinic_services.0005` migrated before the frontend, and afterwards the Owner should rename the recovered disciplines (they show in title case, such as "Mri Technician"). A new service must now have a discipline when created through the API, which changed the input of two existing `apps.patients` tests. Found on the way and recorded, not changed: SEC-37 and SEC-38 in section 5. Item 7 (a public page, such as the user manual or the video guides, signed out a user who was signed in on another tab; the F4 cause above, reproduced in a browser) is also fixed in the working tree and tested, not yet deployed. A tab that opens a public page now shows it as a visitor and leaves the shared sign-in alone. An app page opened in a new tab still ends the session, as the Owner decided, and the other tabs now show a dialog with one button, "Okay, sign out". Closing the whole browser still signs out. It is frontend only, with no migration and no backend change, so it can go out with the frontend release (43 new frontend tests, 178 in all; 22 of 22 deliberate breakages caught; 42 of 42 scratch browser checks, including the client's steps). It is part 1 of task A4. Not built: asking the other tabs before a browser-restart wipe, and a shared inactivity limit (F5). Known limits: the SEC-01 account switch, an ordinary Sign out in one tab not reaching the others, and tabs that were already open before the deployment, which keep the old behaviour until they are reloaded. Item 8 (private session packages) is split into parts A to G and done one at a time. **Part 8.A** (clinic-defined packages) is fixed in the working tree and tested, not yet deployed: a new Manage → Clinical → Clinic Packages page where an Owner or Branch Manager defines the clinic's standard packages (services with sessions for each, one price of its own, an optional validity period, turned off instead of deleted); Add Private Package Session now starts from a clinic package and copies it onto the client, so changing a clinic package never alters packages already given; a custom (one-off) package is now Owner and Branch Manager only; and an appointment after a package's last day cannot be assigned. The list is staff-only and never appears in online booking. It needs `patients.0045` (additive) migrated, with the earlier undeployed migrations, before the frontend (61 new backend tests and a full regression of 1,493 tests, all OK; 31 new frontend tests, 209 in all; 13 of 13 deliberate breakages caught; scratch browser runs of 52 of 52 and 7 of 7 checks). Known limits: with default permissions a Branch Manager has View on Manage → Clinical, so only the Owner can use the screen until Edit is granted; Practitioners can still read clinic package prices (part 8.G); a session is still used when an appointment is assigned, not when it is Completed (part 8.D) [Superseded (2026-12-26): built in 8.D, see below]. **Part 8.B** (assigning packages to the patient) is also fixed in the working tree and tested, not yet deployed. Five of the client's six points already held in the code (a package belongs to the patient and no case; the same package can be bought twice with separate invoices and balances; sessions carry over between cases; closing or discharging a case leaves the package; only the included services can be used) and are now proven by 43 new backend tests. The sixth, recording which appointment and clinical case each used session relates to, is built: a **View sessions** window on each package, a read-only `used-sessions` API, and history lines that name the appointment and the case as they were. Three small gaps are fixed: a new Case is no longer named after the package, two purchases of the same package can be told apart in the appointment's package list, and expired packages are no longer offered there. It has **no migration** and can go out with the other undeployed package work (backend first, then the frontend) (43 new backend tests and a full regression of 1,536 tests, all OK; 34 new frontend tests, 243 in all; 20 of 20 deliberate breakages caught; scratch browser runs of 37 of 37, 6 of 6 and 8 of 8 checks). Known limits: a session is still used when an appointment is added to the package, not when it is Completed (part 8.D) [Superseded (2026-12-26): built in 8.D; the window still lists scheduled appointments, now with a Booked badge]; practitioners can read the new sessions list (part 8.G); payment history is only on each purchase's invoice. Superseded (2026-12-26): "Part 8.C needs no change (no patient sign-in, owner decision)." **Part 8.C is implemented locally (2026-12-26, working tree; not committed or deployed):** no patient sign-in and the matching rule unchanged (Owner decisions). A returning client (email and date of birth) is booked on their own profile through one shared lookup; two different people on one email fall back to the full form; an archived client is refused with the clinic's contact details (O-4) and nothing is created; a partial match still creates a profile and now shows staff an information-only "Possible duplicate client" banner on every client tab and on the appointment; the public booking reply no longer returns the internal client number or, for a returning client, the full last name and phone. It has **one additive migration** (`patients.0046`) and goes out backend first, then the frontend (44 new backend tests and a full backend regression of 1,580 tests, all OK; 7 new frontend tests, 250 in all; 24 of 24 deliberate breakages caught after two weak tests were strengthened; a scratch browser run of 40 checks). Recorded, not fixed: SEC-39 and SEC-40 (new rows), every online booking being saved as "Initial", and name variants (accents, double spaces) not matching. **Part 8.D (automatic session tracking) is implemented locally (2026-12-26, working tree; not committed or deployed).** A package session is now held (shown as Booked) when an appointment is added to the package and used when the appointment is marked Completed. Booking, confirming, checking in, starting, rescheduling and cancelling deduct nothing; a clinic setting (Manage → Clinical → Clinic Packages → Session rules) decides whether a no-show uses the session (the default, as before) or gives it back; a reversed completion returns the session (on the screens: Remove from package); a session cannot be held twice or push a balance below zero; and the history records each use, return and release (Session Used, Session Restored, Session Released). In Malasakit an appointment is marked Completed when a clinical note is saved for it (any save, a draft included), and no screen has an Undo Completed control; both are decisions for the Owner. It has **one additive migration** (`patients.0047`) and goes out backend first, then `migrate`, then the frontend. The read-only `python manage.py report_package_sessions` shows beforehand how many sessions are held, completed and overdue, and no package's "remaining" number changes at go-live (70 new backend tests and a full backend regression of 1,680 tests, all OK, on a tree that also held item 9; 34 new frontend tests, 303 in all; 14 of 15 deliberate breakages caught, the 15th changing nothing visible; a scratch browser run of 57 of 57 checks). Not tested: browsers other than Chrome, phones, production, the Branch Manager and Practitioner roles in a browser, and completing an appointment by saving a note in a browser. Recorded, not fixed: no screen deletes an appointment, and the API delete's docstring wrongly says "soft-deleting". **Item 9 (several Branch Managers per clinic, one Branch Manager over several clinics; a ninth report, added 2026-12-26)** is implemented in the working tree and tested, not yet deployed. A clinic can now have any number of Branch Managers and a manager any number of clinics, all with the one Branch Manager role: the unique index `one_branch_manager_per_clinic` is dropped (`accounts.0030`, no rows change, depends on `0028` and `0029`), the server check is replaced by a check that every assigned clinic belongs to the Owner's own clinic group, and the staff form and the Permissions panel no longer lock a clinic that has a manager (they show "Also managed by …"; the staff form gained Select all branches). Only the Owner assigns clinics, as before. It goes out backend first, then `migrate`, then the frontend (21 new or replaced tests in `test_branch_manager_rules`, which has 38, and 20 new scope tests; 346 in `apps.accounts` and 1,680 across the 15 apps that have tests, all OK; 19 new frontend tests, 303 in all; two deliberate breakages caught; 77 of 77 scratch browser checks). **Known limit: invoices, payments, patient cases, reports and the Dashboard are not limited to a manager's clinics (SEC-28, R-31, open).** **Item 10 (duplicate a clinical note template or a letter template; from a second PDF, "Feedback 10 & 11", added 2026-12-26)** is implemented in the working tree and tested, not yet deployed, with **no migration**. A Duplicate option on every note template card and every letter template row saves a copy at once, in the same discipline, named "<name> Copy N" (the lowest unused number; a copy of a copy continues the series). Everything is copied and the original is never written to. The server picks the number and retries if two people copy at the same moment. A name already in use is now refused with a readable 400 (a letter template used to answer 500). It goes out backend first, then the frontend (66 new backend tests; `apps.clinical_templates` 129, `apps.letters` 86 with 1 expected failure, and `apps.common` 35, all OK, and the other apps were not re-run because nothing else imports the new module; 15 new frontend tests, 318 in all; 22 of 22 deliberate breakages caught; 62 of 62 scratch browser checks). Duplicate is the only template call that checks `manage_clinical` on the server (Owner and Practitioner by default); create and update still do not (SEC-29, R-32, open). Not tested: browsers other than Chrome, phones, a note template with a body chart or an outcome-measure field, and writing a note or a letter from a copy. **Item 11 of that PDF (an "Other (please specify)" choice with its own text box on Multiple Choice, Check Boxes and Dropdown fields; 2026-12-27)** is implemented in the working tree and tested, not yet deployed, with **no migration**. A builder tick box turns on a last choice, "Other (please specify)", on those three field types only; picking it in a note opens a text box, and the pick and its text are one saved value (`__other__:<text>`), so autosave, copy-forward, history, print and email carry it. The server's printed note now shows each chosen option's label instead of its saved code, which is visible on every printed note that has a choice field. It goes out backend first, then the frontend (20 new backend tests; `apps.clinical_templates` 149 and `apps.common` 35, all OK; 80 new frontend tests, 463 in all; 42 of 42 deliberate breakages caught; 113 of 113 scratch browser checks). The outcome-measure builder (scored choices) is not changed. Not tested: browsers other than Chrome, phones, printing to paper, and the screens that no menu reaches today. Superseded (2026-12-27): "Item 11 of that PDF (a conditional text field for "Other" options) is not started." **Item 8.E (billing and payment, 2026-12-27)** is implemented in the working tree and tested, not yet deployed (migration `patients.0048`, additive). A package now has a payment status (Unpaid, Partially paid, Paid, and No charge for a package with no price) apart from its package status (Pending, Active, Completed, Expired, Cancelled). Staff record full or part payments from the package through the existing payment code; the Owner can refund money (the invoice drops by the same amount unless the Owner keeps the price) and lower what is owed, each with a reason; every step is in Edit History. A clinic chooses whether an unpaid package may be used (Any time, the default; After a first payment; Only when fully paid), checked only when an appointment is added to a package and never when one is booked, completed or has its note saved. It goes out backend first, then `migrate`, then the frontend. Tested on scratch data only: 122 new backend tests (the whole patients app, 502, and the billing app, 95, pass), 65 new frontend tests (463 in all), all 31 backend and 25 frontend deliberate breaks caught (the first backend run missed two, so eight tests were added), and 114 of 114 browser checks. Not tested: browsers other than Chrome, phones, production. **Known limits:** cancelling a package does not cancel its invoice; any signed-in user can still create a payment through the ordinary payments API (SEC-41, open, with the role table in 8.G); price and payment figures still go to Practitioners (8.G) [Superseded (2026-12-27): 8.F removed them from the package screens; the general invoices and payments API still allows reading them, SEC-42]. **Part 8.F (patient package dashboard, 2026-12-27)** is implemented in the working tree and tested, not yet deployed, with **no migration**. One dashboard window per package, opened from the package name or a Dashboard button, shows its name and purchase date, its services with allocated, completed, booked and remaining sessions per service, its status and expiry, its payment status and amount owed, the appointments that used it (grouped by clinical case) and its history of session use, reversal, payment, refund and adjustment; it replaces the View sessions and Edit History buttons. For a clinician the server now leaves the money out of the reply: the test is the existing `invoices` edit permission, so the Owner, Branch Manager, Front Desk and Finance see it and a Practitioner and a read-only user do not. No price, invoice figure, payment status, amount owed or refunded, or payment entry reaches their browser, the payments window answers 403, a changed price is refused, and the clinic package drop-down and the Add window show no price; a package the clinic's rule holds back still reads Pending, with the reason and no amount. It goes out backend first, then the frontend (48 new backend tests; the whole patients app, 550, and the billing app, 95, pass; 499 frontend tests, 35 of them in the new dashboard test file; deliberate breaks on scratch copies: all 10 frontend breaks caught, and the backend tests caught 15 of 17 the first time, the two misses being tests that read their expectations from the constants they checked, so the lists were written out in the tests and both are now caught, the other 15 not re-run; 93 of 93 scratch browser checks as front desk, Owner, Practitioner and a read-only user). Not tested: browsers other than Chrome, a real phone, production, and the Branch Manager and Finance roles in a browser. Recorded, not fixed: SEC-42 (new row in section 5), a Practitioner can still add a package from a clinic package, edit its notes and add appointments to it (8.G), the clinic packages list still carries prices to anyone signed in, and manual screenshots 17.2 and 17.6 need re-capturing. [Superseded (2026-12-28): the SEC-42, Practitioner and clinic-package-price items were closed in 8.G, below; SEC-41 stays open for ordinary invoices.] **Part 8.G (permissions and audit history, 2026-12-28)** is implemented in the working tree and tested, not yet deployed, with **one state-only migration** (`patients.0049`, it adds a history label and runs no SQL). The client's role table is now enforced on the server, field by field, and the screens follow it. Front Desk may add a package to a client, add or remove its appointments, record payments and edit the notes; a Branch Manager may also rename a package and cancel, complete or reopen it; **only the Owner** may change the price, refund, lower what is owed and use the new **Adjust sessions** (a required reason, never below the sessions already completed or booked, one history entry with who, when and why). A Practitioner can only view a package: no Add, Edit, Adjust, price or payment (a clinical note they save still completes the visit and uses its session, as the system's own step). A package's invoice, lines and payments are hidden from a person who may not see the money and can be changed only from the package screens, so each change reaches the package history (this closes SEC-42 for package invoices; the Owner can no longer edit or delete a package payment, a mistake is corrected with a refund). A clinic package's price is no longer sent to a person who may not see the money. Every package event is recorded with the responsible person and the time, and each of the client's 14 testing requirements maps to tests. It goes out backend first (run `migrate`), then the frontend. Verified on scratch data only: 116 new backend tests (the whole patients app, 671, and the billing app, 95, pass), 48 new frontend tests (547 in all), all 61 deliberate breaks caught (the first run missed two, so four service-level tests were added) and 8 of 8 breaks to the Invoices screens' source guards, and 102 of 102 browser checks; reading the final screenshots found an **Edit Invoice** button still shown on a package's invoice, which was removed and is now held by tests. Not tested: browsers other than Chrome, a real phone, production, the Finance role and a changed permission group in a browser, an older cached frontend in a browser, two backend workers. Recorded, not fixed: SEC-41 for ordinary invoices (a separate billing-permissions release), the Reports totals still include package payments, a Branch Manager's default for Manage → Clinical is View, the manual's screenshots of the Edit package window and the Invoices screens need re-capturing, and no video has been recorded (a script is in [the video guide](features/private-package-video-guide.md)). **Open and Proposed:** nothing is left to build in item 8 apart from the client's own Phase 2 list; the Owner's confirmation of 8.A to 8.G is open. Superseded (2026-12-28): "part 8.G of item 8 (the rest of the client's role table and audit history)" was out of date after 8.G. Superseded (2026-12-27): "parts 8.F and 8.G of item 8 (the package dashboard, the client's role table and audit history)" was out of date after 8.F. Superseded (2026-12-27): "parts 8.E to 8.G of item 8 (payment and package statuses, the package dashboard, the client's role table and audit history)" was out of date after 8.E. Superseded (2026-12-26): "parts 8.D to 8.G of item 8 (used-on-Completed, payment and package statuses, the package dashboard, the client's role table and audit history)" was out of date after 8.D. Items 1 to 7 were confirmed working by the Owner on 2026-12-26; the confirmation of 8.A to 8.F waits until 8.A to 8.G are done. Superseded (2026-12-28): 8.A to 8.G are all done, so the confirmation of 8.A to 8.G now waits only for the Owner's manual check. Superseded (2026-12-27): "the confirmation of 8.A to 8.E waits until 8.A to 8.G are done" was out of date after 8.F.
- **Client concern 12: clinical note and letter editing permissions** ([notes](CLIENT_CONCERNS_2026-12-23.md) section 12, 2026-12-29): built in the working tree and tested, not committed or deployed; the Owner has not yet confirmed it. Needs migrations `accounts.0031`, `clinical_templates.0014`, `letters.0005` and `notifications.0012`. Only the author edits a note or letter: a draft at any time; a final record for the revision period (48 hours by default; the Owner or an authorised Branch Manager sets it, 0 to 720 hours); after that only through **Request editing access**, with a reason and an approval that opens that one record for its author for 24 hours. New: an "Editing approvals" permission (Branch Manager groups start with Edit), the Manage → Communications → Editing Requests page, versions for notes and letters, and the request and decision history. The Owner, Branch Managers and front desk can no longer edit another person's note, and autosave and letters now have the author checks they never had. Item 13 of the same PDF (audit labels and change highlighting) is Pending and not started. **On the first day** every note or letter finalised more than the revision period earlier is locked to its author until they request access. Four questions wait for the Owner. Found, not changed: a letter edited after its PDF was made keeps the first PDF (the rebuild call cannot work), `Letter.replicate` answers 500, and the note and letter lists run a query per record ([PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md) F-16). ([CHANGELOG](CHANGELOG.md) 2026-12-29, [ADR-026](ARCHITECTURE.md), [rules note](features/note-and-letter-editing-rules.md).)
- **Clinic services and new appointments** (reported by the Owner, 2026-12-29): fixed in the working tree and tested, not committed or deployed; needs migration `clinic_services.0006`. The new-appointment window said "No services configured … Setup → Clinic Services" (a menu that does not exist) whenever it had nothing to offer, most often because the practitioner the Diary set has a discipline with no services. It now says which case applies and how to fix it, and reads the list again each time it opens. Every service is listed (the list stopped at 20), a removed service's name can be reused (it gave HTTP 500), and editing no longer switches a service back on. Three points wait for the Owner ([CHANGELOG](CHANGELOG.md) 2026-12-29, [ADR-025](ARCHITECTURE.md)).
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

**R-05 Complete lists: calendar and clinical notes, then the 85 call sites** · Status: in progress (Diary part done locally 2026-12-09: P2-0 committed as `28a5aec`, P2a implemented and tested locally, not committed or deployed; clinical notes, profile history and the other call sites not started). Superseded (2026-12-09): "P2-0 implemented and tested locally, not committed, 2026-12-08; P2a not started". Superseded (2026-12-08): "not started" · Audit 2.1–2.3
- **Finding:** F-02 (data completeness), with F-24.
- **Root cause:** the frontend reads `results` only; the calendar asks for more than the server maximum; the branch filter runs in the browser after the cut.
- **Solution:**
  - Diary: send the branch (and practitioner) to the server and wait for the branch before the first fetch; follow `next` or use a documented calendar page size;
  - notes: load all, or paginate in the UI;
  - then classify the other call sites by realistic size.
- **Files:** `features/appointments/hooks/useAppointments.ts`, `features/clinical-template/clinical-templates.api.ts`, `config/pagination.py`, appointment view filters.
- **Dependencies:** none. Coordinate with R-09 (both touch the appointment list).
- **Update (2026-12-08):** planned in detail in the [P2 Diary optimization proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) (Proposed; waits for owner decisions Q1 to Q7).
  - **New prerequisite, P2-0:** following `next` under the current ordering repeated 5 and skipped 5 of 1,125 rows (Reproduced), so a unique tie-breaker (`-id`) must ship first.
  - **Diary blocks:** the proposal uses `/block-appointments/calendar/` *without* `clinic_branch`, because the branch filter would drop ALL and SELECTED blocks from other branches.
- **Update (2026-12-08): P2-0 implemented in the working tree and tested locally; not committed or deployed.**
  - **Change:** the appointment list orders by date, start time, then id (`StableOrderingFilter`, `backend/apps/common/ordering.py`). A supported `?ordering=` also ends with id.
  - **Tests:** 16 new tests OK; with the old ordering, 22 subtests fail. Regression suites OK: appointments 145, patients 161, accounts 183, common 35, billing 95, letters 54, clinical templates 95.
  - **Owner decisions recorded:** no All Branches Diary tab (Q1, D-10); 3,000 appointments per range (Q4).
  - **Next:** P2b, then P2a. Done locally 2026-12-09, see below.
- **Update (2026-12-09): P2a implemented in the working tree and tested locally; not committed or deployed.**
  - **Change:** the Diary reads `GET /api/appointments/calendar/` (one date-bounded response, branch and practitioner on the server, CANCELLED excluded, ceiling 3,000 with a visible notice), `GET /api/block-appointments/calendar/` without a branch (blocks stay family-wide) and `GET /api/calendar-notes/calendar/`. All three require both dates.
  - **Completeness (Measured (local)):** branch week 95 of 95; branch month 376 of 376; blocks 30 of 30; notes 24 of 24.
  - **Tests:** `apps.appointments.test_p2_calendar` (24 tests) OK; regression suites listed in the CHANGELOG entry "2026-12-09 — P2".
  - **Still open in R-05:** clinical notes, the client profile's appointment history (100 of 155) and the other call sites.
- **Tests:**
  - a patient with 25+ notes shows all of them;
  - a week with 150 appointments across 2 branches shows every one in the right branch;
  - Branch Manager limits are respected;
  - another clinic sees nothing.
- **Regression risks:** branch permissions (`validate_diary_branch`), portal bookings, ordering.
- **Acceptance:** as the tests.
- **Rollback:** revert.
- **Blocks:** load testing (R-17).
- **Update (2026-12-08, [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §5 and §11 P2a):**
  - Measured at realistic volume (Reproduced, synthetic data). Owner week: 100 of 288, with 32–34 of 96 per branch. Month: 100 of 1,130.
  - R-05 now also covers: Diary block events (20 of 30, F-48), which should use the unpaginated, branch-aware `/block-appointments/calendar/`; Diary calendar notes (20 of 24, F-49); and the profile's appointment history (100 of 155).
  - Add a stable order (date, start time, id) before following `next`.
  - Ship with R-09's serializer fix, or after it: a complete month for a busy branch costs about 4 pages × 200 queries without it (Estimate).
  - Never shorten the lists to save cost. Every booked slot and block in the visible range must load, or the screen must say the list is incomplete.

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

**R-29 Archived clinical notes scope** · Status: **implemented and tested on a scratch test database 2026-12-07.**
- Committed as `4d298c8`.
- `main` = `5a3b4ec` in both GitHub repositories (checked with `git ls-remote`, 2026-12-07).
- The Render deployment is not confirmed, and production verification has not been done: see the [verification checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md).

Superseded (2026-12-07): "not committed, not deployed"; earlier, "not started (Proposed)". Added 2026-12-07 ([performance audit](PERFORMANCE_AUDIT.md) §1.1)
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
- **Remaining:** confirm the Render deploy of `5a3b4ec`, then run the [production verification checklist](security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md). Superseded (2026-12-07): "owner review, commit and deployment".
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

**R-30 Cross-family write validation, plus `daily_stats`, date checks and two unscoped viewsets** · Status: **S1 (SEC-27) implemented and tested locally (2026-12-08); committed locally as `9a1afa0`, not pushed, deployed or production-verified. S5 (SEC-33) and S6 (SEC-35) implemented and tested locally (2026-12-08), not committed; their same-day hardening follow-up too (§14.9). **S7 (SEC-34) implemented and tested locally (2026-12-08, §14.12), not committed.** **S2 (SEC-30 to SEC-32) implemented and tested locally (2026-12-08, §14.13), not committed.** Superseded (2026-12-08): "S7 (SEC-34) and S2 (SEC-30 to SEC-32) Proposed, not started** ([core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §11 S1 and S2, §14.8). Superseded (2026-12-08): "Proposed … not approved, not started"
- **S1 as built (2026-12-08; details and results in the [audit, §11 S1 Outcome](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#s1-outcome-2026-12-08) and the CHANGELOG):**
  - scope: the caller's whole **customer** (`user_customer_clinics`: the main clinic and every branch, inactive ones included), not `user_clinic_family` (active branches only). Reason: an edit that re-sends an existing reference to a deactivated branch's practitioner, patient or user must not start failing; the tenant boundary is the main clinic. Superseded (2026-12-08): "with the caller's family (`user_clinic_family`)" in the solution below;
  - fields limited: appointment `clinic`, `patient`, `patient_case`, `practitioner`, `service`, `location`, `created_by`, `updated_by`, `cancelled_by` (list, `PUT`/`PATCH` and the `/edit/` action); block `clinic`, `practitioner`, `location`, users; calendar note `clinic`, `practitioner`; patient `clinic`, `home_branch`; case `patient`, `primary_practitioner`;
  - consistency: a case must belong to the appointment's patient on updates too (the create check already existed);
  - sweep, fixed in S1 because they are the same cross-customer writes: `create_recurring` (looked every id up unscoped) and patient merge (checked that both patients share a customer, not that it is the caller's);
  - sweep, **not** fixed (Code review, follow-up needing approval): `InvoiceSerializer` and the invoice-from-appointment serializer accept any `clinic`, `patient` and `appointment`; letters, case documents and template clinical notes were not reviewed in depth. **Update (2026-12-08):** reviewed and reproduced in the [pre-release review](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#14-r-30-pre-release-security-review-2026-12-08). The open ids are SEC-33 (billing), SEC-34 (letters) and SEC-35 (template notes); case documents hold. Superseded (2026-12-08): "Code review … not reviewed in depth";
- **Follow-up batches (2026-12-08, pre-release review §14.6).** **Update (2026-12-08):** S5 and S6 were approved, implemented and tested locally (not committed or deployed; [audit §14.8](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#148-s5-and-s6-outcome-2026-12-08)). S7 is not approved and not started. Superseded (2026-12-08): "Proposed … not approved, not started" for S5 and S6:
  - **S5, billing (SEC-33), P0:**
    - scope invoice `clinic`, `patient`, `appointment` and `patient_case`;
    - in invoice-from-appointment, check scope before the existing-invoice check;
    - scope payment and line-item `invoice`, and debt-entry `clinic` and `patient`;
    - scope `patient-outstanding`.
  - **S6, template clinical notes (SEC-35), P0:**
    - scope every related field;
    - require the case to belong to the patient;
    - move the appointment-case link out of validation, into create, inside a transaction.
  - **S7, letters (SEC-34), P1:** **Update (2026-12-08): implemented and tested locally, not committed ([audit §14.12](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1412-s7-letters-outcome-2026-12-08)).**
    - scope the letter's related fields;
    - make `generate` store the scoped case.
  - All three use S1's helpers. Owners keep their whole family; there is no migration, and no change to RBAC, branch rules (S3) or R-26.
- **S2 as built (2026-12-08; details in [audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)):** tested locally, not committed.
  - `daily_stats`: the branch must be one of the caller's customer's clinics (`user_customer_clinics`); otherwise 404, the same as an unknown id. Reversed ranges and ranges over 62 days get 400 (the Diary asks for at most 42 days).
  - Diary dates: one parser for the appointment, portal-booking, block and calendar-note lists; malformed, impossible or reversed dates get 400.
  - Schedules and reminders: Owners are limited to their customer, other roles keep their own clinic, and the id filters only accept the caller's customer's ids.
  - Not done, on purpose: the Diary branch restriction on `daily_stats` (B-5) is SEC-28 / S3.
- **Deployment blockers (2026-12-08):**
  - **For S1:** the owner runs the §14.1 count check on production. Non-zero D, P, C, B, N or U counts block the deploy until the privacy contact decides. S1 is committed locally as `9a1afa0`; then push it, deploy the backend, and re-check C-W1 to C-W8 with an owner-approved test customer.
  - **For S5 and S6:** commit them with their tests, then deploy the backend (no migration, no frontend change). As with S1, a row counted by §14.1's I1 to I8 or CN1 would fail an edit that re-sends its foreign reference. The frontend's invoice and note edits do not send `clinic` or `patient`, so ordinary edits keep working. Run the check first; any non-zero I or CN count goes to the privacy contact.
  - **For S7:** ship with S5 and S6 (backend only, no migration, no frontend change). A letter counted by §14.1's L1 to L3 can no longer be emailed or copied, and an edit that re-sends its foreign reference fails. Any non-zero L count goes to the privacy contact.
  - **For S2:** ship with the others (backend only, no migration, no frontend change). Nothing in the data blocks it: it only narrows reads and refuses bad dates.
  - **For calling R-30 complete:** S5, S6, S7 and S2 must ship. Any non-zero I, L or CN count needs the privacy contact's decision.
  - not changed: branch rules inside a family (SEC-28 / S3), feature permissions (SEC-29 / S4), R-27, R-29, R-26. Superseded (2026-12-08): "SEC-30 to SEC-32 (S2)" in this list; S2 is now built locally.
- **Findings:** SEC-27 (Critical), SEC-30, SEC-31, SEC-32; added 2026-12-08: SEC-33 (Critical), SEC-34 (High), SEC-35 (Critical).
- **Root cause:**
  - the writable related fields (`clinic`, `home_branch`, `patient`, `practitioner`, `patient_case`, `service`, the block's selected users) of the appointment, block, calendar-note, patient and patient-case serializers accept ids from any clinic family;
  - `daily_stats` trusts the clinic id and the date range;
  - list views pass raw date strings to the ORM;
  - `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` return every clinic's rows to Owners.
- **Solution:**
  - apply R-27's `limit_related_fields` with the caller's family (`user_clinic_family`) to those fields, plus consistency checks (the case belongs to the patient, and the patient is in the same family as the clinic);
  - time-boxed sweep of the other writable serializers on these workflows;
  - `daily_stats`: family and Diary-branch check, and a range of at most 62 days;
  - return 400 for a malformed date;
  - family scope for the two viewsets.
- **Before building:** a read-only, counts-only check of production for existing cross-family references (audit §7.5), run by the owner.
- **Files:**
  - `backend/apps/appointments/serializers.py`, `backend/apps/appointments/views.py`;
  - `backend/apps/patients/serializers.py`, `backend/apps/patients/views.py`;
  - `backend/apps/common/clinic_scope.py`.
- **Tests:**
  - sentinel tests across two families, for every endpoint and related field, for each role: 400, nothing saved, no email, no socket event;
  - within-family cross-branch writes still allowed for the Owner;
  - existing suites, one app per command.
- **Regression risks:** portal booking and rebooking, recurring bookings, imports, the Android app; existing cross-family rows.
- **Rollback:** revert (no migration).
- **Blocks:** R-09 and any change to `AppointmentSerializer`.

### P1

**R-31 Branch restriction consistency** · Status: **S3-A and S3-F implemented and tested locally (2026-12-08), not committed, deployed or production-verified. S3-0, S3-B to S3-E and S3-G not started.** Superseded (2026-12-08): "S3-A implemented … S3-0 and S3-B to S3-G not started". Superseded (2026-12-08): "Proposed (2026-12-08, [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §11 S3); needs owner decisions first".
- **Finding:** SEC-28.
- **Update (2026-12-08, S3-A):**
  - **Decisions:** the Owner approved D-1, D-2, D-3, D-4 and D-7 ([proposal §10](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md#10-decisions-owner)). D-5, D-6 and D-8 to D-13 are still open.
  - **Built:** S3-A (D-2): no one except the Owner may create a Diary record in, or move one into, a branch they may not edit. It covers appointments (including `edit`, recurring and bulk cancel), blocks, calendar notes and portal-booking status changes, plus client, practitioner and location checks. It also closes two unscoped lookups: `bulk_cancel` (any customer's appointments) and the legacy portal-booking update.
  - **Tests:** 27 new tests; the regression suites pass ([audit §14.14](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1414-s3-a-outcome-2026-12-08)).
  - **Next:** the Owner reviews and commits S3-A (it can ship with the R-30 batches). Then S3-0 and S3-B, after approval.
  - **Still open:** ~~realtime events reach the whole customer (B-11, S3-F)~~ (Superseded 2026-12-08: fixed locally by S3-F); the Diary feature permission is not checked on the server (SEC-29, S4).
- **Update (2026-12-08, S3-F):**
  - **Built:** Diary, occupancy and notification live updates now reach only users who may open the event's branch (the Diary read list; the notification list's rule for notifications). They follow access changes while the socket is open, and a deactivated user is disconnected.
  - **Tests:** 20 socket tests (16 plus 4 verification tests: role change, client subscription attempts, reconnects) and all regression suites passed locally. Not tested: Redis channel layer, browser, some emitters end to end. Production verification pending ([audit §14.15](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1415-s3-f-outcome-2026-12-08)).
  - **Visible effect:** until S3-E, a branch user's Dashboard shows other branches' practitioners without live updates.
  - **Still open:** communication-log updates are customer-wide in the list and the push; socket lifetime is not tied to token expiry.
  - **Next:** the Owner reviews and commits S3-A and S3-F, then pushes both repositories and deploys. Two browsers per role is the manual check after deploy.
- **Update (2026-12-08, patient cases: readiness audit, Proposed):** [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md). Analysis only; nothing implemented.
  - **Re-confirmed B-2** on scratch data: other branches' cases can be read, edited, archived, created on, and moved onto.
  - **Added:**
    - B-14: patient create and transfer accept any branch of the customer;
    - B-15: inactive branches are handled inconsistently;
    - decisions D-14 to D-17;
    - naming question N-1 (the brief's "S3-B" is the cases part of S3-C in the S3 proposal).
  - **Production counts:** a 29-line count-only query, validated locally and **not run on production**. The Owner runs it from the Render Shell (proposal §4.3).
  - **Next:** the Owner shares the counts and decides D-8, D-9, D-14 to D-17 and N-1. Implementation follows only after that.
- **Update (2026-12-08):** full investigation and batch plan in the [S3 branch access proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md) (Proposed, read-only; nothing implemented). It splits S3 into batches S3-0 and S3-A to S3-G and lists decisions D-1 to D-13. Superseded (2026-12-08): the "Proposed default" below for invoices: invoices store `clinic` = the main clinic, so they are anchored on the patient's home branch (and, if D-3 is approved, the appointment's branch), not on the invoice's clinic. Recommended first batch: S3-A (Diary writes), which needs only D-2.
- **Decisions needed:** what branch-restricted roles may see: other branches' cases, invoices, arrivals, daily statistics and Dashboard figures; and whether Staff may book at a branch they cannot view.
- **Proposed default:** mirror the patient rule (`home_branch` in the user's branches). The Diary data and writes follow `validate_diary_branch`, and the Branch Manager's granted branches keep working.
- **Files:** `PatientCaseViewSet`, `InvoiceViewSet`, the appointment, block and note write hooks, `today_arrivals`, `ReportViewSet._get_clinic_and_branch_ids`.
- **Tests:** a per-role matrix, including Branch Managers with extra branches and multi-clinic Frontdesk.
- **Update (2026-12-26, client concern 9: status of the open part, Verified in the code, not a new fix):** the client's item 9 ([notes](CLIENT_CONCERNS_2026-12-23.md#9-multiple-branch-managers-and-cross-branch-assignments)) asks that a Branch Manager's access be limited to the branches the Owner assigned. Item 9 built the assignment side (several managers per clinic, one manager over several clinics, ADR-019) and proved with 20 backend tests and a scratch browser run that patients, the Diary and appointments, the staff list, the clinic list, notifications and live updates follow the assigned clinics. The open S3 parts were re-read in the code on 2026-12-26 and are unchanged: `InvoiceViewSet.get_queryset`, `PatientCaseViewSet.get_queryset`, the report views (`_get_clinic_and_branch_ids`) and `dashboard_metrics` still use the whole clinic group, so a manager of one branch receives every branch's invoices, payments, cases, report figures and Dashboard totals. R-31 is now a client-visible requirement and not only an audit finding, and the public manual's chapter 9 already promises "can never view or modify unassigned branches". The decisions in the S3 proposal (what a branch-limited user sees on the Dashboard totals and in reports) are still needed, with one new case: a manager of two of four branches.

**R-32 Server-side role permissions for billing, reports and staff data** · Status: **Proposed** (2026-12-08, [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §11 S4); needs owner decisions first
- **Finding:** SEC-29.
- **Update (2026-12-26, client concern 10):** the new **Duplicate** call on note templates and letter templates is the one template call that checks `manage_clinical` on the server (`duplicate_refusal` in `apps/common/template_copy.py`; Owner and Practitioner by default, 403 otherwise). Create and update on `ClinicalTemplateViewSet` and `LetterTemplateViewSet` still do not, so the finding stands for them. A Branch Manager or Front Desk user who is refused Duplicate can still create a template through the API.
- **Decisions needed:** which roles may read invoices, revenue, financial and administration reports, and staff contact details.
- **Proposed default:**
  - `HasFeaturePermission` on invoices and reports;
  - Dashboard revenue figures only with billing view;
  - a slim staff directory (id, name, roles, branch) for everyone, with contact data and `permissions_map` only for staff managers.
- **Files:** `backend/apps/billing/views.py`, `backend/apps/reports/views.py`, `backend/apps/accounts/views.py` (`UserViewSet`), the Dashboard cards, `useClinicUsers`.
- **Tests:** 403 for `none`, 200 for `view`, per endpoint; per-role Dashboard responses.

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

**R-09 Query efficiency where the numbers already exist: F-12, F-13, then F-05** · Status: in progress (F-12 fixed locally 2026-12-09 in P2b, not committed or deployed; F-13 and F-05 not started). Superseded (2026-12-09): "not started" · Audit 3.1, 3.3, 4.1
- **Solution:**
  - F-12: window-function session number, prefetched session logs, `session_limit_source` off the list;
  - F-13: summary serializer for note lists (also less decrypted data on the wire);
  - F-05: remove the unused Google Fonts.
- **Dependencies:** R-05 for the calendar list (same code); R-07's middleware is helpful but not required (query counts are already measured).
- **Update (2026-12-08):** F-12 measured again on the current tree: 207–209 queries per page of 100. A scratch-only prototype of page-level lookups gave 11–19 queries per page with identical values (P2b in the [P2 Diary optimization proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md); Proposed). Not implemented. Superseded (2026-12-09): "Not implemented".
- **Update (2026-12-09): F-12 fixed in the working tree (P2b) and tested locally; not committed or deployed.** Page-level lookups in `AppointmentListSerializer`: list page 209 → 11 queries, constant with row count; values identical to the per-row serializer (tests and before/after snapshots). Retrieve and write keep the per-row path.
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
| R-14 | A4 shared lifecycle (new tabs, shared inactivity). **Part 1 done in the working tree 2026-12-25 (client concern 7, not deployed):** public pages never wipe the session, and an app page opened in a new tab shows the other tabs a one-button dialog. Not built: asking the other tabs, shared inactivity (F5) | SEC-11 (F4, F5) | R-04; ~~**product decision** on close-browser sign-out~~ Superseded (2026-12-25): decided, it stays | S2, S3 scenarios | Revert | Plan §14 A4, [ADR-014](ARCHITECTURE.md) |
| R-15 | Web app security headers: CSP (report-only first), HSTS at the edge, frame and referrer policy in `vercel.json`; review CORS origins and `/admin/` | SEC-08, SEC-16, SEC-17, SEC-21 | R-10 (know the third-party origins) | No CSP violations in report-only for a week, then enforce | Remove the headers | New |
| R-16 | Print Release 2: stop accepting `?token=` | SEC-07 | Release 1 live long enough for cached old frontends to expire (suggest 2 weeks); separate approval | Tests that pin acceptance are inverted | Revert | Remediation plan, chunk 4 |
| R-17 | Load testing and regression validation | Phase 6 | R-05, R-07, R-08 | Testing strategy scenarios; regression checklist | n/a | Roadmap Phase 6 |
| R-18 | Frontend delivery: route splitting, persistent layout with app-level sockets, poll only when the socket is down, autosave on change, duplicate fetches. **Update (2026-12-09):** Diary duplicate fetches (F-09 Diary part, F-50) fixed locally in P2c, not committed or deployed; the rest not started | F-04, F-06, F-08, F-09, F-10 | R-07 (Web Vitals before and after) | Roadmap 4.2–4.5, 2.4 | Revert | Roadmap Phases 2 and 4 |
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
- the hero image and the fonts. **Hero image (A1, F-37):** implemented in the working tree on 2026-12-07: four WebP files (1.93 MB in total, replacing a 15.4 MB download) and a responsive `<img>`. Build passes. Local verification done (2026-12-07):
  - desktop and Retina look the same as before;
  - the page downloads 2.5 to 2.9 MB instead of 17.4 to 17.6 MB;
  - desktop Lighthouse LCP went from 14.2 s to 2.5 s.

  Phone refinement done (2026-12-07): a 6000 px WebP was added and phones are sized at 200vh. Phones now match the original sharpness. The iPhone downloads 1.71 MB and the iPhone SE 0.98 MB; desktops and the iPad are unchanged. Superseded (2026-12-07): "Open: on phones the photo is slightly softer… owner decision on a `sizes` tweak". Not committed or deployed; production and real-device checks pending ([CHANGELOG](CHANGELOG.md)). Superseded (2026-12-07): "Visual comparison pending" and "Proposed, awaiting approval";
- **JavaScript bundle (A2, F-04):** read-only investigation done (2026-12-07; [proposal](PERFORMANCE_A2_BUNDLE_PROPOSAL.md)).
  - **A2-1 and A2-2 implemented in the working tree (2026-12-07):**
    - Every route page except the landing page now loads on demand.
    - A chunk that fails to load (for example, a tab left open across a deploy) reloads the page once; if the reload doesn't fix it, a "Reload page" screen appears.
  - **Measured locally:**
    - The landing page's initial JavaScript fell from 5,551,799 to 633,458 bytes raw, and from 1,122,641 to 175,767 with brotli at quality 11.
    - The build passes, lint finds nothing in the changed files, and 31 of 31 unit tests pass.
    - Browser tests on a scratch backend all passed after two harness fixes, including the route, redirect, sign-out, stale-tab and recovery tests.
  - **Final regression verification done (2026-12-07; [proposal §13](PERFORMANCE_A2_BUNDLE_PROPOSAL.md#13-final-regression-verification-2026-12-07)):**
    - Firefox 162 passed. Its one first-run failure was a test artefact, and that check passed on re-run.
    - Maps and phone inputs show 0 style differences on desktop and phone emulation.
    - Body chart, print/PDF, email, rich text and consent signature pass on both builds.
    - Local Lighthouse on `/`, mobile medians, baseline → A2: LCP 9.95 → 4.12 s, TBT 951 → 307 ms, TTI 13.31 → 4.29 s.
  - **Not committed or deployed.**
  - **Pending:**
    - production measurement (Vercel transfer is estimated at about 176–238 KB);
    - Safari, which needs "Allow remote automation" enabled;
    - real phones;
    - the outcome-measure PDF and consent-form email flows.
  - **Owner decision:** a slow first visit to a page (1.8 to 6.3 s on Slow 4G) shows no progress while the address bar already shows the new page. Options are a progress bar or prefetching; neither is implemented.
  - **Still Proposed:** A2-3 to A2-7.
  - Superseded (2026-12-07): "Pending: Safari and Firefox; a visual check of the Leaflet and phone-input CSS".
  - Superseded (2026-12-07): "Status: Proposed, awaiting approval";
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
| 2a | R-30 cross-family write validation (SEC-27, SEC-30 to SEC-35). S1 (SEC-27) built and tested locally 2026-12-08, committed locally as `9a1afa0` (not pushed): run the read-only production check, then push, deploy and verify. Superseded (2026-12-08): "not committed". S2 (SEC-30 to SEC-32) still Proposed. Pre-release review (2026-12-08): the exact check is in audit §14.1; S5 (billing, SEC-33) and S6 (template notes, SEC-35) Proposed as the next P0 release, S7 (letters, SEC-34) as P1. **Update (2026-12-08):** S5 and S6 built and tested locally (audit §14.8), not committed: commit, deploy and verify with S1. Their hardening follow-up (audit §14.9) ships with them. S7 (letters, SEC-34) built and tested locally 2026-12-08 (audit §14.12), not committed: ships with S5/S6. Superseded (2026-12-08): "S7 still Proposed". S2 (SEC-30 to SEC-32) built and tested locally 2026-12-08 (audit §14.13), not committed: ships with S5/S6/S7. Superseded (2026-12-08): "S2 (SEC-30 to SEC-32) still Proposed". Superseded (2026-12-08): "Proposed 2026-12-08: approval, then the read-only production check, then build" | Owner approval | 3, 6 (not 4: R-05 and R-09 touch the same serializer, so R-30 goes first) |
| 3 | R-04 A1 tab guard | — | 2, 4, 6 |
| 4 | R-05 complete lists | — | 2, 3 |
| 5 | R-06 B3 then B2 | R-01 | 6 |
| 6 | R-07 Phase 1 instrumentation and baseline | Owner decisions (section 13), R-02 | 2, 3, 4, 5 |

**R-31 S3-A** (Diary writes stay in editable branches; D-2) is built and tested locally (2026-12-08), not committed. **R-31 S3-F** (live updates follow branches) is built and tested locally (2026-12-08), not committed; it touches the appointment socket consumers and emitters, `notification_service.py` and two small hooks in `accounts`. It ships with S3-A and must precede any longer Diary caching (P2c). It touches `appointments/views.py`, `accounts/utils/rbac.py` and `patients/views.py`, the same working tree as task 2a. Commit and deploy it with or after the R-30 batches, before Diary performance work (P2). The rest of R-31 waits for approval of each batch.

**Update (2026-12-09, P2 final verification):**
- S1 is in `9a1afa0`. S2, S3-A, S3-F and S5 to S7 are in `6b13fbb`, the docs in `ded3d69` and P2-0 in `28a5aec`. All four are committed locally and not pushed (the local `origin/main` is 4 behind). Superseded (2026-12-09): "not committed" for S3-A and S3-F above, and for S2 and S5 to S7 elsewhere in this file.
- The rest of P2 is in the working tree, uncommitted, and separable from A2.
- The [P2 production readiness report](P2_PRODUCTION_READINESS_REPORT.md) decides: **ready subject to specified release checks**.
- Owner-decided order:
  1. The count-only preflight (audit §14.1) on production.
  2. Deploy 1: the four commits, backend only, then verification.
  3. Deploy 2: P2 backend, then P2 frontend, then the smoke tests in the report's §12.

**Update (2026-12-09, final pre-production audit; working tree, tested locally; not committed or deployed):** the [readiness report](P2_PRODUCTION_READINESS_REPORT.md) was rewritten to 18 sections after a full code review of the Diary workflows. The decision is unchanged: **ready subject to specified release checks**.
- **Five defects found outside P2 and fixed:**
  - **D-1:** live block events ignored block visibility, so private blocks reached the whole branch.
  - **D-2:** `create_recurring` skipped the working-hours and overlap checks (double booking).
  - **D-3:** the recurring preview read across customers and used the wrong branch's hours.
  - **D-4:** booking messages used 24-hour times.
  - **D-5:** a bad recurring duration caused a server error.
- **Tests:** `apps.appointments` 191 OK, `apps.patients` 161 OK, `apps.accounts` 183 OK; the frontend builds; lint is unchanged.
- **Release plan changes:**
  - D-1's backend files carry no P2 change and join Deploy 1 as one extra commit;
  - the recurring fixes ship with Deploy 2;
  - the report's smoke-test section is now §16.
  - Superseded (2026-12-09): "the four commits" for Deploy 1, and "§12" for the smoke tests.
- **New open owner decisions:**
  - O-1 (practitioner from another branch);
  - whether a recurring series refuses all dates or skips the busy ones;
  - SEC-36;
  - O-4 to O-6.
  - Superseded (2026-12-09, evening): all decided by the Owner and implemented; see the next update.

**Update (2026-12-09, evening, final completion; working tree, tested locally; not committed, pushed or deployed):** the [readiness report](P2_PRODUCTION_READINESS_REPORT.md) is rewritten to 17 sections. The decision is unchanged: **ready subject to specified release checks**.
- **Implemented (Owner-approved, not re-asked):**
  - **D-2:** all-or-nothing confirmed.
  - **O-1:** a practitioner only at branches with an active assignment, or at the home branch without a row, using that branch's hours. Applies to booking, edit, move, `/edit/`, recurring and rebooking.
  - **SEC-36:** the notification, chat and presence sockets close on deactivation.
  - **O-4:** archived and inactive records visible and editable; new bookings refuse them.
  - **O-5:** cancelled appointments leave Arrivals.
  - **O-6:** public rebooking uses the shared busy-time and block rules.
  - **S3-D, Diary portion:** arrivals and `daily_stats` follow the Diary read branches. This is B-4 and B-5, S3-B in the proposal's naming.
- **P2 re-measured on fresh synthetic data:** list page 10 queries, branch month 40, all-branch month 120, calendar 7, arrivals 5, blocks 7, notes 5.
- **Tests:**
  - **Backend:** `apps.appointments` 229 OK, with 38 new tests that fail with each fix disabled; every other suite OK; `check` clean; no migration.
  - **Frontend:** build OK, 31 tests, lint unchanged (511).
  - **Browser and live stack:** 87 checks, 84 passed. The 3 failures are known and explained: a harness check, an information-only check and the O-2 attribute.
  - **Redis, two workers:** live 13 of 13; cross-process socket checks 7 of 7.
- **Release plan:**
  - **Deploy 1** gains a SEC-36 commit, next to D-1.
  - **Deploy 2** carries P2 and the hardening, after a new 5-line count-only check (core workflow audit §14.17, prepared, not run).
- **Still open:** SEC-29 / S4 and the S3-C, S3-D billing, S3-E and S3-G exceptions; O-2 and O-3 (cosmetic); Safari and iPad; production.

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
4. ~~**Close-browser sign-out:** keep it or not (R-14).~~ Superseded (2026-12-25): decided, it stays (client concern 7).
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
    - the branch scope of the arrivals list. Superseded (2026-12-09): decided, branch-scoped (S3-D) and implemented locally.
11. **Note and letter editing** (client concern 12, 2026-12-29): confirm item 12 after a manual check; whether a Practitioner should read every letter of the clinic ("all staff may view") instead of only their own; one revision period for notes and letters, or a separate one for letters; whether an expired approval should be notified and audited (item 13 lists "Editing Permission Expired"); and how to tell the clinics that records finalised earlier will be locked on the first day ([section 12](CLIENT_CONCERNS_2026-12-23.md)).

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
   - ~~none of the deployed work has a migration;~~ Superseded (2026-12-29): the 2026-12-29 release has 19 migrations (not yet deployed; the first two Render attempts failed at `letters.0005`, fixed in the working tree, see the CHANGELOG). A rollback of that release needs the database backup restored as well as `git revert`, because the old code cannot add staff or clients once the new columns exist;
   - B4 will (additive, with the check switched off first).
6. **No commit, push or deploy by Claude**; the owner runs every Git operation.
7. **Record each deployment** in the CHANGELOG (commit, both repositories, time, checks done).
