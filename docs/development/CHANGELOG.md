# Changelog

Newest entries first. Each entry records one completed task (or one analysis, marked Proposed/Pending).

**Status values:** `Implemented` (in the code and verified) · `Proposed` (analyzed, not built) · `Pending` (approved, not finished) · `Superseded (YYYY-MM-DD)` (replaced by a later entry; link to it).

Never put credentials, `.env` values or patient data in an entry.

---

## Entry template

Copy this block to the top of the entries list. Write "None" for sections that don't apply instead of deleting them.

```markdown
## YYYY-MM-DD — <Short title>

**Status:** Implemented | Proposed | Pending | Superseded (YYYY-MM-DD, see <entry>)
**Module / feature:** <e.g. Billing → Invoices>

**Original behavior:** <what happened before>
**Problem / requirement:** <bug report or requested change>
**Reason for the change:** <why this approach>

**Files modified:**
- `path/to/file` — <what changed>

**Frontend changes:** <components, pages, state, UI>
**Backend changes:** <models, views, serializers, tasks>
**Database / migrations:** <migration names, data changes, or None>
**API / data contract:** <endpoints, request/response fields added/removed/renamed, or None>

**Business rules & decisions:**
- <rule or decision, and why>

**Tests executed:**
- `<command>` → <actual result, e.g. "passed", "2 errors: ...">
- Manual: <steps taken and what was observed>

**Known limitations / unresolved issues:** <...>
**Regression risks:** <areas that could break and should be re-checked>
```

---

## Entries

## 2026-12-29 — Production deployment failed on `letters.0005` ("cannot CREATE INDEX "letters" because it has pending trigger events"); the migration is split into structure (0005) and data (0006)

**Status:** Implemented (working tree; tested on a scratch database; not committed, not deployed). The release is **not live**: both Render attempts failed at this migration. Waiting for the Owner to commit and push.
**Module / feature:** Letters → migrations (client concern 12's `Letter.created_by`, `Letter.issued_at`, `LetterVersion`)

**Original behavior:** `letters/migrations/0005_letter_created_by_and_versions.py` added the columns and the version table and then, in the same migration, ran two `RunPython` back-fills that update `letters` (author from the case document or the practitioner; `issued_at` from the signing or sending time).
**Problem / requirement:** the Render deploy of the 2026-12-29 release (commit `e355916`) failed twice with `django.db.utils.OperationalError: cannot CREATE INDEX "letters" because it has pending trigger events`. Cause: Django queues the index for the new `created_by` foreign key to the end of the migration, after the `RunPython` steps. On PostgreSQL a table whose rows were changed in the same transaction still has foreign-key checks pending, and it refuses a new index until they run. My pre-push check built a database from nothing and had no letters, so no row was updated and the migration passed. Production has letters.
**Reason for the change:** structure and data go in separate migrations, each in its own transaction. The alternative, `atomic = False` on 0005, would leave a half-applied migration if a back-fill failed, so it was rejected.

**Files modified:**
- `backend/apps/letters/migrations/0005_letter_created_by_and_versions.py` — now structure only (the two `AddField`s and `CreateModel`); the dependencies on `clinics.0027` and `records.0002` and the two functions moved out; docstring says why. 0005 was never applied on production (its transaction rolled back).
- `backend/apps/letters/migrations/0006_fill_letter_author_and_issued_at.py` — new. The same two back-fills, unchanged in logic (they fill only empty values, so running them twice, or after the old combined 0005 on a developer database, changes nothing). Depends on `letters.0005`, `clinics.0027`, `records.0002`.
- `backend/apps/letters/test_record_editing.py` — one line: the back-fill tests import the functions from 0006 instead of 0005.

**Frontend changes:** None.
**Backend changes:** Migrations only. No model, view or API change.
**Database / migrations:** `letters.0005` (structure) and `letters.0006` (data). `clinical_templates.0014` still depends on `letters.0005`, which is unchanged for it. The other 18 migrations of the release are untouched. A developer database that already ran the old combined 0005 only runs 0006, which changes nothing there.
**API / data contract:** None.

**Business rules & decisions:** none changed. A letter gets its author from the case document's uploader, else the practitioner's account, else none (the Owner then acts as author); `issued_at` comes from `signed_at`, else `sent_at`, and only for FINAL or SENT letters.

**Tests executed:**
- Reproduction on a scratch database (`pms_mig1229`, dropped afterwards; scratch copy of `backend/`, synthetic rows only): migrated to the state just before `letters.0005`, seeded 3 letters (one with a case-document uploader and a signing time, one with a practitioner and a sent time, one with neither), then ran `migrate`.
  - Old, committed 0005 → `OperationalError: cannot CREATE INDEX "letters" because it has pending trigger events` (the production message).
  - New 0005 + 0006 → migrate succeeded. Letter 1: author and `issued_at` set; letter 2: author and `issued_at` set; letter 3: neither set.
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → "No changes detected".
- `python manage.py test apps.letters` → before the test edit: 128 tests, 2 errors (the two back-fill tests could not find the functions in 0005). After: 128 tests, OK (1 expected failure, as before).
- `python manage.py test apps.clinical_templates` → 221 tests, OK.
- Not run: any migration against the production database, or against a copy of it.

**Known limitations / unresolved issues:**
- Code-inspected, not reproduced: of this release's 19 migrations, only 0005 mixed structure and data changes; the others do one or the other. The other 18 were not run on a database with real data.
- **State of production after the two failed deploys (Requires production confirmation):** each migration runs in its own transaction, so the ones before `letters.0005` in Django's order may already be applied, while the old code is still serving (Render keeps the last good deploy). If so, the old code runs against new columns until this fix is deployed. The Owner can check with `python manage.py showmigrations | grep "\[ \]"` in the Render shell.
- The release's CHANGELOG entries describe "no migration has failed"; this entry is the record of the one that did.

**Regression risks:** `letters` tests and anything that reads `Letter.created_by` or `issued_at` (record editing, the audit log). Re-check after deploy: sign in, open an old letter, open the Editing Requests page.

---

## 2026-12-29 — Client concern 12: only the author edits a clinical note or letter; a revision period; Request Editing Access, approved for that one record for 24 hours; the Owner and authorised Branch Managers decide; versions, reasons and decisions kept

**Status:** Implemented (working tree; tested locally; not committed or deployed). Waiting for the Owner's confirmation; item 13 of the same PDF (audit labels and change highlighting) is not started. Needs `python manage.py migrate` (four new migrations).
**Module / feature:** Clinical documentation → clinical notes and letters; Manage → Communications → Editing Requests (new) and Clinical Audit; Setup → Users → Permissions; notifications

**Original behavior:**
- **Notes:** `CanEditClinicalNote` let the Owner and every front-desk user edit any note, and the note's creator or assigned practitioner edit it; a Branch Manager could edit only a note they created. Nothing checked the status, so a finalised note could be changed by any of them with no time limit. Autosave had no object permission and no status check at all.
- **Reasons and versions:** a signed note edited through the older Edit window asked for a reason only in the browser; the server never required it, and the newer note editor never asked. A note that predates the version table had no baseline, so its first edit kept no copy of the original.
- **Letters:** no author column, no versions, no audit. `PATCH` changed a signed or sent letter's text, subject and layout with no check beyond "can see it"; `sign` and `send_email` were open to anyone who could see the letter.
- **Nothing existed** to request or approve access, to set a revision period, or to say who may approve.
Evidence label: Code-inspected (2026-12-29).

**Problem / requirement:** the client's item 12 ("Malasakit 12-13 Concerns.pdf", Security / Feature enhancement, High): only the original author edits a note or letter; all staff may view; drafts stay editable; a final record stays editable by its author for 48 hours by default, set by the Owner or an authorised Branch Manager; after that the author uses Request Editing Access with a reason, an approver approves or rejects, approval unlocks only that record for its author and ends after 24 hours; approvers never edit another clinician's records; originals, reasons, decisions, approver and times are kept; letters follow the same rules.
**Reason for the change:** a missing rule, not one bug. The checks asked who could see a record, never who wrote it or when it was finalised. One shared module now holds the rule so a note and a letter cannot drift apart (ADR-026).

**Files modified** (files shared with other items are listed once, for the lines this item changed):
- `backend/apps/clinical_templates/record_editing.py` — new: the rules (`note_edit_access`, `letter_edit_access`, `require_edit_access`, `request_access`, `approve`, `reject`, `cancel`, who may decide for which clinic, who is visible to whom).
- `backend/apps/clinical_templates/models.py` — `RecordEditingSettings`, `RecordEditRequest`, and four `ClinicalNoteAuditLog` actions (`EDIT_REQUESTED`, `EDIT_APPROVED`, `EDIT_REJECTED`, `EDIT_CANCELLED`).
- `backend/apps/clinical_templates/migrations/0014_record_editing_settings_and_requests.py` — new.
- `backend/apps/clinical_templates/permissions.py` — `CanEditClinicalNote` now follows the rules module.
- `backend/apps/clinical_templates/views.py` — author-only update, autosave and delete; `request_editing`; a baseline version for a note that predates the version table.
- `backend/apps/clinical_templates/serializers.py` — `edit_access` in the note payload; a reason required for a final note; the baseline version.
- `backend/apps/clinical_templates/record_editing_serializers.py`, `record_editing_views.py`, `urls.py` — new: the requests API and the revision-period setting.
- `backend/apps/letters/models.py`, `migrations/0005_letter_created_by_and_versions.py` — `Letter.created_by`, `Letter.issued_at`, `LetterVersion`; the migration fills the author of existing letters and `issued_at`.
- `backend/apps/letters/permissions.py` — new `CanEditLetter`.
- `backend/apps/letters/serializers.py`, `views.py` — `edit_access`; author-only update, delete, sign and send; `request_editing`; `versions`; a version on each change to a final letter; `status`, `is_signed`, `signature_data` and `sent_to` read-only in an ordinary save.
- `backend/apps/accounts/models.py`, `views.py`, `migrations/0031_record_edit_approvals_permission.py` — the `record_edit_approvals` feature key, its defaults and label, and the back-fill of existing groups.
- `backend/apps/notifications/models.py`, `migrations/0012_edit_request_notification_types.py` — `EDIT_REQUEST` and `EDIT_DECISION`.
- Tests: `backend/apps/clinical_templates/test_record_editing.py` (new, 72), `backend/apps/letters/test_record_editing.py` (new, 42), `backend/apps/accounts/test_record_edit_approvals_permission.py` (new, 10); `test_s6_note_cross_customer.py` and `test_s7_letters_cross_customer.py` adapted so each role edits what it wrote (the cross-customer check they test is unchanged).
- `frontend/src/features/record-editing/` — new: `record-editing.types.ts`, `.api.ts`, `.helpers.ts`; components `EditAccessNotice`, `RecordEditButton`, `RequestEditingModal`, `ReasonDialog`, `ReasonForChangeField`, `LetterVersionHistoryModal`, `RevisionPeriodCard`.
- `frontend/src/features/manage/pages/communications/EditingRequests.tsx` — new page; `Manage.tsx` — its route, and its own permission ("Editing approvals").
- `frontend/src/features/clinical-documentation/components/ClinicalNoteEditor.tsx`, `ClinicalLetterEditor.tsx` — the reason box, a final record stays final, Save Draft hidden for a final note, access reloaded after a refusal.
- `ClinicalNoteFeedItem.tsx`, `ViewClinicalLetterModal.tsx` — the rule-aware pencil, the notice, "Created by", letter History; `SendLetterEmailModal.tsx` — says why a send was refused; `WorkspaceDocumentsFeed.tsx` — the **Open letter** button; `api/letters.api.ts` — the types and `amendment_reason`.
- `frontend/src/features/clinical-template/pages/NoteEditor.tsx` — the older note page honours the same state.
- `frontend/src/features/manage/pages/communications/ClinicalAuditLogs.tsx` — four plain-word actions and colours.
- `frontend/src/features/notifications/types/notifications.types.ts` — the two notification types.
- `frontend/src/hooks/usePermissions.ts`, `src/types/auth.ts`, `features/setup/pages/users/permissions/meta.ts` — the Editing approvals row and defaults.
- `frontend/tests/record-editing.test.mjs` — new, 39 tests.
- User manual, text only: `Chapter18.tsx`, `Chapter27.tsx`, `Chapter28.tsx` (`manual-registry.ts` is untouched).
- Docs: this entry; `ARCHITECTURE.md` (ADR-026); `FEATURES.md` (new section "Editing clinical notes and letters", index rows and the Editing approvals bullet); `features/note-and-letter-editing-rules.md` (new); `PROJECT_STATUS_AND_ROADMAP.md` (a bullet and pending decision 11); `CLIENT_CONCERNS_2026-12-23.md` (section 12, status, summary, decisions and order of work); `CLIENT_CONCERNS_2026-12-23_MANUAL_CHECKLIST.md` (Item 12 section and the second PDF's mapping); `PERFORMANCE_AUDIT.md` (F-16 extended).

**Frontend changes:**
- **The pencil follows the record.** A pencil with its end time (final, inside the period), a lock (final, no period left), "Waiting for approval", or a greyed pencil, "Only <author> can edit this note." The server works the state out and sends it with every note and letter as `edit_access`; the screen only draws it, and an older server that sends no `edit_access` leaves Edit working (the server still refuses a wrong save).
- **Request editing access** dialog: states the period and the 24 hours; a reason (1 to 1000 characters) is required.
- **Reason for this change** is required to save a final note or letter. A refusal reloads the state and says why.
- **Manage → Communications → Editing Requests:** the revision period (a number box that explains an invalid value as it is typed), tabs Waiting and History, filter All / Notes / Letters, search, Approve, Reject (a note is required), Withdraw (the author), Open record. Opened from the bell; the address is tidied afterwards.
- **Letters:** an **Open letter** button on each saved letter in the case's Documents tab (a saved letter had no way back to its window); the letter window shows "Created by" and the notice; **History** lists the versions, the first marked "Original, as issued".
- **Permissions:** an "Editing approvals" row in Setup → Users → Permissions; the Editing Requests menu entry and page follow it ("Limited Access" for None).
- **Wording:** the notice and the dialog say "revision period of 48 hours (2 days)"; the first version nested brackets ("revision period (48 hours (2 days)) has ended"), found in a 390 px screenshot and fixed.

**Backend changes:** see "Files modified". Refusals are HTTP 403 with a `code` (`not_author`, `request_pending`, `locked`, `final_note`, `final_letter`, plus `already_decided`, `own_request`, `not_approver`, `not_requester`, `already_editable`, `already_final`, `not_final`); a missing reason is HTTP 400 on `amendment_reason`.
**Database / migrations:**
- `clinical_templates.0014_record_editing_settings_and_requests`: two new tables (a one-waiting-request-per-record rule, a note-or-letter check) and the four audit actions. No data changes.
- `letters.0005_letter_created_by_and_versions`: `Letter.created_by` and `Letter.issued_at`, the `LetterVersion` table; a data step fills `created_by` for existing letters (the person who uploaded the letter's case document, else the practitioner's account) and `issued_at` (when it was signed, else last sent).
- `accounts.0031_record_edit_approvals_permission`: gives every existing permission group the level its template gets for the new feature, and never overwrites a row the Owner already set.
- `notifications.0012_edit_request_notification_types`: the two notification choices.
**API / data contract:**
- New: `POST /api/clinical-templates/notes/<id>/request_editing/` and `POST /api/letters/letters/<id>/request_editing/` (`{reason}`); `GET /api/clinical-templates/edit-requests/` (scoped; `?status=`, `?kind=`, search); `POST …/edit-requests/<id>/approve/` (`{note?}`), `…/reject/` (`{note}`), `…/cancel/`; `GET` and `PATCH /api/clinical-templates/editing-settings/`; `GET /api/letters/letters/<id>/versions/`.
- Changed: notes and letters carry `edit_access`; letters carry `created_by`, `created_by_name`; an update of a final note or letter needs `amendment_reason`.
- A letter's `status`, `is_signed`, `signature_data` and `sent_to` are no longer accepted by `PATCH`; they change only through `sign` and `send_email`.

**Business rules & decisions:** the Owner's two decisions (approvers; Owner-only self-approval) and my seventeen smaller choices are in [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) section 12, and the rules in one table in [features/note-and-letter-editing-rules.md](features/note-and-letter-editing-rules.md). In short:
- A record is editable by its **author** when it is a draft, or final inside the revision period (default 48 hours, whole hours 0 to 720, one setting per main clinic), or final with an approved, unexpired request. Nobody else may edit it, whatever their role, and an approver never gains edit rights by approving.
- An approval opens one record for one person for 24 hours, then ends by itself (read from the stored end time; no job). The Owner may approve their own request, nobody else may. A Branch Manager decides only for the branches they manage; the Owner always may.
- Every save of a final record needs a reason. The original is kept as version 1; each change is a new version with its reason and editor.
- **To confirm (Owner):** (1) a Practitioner sees only the letters they wrote (older rule); "all staff may view" may mean this should change; (2) one revision period for notes and letters; (3) an expired approval is not notified or audited (item 13 lists "Editing Permission Expired"); (4) on the first day every note and letter finalised more than the period earlier is locked to its author until they request access.

**Tests executed:** (backend from `backend/`, with `REDIS_URL=` empty and `DB_NAME=pms_c12_scratch`, one app per command, so the test database is a scratch one)
- `manage.py check` → "System check identified no issues". `manage.py makemigrations --check --dry-run` → "No changes detected".
- `./virt/bin/python manage.py test apps.clinical_templates --noinput` → Ran 221, OK (72 of them in the new `test_record_editing`). `… apps.letters` → Ran 128, OK (expected failures=1: the older `replicate` bug). `… apps.accounts` → Ran 356, OK (10 new). `… apps.appointments` → Ran 229, OK. `… apps.billing` → Ran 95, OK. `… apps.common` → Ran 35, OK. `… apps.clinics` → Ran 133, OK. `… apps.records` → Ran 35, OK. `… apps.patients` → Ran 671, OK. `… apps.notifications` → Ran 0 (that app has no tests).
- Frontend (from `frontend/`): `npx tsc -b` → exit 0; `node --test tests/record-editing.test.mjs` → 39 of 39; `npm test` → 614 of 614; `npm run build` → built (4,695 modules).
- ESLint on the 18 files this item touched → 18 findings (15 errors, 3 warnings). None sits on a line added or changed in the working tree (checked against the diff line ranges), and the new files have none. The whole project was not linted.
- **Query count** (scratch data, the committed code read from a `git archive` copy for comparison): the note list and the letter list each run 118 queries on the committed code and 120 with this change, on the same data (56 notes, 29 letters). The extra two are fixed, not one per record; the per-record `clinics` queries were already there (F-16 in PERFORMANCE_AUDIT.md).
- **Deliberate breakages** on scratch copies of `backend/` and `frontend/` (76 in all: 49 backend, 27 frontend; for example a final record never locking, the period ending the wrong way round, anyone deciding a request, a Branch Manager deciding for a branch they do not manage, another customer's clinic being decided for, the 24 hours not applied, an approval opening other records, a final letter signed again, sending again restarting the period, the approved notice shown to someone who cannot edit, the note editor not sending the reason). The first run caught 72 and **4 survived**: B19 (a Branch Manager may decide for branches they do not manage), B20 (another customer's clinic may be decided for), F16 (the approved notice shows even when the author cannot edit) and F21 (the note editor does not send the reason). The HTTP layer's 404 scope had hidden the second layer behind B19 and B20, so I added two backend tests that call the deciding rule itself, one front-end test for F16 and a stricter assertion for F21. Re-run on fresh copies: B19, B20, F16 and F21 are now all caught, each by the new check. B05 and B06 (a final record that never locks) were re-run to see why they showed an error rather than a failure: they are caught by the first test that needs a locked record, which errors while filing its request (`KeyError: 'id'`) because the broken period never locks. The live files' checksums were unchanged afterwards (13 files, both runs).
- **Manual, scratch stack** (synthetic data, headless Chrome, five people signed in at once: the author, a Branch Manager, the Owner, front desk and a second practitioner): 135 of 135 checks in the final run, on the final code. They cover the state of every note and letter for the author and for others; a draft and a final note edited with and without a reason; the request (empty reason refused, one at a time); the bell and the page it opens; the list scoped to a branch and the Owner seeing all; a rejection needing a note; an approval with its 24 hours stored; the approver still unable to edit; the author's notice and edit under the approval, with the original kept as version 1 and the audit rows; only that one note opening; the approval ending; the Owner unable to edit others', asking, withdrawing and approving their own; the Owner deciding another branch's request; the revision period (721 refused, 0 and 48 saved); a sent letter inside the period, a locked letter through request and approval, a draft letter, and others' letters; front desk and a view-only user; the permission matrix; the audit page in plain words and 12-hour times; and 1280, 1024 and 390 px widths. Earlier runs found three mistakes in my own script (a wrong bell selector, a history read before it loaded, a note that already had a waiting request) and, in a 390 px screenshot, the doubled brackets in "revision period (48 hours (2 days)) has ended", which I fixed with a test before the final run.
- **Not tested:** browsers other than Chrome, a real phone or tablet, production (Cloudinary, real letter PDFs, email). A Practitioner opening a colleague's letter gets "not found" (the older rule, pinned by a test and seen in the browser); whether that should change is question (1) under "To confirm".

**Known limitations / unresolved issues:**
- **Not changed, found along the way:** a letter edited after its PDF was made keeps its first PDF (the rebuild call `LetterGeneratorService(letter)` cannot work; the error is logged and swallowed) and an email attaches the stored PDF; `Letter.replicate` answers 500 (an expected-failure test records it); moving a final note to another case through the old assign call answers 400; the note list runs two `clinics` queries per note and the letter list two `clinics` and two `invoice_print_settings` queries per letter (F-16 in PERFORMANCE_AUDIT.md; item 12 adds a fixed two queries per list).
- Four screens no menu reaches (`PatientClinicalNotesPage`, `EditClinicalNoteModal`, `LetterFeedItem`, `ViewLetterModal`) were not changed; the server refuses them the same way.
- The 24-hour window and the 48-hour default are fixed in code (the window is stored on each request, so it could become a setting). Archive and Restore of notes are unchanged.
- Not tested: browsers other than Chrome, a real phone, production (Cloudinary, real letter PDFs and email).
- On the first day every older final record is locked to its author (see the question above).

**Regression risks:** saving a note or letter in every screen (autosave, finalise, copy-forward, filing under another case, sign, send); who can see a letter (Practitioners, Branch Managers); the permission back-fill for custom groups; the notification bell and its links; the Clinical Audit page; the Manage menu for users without Editing approvals. Deploy the backend first and run `migrate`, then the frontend. Rollback: redeploy the previous code; I have not tested running it against the migrated database.

---

## 2026-12-29 — Clinic services: the new-appointment window says why no service is offered and names the real menus; the list is read again when the window opens; every service is listed; a removed service's name can be used again; editing keeps a switched-off service off

**Status:** Implemented (working tree; tested locally; not committed or deployed). Waiting for the Owner's confirmation. Needs `python manage.py migrate` (one new migration).
**Module / feature:** Diary → new appointment (Service / Consultation Type); appointment editor (service notices); Manage → Clinical → Clinic Services; Clinic Setup (services step, same form); `GET /api/clinic-services/`. Section: FEATURES "Clinic services and the new-appointment service list". [ADR-025](ARCHITECTURE.md).

**Original behavior:**
- The new-appointment window showed one notice whenever it had nothing to offer: "No services configured. Ask the Owner to add clinic services under **Setup → Clinic Services**." It showed it when the clinic had no services, when every service belonged to another discipline than the practitioner's, and when the request failed. That menu does not exist; the page is Manage → Clinical → Clinic Services. Item 6 (2026-12-25) corrected the same wording in the appointment editor but missed this window. Create Appointment stayed disabled.
- When the Owner views one branch, the Diary shows a column per practitioner, and double-clicking a column locks that practitioner in the window ("Auto-assigned from filter"). The window offers only the services of the practitioner's discipline, so a clinic whose services were made (before any practitioner) for another discipline got the notice above with no way forward.
- The window stays mounted in the Diary while closed and kept the services list it first read for 5 minutes (React Query `staleTime`). A Diary left open in one tab did not offer a service just made in another tab until the page was reloaded.
- `/api/clinic-services/` answered in pages of 20 (the global DRF pagination), and no screen asked for page 2. A clinic's 21st service and later appeared in none of the lists: the window, the invoice price lookup, Manage.
- The list's server cache (5 minutes, per clinic) ignored query parameters. The invoice page's `?is_active=true` list and the plain list shared one entry, so Manage could be shown only the active services and the invoice page could be offered switched-off ones; `?search=` and `?discipline=` were answered with the cached full list.
- A removed service's name could not be used again. `unique_together (clinic, name)` counted removed (soft-deleted) rows, so creating or renaming a service to that name failed with HTTP 500 (`IntegrityError`).
- The Edit Service form started every edit with Active and Online booking switched on (it has no switch for either). Saving any change to a switched-off service switched it back on and showed it on the booking page again. The public manual (chapter 6) described this as a warning.
- A failed save showed raw JSON (`Failed to create: {"name":["A service with this name already exists in your clinic."]}`); a failed switch on or off, or delete, showed nothing and left an unhandled error in the page.
- The appointment editor's notices said "Ask an admin" and named "Setup → Practitioners" (the page is Setup → Users → Staff).

**Problem / requirement:** the Owner reported (2026-12-29): services were created (before any practitioner existed), but creating an appointment shows "No Services Configured" with the instruction "Setup → Clinic Services", while Clinic Services is under Manage. The flow must work: create a clinic service (name, price, discipline and so on), see it created, and have it offered when booking.

**Reason for the change:** reproduced on a scratch copy before any code change (synthetic data, headless Chrome):
1. Same tab, create a service in Manage, then book: **works**.
2. One practitioner (Occupational Therapy) and only Physical Therapy services: the Diary locks that practitioner and the window says "No services configured … Setup → Clinic Services", with Create disabled. This is the reported screen.
3. A Diary tab left open while a service is made in another tab: the reopened window keeps the old list until the page is reloaded.
4. Reusing a removed service's name: HTTP 500.
A new backend test module failed 9 of its 23 tests on the old code (6 failures, 3 errors). The discipline rule itself is kept (agreed behavior, FEATURES "Clinic disciplines and specialty"). The window now says which rule stopped it and how to fix the data.

**Files modified:**
- `backend/apps/clinics/services/views.py` — `pagination_class = None`; the plain list (no query parameters) is the only one cached; `services_cache_key()` and `SERVICES_CACHE_SECONDS` replace the repeated key string.
- `backend/apps/clinics/services/models.py` — `unique_together` replaced by `UniqueConstraint(clinic, name)` for live services only (`clinic_services_unique_live_name`).
- `backend/apps/clinics/services/migrations/0006_service_unique_live_name.py` — new.
- `backend/apps/clinics/test_clinic_services.py` — new, 23 tests.
- `frontend/src/features/appointments/servicePicker.ts` — new: what the window's Service part shows (`servicePickerState`), the two menu paths, the "other disciplines" sentence.
- `frontend/src/features/appointments/components/ServicePickerNotice.tsx` — new: the loading line and the three notices.
- `frontend/src/features/appointments/components/AppointmentModal.tsx` — uses the two above; reads the services again each time it opens.
- `frontend/src/features/appointments/hooks/useAppointmentServices.ts` — also returns `refreshing` and `refetch`.
- `frontend/src/features/appointments/components/AppointmentView.tsx` — notice wording: Owner or Branch Manager, Setup → Users → Staff, Manage → Clinical → Clinic Services.
- `frontend/src/features/manage/services/clinicServices.helpers.ts` — new: `formFromService`, `fieldErrorsFrom`, `apiErrorMessage`, `responseBody`.
- `frontend/src/features/manage/pages/clinical/components/ServiceFormModal.tsx` — edit keeps Active and Online booking; a refused save keeps the form open with the server's reason under the field.
- `frontend/src/features/manage/hooks/useClinicServices.ts` — readable messages for create, save, switch on or off and remove; no `any`.
- `frontend/src/features/manage/pages/clinical/ClinicServices.tsx` — a failed remove keeps the confirmation open.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter6.tsx` — the warning that editing switches a service back on is replaced; a removed service's name is free again.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter16.tsx` — one paragraph on the "No services for …" notice.
- `frontend/tests/clinic-services.test.mjs` — new, 28 tests.
- Docs: this entry; `ARCHITECTURE.md` (ADR-025); `FEATURES.md` (new section "Clinic services and the new-appointment service list", the Appointments and Manage index rows, a pointer in "Clinic disciplines and specialty"); `PROJECT_STATUS_AND_ROADMAP.md` (known issues, SEC-37 note); `CLIENT_CONCERNS_2026-12-23.md` (item 6, point 4 corrected: its fix covered the appointment editor only); `CLIENT_CONCERNS_2026-12-23_MANUAL_CHECKLIST.md` (new section of hand checks, migration list).

**Frontend changes:**
- New-appointment window, Service part, in this order:
  - **Loading services…** during the first read, and while a re-read is running when there is nothing to offer yet. It never says "none" before the answer arrives.
  - **Could not load services** with **Try again**, when the read failed and there is nothing to offer.
  - **No services yet**, only when the clinic has no active service: "An Owner or Branch Manager can add services in Manage → Clinical → Clinic Services."
  - **No services for <discipline>**, when the clinic has services but none for the practitioner's discipline: "<Practitioner>'s discipline is <discipline>. The clinic's only active service is for another discipline" (or "The clinic's N active services are all for other disciplines"), then "An Owner or Branch Manager can add a service for <discipline> in Manage → Clinical → Clinic Services, or change the practitioner's discipline in Setup → Users → Staff." "You can also choose another practitioner" is added only when the window lets you choose.
- The window reads the services again every time it opens.
- The Create Service and Edit Service forms keep the form open on a refused save and show the reason under the field, for example "A service with this name already exists in your clinic." under Service Name. The message reads "Could not create the service. <reason>". The page never shows raw JSON or an HTML error page.

**Backend changes:** the list is never paginated; the cache holds the plain list only; the database rule counts live services only. Writes, permissions and the discipline rules are unchanged.
**Database / migrations:** `clinic_services.0006_service_unique_live_name`: drops `unique_together (clinic, name)` and adds `UNIQUE (clinic_id, name) WHERE is_deleted = false`. No data changes. Existing data always satisfies the new rule, because the old one was stricter. Rolling back re-creates the old rule and fails if a live service and a removed one share a name by then.
**API / data contract:** `GET /api/clinic-services/` returns a plain JSON array of every service of the caller's clinic. It was `{count, next, previous, results}` with 20 per page. `page_size` is ignored; filters, search and ordering are unchanged. Every frontend caller already read both shapes (`results ?? data`), and no Android code calls it. For up to 5 minutes after the deploy, the cache can still answer with the old page shape, which the frontend also reads.

**Business rules & decisions:**
- Services stay matched to the practitioner's discipline. With no practitioner chosen, or one without a discipline, every active service is offered. Both unchanged.
- A service name is unique among the clinic's live services, ignoring capitals (the serializer, HTTP 400 with a sentence). The database rule is the same without the capitals. A removed service's name is free.
- Saving the Edit Service form keeps the service on or off, and on or off the booking page, as it was.
- **To confirm (Owner):**
  1. Keep the strict discipline rule. The alternative is to offer every service, or list other disciplines' services apart, when none matches.
  2. The window still does not let you change a practitioner the Diary set (filter or column). The notice says how to fix the data instead.
  3. A database rule for live names, which needs a migration. The alternative without a migration is a clear 400 ("a removed service has this name"), but a removed service can't be restored or renamed, so its name would stay blocked for good.

**Tests executed:** (backend from `backend/`, with `REDIS_URL=` empty and `DB_NAME=scratch_svc_t`, so the test database is a scratch one)
- `./virt/bin/python manage.py test apps.clinics.test_clinic_services --noinput` → on the old code: Ran 23, FAILED (failures=6, errors=3); after the change: Ran 23, OK.
- `… test apps.clinics --noinput` → Ran 133, OK. `… test apps.patients --noinput` → Ran 671, OK. `… test apps.appointments --noinput` → Ran 229, OK. `… test apps.billing --noinput` → Ran 95, OK.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → "No changes detected" (with 0006 in place).
- Frontend (from `frontend/`): `node --test tests/clinic-services.test.mjs` → 28 of 28; `npm test` → 575 of 575; `npx tsc -b` → exit 0; `npm run build` → built (4,685 modules).
- ESLint on the 6 changed source files: 22 errors and 1 warning, all older ones (24 and 1 before; `useClinicServices.ts` went from 2 to 0). The 3 new source files, the 2 manual chapters and the test file: 0. The whole project was not linted.
- Deliberate breakages on scratch copies of `backend/` and `frontend/` (the live files' checksums were unchanged afterwards): 25 of 25 caught, 10 backend and 15 frontend (for example: pagination back, one cache entry for every query, no cache clear after each kind of write, the old database rule, the window not reading again on opening, the old menu text, the form switching a service back on, raw JSON messages).
- Manual, scratch stack (synthetic data, headless Chrome, the Owner):
  - Before the change: the four results under "Reason for the change".
  - After, 28 of 28 checks:
    - **Discipline mismatch.** Oscar (Occupational Therapy) is set by the Diary column. The notice reads "No services for Occupational Therapy", with "Oscar Therapist's discipline is Occupational Therapy. The clinic's 2 active services are all for other disciplines." and both menus. There is no "choose another practitioner" line, and Create stays disabled.
    - **Service added in another tab.** An Occupational Therapy service made in another tab is offered when the window is reopened, without a reload. Only that discipline's services are offered.
    - **Removed name.** A removed service's name is accepted again (201). A live name in other capitals is refused with the sentence (400).
    - **Whole list.** The API answers with all 22 services as one plain list, and Manage shows all 22 rows.
    - **Name already taken.** The message reads "Could not create the service. A service with this name already exists in your clinic.", the same reason shows under Service Name, the form stays open, and the page has no unhandled errors.
    - **Edit keeps settings.** Editing a switched-off service that is hidden online keeps both settings and saves the description.
    - **Failed request.** With the services request blocked, the window shows "Could not load services", and Try again loads the list once it is unblocked.
  - Separate run, 5 of 5: create a service in Manage, then the "created" message, the form closes, the row is listed, and the same tab's new-appointment window offers it.
  - A second, accidental run of the same script on the data the first run had already changed failed where the data no longer matched (names already taken, a toggle flipped back). It is not counted.

**Known limitations / unresolved issues:**
- SEC-37 is unchanged: any signed-in user can still write `/api/clinic-services/` and `/api/practitioners/`.
- The appointment editor (an existing appointment) still reads services by discipline with the 5-minute cache, and offers none when the practitioner has no discipline, while the new-appointment window offers all. Not changed.
- `AppointmentView`, `AddRecurringAppointments` and `generateNewInvoice` keep billing's own query under the same React Query key `['clinic-services']`. This is older code, and the content now matches because the server honours the filter.
- The Clinic Setup services step uses the same form and hook but was not opened in a browser. Not tested in Safari, Firefox, Edge, on a phone, or in production.
- The disciplines of the practitioners and services in the Owner's own development database were not looked at (it is not touched without the Owner's go-ahead). The new notice names a mismatch when there is one.

**Regression risks:** any client that reads `count`/`results` from `/api/clinic-services/` (none found in the frontend or Android); the new appointment window's states (loading, failed, none, none for the discipline); editing services from Manage and Clinic Setup; the migration on deploy (run `migrate`; rollback note above).

---

## 2026-12-28 — Final manual checklist for the client's concerns 1 to 11 (documentation only)

**Status:** Pending (the Owner's manual checks; no code changed)
**Module / feature:** Client concerns of 2026-12-23, items 1 to 11: the manual checklist.

**Original behavior:** the checklist covered items 1 to 11 section by section, but nothing tied it to the client's combined PDF or set an order of work. Items 1 to 7 had no re-check after later work changed the same screens, and nothing listed what the client asked for that is not done or was done differently.
**Problem / requirement:** the Owner asked for a manual checklist of all eleven items in the client's combined list, `Malasakit 1-11 Concerns.pdf`, from each concern to its latest fix, saying what to check and how.
**Reason for the change:** one file to tick, in an order where each part leaves the data the next part needs, and a point-by-point record for the reply to the client.

**Files modified:**
- `docs/development/CLIENT_CONCERNS_2026-12-23_MANUAL_CHECKLIST.md`:
  - New Reference line; status line updated.
  - New "Final round" section with the order of work, and "Accounts you need" added to Before you start.
  - Four re-check boxes for items 1 to 7: the staff form, which item 9 changed; an online booking with a consent form on, never run before; tabs; the photo in the Diary's staff picker.
  - New closing section mapping every point of the PDF to its boxes, with what is not done or done differently, and the client's 14 testing requirements to the boxes that show each.
  - Found while reading it through: four boxes in 8.B and 8.D still named the **View sessions** button, which 8.F replaced with the package's Dashboard. They now point to the Dashboard's Sessions tab, with Superseded notes; I checked in the code that this tab shows the Closed and Booked, overdue labels.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:** none new. Gaps against the PDF, recorded in the checklist for the reply to the client:
- **Item 7:** an app page opened in a new tab still ends the session, by Owner decision.
- **8.C:** there is no patient sign-in. Partial matches still create a profile, and online bookings are saved as Initial.
- **Item 9, point 5:** R-31 is still open.
- **Item 8 training:** the video is not recorded, and manual screenshots are out of date.
- **Item 10:** Duplicate is not yet described in manual chapter 26.
- **Item 11:** outcome-measure questions do not get "Other".

**Tests executed:** none (documentation only). Checked by reading the code, not by running it:
- The labels the checklist names, for example "Select all branches", "Also managed by", "Include an “Other (please specify)” option", the `Created "<name>"` message with the server's "<name> Copy N" naming, "Can't find your discipline", "Your session has ended", "Okay, sign out", "Possible duplicate client" and "Welcome back".
- The clinic package form's fields (Package name, Description (optional), the services, Package price, Valid for (days, optional), Available to staff) and the order of the Manage → Clinical menu.
- The Add discipline button on the Disciplines page, the multi-select roles in the staff form, and where staff photos appear.

**Known limitations / unresolved issues:** the checklist has not been run. The re-check boxes for items 1 to 7 and every box of items 8 to 11 are unticked.
**Regression risks:** None (no code changed).

---

## 2026-12-28 — Client concern 8.G: the client's role table for packages is enforced field by field; "Adjust sessions" (Owner only, with a reason) is the only way to change a package's sessions; a package's invoice is changed only from the package screens

**Status:** Implemented (working tree; tested locally; not committed or deployed). This is the last part of item 8 to be built. By Owner decision (2026-12-26) the Owner confirms 8.A to 8.G once, after 8.G, so none of 8.A to 8.G is confirmed yet. The client's Phase 2 list (instalments, expiry notices, renewal, advanced reporting, promotional discounts, advanced cancellation and refund management) is not part of this work.
**Module / feature:** Private Package Sessions: who may do what with a package; the package history; a package's invoice in the general Invoices screens and API; the Edit package window and a new Adjust sessions window; user manual chapter 17 (text only).

**Original behavior:**
- Owner, Branch Manager, Front Desk **and Practitioner** could add a package and add or remove its appointments. Anyone who could edit a package could change its name, status, price, notes **and its session numbers**, and no reason was asked for a change to the sessions.
- A package's invoice and its payments were open to anyone signed in on the general Invoices screens and API (SEC-42). A Practitioner could read them there. Payments could be recorded, edited or removed there, the invoice's status changed and its lines edited, outside the package screens and with no line in the package's history. The Owner could also edit or delete a package payment there (8.E).
- The clinic packages list sent every signed-in user each package's price and regular total.

**Problem / requirement:** client report 8.G: "Package management should use Malasakit's existing role-based permissions", with this table, and "All package assignments, deductions, reversals, cancellations and financial adjustments should be recorded with the responsible user and timestamp." The client also lists 14 testing requirements, a User Manual update (navigation, package configuration, patient assignment) and a video guide with examples of unused sessions carrying over between clinical cases.

| Client's action | Administrator | Receptionist | Clinician | As built (2026-12-28) |
|---|---|---|---|---|
| Create or edit package templates | Yes | No | No | Owner and Branch Manager (8.A) |
| Assign packages to patients | Yes | Yes | No | Owner, Branch Manager, Front Desk. **A Practitioner no longer can** |
| View remaining sessions | Yes | Yes | Yes | Everyone who may open the client (unchanged) |
| Record payments | Yes | Yes | No | Anyone with the Invoices permission at Edit (by default Owner, Branch Manager, Front Desk, Finance), and only from the package |
| View financial information | Yes | Yes | Restricted | The same permission. A clinician gets no price, amount, payment or invoice |
| Process refunds | Authorised only | No | No | Owner only (8.E) |
| Adjust session balances | Authorised only | No | No | Owner only, with a reason: the new **Adjust sessions** |

**Reason for the change:** see ADR-024. The table says who may assign, view, pay, refund and adjust, but not who may rename, re-price or cancel a package already given to a client; the Owner decided that (see "Business rules and decisions"). The rights are checked on the server, field by field. The screens only follow them, so a hidden button is never the only protection.

**Files modified:**
- `backend/apps/patients/services/package_access.py` — the three role lists (add and use: Owner, Branch Manager, Front Desk; rename and status: Owner, Branch Manager; price and sessions: Owner), who may see a clinic package's price, the plain-words refusal messages, and the package-invoice helpers (`is_private_package_invoice`, `refuse_package_invoice_change`, `hide_package_invoices`, `PackageInvoiceGuard`).
- `backend/apps/patients/package_views.py` — who may call each action; an ordinary edit now drops every value that equals the saved one and then checks who may change what; the new `adjust-sessions` action (Owner only).
- `backend/apps/patients/package_serializers.py` — `PackageSessionAdjustInputSerializer` (the whole list of services with quantities, and a required reason); a clinic package's `price` and `regular_total` are left out for a person who may not see them.
- `backend/apps/patients/services/package_service.py` — new `adjust_sessions`; `update_package` no longer changes the services; the items of a package and the package list are read in a stated order (see "Found while testing").
- `backend/apps/patients/models.py` and `migrations/0049_package_sessions_adjusted_action.py` — "Sessions Adjusted" is a choice of the history's action. The migration is state-only (`sqlmigrate` prints no SQL).
- `backend/apps/billing/views.py` and `serializers.py` — a package's invoice, its payments and its lines are left out for a person who may not see the money and are refused for every change from these screens; the invoice row says `is_private_package_invoice`.
- Tests: new `test_package_adjust_sessions.py`, `test_package_invoice_guard.py`, `test_package_permissions.py`, `test_package_audit.py`, `test_package_acceptance.py` (the client's 14 checks); `test_package_dashboard.py` gained `OrderIsStatedTests`; the 8.A to 8.F modules `test_private_package_api.py`, `test_private_package_assignment.py`, `test_package_templates.py`, `test_package_billing.py` and `test_package_session_tracking.py` were updated where a Practitioner used to be allowed.
- `frontend/src/features/patients/privatePackageRights.ts` — new, pure: who may do what (the same lists as the server), what the Edit window may send, and the Adjust sessions checks and wording.
- `frontend/src/features/patients/components/AdjustPackageSessionsModal.tsx` — new window (Owner only).
- `frontend/src/features/patients/components/PrivatePackageModal.tsx` — the Edit package window follows the person's rights: read-only fields with a hint, an **Adjust sessions** button for the Owner.
- `frontend/src/features/patients/components/PrivatePackageDashboard.tsx`, `pages/PatientPrivatePackagesPage.tsx` — Add and Edit appear only for the roles allowed; Adjust sessions on the Owner's dashboard.
- `frontend/src/features/appointments/components/AppointmentPrivatePackageCard.tsx` — a read-only reading for a person who may not add the appointment to a package.
- `frontend/src/features/patients/privatePackages.api.ts`, `privatePackageHistory.ts`, `privatePackageDashboard.ts`, `packageTemplates.api.ts`, `packageTemplates.helpers.ts` — the Adjust call, the new history entry, and an optional clinic package price.
- `frontend/src/features/manage/pages/clinical/ClinicPackages.tsx` — no Price column when the server sent no price.
- `frontend/src/types/billing.ts`, `features/billing/Invoices.tsx`, `features/billing/components/InvoiceDetailModal.tsx` — a **Private package** badge; no Edit, Delete, Add Payment, Mark as Paid or Edit Invoice on a package's invoice (print and e-mail stay).
- `frontend/tests/package-permissions.test.mjs` — new, 48 tests: 43 on who may do what and the Adjust sessions rules (including a parity test that reads the server's role lists) and 5 source guards that keep a package's invoice read-only on the Invoices screens.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` — text only (`manual-registry.ts` was not touched).

**Frontend changes:**
- **Edit package window:** Front Desk can change only the notes (the other fields are read-only with the sentence "Only an Owner or Branch Manager can rename, cancel, complete or reopen a package"). A Branch Manager can also rename and set the status. Only the Owner can change the price. The services are read-only for everyone and show an **Adjust sessions** button for the Owner.
- **Adjust sessions window (Owner):** each service with its sessions "used" (completed plus booked) beside the new number; the number cannot go below the used count (the field says why); a service with sessions in use has its remove button turned off, with a tooltip saying why; a service can be added (turned-off services are not offered); a **Reason** is required (500 characters) with the hint "Everyone who can open this package can read the reason, so keep amounts and payment details out of it." The window shows a one-line summary before saving. Escape closes only the top window.
- **A Practitioner** sees a package read-only: no Add, Edit, Adjust, Dashboard money, payments or prices (8.F), and on the Diary's appointment card the sentence "This patient has an active package. Front desk, a Branch Manager or the Owner can add this appointment to it."
- **History tab:** a Sessions Adjusted entry lists what changed (added, removed, from → to), the reason, who and when (12-hour time), under the Sessions chip.
- **Invoices screens:** a package's invoice shows the **Private package** badge and can be opened, printed and e-mailed, but has no Edit, Delete, Add Payment, Mark as Paid or Edit Invoice; the line says to use the client's Private Package Sessions page.
- **Clinic Packages (Manage):** the Price column and the price in the form are absent for a person who is neither Owner nor Branch Manager and cannot record payments.
- **User manual:** chapter 17 now says who may add, edit, rename, re-price, adjust, pay and refund, adds the Adjust sessions steps, and says a package's invoice is changed only from the package. Screenshots 17.x still show the older windows.
**Backend changes:** see the files above.
**Database / migrations:** `patients.0049_package_sessions_adjusted_action` (state-only; no SQL; no data changes). `makemigrations --check --dry-run` finds no further changes.
**API / data contract:**
- **New** `POST /api/private-packages/{id}/adjust-sessions/` (Owner only; anyone else gets HTTP 403). Body: `{"items": [{"service": id, "quantity": n}, ...], "reason": "..."}` with the **whole** list of services. HTTP 400 for: no reason (or over 500 characters), no list, a quantity below 1, a service listed twice, a quantity below the sessions used, a service with sessions in use left out, a service of another clinic or one that is turned off and not already in the package, and "Nothing was changed." Returns the package row. Writes one `SESSIONS_ADJUSTED` history entry with `changes.items = {added, removed, quantity_changed:[{service, from, to}]}`, the reason, the user and the time.
- `PATCH /api/private-packages/{id}/`: `title` and `status` need Owner or Branch Manager; `price` needs the Owner; `notes` need Owner, Branch Manager or Front Desk; `items` need the Owner and are then refused with HTTP 400 pointing to Adjust sessions, **unless** the list equals the saved one (an older screen that sends everything back). Any value equal to the saved one is dropped before the check.
- `POST /api/private-packages/` and adding or removing an appointment: Owner, Branch Manager, Front Desk; a Practitioner gets HTTP 403.
- Clinic packages list/detail: `price` and `regular_total` are absent for a person who is neither Owner/Branch Manager nor holds the Invoices permission at Edit.
- `/api/invoices/`, `/api/invoice-items/`, `/api/payments/`: a **package's** invoice (and its lines and payments) is absent from lists and answers HTTP 404 for a person without that permission; for everyone else every change (create or edit a payment, mark paid, update status, create version, add or edit a line, delete) answers HTTP 403 with "This invoice belongs to a Private Package Session. Record payments, refunds and changes from the client's Private Package Sessions page, so they are kept in the package's history." Reading, printing and `send_email` are allowed. The invoice row carries `is_private_package_invoice`. Ordinary invoices behave as before. The invoices list, its statistics and the outstanding list leave package invoices out for a person without the permission.

**Business rules & decisions** (the first group is the Owner's answers of 2026-12-28; the second is for the Owner to confirm):
- **Who may change an existing package** (Owner's answer): Front Desk, notes only. Branch Manager, also the name and the status (cancel, complete, reopen). **Owner only: the price and the session numbers**. Refunds and "Lower what is owed" stay Owner only.
- **Invoices API** (Owner's answer): the rule covers **package invoices only**. A package's invoice and payments are seen only by people who may record payments and are changed only from the package screens, so every change lands in the package history. Ordinary invoices are not touched. **SEC-41 stays open for ordinary invoices** and needs its own billing-permissions release; **SEC-42 is closed for package invoices.**
- **Adjust sessions changes the quantity of a service and nothing else**: not the price, the invoice or the appointments. If the amount owed should change, the Owner uses "Lower what is owed" (8.E), which is a separate action with its own reason.
- **For the Owner to confirm:**
  1. **A Practitioner can no longer add a package, add or remove an appointment on a package, or edit its notes.** The client's table says a clinician only views balances. A completed appointment still uses its session when a clinician saves the clinical note (that is the system's own step, not a package edit).
  2. **A clinic package's price and regular total are hidden** from a person who is neither Owner nor Branch Manager and cannot record payments. Superseded (2026-12-28, 8.G): 8.F item 7 left them visible to everyone signed in.
  3. **The audit view is each package's History tab.** There is no new clinic-wide audit screen; advanced reporting is Phase 2.
  4. **A payment on a package's invoice cannot be edited or deleted**, even by the Owner. A wrong payment is corrected with a refund (Owner only), so the money trail stays whole. Superseded (2026-12-28, 8.G): in 8.E the Owner could edit or delete a package payment through the general Payments API.
  5. **A Branch Manager's default Manage → Clinical permission is "view"** (the 8.A known limit), so a Branch Manager keeps Clinic Packages only after the Owner gives Edit in Permissions.
  6. **An older screen that sends every field back** keeps working: a value equal to the saved one is ignored; a real change to a field the person may not change is refused.
  7. **The reason of an adjustment is readable by clinicians** (it is a session entry, not a money entry), which is why the window asks to keep amounts out of it.
  8. **Reports that add up all payments** (the Reports module, not the Invoices screens) still include package payments in their totals; no package is named there.

**Found while testing, and fixed:**
- **Order of a package's services** (found by the full `apps.patients` run, not by a screenshot): Django drops a model's default ordering on a query that groups, so the services of a package built from a clinic package came back in a different order. Fixed with an explicit order in `with_balances`; `OrderIsStatedTests` (3 tests) holds it.
- **Typing a number below the minimum in the Adjust window showed no message** (found in the browser): Chrome's own form check stopped the submit before the app's message could appear. The form now uses `noValidate`, like `PackageMoneyForms.tsx` and the password pages, so the app's sentence shows.
- **The reason is readable by clinicians** (found while reviewing the History tab as a Practitioner): a hint under the reason field now says so.
- **The invoice window still offered Edit Invoice on a package's invoice** (found by reading the final browser screenshots, not by a check: my earlier browser check looked only for Add Payment and Mark as Paid). The server would have refused the save, but the button should not be there. Fixed in `InvoiceDetailModal.tsx` (the button and its edit window are not offered for a package's invoice) and held by 5 source-guard tests; the browser check now looks for it too.
- **Two deliberate breaks were not caught on the first run** (B10 "Adjust sessions needs no reason" and B11 "a reason of any length is accepted"): the input serializer also checks the reason, which hid the service's own rule. Four tests now call the service directly (`TheServiceHoldsTheReasonRuleItselfTests`), and both breaks are caught on the re-run.

**Tests executed** (2026-12-28; from `backend/` unless noted; `REDIS_URL= DB_NAME=pms_c8g_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test <app> --noinput --keepdb`; scratch databases, scratch servers and synthetic data only, nothing ran against `cms_DB` or production):
- `apps.patients` (the whole app) → **Ran 671 tests in 415.261s, OK** (run last, on the final source; an earlier full run, before the 4 service-level tests were added, was 667 tests, OK).
- `apps.billing` → **Ran 95 tests in 109.988s, OK**.
- `python manage.py check` → **System check identified no issues (0 silenced)**; `python manage.py makemigrations --check --dry-run` → **No changes detected**; `sqlmigrate patients 0049` → no SQL.
- New backend modules (tests in each): `test_package_adjust_sessions` 34, `test_package_invoice_guard` 18, `test_package_permissions` 23, `test_package_audit` 23, `test_package_acceptance` 15, and 3 added to `test_package_dashboard`. `test_package_acceptance` keeps a map from each of the client's 14 checks to the test classes behind it and fails if one of them disappears.
- Frontend (from `frontend/`): `npx tsc -p tsconfig.app.json --noEmit` → exit 0; `npm test` → **547 of 547 passed** (114 suites; this includes other sessions' tests); `npm run build` → **built in 10.50s**, exit 0; eslint on the 16 touched source files and the new test file → **7 problems, all in `Invoices.tsx` (3 errors, 2 warnings) and `InvoiceDetailModal.tsx` (2 errors) and all there before 8.G** (I compared them with the committed file); the other 14 files have none.
- **Deliberate breaks, on scratch copies of the code** (the live files were never edited): I broke one rule at a time and ran the tests that should notice. First run: **59 of 61 caught** (33 backend, 25 frontend, 3 that make the server and the screen disagree). The two that were not caught are described under "Found while testing"; after the 4 service-level tests were added both are **caught** on a re-run, so **61 of 61**. A separate set of 8 breaks to the Invoices screens' source guards (the Edit Invoice button, Edit and Delete in the list, the badge and so on) were **8 of 8 caught** (my first version of one was malformed and was redone). After each run the copy was compared with the live file by checksum: **unchanged: yes** for all 8 backend and frontend files, and the second copy was restored byte for byte.
- **Browser** (headless Chrome over the DevTools protocol; scratch stack on ports 8100 and 4600; synthetic data; Front Desk, Owner, Practitioner, Branch Manager and read-only user in five browser profiles): **102 of 102 checks passed** on the final source, after the Edit Invoice fix. They cover the Practitioner (no Add, Edit, Adjust or money on the list; every package change refused by the API with no money in the reply; the invoices page without package invoices; the Diary card read-only), front desk (notes only; add and remove an appointment; a payment recorded from the package; package invoices without Edit, Delete, Add Payment, Mark as Paid or Edit Invoice; the ordinary invoice unchanged), a Branch Manager (rename and cancel; price read-only), the Owner (price; Adjust sessions with its floor, reason and history entry; the package invoice and the API refusing every change), a read-only user, Clinic Packages with and without the price, a Practitioner's history after money has moved, and the Adjust sessions window at 1280 px and at 390 px (it fits with no sideways scroll). I looked at the screenshots of the final run. An earlier run of 101 checks did not look at the Edit Invoice button.
**Known limitations / unresolved issues:**
- **SEC-41 (open for ordinary invoices):** the general invoices and payments API still checks only that the caller is signed in for an ordinary invoice. It needs its own billing-permissions release (the Invoices permission at View to read and Edit to change). Recorded in the roadmap.
- Not tested: Safari, Firefox and Edge; a real phone; production; the Finance role and a permission group that changes who may see the money (backend tests cover both, not a browser); an older cached frontend against the new backend in a browser (backend tests cover the older screen's payload); two backend workers.
- No video was recorded; the six-step script for the client and the video guide's script are in `CLIENT_CONCERNS_2026-12-23.md` and `features/private-package-video-guide.md`.
- The user manual's screenshots of the Edit package window and the Invoices screens show the older windows and need re-capturing.
**Regression risks:** every package action is stricter, so a clinic that let a Practitioner add packages now needs a Front Desk user, a Branch Manager or the Owner to do it (nothing already saved is changed; there is no data migration); any script that edited a package's invoice or payments through `/api/invoices/` or `/api/payments/` now gets HTTP 403; a clinician's Invoices list, statistics and outstanding list no longer count package invoices; `update_package` no longer accepts `items` (the screens use Adjust sessions); the services of a package are read in a fixed order.

---

## 2026-12-27 — Client concern 8.F: a package dashboard (services, sessions, appointments, payment and history in one window) and package prices and payments hidden from clinicians

**Status:** Implemented (working tree; tested locally; not committed or deployed). Of the rest of item 8: 8.G (the client's role table in full, manual session adjustments and the audit view) is **Proposed** and not built. Superseded (2026-12-28): 8.G is now built; see the 8.G entry above. By Owner decision (2026-12-26) the confirmation of 8.A to 8.F is deferred until 8.A to 8.G are all done. The points under "For the Owner to confirm" are my choices and are not yet confirmed.
**Module / feature:** Private Package Sessions: a new dashboard window on the patient's packages page; the package serializer and views (a new `package_access` module decides who is sent the money); the Add and Edit package window; user manual chapters 17 and 34 (text only).

**Original behavior:** a package row had two buttons for detail, **View sessions** (a table of the appointments that use it) and **Edit History** (a list), and nothing showed the services, the balances per service, the payment and the history together. The list did not show the purchase date or the expiry. A Practitioner was sent every package's price, invoice number and figures, payment status, amount owed and refunded, and the whole payment history (from the list, the detail and the payments window), and could change a package's price.
**Problem / requirement:** client report 8.F: under Patient Profile → Packages authorised staff should see the package name and purchase date; the included services and allocations; completed and remaining sessions per service; package status and expiry; payment status and outstanding balance; the appointments that use the package; and the history of deductions, reversals and adjustments. Receptionists manage assignments and payments according to their permissions. "Clinicians should be able to view relevant session balances without requiring access to unnecessary financial information." The Owner agreed on 2026-12-23 that a Practitioner gets "view balances only, no prices".
**Reason for the change:** see ADR-023. One window per package gathers the seven things the client listed and replaces the two row buttons. The money is left out of the reply by the server, not hidden by the screen, so a clinician's browser never receives it.

**Files modified:**
- `backend/apps/patients/services/package_access.py` — new: the one question "may this person record payments?" (`invoices: edit`), the ten money fields, the three money history actions, and `without_money`, which scrubs a history.
- `backend/apps/patients/package_serializers.py` — `money_visible` on a package; `to_representation` drops the money fields unless the view said the person may see them (closed by default, so a serializer used on its own leaks nothing).
- `backend/apps/patients/package_views.py` — the serializer context carries the answer; reading the `payments` action now needs `invoices: edit`; `history` is scrubbed for a person who may not see money; a package edit that changes the price is refused for that person (the same price sent back is dropped quietly).
- `backend/apps/patients/test_package_dashboard.py` — new, 48 tests.
- `backend/apps/patients/test_package_billing.py` — `_login` now returns the user it signs in; one 8.E test replaced (see Superseded below).
- `frontend/src/features/patients/privatePackages.api.ts` — `money_visible`; the money fields are optional in the type.
- `frontend/src/features/patients/privatePackageDashboard.ts` — new pure helpers (who sees money, the dates, the per-service rows, the history chips, the refresh key, the tab keys).
- `frontend/src/features/patients/privatePackageHistory.ts` — a package created with no price in its entry reads `Package "X" created.`, never "₱0.00".
- `frontend/src/features/patients/packageTemplates.helpers.ts` — the clinic-package drop-down line leaves the price out for a person who may not see it.
- `frontend/src/features/patients/components/PrivatePackageDashboard.tsx`, `PackageSessionsSection.tsx`, `PackageHistorySection.tsx` — new.
- `frontend/src/features/patients/pages/PatientPrivatePackagesPage.tsx` — the package title and a **Dashboard** button open the window; "Purchased …" and "Valid until …" under the title; per-service "N left of M"; the Price / Payment column and the intro's payment sentence are hidden when no package carries money.
- `frontend/src/features/patients/components/PrivatePackageModal.tsx` — no price field and no template price for a person who may not see money; a new hint under Notes.
- **Deleted:** `PrivatePackageSessionsModal.tsx` and `PrivatePackageHistoryModal.tsx` (their content became the dashboard's two tabs; nothing else imported them).
- `frontend/tests/package-dashboard.test.mjs` — new, 35 tests; `frontend/tests/package-templates.test.mjs` — one test added.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` and `Chapter34.tsx` — text only (`manual-registry.ts` was not touched).

**Frontend changes:**
- **Dashboard window** (opened from the package title or the Dashboard button; Escape or a click outside closes it, and Escape is left to the payments window while that is open): the package's name, patient, purchase date, valid-until date, invoice number (money users) and status badge; a hint for a Pending or Expired package; the four session tiles (Purchased, Completed, Booked, Remaining) and a bar; **Services in this package** (each service's Allocated, Completed, Booked and Remaining); a **Payment** section (payment status, Price, Paid, Still owed, and Refunded or the invoice number, with **Record payment** and **Payments and refunds** for those who may); and two tabs, **Sessions** (appointments by clinical case, then one line per appointment) and **Edit History** (chips All, Sessions, Payments, Changes with counts; times in 12-hour form). The window reads the live package row, so a payment recorded from it shows at once.
- **Narrow screens:** below 640 pixels the services and the appointments are shown as cards, so nothing needs a sideways scroll.
- **Package list:** "Purchased Dec 27, 2026" and "Valid until Jan 26, 2027" under the title, each service as "3 left of 6" with "2 completed · 1 booked", and a **Dashboard** button next to **Edit**. The old **View sessions** and **Edit History** buttons are gone.
- **A person who may not see the money** gets the same window without the Payment section (a short note says the front desk and Branch Manager handle prices and payments), no Payments chip, no Price / Payment column, no price field when editing, and no price in the "Clinic package" drop-down or below it. A package the clinic's rule holds back still reads Pending with its reason (no amount).
- **User manual:** chapter 17 (17.2, 17.6, 17.7, summary) and chapter 34 describe the dashboard and what a clinician sees. Screenshots 17.2 and 17.6 still show the old screens.
**Backend changes:** see the files above.
**Database / migrations:** None. `makemigrations --check --dry-run` finds no changes.
**API / data contract:**
- A package row gains `money_visible` (true or false). When it is false the row carries **none** of `price`, `invoice`, `invoice_number`, `invoice_status`, `invoice_total`, `invoice_amount_paid`, `invoice_balance_due`, `payment_status`, `outstanding_amount`, `refunded_amount`. `package_status` and `payment_block_reason` are always sent.
- `GET /api/private-packages/{id}/payments/` now needs `invoices: edit` (a Practitioner or read-only user gets HTTP 403). Recording, refund and adjust are unchanged.
- `GET /api/private-packages/{id}/history/` leaves out `PAYMENT_RECORDED`, `REFUND_ISSUED` and `BALANCE_ADJUSTED` entries, and the `price` inside any other entry, for a person who may not see money; an edit whose only change was the price is left out.
- `PATCH /api/private-packages/{id}/` with a different `price` answers HTTP 403 for that person; the same price sent back is accepted and ignored.

**Business rules & decisions** (the first group follows the client's list; the second is for the Owner to confirm):
- **The seven things listed are all in the dashboard:** name and purchase date; included services and allocations; completed and remaining sessions per service; package status and expiry; payment status and outstanding balance; the appointments that use the package; the history of deductions, reversals and adjustments.
- **Who sees the money is one question:** may this person record payments (the `invoices: edit` permission, which the Owner manages in Permissions)? By default yes for the Owner, Branch Manager, Front Desk and Finance; no for a Practitioner and a read-only user. A person with two roles gets the wider one, and a permission group is respected.
- **Receptionists** (Front Desk) record payments and add or edit packages according to their permissions, as before. **Clinicians** keep reading the session balances, status, expiry, appointments and session history.
- **For the Owner to confirm:**
  1. **The money rule is the permission to record payments**, not a fixed list of roles. A Branch Manager whose permission group lacks `invoices: edit` would also lose the money; the Owner can change who has it in Permissions.
  2. **A clinician still sees a package the clinic's rule holds back as Pending, with the reason in words** ("must be fully paid…" or "needs a first payment"), because they must know why it cannot be used. No amount is shown.
  3. **Reading the payments window now needs `invoices: edit`.** Superseded (2026-12-27): in 8.E anyone who could open invoices could read it, which let a Practitioner read every payment and refund.
  4. **A clinician cannot change a package's price** (403 with a plain sentence), but an older screen that sends the unchanged price with every edit still works (the price is ignored). A clinician can still edit the notes, add a package from a clinic package, and add appointments to a package, as before; 8.G may narrow that. Superseded (2026-12-28, 8.G): a Practitioner can no longer do any of these three; they only view a package.
  5. **One window replaces two buttons.** "View sessions" and "Edit History" are now the dashboard's two tabs. It is a window, not a page, because a page needs a new route in `App.tsx`, which holds your uncommitted work.
  6. **The Notes placeholder changed** from "Terms agreed with the patient, payment arrangement, etc." to "Anything the team should know about this package.", with a hint that everyone who can open the package reads its notes, so amounts and payment details stay out of them.
  7. **Clinic package prices are still sent to anyone signed in** by the clinic-packages list (the same as Clinic Services prices); only the Add-package window leaves them out for a clinician. Option: also remove the price from that list for a person who may not see money (it would change Manage → Clinic Packages for a Branch Manager without `invoices: edit`).
  8. **On a narrow screen** the services and the appointments are cards, not tables.

**Tests executed** (2026-12-27; from `backend/` unless noted; `REDIS_URL= DB_NAME=pms_c8f_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test <module> --noinput --keepdb`; scratch database, scratch servers and synthetic data only, nothing ran against `cms_DB` or production):
- `apps.patients.test_package_dashboard` → **48 tests OK**: the client's seven points 12, receptionist 5, clinician view 13, who sees the money 7, fail-closed 4 (two of them added after the deliberate-breaks run, below), the history filter on its own 7.
- The whole `apps.patients` → **550 tests OK** (the 502 from 8.E plus the 48 new; one 8.E test was replaced, not added) in 290 seconds; `apps.billing` → **95 tests OK**. Run on the final code, after the last backend edit (the two added tests). Other apps were not re-run: no code outside `patients` changed.
- `python manage.py check` → **System check identified no issues (0 silenced)**; `python manage.py makemigrations --check --dry-run` → **No changes detected**.
- Frontend (from `frontend/`): `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the eleven touched files and the two manual chapters → exit 0, no output; `npm test` → **499 of 499** (35 in the new `tests/package-dashboard.test.mjs` and one added to `tests/package-templates.test.mjs`; the rest include other sessions' tests); `npm run build` → `✓ built in 10.09s`.
- **Deliberate breaks, on scratch copies of the code** (the live files were never edited; their SHA-256 was identical before and after): 17 backend and 10 frontend. The frontend tests caught **10 of 10**. The backend tests caught **15 of 17** the first time. The two that got through were "`refunded_amount` is left out of the fields hidden from a clinician" and "refunds and balance adjustments are not treated as money history": my tests read their expectations from the constants they were checking, so a field or action forgotten in the constant went unnoticed. I wrote both lists out in the tests, added a test that every money-looking field of the package reply is in the hidden list (so a money field added later cannot be forgotten) and one that the three history actions are the ones the money screens write, and re-ran those two breaks: **both are now caught** (`caught 2 of 2`). The other 15 were not re-run against the two added tests.
- **Browser** (headless Chrome over the DevTools protocol; scratch stack on ports 8100 and 4600; synthetic data; front desk, Owner, Practitioner and read-only user in four browser profiles): **93 of 93 checks pass** on the final page (run again after the last layout change). They cover the list (purchase and expiry dates, per-service balances, price and payment for front desk, the old buttons gone); the dashboard for front desk (tiles 8, 3, 1, 4; the services table; Partially paid ₱8,000.00, ₱3,000.00 paid, ₱4,500.00 owed; four appointments with practitioner and case, grouped by case; the history chips and entries in words, including a deduction, a reversal and its reason, a payment and an adjustment); recording a ₱500 payment from the dashboard with the dashboard following it without a reload; Escape ignored while the payments window is open and closing it afterwards; the Owner opening the payments window from the dashboard; the Practitioner (no ₱ anywhere, no Price / Payment column, no Payments chip, no price in the history, no price field when editing, notes saved with the price unchanged, no price in the clinic-package drop-down or below it) and the same Practitioner calling the API directly (no money fields, payments 403, history without money, a price change 403 and the same price 200); a package the clinic's rule holds back (Pending, with its reason and no amount for a clinician; with the amount for front desk); a read-only user; the right arrow key moving between the tabs; and 1280, 1024 and 390 pixel screens with no sideways scroll inside the window.
- **What looking at the screenshots found, all fixed before the final run:** the "Clinic package" drop-down showed each price to a clinician (found by a check; fixed in `templateOptionLabel`, with a unit test); at 390 pixels the services table and the appointments table needed a sideways scroll to reach the key numbers (now cards); the service lines in the list wrapped unevenly (now name, then "N left of M", then the detail); the invoice number wrapped in its tile; and a tab or chip count read "Sessions4" to a screen reader (a space was added). The earlier runs also stopped on mistakes in my own script (headings that the page draws in capitals, a button label, a selector), not on faults in the application.
- **Not run:** Safari, Firefox and Edge; a real phone; production; the Branch Manager and Finance roles in a browser (backend tests cover them), and a permission group that changes who sees the money in a browser (backend tests cover it); an older cached frontend against the new backend; two backend workers; the whole-project `npm run lint`.
**Known limitations / unresolved issues:**
- **SEC-42 (found, not fixed):** the general invoices and payments API (`/api/invoices/`, `/api/payments/`) checks only that the caller is signed in, so a Practitioner can still read a package's invoice and payments there, outside the package screens. It is the same family as SEC-41 and belongs with 8.G. Superseded (2026-12-28, 8.G): closed for package invoices (a package's invoice and payments are hidden from a person who may not see the money and refused for every change from these screens); SEC-41 stays open for ordinary invoices.
- A Practitioner can still add a package from a clinic package, edit its notes and quantities, and add appointments to it (8.G may narrow this). Superseded (2026-12-28, 8.G): narrowed; a Practitioner can no longer add a package, edit it or add appointments to it.
- The user manual's screenshots 17.2 and 17.6 show the old list and the old Edit History window and need re-capturing.
- An older cached frontend against the new backend shows a clinician's package list without prices (`₱NaN`) until the page is reloaded; nothing is leaked. I did not open one.
- Not tested in a browser other than Chrome, on a real phone, or on production.
- **Process note:** while removing the old modals I ran `git rm --cached` on one untracked file by mistake. It failed harmlessly (the file was not tracked) and I checked afterwards that nothing is staged and nothing is stashed; I will not run git index commands.
**Regression risks:** every package row now passes through one more step (the serializer's `to_representation`) and `money_visible`; the list page, the edit window, the payments window and the appointment card read the money fields as optional; the history reply is scrubbed for a clinician; reading the payments window is stricter than in 8.E. A clinic whose people are all Owner, Branch Manager or Front Desk sees no difference except the new dashboard.

---

## 2026-12-27 — Client concern 11: an "Other (please specify)" choice with its own text box on Multiple Choice, Check Boxes and Dropdown fields

**Status:** Implemented (working tree; tested locally; not committed or deployed). Work started 2026-12-26 and finished 2026-12-27. This is the last item in the client's items 10 and 11 PDF. Waiting for the Owner's confirmation of the item, and of the choices listed under "Business rules & decisions".
**Module / feature:** Manage → Clinical → Note Templates (the builder) and every screen that fills in, shows, prints or emails a clinical note: frontend `clinical-template` and `appointments`; backend `clinical_templates` (printing).

**Original behavior:** a Multiple Choice, Check Boxes or Dropdown field offered only the options its author typed in the builder. A person who needed another answer had no place to write it, and the author had to add a separate Text field next to the choice. Separately, a printed note (`print_note` and `print_note_html`) showed each chosen option by its saved value, the code the builder makes from the label (for example `requires_mobility_assistance`), not by its label.
**Problem / requirement:** client item 11 (Feature Enhancement, Medium): (1) the author can turn on "Other (please specify)" for these three field types; (2) a text box appears when Other is picked; (3) it is hidden when Other is not picked; (4) the typed text is saved together with the picked response; (5) the response appears in saved notes and in exported documents. "This should also apply to other customisable templates where these field types are available."
**Reason for the change:** ADR-022. The picked choice and its text are one value inside the field's own answer, so they cannot drift apart. Autosave, copy-forward, version history, the audit history, print and email already carry a field's answer, so they needed no new storage and there is no migration. The printing fix (labels instead of codes) had to be made in the same change, because "Other: text" has to read next to readable choices.

**Files modified** (item 11 only):
- `frontend/src/features/clinical-template/otherOption.helpers.ts` — new: the one rule for an Other answer (the marker, the text, the wording, the required-answer check, the Check Boxes list helpers, `safeOptionValue`). No React in it, so it is tested on its own.
- `frontend/src/features/clinical-template/field-components/OtherTextInput.tsx` — new: the text box ("Please specify"). It grows with the text, takes focus only when the person has just picked Other, and is plain text when the form is read-only.
- `frontend/src/features/clinical-template/field-components/RadioGroup.tsx`, `CheckboxGroup.tsx`, `SelectInput.tsx` — an optional `allowOther`; the extra last choice and its box.
- `frontend/src/features/clinical-template/components/DynamicFormRenderer.tsx` — hands `allowOther` to the three components.
- `frontend/src/features/clinical-template/components/TemplateBuilder.tsx` — the tick box, the preview row, dropping the setting when the type changes, a safe code for new options. `FieldSettings` is now exported so it can be tested.
- `frontend/src/types/clinicalTemplate.ts` — `allowOther?: boolean` on a field.
- `frontend/src/features/clinical-template/components/ViewClinicalNoteModal.tsx`, `frontend/src/features/appointments/components/ClinicalNotesTab.tsx` — read an Other answer as "Other: text" and a choice by its label.
- `frontend/src/features/clinical-template/pages/NoteEditor.tsx` — the older page: a required choice answered only with a blank Other is refused.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter26.tsx` — one sentence in the public manual (text only).
- `backend/apps/clinical_templates/choice_answers.py` — new: the same rule in Python, for printing.
- `backend/apps/clinical_templates/views.py` — `print_note` (and so `print_note_html`) prints a choice by its label and the Other text; the printout of a note whose template was deleted decodes Other too. (The same file holds item 10's `duplicate` action.)
- `backend/apps/clinical_templates/testdata/choice_answer_cases.json` — new: one table of 17 cases that both the Python tests and the frontend tests read, so the two copies of the rule cannot drift apart.
- `backend/apps/clinical_templates/test_other_option.py` — new, 20 tests. `frontend/tests/other-option.test.mjs` — new, 80 tests.
- Docs: this entry; `ARCHITECTURE.md` (ADR-022); `FEATURES.md`; `CLIENT_CONCERNS_2026-12-23.md` and its manual checklist (item 11); `PROJECT_STATUS_AND_ROADMAP.md`.

**Frontend changes:**
- *Builder* (Manage → Clinical → Note Templates → Edit Template): a Multiple Choice, Check Boxes or Dropdown field has a tick box under its option list, **Include an "Other (please specify)" option**, with the hint "It is always the last choice. When someone picks it, a text box opens for their own answer, and that text is saved and printed with the note." While it is ticked, a dashed row "Other (please specify)" shows how the choice will look. Other field types do not offer it, and changing a field to one of them drops the setting.
- *Note forms:* "Other (please specify)" is the last choice. Picking it opens a one-line box ("Please specify") right under the choice (under the list for a Dropdown, full width), with the cursor already in it. The box grows when the text is long. Picking another option (Multiple Choice, Dropdown) or unticking Other (Check Boxes) closes the box and drops the text; picking Other again opens an empty box. Reopening a saved note shows the text without taking the cursor.
- *Reading a note* (the feed card, a finalized note, the audit history, the print preview, the email window, copy-forward): the answer reads "Other: <text>" as plain text, with no marker and no input.
- *Older page* `/clinical-notes/:noteId`: a required choice field answered only with a blank Other is refused with "Please specify your answer for <field>".
- *Screens that no menu reaches today:* the View note window and the appointment's old Clinical Notes tab were changed so they stay correct if they come back (the patient notes page, which is not on any route, opens the View window). The Create, Edit and Preview-previous-note windows draw their forms through the shared renderer, so they follow without a change. See the limits.
**Backend changes:** printing only (see the files above). `print_note` prints the labels of the chosen options joined with ", ", Other last as "Other: <text>" (or "Other" when nothing was typed); `print_note_html` shows the same text, escaped. The server does not decode Other when it stores a note.
**Database / migrations:** None (`makemigrations --check --dry-run` → "No changes detected").
**API / data contract:**
- *Template* `structure`: a choice field may carry `"allowOther": true` (camelCase, like `helpText`). Absent means off. The builder never saves `false`. The server keeps `structure` as sent and does not check it, so no template endpoint changed.
- *Note* `content`: same shape as before. A choice answer keeps its type, a string (Multiple Choice, Dropdown) or a list of strings (Check Boxes), under the field's own id. An Other answer is one entry that reads `__other__:` followed by the typed text, for example `{"observations": ["alert", "__other__:Sleeps poorly"]}`; a bare `__other__` means picked with nothing typed.
- `GET /api/clinical-templates/notes/{id}/print_note/` and `.../print_note_html/`: a choice field's printed value is now the option labels (for example "Alert and oriented, Other: Sleeps poorly"). It was the saved codes.

**Business rules & decisions:**
- *Requirement (client item 11; the Owner asked for it to be built):* the five points above. Met as: (1) the builder tick box; (2) and (3) the box exists only while Other is picked; (4) one value holds the pick and its text; (5) the stored note, the print JSON and HTML, the email window, the history views and copy-forward all carry or show the text.
- *The rules as built:* the label is always "Other (please specify)" and cannot be renamed; it is the last choice and there is at most one per field; it works on exactly the three choice types and is ignored on any other type; a Check Boxes answer lists the ticked options in the order saved, then Other. The typed text is kept exactly as typed while the person is typing and trimmed only when shown. A builder option can never get the reserved code `__other__` (a label that would make it gets `option_...`); a clinic's own option called "Other" is an ordinary option and sits beside the built-in one. A Text Area that happens to contain `__other__:` is never decoded, because only the three choice types are decoded.
- *Superseded (2026-12-27):* a printed note showing a chosen option by its saved code. It now shows the label.
- *Choices of mine, not yet confirmed by the Owner:* (1) the **outcome-measure builder** (Outcomes) is not changed: its Single Choice and Multiple Choice questions are scored, and an "Other" has no score, so that is a separate decision; (2) one stored entry `__other__:<text>` and the fixed label (the alternatives, a second answer key beside the field or an object as the value, would need two keys kept in step or would break code that reads a value as text); (3) the text is optional: picking Other and typing nothing is allowed and prints "Other", and only the older page refuses it on a required field; (4) the printing change from saved codes to labels is visible on every printed note that has a choice field, not only on notes that use Other; (5) the text is dropped when Other is deselected; (6) a saved Other answer is still shown if the template later turns the option off, so nothing a clinician wrote is hidden; (7) changing a field's type to one without choices drops the setting, and changing it back does not bring it back.
- *Unchanged:* who may edit templates and notes; how a note is saved, versioned, finalized or audited; letters, consent forms and the booking portal have no Multiple Choice, Check Boxes or Dropdown fields of this kind (searched), so the clinical note builder is the only customisable template this applies to.

**Tests executed** (all run 2026-12-26 and 2026-12-27 on the working tree; synthetic data only):
- `python manage.py check` → "System check identified no issues (0 silenced)." `python manage.py makemigrations --check --dry-run` → "No changes detected".
- `python manage.py test apps.clinical_templates.test_other_option` → 20 tests, OK. They cover: the shared table of 17 cases (a plain choice by its label, several choices in saved order, Other alone, with text, with only spaces, Other among other choices coming out last, a saved value that matches no option kept as saved); a clinic's own option called "Other"; a field with no option list; the marker test; printing all three types as JSON and as HTML; labels, not saved codes; Other with no text; `<script>` in the typed text escaped in the HTML print; a note that still prints its Other answer after the template drops the option; a Text Area never decoded; a choice field with nothing chosen left out; a note whose template was deleted; the server saving and returning an answer exactly as sent; the flag saved, kept and removed on create and edit; Duplicate (item 10) keeping the flag and the copy staying independent.
- One app per command, `REDIS_URL=` empty: `apps.clinical_templates` → 149 tests, OK (129 before this item; the 33 print tests in `test_note_print` still pass after the print change). `apps.common` → 35 tests, OK. The other apps were **not re-run**: only `clinical_templates` imports the new module or reads a note's saved answers (searched). The log of that run shows two "Internal Server Error" lines; they come from older tests that provoke a server error on purpose (one was checked by running `test_s6_followup_templates_broadcast` alone: one line). My module logs none.
- Frontend: `npm test` → 463 tests, 463 pass, 0 fail (80 new in `tests/other-option.test.mjs`, also run alone: 80 of 80). They load the real modules through Vite and render the real components. They cover: the helpers over the same 17-case table as Python, with a check that the marker equals the one in `choice_answers.py`; the three field types with the option on and off (including "a template that never turned the option on looks exactly as before") and every handler (pick, type, untick, switch); read-only forms; the shared renderer; the builder's field settings (tick on writes `true`, untick removes the key, a type change drops it, a label that would equal the marker); and tests that read the source to check that every screen reading a choice answer uses the shared rule. `npm run build` (`tsc -b` then `vite build`) → OK, 4,678 modules transformed. ESLint on the 11 touched source files → 16 problems (15 errors, 1 warning), the same count in each file as before this item (ClinicalNotesTab 1, DynamicFormRenderer 4, TemplateBuilder 1, ViewClinicalNoteModal 2, NoteEditor 5, clinicalTemplate.ts 3); my two new source files and the three field components have none. The whole-project `npm run lint` was not run.
- *Deliberate breakages*, one at a time, on a **scratch copy**, so the running dev servers did not reload. Frontend: 32 changes to the helpers, the three field components, the renderer, the builder and the screens that read an answer; **all 32 were caught**. Three of them (the View screen showing the saved code, the appointment preview showing the saved code, the older page's required rule removed) are caught only by the tests that read the source, because those screens cannot be reached today. Backend: 10 changes (a marker that matches bare `__other__` text, the marker constant, the label lookup, the trim, Other not last, the deleted-template fallback, the print not decoding, decoding every field type, a raw list printed as it is, and the HTML escaping turned off); **all 10 were caught**. The live files were compared by hash before and after: unchanged.
- *Browser* (headless Chromium over the DevTools protocol; a scratch backend and dev server on unusual ports; a scratch database made from zero by `migrate` and seeded with synthetic users, a patient, a case, appointments and templates; the developer's own servers were not touched): **113 of 113 checks pass in one clean run** (editor 31, feed 26, audit history 7, builder 32, older page 9, console tour 3, Duplicate 5).
  - Editor: Other is offered last on the three types and nowhere else; the box opens with the cursor in it and typing lands without a click; it closes on another choice or untick; picking Other again opens it empty; the Dropdown's box is full width; long text grows the box; autosave stores exactly `__other__:<text>` (a Check Boxes list holds the ticked options plus one Other entry); reopening shows the text without taking the cursor; Finalize works.
  - Reading and printing: the feed card shows the text as plain text; the print preview shows it with no marker; `print_note` returns "Fatigued, Other: ..." for Check Boxes and "Other: ..." for the others, a plain choice prints its label, and a Text Area holding `__other__:` text prints as typed; `print_note_html` reads the same; copy-forward keeps Other answers; the email window shows the text; the audit history shows both versions.
  - Builder: the tick box appears only on the three types; ticking and unticking work and the preview row follows; a type change drops the setting; a new field with options and Other saves with plain option codes; the flag is never saved as `false`; reopening shows what was saved. Duplicate (item 10) keeps every flag, and the copy is independent.
  - Older page: a blank Other on a required field is refused with the message; typed text saves; an ordinary option replaces Other.
  - Console: no errors on any of these screens (only an older chart-size warning on the dashboard, unrelated).
  - One check in my first run of the feed script failed because the script read a textarea's text from `innerText` instead of its value. It was a mistake in the script, not in the app; the script was fixed and the whole set re-run from a freshly migrated database, which is the 113 of 113 above.
- Not run: any run against the development or production database; the whole-project lint; Safari, a phone or a screen reader; a real printer; the three unreachable screens listed below in a browser.

**Known limitations / unresolved issues:**
- **The outcome-measure builder is not changed** (see choice 1).
- **Screens that no menu reaches today could not be tried in a browser.** The View note window, the old Clinical Notes tab of an appointment and the patient's notes page (which opens the View window) are covered only by the shared-formatter tests and the tests that read the source. The Create, Edit and Preview-previous-note windows were not edited; they draw their forms through the shared renderer, which the browser runs covered. In the appointment view, the Clinical Notes tab now opens the case-resolution page instead.
- A page still running the old frontend does not know the marker, so during a deploy it can show the raw `__other__:` text of an Other answer, or no selection, until it is reloaded. The data is not lost. Not tested.
- Renaming or removing an option still leaves older saved answers pointing at the old code; they are shown as saved (pre-existing, unchanged).
- The older note page's `required` check never fails for an empty Check Boxes list (pre-existing, not changed).
- The label is fixed English text and cannot be renamed per field.
- The focus, the growing box and the layout are checked in the browser only; there is no jsdom in the frontend tests.
- The public manual (chapter 26) has the new sentence but no new screenshot.

**Regression risks:** every form that draws a Multiple Choice, Check Boxes or Dropdown field now passes one more property (off unless the template turns it on; tested to look as before); the **printed note** now shows labels instead of codes on every note with a choice field; the builder's option code is the old formula except for the reserved marker; `FieldSettings` is now exported; the older page's required check. **Deploy:** no migration; backend first, then the frontend. **Rollback:** redeploy the previous code. Notes that already hold an Other answer keep `__other__:<text>` in their saved content and older screens show it raw, and `allowOther` stays in the templates, where it is ignored; the printed note goes back to the saved codes. Nothing to reverse in the database.

---

## 2026-12-27 — Client concern 8.E: a package's payment status is kept apart from its package status; payments, refunds and "lower what is owed" are done from the package; the clinic chooses whether an unpaid package may be used

**Status:** Implemented (working tree; tested locally; not committed or deployed). Work started 2026-12-26 and finished 2026-12-27. Of the rest of item 8: 8.F and 8.G are **Proposed** and not built. By Owner decision (2026-12-26) the confirmation of 8.A to 8.E is deferred until 8.A to 8.G are all done. The points under "For the Owner to confirm" are my choices and are not yet confirmed.
**Module / feature:** Private Package Sessions: `patients` models and migration, two new modules (`package_payment_rules`, `package_payment_service`), the package serializers and views, the clinic's package settings, a guard on the ordinary payments API in `billing`, the patient's packages page, a new Payments window, the appointment's package card, Manage → Clinical → Clinic Packages (Session rules), user manual chapter 17 (text only).

**Original behavior:** a package had one stored status (Active, Completed or Cancelled), and its money lived only on the invoice screen (Clients → Invoices). The package showed no payment status; a payment, refund or write-off could not be made from the package; its Edit History showed no money; "Expired" and "Pending" did not exist as statuses; and nothing held a package back until it was paid (spec Q10: "not enforced"). A package whose sessions were all used stayed Active until staff changed it.
**Problem / requirement:** client report 8.E: generate or link an invoice when a package is purchased; record full and partial payments using the existing payment system; display outstanding balances and payment history; track payment status (Unpaid, Partially paid, Paid) separately from package status (Pending, Active, Completed, Expired, Cancelled); allow authorised refunds and payment adjustments; support configurable restrictions on package use while payment is outstanding. "A partially paid package may remain active if permitted by the clinic's payment policy."
**Reason for the change:** see ADR-021. Both statuses are worked out each time from the package and its invoice and are never stored, so they cannot disagree with Clients → Invoices. Money goes through the one existing payment system (a `Payment` row on the package's own invoice), not a second ledger. The clinic's rule is checked in exactly one place, when an appointment is added to a package, so payment can never stop clinical work.

**Files modified:**
- `backend/apps/patients/models.py` — `ClinicPackageSettings.PAYMENT_ANY/PARTIAL/FULL`, `payment_policy` (default ANY); three audit actions `PAYMENT_RECORDED`, `REFUND_ISSUED`, `BALANCE_ADJUSTED`.
- `backend/apps/patients/migrations/0048_package_payment_policy.py` — new, additive.
- `backend/apps/patients/services/package_payment_rules.py` — new: the two statuses, the "may it be used?" rule and the clinic's rule lookup, as pure functions.
- `backend/apps/patients/services/package_payment_service.py` — new: record a payment, refund, lower what is owed, and the payment history.
- `backend/apps/patients/services/package_service.py` — `with_balances` adds the refunded total; `assign_appointment` checks the clinic's rule after the structural checks.
- `backend/apps/patients/package_serializers.py` — `package_status`, `payment_status`, `outstanding_amount`, `refunded_amount`, `payment_block_reason` on a package; `payment_policy` on the settings; input serializers for the three money actions; row serializers for payments and price lines.
- `backend/apps/patients/package_views.py` — actions `payments` (GET history, POST record), `refund` and `adjust-balance`; permissions per action.
- `backend/apps/patients/package_template_views.py` — `PackageSettingsView` docstring.
- `backend/apps/billing/views.py` — `_guard_package_payment`, called by `PaymentViewSet.perform_update` and `perform_destroy`. Superseded (2026-12-28, 8.G): replaced by `_guard_refund_row`; a package payment can no longer be edited or deleted by anyone, the Owner included.
- `backend/apps/patients/test_package_billing.py` — new, 122 tests (114 written with the feature; 8 added after the deliberate-breaks run, see Tests executed).
- `frontend/src/features/patients/` — `privatePackages.api.ts`, `privatePackagePayments.ts` (new helpers), `privatePackageHistory.ts`, `privatePackageSessions.ts`, `components/PackageMoneyForms.tsx` (new), `components/PrivatePackagePaymentsModal.tsx` (new), `pages/PatientPrivatePackagesPage.tsx`.
- `frontend/src/features/appointments/components/AppointmentPrivatePackageCard.tsx` — lists the packages that are waiting for payment.
- `frontend/src/features/manage/pages/clinical/components/PackageSessionRulesCard.tsx` — the payment rule.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` — text only, including a new section 17.7 (`manual-registry.ts` was not touched).
- `frontend/tests/package-billing.test.mjs` — new, 65 tests.

**Frontend changes:**
- **Package list:** filter chips (All, Pending, Active, Completed, Expired, Cancelled) on the package status; a **Price / Payment** column (price, a payment badge, "₱X paid" and "₱Y due" or "Paid in full" or "No charge", what was refunded, the invoice number, **Record payment** for those who may, and **Payments**) and a **Package status** column (badge; a Pending package adds a short "Waiting for payment" note and keeps the full reason on hover). Nothing in the payment cell breaks across lines, and the Edit and Edit History buttons stack when the table is narrow.
- **Payments window:** both statuses side by side, four figures (invoice total, paid, still owed, invoice number), the buttons the person may use, the three forms, the payment history (date, receipt, type, method, amount, who recorded it) and **What lowered the price**. Record payment is prefilled with what is owed; Refund has the tick box **Also lower the package price by this amount** (ticked) and a line saying what the invoice will be afterwards; **Lower what is owed** says how much can be taken off. Every refusal is a plain sentence beside the field.
- **Appointment card:** under the package picker, a note for each package that is waiting for payment and why.
- **Session rules card:** a second question, "When may a package be used while it is not fully paid?", with Any time, After a first payment and Only when fully paid.
- **Edit History:** the three new actions, in words, with the reason and who did it.
- **User manual:** chapter 17 describes payments, refunds, lowering what is owed and the rule (17.7). Screenshot 17.2 now shows the old list.
**Backend changes:** see the files above.
**Database / migrations:** `patients.0048_package_payment_policy`: one new column (`payment_policy` on `clinic_package_settings`, default `ANY`, so a clinic that never saved settings behaves exactly as before) and a changed list of audit actions (no SQL). Additive; no data is changed. Applied to a scratch database from zero together with every other undeployed migration.
**API / data contract:**
- New `GET` and `POST /api/private-packages/{id}/payments/`, `POST .../refund/`, `POST .../adjust-balance/`. Each returns `{package, summary, payments, adjustments}`. Reading needs `invoices` view, recording needs `invoices` edit (Owner, Branch Manager, Staff, Finance), refund and adjust are Owner only. Superseded (2026-12-27, client concern 8.F): reading now needs `invoices` edit too.
- Package rows gain `package_status`, `payment_status`, `outstanding_amount`, `refunded_amount`, `payment_block_reason`. Existing fields keep their meaning.
- `GET` and `PATCH /api/package-settings/` carry `payment_policy` (`ANY`, `PARTIAL`, `FULL`); an Owner or Branch Manager changes it.
- Adding an appointment to a package can now answer HTTP 400 with "This package must be fully paid before it can be used. Record the payment, then add the appointment again." or "This package needs a first payment before it can be used. ..." under a clinic's rule.
- New history actions `PAYMENT_RECORDED`, `REFUND_ISSUED`, `BALANCE_ADJUSTED`.
- The ordinary payments API now refuses (HTTP 403) to edit or delete a refund row, and to edit or delete a payment on a package invoice unless the user is the Owner. Superseded (2026-12-28, 8.G): not even the Owner can; every change to a package invoice's payments goes through the package screens.

**Business rules & decisions** (the first group follows the client's list; the second is for the Owner to confirm):
- **Payment status** (from the invoice): Unpaid; Partially paid; Paid (nothing owed); and No charge (no price, or a voided or cancelled invoice with nothing paid). **Package status**, in this order: Cancelled; Completed (all sessions used, or marked Completed); Expired (last day passed); Pending (the clinic's rule holds it back); Active.
- **Record payment:** a positive payment on the package invoice, through the existing payment code (receipt number, invoice version, reports). Never more than what is owed; the date cannot be in the future; refused on a package with no charge, on a cancelled invoice and when already paid. A priced package whose invoice is missing gets one with its first payment.
- **Refund (Owner only, reason required):** a negative payment, never more than what was paid. By default the invoice is also lowered by the same amount with a "Refund: <reason>" line, and the invoice is voided when its total reaches zero. Unticking the box keeps the price (for a payment entered by mistake), and the unpaid amount shows again. When lowering the price the refund cannot be more than the invoice total.
- **Lower what is owed (Owner only, reason required):** an "Adjustment: <reason>" line of minus the amount, never more than what is still owed.
- **The clinic's rule:** Any time (default), After a first payment (holds back an unpaid package), Only when fully paid (holds back an unpaid or part-paid package). A package with no charge is never held back. Checked only when an appointment is added to a package. It never stops booking, completing or saving a clinical note, and a session already held or used stays.
- **Nothing is edited or deleted from the screens.** A mistake is fixed with another row. Every action takes the package row lock and then the invoice row lock in one transaction, so two people acting at once are taken one after the other and a package cannot be overpaid.
- **Owner decisions (2026-12-27):** three choices for the rule; a refund also lowers the price by default, with a tick box to keep it; "payment adjustment" means Lower what is owed, Owner only.
- **For the Owner to confirm:**
  1. Cancelling a package does not cancel its invoice (a part-paid cancelled package keeps a balance on the invoice until the Owner refunds or lowers it). Option: Cancel offers to void the invoice. Not built.
  2. A fourth payment status, **No charge**, where the client listed three.
  3. A package becomes **Completed** by itself when every session is used.
  4. A payment is refused above what is owed and on a package with no charge; a payment **is** allowed on a cancelled package, to settle the books.
  5. Who records a payment: Owner, Branch Manager, Staff and Finance (the existing invoice-edit access). A Practitioner can read the history but not record. The client's role table (8.G) may narrow this and will hide prices from Practitioners. Superseded (2026-12-27, client concern 8.F): a Practitioner and a read-only user no longer read the payment history or any price; see the 8.F entry.
  6. The rule is checked only when an appointment is added; an appointment added earlier keeps its session even if the package later becomes Pending.
  7. Percentage discounts, instalments and expiry notices stay in Phase 2.
  8. The package list's columns were tidied (see Frontend changes); the Created / Modified by column is unchanged.

**Tests executed** (2026-12-27; from `backend/` unless noted; `REDIS_URL= DB_NAME=pms_c8_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test <module> --noinput --keepdb`; scratch database, scratch servers and synthetic data only, nothing ran against `cms_DB` or production):
- `apps.patients.test_package_billing` → **122 tests OK**: invoice linked 4, record a payment 14, who may record 6, outstanding and history 8, the two statuses 12, the clinic's rule setting 8, the rule itself 20, refunds 21, lowering what is owed 13, the service keeping its own rules 8, the ordinary payments API guard 7, the client's section E 1. On the final code the whole `apps.patients` → **502 tests OK** (494 plus the last 8) and `apps.billing` → **95 tests OK**.
- **Full backend regression** (every app, one app per command; finished 2026-12-27 4:35:49 AM, before the last 8 tests were added): **1,880 tests run; every app finished OK, no FAIL or ERROR line.** Per app: accounts 346, appointments 229, billing 95, clinical_templates 149, clinics 110, common 35, gateway 49, letters 86 (OK, 1 expected failure, as before), messages 4, outcomes 173, patients 494, records 35, smsgateway 22, subscriptions 49, support 4. Five apps have no tests (contacts, integrations, inventory, notifications, reports). No application code changed after that run, only tests were added, so the apps other than patients and billing were not run again.
- `python manage.py check` → **System check identified no issues (0 silenced)**; `python manage.py makemigrations --check --dry-run` → **No changes detected** (both re-run on the final code).
- Frontend (from `frontend/`): `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the ten touched files → exit 0, no output; `npm test` → **463 of 463** (65 of them in the new `tests/package-billing.test.mjs`, which also passes run alone; the rest include other sessions' tests); `npm run build` → `✓ built in 9.98s`.
- **Deliberate breaks:** 31 backend and 25 frontend, one rule at a time, each file put back byte for byte (SHA-256 compared inside the script). The frontend tests caught **25 of 25**. The backend tests caught **29 of 31** the first time. The two that got through were "a reason is no longer required" and "the 'lower the price' box starts unticked on the server": the API's input serializers already enforce both before the service runs, so no test reached the service's own copy. I added 8 tests that call the service directly (`ServiceKeepsItsOwnRulesTests`: a missing, blank or over-long reason on a refund and on a lowering, the trimmed reason, and the refund default) and re-ran those two breaks: **both are now caught** (`caught 2, survived 0, skipped 0`). The other 29 were not re-run against the 8 new tests. The breaks edited the real source files in place, so a dev server that reloads on change restarted on each one; every file was restored and nothing touched the dev database.
- **Browser** (headless Chrome over the DevTools protocol; scratch stack on ports 8100 and 4600; synthetic data; front desk, Owner and Practitioner in three browser profiles): **114 of 114 checks pass** on the final page. They cover the statuses, filters and buttons on an unpaid, a part-paid and a free package; bad entries refused (zero, a future date, more than is owed) and a part payment; paying the rest; an Owner refund of ₱4,800 that lowers the invoice to ₱2,400, a refund of ₱400 that keeps the price (so ₱400 is owed again), and lowering what is owed by ₱400 (invoice ₱2,000, Paid); the history in words with no 24-hour times; the ordinary payments API refusing (403) to edit or delete a refund or a package payment, and front desk refused a refund or a lowering; the clinic's rule (default Any time; Only when fully paid makes the package Pending with its reason on hover, on the appointment card and from the server; After a first payment; back to Any time); a cancelled package keeping Partially paid with its invoice untouched; a Practitioner who can look but not record (server 403); and a 390-pixel screen with no sideways overflow. The earlier runs stopped on mistakes in my own script (a missing library for the script, wrong expected figures, a wrong field name, and a wait for text that the Owner never sees because a Refund button is on offer), not on faults in the application. Looking at the screenshots found one real layout problem, a cramped Price / Payment cell and a nine-line Pending reason in the list; it was fixed in `PatientPrivatePackagesPage.tsx` and the final run, with three new layout checks, passed. Layout was also checked at 1440, 1280 and 1024 pixels: no sideways overflow at 1440, the card overflows by 2 to 5 pixels at 1280, and at 1024 the list scrolls sideways inside its card, as before.
- **Probe:** a Practitioner posting a payment to the ordinary `/api/payments/` got HTTP 201 and the payment count went from 6 to 7 on scratch data (SEC-41, reproduced).
- **Not run:** Safari, Firefox and Edge; a real phone; production; two backend workers; the Branch Manager and Finance roles recording a payment in a browser (backend tests cover the permission); a package whose invoice was deleted (a test only); the whole-project `npm run lint`.
**Known limitations / unresolved issues:**
- Cancelling a package leaves its invoice untouched (see decision 1).
- The ordinary payments API (`/api/payments/`) still lets any signed-in user create a payment (SEC-41, reproduced on scratch data: a Practitioner got HTTP 201). Edit and delete of package money are now guarded; create is not, because the client's role table is 8.G.
- Price, payment status and the payment history are still sent to Practitioners (8.G). Superseded (2026-12-27, client concern 8.F): the server now leaves them out for a person who may not record payments.
- No screen edits or deletes a payment. The correction is a refund.
- The user manual's screenshot 17.2 shows the old package list and needs re-capturing.
- Not tested in a browser other than Chrome, on a real phone, or on production. At widths under about 1,280 pixels the package list scrolls sideways inside its card, as before.
- The full backend regression ran on a working tree that also held other sessions' unfinished work (client concerns 9, 10 and 11, and changes I did not make), so the counts for accounts, clinical_templates and letters include their tests.
**Regression risks:** every package row now carries more fields and one more aggregate (the refunded total, in the same query as the balances); the appointment's package card and the assign endpoint read the clinic's rule (one lookup, skipped under the default); the ordinary payments API gained a guard on edit and delete of package money; billing reports sum payments, so a refund row nets out of them. Under the default rule nothing is held back, so a clinic that does not change the rule sees no difference except the new columns and statuses.

---

## 2026-12-26 — Client concern 10: duplicate a clinical note template or a letter template ("<name> Copy 1", "Copy 2", "Copy 3")

**Status:** Implemented (working tree; tested locally; not committed or deployed). Waiting for the Owner's confirmation of the item, and of the choices listed under "Business rules & decisions", before item 11.
**Module / feature:** Manage → Clinical → Note Templates and Letter Templates: backend `clinical_templates`, `letters` and `common`; frontend `clinical-template` and `manage`.

**Original behavior:** there was no way to copy a template. The letter template list already contained a Duplicate button, but it is drawn only when a handler is passed and the Manage page never passed one, so nobody saw it; the note template list had none. Saving a template under a name the clinic already uses went wrong in two ways: a letter template answered HTTP 500 (an unhandled `IntegrityError`, documented since 2026-12-07), and a note template answered 400 with DRF's generic "The fields clinic, name, version must make a unique set". Neither screen showed a reason, because both hooks read only `detail` from the response.
**Problem / requirement:** client item 10 (Missing Agreed Functionality, Medium): a Duplicate option for both kinds of template; the copy is a separate template in the same discipline unless the person changes it; everything is copied (sections, fields, formatting, configuration); copies are named Copy 1, Copy 2, Copy 3; a copy can be renamed, edited and moved to another discipline without touching the original. The look follows Malasakit's own design (the reference video from Nookal was not available to me, so the behavior follows the written description).
**Reason for the change:** ADR-020. The server makes the copy and chooses the number, so two people copying at once cannot get the same name, and note and letter templates follow one rule from one module. Renaming a copy to a name already in use had to give a clear message, so the name-clash fix was done in the same change instead of leaving the rename step to fail with a 500.

**Files modified** (item 10 parts only):
- `backend/apps/common/template_copy.py` — new: the numbering rule shared by both kinds (`copy_base_name`, `first_free_copy_name`, `create_numbered_copy` with its retry, `CopyNameBusy` 409), who may duplicate (`duplicate_refusal`), and the name-in-use check (`name_in_use`, `name_taken_message`).
- `backend/apps/clinical_templates/models.py` — `ClinicalTemplate.duplicate(user)`; `import copy`.
- `backend/apps/clinical_templates/views.py` — `duplicate` action on `ClinicalTemplateViewSet`.
- `backend/apps/clinical_templates/serializers.py` — `validate_name` (friendly 400 on the `name` field).
- `backend/apps/letters/models.py`, `views.py`, `serializers.py` — the same three changes for `LetterTemplate`.
- `backend/apps/clinical_templates/test_template_duplicate.py` — new, 34 tests; `backend/apps/letters/test_template_duplicate.py` — new, 32 tests.
- `frontend/src/features/clinical-template/templateDuplicate.helpers.ts` — new: `templateErrorMessage`, `NEW_COPY_HIGHLIGHT_MS`.
- `frontend/src/features/clinical-template/clinical-templates.api.ts`, `frontend/src/features/clinical-documentation/api/letterTemplates.api.ts` — `duplicateTemplate`, `duplicateLetterTemplate`.
- `frontend/src/features/clinical-template/hooks/useTemplates.ts`, `frontend/src/features/manage/pages/clinical/hooks/useLetterTemplates.ts` — `duplicateTemplate`, `duplicatingId`; create and update now show the server's reason.
- `frontend/src/features/clinical-template/components/TemplateList.tsx` — Duplicate in the "⋮" menu of every card; the new copy is marked and scrolled into view.
- `frontend/src/features/manage/pages/clinical/components/LetterTemplateList.tsx` — the existing (dormant) Duplicate button gets the Copy icon, waits while a copy is being made, and the new row is marked; the list returns to page 1.
- `frontend/src/features/manage/pages/clinical/ClinicalMenu2.tsx` — connects Duplicate for both kinds.
- `frontend/tests/template-duplicate.test.mjs` — new, 15 tests.
- Docs: this entry; `ARCHITECTURE.md` (ADR-020); `FEATURES.md`; `features/letter-templates.md`; `CLIENT_CONCERNS_2026-12-23.md` and its manual checklist (item 10); `PROJECT_STATUS_AND_ROADMAP.md`.

**Frontend changes:**
- *Notes:* the "⋮" menu of every card now has **Duplicate**: for an ordinary template (between Edit Template and Archive), for a built-in "Malasakit Default" template (with the line "System template (read-only). Duplicate it to make your own editable copy.") and for an archived one (with "Archived templates are read-only").
- *Letters:* the Duplicate button that was already in the table now shows (Copy icon, "Duplicating…" while it works; every Duplicate button waits meanwhile).
- *Both:* clicking Duplicate saves the copy at once and shows `Created "<name>"`. **No editor opens.** The copy goes to the top of its discipline group (a letter copy to the top of the table, and the table goes back to page 1), is marked with a blue outline for four seconds and scrolled into view. Rename, edit and change the discipline with the ordinary Edit button. A second click while a copy is being made does nothing, so a double click makes one copy.
- *Errors:* a refusal shows the server's reason (a name in use, a missing permission, "try again"), not "Failed to …". A 404 reads "This template is no longer available. Reload the page to see the current list."
**Backend changes:** `POST …/duplicate/` on both viewsets; the template is looked up in the caller's own list (the clinic's templates, plus the shared system ones for notes), so another customer's id is a 404; `get_object()` is not used for notes because it refuses every POST on a system template. `validate_name` on both serializers refuses an exact name already used by the clinic at the same version, archived and deleted rows included, which is the database rule.
**Database / migrations:** None (`makemigrations --check --dry-run` → "No changes detected").
**API / data contract:**
- New: `POST /api/clinical-templates/templates/{id}/duplicate/` and `POST /api/letters/templates/{id}/duplicate/`. No body. 201 with the new template in the same shape as the list. 401 not signed in; 403 `{"detail": …}` without edit access or without a clinic; 404 unknown, deleted, malformed or another customer's id; 409 when the name stayed busy after six tries.
- Changed: creating or editing a template under a name already in use now answers 400 `{"name": ["A template named \"X\" already exists (it may be archived). Choose a different name."]}`. Letters answered 500 before; notes answered a 400 without a field.

**Business rules & decisions:**
- *Requirement (client item 10; the Owner asked for it to be built):* Duplicate for both kinds; same discipline unless changed; everything copied; Copy 1, 2, 3; independent afterwards; the original never changes.
- *Naming:* "<name> Copy N", N the **lowest number not yet used**. A copy of a copy continues the series: copying "X Copy 2" gives "X Copy 3", never "X Copy 2 Copy 1". A name counts as used when **any** row of the clinic has it: archived, deleted and older-version rows included (the database refuses the same name and version twice), and capitals are ignored. A name near the 200-character limit is shortened so the suffix fits. Numbers are counted per clinic. Renaming a copy frees its number, so the next copy takes it again.
- *What a copy is:* a new template, not a new version: version 1, no parent, active, never archived, created by the person who duplicated it, in that person's clinic. Notes: description, category, discipline, location and the whole structure (sections, fields, options and their ids) are copied, deeply, so editing the copy cannot reach the original. Letters: description, category, discipline, location, the four layout switches, body, header and footer HTML, the logo and signature switches and the merge-field list.
- *Choices of mine, not yet confirmed by the Owner:* (1) a built-in Malasakit template **can** be duplicated, which gives the clinic its own editable copy (the only way to change a default); (2) an archived or inactive template can be duplicated, and the copy is active; (3) **who may duplicate:** edit access to Manage → Clinical (`manage_clinical`): Owner and Practitioner by default, a Branch Manager and Front Desk (view only) get 403. This is checked on the server for Duplicate only; create and update still do not check it (SEC-29 / R-32, open); (4) the lowest-unused-number rule above, instead of "highest number + 1"; (5) no editor opens after Duplicate; (6) copies are listed newest first inside their discipline group, as every new template already is, so "Copy 3" shows above "Copy 1" (an alphabetical order is a small change if the Owner prefers it).
- *Unchanged:* only the Owner archives, deletes or versions; system templates stay read-only; notes and letters already written keep pointing at the original template.

**Tests executed** (all run 2026-12-26 on the working tree; synthetic data only):
- `python manage.py check` → "System check identified no issues (0 silenced)." `python manage.py makemigrations --check --dry-run` → "No changes detected".
- `python manage.py test apps.clinical_templates.test_template_duplicate` → 34 tests, OK. `python manage.py test apps.letters.test_template_duplicate` → 32 tests, OK. They cover: Copy 1, 2 and 3; a copy of a copy; the smallest free number; a renamed copy frees its number; archived, deleted and older-version names count; capitals; a 200-character name; numbers per clinic; everything copied; the original unchanged (every column, `updated_at` too); a deep copy (checked in memory, so a shared dict or list would fail); rename, change discipline and edit independently in both directions; a built-in template copied into the clinic; an archived template copied; Owner and Practitioner allowed; Branch Manager and Front Desk refused; the answer following the permission group in both directions; not signed in; another customer's id, an unknown, malformed or deleted id, and an account with no clinic; the retry (a name taken in the meantime is skipped, six busy tries give 409, other database errors are not hidden); the name clash on create, rename, archived name, own name, another clinic's name.
- One app per command, `REDIS_URL=` empty: `apps.clinical_templates` → 129 tests, OK (95 before this item). `apps.letters` → 86 tests, OK with 1 expected failure (54 before; the expected failure is the separate document "Replicate" bug in `test_s7_letters_cross_customer.py`, unchanged). `apps.common` → 35 tests, OK. The other apps were **not re-run**: nothing outside `clinical_templates` and `letters` imports the new module, and the two serializers are used only by their own viewsets (searched).
- *Deliberate breakages:* 22 changes, one at a time, on a **scratch copy of the backend** (so the running dev server did not reload), each run against its test module: permission check removed, customer scope removed (notes and letters), structure shared instead of copied, discipline not copied, archived flag kept, copy marked as a system template, copy of a copy not flattened, "highest + 1" numbering, archived and deleted names ignored, case-sensitive numbering, numbering across clinics, name not shortened, no retry, every `IntegrityError` swallowed, merge fields shared, a layout switch and the footer not copied, version and parent kept, and both friendly name checks removed. **All 22 were caught**, by 1 to 9 failing tests each. Two of my first tests could not have caught a shared structure or list (they reloaded the original from the database); that was fixed, and the breakage is now caught. The live files were checked by hash afterwards: unchanged.
- Frontend: `npm test` → 318 tests, 318 pass (15 new in `tests/template-duplicate.test.mjs`; run alone). `npm run build` (`tsc -b` then `vite build`) → OK, 4,673 modules. ESLint on the eight touched source files: 8 errors, all `no-explicit-any` that were already there (5 in `useTemplates.ts`, 3 in `clinical-templates.api.ts`; the same counts on HEAD); my new and changed code adds none (one `any` I first wrote was removed). The whole-project `npm run lint` was not run.
- *Browser* (headless Chromium over the DevTools protocol; scratch stack on unusual ports, a scratch database made from zero by `migrate`, synthetic users and templates): **62 of 62 checks pass**: notes 32 of 32, letters 23 of 23, permissions 7 of 7.
  - Notes: Duplicate in the menu of an ordinary, a built-in and an archived template; Copy 1, 2 and 3 in the same discipline group, and Copy 4 from a copy; the new copy marked, and the mark fading after four seconds; rename + new discipline ("Physical Therapy") + a section title and a field label edited in the real builder, then the original compared **column by column** with its earlier state (unchanged, `updated_at` included) while the copy holds the edits and everything else; renaming to a name in use shows the reason in a toast, keeps the form open and writes nothing; a built-in template's copy is the clinic's own and editable; an archived template's copy is active.
  - Letters: Copy 1, 2 and 3; every content field of the copy equal to the original (layout switches, body, header, footer, logo and signature switches, merge fields); a double click made exactly one copy; the location kept; an inactive original copied to an active copy; with 21 rows and 3 pages, duplicating from page 2 returned to page 1 with the copy on top and marked; the copy renamed and moved to another discipline in the editor with the original unchanged; renaming to a name in use shows "A template named … already exists …" in the editor, which stays open, and the server log shows 400, not 500.
  - Permissions: a Branch Manager cannot click the menu (view-only guard) and the server answers 403 with a reason for both kinds; Front Desk 403; signed out 401; a Practitioner duplicates from the screen and is recorded as the creator.
  - Two failures in the first browser runs were mistakes in my own script (a check that listed buttons but the read-only line is text; a check that expected the letter editor to keep header and footer HTML, see the first limitation) and were corrected before the passing runs above.
- Not run: any run against the development or production database, the whole-project lint, Safari, phones, a comparison with Nookal's own behavior (video not available).

**Known limitations / unresolved issues:**
- **The letter editor saves `header_html` and `footer_html` empty** (lines 155 and 157 of `LetterTemplateEditor.tsx` on HEAD; the editor has no controls for them, and FEATURES.md already says so). A template made in the screens never has them, and Duplicate copies them faithfully if they exist (backend test), but saving a copy in the editor clears them. Pre-existing; not changed here.
- The public user manual (chapter 26, Note Templates) does not mention duplicating, and nothing in it contradicts the feature. Not changed; a new section needs a new screenshot.
- Create and update on both template APIs still do not check `manage_clinical` on the server (SEC-29 / R-32, open); only Duplicate does.
- A template whose own name ends in "Copy N" is treated as a copy of what comes before it: "Physio Copy 3" duplicates to "Physio Copy 1" (or the next free number).
- Notes and letters already written are not touched; a copy has no history of its own.
- Found along the way, not changed: the document-level **Replicate** of a written letter answers 500 (pre-existing; its test is marked as an expected failure). It is a different action from Duplicate template, but the two names can be confused.
- This entry's design is ADR-020 in `ARCHITECTURE.md`. The ADR-018 that the 8.D entry cites is in that file now (checked 2026-12-26; it was missing when item 9 was written), so the numbers have no gap.

**Regression risks:** the create and update messages in both hooks (now `templateErrorMessage`); `validate_name` runs on every template create and update (one exact-name query); the note and letter template lists and the Manage page wiring; any code that assumes a template name is unique across versions (only the (clinic, name, version) rule exists). **Deploy:** backend first, then the frontend; no migration. A new frontend against an old backend would answer 404 on Duplicate, which the screen words as "no longer available". **Rollback:** redeploy the previous code; copies already made stay as ordinary templates; nothing to reverse in the database.

## 2026-12-26 — Client concern 9: several Branch Managers per clinic, and one Branch Manager over several clinics (city, regional and national managers use the same role)

**Status:** Implemented (working tree; tested locally; not committed or deployed). One part of the client's list is **not met by this change and stays open**: invoices, payments, patient cases, reports and the Dashboard are still not limited to a manager's assigned clinics (SEC-28, R-31; Owner decisions pending). See "Known limitations". Waiting for the Owner's confirmation before item 10.
**Module / feature:** Roles and permissions → Branch Managers: `accounts` (model, migration, rbac helper, serializer), Setup → Users → Staff (the staff form), Setup → Users → Permissions → Branch access.

**Original behavior:** a Branch Manager could already manage any number of clinics, but a clinic could have only one Branch Manager (Owner decision 2026-10-22, ADR-005). A database index (`one_branch_manager_per_clinic`, migration `accounts.0027`) and one shared check refused a second manager and named the first. The staff form greyed out a clinic that had a manager ("Managed by Ana") and the Permissions panel said "One Branch Manager per clinic" and did not let the Owner add such a clinic.
**Problem / requirement:** client item 9 (Missing Agreed Functionality, High): the Owner can assign several Branch Managers to one branch and one Branch Manager to several branches, add, change and remove those assignments, and a manager reaches the assigned branches and nothing else. City, regional and national managers are not separate roles: the same Branch Manager role, with the scope set by the assigned branches.
**Reason for the change:** ADR-019. The scope was already the list of a manager's clinics, so the work was to remove the per-clinic limit (database, server checks, both screens), keep every other rule, and prove with tests and a browser run that the scope really follows the assignments.

**Files modified** (item 9 parts only; several of these files also carry the changes of items 1 to 8):
- `backend/apps/accounts/models.py` — the `one_branch_manager_per_clinic` constraint removed from `UserBranchAccess.Meta` (a Superseded comment stays); `is_managed` help text; the class and `get_managed_branches` docstrings.
- `backend/apps/accounts/migrations/0030_allow_several_branch_managers_per_clinic.py` — new (see Database).
- `backend/apps/accounts/utils/rbac.py` — `find_manager_conflicts` and `validate_branches_free_for_manager` removed; new `validate_manager_clinics(branch_ids, actor=None)`.
- `backend/apps/accounts/serializers.py` — `validate()` now checks the clinics with `validate_manager_clinics` whenever `BRANCH_MANAGER` is among the incoming roles or the person already holds it (a request that sends only `branch_ids` is checked too); `_sync_branch_accesses` no longer looks at other managers' rows.
- `backend/apps/accounts/views.py` — comments only (archiving a manager ends only their own management; the roles endpoint keeps its clinic-group check).
- `backend/apps/accounts/test_branch_manager_rules.py` — the old one-manager test class replaced by `SeveralBranchManagersPerClinicTests` (15) and `ManagerClinicsStayInsideTheOwnersClinicGroupTests` (5); one test added to `BranchManagerStaffTests` (co-managers cannot change each other).
- `backend/apps/accounts/test_multiple_branch_managers_scope.py` — new, 20 tests (below).
- `backend/apps/patients/test_private_package_api.py` — one fixture comment reworded; no code change.
- `frontend/src/features/setup/branchManagers.helpers.ts` — new: `managersByClinic`, `alsoManagedBy`, `withAllBranches`.
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — the Branch Manager clinic checklist no longer locks a clinic that has a manager; it shows "Also managed by …"; Owner-only **Select all branches** and **Clear**; new helper text.
- `frontend/src/features/setup/pages/users/Staff.tsx` — builds the clinic-to-managers map with the helper (the old single-manager map is gone).
- `frontend/src/features/setup/pages/users/permissions/BranchAccessPanel.tsx` — every clinic can be added; a clinic with other managers carries a grey note; the header reads "A clinic can have several Branch Managers".
- `frontend/tests/branch-managers.test.mjs` — new, 19 tests.
- Docs: this entry; `ARCHITECTURE.md` (ADR-019 added, ADR-005 marked Superseded in part); `FEATURES.md` (Roles & permissions: the Branch Manager clinics rule and the Permission Groups screen line); `CLIENT_CONCERNS_2026-12-23.md` and its manual checklist (item 9); `PROJECT_STATUS_AND_ROADMAP.md` (client concerns paragraph and R-31).

**Frontend changes:** staff form and Permissions panel as above. A clinic is never disabled because it has a manager. The grey note names up to three co-managers ("Ana, Ben and Carla"), then "Ana, Ben and 2 others", marks an inactive person "(inactive)" and leaves out the person being edited. Both screens still require at least one clinic for a Branch Manager.
**Backend changes:** the limit and its checks are removed. New check: every assigned clinic must exist and belong to the Owner's own clinic group, inactive clinics included so that a clinic deactivated later does not block re-saving a manager (answers HTTP 400 on `branch_ids`).
**Database / migrations:** `accounts.0030_allow_several_branch_managers_per_clinic` (depends on `0029_user_personal_details`): drops the partial unique index and updates the `is_managed` help text. No rows change. `0026` and `0027` were **not** edited, because they may already have run in production. Reverse: re-adds the index, and stops with the database's own message if a clinic then has two managers.
**API / data contract:** no new endpoint or field. `PATCH /api/users/{id}/` and `PUT /api/users/{id}/roles/` with `branch_ids` no longer answer 400 "already managed by …" for a clinic that has another manager. A clinic that does not exist, or is outside the Owner's clinic group, is still refused with HTTP 400.

**Business rules & decisions:**
- *Requirement (client item 9; the Owner asked for it to be built):* no limit of managers per clinic and none of clinics per manager; one role; the assigned clinics are the whole scope. Superseded (2026-12-26): the Owner decision of 2026-10-22, "no clinic may have two Branch Managers".
- *Unchanged:* only the Owner changes which clinics a manager holds; a Branch Manager cannot edit another Branch Manager; removing the role or archiving a manager ends only that person's management, so co-managers keep the clinic; a plan's seats count practitioners, so more managers do not change billing; notifications already reach every manager of a clinic.
- *My choices, not yet confirmed by the Owner:* (1) a Branch Manager must hold at least one clinic in the screens; (2) a co-manager of the same clinic cannot edit or change the other (the existing Branch-Manager-cannot-edit-Branch-Manager rule); (3) a branch created later is not added to a manager who holds every branch, the Owner adds it; (4) **Select all branches** is the shortcut for a national manager.

**Tests executed** (all run 2026-12-26 on the working tree; synthetic data only):
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → "No changes detected".
- `python manage.py test apps.accounts.test_branch_manager_rules` → 38 tests, OK. `python manage.py test apps.accounts.test_multiple_branch_managers_scope` → 20 tests, OK (both re-run after the last comment-only edits).
- `python manage.py test apps.accounts` → 346 tests, OK (run before the comment-only edits; they change no behavior).
- One app per command, `REDIS_URL=` empty: appointments 229, billing 95, clinical_templates 95, clinics 110, common 35, gateway 49, letters 54 (1 expected failure), messages 4, outcomes 173, patients 380, records 35, smsgateway 22, subscriptions 49, support 4: **all OK**. `contacts`, `integrations`, `inventory`, `notifications` and `reports` have no tests (0 found). With `accounts`, 1,680 tests over the 15 apps that have tests, all OK.
- *What the 20 new scope tests cover:* a solo manager (one clinic), a city manager (two), a national manager (all four): the patient list, the patient's detail, the Diary appointment list, the staff list, the clinic list and notifications show exactly the assigned clinics; an unassigned clinic's records answer like an unknown id when opened by id; adding or removing a clinic takes effect on the manager's next request; a manager with no clinic reaches none; push notifications reach every manager of a clinic.
- *Deliberate breakages:* migration `0030` removed → 8 of the 15 new multi-manager tests fail; the clinic-group check removed → 2 of the 5 guard tests fail (the roles-endpoint test still passes, because that endpoint has its own clinic-group check). Files restored byte for byte.
- *Migration rehearsal* on a scratch database made from zero: `0026` to `0030` apply, the index is gone; reversing `0030` brings it back; applying again removes it; reversing with two managers on one clinic fails with the database's `UniqueViolation` and `0030` stays applied. Scratch database dropped afterwards; your database was not touched.
- `node --test tests/branch-managers.test.mjs` → 19 of 19 pass. `npm test` → 303 of 303 pass when run alone; a first run beside the backend tests failed one timing assertion in `tests/session-refresh.test.mjs` ("took 164 ms"), a file I did not touch, which passed on the re-run. `npm run build` → OK. ESLint on the four touched files and the test: 23 problems (22 errors, 1 warning), all in `CreateStaffAccountModal.tsx` and `Staff.tsx` and the same count on the HEAD copies; the new helper, the Permissions panel and the new test are clean. The whole-project `npm run lint` was not run.
- *Browser* (headless Chromium over the DevTools protocol, scratch stack and database, synthetic users): **77 of 77 checks pass.** Owner, staff form: 16 of 16 (a clinic with two managers is selectable with its note; the edited person is left out of the note; Select all branches ticks all four; saves persist; reopening shows the ticks). Owner, Permissions → Branch access: 10 of 10 (nothing locked; a clinic held by two others names both; adding and removing save at once). Manager sign-ins: 51 of 51: a city manager (North and South), a regional manager (East and North) and a national manager (all four), all with the Branch Manager role, each see exactly their clinics' staff and clients; opening an unassigned client's address returns them to the client list with "Failed to load patient details"; after the Owner removes East from the national manager her next load loses it, and after the Owner adds it back it returns. The first browser run had two failures that were mistakes in my script, fixed and re-run.
- Not run: any run against the development or production database, the whole-project lint, Safari, phones.

**Known limitations / unresolved issues:**
- **R-31 / SEC-28 (open, found before this item, confirmed again 2026-12-26 in the code):** `InvoiceViewSet` and the report views use the whole clinic group (`get_all_branches()`), and patient cases and the Dashboard totals do the same, so a manager of Branch A still receives Branch B's invoices, payments, cases, reports and Dashboard figures. The client's point 5 ("access limited to the assigned branches") is therefore met for clients, appointments, staff, clinics and notifications, and **not yet met for money, cases, reports and the Dashboard**. Fixing it needs the Owner's decisions in R-31 and is a separate piece of work. The public user manual (chapter 9) already says a Branch Manager can "view branch-specific performance metrics and financial reports" and "can never view or modify unassigned branches"; the second sentence is not yet true for those screens.
- A database that has **not yet run `0026`** and holds a clinic with two managers still stops at `0026`, as before; with item 9 that data is valid, but I did not edit migrations that may already have run in production. The 2026-10-22 runbook step ("list clinics with two Branch Managers before deploying") matters only in that case. Production was not checked.
- A deactivated manager keeps their clinics (unchanged) and is named "(inactive)" in the grey notes.
- This entry's design points to ADR-019. Superseded (2026-12-26): this line said the ADR-018 cited by the 8.D entry above was missing from `ARCHITECTURE.md`. It has since been added there (checked 2026-12-26), so there is no gap.

**Regression risks:** the staff form's Branch Manager clinic checklist and the "Select all branches" button; the Permissions → Branch access menu; any future code that asks for "the" manager of a clinic (none exists today; searched 2026-12-26); `User.get_managed_branch_ids()` remains the single source for a manager's scope. **Deploy:** backend first, then `python manage.py migrate` (`accounts.0028`, `0029` and `0030` run in order; the development database `cms_DB` needs it too), then the frontend. A new frontend with an old backend would offer the Owner a clinic that already has a manager, and the old backend would refuse it. **Rollback:** redeploy the previous code and, if the index is wanted back, `migrate accounts 0029` after removing any clinic's extra managers.

## 2026-12-26 — Client concern 8.D: a package session is used when the appointment is marked Completed; the clinic's no-show rule; sessions come back when a completion is reversed; every use, return and release is in the history

**Status:** Implemented (working tree; tested locally; not committed or deployed). Of the rest of item 8: 8.E to 8.G are **Proposed** and not built. By Owner decision (2026-12-26) the confirmation of 8.A to 8.D is deferred until 8.A to 8.G are all done.
**Module / feature:** Private Package Sessions: `patients` models and migration, a new package-session rules module and appointment signals, the package serializers, a new `/api/package-settings/` endpoint, the appointment serializer, the clinical-note completion signal, a read-only count command, the patient's packages page, the sessions window, the appointment's package card, Manage → Clinical → Clinic Packages (Session rules), user manual chapter 17 (text only).

**Original behavior:** a session counted as used the moment staff added an appointment to a package, whatever happened to the appointment afterwards. Cancelling or deleting it gave the session back; a No-show or DNA always stayed used, and there was no way to choose otherwise. Marking an appointment Completed, or undoing it, changed nothing on the package. The history recorded only the assignment and its removal.
**Problem / requirement:** client report 8.D: track purchased, completed and remaining sessions; deduct one eligible session when an appointment is marked Completed; deduct nothing when it is booked, confirmed, rescheduled or cancelled; apply the clinic's policy to no-shows; never deduct twice or go below zero; restore the session when an incorrect completion is reversed; when several packages are eligible, staff choose; record deductions, reversals and manual adjustments in the history. Initial assessment safeguard: an initial assessment must not use an existing treatment session by itself; a deduction happens only when the service is in the package, the package is active and valid, the service has a session left, staff selected the package for that appointment, and the appointment is Completed.
**Reason for the change:** see ADR-018. A session is **held** (shown as Booked) from the moment an appointment is added, so one session can never go to two appointments and the balance can never go below zero; it is **deducted** (shown as Completed) only when the appointment is Completed. Balances are still worked out from the appointment's status, never stored, so a status can be changed and changed back without a counter drifting.

**Files modified:**
- `backend/apps/patients/models.py` — `NO_SHOW_STATUSES`; `_counted_usages` now also leaves out a no-show the clinic gave back; new `_completed_usages`; `completed` and `booked` on the package item and `completed_sessions` and `booked_sessions` on the package (`used` and `remaining` keep their meaning); `PrivatePackageSessionUsage.no_show_counted`; three audit actions; new model `ClinicPackageSettings`.
- `backend/apps/patients/migrations/0047_package_session_tracking.py` — new, additive.
- `backend/apps/patients/services/package_session_rules.py` — new: the three states, the guard against a negative balance, the audit lines, the no-show copy.
- `backend/apps/patients/signals.py` and `apps.py` — new: connects the rules to every appointment save and delete.
- `backend/apps/patients/services/package_service.py` — the list balances count completed and booked; adding an appointment that is already Completed or a no-show uses the rule at that moment and says so; removing one that had used a session logs the return.
- `backend/apps/patients/package_serializers.py`, `package_template_views.py`, `urls.py` — the new counts, a session state and an overdue flag on each session row, and `GET` / `PATCH /api/package-settings/`.
- `backend/apps/appointments/serializers.py` — `private_package_session_state` on the appointment.
- `backend/apps/appointments/views.py` — the two saves that mark or clear Did Not Arrive from the appointment screen now name the staff member, so the history line shows who did it (2 lines changed).
- `backend/apps/clinical_templates/signals.py` — a note that completes an appointment records its author as the person who did it.
- `backend/apps/patients/management/commands/report_package_sessions.py` — new, read-only counts.
- `backend/apps/patients/test_package_session_tracking.py` — new, 70 tests.
- `frontend/src/features/patients/` — `privatePackages.api.ts`, `privatePackageSessions.ts`, `privatePackageHistory.ts`, `pages/PatientPrivatePackagesPage.tsx`, `components/PrivatePackageSessionsModal.tsx`.
- `frontend/src/features/appointments/components/AppointmentPrivatePackageCard.tsx`, `frontend/src/types/appointment.ts`.
- `frontend/src/features/manage/pages/clinical/ClinicPackages.tsx` and the new `components/PackageSessionRulesCard.tsx`.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` — text only (`manual-registry.ts` was not touched).
- `frontend/tests/package-session-tracking.test.mjs` — new, 34 tests.

**Frontend changes:**
- The package list shows **N remaining**, then "C completed · B booked of T", and a bar with a completed part and a light-blue booked part. Each service reads "2/6 completed · 1 booked".
- The sessions window shows Purchased, Completed, Booked and Remaining, and a badge for each row: Completed, Booked, Booked overdue, or No-show used.
- The appointment's card says which state its session is in (blue Booked, green Used, amber No-show used, gray No-show given back or Cancelled given back) and explains it.
- The history describes the three new events with the appointment's status before and after.
- Manage → Clinical → Clinic Packages has a **Session rules** card with the two no-show choices (Owner and Branch Manager change it; others read it).
**Backend changes:** see the files above.
**Database / migrations:** `patients.0047_package_session_tracking`: one new column (`no_show_counted`, default True, so every no-show made before keeps counting as used), a changed list of audit actions (no SQL), and one new table (`clinic_package_settings`). Additive; no data is changed. Applied to a scratch database from zero together with every other undeployed migration.
**API / data contract:**
- Package item: `completed`, `booked` added. Package: `completed_sessions`, `booked_sessions` added. `used`, `used_sessions`, `remaining` and `remaining_sessions` keep their old meaning (held sessions, and total minus held), so older screens stay correct.
- Used-sessions row: `session_state` (COMPLETED, NO_SHOW, BOOKED) and `is_overdue` added.
- Appointment: `private_package_session_state` (BOOKED, COMPLETED, NO_SHOW_USED, NO_SHOW_RETURNED, CANCELLED or null).
- New `GET` and `PATCH /api/package-settings/` (`no_show_policy`: COUNTS or RETURNS). Anyone signed in reads; an Owner or Branch Manager changes.
- New history actions: `SESSION_USED`, `SESSION_RESTORED`, `SESSION_RELEASED`.

**Business rules & decisions** (the first group follows the client's list; the second is for the Owner to confirm):
- A session is **held** when an appointment is added to a package (so the same session cannot be given twice) and **deducted** when the appointment is Completed. No screen has a Complete button: the app completes an appointment when a clinical note is saved for it (an existing rule), and the server's confirm, check-in, start and complete actions and any status change run the same package rules. Booking, confirming, checking in, starting and rescheduling deduct nothing. Cancelling or deleting returns the session.
- A completion is reversed on the screens with **Remove from package** on the appointment's card: it asks first, the session returns, and Edit History says who did it. There is no "Undo Completed" control. Whatever route moves an appointment's status away from Completed, the server restores the session as well. Marking Completed again uses exactly one. Completing twice, or saving a Completed appointment again, deducts and logs once.
- A **no-show** (No-show or DNA) follows the clinic's rule: it uses the session (default, how packages worked before) or gives it back. The rule is copied onto the session when the no-show happens, so changing it later affects only later no-shows. A no-show that becomes DNA keeps the rule it first had.
- **Never below zero:** an appointment that gave its session back (cancelled, deleted, or a returned no-show) cannot be brought back while the package has no free session of that service; the save is refused with a plain message. Marking an appointment Completed is never refused.
- **Initial assessment safeguard:** nothing is picked automatically. An appointment uses a session only when its service is in the package, the package was active and valid when it was added, the service had a session left, staff chose the package, and the appointment is Completed. An initial assessment that is not in the package never touches it (proven by tests).
- Several eligible packages: staff choose in the appointment's card, the older purchase listed first. Completing an appointment that was not added to any package uses none.
- The history records each use (**Session Used**), return after a reversal, cancel or removal (**Session Restored**) and release of a booked session (**Session Released**), with the appointment's status before and after, its date, time and case, and who made the change. A change made by a patient's own link (which records nobody) is written with no name rather than blamed on the last person who edited the appointment.
- **For the Owner to confirm:**
  1. A booked session already reduces "remaining", so a clinic that books ahead sees the package fill up before the visits happen. It is labelled Booked, not used.
  2. A past appointment that was never marked Completed or Cancelled stays held (so the balance cannot go negative) and shows **Booked, overdue** for staff to mark. The count command shows how many exist.
  3. Whether a package is "active and valid" is judged by the appointment's date when it is added, not by the day it is marked Completed, so a late click cannot give a free session.
  4. Saving a clinical note already marks the appointment Completed (an existing rule; any save of a note counts, a draft included), so it uses the session. Changing that is a separate change to the note rules.
  5. An appointment deleted for good, by any route, frees its session and writes the line with no appointment link. No screen offers this today (the front end's `deleteAppointment` is never called, and permanent case deletion is switched off for every role); the API route `DELETE /api/appointments/{id}/` is covered by a test.
  6. **Manual adjustments** remain a package edit (changing a quantity), logged as Package Updated with who and what. A dedicated adjustment with a reason, restricted to the Owner, belongs to 8.G.
  7. The "unpaid package" restriction is 8.E.
  8. An appointment covered by a package keeps its ₱0 service line even if its session is given back (a returned no-show); invoices are 8.E.
  9. No screen can undo a Completed status, so the only reversal on the screens is Remove from package. Option: add an "Undo Completed" control for the Owner and Branch Manager. It is not built.

**Tests executed** (2026-12-26, scratch database and scratch servers only; nothing ran against `pms_Trial_DB` or production):
- **Backend module:** `cd backend && REDIS_URL= DB_NAME=pms_c8_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test apps.patients.test_package_session_tracking --noinput` → **70 tests OK**: used when Completed 10, no duplicate deductions 9, reversing a completion 6, the no-show rule 10, the package-settings API 7, staff choose the package 3, the initial assessment safeguard 6, the audit history 7, the appointment's session state 5, status-hook safety 5, the count command 2. Three of the 70 were added after the first full run. Two of them were seen failing before their fixes and passing after: the answer to the save that marks a no-show carried the old rule's state (`'NO_SHOW_USED' != 'NO_SHOW_RETURNED'`), and a Did Not Arrive saved from the appointment screen left the history's user blank. The third (a counted no-show marked back to Scheduled shows a booked session) guards the neighbouring case.
- **Full backend regression, one app per command** (same environment): accounts 346, appointments 229, billing 95, clinical_templates 95, clinics 110, common 35, gateway 49, letters 54 (OK, with the 1 expected failure that was already there), messages 4, outcomes 173, patients 380, records 35, smsgateway 22, subscriptions 49, support 4; contacts, integrations, inventory, notifications and reports have no tests. **1,680 tests, every app OK, no failures** (the previous full run was 1,580). The working tree also held another session's unfinished client concern 9 changes, so the accounts count includes their tests.
- `python manage.py check` → no issues; `python manage.py makemigrations --check --dry-run` → "No changes detected"; the migrations also applied from zero to a scratch database together with every other undeployed migration.
- **Frontend**, from `frontend/` on the final files: `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the 10 touched files → exit 0, no output; `npm test` → **303 of 303**, 34 of them in the new `tests/package-session-tracking.test.mjs`; `npm run build` → `✓ built in 12.20s`. An earlier `npm test` run, taken while the full backend regression was loading the machine (load average about 18), failed one timing assertion from item 7 (`tests/session-refresh.test.mjs:492`, "took 290 ms"); the same suite passed 303 of 303 on a quiet machine. It does not touch this change.
- **Deliberate breaks:** 15 breaks of the rules, one at a time. The tests caught 14. The 15th (write a history line on every status save) changes nothing a user can see, because the table of actions already returns nothing for a save that changes nothing; a stronger version of it (remove that guard and default the action to Session Used) was caught, and the file was restored byte for byte. These ran before the last small fix (the stale link in the answer to a no-show save), which has its own test.
- **Count command** on scratch data (`python manage.py report_package_sessions`): 3 packages, 16 sessions bought, 4 held, 2 completed (one of them a counted no-show), 1 upcoming booked, 1 overdue, 2 given back, 1 clinic on the "gives the session back" rule. Counts only; no names.
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data, front desk and Owner signed in): **57 of 57 checks pass.** The Session rules card starts on "A no-show uses a session" and shows no "Last changed by"; changing it to "gives the session back" saved, survived a reload and showed the Owner's name and a 12-hour time. Adding an appointment to a package booked a session (blue card; package "0 completed · 2 booked"). Confirm, check-in, start and a reschedule (and back) deducted nothing. Completing it turned the card green ("Used a Private Package Session"; 1 completed), completing it again deducted nothing, and the history had one line naming the staff member. Marking Did Not Arrive from the Arrival Status box showed "No-show: session used" under the default rule and "No-show: session given back" under the other, and an earlier no-show kept the rule it had. Cancelling returned the held session. **Remove from package** on a Completed appointment asked a plain question, returned the session and wrote "Session Restored" with the user and the reason. Sending Complete twice for the same appointment used one session and wrote one line. An Initial Assessment that was not in the package showed no picker and the message that none of the patient's packages include it, and completing it left the package unchanged. With two eligible packages the picker listed both, started on "Not part of a package", kept **Add to package** disabled until one was chosen, and the chosen package held the session while the other stayed untouched. The sessions window showed Purchased, Completed, Booked and Remaining and the badges Booked overdue, No-show used and Completed. Edit History showed the used, restored and released lines with names and 12-hour times. I looked at the screenshots. The confirm, check-in, start and complete steps were sent through the app's API, because no screen has a button for them (the server has these routes; no front-end code calls them). The cancel step was also sent through the API, although a Cancel Appointment dialog exists; I did not click it in this run.
**Known limitations / unresolved issues:**
- Not tested in a browser other than Chrome, on a phone, or on production. The manual's screenshots 17.4 and 17.4.1 show the old card and need re-capturing.
- The no-show setting is one rule per clinic. A per-service rule is not built.
- A package edit that lowers a quantity can still not go below the sessions held (existing rule).
- Soft-deleted appointments are not listed in the sessions window; their lines stay in the history.
- A hard-deleted appointment leaves a package link with no appointment (existing design); it never counts.
- The refusal that stops a negative balance (bringing a cancelled appointment back when no session is free) is proven by backend tests only. No screen can bring a cancelled appointment back, so it was not clicked in a browser.
- The browser run sent the confirm, check-in, start and complete steps through the app's API, because no screen has a button for them. It also sent the cancel step through the API, so cancelling from the Cancel Appointment dialog is not covered by a browser check (backend tests cover the route). Saving a clinical note to complete an appointment was not clicked either. The rest was clicked.
- The full backend regression ran on a working tree that also held another session's unfinished client concern 9 changes (accounts and the staff form), so the accounts count includes their tests.
**Regression risks:** any code that changes an appointment's status now runs the package rules (one lookup per save that can change the status); the Diary, check-in, completion, cancellation, patient reminder links, clinical notes, reschedule links and deletion were all covered by tests; the package list query count is unchanged.

---

## 2026-12-26 — Client concern 8.C: an online booking by a returning client lands on that client's own profile; an archived client is refused; a possible duplicate shows staff a notice; the public reply is trimmed

**Status:** Implemented (working tree; tested locally; not committed or deployed). Of the rest of item 8: 8.D to 8.G are **Proposed** and not built.
**Module / feature:** Online booking (patient portal) and Clients: `patients` matching service, public portal views and serializers, the client page and the appointment, the booking page's returning-client step, user manual chapters 14 and 25 (text only). Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 8.C. Decision record: [ADR-017](ARCHITECTURE.md). Behavior: [FEATURES.md](FEATURES.md#online-booking-patient-portal). Deep dive: [features/online-booking-existing-clients.md](features/online-booking-existing-clients.md).

**Original behavior:** a probe on the old code (scratch database, test data) showed:
- An existing client who typed a different email in the full form got a second profile. The "merge suggestion" the code claimed to log was never written (the call used fields the log table does not have, failed every time and was only logged as a warning).
- An archived client was welcomed back, and the booking was saved on the archived profile (against the Owner's O-4 rule).
- A profile merged into another could be chosen. Two live profiles with the same email were chosen differently by the booking page (newest) and the matching engine (oldest).
- The booking reply returned the stored full name, the full phone and the internal client number to anyone who typed a known email and date of birth.
- A returning client with no phone on file could not book (400 "This field may not be blank"); a phone stored in the local format was compared with the international form; an unreadable date of birth in the returning route ended in a server error.
**Problem / requirement:** client report 8.C: packages must not be bookable online; patients keep booking individual services; an existing patient's booking links to their profile; no duplicate profiles; records, appointments and packages stay on one patient; link by a unique identifier. The client assumed patients sign in. **Owner decisions (2026-12-26):** no patient sign-in; the matching rule stays; staff get a notification only (no other function) on the client page and the appointment; trim the booking reply; packages stay internal ("Patients book appointments, not package sessions").
**Reason for the change:** the rule is unchanged, so the work is in what happens around it: link a recognised client by their own record, never to an archived or merged-away profile, and make a partial match visible. See ADR-017.

**Files modified:**
- `backend/apps/patients/models.py` — `Patient.possible_duplicate_of` (self foreign key, `SET_NULL`, not editable) and `possible_duplicate_fields`.
- `backend/apps/patients/migrations/0046_patient_possible_duplicate.py` — **new**, additive (two columns).
- `backend/apps/patients/services/matching_service.py` — `find_returning_patient` and `ReturningLookup`; `ArchivedClientError`; `describe_matched_fields`; candidates exclude deleted and merged-away profiles and are ordered non-archived first, then oldest (rule unchanged).
- `backend/apps/patients/services/duplicate_notice.py` — **new**: `possible_duplicate_notice(patient, user)` and the shared client-scope rule `patient_scope_branch_ids(user)`.
- `backend/apps/patients/views.py` — `_confirm_portal_booking(..., known_patient=)`; the email check and the booking share the lookup; the archived-client refusal (`_not_bookable_response`); the failing merge-log call removed from online booking and from staff "add client"; a client with no phone can book; the client list uses the shared scope rule; staff Confirm warns for an archived client.
- `backend/apps/patients/serializers.py` — `PatientSerializer.duplicate_notice` (the raw link and fields are never returned); the public booking reply is trimmed.
- `backend/apps/appointments/serializers.py` — `patient_duplicate_notice`.
- `backend/apps/patients/test_online_booking_patient_matching.py` — **new**, 44 tests.
- `frontend/src/components/PossibleDuplicateNotice.tsx` and `possibleDuplicateText.ts` — **new**: the information-only banner and its sentence.
- `frontend/src/features/patients/PatientProfileLayout.tsx` — the banner above every client tab.
- `frontend/src/features/appointments/components/AppointmentView.tsx` — the banner under the appointment's header.
- `frontend/src/features/patient-portal/portal.api.ts`, `components/PatientDetailsForm.tsx`, `types/portal.ts` — the "contact the clinic" message at the email step; `patient_id` may be null.
- `frontend/src/types/patient.ts`, `frontend/src/types/appointment.ts` — the notice types.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter25.tsx`, `Chapter14.tsx` — text only.
- `frontend/tests/possible-duplicate-notice.test.mjs` — **new**, 7 tests.
- Docs: this entry, `CLIENT_CONCERNS_2026-12-23.md`, `FEATURES.md`, `ARCHITECTURE.md` (ADR-017), `features/online-booking-existing-clients.md` (new), `PROJECT_STATUS_AND_ROADMAP.md` (SEC-39, SEC-40).
- Not touched: the A2 and hero files (`App.tsx`, `Hero.tsx`, `manual-registry.ts` and the others) and `.claude/settings.json`.

**Frontend changes:**
- **Booking page:** an archived client's email and birth date show "We can't complete this booking online. Please contact <clinic> on <phone> or <email> to book your appointment." and offer neither "Welcome back" nor the new-patient form. The success page shows the first name and last initial for a returning client.
- **Client page and appointment:** an amber "Possible duplicate client" banner (role "note", no button or link) at the top of every client tab and under the appointment's header: "This client was created from an online booking and may already be registered as <Name (Client ID)> (or "a client of your clinic"). Matching details: <what matched>. If they are the same person, merge them from Clients."
- **User manual (text only):** chapter 25's online-booking tip now matches the real behavior; chapter 14 has a short note about the banner. No new screenshots.

**Backend changes:**
- **Returning route:** `find_returning_patient` searches the booked clinic and its branches for clients that are not deleted and not merged away, with that email (ignoring capitals) and date of birth; it prefers a client who is not archived, then the oldest; distinct names on one email and birth date (for example twins) mean "no match". The email check and the booking both use it, and the booking is saved against that client's record.
- **Archived client:** the email check answers `{"match": false, "not_bookable": true, "detail", "code", "clinic_phone", "clinic_email"}`; the booking is refused with HTTP 400 and the same body, before anything is saved. A booking saved a moment before the client was archived is deleted and refused.
- **Partial match:** a new profile is created as before, with `possible_duplicate_of` and `possible_duplicate_fields` set (not when the existing client is archived).
- **Notice:** `duplicate_notice` (client) and `patient_duplicate_notice` (appointment) are `{matched, other_full_name, other_patient_number}` or null; the other client's name and number are included only for a user whose branch scope includes that client's `home_branch`; null when either profile is deleted, archived or merged. The appointment field costs no query unless the client is flagged.
- **Reply:** `patient_id` is always null in the public reply; for a returning client the last name is an initial and the phone is empty. The stored booking and the staff booking list keep the full values.
- **Fixes:** a returning client with no phone on file can book; an unreadable date of birth is refused (400), not a server error; a phone stored in the local format links correctly.

**Database / migrations:** `patients.0046_patient_possible_duplicate` (two additive columns, no data change; profiles made before this carry no flag). `python manage.py makemigrations --check --dry-run` → "No changes detected".
**API / data contract:**
- Changed: `POST /api/public/portal/{token}/check-email/` (new `not_bookable` answer); `POST .../book/` (400 `not_bookable`; `patient_id` null; trimmed identity for a returning client).
- New read-only fields: `duplicate_notice` on clients; `patient_duplicate_notice` on appointments. Staff create-client still returns its own `possible_duplicate` flag (unchanged).
- Not changed: the portal's services and practitioners payloads, the package APIs.

**Business rules & decisions:**
- **Matching rule, name comparison and notifications unchanged** (Owner). "María" and "Maria", or a double space, still do not match.
- **Archived clients are refused online** (O-4, as for public rebooking), with the clinic's contact details; **the oldest live profile is chosen** among equals; **twins fall back to the full form**; **the notice has no dismiss** and shows on every client tab; **a client with no phone on file can book.** These are decisions I made, listed in the concerns note to confirm.
- **Packages never take part:** the booking path has no package logic; tests show a booking for a client with a package leaves its balance and history unchanged and that staff can still allocate the appointment afterwards.

**Tests executed:** (from `backend/` unless noted; `REDIS_URL= DB_NAME=pms_c8_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test <module> --noinput`)
- `apps.patients.test_online_booking_patient_matching` → **44 tests OK** (linking 9, choosing between similar profiles 6, a partial match 4, an archived client 6, the notice 10, the public reply 4, packages stay internal 5). Earlier, before two tests were added: `apps.patients` → 308 OK (266 plus 42).
- **Full backend regression** (every app, one app per command, on the scratch database, on the final backend code and tests): **1,580 tests run; every app finished OK with exit code 0; no FAIL or ERROR line.** Per app: accounts 316, appointments 229, billing 95, clinical_templates 95, clinics 110, common 35, gateway 49, letters 54 (OK, expected failures=1, as before), messages 4, outcomes 173, patients 310 (266 before, plus the 44 new), records 35, smsgateway 22, subscriptions 49, support 4. Five apps have no tests (contacts, integrations, inventory, notifications, reports). The last full run, for 8.B, was 1,536 tests, so the difference is exactly the 44 new tests.
- `python manage.py check` → **System check identified no issues (0 silenced)**; `python manage.py makemigrations --check --dry-run` → **No changes detected**, run on a scratch database migrated from zero (that migrate applied every migration with no error, including the ten new ones: `accounts.0028` and `0029`, `clinics.0024` to `0027`, `clinic_services.0005`, `patients.0044` to `0046`). A first attempt, before that database existed, gave the same answer with a warning that the migration history could not be checked.
- Frontend (from `frontend/`): `node --test tests/possible-duplicate-notice.test.mjs` → 7 of 7 (the real component and text file, rendered through Vite); `npm test` → **250 of 250**; `npx tsc -p tsconfig.app.json --noEmit` → exit 0; `npm run build` → `✓ built in 9.50s`; eslint on the twelve touched frontend files → the same problem counts as the last commit (`AppointmentView.tsx` 18, `PatientDetailsForm.tsx` 5, `types/patient.ts` 2) and none elsewhere; whole-project `npm run lint` → 504 problems (468 errors, 36 warnings), the existing backlog.
- **Deliberate breaks:** 24 (backend 20, frontend 4), each file restored byte for byte (SHA-256 compared). **The first run caught 22 of 24.** C2 (a merged-away profile chosen at the email step) and C6 (the full form not refused before saving) got through: the first was hidden by the "prefer a client who is not archived" rule, the second looked identical because the saved booking was deleted afterwards although it had already notified the staff. I added two tests and a staff-notification count (with a control that does count one for an accepted booking) and re-ran: **24 of 24 caught.**
- **Probe:** a failed confirmation after a public booking was saved returned HTTP 201 with status CONFIRMED and a reference number, and no appointment existed (a simulated `RuntimeError`).
- **Browser** (headless Chrome; scratch stack on ports 8100 and 4600; synthetic data; the public visitor, the Owner and a Branch Manager of one branch only in separate profiles): **40 checks pass.** Visitor 17 of 17: the returning-client route ("Welcome back! Patient: R.R., Phone ending in: 0001", no sign-in asked, success page "Rita R." only, no new profile, appointment on her profile, booking confirmed, full name kept on the booking); an archived client refused with the clinic's phone and email, and pressing Confirm Booking afterwards books nothing; a full form with a new email creates a profile flagged to the existing client. Staff 23 of 23: the banner on the client page (profile, appointments, invoices and packages tabs) above the profile card, no button or link in it, the same banner under the appointment's header, none for the existing client or for a client without a partial match, generic wording for a Branch Manager who cannot see the other client's branch, the banner gone after the existing merge function, and the other banner gone after the existing client is archived. The S4j check failed once because my script moved the Diary to the wrong week on a second visit, so I fixed the script and re-ran that check alone.

**Known limitations / unresolved issues:**
- A partial match still creates a second profile until staff merge it (Owner decision). The notice has no dismiss.
- **SEC-39:** no attempt limit on the email and birth-date step, which shows initials and the last four phone digits to anyone who knows both. **SEC-40:** if confirming a booking fails after it was saved, the patient still gets 201 "Booking Confirmed" and nothing is in the Diary (probe; older than 8.C). Both are rows in the roadmap, Proposed.
- Every online booking is saved as an "Initial" appointment, even for a returning client (hard-coded before 8.C); name variants (accents, double spaces) still create a profile; a one-time code for returning clients is not built (no-sign-in decision).
- **Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 768 px; production; a booking page with a clinic consent form enabled; a booking through a branch's own page in a browser (a backend test covers it); the Staff and Practitioner roles in a browser (backend tests cover the scope rule); the appointment banner for a viewer who cannot see the other branch (backend and frontend tests cover it); the confirmation email's appearance (a backend test checks its text with an in-memory mail backend); two backend workers; an old cached frontend against the new backend (the submit handler shows the server's `detail`, read in the code).
**Regression risks:** the booking page's returning-client step and success page; the client list's branch scope (the scope rule moved into a shared function; covered by the existing patients tests); the client page and appointment header (a new banner when a client is flagged); the staff "add client" duplicate warning (its log call was removed; the toast is unchanged); the matching engine's ordering of equal matches (now oldest first).

## 2026-12-26 — Client concern 8.B: a package belongs to the patient; each used session records its appointment and clinical case; "View sessions" window; clearer package list on the appointment

**Status:** Implemented (working tree; tested locally; not committed or deployed). Of the rest of item 8: 8.C needs no change (owner decision: no patient sign-in); 8.D to 8.G are **Proposed** and not built. Superseded (2026-12-26): "8.C needs no change" was out of date; 8.C was then implemented, see the entry "Client concern 8.C" above.
**Module / feature:** Private Package Sessions → assigning a package to the patient (`patients` package service, serializer and API; the client's package page; the appointment's package card; the Add Private Package Session dialog; user manual chapter 17). Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 8.B. Decision record: [ADR-016](ARCHITECTURE.md). Behavior: [FEATURES.md](FEATURES.md#package-assignment-to-the-patient-client-concern-8b-2026-12-26). Spec: [features/private-package-sessions.md](features/private-package-sessions.md) §15.

**Original behavior:**
- A package already belonged to the patient: it has no case, a used session points at an appointment, closing a case touched no package, a package could be added twice (each with its own invoice), and an appointment for a service the package does not include was refused. No test said so.
- Nothing listed which appointment and which clinical case each used session went to. The package page showed only "used / remaining" per service, and the history line for an added appointment read "Appointment #142 assigned (service, session 1 of 6)" with no date, time or case.
- In the Add Private Package Session dialog, "+ Create a new Case" filled the new Case's title with the package's name (for example "6 Physiotherapy Sessions"), so a package looked like a case.
- Two purchases of the same package looked identical in the appointment's package list, and an expired package was offered there although the server then refused it.

**Problem / requirement:** client report 8.B (Patient package assignment): (1) assign packages to patient profiles, not to individual clinical cases; (2) the same package can be purchased more than once, each purchase keeping its own balance and payment history; (3) unused sessions carry over between the patient's cases; (4) closing or discharging a case does not close the patient's package; (5) a package can only be used for the services it includes; (6) record which appointment and clinical case each completed session relates to. Example: six physiotherapy sessions, three used for a right shoulder case, one for a left knee case, two left on the profile.

**Reason for the change:** the audit showed that points 1 to 5 already hold in the code, so they are proven with tests and not rebuilt; only point 6 and three small gaps needed code. The case of a used session is **read from the appointment** (ADR-016) and not copied onto the session, because a second copy would go stale when staff move an appointment to another case and would need a migration and a back-fill. The history has to say what was true at the time, so it keeps a snapshot instead.

**Files modified:**
- `backend/apps/patients/services/package_service.py` — `used_sessions(package)`; `_appointment_snapshot(appointment)`; the audit entries for adding and removing an appointment now store `appointment_date`, `appointment_time` and `case`.
- `backend/apps/patients/package_serializers.py` — `PrivatePackageUsedSessionSerializer` (new).
- `backend/apps/patients/package_views.py` — `GET /api/private-packages/{id}/used-sessions/`.
- `backend/apps/patients/test_package_patient_assignment.py` — **new**, 43 tests.
- `frontend/src/features/patients/privatePackages.api.ts` — types for the snapshot and a used session; `getPrivatePackageUsedSessions`.
- `frontend/src/features/patients/privatePackageSessions.ts` — **new**: pure helpers (12-hour time and date text, grouping by case, which packages an appointment can use and why none can, option labels).
- `frontend/src/features/patients/privatePackageHistory.ts` — the appointment and case in the history lines.
- `frontend/src/features/patients/components/PrivatePackageSessionsModal.tsx` — **new**: the "Package sessions" window.
- `frontend/src/features/patients/pages/PatientPrivatePackagesPage.tsx` — the **View sessions** link and window.
- `frontend/src/features/appointments/components/AppointmentPrivatePackageCard.tsx` — the clearer package list and the explanation when none can be used.
- `frontend/src/features/patients/components/PrivatePackageModal.tsx` — a new Case's title is no longer filled with the package name; helper text.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` — text only (17.2, 17.3, 17.4, 17.6).
- `frontend/tests/package-sessions.test.mjs` — **new**, 34 tests.
- Docs: this entry, `CLIENT_CONCERNS_2026-12-23.md`, `FEATURES.md`, `ARCHITECTURE.md` (ADR-016), `features/private-package-sessions.md` (§5, §9, new §15), `PROJECT_STATUS_AND_ROADMAP.md`.
- Not touched: the A2 and hero files (`App.tsx`, `Hero.tsx`, `manual-registry.ts` and the others) and `.claude/settings.json`.

**Frontend changes:**
- **View sessions** (a new link under the progress bar of every package, aria-label "View the sessions of <title>") opens the "Package sessions" window: the package title, invoice number and purchase day; "N of M sessions used" and "K remaining"; what is left per service; "By clinical case" chips (a closed case is marked, with its session count); a table of appointment (date, 12-hour time and number), service, status, practitioner and clinical case (a **Discharged** or **Archived** tag on its own line, or "No clinical case"); a note that the package belongs to the patient; and "No session has been used yet" when there is none. The window is `max-w-4xl` so the five columns fit without sideways scrolling from 768 px wide (see the layout fix under Tests).
- **The appointment's package list:** only active, unexpired packages that include the appointment's service and have a session left for it; oldest purchase first; each option reads `name · invoice number · bought date · valid until date — N sessions left for service`. When none qualifies, the card says why: "None of this patient's active packages can be used for X: one has no session left for it; 2 have expired; 3 do not include it." (or "This patient has no active package.").
- **Add Private Package Session:** a new Case's title starts blank with the placeholder "e.g. Right shoulder rehabilitation"; the dialog says "The package stays with the patient, whichever Case the appointment is in." The existing check "Enter a title for the new Case." still stops a blank title.
- **History:** "Appointment #142 on December 28, 2026, 9:00 AM assigned (Physio Session, session 1 of 6)." followed by "Clinical case: X." or "No clinical case."; the same for removals. Entries written before this change keep their old wording. Every time shows AM or PM.
- **User manual, chapter 17 (text only):** 17.2 gets View sessions and a callout "A package belongs to the patient, not to a clinical case"; 17.3 says to name a new case after the condition; 17.4 describes what the list shows and adds the callout "If no package is offered"; 17.6 says the history now names the appointment and case. No new screenshots; `manual-registry.ts` is untouched.

**Backend changes:**
- `package_service.used_sessions(package)` returns the counted usages of one package with `select_related` on the service, practitioner, case and creator, ordered by appointment date, start time and id. It reuses `_counted_usages` (an appointment that is present, not deleted and not Cancelled; a No-show or DNA stays), so the rows always add up to `used_sessions`.
- `PrivatePackageUsedSessionSerializer`: `id, appointment, appointment_date, appointment_start_time, appointment_status, appointment_status_display, service, service_name, service_color, practitioner_name, case, assigned_by_name, assigned_at`; `case` is `{id, title, status, is_archived}` or `null`.
- `used-sessions` is a read-only action on the existing package viewset, so it has the package's permissions and queryset (clinic group and branch scope).
- `assign_appointment` and `unassign_appointment` add the snapshot to the audit entry's `changes`.

**Database / migrations:** None. `makemigrations --check --dry-run` → "No changes detected". The snapshot goes into the audit log's existing `changes` JSON; existing rows are not changed.
**API / data contract:**
- New: `GET /api/private-packages/{id}/used-sessions/` (fields above).
- Changed: the `changes` of `APPOINTMENT_ASSIGNED` and `APPOINTMENT_UNASSIGNED` history entries gain `appointment_date` (ISO date), `appointment_time` (`HH:MM`) and `case` (`{id, title}` or `null`). Older entries lack them.
- Nothing is added to the public booking and portal endpoints.

**Business rules & decisions:**
- **Already true, now proven by 43 tests:** a package has the patient and no case; an appointment with no case can use a session; discharging or archiving a case leaves the package Active with the same balance and writes nothing to its history; the remaining sessions still go to another case; the same package can be added twice with separate invoices, balances and payments; a service outside the package is refused (HTTP 400) and nothing changes.
- **The case is read from the appointment** (ADR-016), so the list always matches the appointment. If staff move an appointment to another case, its row follows; the history keeps the earlier case.
- **Payment history stays on the invoice** (client → Invoices). No payment list was added to the package API: it would widen what every package role can read before the 8.G role table exists.
- **The used-sessions list has the package's own access:** every role that can read a package can read it, practitioners included, until 8.G.
- **Not changed:** a session is still used as soon as an appointment is added to the package, not when it is Completed (8.D), so the window can list scheduled appointments, and shows each one's status; no-show and DNA stay used; the package invoice, the ₱0 covered lines and the balances.
- **Small behavior changes, on purpose:** the appointment's package list no longer offers an expired package (the server already refused it); a new Case made in the Add dialog is no longer named after the package.

**Tests executed:** (from `backend/` unless noted; `REDIS_URL= DB_NAME=pms_c8_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test <module> --noinput`)
- `apps.patients.test_package_patient_assignment` → **43 tests OK**: the package belongs to the patient (4), sessions carry over between cases (11: the client's example leaves two sessions on the profile; a third case can use them; a case-less appointment; every row's contents; date and time order whatever the order added; a cancelled or deleted appointment is not listed; a no-show stays listed; rows add up to "used"; only this package's sessions; moving an appointment to another case moves its row but not the history), closing a case leaves the package (6), the same package bought twice (7), only the included services (3), the history records the case (5: date, time and case; no case; removal; the case renamed; the case removed) and who can read the list (7: parity with reading the package for every role, the four package roles, read-only, signed out, another clinic, another branch, query count constant for 1 and 6 rows).
- The existing package modules, each its own command, after the audit-snapshot change: `test_private_package_assignment` 27 OK; `test_private_package_api` 42 OK; `test_private_package_billing` 16 OK (a logged "boom" ERROR line is an expected simulated failure); `test_private_package_models` 15 OK; `test_package_templates` 61 OK; `test_package_case_conversion` 13 OK.
- `python manage.py check` → "System check identified no issues (0 silenced)"; `python manage.py makemigrations --check --dry-run` → "No changes detected".
- **Full backend regression** (every app, one app per command, on the scratch database, on the final backend code): **1,536 tests run; every app finished OK with exit code 0; no FAIL or ERROR line.** Per app: accounts 316, appointments 229, billing 95, clinical_templates 95, clinics 110, common 35, gateway 49, letters 54 (OK, expected failures=1, as before), messages 4, outcomes 173, patients 266 (223 before, plus the 43 new), records 35, smsgateway 22, subscriptions 49, support 4. Five apps have no tests (contacts, integrations, inventory, notifications, reports). The last full run, for 8.A, was 1,493 tests, so the difference is exactly the 43 new tests.
- `node --test tests/package-sessions.test.mjs` (from `frontend/`) → **34 of 34 pass** (the real helper files, loaded through Vite): times and dates, sessions by clinical case, which package an appointment can use, telling two purchases apart, why no package can be used, and the history lines (old entries keep their wording; no 24-hour times). `npm test` → **243 tests, 243 pass** (209 earlier + 34).
- Final frontend gate, run after the last edit (the sessions-window layout fix and the manual text): `npx tsc -p tsconfig.app.json --noEmit` → exit 0; `npm run build` → `✓ built in 9.80s` (the existing chunk-size warning only); `npx eslint` on the eight touched frontend files (`privatePackages.api.ts`, `privatePackageSessions.ts`, `privatePackageHistory.ts`, `PrivatePackageSessionsModal.tsx`, `PatientPrivatePackagesPage.tsx`, `AppointmentPrivatePackageCard.tsx`, `PrivatePackageModal.tsx`, `Chapter17.tsx`) → exit 0, 0 problems (each also 0 problems at `HEAD`, for the six that exist there).
- **Deliberate breaks (mutation checks):** 20, one at a time, each file restored byte for byte (SHA-256 compared before and after, and a scan found no leftover change). Backend (12): a cancelled or deleted appointment still listed as a used session; the history keeping no case; an assignment writing no appointment snapshot; sessions listed newest-added first instead of by appointment date and time; the list showing no case; archiving a case closing the patient's packages; a package able to serve only one case; a service outside the package taken from its first service; buying the same clinic package again returning the first purchase; the sessions list ignoring the clinic and branch scope; the list running a query per row; a payment on one purchase changing the other. Frontend (8): an expired package offered in the picker; the newest purchase listed first; two purchases looking the same in the picker (split into "no purchase day" and "no invoice number"); sessions with no case counted first; times shown in 24-hour form; the history showing no case; a service the package lacks treated as eligible. **The first full run caught 18 of 19:** the newest-first ordering survived, because my first ordering test added the sessions in an order where newest-first happened to equal date order. I rewrote it to add the sessions in three different orders, including an appointment tomorrow at 6:00 AM, and re-ran: **20 of 20 caught** in all.
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data, separate profiles for front desk and the Owner): **37 of 37 checks pass** on the second attempt. A: front desk adds the clinic package, no case is created or linked, the Add dialog's new Case title is blank with the placeholder and the helper sentence. B: the client's example, three sessions for a right shoulder case and one for a left knee case, shows 4 of 6 used and 2 remaining and the package is still tied to no case. C: View sessions shows 4 of 6 used and 2 remaining, the remaining by service, three sessions for the shoulder and one for the knee, 12-hour times, practitioner and status, and the note that the package belongs to the patient. D: the Owner discharges the shoulder case and archives the knee case and the package stays Active with the same balance. E: a fifth session is used for the archived case; the window marks Closed, Discharged and Archived and still lists those sessions. F: a second purchase of the same package sits next to the first with its own invoice number (INV-…-0001 and -0002), 5 used and 1 left against 0 used and 6 left. G: the appointment's list offers both purchases, older first, each with its own sessions left; the session is taken from the one chosen; the second purchase records a third case ("Lower back pain"). H: with one purchase expired only the other is offered; with both expired the card says "None of this patient's active packages can be used for Physiotherapy Session: 2 have expired."; the patient page shows both as Expired and still Active. The first attempt passed A to D and then stopped at E because of my script: the Diary grid scrolls inside the page and the 1:00 PM block sat under the sticky footer row, so the click missed it. It was a script problem, not a product problem; I fixed the script and repeated the whole run from clean data.
- **History lines in a browser** (a separate small run on the data the main run left, because the 37 checks did not open Edit History): **6 of 6 checks pass.** The older purchase's Edit History lists its five sessions as, for example, "Appointment #5 on December 26, 2026, 1:00 PM assigned (Physiotherapy Session, session 5 of 6)." followed by "Clinical case: Left knee rehabilitation." (the shoulder case for the first three), the newer purchase's line names "Lower back pain", every time is in 12-hour form and each line says which session it was. I looked at the screenshot: it lays out cleanly.
- **Layout fix found by eye, then re-checked:** the screenshot of the sessions window showed the **Discharged** and **Archived** tags cut off at the right edge, because the five-column table was wider than the window. I widened the window (`max-w-3xl` to `max-w-4xl`), tightened the cell padding and put the tag under the case title. A small script then measured the window at 1440, 1100, 900 and 768 px wide: **8 of 8 checks pass** (no sideways scrolling and both tags shown at every width), and I looked at the 1440 and 768 screenshots. The 37 checks above ran before this CSS-only change and were not repeated.

**Known limitations / unresolved issues:**
- Until 8.D, a session is used when an appointment is added to the package, so View sessions can list scheduled and confirmed appointments as used; each row shows its status.
- The sessions window shows an appointment's case as of today; only the history keeps the earlier case.
- Practitioners can read the used-sessions list and the clinic packages' prices (8.G).
- Payment history is only on each purchase's invoice; there is no payment list on the package.
- The manual's chapter 17 screenshots show the screens as they were; the text is updated. The manual's search list (`manual-registry.ts`, your A2 file) has no "Clinic Packages" or "View sessions" words.
- **Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 768 px; production; the Practitioner's view in a browser (backend tests cover that role); a clinic with several branches in a browser (backend tests cover it); a patient with more than two purchases of the same package in a browser (helper tests cover it); the "Enter a title for the new Case." message in a browser (it is existing code, read but not exercised this time).
**Regression risks:** the appointment's package card (it now hides expired packages and shows more text in each option; an appointment that used to list an expired package now shows the explanation); the history lines for appointments added to a package; the Add Private Package Session dialog (staff must now type a title for a new Case); the package page rows (a new link); the sessions list's date and time ordering. No migration, so a rollback is code only.

## 2026-12-26 — Client concern 8.A: clinic packages (standard private session packages) under Manage, added to a client from a clinic package, with an optional validity period

**Status:** Implemented (working tree; tested locally; not committed or deployed). Parts 8.B to 8.G of the client's item 8 are **Proposed** and not built.
**Module / feature:** Private Package Sessions → clinic package templates (`patients` models, services and API; Manage → Clinical → Clinic Packages; the Add Private Package Session dialog; the client's package list; user manual chapter 17). Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 8.A. Decision record: [ADR-015](ARCHITECTURE.md). Behavior: [FEATURES.md](FEATURES.md#clinic-packages-client-concern-8a-2026-12-26). Spec: [features/private-package-sessions.md](features/private-package-sessions.md) §14.

**Original behavior:**
- Private Package Sessions already existed (built 2026-10-20, on `origin/main` since 2026-10-21), but only under **Clients → a client → Private Package Sessions**, and every package was typed by hand for one client: a title, a price, and each service with its quantity. A clinic had no way to define "our 6-session package" once, so the same package could carry different names and prices for different clients.
- Nothing about packages was under **Manage** or **Setup**. Chapter 17 of the user manual said to "open the Private Package Sessions page" without saying that the page is in the client's profile, which is why the client could not find it.
- Owner, Branch Manager, Staff and Practitioner could all create and edit a package. A package had no validity period.

**Problem / requirement:** client report 8.A (Missing or unclear functionality and UI/UX, High): private session packages should be standard, clinic-defined packages rather than customised for each client, managed internally for billing and session tracking, and never offered as services in online booking. Eight points: (1) an administrator creates predefined packages such as 4, 6 or 8 sessions; (2) the clinic sets the number of sessions and the price; (3) a package can include one or more services already in Clinic Services; (4) the sessions allocated to each included service are tracked separately; (5) an administrator edits, activates or deactivates a package; (6) active packages are available to staff to assign to clients; (7) packages stay hidden from online booking; (8) changing a package never affects packages clients already have. Example: neurological rehabilitation = one initial assessment, six treatments, one reassessment, at a price set independently of the service prices. Owner decisions (2026-12-23): packages stay in the client's sidebar and hidden from online booking; clinic packages live under Manage and are kept by the Owner and Branch Manager; "Add Private Package Session" starts from a clinic package; an Owner or Branch Manager can still make a one-off custom package; changes to a clinic package never reach packages already given.

**Reason for the change:** the package a client holds must keep the name, price and services the client bought, so adding a package **copies** the clinic package (ADR-015). The client's package keeps only a pointer back (`source_template`, emptied if the clinic package were ever removed) and no live link. The alternatives (a live link, where every edit would rewrite what clients bought; a JSON snapshot, which the existing package tables already provide better; a list per branch, when Clinic Services is one catalogue per clinic) are in ADR-015. ADR-001's earlier "reusable package-definition catalogue: deferred" is marked Superseded (2026-12-26).

**Files modified:**
- `backend/apps/patients/models.py` — `PackageTemplate` and `PackageTemplateItem` (new); `PrivatePackageSession.source_template` and `expires_on`.
- `backend/apps/patients/migrations/0045_package_templates.py` — **new**, additive.
- `backend/apps/patients/services/package_template_service.py` — **new**: validation, `templates_for`, `create_template`, `update_template`, `unavailable_service_names`.
- `backend/apps/patients/services/package_service.py` — `create_package_from_template`; `create_package(template=, expires_on=)`; the expiry rule in `assign_appointment`.
- `backend/apps/patients/package_serializers.py` — template read and write serializers; `source_template`, `source_template_name`, `expires_on`, `is_expired` on the package; `template` on the create input.
- `backend/apps/patients/package_views.py` — `PACKAGE_TEMPLATE_ROLES`; create from a template for the four package roles; a custom package for Owner and Branch Manager only (403 `CUSTOM_PACKAGE_DENIED`); a template sent together with a name, price or services is refused.
- `backend/apps/patients/package_template_views.py` — **new**: `PackageTemplateViewSet`.
- `backend/apps/patients/urls.py` — `/api/package-templates/`.
- `backend/apps/patients/test_package_templates.py` — **new**, 61 tests. `backend/apps/patients/test_private_package_api.py` — two existing tests changed (below).
- `frontend/src/features/patients/packageTemplates.api.ts`, `packageTemplates.helpers.ts`, `hooks/usePackageTemplates.ts` — **new**: API, pure helpers (checks, labels, totals) and the React Query hook.
- `frontend/src/features/manage/pages/clinical/ClinicPackages.tsx` and `components/PackageTemplateFormModal.tsx` — **new**: the Manage page and the add/edit dialog.
- `frontend/src/features/manage/Manage.tsx` — the menu item Clinical → Clinic Packages.
- `frontend/src/features/patients/privatePackages.api.ts`, `components/PrivatePackageModal.tsx`, `pages/PatientPrivatePackagesPage.tsx`, `privatePackageHistory.ts` — Add Private Package Session starts from a clinic package; the valid-until and Expired display; the history lines.
- `frontend/src/features/landing/components/user-manual/chapters/Chapter17.tsx` — text only (below).
- `frontend/tests/package-templates.test.mjs` — **new**, 31 tests.
- Docs: this entry, `CLIENT_CONCERNS_2026-12-23.md`, `FEATURES.md`, `ARCHITECTURE.md` (ADR-015), `features/private-package-sessions.md`, `PROJECT_STATUS_AND_ROADMAP.md`.
- Not touched: the A2 and hero files (`App.tsx`, `Hero.tsx`, `manual-registry.ts` and the others) and `.claude/settings.json`.

**Frontend changes:**
- **Manage → Clinical → Clinic Packages** (new page). A table with the package name and description, the services with their sessions, the total sessions, the price (with "Separately ₱X": what the same sessions cost at the service prices), how long it is valid, how many clients were given it, and the status. Filters All, Active and Turned off, each with a count. Owner and Branch Manager see **Add package**, an edit pencil and a turn off / turn on button on each row. Everyone else sees the list and the note "Only an Owner or Branch Manager can add or change clinic packages." A package whose service was turned off or removed shows **Needs attention**.
- **Add or edit dialog:** package name, optional description, one or more service rows (a service picker listing the clinic's active services with their prices, and a sessions box), "Add another service", a live line "N sessions in total · the same sessions bought one by one cost ₱X", the package price (its own box, "does not have to match the service prices"), "Valid for (days, optional)", and "Available to staff". Mistakes are explained next to the Save button: empty name, no service, the same service twice, a quantity below 1 or above 999, a price with a comma or a minus sign or more than two decimals, a price above ₱99,999,999.99, validity outside 1 to 3,650 days. When clients already hold the package the dialog says so and that changes apply only from now on.
- **Add Private Package Session** (client sidebar): a **Clinic package** list (name, number of sessions, price; unusable ones are shown disabled), a summary card (price, sessions, valid for, "This client gets their own copy. Changing the clinic package later will not change it."), the included services with their sessions locked, Notes, and **Add package** (disabled until a usable clinic package is chosen). Owner and Branch Manager also have a **From a clinic package | Custom package** switch; Custom shows the earlier form (title, services, price) with a note that it is a one-off. When the clinic has no packages the dialog says so: front desk is told to ask an Owner or Branch Manager; Owner and Branch Manager get **Open Clinic Packages** and **Make a custom package**.
- **Client's package list and edit dialog:** "Valid until MMM d, yyyy" under the package name; a red **Expired** badge (and "Expired MMM d, yyyy") for an Active package past its last day; the edit dialog says which clinic package it came from. History lines: `Made from the clinic package "X".` and `Valid until <date>.`
- **User manual, chapter 17:** a new first section 17.1 "Setting Up Clinic Packages" (steps; changes never reach packages already given; packages are staff-only and not in online booking; who can set them up; Needs attention). The earlier 17.1 to 17.5 became 17.2 to 17.6 (headings, overview chips and screenshot captions renumbered; the image files keep their names); the add-package steps were rewritten around "Clinic package"; the roles callout and summary were updated; expiry callouts added. Text only; no new screenshots.

**Backend changes:**
- `PackageTemplate` (clinic, name, description, price, `validity_days`, `is_active`, created and modified by) and `PackageTemplateItem` (service, quantity, position). The template belongs to the **main clinic** and is shared by its branches. The name is unique per clinic ignoring capitals (a database constraint on `Lower(name)`, plus a check with a clear message). Price at least 0 and at most 99,999,999.99; 1 to 999 sessions per service; validity 1 to 3,650 days or none; a service listed once; a service must be active, not removed, and in the clinic.
- `create_package_from_template`: the server builds the package, so nothing the browser sends can change its name, price or services; the template row is locked while it is read; the package gets the template's name, price and services; `expires_on` is today plus `validity_days` (the last usable day, inclusive); an inactive template, a template with no services or one with an unavailable service is refused with a message naming the fix.
- `assign_appointment` refuses an appointment dated after `expires_on`. `is_expired` is computed (`expires_on` before today); the stored status stays Active.
- `/api/package-templates/`: read for any signed-in user of the clinic (including inactive packages; the add dialog asks for `?is_active=true`); create and edit for Owner and Branch Manager only; **no delete** (a package that is no longer wanted is turned off).
- `POST /api/private-packages/` with `template`: Owner, Branch Manager, Staff and Practitioner (the four package roles, unchanged). Without `template` (a custom package): Owner and Branch Manager only; anyone else gets 403 `CUSTOM_PACKAGE_DENIED`. A `template` sent with `title`, `price` or `items` is refused with 400, not ignored.

**Database / migrations:** `patients.0045_package_templates`: two new tables (`package_templates`, `package_template_items`) and two new nullable columns on `private_package_sessions` (`source_template_id`, `expires_on`). Additive; no data changes; existing packages keep no clinic package and no expiry. It applied cleanly on top of `0044` in a scratch database that already held clients and services. `makemigrations --check --dry-run` reports "No changes detected" on the final code.
**API / data contract:**
- `GET /api/package-templates/[?is_active=true]`, `POST`, `GET /{id}/`, `PATCH /{id}/`. Fields: `id, name, description, price, validity_days, is_active, items[{id, service, service_name, service_color, service_price, quantity, is_available}], total_sessions, regular_total, assigned_count, unavailable_services, created_by(_name), modified_by(_name), created_at, updated_at`. `PATCH` with `items` replaces the whole list of services.
- `PrivatePackageSession` gains `source_template`, `source_template_name`, `expires_on`, `is_expired`. The create input gains `template`.
- Nothing is added to the public booking and portal endpoints.

**Business rules & decisions:**
- **A client's package is a copy.** Editing, turning off or (if it were possible) removing a clinic package never changes a package already given; a test edits the clinic package after a client has it and compares every field (a deliberate break of this was caught).
- **Hidden from online booking:** the list is behind sign-in (a signed-out request gets 401), and the public booking data does not include packages. A test and a browser check both confirm no package name appears on the booking page.
- **Custom package: Owner and Branch Manager only** (owner decision). This is a **behavior change**: Staff and Practitioner could create a custom package before; the earlier rule (D3 in the Private Package Sessions spec, with the role codes ADMIN and ADMIN_ASSISTANT) is marked Superseded (2026-12-26) there. Two existing tests changed with it: the Staff custom-create test became an Owner and Branch Manager custom test plus a Staff create-from-clinic-package test, and `BranchScopeTests` now creates its package from a clinic package.
- **Validity counts from the day the package is added** and is enforced when an appointment is assigned: the last day is inclusive, a later appointment is refused. Appointments already assigned stay. The date is not editable on the client's package (8.E would revisit it).
- **Who can use the screen: the role, and the Manage permission.** The server allows Owner and Branch Manager by role and does not look at permission groups (as for the writes of the other package endpoints). The Manage screen also applies the permission group like every other Manage page: a Branch Manager has **View** on Manage → Clinical by default, so the page is read-only for them (the buttons show but cannot be clicked, with the usual "View Only" notice) until the Owner gives them **Edit** on Manage → Clinical. The Owner always can. Clinic Services behaves the same. Whether Branch Managers should have Edit there by default is the Owner's decision and is **not changed**.
- **Read access for all signed-in roles.** Any signed-in user of the clinic can read the clinic package list, as they can read Clinic Services. The client's role table (Practitioner: balances only, no prices) is part 8.G and is **not** applied yet; see the limitations.
- **Not changed:** a session is still used when an appointment is assigned to it, not when the appointment is Completed (8.D); editing an already-given package (price, services, status) is still open to the four package roles (8.G); the package invoice, the ₱0 covered appointment lines and the balances work as before.

**Tests executed:**
- `REDIS_URL= DB_NAME=pms_c8_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python -W ignore manage.py test apps.patients.test_package_templates --noinput` (from `backend/`) → **61 tests OK**. They cover creating (17), editing (10), permissions (7), adding a package from a clinic package (19), validity (5) and online booking (3): the client's example (1 + 6 + 1 sessions at a price below the services' total), every validation message, case-insensitive duplicate names, one clinic's packages invisible to another, branches sharing the main clinic's list, Owner and Branch Manager only, a signed-out request, copy semantics, expiry and an appointment after the last day, and no package data in the public booking payloads.
- **Full backend regression** (every app that has tests, one app per command, on the scratch database, on the final code including the last backend edit: a one-line change to the message shown when two people save the same clinic package name at the same moment): **1,493 tests run; every app finished OK with exit code 0; no FAIL or ERROR line.** Per app: accounts 316, appointments 229, billing 95, clinical_templates 95, clinics 110, common 35, gateway 49, letters 54 (OK, expected failures=1, as before), messages 4, outcomes 173, patients 223, records 35, smsgateway 22, subscriptions 49, support 4. Five apps have no tests (contacts, integrations, inventory, notifications, reports). The last full run (item 6) was 1,431; 8.A adds 62 (61 new, and one existing test split in two). Later: `manage.py check` → "System check identified no issues"; `manage.py makemigrations --check --dry-run` → "No changes detected".
- `node --test tests/package-templates.test.mjs` (from `frontend/`) → **31 tests, 31 pass**: the real `packageTemplates.helpers.ts` and `privatePackageHistory.ts`, loaded through Vite. `npm test` → **209 tests, 209 pass** (178 earlier + 31 new).
- Final frontend gate, run again after the browser checks: `npm test` → **209 tests, 209 pass**; `npx tsc -p tsconfig.app.json --noEmit` → exit 0; `npm run build` → `✓ built in 10.03s`; `npx eslint` on the five new frontend files, the test file and the six modified files (`Manage.tsx`, `privatePackages.api.ts`, `PrivatePackageModal.tsx`, `PatientPrivatePackagesPage.tsx`, `privatePackageHistory.ts`, `Chapter17.tsx`) → exit 0, 0 problems (each also 0 at `HEAD`; `Chapter17.tsx` was compared with the committed copy on its own).
- **Deliberate breaks (mutation checks):** 13, one at a time, each file restored byte for byte (SHA-256 compared before and after). Backend (8): Staff may write clinic packages; a custom package open to every role; editing a clinic package changes packages already given; expiry not enforced; a name, price or services sent with `template` ignored instead of refused; a turned-off clinic package still addable; branch users not seeing the main clinic's packages; the API open to signed-out visitors. Frontend (5): Staff counted as allowed to manage; the same service allowed twice; a price with commas accepted; a turned-off package not blocked; the history line "valid until" omitted. **13 of 13 caught** by the tests written for them (103 backend tests and 31 frontend tests were run against each break).
- **Browser** (headless Chrome, scratch stack, synthetic data; separate browser profiles for the Owner, front desk Staff, a Branch Manager and a signed-out visitor; **52 of 52 checks pass** in the main run and **7 of 7** in the Branch Manager permission run, both on the final code):
  - *A, the Owner sets up the client's example under Manage (16):* the page opens from the Manage menu and shows "No clinic packages yet"; the dialog lists the active services with prices; it totals 8 sessions against ₱11,500.00 bought separately; a service chosen in one row is disabled in the others; a price typed as `8,000` and an empty name are explained; the saved package shows its three services, 8 sessions, ₱8,000.00, "Separately ₱11,500.00" and 90 days, and the server holds the same; the same name in other capitals is refused with a clear message; editing reopens with what was saved and the change shows in the list; turning it off shows Turned off and leaves the Active filter empty; turning it on makes it Active again.
  - *B, front desk (13):* the Manage page is read-only with the note and no Add, Edit or Turn off buttons; Add Private Package Session offers the clinic package with its sessions and price, no Custom switch; the summary, locked services and copy notice show; the client's list shows 8 remaining and "Valid until" 90 days on; the stored copy has the right name, price and services, records the clinic package and `expires_on` of added-date + 90 days.
  - *C, the Owner changes the clinic package (8):* it shows 1 given to a client and the dialog says earlier packages are not affected; after renaming it, raising the price to ₱9,000.00 and making it 8 treatments, the client's package still has its own name, price and services in the database and on screen after a reload; the client's edit dialog says which clinic package it came from; the next client sees the new version.
  - *D, Owner custom package (4), E, expired (1), F, nothing available (4), H, Branch Manager (3):* the Owner has the From a clinic package / Custom package switch and a custom package is made with no clinic package and no expiry; an Active package past its last day shows **Expired** with the date; with no clinic packages front desk is told whom to ask, the Add button is disabled, and the Owner is offered Open Clinic Packages (which goes to the page) and Make a custom package; a Branch Manager can add a plain 4-session package. (Part H ran with the Branch Manager's default permissions and the script clicked through the screen's read-only guard, so it shows that the server accepts a Branch Manager; part I below is the realistic check.)
  - *G, online booking (3):* the public booking page loads and shows no clinic package name; the packages API answers a signed-out request with 401.
  - *I, a Branch Manager and the screen's own View / Edit guard (7):* with the default permissions (View on Manage → Clinical) the page opens with the "View Only" notice and a click on Add package does not reach the button (tested with `elementFromPoint`, so the guard is respected, not clicked through). After the Owner's permission group gives that Branch Manager Edit on Manage → Clinical, the notice is gone, the button can be clicked, and the Branch Manager adds a 6-session package that the server holds with the right price and services.
  - All 19 screenshots were checked by eye at 1440 × 1000: the Manage page (empty, filled, read-only, with the Expired badge), both dialogs, the client's list and edit dialog, the empty states, the View Only notice and the public booking page. They lay out cleanly. One wording point is in the limitations (a renamed clinic package).
  - Two earlier attempts of this run failed before any check because of my test script (it waited for a breadcrumb that the page shows in capitals, and read the service list a moment before it had loaded). Neither was a product problem; the script was fixed and the whole run repeated.

**Known limitations / unresolved issues:**
- **Only 8.A is built.** A session is still *used* when an appointment is assigned to it, not when the appointment is Completed (8.D). Payment, package statuses, the dashboard and the full role table (8.B, 8.E, 8.F, 8.G) are not built.
- **A Branch Manager has View on Manage → Clinical by default,** so with default permissions only the Owner can add or change clinic packages on screen, and a Branch Manager sees the page read-only (see the rules above). The server allows a Branch Manager by role whatever the permission group says; the screen is the stricter of the two, as it is for the other Manage pages.
- **Practitioners can read clinic package prices.** The list is open to every signed-in role, and Practitioners can still create a package from a clinic package and edit a package already given (price, services, status). Narrowing this is 8.G.
- **A renamed clinic package.** The note in the client's package edit dialog ("Made from the clinic package …") shows the clinic package's **current** name, so after a rename it can differ from the package's own title (the history line written at the time keeps the old name). The note says the two are independent.
- **No history on a clinic package** beyond who created it and who last changed it, and when.
- **Turned-off or removed services:** a clinic package that includes one shows Needs attention and cannot be added until an Owner or Branch Manager fixes it. Removing a service that a clinic package uses is not blocked.
- **Clinics need clinic packages first.** Until an Owner or Branch Manager adds some, front desk sees "Your clinic has no packages yet" and cannot add a package. Existing packages are unaffected and keep working.
- **Manual:** chapter 17's text matches the new flow but its screenshot of the add form still shows the old dialog, and the Manual's search list (`manual-registry.ts`, part of your uncommitted A2 work, untouched) has no "Clinic Packages" words yet.
- **Stale notes found:** `features/private-package-sessions.md` said "not yet deployed anywhere" and named roles ADMIN and ADMIN_ASSISTANT (both marked Superseded there); the `FEATURES.md` index row for Private Package Sessions says "migrations not yet applied to the dev database", which I could not verify and left flagged. Whether the feature was ever deployed to production needs an Owner check.
- **Needs attention** (a clinic package whose service was turned off or removed) is covered by backend and helper tests, not in a browser.
- **Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 1440 pixels; production; the Practitioner's view in a browser (the backend tests cover that role's rules); a clinic with several branches in a browser (backend tests cover branch sharing).

**Regression risks:**
- Creating a package: the custom path is now Owner and Branch Manager only, and the create input gained `template`. Re-check creating a package as each of the four roles, including the invoice that is created with it.
- Assigning an appointment to a package now checks the package's last day. Re-check assigning an appointment on the last day and the day after.
- The Add Private Package Session dialog, the client's package list and the package edit dialog changed.
- The Manage menu gained an item (Clinical → Clinic Packages).
- **Deploy order:** the backend first, with `python manage.py migrate` (`patients.0045` plus the earlier undeployed migrations `accounts.0028` and `0029`, `clinics.0024` to `0027`, `patients.0044` and `clinic_services.0005`), then the frontend. Then an Owner or Branch Manager adds the clinic's packages before front desk needs them.

## 2026-12-25 — Client concern 7: a public page no longer ends the sign-in used in another tab; an app page opened in a new tab shows a one-button "session ended" dialog in the other tabs

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Authentication → sessions across tabs (`store/auth.store.ts`, `lib/axios.ts`, new `lib/tabSession.ts` and `SessionEndedModal`); the user manual, the video guides, the landing page and the other public pages; booking, portal and other link-token pages. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 7. This is part 1 of task A4 in the [authentication plan](security/AUTHENTICATION_HARDENING_PLAN.md) (finding F4). Decision record: [ADR-014](ARCHITECTURE.md). Behavior: [FEATURES.md](FEATURES.md#authentication-sessions-across-tabs-and-sign-out-verified-2026-12-06).

**Original behavior:**
- Every page load, public pages included, ran the sign-in check (`verifyAuth`). A tab with no per-tab `session_active` marker (opened by typing the address, from a bookmark, or by a link that opens with no opener) was treated as a new browser session and **deleted the shared sign-in** for every tab: the two tokens and the stored user were removed, and the persisted copy (`auth-storage`) was overwritten with a signed-out one.
- Reproduced on 2026-12-25 in two real tabs (headless Chrome, scratch stack, synthetic data), following the client's steps. Tab 1 signed in on the dashboard. Tab 2 opened on `/user-manual` the way the address bar does. Tab 2's load deleted the two tokens and the stored user and overwrote the persisted sign-in with a signed-out copy. Tab 1 still showed the user's name, and its next 21 requests went out with no `Authorization` header (20 answered 401 "Authentication credentials were not provided.", one had no answer yet). The dashboard showed three error messages and "Error Loading Dashboard" with a **Retry** button. Retry reloads the page (`useDashboardData`), the reload found no tokens, and tab 1 landed on `/login`. These are steps 1 to 5 of the client's report.
- Every other public page did the same: the landing page, features, pricing, the legal pages, and the booking, portal and link pages.

**Problem / requirement:** client report 7 (Bug, High): opening Malasakit in another tab, for example the user manual or the video guides, ends the session in the first tab. This disrupts onboarding and can lose unsaved work. Owner decisions (2026-12-23 and 2026-12-25): public pages must never sign out a signed-in user; an app page opened in a new tab still signs everyone out, but the other tabs first show a warning with one button, "Okay, sign out"; closing the browser still signs out.

**Reason for the change:** the rule was right (a closed browser must end the sign-in) and its reach was wrong (it ran on public pages too and said nothing to the other tabs). The "no marker" check stays. On a public page it now makes the tab a **guest tab**: signed out in memory only, writing nothing to the shared storage. On an app page it still deletes the shared sign-in, now followed by an event that makes the other tabs show the dialog. See ADR-014 for the alternatives.

**Files modified:**
- `frontend/src/lib/tabSession.ts` — **new**: the list of public pages (`isPublicPath`); guest mode and the storage wrapper that ignores writes from a guest tab; the two events and how they travel (BroadcastChannel `malasakit-auth`, or storage events where it is missing); what a tab does with an event (`noticeFor`); the state of the notice; `canUseSharedSession`. It imports nothing from the app.
- `frontend/src/store/auth.store.ts` — `verifyAuth`: a public page with no marker makes the tab a guest; an app page with no marker keeps the wipe and announces `session-ended` (only if there was a sign-in to end). `setAuth`: leaves guest mode and announces `signed-in` when it is a new person (saving the same person again says nothing). `logout`: a guest tab never deletes the shared tokens. New `leaveSharedSession` for the dialog. The persisted store now writes through `tabAwareStorage`. The Diary-filter cleanup became one helper used by `logout` and `leaveSharedSession`.
- `frontend/src/lib/axios.ts` — a guest tab, and a tab showing the dialog, send no stored token, and a refused request there does not refresh, retry or end the session.
- `frontend/src/components/modals/SessionEndedModal.tsx` — **new**: the dialog and the listener that decides when to show it.
- `frontend/src/main.tsx` — mounts `SessionEndedModal` next to `<App />` (outside the router).
- `frontend/tests/tab-session.test.mjs` — **new**, 43 tests.
- Docs: this entry, `CLIENT_CONCERNS_2026-12-23.md`, `FEATURES.md`, `ARCHITECTURE.md` (ADR-014), `PROJECT_STATUS_AND_ROADMAP.md`, `security/AUTHENTICATION_HARDENING_PLAN.md`.
- Not touched: `frontend/src/app/App.tsx` (it holds unrelated uncommitted work; the dialog is mounted from `main.tsx` instead) and the other uncommitted A2 and hero files.

**Frontend changes:**
- **Public pages:** `/`, `/user-manual`, `/demo` (the video guides), `/login`, `/register` and its success and set-password pages, the forgot and reset password pages, features, pricing, roadmap, security, about, blog, contact, the four legal pages, and the link-token pages `/book`, `/portal`, `/client-form`, `/rebook`, `/confirm` and `/cancel` (each with anything below it). Case, a trailing slash, a query string or a hash do not matter. A page not on the list is an app page.
- **Guest tab:** opened on a public page with no marker. It shows the page as a visitor, with nothing signed in on screen, and leaves the shared tokens and the persisted copy exactly as they were. It sends no token (a guest tab's API calls carry no `Authorization` header) and never refreshes or ends the session. Signing in from it makes it a normal tab.
- **App page in a new tab:** the new tab deletes the shared sign-in, as before, and shows the sign-in page. If there was a sign-in to end, it tells the other tabs.
- **Dialog:** "Your session has ended", the reason, "Changes you had not saved on this page will be lost.", and one button, **Okay, sign out**. It has no close button; Escape, Tab and a click outside do nothing; the page behind is made inert; focus starts on the button and stays there. The two reasons read "Malasakit was opened in another tab or window, so your session in this tab has ended to protect your clinic's records." and "Another person signed in to Malasakit on this browser, so your session in this tab has ended to protect your clinic's records." The button ends only this tab's use of the sign-in and loads `/login`. It deletes no token, because storage may already hold someone else's sign-in (the one that caused the dialog).
- **Who sees it:** a signed-in tab, when another tab opens an app page, or when a different person signs in. The same person signing in again (a second tab, a second sign-in) does not interrupt anything.
- **While it is showing,** the tab sends no request under the stored sign-in, so it cannot act as the other person.

**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None. The two events (`session-ended {reason}`, `signed-in {userId}`) stay in the browser and never carry a token.

**Business rules & decisions:**
- **A public page never touches the sign-in used elsewhere** (owner decision). **An app page opened in a new tab still ends it and warns the other tabs** (owner decision). **Closing the browser still signs out.** The restart check passes in a browser (below).
- **The list of public pages is an allow-list.** Anything not on it behaves as before (a new tab on it ends the shared sign-in), so a page forgotten from the list can only keep today's behavior. A test reads `App.tsx` and fails if a page wrapped in `PublicRoute` is missing from the list.
- **A different person's sign-in also shows the dialog** (the "used by other users" part of the owner's wording). It is the safety net for the Critical account-switch finding (SEC-01) for sign-ins made from a tab running this code; the full fix (A1) is not built.
- **Wording is mine,** from the owner's "Your session has been used by other users…" ("just write the warning"). To confirm.
- **Not changed:** an ordinary Sign out in one tab still does not reach the others (SEC-02, plan A5); the idle tab's own 10-hour limit (F5); the five socket hooks; the rule that a signed-in tab opening a public page in the same tab is sent to the dashboard (`PublicRoute`).

**Tests executed:**
- `node --test tests/tab-session.test.mjs` (from `frontend/`) → **43 tests, 43 pass**. They run the real `tabSession.ts`, `axios.ts`, `auth.store.ts` and the dialog markup (loaded through Vite), with only the browser replaced.
- `npm test` → **178 tests (135 existing + 43 new), all pass.**
- `npx tsc -p tsconfig.app.json --noEmit` → no output (clean). `npm run build` → `✓ built in 11.22s`.
- Lint (`npx eslint -f json`, compared with the committed version): `tabSession.ts` 0 (new), `axios.ts` 0 (HEAD 0), `auth.store.ts` 1 (HEAD 1: the existing `no-explicit-any` in `verifyAuth`'s catch), `SessionEndedModal.tsx` 0 (new), `main.tsx` 0 (HEAD 0). No problem added. (The project as a whole already has many lint problems; they were not re-counted.)
- **Mutation checks:** 22 deliberate breaks, one at a time (public pages wipe again; a guest tab writes or removes the persisted copy, sends the stored token, or refreshes and ends the session on a 401; the app-page wipe stops announcing, or announces with nothing to end; signing in stays a guest; a guest tab's `logout` deletes the shared tokens; "Okay, sign out" deletes the tokens or rewrites the persisted copy; the same person interrupts a tab; saving the same person announces a sign-in; two pages missing from the public list; a second button in the dialog; any `session-ended` accepted; a token inside an event; the dialog tab keeps using the stored sign-in; the storage fallback leaves its key behind; a guest tab interrupted; the close-browser wipe removed). **22 of 22 caught** by the tests written for them, and every file was restored byte for byte (SHA-256 compared before and after each break).
- **Browser, two or more real tabs** (headless Chrome on a scratch stack, synthetic data; six scripted scenarios, **42 of 42 checks pass** on the final code):
  - *A, the client's steps (12):* tab 1 signed in; tab 2 opens `/user-manual` by address. Tab 2 shows the manual and leaves the tokens and the persisted sign-in in place, with no marker, and sends no authenticated request and meets no 401. Tab 1 keeps working (its requests carry the token and none is refused), shows its dashboard with no credentials error and no dialog, and stays signed in after a reload (the old "Retry"). Reloading the manual tab changes nothing. Another 22 public pages (video guides, landing, login, features, pricing, roadmap, security, about, blog, contact, the legal pages, forgot password, register, and booking, portal, client-form, confirm, cancel and rebook links), each opened as a new tab, never touch the sign-in, and tab 1 still works afterwards.
  - *B, a guest tab signs in as the same person (4):* the form shows (no jump to the dashboard), the tab signs in, tab 1 shows no dialog and keeps working.
  - *C, a different person signs in (10):* tab 1 shows the dialog naming another person, with exactly one button; focus is on it, the page behind is inert, the dialog is labelled; Escape, Tab and a click outside leave it in place with focus still on the button; storage holds the new person; "Okay, sign out" goes to `/login`, deletes nothing, leaves tab 1 with no marker; the new person's tab keeps working.
  - *D, an app page in a new tab (9):* the new tab lands on the sign-in page with nothing stored; tab 1 shows the dialog (another tab or window; the unsaved-changes warning; one button; focus and inert); when the new tab signs in meanwhile, the dialog keeps its first reason, and "Okay, sign out" takes tab 1 to the sign-in page without deleting the sign-in the new tab just made; the new tab keeps working.
  - *E, tabs of the same sign-in (4):* a tab opened with `window.open` copies the marker, shares the sign-in and opens Clients; tab 1 shows no dialog.
  - *F, closing the browser (3):* with the same profile and a new browser session, a public page opens as a visitor; an app page then ends the leftover sign-in; and opening the app straight away shows the sign-in page with nothing stored.
  - *Before the fix (reproduction):* the client's steps failed exactly as reported (see Original behavior).
  - *Layout:* the dialog fits fully on screen at 360 × 640, 640 × 360 and 820 × 1180 (Chrome emulation), with a 44 px button. One finding on the way: a click outside the button moved keyboard focus to the page body; it now stays on the button.
- **Backend:** no backend file was edited for this item (a file-time check found none changed during the work), so no backend suite was re-run. The last full run (item 6: 15 apps, 1,431 tests) is the latest.

**Known limitations / unresolved issues:**
- **Left-over tokens after a browser restart.** If the first page opened after the browser was closed is a public one, the old tokens stay in browser storage until an app page is opened or someone signs in. Nothing on screen can use them (the tab is a visitor), and the tokens were always on disk between sessions, but the old rule deleted them at the first page. Asking the other tabs first (plan A4) would close this; it was not built, because a sleeping tab would not answer and would lose its session, which is this bug again (ADR-014).
- **A visitor view in the new tab.** A new tab on `/` or `/login` shows the page as a visitor even though the browser is signed in elsewhere; it does not jump to the dashboard.
- **The signed-in tab itself still cannot show the manual.** `PublicRoute` sends a signed-in tab that opens a public page to the dashboard (unchanged), so the guides open in a new tab, as the client does.
- **A page left off the list.** A new public page that nobody adds to `PUBLIC_PATHS` in `tabSession.ts` still ends the sign-in used elsewhere when opened in a new tab. A typo in the address behaves the same way.
- **Tabs opened before the deploy** run the old code: they neither send nor understand the events until reloaded.
- **Other tabs, sockets:** an ordinary Sign out in one tab still leaves the others on screen with their live connections (SEC-02); the five socket hooks still read the stored token directly and run only on signed-in pages.
- **Not tested:** Safari, Firefox and Edge (BroadcastChannel is supported in current versions; the storage-event fallback is covered by a unit test only); a real phone (only emulated sizes); production; tabs that are asleep or discarded when the event is sent; browsers that restore tabs on start; the dialog with a screen reader.

**Regression risks:**
- The sign-in check at page load, `setAuth`, `logout` and both axios interceptors changed: re-check sign-in, sign-out, a reload while signed in, an expired access token (silent refresh) and the print previews that depend on it.
- The persisted store now writes through `tabAwareStorage`; a signed-in tab writes as before.
- A new public page must be added to the list in `lib/tabSession.ts`.
- Deploy order: frontend only, no migration, no backend change.

## 2026-12-25 — Client concern 6: a clinic's own disciplines (kept on the server, one list per clinic), a Manage page, and an optional Specialty

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Setup → Users → Staff (staff form and table); Manage → Clinical → Disciplines (new) and Clinic Services; the Diary's appointment screen and booking modal; online booking; letters; letter and note templates. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 6. Decision record: [ADR-013](ARCHITECTURE.md). Behavior: [FEATURES.md](FEATURES.md).

**Original behavior:**
- A clinic's own discipline ("Create Discipline…" in the staff form) existed only in the browser that created it (local storage key `pms_custom_disciplines_<clinicId>`). The server stored just its code on the practitioner. No page in Manage or Setup listed it, and another computer could not see its name.
- `Service.discipline` accepted only the six built-in disciplines. The Diary's appointment screen, the booking modal and online booking find a practitioner's services by matching the discipline code, so a practitioner with a clinic's own discipline matched no service.
- `Practitioner.specialization` (200 characters) already existed and showed in the Diary, the appointment editor and letters, but no form set it.
- The letter merge field `{{sender.discipline}}` used the model's display name, which for a clinic's own discipline is the raw code.
- The Diary's "No active clinic services exist for…" notice named "Setup → Clinic Services"; the page is Manage → Clinical → Clinic Services.

**Problem / requirement:** client report 6 (Missing agreed functionality, High): administrators cannot create custom disciplines or specify medical specialties, and found no option under Manage or Setup. Expected: "Can't find your discipline? Create one."; administrators add and manage custom disciplines; a separate, optional specialty field; custom disciplines available across the relevant modules. Example: Discipline "Medical Doctor (MD)", Specialty "Orthopaedics". Owner decisions: Owner and Branch Manager create them, inline in the staff form (also in edit mode); they are for that clinic alone and never added to the built-in list; they are stored on the server.
**Reason for the change:** a clinic's list has to live on the server to read the same on every computer and to be matched against services. It is stored by a stable code with a changeable name, so renaming never breaks a practitioner or service, and the specialty stays a separate field so a clinic does not need a discipline per specialty. The alternatives are in ADR-013.

**Files modified:**
- `backend/apps/clinics/disciplines.py` — new: the six built-in disciplines, the code rule (`code_for_name`), `clean_name`, `labels_for` / `label_for` / `choices_for`, and `is_allowed(code, clinic, current)`, the one check every save path uses
- `backend/apps/clinics/discipline_api.py` — new: `ClinicDisciplineViewSet` at `/api/clinic-disciplines/` (list, create, partial update, delete)
- `backend/apps/clinics/models.py` — new `ClinicDiscipline` (clinic, code, label, is_active, created_by, timestamps; unique on clinic and code); `Practitioner.discipline` is now `CharField(max_length=50, default='', blank=True)` with no `choices`
- `backend/apps/clinics/migrations/0026_clinic_disciplines.py`, `0027_recover_saved_disciplines.py` — new
- `backend/apps/clinics/admin.py` — `ClinicDisciplineAdmin`
- `backend/apps/clinics/serializers.py` — `PractitionerSerializer.validate_discipline` accepts a built-in discipline or one of the practitioner's own clinic (the clinic of the record on an edit, not the caller's), and the value the record already has. The same file also holds item 2's consent changes
- `backend/apps/clinics/services/models.py`, `migrations/0005_service_discipline_any_code.py` (new) — `Service.discipline` has no `choices`; its model default stays
- `backend/apps/clinics/services/serializers.py` — validates with `is_allowed`; a new service must have a discipline; `discipline_label` comes from the clinic's list, looked up once per clinic for a whole list
- `backend/apps/clinics/services/views.py` — `discipline_choices` returns the clinic's choices
- `backend/apps/accounts/serializers.py`, `views.py` — `specialization` on `UserSerializer` (create, edit, restore and role-change paths, practitioners only, a blank clears it); `validate_discipline` against the clinic's list; `validate_specialization` (spaces tidied, 200 characters)
- `backend/apps/patients/serializers.py` — online booking: `discipline_label` on each practitioner and service, from the booked clinic's list
- `backend/apps/letters/services.py` — `{{sender.discipline}}` uses `disciplines.label_for`
- `backend/config/urls.py` — registers `clinic-disciplines`
- Tests: `backend/apps/clinics/test_clinic_disciplines.py` (new, 70 tests), `backend/apps/accounts/test_staff_custom_disciplines.py` (new, 25 tests); `backend/apps/accounts/test_staff_discipline.py` (item 4's file, still uncommitted) — its `setUp` now adds the clinic's own discipline to the list, because a code must be in the list to be saved; `backend/apps/patients/test_pre_approved_sessions.py` — **two existing tests edited** (`test_service_serializer_rejects_new_package_service`, `test_service_serializer_allows_standard_service_creation`): their payloads now include a `discipline`, as the Manage form always sends one; no assertion changed
- `frontend/src/features/clinics/discipline.api.ts` — new: the list, add, rename, hide and delete calls
- `frontend/src/features/setup/disciplines.helpers.ts` — rewritten (item 4's file): the code rule shared with the backend, the name checks, `planNewDiscipline` (refuse, use the existing one, or create), the server's messages, `usageSummary`
- `frontend/src/features/setup/hooks/useDisciplineOptions.ts` — rewritten: reads the list from the server (React Query, key `clinic-disciplines`, one request shared by every screen), adds a discipline, and says whether the user may
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — the last Discipline option "Can't find your discipline? Create one." (managers) or a disabled "…Ask an Owner or Branch Manager to add it." (others); the inline add box; the **Specialty (optional)** field under Discipline; saved and server-side errors
- `frontend/src/features/setup/types/staff.types.ts`, `pages/users/components/StaffTable.tsx`, `StaffTableRow.tsx` — `specialization`; the table shows the specialty under the discipline
- `frontend/src/features/manage/pages/clinical/ClinicDisciplines.tsx`, `components/DisciplineNameModal.tsx` — new: Manage → Clinical → Disciplines
- `frontend/src/features/manage/Manage.tsx` — the "Disciplines" menu item
- `frontend/src/features/manage/pages/clinical/ClinicServices.tsx`, `components/ServiceFormModal.tsx` — the clinic's disciplines in **Assigned Discipline** (a saved hidden one stays listed), and a pointer to the new page
- `frontend/src/features/manage/pages/clinical/components/editor/LetterTemplateHeader.tsx`, `frontend/src/features/clinical-template/components/TemplateFormModal.tsx` — the Discipline dropdowns list the clinic's disciplines and keep their own free text
- `frontend/src/features/appointments/components/AppointmentView.tsx` — the clinic's names in the "no services" notice; the menu name corrected
- `frontend/src/features/patient-portal/types/portal.ts`, `components/PractitionerStep.tsx`, `ServiceList.tsx` — online booking groups and labels by discipline name and shows the specialty
- `frontend/src/features/landing/components/user-manual/chapters/Chapter6.tsx`, `Chapter10.tsx`, `Chapter12.tsx`, `Chapter25.tsx`, `Chapter26.tsx` — manual text only; no screenshots re-captured; `manual-registry.ts` was not touched
- `frontend/tests/staff-discipline.test.mjs` — 23 tests added to item 4's file
- Docs: `ARCHITECTURE.md` (ADR-013; ADR-012 marked Superseded where it changed), `FEATURES.md` (new section and edits), `CLIENT_CONCERNS_2026-12-23.md` (item 6), `PROJECT_STATUS_AND_ROADMAP.md` (SEC-37 and SEC-38, client-concerns bullet), this entry

**Frontend changes:** as above. In the staff form an Owner or Branch Manager types a name under "Can't find your discipline? Create one." and **Add** saves it for the clinic and selects it (a name that already exists selects that discipline instead). Specialty (optional) sits directly under Discipline for practitioners. Manage → Clinical → Disciplines lists the six built-in disciplines and the clinic's own with who uses each; Owner and Branch Manager can Add, Rename, Hide / Show and Delete; everyone else sees it read-only with a note.
**Backend changes:** as above.
**Database / migrations:**
- `clinics.0026_clinic_disciplines`: creates table `clinic_disciplines` with the unique constraint `unique_discipline_code_per_clinic`, and changes `Practitioner.discipline` (no SQL for that part).
- `clinics.0027_recover_saved_disciplines`: Python only. For each main clinic it adds one row for every discipline code its practitioners already carry that is not built in, named from the code in title case. It changes nothing on any practitioner. Reversing it leaves the rows.
- `clinic_services.0005_service_discipline_any_code`: state only, no SQL.
- `sqlmigrate` was read for all three against the scratch database. `makemigrations --check --dry-run` → No changes detected.
**API / data contract:**
- `GET /api/clinic-disciplines/` (anyone signed in): `[{id, value, label, is_custom, is_active, practitioner_count, service_count, can_delete}]`, the six built-in rows first (`id` null), then the clinic's own by name, hidden ones included.
- `POST /api/clinic-disciplines/` `{"label"}` (Owner, Branch Manager): HTTP 201 with the row; HTTP 400 `{"label": reason}` for an empty, symbol-only, over-50-character or duplicate name (a hidden duplicate says to show it again); HTTP 403 for anyone else.
- `PATCH /api/clinic-disciplines/<id>/` `{"label"?, "is_active"?}`: renames or hides; the code never changes; `is_active` must be true or false; another clinic's row is HTTP 404.
- `DELETE /api/clinic-disciplines/<id>/`: HTTP 204 only when no practitioner (archived included) and no service uses it; otherwise HTTP 400 "…Hide it instead…".
- `GET /api/clinic-services/discipline_choices/`: the built-in choices, then the clinic's active ones.
- `POST`, `PATCH /api/users/`: `discipline` must be built in, the clinic's active one, or what the person already has (HTTP 400 "That discipline is not in your clinic's list." otherwise); `specialization` is new (max 200, practitioners only, blank clears it). `POST`, `PATCH /api/clinic-services/`: same rule for `discipline`, and a new service **must** send one.
- `GET /api/public/portal/<token>/`: `discipline_label` on each practitioner and service.

**Business rules & decisions:** the rules are in [FEATURES.md](FEATURES.md) and [ADR-013](ARCHITECTURE.md). The decisions below are mine and need the Owner's confirmation:
- **A Manage → Clinical → Disciplines page** to manage the list, in addition to creating one in the staff form as the Owner asked. The client asked that administrators can "add and manage" and could not find an option in Manage.
- **Owner and Branch Manager do every change; everyone signed in can read the list.**
- **Rename keeps the saved code; a discipline in use is hidden, not deleted.** A hidden one can't be chosen for anyone new but stays valid where saved; delete works only when nothing uses it.
- **A new service must have a discipline when created through the API** (the Manage form already required one). A direct call that left it out used to be given Occupational Therapy, the same invented default as item 4. The model's own default stays, because 25 calls in the existing test files (a text search) create a service through the ORM without one.
- **The letter and note template dropdowns list the clinic's disciplines but keep their own free text**, so a name typed there does not add a discipline to the clinic.
- **The specialty shows** in the staff table under the discipline and on the public booking card under the discipline tag whenever one is set.
- **Recovered disciplines are title-cased** ("Mri Technician") until the Owner renames them: the original capitals never reached the server.
- **One list per clinic, shared by every branch** (it belongs to the main clinic, as services do).
- **Small extras:** the wrong menu name in the Diary notice is fixed; the Clinic Services page and service form point to the new page; the manual text was updated.

**Tests executed:** all backend commands run from `backend/` as `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test <app> --noinput`, one app per command, on the final code, against a scratch database (never `pms_DB` or `pms_Trial_DB`).
- **No failing-before run is recorded for this item:** it adds a feature rather than fixing one defect, so the root causes are Code-inspected (see the concerns note).
- **New tests:** `apps.clinics.test_clinic_disciplines` → 70 tests, OK (the code rule; reading the list as every role and by clinic and branch; adding, renaming, hiding and deleting with every refusal; the move out of the browser in `0027`; Clinic Services; the practitioner API; online booking; letters). `apps.accounts.test_staff_custom_disciplines` → 25 tests, OK (creating and editing with the clinic's own discipline; the specialty; a hidden or renamed discipline never blocking an unrelated edit). With item 4's `test_staff_discipline` the staff-form modules ran 58 tests, OK.
- **Full suites on the final code:** `apps.clinics` 110 tests (the 40 existing and the 70 new), OK; `apps.accounts` 316, OK (about 238 s); `apps.patients` 161, OK (after the two-test fix below); `apps.letters` 54, OK (one expected failure, as before); `apps.appointments` 229, OK; `apps.clinical_templates` 95, OK; `apps.subscriptions` 49, OK; `apps.common` 35, OK; `apps.billing` 95, OK; `apps.messages` 4, OK; `apps.outcomes` 173, OK; `apps.records` 35, OK; `apps.smsgateway` 22, OK; `apps.support` 4, OK; `apps.gateway` 49, OK. That is **1,431 tests in 15 apps** (1,332 at the end of item 4; the difference is the 70 and 25 new tests and 4 added for item 5 on 2026-12-25). `apps.contacts`, `apps.integrations`, `apps.inventory`, `apps.notifications` and `apps.reports` have no tests. The exit code alone was not trusted: each output file was read for its "Ran N tests" and "OK" lines.
- **Two existing `apps.patients` tests failed on that first full run** (`test_service_serializer_allows_standard_service_creation` and `test_service_serializer_rejects_new_package_service`, in `test_pre_approved_sessions.py`). They build a service through `ServiceSerializer` without a discipline, which the new rule refuses (HTTP 400 "Select the discipline this service is assigned to."). The package test also sends `is_package: true`; the refusal it expects never appeared because the missing-discipline refusal came first. Neither failure is a product bug. Fix: both payloads now send `'discipline': 'OCCUPATIONAL_THERAPY'`, as the Manage form always does; no assertion changed. `apps.patients` was then re-run in full on the corrected tests → Ran 161 tests, OK. A new test in `apps.clinics` (`test_a_new_service_must_say_which_discipline_it_is_for`) pins the rule itself.
- **Mutation checks** (each break applied to one backend file, the tests written for it run, then the file restored and compared with `cmp`): ten deliberate breaks, each caught by the tests written for it: `is_allowed` always true (14 tests failed); the record's own saved value no longer allowed (3); the list ignoring the clinic (11); the code rule keeping symbols (16 failed, 3 errors); no role check on writes (7); delete allowed while in use (3); the specialty not saved on edit (2); the public booking label showing the code (2); a new service needing no discipline (1); the letter field printing the code (3). Each ran with `--noinput --keepdb` on the module or modules that apply (`apps.clinics.test_clinic_disciplines`, `apps.accounts.test_staff_custom_disciplines`; 95, 70 or 25 tests). The file was restored and compared with `cmp` after every break, and all six files were fingerprinted (SHA-256) before and after the whole run: identical. The kept test database `test_pms_final_scratch` was dropped afterwards.
- `manage.py check` → System check identified no issues (0 silenced). `manage.py makemigrations --check --dry-run` → No changes detected.
- **Frontend** (from `frontend/`): `npm test` → 135 tests, 135 passed (23 are new, in `tests/staff-discipline.test.mjs`; they pin the code rule against the same samples the backend tests use). `npm run build` (`tsc -b`, then `vite build`) → built in 10.00 s, no TypeScript errors. Lint on the 23 touched or new files, each compared with its committed version: every count is equal (`CreateStaffAccountModal.tsx` 18 and 18, `AppointmentView.tsx` 18 and 18, `StaffTableRow.tsx` 2 and 2, `staff.types.ts` 2 and 2, `TemplateFormModal.tsx` 1 and 1, `ServiceList.tsx` 1 and 1; the other 13 files and the 4 new files have none), so this item adds none. The whole project still has its long-standing backlog (about 500 problems).
- **Browser** (scratch database, synthetic data, headless Chrome driven over the DevTools protocol, a second browser profile for "another computer"; the scratch backend and Vite on their own ports), on the final code, 88 of 88 checks:
  - *Flow 1, 34 of 34:* the staff form offers the six built-in disciplines plus the clinic's recovered "Physiotherapy" and not another clinic's; the last option reads "Can't find your discipline? Create one."; Specialty (optional) has a 200-character limit and sits under Discipline; symbols-only names are refused; an existing name selects that discipline without adding a copy; a new one is stored for the clinic by the Owner and nothing goes to local storage; a practitioner is created with a specialty; the table shows the discipline with the specialty under it; reopening and reloading show both; edit mode still offers "Create one"; clearing the specialty keeps the discipline; a second browser profile shows "Medical Doctor (MD)" (not "Medical Doctor Md") and the recovered discipline, and no one else's list.
  - *Flow 2, 31 of 31:* Manage → Clinical → Disciplines (built-in rows have no actions; a discipline in use can't be deleted; duplicates and symbols refused with a reason; add and delete an unused one; rename keeps the code and updates the staff table; hide and show; a hidden discipline still named in the table and still shown when editing a practitioner who has it, but not offered to new staff); the Clinic Services form lists the clinic's discipline and not a hidden or another clinic's; a service created for it shows its name; a service with a hidden discipline still shows it when edited; the note template dropdown lists the clinic's discipline and not another clinic's.
  - *Flow 3, 18 of 18:* the public booking page groups practitioners by discipline name and shows the specialty; its payload carries `discipline_label` and no other clinic's discipline; a Branch Manager sees "Create one" and creates a discipline stored under the manager; `by_discipline` returns the service for the clinic's discipline; front desk can read the list (200) and gets 403 on add, rename and delete, with nothing changed.
  - *Flow 4, 5 of 5:* as front desk: the Disciplines menu item opens, the list shows, the note "Only an Owner or Branch Manager can add or change disciplines." is shown, and there is no Add button, no row buttons and no Actions column.
  - One script problem was fixed along the way and is not a product bug: the first run of flow 1 reported one failure ("the staff member is created") because the script checked before the server finished creating the account (about 4.4 s on this machine, the welcome email); it now waits for the form to close, and the stored values were correct. The scratch data was reset between runs, and flows 1 and 2 were re-run on the final code.

**Known limitations / unresolved issues:**
- **Not tested:** Safari, Firefox and Edge; a real phone; production; the Practitioner role using the staff form in a browser (a backend test covers it); the Diary's appointment screen and the booking modal in a browser (the scratch run called the same service lookup directly); the letter merge field in a browser (a backend test covers it); saving a letter or note template in a browser after choosing a clinic discipline; manual screenshots.
- Disciplines recovered from old browser entries show in title case ("Mri Technician") until the Owner renames them in Manage → Clinical → Disciplines.
- A name typed into a template's own Discipline box is not added to the clinic's list; the template keeps it as a free label.
- The model default of `Service.discipline` is still Occupational Therapy for code that creates a service without the API (the API now requires a choice). The Django admin's user form still has a `discipline` field (item 4).
- Hidden disciplines stay in the table until deleted, and count in "Used by" while records still carry them.
- **Pre-existing, found on the way and not changed** (recorded in the roadmap): `/api/practitioners/` and `/api/clinic-services/` accept writes from any signed-in user, and an Owner lists every clinic's practitioners (SEC-37); the staff form logs its whole payload to the browser console (SEC-38).

**Regression risks:** anything that saves a discipline (staff create and edit, the practitioner API, Clinic Services); anything that matches services to a practitioner by discipline (the Diary's appointment screen, the booking modal, online booking, the portal service list); the clinic services list, which is cached for five minutes and is cleared when a discipline is renamed or hidden; letters that use `{{sender.discipline}}`; the Manage menu (one new item); every screen that reads the discipline list now makes one shared request (`GET /api/clinic-disciplines/`, a few short queries, reused by the browser for 60 seconds). Its speed was not measured. An old cached frontend that posts a browser-only code gets HTTP 400 "That discipline is not in your clinic's list." instead of saving it.
**Deploy order:** deploy the backend first and run `python manage.py migrate` (`clinics.0026`, `clinics.0027`, `clinic_services.0005`; the first creates a table, the second adds rows for disciplines practitioners already carry, the third runs no SQL), then the frontend. After the deploy, open Manage → Clinical → Disciplines as an Owner and rename any recovered disciplines ("Mri Technician" → "MRI Technician"). Commit suggestion: "Clinic disciplines and specialty: clinic-owned list, Manage page, staff form (client concern 6)".

---

## 2026-12-25 — Client concern 5, tightened: a wrong staff date of birth is explained beside the field, and the form's limits match the server's

**Status:** Implemented (working tree; tested locally; not committed or deployed). Extends the [2026-12-23 entry for item 5](#2026-12-23--client-concern-5-staff-date-of-birth-middle-name-nickname-and-address-now-save); that entry stays valid, nothing in it is superseded.
**Module / feature:** Setup → Users → Staff (`CreateStaffAccountModal`): date of birth, middle name, nickname, address. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 5.

**Original behavior (found on 2026-12-25 by re-running the client's four steps, then trying wrong dates):**
- The client's four steps already worked on the 2026-12-23 fix: create with a date of birth, reopen, re-enter it through Edit, reopen again (also after a page reload), as an Owner and as a Branch Manager.
- **A wrong date was refused by the server but explained nowhere.** The form checked only "not in the future". Typing `12/12/90` into the browser's date control gives the year 0090 (the control accepts years from 0001), and a date before 1900 is refused by the server (HTTP 400). The form did not map that refusal to the date field, so a person saw a red banner and a message reading "Request failed with status code 400", plus "Failed to update staff member", and nothing beside the date. To a client that looks like "I entered it and it did not save".
- The same fall-through applied to any other field the server refused (for example a middle name over 100 characters): the browser's generic message, no field named. The three text fields had no length limit in the form, although the server limits them.
- A half-typed date (month and day, year cleared) was already safe: the browser itself blocks the save (nothing is sent) and the saved date is not erased.

**Problem / requirement:** the owner's instruction for item 5 (2026-12-25): "Date of birth should be saved and displayed correctly, including after subsequent edits", and "verify and tighten". The data fix was sound; what remained was the experience when the date is wrong.
**Reason for the change:** the form should know what the server will refuse and say so, in plain words, beside the field, before anything is sent. If the server refuses anyway, its own reason must be shown instead of the browser's generic text. No backend rule changed: the form now mirrors the server's, and backend tests keep the two in step.

**Files modified:**
- `frontend/src/features/setup/staffPersonal.helpers.ts` — new. `dateOfBirthError(value, today)` (empty is fine; an impossible date is "Enter a valid date of birth"; a year before 1900 is "Date of birth must be 1900 or later. Enter the full four-digit year, for example 1990."; a date after today is "Date of birth cannot be in the future"), read by hand because `new Date` turns the years 0 to 99 into 1900 to 1999; `todayLocalIso` (the person's own date, not UTC); `PERSONAL_FIELD_MAX_LENGTH` (100, 100, 500, the server's limits); `serverFieldMessage` and `firstServerMessage` (the server's own wording, with the field's name in front)
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — `validateForm` uses `dateOfBirthError` (it only checked the future); a server `date_of_birth` error is shown beside the field and in a message; any other server error that no field claims is shown as "<Field>: <reason>" instead of "Request failed with status code 400"; typing a new date clears the message at once; `maxLength` on Middle Name (100), Nickname (100) and Address (500)
- `frontend/tests/staff-personal.test.mjs` — new, 19 tests
- `backend/apps/accounts/test_staff_personal_details.py` — an existing file, 4 tests added (no production code changed): a two-digit year is refused with the reason under the `date_of_birth` key; the first day of 1900 is accepted and the last day of 1899 is not; a refused date in an edit leaves the saved date alone; the text fields hold exactly 100, 100 and 500 characters and one more is refused naming the field
- Docs: `FEATURES.md` ("Staff accounts: personal details"), `CLIENT_CONCERNS_2026-12-23.md` (item 5), `PROJECT_STATUS_AND_ROADMAP.md`, this entry

**Frontend changes:** as above. A wrong date shows a red message under Date of Birth and the existing "Please fix the highlighted errors before submitting." message; nothing is sent. The message clears when the person types another date.
**Backend changes:** none (tests only).
**Database / migrations:** None.
**API / data contract:** None changed. `PATCH`/`POST /api/users/` still answer HTTP 400 `{"date_of_birth": ["Enter a valid date of birth."]}` (or "Date of birth cannot be in the future.") for a refused date; the form now reads that key.

**Business rules & decisions:**
- The form's date rule is the server's rule: optional, not in the future, not before 1900. A two-digit year is **not** converted to a century (it would be a guess); the person is asked for the full year.
- A half-typed date is left to the browser's own check (it blocks the save with its own "valid date" prompt). Clearing all three parts on purpose still clears the date.
- The date control has no `min` or `max` attribute: with those the browser's own check would block the save with its own prompt before the form can show its message.
- The three text fields stop typing at the server's limits instead of letting the save fail.

**Tests executed:**
- **Reproduction, on the unfixed form** (`dob_flow.py before owner`, a scratch browser run, the date typed with real key presses): 23 of 29 checks passed. The client's four steps all passed. The six failures were the two wrong-date cases (two-digit year; 01/01/1850): the save was sent, refused, and the person saw "Request failed with status code 400" with no reason beside the date.
- **After the fix, same flow:** 29 of 29 (Owner). Both wrong-date cases now stop in the form with the message and send no request; the future-date case, the half-typed date (nothing sent, saved date kept) and clearing on purpose (saved as no date, then re-entered) pass.
- **Server refusal shown anyway** (`dob_extra.py`, the request altered in the browser to carry 01/01/1850): 12 of 12. The server's "Enter a valid date of birth." appears beside the date and in a message, the generic text does not, the saved date is untouched, typing a new date clears the message, and the same form then saves. The length limits (100, 100, 500) hold when 130, 130 and 600 characters are typed; the longest allowed values save whole and reopen whole.
- **Branch Manager** (`dob_flow.py after manager`): the client's four steps, 9 of 9.
- Frontend (from `frontend/`): `npm test` → 112 tests, 112 passed (19 new). `npm run build` → built, no TypeScript errors. Lint on `CreateStaffAccountModal.tsx`: 18 problems, 18 in the committed version; the new helper file has none.
- Frontend mutation checks on the helper: today counted as the future, impossible days accepted, and the before-1900 rule removed. Each was caught (2, 1 and 2 tests failed) and the file was restored byte for byte (`cmp`).
- Backend (`REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test apps.accounts.test_staff_personal_details apps.accounts.test_staff_title_gender --noinput`, from `backend/`) → Ran 26 tests, OK (17 in the personal-details module, 4 of them new). Mutation checks on `serializers.py`: the earliest year moved to 1800 (2 tests failed: the old 1850 test and the new boundary test) and the reason text changed (1 test failed); the file was restored byte for byte. No production backend file changed, so the full accounts suite was not re-run for this change (it passed in full, 287 tests, on 2026-12-24 for item 4).
- The browser runs used a scratch database rebuilt for them on 2026-12-25 (the one from item 4 had been removed), synthetic data only, never `pms_DB` or `pms_Trial_DB`; it was removed afterwards together with the scratch servers and browser (servers stopped and database dropped on 2026-12-25; only `pms_DB` and `pms_Trial_DB` remain).

**Known limitations / unresolved issues:**
- Not tested: a Practitioner using this form in a browser (the backend create and edit path is covered by a test); Safari, Firefox and Edge; a phone; production.
- A half-typed date shows the browser's own prompt (not this form's message), and its wording depends on the browser.
- Existing accounts still have no date of birth until someone enters one (unchanged from the 2026-12-23 entry).
- The parent screen still shows its own second message ("Failed to update staff member") when a save is refused; that is existing behavior for every refused save.

**Regression risks:** the staff form's validation (the date check now has two rules instead of one) and its refused-save message (the fallback now shows the server's wording); low. The staff form for a Practitioner was not re-opened in a browser for this change.
**Deploy order:** frontend only for this change (no migration, no backend change); the earlier item 5 deploy order (backend and `accounts.0029` first) still applies to the date-of-birth fix itself. Commit suggestion for this change on its own: "Staff date of birth: explain a wrong date beside the field, match the server's limits (client concern 5)".

---

## 2026-12-24 — Client concern 4: staff discipline is kept as chosen, or left blank (no hidden Occupational Therapy)

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Setup → Users → Staff (staff form and table); `Practitioner.discipline`; `/api/users/`; the discipline shown by online booking, the Diary's appointment screen and the staff lookup. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 4. Decision record: [ADR-012](ARCHITECTURE.md).

**Original behavior:**
- The staff form held a hidden discipline of Occupational Therapy and sent it for every role, although the Discipline field is shown only to practitioners.
- The server turned a blank practitioner discipline into Occupational Therapy when it read one, created one, updated one, gave someone the Practitioner role, and in the email lookup. `Practitioner.discipline` itself defaulted to it, and migration `clinics.0008` had backfilled it on every existing practitioner, so a real choice and a default looked the same.
- The discipline was stored twice, on the user row and on the practitioner row. The staff form and the Diary read the practitioner row; online booking read the user row; only some save paths kept the two equal.
- "Create Discipline…" kept a clinic's own disciplines only in one browser's local storage (`pms_custom_disciplines_<clinicId>`). On another computer the saved code had no option in the select, so the select showed its first entry, Occupational Therapy, and the table showed the raw code.
- A custom discipline name over 50 characters returned HTTP 500 (the column holds 50), and a name made only of symbols created an option with an empty code.

**Problem / requirement:** client report 4 (Bug, High): some staff profiles show Occupational Therapy. A Medical Receptionist with no discipline selected shows it, and so does a Physiotherapist whose discipline is Physiotherapy. It does not happen on every profile. Expected: keep the selected discipline, or leave it blank if none was entered. The owner's message headed this item "Profile Photo Upload", a copy-paste slip from item 3; the details are about the discipline, so this entry is item 4.
**Reason for the change:** a discipline is a choice someone makes for a practitioner, so the system must never make one up. All five causes above produce the symptom, and the "not on every profile" pattern is the third one: a built-in discipline shows correctly everywhere, a clinic's own discipline only on the computer that created it. The practitioner row becomes the one source, the server enforces the rules (the form only helps), and a blank stays blank.

**Files modified:**
- `backend/apps/clinics/models.py` — `Practitioner.discipline` is now `default=''` and `blank=True` (it defaulted to `OCCUPATIONAL_THERAPY`); the six built-in choices stay
- `backend/apps/clinics/migrations/0025_practitioner_discipline_no_default.py` — new; `AlterField`; `sqlmigrate` prints `(no-op)`, so it runs no SQL
- `backend/apps/accounts/serializers.py` — `UserSerializer.discipline` accepts a blank and at most 50 characters (a longer name is HTTP 400 with a message, not 500). `to_representation` returns the practitioner's own discipline or `''`, and `''` for anyone who is not a practitioner. `update` stores a discipline only for practitioners, never replaces a saved one with a blank, and clears the old copy on someone who stops being a practitioner
- `backend/apps/accounts/views.py` — `create`: a practitioner needs a discipline (HTTP 400 `{"discipline": "Select a discipline for the practitioner."}`), checked after the plan's clinician limit and before anything is created; the staff branch no longer receives one. `update`: someone newly given the Practitioner role needs one unless they had one saved before; a restored profile gets the choice made now; the copy on the user row follows the profile. `lookup` and `manage_roles` no longer substitute one
- `backend/apps/patients/serializers.py` — `PortalPractitionerSerializer.get_discipline` (online booking) reads the practitioner's own value, `null` when blank (it read the copy on the user row)
- `backend/apps/accounts/management/commands/repair_staff_discipline.py` — new. Report only by default: counts and user ids, no names or emails. `--apply` clears only the stray `User.discipline` on people who are not practitioners (one transaction) and never touches a practitioner
- `backend/apps/accounts/test_staff_discipline.py` — new, 33 tests; `backend/apps/accounts/test_repair_staff_discipline_command.py` — new, 7 tests
- `backend/apps/accounts/test_practitioner_clinics.py` — **an existing test file, edited:** `SeatCountTests._create_practitioner` now posts `'discipline': 'PHYSICAL_THERAPY'` (its test expects the practitioner to be created, and a new practitioner now needs a discipline). No assertion changed
- `frontend/src/features/setup/disciplines.helpers.ts` — new: `disciplineLabel` (built-in code → fixed label; a clinic's own code → the name known on this computer, else the code in title case), `withCurrentDiscipline` (a saved discipline always has an option), `disciplineCodeFor` (no code for a name with no letters or numbers, at most 50 characters), the 50-character limit, the `—` marker and the "Select a discipline" message
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — discipline starts as `''`; the select starts at "Select discipline"; required only while Practitioner is selected (red outline and "Select a discipline" beside the field, cleared on change); sent only for practitioners; the server's discipline error is shown beside the field; the new-discipline box stops at 50 characters and refuses a name with no letters or numbers
- `frontend/src/features/setup/hooks/useDisciplineOptions.ts` — `addDiscipline` builds the code with `disciplineCodeFor` and returns nothing for an empty code
- `frontend/src/features/setup/pages/users/components/StaffTable.tsx`, `StaffTableRow.tsx` — the table shows the discipline for practitioners and a dash for everyone else, and a readable name for a clinic's own discipline
- `frontend/src/features/patient-portal/components/PractitionerStep.tsx`, `ServiceList.tsx` (online booking) and `frontend/src/features/appointments/components/AppointmentView.tsx` (the "No active clinic services exist for…" notice) — use the shared label function instead of their own maps
- `frontend/src/features/landing/components/user-manual/chapters/Chapter10.tsx`, `Chapter12.tsx` — manual text only (Discipline appears when Practitioner is selected and is required; nothing is chosen for you; everyone else shows a dash). `manual-registry.ts` was not touched
- `frontend/tests/staff-discipline.test.mjs` — new, 17 tests
- Docs: `ARCHITECTURE.md` (ADR-012), `FEATURES.md` ("Staff accounts: discipline"), `CLIENT_CONCERNS_2026-12-23.md` (item 4), `PROJECT_STATUS_AND_ROADMAP.md`, this entry

**Frontend changes:** as above. New and edited staff forms start at "Select discipline" and show the field only for practitioners; saving a practitioner without one is blocked with the message beside the field. The staff table shows a dash for receptionists and other non-practitioners. A custom discipline reads as a name ("Sports Medicine") in the table, the select, the online-booking lists and the Diary notice: the exact spelling on the computer that created it, and the code in title case on any other (see the limitations).
**Backend changes:** as above.
**Database / migrations:** `clinics.0025` (state only, no SQL). No data change. Existing rows are left as they are; the report command counts them.
**API / data contract:**
- `GET /api/users/`, `GET /api/users/<id>/`, `/api/users/lookup/`: `discipline` is the practitioner's own value or `''`, and always `''` for someone who is not a practitioner.
- `POST /api/users/` and `PATCH /api/users/<id>/`: `discipline` is at most 50 characters (HTTP 400 `{"discipline": ...}` otherwise), may be blank for non-practitioners, and a value sent for a non-practitioner is not stored. A new practitioner, or someone given the Practitioner role who had no discipline saved, needs one: HTTP 400 `{"discipline": "Select a discipline for the practitioner."}`. The plan's clinician limit (HTTP 403 `CLINICIAN_LIMIT_REACHED`) is checked first, on create as on edit.
- Public booking (`PortalPractitionerSerializer`): `discipline` is the practitioner's own value, or `null` when blank.

**Business rules & decisions:**
- **The practitioner row is the one source.** The copy on `User.discipline` is a legacy mirror: written for practitioners, cleared for everyone else, never read for display.
- **A blank stays blank.** No default in the model, the server or the form. A blank in an edit never erases or replaces a saved discipline.
- **Only practitioners have a discipline.** Everyone else reads as blank and the table shows a dash.
- **A new practitioner must have one** (appointments and online booking match services to it). Someone returning to the role keeps the discipline they had unless a new one is chosen; with none saved and none chosen, the request is refused. An existing practitioner found by email is only given new hours.
- **Order of the checks (decided 2026-12-24):** the plan's clinician limit first, then the discipline, on create as on edit. A clinic with no free seat is told to upgrade whether or not a discipline was sent. This was first the other way round; it was changed when three existing tests (two in `apps.accounts`, one in `apps.subscriptions`) failed for that reason, and it keeps create and edit consistent.
- **Repair is report-first** (`repair_staff_discipline`), not a data migration. Clearing cannot be undone and the owner should see the count first; the server already ignores the stray values. **Practitioners already saved as Occupational Therapy are not reset:** a real choice cannot be told from the old default, so the command only counts them for the owner to review in Setup → Users → Staff.
- **Owner decisions still to confirm:** the five listed in the concerns note (a new practitioner must have a discipline; existing Occupational Therapy practitioners are not changed; the report command instead of a data migration; online booking now shows each practitioner's own discipline; and ~~until item 6, another computer shows a custom discipline as its code in title case~~ Superseded (2026-12-25): item 6 stores a clinic's disciplines and their names on the server, see the 2026-12-25 entry for client concern 6).

**Tests executed:** all from `backend/` with `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test <app> --noinput`, one app per command, on the final code.
- **Reproduction on the unfixed code:** `apps.accounts.test_staff_discipline` (27 tests at that point) → FAILED, failures=17. In the browser, the same 28 checks passed 11 of 28 (receptionist shows Occupational Therapy; a blank practitioner shows it; a custom code shown raw; on a second browser profile the edit select shows it; saving a blank practitioner stores it; a new receptionist is stored with it; a new practitioner with none is created as it).
- **After the fix:** `apps.accounts.test_staff_discipline` and `apps.accounts.test_repair_staff_discipline_command` → Ran 40 tests, OK (33 and 7).
- **Full suites:** `apps.accounts` → 287 tests, OK (220 s); `apps.subscriptions` 49 OK; `apps.common` 35 OK; `apps.billing` 95 OK; `apps.messages` 4 OK; `apps.outcomes` 173 OK; `apps.records` 35 OK; `apps.smsgateway` 22 OK; `apps.support` 4 OK; `apps.clinics` 40 OK; `apps.patients` 161 OK; `apps.letters` 54 OK (one expected failure, as before); `apps.clinical_templates` 95 OK; `apps.gateway` 49 OK; `apps.appointments` 229 OK. That is 1,332 tests in 15 apps. `apps.contacts`, `apps.integrations`, `apps.inventory`, `apps.notifications` and `apps.reports` have no tests ("NO TESTS RAN").
- **Three existing tests failed on the first full run** (`apps.accounts`: two seat-count tests; `apps.subscriptions`: `test_create_practitioner_blocked_when_limit_reached`). All three post a practitioner with no discipline, which the new rule refused with HTTP 400 before the seat check. They were not product bugs. Fix: create now checks the seat limit first (as edit does), so the `apps.subscriptions` test is **unchanged** and passes; the seat-count helper in `test_practitioner_clinics.py` sends a discipline because its test expects the practitioner to be created. Two new tests pin the order (`test_a_clinic_at_its_clinician_limit_hears_about_the_limit_before_the_discipline`, `test_a_clinic_with_a_free_seat_is_told_the_discipline_is_missing`). The full `apps.accounts` and `apps.subscriptions` suites were re-run after that change, and so was every other suite listed above.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → No changes detected. `manage.py sqlmigrate clinics 0025` (against the scratch database) → `(no-op)`.
- **Mutation checks on `views.py`:** three deliberate breaks (the restored profile ignoring the choice made now; no leniency for a discipline saved earlier; no "needs a discipline" check). Each was caught by the test written for it, and the file was restored byte for byte (`cmp` against the saved copy).
- **Frontend** (from `frontend/`): `npm test` → 93 tests, 93 passed (17 are the new discipline helper tests). `npm run build` (`tsc -b` then `vite build`) → built, no TypeScript errors. Lint on every touched or added file: 39 problems now against 39 in the committed versions of the same files (CreateStaffAccountModal 18, AppointmentView 18, StaffTableRow 2, ServiceList 1; the new helper, the hook, StaffTable, PractitionerStep and both manual chapters are clean), so this item adds none. The whole project has about 506 problems, the long-standing backlog.
- **Manual (scratch database, synthetic data, headless Chrome driven over the DevTools protocol; two browser profiles for the "another computer" checks), on the final code:**
  - Run 1, 28 of 28: the staff table (receptionist dash; blank practitioner dash; Physical Therapy; "Physiotherapy"; the owner dash); editing a receptionist (no Discipline field, saves, nothing stored, still a dash); editing a blank practitioner (select shows "Select discipline", saving without a choice is blocked with a message, nothing invented in the database); editing the Physical Therapy practitioner; a custom discipline created on another computer is shown as saved and survives an unrelated edit (client example 2); creating a receptionist (stored with no discipline); creating a practitioner without choosing one (blocked, nothing created); creating a custom discipline inline, saving, and reading it on a second browser profile (table, select).
  - Run 2, 15 of 15: change a discipline and reload; turn a receptionist into a practitioner (blocked without a discipline, then saved as Dentistry); add an existing practitioner by email (not blocked, nothing invented).
  - Run 3, 6 of 6: the new-discipline box stops at 50 characters; 60 typed becomes 50; "!!!" is refused with a message and the box stays open; Cancel leaves "Select discipline"; no blank-code option is saved.
  - Two checks first failed because of my test script, not the app: a run on data left over from an earlier run (the seed did not reset a promoted staff member's role; it does now), and "the receptionist is created", which waited 4 seconds for a create that takes about 4.2 seconds on this machine (the server answered 201 and the next check confirmed the stored values). The script was fixed and the whole sequence was re-run from a clean seed; the figures above are from that run.

**Known limitations / unresolved issues:**
- Practitioners already saved as Occupational Therapy stay that way, and some may never have chosen it. Run `python manage.py repair_staff_discipline` (report only) and review them in Setup → Users → Staff.
- ~~A clinic's own discipline is still kept only in the browser that created it: its **spelling** shows on that computer, and another computer shows the title-cased code ("Mri Technician" for "MRI Technician"). The saved code itself is correct everywhere. Item 6 stores a clinic's disciplines on the server.~~ Superseded (2026-12-25): item 6 stores a clinic's disciplines and their names on the server, so the name shows on every computer. Only a code recovered from an old browser entry reads in title case until the Owner renames it.
- ~~`Service.discipline` (the discipline a clinic service is assigned to) also defaults to Occupational Therapy and accepts only the six built-ins. The Manage form already requires a choice, so only a direct API call is affected. Item 6.~~ Superseded (2026-12-25): item 6 lets a service use a clinic's own disciplines and makes the API require a choice on create; only the model's own default remains.
- The Django admin's user form still shows a `discipline` field. A practitioner created in the admin or a shell starts with no discipline. Existing receptionists show a dash at once, but the stray stored value stays until their next save or the command's `--apply`.
- **Not tested:** Safari, Firefox and Edge; a phone; production; a Branch Manager or Practitioner using this form in a browser (a Branch Manager creating a practitioner is covered by an existing backend test); the report command on real data (it ran only against synthetic rows in tests).
- Behavior changes to be aware of: a direct API call that creates a practitioner without a discipline now gets HTTP 400 (it used to get Occupational Therapy). Android has no discipline usage, and no other backend app reads a discipline (searched).

**Regression risks:** anything that matches services to a practitioner's discipline: the Diary's appointment screen, the booking modal, online booking and the portal service list. A practitioner with a blank discipline now has an empty service list there, where before the hidden Occupational Therapy matched Occupational Therapy services, so check the practitioners the report command lists. Anything that read `User.discipline` directly (the only frontend reader was the staff table row; no other backend app mentions a discipline). The staff form for Branch Managers and Practitioners was not opened in a browser for this item.
**Deploy order:** deploy the backend first and run `python manage.py migrate` (`clinics.0025` runs no SQL), then the frontend: an old form still sends Occupational Therapy for staff, and the new server ignores it. Then run `python manage.py repair_staff_discipline` (report only) and review the count. Commit suggestion: "Staff discipline is kept as chosen or left blank (client concern 4)".

---

## 2026-12-24 — Client concern 3: profile photo from the camera button, with a square crop to 1080 × 1080

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** My Profile (`/profile`), profile photo; `PATCH /api/users/me/`; the user serializer. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 3.

**Original behavior:** the photo could change only after Edit Profile was switched on (that button sits further down the page, and below the photo card on screens narrower than the `xl` breakpoint). A chosen photo was held as "pending" until Save. The browser checked the type and 5 MB, but the **server checked nothing**: `UserViewSet.me` assigned the uploaded file to the user as it came (original name, size, format, camera and GPS data), deleted the old file **before** saving the new one, treated any multipart request as a photo change (one with no photo deleted the current photo), and returned the raw exception text when a save failed.
**Problem / requirement:** client report 3: users must click Edit Profile to change their photo, which is not obvious to first-time users. Asked for a camera icon on the photo so users can upload or change it directly. Owner additions (2026-12-24): with no photo the camera opens an Upload photo dialog (drag or click); with a photo a dialog offers Remove photo or upload / drag a new one; every photo is cropped to a 1080 × 1080 square.
**Reason for the change:** the photo is a separate action from editing name and phone, so it saves the moment it is confirmed and no longer depends on Edit Profile. The crop happens in the browser, where the person can see and adjust it. Because the page now relies on the endpoint, the server does its own checks and re-encodes every photo to the same 1080 × 1080 JPEG instead of trusting the browser. No cropping library was added (no new dependency without approval), so the cropper is hand-built.

**Files modified:**
- `backend/apps/accounts/avatar_upload.py` — new. `checked_avatar_upload`: at most 5 MB and 25 megapixels, must fully decode as JPEG, PNG or WebP (a cut-off file is refused), then re-encodes: orientation applied, see-through areas flattened onto white (16-bit grey scaled correctly), centre-cropped to a square, resized to 1080 × 1080, saved as JPEG (quality 90) with all metadata dropped, under a random name ending `.jpg`. `replace_avatar`: saves the new file and the user row first, deletes the old file afterwards (used for upload, removal and combined updates)
- `backend/apps/accounts/views.py` — `UserViewSet.me` uses the two helpers. A refused file returns HTTP 400 `{"avatar": ["<reason>"]}`; a storage failure returns a plain message and the exception goes to the log only; a multipart request with no photo and no `remove_avatar` leaves the photo alone
- `backend/apps/accounts/serializers.py` — `avatar` added to `UserSerializer.read_only_fields` (one line plus a comment), so the staff edit endpoint can no longer store a photo
- `backend/apps/accounts/test_profile_avatar.py` — new, 42 tests
- `frontend/src/features/profile/components/ProfileAvatarUpload.tsx` — now only the trigger: the avatar and an always-visible camera badge (`aria-haspopup="dialog"`; labelled "Upload profile photo" or "Change profile photo"); helper text "JPG, PNG or WebP · max 20 MB"
- `frontend/src/features/profile/components/ProfilePhotoModal.tsx` — new. The dialog (portal, focus trap, Esc). Views: choose (drop zone and button, plus Remove when a photo exists), preparing, crop, uploading, confirm-remove
- `frontend/src/features/profile/components/PhotoCropper.tsx` — new. The crop window: pointer drag, two-finger pinch, wheel (native non-passive listener), slider, − / + and Reset buttons, arrow and +/- keys
- `frontend/src/features/profile/crop.helpers.ts` — new. Pure geometry: centre, clamp, drag, zoom around a point, pinch, wheel factor, picture-size checks
- `frontend/src/features/profile/crop.image.ts` — new. Loads the picture and draws the chosen square onto a 1080 × 1080 canvas, exporting `profile-photo.jpg` (JPEG, quality 0.92)
- `frontend/src/features/profile/avatar.helpers.ts` — new. Limits, type and size checks, the `PhotoChange` result type, error messages
- `frontend/src/features/profile/avatarCaches.ts` — new. After a photo changes, drops the Diary and staff-picker lists that hold photo links
- `frontend/src/features/profile/hooks/useProfile.ts` — `uploadPhoto` and `removePhoto` (saved at once; toasts "Profile photo updated" / "Profile photo removed"; a failure is returned as a message for the dialog to show). The "pending photo" state is gone
- `frontend/src/features/profile/Profile.tsx`, `components/ProfileInfoCard.tsx` — the photo no longer depends on Edit Profile: the `isEditing` state, `onEditingChange`, `clearPendingAvatar` and debug `console.log` lines are removed
- `frontend/src/features/profile/services/profile.api.ts` — `updateMyProfile` is JSON only (name and phone); the photo has its own two calls
- `frontend/src/components/UserAvatar.tsx` — accepts `blob:` links (the photo just chosen) and remembers which link failed, so a new photo is tried even if the old link was broken
- `frontend/tests/profile-avatar.test.mjs`, `frontend/tests/profile-photo-crop.test.mjs` — new (the second has 32 tests)

**Frontend changes:** as above. With no photo the dialog is "Upload photo" (drop zone, no Remove button). With a photo it shows the photo with "Upload new photo" and "Remove photo"; Remove asks "Remove your profile photo?" (Keep photo / Yes, remove). After a picture is chosen the crop window opens centred; "Save photo" crops and uploads; a failed save keeps the crop on screen with the message.
**Backend changes:** as above.
**Database / migrations:** None. Photos saved earlier keep their original size and format until the person replaces them.
**API / data contract:** `PATCH /api/users/me/` keeps its field name (`avatar`, multipart) and response. New: HTTP 400 `{"avatar": ["<reason>"]}` for a file that is not a JPEG, PNG or WebP picture, is over 5 MB, has more than 25 megapixels or is cut off; the stored file is always a 1080 × 1080 JPEG with a new random name ending `.jpg`. `{"remove_avatar": true}` is unchanged. 500 responses carry a fixed message instead of the exception text. `PATCH /api/users/<id>/` now ignores `avatar` (still returned on reads as `avatar` and `avatar_url`).

**Business rules & decisions:**
- The photo saves the moment it is confirmed; Edit Profile covers name and phone only.
- Crop: square, 1080 × 1080 output; zoom 1× to 5×; the window cannot leave the picture, so a saved photo never has an empty edge; a "may look soft" hint shows when the chosen square is under 540 pixels across.
- The browser accepts JPG, PNG or WebP up to **20 MB** (it was 5 MB), at least 100 pixels on the shorter side and at most 25 megapixels, and shrinks the photo before sending. The **server keeps its 5 MB limit** on what it receives. **Owner to confirm the 20 MB figure.**
- While the crop window is open, a click on the dark background does **not** close the dialog (a stray click cannot throw the crop away); Esc, the X and Cancel still do, except while a picture is loading or a save is running. **Owner to confirm.**
- Every photo is stored as a JPEG, whatever was chosen; see-through pictures are placed on white.
- Privacy gain: stored photos carry no EXIF (camera, date, GPS location), no colour profile, no comment and no file name from the person's device.
- **Server gaps found and fixed (Code-inspected at the last commit):** the server accepted any file as a photo (the checks were browser-only); the old file was deleted before the new one was saved; a multipart request without a photo deleted the current photo; a storage failure returned the raw exception text. **A fifth, Reproduced by a test before the fix:** `PATCH /api/users/<id>/` (Owner or Branch Manager) ran `avatar` through the general user serializer, so an API call could store a colleague's photo with none of these checks (the test stored `avatars/me.png`). No screen does this. Photos now change only through `/users/me/`.

**Tests executed:**
- `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test apps.accounts.test_profile_avatar --noinput` (from `backend/`) → Ran 42 tests, OK. The log shows `Internal Server Error` tracebacks from tests that make a save fail on purpose; they are logged, not failures. The three staff-edit tests were run **before** the fix: 1 failure (the photo got in), 2 passed; after the fix all pass.
- same command with `apps.accounts` → Ran 247 tests, OK (198 s); `apps.common` → Ran 35 tests, OK.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → No changes detected.
- Mutation checks on the server re-encode: I broke it five ways (orientation ignored, plain RGB conversion, no 16-bit grey fix, metadata kept, stretch instead of centre crop). Each was caught by the tests meant for it, and the file was restored byte for byte (`cmp`).
- `npm run build` (from `frontend/`) → built, no TypeScript errors. `npm test` → 76 tests, 76 passed (32 are the new crop geometry tests; `profile-avatar.test.mjs` covers the 20 MB boundary, an 8 MB phone photo, the limits and the 413 message). Mutation checks on the crop geometry (drag direction, no clamp, zoom ignoring the pointer, flipped offset, wrong window size): each caught, file restored.
- Lint on every file this item touched or added → 1 problem: `react-hooks/set-state-in-effect` in `ProfileInfoCard.tsx` (about line 105), which is already in the last commit and is not part of this change. The whole project has 506 problems (470 errors, 36 warnings), the long-standing backlog. The frontend was last verified before the final backend-only change; no frontend file changed after that.
- Manual (scratch database, scratch media folder, synthetic data, headless Chrome driven over the DevTools protocol with real mouse, wheel, touch and key events; 118 checks in three runs, all passed):
  - Run 1, 40 of 40: the camera button is visible without Edit Profile; with no photo the dialog is "Upload photo" with no Remove button; refused with a message: a GIF, a text file renamed .jpg, a 21 MB file, an 80 × 80 picture, a 26-megapixel picture; the crop window opens centred on a 1600 × 900 photo; a real mouse drag moves the picture by exactly the dragged distance; the window clamps at every edge; the wheel zooms about the pointer and keeps the spot under it fixed; slider, arrow keys with Shift, + and −; the "may look soft" hint; Reset; Choose another.
  - Run 2, 50 of 50: the browser sends exactly a 1080 × 1080 JPEG named `profile-photo.jpg`; the stored file is a 1080 × 1080 JPEG with a random `.jpg` name and no EXIF, colour-profile or comment markers; it matches a screenshot of the crop window (average difference 0.7 of 255) and an independent crop of the original (0.2 of 255), while the default centred crop differs by 75; the photo changes on the profile page and in the top bar at once and after a reload; a phone photo with a rotation tag ends upright; the owner name and camera data are gone from the stored bytes; a see-through PNG lands on white; replacing a photo deletes the old file; a real save failure (the scratch avatars folder made read-only) shows "Could not save your changes. Please try again.", keeps the crop and the old file, and a retry works; Remove asks first and Keep photo cancels; background click, Esc and X behave as listed; focus returns to the camera button; Tab stays inside the dialog; a 300 × 300 photo is saved at 1080 × 1080.
  - Run 3, 28 of 28: one "Profile photo updated" message per save; the Edit Profile name change still works and leaves the photo alone; drag and drop (highlight, first file only, a stray drop ignored by the page); a Branch Manager, a Staff user and a Practitioner each change their photo; a phone-sized screen (390 × 844) with touch: tap, finger drag exact (146.1 px against 146.1 expected), pinch in and out, the dialog fits, Save by tap; a short landscape screen (667 × 375) scrolls and Save stays reachable; no console errors or warnings. Two checks first failed because of the test script, not the app (a name left over from an earlier run, and a read before the page had rendered); the script was fixed and run again from the start.

**Known limitations / unresolved issues:**
- Not tested: Safari, Firefox and Edge; a real phone (touch was emulated in desktop Chrome); HEIC photos from iPhones (the picker lists JPG, PNG and WebP); production; the **Cloudinary** file store, which is the production store: its storage class wraps any file-like object the same way the old uploads were wrapped (read in the installed code), but no upload to it was made; the Diary and staff pickers refreshing in a browser (the cache reset is covered by reading the code only).
- The wide-gamut colour profile of a photo is dropped by the server (the browser path already produces sRGB).
- The Django admin site can still set a photo without these checks (an operator tool, not changed). Photos saved before this change are not converted.
- The user manual has no My Profile section, so no manual text changed; `manual-registry.ts` is the owner's file and was not touched.
- Behavior changes to be aware of: the server now refuses (HTTP 400) a photo that is over 5 MB or not a JPEG, PNG or WebP picture, which it used to store; a direct API call that relied on that will fail. A name-only multipart request no longer deletes the photo.

**Regression risks:** anything that shows a person's photo (top bar, Diary, staff lists, clinic messages, clinical notes): the link changes when a photo is replaced and the old file is deleted, and `UserAvatar` now retries a new link after a broken one (other components that draw a photo themselves were not reviewed); any API client that sent `avatar` to the staff edit endpoint (none found in the web app or the Android project). Edit Profile name changes were re-checked in the browser runs. The staff edit endpoint is covered by the backend tests only: the read-only change came after the last browser run, so the staff form was not re-opened in a browser for this item.
**Deploy order:** no migration. Either order works (the field name and response are unchanged), but deploy the backend first so the checks are in place. **First production check:** sign in with a test account, upload a photo, reload, then remove it; that is the only way to confirm the Cloudinary path.

---

## 2026-12-24 — Client concern 2: consent form setup (Not configured / Enabled / Disabled, PDF upload, set up later)

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Setup → Clinic Setup (section 5) and Setup → Practice → Consent Form; online booking consent; patient signed documents. Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 2.

**Original behavior:** the consent form status came only from `is_active`, so a branch that never had a form and a branch whose form was switched off both showed **Disabled**. Saving a never-written form as Disabled was refused ("Body content is required"). The clinic setup section was always marked done, "Updated By" was hard-coded to "System", and the form could only be typed in a text box; there was no file upload.
**Problem / requirement:** client report 2: "Consent form status shows as Disabled, but there doesn't appear to be a clear setup process." Asked for a prompt to configure or upload a form during initial setup, the option to disable it temporarily or configure it later, and separate states for Not Configured, Enabled and Disabled.
**Reason for the change:** owner decisions of 2026-12-23/24: keep the text editor **and** add PDF upload; store the PDF in Malasakit's own database (the Cloudinary account is Free plan, which blocks PDF delivery by default, and R-26 is deferred); show the header as plain text; "Set up later" is a reminder banner that never blocks.

**Files modified:**
- `backend/apps/clinics/models.py` — new `ClinicConsentFormFile` (name, size, SHA-256, `BinaryField` data, uploader); `ClinicConsentForm` gains `content_type` (TEXT or PDF), `active_file`, the computed `status`, `is_configured` and `enabled_for(clinic)`
- `backend/apps/clinics/consent_files.py` — new; PDF checks (.pdf name, not empty, 5 MB, starts with `%PDF-`, name sanitised) and the inline response (`application/pdf`, `nosniff`, `no-store`)
- `backend/apps/clinics/serializers.py` — staff serializer with `status`, `content_type`, file info; new public serializer without staff names; create serializer refuses `is_active=true` when there is nothing to show
- `backend/apps/clinics/views.py` — `consent_form` action (JSON or multipart), new `consent_form_file` action, legacy `active_consent` requires a configured form
- `backend/apps/patients/models.py` — `PatientConsentDocument.source_file` (FK, `RESTRICT`)
- `backend/apps/patients/serializers.py`, `views.py`, `urls.py` — `consent_file_id` on public and staff signing; the server verifies it is the form's active file and writes the snapshot line itself; new routes `public/portal/<token>/clinic_consent/file/` and `patients/<id>/consent_documents/<doc>/file/`; `has_clinic_consent_form` uses `enabled_for`
- `backend/apps/clinics/migrations/0024_consent_form_pdf_support.py`, `backend/apps/patients/migrations/0044_consent_form_pdf_support.py` — new, additive
- `backend/apps/clinics/test_consent_form.py` — new, 40 tests
- `frontend/src/features/clinic-setup/components/` — new `consentForm.helpers.ts`, `useConsentStatuses.ts`, `ConsentStatusBadge.tsx`, `ConsentPdfPreview.tsx`; `BranchConsentFormModal.tsx` rewritten; `BranchConsentFormViewModal.tsx` (status, content, PDF preview); **deleted** `BranchConsentFormEditor.tsx` (dead code, imported nowhere)
- `frontend/src/features/clinic-setup/ClinicSetupPage.tsx` — section 5 table (status badge, content, real "Updated By", 12-hour time), "Set up" or "Edit", reminder banner with "Set up now" / "Set up later"
- `frontend/src/features/setup/pages/practice/ConsentFormEditor.tsx` — same status and content columns
- `frontend/src/features/clinics/clinic.api.ts` — types, multipart upload, `getBranchConsentFile`
- `frontend/src/features/patient-portal/` — `ClinicConsentFormViewer.tsx` (PDF mode, plain-text header), `portal.api.ts`, `pages/PortalHome.tsx` (sends `consent_file_id`; re-fetches the form when the clinic changed it)
- `frontend/src/features/patients/` — `components/ConsentFormTemplate.tsx` (header as plain text), `components/ViewConsentFormModal.tsx` ("View signed PDF"), `patient.api.ts`
- `frontend/src/features/clinical-documentation/components/WorkspaceLettersPanel.tsx` — in-clinic signing of a PDF form
- `frontend/src/features/landing/components/user-manual/chapters/Chapter8.tsx`, `Chapter25.tsx` — text only (states, PDF upload, set up later). `manual-registry.ts` not touched by this work.

**Frontend changes:** as above. The save switch is locked until the form is configured. The "no form" and "off" states are now different badges (amber, green, gray). The viewer shows the PDF in a frame from a `blob:` URL fetched with the right credentials, and always offers "Open PDF in a new tab" because phones show only page 1.
**Backend changes:** as above. Status is **computed, not stored**: Not configured when there is nothing to show (text mode: blank body; PDF mode: no active file), otherwise Enabled if `is_active`, else Disabled.
**Database / migrations:** `clinics.0024` (new table `ClinicConsentFormFile`; `content_type` with default TEXT and `active_file` on `ClinicConsentForm`) and `patients.0044` (nullable `source_file`). No existing row is rewritten; existing typed forms stay TEXT and keep their state.
**API / data contract:**
- `GET`/`PATCH /api/clinics/{id}/consent_form/` now return and accept `content_type`, `status`, `file_id`, `file_name`, `file_size`, `file_uploaded_at`; `PATCH` takes JSON or multipart with `file`. `GET /api/clinics/{id}/consent_form/file/` returns the active PDF.
- `GET /api/public/portal/<token>/clinic_consent/` returns the public shape (no staff names); `.../clinic_consent/file/` returns the PDF.
- Signing: the patient sends `consent_file_id` only (no snapshot) for a PDF form.

**Business rules & decisions:**
- Practitioners can neither read nor change the consent form endpoints; front desk (Staff) can read but not write; a Branch Manager is limited to the branches they manage (unchanged).
- A form can be saved as a draft or turned off with nothing in it; it **cannot be enabled** with nothing to show.
- A PDF upload never overwrites: each upload adds a row and becomes the active file. Switching between Write text and Upload PDF keeps both versions.
- For a PDF form the server decides what was signed: it must equal the form's active file (otherwise HTTP 400 "The clinic has updated its consent form. Please open it again and sign the new version."), and the server writes the snapshot line `Signed the clinic's PDF consent form "<name>" (SHA-256 <16 hex>).`. A signed record keeps pointing at the exact file the patient signed.
- **Security finding, fixed:** the consent header was shown with `dangerouslySetInnerHTML` in `ConsentFormTemplate.tsx` and `ClinicConsentFormViewer.tsx`, and the public booking POST accepts `header_snapshot` from the patient's browser, so a patient could store script that ran in staff browsers when a signed record was opened. The header is now plain text everywhere. Headers that already contain HTML tags will show the tags as text until someone re-types them.
- "Set up later" is remembered in this browser only (`localStorage` key `malasakit:consent-setup-later:<clinic id>`); it never blocks setup and never hides a status.

**Tests executed:**
- `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test apps.clinics --noinput` → Ran 40 tests, OK (all in the new `test_consent_form.py`).
- same command with `apps.patients` → Ran 161 tests, OK. The log shows `staticfiles manifest` and `boom` ERROR lines from tests that exercise email and invoice failure paths; they are logged, not failures.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → built in about 10 s. `npm run lint`: on the 12 pre-existing files touched, 10 problems before and 6 now (all pre-existing kinds); 0 on the 4 new files; 0 on `Chapter8.tsx` and `Chapter25.tsx`.
- Manual (scratch database, synthetic data, headless Chrome driven over the DevTools protocol): 28 of 28 checks on the setup page (both branches Not configured; empty save stays Not configured; text enabled with the real "Updated By" name and an AM/PM time; text kept after reload; a .txt refused in the browser and a fake PDF refused by the server with nothing changed; PDF uploaded and the stored bytes equal the file; Disable keeps the PDF; Replace; PDF mode with no file locks the switch); 8 of 8 on the read-only view, the patient viewer and the onboarding banner ("Set up later" marks the section Skipped and is remembered after reload); 6 of 6 on a real online booking (new patient, privacy consent signed, the PDF shown from the stored bytes, clinic consent signed, booking confirmed). Afterwards the database showed the signed record linked to the stored file with the server-written snapshot line, and staff fetching "View signed PDF" received a byte-identical PDF (`200`, `application/pdf`, `nosniff`, `no-store`); a typed-form record returns `404` for the file.

**Known limitations / unresolved issues:**
- The headless browser has no PDF viewer, so the frame was checked by fetching its bytes, not by looking at rendered pages. Not tested: other browsers, mobile, a real phone's PDF behavior, production, and the Practitioner and Branch Manager roles in a browser (the backend tests cover their permissions).
- **Observation, not changed:** the booking page enforces signing in the browser only; the server does not require a clinic consent document to create a booking. The staff in-clinic path (`/clinic-consent-forms/active/`) uses the main clinic's form only, as before.
- Manual screenshots 8.1, 8.2, 8.3 and 8.6 still show the old modal; the chapter text is updated but the images need re-capturing.
- Only a typed form's `header_snapshot` and `body_snapshot` from the public POST remain supplied by the patient's browser.
- Storage: every PDF replacement adds a row of up to 5 MB to the database (old files stay because signed records point at them).
- Behavior changes to be aware of: a never-written form can now be saved as Disabled (it was refused before); "Updated By" shows nobody instead of "System" when no one is recorded; the public portal no longer returns staff names.

**Regression risks:** online booking with a typed form (unchanged path, covered by tests); the patient Documents list (the file bytes are deferred from the query); in-clinic signing in the clinical workspace; any code reading `ClinicConsentForm.is_active` directly instead of `enabled_for`.
**Deploy order:** backend first with `python manage.py migrate` (clinics 0024 and patients 0044), then the frontend. A new frontend against an old server cannot upload.

---

## 2026-12-23 — Client concern 5: staff date of birth, middle name, nickname and address now save

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Setup → Users → Staff (staff accounts). Same root cause as the entry below (client concern 1). Notes: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) item 5.

**Original behavior:** the staff form sent Date of Birth, Middle Name, Nickname and Address on save, but the server stored none of them. Reopening the account showed an empty date (mm/dd/yyyy) and blank fields.
**Problem / requirement:** client report 5 (and the owner's retest): edit Date of Birth to 12/12/1990, save, open Edit again: the field is back to mm/dd/yyyy. The owner also asked to make sure the other fields save.
**Reason for the change:** the `User` table had no `date_of_birth`, `middle_name`, `nickname` or `address` column and `UserSerializer` did not list them, so Django REST Framework ignored them; the create view passed none of them to `create_user`. The form's own `?? ''` fallback then showed blanks. An empty date input posts `''`, which a plain date field would also have rejected, so that case needed handling.

**Files modified:**
- `backend/apps/accounts/models.py` — `middle_name`, `nickname` (100 characters), `date_of_birth` (optional date), `address` (500 characters) on `User`
- `backend/apps/accounts/serializers.py` — the four fields in `UserSerializer.Meta.fields`; `BlankableDateField` (accepts `''` as no date); `validate_date_of_birth` (not in the future, not before 1900); `_hide_private_details` (see rules)
- `backend/apps/accounts/views.py` — the create view passes the four fields to `create_user`
- `backend/apps/accounts/migrations/0029_user_personal_details.py` — new, additive, depends on `0028_user_title_gender`
- `backend/apps/accounts/test_staff_personal_details.py` — new, 13 tests
- `frontend/src/features/setup/types/staff.types.ts` — `date_of_birth` may be `null` (no date set)
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — the date input reads `formData.date_of_birth ?? ''`

**Frontend changes:** as above. The form's fields and prefill were already correct; only the null-safe date value was added.
**Backend changes:** as above.
**Database / migrations:** `accounts.0029_user_personal_details` adds four columns (three with an empty default, one nullable date); no existing row is rewritten. Existing accounts keep blank values. It depends on `0028`, so deploy both together.
**API / data contract:** `GET`, `POST` and `PATCH` on `/api/users/` and `/api/users/<id>/` now include `middle_name`, `nickname`, `date_of_birth` (`YYYY-MM-DD` or `null`) and `address`. A future or invalid date returns HTTP 400 (before: accepted and dropped). `date_of_birth: ''` is accepted and stored as no date.

**Business rules & decisions:**
- **Date of birth and address are returned only to the person themself, an Owner and a Branch Manager.** Every colleague can read `/users/` (the Diary pickers use it), and these two are personal. Middle name and nickname are returned to everyone, as they are part of how people are named.
- Date of birth cannot be in the future or before 1900.
- Clearing the date input clears the stored date.
- A staff edit that does not send a field leaves it unchanged.

**Tests executed:**
- `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test apps.accounts.test_staff_personal_details apps.accounts.test_staff_title_gender --noinput` (from `backend/`) → `Ran 21 tests`, OK. I did not run the new tests against the unfixed code; the cause is the same missing columns proven for concern 1.
- same command with `apps.accounts` → `Ran 205 tests in 188.466s`, OK
- `manage.py check` → no issues; `manage.py makemigrations --check --dry-run` → no changes detected
- `npm run build` (from `frontend/`) → built in 9.73s; `npx eslint` on the two edited frontend files → 20 problems, the same count as before this change
- Manual, scratch database `pms_c1_scratch` with synthetic data (since dropped), isolated backend (port 8100) and Vite (port 4600), headless Chromium over the DevTools protocol → 25 of 25 checks: an older account with no date shows an empty date field; set to 12/12/1990 and reopened with and without a full reload (the owner's exact scenario); a new staff member with title, gender, first, last and middle name, nickname, date of birth, position, email, phone and address, all kept after a full reload; every one of those changed and kept after a full reload; clearing the date of birth stays cleared and leaves other fields alone. The stored values were also read straight from the database and matched.

**Known limitations / unresolved issues:**
- Not tested in a browser: Practitioner and Branch Manager forms (the backend create and edit path is covered by a test), other browsers, mobile, production. **Update (2026-12-25):** the Branch Manager's form was since checked in a browser (see the 2026-12-25 entry above); the Practitioner form was not.
- Existing accounts have no date of birth, middle name, nickname or address until someone enters them; nothing can be recovered for values lost before this fix.
- Staff discipline problems (client items 4 and 6) are still open.
- Deploy the backend and run `migrate` before the frontend.
**Regression risks:** anything that reads the user payload gains four fields, and two of them are hidden from most viewers (low). Staff creation and editing in general (covered by the 205 accounts tests).

---

## 2026-12-23 — Client concern 1: staff title and gender now save

**Status:** Implemented (working tree; tested locally; not committed or deployed)
**Module / feature:** Setup → Users → Staff (staff accounts). Analysis of all eight client concerns: [CLIENT_CONCERNS_2026-12-23.md](CLIENT_CONCERNS_2026-12-23.md) (items 2 to 8 are Proposed there).

**Original behavior:** the staff form started with Title = Mr and Gender = Male and sent both on save, but the server stored neither. On reopen the form showed Mr and Male again.
**Problem / requirement:** client report 1: values changed to Miss / Female revert to Mr / Male after saving and reopening.
**Reason for the change:** the `User` table had no `title` or `gender` column and `UserSerializer` did not list them, so Django REST Framework silently ignored them; the create view builds the user itself and passed neither. The fix stores them and refuses values outside the form's lists. The form no longer invents Mr and Male for people whose title and gender were never chosen.

**Files modified:**
- `backend/apps/accounts/models.py` — `title` and `gender` on `User` (blank by default, with the form's choice lists)
- `backend/apps/accounts/serializers.py` — `title` and `gender` in `UserSerializer.Meta.fields`
- `backend/apps/accounts/views.py` — the create view passes both to `create_user`
- `backend/apps/accounts/migrations/0028_user_title_gender.py` — new, additive
- `backend/apps/accounts/test_staff_title_gender.py` — new, 9 tests
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — blank defaults, "Select title" and "Select gender" options, edit prefill without Mr / Male, required asterisk removed from Title
- `frontend/src/features/setup/types/staff.types.ts` — `title` and `gender` may be `''` (not chosen)

**Frontend changes:** as above.
**Backend changes:** as above.
**Database / migrations:** `accounts.0028_user_title_gender` adds two columns with an empty default; no existing row is rewritten. Existing accounts keep blank values.
**API / data contract:** `GET`, `POST` and `PATCH` on `/api/users/` and `/api/users/<id>/` now include `title` and `gender` (strings, `''` when not chosen). An unknown value returns HTTP 400 (before: accepted and dropped). `/api/users/me/` and the login payloads include them too, through the same serializer.

**Business rules & decisions:**
- Blank means "not chosen"; nothing is guessed.
- Title is optional (the form showed a required asterisk but never enforced it).
- Older accounts show "Select title" and "Select gender" instead of a false Mr and Male.

**Tests executed:**
- `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test apps.accounts.test_staff_title_gender --noinput` (from `backend/`) → before the fix: 2 failures and 7 errors of 9; after: `Ran 9 tests`, OK
- same command with `apps.accounts` → `Ran 192 tests in 219.891s`, OK
- `manage.py check` → no issues; `manage.py makemigrations --check --dry-run` → no changes
- `npm run build` (from `frontend/`) → built; `npx eslint` on the two edited frontend files → 20 problems, identical to the committed versions
- Manual, scratch database `pms_c1_scratch` with synthetic data (since dropped), isolated backend (port 8100) and Vite (port 4600), headless Chromium over the DevTools protocol → 12 of 12 checks: blank defaults; create as Miss / Female, full page reload, reopen shows Miss / Female; edit to Dr. / Other, reload, reopen shows Dr. / Other; change only Position, reload, title and gender unchanged; an older account shows "Select title" and "Select gender". Values also read directly from the database and matched.

**Known limitations / unresolved issues:**
- The same form also sent Date of Birth, Middle Name, Nickname and Address, and the server dropped them for the same reason. Fixed in the next entry above (client concern 5, 2026-12-23).
- Not tested: other browsers, mobile, production, and the form for Practitioner or Branch Manager roles.
- Deploy the backend (and run `migrate`) before the frontend.
**Regression risks:** anything that reads the user payload gains two string fields (low). Staff creation and editing in general (covered by the 192 accounts tests).

## 2026-12-10 — Outcomes tab: measures in 3 columns

**Status:** Implemented
**Module / feature:** Clinical Documentation → Outcomes tab

**Original behavior:** one measure per row, in a single column (since 2026-12-09).
**Problem / requirement:** the owner asked for 3 columns instead of 1.
**Reason for the change:**
- Each measure is now a tile, and the grid follows the panel's own width (a container query).
- The left panel is only 30% of the workspace (50% from 2xl), so a fixed 3 columns would squeeze names on smaller screens.

**Files modified:**
- `frontend/src/features/outcomes/components/WorkspaceOutcomesPanel.tsx`:
  - The panel is an `@container`.
  - Each section is a grid: 1 column, 2 from 12rem, 3 from 18rem of content width.
  - Each measure is a tile: icon, name, then "short name · section", with the Read me / Edit / Delete buttons in the top-right corner.
  - In panels narrower than 28rem the tile uses 11 px names and tighter padding.
  - Unbuilt tiles show their status at the bottom.

**Frontend changes:** see above.
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- 3 columns from 18rem of panel content, about a 1,440 px wide window and up. At 1,280 px the panel shows 2 columns, and in very narrow panels 1.
- Sizes and weight were chosen so every measure name's longest word fits in a 1,440 px window ("Musculoskeletal", "Catastrophizing").

**Tests executed:**
- `npm run build` → built.
- `npx eslint src/features/outcomes` → clean.
- Manual, on a scratch copy of the dev database (dropped afterwards):
  - 1,440 × 900: 3 columns of about 99 px. A script found no measure name with a word wider than its tile.
  - 1,920 × 1,080: 3 columns of about 256 px.
  - 1,280 × 800: 2 columns of about 129 px.

**Known limitations / unresolved issues:** below a window about 1,360 px wide the tab shows 2 columns, not 3. A fixed 3 would break long names mid-word.
**Regression risks:** tile layout in the Outcomes tab only.


## 2026-12-09 — Outcome measures: Manage page removed, every measure in the Outcomes tab

**Status:** Implemented
**Module / feature:** Outcome measures → Manage library and Clinical Documentation Outcomes tab

**Original behavior:**
- An Owner or Branch Manager switched each measure on or off in Manage → Clinical → Outcome Measures, a card page with a Read me window. A clinic could also pin a version.
- The Outcomes tab in the documentation workspace listed only the switched-on measures, with a "Manage library" link.
- A measure not switched on could not be recorded.

**Problem / requirement:** the client asked to remove the enable / disable page and to show every measure in the Outcomes tab of the documentation workspace, grouped by type of measure.

**Reason for the change:** one place to find and use measures. The on / off step added work and hid measures from practitioners.

**Files modified:**
- `backend/apps/outcomes/services.py`:
  - `library_for_clinic` now returns every latest approved, unretired measure for the clinic, with no switch.
  - `library_rows(clinic, user)` adds `can_manage` and drops `enabled` / `pinned_version`.
  - `enabled_definitions` was removed; `usable_definition` uses the library.
- `backend/apps/outcomes/views.py`:
  - The definitions list returns every usable measure.
  - `ClinicLibraryView` is read only (`outcome_measures` View, was Owner / Branch Manager). POST on / off was removed and now gives 405.
- `backend/apps/outcomes/urls.py` — `outcome-library-toggle` renamed `outcome-library-detail`. The path is unchanged.
- `backend/apps/outcomes/serializers.py` — `LibraryEntrySerializer`: `can_manage` added; `enabled` and `pinned_version` removed.
- `backend/apps/outcomes/custom.py` — creating a custom measure no longer writes a switch row.
- `backend/apps/outcomes/models.py` — `ClinicOutcomeMeasure` docstring says it is kept but unused.
- `backend/apps/outcomes/catalogue.py` — comments no longer mention the Manage library.
- `backend/apps/outcomes/tests.py` — the switch helper was removed and the toggle tests rewritten. New tests cover:
  - every clinic can use every built measure;
  - a retired measure is refused;
  - the library is read only with View access;
  - Read me is open to View;
  - custom rows carry `can_manage`.
- `frontend/src/features/outcomes/components/WorkspaceOutcomesPanel.tsx` — rewritten:
  - It lists the whole library by section (Most Used first), with search and collapsible sections.
  - Built measures open the questionnaire. Unbuilt ones are greyed out with their status.
  - Each built measure has an ⓘ Read me button, plus Edit / Delete when `can_manage`.
  - The "Manage library" link was removed.
- `frontend/src/features/outcomes/OutcomeMeasuresLibrary.tsx`, `components/MeasureCard.tsx`, `components/ClinicalDoodles.tsx` — deleted (the Manage page, its cards and the card drawings).
- `frontend/src/features/manage/Manage.tsx` — the "Outcome Measures" item (`clinical6`) was removed from Manage → Clinical.
- `frontend/src/features/outcomes/outcomes.api.ts` — `setLibraryEnabled` removed; `getEnabledDefinitions` renamed `getDefinitions`.
- `frontend/src/features/outcomes/OutcomeQuestionnairePage.tsx` — uses `getDefinitions`.
- `frontend/src/features/outcomes/outcomes.types.ts` — `LibraryEntry`: `can_manage` added; `enabled` and `pinned_version` removed.
- `frontend/src/features/outcomes/components/CreateOwnPrompt.tsx` — the inline variant, used only by the removed page, was dropped.
- `frontend/src/features/outcomes/components/MeasureReadMeModal.tsx` — comment only.
- Docs: `FEATURES.md` (Outcome measures), `ARCHITECTURE.md` (amendment 2026-12-09), `features/outcome-measure-questionnaires.md` (section 1 wording).

**Frontend changes:** see above. The Outcomes tab queries `['outcomes', 'library']`; the questionnaire page still uses `['outcomes', 'definitions']`.
**Backend changes:** see above.
**Database / migrations:**
- None. The `clinic_outcome_measures` table and its rows stay, unused.
- Pinned versions no longer apply: the latest version is always offered.
- Saved results keep their own version.

**API / data contract:**
- `POST /api/outcomes/library/<code>/` was removed (405).
- `GET /api/outcomes/library/` and `GET /api/outcomes/library/<code>/` now need `outcome_measures` View instead of the Owner / Branch Manager role.
- Library rows gain `can_manage` and lose `enabled` and `pinned_version`.
- `GET /api/outcomes/definitions/` returns every usable measure.

**Business rules & decisions:**
- Every built, approved, unretired measure is usable by every clinic. Custom measures are usable by their clinic group. Retired and deleted measures stay hidden from new results; history is unchanged.
- The Outcomes tab shows all approved measures, built or not. Unbuilt ones cannot be opened (owner's answer, 2026-12-09: "everything will be displayed ... according to the type of measure").
- Read me moved to the Outcomes tab as an ⓘ button (owner's choice, 2026-12-09).
- The switch table is kept rather than dropped, so past choices stay on record and the change needs no migration.

**Tests executed:**
- `REDIS_URL= virt/bin/python manage.py test apps.outcomes` → 173 tests, OK. The first run had 1 failure (a test expected only one measure in the definitions list); the test was updated and the rerun passed.
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → built. `npx eslint src/features/outcomes src/features/manage/Manage.tsx` → clean (the whole-project lint was not run).
- Manual, on a scratch copy of the dev database (`REDIS_URL=` backend on 8001, Vite on 3011; dropped afterwards):
  - The Outcomes tab listed 11 sections (Most Used 5, General Musculoskeletal 9, Spine 4 and the rest), with 31 Read me buttons (26 measures plus 5 in Most Used) and no "Manage library" link.
  - Read me opened for NPRS. Choosing NPRS opened its questionnaire.
  - Manage → Clinical no longer lists Outcome Measures.

**Known limitations / unresolved issues:**
- Every approved measure is built in the dev data, so the greyed "not built" row was not seen in the browser; it is covered by backend tests only.
- No custom measure was in the scratch data, so Edit / Delete in the tab was not checked in the browser.
- `ClinicOutcomeMeasure` is dead code until a migration drops it.

**Regression risks:**
- Clinics that switched measures off will now see them all.
- Practitioners now see Read me and the unbuilt list.
- A clinic that pinned an older version now gets the latest.


## 2026-12-09 — Final completion: Diary hardening (O-1, SEC-36, O-4, O-5, O-6, S3-D), P2 revalidation and release preparation

**Status:** Implemented (working tree, tested locally on synthetic data; not committed, pushed or deployed; production not accessed)
**Module / feature:** Appointments → Diary, Calendar, Arrivals, public rebooking; notifications, chat and presence sockets

**Original behavior:**
- **O-1:** the API accepted any practitioner of the customer at any branch, and used the practitioner's own hours there. `/edit/` changed the practitioner with no check.
- **SEC-36:** a deactivated user's notification, chat and presence sockets stayed open.
- **O-4:** appointments of archived clients, archived cases and inactive practitioners were hidden from the Diary and lists, but still held time.
- **O-5:** an appointment cancelled after arrival stayed in Arrivals.
- **O-6:** public rebooking used its own block rule. It skipped archived clients, counted completed and no-show appointments, stored the browser's end time, and used the server's date.
- **S3-D (B-4, B-5):** every user saw the whole customer's arrivals and could read any branch's daily statistics.
- **Every `PATCH` re-ran the hours and overlap checks**, because the duration auto-fill ran on updates.

**Problem / requirement:** the brief "Malasakit — final completion, Calendar/Diary hardening and production readiness":
- implement the approved fixes;
- revalidate P2 with measurements;
- run a full regression on synthetic scratch data;
- prepare the release.

**Reason for the change:** each fix implements a rule the Owner approved in the brief. O-4's display details follow the Owner's answers of 2026-12-09:
- no day-view columns for non-practitioners;
- existing records stay editable;
- archived-case appointments are shown.

**Files modified:**
- **`backend/apps/appointments/availability_service.py`:**
  - new `practitioner_home_branch_id`, `schedule_for_branch`, `practitioner_branch_eligibility`, `practitioner_is_active`, `new_booking_party_errors` and `public_booking_busy_ranges`;
  - `get_practitioner_working_windows` and `is_appointment_within_availability` apply O-1.
- **`backend/apps/appointments/serializers.py`:**
  - `AppointmentSerializer.validate`: duration auto-fill only on create or a service change; a branch change counts as a reschedule; O-4 party check;
  - `AppointmentEditSerializer`: O-1 and O-4 checks and the overlap check on a practitioner change.
- **`backend/apps/appointments/views.py`:**
  - `get_queryset`: the O-4 filters removed;
  - `create_recurring`: O-4 check;
  - `today_arrivals`: S3-D scope, CANCELLED excluded, archived clients listed;
  - `daily_stats`: S3-D 403;
  - `PublicRebookingSlotsView` and `PublicRebookingLinkView`: O-6, O-4, clinic-local date, server-set end time.
- **`backend/apps/appointments/live_access.py`:** `user_may_hold_socket`, `UserLiveAccessMixin`.
- **`backend/apps/notifications/consumers.py`, `backend/apps/messages/consumers.py`:** use the mixin.
- **`backend/apps/patients/serializers.py`, `backend/apps/patients/views.py`:** portal conflict and slot queries count archived clients' appointments (O-4).
- **`backend/apps/patients/models.py`:** `archive()` and `restore()` docstrings.
- **Tests:**
  - new `test_final_diary_hardening.py` (34) and `test_sec36_personal_sockets.py` (4);
  - `test_r30_cross_family_writes.py`, `test_s2_scope_dates.py`, `test_s3a_diary_branch_writes.py` and `test_s3f_live_update_branches.py`: fixtures give moving practitioners a real assignment; the Owner's O-1 refusal is asserted; the S2 statistics test follows S3-D.
- **Frontend:** `hooks/useAppointmentEdit.ts` and `components/AppointmentView.tsx` show field errors (for example "This practitioner is not assigned to work at …").
- **Docs:**
  - `P2_PRODUCTION_READINESS_REPORT.md`: rewritten, 17 sections and a conclusion;
  - `P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md` §14.4;
  - `PERFORMANCE_AUDIT.md` (F-35);
  - `CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md` §14.17 (new count-only check);
  - `SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md` §13;
  - `PROJECT_STATUS_AND_ROADMAP.md`, FEATURES and ARCHITECTURE.

**Frontend changes:** the edit panel's error text only.
**Backend changes:** as above.
**Database / migrations:** None.
**API / data contract:**
- **400 with a field message** when a practitioner is not assigned to the appointment's branch, or is outside its hours there. This covers create, `PATCH`/`PUT` with a time, branch, practitioner, service or duration change, `/edit/`, `create_recurring` and the rebooking POST.
- **400** for a new booking of an archived client or an inactive practitioner (`patient` or `practitioner`; `error` plus the field on `create_recurring`; code `not_bookable` on rebooking).
- **Lists and calendar** include archived clients', archived cases' and inactive practitioners' appointments.
- **`today-arrivals`** is branch-scoped for non-Owners and excludes CANCELLED.
- **`daily_stats`** is 403 for a branch the user may not open.
- **Rebooking POST:** code `invalid_time` for a past date or a bad time; the end time is set by the server.
- **Personal sockets:** close with 4001 on deactivation. A refused connect closes with 4002 when the user was deactivated after the token was issued (the handshake normally refuses first, with 4001).

**Business rules & decisions:** see FEATURES, "Appointments → Diary" (O-1, O-4, O-6, SEC-36, arrivals, day statistics) and "Roles & permissions". Owner decisions of 2026-12-09:
- D-2 all-or-nothing;
- the O-1 rule;
- SEC-36, O-4 to O-6 and S3-D approved;
- SEC-29 stays a documented exception;
- release order security first, then P2.

**Tests executed** (2026-12-09; backend from `backend/` with `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test <label> --noinput`, one app per command):
- **New suites:**
  - `apps.appointments.test_final_diary_hardening` → 34 OK;
  - `apps.appointments.test_sec36_personal_sockets` → 4 OK.
- **With each fix disabled** (temporary edits, files restored and checked by checksum):
  - O-1: 5 tests fail;
  - the `/edit/` check: 3;
  - O-4 filter put back: 2;
  - O-5: 1;
  - S3-D: 2;
  - O-6 block rule: 3;
  - SEC-36: 2 of 4.
- **First full run (4:36 PM):** `apps.appointments` 3 failures in the S3-A edit test. Two came from the new check reporting a non-field error; it now reports `practitioner` again. One was the Owner's reassignment to a practitioner with no assignment, which is the intended O-1 change; the test was updated.
- **After the fix:** `apps.appointments` → 229 OK (final rerun at 8:01 PM).
- **Other apps:**
  - `apps.patients` 161 OK; `apps.accounts` 183 OK; `apps.messages` 4 OK;
  - `apps.records` 35 OK; `apps.clinical_templates` 95 OK; `apps.billing` 95 OK;
  - `apps.letters` 54 OK (1 expected failure); `apps.common` 35 OK;
  - `apps.notifications` and `apps.clinics` have 0 tests.
- **Checks:** `check` → no issues; `makemigrations --check --dry-run` → No changes detected.
- **Frontend:**
  - `npm run build` → OK;
  - `npm test` → 31 pass;
  - `npm run lint` → 511 (unchanged; the two edited files have the same counts as at `HEAD`).
- **Scratch stack** (`pms_scratch_a2`, two Gunicorn workers, Redis on 6390; created, seeded, then dropped):
  - **`p2_bench.py`:** every P2 target met (readiness report §2).
  - **Browser and live stack:** 87 checks, 84 passed. The 3 failures are the same as in the morning, and explained in report §7.
  - **Redis cross-process socket checks:** 7 of 7.
  - **O-1 / O-4 counts:** validated (SQL equals the app's rules on planted rows).
- **Manual:** not run. Safari, iPad, Firefox and Edge are listed as Pending in report §15.

**Known limitations / unresolved issues:**
- legacy `practitioner_schedules` rows, if any, apply at every assigned branch;
- the practitioner list may show someone the booking refuses;
- for a user without write access, O-1's 400 can come before S3-A's 403;
- the Print appointments list still leaves out archived clients;
- O-2 and O-3 are not fixed;
- R-08 is open.

**Regression risks:**
- staff may meet "not assigned" where an assignment row is missing (run the O1a and O1b counts first);
- appointments that were hidden reappear;
- branch users no longer see other branches' arrivals.

## 2026-12-09 — Final pre-production audit: Calendar/Diary fixes D-1 to D-5 (private block events, recurring booking checks, 12-hour messages)

**Status:** Implemented (working tree, tested locally on synthetic data; not committed, pushed or deployed; production not accessed)
**Module / feature:** Appointments → Diary: live block events, recurring bookings, booking error messages

**Original behavior:**
- **D-1:** `BLOCK_CREATED` and `BLOCK_UPDATED` live events went to every user who may open the branch's Diary, whatever the block's visibility. The frontend added them to the grid.
- **D-2:** `create_recurring` saved every date without the working-hours or overlap checks a single booking passes. The form sends every date when its preview is stale or failed.
- **D-3:** `check_recurring_availability` looked up the practitioner in any customer. Without a practitioner, it checked every customer's appointments and blocks. It used the signed-in user's branch hours, because the form sent no branch.
- **D-4:** booking error messages showed 24-hour times.
- **D-5:** a non-numeric recurring duration raised a server error.

**Problem / requirement:** the "Final pre-production audit, Calendar/Diary verification and remediation" brief. It asked to review every Diary workflow in the code and fix confirmed defects whose expected behaviour is already approved.
**Reason for the change:** each fix applies an existing, documented rule:
- the block visibility rule in FEATURES (the block list already applies it);
- the single-booking checks in `AppointmentSerializer.validate`;
- the R-30 customer boundary;
- the 12-hour time rule in CLAUDE.md.

**Files modified:**
- `backend/apps/appointments/calendar_events.py`: new `block_event_for_user`.
- `backend/apps/appointments/consumers.py`: `CalendarConsumer.calendar_update` applies it.
- `backend/apps/appointments/availability_service.py`:
  - new `recurring_unavailable_dates`, `format_minutes_12h`, `ACTIVE_BOOKING_STATUSES` and `OVERLAP_MESSAGE`;
  - both time messages now use 12-hour times.
- `backend/apps/appointments/views.py`:
  - `create_recurring`: date check, all-or-nothing in one transaction, duplicate dates removed, duration validated;
  - `check_recurring_availability`: customer scope, `clinic_branch`, duration validated;
  - `from django.db import transaction`.
- `backend/apps/appointments/test_block_event_visibility.py` (new, 8 tests) and `test_recurring_booking_checks.py` (new, 14 tests).
- `backend/apps/appointments/test_s3f_live_update_branches.py`: two synthetic block payloads now carry `visibility_type`, as real payloads do.
- `frontend/src/features/appointments/hooks/useBlockAppointments.ts`: a block update upserts.
- `frontend/src/features/appointments/appointment.api.ts`: optional `clinic_branch` for the preview.
- `frontend/src/features/appointments/components/AddRecurringAppointments.tsx`: sends the appointment's branch.
- `frontend/src/features/appointments/components/AppointmentModal.tsx`: 12-hour hours message.
- **Docs:**
  - `P2_PRODUCTION_READINESS_REPORT.md`, rewritten to the 18 sections the brief asked for (the first-run results are kept);
  - FEATURES (blocks, recurring, Diary live updates);
  - ARCHITECTURE (live updates);
  - PROJECT_STATUS (status line, release note, D-1 to D-5).

**Frontend changes:**
- block update upsert;
- recurring preview sends the branch;
- one message text.

**Backend changes:** as above.
**Database / migrations:** None.
**API / data contract:**
- **`POST /api/appointments/create_recurring/`:** may now answer 400 `{error, unavailable_dates: [{date, reason}]}` and create nothing. A bad `duration_minutes` is 400.
- **`POST /api/appointments/check_recurring_availability/`:** accepts an optional `clinic_branch`. Another customer's practitioner or branch is treated as unknown. A bad duration is 400.
- **Calendar socket:** a user who may not see a block gets no `BLOCK_CREATED`, and gets `BLOCK_DELETED {id, clinic}` in place of `BLOCK_UPDATED`.
- **Compatibility:** the old frontend works with all of these. It shows `error` in a toast, and it receives fewer block events.

**Business rules & decisions:**
- **No new business rule.** Blocks still never refuse staff bookings (owner decision 2026-10-26), so `create_recurring` does not check blocks; the preview still marks blocked dates.
- **All-or-nothing for a recurring series** is the safest reading of the existing rules. The alternative (book the free dates, skip the rest) is listed as owner decision 5 in the report.
- **Not changed, waiting for the Owner:** O-1 (practitioner from another branch), SEC-36, O-4 (hidden archived and inactive appointments), O-5 (cancelled arrivals), O-6 (public rebooking block rule). Superseded (2026-12-09, evening): all decided by the Owner and implemented; see "Final completion: Diary hardening" above.
- **Unchanged policy:** SEC-29 stays a documented exception.

**Tests executed** (from `backend/`, 2026-12-09, `REDIS_URL= DB_NAME=pms_final_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend virt/bin/python manage.py test <label> --noinput`, one app per command):
- **New and affected suites:**
  - `apps.appointments.test_block_event_visibility` → 8 OK;
  - `apps.appointments.test_s3f_live_update_branches` → 20 OK;
  - `apps.appointments.test_block_appointments` → 30 OK;
  - `apps.appointments.test_recurring_booking_checks` → 14 OK.
- **With each fix disabled** (scratch runners outside the repository, patching the new function):
  - the D-1 socket tests: FAILED 2 of 3, because other users received the private blocks;
  - the D-2 create tests: FAILED 4 of 8.
- **App suites:** `apps.appointments` → 191 OK; `apps.patients` → 161 OK; `apps.accounts` → 183 OK.
- **Checks:** `check` → no issues; `makemigrations --check --dry-run` → No changes detected.
- **Frontend:**
  - `npm run build` → OK;
  - `npm test` → 31 pass;
  - `npm run lint` → 511 problems (475 errors, 36 warnings), unchanged.
- **Manual or browser:** not run for these changes. They are listed as release checks in the report §16.

**Known limitations / unresolved issues:**
- No browser check yet of the upsert, the preview branch or the message text.
- The Redis two-worker run was not repeated for D-1. The filter runs in each consumer after group delivery, so it does not depend on the channel layer.
- Concurrent bookings of one slot can still both pass (R-08).

**Regression risks:**
- Recurring bookings that used to "succeed" over busy or off-duty dates are now refused.
- Users who relied on seeing other people's private blocks live no longer see them; the block list never showed them.

## 2026-12-09 — P2 final verification, security review and production readiness

**Status:** Superseded (2026-12-09, see "Final pre-production audit: Calendar/Diary fixes D-1 to D-5" above) for the decision basis and the claim "no defect found"; its test results remain valid as the report's first run. Originally: Proposed (verification and assessment only; no application code, configuration, dependency or migration changed; nothing committed, pushed or deployed; production not accessed)
**Module / feature:** Appointments → Diary (P2), its live updates, and the security work the release depends on

**Original behavior:** None changed. P2 was implemented in the working tree; drag, resize, create, cancel, bulk cancel, recurring, the truncation notice on screen, the staff picker and a two-browser live test had not been exercised in a browser.
**Problem / requirement:** the "P2 final verification, security review and production readiness" brief: verify the working tree, run browser and two-browser live tests, verify the Redis channel layer, assess security for release, reproduce the measurements, classify the limitations, check Git, and prepare the release checklist.
**Reason for the change:** release decision; the Owner chose "security first, then P2" and accepted the open S3-B to S3-G and S4 gaps as documented exceptions (2026-12-09).

**Files modified:**
- `docs/development/P2_PRODUCTION_READINESS_REPORT.md` (new): the full report (15 sections, decision)
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: status line; the R-31 paragraph corrected (S2, S3-A, S3-F and S5 to S7 are in local commit `6b13fbb`, not "not committed"); release-readiness note; proposed SEC-36
- `docs/development/P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md`: §14.3 update (the untested browser flows are now tested)
- this entry, and an update line in the "2026-12-09 — P2 … implementation" entry

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Owner decisions (2026-12-09): local runs on synthetic data; a throwaway Redis on port 6390; S3-B to S3-G and S4 (including Diary None/View writes) as documented exceptions; release order security first (the four local commits, after the count-only preflight), then P2 backend, then P2 frontend.
- Decision recorded in the report: **READY SUBJECT TO SPECIFIED RELEASE CHECKS**.

**Tests executed (2026-12-09, all local, scratch database `pms_scratch_a2`, synthetic data, dropped afterwards):**
- `REDIS_URL= ./virt/bin/python manage.py check` → no issues; `makemigrations --check --dry-run` → No changes detected.
- One app per command, `REDIS_URL= ./virt/bin/python manage.py test <app> --noinput` → appointments 169 OK, billing 95 OK, accounts 183 OK, patients 161 OK, clinical_templates 95 OK, letters 54 OK (1 expected failure), records 35 OK, common 35 OK.
- Frontend: `npx tsc -b` exit 0; `npm test` 31 of 31 pass; `npm run lint` 511 problems (HEAD 515; none new). A P2-only copy (HEAD plus the 15 P2 frontend files, without A2) type-checks, builds and lints the same.
- Browser (Brave headless over CDP, production build, separate processes per user):
  - sections A (11), B (11), C (6), D (3), E (7) and F (5 with F1b) pass, with the corrections listed in the report §3;
  - two-browser live matrix L1 to L13: 12 of 12 on the in-memory layer; the same on Redis with two workers (L12 rerun alone);
  - old frontend against the new backend: pass.
- Redis 6390: group membership, cross-worker delivery, revocation from a separate process (close 4001), expired, malformed and deactivated tokens refused.
- Measurements: `p2_bench.py` rerun (query counts as in the P2 run); browser request counts (Diary open 12, branch switch 5, switch back 0).

**Known limitations / unresolved issues:**
- Findings, none caused by P2:
  - SEC-36 (proposed, Low): a deactivated user's notifications socket stays open;
  - O-1: `/edit/` accepts a practitioner from another branch;
  - O-2: a static drag tooltip on view-only block cards;
  - O-3: the generic conflict toast.
- SEC-29 / S4 Diary None/View writes reproduced again: Finance (Diary: none) created an appointment and a block; Read-only (Diary: view) created a block. Documented exception.
- Not covered: production, production Redis, Safari, iPad, Firefox and Edge, load.

**Regression risks:** None from this entry (documentation only).

## 2026-12-09 — P2 — Diary (Calendar) performance and completeness: implementation (R-05, R-09, R-18; F-12, F-24, F-35, F-48, F-49, F-50, F-54)

**Status:** Implemented (working tree, tested locally on synthetic data; not committed, deployed or production-verified)
**Module / feature:** Appointments → Diary: appointment grid, opening an appointment, blocks, calendar notes, arrivals, daily statistics, practitioners, staff list, calendar socket, practitioner filter; appointment print list ordering

**Original behavior:**
- The Diary read one page of `/api/appointments/` (100 rows for the whole family) and filtered by branch in the browser, so an Owner's branch week showed about 32 of 95 appointments. Blocks and notes stopped at 20.
- Each appointment row cost about two SQL queries (207 to 209 per page). Arrivals cost 149 queries per 30-second poll.
- Every view or branch change refetched, with duplicate requests (2 on open, 20 in 69 during navigation); no cache, no cancellation; a count-change effect refetched again; each socket event could trigger a full refetch plus statistics.
- The staff list (`/api/users/`, with contact data) loaded on every Diary open.
- The practitioner list was cached for 5 minutes with no invalidation, so availability shading could lag a schedule change; a debug loop logged staff emails.
- A returning Practitioner's saved filter was not re-applied, so the Diary sent unfiltered requests.
- `GET /api/appointments/available_slots/` was unused and unscoped.

**Problem / requirement:** the "complete P2 calendar / Diary performance optimization" brief: implement P2b, P2a, P2c, P2d, P2e and P2f, practitioner filter persistence, removal of `available_slots`, with tests, browser verification and an honest before/after.

**Reason for the change:** completeness first (no booked or blocked time may look free), then cost. P2b went first so that complete ranges do not multiply the per-row cost.

**Files modified:**
- `backend/apps/appointments/serializers.py` — `AppointmentPageLookups` and `AppointmentListSerializer` (page-level session numbers, package flag, invoice counts); `AppointmentCalendarSerializer` (38 grid fields); `ArrivalSerializer` (15 fields); `BlockAppointmentListSerializer` (one practitioner query per page)
- `backend/apps/appointments/views.py` — `calendar` action on appointments (date-bounded, CANCELLED excluded, ordered date, start time, id, ceiling 3,000 with `truncated`); `calendar` action on notes; block `calendar_events` requires both dates; `select_related` and stable ordering for blocks and notes; slim arrivals ordered by start time and id; invoice prefetch limited to `id, appointment_id`; practitioner list uses the versioned cache key and prefetched branch accesses, debug logging removed; `available_slots` removed
- `backend/apps/appointments/practitioner_cache.py` (new) — versioned cache key, invalidated by signals
- `backend/apps/appointments/apps.py` — connects those signals
- `backend/apps/accounts/utils/schedule.py` — `schedule_from_accesses(..., accesses=None)` accepts prefetched accesses
- `backend/apps/billing/views.py` — the routed `/api/appointments-print/` uses `StableOrderingFilter` (tie-breaker only)
- `backend/apps/appointments/test_p2_calendar.py` (new) — 24 tests
- `frontend/src/features/appointments/appointment.api.ts` — calendar endpoints, abort signals
- `frontend/src/features/appointments/hooks/diaryQueries.ts` (new) — query keys, 30-second stale time, retry, cache helpers
- `frontend/src/features/appointments/hooks/useAppointments.ts`, `useBlockAppointments.ts`, `useNotes.ts`, `useDailyStats.ts`, `useCalendarData.ts` — TanStack Query
- `frontend/src/features/appointments/hooks/useCalendarSocket.ts` — reconnect without a retry limit, hidden-tab wait, stop on 4001, reconnect callback
- `frontend/src/features/appointments/Calendar.tsx` — detail fetch on open with stale-response guard, truncation notice, debounced statistics, reload on reconnect
- `frontend/src/features/appointments/Diary.tsx` — count-change refetch removed; saved practitioner filter re-applied on return
- `frontend/src/features/appointments/hooks/useClinicUsers.ts`, `components/AddEventModal.tsx`, `AddDragEventModal.tsx`, `EventViewModal.tsx` — staff list loads only when a modal is open
- `frontend/src/store/auth.store.ts` — sign-out removes the user's saved Diary filter keys and the staff-list cache
- Docs: P2 proposal (§12 decisions, §14 outcome), PERFORMANCE_AUDIT, CORE_WORKFLOW audit, PROJECT_STATUS_AND_ROADMAP, SECURITY_S3 proposal (D-11, D-12), FEATURES, ARCHITECTURE, this entry

**Frontend changes:** as above. No `placeholderData`: a branch or range switch shows a loading state, never the previous branch's rows. Cache keys include user, kind, range, branch and practitioner; the query cache is cleared at sign-out (existing `queryClient.clear()`).
**Backend changes:** as above. No permission check was removed or relaxed; the new actions reuse the existing scoped querysets and `validate_diary_branch`.
**Database / migrations:** None.
**API / data contract:**
- Added `GET /api/appointments/calendar/?start_date&end_date[&clinic_branch][&practitioner]` → `{count, limit, truncated, results}`; POST is 405.
- Added `GET /api/calendar-notes/calendar/?start_date&end_date[&clinic_branch]` → a list.
- `GET /api/block-appointments/calendar/` now returns 400 without both dates.
- `GET /api/appointments/today-arrivals/` returns 15 fields (was the full serializer).
- Removed `GET /api/appointments/available_slots/` (now 404).
- `/api/appointments/` list, detail and writes: same fields and values.

**Business rules & decisions:**
- Owner decisions: no All Branches tab (Q1); ceiling 3,000 per range with a visible notice (Q4); slim grid with full details on open (Q3); 30-second cache, refetch on focus and reconnect, arrivals poll stays 30 seconds (Q2, D-11); practitioner filter kept while signed in, for every role, cleared at sign-out (Q5, D-12); `available_slots` removed (Q7).
- Blocks stay family-wide in every branch tab (drawing rule by `visibility_type` unchanged).
- The backend stays authoritative: availability and conflicts are still checked on save.
- Cancelled appointments: the Diary already hid them in the browser; the calendar endpoint now excludes them on the server. The paginated list's existing behaviour (CANCELLED returned only when `?practitioner=` is set) is unchanged and recorded, not fixed.

**Tests executed:**
- `REDIS_URL= ./virt/bin/python manage.py check` → no issues. `makemigrations --check --dry-run` → No changes detected (both 2026-12-09, after the last backend edit).
- `REDIS_URL= ./virt/bin/python manage.py test apps.appointments --noinput` → 169 tests OK (includes the 24 new P2 tests), rerun 2026-12-09 after the last backend edit.
- `REDIS_URL= ./virt/bin/python manage.py test apps.billing --noinput` → 95 tests OK (rerun 2026-12-09, after the print-list change).
- `REDIS_URL= ./virt/bin/python manage.py test apps.accounts --noinput` → 183 tests OK (rerun 2026-12-09, after the schedule helper change).
- Earlier on 2026-12-09, during implementation, one app per command: patients 161 OK; common 35 OK; letters 54 OK (1 expected failure); clinical_templates 95 OK; records 35 OK; reports, clinics, notifications 0 tests.
- `npm run build` (frontend) → OK, with the existing chunk-size warning. `npm run lint` → 511 problems repo-wide (pre-existing); the changed files have 20 problems against 24 at HEAD, none new.
- Measurements (Measured (local), scratch `pms_scratch_a2`, synthetic data, warm median of 7): appointment list page 209 → 11 queries (169 → 100 ms); calendar endpoint branch week 8 queries, 86,557 B (was 207 queries, 152,866 B), branch month 8 queries, 376 of 376 rows, 341,865 B (was 827 queries, 605,137 B in 4 pages); arrivals 149 → 5 queries, 38,987 → 8,524 B; blocks calendar 36 → 7 queries; notes calendar 5 queries; practitioners cold 14 → 9. Full table in the P2 proposal §14.
- Browser (Brave headless over CDP, local production build against a scratch backend, synthetic users): 17 of 17 checks passed, covering one calendar request per load, no paginated list, blocks and notes from calendar endpoints, no `/api/users/` while modals are closed, no console errors, cache on revisit, detail fetch on open, live update without refetch and one debounced statistics call, focus refetch only after 30 s, socket reconnect after a backend restart with one reload, saved practitioner filter re-applied, sign-out clearing only that user's keys, and Diary load for Staff, Branch Manager and Practitioner.

**Known limitations / unresolved issues:**
- Not exercised in the browser: drag, resize, create, cancel, bulk cancel, recurring bookings, the truncation notice on screen, the event modal's user picker, a two-browser live test. **Superseded (2026-12-09):** all of these were exercised and passed in the final verification; see the entry "2026-12-09 — P2 final verification, security review and production readiness" and [the report](P2_PRODUCTION_READINESS_REPORT.md).
- Diary open is 12 to 13 requests and a branch switch 5 (targets 11 and 4); 0 duplicates.
- Arrivals payload 8,524 B, about 0.3 KB over the 8 KB target.
- The print list still costs about 309 queries per page (per-row invoice check, out of scope).
- No production measurement.
**Regression risks:** live updates (socket-injected rows and cache edits), session numbers and package flags on the grid, the practitioner filter for Practitioners and Branch Managers, availability shading after schedule changes, the arrivals panel's fields.

## 2026-12-08 — P2-0 — R-05: stable appointment ordering and pagination integrity

**Status:** Implemented (working tree, tested locally on synthetic data; not committed, deployed or production-verified). **Update (2026-12-09):** committed as `28a5aec`; deployment not confirmed.
**Module / feature:** Appointments → appointment list (`GET /api/appointments/`): Diary day, week and month; client profile history; upcoming and next appointment

**Original behavior:**
- **Default order:** the list used DRF's `OrderingFilter` without a view default, so it fell back to the model order `-date, -start_time`.
- **Custom order:** a supported `?ordering=` (`date`, `start_time`, `created_at`) replaced it, also without a unique key.
- **Effect:** appointments sharing a date and start time had no defined order between page queries, so a tied row could appear on two pages while another appeared on none. Measured 2026-12-08: 5 duplicated and 5 missing in a 1,125-row month.

**Problem / requirement:** the P2-0 brief. Owner approvals: no All Branches Diary tab, a 3,000-appointment ceiling per range (for P2a), deterministic ordering, and no silently missing or duplicated appointments. Fix the order before complete retrieval (P2a).

**Reason for the change:** page-number pagination is exact only when the order is total. The primary key decides ties that the database would otherwise decide arbitrarily. It is not a new business order.

**Files modified:**
- `backend/apps/common/ordering.py`: new. `StableOrderingFilter` (an `OrderingFilter` that appends the primary key in the direction of the first sort key, unless `id` or `pk` is already present) and `with_tiebreaker()`.
- `backend/apps/appointments/views.py`: `AppointmentViewSet.filter_backends` uses `StableOrderingFilter`; `ordering = ['-date', '-start_time']`, which is the model default, made explicit.
- `backend/apps/appointments/test_p2_0_stable_ordering.py`: new, 16 tests.
- **Docs:**
  - `P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md`: status, the P2-0 outcome, Q1 and Q4 decided;
  - `PERFORMANCE_AUDIT.md`, `PROJECT_STATUS_AND_ROADMAP.md` (status line, R-05), `FEATURES.md` (data-loading known issues);
  - `SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md`: D-10 decided.

**Frontend changes:** None.
**Backend changes:**
- **Resulting orders:** default `-date, -start_time, -id`; `?ordering=date,start_time` gives `date, start_time, id`; `?ordering=-created_at` gives `-created_at, -id`. An unsupported `?ordering=` value falls back to the default, as before.
- **Unchanged:** page size 20, maximum 100, every filter, `validate_diary_branch`, the customer scope and the serializer.
**Database / migrations:** None (`makemigrations --check --dry-run`: "No changes detected"). No index added; the extra sort key only orders the already-filtered rows.
**API / data contract:** same fields and pagination. Only the relative order of rows with equal sort values changes, and it is now fixed.

**Business rules & decisions:**
- **Owner decisions:**
  - Q1 / D-10: no All Branches Diary tab;
  - Q4: 3,000 appointments per range, for P2a.
- The tie-breaker follows the first sort key's direction. This is a technical rule, not a business rule.

**Tests executed** (from `backend/`, `REDIS_URL=` empty, `DB_NAME=pms_p20_scratch` (the test runner's own `test_` database, created and destroyed by each command), locmem email, one app per command, `virt/bin/python manage.py test <label> --noinput`):
- `apps.appointments.test_p2_0_stable_ordering` → 16 tests, OK.
  - **Data:** 216 visible appointments of customer X with 4-way ties, ids shuffled, plus customer Y.
  - **Checks:** page sizes 3 to 100; default, custom and unsupported orderings; repeated traversals identical; day, week and month ranges; branch and practitioner filters; restricted Staff (403 for another branch); customer isolation; the SQL `ORDER BY`; page size and maximum unchanged.
- **Same module with the pre-P2-0 ordering restored in memory** (scratch runner outside the repository): FAILED, 22 subtests. For example, the month at 7 per page returned 216 rows with 199 distinct ids. This confirms the tests detect the defect.
- **Named security suites:**
  - `apps.appointments.test_s2_scope_dates`: 25 OK;
  - `apps.appointments.test_s3a_diary_branch_writes`: 27 OK;
  - `apps.appointments.test_s3f_live_update_branches`: 20 OK;
  - `apps.appointments.test_r30_cross_family_writes`: 27 OK.
- **App suites:**
  - `apps.appointments`: 145 OK;
  - `apps.patients`: 161 OK;
  - `apps.accounts`: 183 OK;
  - `apps.common`: 35 OK;
  - `apps.billing`: 95 OK;
  - `apps.letters`: 54 OK (expected failures=1, pre-existing);
  - `apps.clinical_templates`: 95 OK.
- `virt/bin/python manage.py check` → "System check identified no issues (0 silenced)."
- `virt/bin/python manage.py makemigrations --check --dry-run` → "No changes detected".
- `git diff --check` → no output.
- **Not run:**
  - frontend build and lint: no frontend file changed;
  - browser run;
  - production.
- **Cleanup:** no leftover scratch or test databases.

**Known limitations / unresolved issues:**
- **Offset pagination** still reads each page at a different moment: a row created, deleted or moved between two page requests can shift later pages. P2-0 removes only the arbitrary reordering of ties.
- **The Diary still reads only the first page** (100 rows) and filters branches in the browser until P2a.
- **Not changed (out of scope):** `/api/appointments-print/` (Manage → Print appointments) has the same tie issue. So do blocks and calendar notes, which P2a covers.
- **Pre-existing, found by the tests:** with `?practitioner=`, the list includes CANCELLED rows (the exclusion only runs without a practitioner). The grid hides them. Recorded for P2a.

**Regression risks:**
- Low. Only rows with equal sort values change order, and only into a fixed order: for example, two equal-time appointments in a client's history now list by id.
- Search, filters and scope are untouched.

---

## 2026-12-08 — P2 — Diary (Calendar) performance and completeness: investigation and plan (R-05, R-09, R-18; F-12, F-35, F-48, F-49, F-50, F-54)

**Status:** Proposed (analysis only; nothing implemented or approved). **Update (2026-12-09):** implemented locally, see the entry "2026-12-09 — P2 — Diary (Calendar) performance and completeness: implementation".
**Module / feature:** Appointments → Diary: appointment list, blocks, calendar notes, arrivals, daily statistics, practitioners, staff list, calendar socket

**Original behavior:** unchanged. See the proposal's §2 for the architecture as it stands.

**Problem / requirement:** the P2 brief asked for:
- revalidation of F-48, F-49, F-12, F-50, F-35 and F-54 on the current tree;
- a full Diary architecture review;
- a measured baseline on synthetic data;
- phased batches with security preservation;
- targets;
- only the genuine owner questions.

Investigation and planning only.

**Reason for the change:** give the Owner measured facts and a safe order before any Diary performance code is written. Completeness comes first: booked or blocked time must never look free.

**Files modified:**
- `docs/development/P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md`: new; the 13-section proposal.
- `docs/development/PERFORMANCE_AUDIT.md`: an update line linking the proposal.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: the status line, and update notes under R-05 and R-09.
- `docs/development/CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`: an update note at the top of §11 P2.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- None decided.
- Open owner questions in the proposal's §12:
  - Q1 (D-10): an Owner all-branches Diary;
  - Q2 (D-11): freshness window and the arrivals poll interval, which is not changed without approval;
  - Q3: slim grid list with a detail fetch on open;
  - Q4: safety ceiling with a visible banner;
  - Q5 (D-12): keep the Practitioner filter;
  - Q6: confirm the protected workflow list;
  - Q7: remove or scope the unused `available_slots`.
- Recorded as constraints, not questions:
  - blocks stay family-wide in every branch tab by `visibility_type`;
  - a branch switch never shows the previous branch's rows;
  - arrivals and daily-statistics scope wait for S3-B;
  - the booking fallback to clinic hours is unchanged.

**New findings (Proposed):**
- **P2-0:** the appointment list's ordering (`-date, -start_time`) is not unique. Following `next` over a 1,125-row month returned 5 duplicate rows and skipped 5 (Reproduced on scratch data). A unique tie-breaker must ship before P2a.
- **F-48 detail:** `/block-appointments/calendar/?clinic_branch=` drops ALL and SELECTED blocks created at other branches (10 of 30 returned). The Diary draws those in every tab, so the fix must call it without `clinic_branch`.
- **Socket:** no reload after a reconnect, and the socket gives up after 5 retries (Code-inspected).
- **Practitioners:** the 5-minute cache is never invalidated after schedule changes, so the Diary's shading can lag by up to 5 minutes. Server validation is unaffected (Code-inspected).

**Tests executed:**
- **Scratch database** `pms_scratch_a2`, synthetic data: `REDIS_URL=` empty, `DEBUG=False`, the in-process Django test client.
- **Scripts:** `p2_measure.py` and `p2_extra.py`, in the session scratchpad, outside the repository.
- **Results:** in the proposal's §9. For example:
  - week: 209 queries for 100 of 283 rows;
  - branch month: 827 queries over 4 pages;
  - arrivals: 149 queries;
  - a payload of only the fields the grid reads: −44.6%;
  - a scratch-only serializer prototype: 207 → 19 queries per page, with identical values on 300 rows.
- **No application test suite was run:** no code changed.
- **Not run on production.** No production requests, writes or load tests.
- **Cleanup:** the scratch database was dropped afterwards.

**Known limitations / unresolved issues:**
- Browser request patterns are carried over from 2026-12-07; the Diary frontend code is unchanged since `5a3b4ec` (Code-identical), and they were not re-run.
- Production volumes and timings are unknown.

**Regression risks:** None (documentation only). The risks for implementation are in the proposal's §13.

---

## 2026-12-08 — S3-B — R-31: patient cases and branch visibility, readiness audit (SEC-28: B-2; read-only)

**Status:** Proposed (analysis only; nothing implemented or approved)
**Module / feature:** Authorization → patient cases, patient home branch, merges (branch scope inside a customer)

**Original behavior:**
- **Patients:** the list and detail use the home-branch rule.
- **Cases** (`/api/patient-cases/`): scoped to the customer only, so every non-Owner role can read and change other branches' cases (B-2).

**Problem / requirement:** the S3-B readiness brief asked for:
- a review of cases against D-1 to D-7;
- an inventory of every case path;
- an analysis of the home branch;
- a count-only production query for patients without a home branch, multi-clinic Frontdesk users and Branch Managers with extra branches;
- a test plan.

Read-only: no code, RBAC, migration or data change.

**Reason for the change:** give the Owner the facts, options and counts needed before any case-scope code is written.

**Files modified:**
- `docs/development/SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md`: new; the 9-section proposal and the count query.
- `docs/development/SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md`: header update, S3-C pointer, D-14 to D-17 row, and the production-counts note.
- `docs/development/CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`: new §14.16.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: status line and R-31 update.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- None decided.
- Proposed rule: a case is visible when its patient is visible (the existing home-branch rule). The Owner is unchanged and customer isolation stays the outer filter. View never grants edit.
- New open decisions:
  - D-14: visiting patients' cases in Diary flows;
  - D-15: patient create and transfer;
  - D-16: inactive branches;
  - D-17: cross-branch primary practitioners;
  - N-1: naming.
- D-9 has documented options. Recommended: fall back to `Patient.clinic`, which is already used by the patient `?branch=` filter, branch counts, notifications and letterheads.
- **Naming:** the brief's "S3-B" is the cases part of S3-C in the S3 proposal (where S3-B is arrivals and daily statistics). Flagged; nothing renumbered.

**New findings (Proposed; inside one customer):**
- B-2a: case create and move cross branches (Scratch-tested).
- B-2b: the case payment summary is readable across branches (Scratch-tested).
- B-14: patient create and edit accept any `home_branch` of the customer (Code-inspected).
- B-15: inactive branches are handled inconsistently between the read and write scopes (Code-inspected).

**Tests executed:**
- **Scratch database** `pms_s3b_scratch`: created, migrated, then dropped. Environment `REDIS_URL=` empty, `DB_NAME=pms_s3b_scratch`. Synthetic data only.
- **Count block on the empty database:** `bash <count block>` with the project virtualenv on `PATH` → all 29 lines printed 0, then "Done. Nothing was written."
- **Synthetic seed** (`manage.py shell < s3b_seed.py`, a scratchpad script outside the repository): the count block printed the expected value on every line. The app's own role helpers agreed on M1, M2, M3, F1, F2 and F4.
- **Probe** (`manage.py shell < s3b_probe.py`, scratchpad):
  - an `UPDATE` in the same read-only transaction mode was refused ("cannot execute UPDATE in a read-only transaction");
  - the B-2 case results are in the proposal, §1.2.
- **Cleanup:** leftover test or scratch databases afterwards: 0.
- **No application test suite was run:** no code changed.
- **Not run on production.**

**Known limitations / unresolved issues:**
- Production counts are unknown until the Owner runs the proposal's §4.3.
- The query cost of the D-14 read clause was not measured.
- Frontend Diary case flows for visiting patients were traced by code only.

**Regression risks:** None (documentation only). The risks for the later implementation are listed in the proposal, §9.1.

---

## 2026-12-08 — S3-F — R-31: Diary, occupancy and notification live updates follow branch access (SEC-28: B-11, B-13)

**Status:** Implemented (working tree, tested locally; not committed, deployed or production-verified)
**Module / feature:** Appointments → Diary live updates (`ws/calendar/`), Dashboard live occupancy (`ws/occupancy/`), Notifications → live push (`ws/notifications/`)

**Original behavior:**
- Every calendar event (appointments, blocks, calendar notes, new clients) went to one group per customer, `clinic_<main clinic id>`, and every occupancy update to `occupancy_<main clinic id>`. Every connected user of every branch received every branch's appointment details, client names and practitioner names (B-11).
- Live notification pushes (new booking, online booking, new client, daily summary) went to every active user of the customer, although their notification list shows them only their branch's (B-13).
- A socket kept its group after the user lost access or was deactivated.

**Problem / requirement:** the S3-F brief: deliver live updates only to users authorized to view the event's branch, enforced on the server. Keep access current while sockets stay open, keep database traffic low, and preserve the Owner's family access, R-30, S3-A and the RBAC configuration.
**Reason for the change:** per-branch channel groups keep a broadcast free of database queries and per-recipient checks. Membership follows the same branch rule as the Diary list, so live data never exceeds what the user can already open.

**Files modified:**
- `backend/apps/appointments/calendar_events.py`:
  - `emit_calendar_event(clinic_id, event, data, previous_clinic_id=None)` sends to `diary_branch_<clinic_id>` after commit;
  - on a move, the old branch gets only `*_DELETED` with the id;
  - `get_main_clinic_id` removed (unused).
- `backend/apps/appointments/occupancy_events.py`: `occupancy_branch_<clinic_id>` groups; the branch id is added to the channel message.
- `backend/apps/appointments/live_access.py`: new. It holds the branch set per user (`live_update_branch_ids`), the per-user control group, access-change signal receivers and `BranchScopedConsumerMixin`.
- `backend/apps/appointments/consumers.py`, `occupancy_consumer.py`: join one group per allowed branch; re-check each event's branch; reload on access changes; close on deactivation.
- `backend/apps/appointments/apps.py`: connects the access-change receivers.
- `backend/apps/appointments/views.py`, `backend/apps/patients/views.py`: every emitter passes the record's own branch (and the previous branch on block, note and appointment moves) instead of the acting user's main clinic.
- `backend/apps/notifications/services/notification_service.py`: new `notification_push_recipient_ids`; `_push_to_all_clinic_users` sends only to those users.
- `backend/apps/accounts/serializers.py` (`_clear_managed_branches`), `backend/apps/accounts/permission_events.py` (`emit_permissions_updated`): also notify the user's open sockets.
- `backend/apps/appointments/test_s3f_live_update_branches.py`: new, 20 socket tests (16 with the change, 4 added in verification).
- Docs:
  - `SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md`: status, B-11 and new B-13 rows, §7 S3-F note, §11.3 Superseded note, new §12;
  - `CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`: SEC-28 row, §11 S3 update, §14.14 note, new §14.15;
  - `PROJECT_STATUS_AND_ROADMAP.md`: status line, SEC-28 row, R-31, order of work;
  - `FEATURES.md`: Diary live updates;
  - `ARCHITECTURE.md`: Authorization row.

**Frontend changes:** None. The URLs, the `bearer` subprotocol authentication and the frames sent to the browser are unchanged. The Diary already removes a record on `*_DELETED`.
**Backend changes:** as listed above.
**Database / migrations:** None.
**API / data contract:**
- WebSocket channel-group names changed (internal).
- A move now sends `*_DELETED` `{"id", "clinic"}` to the old branch instead of the full `*_UPDATED` payload.
- A deactivated or deleted user's Diary and occupancy sockets are closed with code 4001.

**Business rules & decisions:**
- **Diary and occupancy events:** the recipients of a branch's events are the users who may open that branch's Diary (`get_diary_branch_ids(user, write=False)`), limited to their own customer. The Owner gets every clinic of their own customer, inactive branches included. View-only extra branches receive events. Edit rights decide writes only (S3-A).
- **Notification pushes** follow exactly the notification list's rule:
  - Owner: all;
  - Branch Manager: managed clinics;
  - others: home branch;
  - Practitioner: only notifications about themselves or about no practitioner.
- **Access changes reach open sockets:**
  - by signals after commit, at once;
  - otherwise within 60 seconds, by a re-check before delivery.
  - Revocation is enforced on every event.
- No access result is cached beyond one socket and 60 seconds.

**Tests executed** (from `backend/`, with `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch` and the in-memory email backend, one app per command):
- `virt/bin/python manage.py test apps.appointments.test_s3f_live_update_branches --noinput` → 16 tests OK.
  - The first run had 14 errors caused by the test file: a token helper wrote to the database from async code, and one grant test sent its event before the socket had applied the grant. The tests were fixed; one wait was added after access grants. No code change was needed.
- **The same tests on a scratch copy with the pre-S3-F code** (`DB_NAME=pms_s5_scratch_head`; routing and query tests excluded because they call the new functions):
  - `RealWriteTests`: 2 of 3 failed.
  - `OccupancyRoutingTests`: failed for every branch.
  - `NotificationPushTests`: 5 of 6 cases failed.
  The copy was deleted.
- **Verification run** (final code, `DB_NAME=pms_s3f_verify`): `apps.appointments.test_s3f_live_update_branches` → **20 tests OK**. Four verification tests were added: a role change while connected, client messages trying to join other groups, reconnecting after a revoke and after a grant, and a deactivated user reconnecting. No application code was changed for them. Query counts printed by the test: connect Owner 2, Staff, Frontdesk and Practitioner 3, Branch Manager 6; notification recipients 4.
- **Regression**, all passed, one app per command:
  - `apps.appointments` 129 (final code; includes S3-F, S3-A, R-30 and S2);
  - `apps.appointments.test_s3a_diary_branch_writes` 27;
  - `apps.appointments.test_r30_cross_family_writes` 27;
  - `apps.appointments.test_s2_scope_dates` 25;
  - `apps.patients` 161;
  - `apps.messages` 4 (final code);
  - `apps.records` 35;
  - `apps.accounts` 183;
  - `apps.clinical_templates` 95;
  - S6 notes 18;
  - S6 follow-up 24;
  - R-29 11;
  - `apps.billing` 95;
  - `apps.letters` 54 (1 expected failure, unchanged);
  - S7 27 (1 expected failure, unchanged);
  - `apps.common` 35;
  - `apps.gateway` 49.
- `apps.notifications` → 0 tests: the app has only an empty stub.
- **Timing of the regression run:** it started before two non-behavioural edits (the unused `get_main_clinic_id` removed; a docstring corrected). The S3-F file, `apps.appointments`, `apps.messages` and `check` were run again on the final code.
- **Checks:**
  - `manage.py check` → no issues;
  - `makemigrations --check --dry-run` → No changes detected;
  - leftover test or scratch databases → 0;
  - `git diff --check` → one trailing space in `FEATURES.md` (the Block Appointments known-issues line), present before S3-A and S3-F and left as is.
- **Not tested:**
  - these emitters through their own endpoints: `edit`, `start`, `complete`, `bulk_cancel`, recurring, the public links, portal confirmation and the daily-summary task (code-inspected only);
  - the Redis channel layer;
  - the browser;
  - production.
- Manual: none. Not tested in a browser.

**Known limitations / unresolved issues:**
- Communication-log updates (`communication.updated`) stay customer-wide, like their list (needs a read-rule decision).
- The Dashboard occupancy snapshot is still customer-wide (B-8). Branch users' tiles for other branches no longer update live until S3-E.
- A newly granted branch starts a moment after the change.
- Signal-less changes are caught within 60 seconds.
- Sockets are not closed when the access token expires (pre-existing).
- The notification rule and the Diary rule differ for multi-clinic Frontdesk and Branch Manager extra branches (B-12, unchanged).

**Regression risks:**
- Diary live updates for multi-clinic Frontdesk and Branch Managers with extra branches (tested on synthetic data, not in a browser), and for Practitioners at several clinics (same rule; not tested separately).
- Live updates after a branch is reassigned.
- Notification badges for users who used to receive other branches' notifications live.
- The Redis channel layer in production: same API as the in-memory one used in tests; not tested against Redis.

---

## 2026-12-08 — S3-A — R-31: Diary writes stay in branches the user may edit (SEC-28: B-6, B-9; policy D-2)

**Status:** Implemented (working tree, tested locally; not committed, deployed or production-verified)
**Module / feature:** Appointments → Diary (appointments, recurring bookings, bulk cancel, blocks, calendar notes, portal-booking status); Roles & permissions → branch scope

**Original behavior:**
- Diary creates and updates refused only a Branch Manager's view-level extra branches. Staff, Practitioners and Branch Managers of B1 could create appointments, blocks and calendar notes at B2 or the main clinic, and move their own appointment into B2 with `PATCH clinic` (B-6, B-9).
- `create_recurring` had no branch check.
- `bulk_cancel` looked up any id with no scope at all: any customer's appointments could be cancelled and their clients emailed.
- The legacy `/api/appointments/portal_bookings/<id>/update/` loaded any customer's booking.

**Problem / requirement:** the Owner approved D-2: "No user except the Owner may create or move records into a branch they are not authorized to edit." View-only branch access gives no write or booking right. Implement S3-A only.
**Reason for the change:** one rule for every Diary write path, enforced on the server, in addition to the R-30 customer boundary.

**Files modified:**
- `backend/apps/accounts/utils/rbac.py`: new `require_diary_write_branch`, `practitioner_works_in`, `patient_bookable_in` and `diary_write_reference_errors`.
- `backend/apps/appointments/views.py`:
  - `DiaryBranchScopeMixin`: `_check_diary_write_branch` uses the new rule; new `_check_diary_write_move` and `_check_diary_write_references`;
  - appointment `perform_create`, `perform_update`, `edit`, `create_recurring`, `bulk_cancel` and legacy `update_portal_booking`;
  - block create pre-check, `perform_create` and `perform_update`;
  - calendar-note `perform_create` and `perform_update`.
- `backend/apps/patients/views.py`: `PortalBookingAdminViewSet.update_status` checks the booking's branch.
- `backend/apps/appointments/test_s3a_diary_branch_writes.py`: new, 27 tests.
- `backend/apps/appointments/test_r30_cross_family_writes.py`: the in-family branch test now expects 403 for Staff at X1 booking at X2; the old 201 is marked Superseded (2026-12-08).
- Docs: `SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md` (status, B-6/B-9 rows, §7 S3-A note, §10 decisions with status, new §11), `CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md` (§7.3 B-6 row, SEC-28 row, §11 S3 update, new §14.14), `PROJECT_STATUS_AND_ROADMAP.md` (status line, SEC-28 row, R-31, order of work), `FEATURES.md` (Roles & permissions), `ARCHITECTURE.md` (Authorization row).

**Frontend changes:** None.
**Backend changes:** as listed above. Status actions and deletes are unchanged: they already load through the write-scoped queryset (404 for another branch).
**Database / migrations:** None.
**API / data contract:**
- New 403 answers: "You do not have permission to change this branch's Diary." and, for a view-only extra branch, "You have view-only access to this branch's Diary."
- New 400 field errors: `patient`, `practitioner` and `location`.
- `bulk_cancel` skips ids outside the caller's customer and editable branches.
- Legacy portal-booking update answers 404 for another customer's booking.
- No fields added or removed.

**Business rules & decisions:**
- Owner decisions recorded as approved (2026-12-08): D-1, D-2, D-3, D-4 and D-7. Only D-2 is implemented; the others wait for S3-B to S3-E.
- "May edit" = `get_diary_branch_ids(user, write=True)`: own branches (home, active assignments, managed) plus a Branch Manager's extra branches at Edit. The Owner may write anywhere in their own customer, inactive branches included, never another customer.
- On a move, both the current and the new branch must be editable.
- Related records are checked only when the request sets or changes them:
  - **client:** home branch editable, no home branch yet, or an existing appointment in an editable branch;
  - **practitioner:** works at an editable branch;
  - **location:** in an editable branch.
  Services are one catalogue per customer and are not limited by branch. Block practitioners and users keep the `blockable_practitioner_ids` rule.
- Another customer's ids are still refused by the serializer first (R-30, 400). The block pre-check no longer answers 403 for another customer's clinic, so it does not reveal that the clinic exists.
- **RBAC note:** the Diary viewsets use `IsAuthenticated` only, so the server does not check the Diary feature permission on writes. S3-A adds the branch rule and changes no RBAC configuration (SEC-29, S4).

**Tests executed** (from `backend/`, with `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch` and `EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend`, one app per command):
- `virt/bin/python manage.py test apps.appointments.test_s3a_diary_branch_writes --noinput` → 27 tests OK. (The first run had 3 failures caused by the tests: `clinic` is a required field; 12:00 PM was outside the practitioner's hours; after a move into inactive B3 the row leaves the Diary queryset. The tests were corrected; no code change was needed.)
- The same file on a scratch copy with the pre-S3-A code (HEAD plus the earlier uncommitted work; `DB_NAME=pms_s5_scratch_head`) → 27 failures in 14 of the 27 methods; the other 13 are controls that already held. The copy was deleted.
- Regression, all OK:
  - `apps.appointments.test_r30_cross_family_writes` 27;
  - `apps.appointments.test_s2_scope_dates` 25;
  - `apps.appointments` 109;
  - `apps.patients` 161;
  - `apps.clinical_templates` 95;
  - `apps.clinical_templates.test_s6_note_cross_customer` 18;
  - `apps.clinical_templates.test_s6_followup_templates_broadcast` 24;
  - `apps.clinical_templates.test_r29_archived_notes_scope` 11;
  - `apps.billing` 95;
  - `apps.letters` 54 (1 expected failure, unchanged);
  - `apps.letters.test_s7_letters_cross_customer` 27 (1 expected failure, unchanged);
  - `apps.records` 35;
  - `apps.accounts` 183;
  - `apps.common` 35;
  - `apps.gateway` 49.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → No changes detected. Leftover test or scratch databases → 0.
- Manual: none. Not tested in a browser.

**Known limitations / unresolved issues:**
- Realtime Diary and occupancy events still reach every connected user of the customer (B-11). The event types and recipients are listed in the proposal, §11.3, for S3-F. S3-A adds no broadcast path, and refused requests emit nothing.
- `available_slots` and `check_recurring_availability` load any practitioner id (free times only; Code-inspected).
- A portal booking with no branch and no practitioner falls back to the main clinic, so only its editors (the Owner, the main clinic's Branch Manager) can confirm it.
- The Owner can move a row into an inactive branch, where it leaves the Diary (unchanged).
- B-2 to B-5, B-8, B-10 and B-12 are still open.

**Regression risks:**
- multi-clinic Frontdesk (tested: each assigned branch works) and practitioners at several clinics (the rule uses their active assignments; not tested separately);
- Branch Managers with extra branches (tested at View and Edit);
- rebooking a client from another branch (allowed only after an appointment in the user's branch);
- older appointments whose client is from another branch (unchanged references are not re-checked);
- online bookings with no branch;
- screens showing the new 403 and 400 messages (not checked in a browser).

---

## 2026-12-08 — S3 branch-level access control: audit and implementation proposal (SEC-28, read-only)

**Status:** Proposed (analysis only; nothing implemented or approved)
**Module / feature:** Authorization → branch scope inside a customer (patients, cases, billing, letters, documents, Diary, arrivals, statistics, Dashboard, reports, realtime events)

**Original behavior:** branch restrictions are applied by the patient list and detail, template clinical notes, the Diary lists, edits and detail, and the booking lookup. They are not applied by cases, billing, letters, case documents, arrivals, daily statistics, the Dashboard, reports, Diary creates and moves, or realtime events (SEC-28).
**Problem / requirement:** the S3 investigation brief: trace every area, write a role × branch matrix, answer the seven policy questions, and plan independently testable batches. No code changes.
**Reason for the change:** give the Owner one document to approve the branch-access policy before any S3 code is written.

**Files modified:**
- `docs/development/SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md`: new; the full proposal.
- `docs/development/CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`: §7.3 row B-9 to B-12; §11 S3 update with a Superseded mark on the invoice default.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: the SEC-28 row and R-31 point to the proposal; Superseded mark on the invoice default.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- None decided. Decisions D-1 to D-13, each with a recommended default, are listed in the proposal, §10.
- **Main finding:** invoices, letters and case documents store `clinic` = the writer's clinic, which is the main clinic for every user. Branch scope must therefore be anchored on the patient's home branch, not on those records' `clinic`.

**New findings (Proposed; all inside one customer; no cross-customer effect):**
- B-9: a branch user can move an appointment they may edit into a branch they cannot open.
- B-10: letter and case-document lists show the whole customer's records, while the patient timeline hides letters and documents from branch users.
- B-11: realtime Diary and occupancy events go to the whole customer (Code-inspected).
- B-12: helper and data inconsistencies.

**Tests executed:**
- Probe on a scratch copy of `backend/` (deleted afterwards), test database `pms_s3_scratch`, synthetic data, real JWTs:
  `REDIS_URL= DB_NAME=pms_s3_scratch virt/bin/python manage.py test apps.appointments.test_s3_probe --noinput` → 1 test OK. Its recorded responses are summarised in the proposal, §3.1 and §4.
- Leftover test or scratch databases afterwards: 0.
- No application tests were run or needed (no code changed).

**Known limitations / unresolved issues:**
- Production counts (patients without a home branch; multi-clinic users; extra Diary branches) are not known.
- Portal-booking accept and recurring bookings were traced by code only.
- Realtime findings are Code-inspected.

---

## 2026-12-08 — S2 — R-30: Diary statistics scope, Diary date validation, practitioner schedules and reminders (SEC-30, SEC-31, SEC-32)

**Status:** Implemented (working tree, tested locally on synthetic data; not committed, deployed or production-verified)
**Module / feature:** Diary → footer statistics and date ranges; Appointments → practitioner schedules and reminder records (API)

**Original behavior:**
- `GET /api/appointments/daily_stats/?clinic_branch=<id>` computed occupancy for any clinic id and any date range. Owner Y got customer X's practitioner ids, minutes and client counts (SEC-30).
- A malformed or impossible date on the appointment, portal-booking, block or calendar-note list reached the ORM and answered 500 (SEC-31).
- `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` returned every customer's rows to any Owner (SEC-32).

**Problem / requirement:** S2 of the R-30 roadmap ([audit §11 S2](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md), [§14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)).
**Reason for the change:** close the cross-customer reads and the 500, with the same customer boundary (`user_customer_clinics`) S1, S5, S6 and S7 use, and without touching branch rules (S3) or feature permissions (S4).

**Files modified:**
- `backend/apps/appointments/views.py` — `query_date_range` / `_query_date` date parser; `daily_stats` range limit and customer check; the four list endpoints use the parser; the two viewsets are limited to the caller's customer.
- `backend/apps/appointments/filters.py` — `PractitionerScheduleFilter`, `AppointmentReminderFilter` with customer-scoped id choices.
- `backend/apps/appointments/test_s2_scope_dates.py` — new, 25 tests.
- Docs: `CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md` (§14.13; updates and Superseded marks in §1, §7, §10, §11 S2, §14.7), `PROJECT_STATUS_AND_ROADMAP.md`, `FEATURES.md` (Roles known issues), `ARCHITECTURE.md` (Authorization row).

**Frontend changes:** None.
**Backend changes:** see Files modified.
**Database / migrations:** None.
**API / data contract:**
- `daily_stats`: 404 `{"error": "Clinic branch not found."}` for a branch outside the caller's customer or unknown; 400 for a reversed range or a range over 62 days. Successful responses unchanged.
- `/api/appointments/`, `/api/appointments/portal_bookings/`, `/api/block-appointments/`, `/api/calendar-notes/`: 400 `{"<parameter>": ["Enter a valid date in YYYY-MM-DD format."]}` for a bad date, 400 on `end_date` for a reversed range. Valid ranges unchanged.
- `/api/practitioner-schedules/`, `/api/appointment-reminders/`: fewer rows for Owners (own customer only) and for rows that link two customers; foreign detail ids 404; the `practitioner`, `location` and `appointment` filters answer a foreign id with 400, like an unknown id.

**Business rules & decisions:**
- Customer boundary = main clinic plus every branch, inactive included, so an Owner keeps reading deactivated branches' statistics, schedules and reminders.
- Foreign and unknown ids get identical answers on every changed endpoint.
- 62-day cap on `daily_stats`: the Diary month grid needs at most 42 days.
- Not done on purpose: the `validate_diary_branch` restriction on `daily_stats` that the §11 plan proposed (B-5). It is a branch rule inside one customer and belongs to SEC-28 / S3; the plan line is marked Superseded.
- Non-Owners keep their own-clinic rule on schedules and reminders.

**Tests executed** (from `backend/`, `REDIS_URL=` empty, `DB_NAME=pms_s5_scratch`, locmem email, one app per command, `virt/bin/python manage.py test <label> --noinput`):
- `apps.appointments.test_s2_scope_dates` → 25 tests OK.
- Same file against HEAD's `views.py` and `filters.py` (scratch copy, `DB_NAME=pms_s5_scratch_head`) → FAILED, 20 of 25 tests (126 sub-checks); 84 of them were 500 responses for bad dates. Copy deleted.
- `apps.appointments` → 82 OK. `apps.patients` → 161 OK. `apps.clinical_templates` → 95 OK; `…test_s6_note_cross_customer` → 18 OK; `…test_s6_followup_templates_broadcast` → 24 OK; `…test_r29_archived_notes_scope` → 11 OK. `apps.billing` → 95 OK. `apps.letters` → 54 OK (1 expected failure, pre-existing replicate 500); `…test_s7_letters_cross_customer` → 27 OK (1 expected failure). `apps.records` → 35 OK. `apps.accounts` → 183 OK. `apps.common` → 35 OK. `apps.gateway` → 49 OK.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → "No changes detected", exit 0 (scratch-database history warning only).
- No test or scratch database left.
- Manual: none (no browser run).

**Known limitations / unresolved issues:**
- B-5 (branch rule on `daily_stats`) open until S3; feature permissions open until S4.
- A reversed range now answers 400 where it returned an empty list.
- Production verification not done: deploy, then repeat C-R1 and Q-1 with an owner-approved test customer and check the Diary footers per role ([audit §14.13](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#1413-s2-outcome-2026-12-08)).

---

## 2026-12-08 — S7 — R-30: letters cross-customer protection (SEC-34)

**Status:** Implemented in the working tree, tested locally. Not committed, deployed or production-verified.
**Module / feature:** Letters → letters, generate, Send via Email, replicate; letter templates

**Original behavior:** reproduced 2026-12-08, audit §14.4.
- `LetterSerializer` accepted any patient, case, appointment, practitioner or template id. Owner Y could re-point a letter at customer X's records (LET-1), and Send via Email then went to X's patient (LET-2).
- `generate` refused X's patient (LET-4), but stored the raw `patient_case_id` on the synced case document, so it could link to X's case (LET-3).
- `LetterTemplateSerializer` accepted any branch or parent template.

**Problem / requirement:** S7 / SEC-34 (High). No letter create, edit, generation or email may reach another customer.
**Reason for the change:**
- Reuse the R-30 customer scope (`limit_related_fields`, `user_customer_clinics` and the `customer_*` helpers) as in S1, S5 and S6, so a foreign id fails validation before anything happens.
- Actions on a stored letter (email, replicate) re-check its references, because rows written before S7 may already point outside the customer.

**Files modified:**
- `backend/apps/common/clinic_scope.py`: new `customer_letter_templates`, `foreign_letter_references`.
- `backend/apps/letters/serializers.py`: `LETTER_WRITE_SCOPES` and `LETTER_TEMPLATE_WRITE_SCOPES`; `__init__` on both serializers; `LetterSerializer.validate` (case and appointment must be the letter's patient's).
- `backend/apps/letters/views.py`:
  - `generate`: case and appointment checked against the patient, malformed ids refused; letter, PDF and case document written in one transaction; the case document stores the checked case. New `_create_generated_letter` and `_first_or_none`.
  - `send_email` and `replicate`: refuse a letter with outside references. The email thread starts on commit.
- New `backend/apps/letters/test_s7_letters_cross_customer.py`: 27 tests (1 expected failure, a pre-existing bug).
- Docs: audit §14.12 (new) plus Superseded notes in §14 header, §14.6 and §14.8; PROJECT_STATUS (SEC-34 row, Next, R-30, S7 batch, deployment blockers, row 2a); FEATURES (Roles known issues, letters); ARCHITECTURE (Authorization row).

**Frontend changes:** None
**Backend changes:** As listed above.
**Database / migrations:** None
**API / data contract:**
- Letter and letter-template writes answer 400 on a foreign reference field. Letters also answer 400 on a case or appointment of another client.
- `generate` answers 400 `{'patient_case_id': …}` or `{'appointment_id': …}` for a case or appointment that is not the client's; before, it was silently dropped from the letter.
- `send_email` and `replicate` answer 400 `{'detail': …}` for a letter that points outside the caller's customer.

**Business rules & decisions:**
- Every letter reference stays within the caller's customer (inactive branches included).
- A letter's case and appointment are its own client's.
- A letter that points outside the customer is never emailed or copied, whatever the recipients.
- Unchanged:
  - Practitioners see only their own letters.
  - `generate` and `preview` find clients of active branches only.
  - The case document's clinic is the writer's clinic.

**Tests executed:** from `backend/`, with `REDIS_URL=`, `DB_NAME=pms_s5_scratch` and the locmem email backend.
- `virt/bin/python manage.py test apps.letters.test_s7_letters_cross_customer --noinput` → 27 tests, OK (expected failures=1).
- **Same file with HEAD's `letters/views.py` and `serializers.py`** (scratch copy): 12 of 27 tests fail. They are every exploit, refusal and rollback test; access tests and LET-4 pass on both.
- **Suites, one per command** (`virt/bin/python manage.py test <label> --noinput`):
  - `apps.letters` 54 OK (expected failures=1);
  - `apps.appointments` 57 OK; `apps.patients` 161 OK; `apps.billing` 95 OK;
  - `apps.clinical_templates` 95 OK; `apps.clinical_templates.test_s6_note_cross_customer` 18 OK; `apps.clinical_templates.test_r29_archived_notes_scope` 11 OK;
  - `apps.records` 35 OK; `apps.accounts` 183 OK; `apps.common` 35 OK; `apps.gateway` 49 OK.
- `virt/bin/python manage.py check` → no issues.
- `virt/bin/python manage.py makemigrations --check --dry-run` → "No changes detected", exit 0.
- No leftover test or scratch databases.
- Manual: None.

**Known limitations / unresolved issues:**
- **Pre-existing, not fixed: Replicate always answers 500.** `signature_data = None` on a NOT NULL column. It is marked `expectedFailure` in `test_replicate_own_letter`.
- **Pre-existing, not fixed: the PDF is never regenerated** after an edit or replicate (`LetterGeneratorService(letter)` raises `TypeError`, caught).
- **Rows written before S7** that point at another customer stay visible in the writer's letter list, in the other customer's patient timeline and in case documents. The §14.1 L1 to L3 counts find them.
- The PDF file is written to storage inside the `generate` transaction. A later failure rolls back the rows but cannot delete an already stored file.
- Production verification not done.

**Regression risks:**
- `generate` now refuses a case or appointment of another client (before: silently dropped). The frontend sends the client's own case and the page's appointment.
- A pre-S7 letter with outside references can no longer be emailed or copied.

## 2026-12-08 — Invoice payment status recalculation (status kept PAID with nothing paid)

**Status:** Implemented in the working tree, tested locally. Not committed, deployed or production-verified.
**Module / feature:** Billing → invoices, payments

**Original behavior:** when payments were deleted, reduced to 0 or moved to another invoice, the paid amount and balance were recalculated, but the invoice stayed PAID or PARTIALLY_PAID with nothing paid. `Invoice.save()` only moves an invoice to PAID or PARTIALLY_PAID; it never moves one back.
**Problem / requirement:** the status must follow the recalculated paid amount, using the existing status rules (S5 follow-up request, 2026-12-08).
**Reason for the change:**
- The existing unpaid status is DRAFT: the model default, what both creation paths set, and the frontend's own preview rule.
- The fix sits in `recalculate_amount_paid`, the path where the paid amount comes from payment rows, not in `save()`. The patient invoices page marks invoices paid with `PATCH status=PAID` and no payment row; a `save()`-wide rule would have reset those to DRAFT.

**Files modified:**
- `backend/apps/billing/models.py`: `Invoice.recalculate_amount_paid` returns a PAID or PARTIALLY_PAID invoice with a positive total to DRAFT when its paid amount drops from above 0 to 0.
- New `backend/apps/billing/test_s5_followup_payment_status.py`: 21 tests.
- Docs: audit §14.11 (new) and §14.9 (marked Superseded); PROJECT_STATUS (Next, SEC-33 row); FEATURES (Roles known issues, invoice status).

**Frontend changes:** None
**Backend changes:** the one model method above.
**Database / migrations:** None
**API / data contract:** None (same fields; the `status` value is now consistent after payment changes).

**Business rules & decisions:**
- Paid at least the total → PAID; paid less → PARTIALLY_PAID (unchanged).
- Nothing left paid after payments are removed or moved, with something owed → DRAFT (new).
- Not changed automatically: CANCELLED, OVERDUE, zero-total invoices, and an invoice marked paid by hand with no payment row.
- **To confirm with the owner:** an invoice set to PENDING by hand before payment returns to DRAFT, not PENDING, because the earlier status is not stored.

**Tests executed:** from `backend/`, with `REDIS_URL=`, `DB_NAME=pms_s5_scratch` and the locmem email backend.
- `virt/bin/python manage.py test apps.billing.test_s5_followup_payment_status --noinput` → 21 tests, OK.
- **Same file with HEAD's `billing/models.py`** (scratch copy): FAILED (failures=7), exactly the drop-to-zero cases.
- **Suites, one per command** (`virt/bin/python manage.py test <label> --noinput`):
  - `apps.billing` 95 OK;
  - `apps.billing.test_s5_billing_cross_customer` 35 OK;
  - `apps.billing.test_s5_followup_recalculation` 12 OK;
  - `apps.patients` 161 OK;
  - `apps.appointments` 57 OK;
  - `apps.reports` 0 tests.
- `virt/bin/python manage.py check` → no issues.
- `virt/bin/python manage.py makemigrations --check --dry-run` → "No changes detected", exit 0.
- No leftover test or scratch databases.
- Manual: None.

**Known limitations / unresolved issues:** all pre-existing and unchanged.
- `mark-paid` sets the paid amount without a payment row, so a later payment change recalculates over it.
- A fully paid OVERDUE invoice stays OVERDUE.
- The `inline_items` 500 on invoice create.

**Regression risks:**
- Reports count DRAFT as not yet invoiced. An invoice whose payments are all removed now leaves the outstanding and revenue reports, and reappears under uninvoiced bookings, as a new unpaid invoice does.
- Anything that relied on a PAID status surviving payment deletion.

## 2026-12-08 — Note-template edit fix (pre-existing 500 on every template PATCH)

**Status:** Implemented in the working tree, tested locally. Not committed, deployed or production-verified.
**Module / feature:** Clinical templates → note templates (edit)

**Original behavior:** reproduced on `9a1afa0` and on the working tree before this fix.
- Every template `PATCH` answered 500 (`KeyError: 'is_system_template'`). The app's template edit uses `PATCH` (`frontend/src/features/clinical-template/clinical-templates.api.ts:36`).
- A full `PUT` worked.
- A duplicate name (same clinic, same version) on create or `PUT` answered 500 (`IntegrityError` from the database) instead of 400.

**Problem / requirement:** fix the template-edit 500 found in the S5/S6 final hardening, keeping the uniqueness rules and all access rules.
**Reason for the change:**
- DRF 3.16.1 builds validators from the model's `UniqueConstraint`s, `(clinic, name, version)` and `(name, version)` where `is_system_template=True`.
- `clinic`, `version` and `is_system_template` are read-only, so DRF feeds the validators model defaults (`None`, `1`, `False`). On a partial update it feeds nothing, so the condition field was missing: `KeyError`.
- `clinic=None` made the per-clinic check skip itself.
- Supplying the row's real values keeps both validators and the rules, with no migration and no change to what is saved.

**Files modified:**
- `backend/apps/clinical_templates/serializers.py`: `ClinicalTemplateSerializer.run_validators` and `_stored_identity()` (instance values on update; the caller's clinic, version 1 and not a system template on create).
- `backend/apps/clinical_templates/test_s6_followup_templates_broadcast.py`: the `expectedFailure` marker removed from `test_owner_updates_own_template`; new `TemplateEditTests` (9 tests).
- Docs: audit §14.10 (new) and §14.9 (marked Superseded and corrected); PROJECT_STATUS (Next, SEC-35 row); FEATURES (Roles known issues).

**Frontend changes:** None
**Backend changes:** serializer validation only.
**Database / migrations:** None
**API / data contract:**
- Template `PATCH` now answers 200.
- A duplicate name answers 400 with DRF's message "The fields clinic, name, version must make a unique set." (`non_field_errors`) instead of a 500.

**Business rules & decisions:** unchanged and now enforced before saving:
- A clinic cannot have two templates with the same name and version.
- System templates are unique by name and version among themselves.
- Clinic templates may share a system template's name, and other customers may use the same name.
- Edit rights are unchanged: any role of the template's clinic may edit; only the Owner may delete, archive or create a version; system templates are read-only.

**Tests executed:** from `backend/`, with `REDIS_URL=`, `DB_NAME=pms_s5_scratch` and the locmem email backend.
- **Baseline probe** (scratch copy of the working tree before the fix): `PATCH` 500 (`KeyError`), `PUT` 200, create with a duplicate name 500 (`IntegrityError`).
- `virt/bin/python manage.py test apps.clinical_templates.test_s6_followup_templates_broadcast --noinput` → 24 tests, OK.
- **Same file without the fix** (scratch copy): FAILED (failures=1, errors=17); 10 of 24 tests affected.
- `virt/bin/python manage.py test apps.clinical_templates --noinput` → 95 tests, OK.
- `... test apps.clinical_templates.test_r29_archived_notes_scope --noinput` → 11 tests, OK.
- `... test apps.clinical_templates.test_s6_note_cross_customer --noinput` → 18 tests, OK.
- `virt/bin/python manage.py check` → no issues.
- `virt/bin/python manage.py makemigrations --check --dry-run` → "No changes detected", exit 0.
- No leftover test or scratch databases.
- Manual: None (the app was not run in a browser).

**Known limitations / unresolved issues:**
- The duplicate-name message names `clinic` and `version`, which users cannot edit. Rewording it as a `name` error is a possible small follow-up.
- Still open from earlier entries: `inline_items` 500 on invoice create; an invoice keeps PAID or PARTIALLY_PAID when its paid amount drops to 0. **Superseded (2026-12-08):** the invoice status is fixed in the "Invoice payment status recalculation" entry above; `inline_items` is still open.

**Regression risks:**
- Any client that relied on creating a duplicate template name now gets a 400 instead of a 500. It was never saved before either.
- A DRF upgrade that changes `run_validators` or the constraint validators: re-run this test file.

## 2026-12-08 — S5/S6 final hardening: template references, broadcast after commit, invoice recalculation on moves

**Status:** Implemented in the working tree, tested locally. Not committed, deployed or production-verified. Part D (`inline_items`) is analysis only: **Pending** a separate fix.
**Module / feature:** Clinical templates → note templates; Appointments → live occupancy; Billing → payments and line items

**Original behavior:**
- **Note templates.** `clinic_branch` and `parent_template` accepted any id, including another customer's branch or private template and the shared system templates. A template could also be its own parent or form a version cycle.
- **Occupancy broadcast.** It was sent from the appointment save signal inside the note transaction, so it went out even if that transaction later rolled back.
- **Moving a payment or line item** to another invoice recalculated only the destination. The original invoice kept the old paid amount or total.
- **Line items created** through `/api/invoice-items/` did not update the invoice total.

**Problem / requirement:** S5/S6 hardening request A to D (2026-12-08). The S5/S6 entry below listed these as known limitations.
**Reason for the change:**
- Reuse the R-30 customer scope (`limit_related_fields`), so a foreign id fails field validation before anything is written.
- `transaction.on_commit` is the standard way to tie a side effect to a successful commit.
- Capture the original invoice id before the save, so both invoices are recalculated in one transaction.

**Files modified:**
- `backend/apps/common/clinic_scope.py`: new `customer_private_clinical_templates(user)`.
- `backend/apps/clinical_templates/serializers.py`: `TEMPLATE_WRITE_SCOPES`; `ClinicalTemplateSerializer.__init__` (scopes `clinic_branch` and `parent_template`); `validate_parent_template` (no self-parent, no cycles).
- `backend/apps/appointments/signals.py`: the occupancy push is queued with `transaction.on_commit`.
- `backend/apps/billing/views.py`:
  - `InvoiceItemViewSet`: update recalculates the original and the new invoice; create and delete are atomic and update totals.
  - `PaymentViewSet`: update recalculates the invoice the payment left; delete and its version snapshot are atomic.
- New `backend/apps/clinical_templates/test_s6_followup_templates_broadcast.py`: 15 tests (1 marked expected failure; see limitations).
- New `backend/apps/billing/test_s5_followup_recalculation.py`: 12 tests.
- Docs: audit §14.8 (closed items marked Superseded) and new §14.9; PROJECT_STATUS (SEC-33, SEC-35, R-30, Next, row 2a); FEATURES (Roles known issues); ARCHITECTURE (Authorization row).

**Frontend changes:** None
**Backend changes:** As listed above.
**Database / migrations:** None
**API / data contract:**
- Template create and update answer 400 on `clinic_branch` or `parent_template` for an id outside the caller's customer, a system template as parent, self-parenting or a cycle.
- `POST /api/invoice-items/` now updates the invoice totals.

**Business rules & decisions:**
- A template's parent must be one of the customer's own templates. System templates are shared read-only and are never a parent.
- Inactive branches of the customer remain valid template branches.
- Live occupancy updates are sent only for committed saves.
- Billing moves stay within the caller's customer (S5). Both invoices are always recalculated together.

**Tests executed:** from `backend/`, with `REDIS_URL=`, `DB_NAME=pms_s5_scratch` and the locmem email backend.
- **New test files:**
  - `virt/bin/python manage.py test apps.clinical_templates.test_s6_followup_templates_broadcast --noinput` → 15 tests, OK (expected failures=1).
  - `virt/bin/python manage.py test apps.billing.test_s5_followup_recalculation --noinput` → 12 tests, OK.
- **Without this follow-up** (scratch copy of the working tree with these changes undone):
  - template and broadcast file: FAILED (failures=9, errors=11);
  - recalculation file: FAILED (failures=8).
- **Suites, one app per command** (`virt/bin/python manage.py test apps.<app> --noinput`):
  - billing 74 OK;
  - clinical_templates 86 OK (expected failures=1);
  - appointments 57 OK; patients 161 OK; records 35 OK; letters 27 OK;
  - accounts 183 OK; common 35 OK; gateway 49 OK.
- `virt/bin/python manage.py check` → no issues.
- `virt/bin/python manage.py makemigrations --check --dry-run` → "No changes detected", exit 0. It also warned that the scratch database does not exist for the history check.
- No leftover test or scratch databases (`psql -lqt`).
- **D, `inline_items` reproduction** (read-only, scratch copy, test database): POST with `inline_items` → 500 `TypeError: Invoice() got unexpected keyword arguments: 'inline_items'`; without → 201; invalid items → 400; PATCH with items → 200, ignored.
- **Template edit 500 reproduction** on a HEAD `9a1afa0` export → `KeyError: 'is_system_template'` during validation.
- Manual: None.

**Known limitations / unresolved issues:**
- **`inline_items`, pre-existing, not fixed (as instructed).** `POST /api/invoices/` with `inline_items` answers 500. Root cause and recommended fix: audit §14.9 D. No frontend or Android code sends it.
- **Template edit, pre-existing, found here, not fixed.** Every note-template update answers 500: DRF 3.16.1 builds a validator from the conditional `unique_system_template_version` constraint and reads the read-only `is_system_template`. The app's template edit is affected. `test_owner_updates_own_template` is marked `expectedFailure` until a separate fix. Refused references still answer 400, because field errors stop validation first. **Superseded (2026-12-08):** fixed in the "Note-template edit fix" entry above. That entry also corrects this one: only `PATCH` failed, and a full `PUT` worked.
- **Invoice status.** An invoice whose paid amount drops to 0 keeps its PAID or PARTIALLY_PAID status (pre-existing; the balance is correct). **Superseded (2026-12-08):** fixed in the "Invoice payment status recalculation" entry above.

**Regression risks:**
- Code that relied on the occupancy push happening inside an open transaction. It now waits for commit; in autocommit nothing changes.
- Clients that create template parents across customers or from system templates are now refused. The frontend sends no `parent_template`.

## 2026-12-08 — S5 + S6 — R-30: billing and template clinical notes cross-customer protection (SEC-33, SEC-35)

**Status:** Implemented in the working tree, tested locally. Not committed, deployed or production-verified.
**Module / feature:** Billing (invoices, invoice from appointment, payments, line items, ageing debt, outstanding balances); Clinical templates → notes

**Original behavior:** reproduced on scratch data in the pre-release review (entry below; audit §14.4).
- **Billing:** a signed-in user could create, move or re-point invoices, payments, line items and debt entries using another customer's patient, appointment, clinic or invoice. An invoice edit could overwrite another customer's patient's account notes, and `patient-outstanding` read another customer's invoices.
- **Template notes:** a note could be written on another customer's appointment. It landed in their records and completed their appointment. `validate()` also saved a case onto the appointment before the checks finished.

**Problem / requirement:** approved batches S5 (SEC-33) and S6 (SEC-35):
- refuse every cross-customer id on create and update;
- leave no partial records;
- send no notification on refusal;
- keep Owner, role and branch behaviour unchanged.

**Reason for the change:**
- Same root cause and the same fix as S1: writable related fields were not limited to the caller's customer. The S1 helpers were reused, not a second implementation.
- Validation-time writes and multi-row writes without a transaction could leave partial changes.

**Files modified:**
- `backend/apps/common/clinic_scope.py`: new helpers `customer_appointments`, `customer_invoices`, `customer_invoice_batches`, `customer_clinical_templates`, `clinic_customer_clinics`. The R-27 and R-30 functions are unchanged.
- `backend/apps/billing/serializers.py`:
  - scoped related fields on `InvoiceSerializer`, `InvoiceCreateSerializer`, `PaymentSerializer`, `InvoiceItemSerializer`, `AgeingDebtEntrySerializer` and `AgeingDebtEntryCreateSerializer`;
  - the appointment and case must belong to the patient;
  - the "already has invoice" message names only the caller's own invoice;
  - outstanding-balance fields limited to the invoice's customer.
- `backend/apps/billing/views.py`:
  - `create-from-appointment` passes the request to its serializer and counts only the caller's own existing invoices;
  - `patient-outstanding` is scoped (404 for another customer's patient or a malformed id);
  - `create-version` resolves the invoice through the scoped queryset (sweep finding: it took any id);
  - invoice create and update, payment create and line-item update are atomic;
  - the print context's next appointment and previous balances are limited to the invoice's customer.
- `backend/apps/clinical_templates/serializers.py`:
  - `ClinicalNoteSerializer` scopes `patient`, `practitioner`, `appointment`, `clinic`, `patient_case` and `template`;
  - patient/appointment and case/patient consistency;
  - `validate()` no longer writes; the appointment's case link is applied in `create()` / `update()` inside one transaction with the note, its version and its audit line.
- New: `backend/apps/billing/test_s5_billing_cross_customer.py` (35 tests), `backend/apps/clinical_templates/test_s6_note_cross_customer.py` (18 tests).
- Docs: the audit (§14.8, plus updates in the header, §14.6 and §14.7), PROJECT_STATUS, FEATURES, ARCHITECTURE.

**Frontend changes:** None
**Backend changes:** see Files modified.
**Database / migrations:** None (`makemigrations --check --dry-run`: no changes).
**API / data contract:**
- **Refusals:** another customer's id in these write fields now answers 400 "Invalid pk … object does not exist" (as an unknown id).
- **Patient/appointment mismatch:** an appointment or case of a different patient answers 400 on invoices and notes. This applies only when the request sends one of those fields.
- **`GET /api/invoices/patient-outstanding/`:** answers 404 for another customer's patient or a malformed id. Before: 200 with the other customer's invoices, or a 500 for a malformed id.
- **`POST /api/invoices/<id>/create-version/`:** another customer's invoice answers 404.

No field was added, removed or renamed.

**Business rules & decisions:**
- **Customer boundary:** the same as S1, `user_customer_clinics` (the main clinic and every branch, inactive ones included). Owners keep their whole family.
- **Unchanged:** branch rules (S3), feature permissions (S4) and RBAC.
- **Templates:** a note may use the customer's own templates or the shared system templates.
- **Older rows:** consistency checks run only when the request sends the related field, so ordinary edits of older rows keep working.
- **Remaining broadcast window:** the occupancy socket broadcast from the note's save signal is still sent inside the transaction. A refused request never reaches it, but a later database failure would roll back the rows and not the broadcast. **Superseded (2026-12-08):** sent after commit since the S5/S6 final hardening entry above.

**Tests executed** (backend, one app per command; environment `REDIS_URL=` (empty), `DB_NAME=pms_s5_scratch` (test database `test_pms_s5_scratch`), `EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend`; synthetic data only):
- `virt/bin/python manage.py test apps.billing.test_s5_billing_cross_customer --noinput` → Ran 35 tests, OK.
- `virt/bin/python manage.py test apps.clinical_templates.test_s6_note_cross_customer --noinput` → Ran 18 tests, OK.
- **The same two files on an unmodified export of `HEAD` (`9a1afa0`, with S1)** (`git archive HEAD backend`, separate test database `test_pms_s5_scratch_head`, copy deleted afterwards):
  - billing: 27 of 35 tests failed (89 failing checks, 1 error: the malformed-id 500);
  - notes: 10 of 18 tests failed (33 failing checks);
  - the 16 allowed-behaviour tests passed on both.
- Regression, same environment, one app per command (`virt/bin/python manage.py test apps.<app> --noinput`):
  - `apps.billing` → Ran 62 tests, OK (S5's 35 included);
  - `apps.clinical_templates` → Ran 71 tests, OK (S6's 18 and R-29's tests included);
  - `apps.appointments` → Ran 57 tests, OK (R-30 Diary);
  - `apps.patients` → Ran 161 tests, OK (R-30 clients);
  - `apps.records` → Ran 35 tests, OK (R-27);
  - `apps.letters` → Ran 27 tests, OK;
  - `apps.accounts` → Ran 183 tests, OK;
  - `apps.common` → Ran 35 tests, OK;
  - `apps.gateway` → Ran 49 tests, OK;
  - `apps.reports` and `apps.clinics` → Ran 0 tests (none exist).
- `virt/bin/python manage.py check` → "System check identified no issues (0 silenced)."
- `virt/bin/python manage.py makemigrations --check --dry-run` → exit 0, "No changes detected".
- No scratch or test database was left (`pg_database` checked).
- The pre-release scratch harness (audit §14.4) was re-run on the working tree: every INV, PAY, ITEM, DEBT and NOTE check holds; LET-1 to LET-3 still reproduce (S7, not in scope); the preflight was 0 on the clean seed; the scratch database was destroyed.
- Frontend: not run (no frontend file changed).

**Known limitations / unresolved issues:**
- SEC-34 (letters) is open (S7).
- S2 to S4 are not started.
- `ClinicalTemplateSerializer`'s writable `clinic_branch` and `parent_template` are unscoped (noticed, not tested). **Superseded (2026-12-08):** scoped in the S5/S6 final hardening entry above.
- Payment and line-item updates recalculate only the invoice the row ends up on (unchanged). **Superseded (2026-12-08):** both invoices are recalculated since the S5/S6 final hardening entry above.
- **Pre-existing, found while testing:** `POST /api/invoices/` with `inline_items` fails with a 500. Not fixed.
- **Production:** nothing verified. The §14.1 check has not been run.

**Regression risks:**
- invoice creation from the Diary and the patient page, payments, invoice edits and versions, ageing debt;
- note create and edit, "assign to case", and the appointment completing after a note;
- any API client that sends another customer's or a mismatched id (now 400);
- existing cross-customer rows (§14.1 I1 to I8, CN1) fail an edit that re-sends the foreign reference.

---

## 2026-12-08 — R-30 pre-release security review (read-only): production check, billing, letters, case documents, template notes

**Status:** Proposed (read-only review; no fix implemented)
**Module / feature:** Security → tenant isolation (Billing, Letters, Records → case documents, Clinical templates → notes)

**Original behavior:** S1 (entry below; committed locally by the owner as `9a1afa0`, not pushed) limits Diary, client and case writes to the caller's customer. S1 recorded the invoice serializers as a code-review lead. Letters, case documents and template clinical notes had not been reviewed in depth. The read-only production check (audit §7.5) was only described, not written.
**Problem / requirement:**
- before releasing R-30, prepare the exact count-only production check;
- investigate invoice cross-customer writes;
- review letters, case documents and newer clinical notes;
- record the findings.

All of it read-only, with no change to S1.
**Reason for the change:** existing cross-customer rows would break edits once S1 is live. And S1's own sweep pointed to the same pattern in other serializers.

**Files modified:**
- `docs/development/CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`:
  - new §14 (the check and instructions, findings, the reproduction table, SEC-33 to SEC-35, batches S5 to S7, blockers);
  - pointers in the header, §7.5, the §11 S1 outcome and §13.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: SEC-27 bullet update, the Next order, SEC-33 to SEC-35 rows, R-30 (sweep update, proposed batches, blockers, findings), task row 2a.
- `docs/development/FEATURES.md`: Roles known issues.
- `docs/development/ARCHITECTURE.md`: Authorization row (the parts still unscoped).

**Frontend changes:** None
**Backend changes:** None. The S1 code and tests were not touched.
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- The production check is 30 `SELECT COUNT(*)` queries in a `READ ONLY` transaction that is rolled back. It prints labels and numbers only. The owner runs it in the Render shell; Claude did not run it.
- A "customer" for the check is a main clinic and every branch, inactive and deleted ones included, the same boundary S1 uses.
- **Proposed:**
  - deploy S1 when the D, P, C, B, N and U counts are 0;
  - then fix billing (S5) and template notes (S6) as P0, and letters (S7) as P1;
  - non-zero counts go to the privacy contact before any cleanup.
  Not approved.

**Tests executed:**
- Scratch harness, outside the repository, run from `backend/`:
  - command: `REDIS_URL= DB_NAME=pms_r30pre_scratch EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend PYTHONPATH=. virt/bin/python <scratchpad>/r30_prerelease_repro.py`;
  - throwaway `test_` database, synthetic customers X and Y, real JWTs, in-memory storage, outbound network blocked;
  - preflight on a clean seed: 30 of 30 counts 0;
  - reproductions as Owner Y against X: 17 gaps and 6 protections that hold (audit §14.4);
  - preflight afterwards: 17 counts non-zero, matching the planted and reproduced rows;
  - the database was destroyed.
- Exact Render-form command on a migrated empty scratch database (`createdb pms_r30pre_shell`, `migrate`, then the heredoc): all 30 lines printed 0, then "Done. Nothing was written."
- In the same transaction mode, an `UPDATE` was rejected ("cannot execute UPDATE in a read-only transaction"). The database was then dropped; `pg_database` shows 0 scratch databases.
- The command block in the audit was diffed against the validated script: identical.
- No backend test suite was re-run, because no application code changed. The S1 suite results are in the entry below.

**Known limitations / unresolved issues:**
- The check cannot see patients and cases registered inside another customer, or invoice line items (no author column). It cannot see data that was only read or emailed. Users with no clinic are not counted.
- Reproduced as Owner only; other roles are Requires test.
- Possible gaps not yet tested: the letter `template` and note `template` fields on another clinic's template.
- SEC-33 to SEC-35 are open.

**Regression risks:** None (documentation only).

---

## 2026-12-08 — S1 — R-30: cross-family write protection (SEC-27)

**Status:** Implemented in the working tree and tested locally (test databases, synthetic data). **Not committed, deployed or verified in production.** The read-only production check for existing cross-family rows ([audit §7.5](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md#75-is-there-already-cross-family-data-in-production-proposal-not-run)) has not been run.
**Module / feature:** Appointments → Diary (appointments, recurring bookings, the edit action, block events, calendar notes); Patients → clients, cases, patient merge. Cross-cutting: tenant (clinic-family) scope.

**Original behavior:** reads were limited to the caller's clinic family, but the writable related fields of the appointment, block, calendar-note, patient and case serializers accepted ids of any customer. Owner Y could book into X's Diary (emailing X's patient), book X's patient and case inside Y, re-point an appointment at an X patient, add blocks and notes in X's Diary, register or move patients into X, and open cases on X's patients (C-W1 to C-W8, 8 of 8 saved in the audit). `create_recurring` looked every id up with no scope, and patient merge only checked that the two patients shared a customer, not that it was the caller's.
**Problem / requirement:** the owner approved S1 only: stop every write that references another customer's records, keep the Owner's access to the main clinic and every branch, keep every role's branch rules and the configurable role permissions exactly as they are, and make sure no RBAC setting can reach another customer.
**Reason for the change:** reuse R-27's `limit_related_fields`, so an out-of-scope id fails field validation like an unknown id. That happens before anything is saved or sent, needs no migration and leaks nothing. The scope is the whole customer (`user_customer_clinics`: main clinic plus every branch, inactive ones included) rather than `user_clinic_family` (active branches only), so edits that re-send an existing reference to a deactivated branch keep working. The tenant boundary is the main clinic.

**Files modified:**
- `backend/apps/common/clinic_scope.py`: `user_customer_clinics` and the `customer_*` queryset helpers (patients, cases, practitioners, services, locations, users); `limit_related_fields` also limits `many=True` fields.
- `backend/apps/appointments/serializers.py`: scoped related fields in `AppointmentSerializer`, `AppointmentEditSerializer`, `BlockAppointmentSerializer`, `BlockAppointmentCreateSerializer`, `CalendarNoteSerializer`; case-belongs-to-patient check on updates and in `/edit/`; the auto-filled clinic must be in the caller's customer.
- `backend/apps/appointments/views.py`: `/edit/` passes the request to its serializer; `create_recurring` looks every id up inside the caller's customer and checks the case's patient before creating anything.
- `backend/apps/patients/serializers.py`: scoped `clinic` and `home_branch` (patients), `patient` and `primary_practitioner` (cases).
- `backend/apps/patients/views.py`: merge preview and execute require both patients in the caller's customer.
- `backend/apps/patients/test_pre_approved_sessions.py`: one existing test now gives `AppointmentSerializer` a request.
- `backend/apps/appointments/test_r30_cross_family_writes.py` (new, 27 tests), `backend/apps/patients/test_r30_patient_writes.py` (new, 15 tests).
- Docs: `CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md` (status, §11 S1 Outcome), `PROJECT_STATUS_AND_ROADMAP.md` (SEC-27 row and summary, R-30, next tasks), `FEATURES.md` (Roles known issues), `ARCHITECTURE.md` (Authorization row), this entry.

**Frontend changes:** None. The web app already sends ids of its own customer. A1 and A2 (uncommitted) were not touched.
**Backend changes:** serializer field scoping and two view checks, as above. Branch checks (`validate_diary_branch`, `_check_diary_write_branch`, `block_permissions`), feature permissions and all read paths are unchanged.
**Database / migrations:** None. `makemigrations --check --dry-run`: see Tests.
**API / data contract:** no field added, removed or renamed. Another customer's id on these writes now gets 400 with DRF's "Invalid pk … object does not exist" on the field (it was 201 or 200). `create_recurring`: 404 for another customer's patient or clinic, 400 if the case belongs to another patient; another customer's practitioner, service or case is ignored like an unknown id. Merge preview and execute: 400 "One or both patients could not be found." for another customer's patient. `PATCH`/`PUT` on an appointment, or `/edit/`, with a case of a different patient: 400 (new consistency rule).

**Business rules & decisions:**
- A write may only reference records of the caller's own customer, for every role. RBAC permissions and branch grants act inside that boundary and can never widen it (tested with a misconfigured extra branch).
- Owners keep their whole family: main clinic and every branch.
- Branch rules inside a family are not changed by S1. Staff booking at another branch (SEC-28 / B-6) still works and waits for the S3 decision.
- A case can only be attached to an appointment of its own patient.
- R-27 and R-29 behaviour is unchanged. R-29 is still not production-verified. R-26 was not touched.

**Tests executed** (from `backend/`, `REDIS_URL=` empty, `DB_NAME=pms_s1_scratch` so Django used `test_pms_s1_scratch`, in-memory email; one app per command):
- Before the change, on the same working tree: `apps.appointments` 30 OK · `apps.patients` 146 OK · `apps.records` 35 OK · `apps.clinical_templates` 53 OK · `apps.accounts` 183 OK · `apps.reports` 0 tests. Some of these may have started after the first S1 edits; the run on an unmodified `HEAD` export below is the clean comparison for the new tests.
- New tests on an unmodified `git archive HEAD` copy (`5a3b4ec`, scratchpad, deleted afterwards): `apps.appointments.test_r30_cross_family_writes` → FAILED (32 failures); `apps.patients.test_r30_patient_writes` → FAILED (10 failures). Every C-W1 to C-W8 test failed, because the writes succeeded; every allowed-behaviour test passed.
- After the change: `python manage.py test apps.appointments.test_r30_cross_family_writes` → 27 OK; `apps.patients.test_r30_patient_writes` → 15 OK.
- After the change, full suites, one app per command (`python manage.py test apps.<app> --noinput`):
  - `apps.appointments` → 57 OK (30 existing + 27 new);
  - `apps.patients` → 161 OK (146 existing + 15 new);
  - `apps.records` → 35 OK (includes the R-27 tests, `test_r27_tenant_isolation`);
  - `apps.clinical_templates` → 53 OK (includes the R-29 tests, `test_r29_archived_notes_scope`);
  - `apps.accounts` → 183 OK (includes the Diary branch-access, delegation and practitioner-clinic tests);
  - `apps.common` → 35 OK; `apps.gateway` → 49 OK (these two were not in the before run);
  - `apps.reports` → 0 tests.
- `python manage.py check` → "System check identified no issues (0 silenced)."
- `python manage.py makemigrations --check --dry-run` → exit 0, "No changes detected". It also printed a RuntimeWarning that the migration history could not be checked, because the scratch database name used for the run does not exist; no model changed.
- Frontend build and lint: not run (no frontend file changed).
- Manual: none (no browser or Android check; see Known limitations).

**Known limitations / unresolved issues:**
- Not deployed; production not verified. Run the §7.5 counts-only check before deploying: existing cross-family rows would fail validation when an edit re-sends their foreign reference.
- Sweep, not fixed (Code review, needs approval): the invoice serializers accept any `clinic`, `patient` and `appointment`; letters, case documents and template clinical notes were not reviewed in depth.
- `create_recurring` does not apply the Branch Manager's view-only extra-branch check that single bookings apply (branch rule, S3).
- No manual check of the Diary, client and case screens, the portal, or the Android app.
- SEC-28 to SEC-32 are unchanged (S2 to S4).

**Regression risks:** bookings, reschedules, `/edit/`, blocks, notes, patient registration and moves, cases, recurring bookings, merge and import for each role. Existing rows that already reference another customer. API clients that build `AppointmentSerializer`, `PatientSerializer` or `PatientCaseSerializer` without a request: their related fields now accept nothing (fail-closed, as R-27).

## 2026-12-08 — Core workflow performance and security audit (read-only): sign-in, Dashboard, Diary, Clients

**Status:** Proposed (analysis only; nothing implemented or approved). Measured on the evening of 2026-12-07 (Manila time); documented 2026-12-08.
**Module / feature:** Authentication → sign-in and session restore; Dashboard; Appointments → Diary / Calendar; Patients → Clients and client profile. Cross-cutting: clinic-family and branch scope, role permissions.

**Original behavior (found):**
- **Security:**
  - Writes into another clinic family are accepted on appointments, blocks, calendar notes, patients and patient cases (SEC-27, Critical).
  - Branch restrictions are applied per endpoint (SEC-28).
  - Billing, report and staff-contact permissions are enforced only in the menus (SEC-29).
  - `daily_stats` answers for any clinic (SEC-30).
  - A malformed date returns 500 (SEC-31).
  - Practitioner schedules and reminder records are unscoped for Owners (SEC-32, code).
- **Completeness:**
  - an Owner's Diary week shows 100 of 288 appointments, and after the browser's branch filter 32–34 of 96 per branch;
  - the month view shows 100 of 1,130;
  - block events and calendar notes stop at 20;
  - a profile's history stops at 100.
- **Cost:**
  - 209 queries per Diary appointment request;
  - 16 requests and 732 queries to open the Diary as Owner;
  - arrivals: 149 queries every 30 s;
  - 29% of Diary requests are duplicates;
  - profile tabs refetch everything;
  - session restore runs three sequential calls.

**Problem / requirement:** the owner asked for a read-only investigation of the four core workflows, with measured baselines, security checks alongside performance, and a prioritized plan with implementation batches. Security comes before performance. No code, configuration, dependency, database or production change, and no commit.

**Reason for the change:** to measure at realistic volume and set baselines before proposing work, and to check whether tenant and branch isolation hold on the paths the optimisations will touch.

**Files modified:**
- `docs/development/CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md`: new. The 13-section audit: summary, request flows, findings per workflow, security matrix, bottlenecks, baselines, roadmap, implementation batches S1–S4 and P1–P4, verification strategy, risks and questions.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`:
  - header and §1 summary lines;
  - "Next" sub-item and next-tasks row 2a;
  - SEC-27 to SEC-32 in §5, and the clinic-scoping row refined;
  - §6 entry;
  - §7 update, with the unmeasured list refined for F-38 and F-39 (old text marked Superseded);
  - R-05 update;
  - new R-30 (P0), R-31 and R-32 (P1).
- `docs/development/FEATURES.md`:
  - measured completeness facts under "Cross-cutting: data loading";
  - a block-list known issue under "Block Appointments";
  - **flagged as out of date:** "Patient records, invoices and reports of the granted branch stay hidden" (only patient records do);
  - new known issues under "Roles & permissions".
- `docs/development/ARCHITECTURE.md`: the Authorization row says where clinic, branch and feature scoping does not reach.
- `docs/development/CHANGELOG.md`: this entry.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None. Only a disposable scratch database (`pms_scratch_a2`) was used, and it was dropped on 2026-12-08. `pms_DB` and `pms_Trial_DB` were not touched.
**API / data contract:** None.

**Business rules & decisions (Proposed, for approval):**
- Security batches first: S1 (SEC-27) and S2 (SEC-30 to SEC-32) as R-30, before R-09 changes the same serializer.
- S3 (SEC-28) and S4 (SEC-29) need owner decisions on branch visibility and role permissions (audit §13).
- The Diary must not be made cheaper by returning fewer rows. Completeness (R-05) ships with the serializer fix (R-09), because complete month views cost about 4 × 200 queries before it (Estimate).
- Dashboard figures that would change (occupancy scope, UTC "today", revenue visibility) need owner approval.
- R-29 is still not production-verified. R-26 (Cloudinary) was not touched.

**Tests executed** (scratch only; synthetic data; no project test suite run, because no code changed):
- **In-process API matrix:** Django test client with real access tokens, 4 roles × 30 endpoints, on `pms_scratch_a2` (`REDIS_URL` empty). Query counts, times, bytes and rows are recorded in audit §9.2.
- **Security matrix: 34 checks.**
  - 20 gaps (C-R1, C-W1 to C-W8, B-2 to B-6, B-8, F-1 to F-4, Q-1) and 14 holds (C-R2 to C-R13, B-1, B-7).
  - The first run's "holds" for C-W1, C-W2 and B-6 came from an invalid payload. They were re-run with a valid one, and every gap's saved rows were confirmed by a read-only database query.
  - Q-2 and Q-3 did not run.
- **Browser runs:** Brave headless over CDP, 22 steps, against a local build of the working-tree frontend (A1 and A2 included).
  - Owner: exit 0, 139 requests, 6,243 server queries, 3,769 KB.
  - Practitioner: exit 0, 104 requests, 2,929 queries, 1,469 KB.
  - Browser and server request counts match for every step.
  - The week-view click did not register in either run.
  - The Practitioner's profile tabs did not run: that patient is outside their branch, so the profile returned 404.
- **Production, read-only:** 18 unauthenticated requests (`curl`, no credentials) to the web app, one static file, the API preflight and `GET /api/auth/me/` (401). Results in audit §9.5. No sign-in, no write, no load test.
- **Manual:** none.

**Known limitations / unresolved issues:**
- Local timings and synthetic data only. No Render logs or metrics were available, and production server times are unmeasured.
- SEC-27 was tested as Owner only; other roles are Suspected.
- DB-5 (occupancy scope) is code review only: the scratch 0% came from the seed (no duty days).
- **Disclosure:** early in the run, three unauthenticated `GET` requests reached the owner's own development server on port 8000 instead of the scratch server. All three returned 401 and changed nothing.
- The scratch scripts stay in the session scratchpad, outside the repository.

**Regression risks:** None (documentation only).

## 2026-12-07 — Quick win A2-1 and A2-2: final regression verification (F-04)

**Status:** Implemented (verification only; no application change). A2-1 and A2-2 are still **not committed, pushed or deployed**.
**Module / feature:** Frontend routing, build and delivery

**Original behavior:** A2-1 and A2-2 were implemented and passed the first local tests (entry below). Several things were not yet tested: Safari, Firefox, mobile, the CSS order of maps and phone inputs, print/PDF, email, rich text, the body chart, throttled navigation and Lighthouse.
**Problem / requirement:** the owner asked for final regression verification without changing source code, assets, dependencies or configuration.
**Reason for the change:** to confirm that route splitting breaks no workflow or style before it is committed.

**Files modified:**
- `docs/development/PERFORMANCE_A2_BUNDLE_PROPOSAL.md`: new §13 (final verification); §12.6 marked Superseded; status line.
- `docs/development/CHANGELOG.md`: this entry.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: the A2 line.
- `docs/development/PERFORMANCE_AUDIT.md`: F-04.
- `docs/development/FEATURES.md`:
  - page loading: what the address bar and menu show during a slow first visit;
  - Letters: a known issue (duplicate template name returns 500).

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None (the scratch database only)
**API / data contract:** None

**Business rules & decisions:** none changed. No loading indicator was added (not approved).

**Tests executed** (all local, on the A2 build and a baseline build without A2; details and tables in [proposal §13](PERFORMANCE_A2_BUNDLE_PROPOSAL.md#13-final-regression-verification-2026-12-07)):
- **Firefox Developer Edition 162** (headless, WebDriver BiDi):
  - **Checks passed:** routes, sign-in, in-app navigation, refresh, the body chart, Print → Download PDF (`%PDF-`, 691,826 bytes), R1, R2, R4 and the stale tab.
  - **Firefox's error wording is matched by the pattern.**
  - **First run:** 19 of 20. The one failure was a test artefact: Firefox reuses a failed `modulepreload`, so the two-response fault hit two page loads. It passed when re-run with one bad response.
- **Safari 27.2: Not tested.** WebDriver needs "Allow remote automation" turned on in Safari's settings, which was left for the owner to decide.
- **Real phones: Not tested.** Brave phone emulation (390 × 844, iPhone user agent) was used instead.
- **Maps, phone inputs and CSS order:**
  - **Brave:** 8 screens on desktop and 8 with phone emulation, including in-app navigation. 0 computed-style differences. SSIM 1.000000, except the animated bubbles on `/register` (0.9957).
  - **Firefox:** 3 screens, 0 style differences.
  - **Portal branch map modal: Not tested.**
- **Features, both builds, Brave:**
  - body chart (pen, Undo, marker, finalize);
  - Print Note → Download PDF (432,495 bytes in both builds) and the print tab;
  - Send via Email (PDF attachment, `POST` 200);
  - Tiptap letter template (Bold → `<strong>`, save 201);
  - clinical letter (save 201);
  - consent signature (201).
  - **All passed.**
  - **Not tested:** the outcome PDF, the consent-form email and the legacy note email modal.
- **Throttled navigation** (Slow 4G, cold, both builds):
  - **A2:** 1.8 to 6.3 s to open a page for the first time. The baseline took 0.02 to 1.3 s, because its first load already downloaded everything.
  - **While A2 waits:** the old page stays usable (typing works) and a second click wins. But the address bar changes at once while the page and the highlighted menu item stay old, with no visible progress.
- **Lighthouse 12.8.2 on `/`** (local, 3 runs each, medians, baseline → A2):
  - **Desktop:** LCP 2.16 → 1.50 s; TTI 2.17 → 1.51 s; JS transferred 1,124,562 → 177,677 bytes.
  - **Mobile:** score 39 → 65; LCP 9.95 → 4.12 s; TBT 951 → 307 ms; TTI 13.31 → 4.29 s.
  - **Mobile with Google Fonts blocked:** LCP 8.80 → 3.03 s; TBT 700 → 340 ms; TTI 8.31 → 5.58 s.
  - These are local measurements; production was not measured.
- **Integrity:**
  - `npm run build`: exit 0; entry 633,458 bytes; 212 JS files.
  - `npm test`: 31 tests, 31 pass.
  - `npx eslint` on the 4 changed files: exit 0.
  - `npm run lint`: 515 problems, the same as the baseline.
  - `git diff`: no dependency, configuration or backend changes.
  - A1: the `Hero.tsx` diff and the five WebP sizes are unchanged.

**Known limitations / unresolved issues:**
- No feedback while a page's code downloads on a slow connection. An owner decision is needed on a progress bar or prefetching.
- Safari and real devices are untested.
- **Pre-existing, not A2:** saving a letter template with a name the clinic already uses returns 500 (`IntegrityError` on `unique_letter_template_version_per_clinic`).
- `.claude/settings.json` changed during the session (8:52 PM), not from any command run in this work. Owner to check.

**Regression risks:** unchanged from the implementation entry below.

---

## 2026-12-07 — Quick win A2-1 and A2-2: lazy route pages and recovery from failed chunk loads (F-04)

**Status:** Implemented in the working tree and verified locally. **Not committed, pushed or deployed.** Production measurement is pending.
**Module / feature:** Frontend routing, build and delivery

**Original behavior:**
- `App.tsx` imported all 54 route pages statically.
- So every visitor, including the public landing page, downloaded a single 5,551,799-byte entry file (local build) before the first render.
- Only the User Manual chapters loaded lazily, with plain `React.lazy` and no recovery.

**Problem / requirement:** the owner approved A2-1 and A2-2 from the [A2 proposal](PERFORMANCE_A2_BUNDLE_PROPOSAL.md):
- **A2-1:** load every route page except the landing page on demand.
- **A2-2:** recover reliably from a failed chunk load, including a stale tab after a deploy. Vercel's `/(.*)` → `/index.html` rewrite answers a removed chunk with HTML.
- **Recovery rules:** one automatic reload, no loops, a manual reload screen, and no reloads for ordinary errors.

**Reason for the change:** F-04 is the largest load cost on every page. Splitting by route is built into React and Vite, so it needs no dependencies or configuration changes.

**Files modified:**
- `frontend/src/app/App.tsx`:
  - 54 page imports changed to `lazyWithRecovery(() => import(...))`: 45 named exports and 9 default exports.
  - `<Routes>` wrapped in `<RouteChunkBoundary><Suspense fallback={<LoadingScreen />}>`.
  - Landing page, guards, stores and always-mounted parts stay static.
- `frontend/src/app/chunkLoadRecovery.ts` (new): `isChunkLoadError`, `reloadOnceForChunkError` (one reload, 60 s `sessionStorage` guard, never while offline) and `lazyWithRecovery`.
- `frontend/src/app/RouteChunkBoundary.tsx` (new): an error boundary for chunk-load errors only. It shows "This page couldn't load" and a **Reload page** button, resets when the path changes, and rethrows every other error.
- `frontend/src/features/landing/data/manual-registry.ts`: chapters use `lazyWithRecovery` (a one-line import change).
- **Docs:**
  - `docs/development/PERFORMANCE_A2_BUNDLE_PROPOSAL.md`: status, §12 results, the A2-2 design marked Superseded.
  - `CHANGELOG.md`: this entry.
  - `PERFORMANCE_AUDIT.md`: F-04.
  - `PROJECT_STATUS_AND_ROADMAP.md`: step A.
  - `ARCHITECTURE.md`: the Frontend section, plus the 2026-12-04 audit line marked Superseded.
  - `FEATURES.md`: page loading and app updates.

**Frontend changes:** as above. No visual change to any page. One new screen, which appears only when a page's code cannot be loaded.
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- **A2-2 mechanism differs from the proposal.** Recovery wraps `React.lazy` and catches the failed `import()`, instead of a `vite:preloadError` listener in `main.tsx`.
  - In testing, a single bad response to Vite's `modulepreload` alone did not break the page, because `import()` fetched the file again.
  - The `import()` rejection is what actually breaks the page.
- **Suspense fallback is the existing `LoadingScreen`.** React Router wraps navigation in `startTransition`, so in-app navigation keeps the old page on screen and the fallback appears only on a full page load (measured: 0 of 30 samples).
- **Not changed:** the Google Fonts links (F-05), the PDF modules (A2-3), `main.tsx`, `index.html`, `vite.config.ts`, `vercel.json`, `package.json`, the lockfile, and the A1 hero files (`Hero.tsx` and the five WebP files; sizes checked).

**Tests executed** (from `frontend/` unless noted):
- `npm run build` → exit 0, "✓ built in 6.11s". Entry `index-B_ckmzE9.js` is 633,458 bytes; 212 JS files. The 500 kB chunk warning remains, now for the entry.
- `npx eslint src/app/App.tsx src/app/chunkLoadRecovery.ts src/app/RouteChunkBoundary.tsx src/features/landing/data/manual-registry.ts` → exit 0.
- `npm run lint` → 515 problems (479 errors, 36 warnings), the same as the baseline; none in the changed files.
- `npm test` → 31 tests, 31 pass, 0 fail.
- **Bundle sizes** (Measured; scratch analysis build of the working tree; Node `zlib`):
  - Landing initial JS raw: 5,551,799 → 633,458 (−88.6%).
  - gzip level 9: 1,483,429 → 204,428 (−86.2%).
  - Brotli quality 11: 1,122,641 → 175,767 (−84.3%).
  - Total JS raw: 6,206,312 → 6,228,944 (+0.4%).
  - First view, brotli: `/login` 179,775; `/dashboard` 300,855; `/diary` 431,180; clinical documentation 757,560.
  - **Estimated, not measured:** Vercel brotli for the new entry, about 176–238 KB.
- **Browser tests** (Measured):
  - **Setup:** headless Brave 158 over CDP. The scratch frontend was built twice (A and B). A local server acts like the Vercel rewrite and injects faults. The scratch backend uses database `pms_scratch_a2`, `REDIS_URL` empty and synthetic `.invalid` users; the dev database was not used.
  - **First run:** 60 of 63 passed. The 3 failures came from the test harness:
    - The "once" fault hit only the `modulepreload`.
    - The sign-out test used `innerText` on a hover-hidden menu.
    - The redirect check after sign-out failed as a consequence.
  - **After the harness fixes:** a re-run of those checks passed 5 of 5.
  - **Covered:**
    - the landing page downloads no route chunks;
    - signed-out public pages, protected pages and token routes, by direct load and refresh;
    - sign-in;
    - WebSockets;
    - in-app and nested navigation with no full page loads;
    - signed-in direct loads and refreshes;
    - the `PublicRoute`, `must_change_password` and clinic-setup redirects;
    - sign-out through the menu and the confirmation modal;
    - no loading flash.
  - **Recovery, all passed:**
    - **R1a:** one bad response is absorbed; no reload.
    - **R1b:** the chunk fails for the open page → exactly 1 reload → the page renders, still signed in.
    - **R2:** persistent failure → 1 reload, then the error screen, with no loop; **Reload page** works once the fault is gone.
    - **R4:** an ordinary module error → no reload and no chunk error screen.
    - **R5:** a User Manual chapter recovers.
    - **R6:** offline → the error screen, no reload.
    - **Stale tab:** build A → "deploy" build B → 1 reload → build B's entry, session kept.
  - Full table: [proposal §12.5](PERFORMANCE_A2_BUNDLE_PROPOSAL.md#125-browser-tests-measured).

**Known limitations / unresolved issues:**
- **Not tested:**
  - real Safari, Firefox and mobile devices (the error-message patterns for those browsers are from their documented wording);
  - a visual check of CSS order. Leaflet and the phone input now have separate CSS files;
  - print, email, editor and body-chart actions;
  - Lighthouse on this build;
  - production.
- **Entry size:** the entry is still above 500 kB raw because of `react-dom` and `motion` (A2-6 needs visual approval).
- **Loading:**
  - Nested lazy layouts load one after another.
  - No progress indicator appears while a chunk downloads during in-app navigation.
- **A second failure within 60 s** of a reload shows the error screen instead of reloading again. This is intended.
- **R4 (pre-existing):** an ordinary render error still unmounts the whole app, because there is no app-wide error boundary. The same was true before.

**Regression risks:**
- direct links and refreshes on every route;
- sign-in redirects;
- CSS order on pages with maps and phone inputs;
- the first visit to the large pages on slow connections;
- any new page added with plain `lazy` instead of `lazyWithRecovery`.

---

## 2026-12-07 — Quick win A2: JavaScript bundle investigation and proposal (F-04)

**Status:** Proposed (read-only investigation; no app, dependency, configuration or asset changes). A2-1 and A2-2 were approved and implemented on 2026-12-07; see the entry above. A2-3 to A2-7 remain Proposed.
**Module / feature:** Frontend build and delivery

**Original behavior:**
- `App.tsx` imports all 54 page components statically.
- `vite.config.ts` has no `build` options.
- So every visitor downloads one entry file before the first render: 5,551,799 bytes raw (local build), and 1,521,530 bytes with brotli from production.

**Problem / requirement:**
- Owner request: investigate the bundle without changing anything.
- Separate raw, initial-load, transferred and total sizes.
- Rank the opportunities by impact and risk, and write `PERFORMANCE_A2_BUNDLE_PROPOSAL.md`.

**Reason for the change:** F-04 is the largest remaining load cost on every page, including the public landing page.

**Files modified:**
- `docs/development/PERFORMANCE_A2_BUNDLE_PROPOSAL.md` (new): baseline, chunk and dependency findings, a measured prototype, the ranked proposal (A2-1 to A2-7), risks and the verification plan.
- `docs/development/CHANGELOG.md`: this entry.
- `docs/development/PERFORMANCE_AUDIT.md`: pointer under F-04.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: step A note.

**Frontend changes:** None (Proposed).
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions (proposed, not approved):**
- First chunk: A2-1 (lazy route pages, landing page kept static) together with A2-2 (one-time reload when a chunk fails to load).
- Route guards, `verifyAuth`, stores and always-mounted modals stay static and unchanged.

**Tests executed (all in the session scratchpad; the repository was not changed):**
- **Analysis build:** `npx vite build --config <scratch wrapper importing frontend/vite.config.ts>` → exit 0. 39 JS chunks: 6,206,312 bytes raw, 1,656,594 gzip, 1,268,133 brotli. The entry is 5,551,799 / 1,483,429 / 1,122,641, with no static imports.
- **Source-map build** (same wrapper plus `sourcemap: true`) → exit 0.
  - Minified bytes per library family: PDF export 827,941; rich text 457,078; React 392,712; charts 380,275; canvas 316,264; phone input 200,709; maps 162,087; motion 151,056.
  - 2,524 bytes unmapped.
- **Production:** read-only `curl` of `https://www.malasakitsystems.com/` and its entry `index-NEPJvEq7.js`.
  - `br` → 1,521,530 bytes; `gzip` → 1,501,261; uncompressed → 5,551,811.
  - `cache-control: public, max-age=0, must-revalidate`.
- **Prototype** (a copy of `frontend/` with 54 page imports made `lazy`): `npx tsc -b` → exit 0; `npx vite build` → exit 0, 212 chunks.
  - Initial JS for `/`: 631,481 raw / 175,316 brotli, against 5,551,842 / 1,122,035.
- **Lighthouse 12.8.2** (existing npx cache; headless Brave 158; local brotli server with range support), page `/`, three runs each:
  - Desktop: LCP 2.2 → 1.3 s, FCP 1.5 → 0.8 s, JS transferred 1,124,049 → 177,317 bytes.
  - Mobile, applied throttling, Google Fonts blocked: LCP 8.1 → 2.7 s, TBT 300 → 120–130 ms, TTI 7.8 → 2.6 s.
  - Mobile with Google Fonts loading: noisy in both builds (FCP 3.5 to 8.6 s); the Google Fonts stylesheet (F-05) is the main delay.
- **Not run:** `npm run build`, `npm run lint` and `npm test` in the repository (no repository changes to check).

**Known limitations / unresolved issues:**
- The prototype numbers are local; production gains need measuring after deploy.
- Local brotli (quality 11) understates Vercel's transfer by about 35%.
- `react-pdf`, `html-to-image` and `@heroicons/react` are installed but not imported. Removing them saves no download bytes.

**Regression risks (for the later implementation):**
- failed chunk loads after a deploy (handled by A2-2);
- loading flashes between pages;
- CSS order for Leaflet and the phone input;
- print and PDF popup timing.

---

## 2026-12-07 — Quick win A1 refinement: sharper hero photo on portrait phones (F-37)

**Status:** Implemented in the working tree. Verified locally: build, network and phone screenshots. Not committed or deployed; production not verified.
**Module / feature:** Public landing page → hero section

**Original behavior:** The A1 verification (entry below) found the photo softer on portrait phones. On phones the hero is taller than the screen (1088 px on 390×844, 1075 px on 375×667), but `sizes` said 150vh. So the iPhone (3×) got the 3840 file and the iPhone SE (2×) the 2560 file, both enlarged about 1.27 times.
**Problem / requirement:** Owner-approved option (c): add a 6000 px file and size phones at 200vh, without making tablets or desktops download more.
**Reason for the change:** 200vh covers the measured hero height on phones (up to 1.61 times the screen height), and the 6000 file covers 3× phones, which need about 4900 device pixels.

**Files modified:**
- `frontend/public/assets/hero-bg/hero-bg-6000.webp` (new): 6000×4000, 1,713,704 bytes. Made with `cwebp -q 90 -m 6 -sharp_yuv -metadata none` straight from the PNG (no resize). `file` reports "Web/P image, VP8 encoding, 6000x4000"; `webpinfo -quiet` is valid.
- `frontend/src/features/landing/components/Hero.tsx`:
  - `srcSet` gains `/assets/hero-bg/hero-bg-6000.webp 6000w`;
  - `sizes` becomes `(max-width: 480px) 200vh, (max-aspect-ratio: 3/2) 150vh, 100vw`.
  - `width={3840}` and `height={2560}` are unchanged: they already describe the 3:2 aspect ratio, the same as 6000×4000.
  - Classes, mask, veil, `alt` and position are unchanged.
- `frontend/public/assets/hero-bg/hero-bg.png`: unchanged (SHA-256 checked before and after).
- All five WebP files total 3,641,188 bytes.

**Frontend changes:** Hero `<img>` `srcSet` and `sizes` only.
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- `(max-width: 480px)` limits the larger estimate to portrait phones. Tablets and desktops keep the earlier rules.
- Superseded (2026-12-07): `sizes="(max-aspect-ratio: 3/2) 150vh, 100vw"` with four files.

**Tests executed:**
- `npm run build` (from `frontend/`) → exit 0, "✓ built in 6.54s"; only the existing chunk-size warning. `dist` JS references all five WebP files, and no PNG.
- `npx eslint src/features/landing/components/Hero.tsx` → exit 0. The full `npm run lint` was not re-run; it already failed in other files (see the A1 entry below).
- **Scratch builds:** `HEAD` (PNG) and `HEAD` plus the working-tree `Hero.tsx` and WebP files, each served with `npx vite preview`. On the preview server, `hero-bg-6000.webp` returns `200 image/webp`, 1,713,704 bytes.
- **CDP pass** (headless Brave 158, fresh profile, cache disabled, reduced motion), one load per viewport:

  | Viewport | File chosen | Bytes on the wire | Hero requests | PNG requests | Page total |
  |---|---|---|---|---|---|
  | iPhone 390×844 @3 | `hero-bg-6000.webp` (was 3840) | 1,713,976 | 1 | 0 | 3,666,967 |
  | iPhone SE 375×667 @2 | `hero-bg-3840.webp` (was 2560) | 978,730 | 1 | 0 | 2,931,721 |
  | Desktop 1920×1080 @1 | `hero-bg-1920.webp` (unchanged) | 325,788 | 1 | 0 | 2,512,905 |
  | iPad 820×1180 @2 | `hero-bg-3840.webp` (unchanged) | 978,730 | 1 | 0 | 2,931,721 |
  | Retina 1440×900 @2 | `hero-bg-3840.webp` (unchanged) | 978,730 | 1 | 0 | 2,931,721 |
  | Desktop 2560×1440 @1 | `hero-bg-2560.webp` (unchanged) | 496,480 | 1 | 0 | 2,449,469 |

  The PNG baseline downloads 15,424,838 bytes for the hero (17.4 to 17.6 MB per page) at every viewport.
- **Visual check against the PNG build:** SSIM, and mean difference in 0-255 levels. The noise floor (PNG against PNG in separate runs) is 0.046 on the iPhone and 0.130 on the SE.

  | Screenshot | Before this change | After |
  |---|---|---|
  | iPhone full hero | 0.9950, 0.252 | **0.9967, 0.194** |
  | iPhone SE full hero | 0.9854, 0.556 | **0.9952, 0.250** |
  | Desktop 1920 | 0.9837 | 0.9837 (unchanged) |
  | iPad | 0.9955 | 0.9956 (unchanged) |

- **Manual:** 1:1 device-pixel crops of the PNG, the previous WebP and the new WebP. The fabric weave the previous version lost on the iPhone SE is back, and the iPhone matches the PNG. Any remaining difference is compression-level and was not visible at 1:1.
- Not re-run: Lighthouse. Phone downloads grew and other viewports are unchanged, so the earlier desktop figures stand.

**Known limitations / unresolved issues:**
- Most current phones at 2.6× or more (for example 412×915 @2.625 and 430×932 @3) will now download the 6000 file (about 1.7 MB) instead of 0.5 to 1 MB. That is still about 89% less than the PNG. This is the accepted cost of matching the original sharpness.
- Real-device and iOS Safari checks are still pending, as is the production check after deploy.
- The PNG still ships in `dist/` (kept by owner decision).

**Regression risks:** Hero sharpness and download size on phones; a missing photo if `hero-bg-6000.webp` is not deployed with the rest.

---

## 2026-12-07 — Quick win A1 verification: screenshots, network and Lighthouse (F-37)

**Status:** Pending. Local verification is done. Production is not verified (not deployed). Superseded (2026-12-07): "One visual issue on phones needs an owner decision". Option (c) was approved and implemented; see the refinement entry above.
**Module / feature:** Public landing page → hero section (verification only)

**Original behavior:** A1 was implemented in the working tree, with build and lint checked. The visual, network and Lighthouse checks had not been run.
**Problem / requirement:** Owner request: compare the PNG and WebP versions at five viewports, verify the network requests, and run Lighthouse against a real baseline. No source, asset or configuration changes.
**Reason for the change:** Confirm that A1 changes nothing visible, and measure its effect.

**Files modified:** Docs only:
- `CHANGELOG.md`: this entry, plus corrections to the two A1 entries below;
- `PERFORMANCE_AUDIT.md`: F-37 verification and the F-34 correction;
- `PROJECT_STATUS_AND_ROADMAP.md`: step A.

No source, asset or configuration files changed.

**Method:**
- **Two builds from the same sources,** both made with `npx vite build`:
  - **base:** `git archive HEAD frontend`, the committed PNG version;
  - **cur:** the same plus the working-tree `Hero.tsx` and the four WebP files.
  - `diff -rq` showed only those differences. Neither copy has a `.env`.
  - The repository's own `dist/` was not used.
- **Serving:** each build ran on `npx vite preview` (ports 4301 and 4302). This server sends no compression, unlike Vercel.
- **Browser runs:** headless Brave 158 driven over CDP by a Node script in the session scratchpad.
  - Fresh profile, cache disabled, `prefers-reduced-motion: reduce` (so the rotating word is still).
  - Device metrics: 1920×1080 @1, 1440×900 @2, 2560×1440 @1, iPad 820×1180 @2, iPhone 390×844 @3; iPhone SE 375×667 @2 was added for the 2× phone case.
  - Viewport screenshots, plus full-hero screenshots where the hero is taller than the viewport.
  - Compared with `ffmpeg` SSIM and a mean-difference check; a second baseline run gave the noise floor.
- **Lighthouse 12.8.2:** run from the existing npx cache (nothing installed), with `CHROME_PATH` set to Brave. Three runs each of mobile and desktop on both builds, then two mobile runs each with `--throttling-method=devtools`.

**Results: network (unthrottled CDP runs, one load per viewport and build):**

| Viewport | Hero file chosen | Bytes on the wire | Hero requests | PNG requests |
|---|---|---|---|---|
| 1920×1080 @1 | `hero-bg-1920.webp` | 325,788 | 1 | 0 |
| 1440×900 @2 (Retina) | `hero-bg-3840.webp` | 978,730 | 1 | 0 |
| 2560×1440 @1 | `hero-bg-2560.webp` | 496,480 | 1 | 0 |
| iPad 820×1180 @2 | `hero-bg-3840.webp` | 978,730 | 1 | 0 |
| iPhone 390×844 @3 | `hero-bg-3840.webp` | 978,730 | 1 | 0 |
| iPhone SE 375×667 @2 | `hero-bg-2560.webp` | 496,480 | 1 | 0 |

- **Baseline:** every viewport downloaded `hero-bg.png`, 15,424,838 bytes on the wire.
- **Status codes:** every hero response was `200`, with type `image/webp` (current build) or `image/png` (baseline).
- `curl` of the four WebP URLs on the preview server → `200 image/webp`, at 127,296, 325,518, 496,210 and 978,460 bytes.
- **Total bytes per page load:**
  - 1920×1080: 17,612,391 → 2,512,882;
  - 2560×1440: 17,377,660 → 2,449,446;
  - 3840-file viewports: 17,377,662 → 2,931,696.

**Results: visual comparison:**
- **SSIM, baseline against current screenshot (1 = identical):**
  - 1920×1080: 0.984;
  - 2560×1440: 0.986;
  - Retina: 0.995;
  - iPad: 0.996;
  - iPhone: 0.994 to 0.995;
  - iPhone SE: 0.985.
- **Mean photo difference on 1920×1080 (left half):** 1.1 levels in 255. Baseline against itself: 0.
- **Checked by eye:**
  - Crop, `object-left` position, mask fade, Care Blue veil, gradient and all text match at every viewport.
  - Desktop and Retina are the same at 1:1.
- **Issue: phone sharpness.**
  - On phones the hero section is taller than the viewport: 1088 px on 390×844, 1075 px on 375×667, 1279 px on the iPad's 1180.
  - With `object-cover`, the photo's display width is 1.5 × the section height, but `sizes` says 150vh. So the browser picks a file for a shorter box: the iPhone gets the 3840 file but needs about 4900 device pixels, and the SE gets the 2560 file but needs about 3200. Both are enlarged by about 1.26 to 1.27 times.
  - At 1:1 the fabric weave is slightly softer on the iPhone and visibly smoother on the iPhone SE. At normal viewing distance, and under the mask and veil, the difference is subtle.
  - The iPad (needs about 3840) is unaffected.

**Results: loading screen (CDP, throttled to 10 Mbps and 40 ms, 3 runs per build at 1920×1080 and iPhone):**
- Both builds: `load` at about 1.67 to 1.71 s; the hero request starts about 50 ms after `load`; the loading screen is hidden at about 2.47 to 2.52 s.
- So the loading screen timing is **unchanged**, and the earlier claim that it waited for the hero was wrong (corrected in the entries below and in F-34).
- **When the photo finishes downloading:**

  | Viewport | Baseline | WebP |
  |---|---|---|
  | Desktop | about 15.2 to 15.3 s | about 2.5 s |
  | iPhone | about 15.0 to 15.1 s | about 3.3 s |

- One baseline desktop run was an outlier: `load` at 6.8 s, and the hero finished at 20.5 s.

**Results: Lighthouse (local, uncompressed server; not production numbers):**

| Run | Score | LCP | Total bytes | Notes |
|---|---|---|---|---|
| Desktop preset, base ×3 | 59, 66, 66 | 14.3, 14.2, 14.2 s | 17.6 MB | |
| Desktop preset, cur ×3 | 77, 78, 78 | 2.5, 2.5, 2.4 s | 2.51 MB | Picks the 1920 file |
| Mobile simulated, base ×3 | 56, 56, 55 | 12.2, 12.2, 87.8 s | 17.6 MB | Unstable |
| Mobile simulated, cur ×3 | 55, 55, 55 | 14.7, 14.6, 14.7 s | 2.68 MB | Picks the 2560 file |
| Mobile applied throttling, base ×2 | 52, 52 | 11.3 s | 8.05 MB downloaded | "Page loaded too slowly to finish within the time limit"; only 5.6 MB of the PNG arrived |
| Mobile applied throttling, cur ×2 | 52, 52 | 11.3 s | 2.94 MB | WebP finished at about 17.0 s; no warnings |

- **LCP element:** the hero paragraph "Clinic management software built…" in every Lighthouse run, never the image.
- **Mobile simulated LCP is not a reliable comparison here.** The simulation counts requests that start before LCP. The same baseline build gave 12.2 s twice and 87.8 s once, and the current build gave 14.6 to 14.7 s.
- With applied throttling, LCP is the same in both builds, at 11.3 s. It is driven by the uncompressed 5.5 MB bundle (F-04).
- **CLS in current desktop runs:** 0.062 and 0.012, with 0 in the third. Lighthouse attributes every shift to the animated hero heading ("Smarter health, care…"), not the image, which is absolutely positioned. Baseline runs also show small shifts on the same heading (up to 0.009). All values are under 0.1.

**Tests executed:** All the commands above, in the session scratchpad. Screenshots and side-by-side images are in the session scratchpad (`a1v/shots`, `a1v/cmp`). These are temporary and not in the repository.

**Not done / pending:**
- Production check after deploy: WebP URLs return `200 image/webp` on Vercel, the variant chosen, and real transfer sizes with Vercel compression.
- A real-device check on an iPhone or Android phone.

**Known limitations / unresolved issues:**
- **Phone sharpness (above).** Options for the owner, not implemented:
  - (a) accept it;
  - (b) change `sizes` to something like `(max-aspect-ratio: 3/2) 250vh, 100vw`, so 2× phones get the 3840 file;
  - (c) do (b) and also add a larger file (about 4800 to 6000 px wide) for 3× phones.
  Each option needs a new visual check.
- Headless Brave stands in for Safari, so iOS Safari's `srcset` choice is not tested.

**Regression risks:** None from this task (no code changes).

---

## 2026-12-07 — Quick win A1: responsive WebP hero image on the landing page (F-37)

**Status:** Implemented in the working tree. Build verified; lint shows no new problems. Not committed or deployed. Superseded (2026-12-07): "The visual comparison is pending (separate review)"; see the verification entry above, which found one phone sharpness issue.
**Module / feature:** Public landing page → hero section

**Original behavior:** Every device downloaded the 15,424,565-byte, 6000×4000 PNG `hero-bg.png` eagerly, with no `srcset`. See the proposal entry below for the full baseline. Superseded (2026-12-07, measured in the verification entry above): "On `/` it held back the `load` event, and so the loading screen". The hero request starts after `load`.
**Problem / requirement:** Owner-approved quick win A1: serve right-sized WebP copies without changing how the page looks, and keep the PNG.
**Reason for the change:** On `/`, the hero was the largest download by far.

**Files modified:**
- `frontend/public/assets/hero-bg/hero-bg-1280.webp` (new): 1280×853, 127,296 bytes.
- `frontend/public/assets/hero-bg/hero-bg-1920.webp` (new): 1920×1280, 325,518 bytes.
- `frontend/public/assets/hero-bg/hero-bg-2560.webp` (new): 2560×1706, 496,210 bytes.
- `frontend/public/assets/hero-bg/hero-bg-3840.webp` (new): 3840×2560, 978,460 bytes.
- Total: **1,927,484 bytes** (12.5% of the PNG).
- `frontend/src/features/landing/components/Hero.tsx`, `<img>` attributes only:
  - `src` → the 1920 WebP;
  - added `srcSet` with the four widths;
  - added `sizes="(max-aspect-ratio: 3/2) 150vh, 100vw"`;
  - added `width={3840}`, `height={2560}`, `decoding="async"` and `fetchPriority="high"`.
  - `alt`, `className`, the mask `style` and the veil `<div>` are untouched.
- `frontend/public/assets/hero-bg/hero-bg.png`: **unchanged** (SHA-256 checked before and after generation). It is kept by owner decision and is now unreferenced.

**How the files were made:**
- `sips -s format png --resampleWidth <w> hero-bg.png --out <scratch>/png_<w>.png`, then `cwebp -q 90 -m 6 -sharp_yuv -metadata none`. Run once, locally.
- The aspect ratio is preserved. Heights are rounded down: 853 for 853.3 and 1706 for 1706.7.
- No app dependency added.

**Frontend changes:** Hero background `<img>` only.
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- WebP quality 90 at every width.
- No `<picture>` and no JPEG or AVIF fallback; if WebP failed, the section's gradient would show.
- PNG kept (owner, 2026-12-07). Superseded (2026-12-07): "delete the PNG after the visual check (owner decision)".
- No changes to `index.html`, `vercel.json`, the loading-screen script or configuration.

**Tests executed:**
- `file` and `sips -g pixelWidth -g pixelHeight` on each WebP → "Web/P image, VP8 encoding" at 1280×853, 1920×1280, 2560×1706 and 3840×2560.
- `webpinfo -quiet` on each WebP → valid (exit 0).
- `shasum -a 256 -c` on `hero-bg.png` → OK (unchanged).
- `npm run build` (from `frontend/`) → exit 0, "✓ built in 6.79s". Only the existing chunk-size warning appeared (main chunk 5,551.73 kB, F-04).
- `npm run lint` (from `frontend/`) → **exit 1, "515 problems (479 errors, 36 warnings)"**. None of them are in `Hero.tsx`.
- `npx eslint src/features/landing/components/Hero.tsx` → exit 0, no problems. The `HEAD` version of the file, linted through `--stdin`, also gave exit 0. So this change adds no lint problems; the 515 come from other files.
- `grep -rl "hero-bg.png" dist` → no matches. `dist` JS references `hero-bg-1280/1920/2560/3840.webp`; the 1920 file appears twice, as `src` and in `srcSet`.
- Not run: browser screenshots, a check of which file each device downloads, and Lighthouse before and after. These are left for the separate visual review.

**Known limitations / unresolved issues:**
- Vite copies everything in `public/`, so `dist/assets/hero-bg/hero-bg.png` (15.4 MB) is still in the build output and will be deployed. Nothing requests it, but it can still be opened at its URL.
- The `sizes` value assumes the hero is about one viewport tall. Check small phones in the visual review.
- `npm run lint` already failed before this change, with errors in other files.

**Regression risks:** Hero appearance at mobile, tablet, desktop and 4K widths; a missing image if a file is not deployed (the gradient would still show).

---

## 2026-12-07 — Quick win A1: landing hero image (F-37) baseline and proposal

**Status:** Superseded (2026-12-07, see "Quick win A1: responsive WebP hero image on the landing page (F-37)" above). Was: Proposed (analysis only; no source or asset changes; awaiting approval).
**Module / feature:** Public landing page → hero section

**Original behavior:**
- `frontend/src/features/landing/components/Hero.tsx:37-47` renders one `<img src="/assets/hero-bg/hero-bg.png">`. It is the only reference in the repository; the other match is `PERFORMANCE_AUDIT.md`.
- The image has no `srcset`, `sizes`, `width`, `height`, `loading`, `decoding` or `fetchpriority`, so every device downloads the full file eagerly.
- It is decorative: `alt=""`, inside an `aria-hidden`, absolutely positioned layer. It uses `w-full h-full object-cover object-left lg:object-[left_center]`, a left-to-right mask (85% → 0% opacity at 85% width) and a Care Blue veil over it. The section behind it has `bg-primary-gradient`.
- The file is served from `public/`, so its name is not content-hashed. `vercel.json` has only the SPA rewrite and no cache headers, so Vercel's default static caching applies.
- `index.html` hides the loading screen on `window.load` + 500 ms + 300 ms fade (5 s fallback). Superseded (2026-12-07, measured): "On `/` the `load` event waits for this image". It does not; the hero request starts about 50 ms after `load`.

**Baseline (Measured, 2026-12-07):**
- `frontend/public/assets/hero-bg/hero-bg.png`: **15,424,565 bytes**; PNG, 6000×4000, 8-bit RGB, no alpha, no colour profile, non-interlaced.
- Added in commit `90fe3d4` ("New Landing UI"); the only file in its folder.
- The photo is a close-up of blue scrubs and a stethoscope, with a plain light-blue right half.

**Problem / requirement:** Quick win A1 from the performance audit (F-37): cut the hero download without changing how the page looks.

**Reason for the change:** On the public page, the 15.4 MB hero is by far the largest download. Superseded (2026-12-07, measured): "and it holds the loading screen until it finishes".

**Trial encodes (Measured, scratchpad only; not added to the repo):**
- Tools: `sips` (resize, JPEG, AVIF) and `cwebp` 1.6.0 (`-q <n> -m 6 -sharp_yuv -metadata none`).
- SSIM is measured with `ffmpeg`, at 1:1 against the same-width PNG.

| Width | PNG (resized) | JPEG q88 | WebP q85 | WebP q90 | AVIF (sips q60) |
|---|---|---|---|---|---|
| 1280 | 1,030,731 | 216,626 (0.971) | 85,054 (0.942) | 127,296 (0.958) | 39,524 (0.949) |
| 1920 | 2,390,959 | 509,061 (0.975) | 230,344 (0.956) | 325,518 (0.967) | 110,938 (0.956) |
| 2560 | 3,994,286 | 812,503 (0.980) | 346,098 (0.961) | 496,210 (0.971) | 161,636 (0.962) |
| 3840 | 8,354,033 | — | 698,336 (0.971) | 978,460 (0.978) | 363,206 (—) |

- Sizes are in bytes, with SSIM in brackets.
- A 1:1 crop of the stethoscope at 2560 px showed no visible difference for WebP q90 or AVIF, apart from very slight softening of the fabric weave. On the page the photo is also faded by the mask and tinted by the veil.

**Proposed change (not implemented):**
1. Add four WebP files next to the PNG: `hero-bg-1280.webp`, `hero-bg-1920.webp`, `hero-bg-2560.webp` and `hero-bg-3840.webp`. Use q90, `-m 6 -sharp_yuv`, metadata stripped, about 1.93 MB in total. Generate them once on a developer machine; no new app dependency.
2. In `Hero.tsx`, change only the `<img>` attributes:
   - `src` → the 1920 WebP;
   - add `srcSet` with the four widths;
   - add `sizes="(max-aspect-ratio: 3/2) 150vh, 100vw"`. A 3:2 image under `object-cover` is height-bound on viewports narrower than 3:2, such as phones and portrait tablets, where 100vw alone would pick a file that is too small;
   - add `width={3840} height={2560}`, `decoding="async"` and `fetchPriority="high"`.
   - `className`, the mask `style`, `alt` and the veil stay exactly as they are.
3. Delete `hero-bg.png` from `public/` in the same change, after the visual check passes. It stays in Git history at `90fe3d4`. This is an owner decision; keeping it costs only repository and deploy size.
- No `<picture>` and no JPEG or AVIF fallback. WebP works in every browser that Vite 7's default build target (Baseline widely available) can run the app in. If WebP ever failed, the section's own gradient would show.
- No changes to `index.html`, `vercel.json`, the loading-screen script or other assets.
- Superseded (2026-12-07): F-37's first suggestion of 1920/1280/768 widths. That set would have made the photo softer on portrait phones and 4K screens.

**Expected benefit (estimate, from the trial sizes):**

| Device | File chosen | Download |
|---|---|---|
| 1920×1080 desktop at 1× | 1920 | ~326 KB (−97.9%) |
| 1440×900 laptop at 2× | 3840 | ~978 KB (−93.7%) |
| 390×844 phone at 3× | 3840 | ~978 KB (−93.7%) |

- Superseded (2026-12-07, measured): "The `load` event, and so the loading screen, finishes sooner on `/`". The loading screen timing is unchanged; the photo itself arrives much sooner.
- The deploy shrinks by about 13.5 MB.

**Files modified:** `docs/development/CHANGELOG.md` (this entry), `docs/development/PERFORMANCE_AUDIT.md` (F-37 baseline and refined proposal), `docs/development/PROJECT_STATUS_AND_ROADMAP.md` (step A status). No source, asset or configuration files.

**Frontend changes:** None yet (Proposed).
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- No visual change is allowed: same crop, position, mask and veil.
- The quality floor is WebP q90 at every width.
- Owner decisions pending: approve the proposal; delete or keep the PNG.

**Tests executed:**
- `stat`, `file` and `sips -g pixelWidth -g pixelHeight -g hasAlpha -g space -g profile` on the PNG → the baseline above.
- `grep -rIl hero-bg` across the repository (excluding `node_modules`, `.git`, `dist` and `virt`) → `Hero.tsx` and `PERFORMANCE_AUDIT.md` only.
- Trial encodes and SSIM: `cwebp`, `sips` and `ffmpeg -lavfi ssim`, in the session scratchpad → the table above.
- Manual: visual 1:1 crop comparison of the PNG, WebP q90 and AVIF at 2560 px → no visible difference.
- Not run yet: `npm run build`, `npm run lint` and browser screenshots. These belong to the implementation.

**Known limitations / unresolved issues:**
- `sizes` assumes the hero is about one viewport tall. If the stacked hero content makes it taller on small phones, a 2× phone may get a slightly upscaled 2560 file. Check this during verification.
- Lighthouse and Web Vitals (LCP) before and after have not been measured.
- The landing video (48.9 MB), the guide videos and the 1.39 MB social image are out of scope (F-37, rest).

**Regression risks:** Hero appearance at mobile, tablet, desktop and 4K widths; a missing image if a path is mistyped (the gradient would still show).

## 2026-12-07 — R-29 (SEC-26) release check and production verification checklist

**Status:** Pending (production verification not performed)
**Module / feature:** Clinical documentation → clinical notes → archive and restore (release)

**Original behavior:** R-29 was implemented and tested in the working tree, with no commit recorded.
**Problem / requirement:** The owner asked to verify the production deployment of R-29: confirm the commit, list the production endpoints and scenarios, and write a manual checklist for two separate clinic accounts with the expected responses. No code, configuration, environment or data changes, and no claim of verification before the tests are run.
**Reason for the change:** Record the release state and give a repeatable checklist.

**Files modified:**
- `docs/development/security/R29_PRODUCTION_VERIFICATION_CHECKLIST.md` (new):
  - release facts;
  - endpoint table with expected responses;
  - a console helper that uses the tab's own sign-in;
  - steps 0-9, with a read-only fingerprint first;
  - pass criteria.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`, `FEATURES.md`, `ARCHITECTURE.md`, `PERFORMANCE_AUDIT.md`: R-29 status changed from "not committed" to "committed as `4d298c8` and pushed; deployment not confirmed", with the old wording marked Superseded.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- **Fingerprint:** step 1 tells the new code from the old using read-only requests.
  - `archived/?patient=abc` returns 404 on the new code and 500 on the old.
  - An unknown patient returns 404 on the new code and 200 `[]` on the old.
  - The cross-clinic restore steps may run only after this passes: on old code they would really restore another clinic's note.
- **Data changes:** only the archive and restore steps change data, and only on synthetic test notes. They can be skipped.

**Tests executed** (read-only):
- `git status --short --branch` → `main...origin/main`, only `?? .claude/settings.json`.
- `git log --oneline` → `5a3b4ec` (docs) on top of `4d298c8` (R-29), on top of `c07e8d3`.
- `git show --stat 4d298c8` → `backend/apps/clinical_templates/views.py` (66 lines changed) and `test_r29_archived_notes_scope.py` (252 lines added).
- `git ls-remote` of `jeremiahpantaras/PMS` and `elpisoft/PMS` → `main` = `5a3b4ec…` in both.
- `git merge-base --is-ancestor 4d298c8 origin/main` → yes.
- `git diff HEAD -- backend` → empty, so the committed code is the code that was tested.
- No production requests were made, and the Render dashboard was not accessed.

**Known limitations / unresolved issues:**
- Which commit Render is serving is unknown (step 0, owner).
- Production verification has not been performed.
**Regression risks:** None (documentation only).

## 2026-12-07 — R-29: archived clinical notes tenant isolation (SEC-26)

**Status:** Implemented (in the working tree, tested on a scratch test database; not committed, not deployed)
**Module / feature:** Clinical documentation → clinical notes → archive and restore

**Original behavior:**
- `GET /api/clinical-templates/notes/archived/?patient=<id>` queried every clinic. Any signed-in user could list another customer's archived notes by patient id. The note text was withheld (the serializer checks the clinic family), but the patient name, appointment details, body-chart strokes and author contact details were returned.
- Inside a clinic family, branch restrictions were ignored, and a malformed patient id raised a server error (500).
- `POST …/notes/<id>/restore/` found any archived note by id, so any clinic's Owner could restore another customer's note.

**Problem / requirement:** SEC-26 (found in the 2026-12-07 performance audit). The owner approved R-29:
- restrict listing and restoring to the caller's authorized scope;
- Owners keep their main clinic and branches, and other roles keep their restrictions;
- cross-clinic access returns 404;
- authorized behaviour is preserved.

**Reason for the change:** reuse the viewset's existing, already-tested scope rule instead of a new one, so archived and active notes can never diverge. R-27's `record_clinic_scope` was not used, because this viewset already has a different, branch-aware rule (`validate_branch_access`), which the active note list depends on.

**Files modified:**
- `backend/apps/clinical_templates/views.py`:
  - `ClinicalNoteViewSet._scope_to_user()` is new; it holds the scope logic moved unchanged out of `get_queryset()`;
  - `get_queryset()` uses it;
  - `restore` looks up the archived note within the scope;
  - `archived` returns 404 for a patient outside the caller's clinic family (or unknown, or malformed) and scopes the notes it lists.
- `backend/apps/clinical_templates/test_r29_archived_notes_scope.py` (new): 11 tests.
- Docs: `FEATURES.md` (new section "Clinical notes: archive and restore", index row), `PROJECT_STATUS_AND_ROADMAP.md` (SEC-26, R-29, §1, §10, §13, header), `ARCHITECTURE.md` (clinic scoping note), `PERFORMANCE_AUDIT.md` (§1.1 and step 0 status).

**Frontend changes:** None. `getArchivedNotes` exists in `clinical-templates.api.ts` but nothing calls it.
**Backend changes:** as above. The active list and detail behave as before.
**Database / migrations:** None.
**API / data contract:**
- `archived`: 404 `{"detail": "Not found."}` for a patient of another customer, an unknown patient, or a malformed id; 400 when `patient` is missing (unchanged). Otherwise a 200 list of archived notes in the caller's scope.
- `restore`: 404 `{"detail": "Archived note not found"}` for an archived note outside the caller's scope (as for an unknown id). Otherwise unchanged:
  - a non-Owner in scope gets 403;
  - an active note for the same session gives 400;
  - success gives 200 and writes a `RESTORED` audit row.

**Business rules & decisions:**
- **Scope:** Owners get their clinic family (main clinic and every branch, inactive ones included, as for active notes). Other roles get their allowed branches (`validate_branch_access`).
- **Patient check:** the 404 is decided at customer level, so that another customer's patient and an unknown patient are indistinguishable. Within the customer, a branch-restricted user gets 200 with only their branches' notes (possibly empty).
- **Superusers** are limited by their account's clinic scope like everyone else. Django admin is unaffected.

**Tests executed** (all with `REDIS_URL=` empty and `DB_NAME=pms_scratch_r29`, so Django's test database was `test_pms_scratch_r29`, created and destroyed by the runner; `pms_Trial_DB` not touched):
- `virt/bin/python manage.py test apps.clinical_templates.test_r29_archived_notes_scope --noinput` → Ran 11 tests, OK.
- The same module against the old methods: the `HEAD` versions of `archived`, `restore` and `get_queryset` were patched in at runtime by a scratch script, with no source file changed → FAILED (failures=37, errors=1). Six tests fail: cross-customer list 404, unknown/malformed parity (the malformed id raised a server error), branch scope, cross-customer restore 404, unknown-id parity, and Branch Manager restore of a main-clinic note. The 5 that pass are the preserved-behaviour tests.
- `virt/bin/python manage.py test apps.clinical_templates --noinput` → Ran 53 tests, OK (42 existing + 11 new).
- `virt/bin/python manage.py test apps.records --noinput` (R-27) → Ran 35 tests, OK.
- `virt/bin/python manage.py check` → System check identified no issues (0 silenced).
- `virt/bin/python manage.py makemigrations --check --dry-run` → No changes detected. A RuntimeWarning says the migration-history consistency check could not connect: the scratch database name does not exist, by design.
- Manual: none (the web app has no screen for archived notes).

**Known limitations / unresolved issues:**
- Not committed or deployed; production stays exposed until it is.
- No post-deployment check yet.
- The other clinical-note actions were not re-audited here, but they already go through `get_object()`, which uses `get_queryset()`.
**Regression risks:**
- branch-restricted users now see fewer archived notes (intended);
- any script that relied on restoring another customer's notes;
- the scope helper is shared by the active list, which is covered by `ActiveListUnchangedTests` and the existing 42 tests.

## 2026-12-07 — Performance audit (read-only): re-verification, new findings F-28 to F-47, SEC-26

**Status:** Proposed (analysis only; nothing implemented)
**Module / feature:** Performance → whole application (backend, database, frontend, API, production). Security → clinical notes (SEC-26, found during the audit)

**Original behavior:** Unchanged. The 2026-12-04 audit (F-01 to F-27) was the latest performance analysis, and only its Phase 0 had been implemented.
**Problem / requirement:** The owner started the performance optimisation phase. They asked for a comprehensive read-only audit delivered as `docs/development/PERFORMANCE_AUDIT.md`:
- ten required sections;
- for every finding: the file, the function or component, the evidence and a recommended solution;
- confirmed problems kept apart from potential issues that need production profiling;
- no implementation before review.
**Reason for the change:** Re-check the earlier findings against `c07e8d3`, add what the first audit missed, and give one ranked list and one step plan.

**Files modified:**
- `docs/development/PERFORMANCE_AUDIT.md` (new): the audit.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`:
  - header;
  - §1: SEC-26 bullet, performance bullet, R-29 next to task 2;
  - §5: SEC-26 row, and the scoping note;
  - §6: audit entry;
  - §7: re-verified and re-ranked; the 2026-12-06 table marked Superseded, and its "1 `next`" count corrected to 6;
  - §10: R-29 card, and the new findings mapped onto existing tasks;
  - §13: owner decisions and checks.
- `docs/development/ARCHITECTURE.md`:
  - R-27 status corrected: it said "uncommitted and not deployed", now committed and pushed (owner-reported), old wording marked Superseded;
  - SEC-26 noted beside the clinic-scoping text;
  - new audit facts (reminder triggers, synchronous email, shared Redis, no compression or cache headers, PDFs in requests);
  - unused packages noted.
- `docs/development/performance-audit/PERFORMANCE_AUDIT_FINDINGS.md`: one line pointing to the new audit.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- **Finding ids** continue the 2026-12-04 series. F-01 to F-27 keep their ids and were re-checked: F-01 and F-03 are still fixed, and the rest are still present. F-28 to F-47 are new.
- **Ranks:** Critical, High, Medium and Low replace P0 to P3. Six ranks changed: F-05, F-07, F-20, F-22 and F-23 to Medium, and F-17 to Low. F-22 and F-23 now match SEC-12.
- **Counts:** 1 Critical (F-02, lists that stop at the first page), 12 High, 20 Medium and 12 Low; 2 already fixed.
- **Tasks:** new findings join existing roadmap tasks (R-05, R-08, R-11, R-12, R-18, R-19, R-21, R-24). The only new task is R-29.
- **SEC-26** (High, code review, not reproduced):
  - archived clinical notes can be listed across clinics by patient id, and any clinic's Owner can restore another clinic's archived note;
  - the note text is withheld from other clinics (the serializer checks the clinic family), but the patient name, appointment details, body-chart annotations and the author's contact details are returned;
  - proposed fix: R-29, before optimisation work.
- **Also recorded:** 23 non-test uses of the UTC date (`timezone.now().date()`) as "today", the notification badge counting the whole clinic, arrivals ignoring branch restrictions, and the reminder webhook accepting its secret in the URL (audit §1.1).
- **Not done:** no database touched, no `.env` read, no production requests, no source or configuration change, no new dependency, no migration, no Git command other than `git status`.

**Tests executed:**
- `rsync -a --exclude '.env*' --exclude 'node_modules' --exclude 'dist' frontend/ <scratch>/fe/`, then `npx vite build --outDir <scratch>/dist --emptyOutDir` in that copy (`node_modules` linked to the repository's) → `✓ built in 6.64s`, with the chunk-size warning. Results:
  - main chunk: 5,551,131 bytes (1,475,778 with gzip level 9);
  - 39 JavaScript files: 6,205,644 bytes;
  - CSS: 270,131 bytes (44,665 gzipped);
  - 180 images: 14,803,658 bytes;
  - 68 font files: 1,022,508 bytes.
  The scratch copy and its output were deleted afterwards.
- A read-only static scan (an `ast` script run with `python3 -I`, scratch folder) over `backend/apps` → 30 serializer-method and 37 loop candidates, each checked by hand.
- No backend tests were run (no code changed). The query counts quoted come from the 2026-12-04 scratch measurements and were not re-run.
- Manual: none.

**Known limitations / unresolved issues:**
- No production numbers yet.
- Owner checks are listed in audit §8: region, schedulers, Redis policy, edge compression and asset cache headers.
- SEC-26 has not been reproduced.
- The CORS preflight default (one day) comes from the django-cors-headers documentation, not from an installed copy.
**Regression risks:** None (documentation only).

## 2026-12-07 — R-26 Cloudinary work deferred (owner decision)

**Status:** Pending (deferred; no work scheduled)
**Module / feature:** Security → patient file storage and delivery (Cloudinary)

**Original behavior:** Unchanged. Patient files remain public `upload`-type assets.
**Problem / requirement:** The owner decided to skip the remaining Cloudinary work for now and confirmed three facts: a Free plan, a personal account, and one API key in the backend `.env`.
**Reason for the change:** Owner prioritisation.

**Files modified:**
- `docs/development/security/CLOUDINARY_FILE_SECURITY_AUDIT.md`: new §11.0 (confirmed facts, consequences, the deferral, no-code steps); §11 status, checklist items 1 and 3, the header and the closing note updated, with the old wording marked Superseded.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: R-26 card and R-26a status marked deferred.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- R-26 is deferred. Findings AF-01 to AF-15 (SEC-22, SEC-24, SEC-25) stay open in production.
- Free plan: token-based access is not available. When R-26 resumes, the choice is between the backend proxy and `private_download_url`.
- Recommended no-code steps:
  - two-factor sign-in on the Cloudinary and email accounts;
  - separate production and local API keys;
  - keep `.env` out of backups and shared folders;
  - move to a company-owned account when R-26 resumes.

**Tests executed:** None. `.env` was not read; no Cloudinary access.

**Known limitations / unresolved issues:**
- The PDF/ZIP delivery setting, folder mode, file counts and whether Render uses the same key were not checked.
- Free-plan limits and terms for commercial use were not reviewed.

**Regression risks:** None (documentation only).

## 2026-12-07 — R-26a Cloudinary security verification (documentation review, owner checklist)

**Status:** Superseded (2026-12-07, see "R-26 Cloudinary work deferred"). It was Pending, with the owner's dashboard answers outstanding.
**Module / feature:** Security → patient file storage and delivery (Cloudinary)

**Original behavior:** Unchanged: patient files are public `upload`-type Cloudinary assets (see the audit entry below).
**Problem / requirement:** R-26a asks for verification of the real account configuration (plan, access, folder mode, strict delivery, PDF and DOCX restrictions, patient file counts) and test-account checks (public access, signed URL expiry, protected PDF preview, file names after rename).
**Reason for the change:** Claude has no console access. The owner chose to run the dashboard checks personally from a checklist and to skip the test account. The documentation answers were recorded so that the R-26b delivery decision can be made with the evidence available.

**Files modified:**
- `docs/development/security/CLOUDINARY_FILE_SECURITY_AUDIT.md`:
  - new section 11 (R-26a record): vendor-documented answers, the owner checklist, unresolved questions, next steps and sources;
  - new evidence label "Vendor-documented";
  - section 4.3, AF-14, the suffix note, the R-26a plan and the recommendation updated.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: R-26a status added.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- Owner decision (2026-12-07): no disposable test account. The owner performs the dashboard checks.
- Documented: `upload` assets are public by default. Free accounts block PDF and ZIP delivery unless the setting is on. Token access needs the Advanced plan and support enablement. `private_download_url` is served from the API host, defaults to one hour and is not CDN-cached. Rename keeps the old `display_name` in the documented example.
- Proposed, awaiting approval: R-26b uses a backend proxy for patient documents, because inline PDF preview through `private_download_url` could not be tested.

**Tests executed:**
- None. No connection to Cloudinary (production or test), no API calls, no database access. Documentation read on 2026-12-07; the sources are listed in audit §11.5.

**Known limitations / unresolved issues:**
- Every production setting and count remains Unverified until the owner reports them.
- The questions in audit §11.3 (the `sign_url` bypass of the PDF block, DOCX coverage, inline PDF preview, name retention after rename, invalidation time, rate limits) need a test account or a staged R-26b check.

**Regression risks:** None (documentation only).

## 2026-12-07 — R-26 Cloudinary file security audit (read-only)

**Status:** Proposed
**Module / feature:** Security → patient file storage and delivery (Cloudinary)

**Original behavior:** Patient files (case documents, attachments, letter PDFs, patient photos, report files, support screenshots) are uploaded to Cloudinary with the default public delivery type. The API returns raw or permanently signed URLs.
**Problem / requirement:** Owner-requested read-only audit for R-26: inventory every upload and delivery path, the security controls, the vulnerabilities with source references and risk levels, the remediation and a detailed R-26a to R-26e plan.
**Reason for the change:** It extends the 2026-12-06 investigation into a complete inventory and an implementation-ready plan before any code change.

**Files modified:**
- `docs/development/security/CLOUDINARY_FILE_SECURITY_AUDIT.md`: new audit, sections 1 to 10 plus the recommendation.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`: R-26 card links the audit and its new findings. R-27 status, next steps and the task table now say committed (`c07e8d3`) and pushed (Owner-reported), deployment not confirmed. The old wording is marked Superseded.
- `docs/development/security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md`: §15 status corrected the same way; links the audit.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- A file is not treated as private because its URL is hard to guess. Only checks made when the file is fetched count.
- Proposed target: authenticated Cloudinary assets with UUID public IDs, and short-lived links issued only for rows in the R-27 clinic-scoped querysets. The mechanism (`private_download_url` or token access) is decided after R-26a. The backend proxy is the fallback. Clinic logos and service images stay public.
- New findings, all Code-inspected:
  - the support attachment API returns the raw URL beside its authorized download (AF-06);
  - patient photos are public (AF-07);
  - uploaded file names are kept in public IDs (AF-05);
  - the letters API returns an unsigned PDF URL (D3);
  - the outcome email attachment is named after the patient (AF-12);
  - Cloudinary may keep original file names after a rename (AF-14, Unverified).

**Tests executed:**
- None. Read-only code review. The evidence labels refer to the 2026-12-06 offline SDK and scratch-backend runs recorded in the investigation.
- No connection to Cloudinary, production or any database. `.env` was not read.

**Known limitations / unresolved issues:**
- Real-account behaviour, plan features, folder mode and asset counts are Unverified (R-26a owner checks).
- Writers for clinic logos and service images were not traced in detail.
- The pattern searches (logging, Android, frontend consumers) are not exhaustive proofs.

**Regression risks:** None from this entry (documentation only). For the later implementation: document preview and download, the letter email attachment, patient and portal photos, the support attachment download, and previously shared links (they break by design).

## 2026-12-06 — R-27: tenant isolation for attachments, reports and legacy clinical notes

**Status:** Implemented in the working tree and tested on a scratch database. Not committed, not deployed.
**Module / feature:** Records API (`/api/attachments/`, legacy `/api/clinical-notes/`) and stored reports (`/api/reports/`).

**Original behavior:**
- `AttachmentViewSet`, `ReportViewSet` and the legacy `ClinicalNoteViewSet` returned **every clinic's rows** when the caller was an Owner, so one customer's Owner could list, retrieve, PATCH, PUT, DELETE and sign another customer's records.
- `AttachmentSerializer` accepted any patient, so any signed-in user could attach a file to another customer's patient.
- The note and report serializers accepted any clinic, patient, appointment, practitioner or user.
- `?appointment=` on legacy notes was ignored.
- Reproduced in the [Cloudinary investigation](security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) (SEC-23, SEC-24).

**Problem / requirement:** Owner-approved R-27. Isolate unrelated customers while keeping each Owner's access to their own clinic family (main clinic and branches).
**Reason for the change:**
- Reuse the existing clinic-family rule (`User.get_managed_branches()`, the set appointments and billing use) instead of a new permission framework.
- Refuse foreign references by limiting the serializer field querysets, so a foreign ID fails exactly like an unknown one, before anything is saved.

**Files modified:**
- `backend/apps/common/clinic_scope.py` (new): `record_clinic_scope`, `user_clinic_family`, `limit_related_fields`.
- `backend/apps/records/views.py`: scoped querysets for legacy notes and attachments; `ClinicalNoteFilter` with `appointment`.
- `backend/apps/reports/views.py`: scoped queryset for stored reports.
- `backend/apps/records/serializers.py`: scoped related fields for notes and attachments.
- `backend/apps/reports/serializers.py`: scoped related fields for reports.
- `backend/apps/records/test_r27_tenant_isolation.py` (new): 20 regression tests.
- Docs:
  - `FEATURES.md`: the outcome-measures limitation line, old text marked Superseded;
  - `ARCHITECTURE.md`: the clinic-scoping note;
  - `PROJECT_STATUS_AND_ROADMAP.md`: SEC-23, SEC-24, R-27, new R-28;
  - `security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md`: §15 follow-up.

**Frontend changes:** None.
**Backend changes:**
- Owners: own clinic family only.
- Other roles: own clinic (unchanged).
- Write-side references limited to the same scope or the same customer.
- The appointment filter works.
**Database / migrations:** None (`makemigrations --check --dry-run`: No changes detected).
**API / data contract:**
- Response shapes are unchanged.
- Foreign IDs now give 404 (detail routes) or 400 "Invalid pk … does not exist" (references in a body).
- `?appointment=<id>` now filters: unknown or foreign IDs give an empty list, and a non-numeric value gives 400.

**Business rules & decisions:**
- An Owner's scope is the clinic family from `get_managed_branches()`, which includes **active, non-deleted** branches only (as in appointments and billing).
- Staff and Branch Managers keep their own clinic on these endpoints and are not widened to the family. Their attachment write scope equals their read scope.
- Owner self-registration (`register-admin`) is untouched and tracked separately (R-28).
- No Cloudinary, file-type or file-size change.

**Tests executed** (scratch settings: `backend/.env` not read; test database `test_pms_scratch_r27`; in-memory storage; `REDIS_URL=` empty; one app per command from `backend/`):
- `python manage.py test apps.records`:
  - before R-27 (`git archive HEAD` copy): Ran 15, OK;
  - with R-27: **Ran 35, OK**.
- The new test module on the HEAD copy (unfixed code): Ran 20, **FAILED (failures=53)**. 16 of the 20 tests fail without the fix; the 4 that pass check unchanged behaviour.
- Related apps with R-27, all OK:

  | App | Tests |
  |---|---|
  | `apps.common` | 35 |
  | `apps.appointments` | 30 |
  | `apps.patients` | 146 |
  | `apps.accounts` | 183 |
  | `apps.clinical_templates` | 42 |
  | `apps.letters` | 27 |
  | `apps.billing` | 27 |
  | `apps.reports` | 0 (none exist) |
  | `apps.clinics` | 0 (none exist) |

  No pre-existing failures seen.
- `python manage.py check`: no issues.
- `python manage.py makemigrations --check --dry-run`: No changes detected.
- `git diff --check`: clean.

**Known limitations / unresolved issues:**
- Production row counts for these tables are unknown.
- No browser test, because the web app does not call these endpoints.
- Cloudinary findings (SEC-22, SEC-25), upload checks (SEC-14) and self-registration (R-28) remain open.

**Regression risks:**
- An Owner who relied on records of an inactive or deleted branch of their own family no longer sees them.
- Staff can no longer attach to patients outside their own clinic.
- Any external script that used an Owner token to read other customers' data now gets 404, which is intended.

## 2026-12-06 — Cloudinary patient file security investigation (and cross-clinic Owner access)

**Status:** Proposed. Investigation and documentation only; no application code, configuration, dependency, migration, Cloudinary setting or production data changed.
**Module / feature:** Media storage (Cloudinary); patient documents, attachments, letter PDFs, patient avatars, reports; record API authorization.

**Original behavior:** SEC-22 / R-26 recorded, from code reading only, that patient files on Cloudinary might open for anyone with the URL.
**Problem / requirement:** The owner asked for:
- the full file lifecycle;
- evidence for each claim;
- delivery options compared;
- a migration design for existing files that also removes patient names from public IDs;
- a regression test plan.
**Reason for the change:** To decide the protection design on evidence, and to find any authorization gap that would make file protection moot.

**Files modified:**
- `docs/development/security/CLOUDINARY_FILE_SECURITY_INVESTIGATION.md`: new. Findings CF-01 to CF-24 with evidence labels, exact commands and results, delivery options, architecture, lifecycle rules, folder-mode-aware inventory, migration manifest and order, risks, owner checks, regression plan.
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md`:
  - SEC-22 refined;
  - SEC-23 (Critical), SEC-24 (High) and SEC-25 (Medium) added;
  - R-27 added as P0;
  - R-26 split into R-26a to R-26e;
  - next-tasks table, infrastructure row and owner decisions updated;
  - old text marked Superseded.
- `docs/development/ARCHITECTURE.md`: "At rest" row extended with the verified storage behaviour; "clinic scoping holds" qualified for the three unscoped endpoints.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- The Owner's intended scope is the clinic family (`User.get_managed_branches`, `Clinic.get_all_branches`). The R-27 fix should use it; the owner confirms.
- `sign_url=True` is not time-limited access (permanent, deterministic signature). The target is authenticated assets plus short-lived links issued after queryset authorization; the mechanism is chosen after a disposable-account test (R-26a).
- Shared assets are reference-counted. Nothing is destroyed until the owner and privacy contact set retention and orphan rules.
- Production counts and any real-account check need separate owner authorization.

**Tests executed:**
- **Step 1, offline SDK proof:** `backend/virt/bin/python -I step1_offline_sdk.py` (fake credentials; socket-level network guard proven to block). Exit 0. Upload options without `type`; unsigned and permanent-signature URL shapes; `private_download_url` per-call signature with `expires_at`; token URL construction; `rename` with `to_type`; `destroy` without `type`; inventory call shapes; server reads via the public URL.
- **Step 2, scratch reproduction** on `pms_scratch_cloud` (in-memory spy storage, `REDIS_URL=` empty, `.env` not read): `manage.py migrate` exit 0; `virt/bin/python -I step2_scenarios.py` exit 0. Results:
  - Owners of two synthetic clinics list, retrieve, PATCH and DELETE each other's attachments, reports and legacy notes;
  - a foreign-patient attachment write is saved by an Owner and by staff;
  - the `appointment` filter is ignored;
  - case documents and letters are correctly scoped;
  - 20 storage saves, 0 deletes across every delete and replace path;
  - letter edit does not regenerate the PDF; `replicate` returns 500.
  The first run used the wrong letters path (`/api/letters/` returns 404; the route is `/api/letters/letters/`) and was discarded.
- **Safety:** `pms_DB` and `pms_Trial_DB` write counters identical before and after; scratch database dropped; scratch scripts deleted.

**Known limitations / unresolved issues:**
- Not tested, by design: the real Cloudinary account's behaviour (whether unsigned URLs are served, expiry and token enforcement, folder mode, plan features) and production counts.
- Owner self-registration was confirmed by code reading only.
- Out-of-date notes flagged, not edited: FEATURES.md and `features/letter-templates.md` list `/api/letters/generate/` (actual `/api/letters/letters/generate/`); FEATURES.md mentions only notes and attachments as cross-clinic for Owners.

**Regression risks:** None (documentation only). For the proposed work, see the investigation §13 and §14.

## 2026-12-06 — Project status review: security and performance reconciled into one roadmap

**Status:** Proposed. Analysis and documentation only; no application code, configuration, dependency or database change.
**Module / feature:** Whole system: security, performance, release status.

**Original behavior:** Status was spread across the performance audit, the authentication plan, the print remediation documents and the CHANGELOG. Each had its own priorities and order.
**Problem / requirement:** The owner asked for:
- one accurate picture of what is implemented, committed, pushed and deployed;
- the remaining security and performance risks;
- one technically justified roadmap;
- Phase 1 readiness.

**Reason for the change:** To prevent duplicated or out-of-order work, and to record what is verified and what is only reported.

**Files modified:**
- `docs/development/PROJECT_STATUS_AND_ROADMAP.md` — **new**, the primary status reference:
  - architecture summary;
  - per-task release status (planned through verified in production);
  - 22 security risks with severity and evidence type;
  - performance findings ranked, split into measured and unmeasured;
  - roadmap R-01–R-26 with P0–P3;
  - testing rules, infrastructure needs, owner decisions, release and rollback strategy.
- `CLAUDE.md` — documentation table lists the new file.
- `docs/development/ARCHITECTURE.md` — security section links to it; new code-review notes on web app headers, CORS origins and public Cloudinary delivery of patient files.
- `docs/development/performance-audit/EXECUTIVE_SUMMARY.md`, `PERFORMANCE_AUDIT_FINDINGS.md`, `OPTIMIZATION_ROADMAP.md` — dated re-verification and a pointer; sequence superseded by the unified roadmap.
- `docs/development/performance-audit/PHASE_1_PREPARATION.md` — Phase 0 entry item ticked (deployed); the log-access rule and decision 7 marked Superseded.
- `docs/development/security/2026-12-04-log-privacy-assessment.md` — time-sensitive note: pre-deployment log lines expire under Render retention; the evidence decision must come first.
- `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md` — one contradictory "neither is deployed" note superseded; section 4 marked historical; section 16 points to the unified order.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions** (all Proposed, for the owner):
- **Next five:**
  1. Verify the 2026-12-06 deployment, settle the log evidence and send the clinic notice (owner).
  2. A1 tab guard (Critical account switch).
  3. Complete lists (calendar and notes).
  4. B3 then B2 (server session controls).
  5. Phase 1 instrumentation and baseline.
- **Two tracks can run in parallel:** security (A1, B3/B2) and correctness/performance (lists, Phase 1).
- **New findings from this review** (code review, not reproduced):
  - SEC-22 (High): patient files on Cloudinary use public delivery.
  - SEC-08 (Medium): no CSP or security headers for the web app, with tokens in `localStorage`.
  - SEC-13 and SEC-14: public endpoints and upload paths are not yet reviewed.
  - SEC-16, SEC-17, SEC-21 (Low): HSTS, production CORS origins, `/admin/`.
- **Time-sensitive:** the privacy contact's evidence decision on pre-2026-12-06 logs (R-02).

**Tests executed:**
- **Read-only Git checks:**
  - `git status --short --branch` → `main...origin/main`, only `?? .claude/settings.json`;
  - `git log` → `aa5efb5` on top;
  - `git ls-remote <repo> refs/heads/main` for both repositories → `aa5efb5` (8:03 PM).
- `git diff --stat 7d8fddd..HEAD` on code paths → only Phase 0, Release 1, the session refresh fix, A3a and B1 areas changed since the audit.
- **Code spot checks** (`grep`):
  - `lazy(` 0 in `App.tsx`; no `Outlet`; Google Fonts in `index.html`;
  - calendar `page_size: 200` with `max_page_size = 100`; 85 `.results` against 1 `next`;
  - no change check in autosave; one note serializer;
  - no `transaction.atomic` or `select_for_update` in appointments or `adjust_stock`;
  - middleware still authenticates the JWT;
  - no `SECURE_HSTS_SECONDS`; `vercel.json` rewrite only;
  - 38 `AllowAny` uses in 5 modules;
  - no private or authenticated Cloudinary delivery type.
- **Test counts read from the files:** Release 1, 63 backend test methods (9 + 21 + 33); B1, 18.
- **No test suite was run** (no code changed). Production was not accessed.

**Known limitations / unresolved issues:**
- Deployment is owner-reported; nothing was verified in production.
- RBAC, public endpoints, uploads, Redis and PostgreSQL exposure, backups and the Android app are listed as not assessed.

**Regression risks:** None (documentation only).

## 2026-12-06 — Deployed: Phase 0, print security Release 1, A3a and B1 (same evening)

**Status:** Deployed 2026-12-06 (owner-reported; both GitHub repositories verified at `bee4b4e`). Production was not accessed or tested by Claude. Render's isolation level **Requires production confirmation**.
**Module / feature:** Release record: authentication, printing, performance audit Phase 0.

**Original behavior:** Production ran the code at `7d8fddd` (2026-11-30). The work below was committed locally only.
**Problem / requirement:** The owner organized the uncommitted work into separate commits, ran every Git command personally, then pushed and deployed.
**Reason for the change:** Not a code change; this entry records what was deployed and how, because the order differed from the planned rollout.

**Files modified:**
- **Commits** (all by the owner on `main`):
  - `b24bd8b`: Phase 0, its follow-up documents and the 2026-11-30 History fix (committed 2026-12-05);
  - `5f561be`: print security Release 1 and the session refresh fix (24 files);
  - `3cf4149`: A3a (3 files);
  - `ffb9351`: documentation (8 files);
  - `bee4b4e`: B1 (3 files).
- **This entry and the status updates:** every "not committed / not deployed" note for these tasks is marked Superseded, in the CHANGELOG, FEATURES, ARCHITECTURE, the authentication plan (new section 8.5), the print remediation documents and the Phase 0 documents. ARCHITECTURE now records the two-repository deployment.

**Frontend changes:** None in this entry.
**Backend changes:** None in this entry.
**Database / migrations:** None. No deployed commit contains a migration.
**API / data contract:** None beyond the entries below.

**Business rules & decisions:**
- **Deployment setup** (owner-confirmed): the same codebase is pushed to two GitHub repositories. The backend deploys on Render from `cosdevsph/PMS` (GitHub reports it moved to `elpisoft/PMS`). The frontend deploys on Vercel from `jeremiahpantaras/PMS`.
- **What actually happened:**
  - The backend repository received Release 1, the docs and B1 within about a minute (6:45–6:46 PM).
  - The frontend repository followed a few minutes later. Both were at `bee4b4e` at 6:58 PM.
- **Departures from the planned rollout** (plan 8.3):
  - A3a and B1 went live together, not a day apart.
  - Render's isolation level was not confirmed first.
  - B1 may have run briefly with the 2026-11-30 frontend.

**Tests executed:**
- `git ls-remote <repository> refs/heads/main`, both repositories, 6:58 PM → `bee4b4e`.
- The Release 1 commit, exported with `git archive 5f561be` into a scratch folder: `npm test` → 21 tests, 21 pass; `npm run build` → exit 0; no A3a code present.
- The A3a commit's three files are byte-identical to the working files that passed 31 of 31 (2026-12-06).
- A scan of `git diff b24bd8b bee4b4e` for token-, key- and connection-string-shaped text → 0 matches.
- **Not run:** any check against production.

**Known limitations / unresolved issues:**
- **Requires production confirmation:** Render's isolation level (plan 8.3, Task B).
- The Release 1 deployment checklist's post-deployment checks were not recorded as done.
- Whether Render's new log lines are free of contact details (Phase 0) was not checked.
- `.claude/settings.json` (a Claude Code permission file) is untracked and deliberately not committed.

**Regression risks:**
- Tabs left open from before the deployment can be signed out once at their first token expiry; a reload fixes it.
- If the isolation level is not READ COMMITTED, the losing refresh of a race returns 500. If so, revert B1 (`git revert bee4b4e`, then push to both repositories) until it is fixed.
- Watch for unexpected sign-outs and 500s on `/api/auth/token/refresh/` over the next day.

## 2026-12-06 — Authentication hardening A3a: a tab that loses a refresh race waits for the other tab's token

**Status:** Implemented in the working tree and tested. ~~Not committed, pushed or deployed. It must be committed after Release 1.~~ Superseded (2026-12-06): committed as `3cf4149` after Release 1 (`5f561be`) and **deployed 2026-12-06**, together with B1 (see the deployment entry above). B1, the backend refresh logic, database settings and dependencies are unchanged. F1 (account switch) is **not** fixed.
**Module / feature:** Authentication → silent session refresh in the browser (request path and page load).

**Original behavior:**
- **Request path** (`lib/axios.ts`): a refused refresh (400, 401, or a 200 without an access token) signed the tab out at once, unless another tab's newer refresh token was already stored at that moment. `endSession()` then removed `access_token`, `refresh_token`, `user` and `auth-storage` for every tab.
- **Page load** (`store/auth.store.ts`): `silentRefresh()` returned `null` on any error, and `verifyAuth()` then called `logout()`, again clearing every tab.

**Problem / requirement:** The B1 pre-deployment verification (entry below) found that B1 cannot deploy on its own. When two tabs refresh at once, B1 refuses the loser with 401, and the loser's 401 can arrive before the winner's new token is visible to it. The loser then deleted the winner's token and signed every tab out: 19 of 30 rounds in Firefox, and 28 of 30 page-load rounds. The approved brief asked for A3a, scoped to the two frontend files:
- a losing tab waits up to about 3 s for another tab's newer token before signing out;
- a newer token is never deleted;
- existing behaviour is otherwise kept.

**Reason for the change:** It is the smallest frontend change that makes B1 safe for open tabs (plan 8.3, Task D). It needs no Web Locks, BroadcastChannel or backend change, and it works with the refresh view production runs today.

**Files modified:**
- `frontend/src/lib/axios.ts`:
  - new exports `REFRESH_HANDOFF` (`graceMs` 3000, `pollMs` 100), `isRefreshTokenReplaced(refused)` and `waitForRefreshTokenReplacement(refused)`;
  - the response interceptor waits after a refused refresh, then retries with the newer token or ends the session;
  - `endSession(refused)` clears nothing if a newer refresh token is stored.
- `frontend/src/store/auth.store.ts`:
  - `silentRefresh()` waits after a refused refresh (400/401); after any other error it checks once without waiting;
  - if another tab stored a newer pair, it returns that tab's access token, so `verifyAuth()` carries on instead of calling `logout()`;
  - one import added.
- `frontend/tests/session-refresh.test.mjs`:
  - 10 new tests;
  - a fake `storage` event and `sessionStorage`;
  - the real store loaded for the page-load path;
  - timers that play "the other tab" are cancelled between tests.
- `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md`:
  - new section **8.4** (audit, changes, tests, browser results, F1, risks, deployment readiness, cleanup);
  - header status;
  - F3 and F10 rows;
  - the A3 and B1 status and dependency rows;
  - the order row in section 16;
  - the A3a notes in 8.3 Task D and section 18 are marked Superseded.
- `docs/development/FEATURES.md`, `docs/development/ARCHITECTURE.md` — updated in place (below).
- `docs/development/CHANGELOG.md` — this entry. In the verification entry below, "A3a (Proposed, not built)" and "Not tested: A3a itself" are marked Superseded.

**Frontend changes:**
- **The wait.** It ends with `true` as soon as the stored refresh token differs from the refused one. It ends with `false` when the 3 s grace period runs out, or at once when the tokens are removed (a sign-out in another tab). It listens for the `storage` event and also re-reads every 100 ms, because a write can be visible before its event arrives, or the other way round.
- **No visible change** when nothing races. A genuinely refused session still signs every tab out, about 3 s later than before.

**Backend changes:** None. B1's files are byte-identical (SHA-256).
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- **Grace period 3 s, re-read every 100 ms.** The longest wait measured was 1.01 s, with the winner's answer deliberately held 1 s.
- **A removed token means "signed out elsewhere".** The wait then ends at once and never adopts a token stored afterwards. So a sign-out followed by another user's sign-in during the wait ends the session instead of switching user.
- **Only a refusal waits.** On page load, a network or server error does not wait. It checks once for a newer token: if one is stored, the tab uses it; if not, the tab signs out as before.
- **Unchanged on purpose:**
  - one refresh at a time per tab, and one refresh call per tab per expiry (no Web Locks; that is full A3);
  - a network error on the request path keeps the session;
  - the Sign out button and every other sign-out;
  - F1, F4, F5 and F7.

**Tests executed:**
- `npm test` (from `frontend/`):
  - before the change: 21 tests, 21 pass;
  - after: **31 tests, 31 pass, 0 fail**.
- **Mutation check:** the 31 tests run against the two source files as they were before A3a (copied back temporarily, then restored and compared byte for byte) → 23 pass, **8 fail**. The 8 failures are exactly the A3a behaviours.
- `npm run build` → exit 0.
- `npm run lint` → 515 problems, the same total as before. The changed files have only the pre-existing `no-explicit-any` in `auth.store.ts`.
- `DB_NAME=pms_scratch_a3a REDIS_URL= ./virt/bin/python manage.py test apps.accounts --noinput` (from `backend/`) → **Ran 183 tests, OK**, including B1's rotation tests.
- **Browsers** (scratch copy, synthetic Owners X and Y, `DEBUG=False`; Chrome for Testing, Brave and Firefox Developer Edition, headless): 40 runs and 324 rounds, 0 harness errors after one run was repeated (a lost DevTools connection). Full table in plan 8.4. A3a against B1, global sign-outs in Chrome / Brave / Firefox:
  - simultaneous refresh in two tabs, 30 rounds each: **0 / 0 / 0** (Release 1 against B1: 0 / 1 / 19);
  - Firefox, both tabs in one window: **0 of 30** (was 23);
  - both tabs reloading together, 10 rounds each: **0 / 0 / 0** (was 9 / 9 / 10);
  - the winner's answer held 1 s, 6 rounds each: 0 (was 1 / 1 / 3); the losers waited 1004–1011 ms.
- **Other A3a-against-B1 scenarios:**
  - staggered refresh, background tab and single tab: unchanged, all fine;
  - B1 left one live refresh token in all 219 measured rounds.
- **Genuinely refused session** (tokens revoked on the server): every tab signed out in every round. Storage was cleared 2995–3025 ms after the refusal, and `/login` reached within 3.47 s.
- **A3a against the stock refresh view** (production today): 0 sign-outs in 10 simultaneous rounds and 10 reload rounds per browser. A refused session signed out at about 3 s. Single tab fine.
- **F1 (account switch):** reproduced unchanged in all three browsers. Owner X's name stays on screen next to clinic Y's patient, and 10 of 10 requests succeed with Y's token.
- **Cleanup** (6:16 PM):
  - scratch servers and browsers stopped; the scratch database dropped;
  - the signing key, synthetic accounts, builds, profiles and media deleted;
  - `pms_DB` and `pms_Trial_DB`: inserted, updated and deleted rows and rollbacks identical at 5:10 PM and 6:16 PM;
  - `shasum -a 256 -c` on 38 files → 36 OK; the 2 that differ are the files changed here;
  - `package.json`, the lockfile and B1's files are unchanged, and `npm ls axios` → 1.13.3.
- **Not run:** `manage.py check` and `makemigrations --check`, because no backend code changed.

**Known limitations / unresolved issues:**
- **F1 (Critical) is not fixed.** Its root cause, that nothing resets a tab when another user signs in, is untouched. That is A1.
- **Two refresh calls per expiry remain** when two tabs expire together, one per tab. The losing call shows as a 401 in the server's logs. Full A3 removes it.
- **A slow winner.** If the winning tab takes longer than 3 s to store its tokens, the loser still signs every tab out. This was not seen.
- During the wait, new requests in the losing tab can send further refresh calls that are also refused. These are harmless 401s: 2, at most 3, per tab in the refused runs.
- **Not tested:** Safari, Edge, mobile browsers, more than two tabs, tabs restored at browser start-up, and production network timing.
- The browser harness and results remain only in the session's scratch folder, which is not durable.

**Regression risks:**
- **Older frontends.** A tab still running an older frontend has no hand-off, so B1 must not deploy until A3a has been live for about a day. Rollout: Release 1 → confirm READ COMMITTED on Render → A3a → B1.
- **Slower sign-out.** A revoked or expired session reaches `/login` about 3 s later than before, and the requests that met the 401 wait that long.
- **Re-check after deploying:** sign-in, sign-out, the first refresh after expiry, and two tabs open at once.
- **Rollback:** revert the three frontend files to their Release 1 versions. No backend, data or configuration change.

## 2026-12-06 — B1 pre-deployment verification: multi-tab compatibility, isolation level, error handling

**Status:** Proposed — verification only, no application changes. B1 stays implemented in the working tree only (~~not committed, pushed or deployed~~ Superseded (2026-12-06): B1 was deployed together with Release 1 and A3a, not a day after A3a; see the deployment entry above). **B1 is not safe to deploy on its own** (see below). B2, B3 and the cross-tab work were not started.
**Module / feature:** Authentication → refresh-token rotation (`POST /api/auth/token/refresh/`) with the browser session refresh.

**Original behavior:** B1 (entry below) makes a refresh token single-use: of several simultaneous refreshes, one succeeds and the others get 401. Its effect on open browser tabs, the production isolation level and its error paths had not been measured.
**Problem / requirement:** The brief "B1 pre-deployment verification": before B1 is approved for production,
- verify how the existing frontend reacts when a losing tab gets 401 after another tab refreshed;
- check the PostgreSQL isolation level with read-only SQL only;
- review B1's error handling;
- decide whether B1 can deploy independently.

No B2, B3 or cross-tab work; no production configuration, schema, dependency or deployment change.
**Reason for the change:** Not applicable; nothing was changed. Results are recorded so that the deployment decision rests on measurements.

**Files modified:**
- `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md`:
  - header status;
  - new section **8.3** (setup, results, isolation checks for the owner, error-handling review, rollout decision, cleanup);
  - 8.2: these notes are corrected and marked Superseded: the "`DEBUG` off" claim for the HTTP race; "Frontend interaction (Suspected)"; the isolation check; the deleted-user 500 (now reproduced); and the CLAUDE.md test note;
  - section 5: F3 updated, and a new F10 (tabs loading at the same moment);
  - status and order rows in sections 1, 14 and 16;
  - "Not tested" (18).
- `docs/development/ARCHITECTURE.md` — Authentication row: B1's deployment dependency and the page-load result.
- `docs/development/FEATURES.md` — authentication section:
  - the known issue about simultaneous refresh now carries the measured results, including page load (the "Suspected, not measured" text is marked Superseded);
  - the business rule notes that B1 waits for A3a;
  - "Last verified" updated.
- `docs/development/CHANGELOG.md` — this entry. In the B1 entry below, the frontend-interaction, isolation and CLAUDE.md notes are marked Superseded.
- `CLAUDE.md` — the out-of-date note about the failing print-note test is corrected. The test fails without the Release 1 print fix and passes with it: on the `HEAD` copy, 9 tests with 1 error in that test; on the working tree, 42 tests OK (both 2026-12-06).
- `docs/development/performance-audit/REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md` — the same test note is marked Superseded.

**Frontend changes:** None.
**Backend changes:** None. B1's files are byte-identical before and after (SHA-256).
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- **B1 is not safe to deploy on its own** (Proposed decision, for the owner):
  - With the Release 1 frontend, a simultaneous refresh in two tabs ended the session in every tab in 19 of 30 rounds in Firefox (23 of 30 with both tabs in one window). With the stock view it was 0 of 30, but both refreshes usually succeeded, which is the parallel-session bug B1 fixes.
  - On page load, two tabs loading together after the access token expired signed every tab out in 28 of 30 rounds against B1 (13 of 30 against the stock view; the page-load check has no test for another tab's newer token).
  - With the `HEAD` frontend, one tab was signed out at the first expiry in 30 of 30 rounds when the page sent three requests at once (stock: 0 of 30, with three parallel sessions each time).
- **Smallest required frontend change, "A3a"** (~~Proposed, not built~~ Superseded (2026-12-06): implemented in the working tree, see the A3a entry above): before a refused refresh ends the session, wait briefly for another tab's new refresh token (a `storage` event or a re-read, up to about 3 s). Use that token if it appears, and never clear storage that already holds a newer token. Applies to `lib/axios.ts` (request path) and `store/auth.store.ts` `silentRefresh()` (page-load path). It is the first part of A3, without Web Locks or BroadcastChannel.
- **Rollout sequence** (Proposed):
  1. Release 1.
  2. Confirm READ COMMITTED on Render (two read-only checks, plan 8.3 Task B).
  3. A3a, as its own release.
  4. About a day later, B1 on its own.
- **The production isolation level must be checked through the app as well as in `psql`.** A level set on the app's connection (Django `OPTIONS` or `DATABASE_URL` parameters) does not show in `psql`; demonstrated on scratch.
- **B1's error handling needs no change before deployment.** Under READ COMMITTED a losing request gets SimpleJWT's 401 "Token is blacklisted". Every database error tested rolls the whole refresh back and leaves the token usable. No response or log carried a token or `jti`.

**Tests executed:**
- **Browsers** (scratch copy, synthetic Owners and patients, `DEBUG=False`; Chrome for Testing 158.0.8127.18, Brave 1.100.62, Firefox Developer Edition 162.0b5, all headless): 44 runs and 456 rounds, no harness errors. Results per scenario are in plan 8.3, Task A:
  - **Scenario 1**, two tabs refreshing at the same instant, 30 rounds per browser. Global sign-outs with B1: Chrome 0, Brave 1, Firefox 19 (23 in one window). With the stock view: 0, 1, 0 (0 in one window). Losing tabs reconciled with B1: 30, 29 and 11.
  - **Page load**, 10 rounds per browser. Global sign-outs with B1: 9, 9 and 10. With the stock view: 9, 3 and 1.
  - **Single tab with the `HEAD` frontend**, 10 rounds per browser: signed out in 10 of 10 with B1 and 0 of 10 with the stock view. With the Release 1 frontend and B1: 0 of 10.
  - **Other scenarios:**
    - staggered refresh: 5 of 5 recovered in each browser;
    - background tab: both tabs usable;
    - each tab made at most one refresh call per expiry (550 tab-rounds with one call, 2 with none);
    - the account switch (F1) reproduced in all three browsers, against B1 and the stock view alike.
  - **Live tokens:** B1 left one live refresh token on the server in all 249 measured rounds. The stock view left 2 or 3 in 160 of 198.
- **Isolation** (read-only; local server and scratch database):
  - PostgreSQL 18.4, `default_transaction_isolation = read committed` (default);
  - no per-database or per-role overrides;
  - lock, statement and idle-transaction timeouts `0`;
  - the app's own connection: `transaction_isolation = read committed`.
  - Production was not accessed.
- **Fault injection** (`faults.py`, 4:27 PM, scratch backends :8022–:8027):
  - token errors identical to the stock view;
  - READ COMMITTED: losers got 401 "Token is blacklisted", 20 of 20 in the race and in 1.08 s behind a held lock;
  - REPEATABLE READ: 18 of 20 losers got 500;
  - lock timeout, terminated connection, unreachable database and an injected error after the blacklist write all gave 500. The refresh was fully rolled back each time, and the same token worked afterwards;
  - with one worker, other requests answered in 0.007 s and 0.03 s while a refresh waited 2 s on a lock;
  - no token, `jti`, traceback or database detail in any response; no token or `jti` in any log.
- **`apps.clinical_templates`**, `manage.py test apps.clinical_templates --noinput -v 2` with scratch settings and `REDIS_URL=` empty:
  - `HEAD` copy (`b24bd8b`) → "Ran 9 tests, FAILED (errors=1)": `test_print_note_displays_creator`, `AttributeError: 'ClinicalNote' object has no attribute 'template_name'`;
  - working tree → "Ran 42 tests, OK".
- **Not run:** `manage.py check`, `makemigrations --check` and the frontend build and lint, because no code changed.
- **Cleanup and validation** (details in plan 8.3):
  - scratch servers, browsers, database, signing key, synthetic-account file, builds, profiles and the `HEAD` copy are removed;
  - `pms_DB` and `pms_Trial_DB` show identical inserted, updated and deleted rows and rollbacks at 2:43 PM, 3:35 PM and 4:42 PM;
  - `shasum -a 256 -c` → 29 of 34 OK, and the 5 that differ are the documents updated here;
  - `git status --short` has 34 entries: the 32 from before, plus CLAUDE.md and the regression checklist.

**Known limitations / unresolved issues:**
- **Requires production confirmation:** Render's isolation level and timeouts (checks 1 and 2 in plan 8.3, Task B, are ready for the owner), and which frontend production runs today (assumed to be `HEAD`).
- **Not tested:**
  - Safari, Edge and mobile browsers;
  - production network timing;
  - a frozen Firefox tab;
  - SERIALIZABLE;
  - more than two tabs, and tabs restored at browser start-up;
  - ~~A3a itself~~ Superseded (2026-12-06): tested, see the A3a entry above.
- F1, the Critical account-switch leak, is unchanged by B1. Its fix is A1.
- The browser harness, results and logs remain only in the session's scratch folder, which is not durable.

**Regression risks:** None from this entry (no code change). For B1 itself: see the rollout sequence in plan 8.3.

## 2026-12-06 — Authentication hardening B1: single-use refresh tokens (atomic rotation)

**Status:** Implemented and tested. ~~Not committed, pushed or deployed.~~ Superseded (2026-12-06): committed as `bee4b4e` and **deployed 2026-12-06**, together with Release 1 and A3a (see the deployment entry above). Task B1 only; B2 and later tasks are not started.
**Module / feature:** Authentication → refresh-token rotation (`POST /api/auth/token/refresh/`).

**Original behavior:** SimpleJWT 5.5.1's refresh checked the blacklist, issued a new pair and blacklisted the old refresh token in separate autocommitted queries, with no lock. Several requests carrying the same refresh token at the same moment could all pass the check, and each got its own new refresh token: parallel sessions, each renewable for 7 days. Reproduced in the investigation (2 of 2 simultaneous refreshes succeeded in 10 of 10 trials) and again here as a control.

**Problem / requirement:** The brief "P1 Task 1: Atomic refresh-token rotation": a refresh token may be consumed only once, even when requests arrive together. The token-specific lock must be re-checked after waiting, failed transactions must leave no partial state, and there must be no unnecessary migration.

**Reason for the change:** The smallest change that makes consumption atomic. It keeps SimpleJWT's own checks, rotation and error answers, and puts them inside one transaction holding a row lock on the presented token's existing `OutstandingToken` row. The decisive blacklist check runs again under the lock. No new table, setting or dependency.

**Files modified:**
- `backend/apps/accounts/token_refresh.py` — **new.** `AtomicTokenRefreshSerializer`, `AtomicTokenRefreshView`, `lock_outstanding_token()`.
- `backend/config/urls.py` — the `token_refresh` route uses `AtomicTokenRefreshView`; the unused `TokenRefreshView` import is removed (2 lines).
- `backend/apps/accounts/test_token_refresh_rotation.py` — **new.** 18 tests: 8 single-request and 10 concurrency tests.
- `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md` — header status; section 8 split into 8.1 (investigation) and 8.2 (implementation, environments, results, limitations, rollback, deployment notes); the 8.1 `select_related(None)` note corrected and marked Superseded; status rows in sections 1, 4, 5, 14 and 16; a new label.
- `docs/development/ARCHITECTURE.md` — Authentication row (the refresh view and its lock); Sessions row ("rotation is not atomic" marked Superseded).
- `docs/development/FEATURES.md` — authentication section: business rule "a refresh token can be used once"; note on the cross-tab sign-out interaction; code list and index row.

**Frontend changes:** None.
**Backend changes:** a new refresh serializer and view; one route. Per request:
1. SimpleJWT's checks without a lock (bad tokens are refused early).
2. `transaction.atomic()` and `SELECT … FOR UPDATE OF "token_blacklist_outstandingtoken"` on the token's row, found by its unique `jti`.
3. SimpleJWT's own `validate()` under the lock: a new blacklist query, then rotate and blacklist.
4. Commit, then answer; any error rolls everything back.

A missing row is first created with SimpleJWT's `outstand()`, then locked.

**Database / migrations:** None. `makemigrations --check --dry-run` → "No changes detected" (exit 0).
**API / data contract:** None. Same path, name, request and answers. Losing simultaneous requests get SimpleJWT's existing 401 `{"detail": "Token is blacklisted", "code": "token_not_valid"}`, the same answer as reusing an old token.

**Business rules & decisions:**
- A refresh token can be used exactly once. Of several simultaneous requests carrying it, one gets the new pair and the others get 401.
- The lock covers one token: other users and the same user's other sessions (devices) never wait.
- READ COMMITTED isolation is required for the 401 answer. It is the PostgreSQL and Django default, and the project sets none. Under REPEATABLE READ the losers got 500 (`IntegrityError` on the unique blacklist entry), still with exactly one session. Render's level requires production confirmation.
- The route was wired in `config/urls.py`, not in `SIMPLE_JWT['TOKEN_REFRESH_SERIALIZER']`, so no setting changes.
- The investigation note that `select_related(None)` was required is wrong and is superseded in the plan, 8.1. The join comes from `OutstandingToken`'s default ordering. `of=('self',)` or `get()` (which clears the ordering) avoids it. Verified on PostgreSQL 18.4.

**Tests executed:**
- **Project test configuration** (`backend/.env` database settings, Django's `test_pms_Trial_DB`, `REDIS_URL=` empty, one app per command):
  - `REDIS_URL= ./virt/bin/python manage.py test apps.accounts.test_token_refresh_rotation --noinput -v 2` → Ran 18 tests in 3.833s, **OK**. Tests A–G as in the brief; results per test in plan 8.2. The final file then passed 6 runs in a row: the full regression plus 5 repeats, each "Ran 18 tests … OK" in 3.8–4.4 s.
  - **Full regression**, every app with `REDIS_URL= ./virt/bin/python manage.py test apps.<app> --noinput -v 2`, one command each:
    - before B1: **789 tests, all OK** (0 failed, 0 errors, 0 skipped);
    - after B1: **807 tests, all OK** (0 failed, 0 errors, 0 skipped).
    - Per app, the counts are identical except accounts, 165 → 183 (the 18 new tests): appointments 30, billing 27, clinical_templates 42, common 35, gateway 49, letters 27, messages 4, outcomes 174, patients 146, records 15, smsgateway 22, subscriptions 49, support 4. Clinics, contacts, integrations, inventory, notifications and reports have no tests. Table in plan 8.2.
    - `apps.clinical_templates` passed in full in both runs. ~~The CLAUDE.md note about one failing test there is out of date (flagged, not edited).~~ Superseded (2026-12-06): CLAUDE.md is corrected; see the entry "B1 pre-deployment verification" above.
  - Exactly one rotation per round at 2 (5 rounds), 3, 5 and 10 (3 rounds each) simultaneous requests, and with forced overlap at 2, 5 and 10.
  - In the step-by-step test, `pg_blocking_pids` showed the second request waiting for the first. Its blacklist checks were `clear` before the lock and `blacklisted` after it.
  - Rollback: nothing committed at either failure point. Replays: all 401. Different users: all 200 while another token's lock was held.
- **Scratch PostgreSQL environment** (`pms_scratch_b1`, scratch signing key; dropped afterwards):
  - Mutation check: the same tests against SimpleJWT's stock view → Ran 18 tests, **FAILED (failures=23)**.
    - The 7 lock-dependent methods fail: 2 of 2, 3 of 3, 5 of 5 and 8–10 of 10 succeeded; rollback left the token blacklisted with no replacement; the second request never waited for a lock; the route test fails.
    - The 11 others pass against stock too, so validation and error behaviour are unchanged.
    - Against the B1 view in the same environment: 18 OK.
  - HTTP race on Gunicorn with the project's `gunicorn.conf.py` (2 Uvicorn workers, 127.0.0.1:8012), 10 trials each at N = 2, 3, 5 and 10:
    - **B1: exactly 1 success in 40 of 40 trials; 40 successful and 160 refused (401) requests; no 5xx.** Every winner's new tokens worked, every replay was refused, and one live token was left per user.
    - Stock control: 174 of 200 succeeded, with 2 successes in 9 of 10 trials at N=2. Every extra success was a working parallel session.
    - B1 under REPEATABLE READ: exactly 1 success in 40 of 40, losers mostly 500 (153 of 160).
- `manage.py check` → "System check identified no issues (0 silenced)", exit 0. `makemigrations --check --dry-run` → "No changes detected", exit 0. Both were run with `DB_NAME=pms_scratch_b1`, so that the migration-history read did not touch `pms_Trial_DB`. Optional `check --deploy` (run after the change only, with local settings) → 5 warnings. Four are there because local `DEBUG` is on. W004 (HSTS not set) is pre-existing: `settings.py` never sets it. None is related to B1.
- No token value in any test or server log (`grep -c eyJ` → 0 for each).
- **Cleanup and validation** (details in plan 8.2):
  - the scratch servers are stopped, `pms_scratch_b1` is dropped and the scratch signing key is deleted; no `test_` database is left;
  - `pms_DB` and `pms_Trial_DB`: rows inserted, updated and deleted, and rollbacks, are the same in all four `pg_stat_database` readings from 9:05 AM to 1:19 PM;
  - `shasum -a 256 -c` against the 30 files hashed before B1 (Release 1 code and tests, `frontend/package.json`, documentation) → 26 OK; the 4 that differ are the documents updated here;
  - `main` at `b24bd8b`, no stash, nothing staged; `git status --short` has exactly 3 entries more than before B1: `backend/config/urls.py` (modified) and the two new files.

**Known limitations / unresolved issues:**
- Requires production confirmation: Render's `default_transaction_isolation` is `read committed`. Superseded (2026-12-06): the effective level must also be checked through the app's own connection. Both read-only checks are in plan 8.3, Task B.
- ~~**Frontend interaction (Suspected, not measured):** the losing tab of a cross-tab refresh race now always gets 401. The Release 1 frontend may then sign every tab out (plan 6.3, F3) more often than before, until A3 ships. Owner decision before deploying: rerun the S1 browser scenario against a B1 backend, or ship B1 with A3.~~ Superseded (2026-12-06): measured. See the entry "B1 pre-deployment verification" above: B1 is not safe to deploy on its own.
- Logout racing a refresh of the same token can still let the rotation issue a new token (Suspected from code; pre-existing). B2 should take the same lock.
- No reuse detection: a replayed old token is refused but does not end the session that replaced it (B4).
- Unchanged and pre-existing: a hard-deleted user's token gets 500 (SimpleJWT 5.5.1; Verified from code, not run). Outstanding-token rows still hold full token strings (B8).

**Regression risks:**
- Refresh is the path every expired session takes. The answers are unchanged, but the endpoint now runs in a transaction with a row lock: watch the refresh status counts and latency after deploying.
- Deploy separately from Release 1, so Release 1's refresh 401 watch stays readable.
- Rollback: restore `TokenRefreshView` on the route and delete the two new files. No data or schema change.

## 2026-12-06 — Authentication hardening: cross-tab sessions, token rotation, logout and axios (investigation)

**Status:** Proposed — No application changes. Investigation only, in scratch copies with synthetic data. Nothing implemented, committed, pushed or deployed.
**Module / feature:** Authentication → browser sessions across tabs, sign-out, refresh-token rotation, logout and revocation, the axios dependency.

**Original behavior** (verified; all pre-existing, none caused by Release 1):
- Tabs share the tokens in `localStorage`, but no tab is told when another tab signs out, signs in as someone else or refreshes.
- Sign-out clears the session in its own tab only and does not call the server.
- The server rotates refresh tokens, but its refresh is not atomic.
- Logout blacklists any refresh token it is sent.
- Password changes and resets end no sessions.

**Problem / requirement:** The brief "Completion of remaining security investigations" and its approval of 2026-12-06 asked for:
- the cross-tab refresh race reproduced with a storage-write trace, plus Firefox testing;
- standalone comparison of Web Locks, BroadcastChannel and fallbacks;
- the backend refresh race and a row-lock fix;
- every axios advisory reviewed, and a scratch trial of axios 1.21.1;
- how account switching, sign-out and session end should clear patient data from every tab;
- a hardening plan with tasks, tests and deployment priorities.

**Reason for the change:** Analysis only. The account-switch finding is Critical, so the plan puts it first, together with the server fixes that need no migration.

**Files modified:**
- `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md` — **new** (it did not exist before; the brief assumed it did). Evidence for Investigations A–G, the client-side data inventory, revised Tasks A–D, test requirements, deployment priorities, interim mitigation and the validation checklist.
- `docs/development/ARCHITECTURE.md` — Sessions row (cross-tab facts, revocation gaps); HTTP client paragraph (axios trial outcome).
- `docs/development/FEATURES.md` — new section "Authentication: sessions across tabs and sign-out"; index row updated.
- `docs/development/security/PRINT_AUTHENTICATION_TEST_PLAN.md` — 10.4 correction (the persisted copy stays in sync only until the next store update); 10.5 two-tab race now driven.
- `docs/development/security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md` — 11.7 limitations updated and linked to the new plan.
- `docs/development/security/PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md` — note: the hardening findings do not block Release 1; interim mitigation.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None. (Proposed Task B4 would need one.)
**API / data contract:** None. Proposed: an `X-Tab-User` request header with a 409 `tab_user_mismatch` answer (A1), and a logout that accepts the refresh token without an access token and checks ownership (B2).

**Business rules & decisions:**
- **Findings** (details and labels in the plan):
  - **Critical (Reproduced in Chrome, Brave and Firefox):** after sign-out and sign-in as another user in the same browser, a stale tab shows the first user's name and patient screens while sending requests with the second user's token (Owner → Owner across clinics; Owner → staff in one clinic). Server clinic scoping still holds (404).
  - **High:**
    - other tabs keep patient data on screen and their WebSockets open after sign-out (Reproduced);
    - a password change or reset ends no sessions (Reproduced for 3 flows, Verified in code for 2).
  - **Medium:**
    - background tabs end active sessions (refresh race in Brave 4 of 19 rounds, new tab without opener, idle-tab inactivity);
    - store updates write stale tokens back to `auth-storage`;
    - simultaneous refreshes all succeed (2 of 2 in 10 of 10 trials, up to 9 of 10);
    - logout revokes another user's token and refuses requests without a valid access token;
    - access tokens outlive logout by up to 10 hours.
- **Separate controls:** atomic rotation (B1), logout ownership (B2) and revocation on credential change (B3) ship and roll back independently.
- **Cross-tab design (Proposed):**
  - bind each tab to its user, and replace the page on sign-out, switch or a server 409;
  - send events (never tokens) over BroadcastChannel, with `storage` events as the fallback;
  - refresh under a Web Lock, keeping the token version in IndexedDB, because Firefox showed stale `localStorage` reads after a lock grant;
  - one token module, with Zustand persisting the user only.
- **axios:** none of the 35 unique advisories is exploitable in Malasakit's browser bundle as used today. Recommended: 1.21.1 pinned exactly, as its own release; keep `synchronous: true`.
- **Order:**
  1. Release 1 first; none of this blocks it.
  2. Interim mitigation notice to clinics.
  3. P1: A1, the sign-out page replacement, B1, B2, B3.
  4. Then A2–A5, C, B5.
  5. D (axios) as its own release.
  6. B4 and B6 last (migration).

**Tests executed** (scratch only; real results):
- Browsers: Chrome for Testing 158.0.8127.18, Brave 1.100.62 (Chromium 158.0.8127.108), Firefox Developer Edition 162.0. Safari and Edge not tested.
  - S1–S9 on a production build of the working tree: results as listed in plan 6.2.
  - Guard prototype in Chrome and Firefox: S4, S5, S7, S8, S9 fixed. In-process server check: 200 / 409 / 200.
  - Guard copy: `npm test` 20 pass, 1 expected fail.
- Standalone lab, 100 rounds per test (plan section 7):
  - Web Locks around a refresh gave exactly one refresh in 100 of 100 rounds in Chrome and Brave, but 70 of 100 in Firefox.
  - With IndexedDB, 100 of 100 in Chrome and Firefox.
  - A naive `localStorage` lock had two owners in 20 and 17 of 100 rounds in Chrome and Brave.
- Refresh race, `race.py` with 2, 3, 5 and 10 parallel requests and 10 trials each, on runserver and Gunicorn with 2 Uvicorn workers:
  - stock: up to 9 successes per trial;
  - row-lock prototype: exactly 1 in all 80 trials.
- Revocation, `revoke.py` (stock) and `revoke2.py`/`revoke3.py` (prototypes): plan section 9.
- Clinic scoping, `tenant.py`: Y's token on X's patient → 404 (GET and PATCH).
- axios trial (copies of `frontend/`):
  - 1.13.3 and 1.21.1 tarballs match registry integrity, and 1.13.3 matches the lockfile. 1.21.1 has verified SLSA provenance; 1.13.3 has none.
  - `tsc -b` exit 0; `vite build` exit 0; `npm test` 21 pass on 1.13.3, 1.21.1 and 1.22.0.
  - Without `synchronous: true`: 13 pass and 8 fail on 1.13.3, 21 pass on 1.21.1.
  - `npm run lint` 515 problems on every version (unchanged baseline).
  - `npm audit` 60 → 57.
  - Browser adapter lab passed in Chrome and Firefox for 1.21.1, with and without `synchronous: true`.
- No backend or frontend test of the repository itself was rerun: no application code changed.
- **Cleanup and validation** (details in plan section 17):
  - the scratch servers on :8002 and :3020 are stopped, and no scratch listener or process is left;
  - `pms_scratch_auth` is dropped; `pms_DB` and `pms_Trial_DB` are untouched;
  - the scratch folders are deleted, including synthetic credentials, the scratch key, frontend copies and the npm cache;
  - `shasum -a 256 -c` against the pre-investigation baseline: 25 of 31 OK. The 6 that differ are the 6 Markdown files updated here; every Release 1 code file, `package.json` and the lockfile are unchanged;
  - `npm ls axios` → `axios@1.13.3`;
  - `main` at `b24bd8b`; the only new path in `git status` is the new plan.

**Known limitations / unresolved issues:**
- Brave was not run with the guard, the second lab or the adapter lab.
- No Firefox crash or freeze tests.
- The 10-hour inactivity was simulated.
- The API JSON cache headers were not assessed.
- Requires production confirmation: Render isolation level and workers, the CORS preflight with `X-Tab-User`, how clinics share computers, and job scheduling.
- The separate dependency audit (57 findings) is not assessed.

**Regression risks:** None from this entry (documentation only). The plan lists the regression tests for each proposed task.

## 2026-12-05 — Session refresh: first print preview after a silent refresh, refresh rotation and concurrency

**Status:** Implemented locally and tested. ~~Not committed, pushed or deployed.~~ Superseded (2026-12-06): committed with Release 1 as `5f561be` and **deployed 2026-12-06**. It is a follow-up to Release 1, below. No dependency change.
**Module / feature:** Authentication → silent session refresh (`frontend/src/lib/axios.ts`); every screen that calls the API, including the note and invoice print previews.

**Original behavior:**
- After a silent refresh, the **first** print preview attempt showed "The print preview could not be displayed", and Try again worked. Every other screen got the same wrong value on its first request after a refresh, but most ignored it or showed an empty state.
- The app stored the new access token from a refresh but **discarded the new refresh token**. The backend rotates and blacklists refresh tokens, so the **second** refresh (the next day, or the next 10-hour expiry) was refused and the user was signed out.
- Every request that got a 401 started its own refresh. When a screen loaded several requests at once, the first refresh blacklisted the token the others were still using. They got a 401 and the user was signed out.
- **Any** refresh failure signed the user out, including a network drop or a server error.

**Problem / requirement:** The follow-up brief: find why the first preview fails after a silent refresh, make the smallest safe fix, and verify the note and invoice previews, failure cases, concurrency and regressions without weakening authentication.

**Reason for the change:** Four separate root causes, all confirmed by reproduction (details in the [remediation plan, 11.7](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md#117-session-refresh-follow-up-2026-12-05)):
1. **axios 1.13.3 interceptor chain (library defect).** When a request interceptor is asynchronous, axios 1.13.3 drops the value a response interceptor recovers with, and the caller receives the request config instead of the response. The preview then checks the content type of `undefined` and shows its error. axios 1.13.4 changed this code. A standalone script against the published packages showed 1.13.3 losing the response with an async request interceptor, and returning it with `synchronous: true` or on 1.13.4.
2. **Rotated refresh token discarded (app defect).** The interceptor read only `access` from the refresh answer.
3. **No single-flight refresh (app defect).** Parallel 401s each refreshed with the same refresh token.
4. **Every refresh failure was treated as an expired session (app defect).**

The upgrade alone would fix cause 1 only. A preview-only workaround (retrying in the preview) would leave the same defect on every screen. So the fix is in the shared client, with no dependency change.

**Files modified:**
- `frontend/src/lib/axios.ts`:
  - request interceptor declared `{ synchronous: true }`, with a comment saying why;
  - new silent refresh: one refresh at a time (`refreshInFlight`), stores the rotated refresh token in `localStorage` and the persisted store, 30-second timeout, retry once per request (`_retry`);
  - refused refresh (400/401, or no access token in the answer) ends the session;
  - network or server failure keeps the session and rejects with a retryable error that does not contain the refresh request;
  - a request that failed with an older access token is retried with the current one, without another refresh;
  - lint problems in the file 2 → 0.
- `frontend/tests/session-refresh.test.mjs` (new): 21 tests in 5 groups.
- `frontend/package.json`: new `test` script (`node --test "tests/**/*.test.mjs"`). No dependency added or changed.
- Docs: this entry; `security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md` (11.5, 11.6 superseded, new 11.7); `security/PRINT_AUTHENTICATION_TEST_PLAN.md`; `security/PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md`; `security/2026-12-04-print-url-token-investigation.md` (update note); `ARCHITECTURE.md` (Sessions row, HTTP client, frontend tests); `FEATURES.md` (print preview known issue superseded, session refresh behaviour).

**Frontend changes:** `lib/axios.ts` only. The print components, `printDocument.ts`, the API modules and the store are unchanged.
**Backend changes:** None. The backend's refresh rotation and blacklist were already correct.
**Database / migrations:** None.
**API / data contract:** None. The app now reads the `refresh` field the refresh endpoint already returned.

**Business rules & decisions:**
- **Refused refresh = signed out.** A 400 or 401 from the refresh endpoint, or an answer with no access token, clears the tokens and opens the sign-in page, as before. The original request is rejected with its own 401. It is never treated as a success, and a missing token is never sent as `Bearer undefined`.
- **Network or server failure during refresh = still signed in.** The request fails with a network or server error, and the preview shows "Malasakit could not reach the server…" with Try again. Previously the user was signed out.
- **One refresh at a time per tab.** Requests that meet an expired token wait for the same refresh.
- **Another tab already refreshed:** if a refresh is refused but the stored refresh token has changed meanwhile, the request is retried with the new tokens instead of signing out.
- **No loop:** a request is retried at most once. A second 401 is final.
- **Request interceptors on `axiosInstance` must stay synchronous** while axios 1.13.3 is installed.
- **axios security upgrade (separate decision, not done):** the GitHub advisory database lists advisories affecting 1.13.3 that are fixed in 1.16.0 to 1.20.0 (latest 1.22.0). Upgrading changes 64 library files and the dependency list (`proxy-from-env` replaced by `https-proxy-agent`). It is a dependency change for the whole app, so it is recommended for separate approval and was not made here. The fix above stays correct after any upgrade.

**Tests executed:**
- `cd frontend && npm test` → **21 pass, 0 fail** (about 1.4 s).
- **Mutation check**, same tests against other versions of `lib/axios.ts`:

  | Version | Result |
  |---|---|
  | HEAD | 10 pass, 11 fail |
  | HEAD plus `synchronous: true` only | 13 pass, 8 fail |
  | The fix without `synchronous: true` | 13 pass, 8 fail |

  So both the library workaround and the refresh-flow changes are needed.
- `npm run build` → passes. `npm run lint` → 515 problems (was 517); `npx eslint src/lib/axios.ts tests/` → no problems.
- Backend (unchanged in this task; rerun with `REDIS_URL=`, one app per command): `manage.py test apps.clinical_templates` → Ran 42, OK; `apps.billing` → Ran 27, OK; `apps.accounts` → Ran 165, OK.
- **Browser** (production builds with `vite preview` against a scratch copy of the development database, names anonymised, backend with `REDIS_URL=`; scratch database dropped afterwards). The HEAD build ran in Chrome and Firefox to show the defect; the fixed build ran in all three browsers. Results:

  | Scenario | HEAD build (Chrome, Firefox) | Fixed build (Chrome, Brave, Firefox) |
  |---|---|---|
  | Note preview, valid token | Opens (Chrome) | Opens |
  | Note preview after silent refresh | "could not be displayed" on the first attempt | Opens on the first attempt |
  | Invoice preview after silent refresh | "could not be displayed" (Chrome; not run in Firefox) | Opens on the first attempt |
  | Three refreshes in a row | Second refresh refused, signed out (Chrome) | All three succeed, still signed in |
  | Client page loading with an expired token | Chrome: 16 requests got 401, 10 refreshes (6 refused), signed out. Firefox: 13 got 401, 10 refresh attempts, signed out | 10 requests got 401, **1** refresh, all retried, still signed in |
  | Network failure during refresh | Signed out (Chrome) | Retryable "could not reach the server" alert, still signed in, Try again opens it |
  | Refresh refused | Signed out (Chrome) | Signed out, tokens cleared |
  | Sign out and sign in | Works (Chrome) | Works |

  Browsers: Chrome for Testing 158.0.8127.18, Brave 1.100.62 (Chromium 158.0.8127.108), Firefox Developer Edition 162.0. No request address or `Referer` contained a token in any run.
  - In the first Firefox run, three scenarios failed in the test script's sign-in helper (the form re-rendered while it typed). After a retry was added to the helper, those three were rerun and passed.
  - **Not tested:** Safari and Microsoft Edge. No support is claimed for them.

**Known limitations / unresolved issues:**
- **axios 1.13.3 is still installed.** It has published security advisories; the upgrade needs a separate decision (above). *Assessed 2026-12-06 (Proposed):* no advisory is exploitable in the browser bundle as used; 1.21.1 recommended, pinned exactly. See the [authentication hardening plan](security/AUTHENTICATION_HARDENING_PLAN.md), sections 11–12.
- **Cross-tab:** two tabs that refresh at the same moment can still race. The handling of a refused refresh when the token has changed covers the common case, but a tab-to-tab lock was not added. *Superseded (2026-12-06):* "covers the common case" was too strong. In Brave, a tab signed out and emptied the shared storage in 4 of 19 simultaneous-refresh rounds, because another tab's write is not yet visible 1 ms later. See the [authentication hardening plan](security/AUTHENTICATION_HARDENING_PLAN.md), 6.3.
- **Logout** still does not call `/auth/logout/`, so the refresh token is not blacklisted on sign-out (existing; ARCHITECTURE, Sessions).
- `authService.refreshToken()` is unused and still discards the rotated token. It was left as is (out of scope, no callers).
- The real print dialog and printed output were not checked by a person.

**Regression risks:**
- Every API call goes through this interceptor. Re-check sign in, sign out, the first screen after a long idle period (more than 10 hours), and screens that load many requests at once.
- A request interceptor added later without `synchronous: true` brings back cause 1 (the tests catch this).
- Users now stay signed in through network drops during a refresh. Their next request tries the refresh again.

## 2026-12-05 — Print security Release 1: in-app print preview, secure print responses, print template fix

**Status:** Implemented locally and tested. ~~Not committed, pushed or deployed.~~ Superseded (2026-12-06): committed as `5f561be` and **deployed 2026-12-06** (see the deployment entry above). Release 2 (removing `?token=`) is not started.
**Module / feature:** Clinical notes → Print; Billing → Invoice print and PDF; Authentication (print pages)

**Original behavior:**
- The note editor's Print (and the client's clinical notes page) opened `print_note_html/?token=<access token>` in a new tab. The token sat in the address, the tab's history and the `Referer` of the page's chart image request.
- Print responses had no `Cache-Control`, `Referrer-Policy` or Content Security Policy.
- `print_note` returned a server error for notes whose template is not General SOAP. It read the non-existent `note.template_name`.
- The General SOAP default body chart used a relative address, so it broke outside the API host.
- The invoice preview already fetched with the header, but showed the HTML in a `srcdoc` frame with **no `sandbox`**. Any script that reached that document would have run with the app's origin, storage and token. It also logged axios error objects with `console.error`.
- `billing/views.py` had two `print_invoice` methods; the first was dead (shadowed).
- `download-pdf` returned the exception text to the browser.

**Problem / requirement:** Owner-approved Release 1 of the print security remediation (decisions D1–D7 in the remediation plan): no sign-in token in any print address, hardened print responses, invoice preview hardened the same way, print template error fixed as a separate step. `?token=` stays accepted for old, cached frontends until Release 2.
**Reason for the change:**
- Fetching the HTML with the normal `Authorization` header and showing it in a sandboxed in-app preview keeps the token out of every address and history entry. It needs no new authentication mechanism and no database change.
- The response headers and a `<meta>` policy stop the printed document from caching, sending a `Referer` or running any script.

**Files modified:**
- `backend/apps/common/print_security.py` (new): `build_print_csp()` (exact image origins, no script source, styles inline only, optional font origins) and `secure_print_response()` (never cache, `Referrer-Policy: no-referrer`, optional CSP).
- `backend/apps/clinical_templates/views.py`:
  - chunk 0 fix in `print_note`: General SOAP detection, no `note.template_name`, and lists holding numbers joined safely;
  - the default chart address is built with `request.build_absolute_uri`;
  - `print_note` and `print_note_html` are wrapped with `secure_print_response`, and the HTML gets a CSP built from the document's own image addresses.
- `backend/apps/clinical_templates/templates/clinical_templates/print_note.html`: `<meta name="referrer" content="no-referrer">` and the `<meta>` CSP, placed before anything that loads.
- `backend/apps/billing/views.py`:
  - `invoice_print_csp()` and the `INVOICE_TEMPLATE_DEFAULT_SYSTEM_LOGO` constant added;
  - the shadowed first `print_invoice` removed;
  - the live `print` action returns secure headers and a CSP allowing Google Fonts plus the clinic and system logo origins;
  - `download-pdf` sends never-cache and no-referrer headers (no CSP on the PDF), and returns a fixed error message instead of the exception text.
- `backend/apps/billing/templates/billing/invoice_print.html`: the same two `<meta>` tags.
- `backend/apps/clinical_templates/test_note_print.py` (new, 33 tests), `backend/apps/billing/test_invoice_print.py` (new, 21 tests), `backend/apps/common/test_print_security.py` (new, 9 tests).
- `frontend/src/components/print/PrintPreviewModal.tsx` (new): reusable preview dialog.
- `frontend/src/components/print/printDocument.ts` (new): `fetchPrintHtml()` (header-authenticated GET through `axiosInstance`, response validated as HTML), error kinds and fixed messages.
- `frontend/src/features/clinical-template/clinical-templates.api.ts`: `openPrintNote` (token in a new-tab address) deleted; `getPrintNoteHtml()` added.
- `frontend/src/features/clinical-template/pages/NoteEditor.tsx`: Print opens `PrintPreviewModal`.
- `frontend/src/features/patients/PatientClinicalNotesPage.tsx`: the print icon opens `PrintPreviewModal`; the spinner state is gone.
- `frontend/src/features/billing/components/PrintInvoiceModal.tsx`: rebuilt as a thin wrapper around `PrintPreviewModal`; same props and callers; no error logging.
- `frontend/src/features/billing/billing.api.ts`: `printHtml()` uses `fetchPrintHtml`; the token-URL `print()` is marked `@deprecated` (no caller; deleted in Release 2).
- `docs/development/security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md`: status; D1–D7 approved; new section 11 (as built, invoice entry-point audit, deviations, existing problems, axios evidence).
- `docs/development/security/PRINT_AUTHENTICATION_TEST_PLAN.md`: status; test file names; new section 9 (results).
- `docs/development/security/PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md` (new): before, deploy, production checks, watch, rollback, before Release 2.
- `docs/development/security/2026-12-04-print-url-token-investigation.md`: status line and section 8 (what Release 1 closed).
- `docs/development/FEATURES.md`: "Printing: clinical notes and invoices" rewritten for the preview; old behaviour marked Superseded (2026-12-05).
- `docs/development/ARCHITECTURE.md`: "Print pages" row updated.

**Frontend changes:**
- **`PrintPreviewModal`.**
  - Fetches the HTML with the `Authorization` header and shows it in `<iframe srcdoc sandbox="allow-same-origin allow-modals" referrerpolicy="no-referrer">`; there is no `allow-scripts`.
  - The parent calls the frame's `print()`.
  - Closes with Escape, the close button and the backdrop; Ctrl/Cmd+P prints the document. Both work even when focus is inside the document, because the parent listens on the frame's document.
  - Focus goes to the dialog and comes back to the button that opened it.
  - Full screen on phones.
  - The frame grows to the document's height.
  - Loading, error and Try again states.
- **Errors** map to fixed messages: session, permission, not found, network, server, malformed. No server text is shown, and nothing that holds request headers is logged.
- **Note printing** (editor and client page) and **invoice printing** (all `PrintInvoiceModal` callers) use the same component.

**Backend changes:**
- **All four print endpoints:** `Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private`, `Expires` and `Referrer-Policy: no-referrer`.
- **The two HTML endpoints** also get `Content-Security-Policy: default-src 'none'; script-src 'none'; style-src 'unsafe-inline' …; img-src <exact origins>; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`, repeated in `<meta>` without `frame-ancestors`.
- **Note print fixes:** the chunk 0 template fix and the absolute chart address.
- **Invoices:** the dead duplicate action is removed and the PDF error message is fixed. `?token=` authentication is unchanged (Release 2).

**Database / migrations:** None (`makemigrations --check --dry-run`: No changes detected).
**API / data contract:**
- Response headers added on the four print endpoints, as above.
- The `download-pdf` error body is now `{"detail": "The invoice could not be generated. Please try again."}` (was the exception text).
- No URL, parameter, field or status code changed. `?token=` is still accepted on `print_note_html`, invoice `print` and `download-pdf`.

**Business rules & decisions:**
- D1: an in-app preview modal, no new tab.
- D2: the template fix is its own step with its own tests.
- D3: two releases; Release 1 works with the old backend and with old frontends.
- D4: no `SECRET_KEY` rotation.
- D5: the invoice preview is hardened the same way.
- D6: no script can run in the preview (sandbox without `allow-scripts`, plus `script-src 'none'`).
- D7: one reusable component; document-specific wording in thin wrappers.
- `'unsafe-inline'` is allowed for styles only, because both templates use `<style>` blocks and style attributes. There is no `unsafe-eval`. The policy was not widened to make anything render.
- Access rules are unchanged and pinned by tests:
  - note printing follows branch scope (not authorship);
  - invoice printing covers the whole clinic group.
- Invoice totals, calculations and layout are unchanged. Printing still recalculates totals (existing behaviour, pinned).

**Tests executed** (all on 2026-12-05; details and per-ID results in the test plan, section 9):
- From `backend/`:
  - `REDIS_URL= ./virt/bin/python manage.py test apps.clinical_templates --noinput` → Ran 42 tests, OK. `test_print_note_displays_creator`, which failed on a clean `HEAD`, now passes.
  - `REDIS_URL= ./virt/bin/python manage.py test apps.billing --noinput` → Ran 27 tests, OK.
  - `REDIS_URL= ./virt/bin/python manage.py test apps.common --noinput` → Ran 35 tests, OK.
- **Full suite, one app per command:** accounts 165 OK, appointments 30 OK, clinical_templates 42 OK, common 35 OK, gateway 49 OK, letters 27 OK, messages 4 OK, outcomes 174 OK, patients 146 OK, records 15 OK, smsgateway 22 OK, subscriptions 49 OK, support 4 OK. Six apps have no tests.
  - Billing had 1 failure on the full-suite run: the new `test_one_print_action_remains` depended on test order, because DRF adds `head` to a view's `actions` after the first request.
  - The test was fixed to check `actions['get']`. Billing then ran 27 tests, OK, on both reruns.
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → No changes detected.
- **Mutation check** (old print views and templates with the new tests, in a scratch copy):
  - clinical_templates → FAILED (failures=3, errors=13);
  - billing → FAILED (failures=1, errors=4);
  - every failure is a test of new behaviour; the tests that pin existing behaviour pass on both versions.
- **Frontend** (from `frontend/`):
  - `npm run build` → passes;
  - `npm run lint` → 517 problems (baseline 518);
  - changed files: no new problems (`PrintInvoiceModal.tsx` 1 → 0; the new files 0).
- **Browser** (production build with `vite preview`, against a scratch copy of the development database with names anonymised; the scratch database was dropped afterwards):
  - Chrome for Testing 158.0.8127.18 and Brave 1.100.62 (Chromium 158.0.8127.108): note and invoice previews, print, keyboard and closing, long note, phone width, injected scripts, error states, session expiry, legacy `?token=` page. All passed except where noted under limitations.
  - Firefox Developer Edition 162.0: note and invoice previews, Escape, custom and long notes, injected scripts, legacy page, print reaching the frame. All passed.
  - No request address or `Referer` contained a token in any browser.
  - **Not tested:** Safari 27.2 (remote automation not enabled) and Microsoft Edge (not installed). No support is claimed for them.

**Known limitations / unresolved issues:**
- **axios 1.13.3 defect.** After a silent token refresh, the retried request resolves with its config, not the response. This affects every screen. In the preview, the first attempt shows "could not be displayed, try again", and **Try again** works. The fix is an axios upgrade to 1.13.4 or later, which needs separate approval (remediation plan, 11.6). **Superseded (2026-12-05):** fixed in `lib/axios.ts` with no upgrade, together with three refresh-flow defects found during that work. See the session refresh entry above.
- **Invoice system logo.** The default logo host (`malasakit-webservice.onrender.com`) returned 503 from this machine, so the logo did not show locally. The policy allows it.
- **Not checked by a person:** the real print dialog, paper output and the headers-and-footers line.
- **Not driven in the browser:** the appointment view's invoice print (same component), workspace note print and appointment note print (unchanged).
- **Still open:**
  - `download-pdf`'s HTML fallback references undefined variables (existing);
  - the note print footer shows "Created:" as a raw 24-hour UTC time (existing);
  - Q8 (outside consumers of `?token=`) is open.

**Regression risks:**
- Images or fonts on print pages that come from an origin not in the policy will not load. Check for this first if a logo or chart disappears after deployment.
- Printing from a sandboxed frame in browsers not tested here (Safari, Edge).
- Keyboard handling inside the preview.
- Invoice preview on the appointment view.

## 2026-12-05 — Print URL tokens: remediation plan and test plan

**Status:** Proposed (investigation and planning only; awaiting the owner's approval). No source code, settings, database or infrastructure changed. Update 2026-12-05: Release 1 was approved and built (entry above). Release 2 remains proposed.
**Module / feature:** Authentication → print pages (clinical notes, invoices, invoice PDF)

**Original behavior:** The note editor's Print opens `print_note_html/?token=<access token>` in a new tab. The backend accepts `?token=` on note `print_note_html`, invoice `print` and invoice `download-pdf` through `QueryParamJWTAuthentication`.
**Problem / requirement:** The owner asked for a full investigation of every token-in-URL path and a phased, tested plan to remove full credentials from print URLs without breaking printing, PDFs or access rules (P1 security). Planning only.
**Reason for the change:** Record the verified flows, the measured behaviour and a safe migration before any code changes.

**Files modified:**
- `docs/development/security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md` (new): inventory, verified flows, measured results, exposure paths, header assessment, options (A1 recommended), migration, chunks 0–5, deployment and rollback, decisions.
- `docs/development/security/PRINT_AUTHENTICATION_TEST_PLAN.md` (new): 39 test cases by category, fixtures, layers, commands, mutation check, exit criteria.
- `docs/development/security/2026-12-04-print-url-token-investigation.md`: link to the plans; three statements marked as corrected in place; new section 7 with the corrections (original findings kept).
- `docs/development/FEATURES.md`: new "Printing: clinical notes and invoices" section (current behaviour and known issues); index rows for billing and clinical documentation.
- `docs/development/ARCHITECTURE.md`: "Print pages" row links the proposed fix.
- `CHANGELOG.md`, `performance-audit/IMPLEMENTATION_NOTES.md`, `OPTIMIZATION_ROADMAP.md`, `EXECUTIVE_SUMMARY.md`, `security/2026-12-04-log-privacy-assessment.md`: Phase 0 status corrected from "staged" to committed locally as `b24bd8b` (2026-12-05), not pushed or deployed.

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None. Proposed: the three print endpoints stop accepting `?token=` (header only).

**Business rules & decisions:**
- Findings corrected from 2026-12-04:
  - the token link is reachable only by the note editor's address, which no screen links to; `PatientClinicalNotesPage` is not mounted;
  - the note print page makes a same-origin image request that can carry the token in `Referer` to the access log;
  - `Cross-Origin-Opener-Policy` already cuts `window.opener`.
- Proposed: sandboxed preview fetched with the header (the invoice pattern); retire `?token=` immediately in a second small release; no `SECRET_KEY` rotation (at most 10 hours of residual exposure); no new authentication mechanism.
- Existing access rules are kept and pinned by tests, not changed: note printing follows branch scope with no separate print permission; invoice printing covers the whole clinic group.

**Tests executed:**
- No tests written. Read-only probe on a scratch copy (`pms_scratch_printsec`, cloned with `pg_dump`, `REDIS_URL=` empty; dropped afterwards) using Django's test client, GET only:
  - header authentication → 200 on all three endpoints;
  - `?token=` → 200;
  - no credentials, invalid, expired or refresh token → 401, with no token echoed;
  - no `Cache-Control` or CSP on print responses;
  - `print_note_html` → 500 for 3 of the 9 notes probed (the known `template_name` defect);
  - no token value in 29 captured log records.
- The development database was not modified; the working tree was not changed by the probe.

**Known limitations / unresolved issues:** Not reproduced in a real browser: the `Referer` leak, footer printing and sandboxed `print()`. The development data has no cross-branch note or cross-group invoice; the planned tests use their own fixtures. Q8 (outside consumers) and Q9 (clinic browsers) are open.
**Regression risks:** None (no code change).

## 2026-12-04 — Phase 0 follow-ups: log privacy assessment, print URL token investigation, Phase 1 preparation

**Status:** Pending (assessment and investigation) and Proposed (Phase 1 preparation). Documentation only; no code, configuration or data changed. Phase 0 itself is not part of this entry. (2026-12-05: this entry, Phase 0 and the 2026-11-30 History fix were committed locally by the owner as `b24bd8b` on 2026-12-05, in one commit.)
**Module / feature:** Logging and privacy; Authentication → print pages; Performance audit → Phase 1

**Original behavior:** None changed. Before Phase 0, application code wrote personal data and decrypted clinical note content to the console log (Render's log stream). The clinical note print page receives the user's access token in its URL (`?token=`).
**Problem / requirement:** The owner, after reviewing Phase 0, asked for: a separate security and privacy assessment of the earlier logging, flagged for the Data Protection Officer without deciding on breach notification; a separate investigation of tokens in print URLs without changing the behaviour; the message badge status kept accurate with the fan-out deferred; and a list of what Phase 1 needs before it starts.
**Reason for the change:** Record the evidence, unknowns and decisions in one place before any log purge, token fix or Phase 1 work.

**Files modified:**
- `docs/development/security/2026-12-04-log-privacy-assessment.md` (new) — what was logged (categories only), first commit dates, where copies may exist (Render retention by plan, log streams, request logs, instance disk, people's copies, developer machines), access, remaining exposure, evidence to keep before any deletion, actions for the owner and DPO.
- `docs/development/security/2026-12-04-print-url-token-investigation.md` (new) — token type, scope, lifetime and revocation; seven leak channels with evidence levels; options A–C (A recommended: fetch with the header, then show); tests a fix needs.
- `docs/development/performance-audit/PHASE_1_PREPARATION.md` (new) — production metrics, access, configuration names, staging requirements, instrumentation constraints, decisions and an entry checklist.
- `docs/development/performance-audit/IMPLEMENTATION_NOTES.md`, `OPTIMIZATION_ROADMAP.md`, `EXECUTIVE_SUMMARY.md` — links to the above; badge fan-out marked deferred by the owner.
- `docs/development/ARCHITECTURE.md` — Security controls: print pages accept a query-string token (investigation pending).

**Frontend changes:** None.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Historical logs are not to be deleted until the DPO has decided what evidence to keep. Whether the logging is a notifiable breach is left to the DPO; this entry does not conclude it.
- The note print page's `?token=` behaviour is unchanged until a remediation is approved. Proposed priority P1 security.
- Message badge: authentication fixed, connection fixed, live updates outstanding. The server-side fan-out is deferred by the owner (2026-12-04) and not implemented.
- Phase 1 is not started; it needs the decisions in `PHASE_1_PREPARATION.md` section 7 first.

**Tests executed:**
- None (documentation only). Facts were read from the code, settings, git history and the installed `djangorestframework-simplejwt` 5.5.1. Local `backend/logs/django.log` was examined by counts and pattern matches only; no line was copied.

**Known limitations / unresolved issues:** Production was not accessed: deploy dates, plan, region, log streams, workspace access and request logs are unknown. Commit dates are not deploy dates. The printed-footer leak (token investigation, channel 2) and the referrer leak (channel 3) are not reproduced in a browser.
**Regression risks:** None (no code change).

## 2026-12-04 — Performance audit Phase 0: privacy logging, activity timeline, debug query, presence socket

**Status:** Implemented and reviewed by the owner (2026-12-04); committed locally by the owner as `b24bd8b` on 2026-12-05. ~~Not pushed or deployed.~~ Superseded (2026-12-06): pushed and deployed on 2026-12-06 with the later commits (see the deployment entry above). Phase 1 and later not started.
**Module / feature:** Logging (all apps); Clinical notes; Patients → activity timeline; Messaging → unread badge socket

**Original behavior:** The clinical note serializer logged every response (decrypted content, body charts, author email and phone) and the note viewset logged plaintext create and edit requests; other lines logged a user-creation payload, profile names and phone, patient names, SMS reply text and invoice HTML. The note list printed and ran an extra COUNT on every request. `GET /api/patients/{id}/activity_timeline/` failed on every call. The presence socket sent its JWT in the URL, which production refuses.
**Problem / requirement:** Owner approved Phase 0 of the performance-audit roadmap (tasks 0.1–0.4) only.
**Reason for the change:** Patient privacy and correctness, without any other behaviour change.

**Files modified:**
- `backend/apps/clinical_templates/serializers.py`, `backend/apps/clinical_templates/views.py` — note logging, prints and the COUNT removed; logging-only `create` / `update` overrides removed.
- `backend/apps/accounts/views.py` — payload log removed; profile update logs the user id; removal prints removed.
- `backend/apps/patients/views.py` — `activity_timeline` fixed (imports, fields, action codes, deleted records excluded, branch rule, 400 for a bad `case_id`); validation print → field-name warning.
- `backend/apps/patients/services/matching_service.py`, `backend/apps/notifications/views_webhook.py`, `backend/apps/billing/views.py` — ids or lengths instead of names, reply text and HTML.
- `backend/apps/common/log_filters.py` — masks emails and phone numbers as well as `?token=`.
- `frontend/src/features/clinic-messages/hooks/useUnreadCount.ts` — token sent as the `bearer` subprotocol.
- New tests: `apps/clinical_templates/tests_note_privacy.py`, `apps/patients/test_activity_timeline.py`, `apps/messages/test_presence_socket.py`, `apps/common/test_logging_privacy.py`.
- Docs: `performance-audit/` (implementation notes Phase 0 section; findings, roadmap and summary statuses and corrections), `FEATURES.md` (cross-cutting known issues), `ARCHITECTURE.md` (Logs row in Security controls).

**Frontend changes:** presence socket authentication only.
**Backend changes:** as above; no model, permission or business-rule change other than the timeline's restored behaviour.
**Database / migrations:** None.
**API / data contract:** `activity_timeline` now returns 200 with its documented shape (it returned 500), and 400 for a non-numeric `case_id`. No other change.

**Business rules & decisions:**
- `activity_timeline`: deleted records excluded; a branch-restricted user sees only notes, letters and documents from their branches (the clinical note list's rule); session logs scoped by patient (they have no clinic).
- Staff emails in account and audit log lines are masked by the filter, not rewritten (owner decision pending).
- Message badge status: presence socket authentication **fixed**; socket connection **fixed**; live badge updates **outstanding**. No server code sends chat messages to `user_<id>` groups, so the badge refreshes only when the layout mounts. The fan-out proposed in the implementation notes is **not approved**; it will be reviewed separately to avoid duplicate notifications.

**Tests executed:**
- `REDIS_URL= ./virt/bin/python manage.py test apps.<app> --noinput`, every app, one per command → 726 tests, 725 passed, 0 failed, 0 skipped, 1 error (pre-existing `test_print_note_displays_creator`, also failing on a clean HEAD).
- 21 new tests; mutation check against the original files: 15 of 17 fix tests fail on the old code as expected.
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes.
- `npm run build` → passed; `npm run lint` → 518 problems (unchanged baseline).
- Manual: production build on a scratch copy; presence handshakes without URL tokens, `bearer` subprotocol, 101, no reconnect loop.

**Known limitations / unresolved issues:** Render's stored logs may still hold earlier note content and contact details (purge is an owner decision). The filter does not cover tracebacks, names, free text, or phone numbers with spaces or under 10 digits. Print URLs for notes and invoices still carry `?token=`. Live badge updates need the proposed fan-out. Not verified on Render.
**Regression risks:** Clinical note create and edit (overrides removed; DRF defaults identical), operational log content (emails and phones masked), unread badge (socket now connects in production).

## 2026-12-04 — Full-system performance audit and optimization plan

**Status:** Proposed (analysis and planning only; nothing implemented)
**Module / feature:** Whole system (frontend, API, database, real time, infrastructure)

**Original behavior:** No measured view of where Malasakit spends time; production felt slow.
**Problem / requirement:** The owner asked for a planning-only performance audit of the whole system: verified architecture, evidence-based findings, priorities, a phased roadmap, a testing strategy and a regression checklist, with no code, data or infrastructure changes.
**Reason for the change:** Optimise from evidence, without risking privacy, clinical history or scheduling rules.

**Files modified:**
- `docs/development/performance-audit/` (new): `EXECUTIVE_SUMMARY.md`, `SYSTEM_ARCHITECTURE_AND_FEATURE_INVENTORY.md`, `PERFORMANCE_AUDIT_FINDINGS.md`, `OPTIMIZATION_ROADMAP.md`, `PERFORMANCE_TESTING_STRATEGY.md`, `REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md`, `IMPLEMENTATION_NOTES.md`.
- `docs/development/ARCHITECTURE.md` — pointer and verified facts under Hosting.
- `docs/development/FEATURES.md` — new "Cross-cutting: data loading and performance" known issues; Inventory index row corrected (its frontend is under `setup`).

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions (findings, not implemented):**
- P0: the clinical note serializer logs full decrypted notes at INFO (`clinical_templates/serializers.py:179`); clinical note and calendar lists stop at the first page (20 notes; 100 appointments across branches), with 85 first-page-only call sites in the frontend.
- P1: appointment list about 2 queries per appointment (44 for 17); the Diary fetches it twice; one 5.5 MB JS chunk (1.48 MB gzip) and unused render-blocking Google Fonts; note lists carry full content with base64 charts (1.1 MB for 4 notes); every request loads the user twice and opens a new database connection; `activity_timeline` returns 500; presence socket rejected in production; booking and stock adjustments lack concurrency protection.
- Not recommended until measured: a bigger Render plan, `CONN_MAX_AGE > 0`, a larger global page size, shared caches of patient data, new indexes.

**Tests executed:**
- Read-only statistics on `pms_Trial_DB` inside a read-only transaction → 24 MB, 115 tables, 587 indexes, `pg_stat_statements` not installed.
- 161 GET endpoints × 3 users on a scratch copy (`pms_scratch_perf`, `REDIS_URL=`), real JWTs, query capture → 126 answered 200 for the Owner; per-row query patterns recorded in the findings. GET only.
- Journey recording in a production build (vite preview → scratch backend) with headless Chromium → requests per screen, duplicates and sockets recorded.
- Local database connection setup 4.3 ms (median of 10); one password check 77 ms (median of 5).
- Scratch database, servers and build output removed afterwards; dev database unchanged.

**Known limitations / unresolved issues:** Production (Render, Vercel) was not accessed: region, CPU, memory, p95 latency, database statistics and Core Web Vitals are not measured. Timings are local and understate production. The development data is small (24 appointments). Open questions for the owner are listed in `performance-audit/IMPLEMENTATION_NOTES.md`.
**Regression risks:** None (documentation only).

## 2026-11-30 — Outcome measures: History lost results beyond the first 20; all 26 measures checked end to end

**Status:** Implemented
**Module / feature:** Clinical Documentation → History (outcome measure cards)

**Original behavior:** the History panel loaded a patient's outcome results with one request. The list endpoint is paginated (20 a page), and only the first page was read, so in a case with more than 20 results the oldest disappeared: whole measure cards, older results in a card's list and graph, and the "previous" score. Present since outcome measures were added (2026-10-31).
**Problem / requirement:** the owner asked to make sure all 26 questionnaires work; the end-to-end check found the missing cards.
**Reason for the change:** read every page before grouping results into cards.

**Files modified:**
- `frontend/src/features/outcomes/outcomes.api.ts` — `getAssessments` follows the pages (100 a page) until there is no next page; the unused `unwrap` helper removed.

**Frontend changes:** as above.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None (the client now sends `page` and `page_size`, which the endpoint already accepted).

**Business rules & decisions:** None changed.

**Tests executed:**
- `npm run build` → passed; `npx eslint src/features/outcomes` → passed.
- Manual (scratch copy `pms_scratch_b17` of the dev database, backend :8001 with `REDIS_URL=`, Vite :3011, Owner): all 26 approved measures switched on; "26 of 26 approved measures available"; every Read me opened with no "undefined" or "NaN"; every questionnaire answered to its last question from the Outcomes tab and saved with the password (about 380 questions; scales, choices, Yes / No, numbers, text, tick-boxes, N/A); before the fix 6 History cards were missing (26 results, 20 shown); after it all 26 cards showed a score, and each answer sheet and print preview opened; no console errors and no HTTP errors.
- Scoring (scratch database): every saved result re-scored from its stored definition gave the same total, subscales and band (26 of 26); for the 22 sum or mean measures an independent addition of the answers matched; SPADI (47.69), FAAM (ADL 51.19, sports 46.88), PRTEE (58) and PRWE (58) were worked out by hand from their saved answers and matched.
- Scratch database dropped afterwards; dev database unchanged (8 results).

**Known limitations / unresolved issues:** downloading the PDF and emailing were not exercised. Each card is checked with one result; a long graph was not.
**Regression risks:** the History panel's loading of outcome results (more requests only when a case has over 100 results).

## 2026-11-29 — All 26 approved outcome measures built and released (17 without the rights holders' permission, client decision)

**Status:** Implemented
**Module / feature:** Clinical → Outcome Measures; Clinical Documentation → Outcomes

**Original behavior:** 9 of the 26 approved measures were usable; 17 were "Awaiting permission" (the full Örebro built but hidden), under the owner's 2026-11-26 rule that a measure without clear permission for commercial software is not built.
**Problem / requirement:** the client requires every measure on its approved list except the Not Included ones. The owner chose to build and release all 17, including PCS after being shown that the developer's page says it is licensed and distributed by Mapi Research Trust (the same route as ODI and NDI, which the client excluded). Wording to come from published sources found by Claude, with the owner sending PDFs for gaps (none were needed).
**Reason for the change:** client requirement. The content rules still hold: wording and scoring verbatim from a readable published copy, never from memory.

**Files modified:**
- `backend/apps/outcomes/library/` — new: `PSFS`, `PCS`, `CSI`, `BQ_NECK`, `SPADI`, `KUJALA`, `BERG`, `DGI`, `PRTEE`, `PRWE`, `BCTQ`, `FAAM`, `VISA_A`, `VISA_P`, `VISA_H`, `VISA_G` (1.0.0); `OMPSQ` 1.0.0 → 1.0.1 (released, same questionnaire).
- `backend/apps/outcomes/scoring.py` — missing rule `answered_only`; per-subscale `missing`; `total_needs_subscales`; `weights`; `total_from_subscales`; `total_name`; results mark `prorated` / `answered_only`.
- `backend/apps/outcomes/validation.py` — validation of the above, option `group`, `not_applicable` on single choice, `licence.client_decision`.
- `backend/apps/outcomes/catalogue.py` — purpose texts for the 16 new measures; `NEEDS_PERMISSION` emptied.
- `backend/apps/outcomes/tests.py` — held-list, PSFS and Örebro tests rewritten for the released state; new tests for the rules and every new measure.
- `frontend/src/features/outcomes/` — `outcomes.types.ts`, `outcomes.utils.ts` (Read me facts, answer text with option group), `components/answers/ChoiceInput.tsx` (option headings), `components/MeasureReadMeModal.tsx` (grouped options, N/A on choices), `components/ScoreSummary.tsx` (named main score, "left unanswered" note), `components/OutcomeFeedItem.tsx` and `components/OutcomePrintTemplate.tsx` (named main score).

**Frontend changes:** as above. The Manage library shows 26 of 26 available.
**Backend changes:** as above. Scoring stays data only.
**Database / migrations:** None. The new definitions load on `python manage.py migrate` (post-migrate loader). Loaded into `pms_Trial_DB` on 2026-11-30 at the owner's request (`migrate`, no migrations pending): 26 released platform measures, `OMPSQ` 1.0.1.
**API / data contract:** additive: `scores.total.name`, `scores.total.prorated`, `scores.total.answered_only`; option `group`; `not_applicable` allowed on single-choice items.

**Business rules & decisions:**
- Superseded (2026-11-29): the 2026-11-26 hold rule, for measures on the approved list. Each released-without-permission measure says so in `licence.notes`; PCS (category B) carries `licence.client_decision`.
- Sources (each definition lists them): developer copies where readable (PCS form and manual via the Internet Archive; CSI form and manual; PRWE and PRTEE user manuals); otherwise state or hospital forms (Washington L&I PRTEE, Metro North BCTQ, RACGP SPADI), SRALab / APTA / Brandeis copies (Berg, FAAM, VISA-P, PSFS) and Physiotutors reproductions (Kujala, Bournemouth Neck, VISA-A, VISA-H, FAAM scoring).
- Misprints kept as printed: DGI "good sped", "or not gait deviations"; VISA-P "7-15 mins"; PRTEE "so difficulty you were"; FAAM "during you usual"; BCTQ "difficultly". Evident copy errors corrected from a second copy and noted: Berg items 12 and 14 (Brandeis), VISA-H 8c points 0, 2, 5, 7, 10 (the Physiotutors PDF prints 0, 2, 5, 1, 1; its calculator has 7, 10), PRTEE difficulty end labels (the form's headings are reversed against its own instructions), FAAM "Low impact activities" (missing from the SRALab copy).
- Choices: SPADI total = /130 (the form) not the mean of the subscales (SRALab); BCTQ uses Metro North's averaged scores rather than FESSH's sum to 55; PRWE / PRTEE allow one missing item per subscale (the manuals give no number); VISA question 8 is one question with A, B and C as headings.

**Tests executed:**
- Wording check (scratchpad scripts): every prompt, option, end label, lead-in, heading and instruction sentence of the 16 new definitions compared with the downloaded source text, ignoring case and spacing → 1,500 strings, 1 difference (VISA-P "strong severe pain/unable", printed across two lines of a column).
- `REDIS_URL= ./virt/bin/python manage.py test apps.outcomes --noinput` → 174 tests, OK.
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes.
- `npm run build` → passed; `npx eslint src/features/outcomes` → passed; `npm run lint` → 518 problems (baseline unchanged).
- Manual (scratch copy `pms_scratch_b17`, backend :8001 with `REDIS_URL=`, Vite :3011, Owner): Manage library "26 of 26 approved measures available", no "Awaiting permission" or "Not yet available"; switched on the 17; completed PSFS, VISA-A, FAAM (one N/A), PRWE, BCTQ and PCS to the password save; saved scores matched hand calculations (PSFS 6; VISA-A 47; FAAM ADL 75 with one N/A, sports 75; PRWE 30 + 30 = 60; BCTQ 2 / 2; PCS 13 with 4, 6, 3); VISA-A question 8 headings shown, no overflow at 375 px; BCTQ History card "Severity scale, out of 5" and answer sheet; no console errors, no HTTP errors. Scratch database dropped afterwards; dev database unchanged. CSI, SPADI, Kujala, Berg, DGI, Bournemouth Neck, PRTEE, VISA-P, VISA-H, VISA-G and the Örebro 1.0.1 were checked by unit tests only, not in the browser. Print, download and email were not exercised.

**Known limitations / unresolved issues:** no rights holder has given permission; the request messages in `permission-requests.md` were not sent. A PSFS follow-up does not pre-fill earlier activities. Several measures rest on third-party reproductions, not the developer's copy.
**Regression risks:** scoring of existing measures (unchanged rules; covered by the earlier tests, all passing); the score summary note for older results with missing answers (keeps the old wording).

## 2026-11-28 — Research skill and competitor research (GymEd, Physitrack, VALD MoveHealth)

**Status:** Proposed (research only; nothing built)
**Module / feature:** Project tooling; research for Outcome measures and possible exercise features

**Original behavior:** the project had no Claude Code skills and no research on competing apps.
**Problem / requirement:** the owner asked for a research skill, recorded in a skills file, and for research with separate insights on GymEd, Physitrack and VALD MoveHealth, saved as a new .md file.
**Reason for the change:**
- A project skill makes later research follow the same sourcing and documentation rules.
- The competitor note records what those apps do, so feature decisions can cite it.

**Files modified:**
- `.claude/skills/research/SKILL.md` — new `research` skill: check the product first, gather primary sources, mark vendor claims and conflicts, then write a note in `docs/research/<topic>/` and a Proposed CHANGELOG entry.
- `docs/development/SKILLS.md` — new index of project skills.
- `docs/research/competitor-apps/competitor-apps-research.md` — new note. For each app it covers features, pricing, compliance claims, strengths, gaps and insights for Malasakit, followed by a comparison table and 7 Proposed ideas.
- `docs/development/ARCHITECTURE.md` — repository layout lists `docs/research/` and `.claude/skills/`.
- `CLAUDE.md` — documentation table lists SKILLS.md.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- Every figure in the note is a vendor claim, read on 2026-11-28, unless the note says otherwise. Conflicts are recorded, not resolved.
- "GymEd" is taken to mean gymed.com.au, the Australian exercise-prescription platform, not the unrelated "Gymed" fitness apps.
- Main finding: Malasakit's largest gap against these apps is remote, scheduled questionnaires completed by the patient. Malasakit has no home exercise programs or telehealth.

**Tests executed:**
- None (documentation only).
- Manual: searched `frontend/src` and `backend/apps` for exercise-program and telehealth features (none found) before writing the "Malasakit today" section.

**Known limitations / unresolved issues:**
- Physitrack's built-in measure count, the currency of its "$" prices and VALD's full measure list were not found.
- Support articles were seen only through search results.
- Security certificates were not opened.

**Regression risks:** None (no code changed).

## 2026-11-27 — Setup → Practice: unused Invoicing page removed

**Status:** Implemented
**Module / feature:** Setup → Practice

**Original behavior:** the Practice card listed Locations, Invoicing and Consent Form. Invoicing opened a placeholder titled "Practice Option 2" with generic text about practice locations; it had no invoicing function.
**Problem / requirement:** the owner asked to remove the Invoicing item and its file.
**Reason for the change:** the page did nothing.

**Files modified:**
- `frontend/src/features/setup/Setup.tsx` — removed the `PracticeOption2` import and the `option2` "Invoicing" entry.
- `frontend/src/features/setup/pages/practice/Invoicing.tsx` — deleted.

**Frontend changes:** the Practice card now lists Locations and Consent Form. An old `/setup?card=practice&option=option2` link opens the Setup card grid.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Manage → Bulk Invoicing and all billing features are separate and unchanged.
- No access rule changed: `setup_practice` still covers the two remaining pages.

**Tests executed:**
- `npm run build` (frontend) → passed.
- `npx eslint src/features/setup/Setup.tsx` → passed.
- Search of `frontend/src` for `PracticeOption2` and `practice/Invoicing` → no matches.
- Manual: not checked in the running app.

**Known limitations / unresolved issues:** user manual screenshots 10.1, 12.1 and 33.1 (`frontend/src/assets/manual/`) still show Invoicing in the Practice card. Not retaken or edited.
**Regression risks:** the Setup card grid only.

## 2026-11-27 — Outcome measure cards: clinical doodles in the header, tighter corners

**Status:** Implemented
**Module / feature:** Manage → Clinical → Outcome Measures

**Original behavior:** each card's header was a plain gradient (grey when unbuilt) block with the short name; corners were 12 px.
**Problem / requirement:** the owner asked for stroke-style doodles of clinical items in the card headers, like an attached sheet of icons, and then for a smaller corner radius.
**Reason for the change:** requested look. The drawings were made for Malasakit as inline SVG: the attached image appears to be stock artwork, so it was not copied or traced.

**Files modified:**
- `frontend/src/features/outcomes/components/ClinicalDoodles.tsx` (new) — 15 line drawings; four are placed at the sides of the header, chosen from the measure code.
- `frontend/src/features/outcomes/components/MeasureCard.tsx` — shows the doodles behind the short name; corners `rounded-xl` → `rounded-md`.

**Frontend changes:** as above. The drawings are decorative (`aria-hidden`), ignore the pointer and add no request or package.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Drawings sit at the sides so the short name stays clear; white at 40% on built cards, grey at 50% on unbuilt ones.
- Only the cards changed; buttons, the status label and the switch keep their pill shape.

**Tests executed:**
- `npm run build` (frontend) → passed.
- `npx eslint src/features/outcomes` → passed.
- Manual: the real `MeasureCard` rendered to a static page with the built stylesheet and sample data, screenshots in headless Chromium at 1232 px, 375 px and 288 px wide (built, unbuilt and a long custom short name). Not checked in the running app.

**Known limitations / unresolved issues:** a custom short name long enough to wrap over most of the header runs over the faint drawings; it stayed readable in the check.
**Regression risks:** the Manage library cards only.

## 2026-11-27 — Full Örebro built, hidden until the developer agrees; tick-box and "not working" answers

**Status:** Implemented
**Module / feature:** Clinical → Outcome Measures; Clinical Documentation → Outcomes

**Original behavior:** the full Örebro (`OMPSQ`) was not built ("Awaiting permission"). The engine had no tick-box question and no "does not apply" answer.
**Problem / requirement:** the owner chose to proceed with the clinical-use recommendation (see the entry below). While reading the developer's FAQ it was found that it also says there is no computerized version. Owner decisions (2026-11-27): build it, hide it until the developer replies; score "not working" answers with the average of the other answers.
**Reason for the change:** the work is ready to release as soon as permission arrives, and nothing unapproved reaches clinics.

**Files modified:**
- `backend/apps/outcomes/library/OMPSQ.json` — new, 25 questions, hidden.
- `backend/apps/outcomes/validation.py`, `scoring.py` — `multi_choice`, `not_applicable`, `lead`.
- `backend/apps/outcomes/catalogue.py` — purpose text; new held reason for `OMPSQ`.
- `backend/apps/outcomes/tests.py` — 12 new tests; the held-measure test allows a built, hidden measure.
- `frontend/src/features/outcomes/` — new `components/answers/MultiChoiceInput.tsx`; `AnswerInput.tsx`, `OutcomeQuestionnairePage.tsx`, `outcomes.types.ts`, `outcomes.utils.ts`, `components/MeasureReadMeModal.tsx`, `components/ScoreSummary.tsx`, `builder/builderModel.ts` (type only).
- `docs/research/outcome-measures/permission-requests.md`, `licensing-inventory.md`; FEATURES, ARCHITECTURE, the plan note.

**Frontend changes:** tick-box input; "does not apply" box under a numbered scale; lead-in text; answer text for both on the answer sheet and print; Read me lines for them; a note on the score when answers were filled with the average.
**Backend changes:** validation and scoring for the two new answer kinds.
**Database / migrations:** None. `OMPSQ` 1.0.0 loads, hidden, at the next `migrate`. **Not loaded into the dev database** in this change.
**API / data contract:** definition items may be `multi_choice`, or carry `not_applicable` / `lead`; answers may be a list of option ids or `"not_applicable"`. No endpoint changes.

**Business rules & decisions:**
- Wording and options from the developer's English form, scoring and bands from the developer's FAQ (both read 2026-11-27). Paper-only fields and marking instructions left out; "How long have have you had" kept as printed.
- "Not working" rule: not in the developer's documents. A [Swiss Medical Weekly study](https://smw.ch/index.php/smw/article/download/1787/2458?inline=1) reports mean imputation "as recommended by the author". Owner-approved exception to the content rules.
- Three bands show the FAQ's thresholds; the FAQ gives a range of cut-offs (105 to 112), so the middle band says "possibly".
- Request messages for the developer and for the six measures listed as free are written; **none has been sent**.

**Tests executed:**
- `REDIS_URL= ./virt/bin/python manage.py test apps.outcomes --noinput` → 152 tests, OK.
- `manage.py check` → no issues. `makemigrations --check --dry-run` → no changes.
- `npm run build` → passed. `npx eslint src/features/outcomes` → passed. `npm run lint` → 518 problems (unchanged baseline).
- Wording: a script compared the definition's text with the form's extracted text; everything matched except two-column scale labels, which were checked by eye against the extracted text.
- Browser (headless, scratch database, then dropped), as Owner: hidden card shows "Awaiting permission" with no switch. With a scratch-only released 1.0.1: switched on, Read me, all 25 questions, pain sites (nothing ticked blocks Next), "not working" on 8 and 17, saved with password, total 97.26 matched the hand calculation, History card, answer sheet, print preview; no page overflow at 375 px; no console or HTTP errors. The band label was reworded after this run and covered by the tests.

**Known limitations / unresolved issues:** the developer has not been asked yet; the English form asks "Were you born in Sweden?"; the "other" employment answer has no write-in line; PDF could not be rendered here, so layout was read from extracted text. Download and email of the report were not exercised for this measure.
**Regression risks:** answering, scoring, answer sheets and print for existing measures (shared engine and inputs).

## 2026-11-27 — Outcome Measures: which held measures are stated as free for clinical use

**Status:** Proposed
**Module / feature:** Clinical → Outcome Measures (licensing)

**Original behavior:** 17 approved measures are held as "Awaiting permission" because no clear permission for commercial software was found.
**Problem / requirement:** The owner asked which of them can be used on the basis that Malasakit is used for clinical purposes.
**Reason for the change:** Earlier checks looked mainly at commercial terms, and many rested on search results only.

**Files modified:**
- `docs/research/outcome-measures/permission-requests.md` — new section 4 (clinical-use check); PRWE and CSI rows updated.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- Followed the same day by "Full Örebro built, hidden until the developer agrees" (above).
- Hold rule unchanged. Findings: developer states clinical use is free for 1 (full Örebro); a third-party database says "Free" for 6; only websites or a review for 4; no use terms found for 4; licence or permission indicated for 2.
- "Free for clinical use" does not by itself cover reproduction inside software sold to clinics. Whether to accept it is the owner's decision; not made.

**Tests executed:**
- None (research only; no code changed).

**Known limitations / unresolved issues:** Not legal advice. Mapi's PCS page was unavailable; the BCTQ, Kujala and VISA-A pages and the VISA-G and VISA-H journal pages tried could not be read. Developers were not contacted.
**Regression risks:** None

## 2026-11-27 — Outcome Measures library: card redesign with "Read me"

**Status:** Implemented
**Module / feature:** Manage → Clinical → Outcome Measures

**Original behavior:** Left-aligned page; each card showed the name, a one-line description, question count, score range and version, a Preview button and an on / off switch; the create prompt sat at the bottom.
**Problem / requirement:** Owner requests: cards like a supplied reference image, an on / off switch, no description on the card, and a "Read me" window with description, how it works and purpose. Then: balance the margins (the page sat on the left), more space between cards, the Malasakit gradient on the card tops, Create measure at the top beside the search box, and a divider for each category. Owner chose Malasakit blue and the abbreviation in the top block.
**Reason for the change:** Less text on the page, explanations read on demand, and categories that are easy to scan.

**Files modified:**
- `frontend/src/features/outcomes/OutcomeMeasuresLibrary.tsx` — centred layout, create prompt beside search, ruled category headings with counts, wider card gaps
- `frontend/src/features/outcomes/components/MeasureCard.tsx` (new) — the card
- `frontend/src/features/outcomes/components/MeasureReadMeModal.tsx` (new) — replaces `MeasurePreviewModal.tsx` (deleted)
- `frontend/src/features/outcomes/components/CreateOwnPrompt.tsx` — one-row `inline` form; the workspace keeps the boxed form
- `frontend/src/features/outcomes/outcomes.utils.ts`, `outcomes.types.ts`, `outcomes.api.ts` — scoring and band sentences, band condition and Read me types
- `backend/apps/outcomes/catalogue.py`, `views.py`, `tests.py` — purpose text, returned with one measure; tests

**Frontend changes:** Cards in a grid (5 columns at 1440 px and wider, fewer on narrower screens), 24 px gaps, page up to 1408 px wide and centred. Card top uses the app's `bg-primary-gradient` (same as the top bar) and darkens on hover and press; the card gets a blue outline on keyboard focus. Unbuilt measures are greyed.
**Backend changes:** `PURPOSES` and `purpose_of`; the single-measure library endpoint adds `purpose`.
**Database / migrations:** None
**API / data contract:** `GET /api/outcomes/library/<code>/` adds `purpose` (`{text, source, url}` or null).

**Business rules & decisions:**
- Purpose text was written from a source read for each of the 9 built measures, shown with it in the window. It is paraphrased, and the owner should proof-read it. NPRS, RMDQ: SRALab. GROC: study protocol NCT06187428. STarT Back: GOV.UK case study. PSEQ: NovoPsych (secondary source). Bournemouth: reprint of the 1999 abstract on Chiro.org. MSK-HQ: Oxford University Innovation. HiMAT: tbims.org. Örebro short form: the supplied form.
- "How it works" is generated from the definition, so it cannot disagree with the scoring.
- The reason a measure awaits permission moved off the card (hover text and screen readers only).

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → 140 tests, OK (backend unchanged afterwards)
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes
- `npm run build` → passed; `npx eslint src/features/outcomes` → passed; `npm run lint` → 518 problems (same as the baseline)
- Manual, headless Chrome on a scratch copy of the database (dropped afterwards), as Owner: equal side margins at 1880, 1440, 1280 and 1024 px; no horizontal overflow at 1024 and 375 px; switch on and off; Read me for all 9 built measures and a custom one; Escape closes; Create measure then Cancel returns to the page; no console errors

**Known limitations / unresolved issues:** Safari, Firefox and real touch devices not checked. The page was tested as Owner only (Branch Manager uses the same page). The gradient's mint shows only in the top-right of each block, as in the app's top bar.
**Regression risks:** The create prompt in the Clinical Documentation Outcomes tab shares the changed component.

---

## 2026-11-26 — Outcome Measures, Stage 4: Custom Outcome Measure Builder

**Status:** Implemented. Not committed.
**Module / feature:** Outcome Measures → builder, Outcomes tab, Manage → Clinical → Outcome Measures

**Original behavior:** Clinics could use only the platform library. There was no way to make their own measure.
**Problem / requirement:** The client asks for "Can't find what you're looking for? Create your own outcome measure.", with custom questions, several question types, scoring rules, interpretation rules, trend tracking and progress graphs. Owner decision (2026-11-26): anyone with Edit access to Outcome Measures may create one.
**Reason for the change:** The builder produces a definition in the library's own format, so questionnaires, server scoring, result bands, History, graphs, print and email work without a second system.

**Files modified:**
- `backend/apps/outcomes/custom.py` (new) — builds and validates a definition from the builder's input; excluded-name guard; create, new version, delete; who may manage.
- `backend/apps/outcomes/models.py`, `migrations/0003_custom_measures.py` — `OutcomeDefinition.clinic`, `created_by`.
- `backend/apps/outcomes/services.py` — `visible_definitions()` (platform plus own clinic) used by the library, the definitions list and pinned versions; the loader and retirement touch platform rows only.
- `backend/apps/outcomes/validation.py` — `text` item type (never scored, up to 2,000 characters).
- `backend/apps/outcomes/catalogue.py` — `custom` section, listed after the approved sections.
- `backend/apps/outcomes/views.py`, `urls.py`, `serializers.py`, `admin.py`; `tests.py` (15 new tests).
- `frontend/src/features/outcomes/builder/` (new: `MeasureBuilderPage.tsx`, `QuestionEditor.tsx`, `builderModel.ts`, `fields.tsx`); `components/answers/AnswerInput.tsx` and `TextInput.tsx` (new); `components/CreateOwnPrompt.tsx`, `components/useDeleteMeasure.ts` (new); `OutcomeQuestionnairePage.tsx`, `OutcomeMeasuresLibrary.tsx`, `components/WorkspaceOutcomesPanel.tsx`, `components/MeasurePreviewModal.tsx`, `outcomes.api.ts`, `outcomes.types.ts`.
- `frontend/src/app/App.tsx` — builder routes; `features/clinical-documentation/ClinicalDocumentationWorkspace.tsx` — returning from the builder opens the Outcomes tab.
- Docs: this file, `FEATURES.md`, `ARCHITECTURE.md`, the plan note.

**Frontend changes:**
- The prompt appears at the end of the Outcomes tab (users with Edit) and of the Manage library.
- Builder page: details; questions (single choice, Yes / No, numbered scale, slider, number, free text; headings; required, scored and reverse-scored; add, reorder, delete); scoring (sum, average, percentage; direction; unanswered questions allowed; sub-scores); interpretation rules; live preview with the real answer controls; copyright confirmation. Server messages are shown on the page; leaving with changes asks first.
- Custom measures appear under **Custom**, with Edit and Delete for those allowed.
- Long question text is shown as a paragraph (affects HiMAT).

**Backend changes:** As above.
**Database / migrations:** `outcomes.0003_custom_measures` (two nullable columns). Applied to `pms_Trial_DB` on 2026-11-26 with the owner's approval; no custom measure was created there.
**API / data contract:** New `GET|POST /api/outcomes/custom/`, `GET|PUT|DELETE /api/outcomes/custom/<code>/` (Edit on `outcome_measures`; errors as `{errors: [...]}`). Definition rows add `is_custom` and `can_manage`; library rows add `is_custom`. Items may be of type `text`.

**Business rules & decisions:**
- A custom measure belongs to the clinic group and is never visible to another clinic (404 on its endpoints).
- Create: any user with Edit on Outcome Measures (Owner, Branch Manager, Practitioner by default). Change or delete: its creator, an Owner or a Branch Manager. Switching it on or off stays with the Owner and Branch Manager. A new measure is switched on.
- The server sets the code (`CUSTOM-<clinic>-<random>`), version, licence record, option ids and score ranges.
- Editing publishes the next version (1.0.0, 2.0.0 …); saving without a change makes none. Delete retires it; results and their versions stay.
- The creator confirms the clinic wrote the questions or holds permission. Names matching the client's "Not Included" list are refused.
- Limits: 100 questions, 20 answers per question, 21 numbers on a numbered scale, 10 sub-scores, 10 interpretation rules.

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → Ran 138 tests, OK.
- `… test apps.patients --noinput` → Ran 141 tests, OK. `… test apps.clinics --noinput` → Ran 0 tests (the app has none).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → exit 0. `npx eslint src/features/outcomes` → exit 0. `npm run lint` → 518 problems, unchanged.
- Manual, headless Chromium on a scratch copy of the dev database (dropped afterwards): as a Practitioner, opened the builder from the Outcomes tab; built three questions with a sub-score and two rules; the preview showed the controls; an excluded name was refused with the message; created it, returned to the Outcomes tab, recorded it (13, "High"); edited to version 2.0.0 and recorded again (2, "Low", previous 13); old answer sheet kept the old version and the text answer; print showed band and text. As Owner: library showed it under Custom, opened Edit and returned, deleted it; the History card stayed. No overflow on the builder and the long HiMAT question at 375 px. No console errors; the only error response was the expected refusal.

**Known limitations / unresolved issues:**
- A clinic could type a held questionnaire (section "Awaiting permission") into the builder under another name or its own; only the "Not Included" names are blocked. The confirmation puts that on the creator.
- The builder keeps unsaved work in the browser only. There is no draft status, copying of a measure, or branching or weighted scoring.
- Emailing a custom report was not exercised (same template as print). Safari, Firefox and touch devices were not checked.

**Regression risks:** A clinic that has custom measures cannot be hard-deleted (protected relation). Code reading `OutcomeDefinition` directly must filter by clinic (use `visible_definitions`).

---

## 2026-11-26 — Outcome Measures, Stage 3: terms checked for the remaining measures; HiMAT built, 17 held for permission

**Status:** Implemented. Not committed.
**Module / feature:** Outcome Measures → library; `docs/research/outcome-measures/`

**Original behavior:** 17 approved measures showed "Not yet available".
**Problem / requirement:** Stage 3 of the approved plan: check each measure's source and licence, and build only what passes.
**Reason for the change:** Owner decisions (2026-11-26): hold a measure with no clear permission for commercial software; build HiMAT on its developer's statement; keep PSEQ, the Örebro short form and STarT Back usable in development and confirm their permissions before release.

**Files modified:**
- `backend/apps/outcomes/library/HIMAT.json` (new, 1.0.0).
- `backend/apps/outcomes/catalogue.py` — `NEEDS_PERMISSION` now lists 17 measures, each with the owner to contact.
- `backend/apps/outcomes/tests.py` — 7 new tests; one updated.
- `frontend/src/features/outcomes/OutcomeQuestionnairePage.tsx` — long question text is set smaller.
- `docs/research/outcome-measures/permission-requests.md` (new) — who to ask, what was found and how it was checked, built measures to confirm, request text.
- Docs: this file, `FEATURES.md`, the plan note, `licensing-inventory.md`.

**Frontend changes:** Only the smaller type for long prompts. Held measures show "Awaiting permission" and the owner.
**Backend changes:** As above. No engine change: HiMAT is built as one choice per task using the rating form's bands.
**Database / migrations:** None. `HIMAT` 1.0.0 was loaded into `pms_Trial_DB` (`manage.py migrate`, no migrations pending). It now holds 9 usable definitions and the retired VAS; 6 saved results unchanged.
**API / data contract:** None changed.

**Business rules & decisions:**
- No source granting commercial-software use was found for the 17 held measures; 13 of them rest on search results only (see the permission list).
- HiMAT: 13 tasks, total 0 to 54, higher is better; walking scores 1 to 4; dependent stair tasks 0 to 5 (5 when climbed or descended reciprocally without a rail); independent stair tasks 0 to 4; an optional unscored "Affected side". All tasks required (no source states a missing-answer rule).
- Only the chosen band is stored, not the measured time or distance.
- Wording of the score-0 options and the two stair notes in the option labels is Malasakit's, from the form's instructions.
- Because every remaining measure is held, engine gaps E2, E3, E9, E10, E11 and E12 were **not** built.

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → Ran 123 tests, OK (includes the developer's two worked HiMAT cases, 11 and 40).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → exit 0. `npx eslint src/features/outcomes` → exit 0. `npm run lint` → 518 problems, unchanged.
- Wording: the HiMAT instructions, task prompts and all 52 band labels were found in the rating form's extracted text; both page images were read.
- Manual, headless Chromium on a scratch copy of the dev database (dropped afterwards): the library showed 9 of 26 available and no "Not yet available"; switched HiMAT on; completed the developer's second case → 40 of 54 on the History card and answer sheet; no overflow at 375 px. No console errors or HTTP error responses.

**Known limitations / unresolved issues:** 17 measures wait for permission. HiMAT's author has not been notified. Findings marked "search only" are not verified at a source.
**Regression risks:** None expected beyond the library contents.

---

## 2026-11-26 — Outcome Measures, Stage 2: Global Rating of Change built; PSFS held for permission

**Status:** Implemented. Not committed.
**Module / feature:** Outcome Measures → library, questionnaire, History card, answer sheet, print

**Original behavior:** PSFS and GROC (both Most Used) showed "Not yet available". Scores were written "out of N", which misreads a scale that goes below zero.
**Problem / requirement:** Stage 2 of the approved plan: complete Most Used.
**Reason for the change:** Owner decisions (2026-11-26) after the source check: **hold** a measure whose copyright owner has given no clear permission for commercial software (PSFS and any like it); build GROC with the published scale and Malasakit's own question.

**Files modified:**
- `backend/apps/outcomes/library/GROC.json` (new, 1.0.0).
- `backend/apps/outcomes/catalogue.py` — `NEEDS_PERMISSION['PSFS']`.
- `backend/apps/outcomes/tests.py` — 4 new tests.
- `frontend/src/features/outcomes/` — `outcomes.utils.ts` (`formatScore`, `scaleText`, `scaleTicks`), `components/answers/NrsInput.tsx` (signed numbers, middle label), `ScoreSummary.tsx`, `OutcomeFeedItem.tsx`, `OutcomePrintTemplate.tsx`, `TrendChart.tsx`, `MeasurePreviewModal.tsx`, `OutcomeMeasuresLibrary.tsx`.
- Docs: this file, `FEATURES.md`, the plan note, `licensing-inventory.md`.

**Frontend changes:** On a scale that starts below zero, gains are written "+4", the score is labelled "scale -5 to +5" instead of "out of 5", the graph marks -5, 0 and +5, and the middle label "Unchanged" sits under 0. Other measures look as before.
**Backend changes:** As above.
**Database / migrations:** None. `GROC` 1.0.0 was loaded into `pms_Trial_DB` (`manage.py migrate`, no migrations pending).
**API / data contract:** None changed. The library row for PSFS now has `availability` `awaiting_permission` and a note.

**Business rules & decisions:**
- GROC: one question, whole numbers -5 (very much worse) through 0 (unchanged) to +5 (completely recovered), higher is better. The question "Compared with when you started treatment, how would you describe your condition now?" is **Malasakit's wording**, not a published questionnaire's; the scale is as a study protocol describes it, citing Kamper et al. 2009 (that paper could not be read). No minimal important change is recorded.
- PSFS is not built. Two published copies were read: one says "© P Stratford 1995, reprinted with permission", the other "Reproduced with the permission of the authors". Neither states terms for commercial software.
- The same rule applies to the Stage 3 measures.

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → Ran 116 tests, OK.
- `npm run build` → exit 0. `npx eslint src/features/outcomes` → exit 0. `npm run lint` → 518 problems, unchanged.
- Manual, headless Chromium on a scratch copy of the dev database (dropped afterwards): switched GROC on; Most Used showed PSFS "Awaiting permission" with the reason; the scale showed -5 to +5 with three labels; recorded -3 and +4 through the screens; History card, result list, answer sheet and print preview showed signed scores; no overflow on the question page at 375 px. No console errors or HTTP error responses.

**Known limitations / unresolved issues:** PSFS waits for permission from the copyright owner. The text item type PSFS needs (E5) is not built; it is now planned with the builder.
**Regression risks:** `formatScore` changes only ranges that start below zero.

---

## 2026-11-26 — Outcome Measures, Stage 1: the whole approved library on screen, and MSK-HQ

**Status:** Implemented (plan approved by the owner on 2026-11-26; Stages 2 to 4 are **Proposed / approved, not built**). Not committed.
**Module / feature:** Outcome Measures → Manage → Clinical → Outcome Measures; Clinical Documentation → Outcomes tab; library

**Original behavior:** Only sections with a built measure were shown, sorted by name. Approved measures without a definition file were invisible. The Outcomes tab was a plain list. MSK-HQ was on hold. The development database had only Bournemouth Back, NPRS and Pain VAS.
**Problem / requirement:** The owner wants everything on the client's approved list present in the screens and working, in the client's structure; nothing outside the list. Owner decisions (2026-11-26): no forms are needed from the client, only the content, shown in Malasakit's own questionnaire screen; anyone with Edit access may create custom measures (Stage 4); build MSK-HQ (permission confirmed by choosing that option); load into the dev database after testing.
**Reason for the change:** The approved list is held in code, so every measure can be listed at once while only built ones can be switched on.

**Files modified:**
- `backend/apps/outcomes/catalogue.py` — `APPROVED` (26 measures in the client's order), `ALSO_KNOWN_AS` (RMDQ → "RMQ"), `NEEDS_PERMISSION` (empty so far); `sort_key` follows the client's order.
- `backend/apps/outcomes/services.py` — `library_rows()` returns built and unbuilt measures.
- `backend/apps/outcomes/views.py`, `serializers.py` — library rows add `availability`, `availability_note`, `question_count`, `score_range`; `also_known_as` on library and definition rows; `GET /api/outcomes/library/<code>/` returns one measure for the preview.
- `backend/apps/outcomes/validation.py` — optional item `title` must be text.
- `backend/apps/outcomes/library/MSK_HQ.json` (new, 1.0.0).
- `backend/apps/outcomes/tests.py` — 15 new tests; two ordering tests updated to the client's order.
- `frontend/src/features/outcomes/OutcomeMeasuresLibrary.tsx` (rebuilt), `components/MeasurePreviewModal.tsx` (new), `components/WorkspaceOutcomesPanel.tsx`, `OutcomeQuestionnairePage.tsx`, `components/AssessmentDetailModal.tsx`, `components/OutcomePrintTemplate.tsx`, `outcomes.types.ts`, `outcomes.utils.ts` (`matchesSearch`), `outcomes.api.ts`.
- Docs: this file, `FEATURES.md`, `ARCHITECTURE.md`, the plan note, `source-forms/README.md`, `licensing-inventory.md`.

**Frontend changes:**
- Manage library: counts ("7 of 26 measures available"), search (ignores accents; finds "RMQ"), section filter, Most Used first, every section including Spine → Lumbar / Cervical, cards with question count, score range and version, read-only **Preview**, on / off switch. Unbuilt measures are dashed cards marked "Not yet available" or "Awaiting permission". **Superseded (2026-11-26):** hiding empty sections and marking "Most Used" instead of listing those measures first.
- Outcomes tab: search, collapsible sections with counts, "Manage library" link for the Owner and Branch Manager. Only switched-on measures are listed.
- Questionnaire, answer sheet, preview and print show an item's heading; optional questions say so.

**Backend changes:** As above.
**Database / migrations:** None. `pms_Trial_DB`: `manage.py migrate` run on 2026-11-26 with the owner's approval (no migrations were pending). It loaded `MSK_HQ`, `STARTBACK`, `RMDQ`, `PSEQ` and `OMPSQ_SF` 1.0.0 and retired `VAS_PAIN`; the 6 saved results were kept. Clinic switches were not changed (only Bournemouth Back is on there).
**API / data contract:** `/api/outcomes/library/` now returns unbuilt approved measures too (`id` null, `version` empty) with the new fields. New `GET /api/outcomes/library/<code>/` (Owner / Branch Manager; 404 when not built). Definition items may carry `title`.

**Business rules & decisions:**
- An approved measure is listed even when not built; it can be switched on only when its definition exists.
- MSK-HQ: items 1 to 14 each 4 (Not at all …) down to 0, total 0 to 56, higher is better; the physical activity question is optional and not scored. The form states no missing-answer rule, so items 1 to 14 are required (a rule taken from no source). Licence category B with the owner's confirmation recorded.
- **Content rules for the measures still to build (approved plan):** wording and scoring only from a published source that can be read, never from memory; verbatim; a measure whose owner requires a licence or permission is not built and shows "Awaiting permission" unless the owner confirms permission; without a full reliable source it shows "Not yet available". **Superseded (2026-11-26):** "every measure needs its blank form from the client first".

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → Ran 112 tests, OK (97 before).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → exit 0. `npx eslint src/features/outcomes` → exit 0. `npm run lint` → 518 problems, unchanged.
- Wording: all 108 strings of `MSK_HQ.json` were found in the form's extracted text (compared without spaces and punctuation, because the table layout splits labels); both page images were read.
- Manual, headless Chromium on a scratch copy of the dev database (dropped afterwards): as Owner, the library listed 26 measures with 21 "Not yet available" (before MSK-HQ and the others were switched on) and every section; search "RMQ", "orebro" and no-match; Spine filter showed Lumbar and Cervical; MSK-HQ preview listed 15 questions; switched on seven. No page overflow at 1024 and 375 px; filter chips wrap on wide screens and scroll on a phone. As Practitioner: Outcomes tab sections, collapse, search, no "Manage library" link; completed MSK-HQ (14 × "Slightly" → 42 of 56, activity question skipped); History card, answer sheet and print preview showed the headings. No console errors or HTTP error responses.

**Known limitations / unresolved issues:**
- 19 approved measures are not built (Stages 2 and 3).
- **MSK-HQ:** the owner's form says "All Rights Reserved" and is watermarked **"Sample"**. Obtain Oxford University Innovation's written permission and compare the wording with the licensed copy before production use.
- STarT Back's Keele licence is still unconfirmed.
- The Clinical Documentation screen still cannot be used at phone width. Safari, Firefox and touch devices were not checked.

**Regression risks:** Any consumer of `/api/outcomes/library/` must accept rows with `id` null. Only the Manage page uses it.

---

## 2026-11-26 — Outcome Measures Phase 2: Keele STarT Back, result bands, answer options that share a score

**Status:** Implemented (owner pasted the Phase 2 handoff on 2026-11-26; prompt: `docs/development/prompts/outcome-measures-phase-2-sonnet.md`, Part A). Not committed.
**Module / feature:** Outcome Measures → engine, library, Outcomes tab, History card, answer sheet, print / email

**Original behavior:** A single-choice item could not give two options the same score. `interpretation` in a definition was stored but not used, so no risk group was shown. STarT Back was not in the library. The Örebro short form showed its score without the form's "above 50" band.
**Problem / requirement:** Add the Keele STarT Back Screening Tool from the owner's form, built like the other library measures, and show the bands that the forms state.
**Reason for the change:** STarT Back question 9 has five options of which three score 0 and two score 1, and its result is a risk group. Both needed an additive engine feature (gaps E1 and E6 in the plan note). Bands are data only, never a formula.

**Files modified:**
- `backend/apps/outcomes/validation.py` — option ids (all options of an item or none; unique, lowercase; with ids a value may repeat and the answer must be an id); validation of `interpretation`.
- `backend/apps/outcomes/scoring.py` — an id is scored by its option's value; the first matching band is saved as `scores.interpretation`.
- `backend/apps/outcomes/library/STARTBACK.json` (new, 1.0.0).
- `backend/apps/outcomes/library/OMPSQ_SF.json` — one band, total above 50; licence notes updated. Edited in place at 1.0.0.
- `backend/apps/outcomes/catalogue.py` — docstring now points to section 1 of the plan note (it said section 0).
- `backend/apps/outcomes/tests.py` — 29 new tests.
- `frontend/src/features/outcomes/outcomes.types.ts`, `outcomes.utils.ts` (`answerText` finds options by id; new `bandText`), `components/answers/ChoiceInput.tsx`, `OutcomeQuestionnairePage.tsx`, `components/ScoreSummary.tsx`, `components/OutcomeFeedItem.tsx`, `components/OutcomePrintTemplate.tsx`.
- Docs: this file, `FEATURES.md`, `ARCHITECTURE.md` (ADR-008), `features/outcome-measure-questionnaires.md`, `prompts/outcome-measures-phase-2-sonnet.md` (status line), `research/outcome-measures/source-forms/README.md`, `research/outcome-measures/licensing-inventory.md`.

**Frontend changes:** The band is shown as "Risk group: High risk" on the answer sheet, under the latest score on the History card, and under the scores in the printed report (the same template makes the downloaded and emailed PDF). Results without a band show nothing extra. Choice questions select by option id when the options have ids.
**Backend changes:** As above. `scoring` rules are untouched by bands, so the graph's scoring key does not change.
**Database / migrations:** None. `STARTBACK` and the Örebro short form load on the next `migrate` or `load_outcome_definitions`. `pms_Trial_DB` was only read: it holds `BQ_BACK`, `NPRS` and `VAS_PAIN`, so it has not loaded the 2026-11-23 measures or retired VAS yet.
**API / data contract:** Additive. A definition option may have `id`; the answer for such an item is that string. `scores` gains `interpretation: {label, band}` (band may be null) for measures with bands. `/api/outcomes/definitions/` returns the new keys inside `definition`.

**Business rules & decisions:**
- STarT Back: 9 items; items 1 to 8 Disagree 0 / Agree 1; item 9 scores 0, 0, 0, 1, 1; total 0 to 9 and "Sub Score (Q5-9)" 0 to 5; Low risk = total 3 or less; Medium = total 4 or more and sub-score 3 or less; High = total 4 or more and sub-score 4 or more (form, page 2). Category Spine → Lumbar, Most Used.
- The form states no missing-answer rule, so every answer is required. This rule comes from no source.
- Örebro short form: "Higher estimated risk of future work disability" for a total above 50; no band at 50 or below, because the form names none.
- The headings "Risk group" (STarT Back) and "Risk estimate" (Örebro) are Malasakit's wording, not the forms'.
- Bands are read in order and the first match wins. If a band needs a score that is not valid, no band is given; a later band is never chosen instead.
- A band is saved with the result and is never recalculated.
- Owner decision (2026-11-26): the Örebro band was added to version 1.0.0 in place, because 1.0.0 was not in the dev database and had never been committed or published.
- Item wording is the form's, without its bold type.

**Tests executed:**
- Before the change: `REDIS_URL= backend/virt/bin/python backend/manage.py test apps.outcomes --noinput` → Ran 68 tests, OK.
- After: same command → Ran 97 tests, OK (29 new: option ids and unchanged behaviour without them; band order, inclusive and exclusive bounds, sub-score conditions, invalid score, malformed bands, external scoring; STarT Back layout, every band edge, question 9, required answers, library placement and API storage; Örebro 50 and 51).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → built (exit 0). `npx eslint src/features/outcomes` → exit 0. `npm run lint` (whole project) → 518 problems, unchanged.
- Wording: a script found all 35 strings in `STARTBACK.json` (instructions, 9 questions, option labels, band labels, sub-score name) in the form's extracted text; the form's two page images were read.
- Manual, headless Chromium on a scratch copy of the dev database (`pms_scratch_om2`, backend :8001 with `REDIS_URL=` empty and console email, Vite :3011), dropped afterwards: switched STarT Back on; it listed under Most Used and Spine → Lumbar; completed it twice through the screens with the saving password (all Disagree + Moderately → 0 of 9, Low risk; seven points with Extremely → 7 of 9, sub-score 5, High risk); History card, both answer sheets, print preview and the downloaded PDF showed the band and the question 9 label. An Örebro result of 58 (saved through the API) showed its band; a Bournemouth result showed none. At 375 px the question page and answer sheet had no overflow; the History card at 1024 px had none. No console errors and no HTTP error responses.

**Known limitations / unresolved issues:**
- **STarT Back licence is not confirmed.** Keele's terms for the Screening Tool were not found on the pages read on 2026-11-26. Keele licenses the related STarT MSK Tool. Confirm with Keele University before production use (see the licensing inventory).
- The Clinical Documentation screen cannot be used at 375 px: the patient menu and two columns leave the History card about 29 px wide. That layout was not changed here.
- Emailing a report was not exercised; it attaches the same PDF template that was checked.
- Safari, Firefox and touch devices were not checked.

**Regression risks:** Existing definitions have no option ids and `interpretation: null`, so they validate and score as before. A definition whose `interpretation` is malformed is now rejected at load. Any database that had already loaded `OMPSQ_SF` 1.0.0 without the band would reject the edited file (reported as REJECTED); none is known.

---

## 2026-11-26 — Outcome Measures: Pain VAS retired; forms of measures not on the approved list removed

**Status:** Implemented (owner's instruction 2026-11-26, after the client re-sent the approved list unchanged)
**Module / feature:** Outcome Measures → library; `docs/research/outcome-measures/source-forms/`

**Original behavior:** Pain VAS (`VAS_PAIN`) was in the library and could be switched on, though it is not on the client's approved list. The project kept blank forms of NDI, DASH and HOOS (client: not included) and of PROMIS Pain Interference 4a and FADI (not on the approved list), and the plan note analysed all five.
**Problem / requirement:** Questionnaires the client did not approve must not be included.
**Reason for the change:** Retiring keeps history intact. Saved results reference their definition with a protected foreign key, and a published definition can never be deleted. Retiring hides the measure from everything new.

**Files modified:**
- `backend/apps/outcomes/catalogue.py` — `RETIRED = ('VAS_PAIN',)`.
- `backend/apps/outcomes/services.py` — `retire_measures()`; `load_library()` calls it after publishing the files and reports `(code, 'retired')` once.
- `backend/apps/outcomes/tests.py` — the slider API test now uses a synthetic slider measure instead of VAS; new `RetiredMeasureTest` (2 tests).
- `docs/research/outcome-measures/source-forms/` — removed `not-included/` (NDI, DASH, HOOS) and `not-on-approved-list/` (PROMIS PI-4a, FADI). These were copies; the owner's originals in Downloads were not touched. README updated.
- `docs/development/features/outcome-measure-questionnaires.md` — rewritten around the approved list. The four-type grouping and the analysis of the five removed instruments were taken out (marked Superseded, with history in this CHANGELOG). Phase 2 scope added. Open questions updated.
- `docs/research/outcome-measures/licensing-inventory.md`, `docs/development/FEATURES.md`.
- `docs/development/prompts/outcome-measures-phase-2-sonnet.md` (new) — a self-contained prompt for a Claude Sonnet 5.5 session to carry out Phase 2 (E1 option ids, E6 bands, `STARTBACK` modelled on `BQ_BACK.json`, the ÖMPSQ short form band), plus a reusable template for adding later approved questionnaires. Linked from the plan note's Phase 2 detail. Phase 2 itself is **not** built.

**Frontend changes:** None (a retired measure is already left out by the library and definitions endpoints).
**Backend changes:** `retire_measures()` sets `retired_at` on every version of each code in `RETIRED` that is not yet retired. It runs on every library load, which happens after each `migrate`.
**Database / migrations:** None (no model change). On the next `migrate` or `load_outcome_definitions`, the existing `VAS_PAIN` rows get `retired_at`. Not run against `pms_Trial_DB` in this task.
**API / data contract:** `VAS_PAIN` no longer appears in `/api/outcomes/library/` or `/api/outcomes/definitions/`, and creating a VAS assessment returns 400. Existing VAS assessments are still returned by the list, detail and trend endpoints.

**Business rules & decisions:**
- Only measures on the client's approved list are built in; only their blank forms are kept in the project.
- `VAS_PAIN.json` stays in the library folder so existing results keep their definition. Undo: remove the code from `RETIRED` and clear `retired_at` in the Django admin.
- Phase 2 scope agreed: build only measures with a supplied form (STarT Back and the ÖMPSQ short form band, with option ids and bands). PSFS and GROC wait for their forms. MSK-HQ is held until permission is confirmed.

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python manage.py test apps.outcomes --noinput` → Ran 68 tests, OK (adds: the library load retires VAS and it cannot be switched on; retiring hides it from the definitions list and refuses a new VAS assessment, while an assessment saved before stays in the detail and list endpoints; a second retire does nothing).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- No frontend change, so no build or browser run.

**Known limitations / unresolved issues:** A clinic that had VAS switched on keeps its `ClinicOutcomeMeasure` row (harmless). The client was not asked to confirm the VAS retirement; the owner decided.
**Regression risks:** Any other code listed in `RETIRED` later is retired on the next `migrate`.

---

## 2026-11-26 — Sign-in page: feature highlights back, as liquid glass tiles with a flashlight hover

**Status:** Implemented
**Module / feature:** Auth → Login (`frontend/src/features/auth/Login.tsx`). Follows "Sign-in page redesigned: floating card with a care photo".

**Original behavior:** The redesign of the same day had removed the five feature highlights; the care photo filled the whole left panel with the headline over the hands.
**Problem / requirement:** Bring the highlights back in a visually appealing place that fits the new interface and the brand; then (follow-up) make them modern "liquid glass" with a flashlight-like hover.
**Reason for the change:** A row of five tiles under the support line uses the empty lower area of the photo panel and keeps the headline hierarchy. The glass needs light behind it to read, so two soft brand-colored glows sit behind the row.

**Files modified:**
- `frontend/src/features/auth/Login.tsx` — five tiles (Appointments, Records, Billing, Reminders, Analytics; thin Lucide icons in Healing Mint, white labels) in one row; `moveFlashlight` sets the cursor position on every tile (`--mx`, `--my`); two blurred Care Blue / Healing Mint glows behind the row; the photo now covers the top 72% of the panel and fades into deep blue `#0A284A`, so the hands sit above the headline.
- `frontend/src/index.css` — new `.liquid-glass` / `.liquid-glass-row`: translucent gradient, `backdrop-filter: blur(18px) saturate(170%)`, bright top edge and soft shadow; `::before` is the light on the glass and `::after` the light on the 1 px rim (masked to the border).

**Frontend changes:** As above. **Backend changes:** None. **Database / migrations:** None. **API / data contract:** None.

**Business rules & decisions:**
- The tiles are decorative, not links or buttons: no pointer cursor and no lift, only the light and a small icon zoom.
- The flashlight appears only on devices that can hover; its fade is off for reduced motion.
- The liquid glass effect is not part of the brand guidelines; it uses only palette colors (plus the panel's deep blue).

**Tests executed:**
- `cd frontend && npm run build` → exit 0 (the built CSS keeps the `.liquid-glass` rules, the rim mask and the prefixed backdrop blur). `npm run lint` → 518 problems, unchanged.
- Manual (headless Chromium, running dev server): at 1440×900, 1366×768, 1280×650 and 1024×768 the five tiles sit on one row with no label clipping or overlap and no console errors (1280×650 still scrolls 6 px, as before); at 390×844 the panel is hidden. With real mouse events at 1440 and 1024: no glow at rest, glow on while the pointer is over the row, with the light centred on the hovered tile and reaching neighbouring rims, and off again when the pointer leaves. Checked in Chromium only (not Safari or Firefox), and not on a touch device.

**Known limitations / unresolved issues:** Tiles are hidden under 1024 px with the rest of the photo panel. The photo licence note of the previous entry is still open.
**Regression risks:** Login screen only; the new CSS classes are not used elsewhere.

---

## 2026-11-26 — Sign-in page redesigned: floating card with a care photo

**Status:** Implemented
**Module / feature:** Auth → Login (`frontend/src/features/auth/Login.tsx`). See FEATURES "Landing page" (login note).

**Original behavior:** Two full-height halves: a Primary Gradient panel with headline, five feature pills and a ghost brand icon (2026-11-23), and a form with icon-prefixed inputs on Clinical Cloud.
**Problem / requirement:** Redesign the sign-in page after a reference image supplied by the user: modern, simple, elegant, with an image relevant to the brand guidelines; keep only the font, colors and logo branding.
**Reason for the change:** Follow the reference's structure in the brand's own language: a floating white card on the brand gradient, an inset rounded photo panel with an eyebrow line and a large headline, and a centred, quiet form.

**Files modified:**
- `frontend/src/features/auth/Login.tsx` — new layout. Background: Depth/Primary gradient (`#144A86` → `#0575E6` → mint edge) with a ghost of the brand icon (Media Pack SVG path). Card: white, large radius. Photo panel (desktop only): care photo with a Trust Harbor overlay, eyebrow "Clinic Management System" with a rule, headline "Designed with **Empathy**" (mint, Inter), the cover's support line. Form: logo centred, "Welcome back", filled rounded inputs without leading icons, "Forgot password?" under the password field, Sign in button with the horizontal Primary Gradient, register link at the bottom, copyright under the card. Password toggle now has an accessible label; the error box has `role="alert"`.
- `frontend/src/assets/auth/login-hands-care.jpg` — new, 1800 × 1199, 160 KB, resized from the brand design assets (`hands-care-photo.jpg`, taken from the brand guidelines PDF p31).

**Frontend changes:** As above. The sign-in logic (`handleSubmit`, redirects, error handling) is unchanged.
**Backend changes:** None. **Database / migrations:** None. **API / data contract:** None.

**Business rules & decisions:**
- The reference's "Remember me" and "Sign In with Google" are not included: the app has neither feature.
- The five feature pills of 2026-11-23 were removed to match the simpler reference. Superseded (2026-11-26): the left-panel design of the two 2026-11-23 entries.
- Photo chosen because it shows care without identifiable faces.

**Tests executed:**
- `cd frontend && npm run build` → exit 0. `npm run lint` → 518 problems (the one in `Login.tsx` is the existing `catch (error: any)`).
- Manual (headless Chromium, running dev server): 1440×900, 1366×768, 1024×768 and 390×844 show no horizontal or vertical overflow and no console errors; 1280×650 scrolls 6 px vertically. With the auth request stubbed in the browser (nothing reached the backend): the email is sent lower-cased, a refusal shows the message in the card and as a toast, the password toggle switches the field and its label, and "Go back", "Forgot password?" and "Create one now" point to `/`, `/forgot-password` and `/register`. Not checked: a successful sign-in, keyboard-only use, screen reader.

**Known limitations / unresolved issues:** **The photo's licence is not stated in the brand guidelines (brand notes: ask before reuse). Confirm it before deploying**; swapping it is a one-file change. On screens under 1024 px the photo panel and headline are hidden. The other auth pages (register, forgot password, reset, change password, onboarding) keep the old two-panel design.
**Regression risks:** Login screen only.

---

## 2026-11-23 — Login page: background shape redrawn from the brand icon

**Status:** Implemented
**Module / feature:** Auth → Login (`frontend/src/features/auth/Login.tsx`, left panel). Follows "Login page: left panel aligned with the Malasakit brand cover".

**Original behavior:** The three arches at the bottom right were hand-made CSS boxes (rounded top-right corners). Their proportions did not match the brand icon: widths 24:20:14, large gaps, no shared baseline curve.
**Problem / requirement:** User feedback (with a screenshot of the arches): the shape is not aligned with the Malasakit logo in the brand guidelines.
**Reason for the change:** The brand icon is three bars with rounded tops, widths 3 : 2 : 1, heights 5 : 4 : 3, a gap of about 11% of the tallest bar, and a large curve on the right of the tall bar. The cover uses it as a large ghost shape with a thin white outline. Using the official path removes any drift from the brand shape.

**Files modified:**
- `frontend/src/features/auth/Login.tsx` — the three divs are replaced by one inline SVG using the exact path of `Icon - White.svg` (Media Pack master, viewBox 168×126): white fill at 13% opacity, 1 px white outline at 55% (`vectorEffect="non-scaling-stroke"`), 62% of the panel width (max 520 px), bleeding off the bottom right; decorative (`aria-hidden`).

**Frontend changes:** As above. No other page changed.
**Backend changes:** None. **Database / migrations:** None. **API / data contract:** None.

**Business rules & decisions:** Brand shapes are drawn from the master SVG paths, never re-drawn by hand. The wordmark logo on the Login is unchanged (it was already the master file).

**Tests executed:**
- `cd frontend && npm run build` → exit 0. `npm run lint` → 518 problems, unchanged from before.
- Manual (headless Chromium against the running dev server, `/login`): at 1440 px and 1024 px the shape matches the icon (tall bar with the large curve, middle bar, small bar), stays below the pills and above the bottom edge, does not touch the copyright line, no horizontal scroll, no console errors. A first try at 80% width sat behind the pills and was reduced to 62%.

**Known limitations / unresolved issues:** Shorter windows (under about 700 px high) may place the shape behind the lower pills; it is translucent and decorative. Not checked on a phone (the panel is hidden under 1024 px).
**Regression risks:** None outside the Login left panel.

---

## 2026-11-23 — Login page: logo analysis ("thin", not aligned with the brand logo)

**Status:** Superseded (2026-11-23, see "Login page: background shape redrawn from the brand icon"). The user clarified they meant the three arch shapes on the left panel, not the Malasakit wordmark. The findings below about the wordmark files still hold (byte-identical masters); the size proposal was not built and is withdrawn.
**Module / feature:** Auth → Login logo (`frontend/src/features/auth/Login.tsx`, left panel). The seven other auth pages use the same markup.

**Original behavior:** The left panel shows `Primary Logo - White.svg` at `h-10 w-auto` (40 px high, 252 px wide).
**Problem / requirement:** User feedback: the Login logo looks thin and is not aligned with the Malasakit logo in the brand guidelines.

**Findings (verified):**
1. **The artwork is the brand master.** `Primary Logo - White.svg`, `PrimaryLogo-Colored.svg` and the other `assets/malasakit/*.svg` that have a master are byte-identical to the Media Pack SVGs (compared with `cmp`). The wordmark weight and the three-bar icon match the Logo Usage pages (p12, p13) of the guidelines PDF and the cover. No thin or altered variant exists in the app.
2. **Scale is the difference.** The cover and the PDF show the logo large; the Login shows it at 40 px, so the wordmark's capital M is about 26 px high with strokes near 4 px. In the same panel the new headline is larger than the logo (42 px type at 1440 px wide, cap height about 30 px), so the logo reads as secondary and light. On the cover the logo is about 6.6% of the canvas height; on the Login it is 4.4% at 900 px viewport height (3.7% at 1080 px).
3. **Clear space is respected.** The guidelines' rule is one "M" (about 0.79 of the logo height) on all four sides. At 40 px that is 32 px; the panel padding is 48 px (`p-12`) and 64 px (`xl:p-16`).
4. **Not confirmed:** whether "not aligned" means something other than size (position, spacing to the headline, or a different screen). No screenshot of what the user sees was available beyond the earlier Login capture.

**Proposed change (not built):** In `Login.tsx` render the white logo at `h-14 xl:h-16` (56 px / 64 px high, 353 / 403 px wide; fits the 416 px content width at 1024 px) so its capital M matches the headline's cap height. Keep the file, the aspect ratio and the clear space (padding is already larger than one M). Apply the same size to the seven other auth pages if the owner wants them consistent. No asset change is needed. Do not stretch, recolor or add effects (guidelines p14).
**Files modified:** None.
**Tests executed:** Rendered the master, the cover crop and the 40 px logo side by side in headless Chromium; rendered PDF pages 12 and 13 with PDFKit; compared files with `cmp`. No build or lint run (no code change).
**Known limitations / unresolved issues:** The size values are a recommendation; the guidelines give no minimum or maximum logo size. Waiting for the owner to confirm that size is the concern.
**Regression risks:** None until built; when built, check the pills and headline still fit at 1024 px.

---

## 2026-11-23 — Login page: left panel aligned with the Malasakit brand cover

**Status:** Implemented
**Module / feature:** Auth → Login (`frontend/src/features/auth/Login.tsx`). See FEATURES "Landing page" (login note).

**Original behavior:** The left panel said "Patient Management System", a generic line, and four bullets (Appointment Scheduling, Patient Records, Billing & Invoicing, PhilHealth Integration) over `bg-primary-gradient` with floating translucent circles.
**Problem / requirement:** User feedback: align the login page with the web page and brand guidelines, using the wording and the features shown on the Malasakit cover photo ("Clinic Management System").
**Reason for the change:** Same message everywhere: the cover's headline, support line and five highlights, in the brand's visual language (Primary Gradient with a Trust Harbor wash, white text, mint highlight word, glass pills, arch shapes from the icon). Only the left panel changed; the form is untouched.

**Files modified:**
- `frontend/src/features/auth/Login.tsx` — new left panel: headline "Clinic Management System / Designed with **Empathy**" ("Empathy" in Healing Mint), support line "Built to simplify clinic operations, reduce administrative workload, and support better patient care.", five glass pills in the cover's order (Appointments, Records, Billing, Reminders, Analytics; thin rounded Lucide icons), three translucent arches bottom-right instead of the floating circles. Gradient: `#0575E6` held to 40% → `#5CDB95` at 71°, plus a Trust Harbor `#144A86` wash (60% → 0) bottom-left for text contrast. Copyright line kept.

**Frontend changes:** As above. The panel is still desktop only (`lg` and up); mobile shows the logo and form as before.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Copy and feature names are the cover's. "PhilHealth Integration" is no longer promoted on the login page; it was not on the cover.
- Not changed: the form side (it uses Trust Harbor for "Welcome back"; the brand notes say headings use Steady Slate `#41535B`; left as is because only the left panel was requested).
- The pills are not interactive (list items).

**Tests executed:**
- `cd frontend && npm run build` → exit 0. `npm run lint` → 518 problems, unchanged from before this change (the one error in `Login.tsx` is the existing `catch (error: any)`).
- Manual (headless Chromium against the running dev server, `/login`, read-only): at 1440 px and 1024 px the headline stays on two lines, the five pills render, no horizontal scroll, no console errors. The pills wrap to a second row at both widths (four then one at 1440 px; three then two at 1024 px). First render had the arches crossing the copyright line and a pill, and the support line leaving "care." alone; arches were made smaller and moved to bleed off the right edge, and the support line is balanced. Not checked: sign-in itself (the form is unchanged), screens under 1024 px (the panel is hidden there), keyboard-only use.

**Known limitations / unresolved issues:** Mint "Empathy" sits on the blue-teal middle of the gradient (about the same place as on the cover); the brand notes warn mint text is weak on the mint end, so it was kept on the blue side with the deeper wash. The Inter vs Inter Tight question in the brand notes is still open (the page uses Inter, like the rest of the app).
**Regression risks:** None expected outside the login screen; `animate-float-*` classes are no longer used by this page (they remain in `index.css`).

---

## 2026-11-23 — Outcome Measures Phase 1: client library sections, Most Used, RMDQ, PSEQ, Örebro short form

**Status:** Implemented (approved by the owner the same day: "Start Phase 1"; the grouping was changed during the work to follow the client's library list sent the same day)
**Module / feature:** Outcome Measures → library, Outcomes tab, Manage → Clinical → Outcome Measures

**Original behavior:** The library held NPRS, Pain VAS and the Bournemouth Back Questionnaire, in one flat list sorted by category and name. Any non-empty `category` was accepted and none was shown.
**Problem / requirement:** Start Phase 1 of the questionnaire plan. During the work the client sent the approved built-in library: sections (General Musculoskeletal, Spine → Lumbar / Cervical, Shoulder, Elbow, Wrist & Hand, Hip, Knee, Foot & Ankle, Hamstring, Neurological & Balance), a "Most Used" list, a "not included" list (ODI, NDI, LEFS, DASH / QuickDASH, Oxford Shoulder / Hip / Knee, KOOS, HOOS) and a request for a custom measure builder.
**Reason for the change:** The client's structure replaces the four types proposed in the analysis entry below. RMDQ, PSEQ and the Örebro short form are on the approved list and fit the current engine without changes.

**Files modified:**
- `backend/apps/outcomes/catalogue.py` (new) — sections, Spine sub-sections, legacy category aliases (`pain` → General Musculoskeletal, `back` → Lumbar), the Most Used list (`NPRS`, `PSFS`, `GROC`, `RMDQ`, `STARTBACK`), `classify`, `sort_key`, `most_used_rank`.
- `backend/apps/outcomes/validation.py` — `category` must be a known section or sub-section (or a legacy alias).
- `backend/apps/outcomes/services.py` — `library_for_clinic` sorts by section, sub-section, then name.
- `backend/apps/outcomes/serializers.py` — definitions and library rows add `group`, `group_label`, `subgroup_label`, `most_used_rank`.
- `backend/apps/outcomes/library/RMDQ.json`, `PSEQ.json`, `OMPSQ_SF.json` (new) — version 1.0.0, wording from the source forms.
- `backend/apps/outcomes/tests.py` — synthetic measure category `general_msk`; 13 new tests.
- `frontend/src/features/outcomes/outcomes.types.ts`, `outcomes.utils.ts` (`groupByType`, optional Most Used section), `components/WorkspaceOutcomesPanel.tsx`, `OutcomeMeasuresLibrary.tsx` — section headings, Spine sub-section label, Most Used.
- `docs/research/outcome-measures/source-forms/` — forms re-sorted into `general-msk/`, `spine-lumbar/`, `not-included/` (NDI, DASH, HOOS) and `not-on-approved-list/` (PROMIS PI-4a, FADI); README rewritten.
- `docs/development/features/outcome-measure-questionnaires.md` — new section 0 (client decision, revised phases, builder design, open questions); sections 1 and 5 and gap E7 marked Superseded.
- `docs/research/outcome-measures/licensing-inventory.md`, `docs/development/FEATURES.md`.

**Frontend changes:** The Outcomes tab lists Most Used first, then the sections; Most Used rows show their section (for example "Spine · Lumbar"), and Spine rows show Lumbar or Cervical. The Manage library shows the same sections, without a Most Used section; rows add "Lumbar ·" and "Most Used ·" before the version.
**Backend changes:** Category check, sort order and the four new fields above.
**Database / migrations:** None (no model change). The three new definitions are published by `load_outcome_definitions`, which runs after `migrate`. They were **not** loaded into the dev database `pms_Trial_DB`; they load on its next `migrate` or `load_outcome_definitions`.
**API / data contract:** `/api/outcomes/definitions/` and `/api/outcomes/library/` gain `group`, `group_label`, `subgroup_label` and `most_used_rank` (a number, or null). Nothing removed.

**Business rules & decisions:**
- RMDQ: 24 yes / no statements, score = number of Yes (0 to 24), higher is worse, all required; category `lumbar`; licence A (provisional); in Most Used.
- PSEQ: 10 items 0 to 6, sum 0 to 60, higher is better, all required; category `general_msk`; licence D. Scoring confirmed by secondary sources citing Nicholas 2007 (NovoPsych and others); the paper itself was not read. Their interpretation bands come from a vendor, so none are recorded.
- Örebro short form: item 1 is duration scored 1 to 10, items 2 to 10 are 0 to 10, items 3, 4 and 8 reversed (10 − x); sum 1 to 100, higher is worse; category `general_msk`; licence D. The form's "above 50" band waits for band support (gap E6).
- Wording is copied from the forms, including the forms' own errors: RMDQ "more slowly then usual", PSEQ "whether or not your have", Örebro item 8 anchor "Not chance". The paper-only "Tick one." / "Circle one." are left out of the question text. The instructions keep the forms' "circle" and "tick".
- All three are `approved_for_production: true` (category A and D are allowed, as for NPRS). Their licences were not checked at the source. Because a definition's checksum includes this flag, withdrawing one later needs a new version or retiring it.
- Most Used is the client's fixed list, not based on usage. PSFS, GROC and STARTBACK are listed ahead of their definitions and appear once built.

**Tests executed:**
- `REDIS_URL= backend/virt/bin/python manage.py test apps.outcomes --noinput` → Ran 66 tests, OK (53 before; new tests: category list and legacy aliases, sections, sort order, Most Used, RMDQ all / none / five ticked and missing answer, PSEQ 0 / 60 / mixed and out of range, Örebro minimum 1, maximum 100 and the form's 7 → 3 example, invalid duration, library and definitions API fields and order, RMDQ saved through the API scores 12).
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → No changes detected.
- `npm run build` → built. `npx eslint src/features/outcomes` → clean. `npm run lint` (whole project) → 518 problems, none in the changed files.
- Manual, on a scratch copy of the dev database (`pms_scratch_om`, backend :8001 with `REDIS_URL=` empty, isolated Vite on :3011), dropped afterwards. First pass (four-type grouping, since replaced): switched the three measures on; completed the Örebro short form in the browser with answers chosen to total 36 → the History card showed "36 out of 100" and a 12-hour time; checked that PSEQ shows a 0 to 6 scale and RMDQ shows Yes / No, 1 of 24; the Manage page at 375 px width had no horizontal scroll. Second pass, after the switch to the client's sections: the Outcomes tab showed Most Used (NPRS "General Musculoskeletal", RMDQ "Spine · Lumbar"), General Musculoskeletal (NPRS, PSEQ, VAS, Örebro short form) and Spine (Bournemouth Back and RMDQ, each "Lumbar"); the Manage page showed the two sections with "Most Used ·" on NPRS and RMDQ. The mobile width was not checked again after the switch.

**Known limitations / unresolved issues:** Pain VAS is not on the client's approved list (open question). The Örebro risk band is not shown. No licence of the three new measures was checked at its source. Custom builder not built.
**Regression risks:** A new library file with an unknown category is now rejected at load (the command reports REJECTED). Clients of the definitions API see new fields only.

---

## 2026-11-23 — Outcome Measures: ten owner-supplied questionnaires analysed, organised by type and planned

**Status:** Proposed (analysis and planning only; no application code changed). **Superseded in part (2026-11-23, see the Phase 1 entry above):** the four-type grouping and the `pain/`, `screening/` and `region-specific/` folders were replaced by the client's library sections; NDI, DASH and HOOS are not to be built; PROMIS PI-4a and FADI are not on the approved list.
**Module / feature:** Outcome Measures → library

**Original behavior:** The library holds NPRS, Pain VAS and the Bournemouth Back Questionnaire. Measures are not grouped by type in the Outcomes tab or the Manage library.
**Problem / requirement:** The owner supplied ten questionnaires to add to Outcome Measures and asked for an analysis, an organisation by type, a plan, and the forms kept in the project so later work can refer to them.
**Reason for the change:** Several of the ten need engine features the current library cannot express, and five carry licence restrictions, so the order of work has to be decided before any build.

**Files modified:**
- `docs/research/outcome-measures/source-forms/` (new) — the ten blank forms, renamed and sorted into `pain/`, `screening/`, `general-msk/` and `region-specific/`, with a `README.md` index listing each original file name.
- `docs/development/features/outcome-measure-questionnaires.md` (new) — per-instrument analysis, summary matrix, engine gaps E1–E9 and the phased plan.
- `docs/research/outcome-measures/licensing-inventory.md` — rows for PSEQ, ÖMPSQ short form and MSK-HQ; evidence read from the forms; the "no wording in the repo" rule marked Superseded (2026-11-23).
- `docs/research/outcome-measures/outcome-measures-research.md` — links to the new notes.
- `docs/development/FEATURES.md` — Outcome measures row, deep-dive link and a "Planned questionnaires" known-issue line.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions (findings, not implemented):**
- Four types: **Pain** (PROMIS Pain Interference 4a, PSEQ), **Screening / risk stratification** (Keele STarT Back, ÖMPSQ short form), **General musculoskeletal** (MSK-HQ), **Region-specific** (NDI neck, RMDQ low back, DASH upper limb, HOOS hip, FADI foot & ankle). The existing NPRS and VAS are Pain; Bournemouth is Region-specific (low back).
- The current engine can already score PSEQ, RMDQ, MSK-HQ, NDI, the ÖMPSQ short form (without its band) and DASH's main 30-item score. DASH = `percent_of_max` with up to 3 items prorated; NDI = `percent_of_max` with 1 prorated (matches the form's 16/45 example, 35.56%).
- Engine gaps found in `validation.py` / `scoring.py`: options cannot share a score value (STarT Back item 9); no "not applicable" answer (FADI, NDI); one missing rule per definition, reverse scoring only on total items, and a total is always required (HOOS, DASH modules); no optional sections, free-text or side fields; `interpretation` and `mcid` are stored but never used (STarT Back bands, ÖMPSQ cut-off, NDI MDC); no lookup tables (PROMIS T-score); `category` is stored but never used for grouping.
- Licence: B for DASH, HOOS, NDI, PROMIS PI-4a and MSK-HQ; D for PSEQ, STarT Back, ÖMPSQ short form and FADI; RMDQ provisionally A (its form says it may be adapted for online use).
- Form issues: PSEQ is a scanned image (no extractable text); FADI's instructions mention N/A but the form has no N/A column and no point values; ÖMPSQ item 8 anchor reads "Not chance"; FADI item 9 reads "curves".

**Tests executed:**
- None (no code changed). Text was extracted with pypdf from `backend/virt` and `textutil`; PSEQ and FADI were also read as page images. The ten copies were listed with their SHA-256 prefixes after copying.

**Known limitations / unresolved issues:** Scoring details marked "needs source" in the plan (PROMIS T-score table, HOOS missing-item rule, FADI point values, missing-answer rules for PSEQ, STarT Back, ÖMPSQ and MSK-HQ) were not checked against primary sources. No licence was checked at its source in this task. The forms are copyrighted; keeping them in the repository is the owner's decision.
**Regression risks:** None (no code change).

---

## 2026-11-10 — Hosting comparison: Render vs DigitalOcean (analysis and PDF)

**Status:** Proposed (analysis only; no hosting or code was changed)
**Module / feature:** Infrastructure → Hosting

**Original behavior:** Production runs on Render: Web Service Starter, PostgreSQL Basic-256mb and Key Value Starter, about $24 a month: $7 web, $6 database compute plus $1 for its 1 GB of storage, and $10 Key Value (owner-confirmed 2026-11-14; an earlier draft of the PDF showed $23 because it left the $1 storage out).
**Problem / requirement:** Elpisoft wants to evaluate DigitalOcean (Singapore) for the same three services, within a $30–$40 target, with a 3-page A4 PDF in Elpisoft branding. The product is named "Malasakit" (not "Malasakit PMS") in the document.
**Reason for the change:** None to the system. The decision needs verified prices and a compatibility check before any migration is planned.

**Files modified:**
- None in this repository except these notes. The deliverable is `~/Downloads/Elpisoft_Malasakit_Hosting_Comparison.pdf` (outside the repo); its HTML source was built in a scratch folder and is not kept in the repo.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions (findings, not implemented):**
- Option A, $42.15 a month: App Platform `apps-s-1vcpu-1gb` $12 + Managed PostgreSQL 1 GiB $15.15 + Managed Valkey 1 GiB $15.00. Option B, $70.45: `apps-s-1vcpu-2gb` $25 + PostgreSQL 2 GiB $30.45 + Valkey 1 GiB $15.00. Taxes, the worker and cron service, and standby nodes are not in the totals. Render's pricing page lists database storage at $0.30/GB, while the account is charged $1 for 1 GB; the dashboard should confirm which applies.
- Prices read from the official Render and DigitalOcean pages on 2026-11-10. DigitalOcean's PostgreSQL docs say $15.00 for the smallest plan while its pricing page shows $15.15; the pricing page figure is used.
- Compatibility: `REDIS_URL` feeds Channels (`settings.py`, `CHANNEL_LAYERS`), the Django cache and Celery. DigitalOcean Valkey requires TLS (`rediss://`, port 25061). The installed channels_redis 4.3.0, redis-py 7.3.0, Django `RedisCache` and Celery 5.6.3 code accept `rediss://`; Celery needs `?ssl_cert_reqs=required`. channels_redis uses `EVAL`, `ZADD` and `BZPOPMIN`, none on DigitalOcean's restricted-command list.
- Risks found: 22 database connections on the 1 GiB plan against 100 on Render; Valkey has no backups or restore; from 2026-11-30 new Standard PostgreSQL clusters cannot add standby nodes (Advanced Edition starts at $130 a month per node).
- `backend/gunicorn.conf.py` starts Gunicorn with Uvicorn workers; the request described Daphne. Both are ASGI.

**Tests executed:**
- Reading library source in `backend/virt` for `rediss://` support → done by inspection only. Not run against a live Valkey cluster.
- PDF checks with pypdf → 3 pages, every page 595 × 842 pt (A4), totals $24.00, $42.15 and $70.45 recomputed and found in the text, 8 links present. Each page was inspected as an image.

**Known limitations / unresolved issues:** Render workspace plan (Hobby or Pro) and the worker and cron services were not confirmed from the dashboard. The included disk per DigitalOcean PostgreSQL size was not shown in the page text. The WebSocket support note for App Platform comes from a DigitalOcean tutorial and community answers, not a documented limits page. Performance is not measured.
**Regression risks:** None (no code change).

---

## 2026-11-10 — Practitioner hours across clinics: gaps in the overlap check closed

**Status:** Implemented (analysis 2026-11-09; approved by the owner the same day)
**Module / feature:** Setup → Staff and Permissions → "Clinics for Practitioners"; practitioner availability (Diary, Calendar, booking, online booking). See FEATURES "Roles & permissions" → "Practitioner clinics" and ARCHITECTURE ADR-006 (amended).

**Original behavior:** The overlap rule already existed (2026-10-23, ADR-006): hours at two clinics may not overlap on the same day, back-to-back is allowed. It ran on the user create and update and on `assign_branch` / `update_branch_assignment`. A client still reported saving the same days and hours at a second branch. Reading the code found these gaps:
1. **Add Staff with an existing practitioner's email** loaded the name, phone and discipline but not their current clinics or hours. The form started from default Mon–Fri 8:00 AM–5:00 PM at the chosen clinic and sent only that clinic, with `roles: ['PRACTITIONER']` and a new home clinic. Neither the form check nor the server check ever saw the other clinic. For an Owner the save succeeded and silently deactivated the other clinic, stripped a Branch Manager role and moved the home clinic. For a Branch Manager it was refused with "You can only change working hours at the clinics you manage." The banner also said "independent duty hours (Consumes 1 clinician allocation)", which has been wrong since 2026-10-23. This is the most likely source of the report; it was confirmed by reading the code and by the scratch-database check below, not reproduced on the client's data.
2. `PATCH /api/practitioners/{id}/` (`PractitionerSerializer`, `fields='__all__'`) and `/api/practitioner-schedules/` (writable `ModelViewSet`) wrote hours with no check. No screen or Android code uses them.
3. `assign_branch`, `update_branch_assignment` and `deactivate_branch_assignment` did not lock the person, so two simultaneous saves could both pass the check (unlikely, but possible). `update_branch_assignment` had no transaction.
4. The Staff form never showed a server `duty_schedule` refusal (only a generic "Request failed").
5. The refusal named only the first clashing day.
6. The "All branches" Diary hours came from the combined copy on the profile, which can lag behind the clinic rows (dev data: 9 of 15 differed).
7. Shortening hours or removing a clinic left upcoming appointments outside the hours with no warning.
8. One person with two logins is two practitioners, and nothing links their hours.

**Problem / requirement:** A practitioner must never have overlapping duty hours at two clinics, whichever clinic is being edited. The check must be in the backend and shown in the frontend; availability must stay consistent across Diary, Calendar and booking; existing appointments must never be cancelled, moved or reassigned silently.
**Reason for the change:** Close the gaps around the existing rule instead of building a new scheduling system. Owner decisions (2026-11-09): keep the time-overlap rule (not whole-day); warn, then allow, when upcoming appointments would fall outside new hours; add a duplicate-account warning; do not lock down `/api/practitioners/` beyond its schedule fields.

**Files modified:**
- `backend/apps/accounts/utils/schedule.py` — times compared as `HH:MM` (so `12:00:00` and `12:00` match); `find_overlaps` (all pairs), `schedule_conflicts` (structured list), `conflicts_message` (grouped by clash, 12-hour times), `conflict_error`, `clinic_names`, `proposed_for_branch`, `branch_overlap_error` now returns `{detail, schedule_conflicts}`, `lock_person` (row lock on the user), `appointments_losing_hours`. `overlap_message` removed (replaced by `conflicts_message`).
- `backend/apps/accounts/serializers.py` — `_validate_duty_schedule` raises the grouped message plus `schedule_conflicts`; `_stored_schedule` reads the practitioner's active clinic rows first (the Branch Manager scope check compared against a copy that could drift); `_sync_practitioner_branch_schedules` locks the person first.
- `backend/apps/accounts/views.py` — `assign_branch` locks the person before reading and returns the structured conflict; `update_branch_assignment` and `deactivate_branch_assignment` run in a transaction with the lock; the 409 appointment warning (`_appointment_impact_response`) on `update`, `update_branch_assignment` and `deactivate_branch_assignment`; new `GET /api/users/practitioner-matches/`; cache key `practitioners_v3_` → `practitioners_v4_`.
- `backend/apps/clinics/serializers.py` — `PractitionerSerializer`: `duty_days`, `duty_start_time`, `duty_end_time`, `lunch_start_time`, `lunch_end_time`, `duty_schedule` are read-only.
- `backend/apps/appointments/views.py` — `PractitionerScheduleViewSet` is read-only; the practitioners list builds "All branches" hours from the active clinic rows.
- `backend/apps/accounts/management/commands/report_practitioner_schedule_conflicts.py` — new, read-only report.
- `backend/apps/accounts/test_schedule_conflicts.py` — new, 26 tests.
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx` — existing practitioner: their current hours at every active clinic are loaded, the banner lists them, only the hours (and lunch) are sent (name, roles, home clinic stay as they are); one overlap check across all clinics with the server's wording; server `duty_schedule` errors are shown; 409 dialog; duplicate-name warning with "Use this account". Old single-day `checkScheduleConflict` and the "already assigned, choose a different branch" banner removed.
- `frontend/src/features/setup/pages/users/permissions/PractitionerBranchPanel.tsx` — "Already works at" list, live "Schedule Conflict" box (Save disabled), 409 dialog.
- `frontend/src/features/setup/pages/users/permissions/practitionerSchedule.ts` — `scheduleConflictMessage` (same wording as the backend), `scheduleImpactOf`.
- `frontend/src/features/setup/pages/users/permissions/ScheduleImpactDialog.tsx` — new "Upcoming appointments affected" dialog.
- `frontend/src/features/setup/pages/users/Permissions.tsx`, `services/StaffService.ts`, `types/staff.types.ts` — confirmation flag, `findPractitionerMatches`, new types.

**Frontend changes:** See the files above. Times are 12-hour in the new text and dialog.
**Backend changes:** See the files above.
**Database / migrations:** None. No model change (`makemigrations --check --dry-run` reports no changes). No data is changed; legacy conflicts are only reported.
**API / data contract:**
- 400 conflict responses (`PATCH /users/{id}/`, `assign_branch`, `update_branch_assignment`) gain `schedule_conflicts: [{day, branch_id, branch_name, start, end, other_branch_id, other_branch_name, other_start, other_end}]`. The message text changed (grouped by clash) and still contains "cannot work in two places simultaneously".
- New 409 `{code: 'SCHEDULE_AFFECTS_APPOINTMENTS', detail, affected_count, affected_appointments: [{id, date, start_time, end_time, branch_id, branch_name}]}` (no patient details, first 10) on `PATCH /users/{id}/`, `update_branch_assignment` and `deactivate_branch_assignment`. Nothing is saved; resend with `confirm_appointment_impact: true` to save. No appointment is ever changed.
- New `GET /api/users/practitioner-matches/?first_name=&last_name=` (Owner or Branch Manager, own organisation only) → `{matches: [{id, name, email, clinics}]}`.
- `PATCH /api/practitioners/{id}/` ignores the schedule fields; `/api/practitioner-schedules/` allows reads only (405 on writes).

**Business rules & decisions:**
- Conflict rule (owner, 2026-11-09): **time overlap**, not whole day. Mon 8:00 AM–12:00 PM at A plus Mon 1:00–5:00 PM at B is allowed; back-to-back is allowed. No travel gap. A whole-day rule would have made 2 practitioners in the dev data (two clinics on the same day) invalid.
- Appointment warning: counts future active appointments (`SCHEDULED`, `CONFIRMED`, `CHECKED_IN`, `IN_PROGRESS`; later today counts) that fit the current hours at their clinic but not the new ones. Lunch is ignored in this check. Past, cancelled and already-outside appointments are not counted. Warn, then allow.
- Duplicate-account warning is advisory and matches on first and last name only (the Staff form has no licence field). No merge tool.
- Hours stay per clinic row (`UserBranchAccess`); the profile's combined copy is a mirror.

**Tests executed:**
- `REDIS_URL= virt/bin/python manage.py test apps.accounts.test_schedule_conflicts --noinput` → 26 tests, OK (a first run failed one test of mine that expected `12:00:01` to be an overlap; seconds are intentionally ignored, test corrected to a one-minute overlap).
- `... test apps.accounts` → 165 tests, OK. `... test apps.appointments` → 30, OK. `... test apps.patients` → 141, OK. `... test apps.clinics` → 0 tests found. (`apps.clinical_templates` was not run.)
- `manage.py check` → no issues. `manage.py makemigrations --check --dry-run` → no changes.
- `cd frontend && npm run build` → passed. `npm run lint` → 518 problems, the same count as before the change.
- `manage.py report_practitioner_schedule_conflicts` on the dev database (read-only): 15 practitioners; 0 overlapping clinic rows; 9 profile-vs-row differences; 1 same-name pair whose hours would overlap if they were one person (users 2 and 7, possibly test data); 0 legacy `PractitionerSchedule` rows.
- Manual (isolated stack: scratch copy of the dev database, `REDIS_URL=` empty, ports 8100/3100, then removed; the dev database and the shared Redis were not touched). As Owner: Add clinic with the same days and hours shows "Schedule Conflict" naming both clinics, the days and 12-hour times, and disables Save; Sat/Sun saves; shortening a practitioner's hours with an upcoming Monday appointment opens the dialog, "Go back" keeps the form, "Save anyway" saves and the appointment stays unchanged (checked in the database); Add Staff with an existing practitioner's email loads both clinics' hours, an overlapping Monday period is refused with the grouped message, a back-to-back period saves with both clinics still active and name, phone, roles and home clinic unchanged; typing the name of an existing practitioner shows the duplicate warning, other organisations' practitioners are not listed, "Use this account" switches to the existing-practitioner flow. No console errors besides the form's own validation log. One bug found and fixed during this check: the edit-hours form compared a clinic's new hours with its own current hours.

**Known limitations / unresolved issues:**
- Concurrency is covered by a test that the lock is taken on all three single-clinic endpoints and by sequential refusal, not by two truly simultaneous requests.
- Pending online bookings (`PortalBooking` PENDING) are not counted in the appointment warning.
- The Branch Manager screens (Permissions panel, Add Staff with locked clinics) were covered by backend tests only, not driven in a browser.
- Open (not changed): when availability is asked for a clinic where the practitioner has no row, `get_practitioner_working_windows` falls back to the profile's combined hours instead of "not working here" (existing behavior; changing it could affect Owner+Practitioner users who have no branch restriction). Needs an owner decision.
- Open (not changed, recorded): on `/api/practitioners/` any logged-in user can still DELETE a practitioner (which cancels their future appointments) or change non-schedule fields, and an Owner can reach other organisations' practitioners; F6 (read access to every clinic's schedules and reminder logs for any Owner) is still open.
- A clinic switched off (`Clinic.is_active=False`) still holds the practitioner's hours until the clinic is removed from them.
- Users 2 and 7 in the dev data need an owner decision (one person or two). Nothing was changed.
- Not confirmed: whether the client tested on production and whether production includes the 2026-10-23 release. Run the report command there.

**Regression risks:** Staff form for existing practitioners (hours are now loaded and only hours are sent); the Diary "All branches" availability (now from clinic rows); the Branch Manager scope check (compares against clinic rows); any caller that reads the old message text or `branch_overlap_error`'s old string result (none found in the repo).

---

## 2026-11-06 — Landing page: Why Malasakit nav link, pricing copy and FAQ

**Status:** Implemented
**Module / feature:** Landing site → Navbar, Pricing (home page and `/pricing`), FAQ, Contact; AI chat assistant. See FEATURES "Landing page" and "Subscriptions & pricing", and [features/landing-page-revision.md](features/landing-page-revision.md) §8.

**Original behavior:** The top bar had About, Features, Pricing and FAQ. Pricing said "100% Full Feature Parity" and "Unlimited Owner, Branch Manager and Staff Accounts", had older plan descriptions and a one-line commitment banner. The FAQ had six entries. The training text said the clinic would confirm "the schedule and any fees".
**Problem / requirement:** Client testing feedback (2026-11-06): add a "Why Malasakit" shortcut in the top bar, new pricing subtext, card lines, plan descriptions, custom-plan text, a new "Why Do We Require a 12-Month Commitment?" block, and eight FAQ answers. Owner decisions: apply the wording to the public pages and the AI assistant only (not the in-app Subscription page or Upgrade dialog); training is free.
**Reason for the change:** Client wording copied exactly. Shared text moved into `data/pricing.ts` so the home page and `/pricing` cannot drift apart.

**Files modified:**
- `frontend/src/features/landing/components/Navbar.tsx` — "Why Malasakit" link (id `why-malasakit`) between Features and Pricing; the mobile drawer reuses the same list.
- `frontend/src/features/landing/components/Plans.tsx` — new subtext (bold lead line + paragraph), card lines (the staff line has a role list as a second line through the existing `sublabel`), custom-plan callout, and the commitment block replacing the one-line banner.
- `frontend/src/features/landing/data/pricing.ts` — new plan descriptions and shared-feature strings; new exports `PRICING_INTRO`, `STAFF_ACCOUNTS_LINE`, `CUSTOM_PLAN`, `COMMITMENT_REASON`.
- `frontend/src/features/landing/components/footer-pages/Product/Pricing.tsx` — same header text, card lines, custom-plan text and commitment block; the feature list now starts after the staff line (`SHARED_FEATURES.slice(2)`) so it is not shown twice.
- `frontend/src/features/landing/data/faqs.ts` — eight entries; two new (multi-branch, affordability).
- `frontend/src/features/landing/data/support.ts` — `TRAINING_SUMMARY`: free demo and free training, no fee wording (also shown on the Contact page).
- `backend/apps/common/services/gemini_service.py` — plan lines and the training line (training is free; "a price" removed from the never-promise list).
- `docs/development/FEATURES.md`, `docs/development/features/landing-page-revision.md`, this file.

**Frontend changes:** as above. No new components or dependencies (icon `CalendarCheck`).
**Backend changes:** assistant instruction text only.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Training is free. This supersedes the 2026-10-22 rule that the team confirms "the schedule and any fees" and the "never quote a training price" rule. The other training limits stay: online or on-site within the Negros Island Region only, scheduled in advance, no booking system.
- "Administrators" in the staff list is a job title, as in the client's copy; the system roles are still Owner and Branch Manager.
- Prices, clinician limits and branch fees are unchanged.

**Tests executed:**
- `npm run build` (from `frontend/`) → exit 0 (`tsc -b` and `vite build`).
- `npm run lint` → 518 problems, the same count as before (none new).
- `REDIS_URL= backend/virt/bin/python manage.py test apps.common.test_assistant_prompt --noinput` → 6 tests OK.
- Manual (headless Chromium against the dev frontend on port 3000, read-only): text compared word for word with the client's brief. Passed: the heading kept; the bold lead line and subtext; all three cards (new lines, staff role list, new descriptions, old wording gone); the commitment block (title and three paragraphs); the custom-plan heading and text; the old banner removed; the FAQ (8 questions in order and all 8 answers exact, FAQ 6 with its link and no fee wording); `/pricing` (same text and cards); the Contact page training text (free, no "any fees"); nav order About · Features · Why Malasakit · Pricing · FAQ on one line at 1440 px and 1024 px; the link scrolls the section top to 112 px under the bar from `/`, `/pricing` and `/contact`, identical to the Features link; the mobile drawer lists the five links in order and the link scrolls; no horizontal scroll at 375 px on `/` and `/pricing`; no console errors. Two first-run failures were my test, not the page: a selector that also matched list items inside each card, and a scroll limit I had guessed too tight (the heading sits 260 px down because of the section's top padding).
- Not run: the in-app Subscription page and Upgrade dialog (unchanged by decision); backend tests other than the assistant prompt tests.

**Known limitations / unresolved issues:**
- The in-app Subscription page and Upgrade dialog, and manual Chapter 33, still say "100% Full Feature Parity" and "Unlimited Owner, Branch Manager and staff accounts", so the public and in-app wording now differ.
- The `/pricing` page's own small FAQ list still says "100% of the features" and "unlimited Owner, Branch Manager and Staff accounts", and the explainer under the cards still repeats the minimum-term sentence just above the new commitment block. Both agree in meaning; reword if the client wants identical phrasing.
**Regression risks:** Anything that scrolls to `#plans` (the Features "Learn more" links and the footer) is unchanged. The AI assistant now describes the plans with the new wording, so spot-check a few of its answers when the Gemini key is available.

## 2026-11-01 — User manual: nine new chapters, renumbering and screenshot refresh

**Status:** Implemented
**Module / feature:** Landing site → User Manual (`/user-manual`). See FEATURES "Landing page", [features/user-manual.md](features/user-manual.md) and ADR-009.

**Original behavior:** 26 chapters. Services, the SMS gateway, automated messages, note-template building, prepaid packages, inventory, documents, audit logs and multi-branch reporting were missing or only named in passing. Chapter 14 (Patient Cases) described the retired case session limits; Chapter 4 said SMS was "under development"; chapters 5 and 24 (then 19) said regenerating a QR code invalidates old links; several screenshots (22.3, 24.1, 24.2 and the Chapter 33 set) showed the old "Administrator" label and the old "Professional" plan name.
**Problem / requirement:** Client feedback listing ten missing topics (Services & Pricing, SMS Gateway Setup, Automated SMS & Notifications, Online Booking Links & QR Codes, Clinical Note Templates, Prepaid Packages & Session Tracking, Inventory Management, Audit Logs, Patient Documents & Attachments, Multi-Branch Reporting), with real screenshots. Owner choices: insert the new chapters in their matching parts and renumber; also retake the "Administrator" shots, rewrite the package text in Chapter 14, retake the Chapter 25 (Subscription) shots and remove "SMS under development".
**Reason for the change:** Chapters follow the existing format. Each was written from the code, not from the client's wording, so it states what the product does; the gaps are in the deep dive.

**Files modified:**
- `frontend/src/features/landing/components/user-manual/chapters/` — **new** `Chapter6` (Services & Pricing), `Chapter7` (SMS Gateway Setup), `Chapter17` (Prepaid Packages & Session Tracking), `Chapter18` (Patient Documents & Attachments), `Chapter23` (Automated SMS & Notifications), `Chapter26` (Clinical Note Templates), `Chapter30` (Inventory Management), `Chapter32` (Multi-Branch Reporting), `Chapter34` (Audit Logs & Change History). Renamed with `git mv` and renumbered: old 6–26 → 8–35 (21 files, about 744 number rewrites). Edited: `Chapter4` (SMS text), `Chapter5` and `Chapter24` (regenerate, PNG card and "link closed" wording; new section 24.3 sharing the link and QR code for websites, social media and print), `Chapter14` (menu list, Communication History description), `Chapter16` (payer options, no approved sessions, points to packages), `Chapter25` (no packages online).
- `frontend/src/features/landing/data/manual-registry.ts` — 35 entries sorted by number; existing chapters keep their `chapter-N` ids; search keywords added.
- `frontend/src/assets/manual/` — 41 new screenshots (3420×2002 WebP or one-dialog crops); folders and files of old chapters 6–26 renamed to the new numbers; the misspelt `Screensbot 25.*` files renamed `Screenshot 33.*`; retaken: 22.3, 24.1, 24.2, 33.1, 33.2, 33.2.1 (current UI, no "Administrator" label, "Enterprise" plan name), and 16.3–16.6 (no Pre-Approved Sessions).
- `docs/development/features/user-manual.md` — **new**; `docs/development/FEATURES.md`, `docs/development/ARCHITECTURE.md` (ADR-009), `docs/development/features/landing-page-revision.md` (chapter reference updated).

**Frontend changes:** as above; no new components or dependencies.
**Backend changes:** None.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- Chapter ids stay as permanent URL keys while numbers change (ADR-009), so `#chapter-19` still opens the Patient Portal (now chapter 24).
- Online Booking Links & QR Codes needed no new chapter: Chapters 5 and 24 already covered it, so the text was corrected and section 24.3 added.
- Chapters state limits plainly: no online-booking switch on services, no low-stock reminders, one Clinical Audit page rather than a general activity log, Occupancy as the only branch-filtered report, no versioning of note templates.
- All screenshots use demo data: the owner clinic in a scratch copy of the dev database was renamed ("Malasakit Clinic – Bacolod / South") and every staff and patient name, email and phone was replaced before capture. Uploads went to a scratch media folder.

**Tests executed:**
- `npx tsc -b` and `npm run build` (from `frontend/`) → pass; every renamed image import resolves.
- `npm run lint` → 518 problems, the same count as before (none new).
- Manual (headless Chromium, scratch database, `REDIS_URL=` empty): opened all 35 chapters at `/user-manual#<id>`. Each showed its own "Chapter N", every `N.M` section and screenshot number matched the chapter, every image loaded, and there were no console errors. Search found Inventory, SMS Gateway, Audit Logs and Prepaid Packages and found the QR text in Patient Portal; the sidebar listed 35 chapters in order under 12 parts; previous / next followed the registry; `#chapter-19` opened Patient Portal (chapter 24); chapters 6, 7, 17 and 30 had no horizontal scroll at 375 px. Every new screenshot was viewed. **Regenerate QR** was run: the booking URL did not change and the same address still opened.
- Two of my own checks were wrong and were fixed or discounted: a sidebar test that expected the text "Chapter N" (the sidebar shows a number badge) and a part-title count that included a container element.
- Not run: backend tests (no backend change).

**Known limitations / unresolved issues:** See the table in `features/user-manual.md` §5. In short: SMS for non-main branches and three scheduled follow-up jobs look broken from reading the code (`Clinic.objects.filter(main_clinic__isnull=True)` filters on a Python property) but were **not** run; the regenerate message in the app still says old QR codes stop working; the pairing dialog says "Link to Clinic" but the app button is "Scan QR Code"; Android app screens are not pictured; Chapter 29 and about 127 older screenshots were not audited; Chapter 4 screenshot 4.7 still shows only the Email toggle.
**Regression risks:** Any saved link that uses a chapter number rather than the id (none found in the repo); screenshots and registry entries now depend on the renumbered folder names, so renaming chapters again needs the same rewrite.

## 2026-11-01 — Landing page content revision

**Status:** Implemented
**Module / feature:** Landing site → home page (Hero, About, Features, new "Why Clinics Choose Malasakit"); AI chat assistant. See FEATURES "Landing page" and the [brief](features/landing-page-revision.md).

**Original behavior:** Hero rotated Care, Clinics, Workflows, Health with no subtext. About was headed "Built for Healthcare Professionals", with cards Mission-Driven / Quality First / Customer-Centric and a two-paragraph story that claimed "over 10,000 practitioners". Features was headed "Powerful Features for Your Practice" with six cards. There was no "Why choose" section.
**Problem / requirement:** Owner brief of 2026-11-01: new Hero words and subtext, new About headline, cards and story, ten Features cards under "…for Your Clinic", and a new section with eleven expandable reasons.
**Reason for the change:** Owner-supplied copy, applied word for word. Before coding, each product claim was checked against the code (see the claim check in the brief); everything is backed except two lines noted under Known limitations.

**Files modified:**
- `frontend/src/features/landing/components/Hero.tsx` — words Health, Care, Clinics, Workflow; hidden heading text; subtext paragraph.
- `frontend/src/features/landing/components/About.tsx` — headline, three cards (new icons), three-paragraph story; the "10,000 practitioners" claim is gone.
- `frontend/src/features/landing/components/Features.tsx` — heading; the tenth card is centred on the last row (`lg:col-start-2`).
- `frontend/src/features/landing/data/features.ts` — ten cards with new icons.
- `frontend/src/features/landing/components/WhyChoose.tsx` — **new**, accordion like the FAQ (one open at a time, first open on load, closed panels `inert`).
- `frontend/src/features/landing/data/whyChoose.ts` — **new**, the eleven items.
- `frontend/src/features/landing/LandingPage.tsx` — section added between Features and Plans.
- `backend/apps/common/services/gemini_service.py` — the assistant's feature list now matches the page, limited to what the code backs; says low-stock "warnings", not "alerts".
- `docs/development/features/landing-page-revision.md` — **new**, the brief, claim check, open points. `docs/development/FEATURES.md` — new "Landing page" section and Index row.

**Frontend changes:** as above. No new dependencies; icons are from the installed `lucide-react`.
**Backend changes:** assistant instruction text only.
**Database / migrations:** None.
**API / data contract:** None.

**Business rules & decisions:**
- The owner's text is copied exactly, including "organisation" and "Workflow" (singular).
- Rotating words are used in the order the brief lists them (Health first). The brief also opens with "Smarter Care (animated)"; if Care should show first, reorder the list in `Hero.tsx`.
- The Navbar, the footer About page, the Features bottom line ("Ready to transform your practice?") and the subtitles under the About and Features headings were not changed because the brief did not mention them.

**Tests executed:**
- `npm run build` (from `frontend/`) → exit 0 (`tsc -b` and `vite build`).
- `npm run lint` → 518 problems, the same count as before the change (none new).
- `python manage.py check` → no issues.
- `REDIS_URL= backend/virt/bin/python manage.py test apps.common.test_assistant_prompt --noinput` → 6 tests OK (prices, 12-month rules, "HIPAA-aligned" wording, support limits, training offer).
- Manual: headless Chromium against the dev frontend on port 3000 (read-only, no data touched), 29 of 29 checks passed. They covered every heading, card and item compared word for word with the brief (3 About cards, 3 story paragraphs, 10 Features cards, 11 reasons including the two-paragraph item 4); the subtext directly under the headline; the words appearing in the order Health, Care, Clinics, Workflow with no plural; the new section's position between Features and Pricing; the accordion opening and closing by mouse, Enter and Space; the tenth card centred on desktop; no horizontal scroll at 375 px; reduced motion stopping the rotation with nothing left invisible; no console errors. Screenshots were viewed. The first run had two failures in my test script, not the page (a selector that also matched the About subtitle, and a reader that caught letters mid-animation); both were fixed and the run repeated. A desktop screenshot also showed the subtext ending with a lone word, so it was widened and set to balanced wrapping, then re-checked.
- Not checked: the Hero video (headless Chromium cannot play the MP4), the AI chat's live answers (they need the Gemini key), other screen widths between 375 and 1400 px.

**Known limitations / unresolved issues:**
- "Receive low-stock alerts" (Features card 7) is published as written, but Inventory only shows a red Low Stock count and a per-item flag; nothing is sent. Soften the wording or build notifications.
- "Responsive assistance when you need it" (Features card 10) can be read as always-available help; the rule in `landing/data/support.ts` is email and in-app support on business hours. Published as written; a safer line would be "responsive assistance during business hours".
- The footer About page has its own founding story and was not aligned.
**Regression risks:** Anything that links to a section id or counts feature cards (the Navbar scroll links use `about`, `features`, `plans`, `faq`, unchanged); the AI assistant now describes more features, so recheck a few of its answers when the Gemini key is available.

## 2026-10-31 — Security controls checklist review

**Status:** Proposed (analysis only; no code changed)
**Module / feature:** Security (authentication, sessions, roles, audit, encryption, storage, backups)

**Original behavior:** None (analysis of current behavior).
**Problem / requirement:** The owner is answering an 11-item security checklist (role-based access, audit logs, encryption in transit and at rest, automated backups, disaster recovery, hashed passwords, session timeout, unique accounts, role-restricted viewing/editing, MFA) and asked which items the system meets.
**Reason for the change:** Record the verified answer for each item, so the checklist and later fixes start from the same facts. Each item was checked against the working tree on 2026-10-31, including uncommitted changes. Items 5 and 6 can't be seen in code and are **Owner-confirmed**.

**Files modified:**
- `docs/development/CHANGELOG.md` — this entry.
- `docs/development/ARCHITECTURE.md` — new "Security controls" section; `outcomes` added to the app list.
- `docs/development/FEATURES.md` — Roles & permissions known issues: session and logout findings, F6 status.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Findings:**

| # | Item | Answer | Evidence |
|---|---|---|---|
| 1 | Role-based access controls | Yes, with one gap (F6 below) | Code |
| 2 | Audit logs | Partial | Code |
| 3 | Encryption in transit | Yes; HSTS header not set | Code |
| 4 | Encryption at rest | Partial | Code + provider dashboards |
| 5 | Automated backups | Yes, database only | Owner-confirmed (Render) |
| 6 | Disaster recovery | Yes for the database through Render restore; no written runbook | Owner-confirmed (Render) |
| 7 | Hashed passwords | Yes | Code |
| 8 | Session timeout | Yes, but enforced only in the browser | Code |
| 9 | Unique user accounts | Yes | Code |
| 10 | Restrict viewing/editing by role | Yes, with known gaps F5–F7 | Code |
| 11 | Multi-factor authentication | No | Code |

1. **Roles:** `PermissionGroup` / `FeaturePermission` (None / View / Edit per feature, `accounts/models.py`), clinic and branch scoping in `accounts/utils/rbac.py` and `DiaryBranchScopeMixin`, `IsAuthenticated` by default. **F6 is still open:** `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` (`appointments/views.py`) return `objects.all()` for any `user.is_owner`. Any Owner can therefore list every clinic's practitioner schedules and reminder logs, and can change or delete other clinics' schedules (it is a `ModelViewSet`).
2. **Audit:**
   - Logged with user, IP and browser: clinical notes (`ClinicalNoteAuditLog`, read-only in admin and API), invoices, role changes, private packages, patient merges, PayMongo payments, email/SMS/communication logs, and outcome measures (including views).
   - Not logged: views of patient records, clinical notes and invoices (`VIEWED` exists on notes and invoices but nothing writes it); edits to patient details; logins, logouts and failed logins (failures are counted only in the cache for lockout).
3. **In transit:** production sets SSL redirect, secure session and CSRF cookies, nosniff and `X_FRAME_OPTIONS=DENY`, and the database connection has `ssl_require=True`. `SECURE_HSTS_SECONDS` is not set.
4. **At rest:**
   - Fernet app encryption covers clinical note content and outcome answers (`apps/common/encryption.py`). Production refuses to start without `FIELD_ENCRYPTION_KEY`. There is no key rotation.
   - Patient details, letters, invoices, appointments and files rely on Render and Cloudinary disk encryption, which can only be confirmed on the provider dashboards.
   - Uploaded files go through `MediaCloudinaryStorage`, which uploads as the public `upload` type by default. PDF URL signing in `records/serializers.py` only gets past Cloudinary's strict-PDF delivery and doesn't make files private. Files are therefore **probably reachable by anyone with the URL**; confirm the delivery type in Cloudinary.
5. **Backups:** nothing in code does backups. The owner confirmed Render backups are on. Cloudinary files are not part of Render's backups.
6. **Disaster recovery:** the owner confirmed recovery uses Render's restore. Missing:
   - a written runbook (roles, steps, recovery-time and data-loss targets);
   - any record of a restore test;
   - a plan for Cloudinary files;
   - a safe copy of `FIELD_ENCRYPTION_KEY` outside Render. Without it, a restored database can't decrypt clinical notes.
7. **Passwords:**
   - Hashing is Django's default salted PBKDF2-SHA256 (no `PASSWORD_HASHERS` override).
   - Validators: minimum 8 characters, not common, not all numeric, not similar to user details.
   - Staff temporary passwords expire after 48 hours and must be changed at first login.
   - Lockout: 5 failures per IP+email per 15 minutes, 50 per IP (`login_throttle_service.py`).
8. **Sessions:**
   - Inactivity logout after 10 hours (`useInactivityLogout.ts`). Closing the browser forces a new login (`sessionStorage` marker in `auth.store.ts`).
   - Both checks run only in the browser. The access token lives 10 hours and the refresh token 7 days, both in `localStorage`.
   - The app's logout (`auth.store.ts` `logout`, used by the logout button and the inactivity timeout) clears the browser but **never calls `/auth/logout/`**, so the refresh token is not blacklisted and stays usable for up to 7 days.
9. **Accounts:** `email` is unique and is the login field. Staff accounts are created one by one.
10. **Role-restricted access:** same mechanism as 1. Open gaps:
    - F5: booking into a branch the user can't view works through the API.
    - F6: see item 1.
    - F7: Diary/Calendar/Appointments "View" is not read-only in the user's own branch.
11. **MFA:** none. One-time codes (`otp_service.py`) are used only for Owner sign-up and password reset.

**Business rules & decisions:**
- Owner's checklist wording for 5 and 6: say "database" rather than "all data", because uploaded files are on Cloudinary.
- Proposed fixes, in priority order (none started):
  1. Make logout call the existing `authApi.logout(refreshToken)` so the refresh token is blacklisted.
  2. Scope the two F6 viewsets to the Owner's clinic group, and add tests.
  3. Add `SECURE_HSTS_SECONDS` and `SECURE_HSTS_INCLUDE_SUBDOMAINS` to the production settings.
  4. Shorten the inactivity timeout to 30–60 minutes, the access token to 15–30 minutes and the refresh token to 12–24 hours. Silent refresh on 401 already exists.
  5. Write `VIEWED` audit rows on note and invoice retrieve, and log logins, logouts and failed logins.
  6. Make Cloudinary files private (`authenticated` type with short-lived signed URLs, and migrate existing files).
  7. Write a disaster-recovery runbook (Render restore steps, a safe copy of the encryption key, Cloudinary files, a yearly restore test).
  8. Add TOTP MFA, Owner and Branch Manager first.

**Tests executed:**
- None (analysis only). Findings come from reading the code and grepping `backend/config/settings.py`, `backend/apps/accounts/`, `backend/apps/appointments/views.py`, `backend/apps/clinical_templates/`, `backend/apps/outcomes/`, `backend/apps/records/serializers.py`, `backend/config/storage.py`, `frontend/src/store/auth.store.ts`, `frontend/src/hooks/useInactivityLogout.ts`, `frontend/src/app/App.tsx` and `frontend/src/features/auth/auth.api.ts`.

**Known limitations / unresolved issues:**
- The Render backup plan, frequency and retention weren't recorded; the owner should note them.
- Cloudinary delivery type and backups, and Render/Cloudinary disk encryption, are not verified.
**Regression risks:** None (no code changed).

## 2026-10-31 — Outcome graph tooltip showed the wrong result; times in 12-hour format

**Status:** Implemented (browser retest and backend tests executed)
**Module / feature:** Outcome Measures → progress graph, History card, print / email report

**Original behavior:** Hovering a point on the progress graph showed the first result recorded on that date, not the hovered one. Times showed in 24-hour format (for example 16:43).
**Problem / requirement:** The tooltip must describe the hovered point; times must be 12-hour with AM / PM.
**Reason for the change:** The graph keyed its horizontal axis by the date label, so two results on the same day shared one position and the tooltip resolved to the first. Reproduced in a browser before the fix (hovering a 21 showed the 10 from the same day).

**Files modified:**
- `frontend/src/features/outcomes/components/TrendChart.tsx` — each point is keyed by its result id; tooltip shows date, time, version and the score of that point.
- `backend/apps/outcomes/views.py` — trend points include `completed_at`; `tests.py` checks it.
- `frontend/src/features/outcomes/outcomes.types.ts`, `outcomes.utils.ts` — `formatStamp` now uses a 12-hour clock with uppercase AM / PM (used by the History card, results list, tooltip, print report and email PDF).
- `CLAUDE.md` — new "UI conventions" rule: 12-hour times everywhere.

**Frontend changes:** as above. **Backend changes:** one extra field in the trend response. **Database / migrations:** None. **API / data contract:** `trend/` points gain `completed_at`.

**Business rules & decisions:** Times shown to users are always 12-hour with AM / PM.

**Tests executed:**
- `backend/virt/bin/python manage.py test apps.outcomes --noinput` (`REDIS_URL=` empty) → Ran 53 tests, OK.
- `npm run build` → built. `npm run lint` → 518 problems with and without these changes.
- Browser run on a scratch database copy (dropped afterwards): three results (40 three weeks ago; 10 and 21 on the same day). Before the fix, hovering the 21 showed 10. After the fix, hovering the three points showed 40, 10 and 21, each with its own date, time and version; times read as 12-hour.
- Not re-run: the print and email screens after the time change (they use the same formatter).

**Known limitations / unresolved issues:** Other screens in the app may still show 24-hour times; only the Outcome Measures screens were checked and changed.
**Regression risks:** the graph's x axis labels (short dates now come from a lookup by result id).

---

## 2026-10-31 — Outcome Measures: one History card per measure per case, created / modified, Print and Email

**Status:** Implemented (tests and a browser run executed)
**Module / feature:** Outcome Measures → History feed

**Original behavior:** Every saved result was its own History card, with no record of who created or changed it, and no way to print or email it.
**Problem / requirement:** (1) show who created it and when; (2) who modified it and when; (3) Print and Send via Email icons like the clinical notes; (4) recording the same measure again in the same case must not add a new History card — it must update that card and change its graph (for example 40, then 10, shows the line going down).
**Reason for the change:** One card per measure per case reads as a progress record; each result is still saved as its own row, so no earlier result is overwritten and the history stays auditable.

**Files modified:**
- `frontend/src/features/outcomes/outcomes.utils.ts` — `groupAssessments` (one group per measure in the case; created, modified, latest and previous result), `formatStamp`, `answerText` (moved here).
- `frontend/src/features/outcomes/components/OutcomeFeedItem.tsx` — rewritten as the grouped card; new `OutcomePrintTemplate.tsx`, `PrintOutcomeModal.tsx`, `SendOutcomeEmailModal.tsx`; `utils/pdf.ts` (off-screen A4 render to PDF).
- `frontend/src/features/outcomes/outcomes.api.ts`, `outcomes.types.ts`, `components/AssessmentDetailModal.tsx`, `components/TrendChart.tsx`.
- `frontend/src/features/clinical-documentation/components/WorkspaceRightPanel.tsx` — the timeline now holds one outcome card per measure, placed by when it last changed.
- `backend/apps/outcomes/views.py` (new `email` action), `serializers.py` (`voided_at`, `voided_by_name`), `models.py` (audit action `EMAILED`), `migrations/0002_audit_emailed_action.py`, `tests.py`.

**Frontend changes:** The card shows the measure name and version, how many results are recorded, "Created by" (first result: name, date and time), "Modified by" (latest result or void: name, date and time), the latest score with the previous one, the progress graph for the case (all its results), a "Results (n)" list (each opens its answers and can be voided), and Print and Send via Email icons. Print opens a preview with Print and Download PDF. Email opens a dialog (recipients with the patient's address prefilled, subject, message, the PDF attached) and sends.
**Backend changes:** `POST /api/outcomes/assessments/<id>/email/` (multipart: `to`, `subject`, `body`, `attachment`) validates each address (up to 10), requires a real PDF up to 10 MB, sends from the clinic's address, and writes an `EMAILED` audit entry. Needs `outcome_measures` Edit and the clinic's own data. A send failure returns 502 with a clear message.
**Database / migrations:** `outcomes.0002_audit_emailed_action` (a choices change only; no table or column change).
**API / data contract:** list results gain `voided_at` and `voided_by_name`; new email endpoint above.

**Business rules & decisions:**
- One card per measure per case; each result stays an immutable saved record (a new result never overwrites an old one). A new result adds a point to the graph.
- Created = the oldest result for that measure in the case (any status). Modified = the newest change: a result being recorded, or a result being voided. With a single result, Modified shows the same person and time as Created.
- The card's latest and previous scores ignore voided results; Print and Email are disabled when every result is voided; Email also needs Edit access.
- The report states scores and who recorded them; it makes no improvement claim.

**Tests executed:**
- `backend/virt/bin/python manage.py test apps.outcomes --noinput` (`REDIS_URL=` empty) → Ran 53 tests, OK (adds: voided_by in the list, email sends a PDF and is audited, bad address / non-PDF / missing file rejected, defaults to the patient's address and needs one, other clinic 404, read-only 403).
- `... test apps.records --noinput` → Ran 15, OK. `manage.py check` → no issues. `makemigrations --check --dry-run` → no changes.
- `npm run build` → built. `npm run lint` → 518 problems with and without these changes.
- Browser run on a scratch database copy, dropped afterwards: two results by different users (40, then 10) showed as one card ("2 results recorded", latest 10, previous 40, created by one person and modified by the other, graph with two points); recording the measure a third time through the full flow (answers summing to 21, password) still showed one card with "3 results recorded", latest 21, previous 10, modified by the new recorder and three points on the graph; the Results list; the print preview (header, created / modified, scores, graph, results table, latest answers); the email dialog built a PDF and sent — the captured message had the right subject and recipient and a 2-page PDF attachment; a mail-backend failure showed "The email could not be sent" and kept the dialog open. Notes in the same timeline kept their actions.
- Not run: the print window (browser Print / Download buttons were not exercised, only the preview and the PDF used by email); `apps.clinical_templates` tests.

**Known limitations / unresolved issues:**
- The email dialog has no contact suggestions list (the clinical-note email dialog has one); addresses are typed or the patient's is prefilled.
- The PDF is an image-based A4 render, like the clinical-note PDF; long reports are cut across pages.
- Results from before this change group automatically; there is nothing to migrate.
**Regression risks:** the History timeline merge in `WorkspaceRightPanel.tsx`; the shared `AssessmentDetailModal`.

---

## 2026-10-31 — Outcome Measures: full-page questionnaire flow, password confirmation, History cards, Bournemouth Back Questionnaire

**Status:** Implemented (tests and a browser run executed)
**Module / feature:** Outcome Measures → assessment screen, History feed, library

**Original behavior:** Choosing a measure opened a dialog with every question on one screen and saved immediately. Saved results appeared only in the Outcomes tab's own list; the History feed showed notes only (supersedes the earlier dialog flow in the entry below).
**Problem / requirement:** A test-style flow: choose a measure → full page with no top bar → description and "Get Started" → one question per page with Previous / Next and draggable scales → "Save" on the last question → password prompt (Back / Enter) → the result appears in the case's History.
**Reason for the change:** Requested by the owner (reference screenshots of a numbered, draggable 0 to 10 scale and a History card with a progress graph).

**Files modified:**
- `frontend/src/features/outcomes/OutcomeQuestionnairePage.tsx` (new) — the full-page flow, leave warning, save with password.
- `frontend/src/features/outcomes/components/`: `PasswordConfirmDialog.tsx`, `OutcomeFeedItem.tsx` (new); `answers/RangeTrack.tsx` (new, shared draggable track), `answers/NrsInput.tsx` (numbered gradient bar plus draggable track), `answers/SliderInput.tsx`, `TrendChart.tsx` (optional case filter), `WorkspaceOutcomesPanel.tsx` (now only a launcher); `AssessmentForm.tsx` removed.
- `frontend/src/app/App.tsx` — route `/patients/:patientId/cases/:caseId/outcome-measures/:definitionId` (outside the patient layout, so no top bar or sidebar).
- `frontend/src/features/clinical-documentation/components/WorkspaceRightPanel.tsx` — assessments join the History timeline.
- `frontend/src/features/outcomes/outcomes.api.ts`, `outcomes.types.ts` — password on create, case filter on trend, `instructions`.
- `backend/apps/outcomes/views.py`, `serializers.py`, `validation.py`, `tests.py`; `library/BQ_BACK.json` (new).

**Frontend changes:** see files. Previous keeps answers; Next stays disabled until a required question is answered; the last page shows "Save" and opens the password dialog; a wrong password shows an error and nothing is saved; success returns to the case workspace. The History timeline shows each result as a card (date and time, measure, version, who recorded it, score, progress graph for that case, "View answers"). Notes keep their order; each result is placed above the first note created before it.
**Backend changes:** `POST /api/outcomes/assessments/` requires `password` (the recording user's own). It is checked with `check_password` before anything is saved; wrong tries use the login throttle (5 per 15 minutes, then 429). The password is never stored, logged or returned. A definition may carry `instructions`. A category B instrument can be approved for production only with `licence.permission_confirmed` true and a `permission_note`; category C never.
**Database / migrations:** None.
**API / data contract:** `password` (required) added to the assessment create request; `patient_case` filter (already supported by the list) now used by `trend/`.

**Business rules & decisions:**
- Only the person recording needs the password; it is checked against the logged-in user.
- Bournemouth Back Questionnaire (`BQ_BACK`): wording is from the form the owner supplied; scoring is the sum of the seven 0 to 10 items (0 to 70, higher is worse) as stated in an open article (Kamonseki et al., Sao Paulo Med J 2019, PMC9744002). That article gives no missing-answer rule and no minimal important change, so every answer is required (as the form's instructions say) and no MCID is recorded.
- The form cites the original paper as J Manipulative Physiol Ther 1999;22(9); PubMed lists it as 22(8): 503-510. The library uses the PubMed volume and issue.
- Licence: category B. The owner states they hold permission (the form reads "With Permission from: Bolton JE, Breen AC"). The written permission and whether it covers use inside Malasakit for every clinic are not in the repository; the owner should keep it on file and confirm its scope.

**Tests executed:**
- `backend/virt/bin/python manage.py test apps.outcomes --noinput` (`REDIS_URL=` empty) → Ran 48 tests, OK (adds: password required, wrong password saves nothing, five wrong tries lock out even the right password, right password after a wrong one saves, password not returned, Bournemouth scores a sum of 35 for all-5 answers and needs every answer, permission-confirmed licence rules).
- `... test apps.records --noinput` → Ran 15, OK. `manage.py check` → no issues. `makemigrations --check --dry-run` → no changes.
- `npm run build` → built. `npm run lint` → 518 problems with and without these changes.
- Browser run on a scratch database copy (backend :8001, `REDIS_URL=` empty), dropped afterwards: switched Bournemouth on in Manage; launched it from the Outcomes tab; the page covered the top bar; description and instructions showed; Next was disabled until answered; clicking the track set a value; Previous kept it; keyboard and the numbered bar set others; last page showed "Save"; a wrong password showed "Incorrect password." and stayed on the page; the right password saved, returned to the workspace and showed a History card with score 30 out of 70 (the sum of the seven answers given), a graph and "View answers". A note and a result showed together with the note actions intact. Mobile width (390 px) checked.
- Not run: browser test of the 429 lockout message (covered by a backend test); `apps.clinical_templates` tests.

**Known limitations / unresolved issues:**
- After saving, the workspace opens on its default tab (Templates) and History; it does not return to the Outcomes tab.
- Five wrong passwords lock that user's login for 15 minutes (shared counter).
- Appointment link comes from the workspace's router state and is not covered by an API test.
- A reload of the questionnaire page loses unsaved answers (a leave warning is shown).
**Regression risks:** the History feed in `WorkspaceRightPanel.tsx` (merged timeline), the new route, the questionnaire inputs shared by all measures.

---

## 2026-10-31 — Outcome Measures library, assessments and progress graph; chart markers and Back chart

**Status:** Implemented (backend, frontend, tests run) · Pending owner actions listed below
**Module / feature:** New `outcomes` app; Clinical Documentation workspace; Manage → Clinical; clinical-note chart field

**Original behavior:** Outcome measures were a free-text `records.OutcomeMeasure` table nobody used. Chart fields allowed freehand pen only, with no left/right information, and there was no Back chart.
**Problem / requirement:** A versioned library of outcome measures that clinics switch on or off, server-scored assessments with history and a progress graph, and chart markers with view and side (see [docs/research](../research/outcome-measures/outcome-measures-research.md)).
**Reason for the change:** Follows ADR-008 (separate app, immutable versioned definitions, answers encrypted, scores computed on the server).

**Files modified:**
- `backend/apps/outcomes/` (new): `models.py`, `validation.py`, `scoring.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`, `admin.py`, `migrations/0001_initial.py`, `management/commands/load_outcome_definitions.py`, `library/NPRS.json`, `library/VAS_PAIN.json`, `tests.py`.
- `backend/config/settings.py`, `backend/config/urls.py` — app registered, routes under `/api/outcomes/`.
- `backend/apps/patients/services/merge_service.py` — a patient merge now moves `OutcomeAssessment` rows.
- `frontend/src/features/outcomes/` (new): API, types, answer inputs (`NrsInput`, `SliderInput`, `ChoiceInput`, `NumberInput`), `AssessmentForm`, `AssessmentDetailModal`, `TrendChart`, `WorkspaceOutcomesPanel`, `OutcomeMeasuresLibrary`.
- `frontend/src/features/clinical-documentation/ClinicalDocumentationWorkspace.tsx`, `context/ClinicalWorkspaceContext.tsx` — new "Outcomes" tab (shown with `outcome_measures` View access).
- `frontend/src/features/manage/Manage.tsx` — Manage → Clinical → "Outcome Measures".
- `frontend/src/features/clinical-template/components/ChartDrawingCanvas.tsx`, `utils/chartViews.ts` (new), `utils/chartMapping.ts`, `components/TemplateBuilder.tsx`, `components/ViewClinicalNoteModal.tsx`, `frontend/src/types/clinicalTemplate.ts` — marker tool, view / side, `back` chart type.
- `frontend/src/assets/charts/back-chart.webp` (new) — the posterior (back) view cropped from the existing `body-chart.webp` (789 x 1536).

**Frontend changes:** Outcomes tab (start an assessment, history, progress graph, open or void a result); Manage page with an on/off switch per measure; chart field gets Pen / Marker tools, numbered markers with a note each, an editable list, and a read-only list in the feed.
**Backend changes:** See files. Definition rows are immutable (code, version and content cannot change; delete is refused). Answers are validated against the definition (type, option, range, step), scored on the server, and stored encrypted with `FieldEncryptor`; scores are stored in plain form with a copy of the scoring rules used.
**Database / migrations:** `outcomes.0001_initial` (tables `outcome_definitions`, `clinic_outcome_measures`, `outcome_assessments`, `outcome_assessment_audit_logs`). **Not applied to the development database**; applied only to a throw-away scratch copy.
**API / data contract:**
- `GET /api/outcomes/definitions/` (enabled measures, with items)
- `GET /api/outcomes/library/` and `POST /api/outcomes/library/<code>/` `{enabled}` (Owner or Branch Manager only)
- `GET/POST /api/outcomes/assessments/`, `GET .../<id>/`, `POST .../<id>/void/`, `GET .../trend/?patient=&code=`
- Chart annotation: markers are stored in the existing `doodle_data` list as `{tool:'marker', x, y, view, side, note, color, chart_version}`. x and y are 0 to 1 of the image. No backend change was needed; older notes have no markers.

**Business rules & decisions:**
- Only definitions with `licence.approved_for_production = true` appear in a clinic's library; the loader refuses to approve a category B or C instrument.
- Turning a measure off never deletes results; a saved result keeps the version, questions and scoring rules it was taken with. A repeat assessment is a new row. A mistake is voided with a reason, not edited.
- Missing answers are never counted as zero: a score is "no score" unless the definition's own rule allows missing items.
- The graph joins only results scored by the same rules, shows the direction text from the definition, and makes no "improvement" claim.
- Slider: stored value is the exact number; no default position, so an untouched slider is not an answer; validated for range and step on the server.
- A patient is visible to the user by the same branch rule as the patients list.
- Deviations from the plan: `DRAFT` status not built (only `COMPLETED` / `VOIDED`); `PainScaleInput` not reused (it shows an empty answer as 0); markers live in `doodle_data` instead of a new `points` key; no region IDs (no SVG exists to take them from).

**Tests executed:**
- `backend/virt/bin/python manage.py test apps.outcomes --noinput` (`REDIS_URL=` empty) → Ran 40 tests, OK (validation, scoring on synthetic test-only definitions, immutability, loader, clinic library, assessments, history after a new version, void, trend, merge).
- `... test apps.records --noinput` → Ran 15, OK. `... test apps.patients --noinput` → Ran 141, OK.
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes.
- `npm run build` (from `frontend/`) → built. `npm run lint` → 518 problems with and without these changes (none new).
- Browser run against a scratch DB copy (backend on :8001, `REDIS_URL=` empty), then dropped: switched NPRS and VAS on in Manage; Outcomes tab; empty submit refused; NPRS 7 saved and scored 7 of 10; slider showed "Not answered" until used, keyboard moved it to 5 mm, a click set 40 mm, saved as 40; history, progress graph, detail view, void with reason, and the mobile (390 px) bottom sheet. Charts: markers on the Back, Body and Head charts gave the expected view and patient side (front/back left-right, side views); a note saved and reopened in the editor and the history feed with its markers and note; the stored annotation held the markers with 0 to 1 coordinates.
- Not run: `apps.clinical_templates` tests (no backend change there); API tests that link an appointment to an assessment (only the case link is tested).

**Known limitations / unresolved issues:**
- The body, head, hand and feet chart images were created by the owner with Gemini (AI-generated). Whether those images can be used commercially depends on Google's terms for that tool, which have **not** been checked here; the owner should confirm. The Back chart inherits this status.
- Only NPRS and Pain VAS exist, both licence category D (generic scales, no owner found) and marked approved by the plan's decision. **The owner must confirm** this before clinics rely on them. No RMDQ, PSFS or any licensed instrument is included because no verified wording or licence exists.
- No SVG charts, regions or spine chart: no licensed source yet. The Back chart is a crop of the owner's body chart.
- Marker notes are not printed (the image with the numbered markers is); `ClinicalNotePrintTemplate` is unchanged.
- The old Reports → "Outcome Measures" page still shows note-completion rates. `ClinicalNoteViewSet` and `AttachmentViewSet` still let an Owner see every clinic's rows.
- A patient with no clinic-enabled measures sees an empty state pointing to Manage.

**Owner actions before this is live:** run `python manage.py migrate` on each environment (applies `outcomes.0001`; since the follow-up fix below it also loads the library); switch the measures on per clinic in Manage → Clinical → Outcome Measures; confirm the licence status of NPRS and VAS.
**Follow-up 2026-10-31 (Implemented):** the Manage page showed "No measures are available yet" on the development database, which had `outcomes.0001` applied but no definitions loaded (the library was only loaded by the manual `load_outcome_definitions` command). `apps/outcomes/apps.py` now publishes the library files in a `post_migrate` handler, so every `migrate` fills or refreshes the library (idempotent; a problem is logged and does not fail `migrate`). `apps.outcomes` tests: Ran 40, OK, including a check that the migrated test database already holds NPRS. The development database was not changed by Claude: run `python manage.py migrate` (or `load_outcome_definitions`) once to load the two measures.
**Regression risks:** the clinical-note chart field (new tool state, `touch-action: none` on the canvas, Back chart type); the Workspace tab bar; the patient merge (new model moved).

---

## 2026-10-31 — Outcome Measures & Anatomical Charts: research record and records-endpoint scoping

**Status:** Implemented (endpoint scoping, tests run) · Research recorded in `docs/research/` (the proposed design was built later the same day, see the entry above)
**Module / feature:** Records → Outcome Measures; Clinical Documentation charts

**Original behavior:** `OutcomeMeasureViewSet` and `NoteTemplateViewSet` returned every clinic's rows to any user with the Owner role. The outcome-measures endpoint only required a login (no `outcome_measures` permission check) and accepted a patient from any clinic on create.
**Problem / requirement:** Outcome Measures, Back / Body / Head charts are planned. Their licensing research had to be recorded in the repo, and the existing endpoint had a cross-clinic data leak that the new feature would build on.
**Reason for the change:** Fix the leak first, in a small independent change, and record the research as research, not as built behavior.

**Files modified:**
- `backend/apps/records/views.py` — `OutcomeMeasureViewSet` limited to patients of the user's clinic or its branches (Owners included), now uses `HasFeaturePermission` with `outcome_measures`; `NoteTemplateViewSet` Owner bypass removed (same clinic filter as other roles).
- `backend/apps/records/serializers.py` — `OutcomeMeasureSerializer.validate_patient` rejects a patient outside the user's clinic.
- `backend/apps/records/test_outcome_measures.py` — new, 8 tests.
- `docs/research/outcome-measures/{outcome-measures-research.md, licensing-inventory.md, dataset-inventory.json}` — new, metadata only.
- `docs/research/anatomical-charts/{anatomical-charts-research.md, licensing-inventory.md, chart-manifest.json}` — new, metadata only.
- `docs/development/{FEATURES.md, ARCHITECTURE.md}` — new Outcome Measures section and ADR-008 (Proposed).

**Frontend changes:** None.
**Backend changes:** As listed above.
**Database / migrations:** None.
**API / data contract:** Same URLs (`/api/outcome-measures/`, `/api/note-templates/`). Rows from other clinics are no longer returned; users whose role has no `outcome_measures` access get 403; a create for another clinic's patient returns 400.

**Business rules & decisions:**
- Owners are limited to their own clinic like every other role.
- No questionnaire wording or scoring text is stored anywhere in the repo until a licence is confirmed.
- The four existing `.webp` charts were created by the owner with Gemini (AI-generated); see the 2026-10-31 outcome-measures entry for the open licence question.

**Tests executed:**
- `backend/virt/bin/python manage.py test apps.records --noinput` (with `REDIS_URL=` empty) → Ran 15 tests, OK (the 8 new tests plus the existing case-document tests).
- The 8 new tests run against the pre-change `views.py` and `serializers.py` → 7 failed, 1 passed, so they do exercise the fix.
- `python manage.py check` → no issues. `python manage.py makemigrations --check --dry-run` → no changes detected.
- Manual: none.

**Known limitations / unresolved issues:**
- `ClinicalNoteViewSet` and `AttachmentViewSet` in the same file have the same Owner bypass; left unchanged because they are in use and outside the approved chunk. Needs a decision.
- `OutcomeMeasure.practitioner` is not checked against the clinic on create.
- No frontend code calls the legacy outcome-measures endpoint, so nothing visible changes.
- Licensing results come from public pages and are not legal advice; see the inventories.
**Regression risks:** Any hidden consumer of the unscoped endpoints; the note-templates change affects Owners only. Re-check the note-template screens.

---

## 2026-10-26 — Block Event "Schedule Conflict" only for the people being blocked

**Status:** Implemented and tested in the browser; frontend only. No migration. Nothing committed.
**Module / feature:** Block Events: conflict check in the create form and when a block is dragged on the Calendar.
**Original behavior:** Saving a block compared its time with **every appointment on screen**, whoever it belonged to. A block for Janine at 9:45–10:15 showed "Schedule Conflict" because John Doe had a Second Consultation then.
**Problem / requirement:** Owner: the conflict must appear only when the person with the appointment is among those being blocked.
**Files modified:**
- `frontend/src/features/appointments/hooks/useBlockConflictDetection.ts` — the block time may name `practitionerIds`; only those practitioners' appointments can conflict. Omitted/null = clinic-wide (everyone); an empty list = nothing can conflict.
- `frontend/src/features/appointments/components/AddEventModal.tsx` — the affected practitioners are the ticked people (plus "Include me"), mapped from user to practitioner; with nobody ticked, the clicked column.
- `frontend/src/features/appointments/Diary.tsx` — passes the user→practitioner map (`practitionerIdByUserId`).
- `frontend/src/features/appointments/Calendar.tsx` — dragging an existing block now checks only the appointments of the practitioners that block affects (`affected_practitioner_ids`; clinic-wide blocks check everyone).
**Business rules & decisions:** Unchanged otherwise: a conflict still only asks for confirmation, and still never removes or refuses an appointment.
**Tests executed:** `npx tsc -b` → clean; eslint on the four files → identical findings to `HEAD`. Manual (scratch copy of the dev database, removed afterwards; John has a 9:45–10:15 "Second Consultation", the Calendar filtered to Janine): (1) a block for Janine at 9:45–10:15 saved with no conflict modal, affecting only Janine; (2) the same block with "Include me" (John) showed "Schedule Conflict" naming John's Second Consultation. Not run: dragging a block in the browser (type-checked only); there are no frontend unit tests for the hook.
**Known limitations:** `AddDragEventModal.tsx` (not used anywhere) still uses the unfiltered check. A selected person who is not a practitioner has no appointments, so they never conflict.
**Regression risks:** Block creation and block drag-and-drop confirmations.

---

## 2026-10-26 — Block Event: "Where / Location" can be typed and is optional

**Status:** Implemented and tested. **Needs a migration** (`appointments.0024_block_appointment_location`, one new optional column; not applied to the dev database). Nothing committed.
**Module / feature:** Block Events (Diary / Calendar): create form, edit form, hover card.
**Original behavior:** The "Where / Location" input in the create form was a placeholder with a hard-coded `value=""` and no state, so nothing could be typed, and the backend had no field to keep it (this was also the cause of the React "`value` prop without `onChange`" console warning).
**Problem / requirement:** Owner: the field cannot be typed in, and it should be optional.
**Files modified:** `backend/apps/appointments/models.py` (`BlockAppointment.location`, CharField up to 200, blank, default empty), `migrations/0024_block_appointment_location.py` (new), `serializers.py` (read and write), `test_block_appointments.py` (+3 tests), `frontend/src/types/appointment.ts`, `AddEventModal.tsx` (state and input, label "(optional)", sent trimmed), `EventViewModal.tsx` (shown as "Where", editable), `BlockHoverCard.tsx` ("Where" row, only when set).
**Database / migrations:** `appointments.0024_block_appointment_location`: additive, existing blocks get an empty location. Run `python manage.py migrate appointments`.
**API / data contract:** `location` (string, optional, max 200) accepted on create and update, returned on every block.
**Tests executed:** `manage.py test apps.appointments` → 30 OK (default empty, saved, edited, cleared, 201 characters refused); `apps.accounts` and `apps.patients` unchanged and passing; `makemigrations --check` → none pending after the new file. `npx tsc -b` → clean; eslint on the three components → no new findings. Manual (scratch database copy where I applied the migration; removed afterwards): typed "Conference Room A", saved; a second block left empty saved with an empty location; opening the block shows "Where: Conference Room A", the edit form is prefilled, changing it to "Room B" saved; the console warning no longer appears.
**Known limitations:** Free text only; not searchable or shown on the Calendar block itself (only the hover card and the block's details). The unused `AddDragEventModal` was not changed.
**Regression risks:** Block creation and editing; any API client sending a longer location now gets a 400.

---

## 2026-10-26 — Block Event pre-selects and locks the practitioner the Calendar is showing

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Diary → "Event" tab of the slot options → Create Block Event (`AddEventModal`), practitioners list API.
**Original behavior:** The Block Event form always opened with nobody selected. A manager who filtered the Calendar to a practitioner (e.g. Sofia) and added a block for her still had to find and tick her, and could forget.
**Problem / requirement:** Owner: when the Calendar shows a practitioner, that practitioner is auto-checked in the form and cannot be unchecked, because the event is being added to her calendar.
**Owner decisions (2026-10-26):** a filter on yourself locks you in too ("Include me in this event" ticked and disabled); a double-click in a practitioner's column in "Show All" locks that practitioner the same way.

**Files modified:**
- `backend/apps/appointments/views.py` — each entry of the practitioners list now carries `user_id`; the cache key moved to `practitioners_v3_*` (also in `accounts/views.py::_invalidate_practitioners_cache`) so cached lists without it are not served.
- `backend/apps/appointments/test_block_appointments.py` — +1 test (the list carries `user_id`).
- `frontend/src/features/appointments/Diary.tsx` — works out the user behind the clicked column, or the filtered practitioner, and passes `lockedUserId`.
- `frontend/src/features/appointments/components/AddEventModal.tsx` — new prop `lockedUserId`: another practitioner is pre-selected, shown with a lock ("Open in the calendar") and cannot be unticked (click, Select All / Deselect All leave them in); yourself → "Include me" ticked and disabled with "You are viewing your own calendar". Helper text updated.
- `frontend/src/features/clinics/clinic.api.ts` — `Practitioner.user_id` comment.
**API / data contract:** `GET /api/appointments/practitioners/` entries gain `user_id`. Saving is unchanged: a "Selected Users" block with no practitioner column; the existing permission rules still apply (a refusal appears if the user may not block that practitioner).
**Business rules & decisions:** The lock is a form convenience, not a backend rule: the backend still decides who may be blocked. The edit form (existing blocks) has no lock.
**Tests executed:** `manage.py test apps.appointments` → 27 OK; `apps.accounts` → 139 OK; `apps.patients` → 141 OK; `check` → no issues. `npx tsc -b` → clean; eslint on the three frontend files → 9 findings, identical to `HEAD`. Manual (scratch copy of the dev database, removed afterwards), manager-practitioner "John", practitioners "Sofia" and "Reyes": (A) Calendar filtered to Sofia → Event → Sofia ticked and locked, "1 selected"; clicking her and "Deselect All" left her ticked; saving gave a block with no column scope, `affected = [Sofia]`, creator not included. (B) Filtered to John → "Include me" ticked and disabled. (C) "Show All", double-click in Sofia's column → Sofia locked the same way.
**Known limitations:** If the practitioner's user is not in the clinic users list the form cannot show their row, but the id is still sent. Not checked: Week and Month views, a Staff user filtered to themselves, and the case where the user lacks permission to block the locked practitioner (the existing backend refusal message appears on save).
**Regression risks:** Block Event creation from the Diary (the form no longer starts empty when a practitioner is shown); the practitioners list cache was reset once by the key change.

---

## 2026-10-26 — Block Appointments block only the selected practitioners (production bug)

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Diary and Calendar → Block Appointments (`AddEventModal`, `EventViewModal`, `BlockHoverCard`, `Calendar.tsx`); `backend/apps/appointments/`; patient portal availability. See FEATURES "Appointments → Block Appointments".

**Production bug (client report):** a user who blocked another PT's schedule (leave of absence) also had their own schedule blocked.
**Confirmed root cause (read from the code, then reproduced in a browser):**
1. `BlockAppointmentCreateSerializer.create()/update()` added the creator to `visible_to_users` on every "Selected Users" block (so the creator could see it), and `participant_practitioner_ids` plus the Calendar column filters treated that list as "who is blocked", so the creator's column showed the block.
2. `AddEventModal` always sent `practitioner` = the clicked column, or in Week View the logged-in practitioner, even when other users were selected. Booking availability reads only that field, so the creator's bookable time was really blocked.
3. The selected practitioner's bookable time was never blocked: every availability query used `practitioner = X OR practitioner IS NULL`, ignoring the selected list. A block without a practitioner blocked everybody.
4. `EventViewModal` hid the current user from the list but kept the stored creator id, so a creator could not remove themselves.
5. No backend rule on whose schedule may be blocked: any logged-in user could block anyone, also by calling the API.

**Owner decisions (2026-10-26):** reuse the selection list (no migration), the creator is never added automatically and is blocked only via a new "Include me in this event" checkbox; Owner / Branch Manager / Frontdesk-Staff with Diary Edit may block other practitioners (Practitioners only themselves), enforced in the backend; a block never refuses or removes regular appointments (it is a display and availability rule only).

**Files modified:**
- `backend/apps/appointments/models.py` — `BlockAppointment.affecting(practitioner)` (the one rule), `is_clinic_wide`, `affected_practitioner_ids()`.
- `backend/apps/appointments/serializers.py` — write serializer: `include_creator`, creator no longer auto-added, selected users must belong to the clinic, permission check on every newly affected practitioner; read serializer: `affected_practitioner_ids`, `is_clinic_wide`, `creator_included`.
- `backend/apps/appointments/block_permissions.py` — new: `blockable_practitioner_ids(actor)`.
- `backend/apps/appointments/views.py` — creators always see their own blocks; `create`/`update`/`partial_update` use the write serializer and answer with the read serializer; two availability queries use the rule; view-only Diary access is reported first.
- `backend/apps/patients/serializers.py`, `patients/views.py` — portal booking and portal slots use the same rule.
- `backend/apps/appointments/management/commands/report_block_creator_participants.py` — new, read-only legacy report.
- Tests: `appointments/test_block_appointments.py` (new, 26), `patients/test_case_limit_retirement.py` (expectation updated for bold merge fields, a leftover of the 2026-10-24 letters change), `accounts/test_diary_branch_access.py` (fixture: a block at the manager's own clinic is no longer scoped to another branch's practitioner).
- Frontend: `types/appointment.ts`, `features/appointments/utils/blockAffects.ts` (new), `Calendar.tsx` (all Day / Week / compare column filters, plus the single-column Day view that did not filter at all), `AddEventModal.tsx`, `EventViewModal.tsx`, `BlockHoverCard.tsx` ("People Involved" is now "Blocked for").

**Frontend changes:** The create form has a "Who is blocked" section: only the people you select are blocked; "Include me in this event" (off by default); with nobody selected the block applies to just the column you clicked; it asks you to choose someone when no column applies. People selected → no practitioner column is sent. The edit form shows the creator as a checkbox ("Include me…" or "Include <name>…"), prefilled, and always sends it. A column shows a block when it is clinic-wide or the practitioner is affected.
**Backend changes:** see Files modified. A selected block with no practitioner is no longer clinic-wide; "Myself only" with no practitioner blocks the creator's own practitioner column.
**Database / migrations:** None (`makemigrations --check` → no changes).
**API / data contract:** `POST/PATCH/PUT /api/block-appointments/` accept `include_creator` (write-only); responses are always the read shape (now with `id` on create) plus `affected_practitioner_ids`, `is_clinic_wide`, `creator_included`. Refusals are 400 with `visible_to_user_ids` naming the practitioners.

**Permissions (backend):** Owner: any practitioner. Branch Manager: practitioners of the Diary branches they may change (managed clinics plus Diary Edit grants). Frontdesk / Staff with Diary: Edit: practitioners of their own clinics. Practitioner: only themselves. Non-practitioner people in the list are only given visibility. On an edit, only newly added practitioners are checked.

**Tests executed:**
- `manage.py test apps.appointments` → 26 OK (creator not blocked, two practitioners, own block, include-me, clinic-wide, each role, direct API refusal, edit swap, legacy correction, booking over a block still allowed, legacy report). `apps.patients` → 141 OK; `apps.accounts` → 139 OK; `apps.letters` → 27 OK. `check` → no issues.
- Mutation checks: re-adding the creator → 5 fail; dropping the permission check → 6 fail; old availability rule → 6 fail; restored → 26 OK.
- `npx tsc -b` → clean. `npx eslint` on the changed files: the 3 findings are the ones that existed before (nothing new).
- Manual (scratch copy of the dev database, removed afterwards), logged in as a Branch Manager who is also a practitioner, double-clicking a slot in her own column → Event: the new form shows; selecting only Dr Santos saved a block with no practitioner scope, `affected = [Santos]`, creator not included. Booking availability at the block time: Santos BOOKED, the manager and Dr Reyes AVAILABLE. The manager's own Day view shows no block; "Show All" shows it only in Santos's column. Editing the block (swap Santos for Reyes) → affected `[Reyes]`, creator still not included.

**Known limitations / unresolved:**
- **Legacy production data:** the dev database has no blocks, so the size on production is unknown. Old "Selected Users" blocks still include their creator, and old blocks scoped to the creator's column still block them. Run `manage.py report_block_creator_participants` on production to count them. Nothing was changed; fix them by editing the block (untick "Include me"), or decide a bulk rule with the owner.
- Block permissions also apply to people the creator selects in a meeting: a practitioner cannot select another practitioner (refused with a message).
- `GET /api/appointments/available_slots/` returns 500 for every request (it imports a name that does not exist, `ClinicService`; the line is unchanged since before this work and no frontend code calls it). Not fixed here.
- A pre-existing React console warning on the create form (the Where/Location input is hard-coded `value=""`).
- Staff appointment creation still ignores blocks, by owner decision (a block never refuses a booking).
**Regression risks:** Calendar and Diary block display (every column filter and the single-column Day view); portal booking availability (a "selected users" block no longer blocks the whole clinic); who can create blocks for whom.

---

## 2026-10-26 — About page: "Our Story" rewritten

**Status:** Implemented. No migration. Nothing committed.
**Module / feature:** Landing site, About page.
**Original behavior:** Story said Malasakit was founded by "a team of healthcare professionals and software engineers" and ended with "proud to serve hundreds of healthcare practitioners and clinics across the region".
**Problem / requirement:** Owner: say it was founded by a clinician, a physiotherapist, and built by software engineers and developers based in Bacolod City, Negros Occidental, Philippines, 6100; add the vision and meaning of the name; end with who it serves, with no numbers.
**Files modified:** `frontend/src/features/landing/components/footer-pages/Company/About.tsx` (four paragraphs). Supersedes the open point in the "statistics removed" entry (the "hundreds" claim is gone).
**Business rules & decisions:** The owner's outline had blanks ("Started with a Vision...", "Malasakit is a..."); they were filled with wording already on the site (clinics struggling with fragmented systems; "Malasakit" means compassion in Filipino). The owner should read the final text.
**Tests executed:** `npx tsc -b` → clean; `npx eslint` on the file → clean. Not run: the page in a browser.
**Regression risks:** None.

---

## 2026-10-26 — About page: statistics removed

**Status:** Implemented. No migration. Nothing committed.
**Module / feature:** Landing site, About page.
**Original behavior:** A row of four figures: 500+ Active Users, 150+ Healthcare Facilities, 1M+ Patient Records, 99.9% Uptime. They were fixed text in the page, not read from any data.
**Problem / requirement:** Owner: remove the statistics for now; the site must be honest with clients.
**Files modified:** `frontend/src/features/landing/components/footer-pages/Company/About.tsx` — the `stats` list and the Stats section removed.
**Tests executed:** `npx tsc -b` → clean; `npx eslint` on the file → clean. Not run: the page in a browser.
**Known limitations / open:** The Our Story section still says "Today, we're proud to serve hundreds of healthcare practitioners and clinics across the region", which is also an unverified number; left as is until the owner decides.
**Regression risks:** None.

---

## 2026-10-26 — Careers page removed

**Status:** Implemented. No migration. Nothing committed.
**Module / feature:** Landing site (public footer pages).
**Original behavior:** A public Careers page at `/careers`, linked from the footer's Company column.
**Problem / requirement:** Owner: the page is not needed; remove the file completely.
**Files modified:** `frontend/src/features/landing/components/footer-pages/Company/Careers.tsx` — deleted; `frontend/src/app/App.tsx` — import and the `/careers` route removed; `frontend/src/features/landing/components/Footer.tsx` — the "Careers" link removed.
**API / data contract:** None. **Business rules & decisions:** `/careers` now falls through to the app's normal not-found handling; no redirect was added.
**Tests executed:** `npx tsc -b` → clean; `npx eslint` on `App.tsx` and `Footer.tsx` → clean; a search of `frontend/src`, `frontend/public` and `docs` finds no remaining "careers" reference. Not run: the site in a browser.
**Known limitations:** Outside links to `/careers` (search results, bookmarks) will no longer lead anywhere.
**Regression risks:** None beyond the footer's Company column (now About, Blog, Contact).

---

## 2026-10-24 — Merge-field values print bold with proper spacing

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Letters: template toolbar (Letter / Client / Case field menus), letter writer and generated letters.
**Original behavior:** A merge field in the template (e.g. First Name) became plain text in the patient's letter ("John Doe" looked like the rest of the text). Inserting fields from the toolbar added no spaces, so two fields next to each other could join ("JohnDoe"). Values went into the HTML unescaped, and a value containing a backslash could break the replacement.
**Problem / requirement:** Owner: the values shown in the patient letter must be bold and spaced properly.
**Files modified:** `backend/apps/letters/services.py` (`replace_variables`, new `_render_value`, `RAW_HTML_VARIABLES`), `backend/apps/letters/tests.py` (+5 tests), `frontend/.../editor/EditorToolbar.tsx` (`insertVariable`).
**Backend changes:** Each resolved value is HTML-escaped and wrapped in `<strong>` (the signature image is the one exception and stays raw). An empty value removes the field and one following space, so "Dear {{title}} {{first_name}}" has no double space; the replacement can no longer misread a backslash in a value.
**Frontend changes:** Inserting a field adds a space before it unless it starts a line or follows a space, opening bracket or quote, and a space after it only when text follows that is not a space or closing punctuation. Typing a comma right after the last field gives "[Last Name],".
**Database / migrations:** None. **API / data contract:** `preview` / `generate` content now contains `<strong>` around values.
**Business rules & decisions:** Every merge field prints bold (also dates and clinic fields), as the owner asked for values to be bold; each field is bolded separately, the space between "John" and "Doe" is plain text. Only letters generated from now on are affected; saved letters keep their stored HTML.
**Tests executed:** `manage.py test apps.letters` → 27 OK (bold per field, space preserved, escaping and backslash value, empty value without a double space, raw-text variable, unknown field). `npx tsc -b` → clean; eslint on `EditorToolbar.tsx` → clean. Manual (scratch database copy, removed afterwards): inserting First Name then Last Name from the Client menu gave "Dear [First Name] [Last Name]," with the comma typed directly after; a letter created from a template with those fields showed "Dear John Doe," and "Born 02/01/1990." with each value at font weight 700, in the letter writer.
**Known limitations:** Not checked in a rendered PDF (the HTML uses plain `<strong>`, which the PDF engine supports). The viewer, print window and the saved-letter page use the same stored HTML but were not opened separately. A field typed directly before text with no space ("[Name]text") gets a space only when inserted before existing text.
**Regression risks:** Every merge field in every new letter prints bold; templates that already put the field inside bold or headings show it bold anyway.

---

## 2026-10-24 — Follow-up: the appointment's branch wins for the letterhead

**Status:** Implemented and tested (backend tests); not checked in a browser. No migration. Nothing committed.
**Problem / requirement:** Owner: a patient of Branch A with an appointment at Branch B must get Branch B's letterhead (where the appointment was created). The previous change used the patient's branch only.
**Rule now:** letterhead clinic = the appointment's clinic, else the patient's `home_branch`, else the patient's clinic (`LetterGeneratorService.letterhead_clinic(patient, fallback, appointment)`). Supersedes the "patient's branch only" rule of the entry below; the older "writer's clinic" is still not used.
**Files modified:** `letters/services.py`, `views.py` (`generate`, `preview`, and `letterhead?patient=&appointment=`), `serializers.py` (a saved letter uses its own appointment), `tests.py` (+3 tests; 22 run, the new class also re-runs the patient-branch tests), `frontend/.../letterTemplates.api.ts` (`getLetterhead(branchId, patientId, appointmentId)`), `ClinicalLetterEditor.tsx` (passes the appointment).
**Tests executed:** `manage.py test apps.letters` → 22 OK; `npx tsc -b` → clean. Not run: a browser check.
**Known limitations:** The appointment only counts when the letter is created for one (from an appointment, `initialAppointmentId`). A letter written from the case's Letters tab with no appointment uses the patient's branch, so it still shows Branch A for a Branch A patient. An appointment of a different patient is ignored.
**Regression risks:** Letterhead on letters tied to appointments; the viewer for those letters.

---

## 2026-10-24 — Letterhead follows the patient's branch

**Status:** Implemented and tested (backend tests); not checked in a browser. No migration. Nothing committed.
**Module / feature:** Letters: letterhead of generated letters, the letter writer (`ClinicalLetterEditor.tsx`), the viewer.
**Original behavior:** The letterhead was the appointment's clinic, else the clinic of the person writing the letter. A practitioner who works at Clinics A and B could put Clinic B's letterhead on a Clinic A patient's letter.
**Problem / requirement:** Owner: the letterhead (clinic name, logo, address) must be that of the clinic branch the patient belongs to. Example: patient of Clinic A, practitioner assigned to A and B → Clinic A letterhead.
**Reason for the change:** One rule everywhere: `LetterGeneratorService.letterhead_clinic(patient)` = the patient's `home_branch`, else the patient's `clinic`.

**Files modified:** `backend/apps/letters/services.py` (resolver), `views.py` (`generate`, `preview`, and `letterhead` accepts `?patient=<id>`, 404 for a patient outside the user's clinic group), `serializers.py` (the letter's `clinic_profile` uses the patient's branch, so the viewer and print also change for older letters), `tests.py` (+4 tests), `frontend/.../api/letterTemplates.api.ts` (`getLetterhead(branchId, patientId)`), `ClinicalLetterEditor.tsx` (fetches the patient's letterhead).
**Database / migrations:** None. **API / data contract:** `GET /api/letters/templates/letterhead/?patient=<id>` added; `clinic_profile` in letter responses now reflects the patient's branch.
**Business rules & decisions:**
- The appointment's clinic no longer decides the letterhead (before it did). Decision taken from the example (the patient's branch rules); say if a letter for an appointment at another branch should use that branch instead.
- Previously generated PDFs keep the letterhead they were created with; the viewer and print show the patient's branch.
- Supersedes the earlier rule "letterhead = the appointment's clinic, else the writer's clinic".
**Tests executed:** `manage.py test apps.letters` → 15 OK; mutation (resolver returns the writer's clinic) → tests fail, restored → 15 OK. `npx tsc -b` → clean; eslint on the API file → clean. **Not run:** a browser check of the writer.
**Known limitations:** The template editor still previews the letterhead of the chosen Location (or your clinic) with a sample patient; real letters use the patient's branch. A patient with no `home_branch` uses the patient's clinic (the main clinic for older records).
**Regression risks:** Letters for patients of a branch; viewer / print letterhead of old letters.

---

## 2026-10-24 — Follow-up: Letter template editor is full page and compact

**Status:** Implemented. Presentation only; no behavior, API or data change. Nothing committed.
**Module / feature:** Manage → Clinical → Letter Templates editor.
**Problem / requirement:** Owner request: the New Letter Template page should be full page with the top bar hidden, and spacing, text and input sizes reduced for a compact view.
**Files modified:** `LetterTemplateEditor.tsx` (the editor is a fixed full-screen layer, so the top navigation and the "Back to Manage" strip are covered), `LetterTemplateHeader.tsx` (smaller title bar and buttons, 32 px fields, Category / Discipline / Location / Description on one row, smaller labels), `LetterDocumentEditor.tsx` (less padding around the page), `LetterDocumentLayoutPanel.tsx` (narrower panel, tighter spacing).
**Tests executed:** `npx tsc -b` → clean; `npx eslint` on the four files → clean. Manual (scratch database copy, removed afterwards): the editor opens full screen with no top bar, the settings fit one row, the panel and page show without scrolling the header. The Cancel / back arrow is the way out (the top bar is hidden by design).
**Known limitations:** On narrow screens the four settings stack to one column. The 1920-wide layout was not checked beyond the 1700 px browser used.
**Regression risks:** None beyond this screen; dropdowns (discipline list) keep their z-order inside the editor layer.

---

## 2026-10-24 — Letter templates: professional editor, real letterhead preview, one shared layout, fixed PDF spacing

**Status:** Implemented and tested. No migration. Nothing committed. Supersedes the "Proposed" analysis entry below for findings F1–F3, F8 and F9; the rest stay Proposed.
**Module / feature:** Manage → Clinical → Letter Templates editor; letter writer, viewer, preview and print; `backend/apps/letters/`. See FEATURES "Letters & letter templates" and [features/letter-templates.md](features/letter-templates.md).

**Original behavior:** See the analysis entry below. In short: the template editor showed grey dashed placeholders; the letterhead / date / addressee layout was built four times; the letter writer never showed the letterhead; the generated PDF had large gaps between every line.
**Problem / requirement:** Owner request (2026-10-24): make the template header and editor more professional and clinic-ready. Direction given: (1) a professional header and editor shell; (2) a real letterhead / date / addressee preview with one shared layout; addressee stays the patient; no sign-off or footer yet; toolbar and merge-field work later.
**Reason for the change:** One layout source means the template editor, the letter writer, the viewer, the print window and the PDF show the same thing. The PDF bug was found while checking: rendering the old PDF showed a flex letterhead that xhtml2pdf ignores and, worse, a `padding-top` wrapper div that makes xhtml2pdf inflate the spacing of every paragraph inside it (affecting every generated letter, not only the letterhead).

**Files modified:**
- `backend/apps/letters/services.py` — new `build_layout_html` (table-based, every value HTML-escaped; empty address lines and a missing logo are skipped) and `top_spacer_html` (a 30 px spacer, or none with "Remove top space").
- `backend/apps/letters/views.py` — `generate` and `preview` use the shared builder and the spacer (about 90 duplicated lines removed); new `GET /api/letters/templates/letterhead/?branch=<id>`.
- `backend/apps/letters/tests.py` — new, 11 tests (was empty).
- `frontend/src/features/clinical-documentation/components/letter/` — new `LetterLayoutBlocks.tsx` (letterhead, date, addressee, top space; inline styles so they also work in the print window), `letterLayout.ts`, `buildLetterPrintHtml.tsx`; `ClinicLetterhead.tsx` is now a thin wrapper.
- `ClinicalLetterEditor.tsx` (letter writer: adds the missing letterhead, uses the shared blocks), `ViewClinicalLetterModal.tsx` (screen and print), `DocumentPreviewModal.tsx`, `api/letterTemplates.api.ts` (`getLetterhead`).
- `frontend/src/features/manage/pages/clinical/components/editor/` — `LetterTemplateHeader.tsx` (title bar and settings), `LetterTemplateEditor.tsx` (state, dirty tracking, letterhead fetch), `LetterDocumentEditor.tsx` (real preview), `LetterDocumentLayoutPanel.tsx` ("Page layout" with a helper line per toggle).

**Frontend changes:** Header: breadcrumb, large inline title, Active / Inactive switch, "Unsaved changes / All changes saved" indicator, Save disabled until there is something to save (edit mode), inline "title required" message instead of `alert()`. Settings: Category (General, Referral, Report, Medical certificate), Discipline (a saved custom discipline now shows in the list), Location, optional Description (the last two fields existed on the template but had no control). Page: the real clinic or branch letterhead (logo, name, address, phone, email), today's date and a clearly marked sample addressee, with a "hidden" note for any block switched off. Unsaved tracking covers every field, including the four toggles; leaving asks to confirm, and closing the tab warns. The letter writer now shows the letterhead.
**Backend changes:** see Files modified.
**Database / migrations:** None (`makemigrations --check` → no changes).
**API / data contract:** New read-only `GET /api/letters/templates/letterhead/` (`?branch=` must belong to the user's clinic group, else 404; omitted = the user's clinic). Generated PDF HTML changed (tables, escaped values, spacer instead of a padded wrapper); request and response shapes of `generate` and `preview` are unchanged.

**Business rules & decisions:**
- "Remove top space" now means the same everywhere: no 30 px gap above the first block (before: padding, wrapper padding, or ignored in print).
- Letter blocks are built from the clinic's invoice print settings, as before; the template's Location still does not change which letterhead a generated letter uses (the appointment's branch, else the writer's clinic). The editor previews the chosen Location and says so.
- Out of scope, still Proposed: addressee choice, sign-off / signature / footer, toolbar and merge-field fixes, template filtering by discipline or branch, list Location name, permission check on templates.

**Tests executed:**
- `manage.py test apps.letters` → 11 OK (layout flags, escaping, no flexbox, missing logo, empty lines, spacer, PDF builds, letterhead endpoint scope and login). `manage.py check` → no issues.
- `npx tsc -b` → clean; `npx eslint` on the changed editor and letter-layout files → no new findings (the findings left in `ClinicalLetterEditor.tsx` and `DocumentPreviewModal.tsx` are the ones that existed before).
- PDF check (real xhtml2pdf output rendered to an image): before, one line per ~100 px with no divider and the body pushed off page 1; after, a divider, tight address lines, an escaped clinic name (`Rehab & Care <Clinic>` printed as text) and the body on page 1. A letter with "remove top space", no letterhead and no addressee was also generated.
- Manual (scratch copy of the dev database, `REDIS_URL=` empty, removed afterwards): new template shows the real letterhead and a sample patient; saving with no title shows the inline error; changing category, description, a toggle and the body shows "Unsaved changes"; save persists category, description and flags; reopening shows "All changes saved"; a toggle-only change triggers the leave confirmation and toggling back clears it; in the patient's Letters tab a new letter shows the letterhead, date and addressee, the toggles hide and show them, saving opens the viewer with the same blocks, and the print window HTML has the letterhead, addressee and body with the clinic name escaped. No console errors.

**Known limitations / unresolved issues:**
- PDF letterhead logo rendering was not tested (the scratch clinic had no logo); the logo cell is built but unchecked in a real PDF.
- The PDF layout is the backend twin of the React blocks, so the two can still drift in small ways (fonts, line gaps).
- Existing letters keep their stored PDF; only letters generated from now on use the new layout.
- The sample addressee is fixed text; it is not editable.
- Findings F4–F7 and F10–F12 are untouched.
**Regression risks:** Every PDF letter (spacing and layout changed); letter print window; the letter writer and viewer pages; the template editor's save payload (now sends category and description).

---

## 2026-10-24 — Letter templates: analysis of the editor and the letter workflow

**Status:** Proposed (analysis only; no code changed). Findings F1–F3, F8 and F9 were addressed on 2026-10-24, see the entry above.
**Module / feature:** Manage → Clinical → Letter Templates (`LetterTemplateHeader.tsx`, `LetterTemplateEditor.tsx` and neighbours) and letter generation (`backend/apps/letters/`).

**Original behavior:** Recorded in [features/letter-templates.md](features/letter-templates.md) and FEATURES "Letters & letter templates": a full-screen editor with a settings bar (title, discipline, location), a toolbar, an A4 page with grey placeholders for letter head, date and addressee, and a right-hand "Document Layout" panel with four toggles (Letter Head, Remove Top Space, Date, Addressee) that only decide which blocks are added when a letter is generated.
**Problem / requirement:** Owner request (2026-10-24): enhance the template header and editor to be more professional and suited to what clinics need. First step: understand the current code and workflow.
**Reason for the change:** Record how things work today and what was found, so the redesign can be planned from facts.

**Files modified:** Documentation only.
- `docs/development/features/letter-templates.md` — new: screens and files, editor behavior, data model, generation steps, findings F1–F12, unverified items.
- `docs/development/FEATURES.md` — new section "Letters & letter templates"; index row updated (was "Not yet documented").
- `docs/development/CHANGELOG.md` — this entry.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:** None decided yet. The owner's enhancement direction (header and editor design, real letterhead preview, addressee choice, signature / footer blocks, toolbar and merge-field list, template filtering) is still to be given; each change needs an approved plan.

**Tests executed:** None (documentation only). Findings come from reading the code on 2026-10-24; none were verified by running it. Unverified: the PDF letterhead layout (F2), duplicate template names, and any behavior of `xhtml2pdf`.

**Known limitations / unresolved issues:** Findings F1–F12 are open (see the feature note §6). The letters app has no automated tests (`apps/letters/tests.py` is empty).
**Regression risks:** None (no code changed).

---

## 2026-10-23 — Client feedback on access and branch assignment: delegation limits, Branch Manager group management, Frontdesk/Finance at several clinics

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Roles and permissions, staff, Setup → Users → Permissions and Staff form. See FEATURES "Roles & permissions".

**Client expectations and verdicts (analysis, checked against the code before changing anything):**
1. *Only Owner and Branch Manager grant access* — aligned (staff create/update, branch endpoints and group assignment are Owner/Branch Manager only; role changes are Owner only; clinicians and staff cannot).
2. *Owner gives another branch; the user keeps their role permissions there* — Practitioners already worked at several clinics (previous entry); Frontdesk and Finance belonged to one clinic only. Not aligned for them; fixed below.
3. *A Branch Manager delegates only within their branches and their own limits* — not aligned: (a) levels of a group could be set above the Branch Manager's own; (b) permission groups are shared by the whole clinic group, so one Branch Manager's edit changed another manager's staff; (c) `assign_user` reached users at any clinic.
4. *A clinician sets availability per branch and per day* — already supported (the Staff form has a clinic per working period per day, plus the Permissions panel from the previous entry). The "cannot add the other branch" symptom came from the seat pre-check counting one seat per branch at the plan limit and from a Branch Manager being unable to save a Practitioner shared with another manager's clinic; both were fixed in the previous entry (needs deploying; production runs an earlier build). Availability stays Owner / Branch Manager managed (decision: no self-service).

**Owner decisions (2026-10-23):** a Branch Manager changes a group only if all its members fit their clinics (else Duplicate); Frontdesk and Finance multi-clinic now; a Branch Manager always manages the Frontdesk / Practitioner / Finance groups, capped at their own levels; no clinician self-service.

**Original behavior:** A Branch Manager needed "Permissions: Edit" on their own group (default: No Access, so the page was view-only) and could then set any level on any of the three groups, for the whole clinic group; `assign_user` accepted users of any clinic; Frontdesk / Finance had one clinic.
**Reason for the change:** Make the code match the client's rule: widen where, never what; Branch Managers delegate only inside their clinics and their own level.

**Files modified:**
- `backend/apps/accounts/utils/rbac.py` — new `own_levels`, `ceiling_violations`, `cap_levels`, `manager_scope_ids`, `clinics_of`, `users_managed_by`, `is_within_manager_scope`, `group_lock_reason`.
- `backend/apps/accounts/views.py` — `PermissionGroupViewSet`: a Branch Manager always may manage the three groups (no `permissions` switch); `_assert_can_manage` also refuses a group shared with other managers' clinics; ceiling on create/update; duplicate caps the copy and returns `lowered_features`; `assign_user` limited to the manager's own staff; `UserViewSet.get_queryset` uses `users_managed_by` (active assignments only); staff create calls `_sync_work_branches`; module constant `FEATURE_LABELS`.
- `backend/apps/accounts/serializers.py` — group serializer adds read-only `locked_reason`; `UserSerializer` adds write-only `work_branch_ids` (Frontdesk / Finance clinics) with `_validate_work_branches` and `_sync_work_branches`; `validate_clinic_branch` accepts an unchanged home clinic.
- `backend/apps/accounts/test_delegation_rules.py` — new, 21 tests. `test_permission_group_rbac.py` — three tests rewritten for the new rule (see Superseded).
- `frontend/.../users/Permissions.tsx` — `canManage = Owner or Branch Manager`; locked groups show the reason and keep Duplicate; level ceiling passed down; "Clinics for staff" panel; duplicate toast lists lowered features. `permissions/AccessControl.tsx`, `FeatureSections.tsx` — levels above the viewer's own are disabled ("Above your own access"). `permissions/StaffBranchPanel.tsx`, `staffClinics.ts` — new. `permissions/BranchAccessPanel.tsx` — exports the add-menu and chip. `services/StaffService.ts`, `PermissionGroupService.ts`, `types/staff.types.ts` — new calls and fields. `components/modals/CreateStaffAccountModal.tsx` — "Also works at" checklist for Frontdesk / Finance (locked rows for other managers' clinics).

**Database / migrations:** None. **API / data contract:** `PATCH/POST /api/users/` accepts `work_branch_ids` (STAFF / FINANCE only; the first id is the home clinic; at least one; Owner: any clinic of the group; Branch Manager: may add or remove only the clinics they manage and must leave others as they are, else 400). Permission-group responses add `locked_reason`; duplicate adds `lowered_features`. Group update/create by a Branch Manager returns 400 "You cannot give more access than you have yourself: <features>" and update/delete of a shared group returns 403 "…Duplicate it and give the copy to your staff."; `assign-user` returns 403 for users at other managers' clinics.

**Business rules & decisions:**
- A clinic added to Frontdesk / Finance widens where they work, never what they may do: their permission group is unchanged and there is no clinician seat (only Practitioners are clinicians).
- Ceiling: a Branch Manager cannot raise a row above their own effective level (staff always-edit included); rows already above it may stay or be lowered; the Owner has no ceiling. Duplicating lowers the copy to the copier's level.
- A group is changeable by a Branch Manager only if every member's clinics (active assignments plus home clinic) are inside the clinics they manage; the Owner can always change it.
- Superseded (2026-10-23): "a Branch Manager needs Permissions: Edit on their group to manage Frontdesk / Practitioner / Finance" (they always may, within the limits above), and "Branch Managers' view-only notice asks the Owner for Permissions: Edit" (removed). Rows rewritten in tests: manager without Permissions: Edit "cannot edit any group / cannot create or delete" now means "cannot go above their own level" and "cannot touch Custom groups".

**Tests executed:**
- `manage.py test apps.accounts` → 139 OK (118 + 21 new); `apps.patients` → 141 OK; `apps.subscriptions` → 49 OK (one app per command). `check` → no issues; `makemigrations --check --dry-run` → no changes.
- Mutation checks (each reverted): no ceiling → 2 fail; no members-fit lock → 2 fail; no `assign_user` scope → 1 fails; Branch Manager may change foreign staff clinics → 3 fail; staff list ignores `is_active` → 1 fails; restored → 21 OK.
- `npx tsc -b` → clean; `npx eslint` on the changed and new files → clean except `CreateStaffAccountModal.tsx` (same 18 findings as at `HEAD`) and two existing `any` types in `staff.types.ts`.
- Manual (scratch copy of the dev database, `REDIS_URL=` empty, removed afterwards): a Branch Manager in the default group (Permissions: No Access) sees editable dropdowns on the Finance group and no view-only notice; the Permissions row offers only "No Access" (View and Edit disabled, "Above your own access"); the Frontdesk group shared with another manager's clinic is read-only with the reason and Duplicate (no Delete), and the copy is editable; the "Clinics for staff" panel offers only the Branch Manager's own unassigned clinic and adding it works while the permission group is unchanged; in the Staff form the "Also works at" list shows the home clinic fixed, the other manager's clinic is not offered, and saving added the clinic. No console errors.

**Known limitations / unresolved issues:**
- A Branch Manager sees other managers' clinics only as "Managed by another Branch Manager" (no name). A locked group cannot be unlocked by the Branch Manager; they duplicate it and move their staff to the copy.
- Frontdesk / Finance clinics have no per-clinic days or hours (only Practitioners do). A staff user who is also a Practitioner or Branch Manager is excluded from this field.
- Saving any Frontdesk / Finance user from the Staff form now writes an active assignment row for their home clinic.
**Regression risks:** Permission-group editing and assignment by Branch Managers; the staff list a Branch Manager sees (active assignments only); Diary / patient scope for Frontdesk and Finance with several clinics; the Staff form payload for STAFF / FINANCE users.

---

## 2026-10-23 — Follow-up: why a Branch Manager's level dropdowns on the Permissions page are not clickable

**Status:** Superseded (2026-10-23, see "Client feedback on access and branch assignment"): a Branch Manager no longer needs Permissions: Edit, and the notice was removed.
**Module / feature:** Setup → Users → Permissions.

**Original behavior:** A Branch Manager sees the Frontdesk, Practitioner and Finance groups with the level shown as a plain pill (no dropdown) unless their own group has **Permissions: Edit**; the default Branch Manager group has Permissions set to No Access, so the page is view-only. The only hint was "View-only. Contact the Owner to make changes."
**Problem / requirement:** Owner report: the "Edit / View / No Access" dropdown is not clickable for a Branch Manager.
**Finding:** Not a click or layout bug. Isolated check on a copy of the dev database: with the default Branch Manager group (Permissions: No Access) the page shows 0 dropdowns and the view-only notice; after the Owner sets Permissions: Edit on the Branch Manager group and the Branch Manager opens the page again, 32 dropdowns appear, the menu opens with a real mouse click, a level can be changed and the card's Save changes works (hit-tests showed nothing covering the control). The change reaches an already open session only after the page is opened again (the session re-reads permissions then).
**Reason for the change:** The notice did not say what to ask the Owner for.

**Files modified:** `frontend/.../users/Permissions.tsx` — for a Branch Manager the notice now says to ask the Owner to set Permissions (Administration) to Edit for their Branch Manager group.
**Database / migrations:** None. **API / data contract:** None.

**Tests executed:** `npx tsc -b` → clean; `npx eslint` on the file → clean. Manual (scratch database copy, `REDIS_URL=` empty, removed afterwards): the new notice shows for a Branch Manager whose group has Permissions: No Access; dropdown open / change / save checked as described above.

**Known limitations / unresolved issues:** Open decision for the Owner: whether Branch Managers should always be able to manage the Frontdesk, Practitioner and Finance groups (like the staff rule), instead of depending on the Permissions row of their group. Not changed.
**Regression risks:** None beyond this screen's notice text.

---

## 2026-10-23 — Practitioners working at several clinics: set by the Branch Manager, counted as one clinician

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Roles and permissions, staff, subscriptions. Setup → Users → Permissions and Staff form. See FEATURES "Roles & permissions" and "Subscriptions & pricing".

**Original behavior:** A Practitioner could already work at several clinics (each clinic is a `UserBranchAccess` row built from the `branch_id` on each block of the combined `duty_schedule`), but: (1) the clinician-limit **pre-checks** on staff create, staff update and `assign_branch` counted one seat **per clinic**, so at the plan limit adding a clinic, or creating a Practitioner for two clinics, was refused with CLINICIAN_LIMIT_REACHED although the seat counter itself counts a clinician once; (2) the access helpers (Diary clinics, patients, packages) read **all** assignment rows including deactivated ones, so a Practitioner removed from a clinic kept that clinic's Diary and patients; (3) `assign_branch` and `update_branch_assignment` did not check overlapping hours with the Practitioner's other clinics; (4) a Branch Manager saving a Practitioner who also works at another manager's clinic was refused (the other clinic is outside their scope) or would have dropped it; (5) the Permissions page had no Practitioner clinic controls.
**Problem / requirement:** Owner, 2026-10-23: the Owner creates Branch Managers; a Branch Manager creates Practitioner, Frontdesk and Finance and should also set a Practitioner's Diary, Calendar and patient access with other branches by giving the Practitioner more clinics. A Practitioner in several clinics counts as **1 clinician** (one person in different places). Decisions: an added clinic means "works there" (assigned, bookable on its hours, sees that clinic's patients and notes); a Branch Manager may add only clinics they manage, the Owner any; set from both the Permissions page and the Staff form; Practitioners only for now.
**Reason for the change:** One write path (the user update with a combined `duty_schedule`) so validation, overlap checks and `_sync_practitioner_branch_schedules` apply everywhere; seat checks aligned with the counter that already existed; access that follows the clinics the person actually works at.

**Files modified:**
- `backend/apps/accounts/views.py` — create: 1 seat for a new Practitioner; update: 1 seat only when the Practitioner role is newly added, 0 for any clinic change; `assign_branch`: no capacity check (the user already holds a seat), overlap check, combined schedule re-synced; `update_branch_assignment`: overlap check (when the clinic stays active), re-sync; `deactivate_branch_assignment`: re-sync.
- `backend/apps/accounts/utils/schedule.py` — new: overlap finder and message, the combined schedule built from active clinic rows, `branch_overlap_error`, `sync_combined_schedule`, `blocks_outside`.
- `backend/apps/accounts/serializers.py` — `_validate_duty_schedule`: overlap now uses the shared helper (same message); a Branch Manager may resend unchanged blocks of clinics they do not manage but may not add, change or remove them (`_stored_schedule`, `_block_is_stored`).
- `backend/apps/accounts/utils/rbac.py` — new `get_assigned_branch_ids` (active rows plus managed clinics); `get_allowed_branches` uses it.
- `backend/apps/patients/views.py`, `patients/services/package_service.py` — patient / branch / package scoping uses `get_assigned_branch_ids`; `patients/serializers.py` — the public portal's practitioner list ignores deactivated clinics (same rule the Diary list already used).
- `backend/apps/accounts/test_practitioner_clinics.py` — new, 23 tests.
- `frontend/.../users/permissions/PractitionerBranchPanel.tsx`, `practitionerSchedule.ts` — new panel and schedule helpers; `Permissions.tsx` — shows the panel in Diary & Calendar for Practitioner groups, fetches staff for a Branch Manager who can manage groups; `services/StaffService.ts` — `saveStaffSchedule`; `components/modals/CreateStaffAccountModal.tsx` — hours at a clinic the Branch Manager does not manage are shown locked and sent back unchanged; the "N Clinician Seats" label now reads "1 Clinician Seat" with a note.

**Frontend changes:** New "Clinics for Practitioners" panel inside the Diary & Calendar card of a group whose members are Practitioners (the Owner, or a Branch Manager who may manage that group): per Practitioner, the clinics they work at with days and hours, "Add more branch" (clinic, days, from/to), edit hours, remove (never the last clinic; clinics outside the viewer's scope are locked). Backend refusals (overlap, scope) appear inline. Staff form: locked rows for other managers' clinics; locked days cannot be switched off; new blocks never default to a locked clinic.
**Backend changes:** see Files modified.
**Database / migrations:** None (`makemigrations --check` → no changes).
**API / data contract:** No new endpoints. `PATCH /api/users/{id}/` with `duty_schedule` (blocks carry `branch_id`) is the path for changing a Practitioner's clinics. `assign_branch` and `update_branch_assignment` return 400 with the overlap message. A Branch Manager changing hours at a clinic they do not manage gets 400 ("You can only change working hours at the clinics you manage." / "Branch #N is not one of the clinics you manage.").

**Business rules & decisions:**
- One person, one seat: a Practitioner costs one clinician seat when they become a clinician, and none for adding, changing or removing clinics. Supersedes the per-clinic pre-check behavior; the counter (`get_clinician_allocations_for_clinic`) is unchanged.
- A Branch Manager adds/changes/removes hours only at clinics they manage; other clinics' hours must be resent unchanged. The Owner can use any clinic of the group.
- A clinic the person no longer works at (deactivated row) grants no Diary, patient or package access. A Branch Manager's managed clinics do not depend on `is_active`.
- Hours at two clinics may not overlap on the same day (back-to-back is allowed).
- Assumption (not explicitly chosen): when adding a clinic the panel asks for days and hours (default Mon–Fri 8:00 AM–5:00 PM) rather than guessing them.

**Tests executed:**
- `manage.py test apps.accounts.test_practitioner_clinics` → 23 OK. Mutation checks (each change reverted afterwards): per-clinic seat math on update → 8 tests fail; ignoring `is_active` in access → 1 fails; removing the unchanged-foreign-blocks rule → 1 fails; restored → 23 OK.
- `manage.py test apps.accounts` → 118 OK; `apps.patients` → 141 OK; `apps.subscriptions` → 49 OK (one app per command). `apps.appointments` and `apps.clinics` have no tests (0 ran). `apps.clinical_templates` was not re-run (known pre-existing failure unrelated).
- `manage.py check` → no issues; `makemigrations --check --dry-run` → no changes.
- `npx tsc -b` → clean; `npx eslint` on the changed and new files → 0 findings except `CreateStaffAccountModal.tsx`, which has the same 18 findings (17 errors, 1 warning) at `HEAD`; none added.
- Manual (isolated stack: scratch copy of the dev database, `REDIS_URL=` empty, plan limit 2 with 2 clinicians in use): as a Branch Manager with Permissions: Edit, the Practitioner group shows the panel; a Practitioner shared with another manager's clinic shows that clinic locked; the clinic list offers only the Branch Manager's own clinics; adding a clinic with overlapping hours shows the overlap message and changes nothing; adding with valid hours succeeds at the limit and the seat count stays 2 of 2; the Practitioner then sees that clinic's patient; removing the clinic removes the patient from their view; the last clinic's remove button is disabled; in the Staff form the other manager's clinic hours are locked and saving untouched keeps them. No console errors. The scratch stack and database were removed.

**Known limitations / unresolved issues:**
- Only Practitioners (Frontdesk / Finance later). A Practitioner without a permission group is not listed in the panel (use the Staff form). A clinic whose hours are not the same single block on each day is shown but can be edited only in the Staff form.
- A Practitioner who is also a Branch Manager would also show their managed clinics in the panel list (the assignment list does not flag managed rows).
- A Branch Manager sees the clinics they do not manage only as "Managed by another Branch Manager" (the other manager's name is not visible to them).
- The stored combined schedule is compared with the incoming one to decide what is "unchanged"; legacy rows whose stored times were formatted differently could be refused with the clear message and need saving once by the Owner.
**Regression risks:** Staff create/update clinician-limit behavior (now lenient for clinic changes; a new clinician is still refused at the limit); Diary, patient list and package visibility for Practitioners and Staff (active rows only); the public portal practitioner list; the Staff form schedule editor for Branch Managers.

---

## 2026-10-23 — Follow-up: a Branch Manager no longer sees the Branch Manager (or other Owner-only) permission groups

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Setup → Users → Permissions; `PermissionGroupViewSet` list/retrieve.

**Original behavior:** After "Branch Managers can manage only the Frontdesk, Practitioner and Finance groups", a Branch Manager could still see the Branch Manager group (read-only, with a lock) and the other Owner-only groups.
**Problem / requirement:** Owner report with screenshot (2026-10-23): a Branch Manager should only have the Frontdesk, Practitioner and Finance groups, and should not have the Branch Manager permission group at all.
**Reason for the change:** Hiding is cleaner than showing a locked card, and keeps Branch Manager permissions out of a Branch Manager's view.

**Files modified:** `accounts/views.py` (`get_queryset`: for list and retrieve, a Branch Manager gets only the Frontdesk, Practitioner and Finance groups; the Owner group stays hidden from everyone), `accounts/test_permission_group_rbac.py` (2 new tests), `frontend/.../users/Permissions.tsx` (list filter mirrors the backend; the Owner-only lock note and the Owner-only lock icons were removed since those groups no longer appear; the lock on a Branch Manager's own group remains when it is one of the three).
**Database / migrations:** None. **API / data contract:** `GET /api/permission-groups/` for a Branch Manager returns only those three templates; `GET /api/permission-groups/{id}/` for any other group returns 404. Writes to those groups still return 403 with the "Only the Owner…" message (unchanged).

**Business rules & decisions:** Supersedes the limitation noted in "Branch Managers can manage only the Frontdesk, Practitioner and Finance permission groups" ("A Branch Manager can still see (read-only) the Owner-only groups' levels"). Read-Only and Custom groups are also hidden from a Branch Manager.

**Tests executed:** `manage.py test apps.accounts` → 95 OK (93 + 2 new); `npx tsc -b --force` → clean; `npx eslint` on the screen and folder → 0 findings. Manual (isolated stack on a copy of the dev database): the API returns Finance, Frontdesk, Practitioner to both a Branch Manager with Permissions: Edit and one in the default Branch Manager group, and the Owner still gets the Branch Manager, Custom and the three other groups; the screen lists exactly Frontdesk, Practitioner and Finance ("GROUPS (3)") for both Branch Managers; no console errors. The scratch stack and database were removed.

**Known limitations / unresolved issues:** None known. A Branch Manager whose own group is not one of the three (the usual case) cannot see their own group's levels on this screen.
**Regression risks:** none outside this screen.

---

## 2026-10-23 — Branch Managers can manage only the Frontdesk, Practitioner and Finance permission groups

**Status:** Implemented and tested. No migration. Nothing committed.
**Module / feature:** Roles and permissions; Setup → Users → Permissions. See FEATURES "Roles & permissions".

**Original behavior:** A Branch Manager whose group granted Permissions: Edit could change, create, duplicate, delete and assign any group except the Owner's and their own, including the Branch Manager group, so they could widen the permissions of Branch Managers (including other managers).
**Problem / requirement:** Owner decision (2026-10-23, marked important): Branch Managers must not edit Branch Manager permissions; they should manage only the Frontdesk, Practitioner and Finance groups; the Owner and Branch Manager groups can be managed only by the Owner.
**Reason for the change:** Closes the way a Branch Manager could raise their own or another manager's access, and matches the chain of authority (the Owner decides what Branch Managers can do).

**Files modified (backend):** `accounts/models.py` (`BRANCH_MANAGER_MANAGEABLE_TEMPLATES`), `accounts/views.py` (`_assert_can_manage` refuses any other template for a non-Owner; create accepts only the three templates for a Branch Manager; duplicate checks the source and a Branch Manager's copy keeps its template, the Owner's copy stays Custom; `assign_user` hands out only the three groups), `accounts/serializers.py` (`validate_permission_group`: a non-Owner can give staff only those three groups; re-sending the current group is fine), `accounts/test_permission_group_rbac.py` (10 new tests).
**Files modified (frontend):** `permissions/meta.ts` (same list), `Permissions.tsx` (Owner-only groups open read-only for a Branch Manager with a note "Only the Owner can change this group. Branch Managers can manage the Frontdesk, Practitioner and Finance groups."; no Duplicate / Delete there), `GroupSidebar.tsx` (lock icon on those groups), `GroupModals.tsx` (a Branch Manager's New group offers only Frontdesk, Practitioner, Finance).

**Database / migrations:** None. **API / data contract:** Branch Manager requests that touch other groups now return 403 (create: 403 with a `role_template` message; user API: 400 on `permission_group`).

**Business rules & decisions:** Read-Only and Custom groups are also Owner-only (the rule names only the three, so everything else is the Owner's). The Owner is unchanged and can manage all groups, including handing any group to staff.

**Tests executed:** `manage.py test apps.accounts` → 93 OK (83 + 10 new); `check` clean. Mutation checks (each reverted): scope check removed → 2 failures; assign-user rule removed → 1; user-API group check removed → 1. `npx tsc -b --force` → clean; `npx eslint` on the screen and folder → 0 findings. Manual (isolated stack on a copy of the dev database, as a Branch Manager whose group grants Permissions: Edit): API: PATCH on the Branch Manager group → 403 "Only the Owner can change this group…", PATCH on Frontdesk / Practitioner / Finance → 200, creating a Branch Manager group → 403, creating a Frontdesk group → 201 with the Frontdesk template. Screen: the Branch Manager and the Locked Branch Manager (custom) groups show a lock in the list, no editable dropdowns (0), the note, and no Duplicate button; Frontdesk, Practitioner, Finance and the new Night Frontdesk show 32 dropdowns each and Duplicate; the New group modal offers only Frontdesk, Practitioner and Finance; no console errors. The scratch stack and database were removed.

**Known limitations / unresolved issues:** A Branch Manager can still see (read-only) the Owner-only groups' levels. Groups already assigned to staff before this change keep working (the rule limits what a Branch Manager can change or hand out, not existing assignments).
**Regression risks:** a Branch Manager who relied on editing Custom or Read-Only groups now needs the Owner to do it.

---

## 2026-10-23 — Follow-up: duplicate explanation removed from the "Other Branches' Diary" row

**Status:** Implemented and checked (type-check, lint, served module). Frontend only; nothing committed.
**Module / feature:** Setup → Users → Permissions (`permissions/meta.ts`).

**Original behavior:** The "Other Branches' Diary" row carried a long hint (View / Edit / No Access and patient lookup), and the "Branch access for Branch Managers" panel under the Diary card repeated the same information in its own banner.
**Problem / requirement:** Owner request (2026-10-23): the row hint is redundant; keep the panel's explanation because it is more precise and tied to the specific Branch Managers.
**Files modified:** `frontend/src/features/setup/pages/users/permissions/meta.ts` (hint removed; a comment points to the panel). The row, its dropdown and the panel are unchanged. The hints on Staff Management and Setup – Users (Branch Managers always have Edit) were not part of this request and stay.
**Database / migrations:** None. **API / data contract:** None.
**Tests executed:** `npx tsc -b --force` → clean; `npx eslint` on `meta.ts` → 0 findings; the running dev server serves `meta.ts` without the hint and `BranchAccessPanel.tsx` with its banner text. No browser run for this one-line removal.
**Known limitations / unresolved issues:** Someone who has not scrolled to the panel gets no explanation next to the row itself; the row is labelled "Other Branches' Diary" only.
**Regression risks:** none.

---

## 2026-10-23 — Follow-up: plain-language labels on the Permission Groups screen

**Status:** Implemented and tested. Frontend only; no API, database or migration change. Nothing committed.
**Module / feature:** Setup → Users → Permissions (`permissions/meta.ts`, `AccessControl.tsx`, `FeatureSections.tsx`, `Permissions.tsx`).

**Original behavior:** A row showed the feature name on the left and a bare level pill ("Edit") on the right, with nothing saying who the level applies to.
**Problem / requirement:** Owner request (2026-10-23): add good labelling, for example "Your branch manager can: | Edit |".
**Reason for the change:** The level only makes sense together with whose access it is; reading "Edit" alone is ambiguous when several groups exist.

**Files modified (frontend):**
- `permissions/meta.ts`: `AUDIENCE_LABELS` by template (Your branch managers / frontdesk staff / practitioners / finance staff / read-only users; "Members of this group" for custom groups).
- `permissions/FeatureSections.tsx`: every row shows "<audience> can:" in front of its level (dropdown, or the read-only badge for viewers who cannot change the group); the row wraps cleanly on narrow screens; the card counts now read "N can edit · N view only · N no access".
- `permissions/AccessControl.tsx`: the dropdown's accessible name now reads "<feature>. <audience> can: <level>. Change access level".
- `Permissions.tsx`: passes the audience of the selected group.

**Database / migrations:** None. **API / data contract:** None. **Business rules & decisions:** none changed; wording only.

**Tests executed:** `npx tsc -b --force` → clean; `npx eslint` on the screen and its folder → 0 findings. Manual (isolated stack on a copy of the dev database, headless Chromium, as Owner): the Branch Manager group shows "Your branch managers can:" before each level, Frontdesk "Your frontdesk staff can:", Practitioner "Your practitioners can:", Finance "Your finance staff can:", the custom group "Members of this group can:"; the dropdown's accessible name includes the same sentence; the card counts show the new wording; no horizontal overflow at 390 px; no console errors. The scratch stack and database were removed.

**Known limitations / unresolved issues:** "Your branch managers can: No Access" reads a little stiffly; the level names themselves were not reworded.
**Regression risks:** none outside this screen.

---

## 2026-10-23 — Follow-up: per-row level dropdown and per-card Save on the Permission Groups screen

**Status:** Implemented and tested. Frontend only; no API, database or migration change. Nothing committed.
**Module / feature:** Setup → Users → Permissions (`Permissions.tsx`, `permissions/AccessControl.tsx`, `permissions/FeatureSections.tsx`). Refines "Permission Groups screen redesign".

**Original behavior:** A header button "Edit permissions" switched the whole group into edit mode (a sticky Save / Discard bar). The level pill on each row ("Edit", "View", …) was a read-only badge, so clicking it did nothing.
**Problem / requirement:** Owner request (2026-10-23): remove the redundant "Edit permissions" button; make the level pill on each row work, opening a dropdown with No access / View / Edit; show Save changes only on the card that has changes.
**Reason for the change:** Editing is faster when the control is the value itself, and saving per card keeps one area's change from being tied to another's.

**Files modified (frontend):**
- `Permissions.tsx`: global edit mode removed (no header button, no sticky bar). Unsaved choices are held as `pending` (only features whose level differs from the saved one; choosing the saved level again clears it). `saveSection` saves one card: it sends the saved map with that card's changes applied (the API replaces the whole map), updates optimistically and rolls back on failure; other cards keep their pending changes. Switching group, duplicating or refreshing asks before discarding unsaved changes. Duplicate now has a text label.
- `permissions/AccessControl.tsx`: `LevelDropdown` replaces the three-way selector: a pill with a chevron that opens No Access / View / Edit with a one-line explanation each and a check on the current one; opens upward when there is little room below; closes on outside click or Escape; Arrow keys and Enter work. `AccessBadge` remains for viewers who cannot change the group.
- `permissions/FeatureSections.tsx`: each row uses the dropdown and shows a "Changed" marker; a card with changes gets an amber border and a footer strip "N unsaved changes in <card>" with Discard and Save changes (nothing is shown on cards without changes). ~~"Set all" per card~~ **Removed the same day** (owner: redundant next to the per-row dropdown); `setMany` and the `onSetMany` prop went with it.

**Database / migrations:** None. **API / data contract:** None.

**Business rules & decisions:** unchanged. Per-card save is a UI grouping only; the stored value is still one permission map per group.

**Tests executed:** `npx tsc -b --force` → clean; `npx eslint` on `Permissions.tsx` and `permissions/` → 0 findings. Manual (isolated stack on a copy of the dev database, headless Chromium, as Owner): no "Edit permissions" button and no Save button on load; the Dashboard pill opened a dropdown with the three options and "Edit" marked current; choosing View showed "1 unsaved change in Dashboard" and a Changed marker on that row only; changing Invoices added a second strip on Billing & Finance only; saving the Dashboard card stored Dashboard = view while Billing & Finance stayed pending; discarding that card restored Invoices to Edit (database: dashboard view, invoices edit); Enter opened a menu, ArrowUp moved focus, Enter selected and closed it, and Escape closed it; the bottom-most menu opened fully inside the viewport; no console errors. The scratch stack and database were removed.

**Known limitations / unresolved issues:** The pending changes are lost on a page reload (the browser is not warned, only in-app navigation between groups and refresh asks). The Branch access panel still shows the live (unsaved) "Other Branches' Diary" level, while the clinics it lists take effect only once that level is saved.
**Regression risks:** none outside this screen.

---

## 2026-10-23 — Permission Groups screen redesign, branch access panel, and a fix for creating groups

**Status:** Implemented and tested. No database or migration change. Nothing committed.
**Module / feature:** Setup → Users → Permissions (`frontend/src/features/setup/pages/users/Permissions.tsx` and the new `permissions/` folder); `accounts` permission-group API.

**Original behavior:** A stack of collapsed cards, each with a row of small No Access / View / Edit buttons that were only clickable after an edit icon. Choosing which clinics a Branch Manager manages or can open in the Diary was possible only in the Staff form. Creating a group from this page failed: the API required `clinic`, which the screen never sent, and its reply lacked the `id` and `permissions_map` the screen needed.
**Problem / requirement:** Owner request (2026-10-23): a professional, modern Permission Group screen with the same function (No Access / View / Edit); when the Owner sets the Diary for a Branch Manager, show a selection of which clinics get Diary and patient access, with "Add more branch" for the clinics the Branch Manager manages. Decisions: the selection is per Branch Manager inside the group; "Add more branch" exists for both lists (clinics they manage, and Diary & patient access to other clinics); patient access stays booking lookup only.
**Reason for the change:** Make the permission matrix quick to read and edit, and put the clinic choice where the Owner decides the Diary level.

**Files modified (frontend):**
- `Permissions.tsx` (rewritten): two-pane layout (group list left, selected group right), group summary with Full edit / View only / No access counts, feature search, unsaved-change tracking (a "Changed" marker per row and a Save / Discard bar), a confirm before discarding changes when switching group or refreshing, optimistic save with rollback (unchanged), live refresh on permission events (unchanged), own-group and Owner-group protection (unchanged).
- New in `pages/users/permissions/`: `meta.ts` (feature catalogue, template defaults and styles, moved unchanged from the old file), `AccessControl.tsx` (read-only badge and the three-way selector), `FeatureSections.tsx` (one card per area, per-area "Set all"), `GroupSidebar.tsx`, `GroupModals.tsx`, `BranchAccessPanel.tsx`.
- **Branch access panel** (Owner only; shown inside the Diary & Calendar card for Branch Manager groups): one card per Branch Manager in the group with two lists, each with "+ Add more branch": **Clinics they manage** (a clinic that already has another Branch Manager is disabled and shows "Managed by <name>"; the last clinic cannot be removed) and **Diary & patient access to other clinics** (follows the group's "Other Branches' Diary" level; disabled while it is No Access, and explains that patient access is booking lookup only). Changes save at once through the existing user update (`branch_ids`, `extra_diary_branch_ids`), keeping the manager's primary clinic first, and errors from the one-manager-per-clinic rule are shown.
**Files modified (backend):** `accounts/views.py` (`PermissionGroupViewSet.create`: the group's clinic is set server-side from the requester, a `clinic` in the payload is ignored, and the reply is the full group), `accounts/test_permission_group_rbac.py` (3 new tests).

**Database / migrations:** None. **API / data contract:** `POST /api/permission-groups/` no longer needs `clinic` and returns the full group (`id`, `member_count`, `permissions_map`, …); a `clinic` sent by a client is ignored.

**Business rules & decisions:** unchanged (see FEATURES): the Owner group stays hidden; clinic changes are Owner-only; a clinic can have one Branch Manager. The screen adds no new permission.

**Tests executed:** `manage.py test apps.accounts` → 83 OK (80 + 3 new); `apps.patients` → 141 OK; `check` and `makemigrations --check` clean. `npx tsc -b --force` → clean; `npx eslint` on the new screen and folder → 0 findings (the old file also had 0). Manual (isolated stack on a copy of the dev database, headless Chromium, as Owner): the page lists the five non-Owner groups with no Owner group; the Branch Manager group shows the branch panel with Branch Manager 2; the "clinics they manage" menu shows Clinics 1 and 2 disabled "Managed by Flow BM1 Flow"; adding Clinic 1 to Diary & patient access saved (database: Branch Manager 2's extra Diary clinic = Clinic 1, managed clinic still Clinic 3); in edit mode changing Dashboard to View and Other Branches' Diary to No Access showed "2 unsaved changes", turned the panel amber and disabled its Add button; searching "invoice" kept only Billing & Finance; Save stored the values (database: dashboard = view, diary_other_branches = none); at 390 px wide there is no horizontal page overflow; no console errors. A first screenshot showed the clinic menu clipped by its card and clinic names truncated; fixed and re-checked. The scratch stack and database were removed.

**Known limitations / unresolved issues:** The branch panel loads the staff list, so it appears for the Owner only. The screen was not checked with a Branch Manager who has Permissions: Edit, nor with keyboard-only navigation (the controls are buttons with roles and labels). On a phone the app's right-hand rail overlaps about 30 px of the page (existing layout).
**Regression risks:** anything importing from the old `Permissions.tsx` constants (none found; they moved to `permissions/meta.ts`).

---

## 2026-10-22 — Branch Manager clinics: one manager per clinic, staff management, Owner has no permission settings

**Status:** Implemented and tested. **Not applied to the development database or production:** migrations `accounts.0026_user_branch_access_is_managed` and `0027_one_branch_manager_per_clinic` (after `0024` and `0025`, which are also still unapplied on dev). Nothing committed.
**Module / feature:** Roles and permissions (Owner / Branch Manager); Setup → Staff and Permissions. See FEATURES "Roles & permissions" and ADR-005.

**Original behavior:** A Branch Manager's clinics were all their `UserBranchAccess` rows, which also hold practitioner assignments, so a Branch Manager who practised at another clinic wrongly "occupied" it. "One Branch Manager per clinic" was checked only when a user was saved with `branch_ids`; `PUT /users/{id}/roles/` and other paths skipped it, and nothing in the database enforced it. A Branch Manager creating staff was forced into their primary clinic and could not move staff. Their access to the Staff page followed their group's Staff Management / Setup – Users levels. The Owner group was listed and editable on the Permissions page and could be duplicated or assigned.
**Problem / requirement:** Owner decisions (2026-10-22): the Owner has no permission settings and always has full access (the Owner group is hidden); a Branch Manager can manage any number of clinics; no clinic may have two Branch Managers; a Branch Manager always manages the staff of their own clinics, choosing among their own clinics.
**Reason for the change:** Make the clinic-ownership rule real (database-enforced, one clear message on every path) and stop depending on a permission group for something that must always be true.

**Files modified (backend):**
- `accounts/models.py`: `UserBranchAccess.is_managed` and the constraint `one_branch_manager_per_clinic`; `User.get_managed_branch_ids()`; `get_managed_branches()` uses managed rows only; `BRANCH_MANAGER_ALWAYS_EDIT` (`staff_management`, `setup_users`) applied in `has_feature_permission`.
- `accounts/migrations/0026` (field + backfill + duplicate stop), `0027` (constraint).
- `accounts/utils/rbac.py`: `find_manager_conflicts`, `validate_branches_free_for_manager` (shared by the serializer, the roles endpoint and the views).
- `accounts/serializers.py`: Rule 1 validation via the helper; `_sync_branch_accesses` rewritten (locks rows, keeps a practitioner assignment when management ends, deletes a row that existed only for management); `_clear_managed_branches`; `manager_branches` shows managed clinics for Branch Managers; clinic scope for Branch Manager actors (`clinic_branch` and practitioner schedule blocks); `validate_permission_group`; `permissions_map` applies the always-edit rule.
- `accounts/views.py`: `create` (Branch Manager picks any managed clinic, default primary, foreign clinic → 403), `update` (moves staff between managed clinics; never changes which clinics anyone manages), `manage_roles` (optional `branch_ids`, rule check, frees clinics when the role is removed), archive frees managed clinics, scope reads use managed clinics (`clinics/views.py` too), debug `print` calls removed; `PermissionGroupViewSet`: Owner group hidden from list/retrieve, refused for create/update/delete/duplicate/assign for everyone, Owners take no group, a Branch Manager cannot change another Branch Manager's group.
- Tests: `accounts/test_branch_manager_rules.py` (28 new); fixtures in `patients` and `accounts` tests now mark manager rows as managed.

**Files modified (frontend):** `hooks/usePermissions.ts` (always-edit for Branch Managers), `Permissions.tsx` (no Owner card, no Owner template, hints on the two staff rows, intro line), `Staff.tsx` (builds clinic → manager map), `CreateStaffAccountModal.tsx` (Branch Manager picks among managed clinics; clinics held by another Branch Manager are disabled and show "Managed by <name>").

**Database / migrations:** `0026` adds `is_managed` (default False) and backfills it True for every branch-access row of a non-deleted Branch Manager (those rows came from the manager form). If a clinic already has two such managers the migration **stops, changes nothing** and prints each clinic with its managers; the owner removes the extra one and migrates again. Archived managers never block. `0027` adds the partial unique constraint. Reverse of `0026` is a no-op (the column is dropped); reverse of `0027` drops the constraint.
**API / data contract:** `PUT /api/users/{id}/roles/` accepts `branch_ids` when BRANCH_MANAGER is being set (400 with the current manager's name when a clinic is taken). `manager_branches` now lists managed clinics. `POST/PATCH /api/users/` by a Branch Manager: `clinic_branch` may be any managed clinic. `permission_group` on users: non-Owners cannot pick the Owner group, another clinic's group, or change their own. Permission-group endpoints answer 403 for any change to the Owner group and 400 for assigning it or assigning a group to an Owner.

**Business rules & decisions:** see FEATURES. Decided here: "managed" is a flag on the branch-access row (so practitioner assignments are not management); archiving or un-roling a Branch Manager frees their clinics; a deactivated (not archived) Branch Manager keeps theirs.

**Tests executed** (from `backend/`, `virt` environment):
- `manage.py test`, one app per command: `apps.accounts` → 80 OK (52 + 28 new); `apps.patients` → 141 OK; `apps.subscriptions` 49, `apps.common` 16, `apps.records` 7, `apps.support` 4, `apps.gateway` 49, `apps.smsgateway` 22, `apps.billing` 6 → all OK; `apps.clinical_templates` → 7 tests, 1 pre-existing error. `check` and `makemigrations --check` clean.
- New tests cover: several clinics per manager; the database constraint; Rule 1 on every path (user save, create, roles endpoint with rollback, role removal, archive); a practitioner assignment is not management; staff creation per own clinic, refused for a foreign clinic, move between own clinics only; staff edit stays with a group that says none; the Owner group hidden, locked and not assignable; the backfill and the duplicate stop (the migration leaves no column behind). Mutation checks (each reverted): Rule 1 helper disabled → failures; always-edit removed → failure; clinic scope removed → failure; Owner group listable → failure.
- **Migration rehearsal** on a `pg_dump` copy of the development database (scratch DB, `REDIS_URL=` empty, dropped afterwards; your database was only read): `0026` and `0027` applied; the two Branch Managers (different clinics) became managed; a second manager for a clinic was then refused by the database.
- Frontend: `tsc` clean; `eslint` on the 4 changed files has the same finding count as `HEAD`.
- Manual (isolated stack on the migrated copy, headless Chromium + live API): API as Owner giving Branch Manager 1's Clinic 2 to Branch Manager 2 → 400 "Clinic "Flow Clinic 2" already has a Branch Manager (Flow BM1 Flow)"; Permissions page shows no Owner card and says the Owner is not configured there; the Owner's form for Branch Manager 2 shows Clinics 1 and 2 disabled "Managed by Flow BM1 Flow" and Clinic 3 ticked; as Branch Manager 1 (group says no access to staff management, users, permissions or subscriptions) Setup still shows Users → Staff, the form offers exactly Clinic 1 and Clinic 2 ("You manage 2 clinics…") with no Owner or Branch Manager role cards, and via the API creating staff in Clinic 1 and 2 → 201, in Clinic 3 → 403, moving staff Clinic 2 → 1 → 200 and → 3 → 400; `permissions_map` shows staff_management and setup_users `edit`, subscriptions `none`. Typing a complete new-staff form through the browser did not register in my automation, so the create path was confirmed through the API rather than the form's submit button.

**Known limitations / unresolved issues:**
- Run `python manage.py migrate` on dev; until `0026` is applied the code errors on any branch-access query (the column does not exist).
- **Before deploying to production**, check for clinics with two Branch Managers, because the migration stops on them (see runbook).
- A Branch Manager who also practises: removing a clinic from their managed list keeps the row as a practitioner assignment.
- The Setup → Permissions page for a Branch Manager still follows the `permissions` level (view-only banner at None); only staff management and Setup – Users are always edit.
- Branch Manager staff scope is "staff whose branch or assignment is one of the managed clinics"; a staff member assigned to both a managed and a foreign clinic stays visible and editable.
- The assign-branch / update-branch-assignment (practitioner assignment) endpoints keep their previous scope rule (managed clinics ∪ primary clinic).
- Real-time updates and reports were not reviewed for the new managed-clinic meaning.

**Production runbook (migrations run automatically on deploy):**
1. On the **current** production code, before deploying, list clinics with more than one Branch Manager: `python manage.py shell -c "from collections import defaultdict; from django.db.models import Q; from apps.accounts.models import UserBranchAccess as R; seen=defaultdict(list); [seen[r.branch.name].append(r.user.email) for r in R.objects.filter(Q(user__roles__contains=['BRANCH_MANAGER'])|Q(user__roles__contains=['ADMIN_ASSISTANT']), user__is_deleted=False).select_related('user','branch')]; print({k:v for k,v in seen.items() if len(v)>1} or 'no clinic has two Branch Managers')"`. For each clinic listed, remove the extra manager's branch assignment (Setup → Staff) or change their role.
2. Back up the database.
3. Deploy (frontend first, then backend). The migrations apply automatically; if one stops, the message lists the clinics.
4. Smoke test: Owner → Staff (Branch Manager rows show their clinics; a taken clinic is disabled in another manager's form); Branch Manager → Staff → New Staff Member (clinic choice) and the Diary.
5. Rollback: redeploy the previous backend and run `python manage.py migrate accounts 0025` (drops the flag and constraint); data is otherwise untouched.

**Regression risks:** anything that reads a Branch Manager's `branch_accesses` as "their clinics" (now `is_managed` only: patient and package visibility, Diary scope, staff list, clinics list); tests or scripts creating manager rows without `is_managed=True`; staff forms for Branch Managers with one clinic (locked notice) versus several (select).

---

## 2026-10-22 — Follow-up: legacy role codes shown raw in the Staff table (rows not migrated yet)

**Status:** Implemented and tested. Migrations still **not applied** to the development database.
**Module / feature:** Roles (Owner / Branch Manager) — display and read-time handling. Follows "Rename roles: Admin → Owner, Admin Assistant → Branch Manager".

**Original behavior:** On the development database (rows still hold `ADMIN` / `ADMIN_ASSISTANT` because the rename migration has not been run), the Staff table's ROLE(S) column printed the raw codes: the badge lookup did `ROLE_LABEL[r] ?? r` and the staff list was not converted the way the logged-in user is. The same raw-code display existed in the invoice, consent, client-form and clinical-note email pickers and in chat. Worse, the backend read a legacy `ADMIN` row as nobody (`is_owner` was False).
**Problem / requirement:** Owner report: the table must show Owner and Branch Manager (the report wrote "Branch Owner", taken to mean Branch Manager, the name decided on 2026-10-22).
**Reason for the change:** The rename must be safe in the window between deploying the code and running `migrate`, in production as well as development.

**Files modified:**
- Backend: `accounts/models.py` (`get_effective_roles()` converts legacy codes on read; `is_owner` and `is_branch_manager` use it), `accounts/serializers.py` (user output never returns legacy codes), `appointments/views.py` (practitioner and staff payloads), `messages/views.py` (same rule as before, legacy code converted), `accounts/test_role_rename.py` (3 new tests).
- Frontend: `lib/roles.ts` (`roleLabel`, `normalizeRolesDeep`), `lib/axios.ts` (every API response is normalized), and the role displays in `StaffTableRow.tsx`, `TopNavigation.tsx`, `ProfileHeader.tsx`, `ChatWindow.tsx`, `ContactList.tsx`, `SendInvoiceEmailModal.tsx`, `SendConsentFormModal.tsx`, `SendClientFormModal.tsx`, `SendClinicalNoteModal.tsx` (they use `roleLabel`; an unknown code is shown in Title Case, never raw).

**Database / migrations:** None new. **API / data contract:** User payloads return `OWNER` / `BRANCH_MANAGER` even for rows not yet migrated.

**Business rules & decisions:** Legacy codes are aliases on read as well as on input until the aliases are removed. Database-level lookups (`roles__contains=['OWNER']`, `role__in=[...]`) cannot convert, so they only match after `migrate`: the "last Owner" protection counts, the Owner-without-branch rule in the practitioner list, and the messaging contact list. Run `migrate` promptly after a deploy (production runs it automatically).

**Tests executed:** `manage.py test apps.accounts` → 52 OK (49 + 3 new); `apps.patients` 141, `subscriptions` 49, `common` 16, `records` 7, `support` 4, `gateway` 49, `smsgateway` 22, `billing` 6 → all OK; `apps.clinical_templates` → 7 tests, 1 pre-existing error. `check` and `makemigrations --check` clean. Mutation check: `get_effective_roles` stops converting → 1 failure; restored → OK. Frontend: `tsc` clean; `eslint` on the 11 edited files has the same finding count as `HEAD` for each. `normalizeRolesDeep` and `roleLabel` run directly on a legacy payload (esbuild + node, not a committed test): pass. Manual: scratch copy of the dev database with only `accounts.0024` applied and three users written with the old codes (as in your database); the login API returned `OWNER`, and the Staff table showed Owner, Practitioner, Branch Manager and Owner with no raw codes and no console errors; the scratch DB and stack were removed afterwards.

**Known limitations / unresolved issues:** The database-level lookups above still need `migrate`. The response normalizer converts any `role`, `user_role` or `roles` value equal to `ADMIN` / `ADMIN_ASSISTANT` in every API response; it and the other aliases are removed in the later clean-up release.
**Regression risks:** Any non-role response field named `role`, `user_role` or `roles` that legitimately holds `ADMIN` (none found).

---

## 2026-10-22 — Rename roles: Admin → Owner, Admin Assistant → Branch Manager (codes, data and wording)

**Status:** Implemented and tested. **Not applied to the development database or production:** migrations `accounts.0025_rename_roles_owner_branch_manager`, `support.0004_rename_role_snapshots` and `appointments.0023_booking_source_owner` (and `accounts.0024`, still unapplied on dev). Nothing committed.
**Module / feature:** Roles and permissions (all apps); landing/manual/AI assistant wording. See FEATURES "Roles & permissions (Owner / Branch Manager)" and ADR-004. Earlier entries in this file use the old names; they are history.

**Original behavior:** The same two roles were named Admin / Administrator / Owner and Admin Assistant / Manager / Branch Manager in different places. Stored codes were `ADMIN` and `ADMIN_ASSISTANT` (plus a duplicate `MANAGER` permission-group template with identical defaults), used in about 180 places across about 55 files and stored in users, permission groups, the role-change audit log, support tickets and the appointment booking source.
**Problem / requirement:** Owner decision (2026-10-22): use only "Owner" and "Branch Manager" everywhere, in the database and the whole system, for local development and production data. Choices made: rename codes and labels with legacy codes accepted as input for a transition period; merge the `MANAGER` and `ADMIN_ASSISTANT` templates into `BRANCH_MANAGER`; convert history (audit log, support tickets); production runs migrations automatically on deploy.
**Reason for the change:** One vocabulary removes confusion for owners, staff and support, and the stored data matches the screens.

**Files modified (backend):**
- `apps/accounts/roles.py` (new): role constants, `LEGACY_ROLE_ALIASES`, `LEGACY_TEMPLATE_ALIASES`, `normalize_role`, `normalize_roles`, `normalize_template`, `normalize_role_payload`.
- `apps/accounts/models.py`: new `ROLE_CHOICES` / `TEMPLATE_CHOICES`, `DEFAULT_PERMISSIONS` and `ROLE_DEFAULT_PERMISSIONS` keys, `User.save()` converts legacy codes, `User.is_owner` and `User.is_branch_manager` replace `is_admin` / `is_manager`.
- `apps/accounts/serializers.py`, `views.py`, `signals.py`, `utils/rbac.py`; `apps/common/permissions.py` (`IsOwnerOnly`, `IsOwnerBranchManagerOrStaff`); and every other literal or check in `appointments`, `patients`, `messages`, `notifications`, `support`, `clinics`, `subscriptions`, `clinical_templates`, `reports`, plus the tests. The API field `is_manager` is now `is_branch_manager`.
- Wording: error messages, emails and the AI assistant prompt (`common/services/gemini_service.py`).
- Migrations (new): `accounts/0025` (schema choices + data), `support/0004`, `appointments/0023` (booking source `admin` → `owner`). Each has a reverse.
- `accounts/management/commands/report_role_codes.py` (new, read-only; `--strict` fails if a legacy code remains).
- Cache: practitioner list keys are now `practitioners_v2_*` so cached lists with old codes are never served.
- Tests (new): `accounts/test_role_rename.py` (10).

**Files modified (frontend):** `lib/roles.ts` (new: constants, labels, `normalizeUser` and friends); `store/auth.store.ts` and `services/authService.ts` (cached and fetched users are normalized, so a login saved before the deploy still works); `types/auth.ts`, `usePermissions.ts`, `Permissions.tsx` (one "Branch Manager" template), `PermissionGroupService.ts`, `CreateStaffAccountModal.tsx`, `StaffTableRow.tsx`, `TopNavigation.tsx`, `ProfileHeader.tsx`, `Diary.tsx` and about 20 more files for literals and wording; pricing and plan copy ("Unlimited Owner, Branch Manager and staff accounts"); user manual chapters 1, 6–12 and 25 (screenshots in the manual still show the old labels).

**Database / migrations:** `accounts.0025` converts `users.role` and `users.roles`, `permission_groups.role_template` (`ADMIN_ASSISTANT` and `MANAGER` → `BRANCH_MANAGER`), the seeded group name "Admin Assistant" → "Branch Manager" (if the clinic already has a group of that name the seeded one becomes "Branch Manager (default)"; names people chose are never touched) and its default description, and `user_role_change_log` (`role`, `roles_before`, `roles_after`). `support.0004` converts `user_role`; `appointments.0023` converts booking source `admin` → `owner`. Mapping tables are written inside the migrations (not imported). The reverse maps back; the `MANAGER` / `ADMIN_ASSISTANT` template merge cannot be split again, so reversed groups come back as `ADMIN_ASSISTANT`.
**API / data contract:** Roles and templates are returned as `OWNER` / `BRANCH_MANAGER`; legacy codes are accepted on input (user create/update, `PUT /users/{id}/roles/`, permission-group create/update). User payloads: `is_manager` → `is_branch_manager`. **Deliberately unchanged:** the owner-registration paths (`register-admin`, `send-admin-otp`, `verify-admin-otp`), the plans field `unlimited_admins`, and the "System Admin" label on support tickets (renaming them would break older frontends during the rollout and gives no user-visible gain).

**Business rules & decisions:**
- Names: Owner and Branch Manager only; never Admin, Administrator, Admin Assistant or Manager for these roles.
- Legacy codes are input aliases only and are removed in a later release (follow-up).
- Behavior is meant to be identical apart from names. Exception handled on purpose: four existing checks compared against `OWNER` / `MANAGER`, codes no user ever held, so they never matched (support feedback "see all", internal-comment visibility, and permanent deletion of cases). The rename would have switched them on, so they were made explicitly inert with empty tuples (`FEEDBACK_ADMIN_ROLES`, `CASE_HARD_DELETE_ROLES`) and recorded as findings below. Owner decision: keep behavior identical.
- Retained as before: Owners are still mapped to the Branch Manager template group when a group is derived from roles (the Owner bypasses group checks anyway).

**Tests executed** (from `backend/`, `virt` environment, throwaway test databases):
- `manage.py test`, one app per command: `apps.accounts` → 49 OK (39 earlier + 10 new); `apps.patients` → 141 OK; `apps.subscriptions` → 49 OK; `apps.common` → 16 OK; `apps.billing` → 6 OK; `apps.records` → 7 OK; `apps.support` → 4 OK; `apps.smsgateway` → 22 OK; `apps.gateway` → 49 OK; `apps.messages` → 0 tests. `apps.clinical_templates` → 7 tests, **1 error** (`test_print_note_displays_creator`), **pre-existing**.
- `manage.py check` → no issues. `makemigrations --check --dry-run` → No changes detected.
- New tests cover: forward and backward conversion of every table (including the group-name conflict and custom names), the report command (clean and with a planted legacy value), booking source conversion, legacy codes on input (model, role endpoint, permission-group template), the new seeded group, and a source scan that fails if a legacy role code appears outside `roles.py` and migrations. The first run of these tests caught a real bug in my migration (`bulk_update` on the wrong object), fixed.
- Mutation checks (each reverted): no normalization in `User.save()` → 1 failure; migration skips the audit log → 1 failure; serializer stops accepting legacy templates → 1 failure.
- **Migration rehearsal** on a `pg_dump` copy of the development database (scratch DB, `REDIS_URL=` empty, dropped afterwards; your database was only read): before, 5 `ADMIN`, 2 `ADMIN_ASSISTANT`, 13 `PRACTITIONER` users and 7 seeded groups per template; after the forward migration, 5 `OWNER`, 2 `BRANCH_MANAGER`, 13 `PRACTITIONER`, 7 groups per template named Branch Manager / Finance / Frontdesk / Owner / Practitioner, and `report_role_codes --strict` reported no legacy codes; after reversing, the 28 legacy values were back; after re-applying, clean again.
- Frontend: `npx tsc -b --force` → clean. `npx eslint` on all 83 changed frontend files, compared file by file with `HEAD`: none worse. `normalizeUser` run directly on legacy-shaped users (esbuild + node, not a committed test): `ADMIN` / `['ADMIN','PRACTITIONER']` → `OWNER` / `['OWNER','PRACTITIONER']`, `is_manager` → `is_branch_manager`, `ADMIN_ASSISTANT` → `BRANCH_MANAGER` → pass.
- Manual (isolated stack on the migrated scratch copy, headless Chromium): the API returns `OWNER` and `is_branch_manager` (no `is_manager`); as Owner, the top bar, the staff list badges, the New Staff Member role cards and the Permission Groups page all say Owner / Branch Manager; as Branch Manager, the top bar says Branch Manager and the Diary loads; no console errors. A screenshot review caught leftover text my text check missed ("Branch management & admin" on the role card) plus two "admin" messages in the appointment form; fixed.

**Known limitations / unresolved issues:**
- ~~**Do not run the new code against an unmigrated database.** … Owners lose their Owner access in the meantime.~~ **Superseded (2026-10-22, see "Follow-up: legacy role codes shown raw"):** the code now reads legacy rows as Owner / Branch Manager, so an unmigrated database keeps working. `python manage.py migrate` is still needed (it also applies `accounts.0024`), mainly so the stored data matches and the database-level lookups below match.
- Four dead role checks were kept inert (see Business rules). Findings for a later decision: support feedback "see all" for Owners/Branch Managers would also need a clinic filter (`UserFeedback` is not scoped per clinic, so "all" would span clinics); permanent case deletion has never been allowed to anyone.
- Creating a permission group from the UI ("New Group") likely fails: the API requires `clinic` and the UI payload does not send it. Pre-existing at `HEAD`; not changed and not checked in a browser.
- Two model `help_text` strings still say "admin" (`clinics.Clinic`, `accounts.User`); changing them would add migrations for no visible effect.
- User manual screenshots still show the old labels. Older entries in this file keep the old names.
- Legacy aliases (backend and frontend) must be removed in a later release, after every client has been updated.

**Production runbook (migrations run automatically on deploy):**
1. Back up the production database and note the time.
2. On production (current code), run `python manage.py report_role_codes` and keep the output.
3. Deploy the **frontend first** (it understands both old and new codes), then the backend; migrations run on deploy (accounts, then support and appointments).
4. Run `python manage.py report_role_codes --strict`: expect no legacy codes and the same number of users per role as in step 2 under the new names.
5. Smoke test: Owner login → Setup → Staff and Permissions; Branch Manager login → Diary of their branch.
6. Rollback: redeploy the previous backend and run `python manage.py migrate support 0003`, `migrate appointments 0022`, `migrate accounts 0024` (data is mapped back); if anything is wrong, restore the backup.

**Regression risks:** anything that still sends or reads `ADMIN` / `ADMIN_ASSISTANT` / `is_manager` (outside clients, scripts, saved reports); permission-group seeding for new clinics (now "Branch Manager"); cached practitioner lists (new key prefix); role badges and labels in screens not opened during the manual check.

---

## 2026-10-22 — RBAC: "Other Branches' Diary" for Managers, and permission-group escalation fix

**Status:** Implemented and tested. **Not applied to the development database:** migration `accounts.0024_user_extra_diary_branches`. Nothing committed.
**Module / feature:** Roles & permissions (Owner / Manager); Diary and Calendar; Permission Groups; Staff form. See FEATURES "Roles & permissions (Owner / Manager)" and ADR-003.

**Original behavior:** A Manager (`ADMIN_ASSISTANT`, shown as Admin Assistant / Branch Manager) could only open the branches in their `UserBranchAccess` rows; `?clinic_branch=<other>` returned 403 and the Diary tabs of other branches were disabled. There was **no** setting on the Permission Groups page to change this (the owner expected one; none existed in code or git history). Separately, permission-group create/update/duplicate/delete was open to Managers **and Staff** (`IsAdminOrStaffOnly`), and only Owner-template groups were protected, so any such user could edit their own group and grant themselves any access.
**Problem / requirement:** Owner decisions (2026-10-22): add a permission-group setting that lets Managers open other branches' Diary; the Owner picks which branches per Manager; scope is the Diary plus a patient lookup for booking (patient records, invoices, reports stay hidden); fix the permission-group escalation; leave other findings for later.
**Reason for the change:** Give the Owner the control they believed existed, without touching how seats, schedules and the one-Manager-per-branch rule use `UserBranchAccess`, and close the hole that made any group setting meaningless.

**Files modified (backend):**
- `apps/accounts/models.py` — feature key `diary_other_branches` (default `none` for every non-Owner template); `User.extra_diary_branches` (M2M to `Clinic`).
- `apps/accounts/migrations/0024_user_extra_diary_branches.py` — additive.
- `apps/accounts/utils/rbac.py` — `get_extra_diary_branch_ids`, `get_diary_branch_ids`, `validate_diary_branch` (read vs write branch lists).
- `apps/accounts/serializers.py` — read: `extra_diary_branches`, `diary_branches`, `diary_other_branches_level`; write: `extra_diary_branch_ids` (Owner only, same clinic group, own branches dropped, only Managers keep any, cleared when the Manager role is removed).
- `apps/accounts/views.py` — `PermissionGroupViewSet`: `_assert_can_manage`; permission checked before payload validation in `create`.
- `apps/appointments/views.py` — `DiaryBranchScopeMixin` on `AppointmentViewSet`, `BlockAppointmentViewSet`, `CalendarNoteViewSet`: reads use the read list, unsafe methods the write list; creates and updates into a granted branch at View level are refused.
- `apps/patients/views.py`, `urls.py` — `BookingPatientLookupView`.
- Tests (new): `apps/accounts/test_diary_branch_access.py` (24), `apps/accounts/test_permission_group_rbac.py` (10).

**Files modified (frontend):** `types/auth.ts`, `hooks/usePermissions.ts`, `features/setup/pages/users/Permissions.tsx` (new row with hint; template defaults; `canManage` follows the backend rule), `features/setup/components/modals/CreateStaffAccountModal.tsx` + `types/staff.types.ts` (Owner-only picker), `features/appointments/Diary.tsx` (tabs, "View only" badge, `readOnly`), `Calendar.tsx` (`readOnly`: no slot create, drag, resize, hover "+"), `components/AppointmentView.tsx` (wrapper; read-only shows the new `AppointmentReadOnlySummary.tsx`; profile link hidden for granted branches), `components/SelectOptionModal.tsx` and `AppointmentModal.tsx` (booking lookup), `features/patients/patient.api.ts` (`searchBookingPatients`).

**Database / migrations:** `accounts.0024` adds the many-to-many table `users_extra_diary_branches`. No data migration: groups without the new row already read as `none`.
**API / data contract:** User payloads gain `extra_diary_branches`, `diary_branches`, `diary_other_branches_level` (read) and `extra_diary_branch_ids` (write, Owner only; 400 otherwise). New `GET /api/patients/booking-lookup/?branch=<id>[&search=<text>][&patient=<id>]`: requires the Diary write level for that branch (Owner: any); returns only `id`, names, patient number, date of birth and open cases; at most 50. Permission-group write endpoints now return 403 where they used to succeed.

**Business rules & decisions:**
- Level comes from the permission group row "Other Branches' Diary": None (default) = own branches only; View = open the picked branches' Diary read-only; Edit = also book, move, cancel and add blocks/notes there. The Owner always has full access.
- Which branches: chosen per Manager by the Owner in Staff Management. A granted branch is not a managed branch (no seats, schedules or manager-per-branch effects).
- Patient records, invoices and reports of a granted branch stay hidden; only the booking lookup reaches its patients. In a granted branch at View level, appointment details show a summary only, block details do not open, and the backend refuses writes.
- Permission groups: only the Owner, or a Manager whose group grants Permissions: Edit, may create, change, duplicate or delete; nobody except the Owner may change or delete the group they belong to; Managers never touch Owner groups.

**Tests executed** (from `backend/`, `virt` environment, throwaway test databases):
- `manage.py test apps.accounts` → 39 tests, OK (5 existing + 24 + 10 new). `apps.patients` → 141 OK. `apps.subscriptions` → 49 OK. `apps.common` → 16 OK. `apps.billing` → 6 OK. `apps.appointments` and `apps.clinics` have no tests (0 run).
- `apps.clinical_templates` → 7 tests, **1 error** (`test_print_note_displays_creator`). **Pre-existing** (see earlier entries).
- `manage.py check` → no issues. `makemigrations --check --dry-run` → No changes detected.
- Mutation checks (each reverted): editing the own group allowed again → 4 failures; read and write branch lists merged → 4 failures; view-only create guard removed → 1 failure.
- Frontend: `npx tsc -b --force` → clean. `npx eslint` on every changed existing file: same finding count as at `HEAD` (two files were +1/+2 at first and were fixed); new file `AppointmentReadOnlySummary.tsx` → clean.
- Manual (isolated scratch DB with `REDIS_URL=` empty, headless Chromium; scratch stack and DB removed afterwards): as a Manager at level None the granted branch's tab stays disabled; at View it is enabled with a "View only" badge, shows the appointment, opens the read-only summary, and a double-click on an empty slot opens nothing; at Edit the full appointment view and the create menu open, the booking lookup finds the Branch B patient, the open case is offered, and the booking was saved in Branch B (checked in the database). As Owner: the Permission Groups page shows the new row with its hint; the Manager's staff form shows the picker with the saved branch ticked, and a save from the UI stored Branch B and Branch C while leaving the Manager's own branch unchanged. This pass caught two bugs, both fixed: the page crashed when lookup results were shown (missing `full_name`), and the case list stayed empty when the patient was pre-selected (cases are now held in state).

**Known limitations / unresolved issues:**
- **Until `manage.py migrate` is run, the user endpoints on the development database error** (the running server already loads the new field). This affects login and `/auth/me`.
- Not fixed (recorded; owner chose to limit scope): F5 creating an appointment into a branch the user cannot view works by calling the API directly (the new guard only covers granted branches); F6 `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` return every clinic's rows to any Owner; F7 Diary/Calendar/Appointments "View" is not read-only for users in their own branch, and no backend view enforces those feature levels; F8 a Manager's branch assignment is not checked against the actor's clinic group; F9 a Manager with no `UserBranchAccess` but a `clinic_branch` sees no patients while the Diary falls back to the branch.
- A user can still be assigned a different permission group by anyone who can edit users; that path was not reviewed.
- At View level the Calendar's resize handles still show but do nothing.
- Real-time calendar events (WebSocket) were not reviewed for branch scoping.
- Not tested in a browser: the Manager at View/Edit on the Calendar page (only the Diary).

**Regression risks:** Diary and Calendar branch scoping for Managers; permission-group management by Managers (anyone who edited groups without Permissions: Edit now gets 403); `AppointmentView` is now a thin wrapper around `AppointmentViewFull`; staff form payloads gain `extra_diary_branch_ids` for the Owner only.

---

## 2026-10-22 — Live demo and staff training offer (item 7 revised)

**Status:** Implemented and tested. Nothing deployed or committed; no migrations.
**Module / feature:** Landing site (FAQ, Contact); AI chat assistant. See FEATURES "Subscriptions & pricing".

**Original behavior:** The 2026-10-21 pricing revision removed every training claim and the FAQ, Contact page and AI assistant said "We do not offer live or on-site training".
**Problem / requirement:** Owner confirmed training is available: free live demo, staff training on request, on-site only within the Negros Island Region, scheduled in advance. Entry points: FAQ and Contact page only (hero stays at three buttons).
**Reason for the change:** The earlier text understated what the business offers. The old over-promises ("one-on-one training for Enterprise", "comprehensive training for all staff") are deliberately not restored.

**Files modified:**
- `frontend/src/features/landing/data/support.ts` — `ONSITE_TRAINING_AREA`, `TRAINING_SUMMARY`, `DEMO_REQUEST_MAILTO` (to `SUPPORT_EMAIL`, subject "Live Demo / Staff Training Request", body asks for clinic, location, request type, online/on-site, staff count and two preferred times).
- `frontend/src/features/landing/data/faqs.ts` — training FAQ rewritten; `FAQ` gets an optional `link`.
- `frontend/src/features/landing/components/FAQ.tsx` — renders the optional link; the "Contact our support team" link used the stale address `support@mespms.com` and now uses `SUPPORT_EMAIL`.
- `frontend/src/features/landing/components/footer-pages/Company/Contact.tsx` — training FAQ answer replaced; new "Live Demo & Training" card with a "Schedule a Live Demo" link.
- `backend/apps/common/services/gemini_service.py` — section 9: training removed from the "does NOT offer" line; the offer and its limits added (never promise on-site outside the region, a date, a price, or one-on-one training as a plan feature).
- `backend/apps/common/test_assistant_prompt.py` — support test updated; new `test_training_offer_is_stated_with_its_limits`.

**Database / migrations:** None. **API / data contract:** None.

**Business rules & decisions:**
- Free live demo (online or on-site). Staff training on request for every plan; the site quotes no price and says fees are confirmed when scheduling.
- On-site visits only within the Negros Island Region (Negros Occidental, Negros Oriental, Siquijor). Online sessions are not area-limited. The online option was an assumption in the approved plan; remove the word "online" from `support.ts` if sessions are in person only.
- Scheduling is by email request only; there is no booking system.
- Superseded (2026-10-22): the 2026-10-21 rule "No live or on-site training" (see CHANGELOG 2026-10-21 and FEATURES).

**Tests executed:**
- `manage.py test apps.common` (from `backend/`) → 16 tests, OK. Mutation check: the old "does NOT offer … live training or on-site training" line put back → 2 failures (`test_support_promises_are_limited_to_what_exists`, `test_training_offer_is_stated_with_its_limits`); restored → 16 OK.
- `manage.py check` → no issues. `npx tsc -b --force` → exit 0. `npx eslint` on the 4 changed frontend files → exit 0.
- Sweep for "do not offer live", "one-on-one", "live training" in `frontend/src` and `backend/apps` → only the prompt's own prohibition line and the test.
- Manual (headless Chromium against the running dev frontend, no API calls, desktop 1440 px and mobile 390 px): FAQ training answer shows the Negros limit and the schedule link; the decoded `mailto:` has the correct address, subject and seven body lines; the Contact card and FAQ match; no horizontal overflow; no console errors, exceptions or failed requests. A first pass showed the card link looking like plain text; restyled and re-checked.

**Known limitations / unresolved issues:**
- The Contact page form does not send anything (`handleSubmit` only logs to the console), so it cannot be used for scheduling. Pre-existing; not changed here.
- The Contact page still shows `info@malasakit.com`; everything else uses `support@malasakitpms.ph`. Another stale address, `support@mespms.com`, remains on `auth/RegisterSuccess.tsx` (outside this change).
- The Pricing page and the "Guided Onboarding & Support" feature card are not changed and do not mention the demo.

**Regression risks:** the AI assistant now answers training questions from the new prompt text; re-read a few answers after the next deploy.

---

## 2026-10-21 — Pricing, 12-month term and cancellation, compliance and support wording, hero CTAs

**Status:** Implemented and tested. **Not deployed:** migrations `subscriptions.0004` and `0005` are not applied to the development database (`showmigrations` at the end of this work), and `backfill_subscription_terms` has not been run on real data. No PayMongo checkout was run in test mode.
**Module / feature:** Subscriptions; landing and legal pages; in-app Subscription page; AI chat assistant. See FEATURES "Subscriptions & pricing" and ADR-002.

**Original behavior:** Prices and rules were copied into four places that disagreed (backend `plans.py`, landing `Plans.tsx`, footer `Pricing.tsx`, in-app text, plus the user manual). Branch add-on was 2,000/2,500/3,000 per month by tier. Annual price was not exactly 10% off. A clinician at 2 branches used 2 seats. Plans were shown with a monthly/annual toggle. The 12-month commitment was stored but not tracked (each payment reset `start_date`) and there was no cancellation feature. Public pages and the AI assistant claimed HIPAA compliance, SOC 2 / ISO 27001 / GDPR certification, free data migration, 24/7 and phone support, account managers, live/on-site training and "cancel anytime". The hero had two buttons and a small text link.
**Problem / requirement:** Owner brief of 2026-10-21, eight items: (1) flat ₱2,000 additional branch with a clinician limit shared across branches, (2) "HIPAA-aligned" and a Data Privacy Act security FAQ, (3) Starter / Growth / Enterprise with monthly and annual side by side at 10% off, (4) no data-migration claim unless real, (5) advertise only support that exists, (6) 12-month minimum with cancellation effective at term end, (7) no live or one-on-one training claims, (8) three consistent hero CTAs.
**Reason for the change:** Make the product, the price list, the Terms and the assistant say the same true thing, with the backend as the single source of truth for prices.

**Files modified (backend):**
- `apps/subscriptions/plans.py` — prices, shared branch constants, `ANNUAL_DISCOUNT_PERCENT`, display names (codes unchanged), summary exposes `annual_discount_percent`.
- `apps/subscriptions/models.py` — term and cancellation fields, `SubscriptionEvent`, `request_cancellation` / `withdraw_cancellation` / `apply_scheduled_cancellation`, `activate_plan` starts a term only when none is running.
- `apps/subscriptions/services.py` — one seat per clinician; usage summary adds term and cancellation fields.
- `apps/subscriptions/views.py`, `urls.py` — `SubscriptionCancelView`, `SubscriptionCancelWithdrawView`.
- `apps/subscriptions/management/commands/backfill_subscription_terms.py` (new) — dry run by default, `--apply` to write.
- `apps/common/services/gemini_service.py` — assistant prompt rebuilt; plan lines are generated from `PLAN_CATALOG` so they cannot drift.
- `apps/clinical_templates/models.py` — docstring wording only.
- Tests: `apps/subscriptions/tests.py` (updated), `test_term_cancellation.py` (new), `apps/common/test_assistant_prompt.py` (new, 5 tests).

**Files modified (frontend):**
- In-app: `Subscription.tsx`, `UpgradeSubscriptionModal.tsx`, `SubscriptionTermCard.tsx` (new), `subscription.utils.ts`, `subscription.api.ts`, `useSubscription.ts`.
- Public: `data/pricing.ts` and `data/support.ts` (new shared data), `Plans.tsx`, `footer-pages/Product/Pricing.tsx`, `public/pricing/PlanCard.tsx`, `public/pricing/PricingExplainer.tsx` (new), `Hero.tsx`, `data/faqs.ts`, `data/features.ts`, `Security.tsx`, `Legal/OWASPCompliance.tsx`, `Legal/PrivacyPolicy.tsx`, `Legal/TermsOfServices.tsx`, `Legal/CookiePolicy.tsx`, `Company/Contact.tsx`, `Company/Blog.tsx`, `Footer.tsx`, `auth/AdminRegister.tsx`, `user-manual/chapters/Chapter25.tsx`. **Deleted:** `public/pricing/BillingToggle.tsx`, `data/plans.ts` (legacy ₱199 plan; nothing imported either).

**Database / migrations:** `0004_plan_display_labels` (choices labels only, no schema change); `0005_subscription_term_and_cancellation` (six nullable columns on `Subscription`, new table `SubscriptionEvent`). Additive.
**API / data contract:** New `POST /api/subscription/cancel/` `{reason}` (ADMIN only, 403 otherwise; 400 for blank reason, trial, inactive, already pending) and `POST /api/subscription/cancel/withdraw/`; both return the usage summary. `GET /api/subscription/status/` adds `term_start`, `term_end`, `cancellation_pending`, `cancellation_requested_at`, `cancellation_effective_at`, `cancellation_reason`, `can_request_cancellation`. `GET /api/subscription/plans/` adds `annual_discount_percent`; plan `name` for code `PROFESSIONAL` is now "Enterprise" and for `ENTERPRISE` is "Custom".

**Business rules & decisions:**
- Prices: Starter ₱3,999/mo or ₱43,189.20/yr; Growth ₱6,999 or ₱75,589.20; Enterprise ₱9,999 or ₱107,989.20. Annual is monthly × 12 × 0.90 exactly. Additional branch ₱2,000/mo or ₱21,600/yr on every tier (Growth + 1 branch = ₱8,999/mo). Owner decisions of 2026-10-21.
- Clinician limit is shared across branches; a clinician counts once. Archived and inactive practitioners still count until permanently deleted (unchanged).
- 12-month minimum term, paid monthly or annually. A cancellation request always takes effect at `term_end`, never earlier; no refund for the remaining term. Owner only; reason required; can be withdrawn before the effective date. Every action is written to `SubscriptionEvent`.
- Enforcement is lazy (when the subscription is read), like the existing expiry. There is no scheduler.
- Support promised on public pages: email and in-app ticket, Monday to Friday 9:00 AM to 6:00 PM Philippine Time, reply within one business day. No phone, 24/7 or account managers. ~~Live or on-site training~~ — **Superseded (2026-10-22, see the CHANGELOG entry "Live demo and staff training offer")**: free live demos and staff training are offered, on-site within the Negros Island Region. Only self-service patient import (CSV/XLSX) is advertised as data migration.
- Customer-facing security wording: "HIPAA-aligned" practices and the Data Privacy Act; no certification claims; the "AES-256" claim removed (the code uses Fernet).
- Superseded (2026-10-21): "1 allocation per assigned branch" seat rule; the 2,000/2,500/3,000 branch add-on; the old annual prices; "cancel anytime".

**Tests executed** (from `backend/`, `virt` environment, throwaway test databases):
- `manage.py test apps.subscriptions` → 49 tests, OK. `apps.common` → 15 OK. `apps.patients` → 141 OK. `apps.billing` → 6 OK. `apps.accounts` → 5 OK.
- `apps.clinical_templates` → 7 tests, **1 error** (`test_print_note_displays_creator`). **Pre-existing**, reproduced on a clean `HEAD` earlier in this project.
- `manage.py check` → no issues. `makemigrations --check --dry-run` → No changes detected.
- Mutation checks (each reverted): seat rule changed back (2 failures); cancellation made immediate (4 failures); term reset on renewal (3 failures).
- Frontend: `npx tsc -b --force` → exit 0. `npx eslint` on the 25 changed files → 3 errors, all in `UpgradeSubscriptionModal.tsx` and identical at `HEAD` (two `any`, one unused `err`); no other findings.
- Claims sweep: `grep` for "HIPAA compliant", "24/7", "cancel anytime", "Professional Plan", "₱2,500", "₱3,000", "Watch Demo", "SOC 2", "ISO 27001", "free migration", "on-site training", "dedicated account manager" and the old phone number in `frontend/src` and `backend/apps` → the only hits are explicit "we do not offer" statements and code comments.
- Manual (isolated scratch DB, `REDIS_URL=` empty, headless Chromium, owner account): in-app Subscription page showed the term card with dates, the end-of-term wording, the new seat and branch notes, Starter / Growth / Enterprise / Custom names; the cancel dialog required a reason and stated the term end and no refund; the pending banner, persistence across reload and withdraw all worked; the checkout dialog opened on Enterprise Annual with ₱107,989.20 and a ₱21,600 branch added, total ₱129,589.20; no console errors or failed requests. Landing, `/pricing`, Contact, Security, Terms and the three hero buttons were checked the same way. The scratch stack and database were removed afterwards.

**Known limitations / unresolved issues:**
- The dev server loads the new model fields, so **until `manage.py migrate` is run, subscription endpoints on the dev database will error**.
- The backfill command is untested on real data; run it as a dry run first.
- PayMongo was not exercised (a test-mode Growth annual + 1 branch checkout should be ₱97,189.20). The webhook path through `activate_plan` is covered by unit tests only.
- A monthly payer who stops paying is still handled by the existing lapse rules; term-based cancellation does not change that.
- Not decided by the owner (built as recommended, please confirm): renewal after the first term (current build: no auto-renewal, each payment is a checkout); owner-only cancel; the 30-day post-cancellation data-access promise was dropped because the code has no such feature; existing annual customers pay the new annual price at renewal (Starter +₱189.20, Growth +₱589.20); support hours and the public address `support@malasakitpms.ph` (Contact previously used `info@malasakit.com`).
- User-manual screenshots in Chapter 25 still show the old subscription UI; the text was updated.
- The seat-count change attributed to a Gemini session was not in this repository, so it was implemented here.

**Regression risks:** anything reading `Subscription.start_date` as the term start (it still moves with each payment; use `term_start`); callers that compared plan display names (`PROFESSIONAL` now reads "Enterprise"); clinician-limit checks for users with several branch accesses (now counted once).

---

## 2026-10-20 — Chunk 6 + 6b + hardening: Case session limits retired, conversion command, branch scoping, browser verification

**Status:** Implemented and tested. **Not deployed:** migrations `patients.0042` and `0043` are not applied to the development database (confirmed with `showmigrations` at the end of this work), and the conversion command has not been run on real data.
**Module / feature:** Private Package Sessions; Cases; Appointments; Letters; Patients. See [features/private-package-sessions.md](features/private-package-sessions.md).

**Original behavior:** Case session limits blocked bookings, were consumed at booking and by clinical notes, restored on cancel/delete, and managed through four Case endpoints and a Case-header UI. Package visibility did not follow patient visibility (the API was scoped to the whole clinic group).
**Problem / requirement:** Owner decisions (2026-10-20): remove the Case session limits (keep the data), convert existing package Cases to Private Package Sessions, render the `{{case.sessions.*}}` letter placeholders blank.
**Reason for the change:** Complete the approved design in ADR-001 so there is a single place where prepaid sessions are counted.

**Files modified (backend):**
- Retirement: `apps/appointments/views.py` (no consume/restore on create, update, cancel, delete), `apps/appointments/serializers.py` (booking block removed; limit fields return neutral values), `apps/patients/views.py` (portal confirm no longer consumes; the four session endpoints removed), `apps/patients/serializers.py` (limit/package fields read-only and neutral), `apps/clinical_templates/signals.py` (note save still completes the appointment, no session use), `apps/letters/services.py` (placeholders blank), `apps/patients/services/case_service.py` (**deleted**).
- Conversion: `apps/patients/services/package_conversion.py` (new), `apps/patients/management/commands/convert_package_cases.py` (new), `apps/patients/models.py` + `migrations/0043_private_package_source_case.py` (new nullable `source_case` link), `package_serializers.py` (exposes `source_case`).
- Scoping: `apps/patients/services/package_service.py` (`visible_branch_ids`), `apps/patients/package_views.py`.
- Tests: new `test_case_limit_retirement.py` (13), `test_package_case_conversion.py` (13); `test_private_package_api.py` now 41 (adds 8 branch-scoping tests incl. an equivalence check against `/api/patients/`); `test_pre_approved_sessions.py` trimmed to the 7 tests that still apply (the Case-cap tests were replaced by the retirement tests).

**Files modified (frontend):** `CaseModal.tsx`, `PatientCasesPage.tsx`, `patientCases.api.ts`, `AppointmentModal.tsx`, `AppointmentCaseResolution.tsx`, `AppointmentView.tsx`, `AddRecurringAppointments.tsx`, `Diary.tsx`, `Calendar.tsx`, `CaseManagementHeader.tsx` (session card and modals removed; the read-only legacy "Package Billing" card is kept), `WorkspaceRightPanel.tsx`, `ClinicalNoteFeedItem.tsx`, `WorkspaceDocumentsFeed.tsx`, `ClinicalNoteNavItem.tsx`, `HardDeleteCaseModal.tsx`, `EditorToolbar.tsx` (Sessions placeholder menu removed), `types/appointment.ts`, `types/patient.ts`, `AppointmentPrivatePackageCard.tsx` (dropdown wording). **Deleted (9):** `CaseDetailsPage`, `CaseSessionsTab`, `AddCaseSessionModal`, `RemoveCaseSessionModal`, `RemoveLimitModal`, `CaseSessionHistoryModal`, `SessionAllocationLimitModal`, `useSessionLimitValidation`, `ConfirmRecurringContinue` (none was imported elsewhere).

**Database / migrations:** `0043` adds one nullable foreign key (`private_package_sessions.source_case`). No Case column or log table is dropped.
**API / data contract:** `POST /patient-cases/{id}/add_sessions|remove_sessions|remove_limit|reset_allocation/` now return 404. Case limit/package fields are read-only; creating a Case with a limit or `PACKAGE` source is ignored. Appointment and Case payloads keep the old limit field names with neutral values. `GET .../session_logs/` is kept. Package visibility now follows the patient list rules (admin: all; manager: managed branches; others: assigned branches, else own branch), so a branch-restricted user gets 404 for packages of patients they cannot see.

**Business rules & decisions (as built):** see the feature file §3, §7, §8. Built-in choices not stated by the owner and awaiting confirmation: unassign is blocked once the appointment has an invoice; package visibility follows patient visibility; price 0 means no invoice.

**Tests executed** (from `backend/`, `virt` environment, throwaway test database unless stated):
- `manage.py test apps.patients` → **141 tests, OK** (7 + 9 + 15 + 41 + 27 + 16 + 13 + 13 across the eight package-related modules, checked individually). `apps.billing` → 6 OK. `apps.accounts` → 5 OK.
- `apps.clinical_templates` → 7 tests, **1 error** (`test_print_note_displays_creator`: `'ClinicalNote' object has no attribute 'template_name'`). **Pre-existing:** reproduced identically on a clean checkout of `HEAD` (temporary git worktree, removed afterwards).
- `manage.py makemigrations --check --dry-run` → No changes detected. `manage.py check` → no issues.
- Mutation checks (each reverted afterwards): restored-session arithmetic in the conversion (the first version of the test did **not** catch it; a test for a session restored by moving the appointment to another Case was added and then failed on the mutation); restore-on-cancel re-added (retirement test fails); branch filter removed (9 failures); earlier chunks' checks as recorded in their entries.
- Frontend: `npx tsc -b --force` → exit 0. `npx eslint` on the 6 new frontend files → 0 problems; every edited existing file has the same or fewer findings than at `HEAD` (compared file by file).
- **Real database, scratch only** (`pms_verify_pkg`, created and dropped by me; your development database was not touched): all migrations applied from scratch; `0043` and `0042` unapplied and re-applied (reversible); `convert_package_cases` dry run wrote nothing, `--apply` created the package, linked the invoice and left the Case untouched, and skipped an unlimited Case with its reason.
- **Browser, scratch stack** (isolated backend on :8001 and Vite on :5174, headless Chromium driven over the DevTools protocol; scratch database; Redis disabled for it): sign-in; the new page and empty state; adding a package with two services and a scheduled appointment (appointment booked and assigned, 1/2 used, invoice at the package price, created/modified-by shown); Edit History; editing quantity, title and price (invoice follows, history lists the changes); the appointment screen card (assign, "covered", locked once an invoice exists); the invoice editor (covered line ₱0, price locked) and saving it (database shows a ₱0 line); the Cases page and New Case form (no session fields; creating a Case works); the Diary renders without the old session badges; a Read-only user sees packages without Add/Edit. No console errors, uncaught exceptions or failed requests in those runs except where noted below.
- **Not verified:** the inline "new Case" form inside the full booking modal (only type-checked: the Diary drag opened the quick "new client" popover instead); the Finance role (it cannot open a patient profile at all, which predates this work); mobile layout; other browsers; production data.

**Incident during verification (resolved, please read):** the development stack on this machine uses a local Redis cache whose keys are not namespaced by database. My first scratch backend shared that Redis, so it read your cached `clinic_services_1` entry (the services dropdown showed your services, not my seeded ones) and may have written cache keys for clinic/user id 1. I stopped it, deleted the five cache-only keys that could have been affected (`practitioners_1_`, `practitioners_1_1`, `sub_active_1`, `clinic_branches_1_user_1`, `clinic_services_1`; they are caches and repopulate on demand), restarted the scratch backend with `REDIS_URL` empty (local-memory cache), and confirmed it then added no Redis keys. No database rows were read or written outside the scratch database.

**Known limitations / unresolved issues:** see [feature file §11](features/private-package-sessions.md). Notably: transfers (Q6) not built; use-before-paid (Q10) not enforced; D4 unconfirmed; legacy package Cases that cannot be converted need manual follow-up; the pre-existing problems listed there are unchanged.
**Regression risks:** Medium. This removes behavior many screens relied on: any clinic that used Case session caps (for example HMO approvals) no longer gets a booking block, counter or "Sessions Remaining" badge. Old numbers remain in the database but are no longer shown or updated. Letters that used the retired placeholders now print blanks. Unconverted legacy package Cases still use the master-invoice billing screen but no longer count sessions.

---

## 2026-10-20 — Chunks 4 + 5: Patient Profile page, appointment assignment, covered billing

**Status:** Implemented in code; **the frontend was type-checked and linted but NOT exercised in a browser**, and the chunk 2 migration is still not applied to any database.
**Module / feature:** Private Package Sessions: Patient Profile UI, Appointment screen, Billing. See [features/private-package-sessions.md](features/private-package-sessions.md).

**Original behavior:** No UI for packages. An appointment had no link to a package. Invoicing (single, generic and bulk) charged the service price for every appointment.
**Problem / requirement:** Owner's design: a "Private Package Sessions" sidebar page with a table, Add / Edit / Edit History; an Add modal (title, services with "add more", optional appointment per service with date, time and Case, price, notes); explicit (never automatic) assignment of new or existing appointments (D1); no double charge for covered appointments (R5).
**Reason for the change:** Complete the user-facing workflow on top of the chunk 3 API, and close the double-billing risk before packages are used.

**Files modified:**
- Frontend (new): `features/patients/privatePackages.api.ts`, `privatePackageHistory.ts`, `components/PrivatePackageModal.tsx`, `components/PrivatePackageHistoryModal.tsx`, `pages/PatientPrivatePackagesPage.tsx`, `features/appointments/components/AppointmentPrivatePackageCard.tsx`.
- Frontend (edited): `features/patients/PatientProfileLayout.tsx` (sidebar item "Private Package Sessions" after Invoices), `app/App.tsx` (route `/patients/:patientId/private-packages`), `features/appointments/components/AppointmentView.tsx` (renders the card), `features/billing/generateNewInvoice.tsx` (covered line prefilled at ₱0, price field locked), `types/appointment.ts` (`private_package_id`, `private_package_title`), `features/patients/patient.api.ts` and `components/MergePatientsModal.tsx` (merge preview shows Private Packages).
- Backend (edited): `apps/patients/services/package_service.py` (`get_usage`, `cover_service_line`, `COVERED_SUFFIX`), `apps/billing/views.py`, `apps/billing/bulk_invoice_service.py`, `apps/appointments/serializers.py`, `apps/appointments/views.py`.
- Tests (new): `apps/patients/test_private_package_billing.py` (16).

**Frontend changes:**
- The page lists packages with services (used / quantity per service), sessions remaining, price and payment state (from the package invoice), status, created-by and modified-by names, and the actions Add, Edit and Edit History. Buttons for Add / Edit are hidden for roles that cannot write (the backend is the real check).
- The Add modal follows the owner's field list. A service row can optionally schedule one appointment (date, time, practitioner, existing Case or "create a new Case"). The modal creates the package first, then books each appointment through the **existing** appointment API (so availability and conflict checks are unchanged) and assigns it with the new endpoint. This is not atomic: if an appointment cannot be booked or assigned, the package is kept and the error is shown naming the service.
- The appointment screen shows either "Covered by a Private Package Session" with "Remove from package", or (when the patient has an active package with a session left for the appointment's service) a dropdown with "Add to package". Nothing is preselected or applied automatically.
**Backend changes:**
- Appointments expose `private_package_id` and `private_package_title` (fetched with `select_related`, no extra query per appointment; tested).
- Billing: when an appointment is assigned to a package, `create_from_appointment` and the generic `POST /invoices/` create its service line at ₱0 with the suffix " (Covered by Private Package Session)", whatever price the client sent; extra lines (e.g. products) are kept and charged. If no sent line matches the service, a ₱0 covered line is added. Editing a covered line to a price above 0 through `/invoice-items/{id}/` is rejected. **Bulk invoicing now skips package-covered appointments** (it would otherwise bill the practitioner's consultation fee for every completed appointment without an invoice).
**Database / migrations:** None in these chunks.
**API / data contract:** Appointment payloads gain two read-only fields. `PATCH /api/invoice-items/{id}/` can now return 400 for a covered line. Bulk-invoice preview and run exclude covered appointments.

**Business rules & decisions (as built):**
- A covered appointment's service line is matched by service name (case-insensitive, optionally with a " (Covered…" suffix). A line the user renames to something else is treated as an extra and stays charged, next to an added ₱0 covered line; this is intentional staff control, not a loophole closed by the server.
- Failed invoice creation leaves the assignment and the package balance untouched (tested with a forced failure).
- Unassigning (and assigning) is blocked once the appointment has an invoice (Q13 / decision recorded in Chunk 3).

**Tests executed** (from `backend/`, `virt` environment, throwaway test database; from `frontend/`):
- `manage.py test apps.patients.test_private_package_billing` → 16 tests, OK. First run: 1 error and 1 failure, both in my tests (a generic-endpoint test that sent `inline_items`, and a badly designed query-count test); fixed in the tests only.
- Mutation checks: disabling the covered-pricing function made 6 of the 16 tests fail; removing the bulk-invoicing exclusion made the bulk test fail; both restored, 16 pass.
- `manage.py test apps.patients` → 114 tests, OK. `manage.py test apps.billing` → 6 tests, OK. `makemigrations --check --dry-run` → No changes detected. `manage.py check` → no issues.
- `npx tsc -b --force` → exit 0. `npx eslint` on the new files → 0 problems. (Existing files already have lint findings; they were not touched except for the small edits listed.)
- **Not run:** the app in a browser, the Add modal flow end to end, any frontend automated test (the project has none), `npm run build`.

**Known limitations / unresolved issues:**
- **Unrelated, pre-existing:** `POST /api/invoices/` crashes with `Invoice() got unexpected keyword arguments: 'inline_items'` when `inline_items` is sent (same code at `HEAD`; the UI defines `createInvoice` but does not call it). Not changed.
- Existing invoice-edit screens can still add priced lines; only the covered line itself is protected.
- The appointment card queries the patient's packages when an appointment is opened (cached under `['private-packages', patientId]`).
- Case session limits and legacy package Cases are unchanged so far (next chunks).
**Regression risks:** Billing: any appointment assigned to a package now bills differently (intended). Bulk invoicing silently skips covered appointments (intended; shown in the preview count). Lines whose description ends with the covered suffix cannot be repriced.

---

## 2026-10-20 — Chunk 3 (3a + 3b): Private Package Sessions service layer and API

**Status:** Implemented (backend only; no UI yet; the chunk 2 migration is still not applied to the development database)
**Module / feature:** Private Package Sessions (Patients), backend. See [features/private-package-sessions.md](features/private-package-sessions.md).

**Original behavior:** The chunk 2 tables existed but nothing could create or use them.
**Problem / requirement:** Create, edit and audit packages (with one package invoice); explicitly assign existing appointments to a package and undo it (D1); role rules (D3); safe under concurrent requests.
**Reason for the change:** Backend foundation for the Patient Profile page and the appointment screen. Business rules sit in one service module so views stay thin.

**Files modified:**
- `backend/apps/patients/services/package_service.py` — new: `create_package`, `update_package`, `assign_appointment`, `unassign_appointment`, scoping helper `clinic_group_ids`, `with_balances` (annotated list query), package-invoice helpers.
- `backend/apps/patients/package_serializers.py` — new: read serializer (items with used/remaining, totals, invoice summary, created-by / modified-by names), write shape check, audit log serializer.
- `backend/apps/patients/package_views.py` — new: `PrivatePackageSessionViewSet`.
- `backend/apps/patients/urls.py` — registers `private-packages`.
- `backend/apps/patients/services/merge_service.py` — a merged-away patient's packages move to the primary patient; the merge preview reports `private_packages`.
- Tests (new): `test_private_package_api.py` (34), `test_private_package_assignment.py` (27).

**Frontend changes:** None
**Database / migrations:** None in this chunk.
**API / data contract (new):**
- `GET /api/private-packages/?patient=&status=` (paginated list with total / used / remaining), `GET .../{id}/`, `POST /api/private-packages/`, `PATCH .../{id}/` (title, price, notes, status, `items` as the full replacement list), `GET .../{id}/history/`.
- `POST .../{id}/assign-appointment/` and `POST .../{id}/unassign-appointment/` with `{appointment, reason?}`.
- No `PUT` and no `DELETE` (405): a package is cancelled by setting `status=CANCELLED`.
- Note: assignment lives on the package resource, not on `/appointments/{id}/` as first sketched; the appointment payload will expose the assigned package in a later chunk.

**Business rules & decisions (as built):**
- Write access: roles `ADMIN`, `ADMIN_ASSISTANT`, `STAFF`, `PRACTITIONER` (D3); `FINANCE` and `READ_ONLY` get 403 on writes but can read (read needs the `patients` view permission). Scope is the user's clinic group (main clinic and branches), as for Cases.
- Create validates patient (in the clinic group, not archived/merged/deleted), services (in the group, active, not deleted, no duplicates, quantity ≥ 1), title, price ≥ 0. It creates the package, items, a `CREATED` audit entry and **one draft invoice at the package price** with one line "Package: {title}" using the existing `Invoice` / `InvoiceItem` code and versioning. A package with price 0 gets no invoice. Creating a package creates no appointment and uses no session.
- Edit: audit entries record who and what; a price change updates the invoice line and adds an invoice version **only if the invoice has no payments**; with payments the edit is rejected (and fully rolled back) with a message to adjust through the invoice. A title change on a paid invoice leaves the invoice untouched. A quantity cannot go below the sessions in use and a service with sessions in use cannot be removed. Status changes are audited separately.
- Assign (always explicit, never automatic): requires the same patient, an `ACTIVE` package, a non-cancelled and non-deleted appointment, no existing assignment, **no active invoice on the appointment (Q13)**, and the appointment's service in the package with a session left. Completed, no-show and DNA appointments may be assigned (Q15). The appointment's Case is never changed.
- Unassign returns the session and is audited (Q15). **Decision made while building, not stated by the owner:** unassigning is also blocked once the appointment has an active invoice, so an invoice that already reflects the package is not silently contradicted. Please confirm or change.
- Concurrency: package edits and assignments lock the package row (`select_for_update`); the one-to-one constraint on the appointment is a second guard.
- The package invoice (unpaid) will appear in the patient's "previous outstanding balances" list like any unpaid invoice with no Case (accepted default).

**Tests executed** (from `backend/`, `virt` environment, throwaway test database):
- `manage.py test apps.patients.test_private_package_api` → 34 tests, OK (first run: 5 errors in my tests — a reused email address and an over-strict query-count assertion — fixed in the tests only).
- `manage.py test apps.patients.test_private_package_assignment` → 27 tests, OK, including two real concurrent-thread tests.
- Mutation checks: removing the transaction from `update_package` made the "price change with payments is rolled back" test fail; removing the row lock from `assign_appointment` made the last-session race test fail in 3 of 3 runs. Both files were restored and the tests passed again. (The same-appointment race still passes without the lock because of the database constraint.)
- `manage.py test apps.patients` → 98 tests, OK. `manage.py test apps.billing` → 6 tests, OK. `makemigrations --check --dry-run` → No changes detected. `manage.py check` → no issues.
- Not run: the frontend, applying migration `0042`, manual API calls against a running server, load testing.

**Known limitations / unresolved issues:**
- Read access is by clinic group only (as for Cases); there is no per-branch restriction for practitioners.
- Appointment creation from the Add modal is not an API feature: the UI will use the existing appointment API, then call assign-appointment (not atomic across the two calls).
- The appointment serializer does not yet show the assigned package; the invoice for a covered appointment is not yet priced at ₱0 (chunk 5).
- Case session limits are still enforced until the removal chunk.
**Regression risks:** Low for existing features: the only edits to existing files are the route registration and the patient-merge transfer (a merge now also moves packages).

---

## 2026-10-20 — Chunk 2: Private Package Sessions data model

**Status:** Implemented (models and migration file only; **the migration has not been applied to the development or any other database**, and nothing reads or writes the new tables yet)
**Module / feature:** Private Package Sessions (Patients), backend. See [features/private-package-sessions.md §4](features/private-package-sessions.md).

**Original behavior:** No patient-level package tables. Packages existed only as a mode of `PatientCase`.
**Problem / requirement:** Approved design (ADR-001): a package owned by the patient, listing services with quantities, with remaining sessions computed and an audit trail.
**Reason for the change:** Foundation for the service layer, API and UI in later chunks. Kept additive so existing Cases, appointments and invoices are untouched.

**Files modified:**
- `backend/apps/patients/models.py` — appended `PrivatePackageSession`, `PrivatePackageSessionItem`, `PrivatePackageSessionUsage`, `PrivatePackageSessionAuditLog` and the helper `_counted_usages`.
- `backend/apps/patients/migrations/0042_private_package_sessions.py` — new, auto-generated; depends on `patients.0041` plus existing `appointments`, `billing`, `clinic_services`, `clinics` migrations.
- `backend/apps/patients/test_private_package_models.py` — new, 15 tests.

**Frontend changes:** None
**Backend changes:** Models only; no views, serializers, URLs, permissions or billing code.
**Database / migrations:** `0042` creates four tables (`private_package_sessions`, `private_package_session_items`, `private_package_session_usages`, `private_package_session_audit_logs`), two indexes and these constraints: `price >= 0`; unique `(package, service)`; `quantity >= 1`. `sqlmigrate` shows only `CREATE TABLE`, `CREATE INDEX` and `ADD CONSTRAINT` statements; no existing table is altered or dropped. Not applied to any database yet. Running it backwards was not tested.
**API / data contract:** None.

**Business rules & decisions (as built):**
- A session counts as used only while its appointment exists, is not soft-deleted and is not `CANCELLED`. So a cancellation or deletion returns the session and a `NO_SHOW` / `DNA` stays used (R6). Remaining sessions are computed (`total_sessions`, `used_sessions`, `remaining_sessions` on the package; `used`, `remaining` on an item) and never stored. `remaining_sessions` is intentionally not clamped at zero, so inconsistent data stays visible.
- One appointment can use at most one session (one-to-one on `appointment`). Usage rows are only ever created by an explicit assignment (D1); creating an appointment creates none (tested).
- Delete behavior: patient, branch and service are `PROTECT` (a patient or service in a package cannot be hard-deleted); the usage `item` is `PROTECT`; the appointment link is `SET_NULL`, so hard-deleting an appointment keeps the usage row as history while returning the session.
- Differences from the earlier proposal: the audit action list is `CREATED`, `UPDATED`, `STATUS_CHANGED`, `APPOINTMENT_ASSIGNED`, `APPOINTMENT_UNASSIGNED` (item edits are recorded as `UPDATED` with field changes); the package has no soft-delete (status `CANCELLED` is used instead); `Usage` has no `package` column (it is reached through `item`).

**Tests executed** (from `backend/`, project `virt` environment, throwaway test database):
- `manage.py test apps.patients.test_private_package_models` → 15 tests, OK (balances for scheduled / cancelled / no-show / DNA / soft-deleted / hard-deleted appointments, isolation between packages, the three constraints, protected deletes, audit log).
- Mutation check: with the "counts as used" rule temporarily broken, 3 tests failed (cancelled, soft-deleted, hard-deleted returns); the file was restored and all 15 passed again.
- `manage.py test apps.patients` → 37 tests (13 existing + 9 from chunk 1 + 15 new), OK.
- `manage.py test apps.billing` → 6 tests, OK.
- `manage.py makemigrations --check --dry-run` → No changes detected. `manage.py check` → no issues.
- Not run: applying `0042` to a real database, the frontend, and `apps.appointments` (no tests exist).

**Known limitations / unresolved issues:**
- The development database still shows `0042` as unapplied until someone runs `manage.py migrate`; production deployment must run it too.
- Patient merge (`patients/services/merge_service.py`) does not yet move packages from the merged-away patient to the primary patient; it must be updated before packages are created (planned for chunk 3).
- `used`/`remaining` run one query each; list screens will need annotated queries (chunk 3).
- Role checks, audit writing, invoice creation and assignment validation are not implemented yet.
**Regression risks:** Low. Additive tables only; no existing model, view or serializer changed. The only existing-table interaction is that the new foreign keys (`PROTECT`) can block hard-deleting a patient or service that belongs to a package.

---

## 2026-10-20 — Chunk 1: Online Booking accepts only public services

**Status:** Implemented
**Module / feature:** Online Booking (patient portal), backend. Part of the Private Package Sessions roadmap ([features/private-package-sessions.md §8](features/private-package-sessions.md)).

**Original behavior:** The public portal listing and the available-slots view only offered services that are active, `show_in_portal`, not deleted and not `is_package`, owned by the clinic's main clinic. The booking submit endpoint (`POST /api/public/portal/{token}/book/`) did not apply that rule: `PortalBookingCreateSerializer.validate_service` checked only `is_active`, and the clinic check in `validate` was a `pass`. A crafted request could therefore book a hidden, legacy-package, soft-deleted or other-clinic service. The public practitioner payload also listed every active service linked to a practitioner, including hidden and package ones.
**Problem / requirement:** Client requirement: package sessions must not be publicly bookable, and a hidden listing alone is not enough if the endpoint accepts the booking.
**Reason for the change:** One shared rule for what the public can book, used by the listing, the practitioner service list and the booking validation so those three cannot disagree. `PublicAvailableSlotsView` (`patients/views.py`) still has its own inline copy of the same filters and was not changed.

**Files modified:**
- `backend/apps/patients/serializers.py`
  - New helper `public_portal_services(main_clinic)`: the single definition of publicly bookable services (same filters as before).
  - `PortalLinkPublicSerializer.get_categories` now uses the helper (behavior unchanged).
  - `PortalBookingCreateSerializer.validate` now rejects a service that is not in `public_portal_services(portal_link.clinic.main_clinic)` with `{"service": "This service is not available for online booking."}`. A booking with no service is still allowed, as before.
  - `PortalPractitionerSerializer.get_services` and the prefetch in `PortalLinkPublicSerializer.get_practitioners` now list only `is_active`, `show_in_portal`, not deleted, not `is_package` services.
- `backend/apps/patients/test_portal_booking_restrictions.py` — new, 9 tests.

**Frontend changes:** None
**Backend changes:** As above.
**Database / migrations:** None. `makemigrations --check --dry-run` reported "No changes detected".
**API / data contract:** `POST /api/public/portal/{token}/book/` returns HTTP 400 with a `service` error for non-public services (previously accepted). `GET /api/public/portal/{token}/` no longer includes hidden or package services under `practitioners[].services`. No fields added or removed.

**Business rules & decisions:**
- Public bookability = active, shown in portal, not deleted, not a legacy package, and owned by the portal's main clinic (a branch portal uses its main clinic's services, as the listing already did).
- This chunk does not depend on the pending defaults D1–D4.

**Tests executed** (from `backend/`, using the project's `virt` environment and the local test database):
- Baseline before any edit: `manage.py test apps.patients` → 13 tests, OK.
- `manage.py test apps.patients.test_portal_booking_restrictions` → 9 tests, OK. The first run had one error caused by my test setup (practitioner not linked to a branch); it was fixed in the test only.
- With the serializer change temporarily reverted, the same 9 tests gave 5 failures (hidden, legacy package, soft-deleted, other-clinic service accepted; hidden services listed under practitioners), then the change was restored. This shows the tests detect the original gap. The inactive-service test passed either way, because that case was already rejected.
- `manage.py test apps.patients` → 22 tests (13 existing + 9 new), OK.
- `manage.py test apps.billing` → 6 tests, OK.
- `manage.py test apps.appointments` → 0 tests (its `tests.py` has none).
- Running several apps in one command (`apps.patients apps.appointments apps.billing`) fails with an `ImportError` about duplicate `tests` modules. This is a test-discovery limitation of the repository, not caused by this change; run apps one at a time.
- `manage.py makemigrations --check --dry-run` → No changes detected.
- Not run: the frontend (no frontend files changed) and a manual run through the browser.

**Known limitations / unresolved issues:**
- During the booking tests the confirmation email logs `Missing staticfiles manifest entry for 'logo/malasakit-logo.png'`. It is caught and the booking still succeeds; it comes from the email template in the test environment and was not investigated.
- Portal confirmation still attaches the patient's latest open Case and consumes its session (`_confirm_portal_booking`). Not changed here; it belongs to later chunks.
- `Service.is_package` is unchanged; removing it waits for a later chunk.
**Regression risks:** A clinic that offers a public service owned by a branch (not the main clinic) would now get a 400 on booking. Such a service was already missing from the public listing and the slots view, so no working flow is expected to depend on it. Not checked against production data.

---

## 2026-10-20 — Prepaid packages: analysis and approved design

**Status:** Proposed (design approved by the product owner; **no code written yet**)
**Module / feature:** Private Package Sessions (Patients, Appointments, Billing, Online Booking)

**Original behavior:** Prepaid packages are modelled as a mode of a Case (`PatientCase.session_source='PACKAGE'`, `package_cost`, `package_invoice`), with leftovers of a removed service-level option (`Service.is_package`). Details and file references: [features/private-package-sessions.md §7](features/private-package-sessions.md).
**Problem / requirement:** The client requires packages that are hidden from Online Booking, tracked on the patient profile, applied before a new charge, and adjustable by staff. A Case-owned counter cannot be used across Cases, has no patient-level view, and has no controlled correction workflow.
**Reason for the change:** Product owner proposal, 2026-10-20: add a separate patient-level **Private Package Sessions** feature, arranged onsite with the practitioner, instead of making a Case, appointment or clinic service a package. See [ADR-001](ARCHITECTURE.md#adr-001-prepaid-packages-are-patient-level-private-package-sessions).

**Files modified:** Documentation only.
- `docs/development/CHANGELOG.md` — this entry.
- `docs/development/ARCHITECTURE.md` — ADR-001.
- `docs/development/FEATURES.md` — index row for Private Package Sessions.
- `docs/development/features/private-package-sessions.md` — new; business rules, proposed data model, open decisions, verified current behavior, roadmap.

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:** Recorded in the feature file (R1–R11). Summary: one session = one appointment; a package covers several services by quantity; the package price overrides service prices; one package invoice with no per-visit charge; cancellation returns a session, no-show counts as used; existing package Cases are kept, new ones lose the package options; transfers are not defined yet.

**Decision update, 2026-10-20 (still Proposed):** The original default D1 (auto-link an appointment to a matching package) was **rejected by the product owner and is superseded**. D1 is now **manual assignment**: no automatic linking or consumption; an authorized user assigns an existing package to a new or existing appointment, with validation and an audit entry. Details in [features/private-package-sessions.md §3](features/private-package-sessions.md). The implementation proposal for D1 is awaiting approval; no code was written. Open points it raised: Q13 (appointment that already has an invoice), Q14 (D2 versus leaving the Case counter untouched), Q15 (allowed statuses, undo).

**Further decisions, 2026-10-20 (still Proposed; no code written):** Case session limits are to be **removed** (R12): stop using and keep the old data as history, convert existing package Cases to Private Package Sessions after a data check and owner review, letter placeholders render blank (Q16). An appointment that already has an invoice cannot be assigned to a package (Q13); any non-cancelled appointment can be assigned and the assignment can be undone (Q15). Owner (`ADMIN`), Manager (`ADMIN_ASSISTANT`), Staff and Practitioner can create and edit packages (D3). D2 is superseded by R12. The earlier "keep existing package Cases working" decision (R10) is superseded. Transfer meaning (Q6) is still undecided.

**Tests executed:** None (documentation only). The "current behavior" findings come from reading the code on 2026-10-20; none were verified by running it.

**Known limitations / unresolved issues:**
- Transfer meaning (Q6) and paid-before-use (Q10) are open. D4 (portal bookings are not auto-linked) was not explicitly confirmed.
- Production counts of legacy package services and package Cases are unknown.
- Gaps found in the existing code and **not yet fixed**: Case session actions have no role check; a clinical-note signal can consume a session outside `consume_case_session`. (The public booking submit gap was fixed in the "Chunk 1" entry above.)
**Regression risks:** None (no code changed).

---

## 2026-10-20 — Documentation structure established

**Status:** Implemented
**Module / feature:** Project documentation

**Original behavior:** No project documentation. The root `README.md` was empty, `frontend/README.md` was the stock Vite template, and commit messages (e.g. "New Update", "Malasakit v3.8") didn't record what changed or why.
**Problem / requirement:** The project owner required every analysis and code change to be documented in Markdown so knowledge carries across sessions and regressions are easier to avoid.
**Reason for the change:** A small, verified starting point that grows with each task, rather than a large up-front audit that could contain unverified claims.

**Files modified:**
- `CLAUDE.md` — new; the documentation rule, workflow and check commands (loaded automatically in Claude Code sessions).
- `docs/development/CHANGELOG.md` — new; this file and the entry template.
- `docs/development/ARCHITECTURE.md` — new; verified stack and module map, empty decisions log.
- `docs/development/FEATURES.md` — new; index of feature areas, all marked "Not yet documented".

**Frontend changes:** None
**Backend changes:** None
**Database / migrations:** None
**API / data contract:** None

**Business rules & decisions:**
- Docs live in `docs/development/`. Complex workflows get their own file under `docs/development/features/`.
- FEATURES.md sections are filled in the first time a task touches that feature, after reading the code.

**Tests executed:**
- None (documentation only). Facts in ARCHITECTURE.md were checked against `backend/requirements.txt`, `frontend/package.json`, `backend/config/settings.py` and the directory layout on 2026-10-20.

**Known limitations / unresolved issues:** Feature behavior and business rules are not documented yet. `README.md` is still empty.
**Regression risks:** None (no code changed).
