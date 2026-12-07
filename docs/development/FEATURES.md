# Features

Current behavior and business rules for each feature area. Fill in a section the first time a task touches that feature, after reading the code. If a workflow is complex, give it its own file under `docs/development/features/<name>.md` and link to it here.

When behavior changes, update the section in place and mark the replaced rule `Superseded (YYYY-MM-DD)` with a link to the CHANGELOG entry.

No patient data or secrets in examples.

## Section template

```markdown
## <Feature area>

**Code:** `frontend/src/features/<area>/`, `backend/apps/<app>/`
**Last verified:** YYYY-MM-DD
**Deep dive:** [features/<name>.md](features/<name>.md) (optional)

**What it does:** <short description>
**Business rules:**
- <rule> — <where it's enforced: frontend, backend, or both>
**Key endpoints:** <method + path>
**Known issues:** <...>
```

## Index

| Feature area | Frontend | Backend | Status |
|--------------|----------|---------|--------|
| Authentication & accounts | `auth`, `profile` | `accounts` | Partly documented: Owner/Manager roles and permission groups below (2026-10-22); sessions across tabs and sign-out below (2026-12-06, findings Proposed; single-use refresh tokens, task B1, implemented in the working tree; pre-deployment verification 2026-12-06: not deployable alone) |
| Appointments | `appointments` | `appointments` | Partly documented: Block Appointments below (2026-10-26) |
| Billing & invoices | `billing` | `billing` | Partly documented: printing (2026-12-05) |
| Clinical cases (session limits retired) | `patients` (Cases page, `CaseModal`), `clinical-documentation` | `patients` (`PatientCase`) | Partly documented: limits retired 2026-10-20, see the Private Package Sessions spec §7 |
| Clinic setup & clinics | `clinic-setup`, `clinics`, `setup` | `clinics` | Not yet documented |
| Clinical documentation & templates | `clinical-documentation`, `clinical-template` | `clinical_templates` | Partly documented: printing (2026-12-05); archive and restore scope (R-29, 2026-12-07, in the code, not deployed) |
| Patient records | `records` | `records` | Not yet documented |
| Patients | `patients` | `patients` | Not yet documented |
| Patient portal / Online Booking | `patient-portal` | `patients` (portal views and serializers) | Partly documented — public bookable-service rule below |
| Contacts | `contacts` | `contacts` | Not yet documented |
| Messaging | `clinic-messages` | `messages` | Not yet documented |
| Notifications | `notifications` | `notifications` | Not yet documented |
| SMS | — | `smsgateway` | Not yet documented |
| Outcome measures & anatomical charts | `outcomes`, `clinical-documentation` (Outcomes tab), `clinical-template` (chart field), `manage` | `outcomes`, `records` (legacy `OutcomeMeasure`) | Implemented 2026-10-31 with two generic measures and marker charts; licensed instruments and SVG regions not built — [research](../research/outcome-measures/outcome-measures-research.md); client-approved library sections, RMDQ, PSEQ and Örebro short form Implemented 2026-11-23; STarT Back and result bands Implemented 2026-11-26; whole approved list on screen and MSK-HQ Implemented 2026-11-26 (7 of 26 built); GROC and HiMAT Implemented and 17 held for permission 2026-11-26 (9 built); custom builder Implemented 2026-11-26 — [plan](features/outcome-measure-questionnaires.md) |
| Letters & letter templates | `manage` (Clinical → Letter Templates editor), `clinical-documentation` (write / view letters) | `letters` | Documented 2026-10-24; editor shell and shared letter layout implemented, remaining findings **Proposed** — [deep dive](features/letter-templates.md) |
| Inventory | `setup` (Items → Inventory, `features/setup/pages/items/`) | `inventory` | Not yet documented. Corrected 2026-12-04: the frontend folder was listed as "—" |
| Reports & dashboard | `reports`, `dashboard` | `reports` | Not yet documented |
| Manage (admin / clinical setup) | `manage` | — | Not yet documented |
| Settings | `settings` | — | Not yet documented |
| Subscriptions & pricing | `setup` (Subscription page, upgrade modal), `landing` (pricing, FAQ) | `subscriptions` | Documented below (2026-10-21); **migrations 0004/0005 not yet applied to the dev database** |
| Integrations & gateway | — | `integrations`, `gateway` | Not yet documented |
| Support | `support` | `support` | Not yet documented |
| Landing page | `landing` | — | Partly documented: the home page copy (Hero, About, Features, Why Clinics Choose Malasakit), 2026-11-01 — [brief and claim check](features/landing-page-revision.md); the User Manual, 35 chapters, 2026-11-01 — [deep dive](features/user-manual.md) |
| Private Package Sessions | `patients` (sidebar page), `appointments` (assignment card), `billing` (invoice screen) | `patients` (`package_*`), `billing`, `appointments` | Implemented and tested; **migrations not yet applied to the dev database**; transfers not built — [spec](features/private-package-sessions.md) |

A "—" means no folder with a matching name was found. The feature may still exist under a different name; confirm when documenting it.

## Cross-cutting: data loading and performance (audit 2026-12-04)

**Status:** Proposed findings; Phase 0 items fixed 2026-12-04 as marked. Full evidence and plan: [performance-audit/](performance-audit/EXECUTIVE_SUMMARY.md).

**Known issues (verified in code or measured on a scratch copy):**
- Clinical note lists read only the first page (20 notes): a patient with more notes shows only 20 in the profile, notes page and workspace (`clinical-templates.api.ts` `getNotes`).
- The Diary keeps at most 100 appointments for the visible range across all branches (`page_size=200` is capped at 100 and `next` is ignored), filters by branch in the browser, and requests the list twice per visit.
- 85 frontend call sites read only `results` from paginated lists; each needs checking against realistic list sizes.
- The appointment list runs about two queries per appointment (session number, package coverage, session statistics).
- **Fixed 2026-12-04:** `GET /api/patients/{id}/activity_timeline/` returns notes, letters, documents and case session changes, newest first, without deleted records; a branch-restricted user sees only notes, letters and documents from their branches; a non-numeric `case_id` returns 400. No screen calls it yet (`getPatientActivityTimeline` is unused). Superseded (2026-12-04): "fails with a 500 error".
- **Fixed 2026-12-04:** clinical notes, request payloads, patient names and SMS reply text are no longer logged; the note list no longer prints or runs an extra COUNT. Every log handler masks email addresses and phone numbers (`apps/common/log_filters.py`). Superseded (2026-12-04): "the serializer logs the full decrypted note at INFO".
- Clinical note lists return full decrypted content, body-chart images included (1.1 MB for 4 notes in the scratch copy).
- **Connection fixed 2026-12-04:** the presence WebSocket authenticates with the `bearer` subprotocol, so production accepts it. **Still open:** the server never sends chat messages to a user's presence group, so the message badge updates only when the page layout mounts (from `conversations/unread_count`), not live. A fix is proposed in the performance-audit implementation notes. Superseded (2026-12-04): "token in the URL, refused in production".
- Each page change reopens the notification and presence sockets and refetches both unread counts; notification counts are also polled every 60 s while the socket is connected.
- Booking checks overlaps without a transaction or lock, and stock adjustment can lose a concurrent update.

## Authentication: sessions across tabs and sign-out (verified 2026-12-06)

**Code:** `frontend/src/store/auth.store.ts`, `frontend/src/lib/axios.ts`, `frontend/src/hooks/useInactivityLogout.ts`, `backend/apps/accounts/views.py` (logout, password changes), `backend/apps/accounts/token_refresh.py` (refresh), `backend/config/settings.py` (`SIMPLE_JWT`)
**Last verified:** 2026-12-06 (scratch copy, synthetic data; Chrome, Brave and Firefox; Safari and Edge not tested). Refresh rotation: 2026-12-06, backend tests and a scratch Gunicorn race (task B1). B1 with open browser tabs: 2026-12-06, pre-deployment verification (plan 8.3). Release 1, A3a and B1 deployed 2026-12-06 (owner-reported; both repositories at `bee4b4e`); production behaviour not tested. Cross-tab hand-off (A3a): 2026-12-06, frontend tests and the same browser scenarios (plan 8.4)
**Deep dive:** [authentication hardening plan](security/AUTHENTICATION_HARDENING_PLAN.md) (tasks B1 and A3a implemented and deployed 2026-12-06, plan 8.5; everything else Proposed)

**What it does:** signs a user in with an access token (10 hours) and a refresh token (7 days), both kept in the browser's `localStorage` and shared by every tab. The tabs do not coordinate with each other.

**Business rules (current behaviour):**
- **Sign-out** ends the session in the tab where it is clicked: it clears the tokens, the cached API data and the clinic settings cache, then shows the sign-in page. Other open tabs are not told, and the server is not called (frontend).
- **Inactivity:** a tab signs out after 10 hours without activity **in that tab**, and that sign-out clears the tokens for every tab (frontend).
- **Closing the browser** is meant to sign out: a per-tab marker in `sessionStorage` disappears. Browsers that restore tabs may keep the marker (not tested). A new tab opened by typing the address or from a bookmark has no marker, so it counts as a new browser session and clears the tokens for every tab (frontend).
- **Silent refresh:** as in "Printing", below: one refresh at a time per tab.
- **A tab whose refresh is refused waits up to 3 seconds for another tab's newer tokens** (frontend; task A3a, deployed 2026-12-06). When two tabs refresh at once and the server accepts only one, the other tab carries on with the tokens the first one stored, on screen and on page load, and never deletes them. It signs every tab out only if no newer token appears within 3 seconds, or at once if another tab signed out meanwhile. So a genuinely ended session (revoked or expired) now reaches the sign-in page about 3 seconds later than before. On page load, a network or server error does not wait: it uses another tab's newer tokens if they are already stored, and otherwise signs out as before.
- **A refresh token can be used once** (backend; task B1, deployed 2026-12-06 together with A3a, see Known issues). A refresh returns a new access token and a new refresh token, and blacklists the one that was sent. If several requests send the same refresh token at the same moment (for example two tabs), exactly one gets the new pair. The others get 401 "Token is blacklisted", the same answer as reusing an old token. ~~Every simultaneous request could succeed, each starting its own session that could be renewed for 7 days.~~ Superseded (2026-12-06).
- **Clinic scoping:** a user only ever receives their own clinic's records, whatever the screen shows. Another clinic's record returns 404 (backend).
- **Deactivating** a user refuses their tokens at once (backend). A password change or reset does not.

**Known issues** (Reproduced unless stated; all pre-existing; fixes Proposed in the plan):
- **Critical:** after one user signs out and another signs in, in the same browser, a tab left open keeps the first user's name and patient screens while its requests use the second user's account. Records created from it are saved under the second user and clinic. Interim advice for clinics: sign out and close every Malasakit tab before someone else signs in, or give each person their own browser profile.
- After sign-out, other tabs keep patient data on screen and their live connections (notifications, presence, occupancy) open.
- A background tab can sign out a user who is working in another tab (simultaneous refresh, new tab from a bookmark, or the idle tab's own inactivity limit). The working tab then stays on screen but its requests fail. ~~Once B1 is deployed, the losing tab of a simultaneous refresh always gets 401, so the simultaneous-refresh case may happen more often until the cross-tab fix (A3) ships (Suspected, not measured).~~ Superseded (2026-12-06), measured against B1 in a scratch copy:
  - **Release 1 frontend:** a simultaneous refresh in two tabs ended the session in every tab in 19 of 30 rounds in Firefox (23 of 30 with both tabs in one window), 1 of 30 in Brave and 0 of 30 in Chrome.
  - **Page load, Release 1 frontend** (this code is unchanged since `HEAD`): when two tabs load at the same moment after the access token expired, the losing tab's sign-in check signs every tab out. Against B1: 28 of 30 rounds. Against the current refresh: 13 of 30, so this part is pre-existing and B1 makes it near-certain.
  - **Frontend at `HEAD`** (presumably what production runs until Release 1 ships; Requires production confirmation): a single tab was signed out at the first token expiry whenever the page sent several requests at once (30 of 30).
  - ~~So B1 is not deployed until a small frontend change (A3a) is live~~ Superseded (2026-12-06): A3a and B1 were deployed together ([plan, section 8.3](security/AUTHENTICATION_HARDENING_PLAN.md#83-b1-pre-deployment-verification-2026-12-06)).
  - **With A3a** (deployed 2026-12-06; [plan, section 8.4](security/AUTHENTICATION_HARDENING_PLAN.md#84-task-a3a-cross-tab-hand-off-after-a-refused-refresh-2026-12-06)), against B1: 0 of 30 simultaneous-refresh rounds in every browser (0 of 30 in Firefox in one window), and 0 of 10 page-load rounds in every browser. The account-switch issue (Critical, above), the new tab from a bookmark and the idle tab's own inactivity limit are unchanged.
  - **After the 2026-12-06 deployment** (Suspected, not observed): a tab left open from before it runs the old code until reloaded, and B1 can sign it out once at its first token expiry. Signing in again, or reloading, fixes it.
- A password change, password reset or the Owner's change of a staff member's email does not end that person's existing sessions.
- After sign-out, the access token keeps working on the server for up to 10 hours, and the refresh token for up to 7 days (sign-out does not call the server).
- Deprecated patient-case data in `localStorage` (`pms_patient_cases_v1`) is never cleared (Verified, code).

## Printing: clinical notes and invoices (verified 2026-12-05)

**Status:** print security Release 1 **Implemented** in the code (2026-12-05), tested locally, **deployed 2026-12-06** (owner-reported). Release 2 (stop accepting `?token=`) is Pending. [Remediation plan](security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md) · [deployment checklist](security/PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md).

**Clinical notes:**
- **Workspace** (Clinical Documentation → note card → Print): the browser builds a PDF from the note it already loaded (`PrintNoteModal`), opens it in a new tab or downloads it. Unchanged.
- **Appointment → Clinical Notes tab:** the note is fetched from `print_note` with the normal sign-in header and printed from a client-side template (`ViewClinicalNoteModal`). The default body chart is now an absolute address on the API host, so it shows here too.
- **Note editor** (`/clinical-notes/:noteId`; no screen links to it): Print opens an in-app **Print Preview** of the server's print page, fetched with the normal header. Print Note prints only the document. Superseded (2026-12-05): it used to open a new tab with the sign-in token in the address.
- Every template type prints, including custom templates and notes whose template was deleted. Superseded (2026-12-05): custom-template notes used to fail with a server error.
- Who can print: any signed-in user who can see the note under the clinical note list's branch rules. There is no separate print permission and printing is not audited. Unchanged; pinned by tests.

**Invoices:** a client's Invoices tab and the appointment view open the same shared print preview (`PrintInvoiceModal` on `PrintPreviewModal`), fetched with the normal header. Any signed-in user of the clinic group can print any of its invoices (not narrowed by branch). Printing recalculates and saves the invoice totals. Layout, totals and permissions are unchanged. Superseded (2026-12-05): the invoice preview showed the document in a frame with no `sandbox`, and logged load errors to the console.

**Print preview (shared, `frontend/src/components/print/`):**
- Title and document subtitle; a loading state; Print; Close (button, Escape or backdrop).
- Ctrl/Cmd+P prints the document, not the app page behind it.
- The dialog is full screen on phones. Long documents scroll in the dialog.
- The document is shown in a sandboxed frame that cannot run scripts.
- Errors show fixed messages: session ended, no permission, not found, cannot reach the server, could not be prepared, could not be displayed. A retry button is offered where retrying can help. Server error text is never shown.
- **Expired session (2026-12-05, deployed 2026-12-06; applies to every screen):**
  - When the access token has expired, the app refreshes the session once and retries, so the preview opens on the first attempt. Requests sent at the same moment **in one tab** share that one refresh. Tabs do not share it; see "Authentication: sessions across tabs and sign-out" (2026-12-06).
  - If the refresh is refused (the session has really ended), the user is sent to the sign-in page ("session ended").
  - If the server cannot be reached during the refresh, the user stays signed in and sees "cannot reach the server" with Try again. Before this change, any refresh failure signed the user out.
  - Details: ARCHITECTURE, Sessions; remediation plan, 11.7.

**Print responses** (`print_note`, `print_note_html`, invoice `print`, `download-pdf`):
- never cached (`Cache-Control: no-store, private`);
- send no referrer;
- HTML pages carry a Content Security Policy that allows no scripts and only the document's own images, styles and (invoice) fonts.
- `download-pdf` failures return a fixed message.

**Known issues:**
- The backend still accepts the sign-in token as `?token=` on note `print_note_html`, invoice print and PDF download, for compatibility with an old cached frontend. Release 2 removes it.
- Superseded (2026-12-05, fixed; deployed 2026-12-06): after a silent session refresh, the first preview attempt showed "could not be displayed" and Try again worked. The preview now loads on the first attempt after a refresh (remediation plan, 11.7).
- The note printout's "Created" time is a raw 24-hour UTC timestamp.
- The invoice's default system logo points to the production API host, which returned 503 on 2026-12-05 during testing.

## Clinical notes: archive and restore (R-29, 2026-12-07)

**Status:** **Implemented** in the code and tested on a scratch test database (2026-12-07). Not committed, not deployed. Fixes SEC-26.

**Endpoints:** `GET /api/clinical-templates/notes/archived/?patient=<id>` and `POST /api/clinical-templates/notes/<id>/restore/` (`ClinicalNoteViewSet` in `apps/clinical_templates/views.py`). Archiving (`POST …/<id>/archive/`) is unchanged.

**Who sees and restores archived notes:** the same scope as the active note list (`_scope_to_user`, shared with `get_queryset()`):
- **Owners:** their whole clinic family, meaning the main clinic and every branch.
- **Staff, Branch Managers and practitioners:** their allowed branches (`validate_branch_access`: their branch assignments, or else their `clinic_branch`).

**Business rules:**
- **Patients:**
  - `archived` returns 404 when the patient belongs to another customer, does not exist, or the id is malformed. All three give the same answer.
  - A patient of the caller's own customer returns 200, with only the archived notes in the caller's branches (possibly none). Inactive branches of the family count.
  - A missing `patient` parameter still returns 400.
- **Restore:**
  - A note outside the caller's scope returns 404, the same as an unknown id. Nothing changes and no audit row is written.
  - Inside the scope, the rules are unchanged: only an Owner or superuser may restore (others get 403); a note cannot be restored over an active note for the same session (400); a successful restore writes a `RESTORED` audit row.
  - A superuser is now limited by their own account's clinic scope too.
- **Note text in the response:** `decrypted_content` keeps its own check: the note text goes to users of the same clinic family only.

Superseded (2026-12-07):
- both actions queried every clinic: any signed-in user could list another customer's archived notes by patient id, with patient name, appointment details, body-chart strokes and author contact details, though not the note text;
- branch restrictions were ignored for archived notes;
- any Owner could restore any customer's archived note;
- a malformed patient id returned 500.

The web app does not call `archived` at present (`getArchivedNotes` in `clinical-templates.api.ts` has no caller).

## Outcome measures & anatomical charts

**Code:** `backend/apps/outcomes/`, `backend/apps/records/` (legacy `OutcomeMeasure`), `frontend/src/features/outcomes/`, `frontend/src/features/clinical-template/` (chart field), `docs/research/`
**Last verified:** 2026-11-30 (all 26 measures end to end in an isolated browser check, and their saved scores re-checked; see CHANGELOG "History lost results beyond the first 20")
**Deep dive:** [outcome-measures-research.md](../research/outcome-measures/outcome-measures-research.md), [anatomical-charts-research.md](../research/anatomical-charts/anatomical-charts-research.md), [outcome-measure-questionnaires.md](features/outcome-measure-questionnaires.md) (client-approved library, analysis and plan; Stages 1 to 4 Implemented)

**What it does (Implemented 2026-10-31):**
- **Library:** platform measures are JSON files in `backend/apps/outcomes/library/`, loaded into immutable versioned rows by `load_outcome_definitions`, which also runs automatically after every `migrate`. Today: Numeric Pain Rating Scale (0 to 10), Pain VAS (slider 0 to 100; **retired 2026-11-26**, see below), the Bournemouth Back Questionnaire (7 scales, sum 0 to 70, higher is worse; category B with the owner's stated permission) and, since 2026-11-23, the Roland-Morris Disability Questionnaire (24 yes / no, count 0 to 24, higher is worse; category A provisional), the Pain Self-Efficacy Questionnaire (10 items 0 to 6, sum 0 to 60, higher is better; category D) and the Örebro short form (10 items, items 3, 4 and 8 reversed, sum 1 to 100, higher is worse; category D; a total above 50 is shown as higher estimated risk of future work disability, since 2026-11-26). Since 2026-11-26 also the Keele STarT Back Screening Tool (9 items, total 0 to 9, sub-score of items 5 to 9 from 0 to 5, higher is worse, risk group Low / Medium / High; category D, licence not confirmed) and the Musculoskeletal Health Questionnaire, MSK-HQ (14 questions scored 4 to 0, total 0 to 56, higher is better, plus an unscored physical activity question; category B, see Known issues). Since Stage 2, the Global Rating of Change, GROC (one rating from -5 very much worse to +5 completely recovered, higher is better; generic scale, question wording written for Malasakit; category D). Since Stage 3, the High-Level Mobility Assessment Tool, HiMAT (13 clinician-performed tasks chosen by band, total 0 to 54, higher is better; only the band is stored). That is 9 of the 26 approved measures.
- **Library sections (client-approved structure and order; screens updated 2026-11-26):** General Musculoskeletal, Spine (Lumbar, then Cervical), Shoulder, Elbow, Wrist & Hand, Hip, Knee, Foot & Ankle, Hamstring, Neurological & Balance. Measures appear in the client's order (`APPROVED` in `catalogue.py`). A **Most Used** section comes first (NPRS, PSFS, GROC, RMDQ, Keele STarT Back); those measures also stay in their own section.
  - **Manage library (redesigned 2026-11-27):** all 26 approved measures, built or not, as cards in a centred page. Each category has a ruled heading with its count (Spine also splits into Lumbar and Cervical). At the top: the counts available and switched on, search (ignores accents; "RMQ" finds RMDQ), "Can't find what you're looking for? Create your own outcome measure." with **Create measure** beside the search box (Edit access), and a section filter.
    - **Card look (2026-11-27):** the header block carries four decorative line drawings of clinical items (stethoscope, syringe, first aid kit, wheelchair and others, 15 in all) behind the short name, faint white on a built measure and faint grey on an unbuilt one. The measure's code picks the four, so a card always looks the same. Cards have 6 px corners. Superseded (2026-11-27): plain header blocks and 12 px corners.
    - A card has a Malasakit-gradient block with the short name (a custom measure without one shows its initials), the name, the question count (plus the section in Most Used), an On / Off label, **Read me**, an on / off switch, and Edit / Delete on custom measures. It shows no description.
    - **Read me** opens a window with Description, Purpose (with its source), How it works (instructions, question count, scoring, reversed and unscored questions, score range, direction, sub-scores, missing answers, result bands, all worked out from the definition) and the questions, folded. Custom measures show their creator's description and no Purpose. Nothing is recorded.
    - Unbuilt measures are greyed out, marked "Not yet available" or "Awaiting permission", with no Read me or switch. The reason shows only on hover (and to screen readers); owners and findings are in `permission-requests.md`.
    - Purpose text lives in `PURPOSES` (`outcomes/catalogue.py`); each built-in measure needs an entry with its source.
    - **Superseded (2026-11-27):** a description, score range, version and **Preview** on each card; the create prompt at the bottom of this page.
  - **Outcomes tab:** only the clinic's switched-on measures, with search, collapsible sections and counts. The Owner and Branch Manager also get a "Manage library" link.
  - **Superseded (2026-11-26):** hiding empty sections; sorting by name; the Manage page marking "Most Used" instead of listing those measures first.
- **Retired measures (2026-11-26):** Pain VAS is not on the client's approved list. Each time the library loads (after every `migrate` and with `load_outcome_definitions`), every version of a code in `RETIRED` (`catalogue.py`) gets `retired_at`. It then disappears from the Manage library, the Outcomes tab and new assessments. Results already recorded, their answer sheets, History cards and graphs stay. Undo: remove the code from `RETIRED` and clear `retired_at` in the Django admin.
- **Clinic choice:** an Owner or Branch Manager switches measures on or off in Manage → Clinical → Outcome Measures.
- **Assessments:** in the patient's Clinical Documentation workspace, the **Outcomes** tab lists the enabled measures. Choosing one opens a full-page questionnaire (no top bar): a description page with "Get Started", then one question per page with Previous / Next (a numbered, draggable scale for 0 to 10 questions), "Save" on the last question, and a password prompt (Back / Enter). The result is linked to the patient, the open Case and, if given, an appointment, and appears in the case's **History** timeline. There is **one card per measure per case**: recording the same measure again adds a result to that card and a point to its graph, not a new card. The card shows who created it and when (the first result), who modified it and when (the latest result or void), the latest and previous score, the progress graph, the list of results (open an answer sheet, void) and Print and Send via Email icons.
- **All 26 approved measures built and released (2026-11-29):** on the client's direction ("we must have these except the Not Included ones") the owner had the 17 held measures built and released without the rights holders' permission for commercial software, PCS included after being shown its Mapi licence notice. Each definition records this in its `licence` notes (PCS as category B with `client_decision`). Wording and scoring come from readable published copies, listed in each definition's `sources`; their wording was checked string by string against those copies. Every card is now "available"; nothing is "Awaiting permission". Loaded into the development database on 2026-11-30 (`migrate`).
- **Full Örebro (2026-11-27; released 2026-11-29 as 1.0.1):** Superseded (2026-11-29): "built and hidden". Version 1.0.0 was hidden until the developer replied; 1.0.1 is the same questionnaire, released. 25 questions: 1 to 4 optional background, never scored; 5 (pain sites) 2 points a site; 6 and 7 score 1 to 10; 8 to 25 scales of 0 to 10, with 12, 16, 17 and 21 to 25 reversed. Total 4 to 210, higher is worse. Items 8 and 17 may be answered "not working"; the mean of the other scored items then takes their place (owner decision 2026-11-27). Risk estimate from the developer's FAQ: above 90 up to 105 may indicate medium risk; above 105 up to 112 possibly high (reported cut-offs); above 112 relatively high; none for 90 or less. The developer says it is a screening tool, not designed to evaluate treatment outcome. Release steps: [permission-requests.md](../research/outcome-measures/permission-requests.md#5-full-örebro-built-and-hidden-2026-11-27).
- **Result bands (2026-11-26):** a measure may name bands from its form or a cited source (STarT Back "Risk group", Örebro short form "Risk estimate"). The band is shown on the History card under the latest score, on the answer sheet, and on the printed, downloaded and emailed report. A result outside every band, and every result of a measure without bands, shows none.
- **Custom Outcome Measure Builder (2026-11-26):** from "Can't find what you're looking for? Create your own outcome measure." at the end of the Outcomes tab list, or beside the search box in the Manage library. Questions: single choice, Yes / No, numbered scale, slider, number, free text (never scored), with headings, required, scored and reverse-scored settings. Scoring: sum, average or percentage; higher is better or worse; unanswered questions allowed; sub-scores. Interpretation rules: named score ranges, first match shown. Live preview. Results use the same History card, graph, answer sheet, print and email as the library. Custom measures are listed under **Custom**.
- **Charts:** the chart field has Pen and Marker tools. A marker records its position, the view (front, back, right or left side) and the patient's left or right, plus a note. A new **Back Chart** type shows the posterior view.

**Business rules:**
- A definition's `category` must be a library section (`general_msk`, `shoulder`, `elbow`, `wrist_hand`, `hip`, `knee`, `foot_ankle`, `hamstring`, `neuro_balance`) or a Spine sub-section (`lumbar`, `cervical`). Any other value is rejected when the library loads. The older categories `pain` and `back` are still accepted because published definitions cannot change; they are read as General Musculoskeletal and Lumbar. Sections, labels and the Most Used list come from `backend/apps/outcomes/catalogue.py` — backend.
- Only measures on the client's approved list are built in. ODI, NDI, LEFS, DASH / QuickDASH, the Oxford Shoulder, Hip and Knee Scores, KOOS and HOOS are not included (licensing or permission required; client decision 2026-11-23).
- On a scale that starts below zero, gains are shown with "+", the score reads "scale -5 to +5" and the graph marks the ends and zero — frontend.
- **Superseded (2026-11-29):** "a copyrighted measure whose owner has given no clear permission for commercial software is held as Awaiting permission" (owner decision 2026-11-26). Now every approved measure is released once built, on the client's direction; a measure released without the rights holder's permission records that in its licence notes, and a category B one needs `licence.client_decision` (who decided, when and why). `NEEDS_PERMISSION` in `catalogue.py` is empty; the mechanism remains.
- A question may carry the instrument's own heading (shown on the questionnaire, preview, answer sheet and print). Optional questions are labelled and never scored unless listed in the scoring.
- A measure is built only from a published source (never from memory), verbatim, misprints included (Örebro "have have", DGI "good sped", VISA-P "7-15 mins"); evident text-extraction or copy errors are taken from a second copy and noted in the definition (content rules, 2026-11-26).
- **Custom measures** belong to one clinic group and are invisible to others. Users with Edit on Outcome Measures create them (switched on at once); the creator, an Owner or a Branch Manager edits or deletes; only the Owner and Branch Manager switch them on or off. Editing makes a new version; deleting hides it from new use and keeps history. The creator must confirm the right to use the questions; names on the "Not Included" list are refused — backend.
- A definition can never be edited; a change is a new version. A saved result keeps its version, questions, answers and scoring rules — backend.
- Answers are validated on the server (type, option, range, step; no unknown items) and the score is computed on the server; a client-sent score is ignored — backend.
- A tick-box question (`multi_choice`) saves the ticked option ids, needs at least one when required, and counts the sum of their points; it cannot be reverse scored — backend and frontend. Library measures only; the builder does not offer it.
- A numeric or single-choice question (single choice since 2026-11-29, for the FAAM's N/A) may carry a "does not apply" box (`not_applicable`, its label). The tick is saved and shown on the answer sheet and print; for scoring it counts as missing, so the measure's missing rule decides. The score summary says how many answers were filled with the average — backend and frontend.
- A question may carry a lead-in (`lead`) shown above it in the questionnaire and once per group in Read me — frontend.
- **Scoring options added 2026-11-29 (data only; backend, shown in Read me):**
  - Missing-answer rule `answered_only`: up to `max_missing` items may be left out and the score uses the answered ones alone (their mean, or their total as a percentage of their own maximum). Only for mean or percentage scoring. The score summary then says the questions were left unanswered, not averaged (PSFS, SPADI, FAAM).
  - A subscale may set its own `missing` rule (SPADI: 1 of 5 pain and 2 of 8 disability items). `total_needs_subscales`: no total while any subscale has none (SPADI).
  - `weights`: an item counts at a multiple (PRTEE and PRWE function items count half). `total_from_subscales`: the total is the sum of the subscale scores, valid only when each is (PRTEE and PRWE: pain + function, each with the subscale mean in place of one missing item).
  - `total_name`: the main score's name, for an instrument that reports separate scores (BCTQ "Severity scale" with the functional scale beside it; FAAM "ADL subscale" with the sports subscale). Shown in the score summary, History card and print.
  - An option may carry a `group` heading; the options are shown under their headings with one answer for the whole question (VISA-A, -P, -H and -G question 8: parts A, B and C, each with its own points).
- A choice item may give each option an id; the id is then the saved answer and several options may score the same (STarT Back question 9). Without ids the value is the answer and cannot repeat — backend and frontend.
- Bands are data only (conditions on the total or a subscale; first match wins). They are worked out on the server, saved with the result and never recalculated. A band that needs an invalid score gives no band — backend.
- STarT Back risk group: total 3 or less is Low; total 4 or more is Medium when the sub-score is 3 or less and High when it is 4 or more. Every answer is required (the form states no missing-answer rule).
- Missing answers are not counted as zero. A score is "no score" unless the definition allows missing items by its own rule — backend.
- Switching a measure off hides it from new assessments only; history stays — backend and frontend.
- Saving needs the recording user's own password; it is checked on the server, never stored or logged, and wrong tries share the login lockout (5 per 15 minutes) — backend.
- Each result is its own saved record and is never overwritten; the History card groups them. The History panel loads every result of the case, page by page (fixed 2026-11-30: it read only the first 20, so older cards and results disappeared). A report can be printed (preview, Print, Download PDF) or emailed as a PDF (addresses validated, up to 10, PDF up to 10 MB, audited as `EMAILED`; needs Edit access) — backend and frontend.
- Mistakes are voided with a reason, never edited. The graph leaves out voided and unscored results and splits the line when the scoring rules differ — backend and frontend.
- The Outcomes tab needs `outcome_measures` View, recording and voiding need Edit; the library needs the Owner or Branch Manager role. Patients are limited by the same branch rule as the patients list — backend.
- Answers are encrypted with `FieldEncryptor`; reads of one assessment are written to the audit log.
- Legacy `/api/outcome-measures/` shows only the caller's clinic and needs the `outcome_measures` permission — backend.
- Markers are stored with the note's chart annotation, positions as 0 to 1 of the image. The Body chart's first side view is the patient's right side; the Head chart's first side view is the left. Within 1.2% of the figure's centre line counts as midline.

**Key endpoints:** `/api/outcomes/definitions/`, `/api/outcomes/library/` (`<code>/` GET one measure with its `purpose`, POST on / off), `/api/outcomes/custom/` (`<code>/`), `/api/outcomes/assessments/` (`void/`, `trend/`, `<id>/email/`).
**Known issues / gaps:**
- NPRS and VAS are licence category D (generic scales). The Bournemouth Back Questionnaire is category B: the owner states they hold permission, and the written permission and its scope are not in the repository. Licensed instruments need a signed licence before any are added; see the licensing inventory and the client's "not included" list above.
- **Released without the rights holders' permission (2026-11-29, client decision):** PSFS, PCS (licensed through Mapi Research Trust), CSI, full Örebro, Bournemouth Neck, SPADI, PRTEE, PRWE, BCTQ, VISA-G, VISA-P, VISA-A, VISA-H, Kujala, FAAM, Berg and DGI. Several are built from third-party reproductions (Physiotutors, hospital forms) rather than the developer's own copy; each definition names its sources. Superseded (2026-11-29): "Held for permission (17)".
- **Before release:** confirm permission for PSEQ, the Örebro short form and STarT Back (owner: keep usable in development), and tell HiMAT's author it is used.
- **Builder limits:** it blocks only "Not Included" names; no drafts, copying, branching, weights, option groups or named totals (the library has the last three since 2026-11-29).
- **PSFS follow-up:** a new PSFS result does not pre-fill the activities named before; the clinician reads them from the previous result.
- **MSK-HQ licence:** the form the owner supplied says "All Rights Reserved" and is watermarked "Sample". The owner confirmed permission on 2026-11-26; the written permission is not in the repository, and the wording should be compared with the licensed copy.
- **STarT Back licence:** Keele University's terms for the Screening Tool have not been confirmed; confirm them before production use.
- The Clinical Documentation screen is not usable at phone width (the History column collapses).
- The licences of RMDQ (category A, provisional), PSEQ, the Örebro short form and STarT Back (the last three D) were not checked at their sources before they were added.
- No SVG charts, selectable regions or spine chart (no licensed source yet). The Back chart is cropped from the existing body chart.
- Marker notes appear in the editor and the feed, not on the printed note. The outcome email dialog has no contact suggestions.
- No draft status for assessments; a reload of the questionnaire page loses unsaved answers. The Reports → "Outcome Measures" page still shows note-completion rates. The legacy `ClinicalNoteViewSet` (`/api/clinical-notes/`), `AttachmentViewSet` and `ReportViewSet` limit an Owner to their own clinic family (main clinic and branches) and every other role to their own clinic. A note, attachment or report can only be written against a clinic, patient, appointment, practitioner or user of the caller's scope, and `?appointment=` filters legacy notes (R-27, 2026-12-06; in the code, not yet deployed). Superseded (2026-12-06): "`ClinicalNoteViewSet` and `AttachmentViewSet` still let an Owner see every clinic's rows".

## Letters & letter templates

**Code:** `frontend/src/features/manage/pages/clinical/components/editor/` (template editor), `frontend/src/features/clinical-documentation/components/` (`ClinicalLetterEditor`, `ViewClinicalLetterModal`, `DocumentPreviewModal`, `ClinicLetterhead`), `backend/apps/letters/`
**Last verified:** 2026-10-24 (backend tests and an isolated browser and PDF check; see CHANGELOG "Letter templates: professional editor")
**Deep dive:** [features/letter-templates.md](features/letter-templates.md)

**What it does:** A clinic builds a letter template once (a rich-text body with merge fields such as `{{patient.first_name}}`, plus a discipline, an optional branch and four layout toggles) and then writes a letter from it for a patient. Generating the letter resolves the fields, adds the letterhead, date and addressee, saves a PDF and a copy in the patient's documents.

**Business rules:**
- Templates belong to the clinic of the user who creates them; a template may be limited to one branch (none = all locations) and carries a free-text discipline. — backend (`LetterTemplate`), frontend (editor header)
- Four layout toggles are stored on the template: **Letter Head**, **Remove Top Space**, **Date**, **Addressee**. They decide which blocks are added when a letter is generated; each letter keeps its own copy of the four flags and the writer can change them per letter. The blocks are not part of the template body. — backend (`views.generate` / `preview`), frontend (`LetterDocumentLayoutPanel`, `ClinicalLetterEditor`)
- The letterhead is the clinic's name, address, phone, email and logo (print-settings logo first, then the clinic's, then the parent clinic's) **of the appointment's branch when the letter is for an appointment, else of the patient's own branch** (`home_branch`, else the patient's clinic), whichever branches the practitioner works at (`LetterGeneratorService.letterhead_clinic`). Superseded (2026-10-24): the writer's clinic. The date is the day of generation. The addressee is always the patient. The three blocks come from one layout: React components for screen and print (`clinical-documentation/components/letter/LetterLayoutBlocks.tsx`) and `LetterGeneratorService.build_layout_html` for the PDF (tables, escaped values; xhtml2pdf ignores flexbox and inflates spacing inside a padded div, so the top gap is a spacer element). "Remove top space" = no 30 px gap above the first block. The template editor previews the real letterhead (`GET /api/letters/templates/letterhead/`) with a sample patient. — backend, frontend
  Superseded (2026-10-24): four separate builders and a padded wrapper div in the PDF.
- Merge fields are resolved when a letter is generated (known field → value, a field that cannot be resolved → blank, unknown `{{x}}` → removed). Each value is escaped and printed **bold** (`<strong>`; the signature image is raw); an empty value also removes one following space. In the template toolbar a field is inserted with a space before it (unless at a line start or after a space / opening bracket) and a space after it only when text follows. Letters keep the resolved HTML. — backend (`LetterGeneratorService.replace_variables`)
- Saving a template edits it in place; the editor does not create versions (`create_version` exists in the API). `header_html` and `footer_html` are always saved empty. A template has a title (required), category, optional description, discipline, location, an Active switch and the four layout toggles; the editor marks unsaved changes for all of them and asks before leaving. — frontend (`LetterTemplateEditor`, `LetterTemplateHeader`)
- Any logged-in user of the clinic can create and change templates; there is no role or permission-group check. — backend (`LetterTemplateViewSet`, to be reviewed)
- When writing a letter, every active template of the clinic is listed; discipline and branch are not used to filter. — frontend (`ClinicalLetterEditor`)

**Key endpoints:** `GET/POST/PATCH /api/letters/templates/` (+ `active/`, `create_version/`, `merge_field_options/`), `POST /api/letters/generate/`, `POST /api/letters/preview/`, `sign/`, `send_email/`, `replicate/`.
**Known issues (Proposed fixes, not built):** the addressee cannot be anyone but the patient; no signature or footer block in the editor; `{{patient.phone}}` and several other fields always print blank and the toolbar omits supported clinic / date / appointment fields; no heading, text colour, image, page break or line spacing tools; template Location shows "Branch #id" in the list; no permission check. A logo in the PDF letterhead was not tested. Full list F1–F12 (F1–F3, F8, F9 resolved 2026-10-24): [features/letter-templates.md §6](features/letter-templates.md).

## Appointments → Block Appointments

**Code:** `backend/apps/appointments/` (`models.py` `BlockAppointment`, `serializers.py`, `views.py` `BlockAppointmentViewSet`, `block_permissions.py`), `frontend/src/features/appointments/` (`Calendar.tsx`, `Diary.tsx`, `components/AddEventModal.tsx`, `EventViewModal.tsx`, `BlockHoverCard.tsx`, `utils/blockAffects.ts`)
**Last verified:** 2026-10-26 (backend tests and an isolated browser check; see CHANGELOG "Block Appointments block only the selected practitioners")

**What it does:** A block reserves a period on the Calendar and Diary during which selected practitioners are unavailable (leave, meetings, training, admin time, clinic holidays). It never cancels or refuses regular appointments.

**Business rules:**
- **Who is blocked** is decided by one rule, shared by availability, the patient portal, and every Calendar / Diary column: a block affects (a) the practitioner it is scoped to, (b) the practitioners among the selected users, (c) everyone if it is clinic-wide (no practitioner, visible to All), (d) for "Myself only" with no practitioner, the creator's own practitioner. — backend (`BlockAppointment.affecting`, `affected_practitioner_ids`), frontend (`blockAffects`)
- **The creator is not blocked just for creating a block.** They are blocked only when they tick "Include me in this event" (stored as them being in the selection) or the block is scoped to their own column. Creators always see and can edit what they created. Superseded (2026-10-26): the creator was added to every selected-users block and the clicked column was always stored as the block's practitioner. — backend (`BlockAppointmentCreateSerializer`)
- **Creating from a calendar:** the practitioner whose calendar is open (the filtered practitioner, or the practitioner column that was double-clicked) is pre-selected in the form and cannot be unticked; when that is the logged-in user, "Include me in this event" is ticked and locked. — frontend (`AddEventModal` `lockedUserId`, `Diary.tsx`); the backend permission rules still apply.
- **Selected people who are not practitioners** (e.g. staff in a meeting) only get visibility; they have no schedule to block.
- **Who may block whose schedule** (backend, direct API calls included): Owner any practitioner of the clinic; Branch Manager practitioners of the Diary branches they may change (managed clinics plus Other Branches' Diary: Edit grants); Frontdesk / Staff with Diary: Edit practitioners of their own clinics; a Practitioner only themselves. Selected users must belong to the clinic. On an edit only newly added practitioners are checked. — backend (`block_permissions.blockable_practitioner_ids`)
- **A block never refuses or removes regular appointments**: staff bookings over a block are allowed and both are shown side by side. Only patient-portal booking and the recurring-availability check treat blocked time as unavailable. — owner decision 2026-10-26
- A selected-users block with no practitioner is not clinic-wide any more (before, any block without a practitioner blocked every practitioner).

- **Schedule Conflict warning** (when a block overlaps an appointment) considers only the appointments of the practitioners the block affects: the ticked people plus "Include me", or the clicked column when nobody is ticked; a clinic-wide block checks everyone. It only asks for confirmation. — frontend (`useBlockConflictDetection`, `AddEventModal`, `Calendar.tsx` drag)
- **Where / Location** is an optional free-text field (up to 200 characters) shown in the block's details and hover card. — `BlockAppointment.location`

**Key endpoints:** `/api/block-appointments/` (create, update, `calendar/`; `include_creator` is write-only), `POST /api/appointments/check_recurring_availability/`.
**Known issues:** blocks created before 2026-10-26 may still block their creator: count them with `manage.py report_block_creator_participants` (read-only); `GET /api/appointments/available_slots/` fails with a server error (pre-existing, unused by the frontend); 

## Online Booking (patient portal)

**Code:** `backend/apps/patients/serializers.py` (`public_portal_services`, `PortalLinkPublicSerializer`, `PortalBookingCreateSerializer`, `PortalPractitionerSerializer`), `backend/apps/patients/views.py` (`PublicPortalView`, `PublicAvailableSlotsView`, `PublicPortalBookView`), `frontend/src/features/patient-portal/`
**Last verified:** 2026-10-20 (backend tests; see CHANGELOG "Chunk 1")

**Business rules:**
- A service is publicly bookable only if it belongs to the portal's main clinic and is active, `show_in_portal`, not deleted and not a legacy `is_package` service. The listing, the practitioner service list and the booking submit share the helper `public_portal_services`; the available-slots view (`PublicAvailableSlotsView`) applies the same filters inline rather than through the helper, so a future change to the rule must update both. Enforced in the backend; the frontend only shows what the API returns.
- A branch portal uses its main clinic's services.
- Packages are not offered or sold through Online Booking.

**Key endpoints:** `GET /api/public/portal/{token}/`, `GET .../slots`, `POST /api/public/portal/{token}/book/` (400 with a `service` error for a non-public service).
**Known issues:** Portal confirmation attaches the patient's latest open Case and consumes its session (planned to change in a later chunk).

## Subscriptions & pricing

**Code:** `backend/apps/subscriptions/` (`plans.py` is the price source of truth, `models.py`, `services.py`, `views.py`), `frontend/src/features/setup/pages/account/Subscription.tsx`, `setup/components/SubscriptionTermCard.tsx`, `setup/components/modals/UpgradeSubscriptionModal.tsx`, `frontend/src/features/landing/data/pricing.ts` and `support.ts`
**Last verified:** 2026-10-21 (backend tests and isolated browser check; see CHANGELOG "Pricing, 12-month term and cancellation")

**What it does:** Sells Starter, Growth and Enterprise plans (plus a contact-sales "Custom" tier) through PayMongo checkout, tracks entitlements, and lets the clinic owner schedule a cancellation.

**Business rules:**
- Internal plan codes are `STARTER`, `GROWTH`, `PROFESSIONAL` (shown as **Enterprise**) and `ENTERPRISE` (shown as **Custom**). Codes never change. — backend
- Monthly ₱3,999 / ₱6,999 / ₱9,999 for 4 / 8 / 12 clinicians. Annual is exactly monthly × 12 × 0.90 (₱43,189.20 / ₱75,589.20 / ₱107,989.20). — `plans.py`
- 1 branch included. Each additional branch is ₱2,000/month or ₱21,600/year on every tier. — `plans.py`
- The clinician limit is shared across all branches and a clinician counts once, however many branches they work at. Archived and inactive practitioners still count until permanently deleted. The Owner, Branch Managers and staff without the practitioner role are unlimited. — `services.get_clinician_allocations_for_clinic` The limit checks when creating or editing staff or assigning a clinic count the same way (1 seat only when a user newly becomes a practitioner; adding, changing or removing clinics costs none). Superseded (2026-10-23): those checks counted one seat per clinic and refused clinic changes at the limit; see the CHANGELOG entry "Practitioners working at several clinics". — `accounts/views.py`
- Every paid plan has a 12-month minimum term (`term_start` to `term_end`), paid monthly or annually. A payment inside a running term does not move the term. — `Subscription.activate_plan`
- Cancellation: the Owner requests it with a reason; it takes effect at `term_end`, never earlier, with no refund; access continues until then; it can be withdrawn before that date; every action is logged in `SubscriptionEvent`. Trials cannot be cancelled. Enforced lazily when the subscription is read (`apply_scheduled_cancellation`). — backend
- The frontend price list (`landing/data/pricing.ts`) is a hand-kept mirror of `plans.py` because the plans endpoint needs a login. Change both together. The AI assistant's prices are generated from `PLAN_CATALOG`.
- What the public site may promise: email and in-app support on business hours, self-service patient import, guided setup, video guides, written manual, a free live demo and free staff training on request (online, or on-site within the Negros Island Region only; scheduled in advance by emailing `support@malasakitpms.ph` via `DEMO_REQUEST_MAILTO`, no booking system). Not: phone, 24/7, account managers, free migration, certifications, or on-site training outside the region. Superseded (2026-11-06): "we will confirm the schedule and any fees" and the "no quoted training price" rule; the owner confirmed training is free, see the CHANGELOG entry "Landing page: Why Malasakit nav link, pricing copy and FAQ". Plan wording on public pages: "Full System Access Included" and "Unlimited Non-Clinical Staff Profile Accounts (Receptionists, Administrators, Managers, Finance Staff & Support Staff)", plus unlimited custom templates, unlimited appointment reminders and online and QR booking in every plan; the in-app Subscription page and Upgrade dialog keep the older "100% Full Feature Parity" and "Unlimited Owner, Branch Manager and staff accounts" wording by owner decision. Superseded (2026-10-22): "no live or on-site training", see the CHANGELOG entry "Live demo and staff training offer". The offer text lives in `landing/data/support.ts` and the AI prompt; change both together.

**Key endpoints:** `GET /api/subscription/status/`, `GET /api/subscription/plans/`, `POST /api/subscription/cancel/`, `POST /api/subscription/cancel/withdraw/`. Management command: `backfill_subscription_terms [--apply]` (dry run by default).
**Known issues:** No renewal automation (each payment is a one-off checkout). Expiry and cancellation are enforced when read, not by a scheduler. Chapter 25 screenshots in the user manual are outdated. The Contact page form does not send anything. Superseded (2026-10-21): the "1 seat per assigned branch" rule and the 2,000/2,500/3,000 add-on, see the CHANGELOG entry.

## Landing page

**Code:** `frontend/src/features/landing/` (`LandingPage.tsx`, `components/Hero.tsx`, `About.tsx`, `Features.tsx`, `WhyChoose.tsx`, `Plans.tsx`, `FAQ.tsx`; copy in `data/features.ts`, `data/whyChoose.ts`, `data/faqs.ts`, `data/pricing.ts`, `data/support.ts`); the AI assistant's instructions in `backend/apps/common/services/gemini_service.py`
**Last verified:** 2026-11-01 (home page: exact text, rotating words, accordion by mouse and keyboard, 375 px width, reduced motion; user manual: all 35 chapters opened in a browser)
**Deep dive:** [features/landing-page-revision.md](features/landing-page-revision.md) (owner's brief, claim check, open points)

**What it does:** The public home page, in this order: Navbar (About, Features, Why Malasakit, Pricing, FAQ), Hero, About, Features, Why Clinics Choose Malasakit, Plans, FAQ, Footer, plus the AI chat button. Plans ends with the custom-plan callout and a "Why Do We Require a 12-Month Commitment?" block; the FAQ has eight entries.

**Login page (2026-11-26):** a floating white card on the brand gradient with a ghost brand icon. Desktop: an inset photo panel (`assets/auth/login-hands-care.jpg`, Trust Harbor overlay) with "Clinic Management System", the headline "Designed with Empathy" ("Empathy" in Healing Mint) and the cover's support line, then five "liquid glass" tiles (Appointments, Records, Billing, Reminders, Analytics; decorative, with a cursor flashlight on hover devices; `.liquid-glass` in `index.css`); the form has the logo, "Welcome back", email, password with show/hide, "Forgot password?", "Sign in" and the register link. Under 1024 px only the form card shows. There is no "remember me" or social sign-in. Copy is hand-kept in `features/auth/Login.tsx`. **Open:** the photo licence is unconfirmed; confirm before deploying. Superseded (2026-11-26): the 2026-11-23 two-panel design with flat feature pills (and before that "Patient Management System"). See CHANGELOG "Sign-in page redesigned".

**Business rules:**
- Hero: "Smarter" then a rotating word (Health, Care, Clinics, Workflow), the subtext "Clinic management software built for Philippine healthcare practices.", and three buttons (Start Trial, Video Guides, User Manual). With reduced motion the word does not rotate. — `Hero.tsx`
- About: "Built by Healthcare Professionals", three value cards and a three-paragraph founding story (written as "Malasakit Systems"). No usage statistics: the "10,000 practitioners" claim was removed (see also the earlier "statistics removed" entry for the footer About page). — `About.tsx`
- Features: ten cards in `data/features.ts`; the order there is the order on the page. — `Features.tsx`
- Why Clinics Choose Malasakit: eleven items in `data/whyChoose.ts`, one open at a time. — `WhyChoose.tsx`
- Copy rules still in force (2026-10-21/22, see "Subscriptions & pricing"): say "HIPAA-aligned", never "compliant" or certified; support is email and in-app on business hours; no 24/7, phone or account-manager claims. The 2026-11-01 owner copy has two lines that sit at the edge of these rules: "responsive assistance when you need it" and "receive low-stock alerts". They were published as the owner wrote them; see the open points in the deep dive.
- The AI assistant's feature list and this copy are separate texts. Change both together.
- **User Manual** (`/user-manual`): 35 chapters in 12 parts. Chapter ids are permanent URL keys and chapter numbers are display-only (ADR-009). Screenshots are demo-data WebP files under `assets/manual/Chapter N/`, never real clinic or patient data. Each new chapter describes only what the code does; where a client request has no matching feature the chapter says so (for example no low-stock reminders, no single audit log, only Occupancy has a branch filter). Full chapter map, conventions, how screenshots are made and the list of product gaps: [features/user-manual.md](features/user-manual.md).

**Known issues:** Manual chapter 29 still describes the older case-package billing fields; about 127 older manual screenshots were not audited. The in-app Subscription page and Upgrade dialog (and manual Chapter 33) still use the older plan wording. The `/pricing` page's own small FAQ still says "100% of the features" and "unlimited Owner, Branch Manager and Staff accounts". The footer About page (`footer-pages/Company/About.tsx`) has its own founding story. The Features bottom line still says "practice".

## Roles & permissions (Owner / Branch Manager)

**Code:** `backend/apps/accounts/` (`models.py` feature keys and defaults, `utils/rbac.py`, `views.py` `PermissionGroupViewSet`, `serializers.py`), `backend/apps/appointments/views.py` (`DiaryBranchScopeMixin`), `frontend/src/features/setup/pages/users/Permissions.tsx`, `features/appointments/Diary.tsx`
**Last verified:** 2026-10-23 (backend tests and isolated browser check; see CHANGELOG "Client feedback on access and branch assignment"). The Practitioner clinics rule was re-verified 2026-11-10 (backend tests and an isolated browser check as Owner; Branch Manager screens by backend tests only). Only the Owner, Branch Manager and the Practitioner clinics rule were reviewed; other roles are not documented here.

**Naming (2026-10-22):** the clinic owner is the **Owner** (code `OWNER`) and the branch-level role is the **Branch Manager** (code `BRANCH_MANAGER`). Never "Admin", "Administrator", "Admin Assistant" or "Manager" for these roles, in the UI, messages, emails, the manual or the AI assistant. Code helpers: `User.is_owner`, `User.is_branch_manager`; role constants and legacy aliases live in `backend/apps/accounts/roles.py` and `frontend/src/lib/roles.ts`. Superseded (2026-10-22): the codes `ADMIN` and `ADMIN_ASSISTANT` and the permission-group templates `MANAGER` and `ADMIN_ASSISTANT` (merged into `BRANCH_MANAGER`); see the CHANGELOG entry "Rename roles". The old codes are still accepted as input during a transition period, are converted on read (a row not migrated yet still behaves as Owner / Branch Manager) and are never returned. Deliberately kept: the owner-registration API paths (`register-admin`, `send-admin-otp`, `verify-admin-otp`), the plans API field `unlimited_admins` and the "System Admin" label on support tickets.

**What it does:** Each user has roles and a permission group (none / view / edit per feature key). Branch Managers work in their assigned branches; the Owner can let a Branch Manager open other branches' Diary.

**Business rules:**
- The Owner (role code `OWNER`) has full access to everything and every branch. — backend (`has_feature_permission`, `get_allowed_branches` return all)
- **Branch Manager clinics (2026-10-22):** a Branch Manager manages the clinics whose `UserBranchAccess` row has `is_managed=True`; practitioner / staff assignment rows are not management. A Branch Manager can manage **any number** of clinics (e.g. Branch Manager 1 → Clinic 1 + 2, Branch Manager 2 → Clinic 3). **No clinic may have two Branch Managers**: enforced by the database constraint `one_branch_manager_per_clinic` and by one shared check (`validate_branches_free_for_manager`) on every path that assigns managers (user create/update, `PUT /users/{id}/roles/`), which names the current manager. Removing the role or archiving the user frees their clinics; a deactivated user keeps them. Only the Owner changes who manages which clinic. Superseded (2026-10-22): "A Branch Manager's branches are all their `UserBranchAccess` rows, one manager per branch checked only on user save". — backend
- **Staff (Rule 2):** a Branch Manager always has Edit on Staff Management and Setup – Users, whatever their permission group says (the Owner configures everything else). They create staff in **any clinic they manage** (default: their primary clinic), can move staff between their own clinics, and never place or move staff into a clinic they do not manage. They cannot create or assign Owner / Branch Manager roles, cannot edit another Branch Manager, cannot change which clinics anyone manages (themselves included), and cannot give anyone (or themselves) the Owner group or change their own group. — backend (`has_feature_permission`, `UserSerializer`, `UserViewSet`), frontend (`usePermissions`, staff form)
- **Permission Groups screen (2026-10-23):** left list of groups, right pane with the selected group's summary and a card per feature area. Each row reads "<audience> can: [level]" (e.g. "Your branch managers can: Edit"), where the level pill is a dropdown (No Access / View / Edit); a card with unsaved changes shows its own Save changes / Discard strip, so each card is saved separately (search and "Changed" markers included; there is no "Set all" shortcut, each feature is set with its own dropdown). Superseded (2026-10-23): the single "Edit permissions" button and group-wide Save bar. For Branch Manager groups the Owner also sees **Branch access** inside Diary & Calendar: per Branch Manager, the clinics they manage and the other clinics they can open in the Diary (level from "Other Branches' Diary"), each with "+ Add more branch"; clinics held by another Branch Manager are unavailable. Patient access for those other clinics is the booking lookup only. — frontend (`Permissions.tsx`, `permissions/`); creating a group needs no `clinic` from the client.
- **The Owner has no permission settings:** the Owner always has full access. The Owner group is not shown on the Permissions page, cannot be changed, duplicated, deleted or assigned, a new Owner-template group cannot be created, and an Owner cannot be put in a group. The seeded Owner group stays in the database, protected. — backend (`PermissionGroupViewSet`), frontend
- (Seat counts, schedules and practitioner assignments keep using the plain branch-assignment rows; the Diary "Other Branches" setting below uses its own list.)
- **Practitioner clinics (2026-10-23):** a Practitioner works at the clinics that have an **active** assignment row (days and hours per clinic, built from the `branch_id` on each block of their combined `duty_schedule`). At each such clinic they are bookable on those hours and see that clinic's Diary, patients, cases and packages; a deactivated row grants nothing, and a Branch Manager's managed clinics never depend on `is_active`. They are **one clinician** on the plan however many clinics they have. The Owner can give any clinic of the group; a Branch Manager can add, change or remove hours only at the clinics they manage and must leave other clinics' hours as they are (a Practitioner shared with another manager stays editable by both, each for their own clinics). Hours at two clinics may not overlap on the same day (back-to-back is allowed; owner decision 2026-11-09: time overlap, not whole day, no travel gap). The backend checks the hours against **every** clinic the person works at, whichever clinic is edited, and answers 400 with a message that names the clinics, days and 12-hour times (`schedule_conflicts` carries the same as data); the three single-clinic endpoints lock the person while they check. The Permissions panel shows "Already works at" and a live "Schedule Conflict" box (Save disabled); the Staff form uses the same wording. **Adding a clinic through Add Staff with an existing practitioner's email** loads their current hours at every clinic and sends only the hours (name, roles and home clinic stay). Superseded (2026-11-10): the banner text "independent duty hours" and that flow sending a single clinic only. **Upcoming appointments:** shortening hours or removing a clinic that would leave future active appointments outside the hours returns 409 `SCHEDULE_AFFECTS_APPOINTMENTS`; the dialog lists date, 12-hour time and clinic (no patient details); "Save anyway" saves and no appointment is cancelled, moved or reassigned. Add Staff warns (never blocks) when a new practitioner has the same first and last name as an existing one, with "Use this account". Set from **Permissions → Practitioner group → Diary & Calendar → "Clinics for Practitioners"** (add, change hours, remove; never the last clinic) or the Staff form's schedule; both save through `PATCH /api/users/{id}/` with `duty_schedule`. Only Practitioners for now. — backend (`accounts/utils/schedule.py`, `UserSerializer._validate_duty_schedule`, `rbac.get_assigned_branch_ids`, `UserViewSet.assign_branch` / `update_branch_assignment` / `deactivate_branch_assignment` / `practitioner_matches`), frontend (`permissions/PractitionerBranchPanel.tsx`, `permissions/ScheduleImpactDialog.tsx`, `CreateStaffAccountModal.tsx`). Hours are changed only through these paths; `/api/practitioners/` and `/api/practitioner-schedules/` no longer write them. Diary "All branches" hours come from the active clinic rows. `manage.py report_practitioner_schedule_conflicts` is a read-only report of overlaps, profile drift and same-name accounts.
- **"Other Branches' Diary"** (feature key `diary_other_branches`, default None): None = own branches only; View = may open the branches the Owner picked for that Branch Manager (Staff Management → Branch Manager's form) read-only; Edit = also book, move, cancel and add blocks/notes there. The branch list is `User.extra_diary_branches`; only the Owner can set it, only Branch Managers keep one. — backend (`rbac.get_diary_branch_ids`, `DiaryBranchScopeMixin`) and frontend
- Reads in the Diary use the read list; unsafe methods (update, delete, actions) use the write list; creating or updating into a granted branch at View level is refused. — backend
- Booking in a granted branch (Edit only): `GET /api/patients/booking-lookup/` returns that branch's patients' names, patient number, date of birth and open cases. Patient records, invoices and reports of the granted branch stay hidden. — backend
- **Permission groups (rule of 2026-10-23, revised the same day):** the Owner manages every group. A Branch Manager **always** (no "Permissions: Edit" switch needed; Superseded (2026-10-23): that switch) may manage **only the Frontdesk, Practitioner and Finance groups**, with three limits: never **above their own level** of any feature (a raised row is refused; rows already above may stay or be lowered; a duplicate is lowered to their level), only groups whose **members all work at clinics they manage** (groups are shared by the whole clinic group; otherwise the group is read-only with the reason and they Duplicate it), and `assign-user` only for their own staff. They can: change, create (those templates only), duplicate (the copy keeps the template), delete, and hand them to staff. The Branch Manager group, Read-Only and Custom groups, and the Owner group (which nobody can change) are **Owner-only**: they are not listed or opened for a Branch Manager at all (list shows only Frontdesk, Practitioner and Finance; opening another returns 404) and changing one returns 403. Nobody except the Owner may change the group they belong to; a Branch Manager cannot change another Branch Manager's group. Superseded (2026-10-23): "a Branch Manager with Permissions: Edit can edit any non-Owner group". — backend (`PermissionGroupViewSet._assert_can_manage`, `assign_user`, `UserSerializer.validate_permission_group`, constant `BRANCH_MANAGER_MANAGEABLE_TEMPLATES`), frontend (`Permissions.tsx`)
- **Custom outcome measures (2026-11-26):** creating one needs Edit on Outcome Measures; changing or deleting is for the creator, an Owner or a Branch Manager (see "Outcome measures & anatomical charts").
- Superseded (2026-10-22): "a Branch Manager can never open another branch's Diary" (now possible through the setting above).

- **Frontdesk / Finance at several clinics (2026-10-23):** set with `work_branch_ids` (Staff form "Also works at", or Permissions → group → "Clinics for staff"). A clinic widens where they work, never what they may do (their group is unchanged; Diary, patients and packages follow their active clinics) and uses no clinician seat. The first clinic is their home clinic; at least one; the Owner may use any clinic, a Branch Manager adds or removes only clinics they manage and must leave other managers' clinics as they are. Not for Practitioners (clinics come from their working hours) or Branch Managers (the Owner sets what they manage). — backend (`UserSerializer._validate_work_branches`, `_sync_work_branches`), frontend (`StaffBranchPanel.tsx`, `CreateStaffAccountModal.tsx`)
- **Who may grant access (client feedback, 2026-10-23):** only the Owner and Branch Managers create staff, change clinics or assign groups; role changes are Owner only; clinicians and staff never. A Branch Manager grants access only to the clinics they manage and never above their own level. Clinician availability per clinic and day is set by the Owner or a Branch Manager (no self-service).

**Key endpoints:** `/api/permission-groups/` (+ `duplicate/`), `GET /api/patients/booking-lookup/`, `PATCH /api/users/<id>/` with `extra_diary_branch_ids` (Owner only) or `work_branch_ids` (Frontdesk / Finance).
**Known issues (security review 2026-10-31, Proposed fixes, not built):** logging out (button or inactivity timeout) clears the browser only and does not blacklist the refresh token, so it stays valid for up to 7 days; the 10-hour inactivity and close-browser logouts are enforced only in the browser; F6 below is still open, and because `PractitionerScheduleViewSet` is writable, any Owner can also change or delete other clinics' schedules. See the CHANGELOG entry "Security controls checklist review".
**Known issues (practitioner hours, 2026-11-10):** pending online bookings are not counted in the appointment warning; two logins for one person are only warned about by name, never linked; availability for a clinic where the practitioner has no row falls back to their profile hours; `/api/practitioners/` still allows DELETE and non-schedule edits to any logged-in user. See CHANGELOG "Practitioner hours across clinics".
**Known issues:** see CHANGELOG findings F5–F9 and the limitations of "Branch Manager clinics": booking into a branch the user cannot view works via the API for non-Branch Manager paths; Diary/Calendar/Appointments "View" is not enforced as read-only in a user's own branch (frontend or backend); two appointment viewsets return all clinics' rows to any Owner; manager branch assignment is not checked against the clinic group; a Branch Manager with only `clinic_branch` sees no patients.

