# S3-B: Patient Cases and Branch Visibility — Readiness Proposal

**Status:** Proposed (readiness audit, 2026-12-08). Analysis only. No application code, RBAC, branch permission, migration or data was changed. Nothing here is implemented.

**Waiting for:**
1. the Owner's review of the decisions in section 9;
2. the production counts from section 4, run by the Owner.

Implementation starts only after both.

**Parent documents:**
- [S3 branch access proposal](SECURITY_S3_BRANCH_ACCESS_PROPOSAL.md): decisions D-1 to D-13, batches S3-0 to S3-G, findings B-2 and B-12.
- [Core workflow audit](CORE_WORKFLOW_PERFORMANCE_SECURITY_AUDIT.md) §14: R-30, S2, S5 to S7, S3-A and S3-F.
- [Project status and roadmap](PROJECT_STATUS_AND_ROADMAP.md): SEC-28 and R-31.

**Naming conflict (flagged, not changed).** The Owner's brief calls this work "S3-B". In the main S3 proposal (§7):
- **S3-B** is arrivals and daily statistics (B-4, B-5);
- patient cases are part of **S3-C** (B-2, with letters, case documents, attachments and the timeline, B-10).

This document uses "S3-B (patient cases)" as the brief asks. The main proposal is not renumbered; it links here from S3-C. The Owner picks the final label (section 9, N-1).

**Evidence labels:**

| Label | Meaning |
|---|---|
| Code-inspected | Read in the source; not executed |
| Scratch-tested | Reproduced on a disposable local database with synthetic data, then dropped |
| Owner-confirmed | Needs the Owner's production counts or a decision |

---

## 1. Current implementation and confirmed findings

### 1.1 How patient visibility works today (Code-inspected)

**`PatientViewSet.get_queryset`** (`backend/apps/patients/views.py:267-316`) works in two steps.

**Customer:** `Patient.clinic` must be in `main_clinic.get_all_branches()`, which lists **active, non-deleted** clinics only.

**Branch:** for every role except the Owner, `home_branch_id` must be in:

| Role | Branches used for patients |
|---|---|
| Owner | none applied (the whole family) |
| Branch Manager | `user.get_managed_branches()`: clinics with an `is_managed` row, deleted clinics excluded, **inactive clinics included** |
| Staff (Frontdesk), Finance, Practitioner, Read-only | `get_assigned_branch_ids(user)` (active rows plus managed rows); if empty, `[user.clinic_branch_id]` |

**The same rule exists in three copies:**
- `PatientViewSet.get_queryset` (inline);
- `outcomes/services.py:195` `visible_patients(user)`, used for outcome measures;
- `patients/services/package_service.py:43` `visible_branch_ids(user)`, used for Private Package Sessions and package billing. Its docstring says it mirrors the patient list.

S3-B reuses this rule (section 5). It does not create a new one.

**Not used for patients:**
- **Extra Diary branches** (`User.extra_diary_branches`, View or Edit): Diary only.
- **Booking lookup** (`BookingPatientLookupView`, `patients/views.py:2407`): needs Diary **write** on the branch. It returns name, number, date of birth and the **OPEN case titles** of that branch's patients, for booking only. This is the D-6 path.

**Patients with no home branch:**
- invisible to every role except the Owner, because `home_branch_id IN (...)` never matches NULL;
- the `?branch=` filter on the patient list already treats them as belonging to `Patient.clinic` (`views.py:300-302`);
- so do the branch patient count (`clinics/serializers.py:33`), notification branch checks (`notifications/views.py:303`) and the letterhead branch (`letters/services.py:225`).

**Writers of `home_branch`:**

| Path | What it sets |
|---|---|
| Portal booking (`views.py:90-92`) | the booking branch |
| Manual create (`perform_create`, `:488-497`) and import (`:646-651`) | when the request has none: the user's `clinic_branch`, else the first managed branch, else the first assignment row. An Owner with no home branch, managed rows or assignments leaves it **NULL** |
| The first Diary booking (`appointments/views.py:260-263`) | fills a NULL with the appointment's clinic |
| `backfill_patient_branches` management command | earliest appointment's clinic. It exists, but it is not known whether it was ever run on production |

**Patient edit:** `PatientSerializer` limits `clinic` and `home_branch` to the caller's **customer** only (R-30, `serializers.py:36-43`). No view checks the branch. A branch-limited user can therefore:
- create a patient in any branch of the family;
- move a visible patient to any other branch.

The patient then disappears from their own list. This is finding **B-14** below.

### 1.2 How patient cases work today (Code-inspected, then Scratch-tested)

**`PatientCaseViewSet`** (`patients/views.py:2192-2329`), routed at `/api/patient-cases/`:
- **Permissions:** `IsAuthenticated` only. The `client_cases` feature permission exists (Frontdesk default `view`) but is **not enforced** on the server. That is an S4 (RBAC) item; S3-B does not change it.
- **Queryset:** `PatientCase.objects.filter(patient__clinic_id__in=<active family clinics>)`. This is customer-scoped with **no branch scope**.
- **Filters:** `patient`, `status` and `is_archived`. `?patient=<id>` works for any patient of the customer.
- **Actions, all through `get_object()` and so with no branch check:** retrieve, `PATCH`/`PUT`, `archive`, `restore`, `payment-summary`, `deletion_impact` and `session_logs`.
- **`destroy`:** refused for everyone (`CASE_HARD_DELETE_ROLES = ()`, `:2189`). The role check runs before `get_object()`.
- **Serializer:** `PatientCaseSerializer` (`serializers.py:793-835`). `patient` and `primary_practitioner` are writable and limited to the caller's customer (R-30). A case can be **created on, or moved to,** any patient of the customer.

**Scratch-tested (2026-12-08, `pms_s3b_scratch`, dropped afterwards).** The actor is a Staff user whose home branch is B1. The target is a synthetic patient whose home branch is B2.

| Request | Result |
|---|---|
| Patient list contains the B2 patient | No |
| `GET /api/patients/<B2 patient>/` | 404 (correct) |
| `GET /api/patient-cases/` contains the B2 case | **Yes** |
| `GET /api/patient-cases/?patient=<B2 patient>` | **1 case returned** |
| `GET /api/patient-cases/<B2 case>/` | **200** |
| `payment-summary`, `deletion_impact`, `session_logs` | **200** each |
| `PATCH` the B2 case (`alert_notes`) | **200, persisted** |
| `POST …/archive/` on the B2 case | **200, archived** |
| `POST /api/patient-cases/` with the B2 patient | **201, persisted** |
| `PATCH` an own B1 case with `patient` = the B2 patient | **200, moved** |
| `DELETE` the B2 case | 403 (refused for every role) |

### 1.3 Confirmed and new findings

| ID | Finding | Evidence | Severity |
|---|---|---|---|
| **B-2** (existing) | Case IDOR/BOLA inside the customer: every non-Owner role can list, read, edit, archive and restore any case of the customer. Case ids are sequential. The patient-detail 404 does not protect the case | Scratch-tested (above); first reproduced 2026-12-08 in the S3 probe | High |
| **B-2a** (new detail) | Case **writes** cross branches: create on another branch's patient, and move an own case onto another branch's patient. Both persisted | Scratch-tested | High |
| **B-2b** (new detail) | `payment-summary` reads invoice totals and payments of another branch's case. This is billing data, also part of B-3 / S3-D | Scratch-tested (200) | Medium |
| **B-14** (new) | Patient create and edit accept any `home_branch` in the customer. A branch-limited user can register a patient in, or move one to, a branch they cannot see. This breaks D-2 ("no user except the Owner may create or move records into a branch they are not authorized to edit") for patients | Code-inspected | Medium |
| **B-15** (new) | **Inactive branches are handled inconsistently.** The patient and case querysets hide records whose `Patient.clinic` is an inactive branch, even from the Owner. Writes still accept them (R-30 uses all customer clinics). Branch Managers keep managed inactive clinics, but `get_all_branches()` drops them | Code-inspected | Low |
| B-12 (existing, part 1) | Branch Manager patient scope is managed clinics only; notes and the timeline use managed plus assigned (D-8) | Code-inspected | Low |
| B-12 (existing, part 2) | Patients without a home branch are invisible to all branch-limited roles (D-9) | Code-inspected; count in section 4 | Unknown until H1 |

**Not affected (Code-inspected):**
- **Patient detail, `activity_timeline` and consent-document case linking** (`views.py:886-926`): they go through the branch-scoped patient queryset.
- **Case references from other resources** (appointments, template notes, letters, case documents, invoices, outcome assessments): each already requires the case to belong to the record's patient (`appointments/serializers.py:44`, `clinical_templates/serializers.py:274`, `letters/serializers.py:111`, `records/serializers.py:126`, `billing/serializers.py:51`, `outcomes/views.py:201`). Branch scope for those resources is S3-C/S3-D, not S3-B.
- **Merge:** `_merge_patients_in_customer` (`views.py:2331`) and `PatientMergeService._validate_merge` keep merges inside one customer. Merges are not branch-checked (section 3.5).
- **Customer isolation:** no path crossed customers in the probe. R-30's `customer_cases` and `customer_patients` scopes hold.

---

## 2. Approved policy interpretation

Approved: D-1 (2026-12-08), D-2 (2026-12-08). The brief for this audit adds: the Owner has the full family; other roles follow branch scope and existing role rules; the home branch is the primary basis; customer isolation is always enforced; view must not grant edit.

**Interpretation proposed for cases:**

1. **Customer first.** The existing R-30 customer scope stays the outer filter on every path. S3-B adds a branch filter inside it, never instead of it.
2. **Owner:** every case of the family, as today. No new restriction. This includes inactive branches if B-15 option (b) is chosen; see section 3.3.
3. **Other roles:** a case is visible when its **patient** is visible under the existing patient rule (section 1.1). A case belongs to its patient, so the patient's home branch decides. The branch that wrote the case and the practitioner's branch do not.
4. **Roles keep their existing rules.** The Branch Manager stays on managed clinics (until D-8). Staff, Finance, Practitioner and Read-only stay on active assignments, else the home branch. S3-B does not change which features a role may use (S4).
5. **View never grants edit:**
   - a branch that gives only Diary **view** (a Branch Manager's extra branch at View) never allows a case write;
   - a read-only exception for Diary flows (D-14, section 3.4) gives **read** only;
   - case writes need the patient to be in the user's own patient branches, or (create only, D-14) bookable at a Diary **write** branch, the same rule S3-A applies to appointments.
6. **Unauthorized ids look like unknown ids:**
   - list: excluded;
   - detail and actions: 404;
   - writes naming a foreign patient: 400 with the existing R-30 "does not exist" error.

   The response must not reveal whether a case exists at another branch.

---

## 3. Home-branch analysis

### 3.1 Is the home branch the right anchor?

**Yes (recommended).** Each alternative has a problem:
- **`Patient.clinic`** is the main clinic for most patients (D-4 analysis), so it says nothing about the branch.
- **The case's writer** is not recorded on the case.
- **The practitioner's branch** changes when the practitioner moves, and practitioners work across branches (count F6).
- **The appointment's branch** varies from visit to visit (count C4).

The home branch is what the patient list, outcomes and packages already use. Cases following it means a user sees a case exactly when they see its patient.

### 3.2 Patients without a home branch (D-9; not decided here)

Today these patients are visible to the Owner only, and so are their cases once S3-B ships. Count H1 (section 4) says how many there are; H4 says how many have cases.

| Option | Who sees the patient and cases | Pros | Cons |
|---|---|---|---|
| **A. Owner only** (today's patient rule, unchanged) | Owner | No change; safest | Branch staff cannot see these patients at all, even at the main clinic. Their cases become unreachable for non-Owners after S3-B (today they are reachable through the IDOR) |
| **B. Fall back to `Patient.clinic`** (effective branch = `home_branch`, else `clinic`) | Owner, plus users whose branches include the patient's `clinic`. Usually the main clinic: its Branch Manager and staff assigned to it | Already used by the patient `?branch=` filter, branch counts, notifications and letterheads, so one rule everywhere. Matches the D-9 recommendation ("Owner and Branch Managers of the patient's clinic"). No data change | Changes the patient list too, so main-clinic users start seeing these patients. A patient registered at a branch (H3) goes to that branch, which is correct |
| **C. Fall back to the first appointment's clinic**, computed per request | As B, but by visit history | Follows real activity | A subquery on every list; the result changes when appointments are deleted or moved; no other code uses it |
| **D. Backfill once**, then keep the rule strict | Whoever the backfill assigns | Removes the problem at the source; `backfill_patient_branches` already exists (earliest appointment's clinic) | A **production data change**: needs Owner approval and its own rollback note. Patients with no appointments (H1 minus H5) stay NULL, so A, B or C is still needed for them |

**Recommendation: B, applied in one place** (the shared helper, section 5.1), so patients, cases, outcomes and packages all change together.
- If H1 is small, B can ship with S3-B.
- If H1 is large, D first (approved separately), then B for the rest.
- **Not** A alone if H4 > 0, because branch staff would lose access to cases they use today.

**Required regardless of the option:**
- an Owner-visible "no home branch" filter, so the Owner can assign these patients (a separate small UI item);
- B-14, so new patients get a branch the user may use (section 5.4).

### 3.3 Inactive branches (B-15)

**Today:**
- Patients **registered at** an inactive branch (`Patient.clinic`, count H8) and their cases (C3) are hidden from everyone, the Owner included.
- Patients whose **home branch** is inactive (H7) remain visible to:
  - the Owner;
  - that branch's Branch Manager (managed rows ignore `is_active`);
  - staff with an active assignment row there.

**Options:**
- **(a) Keep as today.** S3-B reuses the same customer filter (active clinics), so nothing new is hidden or shown.
- **(b) Owner sees inactive branches too.** Change the customer filter to `user_customer_clinics` (R-30's, inactive included), the same as the write side.

**Recommendation: (a) for S3-B.** Record H7 and H8. If H8 > 0, decide (b) separately (D-16): it changes what the Owner sees.

Writes into an inactive branch are already refused by S3-A for the Diary. Case writes follow the patient, so no new branch-target check is needed.

### 3.4 Visiting patients: cases in Diary flows (D-14, new; extends D-6)

The frontend loads cases with `GET /api/patient-cases/?patient=<id>` in several places:
- **Appointment details:** `AppointmentView.tsx:885`, `:1450`.
- **Case resolution:** `AppointmentCaseResolution.tsx:36`, plus case **create** at `:75`.
- **Invoice generation:** `generateNewInvoice.tsx:142`.
- **New appointment:** `AppointmentModal.tsx:212`, plus inline case **create** at `:334`.
- **New clinical note:** `CreateClinicalNoteModal.tsx:107`.

When the patient's home branch is not one of the user's branches, but the appointment is at their Diary branch (count C6), a strict patient-anchored rule returns an empty case list. These screens would then show "no case", and the case-resolution and inline-create flows would fail with 400.

The booking modal already avoids this for lookup patients: it uses `lookupCases` from the booking lookup. The other screens do not.

**Options:**
- **(i) Strict.** Cases only for branch-visible patients; the Diary case screens break for visiting patients. Not recommended.
- **(ii) Read exception, Diary-reachable patients.** For a patient with a non-deleted appointment at one of the user's Diary **read** branches:
  - the case list and detail are readable;
  - no `PATCH`, archive or restore.

  Case **create** is allowed only when the patient is bookable at a Diary **write** branch, using `patient_bookable_in` from S3-A, which already allows booking a visiting patient.
- **(iii) Read exception limited to cases linked to such appointments.** Narrower, but the user cannot pick another open case of the patient, which booking and rebooking need.

**Recommendation: (ii).** It is the same reach S3-A already gives for appointment writes, so S3-B does not widen anything. It keeps view separate from edit and covers D-6. The cost is one `EXISTS` subquery on appointments, indexed on patient and clinic.

### 3.5 Cross-branch practitioners, merges and transfers

**Primary practitioner on another branch:**
- Today any practitioner of the customer is allowed (R-30). Count C5 shows how common it is.
- **Recommendation: keep allowing it.** A case follows the patient, and practitioners legitimately work across branches (F6).
- Practitioner visibility of the case comes from the practitioner's own patient branches, not from being the primary practitioner.
- Whether a practitioner should see cases where they are primary but the patient is outside their branches is a **policy question (D-17)**. Default: no, consistent with the patient list.

**Merge:**
- The primary patient keeps its home branch; the duplicate's cases move to it (`merge_service.py:80`). Cases therefore follow the surviving patient's home branch.
- Merges are customer-checked only, so a branch-limited user can merge a patient they cannot see. **Recommendation:** require both patients to be branch-visible for non-Owners, in the same S3-B batch. It is one check in `_merge_patients_in_customer`, and it reuses the helper.

**Branch transfer (patient `home_branch` changed):**
- Cases move with the patient automatically, because the rule is evaluated per request, not stored.
- The old branch loses access immediately, and the new branch gains it.
- Restricting **who may transfer** is B-14 (section 5.4).

---

## 4. Production count query and instructions

### 4.1 What it is

- **29 `SELECT COUNT(*)` queries**, run inside a transaction set to `READ ONLY` and rolled back at the end.
- Each line prints a label and a number. No names, emails, phones, ids or other row data are printed.
- There is no `INSERT`, `UPDATE`, `DELETE` or schema change.
- It is the same form as the audit's §14.1 check.

**Not run against production by Claude.**

### 4.2 Validated locally (2026-12-08)

All runs used a disposable scratch database, `pms_s3b_scratch` (created, migrated, then dropped; `REDIS_URL` empty). The exact `python manage.py shell <<'PY' … PY` block below was used.

1. **Empty, migrated database:** all 29 lines printed 0, then "Done. Nothing was written."
2. **Synthetic seed** (two customers; inactive branch B3; legacy `ADMIN_ASSISTANT` Branch Manager row; deactivated user; deleted, archived and merged patients): every line printed the expected value.

   | Lines | Values |
   |---|---|
   | H1–H8 | 4, 2, 1, 1, 1, 2, 2, 1 |
   | F1–F6 | 5, 1, 2, 1, 1, 1 |
   | M1–M9 | 8, 1, 1, 1, 1, 1, 3, 1, 1 |
   | C1–C6 | 4, 1, 1, 1, 1, 1 |

3. **Cross-check with the application's own helpers** (`is_branch_manager`, `is_owner`, `get_managed_branches`, `get_assigned_branch_ids`) on the same seed. M1 = 8, M2 = 1, M3 = 1, F1 = 5, F2 = 1 and F4 = 1 all agree with the SQL.
4. **Write refusal:** in the same transaction mode, an `UPDATE` was refused by PostgreSQL ("cannot execute UPDATE in a read-only transaction").

### 4.3 How to run it (Render)

1. Open the Render dashboard, then the backend web service, then the **Shell** tab.
2. Type `ls manage.py`. If it is not found, type `cd backend` and try again.
3. Paste the whole block below, from `python manage.py shell <<'PY'` to the final `PY`, and press Enter.
4. **Expected output:**
   - an "objects imported automatically" line from Django;
   - "S3-B readiness: counts only, read-only transaction";
   - 29 lines that each end in a number;
   - "Done. Nothing was written."
5. Copy the 29 lines (labels and numbers only) into your reply or the release note. Don't paste anything else from the shell.

If any line shows an error instead of a number, stop and report the label. Don't edit the query in the shell.

```bash
python manage.py shell <<'PY'
from django.db import connection, transaction

BASE = """WITH RECURSIVE fam(id, root) AS (
  SELECT id, id FROM clinics WHERE parent_clinic_id IS NULL
  UNION ALL
  SELECT c.id, f.root FROM clinics c JOIN fam f ON c.parent_clinic_id = f.id
),
ur AS (
  SELECT u.id, u.clinic_branch_id, u.permission_group_id,
         CASE WHEN jsonb_typeof(u.roles) = 'array' AND jsonb_array_length(u.roles) > 0
              THEN u.roles ELSE jsonb_build_array(u.role) END AS r
  FROM users u
  WHERE u.is_active AND NOT u.is_deleted AND NOT COALESCE(u.is_permanently_deleted, FALSE)
),
ru AS (
  SELECT id, clinic_branch_id, permission_group_id,
         (r @> '["OWNER"]' OR r @> '["ADMIN"]') AS is_owner,
         (r @> '["BRANCH_MANAGER"]' OR r @> '["ADMIN_ASSISTANT"]') AS is_bm,
         r @> '["STAFF"]' AS is_staff_role,
         r @> '["FINANCE"]' AS is_finance,
         r @> '["PRACTITIONER"]' AS is_pract
  FROM ur
),
plain AS (
  SELECT * FROM ru WHERE NOT is_owner AND NOT is_bm
),
bm AS (
  SELECT * FROM ru WHERE is_bm AND NOT is_owner
),
work AS (
  SELECT x.user_id, x.branch_id FROM user_branch_access x WHERE x.is_active
),
managed AS (
  SELECT x.user_id, x.branch_id FROM user_branch_access x JOIN clinics c ON c.id = x.branch_id
  WHERE x.is_managed AND NOT c.is_deleted
),
np AS (
  SELECT p.* FROM patients p WHERE NOT p.is_deleted AND p.home_branch_id IS NULL
) """

CHECKS = [
    ("H1 patients without a home branch", "SELECT COUNT(*) FROM np"),
    ("H2   of which active (not archived, not merged)",
     "SELECT COUNT(*) FROM np WHERE NOT np.is_archived AND NOT np.is_merged"),
    ("H3   of which registered at a branch, not a main clinic", """
SELECT COUNT(*) FROM np JOIN clinics c ON c.id = np.clinic_id WHERE c.parent_clinic_id IS NOT NULL"""),
    ("H4   of which have at least one case", """
SELECT COUNT(*) FROM np WHERE EXISTS (SELECT 1 FROM patient_cases pc WHERE pc.patient_id = np.id)"""),
    ("H5   of which have at least one appointment", """
SELECT COUNT(*) FROM np WHERE EXISTS (
  SELECT 1 FROM appointments a WHERE a.patient_id = np.id AND NOT a.is_deleted)"""),
    ("H6 customers with at least one patient without a home branch", """
SELECT COUNT(DISTINCT f.root) FROM np JOIN fam f ON f.id = np.clinic_id"""),
    ("H7 patients whose home branch is inactive or deleted", """
SELECT COUNT(*) FROM patients p JOIN clinics c ON c.id = p.home_branch_id
WHERE NOT p.is_deleted AND (NOT c.is_active OR c.is_deleted)"""),
    ("H8 patients registered at an inactive or deleted clinic", """
SELECT COUNT(*) FROM patients p JOIN clinics c ON c.id = p.clinic_id
WHERE NOT p.is_deleted AND (NOT c.is_active OR c.is_deleted)"""),
    ("F1 Frontdesk (Staff) users", "SELECT COUNT(*) FROM plain WHERE is_staff_role"),
    ("F2   working at 2 or more clinics", """
SELECT COUNT(*) FROM plain u WHERE u.is_staff_role
AND (SELECT COUNT(DISTINCT w.branch_id) FROM work w WHERE w.user_id = u.id) >= 2"""),
    ("F3   with an active assignment outside their home branch", """
SELECT COUNT(*) FROM plain u WHERE u.is_staff_role AND EXISTS (
  SELECT 1 FROM work w WHERE w.user_id = u.id
  AND (u.clinic_branch_id IS NULL OR w.branch_id <> u.clinic_branch_id))"""),
    ("F4   with no home branch and no active assignment", """
SELECT COUNT(*) FROM plain u WHERE u.is_staff_role AND u.clinic_branch_id IS NULL
AND NOT EXISTS (SELECT 1 FROM work w WHERE w.user_id = u.id)
AND NOT EXISTS (SELECT 1 FROM managed m WHERE m.user_id = u.id)"""),
    ("F5 Finance users working at 2 or more clinics", """
SELECT COUNT(*) FROM plain u WHERE u.is_finance
AND (SELECT COUNT(DISTINCT w.branch_id) FROM work w WHERE w.user_id = u.id) >= 2"""),
    ("F6 Practitioners working at 2 or more clinics", """
SELECT COUNT(*) FROM plain u WHERE u.is_pract AND (
  SELECT COUNT(DISTINCT b) FROM (
    SELECT u.clinic_branch_id AS b
    UNION SELECT pr.clinic_id FROM practitioners pr WHERE pr.user_id = u.id AND NOT pr.is_deleted
    UNION SELECT w.branch_id FROM work w WHERE w.user_id = u.id
  ) s WHERE b IS NOT NULL) >= 2"""),
    ("M1 Branch Managers", "SELECT COUNT(*) FROM bm"),
    ("M2   managing 2 or more clinics", """
SELECT COUNT(*) FROM bm u WHERE (SELECT COUNT(*) FROM managed m WHERE m.user_id = u.id) >= 2"""),
    ("M3   managing no clinic", """
SELECT COUNT(*) FROM bm u WHERE NOT EXISTS (SELECT 1 FROM managed m WHERE m.user_id = u.id)"""),
    ("M4   managing an inactive clinic", """
SELECT COUNT(*) FROM bm u WHERE EXISTS (
  SELECT 1 FROM managed m JOIN clinics c ON c.id = m.branch_id WHERE m.user_id = u.id AND NOT c.is_active)"""),
    ("M5   with an active plain assignment at a clinic they do not manage", """
SELECT COUNT(*) FROM bm u WHERE EXISTS (
  SELECT 1 FROM work w WHERE w.user_id = u.id
  AND NOT EXISTS (SELECT 1 FROM managed m WHERE m.user_id = u.id AND m.branch_id = w.branch_id))"""),
    ("M6   whose home branch is not a clinic they manage", """
SELECT COUNT(*) FROM bm u WHERE u.clinic_branch_id IS NOT NULL
AND NOT EXISTS (SELECT 1 FROM managed m WHERE m.user_id = u.id AND m.branch_id = u.clinic_branch_id)"""),
    ("M7   with at least one extra Diary branch", """
SELECT COUNT(*) FROM bm u WHERE EXISTS (SELECT 1 FROM users_extra_diary_branches e WHERE e.user_id = u.id)"""),
    ("M8     of which at View level", """
SELECT COUNT(*) FROM bm u JOIN feature_permissions fp
  ON fp.group_id = u.permission_group_id AND fp.feature_key = 'diary_other_branches'
WHERE fp.access_level = 'view'
AND EXISTS (SELECT 1 FROM users_extra_diary_branches e WHERE e.user_id = u.id)"""),
    ("M9     of which at Edit level", """
SELECT COUNT(*) FROM bm u JOIN feature_permissions fp
  ON fp.group_id = u.permission_group_id AND fp.feature_key = 'diary_other_branches'
WHERE fp.access_level = 'edit'
AND EXISTS (SELECT 1 FROM users_extra_diary_branches e WHERE e.user_id = u.id)"""),
    ("C1 cases", "SELECT COUNT(*) FROM patient_cases"),
    ("C2 cases of patients without a home branch", """
SELECT COUNT(*) FROM patient_cases pc JOIN np ON np.id = pc.patient_id"""),
    ("C3 cases whose patient is registered at an inactive or deleted clinic", """
SELECT COUNT(*) FROM patient_cases pc JOIN patients p ON p.id = pc.patient_id
JOIN clinics c ON c.id = p.clinic_id WHERE NOT c.is_active OR c.is_deleted"""),
    ("C4 cases with an appointment at a clinic other than the patient's home branch", """
SELECT COUNT(*) FROM patient_cases pc JOIN patients p ON p.id = pc.patient_id
WHERE p.home_branch_id IS NOT NULL AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.patient_case_id = pc.id AND NOT a.is_deleted
  AND a.clinic_id <> p.home_branch_id)"""),
    ("C5 cases whose primary practitioner does not work at the patient's home branch", """
SELECT COUNT(*) FROM patient_cases pc JOIN patients p ON p.id = pc.patient_id
JOIN practitioners pr ON pr.id = pc.primary_practitioner_id
LEFT JOIN users pu ON pu.id = pr.user_id
WHERE p.home_branch_id IS NOT NULL
AND pr.clinic_id <> p.home_branch_id
AND (pu.clinic_branch_id IS NULL OR pu.clinic_branch_id <> p.home_branch_id)
AND NOT EXISTS (SELECT 1 FROM work w WHERE w.user_id = pr.user_id AND w.branch_id = p.home_branch_id)"""),
    ("C6 patients with an appointment at a clinic other than their home branch", """
SELECT COUNT(*) FROM patients p WHERE NOT p.is_deleted AND p.home_branch_id IS NOT NULL AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.patient_id = p.id AND NOT a.is_deleted
  AND a.clinic_id <> p.home_branch_id)"""),
]

with transaction.atomic():
    with connection.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        print("S3-B readiness: counts only, read-only transaction")
        for label, sql in CHECKS:
            cur.execute(BASE + sql)
            print(f"{label}: {cur.fetchone()[0]}")
    transaction.set_rollback(True)
print("Done. Nothing was written.")
PY
```

### 4.4 Definitions used by the query

- **Customer:** a main clinic and its branches. A clinic's customer is found by following `parent_clinic` to the top, so inactive and deleted branches count too.
- **Roles:** the user's `roles` list, or `[role]` when the list is empty, the same as `get_effective_roles()`. Legacy codes are included (`ADMIN` = Owner, `ADMIN_ASSISTANT` = Branch Manager).
  - Owners are excluded from every role line. A user with both Owner and Branch Manager counts as an Owner, as in the code.
  - "Frontdesk" is the `STAFF` role. F-lines and F6 exclude Owners and Branch Managers.
- **Users counted:** active, not deleted, not permanently deleted.
- **"Works at"** follows `get_assigned_branch_ids` (active assignment rows). For practitioners (F6, C5) it follows `practitioner_works_in` from S3-A: profile clinic, home branch or active assignment.
- **"Manages"** follows `get_managed_branches` for Branch Managers: managed rows at non-deleted clinics.
- **Extra Diary branch levels** (M8, M9) come from the user's permission group. A Branch Manager with no group has level "none", so they are counted in M7 but in neither M8 nor M9.

### 4.5 What each count means for S3-B, S3-C and S3-D

| Lines | Meaning | Effect on S3-B (cases) | Effect on S3-C (letters, documents, timeline) and S3-D (billing) |
|---|---|---|---|
| **H1–H6** | Patients without a home branch: how many, active or not, registered at a branch, with cases, with appointments, in how many customers | Decides D-9 (section 3.2). **H4 > 0** means branch staff lose these cases unless option B or D. **H5** = how many the existing backfill command could fix; H1 − H5 cannot be backfilled from appointments. **H3** = patients the `clinic` fallback would place at a real branch | The same fallback must be used for letters, documents and invoices, which follow the patient (D-3, D-4); otherwise the lists and the patient disagree |
| **H7, H8** | Inactive or deleted branches as home branch (H7) or registered clinic (H8) | H8 > 0: those patients and cases are hidden even from the Owner today (B-15). Decide D-16. H7: still visible to that branch's staff and Branch Manager | Same for letters, documents and invoices of these patients |
| **F1–F4** | Frontdesk users; multi-clinic ones (F2); assignments outside their home branch (F3); with no branch at all (F4) | F2 and F3 users see patients and cases of **all** their assigned clinics, which S3-B keeps. **F4** users see **no** patients today, and after S3-B also no cases (today they see all of them through B-2). Fix their assignments before deploying | S3-D: F2/F3 decide how many Frontdesk users see invoices of several branches |
| **F5** | Multi-clinic Finance users | No case-specific effect beyond the same rule | **S3-D:** these users bill several branches; check that D-3 (appointment branch) covers them |
| **F6** | Practitioners working at 2 or more clinics | Supports keeping cross-branch primary practitioners (section 3.5) | S3-C: Practitioner "own letters" rule spans branches |
| **M1–M6** | Branch Managers; managing several clinics (M2); none (M3); an inactive one (M4); plain assignments elsewhere (M5); home branch not managed (M6) | **M3** Branch Managers see no patients and, after S3-B, no cases. **M5 and M6** measure the D-8 inconsistency: they see those clinics' notes but not their patients or cases. If M5 or M6 > 0, decide D-8 before or with S3-B | Same rule for letters, documents and invoices |
| **M7–M9** | Branch Managers with extra Diary branches, at View (M8) or Edit (M9) | Extra branches grant **no** patient or case access. With D-14 option (ii), View gives case **read** for Diary-reachable patients and Edit also allows case **create** for bookable patients | Extra branches do not widen letters, documents or invoices (D-3 uses the appointment branch, which for these users comes from the Diary) |
| **C1–C3** | Total cases; cases of patients without a home branch; cases hidden by an inactive registered clinic | C1 is the scale; C2 = cases that become Owner-only under option A | — |
| **C4, C6** | Cases and patients with visits at another branch than the home branch | Size of the D-14 question: how often Diary screens load cases of visiting patients | **S3-D:** invoices created at the visit branch for patients homed elsewhere; D-3 exists for this |
| **C5** | Cases whose primary practitioner does not work at the patient's home branch | Size of D-17: practitioners who would lose sight of their own primary cases | — |

**Action for each result:**
- **All H, F4, M3, M5 and M6 lines are 0:** S3-B can ship with the recommended rules and no data step.
- **H1 > 0:** choose D-9 (section 3.2) before implementation. If H1 is large, plan the backfill separately with approval.
- **F4 or M3 > 0:** fix those users' branch assignments in Setup before deploying, or they will see no cases.
- **H8 or C3 > 0:** decide D-16.
- **M5 or M6 > 0:** decide D-8 before or with S3-B.
- **An error instead of a number:** stop, and report the label. A table or column differs from the code that was reviewed.

---

## 5. Proposed backend changes (not implemented)

Every change is behind the Owner's decisions in section 9. No migration is needed.

### 5.1 One patient-branch helper (reuse, not a new system)

**Move** the existing rule into `backend/apps/accounts/utils/rbac.py`. The S3 proposal §7 already plans this as S3-0's `branch_visible_patients`.
- `patient_branch_ids(user)`: the body of `package_service.visible_branch_ids`. `None` for the Owner; managed clinics for a Branch Manager; else active assignments, else the home branch.
- `branch_visible_patients(user, base=None)`: customer patients (the current active-family filter) narrowed to `home_branch_id IN patient_branch_ids(user)`. Under D-9 option B, also `home_branch IS NULL AND clinic_id IN patient_branch_ids(user)`.

**Switch existing callers with no change in results:**
- `PatientViewSet.get_queryset`;
- `outcomes.services.visible_patients`;
- `package_service.visible_branch_ids`, which keeps its name as a thin alias.

Their existing suites prove no change.

### 5.2 `PatientCaseViewSet` read scope

**`get_queryset`:** keep the current customer filter, and add:
- **Owner:** unchanged.
- **Other roles:** `patient__in=branch_visible_patients(user)`.
  - With D-14 option (ii): `OR patient has a non-deleted appointment with clinic_id in get_diary_branch_ids(user, write=False)`.
  - That clause is applied only for `list`, `retrieve`, `session_logs` and `payment-summary`.

**Effects:**
- `?patient=` and `?is_archived=` stay as filters and are automatically narrowed.
- `deletion_impact` uses the scoped queryset.

### 5.3 `PatientCaseViewSet` write scope

**`create`, `update`, `partial_update`:** the new or changed `patient` must be in the user's **case-write patients**:
- `branch_visible_patients(user)`;
- for **create only**, and only with D-14 option (ii), also patients for whom `patient_bookable_in(patient, get_diary_branch_ids(user, write=True))` is true.

This is implemented through the existing `limit_related_fields`: a scope function replaces `customer_patients` for `patient`. The error stays the R-30 "does not exist" 400.

**`update`, `partial_update`, `archive`, `restore`:** the **existing** case's patient must be in `branch_visible_patients(user)`. Otherwise 404, the same as an unknown id. This is the "view must not grant edit" check for rows that are readable only through D-14.

**Unchanged:**
- `primary_practitioner` keeps the customer scope (R-30); see D-17.
- `destroy` keeps its role check (refused for everyone) and gains nothing new.

### 5.4 Patient create and transfer (B-14)

**`PatientViewSet.perform_create` / `perform_update`, and the import path:**
- for non-Owners, `home_branch` must be one of `patient_branch_ids(user)`;
- with D-14, create may also use a Diary write branch, which matches S3-A booking.

Otherwise 400. Owners are unchanged. The default when none is given stays as today.

This keeps a branch user from creating or moving patients into, or out to, a branch they cannot use. It is D-2 applied to patients. It ships in the same batch, because transfers are the other way to move a case.

### 5.5 Merge

`_merge_patients_in_customer`: for non-Owners, both patients must be in `branch_visible_patients(user)`. Same 400 message as today.

### 5.6 Not in S3-B (later batches, listed so nothing is lost)

- **S3-C:** letters, case documents, attachments and timeline lists by patient (B-10). `?patient_case=` filters on letters (`letters/views.py:153`), case documents (`records/views.py:152`), template notes (`clinical_templates/views.py:139`) and outcomes (`outcomes/views.py:159`).
- **S3-D:** invoices, payments and the case `payment-summary` totals (B-2b, B-3), with D-3.
- **S3-E:** reports that list case titles (`reports/views.py:567`, `:663`), with B-8.
- **S4:** enforcing the `client_cases` feature permission on `PatientCaseViewSet`. Today it is UI-only, like SEC-29.

---

## 6. Endpoint and file inventory

| Endpoint or path | File:line | Current scope | S3-B change | Batch |
|---|---|---|---|---|
| `GET /api/patient-cases/` (with `?patient=`, `?status=`, `?is_archived=`) | `patients/views.py:2192-2208` | Customer only | Patient-branch scope; D-14 read clause | **S3-B** |
| `GET /api/patient-cases/<id>/` | same | Customer only | Same; 404 outside | **S3-B** |
| `POST /api/patient-cases/` | `serializers.py:793-835` | Customer `patient`, `primary_practitioner` | `patient` must be case-write patient | **S3-B** |
| `PATCH`/`PUT /api/patient-cases/<id>/` | same | Customer only | Existing and new patient must be branch-visible | **S3-B** |
| `POST …/archive/`, `…/restore/` | `views.py:2217-2229` | Customer only | Branch-visible patient required | **S3-B** |
| `GET …/session_logs/`, `…/deletion_impact/` | `views.py:2210`, `:2282` | Customer only | Via scoped queryset | **S3-B** |
| `GET …/payment-summary/` | `views.py:2231` | Customer only | Via scoped queryset now; invoice totals rule in S3-D | **S3-B** / S3-D |
| `DELETE /api/patient-cases/<id>/` | `views.py:2295` | Refused for all | Unchanged | — |
| Patient list and detail | `views.py:267-316` | Patient-branch rule | Use shared helper (no result change; D-9 option B if chosen) | **S3-B** (S3-0 part) |
| Patient create, update, import | `views.py:488-497`, `:640-651`; `serializers.py:36-43` | Customer only for `home_branch` | B-14 check | **S3-B** |
| Merge preview and execute | `views.py:2331-2400` | Customer only | Both patients branch-visible | **S3-B** |
| Outcome assessments | `outcomes/services.py:195`, `views.py:154-203` | Patient-branch rule (copy) | Use shared helper | **S3-B** (no result change) |
| Private Package Sessions | `package_service.py:43`, `package_views.py:60-68` | Patient-branch rule (copy) | Use shared helper | **S3-B** (no result change) |
| Booking lookup (cases for booking) | `views.py:2407-2467` | Diary write branch; OPEN case titles | Unchanged (D-6 path) | — |
| Portal booking case auto-create | `views.py:217-239` | Server-side, booking branch | Unchanged | — |
| Activity timeline (session logs part) | `views.py:319`, `:404-406` | Patient-branch rule via `get_object` | Unchanged | — |
| Consent document case link | `views.py:886-926` | Patient-branch rule via `get_object` | Unchanged | — |
| Appointment `patient_case` | `appointments/serializers.py:20`, `:44`; `views.py:141`, `:350`, `:1034` | Customer plus "case of this patient"; Diary branch rules (S3-A) | Unchanged | — |
| Letters, case documents, template notes `?patient_case=` | `letters/views.py:153`; `records/views.py:152`; `clinical_templates/views.py:139` | Writer clinic or note rules | — | S3-C |
| Invoices `patient_case` | `billing/views.py:191`, `:248-299`, `:720-749` | Customer (S5) | — | S3-D |
| Reports with case titles | `reports/views.py:567`, `:663` | Customer | — | S3-E |
| Frontend callers of `/patient-cases/` | `patientCases.api.ts`; `AppointmentView.tsx:885`, `:1450`; `AppointmentCaseResolution.tsx:36`, `:75`; `AppointmentModal.tsx:212`, `:334`; `generateNewInvoice.tsx:142`; `CreateClinicalNoteModal.tsx:107`; `PatientProfileContext.tsx:91` | — | No code change expected; verify the D-14 flows by hand | — |

---

## 7. Security test plan (for implementation)

**New file:** `backend/apps/patients/test_s3b_patient_case_branches.py`.

**Fixture:**
- Customer X: main clinic M; branches B1 and B2; B3 inactive.
- Customer Y: one branch.
- Each case title carries a random sentinel. Synthetic names only.

**Actors:**
- Owner X;
- Branch Manager of B1;
- Branch Manager of M with B2 extra at **View**;
- Branch Manager with B2 extra at **Edit**;
- Staff at B1;
- multi-clinic Frontdesk at B1 and B2;
- Practitioner at B2;
- Finance at B1;
- Read-only;
- Owner Y.

**Patients:**
- P1 (home B1) and P2 (home B2);
- P0 (no home branch, `clinic` = M);
- P0b (no home branch, `clinic` = B1);
- P3 (home B3, inactive);
- P2v: home B2, with an appointment at B1 (a visiting patient);
- PY in customer Y.

**Cases:** one per patient; one practitioner at B2 set as primary on P1's case.

| # | Test | Expected |
|---|---|---|
| 1 | Owner X: list, detail, `PATCH`, archive, restore of every X case including B3 | 200 everywhere (unchanged) |
| 2 | Every non-Owner: list contains only own-branch cases (sentinels checked) | Own cases only |
| 3 | Every non-Owner: direct `GET` of a foreign-branch case id | 404 |
| 4 | `?patient=<foreign-branch patient>` | Empty list |
| 5 | `PATCH`, `PUT`, archive, restore, `payment-summary`, `session_logs`, `deletion_impact` on a foreign-branch case | 404, nothing changed |
| 6 | `POST` a case with a foreign-branch `patient` | 400 "does not exist", nothing saved |
| 7 | `PATCH` an own case's `patient` to a foreign-branch patient | 400, case unchanged |
| 8 | Multi-clinic Frontdesk: B1 and B2 cases visible and editable; M's not | As stated |
| 9 | Branch Manager of B1: B1 cases only. If D-8 is approved: plus assigned clinics | As decided |
| 10 | Extra Diary branch at View: **no** case access for B2 home patients; with D-14, read-only access to P2v's cases, writes 404 | As decided |
| 11 | Extra Diary branch at Edit: with D-14, `POST` a case for P2v succeeds; `PATCH` P2's case still 404 | As decided |
| 12 | Staff B1 with D-14: P2v's cases readable (Diary-reachable); `PATCH`, archive 404; create allowed (bookable) | As decided |
| 13 | P0 and P0b under the chosen D-9 option (A: Owner only; B: M users see P0, B1 users see P0b) | As decided |
| 14 | P3 (inactive home branch): Owner sees it; B3's Branch Manager sees it; others not | Unchanged |
| 15 | Cross-branch primary practitioner: the B2 practitioner does not see P1's case (D-17 default) | 404 |
| 16 | Patient create with `home_branch` outside the user's branches (B-14) | 400 for non-Owners; Owner 201 |
| 17 | Patient `PATCH` moving `home_branch` out of the user's branches (B-14) | 400 for non-Owners |
| 18 | Transfer by Owner (P1 to B2): B1 Staff lose the case (404), B2 users gain it | As stated |
| 19 | Merge preview and execute with one foreign-branch patient (non-Owner) | 400, nothing merged |
| 20 | Owner Y and every Y user against every X case and patient, and the reverse | 404 / 400 (customer isolation, R-30) |
| 21 | `DELETE` by any role | 403 (unchanged) |
| 22 | Query counts: case list for Owner and Staff, with and without the D-14 clause | Recorded; no N+1 |

**Existing suites that must stay green after implementation** (one app per command):
- `apps.patients` (R-30 patient writes, activity timeline, Private Package Sessions, the case-limit retirement);
- `apps.appointments`, plus its S3-A, S3-F, R-30 and S2 files;
- `apps.outcomes`;
- `apps.records` (R-27, case documents);
- `apps.letters` and S7;
- `apps.clinical_templates`, plus the S6 files and R-29;
- `apps.billing` and the S5 files;
- `apps.accounts`, `apps.common`, `apps.gateway`, `apps.reports`;
- then `manage.py check` and `makemigrations --check --dry-run`.

**Manual checks in a browser for each D-14 flow:**
- open an appointment of a visiting patient;
- case resolution;
- generate an invoice;
- new appointment with an inline case;
- new clinical note.

---

## 8. Migration assessment

**No schema migration is needed:**
- `Patient.home_branch`, `PatientCase.patient`, `UserBranchAccess` and `User.extra_diary_branches` already exist;
- every proposed check is a queryset filter or a validation.

**Indexes:**
- The D-14 clause uses `appointments(patient_id, clinic_id)`. The appointment model's existing indexes should be checked with `EXPLAIN` during implementation; this was not measured here.
- If a new index is needed, it is a separate, approved migration.

**Data changes (optional, separately approved, not part of S3-B):**
- the `backfill_patient_branches` run (D-9 option D);
- fixing users counted in F4 or M3.

Neither is a migration. Both change production data, so each needs Owner approval and a rollback note.

**Rollback:** reverting the S3-B commit restores today's behaviour. No data has to be restored.

---

## 9. Risks and unresolved decisions

### 9.1 Risks

- **Workflow breakage for visiting patients** (C4, C6). Without D-14 option (ii), Diary case screens show no case for patients homed at another branch. Mitigation: D-14 (ii) and the manual checks in section 7.
- **Users with no branch** (F4, M3). They lose all case access, which today comes only through the IDOR. Fix their assignments first.
- **Patients without a home branch** (H1, H4, C2). Their cases become Owner-only under option A. Choose D-9 before shipping.
- **Branch Manager rule mismatch** (M5, M6). Notes are visible but cases are not, for the same clinic. Decide D-8.
- **The helper refactor changes three callers.** Their suites must show identical results, so ship the refactor as its own commit.
- **`payment-summary`** stays readable for branch-visible cases. The invoice side (B-3) is still open until S3-D.
- **The frontend** may show generic errors where a 404 or 400 now appears, for example a stale case link. This needs to be watched in manual testing.
- **Not measured:** query cost of the D-14 clause; production counts; Redis or browser behaviour.

### 9.2 Decisions for the Owner

| ID | Question | Recommendation | Status |
|---|---|---|---|
| D-1 | Branch-limited roles see cases only for their branches | — | Approved (2026-12-08) |
| D-2 | No user except the Owner may create or move records into a branch they cannot edit | Applies to case writes and patient transfers (B-14) | Approved (2026-12-08) |
| D-6 | Cases of booking-lookup patients for booking only | Covered by D-14 (ii) | Open |
| D-8 | Branch Manager patient scope: managed only, or managed plus assigned | Decide using M5 and M6; managed plus assigned for one rule | Open |
| D-9 | Patients without a home branch | Option B (fallback to `Patient.clinic`), plus option D if H1 is large | Open, needs H1 to H6 |
| **D-14** (new) | Case access for visiting patients in Diary flows | Option (ii): read for Diary-reachable patients; create only when bookable at a Diary write branch; no edit | Open |
| **D-15** (new) | B-14: restrict patient create and transfer to the user's branches (non-Owners) | Yes, in the same batch | Open |
| **D-16** (new) | Inactive branches: should the Owner see patients and cases registered at an inactive clinic | Keep as today in S3-B; decide only if H8 > 0 | Open, needs H8 |
| **D-17** (new) | Should a practitioner see cases where they are primary but the patient is outside their branches | No (consistent with the patient list) | Open, needs C5 |
| **N-1** (naming) | Label for this work: "S3-B (patient cases)" as in the brief, or the cases part of S3-C as in the main proposal | Owner's choice; the main proposal links here either way | Open |

### 9.3 Next steps

1. The Owner runs section 4.3 and shares the 29 lines.
2. The Owner decides D-8, D-9, D-14 to D-17 and N-1.
3. Then implementation, in three commits:
   - the helper refactor, with no behaviour change;
   - case scope, case writes, patient create and transfer, and merge;
   - tests.

   Stop after local testing for review.
