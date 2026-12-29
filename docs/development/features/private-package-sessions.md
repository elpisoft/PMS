# Private Package Sessions

**Status (2026-10-20):** Implemented in code and tested, **not yet deployed anywhere**. The two migrations (`patients.0042`, `patients.0043`) are not applied to the development database, and the conversion of old package Cases has not been run on real data. Transfers are not built (undecided). See §11 for what is open or unverified.
**Update (2026-12-26):** clinic packages (standard packages kept by the Owner and Branch Manager, copied onto a patient's package) were added; see §14. **Superseded (2026-12-26):** the status line above ("not yet deployed anywhere") is out of date. The code has been on `origin/main` since 2026-10-21 (`f893490`). Whether production runs it, and has applied `patients.0042` and `0043`, still needs an Owner check; this note does not say.
**Update (2026-12-26, 8.D):** a session is now **used when the appointment is Completed**, not when it is assigned; the assignment only **holds** one (shown as Booked). A no-show follows a clinic setting, and every use, return and release is in the history. See §16. Statements below that say otherwise (R6, D1 point 5, §4 balances, §10, and the "still as before" notes in §14 and §15) are marked **Superseded (2026-12-26, 8.D)**. Decision: [ADR-018](../ARCHITECTURE.md#adr-018-a-package-session-is-held-when-an-appointment-is-added-and-used-when-it-is-completed-balances-are-worked-out-from-the-appointments-status-the-no-show-rule-is-copied-onto-the-session-when-the-no-show-happens-status-signals-write-the-history).
**Update (2026-12-27, 8.E):** a package now has a **payment status** (Unpaid, Partially paid, Paid, No charge) and a **package status** (Pending, Active, Completed, Expired, Cancelled), worked out separately. Staff record payments on the package, the Owner can refund and lower what is owed, and a clinic can choose whether a package that is not fully paid may be used (default: any time, as before). See §17.
**Related:** [ADR-001](../ARCHITECTURE.md#adr-001-prepaid-packages-are-patient-level-private-package-sessions) · [ADR-015](../ARCHITECTURE.md#adr-015-clinic-packages-are-copied-onto-the-patients-package-when-it-is-added-the-list-belongs-to-the-main-clinic-and-only-the-owner-and-branch-manager-keep-it) · [CHANGELOG](../CHANGELOG.md) (entries "Chunk 1" to "Chunk 6", and 2026-12-26 "Client concern 8.A")

## 1. Business context

A patient discusses a prepaid package with a practitioner during an onsite visit. The package covers a number of sessions across one or more clinic services and may span several Cases. It is negotiated personally: it is **never** offered or bookable through Online Booking.

Client requirements this satisfies:
1. Package sessions are hidden from Online Booking.
2. Package sessions are tracked on the patient profile, not only on the Case page.
3. Remaining prepaid sessions are applied before a new charge is generated, **by explicit assignment** (see D1).
4. Authorized staff can correct assignments. **Transfers are not built** because their meaning is undecided (Q6).

## 2. Business rules

Decided by the product owner on 2026-10-20.

| # | Rule |
|---|------|
| R1 | A **session** is one appointment of a patient (e.g. an Initial Consultation is 1 session). |
| R2 | A package can cover **different services**. Each service row has a **quantity**; total sessions = sum of quantities (e.g. Physio × 8 + Initial Consultation × 2 = 10). |
| R3 | A package belongs to the **patient**. It can be used across multiple Cases and is not tied to one Case. |
| R4 | The **package price overrides** the individual service prices. |
| R5 | **One package invoice** at the package price is created with the package. Payments use the existing Payment flow. Appointments assigned to the package carry **no service charge** ("Covered by Private Package Session"). Extra items (e.g. products) are billed normally. |
| R6 | A **cancelled** appointment returns its session to the package. A **No-show / DNA** counts as used. **Superseded in part (2026-12-26, 8.D):** a cancelled appointment still returns its session; a No-show / DNA now follows the clinic's rule (it counts as used by default, or gives the session back); see §16. |
| R7 | Managed from a **"Private Package Sessions"** item in the Patient Profile sidebar: a table of the patient's packages with **Add**, **Edit** and **Edit History** (audit log showing *Created by* / *Modified by*). |
| R8 | The Add modal has: title; Clinic Service rows (with "Add more services"; each row can schedule one appointment with date, time, practitioner and an existing or new Case); package price; notes. Appointments scheduled from the modal are an explicit act by the practitioner, consistent with D1. |
| R9 | Clinic Services (model and form) keep their behavior. |
| R10 | ~~Case package options hidden for new Cases; old package Cases kept; no migration.~~ **Superseded by R12 / Q16.** |
| R11 | Remaining sessions are **computed**, never stored as an editable number. |
| R12 | **Case session limits are removed**; session counting lives in Private Package Sessions. Implemented as "stop using, keep the old data as history" (Q16). |

## 3. Decisions

### D1: Manual assignment (decided 2026-10-20)

~~**D1 (original): auto-apply** a matching package to new appointments.~~ **Rejected and superseded.** Current D1, as built:
1. **No automatic assignment.** Creating an appointment never links it, or its Case, to a package and never uses a session. *(Tested for internal booking and Online Booking; recurring booking was not separately tested.)*
2. **Practitioner-controlled.** An authorized user explicitly assigns an appointment to a package. **Superseded (2026-12-28, 8.G, §19):** the authorized users are the Owner, Branch Manager and Front Desk; a Practitioner can no longer assign an appointment to a package.
3. **Existing appointments can be assigned** from the appointment screen, without creating a new one.
4. **Validated before saving:** same patient; package ACTIVE; appointment not cancelled or deleted; not already assigned to any package; the appointment's service is in the package with a session left; **no active invoice on the appointment (Q13)**.
5. **A session is used only on that explicit assignment.** **Superseded (2026-12-26, 8.D):** the explicit assignment now **holds** a session (shown as Booked); the session is **used** when the appointment is Completed (§16). The rest of D1 stands: nothing is assigned automatically, and a session is never held or used without staff choosing the package.
6. **Cases are never associated, detached or changed** by an assignment.

### Other decisions

| # | Decision |
|---|----------|
| D2 | ~~Covered appointments don't count against the Case cap.~~ Superseded by R12 (no Case cap exists). |
| D3 | **Owner, Manager, Staff and Practitioner can create and edit packages and assign appointments.** Mapped to roles `ADMIN`, `ADMIN_ASSISTANT`, `STAFF`, `PRACTITIONER` (there is no separate "Owner" role). Finance and Read-only users cannot write. The check uses this role list, not the `client_cases` permission (Staff has only `view` there). **Superseded (2026-12-26), in two parts:** (1) the role codes are `OWNER`, `BRANCH_MANAGER`, `STAFF` and `PRACTITIONER` (`ADMIN` and `ADMIN_ASSISTANT` were the older names, ADR-004); (2) those four roles now **add** a package from a clinic package and still edit and assign appointments, but making a **custom** (one-off) package, with its own title, services and price, is Owner and Branch Manager only (client concern 8.A, §14). Narrowing the rest of the client's role table is step 8.G. **Superseded (2026-12-28, 8.G, §19):** done. A Practitioner can no longer create, edit or assign; adding and assigning is Owner, Branch Manager and Front Desk; the name and status are Owner and Branch Manager; the price and the session numbers are Owner only. |
| D4 | Online-portal bookings are not auto-linked to a package (follows from D1). *Not explicitly confirmed by the owner.* |
| Q13 | An appointment that already has an invoice can no longer be added to a package. |
| Q15 | Any non-cancelled appointment can be assigned (completed and no-show/DNA included); assignment can be undone, with an audit entry. |
| Q16 | Case session limits: stop using, keep the data; existing package Cases are converted (after a data check and owner review); `{{case.sessions.*}}` letter placeholders render blank. |
| Built-in choice (not owner-stated) | **Unassigning is also blocked once the appointment has an active invoice**, so an invoice that already reflects the package is never silently contradicted. *Awaiting owner confirmation.* |
| Built-in choice (not owner-stated) | **Visibility follows the patient:** a package is visible exactly when its patient is, using the same rule as the patient list (admin: whole clinic group; manager: managed branches; others: assigned branches, else their own branch). Verified by a test that compares against the real `/api/patients/` list. |
| Built-in choice (not owner-stated) | A package with price 0 gets no invoice. A price change is applied to the invoice only while it has no payments; otherwise it is rejected. |

## 4. Data model (as built)

Migrations `patients/0042_private_package_sessions.py` and `0043_private_package_source_case.py`. Additive; no existing table changed.

- `PrivatePackageSession`: `patient` (PROTECT), `clinic` (branch), `title`, `price` (≥ 0), `notes`, `status` (ACTIVE / COMPLETED / CANCELLED), `invoice` (SET_NULL), `source_case` (SET_NULL; set only for packages converted from a legacy Case), `created_by`, `modified_by`, timestamps.
- `PrivatePackageSessionItem`: `package`, `service` (PROTECT), `quantity` (≥ 1); unique per `(package, service)`.
- `PrivatePackageSessionUsage`: `item` (PROTECT), `appointment` **one-to-one, SET_NULL**, `created_by`. Created only by an explicit assignment (or by the one-time conversion).
- `PrivatePackageSessionAuditLog`: `package`, `user`, `action` (CREATED, UPDATED, STATUS_CHANGED, APPOINTMENT_ASSIGNED, APPOINTMENT_UNASSIGNED), `appointment`, `changes` JSON, `reason`.
- **Added 2026-12-26 (`patients/0045_package_templates.py`, additive):** `PackageTemplate` (the clinic package: `clinic` = the main clinic, `name`, `description`, `price` ≥ 0, `validity_days` 1 to 3650 or empty, `is_active`, `created_by`, `modified_by`, timestamps; name unique per clinic ignoring capitals) and `PackageTemplateItem` (`template`, `service` PROTECT, `quantity` ≥ 1, `position`; unique per `(template, service)`); and two nullable columns on `PrivatePackageSession`: `source_template` (SET_NULL, only a pointer) and `expires_on` (the last day a session can be used).
- **Balances are computed**: a session counts as used while its appointment exists, is not soft-deleted and is not CANCELLED. Cancelling or deleting returns the session; NO_SHOW / DNA stays used. **Superseded in part (2026-12-26, 8.D):** a session now has three computed states, Booked, Completed and Released (§16). The API's `used` and `remaining` keep their meaning (held = completed + booked; remaining = quantity − held), so a booked session still reduces "remaining". A no-show stays used only while the clinic's rule counts it.
- **Concurrency:** package edits and assignments lock the package row (`select_for_update`); the one-to-one on the appointment is a second guard. A patient or service that belongs to a package cannot be hard-deleted.
- Patient merge moves packages to the primary patient (`merge_service.py`) and the merge preview reports them.

## 5. API (as built)

| Endpoint | Purpose |
|----------|---------|
| `GET /api/private-packages/?patient=&status=` | List with total / used / remaining (annotated; query count does not grow with the number of packages) |
| `POST /api/private-packages/` | Create package + items + audit entry + package invoice (price > 0). **Since 2026-12-26 either** `{patient, template, notes?}` (made from a clinic package; the four package roles) **or** `{patient, title, price, notes?, items}` (custom; Owner and Branch Manager only, otherwise HTTP 403). Sending a title, price or items together with `template` is HTTP 400. |
| `GET /api/package-templates/?is_active=` · `POST` · `GET`, `PATCH /api/package-templates/{id}/` | The clinic's packages (added 2026-12-26). Anyone signed in reads; Owner and Branch Manager write. No `PUT`, no `DELETE`. |
| `GET /api/private-packages/{id}/` | Detail |
| `PATCH /api/private-packages/{id}/` | Edit title, price, notes, status, and `items` (full replacement list). **Superseded (2026-12-28, 8.G, §19):** rights are checked per field (notes: Owner, Branch Manager, Front Desk; name and status: Owner, Branch Manager; price: Owner) and `items` is no longer changed here (the Owner uses Adjust sessions) |
| `POST .../{id}/adjust-sessions/` `{items, reason}` | **New 2026-12-28 (8.G).** Owner only. The Owner changes the session numbers of a package already given; the reason is required; one `SESSIONS_ADJUSTED` history entry (§19) |
| `GET /api/private-packages/{id}/history/` | Audit log. **Since 2026-12-26 (8.B)** the `APPOINTMENT_ASSIGNED` and `APPOINTMENT_UNASSIGNED` entries also carry the appointment's date and time and its clinical case as they were at that moment (§15). |
| `GET /api/private-packages/{id}/used-sessions/` | **New 2026-12-26 (8.B).** The sessions in use, one row each: appointment, service, status, practitioner and clinical case (§15). Read-only; same access as reading the package. |
| `POST .../{id}/assign-appointment/` `{appointment, reason?}` | Explicit assignment |
| `POST .../{id}/unassign-appointment/` `{appointment, reason?}` | Undo an assignment |

No `PUT` and no `DELETE` (packages are cancelled, not deleted). Writes need one of the D3 roles (**Superseded 2026-12-28, 8.G, §19:** the roles are those named in §19; a Practitioner no longer writes); reads need the `patients` view permission and visibility of the patient. Edit rules: a quantity cannot go below the sessions in use; a service with sessions in use cannot be removed. Appointment payloads also expose `private_package_id` and `private_package_title`.

## 6. Billing (as built)

- Package invoice: one draft invoice at the package price with one line "Package: {title}", created through the existing `Invoice` / `InvoiceItem` code and versioning.
- **Covered appointments:** when an appointment is assigned to a package, `create_from_appointment` and the generic `POST /invoices/` create its service line at **₱0** with the suffix " (Covered by Private Package Session)", whatever price the client sent. Extra lines are kept and charged; a covered line is added if none matches the service. A covered line cannot be edited to a price above 0 through `/invoice-items/{id}/`. The invoice screen prefills the line and locks its price.
- **Bulk invoicing skips package-covered appointments** (it would otherwise bill the practitioner's consultation fee for them).
- A failed invoice creation leaves the assignment and balance untouched (tested).
- **[Added 2026-12-27, 8.E]** Payments, refunds and "lower what is owed" can now be done from the package itself, through the same invoice and `Payment` code; see §17.
- The unpaid package invoice appears in the patient's "previous outstanding balances" list like any unpaid invoice with no Case (accepted default).
- Legacy: an appointment that already consumed a Case session before the retirement (an unrestored USED log) is still billed ₱0 "(Covered by Pre-Approved Session)" so promises made earlier are honored. Nothing creates such logs any more.

## 7. Case session limits retired (R12 / Q16, as built)

**Removed or neutralized:**
- Booking is no longer blocked by a Case allowance; creating, cancelling, deleting or moving an appointment, confirming a portal booking and saving a clinical note no longer consume or restore Case sessions (saving a note still marks the appointment COMPLETED).
- The four Case endpoints `add_sessions`, `remove_sessions`, `remove_limit`, `reset_allocation` are gone. `approved_sessions`, `is_unlimited`, `session_source`, `package_cost`, `package_invoice`, `amount_paid` are **read-only** in the Case API; new Cases are `MANUAL` with no limit. `PatientCaseSerializer` and `AppointmentSerializer` keep the old limit field names but return neutral values (`None` / `''` / `ACTIVE` / `False`); `session_limit_source` is kept for the legacy package billing screen.
- `case_service.py` is deleted. Letter placeholders `{{case.sessions.*}}` render blank and are removed from the editor menu.
- Frontend: session fields removed from the Case form and the inline Case form in the booking modal; session tracking card, session history and the booking-limit modal/hook removed; progress bars and "Sessions Remaining" badges removed from the Cases page, Calendar, Case selector and workspace; recurring-appointment limit warning removed; 9 dead files deleted (the session modals, tab, page and hook, plus the recurring warning modal).

**Kept as history:** the Case columns (`approved_sessions`, `completed_sessions`, …), `SessionConsumptionLog` and `PatientCaseSessionLog`, `SessionEngine` (still used for `session_limit_source`), `Service.is_package` / `session_allocation` (creating or converting package services is still rejected), and the read-only "Package Billing" card and master-invoice flow for legacy package Cases that have **not** been converted. Dropping any of these is a separate, later step.

## 8. Conversion of old package Cases (Q16b)

`python manage.py convert_package_cases` (**dry run by default**; `--apply` writes; options `--clinic-id`, `--case-id`, `--user-email`, `--include-counter-mismatch`). Per Case with `session_source='PACKAGE'`:
- Converts when the numbers are consistent. The used sessions come from the consumption log (USED minus restores, excluding cancelled and deleted appointments); services come from the appointments that used sessions; **unused sessions are assigned to the most-used service** because the old package never recorded which services it covered (the dry run prints this as a note for review).
- Creates the package (price = `package_cost`, else the invoice total), items, usages for the appointments that used sessions, an audit entry, and links the existing package invoice. **Never changes the Case, its appointments, its logs or any invoice.** Idempotent via `source_case`.
- **Skipped with a stated reason:** unlimited or no allowance, archived, no appointment used a session yet (services cannot be determined), more used than allowed, counter disagrees with the log (unless `--include-counter-mismatch`), already converted.
- No invoice is created for a Case that has none (the dry run warns).
- **Not run on any real data.** It was exercised only by automated tests and once on a scratch database.

## 9. UI (as built)

- **Patient Profile → "Private Package Sessions"** (after Invoices): table with services (used/quantity each), sessions remaining with a progress bar, price and payment state, status, created-by / modified-by, and **Edit** / **Edit History**. Add/Edit buttons are hidden for roles that cannot write.
- **Add modal since 2026-12-26:** it starts with a **Clinic package** drop-down; choosing one shows its price, sessions and validity, and the services as fixed lines (no title or price box, no way to change them). The Owner and Branch Manager also get a **From a clinic package / Custom package** switch; Custom shows the original form. The Edit modal is unchanged except for a line saying which clinic package the package was made from and when it is valid until. The page shows **Valid until** (or **Expired**) under the package name.
- **Add / Edit modal** per R8. Add creates the package, then books each scheduled appointment through the **existing appointment API** (availability and conflict checks unchanged) and assigns it; if one fails the package is kept and the error names the service (not atomic across the calls).
- **Appointment screen:** a "Private Package Session" card: assign (dropdown of the patient's active packages with a session left for that service, nothing preselected) or "Remove from package"; locked with an explanation once an invoice exists. **Updated (2026-12-26, 8.B):** the dropdown also leaves out expired packages (the server already refused them), lists the oldest purchase first, and each option reads `<name> · <invoice number> · bought <date> · valid until <date> — N sessions left for <service>`, so two purchases of the same package can be told apart; when none qualifies the card says why (§15).
- **Invoice screen:** covered line prefilled at ₱0 with the price locked.
- **Patient merge dialog** shows the number of packages that will move.

## 10. Lifecycle summary

| Event | Effect |
|-------|--------|
| Package created | Package + items + audit + package invoice; optional appointments booked and assigned by the modal. From a clinic package (2026-12-26): the clinic package is copied, and the package also gets `expires_on` when the clinic package has a validity period. |
| Appointment booked (any way) | **No package link, no session used.** |
| Appointment explicitly assigned | Validated; session used; audit entry. **Superseded (2026-12-26, 8.D):** the session is **held** (Booked), not used; the audit entry is unchanged (§16). |
| Appointment marked Completed (added 2026-12-26, 8.D) | The held session becomes **used**; **Session Used** in the history. Marking it Completed again changes nothing. |
| Completion reversed (added 2026-12-26, 8.D) | Any move away from Completed returns the session to Booked or frees it; **Session Restored** in the history. On the screens: **Remove from package**. |
| Assignment removed | Session returns; audit entry (blocked once an invoice exists). **Added (2026-12-26, 8.D):** removing one that had used a session also writes **Session Restored**. |
| Appointment cancelled / deleted | Session returns automatically. **Added (2026-12-26, 8.D):** the history writes **Session Restored** (it had been used) or **Session Released** (it was only held). |
| No-show / DNA | Stays used. **Superseded (2026-12-26, 8.D):** follows the clinic's rule: counts as used (default) or gives the session back; the history says which (§16). |
| Reschedule | No effect on the link. |
| Invoice for a covered appointment | Service line ₱0 by the server; extras billed. |
| Package edited | Audit entry with who and what; quantity floor enforced. |

## 11. Open decisions, limitations and unverified items

**Open decisions**
- **Q6, "transfer sessions":** undecided. Nothing transfer-related is built (no move between packages, no cross-patient move).
- **Q10, use before fully paid:** not enforced; assignment does not check payment. **[Superseded (2026-12-27, 8.E): a clinic can now choose "Any time" (the default, so nothing changes until a clinic chooses otherwise), "After a first payment" or "Only when fully paid"; see §17]**
- **D4** and the two "built-in choices" above need owner confirmation.

**Must be done before this works in an environment**
- Run `manage.py migrate` (applies `patients.0042` and `0043`). Until then, appointment screens that include the new package fields will error on a database without the tables.
- Run `convert_package_cases` as a dry run on production data, review the list, then `--apply`. Until converted, legacy package Cases keep their old billing screen but no longer track sessions.

**Known limitations**
- Existing package Cases that cannot be converted (unlimited, no usage yet, mismatched counters) are left as history and need manual follow-up.
- Pre-existing, unchanged: `PATCH /api/appointments/{id}/edit/` accepts `patient_case` without checking it belongs to the patient; `AppointmentViewSet` has no per-feature permission; `POST /api/invoices/` crashes when `inline_items` is sent; one `apps.clinical_templates` test (`test_print_note_displays_creator`) fails on a clean checkout of `HEAD`.
- Invoice edit screens can still add priced lines; only the covered line itself is protected. A staff member can rename a covered line; the server then treats it as an extra and adds a ₱0 covered line.
- Test runner: several apps cannot be run in one `manage.py test` command (duplicate `tests` modules); run one app at a time.

**Not verified:** production data and volumes; mobile and non-Chromium browsers; the inline "new Case" form inside the full booking modal (type-checked, not opened in a browser); load behavior.

## 12. Behavior before this work (historical, superseded)

Kept for context. Source: code inspection on 2026-10-20 before any change.
- Packages were a mode of `PatientCase` (`session_source='PACKAGE'`, stored `completed_sessions` counter, `package_cost`, `package_invoice`), set automatically by the frontend when a Case had 2+ approved sessions or was unlimited.
- Sessions were used when an appointment was booked (and re-checked on note save), restored on cancel/delete, and booking was blocked when a Case was exhausted. Case session actions had no role check and a plain PATCH bypassed the logs.
- Covered-session pricing happened on the server only when no line items were sent; the invoice screen priced lines in the browser. Package Cases used a "master invoice" per Case with the first session's service price rather than the package price.
- The public booking submit endpoint accepted any active service, and the public practitioner payload listed hidden services (fixed in Chunk 1).
- There was no patient-level view of package balances.

## 13. Delivery status

| Step | Status |
|------|--------|
| 0 Documentation | Done |
| 1 Online Booking hardening | Done (9 tests) |
| 2 Data model + migration | Done (15 tests); migrations applied to a scratch database only, forward and reverse |
| 3 Service layer + API | Done (68 tests incl. branch scoping) |
| 4 Patient Profile UI | Done; browser-verified on a scratch stack |
| 5 Appointment assignment + billing | Done (16 tests); browser-verified |
| 6b Conversion command | Done (13 tests); **not run on real data** |
| 6 Case session limits retired | Done (13 tests); browser-verified (Cases page and form, appointment screen, Diary) |
| 7 Transfers / overrides | **Blocked on Q6** |
| 8 Regression + docs | Done 2026-10-20 |

## 14. Clinic packages (client concern 8.A, 2026-12-26)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. Behavior: [FEATURES.md](../FEATURES.md#clinic-packages-client-concern-8a-2026-12-26). Decision: [ADR-015](../ARCHITECTURE.md#adr-015-clinic-packages-are-copied-onto-the-patients-package-when-it-is-added-the-list-belongs-to-the-main-clinic-and-only-the-owner-and-branch-manager-keep-it). Notes and decisions to confirm: [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) item 8.A.

**What it adds on top of §1 to §13:** the clinic defines its standard packages once (Manage → Clinical → Clinic Packages): a name, the services it includes with sessions for each, one price that does not have to match the service prices, an optional validity in days, and an on/off switch. Staff add one to a patient from the patient's Private Package Sessions page, and the patient's package is a **copy**: editing or turning off the clinic package later never changes a package already given. The list is staff-only and never reaches online booking.

**Rules that apply to a package made from a clinic package:**
- Name, price and services cannot be changed while adding; they are the clinic package's. After it is added, the package is an ordinary one: it can be edited as in §5 by the same four roles (narrowing this is step 8.G).
- Validity: `expires_on` = the day it was added + the clinic package's days. An appointment dated after `expires_on` cannot be assigned to the package ("This package expired on <date>, before the appointment on <date>."). Sessions already assigned stay assigned. The package shows **Expired** after that day; `status` is not changed by the date.
- A clinic package that includes a service turned off later is flagged **Needs attention** and cannot be added to a patient until an Owner or Branch Manager edits it.
- A clinic package that is turned off cannot be added (HTTP 400 "is not active").
- **Who can use the Manage screen:** the server accepts Owner and Branch Manager by role (it does not read permission groups for these writes). The screen also follows the user's Manage permission, as every Manage page does: a Branch Manager has **View** on Manage → Clinical by default, so the screen is read-only for them (the buttons cannot be clicked, with the usual "View Only" notice) until the Owner gives them **Edit** on Manage → Clinical. The Owner always can. Clinic Services behaves the same. Checked in a browser on 2026-12-26.

**Still as in §2 to §11 (not changed by 8.A):** a session is used when an appointment is assigned (the owner decided it should become "when Completed": step 8.D, not built) **[Superseded (2026-12-26, 8.D): built, §16]**; no-show and DNA stay used (a clinic setting is step 8.E) **[Superseded (2026-12-26, 8.D): the clinic's no-show setting was built in 8.D, §16]**; payment is not checked before use (Q10; step 8.F **[corrected 2026-12-26: the optional restriction is step 8.E]**); no per-package dashboard beyond the page (8.F); no Owner-only manual adjustment or refund (8.G).


## 15. Assigning packages to the patient (client concern 8.B, 2026-12-26)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. **No migration.** Behavior: [FEATURES.md](../FEATURES.md#package-assignment-to-the-patient-client-concern-8b-2026-12-26). Decision: [ADR-016](../ARCHITECTURE.md#adr-016-the-clinical-case-of-a-used-package-session-is-read-from-the-appointment-not-stored-on-the-package-the-history-keeps-a-copy-of-the-case-as-it-was). Notes and decisions to confirm: [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) item 8.B.

**What the client asked, and what the code already did.** Five of the six points held before 8.B, and 8.B now proves them with tests:
1. *Assign to the patient, not a case:* a package has `patient` and no case; a session has the appointment and the service line.
2. *The same package more than once:* each purchase is its own package with its own sessions and its own package invoice (own number); a payment on one never changes another.
3. *Carry-over between cases:* the remaining sessions can be used for any appointment of the patient, in any case or none.
4. *Closing a case leaves the package:* nothing links the case's status, discharge or archive to a package; the package's status, balance and history stay as they were.
5. *Only the included services:* an appointment for another service is refused (HTTP 400) and nothing changes; a package with several services keeps a balance for each.
The sixth point (*record which appointment and case each session relates to*) was **not** met: nothing listed them. That is the main change.

**What 8.B adds:**
- `GET /api/private-packages/{id}/used-sessions/`: one row per counted session (same rule as the balances: an appointment that is present, not deleted and not Cancelled; a No-show or DNA stays listed with its status **[Superseded in part (2026-12-26, 8.D): a no-show the clinic gives back is no longer listed, and each row now has `session_state` and `is_overdue`, §16]**), with the appointment's id, date, start time and status, the service, the practitioner, who added it and when, and the case `{id, title, status, is_archived}` or `null`. Ordered by appointment date and time. The case is read from the appointment, so it is always the one the appointment shows now. The rows always add up to the package's "used" number; the number of database queries does not depend on the number of rows.
- The audit entries for adding and removing an appointment now keep a snapshot of the appointment's date, time and case. The history reads, for example, "Appointment #142 on December 28, 2026, 9:00 AM assigned (Physio Session, session 1 of 6). Clinical case: Right shoulder rehabilitation." (or "No clinical case."). Older entries keep their old wording.
- **View sessions** on each row of the patient's package page opens a window (Superseded 2026-12-27, client concern 8.F: the window is now the **Sessions** tab of the package dashboard, section 18): sessions used and left, what is left per service, how many sessions went to each clinical case (a discharged or archived case is marked Closed), and a table of appointment (date, 12-hour time, number), service, status, practitioner and case (with a Discharged or Archived tag). It says the package belongs to the patient and the remaining sessions can go to any case.
- The appointment's package list (Private Package Session card) leaves out expired packages, lists the oldest purchase first and tells purchases apart (see §9); the empty card says why nothing can be used.
- The Add Private Package Session dialog no longer fills a new Case's title with the package name. The title is blank, with the placeholder "e.g. Right shoulder rehabilitation", and the dialog says "The package stays with the patient, whichever Case the appointment is in."

**Rules that apply:**
- The used-sessions list has the same access as the package: the patients view permission, the patient's clinic group and branch visibility (another clinic's or another branch's package is a 404), read-only (a write method is refused with 403, 404 or 405), and a signed-out request gets 401. Every role that can read a package can read it, practitioners included (narrowing this is 8.G).
- The case shown for a session follows the appointment: if staff move the appointment to another case, the row moves with it, and the history keeps the earlier case.
- Payment history is not on the package: each purchase's payments are on its own invoice (client → Invoices).

**Still as before (not changed by 8.B):** a session is used when an appointment is **assigned**, not when it is Completed (8.D), so the window can list scheduled appointments and shows each one's status **[Superseded (2026-12-26, 8.D): a session is held when assigned and used when Completed; the window still lists the scheduled appointments, now with a Booked badge, §16]**; no-show and DNA stay used **[Superseded (2026-12-26, 8.D): they follow the clinic's rule, §16]**; payment is not checked before use **[Superseded (2026-12-27, 8.E): the clinic's payment rule, §17]**; no dashboard beyond the page and this window (8.F); the role table (8.G).

## 16. Automatic session tracking (client concern 8.D, 2026-12-26)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. Migration `patients.0047_package_session_tracking` (additive). Behavior: [FEATURES.md](../FEATURES.md#automatic-session-tracking-client-concern-8d-2026-12-26). Decision: [ADR-018](../ARCHITECTURE.md#adr-018-a-package-session-is-held-when-an-appointment-is-added-and-used-when-it-is-completed-balances-are-worked-out-from-the-appointments-status-the-no-show-rule-is-copied-onto-the-session-when-the-no-show-happens-status-signals-write-the-history). Notes and decisions to confirm: [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) item 8.D.

**What it changes:** until 8.D, adding an appointment to a package used a session at once (§2 to §11). Now the session is **held** when the appointment is added and **used** when the appointment is Completed. A no-show follows a clinic setting. Every use, return and release is written to the package's history. The client's eight points and the initial assessment safeguard are mapped in the concerns note.

**The three states.** Worked out from the appointment every time, never stored, so a status can be changed and changed back without a counter drifting:

| State | When | Effect on the balance |
|---|---|---|
| **Booked** | The appointment is added to the package and is not yet Completed, cancelled or deleted (a future or overdue visit) | Held: it reduces "remaining", and one session can never go to two appointments |
| **Completed** | The appointment is COMPLETED, or it is NO_SHOW / DNA and the clinic's rule counted it | Held and used |
| **Released** | The appointment is cancelled or deleted, or it is NO_SHOW / DNA and the clinic gives the session back | Nothing held; the session is free |

Held = Completed + Booked. In the API, `used` and `used_sessions` mean held and `remaining` and `remaining_sessions` mean quantity minus held, so older screens stay correct; `completed` and `booked` (per service) and `completed_sessions` and `booked_sessions` (per package) are new.

**Data.**
- `PrivatePackageSessionUsage.no_show_counted` (boolean, default true): the clinic's rule at the moment the appointment became NO_SHOW or DNA. A no-show that becomes DNA keeps the first value; leaving a no-show resets it to true. Rows made before 8.D read true, so every earlier no-show keeps counting as used.
- `ClinicPackageSettings` (table `clinic_package_settings`): one row per main clinic; `no_show_policy` is `COUNTS` (default) or `RETURNS`; `modified_by` and timestamps. Created on first read.
- Three audit actions: `SESSION_USED`, `SESSION_RESTORED`, `SESSION_RELEASED`. Each line keeps the appointment's date and time, its status before and after, its case as it was, the clinic's no-show rule, a reason in plain words and the user.

**How it runs.** `apps/patients/signals.py`, connected in `PatientsConfig.ready()`, calls `apps/patients/services/package_session_rules.py`:
- Before an appointment is saved, the old status and deleted flag are read (one indexed lookup; skipped for a new row and for a save whose `update_fields` leave out both). If the save would bring a released appointment back while the service has no free session in that package, it is refused with HTTP 400 and a plain message, so the balance cannot go below zero. Marking an appointment Completed is never refused.
- After the save, a change of state writes the history line, and the appointment's package link is set to the fresh record so the answer to that same save already carries the new state.
- Before an appointment is deleted for good, the line is written first (without an appointment link, because the link goes with the appointment).
- A failure while writing a history line is logged and never blocks the appointment's own save.
- The history's user is whoever made the change: the canceller for a cancel; the editor for a full save or a save that names the editor; nobody when no one is recorded (a patient's own link), rather than blaming the last person who edited the appointment.

**How an appointment becomes Completed.** No screen has a Complete button. The app completes an appointment when a clinical note is saved for it (`clinical_templates/signals.py`; any save of a note counts, a draft included). The server's confirm, check-in, start and complete actions and any status change run the same package rules. A completion is reversed on the screens with **Remove from package** on the appointment's card; the server also restores the session when the status moves away from Completed by any other route. There is no "Undo Completed" control.

**Rules that apply:**
- Nothing is applied automatically, even when only one package qualifies. A session is used only when the service is in the package, the package was active and valid on the appointment's date when it was added, the service had a session left, staff chose that package for the appointment, and the appointment is Completed. An initial assessment that is not in the package never touches it.
- Booking, confirming, checking in, starting and rescheduling use nothing. Cancelling returns the held session.
- Completing twice, or saving a Completed appointment again, uses one session and writes one line.
- Whether a package is "active and valid" is judged on the appointment's date when it is added, not on the day the appointment is marked Completed.

**API:** `GET` and `PATCH /api/package-settings/` (`no_show_policy`; anyone signed in with a clinic reads, an Owner or Branch Manager changes). Used-session rows: `session_state` (`COMPLETED`, `NO_SHOW`, `BOOKED`) and `is_overdue` (the date has passed and the appointment is neither Completed nor Cancelled; the session stays held). Appointment: `private_package_session_state` (`BOOKED`, `COMPLETED`, `NO_SHOW_USED`, `NO_SHOW_RETURNED`, `CANCELLED` or null). The assign and unassign endpoints are unchanged.

**UI:** the package list and the sessions window show Purchased, Completed, Booked and Remaining with a badge on each row; the appointment's card says which state the session is in; Manage → Clinical → Clinic Packages has a **Session rules** card; Edit History describes the three new actions. A read-only command, `python manage.py report_package_sessions`, counts packages, sessions held, completed, booked, overdue and given back, and changes nothing.

**Still as before (not changed by 8.D):** payment is not checked before a session is used (Q10; the optional restriction is 8.E) **[Superseded (2026-12-27): built in 8.E, §17]**; no package dashboard beyond the page and the window (8.F); a manual adjustment is still a package edit logged as Package Updated, and the Owner-only adjustment with a reason, the refund and the client's role table are 8.G.

## 17. Billing and payment (client concern 8.E, 2026-12-27)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. Migration `patients.0048_package_payment_policy` (additive). Behavior: [FEATURES.md](../FEATURES.md#billing-and-payment-client-concern-8e-2026-12-27). Decision: [ADR-021](../ARCHITECTURE.md#adr-021-a-packages-payment-status-and-package-status-are-worked-out-from-its-invoice-and-never-stored-money-goes-through-the-one-existing-payment-system-the-clinics-payment-rule-is-checked-only-when-an-appointment-is-added-to-a-package-refunds-and-lower-what-is-owed-are-owner-only-credit-lines). Notes and decisions to confirm: [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) item 8.E.

**What it changes:** until 8.E a package had one stored status and its money lived only on the invoice screen: there was no payment status, no way to take a payment from the package, no refund, and nothing could hold a package back until it was paid (Q10). Now a package has a **payment status** and a **package status** that are worked out separately; staff record payments on the package; the Owner can refund and lower what is owed; and a clinic can choose whether an unpaid package may be used.

**The two statuses.** Both are worked out each time from the package and its invoice, never stored, so they cannot disagree with Clients → Invoices. (`services/package_payment_rules.py`, pure functions.)

| Payment status | When |
|---|---|
| **Unpaid** | Something is owed and nothing has been paid. A priced package with no invoice is Unpaid. |
| **Partially paid** | Something has been paid and something is still owed. |
| **Paid** | Nothing is owed (a cancelled invoice that took money also reads Paid). |
| **No charge** | The package has no price, or its invoice was voided or cancelled with nothing paid. |

| Package status | When (first match wins) |
|---|---|
| **Cancelled** | Staff cancelled it. |
| **Completed** | Every session is used (completed >= purchased), or it was marked Completed. |
| **Expired** | Its last day has passed. No new appointment can be added. |
| **Pending** | The clinic's rule holds it back for payment (below). |
| **Active** | Otherwise. |

Only Active, Completed and Cancelled are stored (`PrivatePackageSession.status`); Expired, Pending and an automatic Completed are computed.

**The package invoice.** Unchanged from §6: one invoice at the package price with one line "Package: {title}". A priced package whose invoice is missing gets a new one with its first payment (`_create_package_invoice`); nothing else makes an invoice. A free package has none and reads No charge.

**The money actions** (`services/package_payment_service.py`; each takes the package row lock and then the invoice row lock in one transaction, writes an invoice version snapshot and a package history line, and returns the package's refreshed money):

| Action | Who | Payment row | Invoice | History action |
|---|---|---|---|---|
| Record a payment | Owner, Branch Manager, Staff, Finance (`invoices` edit) | A positive `Payment`, never more than the balance due | totals recalculated by the existing code | `PAYMENT_RECORDED` |
| Refund | Owner only, reason required | A negative `Payment` ("Refund: <reason>"), never more than what was paid | by default a line of minus the amount ("Refund: <reason>"); voided (CANCELLED) when the total reaches zero. Unticked, the price stays | `REFUND_ISSUED` |
| Lower what is owed | Owner only, reason required | none | a line of minus the amount ("Adjustment: <reason>"), never more than what is still owed | `BALANCE_ADJUSTED` |

Refusals (HTTP 400 with the message on the field): an amount that is not more than zero; a payment date in the future; a payment on a package with no charge, on a cancelled invoice, or that is already paid; a payment or adjustment above what is owed; a refund above what was paid (or, when lowering the price, above the invoice total); a missing reason. The reasons are at most 500 characters. A payment note is kept in the history apart from a reason.

**The clinic's rule.** `ClinicPackageSettings.payment_policy` (one row per main clinic, with `no_show_policy`): `ANY` (default), `PARTIAL`, `FULL`, read without creating the row (`payment_policy_for`). It is checked in `package_service.assign_appointment`, after the structural checks, and nowhere else: `PARTIAL` holds back an Unpaid package; `FULL` holds back an Unpaid or Partially paid one; No charge is never held back. The refusal uses the same two sentences the screens show ("This package must be fully paid before it can be used. Record the payment, then add the appointment again." and "This package needs a first payment before it can be used. ..."). It never blocks booking, completing or saving a note.

**The ordinary payments API.** `PaymentViewSet` (`apps/billing/views.py`) gets a guard, `_guard_package_payment`: a refund row (negative amount) cannot be edited or deleted through it by anyone, and a payment on a package invoice can be edited or deleted by the Owner only. It still lets any signed-in user create a payment (SEC-41). **Superseded (2026-12-28, 8.G, §19):** `_guard_package_payment` is replaced by `_guard_refund_row` (a refund row can never be edited or deleted) and `PackageInvoiceGuard` (every change to a package's invoice, line or payment is refused in the general API for everyone, the Owner included; package invoices are hidden from a person who may not see the money). SEC-41 stays open for ordinary invoices only.

**API:** `GET` and `POST /api/private-packages/{id}/payments/` (reading needs `invoices` view; recording needs `invoices` edit. Superseded 2026-12-27, client concern 8.F: reading needs `invoices` edit too, section 18), `POST .../refund/` and `POST .../adjust-balance/` (Owner only). Each returns `{package, summary, payments, adjustments}`. `GET` and `PATCH /api/package-settings/` also carry `payment_policy`. Package rows gain `package_status`, `payment_status`, `outstanding_amount`, `refunded_amount` and `payment_block_reason`.

**UI:** the package list has the filter chips, a Price / Payment column (price, payment badge, paid and due, refunded, invoice number, **Record payment**, **Payments**) and a Package status column (with a short "Waiting for payment" note on a Pending package; the full reason is on hover and in the Payments window). The **Payments** window shows both statuses, the figures, the history and the price lines, and has the three forms. The appointment's card lists packages that are waiting for payment and why. Manage → Clinical → Clinic Packages → Session rules has the rule. Edit History describes the three new actions. User manual chapter 17, section 17.7.

**Not changed by 8.E:** the package dashboard (8.F; Superseded 2026-12-27: built, section 18); the role table, hiding prices and payments from Practitioners, and dedicated session adjustments (8.G; **Superseded 2026-12-28:** built, §19); percentage discounts, instalments and expiry notices (Phase 2). Cancelling a package does not cancel its invoice. A payment can be recorded on a cancelled package.


## 18. The package dashboard and package money hidden from clinicians (client concern 8.F, 2026-12-27)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. No migration. Behavior: [FEATURES.md](../FEATURES.md#patient-package-dashboard-client-concern-8f-2026-12-27). Decision: [ADR-023](../ARCHITECTURE.md). Not covered: the client's role table in full, manual session adjustments and the audit view (8.G). **Superseded (2026-12-28, 8.G, §19):** all three are built.

**What it changes:** until 8.F the package list had one row per package with two detail buttons, **View sessions** and **Edit History**, and a Practitioner was sent every price, invoice figure, payment and refund. Now one **dashboard** window per package shows the seven things the client listed, and the server leaves the money out of what a person who may not record payments receives.

**The client's seven points and where each is shown:**

| # | Point | In the dashboard |
|---|---|---|
| 1 | Package name and purchase date | header: title, patient, "Purchased …" |
| 2 | Included services and session allocations | **Services in this package**: Allocated per service |
| 3 | Completed and remaining sessions per service | the same table: Completed, Booked, Remaining per service; four tiles for the whole package |
| 4 | Package status and expiry | status badge; "Valid until …", "Expired …" or "No expiry date"; a hint for Pending and Expired |
| 5 | Payment status and outstanding balance | **Payment**: status badge, Price, Paid, Still owed, Refunded (money users only) |
| 6 | Appointments associated with package usage | **Sessions** tab: by clinical case, then one entry per appointment (date and time, service, Booked / Completed / No-show used, practitioner, case) |
| 7 | Session deductions, reversals and adjustment history | **Edit History** tab: chips All, Sessions, Payments, Changes, with counts; entries in words, newest first |

**Who sees the money.** `services/package_access.py`: `can_see_package_money(user)` is `user.has_feature_permission('invoices', 'edit')`, the permission to record a payment. The package serializer drops `price`, `invoice`, `invoice_number`, `invoice_status`, `invoice_total`, `invoice_amount_paid`, `invoice_balance_due`, `payment_status`, `outstanding_amount` and `refunded_amount` unless the view's context says `show_package_money` (closed by default), and adds `money_visible`. `package_status` and `payment_block_reason` go to everyone. The history is scrubbed with `without_money`. Reading `GET .../payments/` needs `invoices` edit. A different `price` in a package edit by such a person answers 403; the same price is dropped quietly.

| Person | Money | Dashboard |
|---|---|---|
| Owner, Branch Manager, Front Desk, Finance (default) | all of it | the full window; Record payment and Payments and refunds for those who may |
| Practitioner, read-only (default) | none | services, balances, status, expiry, appointments and session history; a note in place of the Payment section; no Payments chip |

**Frontend:** `PrivatePackageDashboard.tsx` (window), `PackageSessionsSection.tsx` and `PackageHistorySection.tsx` (the two tabs), helpers in `privatePackageDashboard.ts`. The window takes the live row from the list and re-reads its two lists when the row changes (`activityStamp`). Below 640 pixels the services and the appointments are cards. The old `PrivatePackageSessionsModal.tsx` and `PrivatePackageHistoryModal.tsx` were deleted.

**Not changed by 8.F:** who may add, edit and assign a package (Practitioner still may); the clinic-packages list still carries its price to anyone signed in; the general invoices and payments API (SEC-42, SEC-41); manual session adjustments and the audit view (8.G). **Superseded (2026-12-28, 8.G, §19):** all of these are done, except SEC-41 for ordinary invoices.

## 19. Package roles, Adjust sessions and the package invoice lock (client concern 8.G, 2026-12-28)

**Status:** Implemented in the working tree, tested locally, not committed or deployed. One state-only migration (`patients.0049`, no SQL). Behavior: [FEATURES.md](../FEATURES.md#package-roles-and-audit-client-concern-8g-2026-12-28). Decision: [ADR-024](../ARCHITECTURE.md). Notes and the client's 14 testing requirements: [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) item 8.G. Training script: [private-package-video-guide.md](private-package-video-guide.md).

**What it changes:** until 8.G the Owner, Branch Manager, Front Desk and Practitioner could all add a package, add or remove its appointments and edit it, including its price and its session numbers; a package's invoice and payments could be read and changed by anyone signed in through the general Invoices screens (SEC-42, SEC-41); and the clinic packages list sent every price to everyone. 8.G applies the client's role table on the server, field by field, adds the Owner's **Adjust sessions** and locks a package's invoice to the package screens.

**Who may do what** (`services/package_access.py`; the Owner's answers of 2026-12-28 fill the gaps in the client's table):

| Action | Owner | Branch Manager | Front Desk | Practitioner | Finance | Read-only |
|---|---|---|---|---|---|---|
| Keep clinic packages | Yes | Yes (needs Manage → Clinical at Edit) | No | No | No | No |
| Add a package; add or remove an appointment | Yes | Yes | Yes | No | No | No |
| Custom package | Yes | Yes | No | No | No | No |
| Notes | Yes | Yes | Yes | No | No | No |
| Name; cancel, complete, reopen | Yes | Yes | No | No | No | No |
| Price | Yes | No | No | No | No | No |
| Adjust sessions | Yes | No | No | No | No | No |
| Record a payment, see prices, payments and the invoice | Yes | Yes | Yes | No | Yes | No |
| Refund, lower what is owed | Yes | No | No | No | No | No |

Payments and seeing the money are one permission (`invoices` at Edit, as defaulted here). Reading balances, services, expiry, appointments and session history is open to everyone who may open the client.

**Adjust sessions.** `POST /api/private-packages/{id}/adjust-sessions/` with `{items: [{service, quantity}], reason}` (the whole list). `package_service.adjust_sessions` requires the reason (not blank, 500 characters at most), refuses a number below `completed + booked`, a service with sessions in use left out, a quantity below 1, a service listed twice, a service of another clinic, a turned-off service that is not already in the package, and a request that changes nothing. It changes the item quantities and writes one `SESSIONS_ADJUSTED` history entry (`changes.items = {added, removed, quantity_changed: [{service, from, to}]}`, the reason, the user, the time). The price, the invoice and the appointments do not change. An ordinary `PATCH` can no longer change the services: the Owner is told to use Adjust sessions, anyone else gets 403, and an older screen that sends the saved list back unchanged is ignored.

**The package invoice lock.** `PackageInvoiceGuard` (invoice, invoice-line and payment viewsets) refuses every change to a package's invoice, line or payment with HTTP 403 and "This invoice belongs to a Private Package Session. Record payments, refunds and changes from the client's Private Package Sessions page, so they are kept in the package's history." for everyone, the Owner included; reading, printing and `send_email` are allowed. `hide_package_invoices` leaves the invoice, its lines and its payments out of every list (and 404 on their addresses), and out of the statistics and the outstanding list, for a person who may not see the money. `refuse_package_invoice_change` stops a line or payment being moved onto or off a package's invoice. `_guard_refund_row` keeps a refund row (a negative payment) from ever being edited or deleted. The invoice row carries `is_private_package_invoice`; the Invoices list shows a **Private package** badge with Print and Send Email only, and the invoice window has no Edit Invoice, Add Payment or Mark as Paid. Ordinary invoices are unchanged (SEC-41 stays open for them).

**Clinic package prices.** The clinic packages list and detail leave `price` and `regular_total` out for a person who is neither Owner, Branch Manager nor allowed to record payments (`can_see_template_price`); Manage → Clinical → Clinic Packages then has no Price column.

**Audit.** Each event writes one history entry with the user and the time: Package Created, Package Updated, Status Changed, Appointment Assigned, Appointment Unassigned, Session Used, Session Restored, Session Released, Payment Recorded, Refund Issued, Balance Adjusted, Sessions Adjusted. Nothing can edit or remove an entry through the API and a package cannot be deleted. A clinician reads the session entries and edits, not the money entries. The audit view is the package's **Edit History** tab.

**Frontend.** `privatePackageRights.ts` (the same three lists, `packageEditRights`, `buildPackageUpdate`, the Adjust sessions checks and wording; a test reads `package_access.py` and fails if the lists differ), `components/AdjustPackageSessionsModal.tsx` (Owner), the role-aware `PrivatePackageModal.tsx`, an Adjust sessions button on the Owner's dashboard, the read-only reading on the Diary's appointment card, and the invoice-screen changes above.

**Not covered:** SEC-41 for ordinary invoices; a clinic-wide audit report and advanced reporting (Phase 2); reports that add up all payments still include package payments; the client's Phase 2 items (instalments, expiry notices, renewal, promotional discounts, advanced cancellation and refund management).
