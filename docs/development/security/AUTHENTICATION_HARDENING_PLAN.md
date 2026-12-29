# Authentication hardening plan

**Status:** Investigation complete (2026-12-06). **Tasks B1 (atomic refresh-token rotation, section 8.2) and A3a (cross-tab hand-off, section 8.4) are implemented, tested and deployed on 2026-12-06** (commits `bee4b4e` and `3cf4149`, with print security Release 1; owner-reported). ~~B1 and A3a: not committed, pushed or deployed.~~ Superseded (2026-12-06). The pre-deployment verification (8.3) asked for A3a about a day before B1, and Render's isolation level confirmed first. **Neither happened:** all three were deployed the same evening, and the isolation level still Requires production confirmation (section 8.5). Every other task is Proposed.
~~Proposed — no application changes. Nothing here is implemented, committed, pushed or deployed.~~ Superseded (2026-12-06) by the B1 implementation.
**Created:** 2026-12-06. This file did not exist before. The brief assumed it did, so it was created for this investigation.
**Scope:**
- browser sessions across tabs;
- patient data left in the browser after sign-out, account switch or session end;
- refresh-token rotation;
- logout and revocation;
- the refresh and logout helpers;
- the axios dependency.

**Related:**
- CHANGELOG "2026-12-06 — Authentication hardening: cross-tab sessions, token rotation, logout and axios (investigation)";
- [remediation plan 11.7](PRINT_URL_TOKEN_REMEDIATION_PLAN.md#117-session-refresh-follow-up-2026-12-05) (the Release 1 session refresh this builds on);
- [test plan 10](PRINT_AUTHENTICATION_TEST_PLAN.md#10-session-refresh-follow-up-results-2026-12-05);
- [Release 1 deployment checklist](PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md).

---

## 1. Summary

**Most serious finding: Critical, reproduced in Chrome, Brave and Firefox.**
1. One person signs out of Malasakit and another signs in, in the same browser profile.
2. A tab left open from the first session keeps showing the first user's name and that clinic's patient screens.
3. Every request that tab sends from then on uses the **second** user's credentials.

What the server still protects:
- Clinic scoping holds: the second user gets 404 for the first clinic's records.

What goes wrong anyway:
- The stale tab keeps showing the first clinic's patient data to whoever is at the computer.
- Anything created from that tab is saved under the second user and their clinic.
- The same happens between an Owner and a staff member of the **same** clinic: the staff member's token is used behind Owner screens.

**Other confirmed problems:**

| Area | Problem | Severity |
|---|---|---|
| Sign-out | Other tabs keep patient data on screen after sign-out, and their live WebSocket connections stay open as the signed-out user | High |
| Password changes | Changing or resetting a password does **not** end existing sessions. Old refresh tokens and access tokens keep working | High |
| Background tabs | A background tab can end a session that is in use in another tab, in three ways: losing a refresh race, being opened from a bookmark, or reaching its own 10-hour inactivity limit | Medium |
| Refresh | Two or more simultaneous refreshes of one refresh token all succeed. This leaves parallel valid token chains. **Fixed by task B1 (2026-12-06; deployed 2026-12-06, section 8.5):** exactly one succeeds, the others get 401 (section 8.2). **B1 cannot deploy alone (8.3):** the losing tab's 401 makes the current frontends sign users out. Release 1 frontend: every tab, 19 of 30 rounds in Firefox. `HEAD` frontend: one tab, at every first expiry | Medium |
| Logout | Logout blacklists any refresh token it is sent, including another user's. It needs a valid access token. Sign-out in the app never calls it | Medium |

**Not caused by Release 1.** Every finding is pre-existing, and none blocks the Release 1 deployment. Release 1's refresh changes made the cross-tab refresh failure *less* likely: at `HEAD` every tab refreshed independently and signed out on any failure.

**axios.** The installed 1.13.3 has 35 unique published advisories. As Malasakit uses axios today, none is exploitable in the browser:
- most affect only Node.js;
- the rest need attacker-controlled request options or a separate prototype-pollution bug.

The recommendation is to upgrade to 1.21.1, pinned exactly, as its own small release.

**Recommended order:**
1. Deploy Release 1.
2. Tell clinics about the interim mitigation (section 15).
3. Priority 1:
   - the tab guard (a tab never shows one user while acting as another);
   - atomic refresh rotation (task B1: implemented 2026-12-06, section 8.2; deployed 2026-12-06 together with A3a, section 8.5);
   - the logout ownership check;
   - ending every session on a password change.
4. The rest, in the order in section 14.

## 2. Labels and severity

| Label | Meaning |
|---|---|
| **Reproduced** | Observed in a scratch run. The scenario, browser and result are recorded here |
| **Verified** | Confirmed by reading the code, configuration or published data, or by an in-process check. Not a browser reproduction |
| **Not reproduced** | Tried and not observed |
| **Suspected** | Follows from the code but was not tested |
| **Proposed** | A recommendation. Not built in the repository (prototypes ran only in scratch copies) |
| **Implemented (working tree)** | Built in the repository's working tree and tested there. Not committed, pushed or deployed unless stated. Used only for task B1 (section 8.2) |
| **Requires production confirmation** | Can only be confirmed on the deployed system |

| Severity | Used for |
|---|---|
| Critical | One account's patient data shown to, or written under, another account |
| High | A control that users rely on does not work (sign-out, password change) |
| Medium | Sessions or tokens behave unsafely without direct exposure of data, or users are signed out unexpectedly |
| Low | Hygiene and defence in depth |

## 3. Rules, setup and method

This section describes the investigation. Task B1's rules, setup and tests are in section 8.2.

**Rules followed:**
- No change to application code, dependencies, configuration, environment variables or database schema.
- No commit, push or deploy.
- Synthetic, disposable data only. No real clinic accounts, patient records, credentials or tokens.
- The uncommitted Release 1 files were preserved; the hash check is in section 17.

**Setup** (all removed afterwards, see section 17):

| Part | Details |
|---|---|
| Database | Scratch PostgreSQL database `pms_scratch_auth`, migrated from the repository's migrations. Local PostgreSQL 18.4, READ COMMITTED isolation |
| Synthetic people and records | Owner X (clinic X); Owner Y (clinic Y); a staff user in clinic X; extra synthetic practitioners for the revocation checks; one synthetic patient in each clinic. All email addresses use the reserved `.invalid` domain |
| Backend | The working tree with a scratch settings module: scratch secret key, scratch database, `REDIS_URL=` empty. Served by `runserver` on 127.0.0.1:8002, and by Gunicorn with two Uvicorn workers on 127.0.0.1:8003 (same worker class and default count as `backend/gunicorn.conf.py`) |
| Frontend | A production build (`vite build`) of the working tree, served by `vite preview` on 127.0.0.1:3020, with `/api` and `/ws` proxied to :8002 |
| Isolation | The browser harness failed any request to the developer's :8000 and :3000, so they were never contacted |
| Browsers (headless) | Chrome for Testing 158.0.8127.18 (DevTools protocol); Brave 1.100.62, Chromium 158.0.8127.108 (DevTools protocol); Firefox Developer Edition 162.0 (WebDriver BiDi). **Safari and Microsoft Edge were not tested**, and no claim is made for them |
| Token handling | Scripts recorded only statuses, booleans, paths and short hash prefixes, never token values. Expired access tokens for the S1 race were made by a scratch script for the synthetic user |
| Prototypes | The tab guard, server checks, row lock and revocation code ran only in scratch copies. Nothing was applied to the repository |

**Commands** (scratch scripts, deleted afterwards; listed so the method can be repeated):

| Investigation | Command | Output |
|---|---|---|
| A: browser scenarios, Chromium | `python -I py/scenarios.py <chrome\|brave> <scenario,...> <out.json>`; `py/scenarios2.py` for S7–S9 | `res-*.json` |
| A: browser scenarios, Firefox | `python -I py/scenarios_ff.py <scenario,...> <out.json>` | `res-ff-*.json` |
| A: guard prototype | Same scenario scripts against a build of a scratch frontend copy with the guard, and the backend with `SCRATCH_TAB_GUARD=1` | `res-guard-*.json` |
| A: server tab check | `manage.py shell < py/guard_api.py` (scratch settings, `SCRATCH_TAB_GUARD=1`) | console |
| A: clinic scoping | `python py/tenant.py` (scratch settings) | console |
| B: lab | `python -I py/lab_driver.py <browser> 100 <out>`; `py/lab2.py <browser> 100 <out>`; lab page on 127.0.0.1:3031 | `lab-*.json`, `lab2-*.json` |
| C: refresh race | `RACE_BASE=http://127.0.0.1:<8002\|8003>/api python -I py/race.py <out> 2,3,5,10 10`, with and without `SCRATCH_ATOMIC_REFRESH=1` | `race-*.json` |
| D: revocation | `manage.py shell < py/revoke.py` (stock); `py/revoke2.py` and `py/revoke3.py` with `SCRATCH_PROTO_REVOKE=1` | `revoke*-results.txt` |
| F: advisories | GitHub advisory API, `GET /advisories?ecosystem=npm&affects=axios@<version>` for 1.13.3, 1.20.0, 1.21.1 and 1.22.0 (read 2026-12-06) | `adv-*.json` |
| G: axios trial | `npm pack axios@<v>` into empty folders; `tools/verify.py`; `tools/checks.sh <copy> <label>`; `npm audit --json`; adapter lab builds driven by `py/adapter_driver.py` | `results-*`, `audit-*.json`, `adapter-*.json` |

## 4. Repository state (Verified)

**Superseded (2026-12-06) as current state:** the list below describes the repository during the investigation. Everything in it is now committed and deployed (`5f561be` … `aa5efb5`); see 8.5 and the [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md), section 3.

- `HEAD` is `b24bd8b`. The working tree holds the uncommitted Release 1 changes (19 modified and 9 untracked paths) and this documentation.
- `frontend/src/store`, `hooks`, `services` and `features/auth` are identical to `HEAD`. So S2 to S9 below are **pre-existing**.
- S1 is also pre-existing. At `HEAD`, every tab and every request refreshed independently and cleared the shared storage on any refresh failure. The Release 1 version of `lib/axios.ts` has one refresh per tab and a check for another tab's newer token. That makes the failure rarer; it does not remove it.
- Since task B1 (2026-12-06), the working tree also holds `backend/apps/accounts/token_refresh.py`, `backend/apps/accounts/test_token_refresh_rotation.py` and a one-route change in `backend/config/urls.py` (section 8.2).

## 5. Findings at a glance

**Frontend (browser):**

| ID | Finding | Status | Severity | Section |
|---|---|---|---|---|
| F1 | **Account switch:** a stale tab shows user X's name and screens while sending requests as user Y. Applies to Owner → Owner across clinics (S5, S8) and Owner → staff in the same clinic (S9) | Reproduced in Chrome, Brave and Firefox | **Critical** | 6.2 |
| F2 | **Sign-out does not reach other tabs.** They keep patient data on screen (S4), and their WebSockets stay open as the signed-out user (S7) | Reproduced in all three | High | 6.2 |
| F3 | Simultaneous refresh in several tabs: a losing tab clears the shared session (S1) | Reproduced: Brave 4 of 19 rounds; controlled timing in all three. **Against B1 (8.3): Firefox 19 of 30 rounds (23 of 30 with both tabs in one window), Brave 1 of 30, Chrome 0 of 30.** Stock control: 0, 1 and 0 such rounds (Firefox in one window: 0), plus 9 Brave rounds and 1 Chrome round where only the losing tab went to `/login` | Medium. Frequent in Firefox if B1 deploys without A3a. **With A3a (8.4): 0 of 30 in every browser, and 0 of 30 in Firefox in one window** | 6.2, 6.3, 8.3 |
| F4 | A tab opened by typed address, bookmark or `noopener` link wipes the shared session (S2). **Partly fixed in the working tree 2026-12-25 (client concern 7, not deployed):** a tab opened on a public page no longer wipes it; an app page opened in a new tab still does, and now tells the other tabs (A4 part 1, [ADR-014](../ARCHITECTURE.md)) | Reproduced in all three; reproduced again in a browser 2026-12-25 with the user manual | Medium | 6.2 |
| F5 | An idle background tab reaches its own 10-hour limit and signs out every tab, including the one in use (S3) | Reproduced in all three (simulated clock) | Medium | 6.2 |
| F6 | A tab whose session was ended elsewhere stays on its page and keeps sending requests without an `Authorization` header (401, no redirect) | Reproduced (S1–S4) | Medium (part of F3–F5) | 6.2 |
| F7 | Store updates write stale tokens back to `auth-storage`, including an already blacklisted refresh token (S6) | Reproduced in all three | Medium | 6.2 |
| F8 | Signing out and in again in the same tab keeps the clinic-users list of the previous clinic in a module cache | Verified (code); not reproduced in a browser | Low | 6.4 |
| F9 | Deprecated `pms_patient_cases_v1` and `pms_patient_note_case_links_v1` localStorage keys (case titles, descriptions, referral details, alert notes) are never cleared | Verified (code) | Low | 6.4 |
| F10 | **Tabs loading at the same moment after the access token expired.** The page-load refresh (`verifyAuth()` → `silentRefresh()` in `store/auth.store.ts`) has no check for another tab's newer token. The losing tab's `logout()` clears every tab, even when the new token is already visible (found 2026-12-06) | Reproduced, 10 rounds per browser. Stock view: Chrome 9, Brave 3, Firefox 1. **B1: Chrome 9, Brave 9, Firefox 10** | Medium (pre-existing; near-certain with B1). **With A3a (8.4): 0 of 10 in every browser, against B1 and the stock view** | 8.3 |

**Server:**

| ID | Finding | Status | Severity | Section |
|---|---|---|---|---|
| B1 | A password change or reset does not end existing sessions. Covers the in-app change, forgot-password reset and first-login change. An Owner's change of a staff member's email resets that person's password but also ends nothing (code). Self-service `reset-password` blacklists only the refresh token it is sent | Reproduced (3 flows); Verified (code, 2 flows) | **High** | 9 |
| B2 | Simultaneous refreshes of one refresh token all succeed and create parallel valid chains | Reproduced on runserver and Gunicorn/Uvicorn. **Fixed by task B1 (2026-12-06; deployed 2026-12-06 together with A3a, 8.5).** Its deployment depended on A3a (8.3) | Medium | 8 |
| B3 | Logout blacklists any refresh token it is sent. Owner X revoked Owner Y's session | Reproduced | Medium | 9 |
| B4 | Logout refuses a request without a valid access token (401), so an expired session cannot be revoked. A stale refresh token after rotation gets 400, and the newer token stays valid | Reproduced | Medium | 9 |
| B5 | Access tokens keep working for up to 10 hours after logout. There is no sign-out-everywhere: ending one device's session leaves the others valid | Reproduced | Medium | 9 |
| B6 | The app's sign-out never calls the server's logout, so the refresh token stays valid for 7 days and can be renewed | Verified (code; already in ARCHITECTURE) | Medium | 9, 10 |
| B7 | WebSockets authenticate once, when they connect. Nothing closes them on sign-out or revocation | Verified (code); client side Reproduced (S7) | Part of F2 | 6.2 |
| B8 | `flushexpiredtokens` is not scheduled. Outstanding-token rows store the full token string | Verified | Low | 9 |

**Library:**

| ID | Finding | Status | Severity | Section |
|---|---|---|---|---|
| L1 | axios 1.13.3: 35 unique advisories (plus 6 withdrawn duplicates). None is exploitable in Malasakit's browser bundle as used today | Verified (code search, bundle inspection, advisory data) | Low | 11 |

**Holds as intended:**
- Server-side clinic scoping. With Owner Y's token, clinic X's patient returned 404 for GET and for PATCH, and Y's patient list contained only clinic Y's patient (Reproduced in process).
- New records take their clinic and author from the token's user, not from the screen (Verified, code; for example `apps/clinical_templates/serializers.py:58-64` sets `clinic` and `created_by` from the request user). This is why records created from a stale tab land under the second user (F1).
- Deactivating a user refuses both their refresh and access tokens (Reproduced).

## 6. Investigation A: cross-tab behaviour

### 6.1 How a session works today (Verified, code)

**Token storage:**
- `localStorage` holds `access_token`, `refresh_token`, `user` and the persisted Zustand store `auth-storage` (`user`, `tokens`, `isAuthenticated`; `store/auth.store.ts:258-264`).
- `localStorage` is shared by every tab of the same site and browser profile.

**"Browser closed" marker:**
- `session_active` in `sessionStorage` is per tab.
- `verifyAuth()` deletes the shared tokens when it is missing (`store/auth.store.ts:165-171`).
- A tab opened without an opener has no marker.

**Inactivity:**
- Each tab ticks every second against its own `lastActivityRef`.
- `last_activity` in `localStorage` is written on activity but read only when the hook starts (`hooks/useInactivityLogout.ts:32-62`).
- So a tab does not see activity in other tabs.

**Silent refresh** (`lib/axios.ts`, Release 1 version):
- One refresh per tab (`refreshInFlight`, line 111).
- After a refused refresh, the tab signs out unless the stored refresh token has changed in the meantime.
- `endSession()` (line 143) removes the token keys and sets `window.location.href = '/login'`.

**Sign-out** (`logout()`, `store/auth.store.ts:100-113`):
- Removes the token keys, `last_activity` and `session_active`.
- Clears the React Query cache (`queryClient.clear()`) and the clinic-settings cache.
- Does all of this in **this tab only**. It does not call the server, tell other tabs, or reload the page; the router moves to `/login`.

**Cross-tab coordination:** none. There is no `storage` listener, BroadcastChannel, Web Lock, IndexedDB or service worker in `frontend/src` (Verified by search).

**WebSockets:**
- Five hooks open sockets with the access token in the `bearer` subprotocol: `useLiveOccupancy.ts:83`, `useUnreadCount.ts:82`, `clinic-messages/useWebSocket.ts:90`, `useCalendarSocket.ts:180`, `useNotifications.ts:133`.
- The server checks the token once, at connect (`apps/common/ws_auth.py`).

### 6.2 Scenarios and results

Each scenario ran on the same scratch build of the working tree in Chrome, Brave and Firefox, unless stated.

| # | Scenario | Result | Status |
|---|---|---|---|
| S1 | **Simultaneous refresh.** Three tabs; tab A's access token replaced with an expired one; all three tabs navigate at the same instant | **Chrome:** 5 rounds, one refresh accepted per round, the others refused, no sign-out. **Brave:** 19 rounds in 5 runs. A tab signed out and **emptied the shared storage in 4 rounds** (4 of 5 runs; a run stops at its first sign-out). In 1 round the backend accepted two refreshes. **Firefox:** 8 rounds. In 7 of them **all three refreshes were accepted** (the backend race, B2: three valid chains); in the eighth, two were accepted and one refused. No sign-out. After a sign-out in Brave, the remaining tabs stayed on their pages and sent requests without `Authorization` (401) | Reproduced |
| S1c | **Controlled timing.** The winning tab's refresh answer held for 2.5 s so the loser's refusal lands first | In all three browsers: the losing tab went to `/login` and cleared both tokens. The winner's in-flight requests got 401, one of them sent with no `Authorization` header. The winner then stored its new tokens and recovered | Reproduced |
| S2 | **New tab without an opener** (typed address or bookmark, and a `noopener` link) | The new tab lands on `/login` and **deletes the shared tokens**. The first tab still shows the user, and its next requests get 401 without `Authorization` and no redirect. A `window.open` with an opener was fine (the marker is copied) | Reproduced |
| S3 | **Idle background tab.** Tab B left idle; its clock moved forward 10 hours (only in B); tab A in use | Tab B signed out and deleted the shared tokens. Tab A still showed the user, and its next requests got 401 without `Authorization` | Reproduced (simulated clock; a real 10-hour run was not done) |
| S4 | **Sign-out in one tab.** Tab B on the client list | Tab B kept the patient and the user's name on screen. Its requests went without `Authorization` (401) and it did not redirect. After navigating inside B, the list was empty, still with no redirect. Tokens were not written back. (The harness's socket recorder saw no sockets in this run, a harness limitation; S7 covers sockets) | Reproduced |
| S5 | **Account switch, different clinics (Owner X → Owner Y).** Tab A signed in as Owner X on the client list; in tab B: sign out, then sign in as Owner Y | **Before tab A navigates** (Firefox detail run): A still shows X's name and clinic X's synthetic patient, after B signed out and after Y signed in. **After A navigates:** the header still shows **Owner X**, the list shows **clinic Y's** patient, and every request returns 200 **with Y's token**. `/auth/me/` with the stored token returns Owner Y | Reproduced |
| S6 | **Persisted copy of the tokens** | Right after a refresh in tab A, both copies matched. A profile save in A (`PATCH /api/users/me/`) rewrote `auth-storage` with tokens that no longer match. A profile save in tab B, loaded before the refresh, rewrote it with the **pre-refresh refresh token, which is already blacklisted**. Cause: the refresh writes `auth-storage` directly but not the Zustand state in memory, so the next store update persists the sign-in tokens held in memory | Reproduced |
| S7 | **WebSockets across sign-out and switch** | Tab A (Owner X) had three sockets open: occupancy, presence, notifications. After tab B signed out, **all three stayed open as X**. After Y signed in and A navigated, A closed X's sockets and opened three as Y (calendar, presence, notifications), still under X's name | Reproduced |
| S8 | **Open patient record across a switch** | Tab A had clinic X's synthetic patient record open. After the switch in B, A still showed the record and X's name. A simulated return to the tab (`visibilitychange` and `focus`) sent no request, and the record stayed | Reproduced |
| S9 | **Same clinic, Owner X → staff user of clinic X** | Tab A kept Owner X's name, the Owner role label and Owner menus. Dashboard and setup requests returned 200 using the staff user's token | Reproduced |

**Exposure (Suspected; depends on how clinics use the app, Requires production confirmation):** F1 needs a shared browser profile and a tab left open from the earlier session. Examples:
- a front-desk computer shared by several staff;
- a practitioner who works at two clinics with two accounts and switches accounts in one browser.

### 6.3 Root cause of S1 (Reproduced with a storage-write trace)

A scratch tracer recorded each `localStorage` write and removal for the token keys, with a millisecond timestamp. It recorded key names only, never values. Brave, run 4, round 2 (timestamps are the last five digits of the millisecond clock):

| Time | Tab | Event |
|---|---|---|
| …719 | C | Refresh answered **200**; C stores the new `access_token`, `refresh_token` and `auth-storage` |
| …719 | B | Refresh answered **401** (the token was already rotated by C) |
| …720 | B | B checks whether another tab stored a newer refresh token. It still reads the old value and runs `endSession()`: removes `access_token`, `refresh_token` and `auth-storage`, then goes to `/login` |
| later | A, C | Shared storage is empty. A and C stay on their pages; their next requests carry no `Authorization` header |

**Cause:** a write in one tab becomes visible to another tab after a delay. The lab (section 7) measured up to 12 ms in Chrome, 3 ms in Brave and 52 ms in Firefox. B's check ran 1 ms after C's write, so B saw the old value and cleared the session. A check-then-clear across tabs is not safe without a cross-tab lock, plus a grace period or a store that is consistent across tabs.

### 6.4 Where patient data lives in the browser, and what clears it

The requirement: sign-out, an account switch or the end of a session must clear every patient-related item in **every** tab.

| Store | What it can hold | Where | Cleared by sign-out today? | Other tabs today | Proposed |
|---|---|---|---|---|---|
| React component state on open pages | Patient lists, records, forms, unsaved note text | Tab memory | Only in the signing-out tab, by leaving the page | **Kept** (S4, S5, S8) | Full page replacement in every tab (A1, A5) |
| React Query cache (`lib/queryClient.ts`, defaults) | Every API response: patients, notes, invoices, reports | Tab memory | `queryClient.clear()`, signing-out tab only | **Kept** | Same, through the full page replacement |
| Zustand memory (`useAuthStore`) | User profile, tokens | Tab memory | Reset in the signing-out tab | **Kept**, and can be written back to storage (S6) | Tokens leave the store (A2); tabs discarded (A1) |
| `auth-storage` (persisted Zustand) | User profile, tokens, `isAuthenticated` | `localStorage`, shared | Removed | Rewritten by any tab's next store update (S6) | Persist the user only (A2) |
| `access_token`, `refresh_token`, `user` | Tokens and user profile | `localStorage`, shared | Removed | Shared | Written and cleared by one token module only (A2) |
| `last_activity` | Timestamp | `localStorage`, shared | Removed | Not read by other tabs | Becomes the shared activity clock (A4) |
| `session_active` | Marker | `sessionStorage`, per tab | Removed in that tab | — | Replaced by asking open tabs (A4). Superseded in part (2026-12-25, working tree, not deployed): the marker stays; a tab with no marker on a public page runs as a guest instead of wiping the session, and an app page in a new tab wipes it and announces it (ADR-014) |
| Module cache `_cache` (`hooks/useClinicSettings.ts:11`) | Clinic email and SMS flags | Tab memory | Yes (`invalidateClinicSettingsCache`) | Kept | Page replacement |
| Module cache `cachedClinicUsers` (`features/appointments/hooks/useClinicUsers.ts:29`) | Clinic staff names and roles | Tab memory | **No.** `resetClinicUsersCache()` has no caller | Kept | Page replacement after sign-out, even in the same tab (A5) |
| WebSockets (five hooks) | Live notifications, presence, occupancy, calendar, messages | Tab | Closed when that tab's pages unmount | **Stay open** as the signed-out user (S7) | Page replacement closes them (A1); server closes sockets on revocation (B4) |
| Deprecated `pms_patient_cases_v1`, `pms_patient_note_case_links_v1` (`features/patients/patientCases.storage.ts`; still imported read-only by `AppointmentView.tsx`) | Legacy case titles, descriptions, referral details, alert notes, note links | `localStorage`, shared, not per user | **No** | — | Delete the keys at sign-in and sign-out; remove the module (A5, C) |
| `reg_onboarding_token`, `reg_user_email`, `reg_clinic_name` (`AdminRegister.tsx`) | Sign-up onboarding token, email, clinic name | `sessionStorage`, per tab | No | — | Clear when onboarding ends and at sign-in (A5) |
| `diary_view_<userId>`, Diary practitioner choice, discipline options | Display preferences and ids, no patient data | `localStorage` | No | — | Keep (Verified: no patient data) |
| Print previews | Document HTML in an `<iframe srcdoc>` | Tab memory | Closed with the dialog | — | Page replacement. Print responses are `no-store` (Release 1) |
| Browser HTTP cache | API responses | Browser profile | — | — | API JSON caching headers were **not assessed**. Print responses are `no-store` |
| IndexedDB, Cache Storage, service workers | Not used | — | — | — | — |

**Why a full page replacement** (`location.replace(...)`): it is the only single action that drops all of these at once in a tab:
- React state and the query cache;
- Zustand memory and module caches;
- WebSockets and timers.

The guard prototype showed this works (6.5).

### 6.5 Tab-guard prototype (scratch frontend copy only; Proposed)

**Design** (`tabSession.ts`, 63 lines, plus small hooks in a copy of `lib/axios.ts` and `store/auth.store.ts`):
- **Binding:** each tab is bound to the user id it was loaded or signed in for.
- **Check before each request:** the request interceptor compares the bound user with the stored `user`. If they differ, it cancels the request and replaces the page: `/login` if the user signed out, `/dashboard` if someone else signed in.
- **Events between tabs:** BroadcastChannel `malasakit-auth` carries `signed-in {userId}` and `signed-out` events, **never tokens**. A `storage` listener on the `user` key and a check on `visibilitychange` back it up.
- **Server check:** every request carries `X-Tab-User: <bound user id>`, which is not a secret. A scratch authentication class returns **409** `tab_user_mismatch` when the token's user differs, and the client treats a 409 as a switch.

**Results** (Chrome 158 and Firefox 162; Brave not run with the guard):

| Scenario | Current build | With the guard |
|---|---|---|
| S4 sign-out | Tab B keeps the patient and name; 10 requests without `Authorization` | B goes to `/login` at once: no patient, no name, **0 requests** after sign-out |
| S5 switch | Tab A shows X's name over clinic Y's patients | B's sign-out had already discarded A. A shows `/login` with nothing from X or Y; **0 requests** |
| S7 sockets | X's three sockets stay open; Y's sockets open under X's name | **0 sockets** in A after sign-out; none opened as Y |
| S8 open record | Record stays on screen | A at `/login` |
| S9 same clinic | Owner screens with the staff token | A at `/login`, 0 requests |

**Server half, in-process** (`guard_api.py`):

| Request | Result |
|---|---|
| X's token, tab bound to X | 200 |
| Y's token, tab bound to X | **409** |
| Y's token, no header | 200 (older frontends unaffected) |

**Unit tests** (scratch copy, `npm test`): 20 pass, 1 fail.
- The failure is "a request with no stored token is sent without an Authorization header".
- It is an expected side effect: the tab binding persists between tests, and the test's fake window has no `location.replace`.
- The real implementation needs a reset hook for tests.

`vite build` of the copy passed.

**Why both halves are needed** (Proposed): the client check reads `localStorage`, which can lag another tab's write by up to 52 ms (section 7). In that window a request could still leave with the new token under the old screen. The server's 409 closes the gap. The client check stops the screen from showing the wrong user in the first place.

**Production requirement:**
- `X-Tab-User` is a custom header, and production calls the API cross-origin.
- `CORS_ALLOW_HEADERS` must add it. `backend/config/settings.py` sets none, so django-cors-headers uses its defaults.
- **Requires production confirmation** with a preflight check after deployment.

**Not covered by the guard:** S1–S3 and S6. Tasks A2–A4 address them.

## 7. Investigation B: coordination mechanisms (standalone pages)

**Setup:**
- A standalone page (`lab/index.html`) on 127.0.0.1:3031, a secure context, with no application code and no tokens.
- Three tabs per browser. Waits used `MessageChannel`, because background tabs throttle timers to about 1 second.

| Test | Chrome 158 | Brave 1.100 | Firefox 162 |
|---|---|---|---|
| Web Locks and BroadcastChannel present | Yes | Yes | Yes |
| Waiter granted after the holder released | 0.8 ms | 0.9 ms | Immediate (measured −2 ms; see the note below the table) |
| `ifAvailable` while held | false | false | false |
| Waiter with `AbortSignal.timeout(500)` in a background tab | `TimeoutError` after 924 ms | after 1,319 ms | after 1,001 ms |
| Lock released when the holder tab closes | Yes, within 0.07 s | 0.08 s | 0.03 s |
| Lock released when the holder's renderer crashes | Yes, 419 ms | Yes, 3 ms | Not tested (no BiDi command) |
| Holder frozen (page lifecycle) | Waiter **not** granted within 4 s; `steal` recovered it | Same | Not tested |
| BroadcastChannel and `storage` events sent to a frozen tab | Queued: 5 of 5 delivered on unfreeze | Same | Not tested |
| BroadcastChannel delivery (median / p95 / max) | 0.7 / 1.8 / 2.2 ms | 0.4 / 1.2 / 2.1 ms | ≤ 1 / ≤ 1 / 2 ms |
| `storage` event delivery | 0.6–0.7 / 1.1–1.6 / 2.0 ms | 0.4–0.5 / 0.9–1.0 / 2.0 ms | ≤ 1 / ≤ 1 / 2 ms |
| A `localStorage` write visible in another tab | 0.6–0.7 / 5.3–6.4 / **12.2 ms** | 0.4–0.5 / 1.8–2.1 / **3.1 ms** | ≤ 1 / ≤ 1 / **52 ms** |
| Naive `localStorage` lock (write owner, wait, re-read), 3 tabs, 100 rounds | 30 ms wait: 0 double owners. 2 ms wait: **20** rounds with two owners | 0 and **17** | 0 and 0 |
| Web Locks around a simulated refresh, re-reading `localStorage` inside the lock, 100 rounds | Exactly one refresh in 100 | 100 | **70** (30 rounds refreshed twice) |
| Stale read after the grant (second lab) | 0 of 100 | Not run | **97** waiters read the old value; the new value appeared 1–4 ms after the grant (median 1, p95 2) |
| Web Locks with the value in IndexedDB, 100 rounds | Exactly one refresh in 100 | Not run | Exactly one in 100 |

Firefox rounds its timers to 1 ms, and each tab has its own time origin, so cross-tab differences of a millisecond or two can come out negative. Those are shown as "≤ 1 ms" or "immediate". The 52 ms maximum is a real delay.

**Conclusions** (Verified for the three tested browsers):
1. **Web Locks:**
   - They give mutual exclusion across tabs, and the lock is released when a tab closes or crashes.
   - A frozen holder blocks other tabs until `steal`.
   - So hold the lock only around the refresh request, with a time limit.
2. **Re-reading inside the lock:** in Firefox, `localStorage` can show the old value for a few milliseconds after a lock is granted, so re-reading it inside the lock is **not enough** there. Either:
   - keep a token version in IndexedDB, which was consistent in every round; or
   - wait for the `storage` event, with a short grace period, before trusting a refusal.
3. **Event delivery:** BroadcastChannel and `storage` events reach background and frozen tabs within about 2 ms (queued while frozen). They suit sign-out and switch announcements that carry events only.
4. **Locks built on `localStorage` are unsafe:** 17–20% of rounds had two owners with a 2 ms wait.
5. **Hidden-tab timers** run about once per second, so short timeouts in background tabs fire late.

**Documented support** (MDN browser-compat-data, read 2026-12-06; only Chrome, Brave and Firefox were tested):

| API | Chrome | Firefox | Safari | Others |
|---|---|---|---|---|
| Web Locks (`navigator.locks.request`) | 69 | 96 | 15.4 | Edge, Chrome Android and Safari iOS follow their engine |
| BroadcastChannel | 54 | 38 | 15.4 | Same |
| `storage` event | 1 | 45 | 4 | Edge 15 |
| SharedWorker | 5 | 29 | 16 | Chrome Android 148 |

**Fallbacks:**

| Missing API | Fallback |
|---|---|
| `navigator.locks` | Keep the per-tab single refresh, the version check and the grace period. Never clear the session on a refusal that may be stale |
| BroadcastChannel | `storage` events on a dedicated event key carry the same events |

## 8. Investigation C: backend refresh rotation race

### 8.1 Investigation (2026-12-06)

**Root cause** (Verified, code):
- SimpleJWT 5.5.1's `TokenRefreshSerializer.validate()` checks the blacklist, issues the new pair, and blacklists the old token in separate statements, with no lock.
- Under READ COMMITTED, concurrent requests all pass the check.

**Method:** N refresh requests with the same refresh token, released at the same instant, 10 trials per N. Each trial then checked:
- whether each new refresh token could itself be refreshed;
- whether each new access token worked;
- whether a replay of the original token was refused (it always was, 401).

**Results**, successful refreshes per trial:

| N | Stock, runserver | Stock, Gunicorn + 2 Uvicorn workers | Row lock, runserver | Row lock, Gunicorn |
|---|---|---|---|---|
| 2 | 2 in 10 of 10 trials | 2 in 9 of 10 (1 in the other) | 1 in 10 of 10 | 1 in 10 of 10 |
| 3 | 3 in 10 of 10 | 3 in 10 of 10 | 1 in 10 of 10 | 1 in 10 of 10 |
| 5 | 4–5 | 4–5 | 1 in 10 of 10 | 1 in 10 of 10 |
| 10 | 4–9 (58 of 100 requests) | 4–8 (56 of 100) | 1 in 10 of 10 | 1 in 10 of 10 |

Every extra success produced a distinct refresh token that could itself be refreshed, and a working access token: **parallel valid chains**, each renewable for 7 days at a time. No run returned a 5xx. (Reproduced.)

**Prototype** (scratch `scratch_refresh.py`, Proposed):

```python
class AtomicTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        jti = UntypedToken(attrs['refresh'])[api_settings.JTI_CLAIM]   # signature and expiry only
        with transaction.atomic():
            list(OutstandingToken.objects.select_related(None)
                 .select_for_update(of=('self',)).filter(jti=jti))
            return super().validate(attrs)                              # blacklist check, rotate, blacklist
```

- ~~**`select_related(None)` is required:** the default queryset outer-joins the nullable user, and PostgreSQL refuses `FOR UPDATE` on the nullable side of an outer join. The first attempt without it returned 500.~~ **Superseded (2026-12-06): this explanation was wrong.** Verified on PostgreSQL 18.4 in the B1 scratch database:
  - the outer join comes from `OutstandingToken`'s default ordering (`ordering = ("user",)`, which sorts by the user's `-created_at`), not from `select_related`;
  - `select_for_update().filter(jti=…)` fails with "FOR UPDATE cannot be applied to the nullable side of an outer join" **with or without** `select_related(None)`;
  - `of=('self',)` is what made the prototype work (`FOR UPDATE OF "token_blacklist_outstandingtoken"`, join still present);
  - the implementation uses `.get(jti=…)`, which clears the ordering, so its query has no join at all, and keeps `of=('self',)` as a safeguard (8.2).
- **No migration.** It needs a view that uses this serializer at `api/auth/token/refresh/` (`config/urls.py:109`), or `SIMPLE_JWT['TOKEN_REFRESH_SERIALIZER']`.
- **Requires production confirmation:** Render PostgreSQL's isolation level (READ COMMITTED is expected) and `WEB_CONCURRENCY`.

**Consequence for the frontend:** with the lock, the losers of a race always get 401. A tab must not treat that 401 as "signed out" while another tab's refresh succeeded (A3).

### 8.2 Task B1 implementation: atomic refresh-token rotation (2026-12-06)

**Status:** Implemented and tested on 2026-12-06. ~~Not committed, pushed or deployed.~~ Superseded (2026-12-06): committed as `bee4b4e` and **deployed 2026-12-06** (section 8.5). B1 only: no frontend, logout, password, account-switch, token-lifetime, settings, dependency or schema change.

**Root cause, re-verified against the installed SimpleJWT 5.5.1 source** (`rest_framework_simplejwt/serializers.py`, `TokenRefreshSerializer.validate()`; `tokens.py`, `BlacklistMixin`):
1. `RefreshToken(raw)` checks the signature, expiry and type, and runs `check_blacklist()`, an `exists()` query.
2. It checks that the user is active and builds the new access token.
3. `blacklist()` runs `OutstandingToken.get_or_create` and `BlacklistedToken.get_or_create` for the presented token.
4. It sets a new `jti`, `exp` and `iat`, and `outstand()` saves the new refresh token.

There is no transaction (`ATOMIC_REQUESTS` is off) and no lock, so each query commits on its own. Every request that passes step 1 before another request's step 3 commits also succeeds: `get_or_create` absorbs the duplicate blacklist insert and returns the existing row. Each such request then issues its own new token.

**Files:**

| File | Change |
|---|---|
| `backend/apps/accounts/token_refresh.py` | **New.** `AtomicTokenRefreshSerializer` (subclass of SimpleJWT's `TokenRefreshSerializer`), `AtomicTokenRefreshView` (subclass of `TokenRefreshView`), `lock_outstanding_token()` |
| `backend/config/urls.py` | The `token_refresh` route (`api/auth/token/refresh/`) uses `AtomicTokenRefreshView`; the unused `TokenRefreshView` import is removed. Same path, name, request and responses |
| `backend/apps/accounts/test_token_refresh_rotation.py` | **New.** 18 tests (below) |

The route was chosen over `SIMPLE_JWT['TOKEN_REFRESH_SERIALIZER']` so that no setting changes and the wiring is visible where the endpoint is defined.

**Lock design** (one transaction per request):

| Step | What happens | Lock |
|---|---|---|
| 1 | `RefreshToken(raw)`: SimpleJWT's own checks (signature, expiry, type, blacklist). A token that fails gets 401 and nothing is written | None |
| 2 | `transaction.atomic()`, then (SQL captured on PostgreSQL 18.4) `SELECT "token_blacklist_outstandingtoken"."id" FROM "token_blacklist_outstandingtoken" WHERE "token_blacklist_outstandingtoken"."jti" = %s LIMIT 21 FOR UPDATE OF "token_blacklist_outstandingtoken"` | Row lock on this token's row. Other requests carrying the same token wait here |
| 3 | `super().validate()`: SimpleJWT decodes and verifies the token again, including a **new** blacklist query. Then: active-user check, new access token, blacklist the presented token, new `jti`/`exp`/`iat`, save the new token | Held |
| 4 | Commit, then the response. Any exception rolls back steps 2–3 | Released |

- **Re-check after the lock.** The deciding check is SimpleJWT's `check_blacklist()` inside `super().validate()`. It is a new query after the lock wait, and under READ COMMITTED it sees the winner's committed blacklist entry. A request that waited never relies on its step-1 result, which was read before the lock and may be stale. The step-1 check only refuses bad tokens early, without taking a lock.
- **Token-specific.** The lock covers one row, found by the unique `jti`. Other users and the same user's other sessions (other devices) never wait. There is no global or per-user lock. Each transaction locks one row, so there is no lock-ordering deadlock.
- **Missing row.** Sign-in (`RefreshToken.for_user`) and rotation always create the row. If one is missing (deleted by hand), SimpleJWT's `outstand()` creates it and then it is locked. A concurrent request inserting the same `jti` waits on the unique index, then finds the row and queues for the lock.
- **Settings preserved.** `ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`, both token lifetimes and the signing settings are unchanged. If rotation or blacklisting were switched off, the serializer would fall back to SimpleJWT's behaviour, because there would be nothing to consume.
- **Errors unchanged.** A losing request gets SimpleJWT's 401 `{"detail": "Token is blacklisted", "code": "token_not_valid"}`, the same answer as reusing an old token. The answers for invalid, tampered, expired, wrong-type and inactive-user tokens are unchanged; tests show the same results against the stock view. No new logging; no token in any message.
- **No migration.** `makemigrations --check --dry-run` → "No changes detected".

**Database environments:**

| Environment | Engine | Isolation | Row locks | Source |
|---|---|---|---|---|
| Production (Render) | PostgreSQL via `DATABASE_URL` (`dj_database_url`, `conn_max_age=0`, SSL required) | The project sets none, so the server default applies; READ COMMITTED expected | Supported | `backend/config/settings.py:272-298` (Verified). Isolation: **Requires production confirmation** |
| Local development | PostgreSQL (`DB_ENGINE`, `DB_NAME` from `backend/.env`; database `pms_Trial_DB`) | READ COMMITTED (server 18.4 default) | Supported | Verified |
| Project tests | PostgreSQL. Django creates and drops `test_pms_Trial_DB` for each command | READ COMMITTED (a test asserts it) | Supported | Verified |
| Scratch (B1) | PostgreSQL 18.4, `pms_scratch_b1` and `test_pms_scratch_b1` | READ COMMITTED, and REPEATABLE READ on purpose | Supported | Verified |
| SQLite | `backend/db.sqlite3` exists (gitignored), but no setting uses it | — | `select_for_update()` does nothing; the concurrency tests skip | Verified (settings) |

**Isolation matters for the answer, not for safety.** Under REPEATABLE READ (scratch, 40 HTTP trials) there was still exactly one success per trial, but 153 of the 160 losing requests got **500**. The cause was an `IntegrityError` on the unique `token_blacklist_blacklistedtoken_token_id_key`: their snapshot could not see the winner's entry, so the database's unique constraint refused the second blacklisting. B1 therefore needs READ COMMITTED to keep the 401 answer. ~~Production check before deploying: `SHOW default_transaction_isolation;` on the Render database → `read committed`.~~ Superseded (2026-12-06): a `psql` session does not show a level set by the app's own connection, for example through `DATABASE_URL` parameters. Use the two read-only checks in 8.3, Task B. The project's `DATABASES` has no `isolation_level` option (Verified).

**Tests in the project's test configuration** (`backend/.env` database settings; Django's own `test_pms_Trial_DB`; `REDIS_URL=` empty; one app per command):

`REDIS_URL= ./virt/bin/python manage.py test apps.accounts.test_token_refresh_rotation --noinput -v 2` → **Ran 18 tests, OK** (3.8 s). The final version of the file then passed 6 runs in a row: in the full regression (below) and 5 repeats, each "Ran 18 tests … OK" in 3.8–4.4 s. Results by test:

| Test (brief's letter) | What it does | Result |
|---|---|---|
| A `test_two_simultaneous_refreshes_rotate_once` | 2 requests at once, 5 rounds | 1 success and 1 × 401 per round; 1 live token; the winner's access token works on `/api/auth/me/` and its refresh token rotates again |
| B `test_three_five_and_ten_simultaneous_refreshes_rotate_once` | 3, 5 and 10 at once, 3 rounds each | 1 success per round |
| Forced overlap `test_with_forced_overlap_every_waiting_request_checks_again_under_the_lock` | 2, 5 and 10 requests. The rotating request is held until every request has run its first blacklist check | 1 success. Every loser's checks were `clear` (before the lock, stale) then `blacklisted` (after the lock) |
| Lock wait `test_a_request_that_waited_for_the_lock_checks_the_blacklist_again` | Step by step. The first request is paused mid-rotation, holding the lock | `pg_blocking_pids` showed the second request's backend waiting for the first. The second checked `clear`, waited, checked again → `blacklisted` → 401 |
| C `test_a_used_refresh_token_is_refused` | Reuse after a completed refresh | 401 "Token is blacklisted"; nothing written |
| D `test_different_users_refresh_at_the_same_time` | 5 users at once | 5 × 200, one new token each |
| D `test_the_lock_covers_one_token_only` | While one session's rotation holds its lock, another user and the same user's second session refresh | Both 200 while the lock was still held |
| E `test_an_error_during_rotation_rolls_everything_back` | A failure after blacklisting, and a failure while saving the new token | Nothing committed: the token is not blacklisted and no new token is saved. A retry rotates normally, once |
| F `test_invalid_expired_wrong_type_and_signed_out_tokens_are_refused` | Not a token, tampered signature, access token, expired, signed out (blacklisted) | 401 with SimpleJWT's messages; nothing written |
| F `test_an_inactive_users_token_is_refused_and_not_used_up` | Deactivated user | 401 "No active account found for the given token."; token not consumed |
| F `test_a_request_without_a_token_is_a_validation_error` | No `refresh` field | 400 |
| G `test_replays_of_a_rotated_token_are_all_refused` | 5 replays one after another, then 5 at once | All 401; no new session; one live token |
| `test_a_token_whose_outstanding_row_is_missing_is_still_used_once` | Row deleted; 5 at once, forced overlap | 1 success |
| `test_no_token_appears_in_log_records` | Rotation, replay and invalid token, with every log record collected down to DEBUG | No token segment in any record |
| `test_transactions_run_under_read_committed` | `SHOW transaction_isolation` inside a transaction | `read committed` |
| `test_refresh_route_uses_the_atomic_view_and_serializer`, `test_rotation_with_blacklisting_is_configured`, `test_refresh_rotates_the_token_and_blacklists_the_old_one` | Route wiring, settings, normal refresh | Pass |

The threads each use their own database connection (Django connections are per thread) and close it at the end. Users are synthetic (`@example.test`), each in its own synthetic clinic. Token values never appear in assertion messages or output: `grep -c eyJ` on every test and server log of this task → 0.

**Full backend regression** (project test configuration: `REDIS_URL= ./virt/bin/python manage.py test apps.<app> --noinput -v 2` from `backend/`, for each of the 20 apps in turn, one command each):

| App | Before B1 (baseline, 2026-12-06, 8:55 AM) | After B1 (9:29 AM) |
|---|---|---|
| accounts | 165, OK | **183, OK** (165 + the 18 new tests) |
| appointments | 30, OK | 30, OK |
| billing | 27, OK | 27, OK |
| clinical_templates | 42, OK | 42, OK |
| common | 35, OK | 35, OK |
| gateway | 49, OK | 49, OK |
| letters | 27, OK | 27, OK |
| messages | 4, OK | 4, OK |
| outcomes | 174, OK | 174, OK |
| patients | 146, OK | 146, OK |
| records | 15, OK | 15, OK |
| smsgateway | 22, OK | 22, OK |
| subscriptions | 49, OK | 49, OK |
| support | 4, OK | 4, OK |
| clinics, contacts, integrations, inventory, notifications, reports | 0 tests each | 0 tests each |
| **Total** | **789: 0 failed, 0 errors, 0 skipped** | **807: 0 failed, 0 errors, 0 skipped** |

`manage.py check` → "System check identified no issues (0 silenced)", exit 0 (before and after). `manage.py makemigrations --check --dry-run` → "No changes detected", exit 0 (before and after). The checks ran with `DB_NAME=pms_scratch_b1`, so the migration-history read did not touch `pms_Trial_DB`. CLAUDE.md says `apps.clinical_templates` has one failing test (`test_print_note_displays_creator`); it passed in both runs here, so that note is out of date. Superseded (2026-12-06): CLAUDE.md is corrected, with the evidence in 8.3.

Optional extra, run after the change only: `manage.py check --deploy` with the local development settings → 5 warnings.
- W008, W012, W016 and W018 appear because local `DEBUG` is on; `settings.py:458-461` turns on SSL redirect and secure cookies when it is off.
- W004 (`SECURE_HSTS_SECONDS` not set) is pre-existing: `settings.py` never sets it.

B1 did not change `settings.py` (identical to `HEAD`). HSTS is outside B1 and was not investigated.

**Mutation check (scratch environment):** the same test classes, run against SimpleJWT's stock view through a scratch URLconf (`b1_stock_urls`), detect the race: **Ran 18 tests, FAILED (failures=23)**.
- Seven test methods fail:
  - A: 2 of 2 succeeded in every round;
  - B: 3 of 3, 5 of 5, and 8–10 of 10;
  - forced overlap: every request succeeded;
  - lock wait: the second request never waited;
  - E: both failure points left the token blacklisted with no replacement, `(1, 1, set())`, so the session is lost;
  - missing row: 5 of 5 succeeded;
  - the route test, as expected.
- The other 11 pass against stock as well: normal refresh, settings, C, F, inactive user, missing field, logs, READ COMMITTED, both D tests and G. So validation and error behaviour are unchanged.

Against the B1 view in the same scratch environment: 18 tests, OK.

**HTTP race across processes (scratch environment):**
- Setup: Gunicorn with the project's `gunicorn.conf.py` (UvicornWorker, 2 workers), bound to 127.0.0.1:8012, ~~`DEBUG` off~~, database `pms_scratch_b1`, scratch signing key, `REDIS_URL=` empty.
  - **Superseded (2026-12-06): `DEBUG` was on in this run.** The scratch settings inherited `DEBUG=True` from `backend/.env`, and the command (`http_race.sh atomic 8012 10`) did not override it.
  - `DEBUG` changes error pages, not the refresh logic. The race was re-run with `DEBUG=False` through the section 8.3 setup (Release 1 site → B1), 10 trials each at N = 2, 5 and 10: exactly 1 success in 30 of 30 trials; all 140 losing requests got 401 "Token is blacklisted"; no refused body carried a token.
  - Stock control, also with `DEBUG=False`: at N=2, 2 successes in 4 of 5 trials; at N=5, 5 of 5 in all 5 trials.
- Method:
  - 10 trials for each N; each trial is a new synthetic user and token;
  - N connections are opened in advance and released together;
  - after the race, the token rows are counted;
  - every returned access token is tried on `/api/auth/me/` and every returned refresh token is refreshed again;
  - the original token is replayed once.

Successful refreshes per trial:

| N | B1 (READ COMMITTED) | Stock SimpleJWT (control) | B1 under REPEATABLE READ |
|---|---|---|---|
| 2 | 1 in 10 of 10 (10 × 200, 10 × 401) | 2 in 9 of 10, 1 in the other | 1 in 10 of 10 (losers: 9 × 500, 1 × 401) |
| 3 | 1 in 10 of 10 (20 × 401) | 3 in 10 of 10 | 1 in 10 of 10 (20 × 500) |
| 5 | 1 in 10 of 10 (40 × 401) | 5 in 10 of 10 | 1 in 10 of 10 (40 × 500) |
| 10 | 1 in 10 of 10 (90 × 401) | 4–10 per trial (75 of 100 requests) | 1 in 10 of 10 (84 × 500, 6 × 401) |

- **B1:** 40 successful and 160 refused requests; no 5xx. After every trial the user had exactly one live token. Every winner's new access token worked and its new refresh token refreshed.
- **Stock:** 174 of 200 requests succeeded. Every extra success was a working parallel session: its access token worked and its refresh token refreshed.
- **All variants:** the original token's replay after the race got 401 (40 of 40 each). No refused response carried a token. No token appeared in any server log.

**Limitations and remaining risks:**
- **READ COMMITTED is required** for the 401 answer (above). Requires production confirmation.
- ~~**Frontend interaction (Suspected, not measured).** With B1, the losing tab of a cross-tab refresh race always gets 401. The Release 1 frontend signs every tab out when its refresh is refused and the other tab's newer token is not yet visible (section 6.3). Before B1, the stock server usually let both tabs succeed, which hid the race. So B1 alone may make F3 sign-outs more frequent until A3 ships, most likely in Firefox and Brave. Before deploying B1: rerun the S1 browser scenario against a B1 backend, or ship B1 with A3. This is an owner decision.~~ **Superseded (2026-12-06): measured in section 8.3.** Against B1, the Release 1 frontend signed every tab out in 19 of 30 rounds in Firefox, 1 of 30 in Brave and 0 of 30 in Chrome. The `HEAD` frontend signed a single tab out at the first expiry in 30 of 30 rounds. B1 must not deploy on its own (8.3, Task D).
- **Logout racing a refresh of the same token.** Logout (`RefreshToken(token).blacklist()`) takes no lock. If it lands while a rotation of that token is in progress, logout answers 200 but the rotation can still issue a new token (Suspected from code; pre-existing; not tested). B2 should take the same row lock (`lock_outstanding_token()` inside a transaction).
- **No reuse detection.** A replay of a used token is refused but does not end the session that took the token over. That needs token families (B4).
- **Waiting requests hold a connection.** Each request waiting for the same token holds a database connection until the first commits; the rotation itself took milliseconds in these runs. The count is bounded by the simultaneous requests carrying one token. Stock requests also held one connection each. A wait does not block other requests in the same worker (8.3, Task C).
- **Pre-existing and unchanged:** a token whose user was hard-deleted gets a 500 (SimpleJWT 5.5.1 calls `User.objects.get()` without handling `DoesNotExist`; ~~Verified from code, not run~~ Superseded (2026-12-06): Reproduced in 8.3, Task C, with B1 and with the stock view). Outstanding-token rows still store the full token text (B8).

**Rollback:** in `backend/config/urls.py`, point `api/auth/token/refresh/` back to `rest_framework_simplejwt.views.TokenRefreshView` and restore that import. Then delete `apps/accounts/token_refresh.py` and `apps/accounts/test_token_refresh_rotation.py`. There is no schema or data change, and tokens issued under B1 stay valid under the stock view: same tables, same format. The frontend needs no change.

**Before deploying B1** (not done):
- Confirm the Render database isolation level (above). The exact read-only checks for the owner are in 8.3, Task B.
- ~~Decide on the frontend interaction (above).~~ Superseded (2026-12-06): measured in 8.3. B1 needs the Release 1 frontend and the small frontend change A3a live first. Follow the rollout sequence in 8.3, Task D.
- Deploy B1 separately from Release 1, after Release 1's watch period (Release 1 checklist, section 4). B1 raises the count of 401 answers on `/api/auth/token/refresh/`, because each losing simultaneous refresh now gets 401 instead of 200.

**Cleanup and validation** (2026-12-06, after the tests):

| Check | Result |
|---|---|
| Scratch servers | Stopped: nothing listening on 127.0.0.1:8012 and no Gunicorn process. Nothing was listening on :8000 or :3000; this task did not use them |
| Scratch databases | `pms_scratch_b1` dropped with `dbctl.py drop`, which refuses any name except the two scratch ones. Neither `test_pms_scratch_b1` nor `test_pms_Trial_DB` is left. Remaining local databases: `pms_DB`, `pms_Trial_DB`, the `postgres` maintenance database (which `dbctl.py` connects to) and two others this task did not touch |
| Scratch signing key | Deleted |
| `pms_DB` and `pms_Trial_DB` | `pg_stat_database` read at 9:05 AM, 9:23 AM, 9:41 AM and 1:19 PM. Rows inserted, updated and deleted, and the rollback count, are identical in all four. The commit counters rose a little in both, including `pms_DB`, which nothing in this task connects to. They also rose between 9:41 AM and 1:19 PM, when this task ran nothing against any database. Most likely background maintenance (not traced). Server 18.4, `read committed` |
| Release 1 and other uncommitted files | `shasum -a 256 -c` against the 30 files hashed before B1 → **26 OK**. The 30 are the Release 1 code and tests, `frontend/package.json`, the performance-audit and security documents, and the three main development documents. The 4 that differ are the documents updated by this task: `ARCHITECTURE.md`, `CHANGELOG.md`, `FEATURES.md` and this plan |
| Git | `main` at `b24bd8b`; no stash; nothing staged or committed. `git status --short` has 32 entries, exactly 3 more than before B1: ` M backend/config/urls.py`, `?? backend/apps/accounts/test_token_refresh_rotation.py` and `?? backend/apps/accounts/token_refresh.py` |
| Token values | `grep -rl eyJ` over the 82 scratch logs and scripts → 0 files. In the repository, the only match is the `grep -c eyJ` command quoted in this section |

### 8.3 B1 pre-deployment verification (2026-12-06)

**Status:** verification only, **no application change**. B1's three files are byte-identical before and after this check (SHA-256). Nothing is committed, pushed or deployed. B2, B3 and the cross-tab work were not started.

**Decision: B1 is not safe to deploy on its own.**
- With the **current Release 1 frontend**, Firefox ended the session in every tab in **19 of 30** simultaneous-refresh rounds, and in 23 of 30 with both tabs in one window. The stock refresh view gave 0 of 30 in both setups.
- With the **`HEAD` frontend** (presumably what production runs until Release 1 ships; Requires production confirmation), B1 signs a single tab out at the first access-token expiry whenever the page sends several requests at once: **30 of 30** rounds, 10 per browser. The stock view gave 0 of 30.
- B1 should ship only after the Release 1 frontend and a small frontend change ("A3a", Task D below) are live, or together with A3a.
- The production isolation level still needs confirming (Task B).

#### Setup (scratch; removed afterwards)

| Part | Details |
|---|---|
| Code | Backend: the working tree (Release 1 and B1). Frontends: production builds (`vite build`, `VITE_API_BASE_URL=/api`) of the working tree (Release 1) and of `HEAD` (`git archive HEAD frontend`, same `node_modules`) |
| Database | `pms_scratch_b1v`, migrated from the repository. Local PostgreSQL 18.4, READ COMMITTED |
| People and records | Synthetic Owners X and Y in two synthetic clinics, one synthetic patient each; extra synthetic users for Task C. `.invalid` email addresses; random passwords kept in a mode-600 scratch file and never printed |
| Backends | Gunicorn with the project's `gunicorn.conf.py` (UvicornWorker, 2 workers), **`DEBUG=False`**, scratch signing key, `REDIS_URL=` empty, in-memory channel layer, local media and email. **:8022** B1 (the working tree as it is). **:8023** the same code with SimpleJWT's stock `TokenRefreshView` on the refresh path (control; scratch URLconf). Task C only: **:8024** B1 with `lock_timeout` 1 s, **:8025** B1 under REPEATABLE READ, **:8026** B1 with the database port closed, **:8027** B1 with one worker |
| Sites | A scratch static server and same-origin proxy for `/api`, `/media`, `/static` and `/ws`, as in production. **:3040** Release 1 → B1; **:3041** Release 1 → stock; **:3042** `HEAD` → B1; **:3043** `HEAD` → stock |
| Browsers (headless, 1600 × 1000) | Chrome for Testing 158.0.8127.18 and Brave 1.100.62 (Chromium 158.0.8127.108), DevTools protocol; Firefox Developer Edition 162.0b5, WebDriver BiDi. A fresh profile for every run. Chromium: the tabs share one window (one visible, one hidden). Firefox: each tab in its own window (both visible), unless "one window" is stated |
| Isolation | The browsers could not reach :8000, :3000 or any host but 127.0.0.1 (DevTools request blocking; Firefox banned ports and a dead proxy). The only outside request attempted was Google Fonts, which was blocked. The developer's :8000 and :3000 were never contacted |
| Tracing | A script loaded before each page recorded, with millisecond times: `localStorage` writes, removals and `storage` events for the token keys, and the start and end of every XHR. Token values appear only as 8-hex FNV-1a hashes |

**Method, scenario 1:**
1. Both tabs are signed in as Owner X. Tab B is opened as a normal second tab, with the same-session marker.
2. Tab A's stored access token is replaced with an expired one for the same user (made by a scratch script with the scratch key). The harness waits until tab B sees it.
3. Both tabs navigate to the client list at the same instant (busy-wait to a shared time; spread at most 1 ms). Each page sends three API requests at once.
4. Recorded: who refreshed, what each tab stored or cleared, how many live refresh tokens the server holds, and whether each tab still works.
5. "Works" is checked by one more navigation per tab: not on `/login`, no 401 left unrecovered, no request without `Authorization`, and at least one 2xx.

#### Task A: frontend compatibility (Reproduced, scratch)

**Scenario 1: simultaneous refresh in two tabs, three requests each, 30 rounds per browser.** Release 1 frontend.

| | Chrome, B1 | Chrome, stock | Brave, B1 | Brave, stock | Firefox, B1 | Firefox, stock |
|---|---|---|---|---|---|---|
| Refresh calls per round | 2 (one per tab) | 2 | 2 | 2 (1 once) | 2 | 2 |
| Rounds where both refreshes succeeded (parallel sessions on the server) | **0** | 28 | **0** | 17 | **0** | 30 |
| Losing tab took the other tab's new token and carried on | 30 | 1 | 29 | 2 | 11 | — (no loser) |
| Losing tab went to `/login`; the other tab kept working (its write landed after the clear) | 0 | 1 | 0 | 9 | 0 | 0 |
| **Global sign-out:** shared tokens deleted, both tabs broken | **0** | 0 | **1** | 1 | **19** | 0 |
| Live refresh tokens on the server after the round | 1 in 30 | 2 in 28, 1 in 2 | 1 in 30 | 2 in 17, 1 in 13 | 1 in 30 | 2 in 30 |

In every global sign-out the losing tab cleared the shared storage **0–2 ms after** the winning tab stored its new token, and the new token's `storage` event reached the losing tab 0–2 ms after the clear (Firefox; Brave: 4 ms and 2 ms). The losing tab went to `/login`. The winning tab **stayed on its page** with the patient list on screen, and its next requests went out without `Authorization` and got 401 with no redirect (F6). The server still held the winner's valid new token, but no tab had it any more.

**Why B1 changes the picture:**
- With the stock view, a losing request is refused as soon as the winner's blacklist row exists. That is before the winner has issued its new token and answered. In Brave, 9 of 30 losers cleared storage 1–9 ms **before** the winner's write landed: the losing tab alone went to `/login`. More often the stock view simply let both succeed: Firefox 30 of 30, the parallel-session bug B1 fixes.
- With B1, a losing request waits for the winner's commit, so its 401 arrives about when the winner's response does. In Chromium the winner's new token had already reached the loser when its 401 arrived, so it reconciled. The 401 arrived after the winner's write: Chrome 2–6 ms (median 3); Brave 2–8 ms in 27 of 29 rounds (median 4), and 62 and 388 ms in the two rounds where the hidden tab won. In Firefox the write reaches the other tab a few milliseconds later. That is consistent with the earlier lab measurement (section 7: up to 52 ms in Firefox), so the loser's check still read its own refused token and ran `endSession()`.

**Scenario 1, the brief's questions (Release 1 frontend, B1):**

| Question | Chrome | Brave | Firefox |
|---|---|---|---|
| Does the losing tab clear the shared tokens? | 0 of 30 | 1 of 30 | **19 of 30** |
| Does it sign the other tab out? | No | Yes, in that 1 round | **Yes, in those 19 rounds.** The other tab is not sent to `/login`. It keeps the patient list on screen and its requests fail without `Authorization` (F6). The user must sign in again |
| Does it go to `/login` unnecessarily? | No | 1 of 30 | 19 of 30. The session was valid: the server held the winner's new token |
| Does it keep stale in-memory state? | Yes, pre-existing and unchanged by B1: the Zustand store keeps the pre-refresh pair, and a later store update writes it back to `auth-storage` (F7). Requests are unaffected because they read the direct keys. In the sign-out rounds the other tab also keeps its screens and query cache with no tokens | same | same |
| Does it reconcile the updated token? | 30 of 30 | 29 of 30 | 11 of 30 |

**Page-load path: both tabs reload at the same instant with an expired access token (10 rounds per browser).** Each tab runs `verifyAuth()`: `/auth/verify-token/` answers 401, then `silentRefresh()`. Release 1 frontend; this code is unchanged since `HEAD`.

| Result per 10 rounds | Chrome | Brave | Firefox |
|---|---|---|---|
| **Global sign-out, B1** | **9** | **9** | **10** |
| Global sign-out, stock | 9 | 3 (and 1 where only the losing tab went to `/login`) | 1 |
| Both refreshes succeeded, stock (parallel sessions) | 1 | 5 | 9 |

In every global sign-out, the losing tab's `silentRefresh()` got 401 and `verifyAuth()` called the store's `logout()`, which clears the shared tokens. That path has **no** check for another tab's newer token, unlike `lib/axios.ts`. In Chrome and Brave the winner's token had already reached the losing tab 1–9 ms **before** it cleared. So this is a pre-existing gap: Chrome lost 9 of 10 rounds even against the stock view. B1 makes the loss near-certain in every browser. Realistic triggers are several Malasakit tabs loading together after their access token expired, for example tabs restored when the browser starts with the per-tab marker restored (not tested), or two tabs reloaded within a few milliseconds.

**Other scenarios** (Release 1 frontend unless stated):

| Scenario | Frontend → backend | Chrome | Brave | Firefox |
|---|---|---|---|---|
| **Single tab, first expiry**, three requests at once (10 rounds, a fresh sign-in each) | **`HEAD` → B1** | **signed out 10 of 10** (refresh answers 200, 401, 401) | **10 of 10** | **10 of 10** (200, 401, and one aborted by the redirect) |
| | `HEAD` → stock | 0 of 10; all three refreshes succeeded every round, so three parallel sessions | 0 of 10 (same) | 0 of 10 (same) |
| | Release 1 → B1 | 0 of 10; one refresh (200), all requests recovered | 0 of 10 | 0 of 10 |
| **Controlled order:** tab A's refresh answer held 1 s (6 rounds) | Release 1 → B1 | 1 round: A won and B's 401 arrived first, so B cleared the storage and went to `/login`; A then stored its tokens and recovered. 5 rounds: B won and A took B's token | 1 of 6 (same pattern) | 3 of 6 |
| | Release 1 → stock | no sign-out; both refreshes succeeded in 4 of 6 rounds | no sign-out; 4 of 6 | no sign-out; 6 of 6 |
| **Scenario 2, staggered:** B's refresh is sent only after A's new token reached B (5 rounds) | Release 1 → B1 | 5 of 5 recovered (B got 401 32–75 ms after A's write and retried with A's token) | 5 of 5 (37–92 ms) | 5 of 5 (45–53 ms) |
| **Scenario 3, several requests in both tabs:** from the scenario 1, one-window and controlled runs (552 tab-rounds) | Release 1 → B1 and stock | Each tab made at most one refresh call per expiry: 550 tab-rounds with one call, 2 with none (the tab's requests left after the other tab's write). With B1 the winning session stayed valid on the server in every round (1 live token). In the global sign-outs the browser lost it (scenario 1) | | |
| **Scenario 4, background tab:** B frozen (Chromium `Page.setWebLifecycleState`) or hidden (Firefox) while A's token expired twice (2 rounds) | Release 1 → B1 | A refreshed twice (200, 200); after resuming, B used the stored token without a refresh; both tabs usable; 1 live token | same | same (hidden, not frozen) |
| **Scenario 5, account switch X → Y** (1 round) | Release 1 → B1 | Tab A kept Owner X's name and clinic X's patient after B signed out and after Y signed in. After navigating, A showed **Owner X's name with clinic Y's patient**; all 10 requests used **Y's token** (200); `/auth/me/` with the stored token returned Y | same | same |
| | Release 1 → stock | The same in every respect (control): Owner X's name with clinic Y's patient, 10 of 10 requests 200 with Y's token | same | same |
| Idle tab: B's clock moved 10 hours ahead (1 round; S3, unrelated to B1) | Release 1 → B1 | B signed out and deleted the shared tokens; A stayed on its page and its 4 requests went without `Authorization` | same | same |

**Account isolation is not fixed.** B1 changes nothing about F1, the Critical account-switch finding. It reproduced in all three browsers against B1, and identically against the stock view.

**What else holds:**
- A single tab with the Release 1 frontend handles B1 correctly (one refresh per expiry).
- A delayed tab recovers when the new token is already visible.
- A background tab that resumes uses the newest token.
- B1 left exactly one live refresh token per round on the server in all 249 measured B1 rounds. In the 198 measured stock rounds: 1 token in 38, 2 in 130 and 3 in 30, which are parallel sessions.
- Runs: 44 (456 rounds), none with a harness error.

**Firefox with both tabs in one window** (one visible, one hidden, as in the Chromium runs; scenario 1, 30 rounds each):
- B1: **23 of 30** global sign-outs. The loser cleared 0–2 ms after the winner's write, and the new token's `storage` event arrived 0–3 ms after the clear. 7 losers reconciled.
- Stock: no global sign-out. Once the losing tab alone went to `/login` (it cleared 1 ms before the winner's write). Both refreshes succeeded in 27 of 30 rounds.

So the Firefox result does not come from the separate windows.

#### Task B: PostgreSQL isolation level

**Why it matters:** B1's losing request gets 401 only under READ COMMITTED (8.2). Under REPEATABLE READ or SERIALIZABLE, B1 still allows exactly one rotation, but the losers get **500**.

**Local and scratch (Verified, read-only, 2026-12-06):**
- PostgreSQL 18.4. `default_transaction_isolation = read committed` (source: default). `pg_db_role_setting` has no rows, so there are no per-database or per-role overrides. `PGOPTIONS` is not set.
- `lock_timeout`, `statement_timeout` and `idle_in_transaction_session_timeout` are all `0` (no limit; defaults).
- Inside a read-only transaction on the app's own Django connection (scratch settings): `transaction_isolation = read committed`.

**Production (Render): Requires production confirmation.** It was not accessed, and no credentials were asked for or used. What the code shows (Verified):
- `DATABASES` comes from `DATABASE_URL` through `dj_database_url.parse(conn_max_age=0, ssl_require=True)`, plus keepalive and `connect_timeout` options (`settings.py:272-298`);
- there is no `isolation_level` and no `options` entry, and `ATOMIC_REQUESTS` is off.

The level can still differ in three ways:
- the server, database or role default, set by the provider or by `ALTER DATABASE … SET` or `ALTER ROLE … SET`;
- query parameters in `DATABASE_URL`, because dj-database-url 3.0.1 copies every parameter into `OPTIONS` (for example `?options=-c default_transaction_isolation=…`);
- `PGOPTIONS` in the service environment.

**Two checks are needed: one in the database and one through the app.** A `psql` session shows the server, database and role defaults. It does not show what the app's connection adds. Demonstrated on scratch:

| Scratch backend configuration | psql-style `SHOW default_transaction_isolation` | The app's `SHOW transaction_isolation` |
|---|---|---|
| As the project (no option) | read committed | read committed |
| Django `OPTIONS['isolation_level']` = REPEATABLE READ | read committed | **repeatable read** |
| `PGOPTIONS='-c default_transaction_isolation=repeatable read'` (same effect as a URL `options` parameter) | repeatable read | repeatable read |

**Check 1, for the owner or database administrator.** Read-only. Connect with `psql` as the **application's database role** to the production database:

```sql
SELECT version();
SHOW default_transaction_isolation;
BEGIN READ ONLY;
SHOW transaction_isolation;
ROLLBACK;
SHOW lock_timeout;
SHOW statement_timeout;
SHOW idle_in_transaction_session_timeout;
SELECT coalesce(d.datname, '(all databases)') AS database,
       coalesce(r.rolname, '(all roles)') AS role,
       s.setting
FROM pg_db_role_setting rs
LEFT JOIN pg_database d ON d.oid = rs.setdatabase
LEFT JOIN pg_roles r ON r.oid = rs.setrole
CROSS JOIN LATERAL unnest(rs.setconfig) AS s(setting)
WHERE s.setting ~ '^(default_transaction_isolation|transaction_isolation|default_transaction_read_only|lock_timeout|statement_timeout|idle_in_transaction_session_timeout)=';
```

**Check 2, in the Render shell of the backend service.** Read-only: the transaction is read-only and rolled back. It prints setting values and two yes/no lines, never the connection string:

```bash
python manage.py shell -c "
from django.db import connection, transaction
with transaction.atomic():
    with connection.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        for name in ('transaction_isolation', 'default_transaction_isolation', 'lock_timeout', 'statement_timeout', 'idle_in_transaction_session_timeout'):
            cur.execute('SHOW ' + name)
            print(name, '=', cur.fetchone()[0])
    transaction.set_rollback(True)
options = connection.settings_dict.get('OPTIONS', {})
print('isolation_level option set:', 'isolation_level' in options)
print('libpq options set:', 'options' in options)
"
```

Both were run on scratch to check syntax and output:
- check 1, through psycopg2, against `pms_scratch_b1v`: `read committed` twice, `0` three times, no override rows;
- check 2, with the scratch settings: `transaction_isolation = read committed`, both options `False`.

**Expected result:** `read committed` in both checks. The deciding value is `transaction_isolation` in check 2, and both "option set" lines should be `False`.

**If production is not READ COMMITTED:**
- **Safety holds:** exactly one rotation per token still holds, because a token can be blacklisted only once (unique constraint; 8.2).
- **Losers get 500 instead of 401.** In scratch under REPEATABLE READ: 153 of 160 losers in 8.2, and 18 of 20 in Task C below. The error is an `IntegrityError` on `token_blacklist_blacklistedtoken_token_id_key`, logged at ERROR with a traceback for every lost race.
- **Release 1's request interceptor** treats a 5xx as "refresh unavailable": no sign-out, but the request that triggered it fails with an error.
- **The page-load path signs out anyway.** Release 1's page-load check (`verifyAuth` → `silentRefresh`) treats any failure as a sign-out and clears every tab.
- **The `HEAD` frontend** signs out on any refresh failure.
- **Not tested:** SERIALIZABLE (expected: serialization failures, also 500).
- **What to do:** do not deploy B1 as it is, and **do not change the database setting** to suit it, because that affects the whole app. Proposed fix (not built): one of
  - B1 sets `SET TRANSACTION ISOLATION LEVEL READ COMMITTED` as the first statement of its own transaction; or
  - B1 answers a duplicate-blacklist `IntegrityError` under the lock with SimpleJWT's 401.

#### Task C: B1 error handling

**Code review** (Verified against `apps/accounts/token_refresh.py` and the installed SimpleJWT 5.5.1, DRF and Django 5.2.7 source). B1 adds no `try`/`except` of its own, except for the missing-row case. Every error leaves `transaction.atomic()` as an exception, so the database rolls back everything the request wrote.

| Case | Where it is decided | Answer | Database afterwards |
|---|---|---|---|
| Not a token, tampered, expired, wrong type, or already blacklisted (seen before the lock) | Step 1: `RefreshToken(raw)` raises `TokenError`; `TokenViewBase.post` turns it into `InvalidToken` | 401 `{"detail": <SimpleJWT message>, "code": "token_not_valid"}` | Nothing written, no lock taken |
| Lost a simultaneous race | Step 3: SimpleJWT's `check_blacklist()`, a new query after the lock wait | 401 "Token is blacklisted" (READ COMMITTED) | The loser wrote nothing |
| Inactive user | Step 3: SimpleJWT's `USER_AUTHENTICATION_RULE` | 401 "No active account found for the given token." (the body has no `code`) | Rolled back; the token still works after reactivation |
| No `refresh` field | DRF field validation, before `validate()` | 400 | — |
| Hard-deleted user | Step 3: SimpleJWT calls `User.objects.get()` and does not handle `DoesNotExist` (pre-existing; the app itself deactivates and soft-deletes, `clinics/views.py:423-425`) | 500 | Rolled back |
| Database errors: lock timeout, connection lost, duplicate key under REPEATABLE READ, any other error | Not handled. DRF's handler ignores non-API exceptions, so Django answers | 500. With `DEBUG=False`: Django's generic page `<h1>Server Error (500)</h1>` | Rolled back: the token is not used up and no new token is saved |
| Database unreachable | The connection fails at step 1's first query | 500, generic page | Nothing written |

**Logging:**
- B1 logs nothing itself.
- A 500 is logged by `django.request` at ERROR: "Internal Server Error: /api/auth/token/refresh/" plus the traceback. It goes to the console (INFO) and `backend/logs/django.log` (ERROR), both through `ScrubSensitiveFilter`.
- That filter removes `?token=` values, emails and phone numbers. It does not look for bare JWTs, so the protection is that no message contains one.
- Tracebacks carry the exception text only, not the request body or SQL.
- No `ADMINS` is set, so nothing is emailed.
- The access log uses Uvicorn's format through Gunicorn's handlers: client address, method, path with any query string, and status. For example `"POST /api/auth/token/refresh/ HTTP/1.1" 401`. The refresh token travels in the JSON body, so it never appears there.

**Fault injection (Reproduced, scratch, 4:27 PM).** Every backend runs the working-tree code with `DEBUG=False` against `pms_scratch_b1v`. The Task C backends are :8024 (`lock_timeout` 1 s, through `PGOPTIONS`), :8025 (REPEATABLE READ), :8026 (database port closed) and :8027 (one worker). Lock tests hold the presented token's row with `SELECT … FOR UPDATE` in a separate session, and `pg_stat_activity` confirmed that the refresh was waiting on that lock. Tokens were minted for synthetic users with the scratch key and kept in memory only.

| Fault | Answer | Time | Database afterwards | Same token afterwards |
|---|---|---|---|---|
| Garbage, tampered signature, expired, access token sent as refresh, reuse after rotation; missing field | B1 (:8022) and stock (:8023) identical: 401 "Token is invalid", "Token is expired", "Token has wrong type" or "Token is blacklisted", code `token_not_valid`; missing field 400; first use 200 with `access` and `refresh` | — | — | — |
| Inactive user | 401 "No active account found for the given token." (B1 and stock) | — | Nothing written | 200 after reactivation (both) |
| Hard-deleted user | 500 on B1 **and stock** (SimpleJWT's `User.objects.get`; pre-existing) | — | Rolled back | — |
| 5 simultaneous refreshes × 5 trials, READ COMMITTED | Each trial: 1 × 200 and 4 × 401 "Token is blacklisted" | — | 1 new live token per trial | — |
| The same under REPEATABLE READ (:8025) | 1 × 200 per trial; losers 18 × 500 and 2 × 401 | — | 1 new live token per trial | — |
| Lock held 1 s by a session that then blacklists the token and commits (READ COMMITTED) | **401 "Token is blacklisted"** | 1.08 s | The holder's blacklist entry only; no new token | — |
| The same, but the holder rolls back | 200 | 1.08 s | Rotated normally | — |
| The first case under REPEATABLE READ | 500 (`IntegrityError`, duplicate blacklist entry) | 1.09 s | The holder's blacklist entry only; no new token | — |
| Lock held 3 s, no lock timeout (the local default) | 200 once the holder rolled back | 3.08 s | Rotated | — |
| Lock held 3 s, `lock_timeout` 1 s (:8024) | 500 (`LockNotAvailable`) | 1.32 s | Nothing written | 200 |
| The waiting request's database session terminated (`pg_terminate_backend`) | 500 (`OperationalError`) | 1.09 s | Nothing written | 200 |
| Database unreachable (:8026) | 500 (`OperationalError`, connection refused) | — | Nothing written | 200 on :8022 |
| Unexpected error after the blacklist write: a temporary trigger in the scratch database fails the new token's insert, then is dropped (0 left) | 500 (`InternalError`) | — | **The blacklist entry was rolled back**; no new token | 200 |
| One worker (:8027): other requests while a refresh waits 2 s on the lock | The waiting refresh: 200 after 2.09 s. A GET to the same worker: 405 in 0.007 s. A refresh of another token: 200 in 0.03 s | — | — | — |

**Leak checks:**
- Every 500 body was Django's generic page (`<title>Server Error (500)</title>`). None contained a traceback, driver or database name, table or constraint name, SQL, `jti`, or any token text. The 401 and 400 bodies are SimpleJWT and DRF messages only.
- The log text written during the run (7 files) contains no `eyJ` and none of the minted tokens or `jti` values. There are 25 "Internal Server Error" entries, one per 500, each with a traceback that ends with the exception message:
  - `User.DoesNotExist`;
  - `IntegrityError` on `token_blacklist_blacklistedtoken_token_id_key`, with `DETAIL: Key (token_id)=(<row id>) already exists`;
  - `LockNotAvailable: canceling statement due to lock timeout`;
  - `connection to server at "localhost" (::1), port 5499 failed: Connection refused`;
  - `server closed the connection unexpectedly`;
  - the injected trigger's message.
- So the server logs name the database host and port, constraint names and internal row ids for these errors, but never credentials, token text or `jti` values. That is Django's standard error logging, unchanged by B1.
- Access-log lines carry the path and status only, for example `"POST /api/auth/token/refresh/ HTTP/1.1" 500`.

**Conclusions:**
- **Under READ COMMITTED the losing request gets the intended answer:** 401 "Token is blacklisted", code `token_not_valid`, the same as reusing an old token. It waits only for the winner's transaction.
- **Every database error rolls back the whole refresh.** The presented token stays usable and no new token is left behind. No half-rotated state was found.
- **A lock wait holds only requests that carry the same token.** It does not block the worker: Django 5.2's ASGI handler gives each request its own thread for database work (source), and the one-worker test confirms it.
- **No error response exposes database or token details.**
- **Pre-existing, not caused by B1:** a hard-deleted user's token gives 500 with the stock view too. The app itself deactivates and soft-deletes users.
- **Timeouts:** no lock or statement timeout is set locally. Render's values are printed by checks 1 and 2 (Task B). Without a timeout, a waiting request waits as long as the lock holder runs, and the holder is another refresh of the same token.
- **Optional hardening (Proposed; not needed before deployment):**
  - B1 could set `SET LOCAL lock_timeout` to a few seconds, so a stuck holder cannot keep same-token requests waiting. They would get a 5xx, which Release 1's request path treats as "refresh unavailable", keeping the session.
  - A deleted user's token could get SimpleJWT's 401 instead of a 500 (pre-existing; low priority).

#### Task D: rollout

**Can B1 deploy on its own? No.** By frontend version:

| Frontend running in the browser | What B1 changes | Evidence |
|---|---|---|
| `HEAD` (presumably production today, until Release 1 ships; also any tab left open from before a frontend deploy) | Every 401 starts its own refresh, the rotated refresh token is thrown away, and any refresh failure clears every tab. With B1, a page that sends several requests at the first expiry gets one success and several 401s, so the user is signed out | "Other scenarios", single tab: signed out in 30 of 30 rounds (stock 0 of 30, with three parallel sessions each time) |
| Release 1, request path (`lib/axios.ts`) | One refresh per tab. A refused refresh signs out unless the other tab's new token is already visible. With B1 the losing tab always gets 401, about when the winner stores its token | Scenario 1: Firefox 19 of 30 global sign-outs (23 of 30 in one window) |
| Release 1, page-load path (`verifyAuth` → `silentRefresh`, unchanged since `HEAD`) | No check for another tab's token. Any refresh failure calls `logout()`, which clears every tab | Page-load table: 28 of 30 global sign-outs with B1 (stock: 13 of 30) |

**Smallest required frontend change ("A3a", ~~Proposed; not built~~ Superseded (2026-12-06): implemented in the working tree as described below, results in 8.4).** A3a is the first, minimal part of A3. It needs neither A2 nor any new browser API:
1. **`lib/axios.ts`, refused refresh** (lines 182–184). Before `endSession()`, wait until the stored refresh token changes or a grace period ends. The wait listens for the `storage` event on `refresh_token` and re-reads on a short poll, up to about 3 s. If the token changed, retry with it; if not, end the session.
2. **`store/auth.store.ts`, `silentRefresh()`.** On a refused refresh (400 or 401), do the same wait and re-read. If another tab stored a newer pair, use it instead of returning `null`, so `verifyAuth` does not call `logout()`.
3. **Re-check before clearing.** Clearing after a refused refresh must first confirm that the stored refresh token is still the one that was refused, so a newer token written by another tab is never deleted.
4. **Tests:** unit tests with fake `storage` events in `frontend/tests/session-refresh.test.mjs`; this harness's scenario 1, reload and controlled-timing runs in Chrome, Brave and Firefox.
5. **Acceptance:**
   - no sign-out in 30 scenario-1 rounds and 10 reload rounds per browser against B1;
   - a genuinely refused session still signs out every tab, within the grace period plus 1 s.
6. **Size:** about 40 lines plus tests, in two files.
7. **Out of scope** (full A3, A1 and A4): Web Locks, BroadcastChannel and the token version, so two tabs still send two refresh calls per expiry; the account-switch guard; new tabs and inactivity.

**Revised rollout sequence:**
1. Release 1, as in its checklist.
2. Confirm production READ COMMITTED (Task B).
3. A3a, as its own small frontend release.
4. Wait about a day, so that few tabs still run an older frontend. A tab keeps the code it loaded until it reloads; after a sign-out it loads the new code. A stale tab after B1 costs that user one extra sign-in.
5. B1 on its own. Watch the 401 and 5xx counts and the latency on `/api/auth/token/refresh/`.

This verification did not assess B2 or B3.

#### Commands and evidence

All scripts ran from the session's scratch folder, never from the repository. Results are as printed.
- **Browser runs:** one harness (`scenarios.py`; DevTools protocol for Chrome and Brave, WebDriver BiDi for Firefox), run by `batch.sh` (39 runs, finished 4:13 PM) and `extra.sh` (5 runs: the Firefox one-window pair and the three stock account-switch runs, finished 4:23 PM). 44 runs and 456 rounds in all, none with a harness error. Results were summarised by `analyze.py`.
- **Isolation:** check 1 run through psycopg2 and check 2 through `manage.py shell` with the scratch settings, both against `pms_scratch_b1v`. Outputs are in Task B.
- **Fault injection:** `faults.py` against :8022–:8027, 4:27–4:28 PM, 18 seconds. Outputs are in Task C.
- **The print-note test in CLAUDE.md**, scratch settings, `REDIS_URL=` empty, test database `test_pms_scratch_b1v` (created and destroyed by the runner):
  - `HEAD` copy (`git archive HEAD backend`, `b24bd8b`): `manage.py test apps.clinical_templates --noinput -v 2` → "Ran 9 tests in 4.333s, FAILED (errors=1)". The error is `test_print_note_displays_creator`: `AttributeError: 'ClinicalNote' object has no attribute 'template_name'`.
  - Working tree, same command → "Ran 42 tests in 43.016s, OK", including that test.
  - So the test fails without the Release 1 print fix (chunk 0) and passes with it, as the Release 1 entry recorded. CLAUDE.md is corrected to say so.
- **B1 unchanged:** `shasum -a 256 -c` for `token_refresh.py`, `test_token_refresh_rotation.py` and `config/urls.py`: see the cleanup table below.

**Cleanup and validation** (2026-12-06, 4:42–4:45 PM):

| Check | Result |
|---|---|
| Scratch servers and browsers | Stopped. Nothing is listening on :8022–:8027, :3040–:3043 or the browsers' debugging ports (9340–9499), and no Gunicorn, proxy or harness browser process is left. Nothing was listening on :8000 or :3000, and this task never contacted them |
| Scratch database | `pms_scratch_b1v` dropped with `dbctl.py drop`, which refuses any other name. The fault-injection trigger and function had been dropped before that (0 left). `test_pms_scratch_b1v` was created and destroyed by the test runner. Remaining local databases: `pms_DB`, `pms_Trial_DB`, `postgres` and two others this task did not touch |
| `pms_DB` and `pms_Trial_DB` | `pg_stat_database` read at 2:43 PM, 3:35 PM and 4:42 PM. Rows inserted, updated and deleted, and rollbacks, are identical in all three. The commit counters rose by the same 234 in both, including `pms_DB`, which nothing in this task connects to (as in 8.2; most likely background activity, not traced) |
| Scratch secrets and copies | Deleted: the scratch signing key, the synthetic-account file, the frontend builds, the browser profiles, scratch media and the `HEAD` copy (its `node_modules` link was removed first). The empty `frontend/node_modules/.vite-temp` folder left by the `HEAD` build was also removed |
| Token values | No token-shaped string (`eyJ` followed by 10 or more token characters) in the remaining scratch files, in `docs/` or in CLAUDE.md. The results hold token values only as 8-hex hashes |
| B1, Release 1 and other uncommitted files | `shasum -a 256 -c` against the 34 files hashed before this task → **29 OK**. The 34 are B1's three files, the Release 1 code and tests, `frontend/package.json`, the security and performance-audit documents, the three main development documents and CLAUDE.md. B1 and all Release 1 files are byte-identical. The 5 that differ are the documents updated here: CLAUDE.md, `ARCHITECTURE.md`, `CHANGELOG.md`, `FEATURES.md` and this plan |
| Git | `main` at `b24bd8b`; no stash; nothing staged or committed. `git status --short` has 34 entries, 2 more than before: ` M CLAUDE.md` and ` M docs/development/performance-audit/REGRESSION_AND_DATA_INTEGRITY_CHECKLIST.md`. The checklist's note about the print-note test is marked Superseded |
| Kept | The harness, scripts, results and logs (9 MB, with no keys, passwords or tokens) remain in the session's scratch folder for the A3a acceptance runs. That folder is not durable |

### 8.4 Task A3a: cross-tab hand-off after a refused refresh (2026-12-06)

**Status:** Implemented and tested. ~~Not committed, pushed or deployed.~~ Superseded (2026-12-06): committed as `3cf4149` and **deployed 2026-12-06** (section 8.5). Frontend only: B1, the backend refresh logic, database settings and dependencies are unchanged (SHA-256; axios still 1.13.3). F1 (account switch) is **not** fixed.

**Audit before the change** (the code as Release 1 left it):
- **Request path,** `lib/axios.ts:177-186`. A refused refresh (400, 401, or a 200 without an access token) signed the tab out at once, unless the stored refresh token had *already* changed at that moment. `endSession()` then removed `access_token`, `refresh_token`, `user` and `auth-storage` for every tab, with no further check.
- **Page-load path,** `store/auth.store.ts:51-53`. `silentRefresh()` returned `null` on any error, with no check at all. `verifyAuth()` then called `logout()`, which clears every tab.
- **Measured effect** (8.3): with B1, the losing tab's 401 arrives within about 2 ms of the winner's write. In Firefox, and on page load in every browser, the loser cleared the winner's new token.

**What changed:**

| File | Change |
|---|---|
| `frontend/src/lib/axios.ts` | New exports: `REFRESH_HANDOFF` (`graceMs` 3000, `pollMs` 100), `isRefreshTokenReplaced(refused)` and `waitForRefreshTokenReplacement(refused)`. The wait resolves `true` as soon as the stored refresh token differs from the refused one. It resolves `false` when the grace period ends or the tokens are removed (a sign-out elsewhere). It listens for the `storage` event and also re-reads every 100 ms, because a write can be visible before its event arrives, or the other way round. On a refused refresh the interceptor now waits, then retries with the newer token or ends the session. `endSession(refused)` clears nothing if a newer token is stored by then |
| `frontend/src/store/auth.store.ts` | `silentRefresh()`, on error: if the refresh was refused (400/401), wait as above; on any other error, check once without waiting. If another tab stored a newer pair, return its access token, so `verifyAuth()` continues with it instead of calling `logout()`. Otherwise `null`, as before. One import added |
| `frontend/tests/session-refresh.test.mjs` | 10 new tests (below), a fake `storage` event and `sessionStorage`, and the real store loaded for the page-load path. Timers that play "the other tab" are cancelled between tests |

**Unchanged on purpose:**
- one refresh at a time per tab, and two tabs still send two refresh calls per expiry (no Web Locks; full A3);
- a network or server error on the request path keeps the session and returns a retryable error;
- on page load, a network or server error with no newer token still signs out, as before;
- `logout()` (the Sign out button) and every other sign-out;
- the new-tab wipe (F4), the per-tab inactivity clock (F5), the stale `auth-storage` copy (F7) and F1.

**Behaviour now:**
- A losing tab carries on with the winner's tokens. It waits only until they are visible: 0–11 ms in scenario 1, and about 1 s when the winner's answer was held for 1 s.
- A genuinely refused session (revoked, expired or blacklisted with no newer token anywhere) still signs every tab out, **3.0 s later than before**.
- During the wait, the requests that met the 401 stay pending. New requests in that tab can start another refresh with the refused token, which is also refused (seen in the `refused` runs: 2, sometimes 3, refused calls per tab).

#### Tests (2026-12-06)

**Frontend unit tests** (`frontend/`, `npm test`, the real `lib/axios.ts` and `store/auth.store.ts` through Vite, with a fake SimpleJWT backend):
- **Before the change:** 21 tests, 21 pass.
- **After:** `npm test` → **31 tests, 31 pass, 0 fail**. The 10 new tests:
  - the shipped values, 3000 ms and 100 ms;
  - request path:
    - a refusal that arrives 60 ms before the other tab's write: one refresh call, all three requests retried with the other tab's token, newer token kept, no sign-out;
    - the same with no `storage` event (found by re-reading);
    - a `storage` event acted on at once (under 150 ms with the re-read set to 10 s);
    - a genuinely refused session signs out once the grace period ends, not before;
    - a sign-out in another tab during the wait ends the session at once;
  - page load:
    - the losing tab uses the winner's tokens (`verifyAuth()` true, `/auth/me/` with the winner's token);
    - a genuinely refused session signs out after the grace period;
    - a network failure never deletes a newer token another tab stored;
    - unchanged: a network failure with no newer token signs out at once.
- **Mutation check:** the same 31 tests against the two files as they were before A3a (copied back temporarily, then restored and compared byte for byte) → 23 pass, **8 fail**: exactly the 8 A3a behaviours. The two that pass check behaviour that must not change.
- `npm run build` → exit 0. `npm run lint` → 515 problems, the same total as before. The changed files have only the pre-existing `no-explicit-any` at `auth.store.ts` (the `catch (error: any)` in `verifyAuth`). One new `prefer-const` finding was fixed before the final run.

**Backend** (unchanged; run as requested): `DB_NAME=pms_scratch_a3a REDIS_URL= ./virt/bin/python manage.py test apps.accounts --noinput` → **Ran 183 tests, OK**, including B1's 18 rotation tests. The test database was created and destroyed by the runner.

**Browser regression** (same scratch setup and harness as 8.3; `DEBUG=False`; synthetic Owners X and Y). Builds of the working tree with A3a for two sites: **:3040** → B1 (:8022) and **:3041** → stock refresh (:8023). Two-tab rounds settle at least 4.5 s, longer than the grace period. 40 runs and 324 rounds, 0 errors. One run (`reload2`, Chrome, stock) lost its DevTools connection after round 1 and was re-run in full. The only outside request attempted was Google Fonts, which was blocked.

| Scenario (rounds per browser) | Release 1 → B1 (8.3) | **A3a → B1** | A3a → stock |
|---|---|---|---|
| Scenario 1, simultaneous refresh in two tabs (30; stock 10): global sign-outs, Chrome / Brave / Firefox | 0 / 1 / **19** | **0 / 0 / 0** | 0 / 0 / 0 |
| Firefox, both tabs in one window (30) | **23** | **0** | — |
| Losing tab reconciled with the winner's token | 30 / 29 / 11 | **30 / 30 / 30** (the 401 came 0–11 ms after the winner's write) | every loser (2 / 2 / 1); both refreshes succeeded in 8 / 8 / 9 of 10 (the stock parallel-session bug) |
| Page load, both tabs reload together (10): global sign-outs | 9 / 9 / **10** | **0 / 0 / 0** | 0 / 0 / 0 (Release 1 against stock: 9 / 3 / 1) |
| Controlled order, A's answer held 1 s (6): a tab sent to `/login` | 1 / 1 / 3 | **0 / 0 / 0**. The loser waited about 1 s (1004–1011 ms) for A's token | — |
| Scenario 2, staggered (5): recovered | 5 / 5 / 5 | 5 / 5 / 5 | — |
| Single tab, first expiry (10; stock 5): signed out | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Scenario 4, background tab (2): both tabs usable | yes | yes | — |
| **New: genuinely refused session** (Owner X's tokens revoked on the server; both tabs expire together; 5, stock 3) | — | **every tab signed out in every round**. Storage cleared 2995–3025 ms after the refusal; `/login` 3.09–3.38 s after the navigation | the same: 2996–3021 ms |
| Scenario 5, account switch X → Y (1) | F1 reproduced | **F1 reproduced, unchanged:** Owner X's name with clinic Y's patient; 10 of 10 requests 200 with Y's token | — |
| Idle tab, 10 h clock (1; S3) | reproduced | reproduced, unchanged (out of scope, A4) | — |

- Per tab, at most one refresh call per expiry in the scenario 1 and page-load runs. The exception is the controlled-order runs in Firefox: 3 tab-rounds made a second, refused call while waiting.
- B1 left exactly one live refresh token on the server in all 219 measured B1 rounds. In the page-load runs, 1 round per browser in Chrome and Firefox showed two successful refreshes: the second tab started 52 ms and 256 ms after the first had stored its pair, so it rotated the new token (one live token, not a parallel session).

**Acceptance criteria from 8.3, Task D:**
- no sign-out in 30 scenario-1 rounds and 10 reload rounds per browser against B1: **met**;
- a genuinely refused session still signs out every tab within the grace period plus 1 s: **met** (3.0 s to clear; at most 3.47 s to `/login`, measured from the navigation).

**F1 (account switch) is not fixed.** Its root cause is untouched: requests read whatever token is stored, and nothing clears a tab's screens when another user signs in. That is A1. A3a does not make it worse. A wait ends as soon as the tokens are removed, so a sign-out followed by another user's sign-in during the wait ends the session instead of adopting the new user's token.

#### Remaining risks and limitations
- **Older frontends.** A tab still running the Release 1 code (or `HEAD`) has no hand-off, and can still clear the shared tokens once B1 is live. That is the reason for the wait between A3a and B1 in the rollout.
- **Two refresh calls per expiry remain** (one per tab), and the losing call is a 401 in the server's logs. Full A3 (Web Locks) removes it.
- **Slower genuine sign-out.** A revoked or expired session now reaches `/login` about 3 s later, and the requests that triggered it wait that long.
- **Extra refused refresh calls** can happen during the wait when the tab sends new requests (harmless 401s).
- **More than two tabs, tabs restored at browser start-up, Safari, Edge and mobile browsers:** not tested.
- **A very slow winner.** If the winning tab's answer takes more than 3 s to store, the loser still signs out every tab. This was not seen: the longest wait measured was 1.01 s with a deliberate 1 s hold.

#### Deployment readiness
- A3a is ready for review. It works with the stock refresh view running in production today (no regression: 0 sign-outs, unchanged single-tab behaviour) and with B1.
- **It depends on Release 1 being committed first.** `lib/axios.ts` and `tests/session-refresh.test.mjs` carry uncommitted Release 1 changes, so A3a cannot be committed or deployed before Release 1. `store/auth.store.ts` was unchanged by Release 1, so its diff is A3a only. An A3a-only patch of the three files was kept in the session's scratch folder (`a3a.patch`; not durable).
- **Revised rollout**, unchanged from 8.3 Task D:
  1. Release 1;
  2. confirm READ COMMITTED on Render;
  3. A3a as its own frontend release;
  4. about a day later, B1.
- **Rollback:** revert the three files to their Release 1 versions. No backend, data or configuration change.

**Cleanup and validation** (6:16 PM):

| Check | Result |
|---|---|
| Scratch servers, proxy and browsers | Stopped; nothing listening on :8022–:8027, :3040–:3043 or the debugging ports; no scratch process left. Nothing was listening on :8000 or :3000 |
| Scratch database | `pms_scratch_b1v` (re-created for these runs) dropped with `dbctl.py drop`. The test runner's `test_pms_scratch_a3a` was destroyed by the runner |
| `pms_DB` and `pms_Trial_DB` | At 5:10 PM and 6:16 PM: rows inserted, updated and deleted, and rollbacks, identical. Commit counters rose by 110 in both, as in 8.2 and 8.3 (background, not traced) |
| Secrets and copies | The scratch signing key, the synthetic-account file, the builds, the browser profiles and scratch media are deleted. No token-shaped string in the remaining scratch files; no `eyJ` in the scratch server logs |
| Files | `shasum -a 256 -c` against 38 files hashed before A3a → 36 OK. The 2 that differ are `frontend/src/lib/axios.ts` and `frontend/tests/session-refresh.test.mjs`, changed here. B1's three files, `frontend/package.json` and `frontend/package-lock.json` are unchanged. `npm ls axios` → 1.13.3 |
| Git | `main` at `b24bd8b`; no stash; nothing staged or committed. `git status --short`: the same 34 entries as before, plus ` M frontend/src/store/auth.store.ts` and `?? .claude/settings.json` (36 entries). That untracked file appeared at 6:22 PM, after cleanup; it was not written by this task and is left untouched. The documents updated for this task were already modified |

### 8.5 Deployment (2026-12-06)

**Status:** Release 1 (`5f561be`), A3a (`3cf4149`), the documentation (`ffb9351`) and B1 (`bee4b4e`) were committed by the owner and deployed on 2026-12-06. Phase 0 (`b24bd8b`, committed 2026-12-05) went out with them.

**What happened** (Verified from the local Git history and `git ls-remote`; deployment status owner-reported, production not accessed):
- The backend repository, Render (`cosdevsph/PMS`, which GitHub reports moved to `elpisoft/PMS`), received all three stages within about a minute, 6:45–6:46 PM: `5f561be`, `ffb9351`, then `bee4b4e`.
- The frontend repository, Vercel (`jeremiahpantaras/PMS`), was still at `7d8fddd` (2026-11-30) after those pushes. It was pushed to `bee4b4e` a few minutes later; both repositories were at `bee4b4e` at 6:58 PM.
- **Departures from the rollout in 8.3:**
  - A3a and B1 went live together instead of about a day apart.
  - Render's READ COMMITTED level was not confirmed first.
  - For a few minutes, if Render deployed before Vercel, B1 ran with the 2026-11-30 frontend. In 8.3 that frontend signed one tab out at its first expiry whenever a page sent several requests at once (30 of 30).

**Expected effects** (Suspected; not observed in production):
- Pages loaded after the Vercel deployment run A3a and behave as in 8.4.
- Tabs left open from before the deployment run the old code until reloaded. Each can be signed out once, at its first access-token expiry; signing in again loads the new code.
- If Render's level is not READ COMMITTED, the losing refresh of a race gets 500 instead of 401 (8.2). The frontend then keeps the session (a server error is not a refusal), so users should not be signed out, but the 500 appears in the logs.

**Still to do (owner):**
- The two read-only isolation checks in 8.3, Task B. If either does not show `read committed`, revert B1 (`git revert bee4b4e`, push to both repositories; no migration is involved) until it is fixed.
- The post-deployment checks in the [Release 1 deployment checklist](PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md): print a clinical note and an invoice, sign out and back in.
- Watch for unexpected sign-outs and for 500s on `/api/auth/token/refresh/` over the next day.

**Rollback:** B1 alone: `git revert bee4b4e`. A3a: `git revert 3cf4149` (frontend only; revert B1 first). Release 1: see its deployment checklist. None involves a migration.

## 9. Investigation D: logout and revocation

**Method:** an in-process API client against the scratch database, run as `revoke.py` (stock), then `revoke2.py` and `revoke3.py` (prototypes switched on). Statuses only.

| Case | Stock | With the prototypes |
|---|---|---|
| A. Own logout | 200. Refresh afterwards 401. **Access token still works** (`/auth/me/` 200) | Same; a repeat logout returns 200 (idempotent) |
| B. Logout without an access token | **401**: authentication fails before the view runs, so nothing is revoked. Same with a malformed access token | 200 and revoked. Also 200 and revoked with an expired or malformed access token |
| C. Owner X sends Owner Y's refresh token with X's access token | **200, Y's session revoked** | **403**, Y's token not revoked. Without an access token: 200 and revoked (whoever holds a refresh token may end it) |
| D. Stale refresh token after a rotation | **400**; the rotated (newer) token stays valid | 200; the newer token stays valid (a stale token cannot identify its successor without token families). With `all=1` and a valid access token: every session of the caller revoked. With `all=1` and no access token: the newer token is **not** revoked |
| J. Two devices; logout on device 1 | Device 2's refresh still 200 | With `all=1`: device 2's refresh 401; **its access token still works until it expires** |
| E. In-app password change | **Old refresh 200, old access 200** | Old refresh 401, old access 401; a new sign-in works |
| F. Forgot-password reset | **Old refresh 200, old access 200** | 401, 401 |
| G. First-login password change | **Old refresh 200, old access 200** | 401, 401; the response carries new tokens |
| H. Owner changes a staff member's email (which resets their password) | The stock request returned 400 in this run, so it was **not reproduced**. Code: `apps/accounts/views.py:1667-1677` sets a new temporary password and blacklists nothing (Verified) | 200. Staff member's old refresh 401 and old access 401; the Owner's own session unaffected |
| I. Deactivation | Refresh 401, access 401 (already safe) | — |
| K. Token tables (scratch database, synthetic) | 517 outstanding rows, 296 blacklisted. **All 517 store the full token string.** `flushexpiredtokens` works, but nothing schedules it | — |

Also Verified (code):
- The self-service `reset-password` action (`apps/accounts/views.py:497-519`) blacklists only the refresh token in the request. Other sessions stay valid.
- The frontend's reset flow (`features/profile/hooks/useProfile.ts:104-155`) removes the token keys directly instead of calling `logout()`. So the query cache is not cleared and other tabs are not told.

**Prototype pieces** (scratch only, Proposed):

| Piece | Behaviour |
|---|---|
| `ProtoLogoutView` | The refresh token is the credential and the access token is optional. When a valid access token is present, the refresh token must belong to the same user (403 otherwise). Repeat calls return 200. `all=1` with a valid access token revokes every outstanding token of that user |
| `revoke_all_refresh_tokens(user)` | Blacklists every outstanding refresh token of the user |
| Password hook | On a password-hash change, sets `last_password_change` and revokes every refresh token. The real change should call the revocation explicitly from each password-changing code path, not through a signal |
| `ValidAfterJWTAuthentication` | Refuses access tokens issued before `last_password_change` (the field already exists, `apps/accounts/models.py:486`). This is what made old access tokens fail at once in E–H |

**Gaps that need a migration** (Proposed):
1. **Sign-out-everywhere** cannot end access tokens already issued (up to 10 hours). It needs a per-user session epoch, a "tokens valid after" time, checked in JWT authentication and in WebSocket authentication.
2. **A stale refresh token cannot revoke its successors.** That needs token families: a family id kept for each issued refresh token.

**Answers in short:**

| Question | Answer (stock) |
|---|---|
| Does logout blacklist the refresh token? | Yes, but only with a valid access token |
| Does logout check that the token belongs to the caller? | No |
| Can an expired session be revoked? | No (401) |
| Do access tokens stop working at logout? | No, they work for up to 10 hours |
| Does a password change or reset end other sessions? | No |
| Is there a sign-out-everywhere? | No |
| Does deactivation end sessions? | Yes |
| Are expired tokens cleaned up? | Only if `flushexpiredtokens` is run; it is not scheduled |

**Rotation and logout ownership are separate controls.** Each can ship and be tested on its own:
- **Atomic rotation (B1)** stops one refresh token from producing several chains, whoever sends it.
- **Logout ownership (B2)** stops a caller ending a session that is not theirs. It does not depend on rotation.
- **Revocation on credential change (B3)** is a third, independent control.

## 10. Investigation E: refresh and logout helpers (Verified)

| Helper | Where | Callers | Behaviour | Proposed |
|---|---|---|---|---|
| Interceptor refresh | `frontend/src/lib/axios.ts` | Every API call | Stores both tokens, one refresh per tab | Becomes the token module's refresh (A2, A3) |
| Start-up refresh | `store/auth.store.ts`, `verifyAuth()` | `App.tsx` | Stores the rotated pair | Moves into the token module (A2) |
| `authService.refreshToken()` | `frontend/src/services/authService.ts:160` | None | Discards the rotated refresh token; calls `authService.logout()` | Remove (C) |
| `authService.logout()` | `services/authService.ts:76` | Only the dead `refreshToken()` above | Posts to `/auth/logout/` | Remove, or reuse in B5 |
| `authAPI.refreshToken()` | `features/auth/auth.api.ts:90` | None | Posts to `/auth/refresh/`, **which has no route** (404). The real route is `api/auth/token/refresh/` | Remove (C) |
| `authAPI.logout()` and `useAuth().logout` | `features/auth/auth.api.ts:66`, `hooks/useAuth.ts:106` | **None.** Components use `useAuth()` only for `user` or `register` | Posts to `/auth/logout/` with the refresh token held in memory, which may be stale (S6) | Replace with the B5 sign-out |
| Reset-password sign-out | `features/profile/hooks/useProfile.ts:118-121, 152-155` | Profile | Removes the token keys directly | Call the shared sign-out (A5) |

## 11. Investigation F: axios advisories

**How Malasakit uses axios** (Verified):
- Browser only, with five instances from `axios.create`: `lib/axios.ts`, `services/authService.ts`, `features/patient-portal/portal.api.ts`, `services/rebook.api.ts`, `features/patients/pages/ClientFormPublicPage.tsx`.
- **XHR adapter.** No `adapter` option anywhere. The package's `browser` field maps the Node HTTP adapter to an empty module, and the production bundle contains no Node adapter code.
- **No calls on the default instance without a method** (`axios(...)`, `axios.request(...)`).
- **Only `lib/axios.ts` has interceptors**, and they return the same config object.
- **Unused options:** a search of `frontend/src` found no use of `proxy`, `maxRedirects`, `beforeRedirect`, `httpVersion`, `responseType: 'stream'`, `fetchOptions`, `formToJSON`, `toFormData`, `paramsSerializer`, `auth`, `withXSRFToken`, `xsrfCookieName`, `validateStatus`, `parseReviver`, `maxBodyLength` or `maxContentLength`.
- Uploads use the browser's own `FormData`.

**Data:** the GitHub advisory database (read 2026-12-06) returned the following.

| Version | Advisory records |
|---|---|
| 1.13.3 | 41 (35 unique, plus 6 withdrawn duplicates) |
| 1.20.0, 1.21.1, 1.22.0 | 0 |

**Categories** (labels used in the table):

| Category | Count | Applies to Malasakit? |
|---|---|---|
| **N:** Node.js only (HTTP or HTTP/2 adapter, proxies, redirects, streams) | 14 | No (not in the browser bundle) |
| **FA:** fetch adapter only | 4 | No (Malasakit uses the XHR adapter) |
| **PP:** needs a separate prototype-pollution bug in the same page ("gadget") | 11 | Not today. Only if some other code could pollute `Object.prototype` |
| **CFG:** needs attacker-controlled request options or data that Malasakit does not pass | 6 | No, as written |

No advisory is exploitable in Malasakit as used today (Verified by code search and bundle inspection, not by attack testing). The separate dependency audit (below) lists browser packages with prototype-pollution or XSS advisories. Their reachability was not assessed, and that is the main reason to remove the PP gadgets by upgrading.

| # | Advisory | Severity (score) | Published | Affected → fixed | What it is | Cat. | Malasakit impact | Remediation |
|---|---|---|---|---|---|---|---|---|
| 1 | GHSA-43fc-jf86-j433 / CVE-2026-25639 | High 7.5 | 2026-02-09 | ≤ 1.13.4 → 1.13.5 | `mergeConfig` crashes on a config with an own `__proto__` key (from `JSON.parse`) | CFG | None: request options are written in code, never parsed from input | Upgrade |
| 2 | GHSA-3p68-rc4w-qgx5 / CVE-2025-62718 | Medium 6.3 | 2026-04-09 | < 1.15.0 → 1.15.0 | `NO_PROXY` hostname normalisation bypass (SSRF) | N | None | Upgrade |
| 3 | GHSA-fvcv-3m26-pcqx / CVE-2026-40175 | Medium 4.8 | 2026-04-10 | < 1.15.0 → 1.15.0 | Header CRLF injection chain via a polluted prototype, HTTP adapter | N | None | Upgrade |
| 4 | GHSA-xhjh-pmcv-23jw / CVE-2026-42040 | Low 3.7 | 2026-05-05 | < 1.15.1 → 1.15.1 | `AxiosURLSearchParams` turns `%00` back into a raw null byte | CFG | Only if a user types a null character into a search field. No security impact found | Upgrade |
| 5 | GHSA-q8qp-cvcw-x6jj / CVE-2026-42264 | High 7.4 | 2026-05-05 | < 1.15.2 → 1.15.2 | Prototype-pollution gadgets in the HTTP adapter (`auth`, `baseURL`, `socketPath`, `beforeRedirect`, `insecureHTTPParser`) | PP | Mostly Node; `baseURL` is set as an own option on every instance | Upgrade |
| 6 | GHSA-3w6x-2g7m-8v23 / CVE-2026-42044 | Medium 6.5 | 2026-05-05 | < 1.15.2 → 1.15.2 | Inherited `parseReviver` can rewrite JSON responses | PP | Needs a pollution source | Upgrade |
| 7 | GHSA-pmwg-cvhr-8vh7 / CVE-2026-42043 | High 7.2 | 2026-05-05 | < 1.15.1 → 1.15.1 | `NO_PROXY` bypass for 127.0.0.0/8 | N | None | Upgrade |
| 8 | GHSA-w9j2-pvgh-6h63 / CVE-2026-42041 | Medium 4.8 | 2026-05-05 | < 1.15.1 → 1.15.1 | Inherited `validateStatus` turns error responses into successes | PP | Needs a pollution source (it would defeat the 401 handling) | Upgrade |
| 9 | GHSA-xx6v-rp6x-q39c / CVE-2026-42042 | Medium 5.4 | 2026-05-05 | < 1.15.1 → 1.15.1 | Truthy `withXSRFToken` sends the XSRF cookie cross-origin (browser only) | PP | Needs a pollution source; Malasakit uses no XSRF cookie with the API | Upgrade |
| 10 | GHSA-6chq-wfr3-2hj9 / CVE-2026-42035 | High 7.4 | 2026-05-05 | < 1.15.1 → 1.15.1 | Header injection via prototype pollution, HTTP adapter | N | None | Upgrade |
| 11 | GHSA-pf86-5x62-jrwf / CVE-2026-42033 | High 7.4 | 2026-05-05 | < 1.15.1 → 1.15.1 | Gadgets for response tampering and transport hijack | PP | Needs a pollution source | Upgrade |
| 12 | GHSA-vf2m-468p-8v99 / CVE-2026-42036 | Medium 5.3 | 2026-05-05 | < 1.15.1 → 1.15.1 | Streamed responses bypass `maxContentLength` | N | None | Upgrade |
| 13 | GHSA-5c9x-8gcm-mpgx / CVE-2026-42034 | Medium 5.3 | 2026-05-05 | < 1.15.1 → 1.15.1 | Streamed uploads bypass `maxBodyLength` with `maxRedirects: 0` | N | None | Upgrade |
| 14 | GHSA-62hf-57xw-28j9 / CVE-2026-42039 | Medium 6.9 | 2026-05-05 | < 1.15.1 → 1.15.1 | Unbounded recursion in `toFormData` on deeply nested data | CFG | Malasakit's params and bodies are flat objects written in code; in a browser it would only break that request | Upgrade |
| 15 | GHSA-m7pr-hjqh-92cm / CVE-2026-42038 | Medium 6.8 | 2026-05-05 | < 1.15.1 → 1.15.1 | `no_proxy` bypass via IP alias | N | None | Upgrade |
| 16 | GHSA-445q-vr5w-6q77 / CVE-2026-42037 | Medium 5.3 | 2026-05-05 | < 1.15.1 → 1.15.1 | CRLF in multipart bodies via `blob.type` in `formDataToStream` | N | None (the browser's `FormData` is used) | Upgrade |
| 17 | GHSA-898c-q2cr-xwhg / CVE-2026-44490 | Medium 4.8 | 2026-05-29 | < 1.16.0 → 1.16.0 | Merge-function gadgets: header injection and crash | PP | Needs a pollution source | Upgrade |
| 18 | GHSA-35jp-ww65-95wh / CVE-2026-44494 | High 8.7 | 2026-05-29 | < 1.16.0 → 1.16.0 | Inherited `config.proxy`: man in the middle | N | None | Upgrade |
| 19 | GHSA-3g43-6gmg-66jw / CVE-2026-44495 | High 7.0 | 2026-05-29 | < 1.15.2 → 1.15.2 | Inherited `transformResponse` used as config or validator | PP | Needs a pollution source that can write functions | Upgrade |
| 20 | GHSA-j5f8-grm9-p9fc / CVE-2026-44486 | High 7.5 | 2026-06-04 | < 1.16.0 → 1.16.0 | `Proxy-Authorization` leaks to a redirect target | N | None | Upgrade |
| 21 | GHSA-p92q-9vqr-4j8v / CVE-2026-44487 | High 8.2 | 2026-06-04 | < 1.16.0 → 1.16.0 | `Proxy-Authorization` leaks across an HTTP-to-HTTPS redirect | N | None | Upgrade |
| 22 | GHSA-777c-7fjr-54vf / CVE-2026-44488 | High 7.5 | 2026-06-04 | 1.7.0 – < 1.16.0 → 1.16.0 | Fetch adapter ignores size limits | FA | None | Upgrade |
| 23 | GHSA-hfxv-24rg-xrqf / CVE-2026-44496 | High 7.5 | 2026-06-04 | < 1.16.0 → 1.16.0 | ReDoS from an attacker-chosen XSRF cookie name (browser) | CFG | None: the cookie name is never set | Upgrade |
| 24 | GHSA-pmv8-rq9r-6j72 / CVE-2026-67312 | Medium 6.3 | 2026-07-20 | < 1.18.0 → 1.18.0 | Deep key recursion in `formToJSON` | CFG | None: `formToJSON` is not used | Upgrade |
| 25 | GHSA-42h9-826w-cgv3 / CVE-2026-67313 | Medium 6.3 | 2026-07-20 | < 1.18.0 → 1.18.0 | Excessive recursion in `formDataToJSON` | CFG | None: not used | Upgrade |
| 26 | GHSA-mmx7-hfxf-jppx / CVE-2026-67316 | Medium 6.3 | 2026-07-20 | < 1.18.0 → 1.18.0 | Gadgets change request construction (inherited `data` on GET) | PP | Needs a pollution source | Upgrade |
| 27 | GHSA-jqh4-m9w3-8hp9 / CVE-2026-67317 | Medium 6.3 | 2026-07-20 | 1.7.0 – < 1.18.0 → 1.18.0 | Fetch adapter stream uploads bypass `maxBodyLength` | FA | None | Upgrade |
| 28 | GHSA-mwf2-3pr3-8698 / CVE-2026-67318 | Medium 6.3 | 2026-07-20 | 1.13.0 – < 1.18.0 → 1.18.0 | HTTP/2 streamed uploads bypass `maxBodyLength` | N | None | Upgrade |
| 29 | GHSA-7q8q-rj6j-mhjq / CVE-2026-67319 | Medium 6.3 | 2026-07-20 | < 1.18.0 → 1.18.0 | Nested options (`auth: {}`, `paramsSerializer: {}`) read inherited values | PP | Needs a pollution source **and** those options; neither is used | Upgrade |
| 30 | GHSA-542g-h47m-68v8 / CVE-2026-101901 | High 8.2 | 2026-09-30 | 1.13.0 – < 1.20.0 → 1.20.0 | HTTP/2 session error crashes the process | N | None | Upgrade |
| 31 | GHSA-3pq3-5fj3-cg6v / CVE-2026-101898 | High 7.0 | 2026-09-30 | 1.13.0 – < 1.20.0 → 1.20.0 | HTTP/2 bypasses DNS lookup and proxy controls | N | None | Upgrade |
| 32 | GHSA-9fr6-4gfg-395g / CVE-2026-101902 | Medium 6.9 | 2026-09-30 | < 1.20.0 → 1.20.0 | Default-instance requests without a method read an inherited `method` | PP | Needs a pollution source; no such calls exist | Upgrade |
| 33 | GHSA-vh66-26gq-q6x8 / CVE-2026-101908 | Medium 6.9 | 2026-09-30 | 1.7.0 – < 1.20.0 → 1.20.0 | Fetch adapter `fetchOptions` gadget | FA | None | Upgrade |
| 34 | GHSA-4hqw-qxg8-jxx2 / CVE-2026-101900 | Medium 6.9 | 2026-09-30 | 1.12.0 – < 1.20.0 → 1.20.0 | Fetch adapter header injection via inherited `getHeaders` | FA | None | Upgrade |
| 35 | GHSA-j8rh-479h-cp32 / CVE-2026-101904 | Medium 6.9 | 2026-09-30 | < 1.20.0 → 1.20.0 | Inherited `headers` after an interceptor returns a new config without `headers` | PP | Needs a pollution source **and** such an interceptor; ours return the same config | Upgrade |

**Withdrawn duplicates** (listed against 1.13.3 when fetched, withdrawn on 2026-08-31 or 2026-09-01):

| Duplicate | Duplicate of | Note |
|---|---|---|
| GHSA-6hqm-hm2v-3p2p | GHSA-f4gw-2p7v-4548 / CVE-2026-67315 (`NO_PROXY` bypass for `0.0.0.0`, Node only) | The original affects only 1.15.0 – < 1.18.0, **not 1.13.3** |
| GHSA-fqj3-h9pc-443h | GHSA-mwf2-3pr3-8698 | — |
| GHSA-39j5-w47m-2gmv | GHSA-jqh4-m9w3-8hp9 | — |
| GHSA-4ww2-rjh2-xpv9 | GHSA-pmv8-rq9r-6j72 | — |
| GHSA-fq2j-3j99-rx65 | GHSA-42h9-826w-cgv3 | — |
| GHSA-9wx3-p993-35vp | GHSA-7q8q-rj6j-mhjq | — |

**Supply chain** (Verified):
- Across the 18 commits that touched `frontend/package-lock.json`, the only axios tarball ever recorded is `axios-1.13.3.tgz`.
- The malicious axios releases 1.14.1 and 0.30.4, published in an earlier compromise of the package, were never in the lockfile.

**Separate dependency audit:** out of scope here; Proposed as its own task.
- `npm audit` on a scratch copy: 60 findings at 1.13.3 (1 low, 5 moderate, 53 high, 1 critical); 57 after the upgrade to 1.21.1 (1 low, 4 moderate, 51 high, 1 critical).
- The upgrade removes the `axios`, `follow-redirects` and `form-data` entries.
- The rest include browser packages with XSS or prototype-pollution advisories (DOMPurify, `prosemirror-view` paste handling, `react-router`) and build-time tools.

## 12. Investigation G: axios upgrade trial (scratch copies only)

**Package integrity and provenance** (`npm pack` into empty folders, then `tools/verify.py`):

| Version | Tarball SHA-512 = registry `dist.integrity` | Matches the project lockfile | Registry signature | Published by | Provenance (SLSA v1) |
|---|---|---|---|---|---|
| 1.13.3 (installed) | Yes | **Yes** | 1 | A maintainer's npm account (not CI) | **None** (attestations endpoint 404) |
| 1.21.1 | Yes | n/a | 1 | GitHub Actions | Yes. Subject digest = tarball. Workflow `axios/axios` `.github/workflows/publish.yml` at tag `v1.21.1`, commit `335e2f8…`. GitHub-hosted runner. Transparency-log entry and certificate present |
| 1.22.0 | Yes | n/a | 1 | GitHub Actions | Yes. Same workflow at tag `v1.22.0`, commit `c3ce6ee…` |

**Dependency changes:**

| Version | Runtime dependencies |
|---|---|
| 1.13.3 | `form-data ^4.0.4`, `proxy-from-env ^1.1.0`, `follow-redirects ^1.15.6` |
| 1.21.1 | `form-data ^4.0.6`, `proxy-from-env ^2.1.0`, `follow-redirects ^1.16.2`, `https-proxy-agent ^5.0.1` |
| 1.22.0 | Drops `proxy-from-env` |

All of these are used only by the Node adapter, not in the browser bundle.

**Project checks** (copy of `frontend/` without `node_modules`, `dist` or `.env`; `npm ci --ignore-scripts`; then `tools/checks.sh`):

| Check | 1.13.3 (baseline) | 1.21.1 | 1.22.0 |
|---|---|---|---|
| `npx tsc -b` | exit 0 | exit 0 | exit 0 |
| `npx vite build` | exit 0 | exit 0 | exit 0 |
| Main chunk, raw / gzip | 5,550.64 / 1,488.59 kB | 5,574.02 / 1,496.51 kB (+23.4 / +7.9 kB) | 5,574.98 / 1,496.94 kB |
| `npm run lint` | exit 1, **515 problems** (479 errors, 36 warnings) | Same 515 | Same 515 |
| `npm test` (session refresh, 21 tests) | 21 pass | 21 pass | 21 pass |
| `npm test` without `synchronous: true` | **13 pass, 8 fail** | 21 pass | 21 pass |
| `npm audit` | 60 findings | 57 | Not run |

The 515 lint problems already exist at 1.13.3; the upgrade adds none.

**Browser adapter lab:**
- Five builds of the real `src/lib/axios.ts` against a mock API, using placeholder tokens.
- Run in Chrome 158 and Firefox 162 (Brave not run).

| Behaviour | 1.13.3 with `synchronous: true` | 1.13.3 without | 1.21.1 with | 1.21.1 without | 1.22.0 with |
|---|---|---|---|---|---|
| JSON, 10 concurrent requests, 404 passthrough | OK | OK | OK | OK | OK |
| Multipart upload (no header, explicit header), boundary, upload progress | OK | OK | OK | OK | OK |
| Blob download (PDF), download progress (2 MB) | OK | OK | OK | OK | OK |
| Cancel (`AbortController` → `ERR_CANCELED`); 300 ms timeout (`ECONNABORTED`) | OK | OK | OK | OK | OK |
| Five parallel requests with an expired token → one refresh → retry | OK, 1 refresh | **Not all 200** | OK | OK | OK |
| Expired token, then JSON or blob | Real response | **Request config returned instead of the response** | Real response | Real response | Real response |

**Conclusions** (Verified in the copies):
- 1.21.1 builds, type-checks and passes the session tests, with the same lint baseline. Uploads, downloads, cancellation, timeouts and refresh-retry behave the same in Chrome and Firefox.
- `synchronous: true` is needed only on 1.13.3. Keep it after the upgrade, because it is accurate and harmless, and change the comment.
- 1.22.0 also passes. It was published on 2026-12-02 and is newer, with less field time.
- **Recommendation: 1.21.1, pinned exactly** (`"axios": "1.21.1"`, no caret).

## 13. Recommended architecture

### 13.1 Cross-tab session (frontend, Proposed)

1. **One token module** (`lib/session/tokens.ts` or similar) is the only code that reads or writes tokens.
   - Zustand persists the user only, never tokens. This fixes S6.
   - It exposes a token version (a counter or the token's hash) kept in IndexedDB, so that it is consistent inside a Web Lock.
2. **Tab binding and discard:**
   - Each tab is bound to a user id.
   - Before each request the tab checks the stored user, and every request sends `X-Tab-User`.
   - On sign-out, on a sign-in as anyone else, or on a server 409, the tab replaces itself: `location.replace('/login')`, or `/dashboard` after a switch, so the new user starts clean.
   - This also covers the signing-out tab itself, which clears module caches (F8). This fixes S4, S5, S7, S8 and S9.
3. **Cross-tab events:**
   - BroadcastChannel `malasakit-auth` carries `signed-in {userId}`, `signed-out` and `refreshed {version}` events, never tokens.
   - `storage` events on a dedicated key are the fallback.
   - Tabs also re-check on `visibilitychange`.
4. **Refresh under a Web Lock** (`navigator.locks.request('malasakit-auth-refresh', { signal }, …)`):
   - Inside the lock, read the token version from IndexedDB. If another tab already refreshed, use its token and skip the call.
   - Hold the lock only for the request, with the existing 30-second limit.
   - A refused refresh signs out only when the token is still unchanged after a short grace period (wait for a `storage` or `refreshed` event).
   - Without Web Locks: the per-tab single refresh plus the same grace period.
   - This fixes S1.
5. **New tabs (S2):** replace the `session_active` wipe with a question to open tabs ("is anyone signed in?") over BroadcastChannel. With no answer within a short wait, apply the current close-browser rule.
   - Product decision needed: keep close-browser sign-out at all? A shared computer argues for keeping it. Superseded (2026-12-25): decided 2026-12-23, it stays (client concern 7).
   - **Status (2026-12-25, working tree, not deployed):** done in a different way, in part. The `session_active` wipe is kept. A tab opened on a public page never wipes the session; an app page opened in a new tab wipes it and announces `session-ended`, so the other tabs show a one-button dialog. The question to the open tabs ("is anyone signed in?") is **not built**: a sleeping tab would not answer and would lose its session, which is the reported bug again, and a public page would have to wait for the answer before it could show. See [ADR-014](../ARCHITECTURE.md).
6. **Shared inactivity (S3):** every tab compares the shared `last_activity` in `localStorage`, not its own copy. Only the most recent activity across tabs counts.
7. **WebSockets:** close all sockets on page replacement. The server refuses a socket whose token predates the user's session epoch (B4).

### 13.2 Server session controls (Proposed)

1. **Atomic rotation:** the row lock from section 8.
2. **Logout:**
   - The refresh token is the credential and the access token is optional.
   - If a valid access token is present, the token must belong to the same user (403 otherwise).
   - Idempotent: 200 when already revoked.
   - Never 401 for an expired access token.
3. **Revocation on credential change:**
   - Every password change or reset, and the Owner's staff email or credential reset, revokes all of that user's refresh tokens and sets `last_password_change`.
   - Access tokens issued earlier are refused by an authentication class, and by WebSocket authentication.
4. **Later, with migrations:**
   - a per-user session epoch for sign-out-everywhere;
   - token families, so a stale token can end its whole chain and replay of a rotated token is detected.
5. **Housekeeping:**
   - schedule `flushexpiredtokens`;
   - consider a shorter access-token lifetime once refresh is reliable;
   - record sign-in, sign-out and revocation events in an audit log.
6. **Frontend sign-out calls the server** on a best-effort basis, after the token module exists. It must not wait for the server: the local clear happens first.

## 14. Revised tasks A–D

None of these tasks blocks the Release 1 deployment. All build on Release 1's `lib/axios.ts`, so Release 1 goes first.

**A1. Tab guard and server tab check** (fixes F1, F2; part of B7)

| Field | Details |
|---|---|
| Root cause | Tabs share `localStorage` but nothing tells a tab that the user changed or signed out. The client reads the newest token while its screens belong to the earlier user |
| Risk if not done | **Critical**: patient data from one account shown under another; records created under the wrong account and clinic |
| Architecture | 13.1 items 2 and 3 (client); a DRF authentication wrapper returning 409 `tab_user_mismatch` when `X-Tab-User` differs from the token's user. No header means no check, so older clients keep working |
| Files | **New** `frontend/src/lib/tabSession.ts`. **Changed:** `frontend/src/lib/axios.ts` (request check, header, 409), `frontend/src/store/auth.store.ts` (announce sign-in and sign-out; page replacement on sign-out), `backend/config/settings.py` (`CORS_ALLOW_HEADERS` adds `x-tab-user`; the authentication class in `DEFAULT_AUTHENTICATION_CLASSES`). **New** backend authentication class, for example `backend/apps/accounts/authentication.py`. WebSocket hooks need no change (page replacement closes them) |
| Complexity | Medium: about 150 lines plus tests |
| Migrations | None |
| Dependencies | None. Can ship before A2–A4 |
| Regression tests | Frontend unit (fake BroadcastChannel and `location`): bind, mismatch cancels, 409 discards, sign-out announce. Backend: header match 200, mismatch 409, no header 200, print views and `QueryParamJWTAuthentication` unaffected, CORS preflight allows the header. Browser: S4, S5, S7, S8, S9 in Chrome, Brave and Firefox |
| Acceptance criteria | After a sign-out or a sign-in as another user in any tab: within 2 s, every other tab of the old user shows `/login` (or `/dashboard` as the new user); none shows the old user's name or patient data; no request leaves with the new token under an old screen; no socket of the old user stays open |
| Rollback | Revert the frontend; the backend accepts requests without the header. Reverting the backend alone makes the client check the only one |
| Blocks Release 1 deploy? | No |

**A2. One token module; tokens out of the persisted store** (fixes F7; prerequisite for A3 and B5)

| Field | Details |
|---|---|
| Root cause | Tokens live in five places (`access_token`, `refresh_token`, `auth-storage`, Zustand memory, the helpers' own copies). The refresh updates some of them, and store updates write the others back |
| Risk if not done | Stale or blacklisted tokens resurface; it confuses A3's "token unchanged" check |
| Architecture | 13.1 item 1. A one-time migration step removes `tokens` from an existing `auth-storage` on load |
| Files | **New** `frontend/src/lib/session/tokens.ts`. **Changed:** `lib/axios.ts`, `store/auth.store.ts` (`partialize` drops `tokens`), the five WebSocket hooks, `billing.api.ts`, `SendInvoiceEmailModal.tsx`, `useProfile.ts` (read through the module) |
| Complexity | Medium |
| Migrations | None (database). A client-side storage upgrade on load |
| Dependencies | Before A3 and B5 |
| Regression tests | Store update after a refresh keeps the newest tokens; old `auth-storage` with tokens is upgraded; every reader gets the newest token; the 21 session tests still pass |
| Acceptance criteria | S6 shows the stored copy equal to the newest pair after a profile save in either tab; `grep` finds no token access outside the module |
| Rollback | Revert; the old code still reads `access_token` and `refresh_token` |
| Blocks Release 1 deploy? | No |

**A3. Refresh coordination across tabs** (fixes F3, F6 for the refresh case)

| Field | Details |
|---|---|
| Root cause | Section 6.3: cross-tab visibility lag plus check-then-clear |
| Risk if not done | Active users are signed out at random (more often in Brave); tabs stay on screen with broken requests; unsaved work may be lost (Suspected, not tested) |
| Architecture | 13.1 item 4: Web Lock, token version in IndexedDB, grace period before signing out, `refreshed` event; fallback without Web Locks |
| Files | `lib/session/tokens.ts`, `lib/axios.ts` |
| Complexity | Medium–High (timing logic; needs the browser test suite) |
| Migrations | None |
| Dependencies | A2, for the full task. B1 makes losers always 401, which A3 must handle. **A3a**, the minimal first part (section 8.3, Task D: wait for another tab's token before a refused refresh ends the session), has no dependency and must be live before B1 deploys. **A3a: implemented 2026-12-06 (8.4) and deployed 2026-12-06 together with B1 (8.5);** it was committed after Release 1, whose changes to `lib/axios.ts` it builds on |
| Regression tests | Unit: lock granted/waited, version unchanged/changed, grace with late `storage` event, network failure keeps session. Browser: S1 natural (30 or more rounds per browser) and controlled, Chrome, Brave, Firefox |
| Acceptance criteria | No sign-out in 30 or more S1 rounds per browser; exactly one refresh call per expiry when Web Locks exist; a truly refused session still signs out every tab |
| Rollback | Revert to the Release 1 per-tab refresh |
| Blocks Release 1 deploy? | No |

**A4. Shared session lifecycle: new tabs and inactivity** (fixes F4, F5)

| Field | Details |
|---|---|
| Root cause | The per-tab `session_active` wipe; the per-tab inactivity clock |
| Risk if not done | Opening a bookmark or leaving a tab idle signs out a user who is working in another tab |
| Architecture | 13.1 items 5 and 6 |
| Files | `store/auth.store.ts` (`verifyAuth`), `hooks/useInactivityLogout.ts`, `lib/tabSession.ts` |
| Complexity | Medium. ~~**Product decision first:** keep close-browser sign-out?~~ Superseded (2026-12-25): decided 2026-12-23, it stays |
| Migrations | None |
| Dependencies | A1 (the channel) |
| Regression tests | S2 (typed address, bookmark, `noopener`, opener) and S3 (idle tab with active tab; all tabs idle → sign-out everywhere); browser restart still signs out if the rule is kept |
| Acceptance criteria | Opening a new tab or leaving a tab idle never ends a session used elsewhere; 10 hours with no activity in **any** tab signs out all tabs |
| Rollback | Revert |
| Blocks Release 1 deploy? | No |
| Status (2026-12-25) | **Part 1 implemented in the working tree** (client concern 7; frontend only; tested; not committed or deployed). `lib/tabSession.ts` holds the public-page list, guest mode and the `malasakit-auth` channel with two events, `signed-in {userId}` and `session-ended {reason}`; `verifyAuth`, `setAuth`, `logout`, `axios.ts` and a new `SessionEndedModal` use it. **Not built:** asking the open tabs before the wipe (rejected for now: a sleeping tab would not answer and would lose its session, which is the reported bug again), the shared inactivity clock (F5), the `signed-out` and `refreshed` events, and the `visibilitychange` re-check. A1 must extend this channel and file, not add a second one. See [ADR-014](../ARCHITECTURE.md) and the [client concerns note](../CLIENT_CONCERNS_2026-12-23.md), item 7. |

**A5. Clear client-side data on sign-out, switch and session end** (fixes F8, F9; completes F1 and F2)

| Field | Details |
|---|---|
| Root cause | Sign-out clears some stores in one tab only (inventory 6.4) |
| Risk if not done | Previous user's staff list in module memory; legacy case data left in `localStorage` on shared computers |
| Architecture | Every end of a session (sign-out, refused refresh, inactivity, switch, password reset) calls one `endSession(reason)`: clear the token module, delete `pms_patient_cases_v1`, `pms_patient_note_case_links_v1` and the `reg_*` keys, announce `signed-out`, then `location.replace('/login')`. `useProfile.ts` uses it instead of removing keys itself |
| Files | `lib/tabSession.ts` (or the token module), `store/auth.store.ts`, `lib/axios.ts` (`endSession`), `features/profile/hooks/useProfile.ts`, `features/auth/SetOnboardingPasswordPage.tsx` (clear `reg_*` when done) |
| Complexity | Small–Medium |
| Migrations | None |
| Dependencies | A1 |
| Regression tests | After each kind of session end: no listed key remains; React Query cache empty; module caches empty (page replaced); sockets closed |
| Acceptance criteria | The 6.4 inventory shows nothing patient-related after any session end, in any tab |
| Rollback | Revert |
| Blocks Release 1 deploy? | No |

**B. Server session controls** (B1–B6 are separate controls; each ships and rolls back on its own)

| Field | B1 Atomic rotation | B2 Logout ownership | B3 Revoke on credential change | B4 Epoch and families | B5 App calls server logout | B6 Housekeeping |
|---|---|---|---|---|---|---|
| Status | **Implemented 2026-12-06; committed as `bee4b4e` and deployed 2026-12-06 (8.5).** ~~Not committed or deployed.~~ Superseded (2026-12-06). Acceptance met in scratch on Gunicorn with 2 Uvicorn workers (section 8.2). **Pre-deployment verification (8.3): not safe to deploy alone.** ~~A3a is implemented in the working tree; neither is deployed.~~ Superseded (2026-12-06): A3a (`3cf4149`) and B1 were deployed together (8.5) | Proposed | Proposed | Proposed | Proposed | Proposed |
| Root cause | Check-then-act in SimpleJWT refresh (section 8) | Logout trusts any refresh token it receives | Password paths never touch tokens | No per-user validity time; no chain identity | Store `logout()` is local only | Nothing scheduled |
| Risk if not done | Parallel valid chains (Medium) | Anyone holding a token can end that user's session; logout fails without a valid access token (Medium) | **A changed password does not lock anyone out (High)** | Access tokens live 10 h after sign-out-everywhere | Refresh token valid 7 days after sign-out (Medium) | Table growth; full tokens kept (Low) |
| Architecture | Section 8 serializer via a refresh view or `TOKEN_REFRESH_SERIALIZER` | 13.2 item 2 | 13.2 item 3; `ValidAfterJWTAuthentication` and WebSocket check | 13.2 item 4 | 13.2 item 6 | 13.2 item 5 |
| Files | New serializer (for example `apps/accounts/serializers.py` or `apps/accounts/token_refresh.py`); `config/urls.py:109` or `settings.SIMPLE_JWT` | `apps/accounts/views.py:459-472` (`logout`) | `apps/accounts/views.py` (update-password, first-login change, reset-password, staff email change at 1667), `services/password_service.py`, forgot-password reset; new revocation helper; authentication class in settings; `apps/common/ws_auth.py` | New model fields or table; JWT and WebSocket auth | `store/auth.store.ts`, token module | Scheduler (Render cron or Celery beat, whichever production uses: Requires production confirmation) |
| Complexity | Small | Small | Medium | Medium–High | Small | Small |
| Migrations | None | None | None (`last_password_change` exists) | **Yes** | None | None |
| Dependencies | ~~None~~ Superseded (2026-12-06, 8.3): the Release 1 frontend and A3a live first; Render READ COMMITTED confirmed. A3a implemented (8.4). Actual (8.5): A3a and B1 deployed together on 2026-12-06; Render's isolation level not yet confirmed | None | None | B3 | A2, B2 | None |
| Regression tests | Race test (2, 3, 5, 10 parallel) gives exactly one success; normal refresh unchanged; replay 401 | Own token 200; other user's 403; no access 200; expired access 200; repeat 200; stale after rotation 200 | E–H give 401 for old refresh and access; new sign-in works; deactivation unchanged; WebSocket with old token refused | Sign-out-everywhere refuses old access tokens at once; stale token ends its chain | Sign-out blacklists the token; still signs out locally when offline | Command runs; rows shrink |
| Acceptance criteria | Section 8 table "Row lock" column on Render-equivalent workers | Revocation table C and B rows as in "With the prototypes" | Section 9 rows E–H as in "With the prototypes" | Section 9 row J: device 2 access refused | Section 9 row A after an app sign-out | Scheduled and observed once |
| Rollback | Restore the stock view or serializer | Restore the old view | Remove the class and calls; already revoked tokens stay revoked (users sign in again) | Migration is additive; disable the check | Revert | Unschedule |
| Blocks Release 1 deploy? | No | No | No | No | No | No |

**C. Helper cleanup** (with A2 and A5)

| Field | Details |
|---|---|
| Root cause | Section 10: dead or broken helpers, one posting to a route that does not exist |
| Risk if not done | A future caller picks a helper that discards the rotated token or calls a missing route |
| Architecture | Remove `authService.refreshToken()`, `authAPI.refreshToken()`, the unused `useAuth().logout` (or route it to the B5 sign-out), and the deprecated `patientCases.storage.ts`. `AppointmentView.tsx` gets its case-note counts from the API data it already loads |
| Files | `services/authService.ts`, `features/auth/auth.api.ts`, `hooks/useAuth.ts`, `features/patients/patientCases.storage.ts`, `features/appointments/components/AppointmentView.tsx` |
| Complexity | Small (AppointmentView needs checking) |
| Migrations | None |
| Dependencies | With A2 and A5 |
| Regression tests | Build and type check; the appointment view still shows case note counts; sign-in pages unchanged |
| Acceptance criteria | No reference to `/auth/refresh/`; one refresh and one sign-out path |
| Rollback | Revert |
| Blocks Release 1 deploy? | No |

**D. axios 1.21.1** (fixes L1)

| Field | Details |
|---|---|
| Root cause | 1.13.3 has 35 published advisories and no provenance |
| Risk if not done | Low today (section 11); grows if a prototype-pollution source appears in the page |
| Architecture | `"axios": "1.21.1"` exactly in `frontend/package.json`; `npm install` updates the lockfile; keep `synchronous: true` and change its comment |
| Files | `frontend/package.json`, `frontend/package-lock.json`, the comment in `frontend/src/lib/axios.ts` |
| Complexity | Small |
| Migrations | None |
| Dependencies | None; its own release, after Release 1 |
| Regression tests | `npm run build`, `npm test` (21), `npm run lint` (no new problems), `npm audit` (axios gone); browser: upload a file, download an invoice PDF, print a note and an invoice, expired-token refresh |
| Acceptance criteria | Lockfile integrity matches the registry; provenance verifies; the trial results in section 12 repeat |
| Rollback | Revert the two files and redeploy (no data effects) |
| Blocks Release 1 deploy? | No |

## 15. Interim mitigation (no code; recommended now)

Until A1 ships, tell clinics:
- On a shared computer, **sign out and close every Malasakit tab** before another person signs in.
- Better still, give each person their **own browser profile**, or use a private window per person.
- Staff who work at two clinics should use a **separate browser profile for each account**.
- After changing a password because of a suspected compromise, an administrator must **deactivate and reactivate** the account to end its sessions (Verified: deactivation refuses tokens). Until B3 ships, a password change alone ends nothing.

## 16. Test requirements and deployment priorities

**Automated tests to add with each task:**
- **Frontend unit** (Node test runner, as `frontend/tests/session-refresh.test.mjs`):
  - tab binding;
  - BroadcastChannel and `storage` handling (fakes);
  - the 409 path;
  - token module consistency;
  - lock and grace logic;
  - the `endSession` clearing inventory.
- **Backend** (run one app per command, with `REDIS_URL=`):
  - the refresh race (threads against `TransactionTestCase` or `LiveServerTestCase`);
  - each logout case;
  - revocation on each credential path;
  - the tab-user check;
  - the CORS preflight for `x-tab-user`;
  - WebSocket refusal of old tokens.
- **Browser suite** (repeatable script or a test framework; adding a framework needs approval): S1–S9 in Chrome, Brave and Firefox.

**Account-switch matrix** (required before A1 is accepted; each in every tested browser):

| From → To | Same or different clinic | Checks |
|---|---|---|
| Owner X → Owner Y | Different | Old tab shows nothing of X; never sends Y's token under X's screen; X's sockets closed |
| Owner → staff | Same | Old tab shows no Owner-only screens or data |
| Staff → Owner | Same | Old tab replaced; Owner starts clean |
| Branch Manager branch 1 → Branch Manager branch 2 | Same clinic, different branch | Old tab shows nothing from branch 1 |
| Any user → same user again | — | Tabs may stay (same user); no unnecessary sign-out |
| Session end in one tab: sign-out, refused refresh, inactivity, password reset | — | Every tab goes to `/login`; nothing in the inventory 6.4 remains |

**Deployment priorities:** *Update 2026-12-06: the sequence across security and performance is now kept in the [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md), section 10; the table below stays as the plan's record.*

| Order | Work | Priority | Deploy Release 1 first? | Migration |
|---|---|---|---|---|
| 0 | Release 1 (as in its checklist) | — | — | No |
| 1 | Interim mitigation notice (section 15) | Now | Independent | No |
| 2 | **P1:** A1 (with CORS), A5's page replacement on sign-out, **A3a, then B1** (both deployed 2026-12-06, together rather than a day apart; 8.5), B2, B3 | **High** | Yes | No |
| 3 | P2: A2, A3, A4, rest of A5, C, B5 | Medium | Yes | No |
| 4 | D: axios 1.21.1 | Medium (hygiene) | Yes; separate small release, any time after Release 1 | No |
| 5 | P3: B4, B6 | Medium/Low | Yes | B4: yes |
| — | Separate dependency audit (57 findings) | To be assessed | — | — |

**Requires production confirmation:**
- PostgreSQL isolation level and worker count on Render (B1). B1 needs READ COMMITTED to answer 401 (8.2). ~~`SHOW default_transaction_isolation;` should return `read committed`.~~ Superseded (2026-12-06): that query alone can miss a level set by the app's connection. Run the two read-only checks in 8.3, Task B; `transaction_isolation` in the app check must be `read committed`.
- How many clinic users use Firefox (8.3: Firefox has the highest sign-out rate against B1 until A3a ships).
- The CORS preflight with `X-Tab-User` from the production frontend (A1).
- How clinics share computers and browser profiles (exposure of F1).
- The real 10-hour expiry and inactivity behaviour (Release 1 checklist 3.11).
- How production schedules jobs (B6).
- API JSON cache headers (not assessed).

## 17. Validation checklist (2026-12-06)

Recorded after the scratch cleanup on 2026-12-06.

| Check | Result |
|---|---|
| Scratch backend (:8002) and preview (:3020) stopped | **Done.** Both background tasks were stopped. No process or listener is left on 8002, 8003, 3020, 3021, 3031, 3041–3045 or the browser debugging ports (9340–9499) (`lsof -iTCP -sTCP:LISTEN`; `ps`) |
| Scratch database `pms_scratch_auth` dropped | **Done.** `dbctl.py drop` (it refuses any other database name). Remaining local databases: `pms_DB` and `pms_Trial_DB`, both untouched. Server 18.4, `read committed` |
| Scratch folders deleted | **Done.** Removed:<br>• `authinv`: scripts, results, logs, builds, synthetic credential file, expired-token file, scratch secret key;<br>• `axtrial`: frontend copies, npm cache, packed tarballs;<br>• `adv`, `advtools`, `bcd`.<br>All 84 symlinks in the copies pointed inside the scratch folder. The harness deleted each browser profile at the end of its run |
| Release 1 files, `package.json` and lockfile unchanged | **Done.** `shasum -a 256 -c` against the per-file baseline taken before the investigation: **25 of 31 entries OK**. They cover every Release 1 code and test file, `frontend/package.json`, `frontend/package-lock.json`, the performance-audit documents and the two 2026-12-04 security notes. The **6 that differ** are the Markdown files updated by this documentation step: `ARCHITECTURE.md`, `CHANGELOG.md`, `FEATURES.md` and the three Release 1 security documents. The baseline's hash of the whole `git diff` changes for the same reason |
| axios in the real `frontend/` | `npm ls axios` → `axios@1.13.3`. `node_modules/axios` is 1.13.3; the lockfile says 1.13.3 |
| Branch and `HEAD` | `main` at `b24bd8b` (unchanged) |
| No commit, push or deploy | None made |
| :8000 and :3000 | Never contacted (the harness failed any request to them). Nothing was listening on either at cleanup time; this work neither started nor stopped them |
| Other repository writes | Files changed today, other than caches: the 7 documentation files (6 updated, 1 new) and `.claude/settings.local.json` (Claude Code's local permission settings, gitignored). Two more files carry 2026-12-06 timestamps with **unchanged content**, and no tool call in this investigation wrote to them: `frontend/src/features/auth/Register.tsx` (identical to `HEAD`) and `docs/development/performance-audit/EXECUTIVE_SUMMARY.md` (matches the baseline hash) |
| Left in place (not from this investigation) | `/private/tmp/verify_chrome_profile2`, a headless Chrome profile from an earlier verification script in the same working session. No process uses it |

`git status --short` after the cleanup:

```text
 M backend/apps/billing/templates/billing/invoice_print.html
 M backend/apps/billing/views.py
 M backend/apps/clinical_templates/templates/clinical_templates/print_note.html
 M backend/apps/clinical_templates/views.py
 M docs/development/ARCHITECTURE.md
 M docs/development/CHANGELOG.md
 M docs/development/FEATURES.md
 M docs/development/performance-audit/EXECUTIVE_SUMMARY.md
 M docs/development/performance-audit/IMPLEMENTATION_NOTES.md
 M docs/development/performance-audit/OPTIMIZATION_ROADMAP.md
 M docs/development/security/2026-12-04-log-privacy-assessment.md
 M docs/development/security/2026-12-04-print-url-token-investigation.md
 M frontend/package.json
 M frontend/src/features/billing/billing.api.ts
 M frontend/src/features/billing/components/PrintInvoiceModal.tsx
 M frontend/src/features/clinical-template/clinical-templates.api.ts
 M frontend/src/features/clinical-template/pages/NoteEditor.tsx
 M frontend/src/features/patients/PatientClinicalNotesPage.tsx
 M frontend/src/lib/axios.ts
?? backend/apps/billing/test_invoice_print.py
?? backend/apps/clinical_templates/test_note_print.py
?? backend/apps/common/print_security.py
?? backend/apps/common/test_print_security.py
?? docs/development/security/AUTHENTICATION_HARDENING_PLAN.md
?? docs/development/security/PRINT_AUTHENTICATION_TEST_PLAN.md
?? docs/development/security/PRINT_RELEASE_1_DEPLOYMENT_CHECKLIST.md
?? docs/development/security/PRINT_URL_TOKEN_REMEDIATION_PLAN.md
?? frontend/src/components/print/
?? frontend/tests/
```

The only path that is new compared with the start of the investigation is `docs/development/security/AUTHENTICATION_HARDENING_PLAN.md`. Every other path was already listed at the start: the 28 Release 1 and earlier documentation paths.

## 18. Not tested

- Safari and Microsoft Edge (no claim is made).
- Brave with the guard prototype; Brave in the second lab and the adapter lab.
- Firefox renderer crash and page freeze (no WebDriver BiDi command).
- A real 10-hour inactivity or token expiry (the clock was simulated).
- Whether unsaved note text is lost when a tab's session is ended elsewhere (Suspected).
- The browser HTTP cache for API JSON responses.
- Mobile browsers and the Android app.
- Production: Render, Vercel, CORS, real worker timing.
- **B1 verification (8.3):**
  - Safari, Edge and mobile browsers;
  - production network timing between two tabs' refresh answers (scratch was all on one machine);
  - a frozen Firefox tab (Firefox used a hidden background tab instead);
  - SERIALIZABLE isolation;
  - a lock holder that stalls in production;
  - ~~the A3a change itself (Proposed, not built or prototyped);~~ Superseded (2026-12-06): built and tested in 8.4;
  - the production isolation level and timeouts: Requires production confirmation (checks 1 and 2 in 8.3, Task B, are ready for the owner);
  - which frontend production runs today (assumed to be `HEAD`);
  - more than two tabs, and tabs restored by the browser at start-up;
  - the account switch beyond one round per browser and backend.
