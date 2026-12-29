# Online booking and existing clients (client concern 8.C)

**Status (2026-12-26):** Implemented in the working tree and tested (not committed or deployed). Details of the checks are in section 7 and in the CHANGELOG entry "Online booking and existing clients (client concern 8.C)".
**Related:** [FEATURES.md → Online Booking](../FEATURES.md#online-booking-patient-portal) · [ARCHITECTURE.md → ADR-017](../ARCHITECTURE.md) · [CLIENT_CONCERNS_2026-12-23.md → 8.C](../CLIENT_CONCERNS_2026-12-23.md) · [private-package-sessions.md](private-package-sessions.md)

This note describes how an online booking finds the patient it belongs to. The code is the source of truth; this records the reasoning and the decisions.

## 1. What a patient does (there is no patient sign-in)

The patient opens the clinic's booking page, picks one **individual service**, a day and a time, and fills in a form. Online booking never offers packages, and a patient never books a package session: they book an appointment, and staff allocate it to a package afterwards from the patient's profile.

The details step has two routes:

1. **Returning client:** the patient types an email and a date of birth. If they identify a client of the clinic, the page greets them and the booking attaches to that client.
2. **Full form:** name, date of birth, phone and email. Malasakit compares these with the clinic's clients.

The Owner confirmed on 2026-12-26 that no sign-in, password or one-time code will be added. "Existing patient" means a client Malasakit recognises from the details typed.

## 2. How Malasakit decides who the patient is

| What the patient does | Result |
|---|---|
| Returning route, email and date of birth identify one live client | The booking attaches to **that client's own record**. No new profile. |
| Returning route, several live profiles with the same email, date of birth **and name** | The **oldest** is chosen, at both the check and the booking, so the two steps agree. |
| Returning route, two **different people** share the email and date of birth (for example twins on a parent's email) | Nothing is guessed. The check says "no match" and the patient fills in the full form. |
| Returning route, the only match is an **archived** client | "We can't complete this booking online. Please contact the clinic…" with the clinic's phone or email. Nothing is created. |
| Returning route, the only profile with that email was **merged into another** | Treated as no match (the person lives on as the surviving profile). |
| Full form, name, date of birth, phone and email (if typed) all match | The booking attaches to the matching client. If that client is archived, the same "contact the clinic" refusal. |
| Full form, all but one match (a **partial** match, for example a different email) | A **new profile** is created, as before (Owner decision: staff merge). The new profile and its appointment show the "Possible duplicate client" notice. |
| Full form, nothing close | A new profile, no notice. |

Matching never uses deleted profiles or profiles merged away. The matching rule itself is unchanged.

**The "unique identifier" (client's point 6).** Once the email and date of birth have identified a client, the booking is saved against that client's own record (its database id), and the engine does not match a second time by name and phone. The Client ID that staff see is the same record's visible number. Patients are not asked for any ID.

## 3. What staff see

- **Client page:** an amber banner at the top of **every tab** of the client's page (it lives in the page layout, above the tab's content): "Possible duplicate client. This client was created from an online booking and may already be registered as *Name (Client ID)*. Matching details: name, date of birth, phone. If they are the same person, merge them from Clients."
- **Appointment:** the same banner under the appointment's header.
- **Who sees the other client's name:** only a user who may see that client's branch. Anyone else reads "a client of your clinic". The raw link to the other client is never sent by the API.
- **No buttons.** The banner is information only (Owner decision). Merging stays the existing function in Clients. The banner disappears when either profile is merged, archived or deleted.
- **Waiting booking for an archived client:** when staff press Confirm on an old booking whose client has since been archived, they are told to restore the client first.

## 4. The client's six points

| # | The client's point | Before 8.C | Now |
|---|---|---|---|
| 1 | Packages must not be bookable online | Met (code-inspected; the listing returns only active, portal-visible, non-package services) | Met, and now covered by a test |
| 2 | Patients keep booking individual services | Met | Met (test) |
| 3 | An existing patient's booking links to their profile | Partly: all of name, date of birth, phone and email had to match; a returning booking could land on an archived or merged-away profile | Met for the returning route and for an exact full-form match; archived clients are refused |
| 4 | No duplicate profiles | Partly: a partial match created a second profile and the "suggestion" was never recorded | Partial matches still create a profile (**Owner decision**), now with a visible notice, and staff merge |
| 5 | Records, appointments and packages stay on one patient | Met | Met (test) |
| 6 | Link by a unique identifier, not names or phones alone | Not met on the returning route | The booking is linked by the client's own record once identified; no new field for patients |

## 5. API changes

- `POST /api/public/portal/{token}/check-email/`: for an archived client answers 200 with `{"match": false, "not_bookable": true, "detail", "code": "not_bookable", "clinic_phone", "clinic_email"}`. Twins, merged-away profiles and unknown details answer `{"match": false}`.
- `POST /api/public/portal/{token}/book/`: an archived client gets 400 with the same `detail`, `code`, `clinic_phone` and `clinic_email`. The reply never carries `patient_id` (null). For a returning client who typed only an email and date of birth, `patient_last_name` is shown as an initial and `patient_phone` is empty. Staff's booking list (`PortalBookingAdminViewSet`) still shows the full values.
- `GET /api/patients/` and `/api/patients/{id}/`: new read-only `duplicate_notice` (`{matched, other_full_name, other_patient_number}` or null).
- `GET /api/appointments/…`: new read-only `patient_duplicate_notice`, the same shape.
- Staff **Confirm** on a booking whose client is archived: the result carries `warning: "This client is archived. Restore the client before confirming this booking."`.

## 6. Files

- **Backend:** `apps/patients/models.py` and migration `0046_patient_possible_duplicate.py`; `services/matching_service.py` (`find_returning_patient`, `ReturningLookup`, `ArchivedClientError`, `describe_matched_fields`); `services/duplicate_notice.py` (new); `views.py` (`_confirm_portal_booking`, `PublicPortalCheckEmailView`, `PublicPortalBookView`, `_not_bookable_response`, client list scope); `serializers.py` (`PatientSerializer.duplicate_notice`, `PortalBookingResponseSerializer`); `apps/appointments/serializers.py` (`patient_duplicate_notice`).
- **Frontend:** `components/PossibleDuplicateNotice.tsx` and `possibleDuplicateText.ts` (new); `features/patients/PatientProfilePage.tsx`; `features/appointments/components/AppointmentView.tsx`; `features/patient-portal/portal.api.ts`, `components/PatientDetailsForm.tsx` and `types/portal.ts`; `types/patient.ts` and `types/appointment.ts`; manual chapters 14 and 25 (text only).
- **Tests:** `apps/patients/test_online_booking_patient_matching.py` (backend) and `frontend/tests/possible-duplicate-notice.test.mjs`.

## 7. Verification (2026-12-26)

The commands and results are in the CHANGELOG entry "Client concern 8.C". In short:
- **Backend:** 44 tests in `test_online_booking_patient_matching.py`; the full regression is recorded in the CHANGELOG.
- **Frontend:** 7 tests for the banner; `npm test` 250 of 250; type-check and build pass.
- **Deliberate breaks:** 24 (20 backend, 4 frontend). The first run caught 22; the two it missed exposed weak tests, which were strengthened, and then all 24 were caught.
- **Browser:** 40 checks pass (public visitor, Owner, and a Branch Manager of one branch only), on a scratch stack with synthetic data.
- **Not tested:** other browsers, a phone, production, a booking page with a clinic consent form, two backend workers.

## 8. Known limits and findings (recorded, not fixed here)

- **Partial matches still create a second profile.** This is the Owner's decision. The notice tells staff; the merge is theirs.
- **No attempt limit on the email and date-of-birth step.** Anyone who knows or guesses both values sees the masked name and the last four phone digits at the check. 8.C trimmed what the booking reply returns; the limit stays on the roadmap with the other public endpoints (O-19, SEC-39).
- **No second factor.** The client's wording ("signs in") would need a one-time code. Not built, because of the no-sign-in decision.
- **Notices on profiles made before this change:** none. Only new partial matches are marked.
- **A failed confirmation still answers "Booking Confirmed" (SEC-40).** The booking is saved as CONFIRMED first and the appointment is made afterwards. If that second step fails for any reason, the patient still receives HTTP 201 with a reference number, and nothing is in the Diary (probe, simulated failure). It was already so before 8.C.
- **Every online booking is saved as an "Initial" appointment,** even for a returning client (hard-coded before 8.C). It feeds the Diary's "New" count and reports.
- **Names that differ by an accent or a double space do not match** (the Owner kept the rule).
- **Online booking attaches the patient's latest active open case, or creates "Auto-generated case from portal booking #..."** and uses no case session (limits were retired on 2026-10-20).
