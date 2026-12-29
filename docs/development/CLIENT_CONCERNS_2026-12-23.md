# Client concerns of 2026-12-23: analysis and fixes

**Status:** items 1, 2, 3, 4, 5, 6 and 7 **Implemented locally** (working tree, tested; not committed or deployed). **Item 9 (several Branch Managers per clinic, one Branch Manager over several clinics) Implemented locally (2026-12-26), except that invoices, payments, patient cases, reports and the Dashboard are not yet limited to a manager's clinics (R-31, open)**; added to this file on 2026-12-26 (it listed items 1 to 8 only). **Item 10 (Duplicate for clinical note templates and letter templates) Implemented locally (2026-12-26)**, from a separate PDF, "Malasakit Medical Systems Feedback 10 & 11.pdf"; **item 11 of that PDF (an "Other (please specify)" choice with its own text box on Multiple Choice, Check Boxes and Dropdown fields) Implemented locally (2026-12-27)**, except that the outcome-measure builder, whose choices are scored, is not changed. **Item 12 (clinical note and letter editing permissions) Implemented locally (2026-12-29)**, from a third PDF, "Malasakit 12-13 Concerns.pdf"; the Owner has not yet confirmed it. **Item 13 of that PDF (detailed audit actions and change highlighting) is Pending: not started, and it follows item 12 by the Owner's instruction.** Superseded (2026-12-27): the earlier text "item 11 of that PDF (a conditional text field for "Other" options) is **not started**" was out of date after item 11. Items 1 to 7 were confirmed working by the Owner on 2026-12-26, after manual testing. Item 8 is split into parts A to G and done one part at a time: **8.A, 8.B, 8.C, 8.D (2026-12-26), 8.E and 8.F (2026-12-27) Implemented locally**, **8.G Implemented locally (2026-12-28)**, so all of item 8 is built; by Owner decision the confirmation of 8.A to 8.G is done once, after 8.G, and **the Owner has not yet confirmed it**. Superseded (2026-12-28): the earlier text "8.A to 8.F Implemented locally, 8.G Proposed (analyzed, nothing built)" was out of date after 8.G. Superseded (2026-12-27): the earlier text "8.A, 8.B, 8.C, 8.D and 8.E Implemented locally, 8.F and 8.G Proposed" was out of date after 8.F. Superseded (2026-12-27): the earlier text "8.A, 8.B, 8.C and 8.D Implemented locally, 8.E to 8.G Proposed" was out of date after 8.E. Superseded (2026-12-26): the earlier text "8.A, 8.B and 8.C Implemented locally, 8.D to 8.G Proposed" was out of date after 8.D. Superseded (2026-12-26): the earlier text "8.A and 8.B Implemented locally, 8.C needs no change" was out of date after 8.C. Superseded (2026-12-26): the earlier line "items 1 to 7 Implemented locally, item 8 split into parts: 8.A Implemented locally, 8.B to 8.G Proposed" was out of date after 8.B. Superseded (2026-12-26): the earlier line "items 1, 2, 3, 4, 5, 6 and 7 Implemented locally, item 8 Proposed" was out of date after 8.A. Superseded (2026-12-25): the earlier line "items 1, 2, 3, 4, 5 and 6 Implemented locally, items 7 and 8 Proposed" was out of date after item 7; before that, "items 1, 2, 3, 4 and 5 Implemented locally, items 6, 7 and 8 Proposed" was out of date after item 6. Item 5 was re-verified in a browser and tightened on 2026-12-25 (frontend only).
**Source:** "Malasakit Medical Systems Concerns.pdf", sent by the consultant who set up a clinic profile for a six-month client. The greeting at the top of the PDF is ignored; the numbered list is the scope.
**Process:** one item at a time: analyze, fix, test, owner confirms, then the next.
**Evidence labels:** **Code-inspected** (read in the source), **Reproduced** (failed in a test or scratch run), **Tested** (passes in a test or scratch run), **Owner decision**, **Unverified**.

The client also asked for a short screen recording of each fix, showing the real save and reopen. Recordings are made by the owner; see "Evidence for the client" under each implemented item.

## Summary

| # | Concern | Type, priority | Status | Root cause (short) |
|---|---|---|---|---|
| 1 | Title and gender not saving | Bug, High | **Implemented locally 2026-12-23** | The user table had no columns for them; the server dropped the values |
| 2 | Consent form setup | UX, Medium | **Implemented locally 2026-12-24** | "Disabled" and "not set up" looked the same (status came only from `is_active`); no upload |
| 3 | Profile photo | UX, Low | **Implemented locally 2026-12-24** | Photo could only change while Edit Profile was on; the server also checked nothing about the file |
| 4 | Wrong staff discipline | Bug, High | **Implemented locally 2026-12-24** | Hidden default of Occupational Therapy sent for every role; the server also invented it for blanks; custom disciplines kept only in one browser |
| 5 | Staff date of birth | Bug, High | **Implemented locally 2026-12-23; tightened 2026-12-25** | Same root cause as item 1 (no column); fixed together with middle name, nickname and address. Tightened: a wrong date (such as a two-digit year) is now explained beside the field |
| 6 | Custom disciplines and specialties | Missing feature, High | **Implemented locally 2026-12-25** | Custom disciplines were browser-only and services could only use six built-in ones; the specialty column existed but no form set it. Now a clinic-owned list on the server, a Manage page, and an optional Specialty field |
| 7 | Public pages sign the user out | Bug, High | **Implemented locally 2026-12-25** | The sign-in check wiped the shared session in any tab opened fresh, public pages included. Now a public page never touches it; an app page opened in a new tab still ends it, and the other tabs show a one-button dialog |
| 8 | Private session packages | Missing or unclear, High | **8.A to 8.G Implemented locally** (8.A to 8.D 2026-12-26, 8.E and 8.F 2026-12-27, 8.G 2026-12-28); not yet confirmed by the Owner | The feature existed but only under the patient profile, with every package typed by hand; clinic-defined packages (8.A) are now under Manage. A package belongs to the patient, and each used session now shows its appointment and clinical case (8.B). An online booking by a returning client lands on that client's own profile, an archived client is refused, and a partial match shows staff a notice (8.C). A session is now held when an appointment is added to a package and used when the appointment is marked Completed, a no-show follows a clinic rule, a reversed completion returns the session, and every use, return and release is in the history (8.D). A package now has a payment status (Unpaid, Partially paid, Paid, No charge) apart from its package status (Pending, Active, Completed, Expired, Cancelled); staff record payments on the package, the Owner refunds and lowers what is owed, and a clinic chooses whether an unpaid package may be used (8.E). One dashboard window per package now shows its services, balances, payment, appointments and history, and the server leaves prices and payments out for clinicians (8.F). The client's role table is now enforced on the server field by field, the Owner's Adjust sessions needs a reason and is kept in the history, and a package's invoice and payments are changed only from the package, not from the general Invoices screens (8.G). SEC-41 stays open for ordinary invoices |
| 9 | Multiple Branch Managers and cross-branch assignments | Missing agreed functionality, High | **Implemented locally 2026-12-26**; money, cases, reports and the Dashboard are still not limited to the assigned clinics (R-31) | A rule of 2026-10-22 (ADR-005) said no clinic may have two Branch Managers, kept by a database index, a server check and locks in two screens. A manager could already hold any number of clinics. The limit is removed; the clinics assigned are the whole scope |
| 10 | Clinical note and letter template duplication | Missing agreed functionality, Medium | **Implemented locally 2026-12-26** | Neither kind of template could be copied: the note list had no Duplicate, and the letter list had a Duplicate button that the Manage page never wired up. The server now makes the copy, named "<name> Copy N", in the same discipline, with everything copied. A name already in use gives a readable 400 (a letter template used to answer 500) |
| 11 | Conditional text field for "Other" options | Feature enhancement, Medium | **Implemented locally 2026-12-27**; the outcome-measure builder (scored choices) is not changed | A choice field offered only the options its author typed, so an author had to add a separate Text field beside it. A field can now carry a last choice, "Other (please specify)", that opens its own text box when picked. The pick and its text are saved as one value and print as "Other: <text>". Printed notes now show option labels instead of saved codes |
| 12 | Clinical note and letter editing permissions | Security / Feature enhancement, High | **Implemented locally 2026-12-29**; not yet confirmed by the Owner | Any signed-in user in the clinic could change any note: the update check let the Owner and front desk edit every note, a signed note could be edited with no time limit, and autosave and letters had no author check at all. Now only the author edits a note or letter: a draft any time, a final record for the revision period (48 hours by default, set by the Owner or an authorised Branch Manager), and after that only with a 24-hour approval for that one record. Versions, reasons, decisions and approvers are kept |
| 13 | Detailed audit actions and change highlighting | Feature enhancement, High | **Pending** (not started; follows item 12) | The audit trail uses generic labels such as "Created" and "Updated" and does not highlight what changed |

## Owner decisions (2026-12-23)

| Item | Decision |
|---|---|
| 2 | Keep the text editor and also allow a PDF upload. Show three states: Not configured, Enabled, Disabled. |
| 6 | Owner and Branch Manager create custom disciplines, inline in the staff form. They are stored on the server, for that clinic only, and never added to the built-in list. Edit mode must show them. |
| 7 | Public pages (user manual, video guides, landing, booking) must never sign out a signed-in user. An app page opened in a new tab still signs everyone out, but the other tabs first show a warning with one button, "Okay, sign out". |
| 8 | Packages stay in the patient profile sidebar and stay hidden from online booking. Add clinic package templates under Manage (**built in 8.A**). A session is used when the appointment is **Completed** (**built in 8.D**). Adopt the client's role table (custom packages are now Owner and Branch Manager only; "Practitioner: view balances only, no prices" is built in 8.F; the rest is **built in 8.G**). |
| 8C | **No patient sign-in.** Online booking stays a form. Existing clients are detected by the current matching (name, date of birth, phone, email). |
| 9 | (2026-12-26) Build item 9 as the client listed it: several Branch Managers per clinic, one Branch Manager over several clinics, one role. Superseded (2026-12-26): the Owner decision of 2026-10-22, "no clinic may have two Branch Managers". Four smaller choices were mine and are open for the Owner: see section 9. |
| 10 | (2026-12-26) Build item 10 as the client listed it: Duplicate for clinical note templates and letter templates; "Copy 1, 2, 3"; same discipline unless changed; everything copied; the original untouched. Six smaller choices were mine and are open for the Owner: see section 10. |
| 11 | (2026-12-27) Build item 11 as the client listed it: an "Other (please specify)" option that an author can switch on for Multiple Choice, Check Boxes and Dropdown fields, with a text box that appears when it is picked, and the text saved and printed with the answer. Seven smaller choices were mine and are open for the Owner: see section 11. |
| 12 | (2026-12-29) Approvers: the Owner, plus Branch Managers the Owner authorises through a new "Editing approvals" row in Setup → Users → Permissions (Branch Manager groups start with Edit; the Owner can switch it off per group; a Branch Manager decides only for the branches they manage; view-only users can read requests and history). Self-approval: the Owner may approve their own request, and the history says so; nobody else may approve their own request. Seventeen smaller choices were mine and four questions are open for the Owner: see section 12. |

---

## 1. Title and gender changes not saving

**Status:** Implemented locally 2026-12-23 (not committed or deployed). **Entry:** [CHANGELOG](CHANGELOG.md).

**Client report:** change the defaults Mr / Male to Miss / Female, save, reopen: the values revert to Mr / Male.

**Current workflow (before the fix):**
- Setup → Users → Staff → New Staff Member (or the pencil to edit) opens `CreateStaffAccountModal`. The form started with Title = Mr and Gender = Male, and sent both in the request.
- Creating goes to `POST /api/users/`. That view builds the user with `User.objects.create_user(...)` and a fixed list of arguments; it does not call `serializer.save()`. Editing goes to `PATCH /api/users/<id>/` through the serializer.
- The `User` model had **no `title` or `gender` column**, and `UserSerializer` did not list them. Django REST Framework silently ignores fields a serializer does not know, so the request succeeded and nothing was stored.
- On reopen the server returned neither field, so the form fell back to its own defaults, `?? 'Mr'` and `?? 'Male'`. It looked as if the values had reverted, but they had never been saved.

**Root cause (Reproduced):** the nine tests written for this fix failed before the change: the API returned no `title` field at all, and an invalid title such as "Lord" was accepted with HTTP 201.

**Fix:**
- **Backend:** two new columns on `User`, `title` and `gender`, both blank by default, limited to the form's lists (`Mr, Ms, Mrs, Miss, Dr, Prof, Assoc Prof`; `Male, Female, Other, Prefer not to say`). The serializer exposes and validates them, so edits are stored. The create view passes them to `create_user`. An invalid value now returns HTTP 400 instead of being dropped.
- **Frontend:** the form starts with "Select title" and "Select gender" instead of Mr and Male, and reads the saved value on edit with `?? ''`. The Title label no longer shows a required asterisk, because the form never enforced it and a blank value is now allowed.
- **Existing accounts:** they have nothing stored, so they show "Select title" and "Select gender" until someone chooses a value. Before the fix they showed Mr and Male, which nobody had chosen.

**Business rules:**
- A blank title or gender means "not chosen"; the system does not guess.
- Title and gender are plain personal details of the staff member. They do not change permissions, schedules or billing.
- Clinic isolation is unchanged: another clinic's Owner cannot change them (tested, returns 404).

**Files:**
- `backend/apps/accounts/models.py` (new fields and choice lists), `serializers.py` (fields), `views.py` (create path), `migrations/0028_user_title_gender.py` (new, additive).
- `backend/apps/accounts/test_staff_title_gender.py` (new, 9 tests).
- `frontend/src/features/setup/components/modals/CreateStaffAccountModal.tsx`, `frontend/src/features/setup/types/staff.types.ts`.

**Tests executed (2026-12-23):**
- `manage.py test apps.accounts.test_staff_title_gender` before the fix: 2 failures and 7 errors out of 9. After: 9 of 9 pass.
- `manage.py test apps.accounts` (whole app): 192 tests, OK.
- `manage.py check`: no issues. `manage.py makemigrations --check --dry-run`: no changes.
- `npm run build`: passes. Lint on the two edited frontend files: 20 problems, the same 20 as the committed versions (nothing added).
- **Browser run on a scratch database with synthetic data** (isolated backend and Vite on other ports, headless Chromium driven over the DevTools protocol), 12 of 12 checks pass:
  1. the new-staff form starts with no title and no gender;
  2. create "Maria Santos" as Miss / Female, **reload the whole page**, reopen: Miss / Female;
  3. edit to Dr. / Other, reload, reopen: Dr. / Other;
  4. change only Position, reload, reopen: still Dr. / Other, and the Position was saved;
  5. an account created before the fix shows "Select title" and "Select gender".
- The same values were read straight from the scratch database and matched.
- The scratch database, servers and browser profile were removed afterwards.

**Not tested:** other browsers, mobile layouts, production, and the staff form for a Practitioner or Branch Manager role (the new fields are independent of the role and the tests use a Staff role).

**Same root cause, since fixed (item 5, 2026-12-23):** the same form also sent **Date of Birth, Middle Name, Nickname and Address**, and the server dropped them for the same reason. Date of birth is the client's item 5; middle name, nickname and address were not in the client's list but were lost the same way. All four are fixed together in item 5 below.

**Deployment notes:** run `manage.py migrate` (adds two empty columns; no data is rewritten). Old frontend tabs keep working. A frontend deployed before the backend would send the two fields to a server that still drops them, so deploy the backend first.

**Evidence for the client:** the owner records a short video of: create a staff member as Miss / Female, reload, reopen; edit to Dr. / Other, reload, reopen. The scratch run above follows the same steps.

---

## 2. Consent form configuration

**Status:** Implemented locally 2026-12-24 (not committed or deployed). **Entry:** [CHANGELOG](CHANGELOG.md).

**Client report:** the status shows Disabled but there is no clear setup process. Wanted: a prompt to configure or upload a form in initial setup, the option to disable it while not ready, configuring it later, and separate Not Configured, Enabled and Disabled states.

**Root cause (Code-inspected, then confirmed in a browser):** the status came only from `is_active`, so "no form written" and "form turned off" both showed Disabled. The setup section was always marked done, "Updated By" was hard-coded to "System", saving an empty form as Disabled was refused, and there was no file upload.

**Owner decisions:** keep the text editor and add PDF upload; PDF stored in Malasakit's own database (Cloudinary Free plan blocks PDF delivery; R-26 deferred); header shown as plain text; "Set up later" is a reminder banner that never blocks, remembered in the browser.

**Fix:** the status is now computed (Not configured, Enabled, Disabled) and shown as a badge on both consent pages. The modal has Write text / Upload PDF, a switch that stays locked until the form has content, and a live explanation of the current state. Initial setup section 5 shows "Not configured" and a banner with Set up now / Set up later. Patients read a PDF form on the booking page and sign; the signed record points at the exact file and staff can open it ("View signed PDF").

**Found on the way (fixed):** the consent header was rendered as raw HTML while the public booking request lets the patient's browser supply `header_snapshot`, a stored-script risk against staff. It is now plain text.

**Tested:** 40 new backend tests, `apps.patients` (161 tests), `check`, `makemigrations --check`, build, lint, and three scratch browser runs (28 of 28, 8 of 8, and a real online booking, 6 of 6, followed by a database check and a staff download of the signed PDF). Details in the CHANGELOG entry.

**Evidence for the client (video script):**
1. Setup → Practice → Consent Form: every branch shows an amber **Not configured** badge.
2. Click **Set up** on one branch, choose **Write text**, type a body, switch on **Require Consent Signature**, Save: the badge turns green **Enabled** and "Updated By" shows your name.
3. Reopen, switch off, Save: the badge turns gray **Disabled** and the text is still there.
4. On another branch choose **Upload PDF**, pick a PDF, Save: Enabled, with the file name shown. Click **View** to see it.
5. Open the clinic's online booking page, fill in the details, open the **Clinic Consent Form** and sign: the PDF is shown with an **Open PDF in a new tab** link.
6. In Clinic Setup (a clinic with no forms), show the reminder banner and **Set up later**; reload to show the choice is remembered.

**Not tested:** other browsers, mobile, a real phone's PDF display, production; Practitioner and Branch Manager forms in a browser.

**Not changed (recorded):** the booking page enforces signing in the browser only; the staff in-clinic path uses the main clinic's form only; manual screenshots 8.1 to 8.3 and 8.6 show the old modal and need re-capturing.

## 3. Profile photo upload

**Status:** Implemented locally 2026-12-24 (not committed or deployed). **Entry:** [CHANGELOG](CHANGELOG.md).

**Client report:** users must click Edit Profile, further down the page, to change their profile photo, which is not obvious to first-time users. Suggested: a small camera icon on the photo so users can upload or change it directly, without entering Edit Profile.

**Owner additions (2026-12-24):** with no photo, the camera opens an **Upload photo** dialog (drag or click); with a photo, a dialog offers **Remove photo** or upload / drag a new one; every photo is cropped to a **1080 × 1080** square.

**Root cause (Code-inspected, then confirmed in a browser):** the photo control was disabled until Edit Profile was on, and a chosen photo was held until Save. On screens narrower than the `xl` breakpoint the Edit Profile button sits below the photo card.

**Fix:** the camera badge is always visible and opens a dialog. Choosing or dropping a picture opens a crop window: drag to position, zoom 1× to 5× with the slider, the − / + buttons, the mouse wheel or a two-finger pinch, arrow keys for fine moves, Reset. **Save photo** sends a 1080 × 1080 JPEG and the photo changes at once ("Profile photo updated"). Remove asks "Remove your profile photo?" first. A failed save keeps the crop on screen with a message and leaves the old photo untouched. Edit Profile now covers name and phone only. No cropping library was added; the cropper is hand-built.

**Found on the way (fixed):** all of these were in the server code for `PATCH /api/users/me/` and the user serializer, and none was visible in the browser (Code-inspected at the last commit; the last one also Reproduced by a test before the fix):
- the server checked **nothing** about the file (the 5 MB and image-type checks lived only in the browser), so any size reached storage under its original file name, with camera and GPS data inside;
- the old photo file was deleted **before** the new one was saved, so a failed save left the person with no photo and a database row pointing at a deleted file;
- a multipart request with no photo still deleted the current photo (the old screen never sent one, so no one saw it);
- a storage failure returned the raw exception text to the browser;
- the staff edit endpoint (`PATCH /api/users/<id>/`, Owner and Branch Manager) also accepted an `avatar` file and skipped every check. No screen uses it, but a test stored a file as `avatars/me.png` through it. `avatar` is now read-only there.

**Owner decisions to confirm:**
1. The picker accepts files up to **20 MB** (it was 5 MB) because phone photos are often bigger and the browser shrinks the photo to about 0.1 to 1 MB before sending. The **server still refuses anything over 5 MB**.
2. While the crop window is open, clicking the dark background does **not** close the dialog, so a stray click cannot throw the crop away. Esc, the X and Cancel still close it.
3. Every photo is stored as a **JPEG**, whatever was chosen; a see-through picture is placed on white.

**Tested:** 42 new backend tests in `apps.accounts.test_profile_avatar`; 32 new frontend geometry tests (76 frontend tests in all); the full `apps.accounts` and `apps.common` suites; `check`; `makemigrations --check`; `npm run build`; lint on every touched file. Deliberately breaking the server re-encode five ways, and the crop geometry five ways, was caught each time by the tests meant for it. Three scratch browser runs (118 checks, all passing): the camera button without Edit Profile; the two dialogs; refusal messages; drag, wheel, pinch, slider and keyboard; the saved file is exactly 1080 × 1080 and matches what the crop window showed; a real save failure; all four roles; a phone-sized screen with touch. Details and counts in the CHANGELOG entry.

**Evidence for the client (video script):**
1. Sign in as a user with no photo and open My Profile. Point at the camera badge on the photo: no Edit Profile needed. Click it: the **Upload photo** dialog opens.
2. Drag a picture onto the dialog (or click **Choose photo**). The crop window opens. Drag the picture to position it and zoom with the slider (on a phone, pinch).
3. Click **Save photo**. The "Profile photo updated" message appears and the photo shows on the profile and in the top bar. Reload the page: it is still there.
4. Click the camera again. The dialog shows the current photo with **Upload new photo** and **Remove photo**. Upload a different picture the same way.
5. Click **Remove photo**, then **Yes, remove**. The default picture returns. Reload: it is still removed.
6. Try a PDF or a GIF: a clear message, and nothing changes.

**Not tested:** Safari, Firefox and Edge; a real phone (the phone run used touch events in desktop Chrome at 390 × 844); HEIC photos from iPhones; production, including the **Cloudinary** file store (read in the code only: it wraps the new in-memory JPEG the same way as the old uploads); the Diary and staff pickers refreshing in a browser (the cache reset is covered by reading the code only).

**Not changed (recorded):** photos saved before this change keep their original size and format until replaced; the Django admin site can still set a photo without these checks; the user manual has no My Profile section, so no manual text changed (`manual-registry.ts` is the owner's file and was not touched).

## 4. Incorrect staff discipline

**Status:** Implemented locally 2026-12-24 (not committed or deployed). **Entry:** [CHANGELOG](CHANGELOG.md). **Decision record:** [ADR-012](ARCHITECTURE.md).

**Client report (Bug, High):** some staff profiles show Occupational Therapy as their discipline. A Medical Receptionist with no discipline selected shows it, and so does a Physiotherapist whose discipline is Physiotherapy. It does not happen on every profile. Expected: keep the selected discipline, or leave it blank if none was entered.

**Root causes (Code-inspected, then Reproduced in a browser on the unfixed code: 11 of 28 checks passed):**
1. **A hidden default.** The staff form held a default of Occupational Therapy and sent it for every role, although the Discipline field is shown only to practitioners. The server stored it, so a receptionist was saved as Occupational Therapy. This is the client's first example.
2. **The server invented it.** A practitioner with a blank discipline was turned into Occupational Therapy whenever the server read, created, updated or listed one or gave someone the role, and the email lookup returned it for people who are not practitioners; the database column itself defaulted to it. So a blank could never be told from a choice.
3. **A clinic's own discipline lived in one browser.** "Create Discipline…" keeps the name in that browser's local storage. On any other computer the saved value had no matching option, so the select showed its first entry, Occupational Therapy, and the table showed the raw code. This is the client's physiotherapist, and it explains "not every profile": a built-in discipline was fine everywhere, and a custom one was fine only on the computer that created it.
4. **Two copies.** The discipline was stored on the user row and on the practitioner row. The Diary and the staff form read one and online booking read the other, and only some save paths kept them equal.
5. **Found on the way:** a custom discipline name over 50 characters returned HTTP 500 (the column holds 50), and a name made only of symbols created a discipline with an empty code.

**Fix:**
- **The form:** nothing is chosen for anyone. The Discipline select starts at "Select discipline", appears only while Practitioner is selected, and is required then ("Select a discipline" beside the field). A discipline is sent only for practitioners. A saved discipline is always an option in the list, so a custom one shows on any computer instead of falling back to the first entry. The new-discipline box stops at 50 characters and refuses a name with no letters or numbers.
- **The server:** no default and no substitute anywhere. A blank stays blank. Only a practitioner has a discipline: everyone else reads as blank, a value sent for them is not stored, and an old one is cleared on the next save. A new practitioner, or someone given the role, must have one: HTTP 400 before anything is created (someone returning to the role keeps the discipline they had). A blank in an edit never erases or replaces a saved discipline. A value over 50 characters is a 400 with a message. Online booking now reads the practitioner's own discipline, the same one the Diary and the staff form use.
- **Every screen:** the staff table shows the discipline for practitioners and a dash for everyone else; a custom discipline reads as a name ("Sports Medicine"), not a code, in the table, the online-booking lists and the Diary's "no services for this discipline" notice.
- **Old data:** `python manage.py repair_staff_discipline` reports (and with `--apply` clears) the leftover Occupational Therapy values on non-practitioners. It never changes a practitioner. Practitioners already saved as Occupational Therapy are counted but **not** reset, because a real choice cannot be told from the old default.

**Owner decisions to confirm:**
1. **A new practitioner must have a discipline** (the form and the server both refuse a blank). Before, one silently became Occupational Therapy. Without it, appointments and online booking cannot match services to the practitioner.
2. **Practitioners already saved as Occupational Therapy are not changed.** Some may never have chosen it. Run the report command and review them in Setup → Users → Staff.
3. **A report-first command instead of a data migration** to clear the leftover values on non-practitioners. This differs from the earlier proposal. Clearing cannot be undone and the Owner should see the count first; the server already ignores those values, so nothing is shown wrongly in the meantime.
4. **Online booking now shows each practitioner's own discipline.** A practitioner whose copy on the user row differed from the practitioner row will now show the correct one there.
5. ~~**Until item 6 stores a clinic's disciplines on the server,** another computer shows a custom discipline as its code in title case ("Mri Technician" for "MRI Technician").~~ Superseded (2026-12-25): item 6 stores a clinic's disciplines and their names on the server, so the name shows on every computer. Only a code recovered from an old browser-only entry still reads in title case until the Owner renames it in Manage → Clinical → Disciplines.

**Behavior changes to be aware of:** a direct API call that creates a practitioner without a discipline now gets HTTP 400 (it used to get Occupational Therapy). One existing test helper did exactly that (`SeatCountTests._create_practitioner` in `apps.accounts.test_practitioner_clinics`, which expects the practitioner to be created), so it now sends a discipline, as the real form always does. A clinic with no free seat still hears about the clinician limit first (HTTP 403), as an edit does, so the existing `apps.subscriptions` limit test, which posts no discipline, is unchanged and passes. A practitioner created in the Django admin starts with no discipline.

**Tested:** 33 backend tests in `apps.accounts.test_staff_discipline` (17 of the first 27 failed on the unfixed code, which reproduced the bugs; 4 added later cover a removed practitioner coming back and 2 more pin the order of the seat-limit and discipline checks; all 33 pass now) and 7 for the repair command; 17 frontend tests for the discipline helpers (93 frontend tests in all); the full backend suites and the build are in the CHANGELOG entry. Deliberately breaking three behaviors (the restored profile ignoring the choice made now, no leniency for a discipline saved earlier, no "needs a discipline" check) was caught each time by the test written for it, and the file was restored byte for byte. Scratch browser runs on synthetic data: the same 28 checks passed 11 of 28 before the fix and 28 of 28 after (including the client's two examples, and a second browser profile that never created the discipline), plus 15 of 15 on other paths (changing a discipline and reloading, turning a receptionist into a practitioner, and adding an existing practitioner by email, which is not blocked by the new rule and invents nothing) and 6 of 6 on the new-discipline box (50-character limit, a symbols-only name refused, Cancel). The browser figures after the fix are from a re-run on the final code. All 15 backend apps that have tests pass on the final code (1,332 tests); the five that have none are listed in the CHANGELOG entry.

**Evidence for the client (video script):**
1. Setup → Users → Staff. Point at the **Discipline** column: the receptionist shows a dash, and the physiotherapist shows "Physiotherapy" (not Occupational Therapy).
2. Open the receptionist (pencil): there is no Discipline field. **Save Changes**, reload: still a dash.
3. **New Staff Member**, choose the **Practitioner** role: Discipline reads "Select discipline". Click **Create Staff Member** without choosing: "Select a discipline" appears beside the field and nothing is created.
4. Choose **➕ Create Discipline**, type "Physiotherapy", **Add**, finish and create the practitioner. The table shows "Physiotherapy".
5. Sign in on another computer (or a private window) and open Setup → Users → Staff: the practitioner still shows "Physiotherapy". Open them: the select shows "Physiotherapy", not Occupational Therapy.
6. Open a practitioner, change the discipline, **Save Changes**, reload and reopen: the new discipline is shown.

**Not tested:** Safari, Firefox and Edge; a phone; production; a Branch Manager or Practitioner using this form in a browser (a Branch Manager creating a practitioner is covered by an existing backend test); the repair command on real data (it was run only against synthetic rows in tests).

**Not changed (recorded):** `Service.discipline` (the discipline a clinic service is assigned to) also defaults to Occupational Therapy and accepts only the six built-in disciplines; the Manage form already starts blank and requires a choice, so only a direct API call is affected. ~~Both belong to item 6.~~ Superseded (2026-12-25): item 6 lets a service use a clinic's own disciplines and makes the API require a choice on create; only the model's own default remains, for code that creates a service without the API. The `User.discipline` column stays as a mirror (see ADR-012); the Django admin's user form still shows it.

## 5. Staff date of birth not saving

**Status:** Implemented locally 2026-12-23; re-verified and tightened 2026-12-25 (not committed or deployed). **Entries:** [CHANGELOG](CHANGELOG.md) (2026-12-23 and 2026-12-25).

**Client report (and the owner's retest):** edit Date of Birth to 12/12/1990, save, edit again: the field is back to mm/dd/yyyy. Make sure the other fields save too.

**Root cause (Code-inspected, then confirmed by the tests and a browser run):** same as item 1. `User` had no `date_of_birth` column, and none for `middle_name`, `nickname` or `address` either; the serializer did not list them and the create view did not pass them on. The form sent all four and showed blanks on reopen.

**Fix:** one additive migration (`accounts.0029`) with the four columns; the serializer lists them; the create view passes them; an empty date input (`''`) is accepted as no date; a future date or one before 1900 returns HTTP 400. Date of birth and address are returned only to the person themself, an Owner and a Branch Manager, because the staff list is also read by front desk and the Diary pickers.

**Tested:** 13 new backend tests (21 with item 1), the whole accounts app (205 tests), and a scratch browser run of 25 checks including the owner's 12/12/1990 scenario, with and without a page reload. Details in the CHANGELOG entry.

**Re-verified and tightened (2026-12-25).** The client's later report gave four steps: create a staff profile with a date of birth; save and reopen; re-enter the date through Edit; save and reopen again. They were run in a real browser with the date **typed** (month, day, year) rather than set by a script, as an Owner and as a Branch Manager, and also after a full page reload: all pass on the 2026-12-23 fix. (There is no date of birth on the My Profile page, so "Edit Profile" here means the pencil on Setup → Users → Staff.)

**A gap found while trying wrong dates:** the server refuses a date of birth before 1900, and the browser's date control turns a typed two-digit year (`12/12/90`) into the year 0090. The form only checked the future, sent the date, and when the server refused it the person saw a red banner reading "Request failed with status code 400" and a second "Failed to update staff member", with nothing beside the date. That reads as "I entered it and it did not save". (A half-typed date was already safe: the browser blocks the save and the saved date is not erased.)

**Fix (frontend only):** the form now applies the server's rule itself and says so beside the field: "Date of birth must be 1900 or later. Enter the full four-digit year, for example 1990." (or "cannot be in the future"), sending nothing. If the server refuses a date anyway, its reason is shown in the same place; any other refusal that no field claims is shown as "<Field>: <reason>"; and middle name, nickname and address stop at the server's limits (100, 100, 500) so a long entry can no longer be refused. A two-digit year is not converted to a century, because that would be a guess.

**Tested (2026-12-25):** 19 new frontend tests (112 in all) and 4 new backend tests that keep the form's and the server's rules in step; a browser run of 29 checks (23 of 29 on the unfixed form: the two wrong-date cases failed), 12 more for a server refusal and the length limits, and 9 for a Branch Manager. Mutation checks on both sides were caught and the files restored byte for byte. Details in the CHANGELOG entry.

**Owner decision to confirm:** a two-digit year is refused with a message asking for the full year rather than being converted (12/12/90 could mean 1890, 1990 or 2090).

**Evidence for the client:** record Setup → Users → Staff → New Staff Member → fill the name and email and type a Date of Birth (for example 03/14/1992) → Create. Open the pencil: the date is there. Type 12/12/1990 over it → Save Changes → open the pencil again (and once after refreshing the page): 12/12/1990. Do the same for Middle Name, Nickname and Address. Optional last step: type 12/12/90 and press Save Changes: the message under the date asks for the full four-digit year.

**Not tested:** the Practitioner form in a browser (a backend test covers its create and edit), other browsers, mobile, production.

## 6. Custom disciplines and medical specialties

**Status:** Implemented locally 2026-12-25 (not committed or deployed). **Entry:** [CHANGELOG](CHANGELOG.md). **Decision record:** [ADR-013](ARCHITECTURE.md). **Behavior:** [FEATURES.md](FEATURES.md#clinic-disciplines-and-specialty-client-concern-6-2026-12-25).

**Client report (Missing agreed functionality, High):** administrators cannot create custom disciplines or specify medical specialties, and there is no option under Manage or Setup. Expected: (1) when a discipline isn't available, show "Can't find your discipline? Create one."; (2) administrators can add and manage custom disciplines; (3) a separate, optional specialty field; (4) custom disciplines available across the relevant modules. Example: Discipline "Medical Doctor (MD)", Specialty "Orthopaedics" (optional). Discipline and specialty stay separate so clinics don't need a discipline for every specialty.

**Root causes (Code-inspected, then confirmed in a browser):**
1. **No clinic-wide list.** A clinic's own discipline existed only in the browser that created it ("Create Discipline…" in the staff form kept it in local storage). It was invisible on any other computer, absent from Manage and Setup, and the server never knew its name. This is also the "not on every profile" pattern of item 4.
2. **Services could not use it.** `Service.discipline` accepted only the six built-in disciplines, and the Diary's appointment screen, the booking modal and online booking find a practitioner's services by matching the discipline code. A practitioner with a clinic's own discipline therefore matched no service.
3. **The specialty had no form.** `Practitioner.specialization` already existed and showed in the Diary, the appointment editor and letters, but nothing could set it.
4. **Found on the way (fixed):** the letter merge field `{{sender.discipline}}` printed the raw code for a clinic's own discipline; the Diary notice "No active clinic services exist for…" named the wrong menu ("Setup → Clinic Services") when the page is Manage → Clinical → Clinic Services. **Corrected 2026-12-29:** that fix covered the appointment editor only. The new-appointment window still said "No services configured … Setup → Clinic Services" until the clinic-services fix of 2026-12-29 (CHANGELOG entry of that date), which the Owner reported separately; it is not one of the client's items.

**Owner decisions (2026-12-23 and 2026-12-25):** Owner and Branch Manager create disciplines, inline in the staff form (also in edit mode); a clinic's discipline is for that clinic alone and is never added to the built-in list; it is stored on the server so it shows on every computer; the specialty maps to the existing practitioner field.

**Fix:**
- **Staff form** (Setup → Users → Staff, new and edit): the Discipline list ends with **"Can't find your discipline? Create one."** for an Owner or Branch Manager. It opens a small box (up to 50 characters); **Add** saves the discipline for the clinic and selects it. Others see "Can't find your discipline? Ask an Owner or Branch Manager to add it." A name that already exists selects the existing discipline instead of adding a copy. A **Specialty (optional)** box (up to 200 characters) sits directly under Discipline for practitioners.
- **Manage → Clinical → Disciplines (new):** a table of the six built-in disciplines and the clinic's own, with who uses each. Owner and Branch Manager can **Add discipline**, **Rename**, **Hide / Show** and **Delete** (only when nothing uses it). Everyone else sees the list read-only.
- **Everywhere else:** Clinic Services offers the clinic's disciplines in **Assigned Discipline**, so a service can be matched to the practitioner; the Diary and booking modal now find those services; online booking groups practitioners and labels services by the discipline's name and shows the specialty under it; the staff table shows the specialty under the discipline; letters fill `{{sender.discipline}}` with the name; the letter and note template dropdowns list the clinic's disciplines.
- **Server rules:** the list belongs to the clinic (every branch shares it; another clinic never sees it); only an Owner or Branch Manager can change it (HTTP 403 for anyone else); a discipline saved on staff, a practitioner or a service must be a built-in one, one of the clinic's active ones, or what the record already has. The saved code is made once from the first name and never changes, so a rename or hide never breaks the staff and services that use it.
- **Existing disciplines:** migration `clinics.0027` gives every non-built-in discipline code that practitioners already carry a row in its clinic's list, with the code in title case as the name ("Mri Technician"). The original capitals never reached the server, so the Owner renames them in Manage.

**Decisions I made, to confirm:**
1. **A Manage → Clinical → Disciplines page** for managing the list (add, rename, hide, delete), in addition to creating one inside the staff form as you asked. The client asked that administrators can "add and manage" disciplines and could not find an option under Manage.
2. **Owner and Branch Manager do every change; everyone signed in can read the list.** Front desk and practitioners see it read-only and choose from it.
3. **Rename keeps the saved code; hide, not delete, when in use.** A hidden discipline can't be chosen for anyone new but stays valid where it is saved; delete works only when no practitioner (archived included) and no service uses it.
4. **A new service must have a discipline** when created through the API (the Manage form already required one). Before, a direct API call that left it out was given Occupational Therapy, the same invented default as item 4. **This changed two existing tests** in `apps.patients` that created a service without one (see the CHANGELOG entry).
5. **The letter and note template dropdowns list the clinic's disciplines but keep their own free text.** A name typed there does not add a discipline to the clinic, so a typo in a template cannot add one for everyone.
6. **The specialty is shown** in the staff table under the discipline, and on the public booking card under the discipline tag whenever one is set.
7. **Recovered disciplines are title-cased** ("Mri Technician" for "MRI Technician") until the Owner renames them.
8. **One list per clinic, shared by every branch** (it belongs to the main clinic, like services).
9. **Small extras:** the wrong menu name in the Diary notice is fixed; the Clinic Services page and service form point to Manage → Clinical → Disciplines; the User Manual text (chapters 6, 10, 12, 25 and 26) was updated, with no screenshots re-captured.

**Tested:** 70 new backend tests in `apps.clinics.test_clinic_disciplines` and 25 in `apps.accounts.test_staff_custom_disciplines`; 23 new frontend tests (135 in all); all 15 backend apps that have tests pass on the final code (1,431 tests; the CHANGELOG entry lists each); `manage.py check`, `makemigrations --check --dry-run` and `npm run build` are clean, and lint adds no problems to the 23 touched or new frontend files. Two existing `apps.patients` tests built a service without a discipline, which the new rule refuses; their input now includes one (no assertion changed) and the suite passes (161 tests). Ten deliberate breaks (a discipline always allowed, no role check on writes, the list ignoring the clinic, delete allowed while in use, the specialty not saved, and five more) were each caught by the tests written for them, and the files were restored byte for byte. Four scratch browser runs on synthetic data, 88 of 88 checks: the staff form (create with a specialty, edit, reload, a second browser profile as "another computer"), the Manage page (add, rename, hide, delete, duplicates refused), Clinic Services and the note-template dropdown, online booking and a Branch Manager, and front desk's read-only view. Details and figures in the CHANGELOG entry.

**Evidence for the client (video script):**
1. Sign in as an Owner. Setup → Users → Staff → **New Staff Member**, choose the **Practitioner** role. Open the **Discipline** list and scroll to the last option, **"Can't find your discipline? Create one."** Choose it.
2. Type **Medical Doctor (MD)** and click **Add**. It is selected. In **Specialty (optional)**, type **Orthopaedics**. Fill in the rest and click **Create Staff Member**.
3. The staff table shows **Medical Doctor (MD)** with **Orthopaedics** under it.
4. Open the pencil: Discipline and Specialty are shown. Reload the page and open it again: still there. Open Malasakit in a private window (or another computer) and sign in: the same discipline and specialty.
5. Manage → Clinical → **Disciplines**: the new discipline is listed as Custom and used by 1 practitioner. **Rename** it and see the staff table change; **Hide** it and **Show** it again; point out that **Delete** is disabled while it is in use. Add another discipline here with **Add discipline**.
6. Manage → Clinical → **Clinic Services** → **Create Service**: **Assigned Discipline** offers Medical Doctor (MD). Create a service for it. Open the clinic's online booking page: the practitioner appears under Medical Doctor (MD) with Orthopaedics, and the service is offered.

**Not tested:** Safari, Firefox and Edge; a real phone; production; the Practitioner role in the staff form (a backend test covers it); the Diary's appointment screen and the booking modal in a browser (their service lookup uses the same endpoint the scratch run called directly); the letter merge field in a browser (covered by a backend test); saving a letter or note template in a browser after choosing a clinic discipline; screenshots in the user manual.

**Not changed (recorded):** `/api/practitioners/` and `/api/clinic-services/` still accept writes from any signed-in user, and an Owner still lists every clinic's practitioners (roadmap SEC-37); the staff form still logs its payload to the browser console (roadmap SEC-38); the model default of `Service.discipline` (Occupational Therapy) stays for code that creates a service without the API.

## 7. Public pages sign the user out

**Status:** Implemented locally 2026-12-25 (frontend only; not committed or deployed; no migration, no backend change). **Entry:** [CHANGELOG](CHANGELOG.md). **Decision record:** [ADR-014](ARCHITECTURE.md). **Behavior:** [FEATURES.md](FEATURES.md#authentication-sessions-across-tabs-and-sign-out-verified-2026-12-06). It is part 1 of task A4 (finding F4) in the [authentication plan](security/AUTHENTICATION_HARDENING_PLAN.md).

**Client report (Bug, High):** opening Malasakit in another tab appears to affect the existing login session. Steps: (1) log in; (2) open another tab for the user manual or the video guides; (3) return to the first tab; (4) a credentials-related error appears; (5) click Retry. Actual: the system logs the user out. Expected: Malasakit can be used in several tabs without losing the session. Impact: it disrupts onboarding, because users read the guides while setting up their clinic, and it can lose unsaved work.

**Root cause (Reproduced in a browser on 2026-12-25, before the fix):**
1. The sign-in check (`verifyAuth`) runs on every page load, public pages included. It treated a tab with no per-tab `session_active` marker as a new browser session ("the browser was closed, so sign out") and **deleted the shared sign-in**. A tab opened by typing an address, from a bookmark, or by a link that opens with no opener never has the marker.
2. In two real tabs, following the client's steps: tab 2 opened on `/user-manual` deleted the two tokens and the stored user and overwrote the saved sign-in with a signed-out copy. Tab 1 still showed the user's name, and its next 21 requests went out with no credentials (20 answered 401 "Authentication credentials were not provided.", one had no answer yet). The dashboard showed three error messages and "Error Loading Dashboard" with a **Retry** button. Retry reloads the page, the reload found no tokens, and tab 1 landed on the sign-in page. These are the client's steps 1 to 5.
3. Every other public page did the same: the landing page, features, pricing, the legal pages, and the booking, portal and link pages.

**Owner decisions (2026-12-23):** public pages (user manual, video guides, any public Malasakit page) must never sign out a signed-in user. An app page opened in a new tab still signs everyone out, but the other tabs first show a warning with one button, "Okay, sign out" (the Owner's wording was "Your session has been used by other users…", and "just write the warning"). Closing the browser still signs out.

**Fix (frontend only):**
- **Public pages.** A tab opened on a public page with no marker becomes a **guest tab**: it shows the page as a visitor, writes nothing to the shared storage, sends no sign-in with its requests, and never refreshes or ends the session. Signing in from it makes it a normal tab. The public pages are `/`, the user manual, the video guides (`/demo`), login, register and its two follow-up pages, the forgot and reset password pages, features, pricing, roadmap, security, about, blog, contact, the four legal pages, and the booking, portal, client-form, rebook, confirm and cancel links (each with anything below it). The list is an allow-list kept in `lib/tabSession.ts`; a test reads `App.tsx` and fails if a page wrapped in `PublicRoute` is missing from it.
- **App page in a new tab.** It ends the shared sign-in as before, shows the sign-in page, and tells the other tabs.
- **The dialog** (every other signed-in tab): "Your session has ended", the reason, "Changes you had not saved on this page will be lost.", and one button, **Okay, sign out**. It has no close button; Escape, Tab and a click outside do nothing; the page behind is inert; focus stays on the button. The button ends only that tab's use of the sign-in and loads the sign-in page. It deletes no token, because storage may already hold the sign-in of whoever opened the new tab.
- **Who sees the dialog:** a signed-in tab, when another tab opens an app page, or when a different person signs in on the same browser. The same person signing in again does not interrupt anything.
- **Closing the browser still signs out.** A new browser session that opens an app page first ends the leftover sign-in, as before.

**Decisions I made, to confirm:**
1. **The list of public pages** (above), and **a visitor view in the new tab**: a new tab on `/` or `/login` shows the page as a visitor even though the browser is signed in elsewhere; it does not jump to the dashboard.
2. **The dialog wording** is mine: "Malasakit was opened in another tab or window, so your session in this tab has ended to protect your clinic's records." (and, for a different person, "Another person signed in to Malasakit on this browser, so your session in this tab has ended to protect your clinic's records."). The button is exactly **Okay, sign out**.
3. **The dialog also shows when a different person signs in** on the same browser (the "used by other users" part of your wording). It is a partial safety net for the Critical account-switch finding (SEC-01) for sign-ins made from a tab running this code; the full fix is not built.
4. **Left-over tokens after a browser restart.** If the first page opened after the browser was closed is a public one, the old tokens stay in browser storage until an app page is opened or someone signs in. Nothing on screen can use them (the tab is a visitor), and the tokens were always on disk between sessions, but the old rule deleted them at the first page. Asking the other tabs first would close this; it was not built, because a sleeping tab would not answer and would lose its session, which is this bug again (ADR-014).
5. **A signed-in tab that opens a public page in the same tab** is still sent to the dashboard (`PublicRoute`, unchanged). The guides are meant to open in a new tab, as the client does.
6. **Unchanged:** an ordinary Sign out in one tab does not reach the others (SEC-02, plan A5); the idle tab's own 10-hour limit (F5); the five socket hooks read the stored token directly (they run only on signed-in pages).
7. **A page missing from the list, or a typo in the address, is an app page:** opened in a new tab it still ends the sign-in used elsewhere. A new public page must be added to the list in `lib/tabSession.ts`.
8. **Tabs already open before the deployment** run the old code and neither send nor understand the notices until they are reloaded.

**Tested (real results):**
- **Frontend tests:** `node --test tests/tab-session.test.mjs` → 43 tests, 43 pass (they run the real `tabSession.ts`, `axios.ts`, `auth.store.ts` and the dialog markup, with only the browser replaced). `npm test` → 178 tests (135 existing + 43 new), all pass.
- **Build and lint:** `npx tsc -p tsconfig.app.json --noEmit` is clean; `npm run build` ends with `✓ built in 11.22s`. Lint, compared with the committed files: `tabSession.ts` 0 (new), `axios.ts` 0 (before 0), `auth.store.ts` 1 (before 1, an existing `no-explicit-any`), `SessionEndedModal.tsx` 0 (new), `main.tsx` 0 (before 0). No problem added.
- **Deliberate breaks:** 22 one at a time (public pages wipe again; a guest tab writes, sends the stored token or ends the session on a 401; the app-page wipe stops telling the other tabs; the dialog button deletes the tokens; the same person interrupts a tab; a token inside a notice; the close-browser wipe removed; and others). **22 of 22 caught**, and every file was restored byte for byte.
- **Browser** (headless Chrome, scratch stack, synthetic data; six scenarios, **42 of 42 checks pass** on the final code): the client's steps as an Owner, plus 22 other public pages each opened as a new tab (tab 1 keeps working and shows no dialog, and stays signed in after a reload, which was the old Retry); a guest tab signing in as the same person; a different person signing in (dialog, one button, focus, inert background, Escape, Tab and outside click do nothing, the button deletes nothing); an app page in a new tab (dialog in tab 1, and the new tab keeps working); a tab opened by `window.open` shares the sign-in with no dialog; and closing the browser. The client's steps failed exactly as reported before the fix. The dialog fits at 360 × 640, 640 × 360 and 820 × 1180 with a 44 px button.
- **Backend:** no backend file was edited for this item, so no suite was re-run; the last full run (item 6, 15 apps, 1,431 tests) is the latest.

**Evidence for the client (video script):**
1. Sign in as an Owner and stay on the dashboard (tab 1).
2. Open a new tab and type the address of the user manual (`/user-manual`). It opens as the manual. Do the same with the video guides (`/demo`).
3. Go back to tab 1. It still shows the dashboard with no credentials error. Open Clients, then reload: still signed in. (Before the fix this was the error, Retry, and the sign-in page.)
4. Paste the address of any signed-in page, for example Clients, into a new tab. That tab asks you to sign in.
5. Go back to tab 1. The dialog **"Your session has ended"** is on screen with one button. Press Escape and click outside it: nothing happens.
6. Click **Okay, sign out**. Tab 1 shows the sign-in page.

**Not tested:** Safari, Firefox and Edge (the notices use `BroadcastChannel`, with a storage-event fallback covered by a unit test only); a real phone (emulated sizes only); production; tabs that are asleep or discarded when the notice is sent; browsers that restore tabs on start; the dialog with a screen reader.

**Not changed (recorded):** the account-switch finding (SEC-01) beyond the dialog; Sign out not reaching other tabs (SEC-02); the idle-tab limit (F5); the socket hooks; `App.tsx` (it holds unrelated uncommitted work, so the dialog is mounted from `main.tsx`).

## 8. Private session packages

**Status:** **8.A, 8.B, 8.C and 8.D Implemented locally 2026-12-26; 8.E and 8.F 2026-12-27; 8.G 2026-12-28** (working tree, tested; not committed or deployed). **All of item 8 is now built and the Owner has not yet confirmed it:** by Owner decision (2026-12-26) the confirmation of 8.A to 8.G is done once, after 8.G. Superseded (2026-12-28): "8.A to 8.E Implemented locally; 8.F and 8.G Proposed (analyzed, nothing built)" was out of date after 8.G (and, for 8.F, after 2026-12-27). Superseded (2026-12-27): "8.A, 8.B, 8.C and 8.D Implemented locally; 8.E to 8.G Proposed" was out of date after 8.E. Superseded (2026-12-26): "8.A, 8.B and 8.C Implemented locally; 8.D to 8.G Proposed" was out of date after 8.D. Superseded (2026-12-26): "8.A and 8.B Implemented locally. 8.C needs no change." was out of date after 8.C. **Entry:** [CHANGELOG](CHANGELOG.md). **Decision records:** [ADR-015](ARCHITECTURE.md) (8.A), [ADR-016](ARCHITECTURE.md) (8.B), [ADR-017](ARCHITECTURE.md) (8.C), [ADR-018](ARCHITECTURE.md) (8.D), [ADR-021](ARCHITECTURE.md) (8.E), [ADR-023](ARCHITECTURE.md) (8.F) and [ADR-024](ARCHITECTURE.md) (8.G). **Behavior:** [FEATURES.md](FEATURES.md#clinic-packages-client-concern-8a-2026-12-26), [FEATURES.md](FEATURES.md#package-assignment-to-the-patient-client-concern-8b-2026-12-26) [FEATURES.md](FEATURES.md#automatic-session-tracking-client-concern-8d-2026-12-26) and [FEATURES.md](FEATURES.md#billing-and-payment-client-concern-8e-2026-12-27). **Spec:** [Private Package Sessions](features/private-package-sessions.md) §14 to §19. Superseded (2026-12-26): "8.A Implemented locally; 8.B to 8.G Proposed" was out of date after 8.B.

**Client report:** the user manual tells administrators to open the Private Package Sessions page and click Add Private Package Session, but the client could not find it under Manage or Setup. Private session packages should be standard, clinic-defined packages rather than customised for each patient, managed internally for billing and session tracking, and never offered as services in online booking. The report has seven parts, A to G, and is done one part at a time:

| Part | Subject | Status |
|---|---|---|
| A | Package creation and configuration | **Implemented locally 2026-12-26** |
| B | Assigning packages to patient profiles | **Implemented locally 2026-12-26** (five of six points already held and are now proven by tests; the sixth, the appointment and case of each session, is built) |
| C | Online booking and existing patient accounts | **Implemented locally 2026-12-26** (no sign-in and the matching rule unchanged, by Owner decision; a returning client is booked on their own profile, an archived client is refused, a partial match shows staff a notice, the public reply is trimmed). Superseded (2026-12-26): "No change planned" |
| D | Automatic session tracking (a session is used when the appointment is Completed) | **Implemented locally 2026-12-26** (a session is held when an appointment is added and used when it is Completed; the clinic chooses what a no-show does; a reversed completion returns the session; every use, return and release is in the history) |
| E | Billing, payment status and package statuses | **Implemented locally 2026-12-27** (payment status apart from package status; record payments, refund and lower what is owed from the package; the clinic's payment rule) |
| F | Patient package dashboard | **Implemented locally 2026-12-27** |
| G | Permissions and audit history | **Implemented locally 2026-12-28** (the client's role table on the server, field by field; Owner-only Adjust sessions with a reason; a package's invoice locked to the package screens; the audit in each package's Edit History) |

### 8.A Package creation and configuration (Implemented locally 2026-12-26)

**Code-inspected (why it was not found):** the feature exists (built 2026-10-20, on `origin/main` since 2026-10-21) under **Clients → a client → Private Package Sessions**, not under Manage or Setup, and every package was typed by hand for one client. The manual's chapter 17 says where it is, but step 17.2 started "On the Private Package Sessions page" without repeating the path. A clinic had no way to define "our 6-session package" once.

**Fix (all eight points of 8.A):**
1. **Predefined packages:** Manage → Clinical → **Clinic Packages** (Owner and Branch Manager add and edit). 4, 6, 8 sessions or a mix, as the clinic likes.
2. **Sessions and price:** each package has its own sessions per service and **one price that is independent of the service prices**. The dialog shows what the same sessions would cost bought one by one, for comparison.
3. **Existing services:** the package picks from the clinic's active Clinic Services, one or more, each service once.
4. **Sessions tracked per service:** a client's package lists each service with its own count (for example Initial Assessment 0/1, Neuro Treatment 0/6, Reassessment 0/1), as before.
5. **Edit, activate, deactivate:** a pencil and a Turn off / Turn on button on each row. Packages cannot be deleted; turn them off.
6. **Available to staff:** in the client's sidebar, **Add Private Package Session** now starts from a **Clinic package** list (name, sessions, price). The package keeps the clinic package's name, price and services; the client gets their own copy.
7. **Hidden from online booking:** the list is behind sign-in and appears nowhere in the booking payloads. The public booking page shows only practitioners and individual services.
8. **Template changes never reach given packages:** a client's package is a copy. Editing, renaming, repricing or turning off a clinic package changes only packages added afterwards.
Also built, from the client's field list: description, and an optional **validity period** (days, counted from the day the package is added). An appointment after the last day cannot be assigned to the package, and the package shows **Expired**.

**Decisions I made, to confirm:**
1. **Custom packages are now Owner and Branch Manager only.** Staff and Practitioners could make a one-off package before; now they add from the clinic's packages. This replaces rule D3 of the earlier spec and changed two existing tests. **Until an Owner or Branch Manager has added the clinic's packages, front desk cannot add one.**
2. **A Branch Manager has View on Manage → Clinical by default,** so on screen the Clinic Packages page is read-only for them (the "View Only" notice, buttons that cannot be clicked) until the Owner gives them **Edit** on Manage → Clinical. Clinic Services behaves the same. The server allows a Branch Manager by role. I did not change the default permission; tell me if Branch Managers should have Edit there by default.
3. **Any signed-in role can read the clinic package list, with prices,** including Practitioners (as they can read Clinic Services). The client's table says Practitioners see balances only, with no prices; that is 8.G. Superseded (2026-12-28, 8.G): done. The list leaves the price out for anyone who is not an Owner, a Branch Manager or allowed to record payments.
4. **Validity is counted from the day the package is added,** the last day is included, and it is enforced when an appointment is assigned. The date is not editable on the client's package. "Expired" is shown, but the stored status stays Active.
5. **No delete.** A package that is no longer wanted is turned off.
6. **Services turned off or removed later:** the clinic package shows **Needs attention** and cannot be added to a client until an Owner or Branch Manager fixes it.
7. **The list belongs to the main clinic** and all branches share it (the same rule as the custom disciplines).
8. **Editing a package already given** (price, services, status) is still open to the four package roles; narrowing it is 8.G. Superseded (2026-12-28, 8.G): done. Front Desk changes the notes only, a Branch Manager also the name and status, the Owner alone the price and (through Adjust sessions) the services; a Practitioner changes nothing.
9. **A session is still used when an appointment is assigned,** not when it is Completed (that is 8.D).
10. **No history on a clinic package** beyond who created it and who last changed it, and when.
11. **A renamed clinic package:** the note in the client's package edit dialog shows its current name, so it can differ from the package's own title.
12. **Manual:** chapter 17's text matches the new flow (a new section 17.1, the rest renumbered), but its screenshot of the add form is the old dialog, and the manual's search list (`manual-registry.ts`, your A2 file, untouched) has no "Clinic Packages" words yet.

**Tested (real results):**
- **Backend:** `apps.patients.test_package_templates` → 61 tests OK. **Full regression** on the final code: 15 apps with tests, **1,493 tests, all OK** (the last full run was 1,431; 8.A adds 62). `manage.py check` clean; `makemigrations --check --dry-run` → "No changes detected". Migration `patients.0045` is additive.
- **Frontend:** `node --test tests/package-templates.test.mjs` → 31 of 31; `npm test` → 209 of 209; `tsc` exit 0; `npm run build` ends `✓ built in 10.03s`; eslint on the touched files → 0 problems.
- **Deliberate breaks:** 13 one at a time (Staff may write clinic packages; a custom package open to every role; an edit reaching given packages; expiry not enforced; extra fields ignored instead of refused; a turned-off package still addable; branch users not seeing the clinic's packages; the API open to signed-out visitors; and five in the form helpers). **13 of 13 caught**, every file restored byte for byte.
- **Browser** (headless Chrome, scratch stack, synthetic data): **52 of 52** checks in the main run (the Owner sets up the client's example; front desk adds it to a client; the Owner changes it and the client's package stays as it was; a custom package; an expired package; nothing available; a Branch Manager; online booking) and **7 of 7** in a Branch Manager permission run (blocked by default, working once the Owner grants Edit). All 19 screenshots checked by eye at 1440 × 1000.

**Evidence for the client (video script):**
1. Sign in as an Owner and open **Manage → Clinical → Clinic Packages**. It says "No clinic packages yet".
2. **Add package:** name "Neurological Rehabilitation Package"; add Initial Assessment × 1, Neuro Treatment × 6 and Reassessment × 1; price 8,000; valid for 90 days. The dialog shows "8 sessions in total · the same sessions bought one by one cost ₱11,500.00". Save. The list shows the package with its three services, 8 sessions, ₱8,000.00 and "Separately ₱11,500.00".
3. Click the pencil: everything saved is there. Change the description and save. Turn the package off, then on again.
4. Sign in as front desk (another browser). Open a client → **Private Package Sessions** → **Add Private Package Session**. Choose the clinic package: price, sessions, validity and the services show. **Add package**. The client's list shows 8 remaining, each service counted separately, "Valid until" and an invoice.
5. Back as the Owner: rename the clinic package, raise its price and add treatments. Open the client's package: it still has its original name, price and services. A second client who gets the clinic package now receives the new version.
6. Open the clinic's online booking page: no package appears, only practitioners and individual services.

**Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 1440 pixels; production; the Practitioner's view in a browser (backend tests cover that role); a clinic with several branches in a browser (backend tests cover it); the Needs attention state in a browser (backend and helper tests only).

**Not changed (recorded):** the package invoice, the ₱0 covered appointment lines and the balances; online booking and the patient portal; the roles that can edit an already-given package; the rule that a session is used on assignment.

### 8.B Assigning packages to patient profiles (Implemented locally 2026-12-26)

**Code-inspected first:** five of the six points already held in the code. Nothing needed rebuilding for them, but no test said so, so 8.B proves them (43 new backend tests). The sixth point was missing, and three small things around it needed fixing.

| # | Client's point | Before 8.B | Now |
|---|---|---|---|
| 1 | Assign to the patient profile, not a clinical case | **Already met.** A package has the patient and no case; a session has an appointment and a service line. | Proven by tests (a package added with no case; a patient with no case at all can have one; no case is created or changed by adding a package). |
| 2 | Buy the same package more than once, each with its own balance and payments | **Already met.** Each purchase is its own package with its own invoice. | Proven: two purchases, two invoice numbers, separate balances; a payment on one does not change the other. The appointment's list can now tell them apart. |
| 3 | Unused sessions carry over between cases | **Already met.** Any appointment of the patient can use the package, in any case or none. | Proven with the client's own example: 3 sessions for a right shoulder case, 1 for a left knee case, 2 left on the profile, and a third case can still use them. |
| 4 | Closing or discharging a case does not close the package | **Already met.** Nothing links a case's status to a package. | Proven for discharge and archive: status, balance and history of the package do not change, and the remaining sessions still go to another case. |
| 5 | Only the services the package includes | **Already met.** The server refuses another service (HTTP 400). | Proven: nothing changes after a refusal; a package with several services keeps a balance for each. |
| 6 | Record which appointment and clinical case each session relates to | **Not met.** The package page showed only used and remaining counts; the history line had no date, time or case. | **Built:** a **View sessions** window per package, a `used-sessions` API, and a history that names the appointment and the case as they were. |

**Three small gaps, fixed:**
1. **A new Case was named after the package.** In the Add Private Package Session dialog, "+ Create a new Case" filled the title with the package's name, so a package looked like a case. The title is now blank, with the placeholder "e.g. Right shoulder rehabilitation" and the note "The package stays with the patient, whichever Case the appointment is in."
2. **Two purchases looked the same** in the appointment's package list. Each option now reads `name · invoice number · bought date · valid until date — N sessions left for service`, oldest purchase first.
3. **An expired package was offered** in that list, although the server then refused it. Expired packages are now left out, and when nothing can be used the card says why ("None of this patient's active packages can be used for Physiotherapy Session: 2 have expired.").

**Decisions I made, to confirm:**
1. **The case of a used session is read from the appointment, not stored on the session** (ADR-016). It is always the case the appointment is in today: if staff move an appointment to another case, its row moves with it. The history keeps a copy of the case as it was when the appointment was added or removed. The alternative, storing the case on the session, would go stale on a move and needs a migration and a back-fill; there is **no migration** in 8.B.
2. **Payment history stays on each purchase's invoice** (client → Invoices). I did not add a payment list to the package API: it would let every package role read payments before the client's role table (8.G) exists. Payment statuses on the package are 8.E. Superseded (2026-12-27, 8.E; 2026-12-28, 8.G): the package now has its own payments window for people who may record payments, and the role table exists.
3. **A session is still used as soon as an appointment is added to the package,** not when it is Completed (8.D). Until then View sessions can list scheduled appointments as used, so every row shows its appointment status.
4. **Everyone who can read a package can read its sessions list,** practitioners included, with the appointment, practitioner and case. The client's table lets practitioners view balances only; narrowing it is 8.G. Reviewed (2026-12-28, 8.G) and kept: the client's table lets a clinician view remaining sessions, so a clinician still reads the sessions list; 8.G narrowed what a clinician can change and see in money, not this read.
5. **Expired packages are hidden from the appointment's list,** and a new Case is no longer named after the package (the two small behavior changes above).
6. **Not added, because not asked:** moving sessions between packages or patients ("transfer", still undecided in the spec), and a per-case limit on a package (the client wants none).

**Tested (real results):**
- **Backend:** `apps.patients.test_package_patient_assignment` → **43 tests OK** (the package belongs to the patient 4; carry-over between cases 11; closing a case 6; the same package twice 7; included services 3; the history records the case 5; who can read the list 7). The six existing package modules still pass after the history change (27, 42, 16, 15, 61 and 13 tests). **Full regression** on the final code: 15 apps with tests, **1,536 tests, all OK** (the last full run was 1,493; 8.B adds 43). `manage.py check` clean; `makemigrations --check --dry-run` → "No changes detected" (no migration).
- **Frontend:** `node --test tests/package-sessions.test.mjs` → 34 of 34; `npm test` → 243 of 243; `tsc` exit 0; `npm run build` ends `✓ built in 9.80s`; eslint on the eight touched files → 0 problems.
- **Deliberate breaks:** 20 one at a time (12 backend, 8 frontend). The first run caught 18 of 19: a weak ordering test let "newest added first" through. I rewrote it and re-ran: **20 of 20 caught**, every file restored byte for byte.
- **Browser** (headless Chrome, scratch stack, synthetic data, front desk and Owner profiles): **37 of 37** checks on the second attempt, covering the client's example end to end (3 + 1 sessions, 2 left), View sessions, discharging and archiving cases, a fifth session for an archived case, the same package bought twice, the appointment's list for two purchases and for expired packages. The first attempt stopped at a step because of my script, not the product; it was fixed and the run repeated from clean data. I found by eye that the **Discharged** and **Archived** tags were cut off at the right edge of the sessions window; I widened the window and moved the tag under the case title, then re-measured at 1440, 1100, 900 and 768 px wide: **8 of 8** checks (no sideways scrolling, both tags shown). The 37 checks ran before that CSS-only change and were not repeated. A separate small run opened **Edit History** for both purchases: **6 of 6** checks (each line names the appointment's date, a 12-hour time and the session number, then the clinical case).

**Evidence for the client (video script):**
1. Sign in as front desk. Open a client → **Private Package Sessions** → **Add Private Package Session**. Choose "6 Physiotherapy Sessions" (₱7,200.00, valid 90 days) and **Add package**. Open the client's **Cases**: none was created or changed.
2. Open the Diary. Open three of the client's appointments in the **Right shoulder rehabilitation** case, one by one. In the **Private Package Session** card the list reads the package name, its invoice number, the day it was bought and "6 sessions left for Physiotherapy Session". Click **Add to package** each time. Do the same for one appointment in the **Left knee rehabilitation** case.
3. Back on **Private Package Sessions**: "2 remaining, 4 of 6 used". Click **View sessions**: three sessions for the shoulder case and one for the knee case, each with its date, time (AM or PM), practitioner and status, and the note "This package belongs to the patient".
4. Sign in as the Owner. Open the client's **Cases**. On the shoulder case click **Edit**, set **Status** to **Discharged** and **Save Changes**. On the knee case click **Archive** and confirm **Archive Case**. Reopen the package: it is still **Active** with 2 remaining. **View sessions** marks both cases **Closed** (with the **Discharged** and **Archived** tags) and still lists their sessions.
5. As front desk, open one more appointment (a closed case can still be used; it is only a label) and click **Add to package**: 5 of 6 used, 1 remaining. **View sessions** lists it under that case.
6. Click **Add Private Package Session** again and add the same package. The page now has two rows, with different invoice numbers and balances (5 used and 1 left against 0 used and 6 left). Open an appointment in a new case ("Lower back pain"): the list names both purchases, the older first, each with its own sessions left. Choose the second one and **Add to package**: the session is taken from that purchase, and its **View sessions** shows it under "Lower back pain". Open **Edit History**: the latest line names the appointment's date and time and its clinical case.

**Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 768 pixels; production; the Practitioner's view in a browser (backend tests cover that role); a clinic with several branches in a browser (backend tests cover it); a patient with more than two purchases of the same package in a browser (helper tests cover it); the message "Enter a title for the new Case." in a browser (existing code, read but not exercised this time).

**Not changed (recorded):** when a session counts as used (8.D); the package invoice, the ₱0 covered appointment lines and the balances; online booking and the patient portal; who can edit an already-given package; the manual's search list and its chapter 17 screenshots (the text is updated).

### 8.C Online booking and existing patient accounts (Implemented locally 2026-12-26)

**Owner decisions for 8.C (2026-12-26):**
- **No patient sign-in.** "There will be NO SIGN INS. There are only filling up information, and through their filled up information Malasakit detects existing clients based on the current monitoring functions. Online booking remains booking. No sign in for patients."
- **The matching rule stays as it is.** "Keep current": a client with a different email and similar names can be merged by staff, and Malasakit already has merging.
- **A notification only,** "on top of client name in client page and in the appointment. But it's only notification. No other function."
- **Trim the booking reply now** (first name and last initial, no phone, no internal client number).
- **Packages stay internal.** "Patients book appointments, not package sessions. Package allocation and tracking are handled internally." They stay in the patient profile's sidebar and are not offered online.

**Code-inspected and probed first.** The client's list assumes a patient signs in. Malasakit has no patient sign-in (the Owner confirmed there will be none). Online booking has two routes: a returning client types an email and a date of birth, or anyone fills in the full form and the matching engine compares name, date of birth, phone and email. A throwaway probe on the old code (scratch database, test data) showed:
1. **A second profile for a known client.** An existing client who typed a different email in the full form got a second profile, and the appointment was not on the existing one. The "merge suggestion" the code said it logged **was never written**: the call used fields the log table does not have, failed every time, and was only logged as a warning. Superseded (2026-12-26): the earlier plan line "a new profile is created and a merge suggestion logged" was wrong.
2. **An archived client was welcomed back,** and the booking was saved on the archived profile, against the Owner's O-4 rule that a new booking never goes to an archived client.
3. **A profile merged away could be chosen** for a returning booking.
4. **Two live profiles with the same email were chosen differently:** the booking page picked the newest, the matching engine the oldest.
5. **The public reply gave away too much:** the stored full name, the full phone number and the internal client number, to anyone who typed a known email and date of birth.
6. **Smaller gaps:** a returning client with no phone on file could not book (HTTP 400 "This field may not be blank"); a phone stored in the local format (09...) was compared with the international form and could create a duplicate; an unreadable date of birth in the returning route ended in a server error.

| # | Client's point | Before 8.C | Now |
|---|---|---|---|
| 1 | Packages must not be bookable online | **Already met.** The booking page lists only active, portal-visible services that are not packages. | Proven by a test. |
| 2 | Patients keep booking individual services | **Already met.** | Proven by a test (the browser run booked an Initial Assessment). |
| 3 | An existing patient's booking links to their profile | **Partly.** All of name, date of birth, phone and email had to match, and a returning booking could land on an archived or merged-away profile. | **Built.** The returning route books on that client's own record; an exact full-form match links to the client; an archived client is refused. |
| 4 | No duplicate profiles | **Partly.** A partial match still creates a profile, and the suggestion was never recorded. | **By Owner decision, partial matches still create a profile.** Staff now see a "Possible duplicate client" notice and merge from Clients. Exact matches and returning clients never create one. |
| 5 | Records, appointments and packages stay on one patient | **Already met.** | Proven: the booking adds one appointment to the same profile, and a package is not touched. |
| 6 | Link by a unique identifier, not names or phone numbers alone | **Not met** on the returning route. | **Built in the way the no-sign-in decision allows:** once the email and date of birth identify a client, the booking is saved against that client's own record (its internal id, shown to staff as the Client ID). Patients are never asked for an ID. |

**What changed.**
- **One shared lookup** for the "Welcome back" check and the booking, so they cannot disagree: it ignores deleted and merged-away profiles, prefers a client who is not archived and, among several, the oldest.
- **Two different people on one email and birth date** (for example twins on a parent's email) are **not guessed between**: the check says "no match" and the person fills in the full form.
- **An archived client** gets "We can't complete this booking online. Please contact <clinic> on <phone> or <email> to book your appointment." at the email step and, if they get past it, when they submit. Nothing is created, not even a staff notification.
- **The notice.** A partial match marks the new profile with the existing client's id and what matched. An amber banner "Possible duplicate client" appears at the top of **every tab of the client's page** and under the appointment's header. It has no buttons. It names the existing client (and Client ID) only to a user who may see that client's branch; others read "a client of your clinic". It goes away when either profile is merged, archived or deleted. The raw link to the other client is never sent to the browser.
- **The public reply** shows the first name and last initial for a returning client, no phone, and never the internal client number. The clinic still keeps the full details on the booking.
- **The failing merge-log call is removed** from online booking and from the staff "add client" path. The staff warning toast for a possible duplicate is unchanged.
- **A client with no phone on file** can now book online.
- **Manual (text only):** chapter 25's online-booking tip now matches the real behavior; chapter 14 has a short note about the notice. `manual-registry.ts` is untouched.

**Decisions I made, to confirm:**
1. **An archived client is refused online,** with the clinic's contact details, the same rule as O-4 for public rebooking. The alternatives were to keep booking them on the archived profile (the old behavior) or to restore them automatically.
2. **The oldest live profile is chosen** when several carry the same email, date of birth and name, so the check and the booking always agree.
3. **Twins and other different people on one email fall back to the full form.**
4. **The notice has no dismiss.** It stays until the profiles are merged, or either is archived or deleted. A "Dismiss" button would be a small later change.
5. **The notice shows on every client tab** and in the appointment, not only on the Profile tab.
6. **The matching rule, the way names are compared and the notification list are unchanged.** In particular "María" and "Maria", or a name with a double space, still do not match.
7. **Nothing new for patients to type or remember.** The "unique identifier" is the client's own record on the server.

**Tested (real results):**
- **Backend:** `apps.patients.test_online_booking_patient_matching` → **44 tests OK**: an existing client's booking links to their profile 9, choosing between similar profiles 6, a partial match 4, an archived client 6, the notice 10, the public reply 4, packages stay internal 5. `apps.patients` on its own earlier → 308 OK (266 before plus 42; two tests were added afterwards). Full backend regression: **1,580 tests in 15 apps, every app OK, no failures** (1,536 at the last full run, for 8.B; the difference is the 44 new tests). `manage.py check` reports no issues and `makemigrations --check --dry-run` no changes.
- **Frontend:** `node --test tests/possible-duplicate-notice.test.mjs` → 7 of 7; `npm test` → **250 of 250**; `npx tsc -p tsconfig.app.json --noEmit` → exit 0; `npm run build` → `✓ built in 9.50s`; eslint on the twelve touched frontend files → the problems in `AppointmentView.tsx` (18), `PatientDetailsForm.tsx` (5) and `types/patient.ts` (2) are the same counts as at the last commit, and every other touched file has none. The whole-project `npm run lint` reports 504 problems (468 errors, 36 warnings), the repository's existing backlog.
- **Deliberate breaks:** 24 (backend 20, frontend 4), one at a time, each file restored byte for byte (SHA-256 compared). **The first run caught 22 of 24.** The two it missed showed weak tests: a merged-away profile was hidden by the "prefer a client who is not archived" rule, and removing the refusal before saving looked the same, because the booking was saved and then deleted although the saved booking had already notified the staff. I added two tests (an email that only the merged-away profile carries, and a count of staff notifications after a refusal with a control that does count one for an accepted booking) and re-ran those: **24 of 24 caught.**
- **Probe:** a failed confirmation after a public booking was saved still returns HTTP 201 with status CONFIRMED and a reference number, and no appointment exists (see "Findings").
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data, separate profiles for the public visitor, the Owner and a Branch Manager of one branch only): **40 checks pass.** Visitor 17 of 17 (16 in the main run, and one more, S2d, run on its own afterwards): a returning client books with an email and date of birth and sees "Welcome back! Patient: R.R., Phone ending in: 0001" and, after booking, "Rita R." only; no new profile and the appointment is on her profile; an archived client sees the red "contact the clinic" message with the clinic's phone and email, and pressing Confirm Booking afterwards books nothing; a full form with the same name, birth date and phone but a new email creates a profile flagged to the existing client. Staff 23 of 23: the banner on the client page (every tab I opened), above the profile card, with no button or link; the same banner under the appointment's header; no banner for the existing client or for a client with no partial match; the Branch Manager sees "a client of your clinic" and no name or number of the other client anywhere; after the existing merge function the merged-away profile no longer opens, and after the existing client is archived the other client's banner goes away. One check (S4j) failed on the first run because my script moved the Diary to the wrong week on a second visit; I fixed the script and re-ran that one check alone, because the earlier steps had changed the data. The visitor run was done twice (once on a database I then rebuilt), both 16 of 16.

**Evidence for the client (video script):**
1. Open the clinic's online booking page in a private window, so nobody is signed in. Pick a practitioner and a single service (no package is listed), a day and a time.
2. On **Your Booking Details**, type the email and date of birth of an existing client and press **Continue**. The page says **Welcome back!** with the initials and the last four phone digits. Tick the terms, sign the Data Privacy consent and press **Confirm Booking**. The page shows the first name and last initial only.
3. Sign in as front desk. Open **Clients**: still one client. Open the client's **Appointments** tab: the new appointment is there.
4. Back on the booking page, type the email and date of birth of an archived client. A red message says to contact the clinic and gives its phone and email. Nothing is booked.
5. Fill in the full form with the same name, birth date and phone as an existing client, but a different email, and book. Sign in: the new client's page and appointment show the amber **Possible duplicate client** banner naming the existing client and what matched.
6. Open **Clients**, merge the two. The banner is gone. It never merges anything by itself.

**Not tested:** Safari, Firefox and Edge; a real phone or any screen narrower than 768 pixels; production; a clinic whose booking page has a clinic consent form enabled (the scratch clinic had none); a booking made through a branch's own page in a browser (a backend test covers it); the Staff and Practitioner roles seeing the notice in a browser (backend tests cover the scope rule); the appointment banner for a viewer who cannot see the other client's branch (a backend test and the frontend tests cover it); the confirmation email's appearance (a backend test checks its text with an in-memory mail backend); two backend workers.

**Findings recorded, not fixed here:**
- **SEC-39:** the email and date-of-birth step has no attempt limit and shows the initials and last four phone digits of a client it identifies. The booking reply is trimmed; the limit waits for the public-endpoint work (O-19).
- **SEC-40:** if confirming a booking fails after it was saved, the patient still gets HTTP 201 "Booking Confirmed" and a reference number, and nothing appears in the Diary (probe, simulated failure). It was already so before 8.C.
- **Every online booking is saved as an "Initial" appointment,** even for a returning client (hard-coded before 8.C). This feeds the Diary's "New" count and reports.
- **Name variants still create a profile:** an extra space or an accent ("María") is a different name to the matching rule, which the Owner chose to keep.
- **Not built:** a one-time code or any other second step for returning clients, because of the no-sign-in decision.
- **The old known issue** "portal confirmation consumes the case's session" no longer applies (case session limits were retired on 2026-10-20); the booking still attaches the patient's latest open case or creates "Auto-generated case from portal booking #...".

**Deploy:** backend first, then run `python manage.py migrate` (`patients.0046`, additive: two columns on the client table), then the frontend. An old cached frontend still works with the new backend, but I did not open it against the new backend: for an archived client's email it would most likely offer the full form, and the server then refuses the booking with the "contact the clinic" message (nothing is created). The page's submit handler already shows the server's `detail` text, so that message would appear (read in the code; not run).

### 8.D Automatic session tracking (Implemented locally 2026-12-26)

**What was wrong (Code-inspected):** a session counted as used the moment staff added an appointment to a package, whatever happened to the appointment afterwards. Cancelling or deleting it gave the session back; a No-show or Did Not Arrive (DNA) always stayed used, with no way to choose otherwise. Marking an appointment Completed, or undoing that, changed nothing on the package. The history recorded only the assignment and its removal.

**The fix in one paragraph:** a session now has three states, worked out from the appointment each time and never stored, so a status can be changed and changed back without a counter drifting. **Booked** means the appointment was added to the package and one session is held for it, so one session can never go to two appointments and the balance can never go below zero. **Completed** means the appointment is Completed (or is a no-show that the clinic's rule counts), and only then is the session used. **Released** means the appointment was cancelled or deleted (or is a no-show the clinic gives back), and the session is free again. See [ADR-018](ARCHITECTURE.md).

| # | Client's point | Result | Evidence |
|---|---|---|---|
| 1 | Track purchased, completed and remaining sessions once a package is assigned | **Met.** The package list and the sessions window show Purchased, Completed, Booked and Remaining, per service and per package. "Remaining" is purchased minus completed minus booked, so a booked session already reduces it | tests; browser |
| 2 | Deduct one eligible session when the appointment is Completed | **Met** | tests; browser |
| 3 | Deduct nothing when booked, confirmed, rescheduled or cancelled | **Met.** Booking holds a session (labelled Booked, not used); confirming, checking in, starting and rescheduling change nothing; cancelling returns the held session | tests; browser |
| 4 | Apply the clinic's configured policy to no-shows | **Met.** Manage → Clinical → Clinic Packages → Session rules: **A no-show uses a session** (the default, how packages worked before) or **A no-show gives the session back**. The rule is copied onto the session when the no-show happens, so changing it later affects only later no-shows | tests; browser |
| 5 | Prevent duplicate deductions and negative balances | **Met.** One usage per appointment, so completing twice, or saving a Completed appointment again, uses one session. An appointment that gave its session back cannot be brought back while the package has none free (HTTP 400, plain message). Completing is never refused | tests (the refusal by tests only); browser for the double completion |
| 6 | Restore a session when an incorrect completion is reversed | **Met on the server for any route** that moves the status away from Completed. **On the screens, the reversal is Remove from package** on the appointment's card. There is no "Undo Completed" control (see "For the Owner to confirm") | tests; browser |
| 7 | With several eligible packages, staff choose | **Met.** Nothing is applied automatically, even when only one package qualifies. The box starts on "Not part of a package" and **Add to package** stays disabled until one is chosen | tests; browser |
| 8 | Record deductions, reversals and manual adjustments in the history | **Met for deductions, reversals and releases:** three new Edit History actions, **Session Used**, **Session Restored** and **Session Released**, each with the appointment's date and 12-hour time, its status before and after, its case, the no-show rule, a reason in plain words and who did it. **Manual adjustments** are still a package edit, logged as Package Updated; a dedicated adjustment with a reason, for the Owner only, belongs to 8.G | tests; browser |
| S | **Initial assessment safeguard** | **Met.** A session is used only when the service is in the package, the package was active and valid on the appointment's date when it was added, the service had a session left, staff chose that package for that appointment, and the appointment is Completed. An initial assessment that is not in the package never touches it, and none of this patient's packages are offered for it | 6 tests, one per condition and the "not in the package" case; browser |

**Other changes:** the appointment's card says which state its session is in (blue Booked, green Used, amber No-show used, gray No-show or Cancelled given back). A Did Not Arrive saved from the appointment screen now records who did it, so the history line names the staff member. A new read-only command, `python manage.py report_package_sessions`, counts packages, sessions held, completed, booked, overdue and given back, so the clinic can see the effect before this goes live. The user manual's chapter 17 describes the new rule (text only).

**For the Owner to confirm** (my choices, not yet confirmed):
1. A booked session already reduces "remaining", so a clinic that books ahead sees the package fill up before the visits happen. It is labelled Booked, not used. The other way (leave "remaining" alone until the visit) would let one session be promised to two appointments.
2. A past appointment that was never marked Completed or Cancelled stays held, and shows **Booked, overdue**, so the balance cannot go negative; staff mark the appointment. The count command shows how many exist.
3. Whether a package is "active and valid" is judged on the appointment's date when it is added to the package, not on the day it is marked Completed, so a late click cannot give a free session.
4. In Malasakit an appointment is marked Completed when a **clinical note is saved** for it; no screen has a Complete button. Any save of a note counts, a draft included, so saving a draft note uses the session. Changing that is a separate change to the note rules.
5. No screen can undo a Completed status. The only reversal on the screens is **Remove from package**. Option: an "Undo Completed" control for the Owner and Branch Manager. It is not built.
6. An appointment deleted for good frees its session and writes the history line without an appointment link. No screen offers a delete today (the front end's `deleteAppointment` is never called, and permanent case deletion is switched off for every role); the API route is tested.
7. An appointment covered by a package keeps its ₱0 service line even when its session is given back (a returned no-show). Invoices and the "unpaid package" restriction are 8.E.

**Tested (real results, 2026-12-26, scratch database and scratch servers only):**
- **Backend:** `apps.patients.test_package_session_tracking` → **70 tests OK**. Full regression, one app per command: **1,680 tests in 15 apps, every app OK, no failures** (1,580 at the last full run, for 8.C). The tree also held another session's unfinished item 9 changes. `manage.py check` reports no issues and `makemigrations --check --dry-run` no changes. Three of the 70 tests were added after the first full run: two of them (the answer to the save that marks a no-show, and who marked a Did Not Arrive) were seen failing before their fixes and passing after, and the third guards the neighbouring case.
- **Frontend:** `npm test` → **303 of 303** (34 new); `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the ten touched files → exit 0; `npm run build` → `✓ built in 12.20s`. One timing assertion from item 7 failed once while the machine was loaded by the backend regression, and passed on a quiet run.
- **Deliberate breaks:** 15, one at a time; the tests caught 14. The 15th changes nothing a user can see, and a stronger version of it was caught.
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data, front desk and Owner): **57 of 57 checks pass**: the Session rules card and its saved change; booking holds a session; confirm, check-in, start and reschedule deduct nothing; completing uses one session and completing again none; a no-show under each rule; cancelling returns the session; Remove from package asks a plain question and returns it; an initial assessment that is not in the package leaves the package alone; two eligible packages force a choice; the sessions window and Edit History show the new lines with 12-hour times.

**Evidence for the client (video script):**
1. Sign in as the Owner. Open **Manage → Clinical → Clinic Packages** and show the **Session rules** card on "A no-show uses a session". Switch it to "A no-show gives the session back", show "Last changed by" with the date and a 12-hour time, then switch it back.
2. Open a client who has a package (**Clients → the client → Private Package Sessions**) and note its numbers. In the Diary, open the client's appointment for a service in the package. In the package card choose the package and press **Add to package**. The card says **Booked on a Private Package Session** and the package shows one booked session, not a used one. Reschedule the appointment: nothing changes.
3. Open the appointment's **Clinical Notes** tab and save a note: the app marks the appointment Completed. The card turns green, **Used a Private Package Session**, and the package shows one completed session. *(I did not click this path in my browser run; I used the server's complete action. Check it while recording.)* Save the note again: no second session is used.
4. Open **Edit History** on the package: a **Session Used** line with the appointment's date and 12-hour time, its status before and after, and who did it.
5. Open a second appointment, Status tab, set **Arrival Status** to Did Not Arrive. The card says **No-show: session used**. Ask the Owner to switch the rule to "gives the session back" and mark another no-show: **No-show: session given back**, and nothing is deducted.
6. On the first appointment's card choose **Remove from package** and confirm. The session returns and Edit History shows **Session Restored** with the reason. Then open an **Initial Assessment** for the same client: the card says none of the client's packages include it, and the package balance does not move.

**Not tested:** Safari, Firefox and Edge; a phone or any screen narrower than 768 pixels; production; the Branch Manager and Practitioner roles in a browser (backend tests cover the permissions); saving a clinical note to complete an appointment, in a browser; the refusal that stops a negative balance, in a browser (no screen can bring a cancelled appointment back, so tests only); two backend workers; any real SMS or email (the scratch run sent none). The manual's screenshots 17.4 and 17.4.1 still show the old card.

**Findings recorded, not fixed here:**
- `AppointmentViewSet.perform_destroy` says "soft-deleting" in its comment, but the appointment is removed for good (the model does not override `delete()`). Nothing in the app marks an appointment soft-deleted, and no front-end code calls the delete helper. No change made.
- The no-show rule is one setting per clinic. A rule per service is not built.
- Soft-deleted appointments are not listed in the sessions window; their lines stay in the history.

**Deploy:** backend first, then `python manage.py migrate` (`patients.0047`, additive: one new column and one new table, no data changed, together with the earlier undeployed migrations `accounts.0028` to `0030`, `clinics.0024` to `0027`, `clinic_services.0005` and `patients.0044` to `0046`), then the frontend. Before the backend goes live, run `python manage.py report_package_sessions` (counts only) and review the overdue sessions; no package's "remaining" number changes when this goes live, because every no-show made before keeps counting as used. `used` and `remaining` keep their meaning, so an older cached frontend should show the same numbers; I did not open one against the new backend.

### 8.E Billing and payment integration (Implemented locally 2026-12-27)

**What was wrong (Code-inspected):** a package had one stored status (Active, Completed or Cancelled) and its money lived only on the invoice screen. There was no payment status; a payment, refund or write-off could not be made from the package; the package's history showed no money; "Expired" and "Pending" did not exist as statuses; and nothing could hold a package back until it was paid (open question Q10 in the spec: "not enforced").

**The fix in one paragraph:** a package now has a **payment status** (Unpaid, Partially paid, Paid, and No charge for a package with no price) and a **package status** (Pending, Active, Completed, Expired, Cancelled), worked out separately from the package and its invoice and never stored, so they cannot disagree with Clients → Invoices. Staff record full or part payments on the package through the existing payment code; the Owner can refund money and lower what is owed, always with a reason; every step is in the package's Edit History. A clinic chooses whether a package that is not fully paid may be used: **Any time** (the default, so nothing changes until a clinic chooses), **After a first payment**, or **Only when fully paid**. The rule is checked only when staff add an appointment to a package, and never stops an appointment being booked, completed or having its note saved. See [ADR-021](ARCHITECTURE.md).

| # | Client's point | Result | Evidence |
|---|---|---|---|
| 1 | Generate or link an invoice when a package is purchased | **Met (existing since 2026-10-20, now proven and shown).** Every priced package gets its invoice when it is added; the list and the Payments window show its number. A priced package whose invoice is missing gets a new one with its first payment. A package with no price has no invoice and reads **No charge** | tests; browser |
| 2 | Record full and partial payments using the existing payment system | **Met.** **Record payment** (a shortcut on the package row, or in the Payments window) writes an ordinary payment on that invoice: receipt number, invoice version, the same reports. The amount starts as what is owed and can never be more. Cash, GCash, PayMaya, credit or debit card, bank transfer or check, with a bank, reference and note | tests; browser |
| 3 | Display outstanding balances and payment history | **Met.** The list shows price, payment badge, paid and due, what was refunded and the invoice number. The Payments window shows the invoice total, paid, still owed, and every payment and refund (date, receipt, type, method, amount, who recorded it), newest first, plus the lines that lowered the price | tests; browser |
| 4 | Track payment status separately from package status | **Met.** Two badges, two columns and two filter sets. A part-paid package stays **Active** under the default rule; a cancelled part-paid package reads **Cancelled** and **Partially paid** | tests; browser |
| 5 | Allow authorised refunds and payment adjustments | **Met, Owner only, reason required.** **Refund** (a negative payment; by default the same amount also comes off the invoice, or untick the box to keep the price) and **Lower what is owed** (a write-off or one-off discount that can never go below what was paid). "Payment adjustments" is read as lowering what is owed, by Owner decision (2026-12-27). Nothing is edited or deleted; a mistake is fixed with another row | tests; browser |
| 6 | Configurable restrictions on package use when payments are outstanding | **Met.** Manage → Clinical → Clinic Packages → Session rules: **Any time** (default), **After a first payment**, **Only when fully paid**. A package the rule holds back is **Pending** with the reason; it is not offered on the appointment's card (which says why) and the server refuses it with the same words | tests; browser |
| S | "A partially paid package may remain active if permitted by the clinic's payment policy" | **Met.** Under Any time and After a first payment a part-paid package is Active and can be used; under Only when fully paid it is Pending | tests; browser |

**Owner decisions (2026-12-27):** (1) three choices for the payment rule, checked only when an appointment is added to a package; (2) a refund also lowers the package price by the same amount by default, with a tick box to keep the price (for a payment entered by mistake); (3) "payment adjustment" means **Lower what is owed**, Owner only, with a reason, never below what was paid. Percentage discounts and instalments stay in Phase 2.

**For the Owner to confirm** (my choices, not yet confirmed):
1. **Cancelling a package does not cancel its invoice.** A part-paid package that is cancelled keeps a balance on the invoice until the Owner uses Refund or Lower what is owed. Option: make Cancel offer to void the invoice. It is not built.
2. **A fourth payment status, No charge,** for a package with no price (and for an invoice that was voided or cancelled with nothing paid). The client listed three statuses.
3. **A package becomes Completed by itself** when every session is used (it used to stay Active until staff marked it).
4. **A payment can never be more than what is owed** on the package screen, and it is refused on a package with no charge and on a cancelled invoice. A payment **can** be recorded on a cancelled package, to settle the books.
5. **Who records a payment:** Owner, Branch Manager, Staff (front desk) and Finance, which is the existing invoice-edit access. A Practitioner can read the payment history but cannot record. The client's role table (8.G) may narrow this and will hide prices from Practitioners. Superseded (2026-12-27, 8.F): a Practitioner and a read-only user no longer read the payment history or any price. The rest of the role table was built in 8.G (2026-12-28).
6. **The rule is checked only when an appointment is added to a package.** An appointment added before the rule was changed, or before the package became Pending, keeps its session; completing it, or saving its clinical note, is never blocked.
7. **Percentage discounts, instalment plans and expiry notices** remain Phase 2, as the client listed them.
8. **The package list's columns.** The Price / Payment column no longer breaks across lines and a Pending package shows a short "Waiting for payment" note (the full reason is on hover, in the Payments window and on the appointment's card). At widths under about 1,280 pixels the table scrolls sideways inside its card, as it did before.

**Tested (real results, 2026-12-27, scratch database and scratch servers only):**
- **Backend:** `apps.patients.test_package_billing` → **122 tests OK**; the whole `apps.patients` → **502 OK**; `apps.billing` → **95 OK**. Full regression, one app per command: **1,880 tests in 15 apps, every app OK, no failures** (run before the last 8 tests were added; the tree also held other sessions' unfinished work). `manage.py check` reports no issues and `makemigrations --check --dry-run` no changes.
- **Frontend:** `npm test` → **463 of 463** (65 new); `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the ten touched files → exit 0; `npm run build` → `✓ built in 9.98s`.
- **Deliberate breaks:** backend 31 and frontend 25, one at a time. The frontend tests caught all 25. The backend tests caught 29 of 31 the first time; the two that got through were the service's own copies of "a reason is required" and "the lower-the-price box starts ticked", which the API's input checks had been hiding. I added 8 tests that call the service directly, and both breaks are now caught.
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data, front desk, Owner and Practitioner): **114 of 114 checks pass**. Every step of the video script below, the bad entries, the three refund and lowering cases, the Practitioner's read-only view and a 390-pixel screen. Looking at the screenshots found a cramped Price / Payment column; it was fixed and the final run passed.
- **Probe:** a Practitioner posting to the ordinary payments API got HTTP 201 (SEC-41, below).

**Evidence for the client (video script):**
1. Sign in as front desk. Open a client with an unpaid package (**Clients → the client → Private Package Sessions**). Show the two badges on the row, **Unpaid** and **Active**, and the filter chips. Press **Record payment**: the amount is filled with what is owed. Try 0 and a date in the future (each is refused with a plain message), then record a part payment: 3,000, **GCash**, a reference and a note. The window reads **Partially paid**, ₱3,000.00 paid, ₱4,200.00 still owed, with a receipt number.
2. Record the rest. The package turns **Paid**, "Nothing is owed on this package." and the Record payment buttons go. Open **Invoices**: the same two payments, and the invoice is Paid.
3. Sign in as the Owner. On the paid package press **Payments → Refund**. Enter 4,800.00 and a reason, leave **Also lower the package price by this amount** ticked and read the line under the form. Save: a red refund row, **What lowered the price**, invoice total ₱2,400.00.
4. Refund 400.00 with the box **unticked** (a payment entered by mistake): the package reads **Partially paid** with ₱400.00 owed again. Then press **Lower what is owed**, enter 400.00 and a reason: **Paid**.
5. Open **Edit History** on the package: each step in words, with the reason, who did it and a 12-hour time.
6. Open **Manage → Clinical → Clinic Packages → Session rules** and choose **Only when fully paid**. Back on a client with an unpaid package it reads **Pending** (hover for the reason; try the Pending filter). In an appointment's Private Package Session card it is not offered, and the card says it is waiting for payment. Record the payment: it is offered again. Set the rule back to **Any time**.

**Not tested:** Safari, Firefox and Edge; a real phone (only a 390-pixel-wide emulated screen); production, including real receipts; two backend workers; the Branch Manager and Finance roles recording a payment in a browser (backend tests cover the permission); a package with a priced invoice that was deleted (test only); the package list at 1,024 pixels (it scrolls sideways inside its card, as before); any real SMS or email (the scratch run sent none).

**Findings recorded, not fixed here:**
- **SEC-41:** the ordinary payments API (`/api/payments/`) and invoices API check only that the caller is signed in, so any signed-in user can create a payment through them. The package screens check the invoice permission and Owner-only for refunds, and edit and delete of package money are now guarded, but create on the ordinary route is not. The client's role table (8.G) is the place to close it. Superseded (2026-12-28, 8.G): closed for a package's invoice (every change to it is refused in the general API, and it is hidden from people who may not see the money); still open for ordinary invoices.
- Price, payment status and the payment history are still sent to Practitioners (8.G hides them). Superseded (2026-12-27, 8.F): the server now leaves them out for a person who may not record payments.
- No screen edits or deletes a payment; the way to correct one is a refund.
- The user manual's screenshot 17.2 (the package list) shows the old columns and needs re-capturing.

**Deploy:** backend first, then `python manage.py migrate` (`patients.0048`, additive: one column on the clinic's package settings and a longer list of history actions, no data changed, together with the earlier undeployed migrations `accounts.0028` to `0030`, `clinics.0024` to `0027`, `clinic_services.0005` and `patients.0044` to `0047`), then the frontend. Nothing changes for a clinic until it picks a different payment rule: the default is **Any time**. Existing packages show their payment status from their invoice and a package whose sessions are all used reads Completed. An older cached frontend against the new backend should keep working (the new fields are additions); I did not open one.

### 8.F Patient package dashboard (Implemented locally 2026-12-27)

**What was wrong (Code-inspected):** the package list had one row per package with two detail buttons, **View sessions** (the appointments that use it) and **Edit History**, and nothing showed the services, the balances per service, the payment and the history together; the list gave no purchase date or expiry. A Practitioner was sent every package's price, invoice figures, payment status, amount owed and refunded, and the whole payment history, from the list, the detail and the payments window, and could change a package's price.

**The fix in one paragraph:** one **dashboard** window per package, opened from the package name or a **Dashboard** button, shows the seven things the client listed. For a clinician the **server** leaves the money out of the reply (one question decides: may this person record payments, the existing `invoices` edit permission, so the Owner can change it in Permissions), so a clinician's browser never receives a price, an invoice figure, a payment status, an amount owed or refunded, or a payment entry; they see the services, session balances, status, expiry, appointments and session history, with a short note in place of the Payment section. See [ADR-023](ARCHITECTURE.md).

| # | Client's point | Result | Evidence |
|---|---|---|---|
| 1 | Package name and purchase date | **Met.** The window header and the list row say "Purchased Dec 27, 2026" | tests; browser |
| 2 | Included services and session allocations | **Met.** **Services in this package** lists each service with its Allocated sessions | tests; browser |
| 3 | Completed and remaining sessions per service | **Met.** The same table: Completed, Booked and Remaining per service (a session of one service can never be used for another), and four tiles for the whole package; the list row reads "3 left of 6" per service | tests; browser |
| 4 | Package status and expiry date, where applicable | **Met.** A status badge and "Valid until Jan 26, 2027", "Expired …" or "No expiry date"; a hint explains a Pending or Expired package | tests; browser |
| 5 | Payment status and outstanding balance | **Met for people who may see money.** Status badge, Price, Paid and Still owed (Refunded or the invoice number as the fourth figure), with **Record payment** and **Payments and refunds** | tests; browser |
| 6 | Appointments associated with package usage | **Met.** The **Sessions** tab: sessions by clinical case, then each appointment with date and time, service, Booked / Completed / No-show used, practitioner and clinical case | tests; browser |
| 7 | Session deductions, reversals and adjustment history | **Met.** The **Edit History** tab: chips All, Sessions, Payments and Changes with counts; each deduction, reversal (with its reason), release, payment, refund, adjustment and edit in words, with who and a 12-hour time | tests; browser |
| R | Receptionists manage assignments and payments according to their permissions | **Met.** Front desk adds and edits packages, adds appointments, records payments from the list or the dashboard; a permission group that takes `invoices: edit` away also takes the money away | tests; browser |
| C | Clinicians view balances without unnecessary financial information | **Met.** See the paragraph above. A package the clinic's rule holds back still reads Pending with its reason (no amount); a clinician cannot read the payments window (403), cannot change the price (403; the same price sent back is ignored), and the "Clinic package" drop-down and the add window show no price | tests; browser |

**Owner decisions in force:** "Practitioner: view balances only, no prices" (2026-12-23); refunds and balance adjustments Owner only (8.E). I did not ask new questions for 8.F; the choices below are mine.

**For the Owner to confirm** (my choices, not yet confirmed):
1. **The money rule is the permission to record payments** (`invoices: edit`), not a fixed list of roles. By default the Owner, Branch Manager, Front Desk and Finance see the money; a Practitioner and a read-only user do not. A Branch Manager whose permission group lacks `invoices: edit` would lose it too.
2. **A clinician still sees a package the clinic's rule holds back as Pending, with the reason in words** ("must be fully paid…", "needs a first payment"), with no amount.
3. **Reading the payments window now needs `invoices: edit`.** Superseded (2026-12-27): in 8.E anyone who could open invoices could read it.
4. **A clinician cannot change a package's price**, but an older screen that sends the unchanged price with every edit still works. A clinician can still edit the notes, add a package from a clinic package and add appointments to a package, as before; 8.G may narrow that. Superseded (2026-12-28, 8.G): narrowed. A Practitioner can no longer edit the notes, add a package or add appointments to one.
5. **One window, not a new page**, and it replaces the two row buttons. A page would need a route in `App.tsx`, which holds your uncommitted work.
6. **The Notes placeholder changed** to "Anything the team should know about this package.", with a hint that everyone who can open the package reads its notes, so amounts and payment details stay out of them.
7. **Clinic package prices** are still sent to anyone signed in by the clinic-packages list (like Clinic Services prices); only the Add-package window leaves them out for a clinician. Option: remove the price from that list server-side too, which would change Manage → Clinic Packages for a Branch Manager without `invoices: edit`. Superseded (2026-12-28, 8.G): done, with the rule "Owner, Branch Manager, or allowed to record payments", so a Branch Manager keeps the price.
8. **On a narrow screen** the services and the appointments are cards.

**Tested (real results, 2026-12-27, scratch database and scratch servers only):**
- **Backend:** `apps.patients.test_package_dashboard` → **48 tests OK**; the whole `apps.patients` → **550 OK**; `apps.billing` → **95 OK**; `manage.py check` reports no issues; `makemigrations --check --dry-run` reports no changes (no migration).
- **Frontend:** `npm test` → **499 of 499** (35 in the new dashboard test file); `npx tsc -p tsconfig.app.json --noEmit` → exit 0; eslint on the 13 touched files → exit 0; `npm run build` → `✓ built in 10.09s`.
- **Deliberate breaks** (on scratch copies of the code, never the live files): backend 17, frontend 10. The frontend tests caught all 10. The backend tests caught 15 of 17 the first time; the two that got through (`refunded_amount` left out of the hidden fields, and refunds and adjustments not counted as money history) got through because my tests read their expectations from the very constants they checked. I wrote both lists out in the tests, added a test that every money-looking field of the reply is in the hidden list, and both breaks are now caught. The other 15 were not re-run against the added tests.
- **Browser** (headless Chrome, scratch stack on ports 8100 and 4600, synthetic data; front desk, Owner, Practitioner and a read-only user): **93 of 93 checks pass** on the final page: every step of the video script below, the Practitioner's pages and the same Practitioner calling the API directly, the Pending state with and without amounts, keyboard arrows between the tabs, and 1280, 1024 and 390 pixel screens with no sideways scroll inside the window. Looking at the screenshots found a price in the clinic-package drop-down for a clinician, sideways-scrolling tables at 390 pixels, uneven service lines in the list, a wrapping invoice number, and a count that read "Sessions4"; all were fixed and the final run passed.

**Evidence for the client (video script):**
1. Sign in as **front desk**. Open a client with a package (**Clients → the client → Private Package Sessions**). The row shows "Purchased …", "Valid until …", each service as "3 left of 6" with "2 completed · 1 booked", the price, the payment badge and the package status. The old View sessions and Edit History buttons are gone; there is a **Dashboard** button next to Edit.
2. Click the package name. The dashboard shows the status, the four tiles (Purchased 8, Completed 3, Booked 1, Remaining 4), **Services in this package** with Allocated, Completed, Booked and Remaining per service, and the **Payment** section: Partially paid, ₱8,000.00, ₱3,000.00 paid, ₱4,500.00 still owed.
3. Open the **Sessions** tab: the sessions by clinical case ("Right shoulder rehabilitation 3 sessions", "Left knee rehabilitation 1 session") and each appointment with its service, status, practitioner and case. Open **Edit History**: use the chips (All, Sessions, Payments, Changes) and point out a deduction, a reversal with its reason, a payment and an adjustment, each with who and a 12-hour time.
4. Press **Record payment** in the dashboard, enter ₱500 and save. Close the payments window: the dashboard now reads ₱3,500.00 paid, ₱4,000.00 still owed, with a new payment in the history and no reload.
5. Sign in as a **Practitioner** and open the same package. The list has no price column. The dashboard shows the same services, balances, appointments and session history, with a note instead of the Payment section, and no Payments chip. Open **Edit** (no price field) and save a note: it saves and the price is unchanged. Open **Add Private Package Session**: the clinic package shows its sessions and validity but no price.
6. As the Owner set the clinic's rule to **Only when fully paid** (Manage → Clinical → Clinic Packages → Session rules) and open an unpaid package as the Practitioner: it reads **Pending** with the reason and no amount. Set the rule back to **Any time**.

**Not tested:** Safari, Firefox and Edge; a real phone (only an emulated 390-pixel screen); production; the Branch Manager and Finance roles in a browser (backend tests cover them) and a permission group that changes who sees the money in a browser (backend tests cover it); an older cached frontend against the new backend; two backend workers.

**Findings recorded, not fixed here:**
- **SEC-42:** the general invoices and payments API (`/api/invoices/`, `/api/payments/`) checks only that the caller is signed in, so a Practitioner can still read a package's invoice and payments there, outside the package screens. Same family as SEC-41; it belongs with 8.G. Superseded (2026-12-28, 8.G): closed for package invoices (see section 8.G).
- A Practitioner can still add a package from a clinic package, edit its notes and quantities, and add appointments to it. Superseded (2026-12-28, 8.G): done; a Practitioner can no longer do any of these.
- The user manual's screenshots 17.2 and 17.6 show the old list and the old Edit History window and need re-capturing.
- An older cached frontend against the new backend shows a clinician's package list without prices (`₱NaN`) until it is reloaded; nothing is leaked. I did not open one.

**Deploy:** no migration. Backend first, then the frontend (together with the earlier undeployed migrations `accounts.0028` to `0030`, `clinics.0024` to `0027`, `clinic_services.0005` and `patients.0044` to `0048`). Nothing changes for a clinic whose people are all Owner, Branch Manager or Front Desk except the new dashboard. After deploying, sign in once as a Practitioner and check that a package shows no price anywhere.

### 8.G Permissions and audit history (Implemented locally 2026-12-28)

**What was wrong (Code-inspected):**
- A Practitioner could add a package, add or remove its appointments and edit it, like the Owner, Branch Manager and Front Desk. Anyone who could edit could change the package's name, status, price, notes **and its session numbers**, and no reason was asked when the sessions changed.
- A package's invoice and payments were open to anyone signed in on the general Invoices screens and API (SEC-42, SEC-41). A Practitioner could read them there, and payments could be recorded, edited or deleted, the status changed and the lines edited there, outside the package screens and with no line in the package's history. The Owner could also edit or delete a package payment there (8.E).
- The clinic packages list sent every signed-in user each package's price (8.F, item 7).

**The fix in one paragraph:** the client's role table is applied **on the server, field by field**, and the screens follow it. Front Desk can change a package's notes. A Branch Manager can also rename it and set its status (cancel, complete, reopen). Only the Owner can change its price and its session numbers, and the session numbers only through the new **Adjust sessions** window, which needs a reason and is written to the history. A Practitioner can no longer add, edit or assign a package; a Practitioner still sees balances, status, expiry, appointments and session history, with no money. A package's invoice and payments are shown only to people who may see the money, and every change to them is made from the package, so it lands in the package's history; the general Invoices screens show the invoice with a **Private package** tag and offer Print and Send Email only. The clinic packages list leaves the price out for people who are not an Owner, a Branch Manager or allowed to record payments.

**The client's table, as built:**

| # | Action | Administrator | Receptionist | Clinician | Result |
|---|---|---|---|---|---|
| 1 | Create or edit package templates | Yes | No | No | **Met (8.A).** Owner and Branch Manager; a Branch Manager needs Manage → Clinical at Edit (default View, see below) |
| 2 | Assign packages to patients | Yes | Yes | No | **Met.** Owner, Branch Manager, Front Desk. A Practitioner gets HTTP 403 and sees no Add button |
| 3 | View remaining sessions | Yes | Yes | Yes | **Met (unchanged).** Everyone who may open the client |
| 4 | Record payments | Yes | Yes | No | **Met.** Anyone with the Invoices permission at Edit (default Owner, Branch Manager, Front Desk, Finance), from the package screen only |
| 5 | View financial information | Yes | Yes | Restricted | **Met (8.F, 8.G).** A clinician gets no price, amount, payment or invoice, and the package's invoice is absent for them on the Invoices screens too (SEC-42 closed for package invoices) |
| 6 | Process refunds | Authorised only | No | No | **Met (8.E).** Owner only, with a reason |
| 7 | Adjust session balances | Authorised only | No | No | **Met (new).** Owner only: **Adjust sessions**, with a required reason, never below the sessions used or booked |

**"All package assignments, deductions, reversals, cancellations and financial adjustments should be recorded with the responsible user and timestamp":** **Met.** Every event writes one entry to the package's **Edit History**, with the person and the time (12-hour): Appointment Assigned and Unassigned; Session Used (named: the person who completed the appointment, or whose clinical note completed it); Session Restored (who undid the completion); Session Released (who cancelled the appointment); Status Changed (the package cancelled, completed or reopened); Package Updated (name, price, notes); Payment Recorded; Refund Issued and Balance Adjusted (each with its reason); and the new Sessions Adjusted (what changed and the reason). Nothing can edit or delete an entry through the API, and a package cannot be deleted. The audit view is each package's Edit History tab; a clinic-wide audit report is Phase 2.

**The client's 14 testing requirements.** `test_package_acceptance.py` runs each one through the real API with real roles on the client's own example (one initial assessment, six treatments, one reassessment, ₱8,000, two clinical cases), and its last test fails if any of the fourteen loses the tests behind it.

| # | Requirement | Result | Evidence |
|---|---|---|---|
| 1 | Administrators create and manage packages through the proposed navigation | **Met (8.A)** | Manage → Clinical → Clinic Packages; `CreateTemplateTests`, `EditTemplateTests`, `TemplatePermissionTests`, `ClinicPackageRoleTests`; browser |
| 2 | Packages are hidden from online booking | **Met** | `HiddenFromOnlineBookingTests`, `PackagesStayInternalTests` |
| 3 | Patients book initial and subsequent appointments normally | **Met** | the same classes; the public page still lists and books services |
| 4 | Existing patients' online bookings connect to their profile, without duplicates | **Met for a returning client who identifies themselves** (8.C). By the Owner's decision of 2026-12-26 the matching rule is unchanged, so a client who types a different email in the full form gets a new profile and staff see a "possible duplicate" notice | `ExistingClientLinkingTests`, `ChoosingBetweenSimilarProfilesTests`, `PartialMatchTests` |
| 5 | Packages are assigned to patient profiles and available across clinical cases | **Met (8.B)** | `PackageBelongsToThePatientTests`, `SessionsCarryOverBetweenCasesTests` |
| 6 | Closing a case does not remove the remaining sessions | **Met (8.B)** | `ClosingACaseLeavesThePackageTests` |
| 7 | Booking or cancelling does not deduct | **Met (8.D)** | `SessionIsUsedWhenCompletedTests` |
| 8 | Completing an eligible appointment deducts exactly one | **Met (8.D)** | `SessionIsUsedWhenCompletedTests` |
| 9 | An initial assessment does not consume a treatment session unless included and selected | **Met (8.D)** | `InitialAssessmentSafeguardTests`, `OnlyIncludedServicesTests` |
| 10 | Duplicate deductions and negative balances are prevented | **Met (8.D, 8.G)** | `NoDuplicateDeductionsTests`, `OwnerAdjustsTheSessionsTests` (a number never goes below used or booked) |
| 11 | An incorrect deduction is reversible with an audit record | **Met (8.D, 8.G)** | `ReversingACompletionTests`, `AuditHistoryTests`, `EachKindOfEventIsRecordedTests` |
| 12 | Payments and outstanding balances are accurate | **Met (8.E)** | `OutstandingAndHistoryTests`, `StatusesAreSeparateTests`, `RecordPaymentTests`, `ClientSectionETests` |
| 13 | Existing purchases are unaffected by template changes | **Met (8.A)** | `EditTemplateTests`, `AddPackageFromTemplateTests` |
| 14 | Receptionists and clinicians see what their permissions allow | **Met** | `EveryRoleAndEveryActionTests` (every role against every action), `ReceptionistTests`, `ClinicianViewTests`, `WhoReadsAPackageInvoiceTests` |

**Documentation and training:** the user manual's chapter 17 now says who may add, edit, rename, re-price, adjust, pay and refund, gives the Adjust sessions steps and says a package's invoice is changed only from the package (text only; its screenshots still show the older windows). The video guide is a **script** ([features/private-package-video-guide.md](features/private-package-video-guide.md)): package creation and pricing, adding services and quantities, editing and deactivating, assigning, linking appointments, automatic deductions and balances, payment tracking, the six-physiotherapy-session carry-over example, who sees what, Adjust sessions, and what the patient sees. **The video itself is not recorded.**

**Owner decisions in force:** the Owner's answers of 2026-12-28 for this part: (1) **Managers; front desk notes only**: Front Desk changes notes only, a Branch Manager also the name and status, **only the Owner the price and the session numbers**; refunds and "Lower what is owed" stay Owner only. (2) **Package invoices only**: a package's invoice and payments are visible only to people who may record payments and are changed only from the package screens; ordinary invoices are not touched, so **SEC-41 stays open for ordinary invoices** and SEC-42 is closed for package invoices. Earlier decisions still in force: no patient sign-in for online booking; packages stay in the patient's sidebar and out of online booking; a session is used when the appointment is Completed; "Practitioner: view balances only, no prices".

**For the Owner to confirm** (my choices, not yet confirmed):
1. **A Practitioner can no longer add a package, add or remove an appointment on a package, or edit its notes.** The client's table says a clinician only views balances. A completed visit still uses its session when a clinician saves the clinical note: that is the system's own step, not a package edit.
2. **A clinic package's price and regular total are hidden** from a person who is neither Owner nor Branch Manager and cannot record payments. Superseded (2026-12-28): in 8.F item 7 they were sent to everyone signed in.
3. **The audit view is each package's Edit History tab.** There is no new clinic-wide audit screen (advanced reporting is Phase 2).
4. **Adjust sessions changes the number of sessions only.** Not the price, the invoice or the appointments; the Owner uses "Lower what is owed" for money, which has its own reason. The number cannot go below the sessions completed or booked, and a service with sessions in use cannot be removed.
5. **A payment on a package's invoice cannot be edited or deleted, even by the Owner.** A wrong payment is corrected with a refund (Owner only), so the money trail stays whole. A refund row can never be edited or deleted by anyone. Superseded (2026-12-28): in 8.E the Owner could edit or delete a package payment through the general Payments API.
6. **A Branch Manager's default Manage → Clinical permission is "view"** (the 8.A known limit), so a Branch Manager keeps Clinic Packages only after the Owner gives Edit in Permissions.
7. **An older screen that sends every field back keeps working:** a value equal to the saved one is ignored, and a real change to a field the person may not change is refused.
8. **The reason of an adjustment is readable by clinicians** (it is a session entry, not a money entry), so the window asks to keep amounts out of it.
9. **Reports that add up all payments** (the Reports module, not the Invoices screens) still include package payments in their totals; no package is named there.

**Tested (real results, 2026-12-28, scratch databases and scratch servers only):**
- **Backend** (from `backend/`, one app per command, `--keepdb`): `apps.patients` (the whole app) **Ran 671 tests in 415.261s, OK**; `apps.billing` **Ran 95 tests in 109.988s, OK**; `manage.py check` found no issues (0 silenced); `makemigrations --check --dry-run` found no changes; `sqlmigrate patients 0049` prints no SQL. 116 of those tests are new: adjust sessions 34, package invoice guard 18, permissions 23, audit 23, the client's 14 checks 15 and 3 on the order of a package's services.
- **Frontend** (from `frontend/`): `tsc` exit 0; `npm test` **547 of 547 passed** (48 of them in the new `package-permissions.test.mjs`); `npm run build` built in 10.50s; eslint on the 16 touched source files shows 7 problems, all in code that was there before 8.G.
- **Deliberate breaks, on scratch copies:** the first run caught **59 of 61** (33 backend, 25 frontend, 3 where the server and the screen disagree). The two misses (no reason needed, any length of reason accepted) were hidden by a second check in the input serializer; four tests now call the service directly and both are caught, so **61 of 61**. A further 8 breaks to the Invoices screens' source guards: **8 of 8 caught**.
- **Browser** (headless Chrome, scratch stack, synthetic data; Front Desk, Owner, Branch Manager, Practitioner and a read-only user): **102 of 102 checks passed** on the final source. Reading the screenshots of an earlier run (101 of 101) showed that the package invoice's window still had an **Edit Invoice** button; it was removed, tests were added, and the whole run was repeated.
- **Not tested:** Safari, Firefox and Edge; a real phone; production; the Finance role and a permission group that changes who sees the money (backend tests cover both, not a browser); an older cached frontend in a browser; two backend workers. **No video was recorded**: the script below and the [video guide script](features/private-package-video-guide.md) are ready for it.

**Evidence for the client (video script):**
1. Sign in as **front desk**. Open **Clients → a client → Private Package Sessions**. Click **Edit** on a package: only **Notes** can be changed; the name, status, price and services are read-only with a short sentence saying who can change them. Save a note: it saves.
2. Open **Clients → the same client → Invoices**. The package's invoice has a **Private package** tag, can be printed and e-mailed, and has no Edit, Delete, Add Payment or Mark as Paid. Open it: the window has no Edit Invoice either, and says to record payments from the client's Private Package Sessions page. Go there, click **Record payment**, enter ₱100 and save: the receipt is recorded by the front desk user.
3. Sign in as a **Practitioner** and open the same client. The package is read-only: no Add Private Package Session, no Edit, no prices or payments, a note that prices and payments are not shown, and the session balances and history without any money lines. The client's **Invoices** page lists only the ordinary invoices.
4. Sign in as a **Branch Manager**: **Edit** lets you rename the package and set its status to Cancelled and back; the price stays read-only.
5. Sign in as the **Owner**: **Edit** lets you change the price; click **Adjust sessions** on the package, raise **Neuro Treatment** from 6 to 8, try typing 2 (the window refuses a number below the sessions used) and leave the reason empty (it is refused), then type a reason and save. Open **Edit History**: the **Sessions Adjusted** entry shows what changed, the reason, who and the time.
6. Still as the Owner, open a package's invoice from **Invoices** and try to edit it: there is no Edit Invoice button. In the Diary, open an appointment of a client who has a package as a Practitioner: the card says only front desk, a Branch Manager or the Owner can add it to the package.

**Not tested:** Safari, Firefox and Edge; a real phone (only an emulated 390-pixel screen); production; the Finance role and a permission group that changes who sees the money in a browser (backend tests cover both); an older cached frontend against the new backend in a browser (backend tests cover the older screen's payload); two backend workers; the whole-project `npm run lint` (it has older errors outside these files). **No video was recorded.**

**Findings recorded, not fixed here:**
- **SEC-41 (still open for ordinary invoices):** the general invoices and payments API checks only that the caller is signed in. It needs its own billing-permissions release (the Invoices permission at View to read, at Edit to change). SEC-42 and SEC-41 are closed for **package** invoices only.
- Reports that add up all payments still include package payments in their totals.
- The user manual's screenshots of the Edit package window and the Invoices screens show the older windows and need re-capturing.
- The scratch seed's practitioner has no discipline, so the Diary's appointment window shows "No services available…" for them; unrelated to packages.

**Deploy:** backend first, then run `python manage.py migrate` (`patients.0049`, a state-only migration with no SQL, together with the earlier undeployed migrations `accounts.0028` to `0030`, `clinics.0024` to `0027`, `clinic_services.0005` and `patients.0044` to `0048`), then the frontend. After deploying, sign in once as a Practitioner and check that a package shows no price and no Add or Edit buttons, and as the Owner try **Adjust sessions** on a test package. A clinic that let Practitioners add packages must now use Front Desk, a Branch Manager or the Owner; nothing already saved changes (no data migration). Any script that edited a package's invoice or payments through `/api/invoices/` or `/api/payments/` will now get HTTP 403.

### Item 8: answers to the client's questions, and what each part left open

**Answers to the client's questions** (the first part's answers are updated):
1. Where is it? In the patient profile's left menu. **New:** the clinic's standard packages are under Manage → Clinical → Clinic Packages (8.A).
2. Is "Add Private Package Session" implemented? Yes, and it now starts from a clinic package.
3. Can it move under Manage? Packages stay on the patient profile; the clinic package **templates** are now under Manage (8.A).
4. Several services in one package? Yes, each with its own quantity.
5. Linked to billing? Yes (a package invoice and ₱0 covered appointments; **since 8.E, 2026-12-27, payments, refunds and the payment status are on the package too**). Linked to appointment **completion**? **Yes (8.D, 2026-12-26):** a session is held when staff add an appointment to a package and used when the appointment is Completed. Superseded (2026-12-26): "Not yet: a session is used when staff assign an appointment. This will change to 'used when Completed' (8.D)."
6. Assigned to the patient profile rather than a case? Yes, and unused sessions carry across cases.

**Already met (8.B):** Superseded (2026-12-26): verified and recorded in section 8.B above, where five of the six points are proven by tests and the sixth is built. Still true and outside 8.B: explicit selection, so an initial assessment never uses a session unasked, and one usage per appointment.
**To build:**
- **8.D:** Superseded (2026-12-26): built; see section 8.D above. Manual adjustments with a reason, for the Owner only, stay with 8.G. Superseded (2026-12-28): built in 8.G.
- **8.E:** Superseded (2026-12-27): built; see section 8.E above.
- **8.F:** Superseded (2026-12-27): built; see section 8.F above.
- **8.G:** Superseded (2026-12-28): built; see section 8.G above. The earlier text was: the rest of the client's role table (manual session adjustments and refunds Owner only; narrowing what a Practitioner may add or edit), the general invoices and payments API (SEC-41, SEC-42) and an audit view. The part of the role table that stops Staff and Practitioners making custom packages was done in 8.A, and "Practitioner: balances only, no prices" was done in 8.F.
**Online booking (8.C):** Superseded (2026-12-26): the earlier text "no patient sign-in; matching needs name, date of birth and phone ... Recorded for the owner; no change planned" is replaced by the 8.C section above. The Owner kept the matching rule and the no-sign-in decision, and 8.C added the returning-client linking, the archived-client refusal, the notice and the trimmed reply.

**Stale notes found:** `features/private-package-sessions.md` said "not yet deployed anywhere" and named roles `ADMIN` and `ADMIN_ASSISTANT` (the code uses `OWNER` and `BRANCH_MANAGER`); **both are now marked Superseded there (2026-12-26)**. Whether the feature was ever deployed to production still needs an Owner check. The `FEATURES.md` index row for Private Package Sessions still says "migrations not yet applied to the dev database", which I could not verify and left flagged.

## 9. Multiple Branch Managers and cross-branch assignments

**Status:** Implemented locally 2026-12-26 (not committed or deployed), **except** that invoices, payments, patient cases, reports and the Dashboard are not yet limited to a manager's clinics (R-31, open; see "What is not met"). **Entry:** [CHANGELOG](CHANGELOG.md). **Decision:** ADR-019 in [ARCHITECTURE.md](ARCHITECTURE.md). Waiting for the Owner's confirmation before item 10.

**Client report (Missing Agreed Functionality, High):** the Owner can assign only one Branch Manager to a branch. As agreed earlier, a branch should be able to have several, and one Branch Manager should be assignable to several branches. A branch manager, a city manager, a regional manager and a national manager are then all the same Branch Manager role, and what each can reach is set only by the branches assigned to them.

**Current workflow (before the fix, Code-inspected; the replaced tests asserted it):**
- A Branch Manager's clinics are the `UserBranchAccess` rows with `is_managed=True`. A manager could already hold any number of clinics.
- A clinic could have only one manager. Three things enforced it: a database index (`one_branch_manager_per_clinic`, migration `accounts.0027`), one shared check (`validate_branches_free_for_manager`) on user save and on `PUT /users/{id}/roles/` that answered HTTP 400 and named the first manager, and the screens: the staff form greyed out such a clinic ("Managed by Ana") and the Permissions → Branch access menu did not let the Owner add it ("One Branch Manager per clinic").
- Only the Owner changes which clinics a manager holds.

**Root cause:** not a defect. It was the rule the Owner chose on 2026-10-22 (ADR-005), which the client says was never what was agreed. The code did what that rule said.

**Fix** (details in ADR-019 and the CHANGELOG entry):
- **Backend:** the index is dropped (migration `accounts.0030`, no rows change) and the shared check is removed. A new check, `validate_manager_clinics`, keeps what the old rule had been quietly protecting: every assigned clinic must exist and belong to the Owner's own clinic group. Without it the Owner could have assigned another customer's clinic. It also runs on a request that sends only `branch_ids`.
- **Frontend:** the staff form and the Permissions panel never lock a clinic for having a manager; they show "Also managed by Ana and Ben" instead. The staff form gained **Select all branches** and **Clear** (Owner only) for a national manager. Saves in the Permissions panel are immediate, as before.
- **Nothing else changed:** one role; only the Owner assigns; a Branch Manager still cannot edit another Branch Manager (a co-manager of the same clinic included); removing a role or archiving a manager ends only that person's management.

**The client's six points:**

| # | Point | Result | Evidence |
|---|---|---|---|
| 1 | Several Branch Managers on one branch | **Met** | 15 new backend tests; browser: a clinic with two managers is selectable and saves |
| 2 | One Branch Manager on several branches | **Met** (it already worked in the API; the screens now make it easy, with Select all branches) | tests; browser: a national manager saved with all four clinics |
| 3 | The Owner manages each manager's branches | **Met** (staff form, and Permissions → Branch access with immediate saves) | browser 16 of 16 and 10 of 10 |
| 4 | Managers reach and oversee all assigned branches | **Met.** For clients, the Diary and appointments, the staff list, the clinic list, notifications and live updates the manager reaches exactly the assigned branches. For invoices, payments, patient cases, reports and the Dashboard the manager reaches the assigned branches **and the others** (point 5) | 20 new backend tests; browser: three managers with three different scopes, 51 of 51 |
| 5 | Access limited to the branches the Owner assigned | **Met for** clients, the Diary and appointments, the staff list, the clinic list, notifications and live updates. **Not met for** invoices, payments, patient cases, reports and the Dashboard (below). Typing an unassigned client's address returns the manager to the client list | tests; browser |
| 6 | The Owner adds, changes and removes assignments | **Met.** A change shows on the manager's next page load; both screens require at least one clinic, so removing the last one is done by changing the manager's role | tests; browser: East removed from the national manager and added back |

**What is not met (open, found before this item and re-checked in the code on 2026-12-26):** `InvoiceViewSet`, `PatientCaseViewSet`, the report views and `dashboard_metrics` all use the whole clinic group (`get_all_branches()`). A manager of Branch A therefore still receives Branch B's invoices, payments, cases, reports and Dashboard totals. This is SEC-28, tracked as R-31 in the [roadmap](PROJECT_STATUS_AND_ROADMAP.md). It needs the Owner's decisions listed there (what a branch-limited user sees on the Dashboard totals and in reports) and is a separate piece of work. Until it is done, do not promise the client that a manager "sees only these branches" for money or reports. The public manual's chapter 9 already says Branch Managers "can never view or modify unassigned branches" and can "view branch-specific performance metrics and financial reports"; the first is not yet true for those screens.

**Owner decisions needed (my choices, not yet confirmed):**
1. A Branch Manager must keep at least one clinic in the screens (the API accepts none and then the person reaches nothing). Keep it?
2. A co-manager of the same clinic cannot edit the other's account or change their clinics (the existing rule that a Branch Manager cannot edit a Branch Manager). Keep it?
3. A branch created later is **not** added to a manager who holds every branch; the Owner adds it. Should "national" managers get new branches automatically?
4. R-31: when should the money, cases, reports and Dashboard be limited to the assigned clinics, and what should the Dashboard totals show for a manager of two of four clinics?

**Files:** see the CHANGELOG entry. Backend: `accounts/models.py`, `migrations/0030_allow_several_branch_managers_per_clinic.py`, `utils/rbac.py`, `serializers.py`, `views.py` (comments), tests `test_branch_manager_rules.py` and the new `test_multiple_branch_managers_scope.py`. Frontend: the new `branchManagers.helpers.ts`, `CreateStaffAccountModal.tsx`, `Staff.tsx`, `BranchAccessPanel.tsx` and the new `tests/branch-managers.test.mjs`.

**Tests (all run 2026-12-26):** `apps.accounts.test_branch_manager_rules` 38 OK; `apps.accounts.test_multiple_branch_managers_scope` 20 OK; `apps.accounts` 346 OK; every other backend app that has tests, one command each, OK (1,680 tests in all over 15 apps); frontend `npm test` 303 of 303 (alone), `npm run build` OK; browser (scratch stack, synthetic data) 77 of 77. Two deliberate breakages were caught (8 of 15 and 2 of 5 targeted tests failed). Details and the one flaky unrelated frontend test are in the CHANGELOG.

**Evidence for the client (the screen recording to make):** (1) Setup → Users → Staff, edit a Branch Manager, tick two branches, point at the grey "Also managed by …" note on a branch that has another manager, save, reopen and show the ticks. (2) Edit a second manager and tick one of the same branches. (3) Setup → Users → Permissions → Branch Manager group → Branch access: add and remove a branch (each saves at once). (4) Sign in as each manager in turn and show that the client list and the staff list match their branches.

**Deploy:** backend first, then `python manage.py migrate` (`accounts.0028`, `0029` and `0030` run in order), then the frontend. Reverse: `migrate accounts 0029` re-adds the index and stops if a clinic has two managers. A database that has not yet run `0026` and holds a clinic with two managers still stops at `0026` (not edited, because it may have run in production).

---

## 10. Clinical note and letter template duplication

**Status:** Implemented locally 2026-12-26 (not committed or deployed). **Source:** "Malasakit Medical Systems Feedback 10 & 11.pdf", a separate PDF from the 2026-12-23 list; item 11 on its third page is section 11 below. **Entry:** [CHANGELOG](CHANGELOG.md). **Decision:** ADR-020 in [ARCHITECTURE.md](ARCHITECTURE.md). **Behavior:** [FEATURES.md](FEATURES.md) ("Duplicate a clinical note template or a letter template"). The Owner has not yet confirmed this item or answered its six choices below; item 11 was started at the Owner's request without waiting for them. Superseded (2026-12-27): "item 11 on its third page is not started" and "Waiting for the Owner's confirmation before item 11", out of date once item 11 was built.

**Client report (Missing Agreed Functionality, Medium):** there is no option to duplicate a clinical note template or a letter template, although it was agreed. Wanted: a Duplicate option for both; the copy is a separate template in the same discipline unless the user changes it; everything is copied (sections, fields, formatting, configuration); copies are named "Copy 1", "Copy 2", "Copy 3"; the user can rename, edit and change the discipline of a copy; the original stays unchanged. The look follows Malasakit's own design, not Nookal's. The reference video was not available to me, so the behavior follows the written description.

**Current workflow (before the fix, Code-inspected):**
- Note templates had no Duplicate anywhere. `LetterTemplateList.tsx` draws a Duplicate button when it is given an `onDuplicate` handler, but the Manage page never gave it one, so nobody saw it. Neither kind had a copy endpoint.
- Saving a template under a name the clinic already uses went wrong in two ways: a **letter** template answered HTTP 500 (an unhandled `IntegrityError`, documented since 2026-12-07), and a **note** template answered 400 "The fields clinic, name, version must make a unique set", with no field named. Both hooks read only `detail` from the answer, so the screen said only "Failed to …".

**Root cause:** a missing feature, not a defect. The stored fields all exist; nothing used them to make a copy.

**Fix** (details in ADR-020 and the CHANGELOG entry):
- **Backend:** one shared module, `apps/common/template_copy.py`, for the numbering, the retry, who may duplicate and the name check; `duplicate(user)` on `ClinicalTemplate` and `LetterTemplate`; `POST …/templates/{id}/duplicate/` on both viewsets; `validate_name` on both serializers (this turns the letter 500 into a readable 400). No migration.
- **Frontend:** a **Duplicate** item in the "⋮" menu of every note template card (ordinary, built-in and archived); the letter table's existing Duplicate button now shows (wired in `ClinicalMenu2.tsx`, with a Copy icon); the new copy is marked for four seconds and scrolled into view; both hooks show the server's reason for any refusal.
- **Nothing else changed:** who may create, edit, archive, delete or version a template; built-in templates stay read-only; notes and letters already written keep pointing at the original template.

**The client's six points:**

| # | Point | Result | Evidence |
|---|---|---|---|
| 1 | A Duplicate option for note templates and letter templates | **Met** | the menu item on every note card and the button on every letter row; browser 62 of 62 |
| 2 | A separate template in the same discipline, unless the user changes it | **Met** | tests; browser: Copy 1, 2 and 3 in the same discipline group |
| 3 | Everything copied: sections, fields, formatting, configuration | **Met** | tests compare every content field and check the copy is deep (a shared dict or list fails); browser: a letter copy equal to its original in every content field |
| 4 | Names "Copy 1", "Copy 2", "Copy 3" | **Met** | tests: lowest unused number, a copy of a copy, archived and deleted names, capitals, per clinic, two copies at once |
| 5 | Rename, edit and change the discipline of a copy independently | **Met** | tests in both directions; browser: rename + new discipline + a section title and a field label edited in the real builder; a name already in use shows a readable message |
| 6 | The original stays unchanged | **Met** | tests compare every column, `updated_at` too; browser: the original compared column by column before and after |

**Owner decisions needed (my choices, not yet confirmed):**
1. A built-in Malasakit note template can be duplicated, which gives the clinic its own editable copy (the only way to change a default). Keep it?
2. An archived or inactive template can be duplicated, and the copy is active. Keep it?
3. Only people with edit access to Manage → Clinical may duplicate (Owner and Practitioner by default; Branch Manager and Front Desk get a refusal). Should a Branch Manager be able to?
4. Numbering is the lowest unused number, and a copy of a copy continues the series ("X Copy 3", never "X Copy 2 Copy 1"). Keep it?
5. No editor opens after Duplicate; the copy is saved, marked and scrolled into view, and the person uses Edit. Would you rather the editor open at once for renaming?
6. Copies list newest first inside their discipline group, so "Copy 3" shows above "Copy 1". Would you rather sort by name?

**Not changed, found along the way:**
- Create and update on both template APIs still do not check `manage_clinical` on the server (SEC-29 / R-32, open). Only Duplicate checks it.
- The letter editor saves header and footer HTML empty, so saving a copy in the editor clears them if they were set some other way (pre-existing; templates made in the screens never have them).
- The public manual (chapter 26) does not describe Duplicate; a new section needs a new screenshot.
- The document-level "Replicate" of a written letter answers 500 (pre-existing; a different action).

**Files:** see the CHANGELOG entry. Backend: `apps/common/template_copy.py` (new), `clinical_templates/models.py`, `views.py`, `serializers.py`, `letters/models.py`, `views.py`, `serializers.py`, and the new `test_template_duplicate.py` in both apps. Frontend: `templateDuplicate.helpers.ts` (new), `clinical-templates.api.ts`, `letterTemplates.api.ts`, `useTemplates.ts`, `useLetterTemplates.ts`, `TemplateList.tsx`, `LetterTemplateList.tsx`, `ClinicalMenu2.tsx` and the new `tests/template-duplicate.test.mjs`.

**Tests (all run 2026-12-26):** `apps.clinical_templates.test_template_duplicate` 34 OK; `apps.letters.test_template_duplicate` 32 OK; `apps.clinical_templates` 129 OK; `apps.letters` 86 OK with 1 expected failure (the pre-existing document Replicate bug); `apps.common` 35 OK; `manage.py check` and `makemigrations --check --dry-run` clean; frontend `npm test` 318 of 318 (the new file alone), `npm run build` OK; browser (scratch stack, synthetic data) 62 of 62. 22 deliberate breakages on a scratch copy were all caught. **Not run:** the other backend apps (nothing outside these two imports the new module), the whole-project `npm run lint` (the eight touched files add no new error; 8 older `no-explicit-any` errors remain in them), any run against the development database. Details are in the CHANGELOG.

**Evidence for the client (the screen recording to make):** (1) Manage → Clinical → Note Templates: open the "⋮" menu of a template such as "MD Initial Consultation", click Duplicate three times, and show Copy 1, Copy 2 and Copy 3 in the same discipline. (2) Edit "… Copy 1": rename it to "MD Follow-Up Consultation", change one section, save; then open the original and show it unchanged. (3) Edit another copy, change its discipline, save, and show it under the new discipline. (4) Letter Templates: Duplicate "Medical Referral Letter" and show Copy 1; edit it and show the original unchanged.

**Deploy:** backend first, then the frontend; no migration. A new frontend against an old backend answers 404 on Duplicate. **Rollback:** redeploy the previous code; copies already made stay as ordinary templates.

---

## 11. Conditional text field for "Other" options

**Status:** Implemented locally 2026-12-27 (not committed or deployed). Work started 2026-12-26. **Source:** "Malasakit Medical Systems Feedback 10 & 11.pdf", third page; the last item in that PDF. **Entry:** [CHANGELOG](CHANGELOG.md). **Decision:** ADR-022 in [ARCHITECTURE.md](ARCHITECTURE.md). **Behavior:** [FEATURES.md](FEATURES.md) ("Other (please specify) for Multiple Choice, Check Boxes and Dropdown fields"). Waiting for the Owner's confirmation.

**Client report (Feature Enhancement, Medium):** the form builder cannot attach a free-text box to an "Other" option of a Multiple Choice, Check Boxes or Dropdown field, so users create a separate text field. Wanted: (1) the author can enable "Other (please specify)" on these field types; (2) a text box appears when Other is selected; (3) it is hidden when Other is not selected; (4) the typed text is saved with the selected response; (5) the response is included in saved notes and exported documents. Example: Clinical Observations with Alert and oriented, Fatigued, Requires mobility assistance and "Other: [text box appears when selected]". It "should also apply to other customisable templates where these field types are available".

**Current workflow (before the fix, Code-inspected):**
- The builder (`TemplateBuilder.tsx`) let an author add options to a Multiple Choice, Check Boxes or Dropdown field and nothing more. The note form (`DynamicFormRenderer.tsx` with `RadioGroup`, `CheckboxGroup` and `SelectInput`) drew only those options.
- A note saved a choice answer as the saved value of each chosen option (a string, or a list for Check Boxes). The printout (`print_note`) showed that saved value, the code made from the label (for example `requires_mobility_assistance`), not the label.
- The clinical note template is the only customisable template with these three field types (searched: letters, consent forms and the booking portal have none). The outcome-measure builder has its own scored Single Choice and Multiple Choice questions.

**Root cause:** a missing feature. A choice answer had room only for the template's own options, and nothing could store a typed answer beside it. Nothing was broken.

**Fix** (details in ADR-022 and the CHANGELOG entry):
- **Template:** a choice field may carry `allowOther: true`; the builder shows a tick box under the option list. It is never saved as `false`, and changing the field to a non-choice type drops it.
- **Notes:** an extra last choice, "Other (please specify)", with a text box that opens when it is picked and closes when it is not. The pick and its text are one stored entry, `__other__:<text>`, inside the field's own answer, so the text travels with the pick through autosave, copy-forward, history, print and email.
- **Printing:** `print_note` and `print_note_html` now print option labels and "Other: <text>". They printed saved codes.
- **No migration.** The server stores templates and notes as sent.
- **Nothing else changed:** who can edit templates or notes; how a note is saved, versioned or finalized; letters; outcome measures.

**The client's five points:**

| # | Point | Result | Evidence |
|---|---|---|---|
| 1 | The author can enable "Other (please specify)" on these field types | **Met** | a tick box on exactly Multiple Choice, Check Boxes and Dropdown; browser: builder 32 of 32 |
| 2 | A text box appears automatically when Other is selected | **Met** | tests render it for all three types; browser: it opens with the cursor in it and typing lands without a click |
| 3 | The box is hidden when Other is not selected | **Met** | tests and browser: closed until picked, closes on another choice or an untick, re-picking opens it empty |
| 4 | The typed text is saved together with the selected response | **Met** | one entry `__other__:<text>`; browser: the saved content holds exactly that, and a reopened note shows the text |
| 5 | The response is in saved notes and exported documents | **Met for the exports that exist** | the saved note, the history, the print preview, `print_note` (JSON) and `print_note_html`, the email window and copy-forward all show "Other: <text>" (tests and browser); no other export of note answers exists in the code (searched) |
| — | "Also apply to other customisable templates where these field types are available" | **Met by search** | the clinical note builder is the only such template; the outcome-measure builder (scored choices) is a separate decision, see choice 1 |

**Owner decisions needed (my choices, not yet confirmed):**
1. The outcome-measure builder is not changed: its choices are scored and an "Other" has no score. Do you want it there too? If so, how should an Other score (zero, or left out of the score)?
2. The label is fixed, "Other (please specify)", always last, one per field, and an author cannot rename it. Keep it, or let an author word it ("Others, please state")?
3. The text is optional: picking Other and typing nothing is allowed and prints "Other". Only the older note page refuses it on a required field. Should every screen insist on text for a required field?
4. A printed note now shows option **labels** instead of saved codes, on every note that has a choice field (not only those that use Other). Keep it? It reads as the client expects, but older printouts change.
5. The text is dropped when Other is deselected, and picking it again opens an empty box. Keep it, or remember the text until the note is saved?
6. A saved Other answer is still shown if the template later turns the option off, so nothing a clinician wrote is hidden. Keep it?
7. Changing a field's type to one without choices drops the setting, and changing it back does not bring it back. Keep it?

**Not changed, found along the way:**
- The older note page's `required` check never fails for an empty Check Boxes list (pre-existing).
- Renaming or removing an option leaves older saved answers pointing at the old code; they print as saved (pre-existing).
- The View note window, the appointment's old Clinical Notes tab and the patient's notes page are updated but no menu reaches them today, so they are covered by tests only (the Create, Edit and Preview-previous-note windows use the shared renderer, unchanged).
- The public manual (chapter 26) has one new sentence and no new screenshot.

**Files:** see the CHANGELOG entry. Backend: `clinical_templates/choice_answers.py` (new), `views.py`, `testdata/choice_answer_cases.json` (new), `test_other_option.py` (new). Frontend: `otherOption.helpers.ts` (new), `OtherTextInput.tsx` (new), `RadioGroup.tsx`, `CheckboxGroup.tsx`, `SelectInput.tsx`, `DynamicFormRenderer.tsx`, `TemplateBuilder.tsx`, `ViewClinicalNoteModal.tsx`, `ClinicalNotesTab.tsx`, `NoteEditor.tsx`, `types/clinicalTemplate.ts`, `Chapter26.tsx` (one sentence) and the new `tests/other-option.test.mjs`.

**Tests (run 2026-12-26 and 2026-12-27):** `apps.clinical_templates.test_other_option` 20 OK; `apps.clinical_templates` 149 OK; `apps.common` 35 OK; `manage.py check` and `makemigrations --check --dry-run` clean; frontend `npm test` 463 of 463 (80 new), `npm run build` OK; browser (scratch stack, synthetic data) 113 of 113 in one clean run. Deliberate breakages on a scratch copy: frontend 32 of 32 caught (3 of them only by tests that read the source), backend 10 of 10 caught. **Not run:** the other backend apps (only `clinical_templates` imports the new module), the whole-project `npm run lint` (the 11 touched source files carry 16 older problems, the same as before this item), any run against the development database. Details are in the CHANGELOG.

**Evidence for the client (the screen recording to make):** (1) Manage → Clinical → Note Templates: edit a template, add a Check Boxes field "Clinical Observations" with Alert and oriented, Fatigued and Requires mobility assistance, tick "Include an "Other (please specify)" option", save. (2) Open a note from that template, tick Fatigued, then tick Other: a box opens; type "Sleeps poorly". Untick Other and show the box close; tick it again and show the box open empty. (3) Type the text again, save, reload and reopen the note: the text is there. (4) Print the note and show "Fatigued, Other: Sleeps poorly".

**Deploy:** backend first, then the frontend; no migration. **Rollback:** redeploy the previous code; notes that already hold an Other answer keep their `__other__:<text>` entry, and older screens would show it raw.

---

## 12. Clinical note and letter editing permissions

**Status:** Implemented locally 2026-12-29 (not committed or deployed). Waiting for the Owner's confirmation; item 13 is not started. **Source:** "Malasakit 12-13 Concerns.pdf", first item. **Entry:** [CHANGELOG](CHANGELOG.md). **Decision:** ADR-026 in [ARCHITECTURE.md](ARCHITECTURE.md). **Behavior:** [FEATURES.md](FEATURES.md) ("Editing clinical notes and letters") and [features/note-and-letter-editing-rules.md](features/note-and-letter-editing-rules.md). Superseded (2026-12-29): the earlier text of this section ("Proposed 2026-12-29 … the code is being written", with its "Decisions I made" and "Proposed fix") described the plan before it was built. It is replaced by what follows; the choices that changed while building are marked below.

**Client report (Security / Feature enhancement, High):** staff can edit clinical notes written by other clinicians, finalised notes included, which is a medico-legal and record-integrity risk. Wanted: (1) only the original author edits a note or letter; everyone else may read it, Owner and Branch Managers included; (2) drafts stay editable by the author with no time limit, finalised records for 48 hours by default, and the period is configurable by the Owner or an authorised Branch Manager; (3) after the period the author uses **Request Editing Access** with a reason, an Owner or authorised Branch Manager approves or rejects, approval unlocks only that record for its author, and it expires after 24 hours; (4) approvers configure the period, decide requests, grant temporary access and review revision histories and approval records, but never edit another clinician's documentation; (5) the original versions and revision histories are kept, with modification reasons, approval decisions, approver and timestamps; (6) letters follow the same rules and the original of an issued letter is preserved.

**Before the change (Code-inspected 2026-12-29):**
- **Who may edit a note today:** `CanEditClinicalNote` (`clinical_templates/permissions.py`) lets the **Owner and every front-desk (Staff) user edit any note**, and the note's creator or assigned practitioner edit it. A Branch Manager can edit only a note they created. Its own docstring says "Finalized notes cannot be edited by anyone", but nothing checks the status, so a finalised note can be changed by any of those people with no time limit. The only guard is that a finalised note cannot go back to Drafted.
- **Autosave** (`POST …/notes/<id>/autosave/`) has no object permission and no status check: any signed-in user who can reach the note can overwrite its text, a finalised note included, with no new version and no audit row.
- **Amendment reason:** a signed note edited through the older Edit window asks for a reason, but only in the browser. The server does not require it, and the newer note editor (the pencil in the note feed) never asks. The pencil is shown on every saved note, whoever wrote it.
- **Versions and audit:** every content change makes a `ClinicalNoteVersion` (text, reason, editor) and an `UPDATED` row in `ClinicalNoteAuditLog`. Finalising writes `UPDATED` too, not a signing row. A note that predates the version table has no baseline version, so its first edit would leave no copy of the original.
- **Letters:** `Letter` has no author column (its `practitioner` is empty when the Owner or front desk generates it), no version table and no audit table. `PATCH` changes a signed or sent letter's text, subject and layout with no check beyond "can see it", and `sign` and `send_email` can be done by anyone who can see the letter. The save tries to rebuild the PDF with a call that cannot work (`LetterGeneratorService(letter)`; the class has no such constructor, the error is logged and swallowed), so an edited letter keeps its first PDF.
- **Nothing exists** for requesting or approving access, for a revision period, or for an "Editing approvals" permission.

**Owner decisions (2026-12-29):** approvers are the Owner plus Branch Managers authorised through a new "Editing approvals" permission (Branch Manager groups start with Edit); the Owner may approve their own request, nobody else may. Both were built as decided.

**Root cause (Code-inspected):** a missing rule, not one bug. The permission checks asked who could see a record, never who wrote it or when it was finalised. A letter had no author, no versions and no audit. Autosave had no object check at all. And nothing existed to ask for or grant access, to set a revision period, or to name who may approve.

**What was built** (details in ADR-026, the CHANGELOG entry and the deep-dive note):
- **One rule module**, `backend/apps/clinical_templates/record_editing.py`, used by notes and letters. A record is editable by its **author** when it is a draft, or final inside the **revision period**, or final with an **approved, unexpired request**. Nobody else may edit it, whatever their role. A refused save answers HTTP 403 with a code (`not_author`, `request_pending`, `locked`, `final_note`, `final_letter`); a missing reason answers 400 on `amendment_reason`.
- **Tables and migrations:** `RecordEditingSettings` (the revision period, one row per main clinic) and `RecordEditRequest` (`clinical_templates.0014`); `Letter.created_by`, `Letter.issued_at` and `LetterVersion` (`letters.0005`); two notification types, `EDIT_REQUEST` and `EDIT_DECISION` (`notifications.0012`); the permission back-fill (`accounts.0031`).
- **Permission:** a new feature key `record_edit_approvals`, shown as "Editing approvals" in Setup → Users → Permissions. The Owner always has it; Branch Manager groups start with Edit; Read-Only starts with View; every other template starts with None. The migration gave existing groups the level their template gets and never overwrote a row the Owner had set.
- **Requests:** the author asks with a reason. The Owner and the authorised Branch Managers of that branch are notified. An approver approves (an optional note) or rejects (a note is required). An approval opens **only that record, only for its author, for 24 hours**, then it ends by itself. The author may withdraw a waiting request. A record has at most one waiting request.
- **Screens:** the pencil follows the record's state (a pencil with its end time, a lock, "Waiting for approval", or "Only <author> can edit this note"); a **Request editing access** dialog; a required **Reason for this change** box when saving a final record; version history for notes and letters; a **History** window for a letter; a new **Manage → Communications → Editing Requests** page (the revision period, Waiting and History tabs); the notification bell; the **Editing approvals** row in Setup → Users → Permissions; and four plain-word actions on the Clinical Audit page.
- **Not changed:** who may archive or restore a note; templates; billing; the Diary.

**The client's points:**

| # | Point in the PDF | Result | Evidence |
|---|---|---|---|
| 1 | Only the original author can edit their notes or letters | **Met** | backend tests (notes, letters, every role); browser A5, D1, E4, F1 |
| 2 | All staff may view, but nobody edits another clinician's documentation, the Owner and Branch Managers included | **Met for editing.** Reading is as before; a Practitioner still sees only their own letters (older rule), see question 1 below | tests; browser D1, E4 |
| 3 | Drafts stay editable by their author with no time limit | **Met** | tests; browser A2, E3 |
| 4 | A final record stays editable by its author for 48 hours by default | **Met** | tests; browser A1, A3, E1 |
| 5 | The Owner or an authorised Branch Manager can configure the period | **Met** (whole hours, 0 to 720; Manage → Communications → Editing Requests) | tests; browser D4 |
| 6 | After the period, editing needs approval | **Met** | tests; browser A1, A4 |
| 7 | The author selects Request Editing Access and gives a reason | **Met** | tests; browser A4, E2 |
| 8 | The Owner or an authorised Branch Manager approves or rejects | **Met**; a Branch Manager decides only for branches they manage | tests; browser B1 to B4, D3 |
| 9 | Approval unlocks only that record, for its author | **Met** | tests; browser C3 |
| 10 | Access ends automatically after 24 hours | **Met** (read from the stored end time; no job to run) | tests with the clock moved; browser C4 |
| 11 | Approvers configure periods, decide requests, grant temporary access, review histories and approval records, and never edit another clinician's documentation | **Met** | tests; browser B5, B6, D4, G1 |
| 12 | The audit trail keeps originals and histories, with reasons, decisions, approver and times | **Met** for the data. The page labels for item 13 are not built yet | tests; browser C2, E1, G1 |
| 13 | Letters: the same restrictions and approval, and the original of an issued letter is kept | **Met** | tests; browser E1 to E4 |
| — | The example: a note finalised five days ago, corrected after a Branch Manager approves, for 24 hours, traceable | **Met in the browser** | browser A4, B4, C2, C3 |

**Decisions I made (open for the Owner to change):**
1. **Author.** A note's author is the person who created it (`created_by`); if that is empty (older data) it is the assigned practitioner's account. A note an Owner or manager writes on a practitioner's appointment belongs to the writer. A letter's author is the new `created_by` column, which the caller cannot set; for existing letters the migration used the person who uploaded the letter's case document, else the practitioner's account. Superseded (2026-12-29): the proposal said "from the practitioner's account where there is one".
2. **The clock.** The revision period starts when the record is finalised: a note's `signed_at`; a letter's `issued_at`, set once at its first signing or first send. Superseded (2026-12-29): the proposal said "for a letter, signing or sending". The period is worked out when someone edits, so changing the setting also changes records finalised earlier. A final record with no finalising time counts as past its period. The setting is whole hours, 0 to 720; 0 locks a record the moment it is final.
3. **Reasons.** Every save of a **final** record needs a reason, enforced on the server and stored on that version. Drafts need none.
4. **One request at a time.** A record may have one waiting request (also a database rule); the author may withdraw it; a rejection needs a note; a decided request cannot be decided again.
5. **24 hours** from the decision, stored on the request (`expires_at`), so it could become a setting later.
6. **Autosave** works only on a draft by its author. A final note is changed only by a normal save, which makes a version.
7. **Delete** is for the author of a draft only. A final note is removed only through Archive, as before; a final letter has no delete.
8. **Sending a letter.** A draft letter can be signed or emailed only by its author; a final letter can be re-sent by anyone who can see it, and sending again never restarts its period.
9. **Archive and Restore of notes are not changed** (the Owner or the assigned practitioner archives; only the Owner restores). A possible follow-up, not part of item 12.
10. **Older records.** A record finalised before this release is locked to everyone, its author included, once it is older than the revision period, until the author requests access. Letters signed or sent before this release got `issued_at` from the time they were signed, else last sent.
11. **No known author.** A letter with no known author is edited, under the same rules, by the Owner, so no record is stuck for good.
12. **Filing under another case.** Moving a note to another case is author-only but needs no reason, because no text changes.
13. **The approver's note reaches the author**, in the notification and under the approved notice.
14. **Letter versions** are written for final letters only: the first change keeps the original as version 1, and the first signing and the first send are also versions. A draft letter is saved without versions, and a save that changes nothing writes nothing and needs no reason.
15. **A letter's request is filed under the letter's own branch** (its appointment's branch, else the client's, else the clinic it was saved under), so a Branch Manager decides for the branches they manage.
16. **A letter's `status`, `is_signed`, `signature_data` and `sent_to` can no longer be set through the ordinary save.** They change only through Sign and Send.
17. **Two small additions beyond the PDF:** an **Open letter** button on each saved letter in the case's Documents tab (a saved letter had no way back to its window days later), and a revision-period box that explains an invalid number as it is typed.

**Owner questions (not decided):**
1. **Practitioners and letters.** The older rule lets a Practitioner see only the letters they wrote; a colleague's letter answers 404. The client wrote "all staff may view". Should a Practitioner be able to read every letter of the clinic?
2. **One period for notes and letters.** There is one revision period per clinic. Keep it, or a separate period for letters?
3. **Expiry** of an approval is not notified and writes no audit row; it is read from the end time. Item 13 lists "Editing Permission Expired", so this may be added there.
4. **Day one.** On the first day, every note finalised more than 48 hours earlier (and every letter signed or sent more than 48 hours earlier) is locked, its author included, until the author asks and an approver agrees (decision 10). That is what the client asked for, but staff are used to editing freely. Tell the clinics before the release, or set a longer period first (up to 720 hours).

**Pre-existing problems found, not changed here:**
- A letter edited after its PDF was made keeps its first PDF: the rebuild call cannot work (`LetterGeneratorService(letter)`; the error is logged and swallowed), and an email attaches the stored PDF.
- `Letter.replicate` answers 500 (an expected-failure test records it).
- Moving a final note to another case through the old assign call answers 400.
- The note list and the letter list run a query per record on `clinics` (and `invoice_print_settings` for letters). Item 12 adds a fixed two queries per list however long it is (measured on the same data against the committed code). Recorded in [PERFORMANCE_AUDIT.md](PERFORMANCE_AUDIT.md) F-16.
- Four screens that no menu reaches (`PatientClinicalNotesPage`, `EditClinicalNoteModal`, `LetterFeedItem`, `ViewLetterModal`) were not changed; the server refuses them the same way.

**Files:** see the CHANGELOG entry.

**Tests (run 2026-12-29):** backend (from `backend/`, `REDIS_URL=` empty, a scratch database, one app per command): `manage.py check` clean and `makemigrations --check --dry-run` "No changes detected"; `apps.clinical_templates` 221 OK (72 of them in `test_record_editing`), `apps.letters` 128 OK (one expected failure: the older `replicate` bug), `apps.accounts` 356 OK (10 new), `apps.appointments` 229 OK, `apps.billing` 95 OK, `apps.common` 35 OK, `apps.clinics` 133 OK, `apps.records` 35 OK, `apps.patients` 671 OK; `apps.notifications` has no tests. Frontend (from `frontend/`): `npx tsc -b` clean, `npm test` 614 of 614 (39 new), `npm run build` built (4,695 modules); ESLint on the 18 files this item touched: 18 findings (15 errors, 3 warnings), none on a line added or changed in the working tree and none in the new files. Browser (scratch stack, synthetic data, headless Chrome, five signed-in people at once): 135 of 135 checks on the final code; earlier runs found three mistakes in my own script and a doubled-bracket sentence, all fixed. Deliberate breakages on scratch copies, 76 in all (49 backend, 27 frontend): 72 caught the first time; the 4 survivors (a Branch Manager deciding for a branch they do not manage; another customer's clinic being decided for; the approved notice shown to someone who cannot edit; the note editor not sending the reason) each got a test, and all 4 are caught on fresh copies; the live files' checksums were unchanged. Query count: item 12 adds a fixed two queries to the note list and to the letter list (118 to 120 on the same data, against the committed code). Not tested: other browsers, a real phone, production.

**Evidence for the client (the screen recording to make; use two practitioners, an Owner and a Branch Manager, or switch accounts):**
1. **Who may edit.** As the author, open a client's case, History tab. A note finalised today shows a pencil "Edit note (until <date>, <time> AM/PM)"; a note finalised five days ago shows a lock; a colleague's or the Owner's note shows a grey pencil, "Only <name> can edit this note."
2. **Reasons and history.** Edit today's note. Save without a reason: it is stopped. Give a reason and save ("The change and its reason are saved in the history."). Show Manage → Communications → Clinical Audit, open that note's history: version 1 is the original, version 2 has the reason.
3. **Ask.** Click the lock on the five-day-old note: "Request editing access" explains the 48 hours and the 24 hours. Send with an empty reason: it is stopped. Give a reason and send. The note now says "Waiting for approval".
4. **Decide.** As a Branch Manager (or the Owner): the bell shows "Editing access requested"; open Manage → Communications → Editing Requests, Waiting tab. Reject one (the note is required) and approve the other with a note. Open the approved note as the approver: still "Only <author> can edit this note".
5. **Edit under the approval.** Back as the author: the bell shows the decision. The approved note says "Editing access approved. You can edit this note until <time>. Approved by <name>. Their note: …". Edit with a reason and save; the history shows the new version. The other old note is still locked, since only that one note opened. The access ends 24 hours after the decision (this cannot be recorded live; say it, and show the end time).
6. **Letters and the period.** Case → Documents tab → **Open letter** on a sent letter: "Created by", "You can edit this letter until …"; Edit, give a reason, save, then **History** shows "Version 1, Original, as issued" and Version 2. Then, as the Owner, Editing Requests → "Hours after finalising": type 721 (the message appears and Save is greyed), set 0 (a note locks at once), set 48 again.

**Deploy:** backend first, then the frontend. Run `python manage.py migrate` (`accounts.0031`, `clinical_templates.0014`, `letters.0005`, `notifications.0012`, with the earlier undeployed migrations before them). See question 4 about the first day. **Rollback:** redeploy the previous code. The new tables and columns can stay; I have not tested running the previous code against the migrated database.
---

## Order of work and estimates

Estimates, not commitments, to be reconfirmed before each item.

| Release | Items | Estimate |
|---|---|---|
| A | 1, 5, 4 (receptionist part), 3, 7 | 4 to 5 working days |
| B | 4 (custom disciplines), 6, 2 | 7 to 9 working days |
| C | 8 (8.A to 8.G done locally 2026-12-26 to 2026-12-28) | 10 to 14 working days in all, after the owner's count-only data check |
| D | 9 (done locally 2026-12-26; limiting invoices, cases, reports and the Dashboard to the assigned clinics is R-31 and is not part of this row) | Built and tested in one working session; R-31 not estimated here |
| E | 10 (done locally 2026-12-26) | Built and tested in one working session |
| F | 11 (done locally 2026-12-27; the outcome-measure builder is not part of this row) | Built and tested over two working days (2026-12-26 and 2026-12-27) |
| G | 12 (done locally 2026-12-29; item 13 follows once the Owner confirms item 12) | Built and tested on 2026-12-29 |

Items 1 to 7, 9, 10, 11 and 12, and all of item 8 (parts 8.A to 8.G), are done locally (not committed or deployed); the Owner confirms 8.A to 8.G together, and has not yet confirmed item 12. Item 13 is not started. Superseded (2026-12-29): the earlier line "Items 1 to 7, 9, 10 and 11, and all of item 8 (parts 8.A to 8.G), are done locally (not committed or deployed); the Owner confirms 8.A to 8.G together." was out of date after item 12. Superseded (2026-12-28): the earlier line "Items 1 to 7, 9, 10 and 11, and parts 8.A, 8.B, 8.C, 8.D, 8.E and 8.F, are done locally (not committed or deployed); 8.G is not started." was out of date after 8.G. Superseded (2026-12-27): the earlier line "Items 1 to 7, 9, 10 and 11, and parts 8.A, 8.B, 8.C, 8.D and 8.E, are done locally (not committed or deployed); 8.F and 8.G are not started." was out of date after 8.F. Superseded (2026-12-27): the earlier line "Items 1 to 7, 9 and 10, and parts 8.A, 8.B, 8.C, 8.D and 8.E, are done locally (not committed or deployed); 8.F, 8.G and item 11 are not started." was out of date after item 11. Superseded (2026-12-27): "parts 8.A, 8.B, 8.C and 8.D ... 8.E to 8.G and item 11 are not started", out of date after 8.E. Items 1 to 7 were confirmed working by the Owner on 2026-12-26. Superseded (2026-12-26): the earlier line "Items 1 to 7 and 9, and parts 8.A, 8.B, 8.C and 8.D, are done locally (not committed or deployed); 8.E to 8.G are not started." was out of date after item 10. Superseded (2026-12-26): the earlier line "Items 1 to 7 and parts 8.A, 8.B and 8.C are done locally (not committed or deployed); 8.D to 8.G are not started." was out of date after 8.D. Superseded (2026-12-26): the earlier line "Items 1 to 7 and parts 8.A and 8.B are done locally (not committed or deployed); 8.C needs no change; 8.D to 8.G are not started." was out of date after 8.C. Superseded (2026-12-26): the earlier line "Items 1 to 7 and part 8.A are done locally (not committed or deployed); 8.B to 8.G are not started." was out of date after 8.B. Superseded (2026-12-26): the earlier line "Items 1 to 7 are done locally (not committed or deployed); item 8 is not started." was out of date after 8.A. Superseded (2026-12-25): the earlier line "Items 1 to 6 are done locally (not committed or deployed); items 7 and 8 are not started." was out of date after item 7; before that, "Items 1, 2, 3, 4 and 5 are done locally (not committed or deployed); items 6, 7 and 8 are not started." was out of date after item 6.
