# Print security, Release 1: deployment checklist

**Status:** ~~Pending. Not committed, pushed or deployed.~~ Superseded (2026-12-06): Release 1 and its session refresh follow-up were committed as `5f561be` and **deployed 2026-12-06** (owner-reported), together with A3a and B1. Which of the steps below were carried out was not recorded; treat the post-deployment checks as still to be confirmed.
**Goes with:** [remediation plan](PRINT_URL_TOKEN_REMEDIATION_PLAN.md) (section 11 records what was built) · [test plan](PRINT_AUTHENTICATION_TEST_PLAN.md) (section 9 records the results) · CHANGELOG entries "Print security Release 1" and "Session refresh: first print preview after a silent refresh…" (2026-12-05) · remediation plan 11.7 and test plan section 10 for the follow-up

Release 1 is compatible in both directions:
- the new frontend works with the old backend;
- the new backend still accepts `?token=` from an old, cached frontend.

So the backend (Render) and the frontend (Vercel) can be deployed in either order. Release 2, which removes `?token=`, is separate and is not part of this checklist.

No database migration, no new setting, no environment variable change and no `SECRET_KEY` rotation.

---

## 1. Before deploying

| # | Check | How |
|---|---|---|
| 1.1 | Review and commit the Release 1 files and the follow-up files only (lists in the two CHANGELOG entries; the follow-up adds `frontend/src/lib/axios.ts`, `frontend/tests/session-refresh.test.mjs` and the `test` script in `frontend/package.json`). Unrelated working-tree changes stay out of the commit | `git status`; stage files by name |
| 1.2 | Backend tests, one app per command | `REDIS_URL= ./virt/bin/python manage.py test apps.clinical_templates --noinput`, then `apps.billing` and `apps.common` (expected 42, 27 and 35 tests, all OK); then the full suite |
| 1.3 | Backend checks | `manage.py check`; `manage.py makemigrations --check --dry-run` → "No changes detected" |
| 1.4 | Frontend | `npm test` → 21 pass, 0 fail; `npm run build` passes; `npm run lint` shows no new problems in the changed files (517 in total after Release 1, 515 after the follow-up, 2026-12-05) |
| 1.5 | ~~Decide on the axios defect (remediation plan, section 11.6)~~ **Superseded (2026-12-05):** the defect is fixed in `lib/axios.ts` without an upgrade (remediation plan, 11.7). Decide separately on the axios **security** upgrade | axios 1.13.3 stays installed and has published advisories fixed in 1.16.0–1.20.0. Upgrading is an app-wide dependency change that needs its own approval and testing. It is not required for Release 1 or Release 2. *Assessed 2026-12-06 (Proposed):* none of the 35 advisories is exploitable in the browser bundle as used; 1.21.1 pinned exactly is recommended as a separate release after Release 1 ([authentication hardening plan](AUTHENTICATION_HARDENING_PLAN.md), sections 11–12) |
| 1.6 | **Authentication hardening findings (2026-12-06):** they do **not** block Release 1 | All the findings are pre-existing, and Release 1 makes none of them worse; its refresh changes reduce the cross-tab refresh failure. Deploy Release 1 first, then the hardening work in the plan's order. Send clinics the interim advice in the plan, section 15, at the same time: sign out and close every Malasakit tab before someone else signs in, or use a separate browser profile per person |

## 2. Deploy

| # | Step | Note |
|---|---|---|
| 2.1 | Backend to Render | Deploys the response headers, the template fixes and the absolute chart address |
| 2.2 | Frontend to Vercel | Deploys the print preview for notes, the shared preview for invoices and the session refresh fix |

Either order works. Deploying the backend first means the new preview never meets responses without the policy.

## 3. Verify in production (no tokens copied anywhere)

Use the browser's developer tools on the live site, signed in as a test user. Do not copy request headers, addresses with query strings, or screenshots of patient documents into tickets or chat.

| # | Check | Expected |
|---|---|---|
| 3.1 | Open a clinical note at `/clinical-notes/<id>` and press **Print** | An in-app **Print Preview** opens. No new tab. The General SOAP body chart is visible |
| 3.2 | Network tab: the `print_note_html` request | Request address has **no** `token=`; it carries an `Authorization` header (check presence only) |
| 3.3 | The same response's headers | `Cache-Control` contains `no-store` and `private`; `Referrer-Policy: no-referrer`; `Content-Security-Policy` starts with `default-src 'none'; script-src 'none'` |
| 3.4 | The body chart image request | Comes from the API host over `https`, with no `Referer` header and no mixed-content warning in the console |
| 3.5 | Press **Print Note** in the preview | The print dialog shows only the note (not the app page). Check page breaks and margins on A4. Note what the header or footer shows when "Headers and footers" is on |
| 3.6 | **Escape**, the close button and the backdrop | Each closes the preview. Reopening loads the note again |
| 3.7 | A client's **Invoices** tab → Print, and an appointment's invoice Print | Same invoice layout as before: logo, Inter font, items, totals, balance. Totals unchanged after printing |
| 3.8 | Console while previewing | No `Content-Security-Policy` or sandbox errors for the document's own images, fonts or styles |
| 3.9 | A note with a custom template (not General SOAP) | Prints. It returned a server error before Release 1 |
| 3.10 | Repeat 3.1, 3.5 and 3.7 in each browser the clinics use | At least Chrome and Edge. Safari if the clinic uses Apple devices. Record each browser and version in the CHANGELOG |
| 3.11 | Session refresh: leave a signed-in tab open past the access token's 10-hour life (for example overnight), then, **without reloading the page**, press **Print** on a note. (A reload refreshes the session at start-up, which already worked, so it would not test the fix) | The preview opens on the **first** attempt. Network tab: one `token/refresh/` request with 200, then the print request again with 200. Still signed in |
| 3.12 | After a second expiry (the next day, in the same tab), open a client's page | The page loads fully; the Network tab shows **one** `token/refresh/` request with 200 even though several requests were sent; still signed in. Before the fix the second refresh was refused and the user was signed out |

## 4. Watch

For a period the owner chooses (at least one working day), check the Render logs for status codes on print paths: 401, 403, 404 and 5xx on `print_note_html`, `print_note`, `/invoices/<id>/print/` and `download-pdf`. Also count 200 and 401 answers on `/api/auth/token/refresh/`: a rise in 401 answers there after the frontend is deployed needs looking into. Record counts only. Do not copy log lines: they can contain addresses and user agents.

## 5. Rollback

No data or schema changes, so rollback is a redeploy of the previous build.

| Situation | Action |
|---|---|
| Preview fails in a clinic browser | Redeploy the previous frontend on Vercel. The old note print link still works, because the backend keeps `?token=` until Release 2 |
| A print response breaks (for example a needed image is blocked by the policy) | Redeploy the previous backend on Render. Or fix the image origin in `invoice_print_csp` / `print_note_html` and redeploy |
| Both | Redeploy both. The order doesn't matter |
| Users signed out unexpectedly, or screens failing after an idle period (session refresh follow-up) | Redeploy the previous frontend on Vercel. The follow-up changes only the frontend; the backend needs no change. The previous frontend brings back the first-attempt preview error and the sign-outs on a second refresh |

Do **not** start Release 2 until this checklist is complete and the owner approves it.

## 6. Before Release 2

- Release 1 deployed and checked in production (sections 3 and 4), including the clinic browsers.
- At least 24 hours after the Release 1 frontend went live, so open tabs running the old frontend have reloaded and old print links have expired. Access tokens last at most 10 hours.
- Q8 answered: no script or integration outside this repository calls the print URLs with `?token=`.
- Decide on the axios upgrade (section 1.5). It is not required for Release 2. Superseded (2026-12-05): the preview defect is fixed in the code; what remains is the separate axios **security** upgrade (section 1.5), also not required for Release 2.
- Release 2 work (remediation plan, chunk 4):
  - remove `authentication_classes=[QueryParamJWTAuthentication]` from the three actions and delete `apps/billing/authentication.py`;
  - delete `billingApi.print`;
  - invert the two `test_legacy_query_token_still_accepted_in_release_1` tests (expect 401);
  - add the static guard PT-05.
