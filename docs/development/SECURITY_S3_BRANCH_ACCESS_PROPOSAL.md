# S3: branch-level access control (SEC-28). Audit and implementation proposal

**Status:** Proposed (read-only investigation, 2026-12-08). Superseded (2026-12-08): "Nothing in this document has been implemented or approved. S3 starts only after the Owner approves the branch-access policy (section 5 and section 10)."

**Update (2026-12-08):**
- The Owner approved **D-1, D-2, D-3, D-4 and D-7** as policy (section 10). The other decisions are still open.
- **S3-A is implemented in the working tree and tested locally** (section 11). It closes B-6 and B-9. It is not committed, deployed or verified in production.
- Batches S3-0 and S3-B to S3-G are **not started**. Superseded (2026-12-08): "S3-F not started".
- **S3-F is implemented in the working tree and tested locally** (section 12). It closes B-11 and a related notification leak (B-13). It is not committed, deployed or verified in production. S3-0, S3-B to S3-E and S3-G are not started.
- **Patient-case readiness audit (2026-12-08, Proposed, analysis only):** [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md).
  - It re-confirms B-2 on scratch data and adds:
    - B-2a: case writes cross branches;
    - B-2b: the case payment summary;
    - B-14: patient create and transfer accept any branch of the customer;
    - B-15: inactive branches are handled inconsistently.
  - It proposes new decisions D-14 to D-17.
  - It provides a validated count-only production query (H, F, M and C lines) for D-8 and D-9.
  - **Naming:** the Owner's brief calls this work "S3-B". In this document S3-B is arrivals and daily statistics, and cases are part of S3-C. The labels here are unchanged until the Owner decides (N-1 in that proposal).
  - Not implemented. It waits for the Owner's review and the production counts.

**Roadmap:** R-31 (S3). Related to R-32 (S4, feature permissions) and to the Diary, Dashboard and Clients performance batches (P1c, P2, P3) in the [core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md).

**Evidence labels used below:**
- **Reproduced:** observed on a scratch copy of the backend, test database, synthetic data, with real JWT requests (2026-12-08 probe; method in section 8.1).
- **Code-inspected:** read in the source, not executed.
- **Audit (date):** reproduced in an earlier audit run and not repeated here.

**How the investigation was run:**
- Code read: `apps/accounts/utils/rbac.py`, the User model, and the patient, case, billing, clinical-note, letter, record, appointment, block, calendar-note and report views. Frontend: the Diary, the permissions hook, the auth types and the API modules.
- Probe: a throw-away test file in a scratch copy of `backend/` (never in the repository), on a test database.
  - Fixture: one customer with a main clinic and branches B1 and B2.
  - Roles: Owner; Staff and Finance at B1; Branch Manager of B1; Branch Manager of the main clinic with B2 granted as an extra view-only Diary branch; Practitioners at B1 and B2.
  - Data: patients, cases, appointments, today's arrivals, invoices with payments, clinical notes, letters, case documents and blocks at each clinic.
- The scratch copy was deleted and no test or scratch database was left. No production request was made.

---

## 1. Executive summary

Malasakit has two authorization layers, and S3 is about the second one:
- **RBAC** (permission groups: none, view or edit per feature) decides *what a role may do*. Today it is enforced mostly in the menus; the server-side gap is SEC-29 / S4.
- **Branch scope** decides *which clinics' records a user may reach*. Inside one customer (main clinic plus branches), it is applied by a few endpoints and ignored by most others. This is SEC-28.

**What holds today:**
- the patient list and patient detail;
- template clinical notes (via the note's clinic, which comes from the appointment's branch);
- the Diary lists and Diary edits, deletes and detail;
- the booking lookup;
- the Branch Manager's view-only extra branch (Diary writes refused).

**What does not hold.** A branch-limited Staff member, Branch Manager or Practitioner can:
- read and edit the **cases** of patients from other branches, including the case payment summary;
- read and edit **every invoice and payment** of the customer, plus invoice statistics and outstanding balances;
- read **every letter and case document** of the customer (Practitioners: every case document);
- read **today's arrivals** and **daily statistics** of every branch;
- see the **whole-customer Dashboard**, including revenue;
- **create appointments, blocks and calendar notes at a branch they cannot open**. Staff at B1 booked at B2 (B-6);
- **move one of their own appointments into another branch** with a `PATCH` of `clinic`. This is new (B-9).

Every one of these stays inside the customer. The cross-customer protections of R-27, R-29, R-30 (S1), S2, S5, S6 and S7 are not affected.

**A structural finding changes the fix the 2026-12-08 audit proposed.** Staff accounts are created with `clinic` = the main clinic and `clinic_branch` = their branch. Records that copy the writer's `clinic` therefore all say "main clinic", whatever branch they belong to. This applies to invoices, letters and case documents. As a result:
- an invoice's `clinic` cannot be used as its branch. The audit's proposed rule ("invoices: the invoice's clinic is in their branches") would hide every invoice from branch users;
- the patient activity timeline filters letters and documents by `clinic` in the user's branches. It already hides them from every branch-limited user (Reproduced), while the letter and document lists show the whole customer's. The same records are visible on one screen and invisible on another.

**The recommended fix** is to anchor every patient record to the patient's `home_branch`, the rule the patient list already uses. Records without a patient are anchored to their own branch (appointment, block, note, practitioner).

**The work splits into seven independent batches** (section 7), each behind an Owner decision. The highest-value, lowest-risk batch is S3-A (Diary writes must target a branch the user may change). It needs only decision D-2.

---

## 2. Current authorization architecture

### 2.1 Users, roles and branches

| Concept | Where | Notes |
|---|---|---|
| Roles | `User.roles` (list), `User.role` (primary); `apps/accounts/roles.py` | OWNER, BRANCH_MANAGER, PRACTITIONER, STAFF (Frontdesk), FINANCE, READ_ONLY. Multi-role users get the union of their roles' defaults unless a permission group is assigned |
| Customer | `User.clinic` | **The main clinic for every user created through the app.** Staff creation sets `clinic=request.user.clinic` (`accounts/views.py:1381`); Code-inspected |
| Home branch | `User.clinic_branch` | The branch a user works at. The fallback branch when they have no assignment rows |
| Branch assignments | `UserBranchAccess` (`user_branch_access`): `branch`, `is_active`, `is_managed` | Active rows = clinics a user works at (multi-clinic Frontdesk and Finance through `work_branch_ids`; practitioner duty clinics). `is_managed` = Branch Manager of that clinic (at most one per clinic, database constraint) |
| Extra Diary branches | `User.extra_diary_branches` (`users_extra_diary_branches`) | Owner-picked branches whose **Diary only** a Branch Manager may open. The level comes from the group row `diary_other_branches` (view or edit). Ignored for other roles |
| Feature permissions | `PermissionGroup` + `FeaturePermission`; `DEFAULT_PERMISSIONS`; `User.has_feature_permission` | none, view or edit per feature key. The Owner always gets edit. A Branch Manager always gets edit on `staff_management` and `setup_users` |
| Practitioner's clinic | `Practitioner.clinic` | The branch the practitioner was created at (`accounts/views.py:1433`) |

### 2.2 Branch-scope helpers (`apps/accounts/utils/rbac.py`)

| Helper | Returns | Used by |
|---|---|---|
| `get_assigned_branch_ids(user)` | active and managed assignment rows | patient list (non-Branch Managers), package service, outcomes, block permissions |
| `get_allowed_branches(user)` | `None` for the Owner; otherwise the assigned ids, or `[clinic_branch]` when there are none | `validate_branch_access` |
| `validate_branch_access(user, id=None)` | `(ids or None, restricted)`; 403 for an id outside | clinical notes, note audit log, patient timeline |
| `get_diary_branch_ids(user, write)` | allowed branches plus extra Diary branches at the level | `validate_diary_branch`, block permissions |
| `validate_diary_branch(user, id=None, write)` | the same, for the Diary | appointment, block and calendar-note querysets; booking lookup |
| `DiaryBranchScopeMixin._check_diary_write_branch(clinic)` | 403 only when `clinic` is a **view-level extra** branch | appointment, block and note create and update |
| `User.get_managed_branches()` | the Owner: active family; Branch Manager: managed clinics | the patient list for Branch Managers; `record_clinic_scope` |

The customer boundary (not branch) lives in `apps/common/clinic_scope.py`: `user_customer_clinics`, `record_clinic_scope`, `user_clinic_family` and the `customer_*` helpers (R-27, R-30, S2, S5 to S7).

**Inconsistencies inside the helpers themselves** (Code-inspected):
1. The patient list uses **managed clinics only** for a Branch Manager (`get_managed_branches`). Notes and the timeline use **managed plus active assignments** (`get_allowed_branches`). A Branch Manager who also has a plain assignment at another clinic sees that clinic's notes but not its patients.
2. A patient with no `home_branch` is invisible to every branch-limited role (`home_branch_id__in=...`). Appointment creation fills a missing `home_branch` (`appointments/views.py:231-233`), but imports and portal bookings may not. This was not measured on production data.
3. For non-Owners, `PractitionerScheduleViewSet` and `AppointmentReminderViewSet` filter on `user.clinic`, which is the main clinic. So a branch Staff member sees the main clinic's practitioners' schedules, not their own branch's. This was left unchanged by S2.

### 2.3 How the frontend represents branches and permissions

- `usePermissions` (`frontend/src/hooks/usePermissions.ts`) reads `permissions_map` and states "DO NOT rely on this for security". The menus and route guards use it.
- The Diary (`features/appointments/Diary.tsx:36-50, 122-126`):
  - builds its branch tabs from `manager_branches` (the Owner: all branches; others: their assigned branches) plus `diary_branches` (extra branches);
  - marks a view-level extra branch read-only in the UI;
  - auto-selects the first branch for every user, the Owner included. There is no all-branches view.
- The user payload (`accounts/serializers.py:246-343`) carries `manager_branches`, `diary_branches`, `diary_other_branches_level`, `assigned_branch_ids` and `permissions_map`.
- Hiding a tab or button is not enforcement. Every finding below was reproduced against the API directly.

---

## 3. Role and branch permission matrix

### 3.1 Current behavior (Reproduced unless marked)

"Records" means patient-anchored records: cases, invoices, payments, letters and case documents. "Diary" means appointments, blocks and calendar notes.

| Role | Main clinic | Assigned branch | Additional view-only branch | Unassigned branch | Other customer |
|---|---|---|---|---|---|
| **Owner** | Full | Full | n/a | n/a (all are the Owner's) | Never (R-27, R-30, S2, S5 to S7) |
| **Branch Manager** | As an unassigned branch unless they manage it | Full: patients, Diary, booking | **Diary read only**; writes 403; patients 404; booking lookup 403 | Patients 404; Diary list 403 and detail 404. **But:** cases, invoices, payments, letters, documents, arrivals, daily statistics and the Dashboard are readable, and cases and invoices are editable. **Appointments, blocks and notes can be created there, and own appointments moved there** | Never |
| **Staff (Frontdesk)** | As unassigned unless assigned | Full | n/a (extra branches are Branch Manager only) | Same as the Branch Manager row (B-6 and B-9 reproduced) | Never |
| **Practitioner** | As unassigned unless assigned | Full; letters only their own | n/a | Same as the Branch Manager row. Letters are limited to their own; **case documents are not** | Never |
| *Finance (extra row)* | As unassigned | As Staff | n/a | As Staff. Also creates blocks and notes with Diary permission "none" (an RBAC gap: S4) | Never |

**Probe results per action** (Staff at B1 against branch B2; the Branch Manager and the Practitioner at B1 gave the same answers):

| Area | Read list | Read detail | Create | Update | Delete / archive |
|---|---|---|---|---|---|
| Patients | holds (B2 hidden) | holds (404) | holds for home branch default; `home_branch` is writable to any customer clinic (Code-inspected) | holds (scoped queryset) | holds (scoped queryset) |
| Cases | **gap** (1 row) | **gap** (200) | not run; customer-scoped only (S1) | **gap** (`PATCH` 200) | **gap**: archive and restore use the same family queryset (Code-inspected); hard delete is disabled for every role (`CASE_HARD_DELETE_ROLES = ()`) |
| Invoices and payments | **gap** (3 of 3) | **gap** (200) | customer-scoped only (S5; Code-inspected) | **gap** (`PATCH` 200) | **gap**: same queryset (Code-inspected) |
| Outstanding balance, invoice statistics, case payment summary | **gap** | n/a | n/a | n/a | n/a |
| Clinical notes | holds (0 rows) | holds (Code-inspected) | customer-scoped (S6) | holds (`CanEditClinicalNote`) | holds |
| Letters | **gap** (all customer letters; Practitioners own only) | **gap** | customer-scoped (S7) | **gap** | **gap** |
| Case documents | **gap** (all, every role) | **gap** | customer-scoped | **gap** | **gap** |
| Patient timeline | own-branch patient: letters and documents **missing** (inconsistent the other way) | n/a | n/a | n/a | n/a |
| Diary appointments | holds (403) | holds (404) | **gap** (201, B-6) | holds for other branches' rows (404, B-7); **gap**: own row moved to B2 (200, B-9) | holds (404) |
| Blocks and calendar notes | holds (403) | holds | **gap** (201) | probably as appointments (Code-inspected: `perform_update` checks only view-level extra branches) | holds |
| Arrivals | **gap** (all branches, B-4) | n/a | n/a | n/a | n/a |
| Daily statistics | **gap** (200, B-5) | n/a | n/a | n/a | n/a |
| Dashboard | **gap** (customer totals, revenue included, B-8) | n/a | n/a | n/a | n/a |
| Reports | **gap** (whole customer; the optional `branch_id` is not checked against the user's branches; Code-inspected) | n/a | n/a | n/a | n/a |
| Realtime Diary events | **gap**: one socket group per customer receives every branch's appointment data (Code-inspected) | n/a | n/a | n/a | n/a |

### 3.2 Recommended least-privilege policy (for Owner approval)

**Definitions:**
- **Branches(user):** `get_allowed_branches`, which is the assigned and managed clinics, or `clinic_branch` when there are none. `None` for the Owner (whole customer).
- **Diary read branches:** Branches(user) plus extra branches at view or edit.
- **Diary write branches:** Branches(user) plus extra branches at edit.
- **Record anchor:** a patient record belongs to its patient's `home_branch`. A Diary record belongs to its own `clinic`. The main clinic is an ordinary branch: a restricted user reaches it only if assigned to it.

| Role | Main clinic | Assigned branch | Additional view-only branch | Unassigned branch | Other customer |
|---|---|---|---|---|---|
| **Owner** | Full | Full | n/a | n/a | Never |
| **Branch Manager** | Only if managed or assigned | Full (subject to RBAC) | Diary read only; no patient records; no booking | **None**: 404 or 403; no records, figures or bookings | Never |
| **Staff** | Only if assigned | Full (subject to RBAC) | n/a | **None** | Never |
| **Practitioner** | Only if assigned | Full (subject to RBAC); letters own only (unchanged) | n/a | **None** | Never |

| Action | Rule (branch layer) | RBAC layer (S4) |
|---|---|---|
| Read | the record's anchor is in Branches(user); Diary items in Diary read branches | feature `view` |
| Create | the target branch (and, for patient records, the patient's anchor) is in Branches(user); Diary items in Diary write branches | feature `edit` |
| Update | the existing row is readable **and** any new branch or patient is allowed | feature `edit` |
| Delete or archive | the existing row is readable; role rules stay as they are (for example only the Owner or the note's practitioner archives notes) | feature `edit` |
| Booking and rescheduling | old and new branch are both Diary write branches | `diary` / `appointments` `edit` |
| Financial and administration data | branch: only the user's branches' invoices and figures | whether the role sees them at all: `invoices`, `billing`, `reports_financial` and `reports_administration` (S4) |

**Inactive branches:**
- Diary lists, the patient list and the booking lookup keep using active branches (`get_all_branches`, unchanged).
- The Owner keeps reading existing records of inactive branches through customer-scoped endpoints, as S1 and S2 decided.
- A restricted user assigned to a branch that is later deactivated keeps nothing there beyond what their remaining assignments allow. Decision D-9.

---

## 4. Confirmed SEC-28 findings

| Id | Finding | Evidence | Root cause | Batch |
|---|---|---|---|---|
| B-2 | Cases of patients from other branches: list, detail, `PATCH`, payment summary | Reproduced (all non-Owner roles) | `PatientCaseViewSet.get_queryset` (`patients/views.py:2199`) filters by family only | S3-C |
| B-3 | Invoices of other branches' patients: list, detail, `PATCH`; all invoices (3 of 3), payments, invoice statistics, outstanding balance | Reproduced | `InvoiceViewSet` (`billing/views.py:87`), `InvoiceItemViewSet` (`:1083`), `PaymentViewSet` (`:1134`), `AgeingDebtEntryViewSet` (`:1216`): family only. `patient_outstanding` (`:177`): customer only. Invoices store `clinic` = the main clinic | S3-D |
| B-4 | Today's arrivals for all branches | Reproduced (24 of 24 in the audit; all three clinics in the probe) | `today_arrivals` (`appointments/views.py:1393`): family only | S3-B. **Fixed locally 2026-12-09** (§13) |
| B-5 | Daily statistics for any branch of the customer | Reproduced | `daily_stats` (`:1430`): customer check only (S2), no Diary branch check | S3-B. **Fixed locally 2026-12-09** (§13) |
| B-6 | Staff (and Branch Manager, Practitioner) of B1 create appointments, blocks and calendar notes at B2 | Reproduced (201) | `perform_create` (`:227`, `:1669`, `:1776`) calls only `_check_diary_write_branch`, which refuses only view-level extra branches | S3-A. **Fixed locally (2026-12-08, section 11)** |
| B-8 | Dashboard and reports show the customer totals to every role | Reproduced (identical figures for all seven actors) | `ReportViewSet._get_clinic_and_branch_ids` (`reports/views.py:120`) ignores branches. `branch_id` parameters are not checked against the user's branches | S3-E |
| **B-9 (new)** | A branch user moves an appointment they may edit into a branch they cannot open (`PATCH clinic`) | Reproduced (200, row saved at B2) | `perform_update` (`:252`) has the same check as create | S3-A. **Fixed locally (2026-12-08, section 11)** |
| **B-10 (new)** | Letters and case documents: the lists show the whole customer's to every non-Owner (case documents even to Practitioners). The patient timeline hides them from every branch-limited user, even for their own patients | Reproduced | `LetterViewSet` and `CaseDocumentViewSet` filter `clinic=user.clinic` (the main clinic for everyone). Letters and documents are saved with `clinic=user.clinic`. The timeline filters `clinic__in=<branches>` (`patients/views.py:347-355`) | S3-C |
| **B-11 (new)** | Realtime Diary and occupancy events are sent to one group per customer, so a connected branch user receives every branch's appointment payloads | Code-inspected (`calendar_events.py:33-74`, `occupancy_events.py:92`) | Group = `clinic_<main id>` | S3-F. **Fixed locally (2026-12-08, section 12)** |
| **B-13 (new, 2026-12-08, S3-F)** | Live notification pushes (new booking, online booking, new client, daily summary) went to every active user of the customer, with client and practitioner names, although the notification list shows each user only their branch's | Reproduced (pre-S3-F code, section 12.4) | `_push_to_all_clinic_users` (`notification_service.py`) sent to every user of the family | S3-F. **Fixed locally (2026-12-08, section 12)** |
| **B-12 (new)** | Helper and data inconsistencies: Branch Manager patient scope (managed only) vs note scope (managed plus assigned); patients without `home_branch` invisible to restricted roles; non-Owner schedules and reminders follow `user.clinic` (main) | Code-inspected | Section 2.2 | S3-G |

**Related, but S4 (RBAC), not S3** (Reproduced in the probe or the audit):
- Finance (Diary "none") creates blocks and calendar notes.
- Practitioners (billing "none") read invoices and revenue (F-1, F-2).
- Every role reads `/users/` with contact details (F-4; Staff and Practitioners saw all 8 users).
- Diary "View" is not read-only in a user's own branch (FEATURES known issue).

---

## 5. The seven policy questions: recommendations

Each recommendation is a default for the Owner to accept or change. None is implemented.

**1. Which branch-limited roles can view cases, invoices, arrivals, daily statistics and Dashboard figures?**
- **Recommendation:** every branch-limited role (Branch Manager, Staff, Practitioner, Finance, Read-only), each subject to their feature permissions (S4), sees these **only for their own branches**:
  - cases and invoices: when the patient's home branch is one of theirs;
  - arrivals and daily statistics: their Diary read branches. A Branch Manager's extra branches count here, because the Diary footer and arrivals belong to the Diary;
  - Dashboard figures: Branches(user), not extra Diary branches.
- **Sub-decision D-3 (invoices):** should a branch also see invoices for appointments held at its branch when the patient's home branch is elsewhere? Recommended: **yes**. Visible = patient home branch in Branches(user) **or** appointment clinic in Branches(user). That way a branch can bill the visits it delivered.

**2. May Staff book at a branch they cannot view?**
- **Recommendation: no.** Creating or moving an appointment, block or calendar note requires the target branch to be a **Diary write branch**, for every role except the Owner.
- The Branch Manager's extra branch at edit level keeps working. The booking lookup already follows this rule.

**3. Which roles may access invoices, revenue, financial reports, administration reports and staff contact details?** This is an **S4** question. It is listed here so the two layers stay separate. Recommended defaults, matching the existing permission-group defaults:

| Data | Rule |
|---|---|
| Invoices and payments | `invoices` view or edit |
| Billing actions | `billing` edit |
| Revenue on the Dashboard | `reports_financial` view (Practitioner default none, so hidden) |
| Financial reports | `reports_financial` |
| Administration reports | `reports_administration` |
| Staff contact details (email, phone, `permissions_map`) | `staff_management` view. Everyone else gets a names-only directory, enough for the Diary and the pickers |

**S3 applies the branch scope inside whatever S4 allows.**

**4. Should Dashboard occupancy cover the whole clinic family or the user's authorized branches? How should practitioners without duty days be counted?**
- **Recommendation:** the Owner gets the whole customer; everyone else gets Branches(user). An optional branch picker may narrow it, but never widen it.
- Today it covers only the user's own `clinic` (the main clinic, DB-5), which is wrong for everyone.
- **Practitioners with no duty hours that day:** leave them out of both the available and the occupied minutes. Show their bookings as a separate count ("booked outside duty hours"), so the percentage is not inflated above 100% or diluted by zero-hour practitioners.
- This changes a visible figure, so it needs explicit approval (DB-5). It is implemented with the Dashboard performance batch P1c, not alone.

**5. Should Owners have an all-branches Diary view?**
- **Recommendation: not in S3.** S3 keeps the per-branch Diary and its fast branch switch.
- An all-branches view multiplies the rows and serializer cost (P2a/P2b) and needs its own design (columns per branch or merged). Decide it with the Diary performance work.

**6. How fresh should Diary data be between live updates?**
- **Recommendation:** treat Diary data as fresh for **30 seconds**. Refetch when the window regains focus and after every own edit (as today), and let socket events invalidate the affected range.
- This is a P2c (performance) setting. S3-F (branch-scoped socket events) must ship before any cache relies more heavily on socket events, so that a restricted user never caches another branch's events.

**7. Should a Practitioner's Diary filter persist after navigation?**
- **Recommendation: yes**, per user for the browser session (sessionStorage), re-applied when the Diary opens and cleared on sign-out.
- This is a UI preference with no security effect, so it goes with the Diary batch P2, not S3.

**Summary: branch scope vs RBAC**

| Question | Layer | Batch |
|---|---|---|
| 1 | Branch scope | S3-B, S3-C, S3-D, S3-E |
| 2 | Branch scope | S3-A |
| 3 | RBAC | S4 |
| 4 | Branch scope (which branches) and a figure definition | S3-E, with P1c |
| 5, 6, 7 | Product and performance | P2 |

---

## 6. Affected endpoints and files

| Area | Endpoints | Backend | Frontend (callers; expected to need only 403/404 and empty-state checks) |
|---|---|---|---|
| Diary writes | `POST/PUT/PATCH /api/appointments/`, `/edit/`, `create_recurring`, `/api/block-appointments/`, `/api/calendar-notes/`; portal-booking accept (`portal_bookings/<id>/update`, not traced in depth) | `apps/appointments/views.py` (`DiaryBranchScopeMixin`, `perform_create`/`perform_update` at 227/252, 1669/1681, 1776/1787, `edit` 308, `create_recurring` 967) | `features/appointments/Diary.tsx`, `AppointmentModal.tsx`, `appointment.api.ts` |
| Arrivals, daily statistics | `today-arrivals`, `daily_stats` | `apps/appointments/views.py` 1393, 1430 | `ArrivalsList.tsx`, `AppointmentView.tsx`, `useDailyStats.ts` |
| Cases | `/api/patient-cases/` and its actions | `apps/patients/views.py` `PatientCaseViewSet` (2190) | `patientCases.api.ts`, `AppointmentModal.tsx`, `AppointmentCaseResolution.tsx`, client profile |
| Letters, documents, attachments, timeline | `/api/letters/letters/`, `/api/case-documents/`, `/api/attachments/`, `/api/patients/<id>/activity_timeline/` | `apps/letters/views.py` 157; `apps/records/views.py` 127, 156; `apps/patients/views.py` 321 | `letters.api.ts`, `caseDocuments.api.ts`, `patient.api.ts` |
| Billing | `/api/invoices/` (and actions, `stats`, `patient-outstanding`, `create-from-appointment`), `/api/invoice-items/`, `/api/payments/`, `/api/ageing-debt-entries/` | `apps/billing/views.py` 87, 177, 1049, 1083, 1134, 1216 | `billing.api.ts`, `generateNewInvoice.tsx`, `PatientInvoicesPage.tsx`, `manage/services/billing.api.ts` |
| Dashboard and reports | `/api/reports/dashboard_metrics/`, `dashboard_analytics`, `live_occupancy`, `clinician_performance` and the report actions | `apps/reports/views.py` `_get_clinic_and_branch_ids` (120) and its callers | `features/dashboard/api/dashboard.api.ts`, `features/reports/reports.api.ts` |
| Realtime | calendar and occupancy sockets | `apps/appointments/calendar_events.py`, `consumers.py`, `occupancy_events.py`, `occupancy_consumer.py` | Diary socket hook, LiveOccupancy widget |
| Helpers | n/a | `apps/accounts/utils/rbac.py` (new shared branch-scope helpers), `apps/common/clinic_scope.py` (unchanged customer boundary) | n/a |

**Models and relationships involved:**
- `Patient.home_branch` (the anchor) and `Patient.clinic` (customer).
- `PatientCase.patient`.
- `Invoice.patient`, `Invoice.appointment`, `Invoice.clinic` (main in practice); `InvoiceItem.invoice`; `Payment.invoice`; `AgeingDebtEntry.patient` and `AgeingDebtEntry.clinic`.
- `Letter.patient`, `CaseDocument.patient`, `Attachment.patient`.
- `Appointment.clinic`, `BlockAppointment.clinic`, `CalendarNote.clinic`.
- `ClinicalNote.clinic` (the branch, from the appointment).
- `Practitioner.clinic`.
- `UserBranchAccess`, `User.extra_diary_branches`, `User.clinic_branch`.

---

## 7. Prioritized implementation batches

Each batch is independent, has its own tests and can be approved, shipped and reverted on its own. None needs a migration. All keep the customer boundary (`clinic_scope`) as the outer filter and add the branch filter inside it, so the protections of R-27, R-29, R-30, S2, S5, S6 and S7 stay in place.

### S3-0: shared branch-scope helpers (no behavior change)
- **Change:** add to `rbac.py`:
  - `record_branch_ids(user)` (the agreed Branches(user); `None` for the Owner);
  - `diary_branch_ids(user, write)` (an alias of `get_diary_branch_ids`);
  - `branch_visible_patients(user)` (customer patients whose `home_branch` is in Branches(user); all customer patients for the Owner).
- Make the patient list use them, keeping today's results. That includes resolving the Branch Manager managed-only vs managed-plus-assigned difference **only if** D-8 says so; otherwise keep it as is.
- **Depends on:** D-1, D-8.
- **Security:** none by itself.
- **Risks:** none if results are unchanged.
- **Tests:** a helper unit matrix; the patient list identical before and after.

### S3-A: Diary writes stay inside Diary write branches (B-6, B-9). Recommended first
- **Update (2026-12-08): implemented in the working tree and tested locally; see section 11.** The build also covers bulk cancel, the portal-booking status routes and related-record checks (client, practitioner, location), and it closes two unscoped lookups found on the way (`bulk_cancel`, the legacy portal-booking update).
- **Endpoints:** appointment create, update, `edit` and `create_recurring`; block create and update; calendar-note create and update; portal-booking accept. Check which clinic it writes when touching that code.
- **Change:**
  - In `DiaryBranchScopeMixin`, replace `_check_diary_write_branch(clinic)` with a check that the target clinic is a Diary write branch (`validate_diary_branch(user, clinic.id, write=True)`). On update, check the existing row's clinic and the new one.
  - The Owner is unaffected. The view-level extra-branch refusal is the same message as today.
- **Current:** only view-level extra branches are refused.
- **Policy dependency:** D-2.
- **Security:** closes B-6 and B-9.
- **Regression risks:**
  - multi-clinic Frontdesk (`work_branch_ids`), who must still book at every assigned clinic;
  - a Branch Manager's edit-level extra branch;
  - practitioners booking at each duty clinic;
  - recurring series across dates;
  - the booking-lookup flow.
- **Tests:**
  - every role × {own branch, second assigned branch, extra view branch, extra edit branch, unassigned branch, main clinic} × {appointment, recurring, block, note} × {create, move};
  - the database is unchanged after each refusal, and no confirmation email or socket event is sent;
  - the R-30 and S2 suites still pass.

### S3-B: arrivals and daily statistics follow the Diary read branches (B-4, B-5)
- **Change:**
  - `today_arrivals`: filter `clinic_id__in` Diary read branches; the Owner gets the whole customer as today.
  - `daily_stats`: after S2's customer check, a restricted user gets 403 for a branch outside their Diary read branches, the same as the Diary list.
- **Depends on:** D-1.
- **Security:** closes B-4 and B-5.
- **Risks:**
  - the Arrivals panel for multi-clinic Frontdesk;
  - the Diary footers on an extra branch.
- **Tests:** a role × branch matrix. S2's tests stay green, with its "branch rules unchanged" test updated to the new rule.
- **Overlaps:** P2d (Arrivals performance). Do S3-B first; P2d then reuses the scoped queryset.

### S3-C: cases, letters, case documents, attachments and the timeline follow the patient (B-2, B-10)
- **Update (2026-12-08):** the **cases** part has a separate readiness proposal: [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md) (Proposed). It covers:
  - case reads and writes;
  - patient create and transfer (B-14);
  - merges;
  - patients without a home branch (D-9);
  - visiting patients in Diary flows (D-14).

  Letters, case documents, attachments and the timeline stay here.
- **Change:**
  - Patient-anchored querysets: `PatientCaseViewSet`, `LetterViewSet`, `CaseDocumentViewSet`, `AttachmentViewSet` and the timeline filter `patient__in=branch_visible_patients(user)`, inside the current customer and `clinic` filters.
  - Writes: a new or changed `patient` must be branch-visible.
  - The timeline uses the same rule for notes, letters and documents. Notes keep their existing clinic rule; decision D-5 covers notes on a visible patient written at another branch.
  - Practitioners keep "own letters only".
- **Depends on:** D-1, D-4, D-5.
- **Security:** closes B-2 and B-10.
- **Regression risks:**
  - **letter and document lists shrink** for branch users (today they see the whole customer's);
  - the **timeline grows** for them (today it hides letters and documents);
  - S7's letter rules and R-27's attachment rules must keep passing;
  - case selection in the booking modal for a patient found through the booking lookup at an edit-level extra branch. D-6: allow cases of lookup-visible patients for booking only.
- **Tests:**
  - list, detail, `PATCH`, archive and payment summary per role for own vs other-branch patients;
  - the timeline includes letters and documents of own patients;
  - Practitioner letters unchanged;
  - S6, S7, R-27 and R-29 suites.

### S3-D: billing follows the patient, and optionally the appointment's branch (B-3)
- **Change:**
  - Invoices visible when the patient is branch-visible, or (if D-3 is yes) the invoice's appointment clinic is in Branches(user).
  - Items, payments and ageing debt inherit the scope from their invoice or patient.
  - `stats`, `patient-outstanding` and the case payment summary use the scoped invoices.
  - Creates and updates refuse a patient or appointment outside scope, after S5's customer check.
  - **Not** anchored on `Invoice.clinic` (the main clinic in practice).
- **Depends on:** D-1, D-3. S4 decides whether Practitioners see invoices at all.
- **Security:** closes B-3.
- **Regression risks:**
  - invoice from appointment at a branch for a patient of another home branch;
  - bulk batches;
  - the Finance role across several clinics;
  - the Patient invoices tab;
  - the S5 and follow-up suites (95 tests).
- **Tests:** per-role matrix for list, detail, edit, `stats`, outstanding, payment add and move, item add, and ageing debt; the S5 suites.

### S3-E: Dashboard and reports follow Branches(user) (B-8; DB-5 with approval)
- **Change:**
  - `_get_clinic_and_branch_ids` returns the whole customer for the Owner and Branches(user) for others.
  - An optional `branch_id` / `clinic_branch` must be inside that set, or 403.
  - Occupancy is computed over the same set, with the D-7 definition.
- **Depends on:** D-1, D-7. S4 decides which figures each role may see; S3 only narrows the branches.
- **Security:** closes B-8.
- **Risks:**
  - every report screen;
  - visible figure changes for Branch Managers and Staff, to be announced;
  - the occupancy definition.
- **Tests:**
  - figures per role on a fixture with known per-branch totals;
  - an out-of-scope `branch_id` gets 403;
  - Owner figures identical before and after (except DB-5 if approved).
- **Grouping:** ship together with P1c (Dashboard performance), but as separate commits: scope first, then performance.

### S3-F: realtime events respect branches (B-11)
- **Update (2026-12-08): implemented in the working tree and tested locally; see section 12.** Per-branch groups as planned (`diary_branch_<id>`, `occupancy_branch_<id>`), plus re-checking access while a socket is open and the notification push (B-13).
- **Change (design to confirm):** send calendar and occupancy events to per-branch groups (`clinic_<branch id>`). The consumer joins the groups of the user's Diary read branches, and the Owner's consumer joins every branch. An alternative is filtering in the consumer.
- **Depends on:** D-1.
- **Security:** closes B-11.
- **Risks:** missed Diary updates if a group is wrong. Test with two browsers per role.
- **Tests:** consumer tests with the channels in-memory layer; an event at B2 is not delivered to a B1-only user.
- **Must precede:** any longer Diary caching (P2c, question 6).

### S3-G: consistency clean-ups (B-12)
- **Change:**
  - the Branch Manager's patient scope per D-8;
  - a report of patients without `home_branch` (read-only, production count by the Owner) before deciding D-9;
  - non-Owner schedules and reminders filtered by Branches(user) instead of `user.clinic` (the S2 leftover).
- **Depends on:** D-8, D-9.
- **Risks:** small. These endpoints are not used by the app's screens.

**Order:**
1. S3-0, then S3-A.
2. S3-B.
3. S3-C.
4. S3-D.
5. S3-E (with P1c).
6. S3-F (before P2c).
7. S3-G.

S3-A and S3-B are small. S3-C and S3-D are medium because their lists visibly change. S3-E and S3-F are medium and touch performance work.

---

## 8. Security and regression testing strategy

### 8.1 The probe used for this proposal (reproducible)
- **Setup:**
  - a throw-away `test_s3_probe.py` in a scratch copy of `backend/` (rsync excluding `virt`, `.env`, `media`, `staticfiles`, `__pycache__`; `.env` and `virt` symlinked);
  - storage overridden with Django's in-memory storage;
  - booking emails, calendar sockets and occupancy sockets patched.
- **Command:**
  ```
  REDIS_URL= DB_NAME=pms_s3_scratch virt/bin/python manage.py test apps.appointments.test_s3_probe --noinput
  ```
  Result: 1 test, OK. Results were written to a JSON file and summarized in section 3.1. The copy was deleted and the leftover-database check returned 0.
- **Fixture-only artefacts, not findings:** the Owner's booking overlapped a fixture appointment, and Finance's booking fell outside the practitioner's hours.

### 8.2 Tests each batch must add
- **One file per batch**, for example `apps/appointments/test_s3a_diary_writes.py`.
- **Synthetic customer X:**
  - clinics: main, B1, B2 and an inactive B3;
  - roles: Owner; Branch Manager of B1; Branch Manager of main with B2 extra at view; Branch Manager with B2 extra at edit; Staff at B1; multi-clinic Frontdesk at B1 and B2; Practitioner at B2; Finance at B1; Read-only;
  - data: one patient per branch, one patient with no home branch, and records in every area.
- **Synthetic customer Y**, to prove the cross-customer rules still hold.
- **For every endpoint in the batch:**
  - the role × branch matrix for list, detail, create, update and delete;
  - refused requests change nothing in the database, and send no email and no socket event;
  - the Owner's results are identical before and after;
  - inactive-branch behavior as decided.
- **Before-and-after comparison** on a scratch copy at HEAD, as for S2 and S7.

### 8.3 Regression suites (one app per command)
- `apps.appointments` (R-30 Diary, S2);
- `apps.patients` (R-30);
- `apps.clinical_templates`, plus its S6 modules and R-29;
- `apps.billing` (S5 and follow-ups);
- `apps.letters` (S7);
- `apps.records` (R-27);
- `apps.reports` if it has tests;
- `apps.accounts` (the permission suites);
- `apps.common`;
- `apps.gateway`;
- `manage.py check` and `makemigrations --check --dry-run`.

### 8.4 Manual scenarios (with an Owner-approved test customer, after deploy)

Sign in as each role:
1. Diary: own branch, extra branch at view and at edit, and an attempt at another branch.
2. A client profile: cases, invoices, letters, documents, timeline.
3. Invoices list and Patient invoices tab.
4. Arrivals.
5. Dashboard.

---

## 9. Dependencies on S4 and performance work

- **S4 (R-32, SEC-29):**
  - feature permissions on the server: invoices and billing for Practitioners, revenue, reports, the staff directory's contact data, Diary "view" read-only, and Finance Diary writes;
  - S3 does not change any RBAC rule. Where both apply, both must pass: S4 decides *whether* the role may use the feature, S3 decides *which branches*;
  - S3-D and S3-E are simpler after S4's decisions on Practitioner billing and Dashboard revenue, but do not depend on S4's code.
- **P1c (Dashboard performance, F-53, DB-3, DB-5, DB-6):** same endpoints as S3-E. Order: S3-E scope, then P1c. DB-5's definition is question 4.
- **P2a/P2b (Diary completeness and serializer):** the same `get_queryset` as S3-A and S3-B, but S3 only touches writes and two actions. Ship S3-A and S3-B first.
- **P2c (Diary cache):** after S3-F.
- **P2d (Arrivals):** after S3-B.
- **P3 (Clients):** the client profile's cases, invoices, letters and timeline change scope in S3-C and S3-D. Do S3 first, so caching is built on the final scope.
- **R-26 (Cloudinary, deferred):** S3 changes who can list documents, not how files are stored or delivered. File URLs stay public until R-26.
- **A1/A2:** not touched.

---

## 10. Decisions (Owner)

**Update (2026-12-08):** D-1, D-2, D-3, D-4 and D-7 are **approved** as policy. Each takes effect only when the batch that implements it ships; so far only S3-A (D-2) is built. Superseded (2026-12-08): the heading "Unresolved decisions (Owner)".

| Id | Decision | Recommended default | Status |
|---|---|---|---|
| D-1 | Branch-limited roles see cases, invoices, arrivals, daily statistics and Dashboard figures only for their own branches (question 1) | Yes | **Approved (2026-12-08).** Not implemented yet (S3-B to S3-E) |
| D-2 | Staff may book at a branch they cannot change (question 2) | No, for every role except the Owner | **Approved (2026-12-08)** as: "No user except the Owner may create or move records into a branch they are not authorized to edit." View-only branch access gives no write or booking right. **Implemented locally by S3-A** (section 11) |
| D-3 | A branch sees invoices for appointments it delivered, even when the patient's home branch is elsewhere | Yes | **Approved (2026-12-08).** Not implemented yet (S3-D) |
| D-4 | Letters and case documents follow the patient's home branch, not the writer's clinic (the lists shrink and the timeline grows for branch users) | Yes | **Approved (2026-12-08).** Not implemented yet (S3-C) |
| D-5 | On a patient the user may see, notes written at another branch: keep hidden (today) or show read-only | Keep hidden (unchanged) | Open |
| D-6 | Cases of a patient found through the booking lookup (edit-level extra branch) are selectable for booking only | Yes, booking only | Open |
| D-7 | Dashboard occupancy: Owner whole customer, others their branches; zero-duty practitioners excluded and their bookings counted separately (question 4) | As stated | **Approved (2026-12-08).** Not implemented yet (S3-E) |
| D-8 | A Branch Manager's patient scope: managed clinics only (today) or managed plus assigned (as notes) | Managed plus assigned, for one rule everywhere | Open |
| D-9 | Patients with no home branch: who sees them? A production count is needed first (read-only, run by the Owner) | Owner and Branch Managers of the patient's `clinic` only, until each one is assigned | Open |
| D-10 | Owner all-branches Diary (question 5) | Not in S3; decide with P2 | **Decided (2026-12-08): No All Branches tab** ([P2 proposal](P2_DIARY_CALENDAR_OPTIMIZATION_PROPOSAL.md) Q1). Superseded (2026-12-08): "Open" |
| D-11 | Diary freshness window (question 6) | 30 seconds, refetch on focus, socket invalidation; with P2c after S3-F | **Decided (2026-12-09): as recommended**; arrivals keep the 30-second poll. Implemented locally in P2c, not committed. Superseded (2026-12-09): "Open" |
| D-12 | Persist the Practitioner's Diary filter (question 7) | Yes, per session; with P2 | **Decided (2026-12-09): yes, while signed in, for every role**; saved per user and branch, cleared for that user at sign-out. Implemented locally with P2, not committed. Superseded (2026-12-09): "Open" |
| D-13 | S4 role rules for invoices, revenue, financial and administration reports, and staff contacts (question 3) | The table in section 5, question 3; decided in S4 | Open |
| D-14 to D-17 | Visiting patients' cases in Diary flows; patient create and transfer; inactive branches; cross-branch primary practitioners | See the [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md) §9.2 | Open (added 2026-12-08) |

**Not decided here and not assumed:**
- production counts: patients without a home branch, multi-clinic Frontdesk users, Branch Managers with extra branches. **Update (2026-12-08):** the count-only query is written and validated locally; see the [S3-B patient case access proposal](SECURITY_S3B_PATIENT_CASE_ACCESS_PROPOSAL.md) §4. It has not been run on production;
- whether any customer relies today on branch users seeing other branches' invoices, letters or Dashboard figures.

Both should be confirmed by the Owner before S3-C, S3-D and S3-E.

---

## 11. S3-A outcome (2026-12-08)

**Status:** Fixed in the working tree and tested locally on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change, no RBAC configuration change.

**Policy implemented:** D-2, as approved: "No user except the Owner may create or move records into a branch they are not authorized to edit." A branch the user may edit = `get_diary_branch_ids(user, write=True)`: their own branches (home branch, active assignments, managed clinics) plus a Branch Manager's extra branches at Edit. The branch and reference checks run after the R-30 customer scope, never instead of it.

**RBAC (requirement "both RBAC permission and branch-edit authorization must pass"):** S3-A adds the branch check to every existing check and removes none. However, the Diary viewsets (`AppointmentViewSet`, `BlockAppointmentViewSet`, `CalendarNoteViewSet`) use only `IsAuthenticated`. The server does **not** check the Diary feature permission (`diary` none/view/edit) on writes today. That is why Finance (Diary "None") can create blocks and notes, and why Diary "View" is not read-only in a user's own branch (SEC-29, S4). S3-A does not change it, as instructed ("Do not change RBAC configuration"). Until S4, the server-side rule for Diary writes is: signed in, then the R-30 customer scope, then the S3-A branch rule.

### 11.1 Changes

**`backend/apps/accounts/utils/rbac.py`** (new helpers after `validate_diary_branch`):
- `require_diary_write_branch(user, clinic)`: 403 unless `clinic` is a branch the user may edit. The Owner always passes. A view-level extra branch gets "You have view-only access to this branch's Diary."; any other branch gets "You do not have permission to change this branch's Diary."
- `practitioner_works_in(practitioner, branch_ids)`: profile clinic, home clinic or an active assignment.
- `patient_bookable_in(patient, branch_ids)`: home branch in the list, no home branch yet, or an existing appointment in the list (rebooking a visiting client).
- `diary_write_reference_errors(user, patient=, practitioner=, location=)`: field errors (400). Empty for the Owner.

**`backend/apps/appointments/views.py`:**

| Path | Before | After |
|---|---|---|
| `DiaryBranchScopeMixin._check_diary_write_branch` (`:93`) | refused only view-level extra branches | `require_diary_write_branch` |
| `_check_diary_write_move` (`:103`, new) | — | on update, the current clinic and a new `clinic` must both be editable |
| `_check_diary_write_references` (`:109`, new) | — | patient, practitioner and location, only when the request sets or changes them |
| Appointment create / update (`perform_create`, `perform_update`) | create: view-only check; update: same | destination, move and references |
| `edit` action | none | appointment's branch plus a changed practitioner |
| `create_recurring` (`:1017`) | **no branch check at all** | branch plus patient and practitioner, before any row is written |
| `bulk_cancel` (`:544`) | `self.queryset.filter(id__in=…)`: **no scope at all**, any customer's appointment could be cancelled and its client emailed | the caller's customer (`user_customer_clinics`) and, for restricted users, the branches they may edit. Other ids are skipped silently, as before for unknown ids |
| Legacy `update_portal_booking` (`:732`; `/api/appointments/portal_bookings/<id>/update/`, not used by the frontend) | booking looked up by id with **no scope** | scoped to the caller's customer (404 otherwise), then the booking's branch must be editable |
| Block create (pre-check), `perform_create`, `perform_update` | view-only check; the pre-check looked up any `Clinic` id | destination and move. The pre-check looks up only the caller's customer's clinics, so a foreign id falls through to the serializer's 400 (no 403 existence oracle). Practitioners and selected users keep the serializer's `blockable_practitioner_ids` rule |
| Calendar note create / update | view-only check | destination, move and a set or changed practitioner |

**`backend/apps/patients/views.py`:** `PortalBookingAdminViewSet.update_status` (`/api/portal-bookings/<id>/update_status/`, the route the app uses; `:1425`) requires the booking's branch (or, with no branch, the portal link's clinic) to be editable before confirming, declining or cancelling.

**Unchanged on purpose:** status actions (`confirm`, `check_in`, `start`, `complete`, `cancel`) and deletes already load through the write-scoped `get_queryset`, so another branch's row answers 404. Services are one catalogue per customer and are not limited by branch. `send_bulk_reminders` is Owner-only.

**Test changed:** `apps/appointments/test_r30_cross_family_writes.py::test_branch_rules_inside_the_family_are_unchanged` pinned the old B-6 behaviour (Staff at X1 books at X2 → 201). It now expects 403 with no row written. The old expectation is marked Superseded (2026-12-08) in the test.

### 11.2 Role results (synthetic data)

Fixture: customer X (main clinic, branches B1 and B2, inactive B3) and customer Y. The test file is `backend/apps/appointments/test_s3a_diary_branch_writes.py` (27 tests).

| Actor | Own branch | Other branch of the customer | Main clinic | View-only extra branch | Edit extra branch | Another customer |
|---|---|---|---|---|---|---|
| Owner | — | create, move 200/201 (B1, B2, main; move into inactive B3 200) | 201 | — | — | 400 (R-30) |
| Staff at B1 | 201 | 403, nothing saved | 403 | — | — | 400 (R-30) |
| Multi-clinic Frontdesk (B1 and B2) | 201 at both | — | 403 | — | — | — |
| Branch Manager of B1, B2 extra at View | 201 | — | — | 403 (view-only message) | — | — |
| Branch Manager of main, B2 extra at Edit | — | — | — | — | 201 | — |
| Practitioner at B2 | 201 | 403 (create and move) | — | — | — | — |

Also covered:
- **References:** a client homed at B2 booked at B1 → 400 `patient`; the same client with an earlier B1 appointment → 201. A practitioner of B2 or the main clinic put on a B1 appointment (`edit`) or calendar note → 400 `practitioner`. The Owner may make the same change.
- **Clinic change on update:** `PATCH`/`PUT` with a new `clinic` → 403, nothing changed. A plain edit inside the branch still works, including on an older row that keeps a visiting client.
- **Recurring:** B2 → 403; a B2 client at B1 → 400; view-only → 403; B1 → both dates created.
- **Bulk cancel:** another branch's and another customer's ids are skipped, with no email; the caller's own is cancelled; the Owner cancels any branch of their own customer.
- **Blocks and notes:** create and move per role as in the table; a foreign customer's clinic → 400, not 403.
- **Portal bookings:** Staff at B1 on a B2 booking → 403, still pending, no appointment or client created; view-only → 403; own branch and Owner → 200. Legacy route: another customer → 404.
- **No side effects on refusal:** every refused request leaves the appointments, blocks, notes, portal bookings and client count exactly as before, and no booking confirmation, cancellation email or Diary socket event is sent.

### 11.3 Live updates (inspected, not changed; for S3-F)

**Update (2026-12-08): fixed by S3-F, section 12.** The table below describes the behaviour before S3-F. Superseded (2026-12-08): the "Recipients" column.

S3-A adds no new broadcast. Every authenticated write path that broadcasts now refuses a non-editable destination before it saves, and refused requests emit nothing (tested). The existing recipients are unchanged and still too wide (B-11):

| Event | Sent from | Payload | Recipients |
|---|---|---|---|
| `APPOINTMENT_CREATED` | appointment create, `create_recurring`, portal-booking confirmation (`patients/views.py` `_confirm_portal_booking`), public portal booking (`PublicPortalBookView`), public rebooking link (`PublicRebookingLinkView`) | the serialized appointment: client name and details, practitioner, service, times, status | group `clinic_<main clinic id>`: every connected user of the customer, all branches, whatever their Diary branches |
| `APPOINTMENT_UPDATED` | update, `edit`, `cancel`, `bulk_cancel`, status actions (`_emit_appointment_update`), public cancel link (`PublicAppointmentCancelView`) | the same | the same |
| `APPOINTMENT_DELETED` | appointment delete | `{"id": …}` | the same |
| `BLOCK_CREATED` / `BLOCK_UPDATED` / `BLOCK_DELETED` | block create, update, delete | the serialized block or `{"id": …}` | the same |
| `NOTE_CREATED` / `NOTE_UPDATED` / `NOTE_DELETED` | calendar-note create, update, delete | the serialized note or `{"id": …}` | the same |
| `OCCUPANCY_UPDATE` | appointment save (`signals.py`, after commit) | practitioner name, current client's name, service, start time, appointment id and status | group `occupancy_<main clinic id>`: every connected user of the customer |

The consumer (`apps/appointments/consumers.py`, `_resolve_clinic_group`) joins one group per user, from `user.clinic.main_clinic`. Fix: S3-F (per-branch groups, or filtering in the consumer). No notification redesign was done here.

### 11.4 Remaining branch-security findings (not fixed by S3-A)

- **B-2, B-3, B-4, B-5, B-8, B-10, B-11, B-12:** open, batches S3-B to S3-G (D-1, D-3, D-4 and D-7 are approved and wait for those batches).
- **Unscoped practitioner reads:** `available_slots` (`:840`) and `check_recurring_availability` (`:947`) load `Practitioner.objects.get(pk=…)` with no customer or branch scope. They return free slots (times only), not client data. Code-inspected; for S3-G or a small R-30 follow-up.
- **No server-side Diary feature permission:** Finance (Diary "None") creates blocks and calendar notes, and Diary "View" does not block writes in a user's own branch. A feature-permission gap (SEC-29, S4), not a branch gap. S3-A still limits these users to their own branches.
- **Portal bookings with no branch and no practitioner** fall back to the main clinic, so only users who may edit the main clinic (the Owner, its Branch Manager) can confirm them. Correct under D-2, but it may need a workflow note.
- **Moving into an inactive branch:** the Owner may do it (the customer boundary includes inactive branches), but the row then leaves the Diary, whose lists cover active branches only. Unchanged behaviour; worth a decision.
- **Users with no home branch and no assignment** cannot write anywhere. Consistent with them seeing no Diary.

### 11.5 Tests run

All from `backend/`, with `REDIS_URL=` (empty), `DB_NAME=pms_s5_scratch` (Django creates and drops `test_pms_s5_scratch`) and the in-memory email backend, one app per command:

| Command (`virt/bin/python manage.py test <label> --noinput`) | Result |
|---|---|
| `apps.appointments.test_s3a_diary_branch_writes` | 27 tests OK |
| same, on a scratch copy with the pre-S3-A code (HEAD plus the earlier uncommitted work, S3-A removed; `DB_NAME=pms_s5_scratch_head`) | 27 failures in 14 of 27 test methods (the other 13 are controls that already held: R-30 refusals, the view-only booking refusal, in-branch successes). The copy was deleted |
| `apps.appointments.test_r30_cross_family_writes` | 27 OK |
| `apps.appointments.test_s2_scope_dates` | 25 OK |
| `apps.appointments` | 109 OK |
| `apps.patients` | 161 OK |
| `apps.clinical_templates` | 95 OK |
| `apps.clinical_templates.test_s6_note_cross_customer` | 18 OK |
| `apps.clinical_templates.test_s6_followup_templates_broadcast` | 24 OK |
| `apps.clinical_templates.test_r29_archived_notes_scope` | 11 OK |
| `apps.billing` | 95 OK |
| `apps.letters` | 54 OK (1 expected failure, unchanged) |
| `apps.letters.test_s7_letters_cross_customer` | 27 OK (1 expected failure, unchanged) |
| `apps.records` | 35 OK |
| `apps.accounts` | 183 OK |
| `apps.common` | 35 OK |
| `apps.gateway` | 49 OK |
| `manage.py check` | no issues |
| `manage.py makemigrations --check --dry-run` | No changes detected |

Leftover test or scratch databases afterwards: 0. No production request was made and no production data was touched.

**Not done:** browser testing of the Diary as each role (how the screens show the new 403 and 400 answers was not checked), and production verification.

---

## 12. S3-F outcome (2026-12-08)

**Status:** Fixed in the working tree and tested locally on test databases with synthetic data. **Not committed, deployed or verified in production.** No migration, no frontend change, no RBAC configuration change. The WebSocket URLs, authentication (JWT `bearer` subprotocol) and message formats sent to the browser are unchanged.

**Rule:** a connected user receives an event only for a branch whose Diary they may open: `get_diary_branch_ids(user, write=False)` (own branches, plus a Branch Manager's extra branches at View **or** Edit), limited to the user's own customer. The Owner receives every clinic of their own customer, inactive branches included. Edit rights play no part (they decide writes, S3-A). This is the same branch rule as the Diary list (`AppointmentViewSet.get_queryset`), which is not limited per practitioner either.

### 12.1 Events protected

| Event | Emitted from | Payload (to the browser) | Before | After |
|---|---|---|---|---|
| `APPOINTMENT_CREATED` | appointment create, `create_recurring`, public online booking (`PublicPortalBookView`), public rebooking link | serialized appointment (client, practitioner, service, times, status) | `clinic_<main id>`: every user of the customer | `diary_branch_<appointment clinic>` |
| `APPOINTMENT_UPDATED` | update, `edit`, `cancel`, `bulk_cancel`, `confirm` / `check_in` / `start` / `complete`, public cancel link | same | same | same branch group. **On a move**, the old branch gets only `APPOINTMENT_DELETED` `{"id", "clinic"}` |
| `APPOINTMENT_DELETED` | appointment delete | `{"id", "clinic"}` | same | branch group |
| `BLOCK_CREATED` / `BLOCK_UPDATED` / `BLOCK_DELETED` | block create, update, delete | serialized block or `{"id", "clinic"}` | same | branch group; a move sends only `BLOCK_DELETED` to the old branch |
| `NOTE_CREATED` / `NOTE_UPDATED` / `NOTE_DELETED` | calendar-note create, update, delete | serialized note or `{"id", "clinic"}` | same | branch group; a move sends only `NOTE_DELETED` to the old branch |
| `PATIENT_CREATED` | online-booking confirmation that creates a client (`_confirm_portal_booking`) | `{"id", "clinic"}` | same | the booking's branch group |
| `OCCUPANCY_UPDATE` | appointment save, post_save signal after commit | practitioner, current client name, service, start time, appointment id and status | `occupancy_<main id>`: every user of the customer | `occupancy_branch_<appointment clinic>` |
| Notification `notification.new` (new booking, online booking, new client, daily summary; background task included) | `create_notification` without a recipient | notification with client and practitioner names | every active user of the customer (B-13) | only users whose **notification list** shows it (same rule as `NotificationViewSet.get_queryset`) |

Not changed: `communication.updated` (communication-log updates) still goes to every user of the customer, because the communication-log list itself is customer-wide (section 12.5). Chat, presence and `permissions.updated` are per user or per conversation and carry no branch scheduling data.

### 12.2 How it works

- `apps/appointments/calendar_events.py`: `emit_calendar_event(clinic_id, event, data, previous_clinic_id=None)` sends to `diary_branch_<clinic_id>`, the record's own branch, after the transaction commits (`transaction.on_commit`; a rolled-back write sends nothing). The unused `get_main_clinic_id` was removed.
- `apps/appointments/occupancy_events.py`: `occupancy_branch_<clinic_id>`.
- `apps/appointments/live_access.py` (new):
  - `live_update_branch_ids(user_id)`: the branch set, read fresh from the database;
  - `BranchScopedConsumerMixin`, used by `CalendarConsumer` and `OccupancyConsumer`: on connect they join one group per branch plus a private control group `live_access_<user id>`;
  - access-change receivers.
- Every event also carries its branch id inside the channel message (never sent to the browser). The consumer delivers it only if that branch is in its current set. This covers messages already queued when a group was left.
- **Access changes while connected:**
  - These changes send `live_access_changed` to the user's control group after commit:
    - assignment rows (`UserBranchAccess`) saved or deleted;
    - extra Diary branches added, removed or cleared;
    - the "Other Branches' Diary" level changed (`FeaturePermission` `diary_other_branches`; all members of the group);
    - user saves touching role, roles, home clinic, branch, permission group, active or deleted state;
    - user deletion;
    - `_clear_managed_branches`;
    - `emit_permissions_updated`.
  - The socket then reloads its branches, leaves lost groups and joins new ones. A deactivated or deleted user is disconnected (close code 4001).
  - **Fallback:** before delivering an event, a socket whose last check is older than `LIVE_ACCESS_REVALIDATE_SECONDS` (60) reloads its branches first. This catches changes made with queryset `update()` or scripts, which send no signal. No access result is cached across sockets or kept longer than that window.
- **Notifications:** `notification_push_recipient_ids` (`notification_service.py`) applies the list's rule in at most four queries, whatever the number of users. A test compares the push with `GET /api/notifications/` for every user.
- **Frontend:** unchanged. On a move it receives `*_DELETED` for the old branch, which it already handles by id.

### 12.3 Recipients (synthetic data)

| Branch of the event | Receives | Does not receive |
|---|---|---|
| X main clinic | Owner X, Branch Manager of main (B2 extra at Edit) | Staff B1, Frontdesk, BM of B1, Practitioner B2, customer Y |
| X branch B1 | Owner X, Staff B1, Frontdesk (B1 and B2), Branch Manager of B1 | BM of main, Practitioner B2, customer Y |
| X branch B2 | Owner X, Frontdesk, BM of B1 (B2 extra at **View**), BM of main (B2 extra at **Edit**), Practitioner B2 | Staff B1, customer Y |
| X branch B3 (no one assigned) | Owner X | everyone else |
| Y main clinic | Owner Y, Staff Y | every user of X |

Each recipient gets exactly one copy of each event; the Owner, who is in every branch group, gets no duplicates.

### 12.4 Tests

New file `backend/apps/appointments/test_s3f_live_update_branches.py` (20 tests: 16 written with the change, 4 added in verification). It runs real sockets through `config.asgi` (JWT middleware, `bearer` subprotocol) on the in-memory channel layer, with real JWTs and synthetic customers X and Y.
- **Routing:**
  - the recipient table above, for every calendar event type;
  - occupancy for every branch;
  - moves (the old branch receives only the id);
  - one copy per recipient.
- **Real API writes as the Owner, Staff B1, Practitioner B2 and Owner Y:**
  - appointment create, move B1→B2, `confirm`, `check_in`, `cancel`, delete;
  - block create, move, delete;
  - note create, move, delete;
  - customer Y booking.
  Each event reaches only its branch's users.
- **Payloads:** a B2 client's name never reaches Staff B1 or customer Y on the calendar or occupancy socket.
- **Refused writes** (S3-A 403, R-30 400) send nothing on any calendar or occupancy socket.
- **Access changes while connected:**
  - an extra branch removed;
  - "Other Branches' Diary" lowered to None;
  - an assignment deactivated;
  - a home branch changed;
  - a new assignment granted;
  - a user deactivated (both sockets closed with 4001);
  - a queryset `update()` caught by the re-check;
  - a stray assignment row pointing at another customer's clinic, which grants nothing.
- **Notifications:** the push equals the notification list, user by user, for six notifications. Five are in X: B1; B2 about Practitioner B2; B2 about another practitioner; main; B3. One is in Y.
- **Query counts:** pinned (section 12.6).

**Before S3-F (same tests on a scratch copy with the pre-S3-F code; the routing and query tests need the new functions and were not run there):**
- `RealWriteTests`: 2 of 3 failed. Staff B1 received a B2 appointment's events with the client's name, and the main clinic's Branch Manager received B1's events. The refused-writes test passed, because S3-A already blocks those writes.
- `OccupancyRoutingTests`: failed for every branch (Staff B1 received every branch's occupancy).
- `NotificationPushTests`: 5 of 6 cases failed (pushed to users whose list hides the notification). The customer-Y case passed: the old groups were per customer, so nothing crossed customers.

**Verification run (2026-12-08):** from `backend/`, with `REDIS_URL=` empty and the in-memory email backend, one app per command (`virt/bin/python manage.py test <label> --noinput`):

| Suite | Result |
|---|---|
| `apps.appointments.test_s3f_live_update_branches` (final code, `DB_NAME=pms_s3f_verify`) | **20 tests, passed** (16 first-pass tests plus 4 verification tests: role change, client subscription attempts, reconnect after revoke and grant, deactivated user reconnect) |
| `apps.appointments` (final code; includes S3-F, S3-A, R-30 and S2) | 129, passed |
| `apps.appointments.test_s3a_diary_branch_writes` | 27, passed |
| `apps.appointments.test_r30_cross_family_writes` | 27, passed |
| `apps.appointments.test_s2_scope_dates` | 25, passed |
| `apps.patients` | 161, passed |
| `apps.messages` (presence socket; final code) | 4, passed |
| `apps.records` (R-27) | 35, passed |
| `apps.accounts` | 183, passed |
| `apps.clinical_templates` | 95, passed |
| `apps.clinical_templates.test_s6_note_cross_customer` | 18, passed |
| `apps.clinical_templates.test_s6_followup_templates_broadcast` | 24, passed |
| `apps.clinical_templates.test_r29_archived_notes_scope` (R-29) | 11, passed |
| `apps.billing` (S5) | 95, passed |
| `apps.letters` | 54, passed (1 expected failure, unchanged) |
| `apps.letters.test_s7_letters_cross_customer` (S7) | 27, passed (1 expected failure, unchanged) |
| `apps.common` | 35, passed |
| `apps.gateway` | 49, passed |
| `apps.notifications` | 0 tests: the app has only an empty `tests.py` stub. The push is covered by the S3-F file |
| `manage.py check` | no issues |
| `manage.py makemigrations --check --dry-run` | No changes detected |

Leftover test or scratch databases: 0. The full regression (`DB_NAME=pms_s5_scratch`) started before two non-behavioural edits: the unused `get_main_clinic_id` was removed and a docstring was corrected. The S3-F file, `apps.appointments`, `apps.messages` and `check` were therefore run again on the final code (results above). Nothing failed or was skipped.

**Scenario coverage:**

| Scenario | Status |
|---|---|
| Every event type in §11.3: appointment, block and note created / updated / deleted, `PATIENT_CREATED`, `OCCUPANCY_UPDATE`, notification push | Passed (routing per type; notification push compared with the list) |
| Owner: main clinic and every branch (including B3, which has no assigned users), never customer Y | Passed |
| Staff: own branch only | Passed |
| Frontdesk at two branches: both, not others | Passed |
| Branch Manager: own branch plus View extra branch, and own plus Edit extra branch; not unassigned branches | Passed |
| Practitioner: own branch only | Passed |
| No cross-customer delivery (including a stray assignment row to the other customer's clinic) | Passed |
| Unauthorized users receive no payload (B2 client name never reaches Staff B1 or customer Y) | Passed |
| Duplicates: one copy per recipient, the Owner included | Passed |
| Extra branch removed / "Other Branches' Diary" lowered / assignment deactivated / home branch changed / role changed (Branch Manager to Staff) while connected | Passed |
| Access granted while connected | Passed (starts after the socket processes the change; see 12.5) |
| Change that bypasses signals (queryset `update()`) | Passed (caught by the re-check; tested with the window set to 0 seconds; the real window of 60 seconds is not timed in a test) |
| Client messages trying to join other branches' groups | Passed (the consumers act only on `ping`; groups are chosen by the server) |
| Disconnect and reconnect after revoke and after grant; deactivated user reconnecting (4001) | Passed |
| Deactivated user while connected: both sockets closed (4001) | Passed |
| Refused writes (S3-A 403, R-30 400) broadcast nothing | Passed |
| Emitters called through their own endpoint in tests: create, move, `confirm`, `check_in`, `cancel`, delete; block and note create, move, delete | Passed |
| Emitters not called through their endpoint: `edit`, `start`, `complete`, `bulk_cancel`, `create_recurring`, the public online booking, rebooking and cancel links, portal confirmation (`PATIENT_CREATED`), the daily-summary task | **Not tested end to end.** Code-inspected: each passes the record's branch to the same tested function |
| Redis channel layer (production) | **Not tested** (in-memory layer only) |
| Browser check, two browsers per role | **Not tested** |
| Production | **Verification pending** (not committed or deployed) |

### 12.5 Remaining findings and limits

- **Communication-log updates (B-13 follow-up, open):** `communication.updated` goes to every user of the customer, and `/api/communication-logs/` is customer-wide too. Narrowing only the push would protect nothing, so it waits for a read-rule decision (S3-C / S3-G).
- **Dashboard occupancy (S3-E):** the `live_occupancy` snapshot still covers the whole customer (B-8), but live updates now arrive only for the user's branches. Until S3-E narrows the snapshot (D-7), a branch-limited user's Dashboard shows other branches' practitioners without live updates; a page reload refreshes them.
- **Grants take effect a moment later:** a revoked branch stops at once, because every event is re-checked. A newly granted branch starts when the socket processes the change notice; an event in that instant is not delivered. The Diary's own fetch covers it.
- **Changes that bypass signals** (queryset `update()`, `sync_permission_groups`) are caught within 60 seconds, at the next event.
- **Socket lifetime:** a socket stays open after its access token expires; authentication is checked at connect. Deactivation and deletion now close it. Unchanged otherwise (pre-existing).
- **Two notification rules:** the notification list (and now the push) uses managed clinics for a Branch Manager and the home branch for everyone else. The Diary uses the wider Diary read list. Multi-clinic Frontdesk and Branch Manager extra branches therefore get Diary events but not notifications for those branches. This is unchanged and belongs to B-12 / S3-G.
- **Diary feature permission:** sockets do not check the `diary` feature level (none/view/edit), just as the Diary list does not (SEC-29, S4).

### 12.6 Query overhead

| Step | Database queries |
|---|---|
| Socket connect (`live_update_branch_ids`) | Owner 2; Staff, Frontdesk, Practitioner 3; Branch Manager 6 |
| Calendar broadcast (`emit_calendar_event`) | 0, measured (one channel-layer send per branch group; a move sends two). Serializing the record for the payload is unchanged and not counted here |
| Event delivery to each recipient | 0 by design: a set lookup in memory. One reload (2 to 6 queries) per socket at most every 60 seconds, and after an access change. Not measured under load (no load test, by instruction) |
| Notification push recipients | 4, constant in the number of users (tested with 10 extra users). Each candidate user is evaluated in Python from those 4 queries (the family's active users), not by one query per user |
| Occupancy broadcast | not measured; S3-F adds no query to it (the group comes from `appt.clinic_id`; the related names it reads are unchanged) |

Recipients are not evaluated one by one: the channel layer fans each event out to the members of one branch group. Frames to the browser keep their previous fields; the branch id used for the check is not forwarded.

## 13. S3-B arrivals and statistics outcome (2026-12-09)

**Status:** Implemented in the working tree and tested locally on synthetic data. Not committed, deployed or production-verified. The final completion brief calls this part "S3-D, Diary portion".

- **Arrivals (B-4):** `today_arrivals` keeps the Owner's whole family. Everyone else gets only `get_diary_branch_ids(user, write=False)`: own branches plus a Branch Manager's extra branches at View or Edit. Cancelled appointments are left out too (O-5). The payload (15 fields), the 5 queries and the 30-second poll are unchanged.
- **Daily statistics (B-5):** `daily_stats` calls `validate_diary_branch(user, branch, write=False)` after the S2 customer check. The result is 403 for another branch of the customer, and 404 for another customer, as before.
- **Not changed:** the Dashboard (S3-E), cases (S3-C), billing (S3-D) and S3-G stay documented exceptions. SEC-29 / S4 is unchanged.
- **Tests:** `test_final_diary_hardening.ArrivalsTests` (5) passed; 2 of them fail with the filter removed. Live stack with two workers on Redis: Owner 3 branches, Staff Branch 1 only Branch 1, Branch Manager Branch 1 and Branch 2; statistics 200, 403 and 404 as expected. Browser: each user's arrivals panel shows only their rows. See the [readiness report](P2_PRODUCTION_READINESS_REPORT.md) §6.
- Superseded (2026-12-09): B-4 and B-5 among the exceptions the Owner accepted for the release.
