# R-29 (SEC-26) production verification checklist

**Status:** Pending. Prepared 2026-12-07. **Not verified**: none of the steps below has been performed in production yet. Fill in the "Result" column as you go, then record the outcome in the CHANGELOG and in PROJECT_STATUS (R-29, SEC-26).

**What is being verified:** archived clinical notes and note restoration are limited to the caller's clinic scope.
- Owners: their main clinic and branches.
- Staff and Branch Managers: their allowed branches.
- Another customer's patient or note: 404, the same answer as an unknown id.

Background: [FEATURES.md, "Clinical notes: archive and restore"](../FEATURES.md#clinical-notes-archive-and-restore-r-29-2026-12-07).

## 1. Release facts (checked 2026-12-07, read-only)

| Fact | Value | How checked |
|---|---|---|
| R-29 commit | `4d298c8` "R-29: scope archived clinical notes and restore to the caller's clinic (SEC-26)". Changes `backend/apps/clinical_templates/views.py` and adds `test_r29_archived_notes_scope.py` | `git show --stat 4d298c8` |
| Local `main` | `5a3b4ec` (docs commit on top of `4d298c8`), same as `origin/main`; working tree clean apart from `.claude/settings.json` | `git status`, `git log` |
| GitHub `jeremiahpantaras/PMS` (frontend, Vercel) | `main` = `5a3b4ec` | `git ls-remote` |
| GitHub `elpisoft/PMS` (backend, Render) | `main` = `5a3b4ec` | `git ls-remote` |
| Committed code = tested code | Yes. The tests ran on the working tree, and `git diff HEAD -- backend` is empty | `git diff` |
| Render live deploy | **Unknown.** Needs the owner (step 0) | — |
| Frontend | No change in R-29; nothing to deploy on Vercel | — |

## 2. Endpoints under test

Production API base: `https://malasakit-webservice.onrender.com/api` (from `frontend/src/lib/axios.ts`).

| Endpoint | Method | Who may use it | Expected after R-29 |
|---|---|---|---|
| `/clinical-templates/notes/archived/?patient=<patient id>` | GET | Any signed-in user | **200**: list of archived notes in the caller's scope (may be `[]`). **404** `{"detail": "Not found."}`: patient of another customer, unknown id or malformed id. **400** `{"detail": "patient parameter is required"}`: no `patient` |
| `/clinical-templates/notes/<note id>/restore/` | POST | Owner (or superuser), within scope | **200** `{"detail": "Clinical note restored successfully"}`. **404** `{"detail": "Archived note not found"}`: note outside the caller's scope, unknown, or not archived. **403** `{"detail": "You do not have permission to restore this note"}`: non-Owner, note in scope. **400**: an active note already exists for the same session |
| `/clinical-templates/notes/<note id>/archive/` | POST | Owner, or the note's own practitioner, within scope | **200** `{"detail": "Clinical note archived successfully"}`. Unchanged by R-29; used only to prepare test data |
| `/clinical-templates/notes/?patient=<patient id>` | GET | Any signed-in user | **200** paginated `results`. Unchanged; used to look up note ids |

**Responses that are not R-29 results:**
- **403** `{"detail": "Your subscription has ended. …"}` on a POST comes from the subscription middleware: that clinic's subscription has lapsed. Use accounts with active subscriptions.
- **401**: the sign-in has expired. Reload the app and sign in again.

The web app has no screen that archives, lists or restores archived notes, so these steps use the browser console.

## 3. What you need

- **Two separate customers** (two unrelated main clinics), ideally test or demo accounts with **synthetic patients only**:
  - **Clinic A:** an Owner account (`Owner A`). If possible, also a branch, a Staff account assigned to the main clinic (`Staff A`) and a Branch Manager of the branch (`BM A`).
  - **Clinic B:** an Owner account (`Owner B`).
- **Separate browsers or browser profiles** for each account. One person per tab: do not switch accounts inside one tab, because of the known stale-tab issue (SEC-01).
- **Test data** (synthetic):
  - In clinic A: a patient `PA` (main clinic) with one clinical note `NA`, and if there is a branch, a branch patient `PAB` with a note `NAB`.
  - In clinic B: a patient `PB` with a note `NB`.
  - Each note must be linked to an appointment. Create them in the app if needed.
- **Data changes:** steps 4, 9 and 13 change data (archive and restore) on these synthetic test notes only. Every other step only reads. Skip the data-changing steps if you do not want any production change. Steps 1-3 and 5-8 on already-archived notes still prove the scope.

**Console helper.** In each signed-in tab of the Malasakit app, open the developer tools, then the Console tab, and paste the helper below. Chrome may ask you to type `allow pasting` first. It uses the tab's own sign-in token, prints only the status code and a short summary, and sends nothing anywhere else.

```js
const API = 'https://malasakit-webservice.onrender.com/api';
async function call(method, path) {
  const r = await fetch(API + path, { method, headers: { Authorization: 'Bearer ' + localStorage.getItem('access_token') } });
  let body; try { body = await r.json(); } catch { body = '(no JSON body)'; }
  const summary = Array.isArray(body) ? `list of ${body.length}: ids ${body.map(n => n.id).join(', ')}`
               : body && body.results ? `page: ids ${body.results.map(n => n.id).join(', ')}`
               : JSON.stringify(body);
  console.log(method, path, '→', r.status, summary);
  return r.status;
}
```

**Finding ids:**
- The patient id is the number in the app address on the patient's page (`/patients/<id>`).
- Note ids: `await call('GET', '/clinical-templates/notes/?patient=<patient id>')`.

Do not paste console output with real patient data into chats or tickets.

## 4. Checklist

### Step 0: confirm the deployment (owner, Render dashboard)

| # | Action | Expected | Result |
|---|---|---|---|
| 0.1 | Render → the backend web service → Events / Deploys | Latest **Live** deploy is commit `5a3b4ec` (or `4d298c8`), with no failed deploy after it | |
| 0.2 | Note the deploy's finish time (12-hour format) | Recorded | |

### Step 1: read-only fingerprint (stop here if it fails)

Signed in as **Owner A**.

| # | Call | Expected after R-29 | Old code would give | Result |
|---|---|---|---|---|
| 1.1 | `await call('GET', '/clinical-templates/notes/archived/?patient=abc')` | **404** `{"detail":"Not found."}` | **500** (server error) | |
| 1.2 | `await call('GET', '/clinical-templates/notes/archived/?patient=999999999')` | **404** `{"detail":"Not found."}` | 200 `[]` | |
| 1.3 | `await call('GET', '/clinical-templates/notes/archived/')` | **400** `{"detail":"patient parameter is required"}` (unchanged) | 400 | |

If 1.1 returns 500 or 1.2 returns 200, R-29 is **not live**. Stop, and do not run the restore steps: on old code, step 10 would really restore another clinic's note.

### Step 2: prepare archived test notes (changes synthetic data)

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 2.1 | Owner A | `await call('POST', '/clinical-templates/notes/NA/archive/')` | **200** "Clinical note archived successfully" | |
| 2.2 | Owner A (if branch) | `await call('POST', '/clinical-templates/notes/NAB/archive/')` | **200** | |
| 2.3 | Owner B | `await call('POST', '/clinical-templates/notes/NB/archive/')` | **200** | |

(Replace `NA`, `NAB` and `NB` with the real note ids.)

### Step 3: authorized listing (same customer)

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 3.1 | Owner A | `archived/?patient=PA` | **200**, list contains `NA` | |
| 3.2 | Owner A | `archived/?patient=PAB` | **200**, list contains `NAB` (Owner sees branches) | |
| 3.3 | Owner B | `archived/?patient=PB` | **200**, list contains `NB` | |
| 3.4 | Staff A (main clinic) | `archived/?patient=PA` | **200**, contains `NA` | |
| 3.5 | Staff A (main clinic) | `archived/?patient=PAB` | **200**, `list of 0` (branch outside Staff A's scope) | |
| 3.6 | BM A (branch) | `archived/?patient=PAB` | **200**, contains `NAB` | |
| 3.7 | BM A (branch) | `archived/?patient=PA` | **200**, `list of 0` (main clinic outside BM A's branch) | |

(Calls are `await call('GET', '/clinical-templates/notes/archived/?patient=<id>')`.)

### Step 4: unauthorized listing (other customer)

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 4.1 | Owner B | `archived/?patient=PA` | **404** `{"detail":"Not found."}`, no note ids, no patient name | |
| 4.2 | Owner B | `archived/?patient=PAB` | **404**, same body | |
| 4.3 | Owner A | `archived/?patient=PB` | **404**, same body | |
| 4.4 | Staff A or BM A | `archived/?patient=PB` | **404**, same body | |
| 4.5 | Compare 4.1 with 1.2 | — | Identical status and body (another customer's patient looks unknown) | |

### Step 5: unauthorized restore (other customer; must not change anything)

Run only after step 1 passed.

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 5.1 | Owner B | `await call('POST', '/clinical-templates/notes/NA/restore/')` | **404** `{"detail":"Archived note not found"}` | |
| 5.2 | Owner A | `archived/?patient=PA` | **200**, still contains `NA` (not restored by 5.1) | |
| 5.3 | Owner A | `await call('POST', '/clinical-templates/notes/NB/restore/')` | **404** `{"detail":"Archived note not found"}` | |
| 5.4 | Owner B | `archived/?patient=PB` | **200**, still contains `NB` | |
| 5.5 | Owner A | `await call('POST', '/clinical-templates/notes/999999999/restore/')` | **404**, same body as 5.3 | |

### Step 6: restore rules inside one customer

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 6.1 | Staff A | `POST …/notes/NA/restore/` | **403** "You do not have permission to restore this note"; `NA` stays archived | |
| 6.2 | BM A | `POST …/notes/NA/restore/` (main-clinic note) | **404** "Archived note not found" (outside the branch) | |
| 6.3 | BM A | `POST …/notes/NAB/restore/` (own branch) | **403** (only Owners restore) | |

### Step 7: authorized restore (changes synthetic data)

| # | Who | Call | Expected | Result |
|---|---|---|---|---|
| 7.1 | Owner A | `POST …/notes/NA/restore/` | **200** "Clinical note restored successfully" | |
| 7.2 | Owner A | `archived/?patient=PA` | **200**, `NA` no longer listed | |
| 7.3 | Owner A | App: open patient `PA` → clinical notes | `NA` shows again as a normal note | |
| 7.4 | Owner A (if branch) | `POST …/notes/NAB/restore/` | **200** | |
| 7.5 | Owner B | `POST …/notes/NB/restore/` | **200** | |

### Step 8: regression spot checks (read-only, in the app)

| # | Who | Action | Expected | Result |
|---|---|---|---|---|
| 8.1 | Owner A | Open a patient's clinical notes, open a note, print it | Works as before | |
| 8.2 | Staff A / BM A | Open the clinical notes of a patient in their own clinic or branch | Works as before; other branches' notes not shown (unchanged rule) | |
| 8.3 | Owner | Render → Logs, filtered on `archived` and `restore` over the test window | No 500 errors; "Not Found" and "Forbidden" warnings for the 404 and 403 steps are expected | |

### Step 9: clean-up (optional; changes synthetic data)

Re-archive or delete the test notes if they should not stay visible. Record what you did.

## 5. Pass criteria

R-29 is **verified in production** only when all of the following hold:
- 0.1 shows the deploy;
- 1.1 and 1.2 return 404;
- every row in steps 4 and 5 returns 404, and 5.2 and 5.4 show nothing changed;
- steps 3, 6 and 7 behave as listed;
- 8.3 shows no server errors.

Then record in the CHANGELOG: the date and time (12-hour format), the deploy commit, which rows were run, and any row skipped (for example the branch rows if clinic A has no branch).
