# Clinical note and letter editing rules (client concern 12)

**Status:** Implemented locally 2026-12-29 (working tree, tested; not committed or deployed). Waiting for the Owner's confirmation.
**Source:** client concern 12 in "Malasakit 12-13 Concerns.pdf" (Security / Feature enhancement, High). Reference named by the client: PracSuite, "Understanding Clinical Note Revisions".
**Notes:** [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) section 12 (decisions, evidence, video script) · [CHANGELOG.md](../CHANGELOG.md) (files, tests, deploy order) · [FEATURES.md](../FEATURES.md) "Editing clinical notes and letters" · [ARCHITECTURE.md](../ARCHITECTURE.md) ADR-026.
**Code:** `backend/apps/clinical_templates/record_editing.py` is the one place the rules live; notes and letters both call it.

Item 13 (audit labels and change highlighting) builds on the rows described in section 8 and is not part of this note.

## 1. The rules in one table

| Question | Answer |
|---|---|
| Who may edit a note or letter? | Its **author**, and nobody else. Owner, Branch Managers and front desk can read it, never change it. |
| A draft | The author edits it at any time, with no reason needed. |
| A final note or letter (a finalized note; a letter that is signed or sent) | The author edits it for the clinic's **revision period** after it was finalised (48 hours unless the clinic changed it). Every change needs a **reason**. |
| After the revision period | Locked, even for the author. The author uses **Request editing access** and gives a reason. |
| Who decides a request? | The Owner, or a Branch Manager whose permission group has **Editing approvals** at Edit, for the branches that Branch Manager manages. |
| What an approval does | Opens **only that record**, **only for its author**, for **24 hours**. It then ends on its own; nobody has to close it. |
| May an approver edit the record? | No. Approving gives the author access; it never gives the approver any. |
| May a person approve their own request? | The **Owner may**, and the history says "approved by the author". Nobody else may, a Branch Manager included. |
| What is kept? | The original wording as version 1, each change as a new version with its reason and editor, and each request with its reason, decision, decider and times. Nothing is overwritten. |

## 2. Who the author is

| Record | Author | If that is empty |
|---|---|---|
| Clinical note | `created_by` (the person who made it) | The assigned practitioner's account (older notes). |
| Letter | `Letter.created_by` (new column; the person who generated it; it cannot be set by the caller) | A letter with no known author is edited, under the same rules, by the **Owner**, so no record is stuck for good. |

A note an Owner or manager writes on a practitioner's appointment therefore belongs to the writer, not to the practitioner. Existing letters were given an author by the migration: first the person who uploaded the letter's case document (made when the letter was generated), else the practitioner's account.

## 3. The five states of a record, for the person looking at it

The server works this out and sends it with every note and letter as `edit_access`; the screens only draw it.

| `state` | Meaning | What the author sees | What anybody else sees |
|---|---|---|---|
| `draft` | A draft, and the viewer is its author | Pencil, no notice | n/a |
| `revision_period` | Final, inside the period | Pencil with "Edit note (until Dec 31, 2026, 9:00 AM)" and a green notice; a reason box on save | n/a |
| `approved` | Final, an approved request is still running | Pencil, a green notice "Editing access approved… until …", the approver's name and their note | n/a |
| `locked` | Final, no period and no approval left | A lock, "Request editing access" and a notice; or "Waiting for approval" when a request is open (button disabled); or the last rejection / "your access ended" line | n/a |
| `not_author` | Anyone who is not the author | n/a | A disabled pencil with "Only <author's name> can edit this note." |

`edit_access` also carries `requires_reason`, `editable_until`, `can_request`, `revision_period_hours`, the waiting request and the last request. A payload without it (an older server) leaves the Edit control working; the server still refuses a wrong save, so the screen is a courtesy, not the lock.

## 4. The revision period

- Stored in `RecordEditingSettings`, one row per **main clinic**, shared by all its branches. Made with the default the first time someone sets it; reading never creates it. Whole hours, **0 to 720** (30 days). 0 locks a record the moment it is final. Changed by the Owner or by a user with Editing approvals at Edit, on Manage → Communications → Editing Requests.
- The clock starts at finalising: a note's `signed_at`; a letter's `issued_at` (set once, at the first signing or the first send; sending again never restarts it, and a final letter cannot be signed again). A final record with no finalising time counts as past its period.
- The period is worked out **when someone edits**, so changing the setting also changes records finalised earlier.
- Letters already signed or sent before this release got `issued_at` from the time they were signed, else last sent, the earliest time the database still knows.

## 5. Requests

1. The author (only) asks, with a reason of 1 to 1000 characters. Refused for a draft ("a draft can be edited without a request"), for a record that is already editable, and while another request for the same record is waiting. A database rule also allows only one waiting request per record, so two clicks cannot make two.
2. Every Owner and every authorised Branch Manager of that branch is notified. The note and letter name the author and the client; they carry no clinical content.
3. The author may **withdraw** a waiting request (nobody else may).
4. An approver approves (an optional note) or rejects (a **note is required**). A decided request cannot be decided again. The author is notified of the decision; an approval's note and a rejection's reason are in the message.
5. Approval sets `expires_at` to 24 hours after the decision. The status stays Approved in the history; the screens show **Expired** once the time has passed. A new request may then be made.
6. A request is filed under the **record's own branch** (for a letter: the branch of its appointment, else the client's branch, else the clinic it was saved under), so a Branch Manager decides for the branches they manage.

Where a request is visible: the Owner sees every request of their clinics; a user with Editing approvals at View or above sees those of the clinics they manage or are assigned to, and can read but not decide at View; everyone sees their own; an id outside that answers 404. Another customer's Owner reaches nothing.

## 6. The permission "Editing approvals" (`record_edit_approvals`)

A new row in Setup → Users → Permissions. Defaults: Owner Edit; **Branch Manager Edit**; Read-Only View; Front Desk, Practitioner, Finance and Custom None. Migration `accounts.0031` gave every existing group the level its template gets, and never overwrote a row the Owner had already set. The Owner can switch it off per group. A Branch Manager's scope is the clinics assigned to them (`manager_scope_ids`), not every branch.

## 7. Reasons and versions

- **Notes:** saving a change to the text of a final note needs a reason (server and screen). The reason is stored on the new `ClinicalNoteVersion`. A note that predates the version table gets its original saved as version 1 before its first change. A change that touches no text (such as filing the note under another case) needs no reason, but is still author-only.
- **Letters:** a final letter's first change saves its original as version 1 (`LetterVersion`: subject, text, layout, status, signed state, the stored PDF reference), then each change is a new version with its reason and editor. Signing a draft and the first send are also saved as versions. A save that changes nothing writes nothing and needs no reason. A draft is saved without versions.
- A final note or letter is never deleted by the normal screens (a final note: Archive, as before; a final letter: no delete). A draft may be deleted only by its author. A final note cannot be autosaved.
- `status`, `is_signed`, `signature_data` and `sent_to` of a letter can no longer be set through the ordinary save; they change only through Sign and Send.

## 8. Audit (what item 13 will label)

- **Notes:** each step of a request writes a `ClinicalNoteAuditLog` row (`EDIT_REQUESTED`, `EDIT_APPROVED`, `EDIT_REJECTED`, `EDIT_CANCELLED`, with the request id, reason or decision note, expiry, whether the Owner approved their own, user, IP and time). Expiry writes no row: it is read from `expires_at`. Content changes keep writing `UPDATED` rows and a version.
- **Letters:** there is no letter audit table. The request row (requester, reason, decider, decision note, times, self-approved) and the version rows (editor, reason, time) are the record.
- The Manage → Communications → **Clinical Audit** page shows the four new note actions in plain words ("Editing requested", "Editing approved", "Editing rejected", "Editing request withdrawn"), with 12-hour times. Item 13 adds the rest of the labels and the highlighting.

## 9. Endpoints

| Call | Who | Notes |
|---|---|---|
| `POST /api/clinical-templates/notes/<id>/request_editing/` and `POST /api/letters/letters/<id>/request_editing/` | The author | Body `{reason}`. 201 with the request. |
| `GET /api/clinical-templates/edit-requests/` | Anyone (scoped, see section 5) | `?status=pending,approved,expired,rejected,cancelled`, `?kind=note\|letter`, search by client, author or reason. Never contains clinical content. |
| `POST …/edit-requests/<id>/approve/` (`{note?}`), `…/reject/` (`{note}`), `…/cancel/` | Approver; approver; the author | Refusal codes: `already_decided`, `own_request`, `not_approver`, `not_requester`. |
| `GET` / `PATCH /api/clinical-templates/editing-settings/` | View: Owner or Editing approvals at View; change: Owner or Editing approvals at Edit | `{revision_period_hours: 0..720}`; the reply carries the default, the maximum, the 24-hour window and who last changed it. |
| `GET /api/letters/letters/<id>/versions/` | Everyone who can see the letter | Newest first. |
| Note and letter `PATCH` / autosave / delete / sign / send | Author, by the rules above | Refused with HTTP 403 and a `code`: `not_author`, `request_pending`, `locked`, `final_note`, `final_letter`; a missing reason is HTTP 400 on `amendment_reason`. |

## 10. Screens

- **Note feed (case workspace → History tab)** and **letter viewer**: the pencil follows the state in section 3; locked records offer "Request editing access" with a reason box; a notice line says until when, who approved, or who may edit.
- **Documents tab (case workspace):** each saved letter has an **Open letter** button (added in this item, because a saved letter had no way back to its window days later). It opens the letter viewer, with **History** for a final letter.
- **Note and letter editors:** a "Reason for this change" box, required for a final record; Save Draft is hidden for a final note; a refusal reloads the state and explains it.
- **Manage → Communications → Editing Requests** (needs Editing approvals at View or more): the revision-period card (editable at Edit; it explains an invalid number as it is typed), tabs Waiting and History, filter All / Notes / Letters, search, Approve / Reject / Open record. Opened from the notification bell; the address is tidied afterwards.
- **Setup → Users → Permissions:** the Editing approvals row.
- **Bell:** "Editing access requested" for approvers and "Editing access decision" for the author, each linking to a page that exists.

## 11. Known limitations and open points

- **Pre-existing, not changed here:** a letter edited after its PDF was made keeps its first PDF, because the rebuild call cannot work (`LetterGeneratorService(letter)`; the error is logged and swallowed), and an email attaches the stored PDF. `Letter.replicate` answers 500 (an expected-failure test records it). Moving a final note to another case through the old assign call answers 400.
- **Pre-existing list queries:** the note list issues two `clinics` queries per note, and the letter list two `clinics` and two `invoice_print_settings` queries per letter. The new `edit_access` block adds a fixed two queries to each list, however long it is (measured on the same data against the committed code).
- **Practitioners see only their own letters** (an older rule): a Practitioner opening a colleague's letter gets 404, not a read-only view. Question for the Owner: "all staff may view" in the client's text might mean this should change.
- **Dead screens still in the code** (`PatientClinicalNotesPage`, `EditClinicalNoteModal`, `LetterFeedItem`, `ViewLetterModal`) are not reachable and were not changed; the server refuses them the same way.
- **The 24-hour window and the 48-hour default** are fixed in code (the window is stored on each request, so it could become a setting). The period is one number per clinic; there is no separate period for letters.
- **Expiry is not notified** and writes no audit row (item 13 may add one).
- **Archive and Restore of notes** are unchanged (Owner or assigned practitioner archives; only the Owner restores).

## 12. Tests (run 2026-12-29; the full commands and results are in the CHANGELOG entry of that date)

- **Backend:** `apps.clinical_templates.test_record_editing` (72 tests: the rules, the requests, the approvers and their branch scope, versions, audit rows), `apps.letters.test_record_editing` (42: the same for letters, the author fallback, `issued_at`, versions) and `apps.accounts.test_record_edit_approvals_permission` (10: the permission's defaults and back-fill). Every other backend app was re-run and passes.
- **Frontend:** `frontend/tests/record-editing.test.mjs` (39 tests: the wording of every state, 12-hour times, the editors' payloads, the permission and menu gating, the notification types).
- **Browser:** 135 checks on a scratch stack with five people signed in at once, all passing on the final code.
- **Deliberate breakages:** 76 on scratch copies. The first run caught 72; the four that survived each got a test and are now caught.
