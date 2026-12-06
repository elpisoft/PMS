# Print URL token remediation plan

**Status:** Release 1 **Implemented and tested** (2026-12-05); ~~not committed, pushed or deployed~~ **deployed 2026-12-06** (`5f561be`). Release 2 (chunk 4, removing `?token=`) **Pending**: not started, needs separate approval. What was built and the results: [section 11](#11-release-1-as-built-2026-12-05). Sections 1–10 are the plan as approved; they describe the code at commit `b24bd8b`, before Release 1.
**Date:** 2026-12-05 (plan); 2026-12-05 (Release 1 built)
**Priority:** P1 security
**Related:** [investigation (2026-12-04)](2026-12-04-print-url-token-investigation.md) · [test plan](PRINT_AUTHENTICATION_TEST_PLAN.md) · [log privacy assessment](2026-12-04-log-privacy-assessment.md)

**Evidence labels:** **Verified** = read in the code at commit `b24bd8b`. **Measured** = observed on a scratch copy of the development database on 2026-12-05 (Django test client, GET requests only; the copy was dropped afterwards). **Assumption** = not checked. **Recommendation** = proposed, not built.

This note contains no tokens, credentials, patient details or invoice numbers.

---

## 1. Summary

### The vulnerability and the fix

| | Today (verified) | Proposed |
|---|---|---|
| How a print page is authenticated | The note editor opens `…/print_note_html/?token=<access token>` in a new tab; the backend accepts the token from the URL | The app fetches the print page with the normal `Authorization` header and shows it in a sandboxed preview; the backend accepts the header only |
| What is in the URL | The user's full sign-in token: every API permission the user has, valid up to 10 hours, not revocable | Nothing secret: no URL carries a credential |
| Where the token can end up | Browser history and sync, printed footers, the `Referer` header of the page's own image request (written to the server access log), copied links | Nowhere new; the token stays in the request header, as for every other API call |
| Endpoints accepting `?token=` | Note `print_note_html`, invoice `print`, invoice `download-pdf` | None |

### Key findings

1. **One live code path** builds a token URL: `openPrintNote` (`clinical-templates.api.ts:204`). Its callers are the note editor page (`/clinical-notes/:noteId`) and `PatientClinicalNotesPage`. The page component is not imported anywhere, and no screen links to the editor route; the route is reachable only by typing or bookmarking its address. *Verified.* This corrects the earlier investigation, which assumed both were in normal use.
2. **Invoice printing already uses the header**, in three screens, through `PrintInvoiceModal`. The token version (`billingApi.print`) has had no caller since 2026-08-03. *Verified.*
3. **All three backend endpoints already work with the header** (200 with the same body as the `?token=` version). *Measured.* So the frontend can move first without any backend change.
4. **The note print page requests a same-origin image** (`/static/charts/body-chart.webp`, the empty body chart of General SOAP notes). Django's default `Referrer-Policy: same-origin` sends the full page address, token included, with that request, and Gunicorn's access log records the `Referer` field. *Verified in code and rendered output; browser behaviour follows the Referrer Policy standard; not reproduced in a browser.* This corrects the earlier investigation, which found no same-origin request for the note page.
5. **Print responses have no `Cache-Control`** and no Content Security Policy. `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin` and `Referrer-Policy: same-origin` are present. *Measured.*
6. **Pre-existing defect:** `print_note` raises an error for notes whose template is neither "General SOAP" nor a system template (`views.py:493` reads `note.template_name`, which does not exist). Both print endpoints return 500 for those notes: 3 of 36 notes in the development data. The appointment view's Print uses the same endpoint. *Measured.* This is the known failing test `test_print_note_displays_creator`.

### Recommendation

- Show the note print page in a **sandboxed preview** (option A1, section 6), fetched with the header, like the invoice preview. The invoice preview's frame had no `sandbox` before Release 1; D5 added it.
- **Retire `?token=` completely** in the following release. No transition period, because every old print URL already stops working when its token expires (at most 10 hours).
- Add `Cache-Control: no-store` and `Referrer-Policy: no-referrer` to print responses, and make the chart image URL absolute.
- No new authentication mechanism is needed.

---

## 2. Inventory of tokens in URLs

Search method: `git grep` across the repository (backend, frontend, Android, templates) for `token=`, `?token`, query-parameter reads of `token` or `access`, `searchParams.get('token')`, `window.open(`, `location.href =`, `<iframe`, `srcdoc`, `createObjectURL` and `document.write`, then each hit read in context.

### A. Full sign-in tokens in URLs (in scope)

| # | Where | What it does | Status | Evidence |
|---|---|---|---|---|
| A1 | `frontend/src/features/clinical-template/clinical-templates.api.ts:204-209` `openPrintNote` | Reads `access_token` from `localStorage`, builds `{API}/clinical-templates/notes/{id}/print_note_html/?token=…`, `window.open(url, '_blank')` | **Live code**, reachable by direct URL only (finding 1) | Verified |
| A2 | `frontend/src/features/clinical-template/pages/NoteEditor.tsx:178` | Print button → A1. Route `/clinical-notes/:noteId` (`App.tsx:344`); no in-app link found | Live, rarely reachable | Verified |
| A3 | `frontend/src/features/patients/PatientClinicalNotesPage.tsx:93` | Print → A1 | Component not imported anywhere | Verified |
| A4 | `frontend/src/features/billing/billing.api.ts:222-228` `billingApi.print` | Builds `{API}/invoices/{id}/print/?token=…` | **Dead code**: no caller since commit `a0c29d1` (2026-08-03) | Verified |
| A5 | `backend/apps/billing/authentication.py` `QueryParamJWTAuthentication` | Tries the header first, then `?token=`; any failure returns "not authenticated" (401) | Live | Verified, measured |
| A6 | `backend/apps/clinical_templates/views.py:635-657` `print_note_html` | `authentication_classes=[QueryParamJWTAuthentication]` | Live | Measured: `?token=` → 200 |
| A7 | `backend/apps/billing/views.py:747-760` `print_invoice` | Same | Live | Measured: `?token=` → 200 |
| A8 | `backend/apps/billing/views.py:762-` `download_pdf` | Same | Live endpoint; no frontend or Android caller | Measured: `?token=` → 200 PDF |
| A9 | `backend/apps/common/ws_auth.py` `JWTAuthMiddleware` | WebSockets accept `?token=` only when `DEBUG` is on | Development only; production refuses it (Phase 0 test); all five frontend sockets use the `bearer` subprotocol | Verified |

Also noted: `billing/views.py:624-637` holds an earlier `print_invoice` definition. The later one (A7) replaces it in the class, so the earlier one never runs. *Verified* (the measured `?token=` acceptance matches A7).

### B. Purpose-specific link tokens (out of scope: not sign-in credentials)

Each of these is a random value in a link sent by email or SMS. It grants one public action and no staff session. Listed for completeness; reviewing them is a separate task.

| Link | Model | Limits (verified) |
|---|---|---|
| `/client-form/:token` | `ClientFormRequest` (UUID) | `expires_at` |
| `/rebook/:token` | `RebookingLink` (UUID) | `expires_at`; one use per its docstring |
| `/confirm/:token`, `/cancel/:token` | `AppointmentConfirmToken`, `AppointmentCancelToken` (UUID) | 48-hour expiry |
| `/book/:slug`, `/portal/:token` | `PortalLink` (token or clinic slug) | `is_active`; public booking page by design |

### C. Related, but not tokens

- **Gateway devices:** the Android SMS gateway sends its device token in the `Authorization` header and its pairing token in a POST body. Neither is in a URL. *Verified.*
- **Case documents:** these open by their Cloudinary file address (`DocumentPreviewModal.tsx:120`). Cloudinary's public delivery type means anyone with the address can open the file (ARCHITECTURE, "At rest"). This is not a credential, but it is a related exposure; flagged for a separate review.
- **Defensive code to keep:** `ScrubSensitiveFilter` redacts `token=` in log messages, and Gunicorn logs paths without query strings.

---

## 3. Verified flows

### 3.1 Clinical note printing: four entry points

| Entry point | How data is fetched | Rendering | Token in URL |
|---|---|---|---|
| Clinical documentation workspace → note card → `PrintNoteModal` | Note already loaded through the API (header) | Client-side template → html2canvas + jsPDF → PDF `blob:` in a new tab, or download | No |
| Appointment → Clinical Notes tab → `ViewClinicalNoteModal` | `getPrintNote` → `GET /clinical-templates/notes/{id}/print_note/` (header) | Client-side template → blank window + `document.write` → `print()` | No |
| Note editor `/clinical-notes/:noteId` → Print | None in the app; the browser navigates | Server HTML (`print_note.html`) in a new tab | **Yes** |
| `PatientClinicalNotesPage` (not mounted) | Same as the editor | Same | **Yes** |

**Server path for `print_note_html` (verified):**

1. `QueryParamJWTAuthentication` reads the header token first; if there is none, it reads `?token=`. Only access tokens are accepted: a refresh token gives 401 (measured).
2. `IsAuthenticated` (the viewset default). No feature permission is checked for printing (existing behaviour, kept).
3. `print_note_html` calls `self.print_note(request, pk)`, which calls `self.get_object()`. That applies `ClinicalNoteViewSet.get_queryset`:
   - deleted notes are excluded;
   - a branch-restricted user sees only their allowed branches (`validate_branch_access`);
   - an unrestricted user (Owner) sees their clinic group;
   - notes of archived cases are excluded.

   An out-of-scope note gives 404.
4. The note dictionary is built, decrypting the content through the model, and rendered with `print_note.html` as `text/html`.
5. Printing writes no `ClinicalNoteAuditLog` entry: there is no "printed" action, and `print_note` creates no audit row.

### 3.2 Invoice printing and PDF download

| Entry point | How data is fetched | Rendering | Token in URL |
|---|---|---|---|
| Billing → Invoices (`Invoices.tsx:769`), client invoices page (`PatientInvoicesPage.tsx:541`), appointment view (`AppointmentView.tsx:1319`) → `PrintInvoiceModal` | `axiosInstance.get('/invoices/{id}/print/')` with the header; a 401 triggers the existing silent refresh | `<iframe srcDoc>` in a modal (no `sandbox`) → `contentWindow.print()` | No |
| `billingApi.print` | Navigation with `?token=` | New tab | Yes, but no caller |
| `download-pdf` | No caller found (frontend or Android) | — | — |

**Server path (verified):**

1. Header first, then `?token=` (A5).
2. `IsAuthenticated`.
3. `get_object()` uses `InvoiceViewSet.get_queryset`: invoices of the user's whole clinic group (all branches; not narrowed by branch access), deleted invoices excluded.
4. `_build_invoice_context` calls `invoice.update_totals()`, which **saves the invoice**: printing is a GET that writes. Existing behaviour, not changed by this plan, but it matters for caching and tests.
5. `print_invoice` renders `invoice_print.html`; `download_pdf` renders it through WeasyPrint as a PDF attachment, falling back to HTML if WeasyPrint fails.

**Conclusion:** invoice printing already meets the target design. Retiring `?token=` needs only the deletion of dead code there.

---

## 4. Measured behaviour (scratch copy, 2026-12-05)

Owner account of the note's or invoice's clinic group; tokens generated in-process and never printed.

| # | Request | Result |
|---|---|---|
| N1 | Note `print_note_html`, header | 200 `text/html` |
| N2 | Same, `?token=` | 200, identical size |
| N3 | No credentials | 401 JSON, `WWW-Authenticate: Bearer realm="api"` |
| N4 | `?token=` not a token | 401 |
| N5 / N6 | Expired token in URL / header | 401 / 401 |
| N7 | Refresh token in URL | 401 |
| N8 / N9 | Note `print_note` JSON, header / `?token=` | 200 / 401 (that endpoint never accepted URL tokens) |
| — | `print_note_html` over every note with a matching Owner | 6 × 200, 3 × 500 (finding 6) |
| I1 / I2 / I3 | Invoice `print`, header / `?token=` / none | 200 / 200 / 401 |
| I4 / I5 | `download-pdf`, header / `?token=` | 200 `application/pdf` attachment / 200 |
| — | Response bodies (all of the above) | No token value in any body |
| — | Django log records during the run (29) | No token value; only paths |

**Headers on every response:**
- Present: `Referrer-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`, `Vary: Accept, Cookie, origin`.
- Absent: `Cache-Control`, `Content-Security-Policy`.

The production-only settings (`if not DEBUG`) add SSL redirect and secure cookies, nothing that changes these headers. *Verified.*

**Resources referenced by the rendered pages:**
- Note page: no external hosts, no scripts, and one relative image (`/static/charts/body-chart.webp`) on General SOAP notes without a drawn chart.
- Invoice page: Google Fonts, the clinic logo as an absolute URL, and a default logo on the production API host. No scripts.

**Limits:**
- The Django test client skips Gunicorn and Render, so the access log was not exercised.
- No restricted user with another branch's note, and no second clinic group's invoice, exists in the development data. The scoping tests in the test plan use their own fixtures.

---

## 5. Security analysis

### 5.1 Exposure paths in the current implementation

| Path | Applies today | Evidence |
|---|---|---|
| Browser history, session restore, browser sync | Yes, for every editor print; the URL with the token stays after sign-out | Verified |
| Shared clinic computers | Same; the next user can reopen the URL, or copy the token and use it as a header, until it expires | Verified |
| Printed page and saved PDF | The note template's margins (15 mm, 20 mm bottom) leave room for the browser's header and footer, which show the page address | Assumption: check per browser |
| Server access log | Gunicorn logs paths without query strings (since 2026-04-26) but records `Referer`. The note page's same-origin chart image sends the full address as `Referer` → token in Render logs | Verified in code; not reproduced |
| Render HTTP request logs, proxies, CDN | Unknown whether query strings are kept | Unknown |
| Monitoring and analytics | None in the code (no Sentry, no analytics on the API host) | Verified |
| Referrer to third parties | The note page loads no third-party resources. The invoice page's Google Fonts request is cross-origin, so no `Referer` is sent under `same-origin` | Verified, measured |
| Extensions, security software | Can record visited URLs | General risk |
| Screenshots, copied and shared links | Yes | General risk |
| Cached pages | No `Cache-Control`; the browser may keep the page for history navigation. The page holds decrypted clinical content | Measured (header absent) |
| `window.opener` | The note opens without `noopener`, but `Cross-Origin-Opener-Policy: same-origin` on the response already cuts the link to the app | Measured; corrects the earlier note |
| Error responses | 401 bodies are generic JSON; no token echoed | Measured |
| Application logs | No token in Django log records; `ScrubSensitiveFilter` also redacts `token=` | Measured |

**Residual risk after the fix:** a token already placed in a URL stays valid **as a header credential** until it expires, even after the backend stops reading `?token=`. That window is at most 10 hours after the token was issued. Ending it at once would require rotating `SECRET_KEY`, which signs every user out and invalidates other signed values; not recommended (decision D4).

### 5.2 Security headers on print responses

| Header | Now (measured) | Recommendation | Compatibility and security notes |
|---|---|---|---|
| `Cache-Control` | Absent | `no-store, private` on `print_note`, `print_note_html`, invoice `print` and `download-pdf` (Django `patch_cache_control` or `never_cache`) | The pages carry decrypted clinical and billing data. Fetching in the app or downloading the PDF is unaffected; the content is just not kept in the HTTP cache |
| `Referrer-Policy` | `same-origin` (Django default) | `no-referrer` on the same responses | Print pages need no referrer. Defence in depth if a URL ever carries something sensitive again. The global default stays |
| `X-Content-Type-Options` | `nosniff` | Keep | Correct content types are already set |
| `X-Frame-Options` | `DENY` | Keep | The proposed design never frames the API origin: the HTML goes into `srcdoc`, which is not subject to it. A design that framed the API URL directly would be blocked, one more reason not to use it |
| `Cross-Origin-Opener-Policy` | `same-origin` | Keep | Already isolates the legacy new-tab page |
| `Content-Security-Policy` | Absent | Primary control: iframe `sandbox` without `allow-scripts` (section 6). Optional: a `<meta http-equiv="Content-Security-Policy" content="script-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">` in both print templates | A CSP **response header** would protect only direct navigation to the API page, which the new design no longer uses. Headers do not travel with HTML placed in `srcdoc` or a `blob:`; a meta tag does. The templates have no scripts (measured), so `script-src 'none'` breaks nothing; inline styles stay allowed. `frame-ancestors` cannot be set by meta (`X-Frame-Options` covers it) |

---

## 6. Remediation options

| Option | How | Credential in URL | Script isolation | Popup blockers | Experience | Fit |
|---|---|---|---|---|---|---|
| **A1. Preview modal (recommended)** | Fetch `print_note_html` with `axiosInstance` (`responseType: 'text'`), show it in `<iframe srcDoc sandbox="allow-same-origin allow-modals">`, Print button calls `contentWindow.print()` | None | Strong: the sandbox blocks scripts | Not affected | Preview, then Print (same as invoices) | Reuses the `PrintInvoiceModal` pattern already used on 3 screens |
| A2. New tab via `blob:` | Open a blank tab on click (before the fetch, to keep the user gesture), fetch, then set the tab to a `blob:` URL of the HTML; revoke it after load | None (`blob:…/uuid`, useless once revoked) | Weak: the document runs in the app's origin and could read `localStorage` if a script were ever injected; meta CSP needed | Handled by opening first | Same as today (new tab, Ctrl+P) | Fine if a new tab is preferred |
| A3. New tab via `document.write` | As `ViewClinicalNoteModal` does | None | Weak (same as A2) | Handled | Same as today | Not recommended: same origin, no sandbox |
| A4. Navigate with a header | Not possible with `window.open`; a service worker could add headers | — | — | — | — | Rejected: complex, fragile |
| B. One-time print ticket | Section 6.1 | Narrow, single-use secret | As A2 | As A2 | Same as today | Not needed: A1 covers every current workflow. Fallback only |
| C. Cookie sign-in for print pages | HttpOnly, SameSite cookie on the API host | None | — | — | Same as today | Rejected: the app (`malasakitsystems.com`) and API (`onrender.com`) are different sites, so browsers' third-party cookie limits would break it; adds CSRF handling; changes the authentication model |
| D. PDF download | `axiosInstance.get(…, {responseType: 'blob'})` → object URL → `<a download>` (pattern in `patient.api.ts:74`) | None | n/a | n/a | Same | Only if a `download-pdf` caller is added; there is none today |

**Why A1:**
- It is already proven in this codebase on three screens.
- The `sandbox` keeps any HTML injected into a note from running in the app's origin, where the tokens live. Django autoescapes both templates (no `|safe`, verified), so this is defence in depth.
- Errors appear in the app: the existing interceptor refreshes an expired token and retries, and 403, 404 and 500 show a message instead of a raw JSON tab.

**What A1 requires:** relative URLs in the fetched HTML would resolve against the app's origin, and the image would break. So the default chart image must become absolute (`request.build_absolute_uri(static('charts/body-chart.webp'))`). The invoice template already uses absolute URLs.

**To verify in each browser used by clinics:** that `print()` works from a sandboxed frame with `allow-same-origin allow-modals` (Chrome, Edge, Firefox and Safari support both tokens; *assumption until tested*).

### 6.1 One-time print ticket (specified, not recommended)

If a future workflow must navigate to a print URL, for example the Android app opening a browser:

| Property | Specification |
|---|---|
| Scope | One resource (note or invoice id) and one action (print or download), bound to the issuing user |
| Issue | `POST …/print_ticket/` with the normal header, after the same `get_object()` scoping |
| Value | `secrets.token_urlsafe(32)`; only its SHA-256 hash is stored |
| Storage | Shared cache (Redis) or a table, so any worker can validate it; never local memory |
| Expiry | 60 seconds |
| Single use | Atomic get-and-delete (cache) or `used_at` set inside a row lock (table) |
| Replay | Rejected after first use or expiry; the user and resource must match |
| Revocation | Expiry and single use; deactivating the user also blocks it |
| Logging | Never log the value; the existing filter would need a `ticket=` rule |
| Residual | It still appears in history, printed footers and `Referer`, but it is useless after one use or 60 seconds |

---

## 7. Backward compatibility and migration

| Consumer | Finding | Effect of retiring `?token=` |
|---|---|---|
| Note editor Print | Moves to A1 in the same release or earlier | None |
| `PatientClinicalNotesPage` | Not mounted; updated to the same helper so the build stays clean | None |
| `billingApi.print` | Dead | Deleted |
| Invoice screens | Header already | None |
| `download-pdf` | No caller found | Header-only from then on |
| Android app | No use of these URLs (searched) | None |
| External integrations | None in the repository. Unknown scripts cannot be ruled out; the access log does not show the authentication method | Owner to confirm (Q8) |
| Bookmarks and history | Every saved print URL embeds a token that expires within 10 hours, so bookmarks older than that already fail today | Old URLs return 401 instead of the page; nothing that works for longer than 10 hours breaks |

**Recommendation: remove immediately, not through a transition period.** A transition keeps the vulnerability open without protecting any real workflow. Do it in two small releases so that nothing breaks in between:

1. **Release 1** (backend and frontend; compatible both ways):
   - backend: fix the print error (chunk 0); add headers and the absolute image URL (chunk 2);
   - frontend: the A1 preview (chunk 3).

   The backend still accepts `?token=`, so a cached old frontend keeps working.
2. **Release 2** (backend and a frontend clean-up): stop accepting `?token=` and delete dead code (chunk 4). Deploy it once release 1 has been checked in production; it can be the same day.

The final state accepts no credential from any URL parameter.

---

## 8. Implementation chunks

Each chunk is a separate, reviewable change. Test identifiers refer to the [test plan](PRINT_AUTHENTICATION_TEST_PLAN.md).

### Chunk 0. Print endpoint error for some notes (functional prerequisite)

- **Objective:** printing works for every note, so the security change can be verified on all notes. This is a functional fix, approved separately (D2).
- **Files:** `backend/apps/clinical_templates/views.py` (`print_note`, line 493).
- **Change:** replace the `note.template_name` comparison with a check that cannot fail when the field does not exist (the template's own name is already checked on the lines above). No other logic changes.
- **Security:** none.
- **Tests:** existing `test_print_note_displays_creator` passes; PF-04.
- **Acceptance:** `print_note` and `print_note_html` return 200 for notes with a custom template and without a template.

### Chunk 1. Characterisation tests (no behaviour change)

- **Objective:** pin today's authentication, scoping and content before anything changes.
- **Files:** new `backend/apps/clinical_templates/test_print_auth.py` and `backend/apps/billing/test_print_auth.py`.
- **Change:** tests only. They include tests that assert today's `?token=` acceptance; chunk 4 inverts these.
- **Security:** synthetic fixtures only.
- **Tests:** PA-01…PA-08, PZ-01…PZ-07, PF-01…PF-03.
- **Acceptance:** all pass on the current code, one app per command.

### Chunk 2. Print response hardening (backend)

- **Objective:** no caching of print output, no referrer from print pages, and HTML that renders outside the API origin.
- **Files:** `backend/apps/clinical_templates/views.py` (`print_note`, `print_note_html`); `backend/apps/billing/views.py` (`print_invoice`, `download_pdf`; also delete the shadowed first `print_invoice`, lines 624-637); optionally both templates (meta CSP).
- **Change:**
  - `Cache-Control: no-store, private` and `Referrer-Policy: no-referrer` on the four responses;
  - the default chart image as an absolute URL;
  - optional meta CSP (D6).
- **Security:** reduces cache and referrer exposure; no authentication change.
- **Tests:** PT-06, PT-07, PF-01, PF-02.
- **Acceptance:** headers present; rendered HTML has no relative URLs; content otherwise identical.

### Chunk 3. Header-authenticated note printing (frontend)

- **Objective:** the note editor prints without a URL credential.
- **Files:**
  - `frontend/src/features/clinical-template/clinical-templates.api.ts`: replace `openPrintNote` with `getPrintNoteHtml(id)`, which fetches the HTML through `axiosInstance` with `responseType: 'text'`;
  - a print preview modal: either generalise `features/billing/components/PrintInvoiceModal.tsx` into a shared HTML print preview (D1), or add a note-specific one;
  - `features/clinical-template/pages/NoteEditor.tsx` and `features/patients/PatientClinicalNotesPage.tsx`: open the modal.
- **Change:** iframe `srcDoc` with `sandbox="allow-same-origin allow-modals"`; Print calls `contentWindow.print()`; messages for 403, 404 and 500. Add the same `sandbox` to the invoice preview (D5).
- **Security:**
  - no credential in any URL;
  - the sandbox blocks scripts;
  - 401 uses the existing silent refresh; a failed refresh signs the user out (existing behaviour). **Superseded (2026-12-05):** only a refused refresh signs the user out; a network or server failure during the refresh keeps the session and shows a retryable error (11.7);
  - error messages never include server details.
- **Tests:** PT-08…PT-10, PF-05…PF-08, PS-05.
- **Acceptance:**
  - Print in the note editor shows the same document as today and the print dialog prints it;
  - no request URL contains `token=`;
  - `npm run build` passes and `npm run lint` adds no new problems.

### Chunk 4. Retire URL tokens (backend and clean-up)

- **Objective:** no endpoint accepts a credential from the URL.
- **Files:**
  - `backend/apps/clinical_templates/views.py`: drop `authentication_classes` on `print_note_html` and the import on line 18;
  - `backend/apps/billing/views.py`: the same on `print_invoice` and `download_pdf`, and the import on line 17;
  - delete `backend/apps/billing/authentication.py`;
  - `frontend/src/features/billing/billing.api.ts`: delete `billingApi.print`.
- **Change:** the actions fall back to the project default (`JWTAuthentication`, header only).
- **Security:** ends `?token=` acceptance; the log filter's `token=` rule stays.
- **Tests:** PT-01…PT-05, PS-01…PS-04; the chunk 1 tests that asserted acceptance now assert 401.
- **Acceptance:** `?token=` alone gives 401 on all three endpoints; the header still gives 200; no `QueryParamJWTAuthentication` and no `token=` URL builder remain (static guard PT-05).

### Chunk 5. Verification and documentation

- **Objective:** prove the result end to end and record it.
- **Work:**
  - full backend suite, one app per command, with `REDIS_URL=`;
  - frontend build and lint;
  - browser check on a production build against a scratch copy (network log, history, print preview footers, error states);
  - CHANGELOG entry; FEATURES (printing); ARCHITECTURE (remove the "Print pages" row's query-token text); investigation status set to resolved after deployment.
- **Acceptance:** test plan section 7 complete, with real results recorded.

### Out of scope (listed, not planned here)

- The development-only `?token=` for WebSockets (A9).
- Sign-out not blacklisting refresh tokens, and access-token lifetime or revocation (the brief excludes token changes).
- Public Cloudinary file addresses.
- Review of the purpose-specific link tokens.
- `print_note` having no feature permission check, and invoice printing not being narrowed by branch (existing behaviour, kept and pinned by tests; separate review).
- The editor route having no in-app link.

---

## 9. Deployment, migration and rollback

| Step | What | Check |
|---|---|---|
| 1 | Release 1: backend (chunks 0 and 2) on Render, frontend (chunk 3) on Vercel, in either order | Note editor Print shows the preview; invoice previews unchanged; print responses carry the new headers |
| 2 | Watch production for a short period (owner's choice) | 401, 403 and 500 counts on print paths in Render logs (status codes only; do not copy lines) |
| 3 | Release 2: backend chunk 4, then the frontend clean-up | `?token=` returns 401; header printing works |
| 4 | Update the investigation and CHANGELOG to "Implemented / deployed" | — |

- **Rollback:** no migrations and no data changes.
  - Release 2: revert the backend commit; `?token=` acceptance returns. Only if a hidden consumer appears, and then that consumer should move to the header.
  - Release 1: revert the frontend (the old token link still works while release 2 is not deployed) and/or the backend headers independently.
- **Users:** the note editor's Print opens a preview first, then the print dialog. Nothing else changes.

---

## 10. Decisions and open questions

| # | Decision or question | Recommendation |
|---|---|---|
| D1 | A1 (sandboxed preview, like invoices) or A2 (new tab with `blob:`) | A1. **Approved 2026-12-05** |
| D2 | Include chunk 0 (print error for some notes) in this work | Yes: otherwise printing stays broken for those notes and their tests cannot pass. **Approved**, as a separate, independently tested task |
| D3 | Retire `?token=` immediately (two releases) or keep a transition period | Immediately. **Approved**: two separate releases |
| D4 | Rotate `SECRET_KEY` at deployment to end tokens already in URLs | No: at most 10 hours of residual exposure; rotation signs everyone out. **Approved: no rotation** |
| D5 | Add `sandbox` to the existing invoice preview too | Yes (one attribute; same reasoning). **Approved** |
| D6 | Meta CSP in the print templates | Optional; low cost. **Approved, strengthened**: scripts must not run inside the preview |
| D7 | One shared preview component or a note-specific one | Shared, if reviewers accept the small change to the invoice modal. **Approved**: shared component, document-specific logic kept separate |
| Q8 | Does any script or integration outside this repository call these print URLs? | Owner to confirm |
| Q9 | Which browsers and print settings do clinics use? | Needed for the footer and sandbox print checks |
| Q10 | Should the editor route stay without an in-app link? | Out of scope; noted |

---

## 11. Release 1 as built (2026-12-05)

**Status:** Implemented and tested. ~~Not committed, pushed or deployed.~~ Deployed 2026-12-06 (`5f561be`). `?token=` is still accepted (Release 2 removes it). Deployment steps: [Release 1 deployment checklist](PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md). Test results: [test plan, section 9](PRINT_AUTHENTICATION_TEST_PLAN.md#9-release-1-results-2026-12-05).

### 11.1 Chunks: implementation brief → this plan

The Release 1 brief numbered the work 0–6. This plan's chunks are 0–5.

| Brief | Plan | Built |
|---|---|---|
| 0. Print-template error | 0 | `print_note` no longer reads the non-existent `note.template_name`. "General SOAP" means the template is named "General SOAP" or is a system template; a note without a template is not General SOAP. The raw-content fallback also joins lists holding numbers (it raised `TypeError`) |
| 1. Characterisation tests | 1 | `apps/clinical_templates/test_note_print.py` and `apps/billing/test_invoice_print.py` (the plan proposed `test_print_auth.py`; renamed because they also cover content and headers) |
| 2. Secure headers | 2 | `apps/common/print_security.py`: `build_print_csp()` and `secure_print_response()`. Applied to `print_note`, `print_note_html`, invoice `print` and `download-pdf` |
| 3. Absolute chart image | 2 | `request.build_absolute_uri(STATIC_URL + 'charts/body-chart.webp')` in `print_note` |
| 4. Secure preview modal | 3 | `frontend/src/components/print/PrintPreviewModal.tsx` and `printDocument.ts`; note editor and `PatientClinicalNotesPage` use it; `openPrintNote` deleted |
| 5. Invoice preview hardening | 3 (D5) | `PrintInvoiceModal` rebuilt on the shared preview (same props and callers); the shadowed first `print_invoice` deleted; `download-pdf` returns a fixed error message |
| 6. Testing | 5 | Section 9 of the test plan |

### 11.2 Security decisions as built

**Response headers** (`secure_print_response`), on the four endpoints:
- `Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private` and `Expires` (Django's `add_never_cache_headers`);
- `Referrer-Policy: no-referrer`, set on the response because `SecurityMiddleware` only fills it when absent;
- `X-Content-Type-Options`, `X-Frame-Options: DENY` and `Cross-Origin-Opener-Policy: same-origin` are still set by the middleware (tested).

**Content Security Policy** (`build_print_csp`), HTML responses only:
```
default-src 'none'; script-src 'none'; style-src 'unsafe-inline' [font CSS origin];
img-src [exact origins of the document's images, plus data: when a drawn chart is present] (or 'none');
[font-src https://fonts.gstatic.com]; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'
```
- The image origins come from the URLs the view computed (creator avatar, default chart, clinic logo, system logo), never from the rendered HTML.
- Clinical note: inline styles and images only.
- Invoice: also `https://fonts.googleapis.com` (stylesheet) and `https://fonts.gstatic.com` (font files), because the template imports Inter from Google Fonts.
- `'unsafe-inline'` is allowed for **styles only**: both templates use `<style>` blocks and style attributes. There is no `unsafe-eval` and no script source.
- The PDF has no CSP. It is a download, and a policy can interfere with browsers' built-in PDF viewers.

**`<meta>` copies.** Response headers do not travel with HTML shown through `srcdoc`, so both templates repeat the policy in `<meta http-equiv="Content-Security-Policy">` (without `frame-ancestors`, which browsers ignore in `<meta>`) and add `<meta name="referrer" content="no-referrer">`. Both tags come before anything that loads.

**Default chart address.** It is built from the request with `build_absolute_uri`. The host is validated by `ALLOWED_HOSTS`, and the scheme is `https` behind Render's proxy (`SECURE_PROXY_SSL_HEADER`). No domain is hard-coded, so there is no mixed content. In production the API is on another origin from the app, so the image comes from the API host.

**Preview isolation** (`PrintPreviewModal`):
- `<iframe srcdoc sandbox="allow-same-origin allow-modals" referrerpolicy="no-referrer">`. The frame has no `src`, so no address carries a token.
- Without `allow-scripts`, nothing in the document can run, so it cannot reach the app's state, storage or token.
- `allow-same-origin` lets the parent call `print()` on the frame and measure its height. `allow-modals` lets the print dialog open.
- Adding `allow-scripts` together with `allow-same-origin` would undo the isolation; the code comment says so.
- The parent controls printing: the Print button and Ctrl/Cmd+P call the frame's `print()`. Escape, the close button and the backdrop close the preview. Keyboard listeners on the frame's document are registered by the parent, so they work although the frame runs no script.
- Errors map to fixed messages by kind (session, permission, not found, network, server, malformed). Server text is never shown. Axios error objects, whose config holds the `Authorization` header, are never logged. The old invoice modal logged them with `console.error`.

### 11.3 Invoice print and export entry points (audit)

| Entry point | Result |
|---|---|
| Client → Invoices tab (`PatientInvoicesPage`) → `PrintInvoiceModal` | Shared sandboxed preview. Browser-tested |
| Appointment view (`AppointmentView.tsx`) → `PrintInvoiceModal` | Same component and props. Not driven in the browser (code path identical) |
| `Invoices.tsx` page component → `PrintInvoiceModal` | Same component. The page itself is not routed: no route renders `Invoices` |
| `billingApi.print` (token URL) | Dead since 2026-08-03; marked `@deprecated` and kept for Release 2, as planned |
| `invoiceApi.print` (`manage/services/billing.api.ts`) | Opens the frontend address `/invoices/{id}/print`; no token; no caller; no such route |
| `printInvoiceFromRef` (`components/invoices/printInvoice.ts`) | No caller |
| `download-pdf` | No frontend or Android caller. Headers added; the error response no longer contains the exception text |
| Invoice email (`send` action) | Renders the same template server-side for the PDF attachment. Unchanged |

Invoice totals, calculations, permissions and the template's layout are unchanged. Printing still recalculates and saves totals (existing behaviour, pinned by a test).

### 11.4 Differences from the plan

- PF-01 and PF-02 (HTML snapshot comparison) were not built as snapshots. Evidence instead:
  - the template diffs are only the two `<meta>` tags and a comment;
  - the view diff changes only the chart address and the response wrapper;
  - content assertions in the tests;
  - a mutation check (test plan, section 9).
- The preview needed keyboard handling on the frame's document. The browser check found that Escape did nothing once focus was inside the document (after Print, or a click in it).
- The `download-pdf` error message is now fixed text (the brief forbids showing raw backend errors). Its HTML fallback still references undefined variables (existing defect, below), so it still ends in that error response.

### 11.5 Existing problems found (not changed)

| Problem | Effect | Suggested follow-up |
|---|---|---|
| **axios 1.13.3 drops the result of a recovered request** (11.6) | After any silent token refresh, the retried request resolves with its config instead of the response. This affects every screen, not only printing. The print preview shows "could not be displayed, try again", and Try again works | ~~Upgrade axios to 1.13.4 or later (separate approved change)~~ **Superseded (2026-12-05):** fixed in `lib/axios.ts` without an upgrade, with three refresh-flow defects found at the same time (11.7) |
| Default system logo in `invoice_print.html` points to `https://malasakit-webservice.onrender.com/static/logo/malasakit-logo.png` | Returned HTTP 503 from this machine on 2026-12-05, so the logo did not show in the local preview. The CSP allows the origin, and no policy error was logged | Check the production service; consider serving the logo from the request's own host |
| Note print footer shows "Created:" as a raw ISO timestamp | 24-hour UTC time in a printout, against the 12-hour rule | Separate UI fix |
| `download_pdf` HTML fallback uses undefined variables | When WeasyPrint is missing, the endpoint returns 500 (now with a fixed message) | Separate fix |
| Main `Invoices` page component not routed | None for printing | Product decision |

### 11.6 axios defect: evidence

> **Superseded (2026-12-05) by 11.7.** The bullets below are kept as first recorded. Two corrections: the chain quoted here is axios 1.13.3's **asynchronous** branch, used only when a request interceptor is not declared `synchronous: true`; and the upgrade was not the only fix.


- `frontend/package-lock.json` pins axios 1.13.3.
- In that version, `lib/core/Axios.js` chains each interceptor pair as `.then(fulfilled).then(store).catch(rejected).then(() => prevResult)`. The value returned by a response interceptor's `rejected` handler, here the token refresh in `lib/axios.ts` that returns `axiosInstance(originalRequest)`, is discarded. The chain resolves with the last stored value, the request config.
- Versions 1.13.4 and 1.22.0 (read from the published packages on 2026-12-05) use `promise.then(fulfilled, rejected)`, which returns the retried response.
- Observed in Chrome on the scratch copy:
  - expired access token → 401 → refresh 200 → retry 200 with the HTML;
  - the value returned to the caller was the request config (`_retry`, `adapter`, `headers`…).
- Release 1 does not change `lib/axios.ts` or the dependency. The brief excludes changes to the general authentication flow.

### 11.7 Session refresh follow-up (2026-12-05)

**Status:** Implemented and tested. ~~Not committed, pushed or deployed.~~ Deployed 2026-12-06 (`5f561be`). No dependency change. CHANGELOG: "Session refresh: first print preview after a silent refresh, refresh rotation and concurrency".

The follow-up brief asked why the first preview fails after a silent refresh and for the smallest safe fix. It warned against assuming the axios version was the cause. The investigation found one library defect and three defects in our own refresh code. Each was reproduced before it was fixed.

#### Root causes

| # | Cause | Where | Effect | How it was confirmed |
|---|---|---|---|---|
| 1 | **axios 1.13.3 drops a recovered response** when any request interceptor is asynchronous | `node_modules/axios/lib/core/Axios.js` (1.13.3) | The retried request's response is replaced by the request config. The preview reads the content type of an undefined header and shows "could not be displayed" | Standalone script against the published packages (table below); browser run on the HEAD build |
| 2 | **Rotated refresh token discarded** | `lib/axios.ts`, refresh handler | The backend rotates refresh tokens and blacklists the old one (`ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`). The app kept the old one, so the **second** refresh was refused and the user was signed out | Chrome, HEAD build: round 1 refresh 200, round 2 refresh 401 → sign-in page |
| 3 | **No single-flight refresh** | `lib/axios.ts` | Every request that got a 401 refreshed with the same token. The first success blacklisted it, the others were refused, and the user was signed out | Chrome, HEAD build: a client page with an expired token sent 10 refreshes (4 accepted, 6 refused) and signed out. Firefox: 10 refresh attempts, signed out |
| 4 | **Any refresh failure treated as an expired session** | `lib/axios.ts` | A network drop or server error during the refresh signed the user out | Chrome, HEAD build, refresh request failed by the browser → sign-in page |

The page's own sign-in check is not involved. `App.tsx` waits for `verifyAuth()`, whose own refresh already stores the rotated pair. These defects affect requests made after the app has loaded, for example after the access token expires (10 hours) while the app is open, or when a tab is resumed.

#### Cause 1 in detail

`axios.request()` builds the chain differently depending on whether **every** request interceptor is declared `synchronous: true`:

| axios | Request interceptors all synchronous | Any asynchronous (our HEAD code) |
|---|---|---|
| 1.13.2 | `promise.then(f, r)` | `promise.then(f, r)` |
| **1.13.3** (installed) | `promise.then(f).catch(r)`: the recovered value is returned | `.then(f).then(store).catch(r).then(() => prevResult)`: **the recovered value is discarded** |
| 1.13.4, 1.13.6, 1.22.0 | `promise.then(f, r)` | `promise.then(f, r)` |

(Read from each published package's `lib/core/Axios.js` on 2026-12-05.) `frontend/package-lock.json` has pinned 1.13.3 since the first commit (2026-01-26). `package.json` allows `^1.13.3`.

Reproduction script (scratch, not kept): a request interceptor and a response interceptor that recovers a 401 by retrying.

| axios | Request interceptor | Caller receives |
|---|---|---|
| 1.13.3 | asynchronous (default) | the request config, **not** the response |
| 1.13.3 | `synchronous: true` | the response |
| 1.13.4 | either | the response |

Our request interceptor only reads a token from `localStorage`, so it was already synchronous in practice. Declaring it `synchronous: true` makes axios 1.13.3 take the branch that keeps the recovered value.

#### The fix (`frontend/src/lib/axios.ts`)

1. Request interceptor declared `{ synchronous: true }`, with a comment: keep every request interceptor on this instance synchronous while 1.13.3 is installed.
2. Refresh stores **both** tokens, in `localStorage` (`access_token`, `refresh_token`) and in the persisted store (`auth-storage`, `state.tokens`).
3. **Single flight:** one refresh promise per tab (`refreshInFlight`); every 401 waits for it. The refresh has a 30-second timeout.
4. **Stale token:** if the failed request carried an older access token than the stored one, it is retried with the stored token without another refresh.
5. **Outcome of the refresh:**
   - accepted → retry the request once (`_retry`); a second 401 is final;
   - refused (400 or 401), or an answer without an access token → sign out and reject with the original 401, unless another tab has meanwhile stored a different refresh token, in which case retry with it;
   - network failure, timeout or server error → keep the session and reject with an error of the same kind (so the preview shows its network or server message with Try again). The error is rebuilt around the original request, so it never carries the refresh request or its body.
6. A request with no stored refresh token is passed on unchanged, as before. The 403 subscription handling is unchanged.

No component, API module, store or backend file changed.

#### Alternatives considered

| Option | Decision | Reason |
|---|---|---|
| **A. Fix the shared client** (`synchronous: true` and the refresh fixes) | **Chosen** | Fixes all four causes for every screen. No dependency change. Narrow: one file |
| B. Preview-only retry (retry once in `printDocument.ts` when the response is not HTML) | Rejected | Hides cause 1 in one place; every other screen still gets the config. Does nothing for causes 2 to 4 |
| C. Upgrade axios to 1.13.4 | Rejected for this fix | Fixes cause 1 only. A version that still has the published security advisories (below) |
| C'. Upgrade axios to a patched release (1.20 or later) | Recommended separately, not done | The brief requires approval for an app-wide dependency upgrade. Between 1.13.3 and 1.22.0, 64 library files differ, and the dependency list changes (`proxy-from-env` replaced by `https-proxy-agent`). It does not fix causes 2 to 4. The fix in A stays correct after it |
| D. Make request interceptors asynchronous-safe by other means (for example wrapping `axiosInstance`) | Rejected | More code for the same effect as one flag |

**axios security advisories.** The first page of results from the GitHub advisory database (read 2026-12-05) lists 20 advisories that affect 1.13.3, fixed in releases from 1.16.0 to 1.20.0. The latest release is 1.22.0. Whether each one applies to this browser-only app was not assessed. That assessment and the upgrade are a separate decision. *Superseded (2026-12-06):* assessed, all 35 unique advisories. See the [authentication hardening plan](AUTHENTICATION_HARDENING_PLAN.md#11-investigation-f-axios-advisories).

#### Tests

`frontend/tests/session-refresh.test.mjs`, run with `npm test` from `frontend/`. It uses Node's built-in test runner and Vite's SSR loader to load the real `lib/axios.ts`, `printDocument.ts` and the note and invoice API modules. Only the network is replaced (an axios adapter that imitates the backend's rotation and blacklist). No new dependency.

- 21 tests in 5 groups: normal preview (2), silent refresh (3), refresh failures (7), concurrent requests (3), regression (6). The list is in the test plan, PF-07 and section 10.
- `npm test` → 21 pass, 0 fail.
- Same tests against other versions of `lib/axios.ts`: HEAD 10 pass and 11 fail; HEAD plus `synchronous: true` only 13 pass and 8 fail; the fix without `synchronous: true` 13 pass and 8 fail.

Browser verification (production builds of HEAD and of the fix, Chrome for Testing 158, Brave 1.100.62, Firefox Developer Edition 162) is in the test plan, section 10. Safari and Edge were not tested.

#### Limitations

- axios 1.13.3 remains installed (advisories above). *Assessed 2026-12-06 (Proposed):*
  - The first-page count above (20) was incomplete: 1.13.3 has 35 unique advisories, plus 6 withdrawn duplicates.
  - None is exploitable in the browser bundle as used.
  - 1.21.1, pinned exactly, is recommended as its own release.
  - Details: [authentication hardening plan](AUTHENTICATION_HARDENING_PLAN.md), sections 11–12.
- Two tabs refreshing at the same moment can still race. A refused refresh is retried if the stored refresh token changed meanwhile, which covers the usual case. No lock between tabs was added. *Superseded (2026-12-06):* "covers the usual case" was too strong.
  - Another tab's write can still be invisible 1 ms later, so the check reads the old token and ends the session for every tab.
  - Reproduced in Brave in 4 of 19 rounds, and with controlled timing in Chrome, Brave and Firefox.
  - The server also accepts simultaneous refreshes of one token.
  - The proposed fix (Web Lock, token version in IndexedDB, atomic server rotation) and the other cross-tab findings are in the [authentication hardening plan](AUTHENTICATION_HARDENING_PLAN.md).
- Signing out still does not blacklist the refresh token on the server (existing; ARCHITECTURE, Sessions).
- `authService.refreshToken()` has no callers and still discards the rotated token. Left unchanged.

