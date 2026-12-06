# Print authentication test plan

**Status:** Release 1 tests written and run locally (2026-12-05); results in [section 9](#9-release-1-results-2026-12-05). The Release 2 tests (PT-01 inverted, PT-02, PT-05, PS-03) are not written yet. Superseded (2026-12-05): "Proposed (planning only)".
**Date:** 2026-12-05
**Goes with:** [Print URL token remediation plan](PRINT_URL_TOKEN_REMEDIATION_PLAN.md) (chunk numbers below refer to it)

Fixtures are synthetic only: no real names, contacts, clinical text or tokens. Tests generate tokens in-process and never print or log them.

---

## 1. Scope

**In scope:**
- Endpoints: `GET /api/clinical-templates/notes/{id}/print_note_html/`, `GET /api/clinical-templates/notes/{id}/print_note/`, `GET /api/invoices/{id}/print/` and `GET /api/invoices/{id}/download-pdf/`.
- Screens: the note editor's Print, the invoice print preview (Invoices, a client's invoices, the appointment view), the workspace note print (`PrintNoteModal`) and the appointment's note print (`ViewClinicalNoteModal`).

**Not in scope:** token lifetime and revocation, WebSockets (already covered by `apps/messages/test_presence_socket.py`), public link tokens.

## 2. Test layers

| Layer | Tool | Where |
|---|---|---|
| Backend API | Django `APITestCase` with JWT headers | Built as `backend/apps/clinical_templates/test_note_print.py`, `backend/apps/billing/test_invoice_print.py` and `backend/apps/common/test_print_security.py` (section 9.1). Superseded (2026-12-05): the planned names `test_print_auth.py` |
| Static guards | Django test that reads repository files (as in `apps/common/test_logging_privacy.py`) | Same files |
| Browser | Production frontend build served by `vite preview` against a backend on a scratch copy of the database, driven by headless Chromium over the DevTools protocol (the method used in the Phase 0 check), plus manual checks in each clinic browser | Scratchpad scripts, not kept in the repository |

Superseded (2026-12-05): ~~The frontend has no unit test framework (`package.json` has only `build`, `lint`, `dev` and `preview`). Frontend behaviour is checked in the browser layer, plus `npm run build` and `npm run lint`.~~ The frontend now has `npm test`: Node's built-in test runner, loading the real modules through Vite's SSR loader with only the network replaced, and no new dependency. The first file is `frontend/tests/session-refresh.test.mjs` (section 10). Other frontend behaviour is still checked in the browser layer, plus `npm run build` and `npm run lint`.

## 3. Fixtures

| Item | Purpose |
|---|---|
| Clinic group X with branches A and B; clinic group Y | Branch and group scoping |
| Owner X; Branch Manager limited to branch A; Practitioner in branch A; a second Practitioner in branch A; Owner Y; an inactive user | Roles |
| Notes in branch A: General SOAP without a drawn chart, custom template, no template | Content and chunk 0 |
| Note in branch B; deleted note; note in an archived case | Scoping |
| Note whose text contains `<script>` and `<img onerror>` markup | Escaping |
| Invoices in X/A, X/B and Y; a deleted invoice | Invoice scoping |

## 4. Test cases

**When** says which chunk the test belongs to.

### 4.1 Authentication

| ID | Test | Expected | Layer | When |
|---|---|---|---|---|
| PA-01 | Owner X prints the branch A note (`print_note_html`) with the header | 200 `text/html`; contains the fixture note's marker text | API | Chunk 1 |
| PA-02 | Owner X prints the X/A invoice with the header | 200 `text/html` | API | Chunk 1 |
| PA-03 | Owner X downloads the X/A invoice PDF with the header | 200; `application/pdf` with an `attachment` disposition and a body starting with `%PDF`. If WeasyPrint is unavailable on the machine, the documented HTML fallback, and the test says which ran | API | Chunk 1 |
| PA-04 | Expired access token in the header, on all four endpoints | 401 | API | Chunk 1 |
| PA-05 | No credentials, on all four endpoints | 401 | API | Chunk 1 |
| PA-06 | Malformed header (`Bearer not-a-token`) | 401 | API | Chunk 1 |
| PA-07 | Refresh token presented as an access token | 401 | API | Chunk 1 |
| PA-08 | Valid token of a user deactivated after issue | 401 | API | Chunk 1 |

### 4.2 Authorization

These pin today's rules; none of them may change.

| ID | Test | Expected | Layer | When |
|---|---|---|---|---|
| PZ-01 | Branch Manager (A) prints the branch B note | 404 | API | Chunk 1 |
| PZ-02 | Owner Y prints any group X note | 404 | API | Chunk 1 |
| PZ-03 | Deleted note; note in an archived case | 404 | API | Chunk 1 |
| PZ-04 | Practitioner in A prints another practitioner's note in A | 200 (today's rule is branch scope, not authorship) | API | Chunk 1 |
| PZ-05 | Owner X prints the Y invoice | 404 | API | Chunk 1 |
| PZ-06 | Branch Manager (A) prints the X/B invoice | 200 (today's invoice scope is the whole clinic group; recorded, not changed) | API | Chunk 1 |
| PZ-07 | Deleted invoice | 404 | API | Chunk 1 |

### 4.3 Token exposure

| ID | Test | Expected | Layer | When |
|---|---|---|---|---|
| PT-01 | `?token=<valid access token>` with no header, on `print_note_html`, invoice `print` and `download-pdf` | **Before chunk 4: 200 (characterisation). After chunk 4: 401** | API | Chunks 1 and 4 |
| PT-02 | Valid header plus `?token=` holding a valid, expired or garbage value | 200; the parameter has no effect | API | Chunk 4 |
| PT-03 | Every 401 above | Body and headers do not contain the token value | API | Chunk 1 |
| PT-04 | Requests carrying a token in the URL or header, with a capturing handler on the root, `django` and `apps` loggers | No log record contains the token value | API | Chunk 1 |
| PT-05 | Static guard: no `QueryParamJWTAuthentication` and no `query_params.get('token')` under `backend/apps`; no frontend source builds a URL with `token=` from a stored token | No match | Static | Chunk 4 |
| PT-06 | Response headers of the four endpoints | `Cache-Control` contains `no-store` and `private`; `Referrer-Policy: no-referrer`; `X-Content-Type-Options: nosniff` still present | API | Chunk 2 |
| PT-07 | Rendered HTML of the General SOAP note without a chart, and of an invoice | No relative `src` or `href`; every image is absolute `https:`/`http:` or `data:` | API | Chunk 2 |
| PT-08 | Browser: print a note from the editor, recording the network log | No request URL contains `token=`; no request carries a `Referer` containing `token=` | Browser | Chunk 3 |
| PT-09 | Browser: after printing, list open tabs and the tab's navigation history | No URL contains `token=` | Browser | Chunk 3 |
| PT-10 | Manual: print preview with the browser's headers and footers on | The footer shows no token (the app address only) | Manual, each clinic browser | Chunk 3 |

### 4.4 Functional regression

| ID | Test | Expected | Layer | When |
|---|---|---|---|---|
| PF-01 | Normalised HTML of `print_note_html` for each fixture note, compared with a snapshot taken in chunk 1 | Identical, except the chart image URL becoming absolute | API | Chunks 1 and 2 |
| PF-02 | Normalised invoice print HTML compared with its chunk 1 snapshot (generated dates masked) | Identical | API | Chunks 1 and 2 |
| PF-03 | PDF download | Same disposition and filename pattern; valid PDF | API | Chunks 1 and 2 |
| PF-04 | Print notes with a custom template and with no template | 200 for both endpoints; `test_print_note_displays_creator` passes | API | Chunk 0 |
| PF-05 | Browser: editor Print shows the preview; its Print button opens the print dialog; the page matches today's new-tab rendering (side-by-side screenshots: A4, margins, logo, chart, signature block) | Same document | Browser | Chunk 3 |
| PF-06 | Browser: invoice preview on the three screens; workspace note print (PDF); appointment note print | Unchanged | Browser | Chunk 3 |
| PF-07 | Browser: expired access token with a valid refresh token; then both expired | The preview loads after the silent refresh; then the user is sent to sign-in (existing behaviour) | Browser | Chunk 3 |
| PF-08 | Browser: print an out-of-scope note (404) and a note that fails on the server (500, simulated) | An in-app message; no blank tab and no raw JSON | Browser | Chunk 3 |
| PF-09 | Session refresh follow-up (2026-12-05): refresh refused (400/401 or no access token), network failure, server error, repeated 401 | Refused: sign-in page, tokens cleared, original 401 returned. Network or server: still signed in, retryable message. One refresh and one retry at most. No error carries the refresh token | Frontend tests and browser | Follow-up |
| PF-10 | Session refresh follow-up: several requests meet an expired token at once (a client page loading); a late 401; another tab rotated first | One refresh; every request retried with the new token; still signed in | Frontend tests and browser | Follow-up |
| PF-11 | Session refresh follow-up: three refreshes in a row | Each refresh stores the rotated refresh token; each succeeds; still signed in | Frontend tests and browser | Follow-up |

### 4.5 Security regression

| ID | Test | Expected | Layer | When |
|---|---|---|---|---|
| PS-01 | Direct navigation to each print URL with no credentials | 401 | API | Chunk 1 |
| PS-02 | Change the id in the URL to an out-of-scope note or invoice, with a valid header | 404 | API | Chunk 1 |
| PS-03 | Reuse a print URL with `?token=` captured before chunk 4 | 401 after chunk 4 | API | Chunk 4 |
| PS-04 | User A's valid token against user B's out-of-scope records | 404; scope follows the token's user only | API | Chunk 1 |
| PS-05 | The note with script markup: backend HTML shows it escaped (`&lt;script`); in the browser the preview iframe has `sandbox` without `allow-scripts` and runs no script | Escaped; sandboxed | API and browser | Chunks 1 and 3 |
| PS-06 | Presence socket with `?token=` and `DEBUG` off | Refused (existing `test_presence_socket`) | API | Each chunk |

## 5. Additional tests required by this implementation

- **The invoice print writes:** `print_invoice` calls `invoice.update_totals()`, which saves. PF-02 must confirm totals are unchanged by printing an invoice twice. That pins existing behaviour; it does not change it.
- **Shadowed definition:** after deleting the first `print_invoice` (chunk 2), `GET /api/invoices/{id}/print/` must still resolve to the remaining action (`url_name='print'`). Check with the router's `reverse` name and a request.
- **Sandbox printing:** in each clinic browser, `contentWindow.print()` from a frame with `sandbox="allow-same-origin allow-modals"` opens the dialog (PF-05). This is assumed to work until tested.
- **Popup blockers:** not applicable to the recommended preview modal. If option A2 (new tab) is chosen instead, add a test that the tab opens on click before the fetch.

## 6. How to run

- **Backend:** one app per command, against the test database, with the shared Redis cache disabled:
  ```
  cd backend
  REDIS_URL= ./virt/bin/python manage.py test apps.clinical_templates --noinput
  REDIS_URL= ./virt/bin/python manage.py test apps.billing --noinput
  ```
  Then the full suite, one app per command. Known pre-existing failure until chunk 0: `test_print_note_displays_creator`.
- **Checks:** `python manage.py check`; `python manage.py makemigrations --check --dry-run` (expect no changes: no migrations in this work).
- **Frontend:** `npm test` (all pass); `npm run build`; `npm run lint` (compare with the baseline, 518 before Release 1 and 515 after the session refresh follow-up; no new problems in changed files).
- **Mutation check:** with the old versions of the changed files temporarily restored, the chunk 4 tests (PT-01 after, PT-05, PS-03) and the chunk 2 tests (PT-06, PT-07) must fail. Then restore the files and confirm them byte for byte (SHA-256).
- **Browser:**
  - scratch copy of the development database, `REDIS_URL=` empty, backend on a spare port;
  - production build served by `vite preview`;
  - scratch database and servers removed afterwards.

## 7. Recording results

For each chunk, record in the CHANGELOG: the exact commands, totals (run, passed, failed, skipped, errors), the per-app results, the browser checks with what was observed, and any test not run, with the reason. Do not mark the remediation **Implemented** until chunks 0–4 pass, and do not mark it **deployed** until release 2 is checked in production (remediation plan, section 9).

## 8. Exit criteria

- All tests in section 4 pass at their chunk, with PT-01 inverted after chunk 4.
- No new failures in the full backend suite; build passes; lint adds no new problems.
- PT-08 to PT-10 checked in every browser the clinics use.
- Production after release 2: `?token=` returns 401 on the three endpoints, header printing works, and Render logs show no new 5xx on print paths.

---

## 9. Release 1 results (2026-12-05)

Release 1 covers chunks 0–3 and the invoice hardening (D5). Chunk 4 (Release 2) is not built, so its tests are not written. Everything below ran locally; nothing has been deployed.

### 9.1 Test files

| File | Tests | Covers |
|---|---|---|
| `backend/apps/clinical_templates/test_note_print.py` | 33 | Template types (chunk 0, 8 tests), authentication (10), access (6), response security (9) |
| `backend/apps/billing/test_invoice_print.py` | 21 | Authentication (6), access (4), content (3), response security (8) |
| `backend/apps/common/test_print_security.py` | 9 | `build_print_csp` (7) and `secure_print_response` (2); also the shared assertions (`PrintResponseAssertions`) the other two files use |

63 new tests. Tokens are generated in the test process and never printed. Fixtures are synthetic.

### 9.2 Commands and results

From `backend/`, one app per command:

| Command | Result |
|---|---|
| `REDIS_URL= ./virt/bin/python manage.py test apps.clinical_templates --noinput` | Ran 42 tests, OK. `test_print_note_displays_creator`, which failed on a clean `HEAD`, now passes (chunk 0) |
| `REDIS_URL= ./virt/bin/python manage.py test apps.billing --noinput` | Ran 27 tests, OK (rerun twice after the fix below) |
| `REDIS_URL= ./virt/bin/python manage.py test apps.common --noinput` | Ran 35 tests, OK |
| `./virt/bin/python manage.py check` | System check identified no issues (0 silenced) |
| `./virt/bin/python manage.py makemigrations --check --dry-run` | No changes detected (exit 0) |

**Full suite, one app per command:**

| App | Tests | Result |
|---|---|---|
| accounts | 165 | OK |
| appointments | 30 | OK |
| billing | 27 | 1 failure on the full-suite run (see below); 27 OK after the fix |
| clinical_templates | 42 | OK |
| common | 35 | OK |
| gateway | 49 | OK |
| letters | 27 | OK |
| messages | 4 | OK |
| outcomes | 174 | OK |
| patients | 146 | OK |
| records | 15 | OK |
| smsgateway | 22 | OK |
| subscriptions | 49 | OK |
| support | 4 | OK |
| clinics, contacts, integrations, inventory, notifications, reports | 0 | No tests |

The billing failure was `test_one_print_action_remains`, a new test. It compared the view's whole `actions` mapping, and Django REST framework adds `head` to that mapping after the first request, so the result depended on test order. The test now checks `actions['get']`. This was a defect in the test, not in the product.

**Frontend** (from `frontend/`):
- `npm run build`: passes.
- `npm run lint`: 517 problems in total (baseline 518). After the session refresh follow-up: 515 (section 10.2).
- Problems in the changed files, `HEAD` → now:
  - `PrintInvoiceModal.tsx`: 1 → 0
  - `billing.api.ts`: 2 → 2
  - `clinical-templates.api.ts`: 3 → 3
  - `NoteEditor.tsx`: 5 → 5
  - `PatientClinicalNotesPage.tsx`: 0 → 0
  - the new `PrintPreviewModal.tsx` and `printDocument.ts`: 0

### 9.3 Mutation check

**Setup.** A scratch copy of the backend was made with these files:
- the `HEAD` versions of the four changed backend files (both print views and both print templates);
- the new tests and `print_security.py`;
- `INVOICE_TEMPLATE_DEFAULT_SYSTEM_LOGO` appended to the copy's billing views, so the test module imports.

The working files were not touched. The same test commands were then run in the copy.

| App | Result on the old code |
|---|---|
| clinical_templates | Ran 42 tests, FAILED (failures=3, errors=13) |
| billing | Ran 27 tests, FAILED (failures=1, errors=4) |

**Failed on the old code:**
- **Notes (16):**
  - all 9 response-security tests: headers and policy; absolute and `https` chart address; image origins; and the escaping test, which uses a custom template and so hit the chunk 0 error first;
  - 6 of the 8 template-type tests (chunk 0 error);
  - `test_print_note_displays_creator`, which also fails on a clean `HEAD`.
- **Invoices (5):** the four header and policy tests, and the fixed `download-pdf` error message.

**Passed on the old code:** these describe behaviour that already existed, so they must pass on both versions.
- **Notes (18):** the authentication (10) and access (6) tests, and the General SOAP and system-template tests.
- **Invoices (16):**
  - the authentication (6), access (4) and content (3) tests;
  - the escaping test;
  - the template-logo test;
  - `test_one_print_action_remains`: the live action was already the second definition.

The chunk 4 part of the mutation check (section 6) belongs to Release 2.

### 9.4 Results by test

| ID | Result | Evidence |
|---|---|---|
| PA-01 | Pass | `NotePrintAuthenticationTest.test_valid_access_token_in_header` (both note endpoints). Content: `NotePrintTemplateTypesTest` |
| PA-02 | Pass | `InvoicePrintAuthenticationTest.test_valid_access_token_in_header`. Content: `test_print_html_holds_the_invoice` |
| PA-03 | Pass | `test_pdf_download`. WeasyPrint 63.1 loads under Django on this machine, so the PDF branch ran: `application/pdf`, a body starting `%PDF`, and `attachment; filename="Invoice_<number>.pdf"`. The test's HTML-fallback branch did not run. On a machine without WeasyPrint the test would fail, because the fallback itself is broken (remediation plan, 11.5) |
| PA-04 to PA-07 | Pass | Notes: `test_expired_token`, `test_missing_token`, `test_invalid_token`, `test_refresh_token_is_not_an_access_token` (both endpoints). Invoices: `test_missing_invalid_expired_and_refresh_tokens` (`print` and `download-pdf`) |
| PA-08 | Pass | `test_token_of_deactivated_user`: both note endpoints, and invoice `print` |
| PZ-01 | Pass | `test_branch_manager_limited_to_their_branch`, `test_practitioner_cannot_print_another_branch`. Every note access test also checks that both endpoints give the same status |
| PZ-02 | Pass | `test_other_clinic_group_cannot_print` |
| PZ-03 | Pass | `test_deleted_and_archived_case_notes_are_not_printable` |
| PZ-04 | Pass (rule recorded) | `test_practitioner_prints_any_note_in_their_branch` |
| PZ-05 | Pass | `test_other_clinic_group_cannot_print_or_download`, in both directions, on `print` and `download-pdf` |
| PZ-06 | Pass (rule recorded) | `test_branch_staff_scope_is_the_clinic_group`: a Branch Manager and a Practitioner of one branch can print another branch's invoice |
| PZ-07 | Pass | `test_deleted_invoice` |
| PT-01 | Pass (Release 1: 200) | `test_legacy_query_token_still_accepted_in_release_1` on `print_note_html`, invoice `print` and `download-pdf`. The JSON `print_note` never accepted `?token=` and still returns 401. Invalid, expired and refresh tokens in `?token=` return 401 (`test_legacy_query_token_rejects_bad_tokens`). Release 2 inverts this test |
| PT-02 | Not run | Release 2 |
| PT-03 | Pass | `test_rejections_do_not_echo_the_token`. Notes: body and headers, token in the header or in `?token=`. Invoices: body |
| PT-04 | Pass | `test_tokens_are_not_logged`: a handler on the root, `django`, `django.request`, `django.server` and `apps` loggers saw neither a valid nor an expired token |
| PT-05 | Not run | Release 2 |
| PT-06 | Pass | Notes: `test_html_headers_and_policy`, `test_json_used_by_the_in_app_note_view_is_not_cached`. Invoices: `test_print_headers_and_policy`, `test_pdf_is_not_cached_and_has_no_page_policy`. Legacy token: both `test_legacy_query_token_response_is_hardened_too` tests. Also checked by these tests: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`, and that the `<meta>` policy equals the header without `frame-ancestors` |
| PT-07 | Pass | `assert_no_relative_asset_addresses` on the note and the invoice; `test_default_body_chart_is_an_absolute_address_on_this_backend`; `test_default_body_chart_follows_https_behind_the_proxy` |
| PT-08 | Pass (Chrome, Brave, Firefox) | The `print_note_html` request carries `Authorization`. No request address and no `Referer` contains `token=`. Image requests from the preview are sent with no `Referer` |
| PT-09 | Partly checked | The preview opens no tab or window, and the frame's address is `about:srcdoc`. The app tab's navigation history was not checked separately: the preview does not navigate |
| PT-10 | Not done | Needs a person at the real print dialog with headers and footers on (deployment checklist, 3.5) |
| PF-01, PF-02 | Not built as snapshots | Instead (remediation plan, 11.4): the template diffs are only the two `<meta>` tags and a comment; content assertions; the mutation check (9.3) |
| PF-03 | Pass | `test_pdf_download` (disposition, filename pattern, `%PDF`) |
| PF-04 | Pass | `NotePrintTemplateTypesTest` (General SOAP, system, custom with and without a drawn chart, deleted template, content outside the template, creator and practitioner) and `test_print_note_displays_creator`. Browser: a custom-template note prints in Chrome, Brave and Firefox |
| PF-05 | Partly checked | The editor's Print opens the preview. The Print button and Ctrl/Cmd+P call the frame's `print()`: `beforeprint` fired on the frame's document only (Chrome, Brave, Firefox). The real dialog and paper output were not inspected (headless browsers). Side-by-side screenshots with the old new-tab page were not taken |
| PF-06 | Partly checked | The invoice preview from a client's Invoices tab was checked in Chrome, Brave and Firefox (9.5). Not driven in the browser: the appointment view (same component and props), the workspace note print (`PrintNoteModal`) and the appointment note print (`ViewClinicalNoteModal`). The last two are unchanged in Release 1 apart from the never-cache headers on `print_note` |
| PF-07 | Pass, with a known defect. **Superseded (2026-12-05): Pass (section 10)** | Expired access token and a valid refresh token: 401, refresh 200, retry 200. Because of the axios 1.13.3 defect (remediation plan, 11.6), the first attempt shows "The print preview could not be displayed. Please try again." and **Try again** loads the note. With both tokens expired, the user is sent to `/login` and the access token is cleared. Chrome and Brave. After the follow-up fix, the first attempt loads the note and the invoice, in Chrome, Brave and Firefox |
| PF-08 | Pass | Simulated 403, 404, 500, 502, a malformed 200 and a network failure. Each shows a fixed message and no server text. **Try again** appears only for 500, 502, malformed and network, and recovers. Chrome and Brave |
| PS-01, PS-02, PS-04 | Pass | The authentication and access tests above. Scope follows the token's user |
| PS-03 | Not run | Release 2 |
| PS-05 | Pass | API: `test_script_markup_in_a_note_is_printed_as_text`, `test_script_markup_in_an_invoice_is_printed_as_text` (escaped). Browser: see 9.5 |
| PS-06 | Pass | `apps.messages`: Ran 4 tests, OK |

**Section 5 items:**
- Printing writes the invoice: `test_printing_does_not_change_totals` passes (two prints, totals unchanged).
- Shadowed definition: `test_one_print_action_remains`.
- Printing from the sandboxed frame reached the frame in all three browsers, but the dialog itself was not observed.
- Popup blockers: not applicable.

### 9.5 Browser checks

**Setup:**
- A scratch copy of the development database:
  - names of people and clinics anonymised by script;
  - synthetic notes added for the long-document and script cases.
- `REDIS_URL=` empty; the backend on a spare port.
- The production frontend build served by `vite preview`.
- The scratch database, servers, screenshots and scripts were removed afterwards.

| Browser | Version | Driven by | Checked |
|---|---|---|---|
| Chrome for Testing | 158.0.8127.18 | Headless, DevTools protocol | Everything in the list below |
| Brave | 1.100.62 (Chromium 158.0.8127.108) | Headless, DevTools protocol | Same as Chrome; same results |
| Firefox Developer Edition | 162.0 | Headless, WebDriver BiDi | General SOAP preview, Escape from inside the document, custom-template and long notes, injected scripts, invoice, legacy `?token=` page, Print |
| Safari | 27.2 | Not tested | Remote automation is not enabled on this Mac, so no session could start |
| Microsoft Edge | — | Not tested | Not installed |

**What was checked:**
- **General SOAP note.** The preview opens with the title "Print Preview". The frame has `sandbox="allow-same-origin allow-modals"`, no `src`, address `about:srcdoc`, the `<meta>` policy and the `<meta>` referrer. The body chart loads and its request has no `Referer`.
- **Print.** `beforeprint` fires on the frame's document, not the app page. Ctrl+P and Cmd+P work with focus in the dialog and in the document (Chrome; four combinations).
- **Closing.**
  - Escape, the close button and the backdrop each close the preview (Firefox: Escape only).
  - Focus returns to the Print button.
  - No frame is left behind.
  - Reopening fetches the note again.
- **Long note.** The frame height equals the document height (12,114 px in Chromium, 12,116 px in Firefox). The end of the content is reachable by scrolling.
- **Phone width.** At 390 × 844 the preview fills the screen (Chrome, Brave).
- **Invoice.**
  - Renders with Inter loaded from Google Fonts and the clinic logo.
  - The system logo at `https://malasakit-webservice.onrender.com/...` did not load. That host returned 503 from this machine, which Chromium reports as `ERR_BLOCKED_BY_ORB` and Firefox as a network error. It was not blocked by the policy.
- **Injected scripts (PS-05).**
  - **Payload.** A payload was inserted into the preview's HTML: an inline script, `<img onerror>`, `<svg onload>`, a nested frame, a `javascript:` link, a form and an external script. This simulates server escaping being bypassed.
  - **With the sandbox and the `<meta>` policy:**
    - nothing ran in any browser;
    - the console shows the policy blocking the script and image;
    - Firefox made no request to the injected addresses;
    - Chrome's network log lists the injected image address, and its console reports the policy blocking that image (the script recorded the address, not the outcome).
  - **With the sandbox only, no policy:**
    - nothing ran either;
    - the browsers still requested the injected image;
    - Chrome also requested the external script.
  - **Control.** An unsandboxed frame with the same payload did run it, which shows the detection works.
- **Error states and session expiry:** see PF-07 and PF-08.
- **Legacy `?token=` page** (what an old cached frontend opens): 200 with the new headers (`no-store`, `private`, `no-referrer`, `script-src 'none'`, `X-Frame-Options: DENY`). The chart loads and its request has no `Referer`, so the token in the page's address no longer travels to image requests.

### 9.6 Not tested

- **Safari and Edge.** Release 1 makes no claim for them. Check them in production if the clinics use them (deployment checklist, 3.10).
- **The real print dialog and paper or PDF output:** PF-05 and PT-10.
- **Driven in Chrome and Brave only:** error states, session expiry, phone width and the keyboard shortcuts. Firefox was not run for these. (Session expiry was later driven in Firefox too: section 10.4.)
- **Not driven in the browser:** the appointment view's invoice print, the workspace note print and the appointment note print.
- **Real phones and tablets.** Only a phone-sized viewport was used.
- **Production checks:** deployment checklist, sections 3 and 4.

---

## 10. Session refresh follow-up results (2026-12-05)

The follow-up fixed the first preview failing after a silent refresh, plus three refresh-flow defects found with it (remediation plan, 11.7). Only `frontend/src/lib/axios.ts` changed in the product. Everything ran locally; nothing has been committed or deployed.

### 10.1 Test file

`frontend/tests/session-refresh.test.mjs`, 21 tests.

- **How it works:**
  - Node's built-in runner loads the real `lib/axios.ts`, `components/print/printDocument.ts`, `getPrintNoteHtml` and `billingApi.printHtml` through Vite's SSR loader.
  - A fake axios adapter imitates the backend: placeholder tokens, refresh rotation, blacklisting, and failure modes (network, server error, no access token, delay).
  - `react-hot-toast` is stubbed so its calls can be checked.
  - A guard fails any test that sends more than 50 requests (a loop).
  - Tokens are placeholders such as `access-2`; no real token is used.

| Group | Tests | What they check |
|---|---|---|
| Normal preview | 2 | Note and invoice preview with a valid token; token in the header, never in the address |
| Silent refresh | 3 | Expired token → one refresh → the first note preview attempt succeeds; the same for the invoice; the rotated refresh token is stored in `localStorage` and the persisted store, and a second refresh works |
| Refresh failures | 7 | Refused refresh → sign-in page, one request, no retry; answer without an access token → refused, never `Bearer undefined`; network failure → network error, still signed in, recovers; server error → server error, still signed in; no error carries the refresh token; repeated 401 → one refresh, two requests; no refresh token stored → unchanged |
| Concurrent requests | 3 | Five parallel requests → one refresh, all retried with the new token; a late 401 → retried without a second refresh; another tab rotated first → no sign-out |
| Regression | 6 | JSON responses and role normalisation; JSON after a refresh is the real response; 403, 404 and 500 pass through with no refresh; subscription 403 notice still shown; no token → no `Authorization` header; closing the preview during a refresh cancels it, and the refresh still completes |

### 10.2 Commands and results

| Command (from `frontend/` unless stated) | Result |
|---|---|
| `npm test` | tests 21, pass 21, fail 0 (about 1.4 s) |
| `npm run build` | Passes (`tsc -b` and `vite build`) |
| `npm run lint` | 515 problems (517 after Release 1); `lib/axios.ts` 2 → 0 |
| `npx eslint src/lib/axios.ts tests/` | No problems |
| Backend, from `backend/`: `REDIS_URL= ./virt/bin/python manage.py test apps.clinical_templates --noinput` | Ran 42 tests, OK (backend unchanged; rerun as a regression check) |
| `REDIS_URL= ./virt/bin/python manage.py test apps.billing --noinput` | Ran 27 tests, OK |
| `REDIS_URL= ./virt/bin/python manage.py test apps.accounts --noinput` | Ran 165 tests, OK (sign-in, token refresh and roles) |

### 10.3 Mutation check

The same test file was run in a scratch copy of `frontend/` against other versions of `lib/axios.ts`. The working file was not touched.

| `lib/axios.ts` version | Pass | Fail | Failing tests |
|---|---|---|---|
| `HEAD` | 10 | 11 | Both first-attempt previews after a refresh; rotated token stored; no access token in the answer; network failure; server error; refresh token in errors; the three concurrency tests; JSON after a refresh |
| `HEAD` plus `synchronous: true` only | 13 | 8 | Rotated token stored; no access token in the answer; network failure; server error; refresh token in errors; the three concurrency tests |
| The fix without `synchronous: true` | 13 | 8 | Both first-attempt previews after a refresh; rotated token stored; network failure; the three concurrency tests; JSON after a refresh |
| The fix | 21 | 0 | — |

Neither half alone is enough: the flag fixes the lost response, and the refresh changes fix rotation, concurrency and failure handling.

### 10.4 Browser checks

**Setup:**
- A scratch copy of the development database, names anonymised by script.
- The backend on a spare port with `REDIS_URL=` empty.
- Two production builds served by `vite preview`: the fix, and `HEAD` (built in a scratch copy with the `HEAD` `lib/axios.ts`).
- An expired access token was made by the check script for the signed-in user, so the next request got a 401. The network failure was made by failing the refresh request in the browser (DevTools `Fetch.failRequest` in Chromium; WebDriver BiDi `network.failRequest` in Firefox). The refused refresh used an invalid refresh token, which the backend answers with 401. (A blacklisted token was refused the same way in the `HEAD` run of two expiries in a row, and the unit test for a refused refresh uses a blacklisted token.)
- The scratch database, servers, builds and scripts were removed afterwards.

| Browser | Version | Driven by | Builds |
|---|---|---|---|
| Chrome for Testing | 158.0.8127.18 | Headless, DevTools protocol | `HEAD` and the fix |
| Brave | 1.100.62 (Chromium 158.0.8127.108) | Headless, DevTools protocol | The fix |
| Firefox Developer Edition | 162.0 | Headless, WebDriver BiDi | `HEAD` (two scenarios) and the fix |
| Safari | — | Not tested | — |
| Microsoft Edge | — | Not tested | — |

**Results with the fix** (the same in Chrome, Brave and Firefox):

| Scenario | Result |
|---|---|
| Note preview, valid token | Opens; one request with the header |
| Note preview after an expired access token | 401 → refresh 200 → retry 200; opens on the **first** attempt; both tokens replaced and stored in sync; still signed in |
| Invoice preview after an expired access token | The same |
| Three expiries and refreshes in a row | Each refresh 200 and rotated; each preview opens first time; still signed in |
| A client's page loading with an expired token (about 21 API requests) | 10 requests got 401; **one** refresh; every request then succeeded; still signed in |
| Network failure during the refresh | "Malasakit could not reach the server. Check your connection and try again." with Try again; still signed in; Try again opens the note |
| Refresh refused (invalid refresh token, 401) | Sent to `/login`; tokens cleared; no retry |
| Sign out, then sign in | Works |
| Token in any request address or `Referer` | None |

**Results with `HEAD`** (the defect, for comparison):

| Scenario | Chrome | Firefox |
|---|---|---|
| Note preview after an expired access token | "The print preview could not be displayed. Please try again." on the first attempt; refresh token not rotated | The same |
| Invoice preview after an expired access token | The same message | Not run |
| Two expiries in a row | Second refresh refused (401) → signed out | Not run |
| A client's page loading with an expired token | 16 requests got 401; 10 refreshes (4 accepted, 6 refused); signed out | 13 got 401; 10 refresh attempts (2 accepted, 2 refused, 6 aborted); signed out |
| Network failure during the refresh | Signed out | Not run |

**Correction (2026-12-06):** "both tokens replaced and stored in sync" was true right after each refresh, but the persisted copy (`auth-storage`) stays in sync only **until the next store update**.
- Zustand keeps the sign-in tokens in memory, and the refresh does not update them.
- A later store update, such as a profile save, writes those older tokens back. From another tab this can be a refresh token that is already blacklisted.
- Reproduced in Chrome, Brave and Firefox: [authentication hardening plan](AUTHENTICATION_HARDENING_PLAN.md), 6.2, S6.
- The `access_token` and `refresh_token` keys themselves stay correct.

**Note on the Firefox run:** in the first run with the fix, three scenarios failed inside the check script's sign-in helper (the form re-rendered while it typed). A retry was added to the helper, and those three scenarios (note after refresh, consecutive refreshes, refused refresh) were rerun and passed. The other scenarios passed in the first run.

### 10.5 Not tested

- **Safari and Microsoft Edge.** No claim is made for them.
- **A real 10-hour expiry.** The expiry was produced by the script; the production check is in the deployment checklist (3.11).
- **Two tabs refreshing at the same moment.** Covered by a unit test for the case where the other tab finished first; a true race between tabs was not driven in a browser. *Superseded (2026-12-06):* driven in the authentication hardening investigation with three tabs. Results:
  - Brave: a tab signed out and emptied the shared storage in 4 of 19 rounds.
  - Chrome: 0 of 5 rounds.
  - Firefox: the server accepted all three refreshes in 7 of 8 rounds.

  See the [plan](AUTHENTICATION_HARDENING_PLAN.md), 6.2–6.3.
- **The real print dialog and printed output** (as in 9.6).

