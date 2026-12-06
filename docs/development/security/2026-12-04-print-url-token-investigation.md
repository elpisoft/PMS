# Investigation: sign-in tokens in print URLs

**Status:** Pending (investigation task). Nothing was changed. Every remediation below is **Proposed**; the current behaviour stays until it is approved separately.
**Update 2026-12-05:** a full remediation plan and test plan now exist: [PRINT_URL_TOKEN_REMEDIATION_PLAN.md](PRINT_URL_TOKEN_REMEDIATION_PLAN.md) and [PRINT_AUTHENTICATION_TEST_PLAN.md](PRINT_AUTHENTICATION_TEST_PLAN.md) (both Proposed). The follow-up investigation corrected three statements below; they are marked in place and explained in [section 7](#7-corrections-and-additions-2026-12-05). The original findings are kept.
**Update 2026-12-05 (Release 1):** the first of the two approved releases is **implemented, tested and deployed 2026-12-06** (`5f561be`): header-authenticated, sandboxed print preview; no-cache, no-referrer and CSP headers; absolute chart image; the print error fixed. `?token=` is still accepted until Release 2. See [section 8](#8-release-1-implementation-2026-12-05). This investigation stays **Pending** until Release 2 is deployed and checked.
**Date:** 2026-12-04
**Sources:** the repository (code, settings and git history) and the installed `djangorestframework-simplejwt` 5.5.1. Production was not accessed and nothing was run against it.
**Related:** [log privacy assessment](2026-12-04-log-privacy-assessment.md) · Phase 0 in the [implementation notes](../performance-audit/IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04)

No token, URL with a token or patient detail appears in this note.

---

## 1. What happens today

To print a clinical note, the app opens a new tab at the backend's print page and puts the user's sign-in token in the address:

`{API}/clinical-templates/notes/{id}/print_note_html/?token=<access token>`

`window.open()` cannot send an `Authorization` header, so the token travels in the query string instead. The backend accepts it through `QueryParamJWTAuthentication` (`backend/apps/billing/authentication.py`), which tries the header first and then `?token=`.

| Endpoint | Accepts `?token=` | Called with a token in the URL today |
|---|---|---|
| Clinical note `print_note_html` | Yes (`clinical_templates/views.py`) | **Yes**: `openPrintNote` (`clinical-templates.api.ts:204`), used by the client's Clinical Notes page and the note editor's Print button. *(Corrected 2026-12-05: that page is not mounted and no screen links to the editor route; see section 7.)* |
| Invoice `print` | Yes (`billing/views.py`) | No caller found. `billingApi.print` still builds a token URL (`billing.api.ts:222`), but its last caller was removed on 2026-08-03; `PrintInvoiceModal` fetches the same page with the header |
| Invoice `download-pdf` | Yes (`billing/views.py`) | No token URL found in the frontend or the Android project |

History (commit dates): query-token authentication arrived on 2026-03-14; the note print URL on 2026-08-03. Gunicorn's access log switched to path-only (no query string) on 2026-04-26.

## 2. The token

| Property | Finding | Evidence |
|---|---|---|
| Type | SimpleJWT **access token** (the same token every API call uses), not a print-only token | `SIMPLE_JWT['AUTH_TOKEN_CLASSES']` |
| Signature | HS256 with the Django `SECRET_KEY` | `SIMPLE_JWT['ALGORITHM']`, `SIGNING_KEY` |
| Scope | **Everything the user can do** through the API, under their role and branch rules (an Owner's token is an Owner's session). Not limited to the note or to printing. | No audience, purpose or path claim |
| Lifetime | **10 hours** from issue (matches the inactivity timeout) | `ACCESS_TOKEN_LIFETIME` |
| Revocation | **None per token.** Access tokens are never checked against the blacklist (`AccessToken` has no blacklist support in 5.5.1), so signing out cannot end a copied token. The app's store sign-out (`auth.store.ts`) only clears browser storage and does not call the server (see ARCHITECTURE, Sessions). A password change does not end it either (`CHECK_REVOKE_TOKEN` is off). Deactivating the user does stop it (`CHECK_USER_IS_ACTIVE`, default on). Rotating `SECRET_KEY` ends every token for every user; emergency only. | Installed package, settings |
| Storage in the app | `localStorage` (`access_token`), readable by any script on the app's origin | `clinical-templates.api.ts:205` |

## 3. Where the token can leak

| # | Channel | Applies to | Finding | Evidence level |
|---|---|---|---|---|
| 1 | **Browser history, address bar, session restore, browser sync** | Note print | The full URL, token included, stays in history after sign-out. On a shared clinic computer, the next person can reopen it within 10 hours and use the token for any API call. History sync can copy it to the user's browser account. | Verified (code); browser behaviour is standard |
| 2 | **Printed page and saved PDF** | Note print | The note template sets page margins (15 mm, 20 mm at the bottom), which leaves room for the browser's print header and footer. When that print option is on, the footer shows the page address, token included, on paper or in "Save as PDF". The invoice template sets margin 0, which suppresses it. | Hypothesis: check in each browser the clinics use |
| 3 | **`Referer` header to the backend's own files** | Mainly invoice print (no current caller) | Django sends `Referrer-Policy: same-origin` (its default; not overridden). Requests from the print page to other sites (Cloudinary images, Google Fonts) get no referrer. Requests to the backend's own origin get the full URL. The invoice template's default logo is on the backend's own `/static/` path, and Gunicorn's access log records the `Referer` field, so that request would write the token to the logs. The note template's images are data or Cloudinary URLs in production, so no same-origin request was found; the favicon request is unconfirmed. *(Corrected 2026-12-05: the note page does make a same-origin request, the default body-chart image on General SOAP notes; see section 7.)* | Verified in code; not reproduced in a browser |
| 4 | **Server and proxy logs** | All | Since 2026-04-26 Gunicorn logs the path without the query string. Between 2026-03-14 and 2026-04-26 the default format logged the full request line, so print tokens could have reached Render logs; those lines are past every Render retention period and the tokens long expired, unless a log stream kept copies. Render HTTP request logs (Pro and above): the documentation does not say whether query strings are recorded. A proxy or CDN in front of the backend (the settings mention Cloudflare as a possibility) could log full URLs: unknown. Application log messages redact `token=` since 2026-04-26; Django's request logger records the path only. | Verified in code; Render and proxy behaviour unknown |
| 5 | **Copying the link** | Note print | A user who copies the print address to a colleague hands over their whole session for the rest of its lifetime. | Verified (code) |
| 6 | **Extensions, security software, corporate proxies** | All | Tools that record visited URLs can keep the token. | General risk |
| 7 | **`window.opener`** | Note print | The note opens without `noopener` (the invoice used `noopener,noreferrer`). The print tab is on another origin, so the risk is small. *(Added 2026-12-05: the response's `Cross-Origin-Opener-Policy: same-origin` already cuts the opener link.)* | Verified (code) |

**Assessment:** a leaked token gives full API access as that user for up to 10 hours and cannot be revoked individually. The most likely real-world path is channel 1 or 2 on shared front-desk or treatment-room computers. Proposed priority: **P1 security**.

## 4. Remediation options (Proposed)

| Option | What changes | For | Against |
|---|---|---|---|
| **A. Fetch, then show (recommended)** | The app fetches the print page with the normal `Authorization` header and shows it in a new window or a hidden frame for printing, as `PrintInvoiceModal` already does for invoices. Then remove `QueryParamJWTAuthentication` from the three endpoints. | No token in any URL; reuses an existing pattern; small change | Popup blockers may need the window opened before the fetch; the print page's own styles must work in that window |
| B. One-time print ticket | A short-lived (about 60 seconds), single-use, random ticket tied to the user, note and action, created by a POST and checked server-side | Works with `window.open()` | Still a secret in a URL (much narrower); needs a shared cache to work across workers; more code |
| C. Cookie sign-in for print pages | An HttpOnly, SameSite cookie accepted only by print endpoints | No URL secret | Changes the authentication model; CSRF and cross-site cookie questions between `malasakitsystems.com` and the Render host |

**Hardening worth doing with any option:**
- `Referrer-Policy: no-referrer` and `Cache-Control: no-store` on print responses.
- Delete the unused `billingApi.print` once confirmed unused, and stop accepting `?token=` on invoice `print` and `download-pdf`.
- Confirm that Render HTTP request logs and any proxy do not keep query strings.

**Interim (no code):** ask clinics to turn off the print header and footer option and to use private or per-user browser profiles on shared computers. Owner decision.

## 5. What a fix must be tested with

- Print a note from the Clinical Notes page and from the note editor: same content and layout as today; no request URL in the browser's network log or history contains `token=`.
- After option A: the three endpoints return 401 for `?token=` alone and still work with the header.
- Print preview with headers and footers on: no token in the footer.
- Invoice print (`PrintInvoiceModal`) unchanged.
- Branch and role rules unchanged: a user still cannot print another branch's note (`print_note` uses `get_object()` and the note queryset's rules).

## 6. Open questions for the owner

1. Which browsers and devices do clinics print from, and are computers shared between staff?
2. Is a proxy or CDN in front of the Render backend?
3. Are Render HTTP request logs enabled, and is there a log stream?
4. Approve option A (or another) as a separate task?

## 7. Corrections and additions (2026-12-05)

The follow-up investigation for the [remediation plan](PRINT_URL_TOKEN_REMEDIATION_PLAN.md) checked these findings against the code at commit `b24bd8b`, and measured the endpoints on a scratch copy of the development database.

| Topic | 2026-12-04 statement | 2026-12-05 finding | Evidence |
|---|---|---|---|
| Who calls the token link | The client's Clinical Notes page and the note editor | `PatientClinicalNotesPage` is not imported anywhere. The note editor's route (`/clinical-notes/:noteId`) exists, but no screen links to it. The token link is reachable only by typing or bookmarking that address. The active note prints (workspace and appointment view) already use the header | Verified |
| Same-origin requests from the note page | None found | General SOAP notes without a drawn chart load `/static/charts/body-chart.webp` from the API host. Under `Referrer-Policy: same-origin` that request carries the full page address as `Referer`, and Gunicorn logs `Referer` | Verified in code and rendered output; not reproduced in a browser |
| `window.opener` | Small risk | The response's `Cross-Origin-Opener-Policy: same-origin` already cuts the opener link | Measured |
| Header authentication | Not tested | All three endpoints already return 200 with the header alone; `?token=` with an invalid, expired or refresh token returns 401 without echoing it | Measured |
| Caching | Not assessed | Print responses send no `Cache-Control` and no Content Security Policy | Measured |
| Print failures | Not assessed | `print_note` (used by both print endpoints) returns 500 for notes whose template is neither "General SOAP" nor a system template: 3 of 36 notes in the development data (the known failing test) | Measured |

Option A in section 4 is refined in the remediation plan as **A1**: a sandboxed preview fetched with the header, the pattern invoice printing already uses (invoices already fetched with the header; their frame had no `sandbox` until Release 1).

## 8. Release 1 implementation (2026-12-05)

Built as planned; details in the [remediation plan, section 11](PRINT_URL_TOKEN_REMEDIATION_PLAN.md#11-release-1-as-built-2026-12-05). ~~Not committed, pushed or deployed.~~ Deployed 2026-12-06 (`5f561be`).

| Exposure path (section 3) | After Release 1 | Evidence |
|---|---|---|
| Token in the note editor's print address (tab, history, sync, printed footer) | The editor shows an in-app preview fetched with the `Authorization` header. No tab opens and no address carries the token. `openPrintNote` is deleted | Chrome, Brave and Firefox network logs on a scratch copy: no request address or `Referer` contained `token=` |
| `Referer` of the chart image request reaching the access log | Print pages send `Referrer-Policy: no-referrer` (header and `<meta>`). The chart image request had **no** `Referer`, also on the legacy `?token=` page | Same browsers. The leak itself (before Release 1) was not reproduced in a browser |
| Cached print responses | `Cache-Control: no-store, private` on all four print responses | Tests and browser |
| Scripts in a print page | `script-src 'none'` CSP and a sandbox without `allow-scripts`. Injected scripts, event handlers, `javascript:` links, nested frames and forms did not run or submit | Chrome, Brave, Firefox |
| `?token=` accepted by the backend | **Unchanged in Release 1** (compatibility with an old cached frontend). Removed in Release 2 | Tests pin the acceptance and must be inverted in Release 2 |

New finding during implementation: axios 1.13.3 resolves a request that was retried after a silent token refresh with its config instead of its response (remediation plan, 11.6). It affects the whole app; not changed here.

**Update (2026-12-05):** fixed locally in `frontend/src/lib/axios.ts` without changing the dependency, together with three defects in the app's own refresh code: the rotated refresh token was discarded, parallel requests each refreshed, and any refresh failure signed the user out. ~~Not committed or deployed.~~ Deployed 2026-12-06 (`5f561be`). See remediation plan 11.7 and test plan section 10. No token is placed in any URL by the fix.

