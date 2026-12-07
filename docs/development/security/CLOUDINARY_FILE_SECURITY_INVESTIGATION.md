# Cloudinary patient file security investigation

**Status:** Proposed. Investigation only (2026-12-06, 8:56 PM). No application code, dependency, migration, Cloudinary setting, production data or Git state was changed. Every remediation below is **Proposed**, not implemented.
**Scope:**
- how patient files are uploaded, stored, named, delivered, read by the server, deleted and replaced;
- who can reach them through the API;
- how to protect existing and new files.

**Code base:** `main` at `8b34593` (working tree clean apart from an untracked `.claude/settings.json`).
**Related:** [Project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md) (SEC-22, SEC-23, SEC-24, R-26, R-27) · [Architecture](../ARCHITECTURE.md) (Security posture) · [CHANGELOG](../CHANGELOG.md) (2026-12-06 entry).

---

## 1. Evidence labels and safeguards

Every finding carries one label.

| Label | Meaning | Maps to the status document's label |
|---|---|---|
| **Code-inspected** | Read in the source; not executed | Code review |
| **Offline-controlled** | Executed with the installed SDK and the project's storage class, fake credentials, outbound network blocked at socket level | Verified |
| **Scratch-tested** | Reproduced on a scratch backend (`pms_scratch_cloud`) with synthetic data and in-memory storage | Reproduced |
| **Owner-confirmed** | Confirmed by the owner (dashboard or decision) | Owner-reported |
| **Unverified** | Needs a disposable Cloudinary account, or authorized production checks | Requires production confirmation |

**What was not done:**
- No request was made to the real Cloudinary account or to production.
- `backend/.env` was not read. The scratch settings replaced `dotenv.load_dotenv` with a no-op, and the scratch database used local trust authentication as the OS user.
- No real patient file, URL or public ID was used.

So **this document does not claim that any real Cloudinary asset is exposed**. Real exposure is **Unverified** until the owner authorizes a check (section 13).

**Safeguards that were checked:**
- Scratch settings asserted the database name `pms_scratch_cloud` and `DEBUG=False`. They also asserted an empty `REDIS_URL`, no `DATABASE_URL` and a fake Cloudinary cloud name.
- Write counters of `pms_DB` and `pms_Trial_DB` (`pg_stat_database` inserted, updated, deleted) were identical before and after all runs:
  - `pms_DB`: 52929 / 4305 / 4038;
  - `pms_Trial_DB`: 20457 / 2566 / 1850.
- The scratch database and scripts were deleted afterwards (section 15).

---

## 2. Summary

**Urgent, and separate from Cloudinary.** Any Owner can read, change and delete other clinics' records through three API endpoints:

| Endpoint | Data |
|---|---|
| `/api/attachments/` | Attachment metadata and file URLs |
| `/api/clinical-notes/` | The legacy SOAP notes, returned decrypted |
| `/api/reports/` | Report data |

- **Scratch-tested** in both directions: list, retrieve, `PATCH` and `DELETE`.
- **Any signed-in user** can also attach a file to another clinic's patient, and that clinic's staff then see the file (Scratch-tested).
- Owner accounts can be **self-registered**: `POST /api/auth/register-admin/` is `AllowAny` after email verification and creates a clinic and an Owner (Code-inspected; the sign-up flow was not exercised).
- The web app does not call these endpoints (Code-inspected). They are reachable by direct API calls with an ordinary access token.
- **Recommendation:** treat as **P0 (R-27)**, ahead of the Cloudinary work.

**Cloudinary storage design (Offline-controlled):**
- Patient files are uploaded with **no delivery type**, so Cloudinary's default public `upload` type is used.
- URLs carry **no signature and no expiry**.
- The PDF "signed" URLs carry a **permanent, deterministic** signature.
- Letter PDFs are uploaded under a file name that contains the **patient's full name** (Scratch-tested: the stored name and `CaseDocument.file_name` both contain it).
- The server reads files back through the **public URL**. Storage `delete` sends no delivery type.

**File lifecycle (Scratch-tested):**
- **No file is ever removed from storage:** the storage spy recorded 0 deletes across case document delete, letter delete, attachment delete, patient delete, soft delete and avatar replacement.
- Letter PDFs are **shared** by the `Letter` row and its synced `CaseDocument` row.
- Editing a letter **does not regenerate** its PDF (a logged error), and **replicate returns 500**.

**Target (Proposed):**
- patient files stored as Cloudinary **authenticated** assets;
- **neutral UUID** public IDs;
- **short-lived** delivery links issued only for rows the scoped querysets return;
- reference-counted deletion;
- a dry-run-first, resumable migration with a manifest.

The exact delivery mechanism is chosen after a disposable-account test (section 8).

---

## 3. File-bearing fields and lifecycle

All fields use the default storage. When `DEBUG` is off, that is `config.storage.AutoMediaCloudinaryStorage` (`backend/config/settings.py`). It subclasses django-cloudinary-storage 0.3.0's `MediaCloudinaryStorage`, on cloudinary SDK 1.44.1.

**Patient data:**

| Field (table) | Folder (public ID prefix) | Resource type | Writer | Reader | Delete / replace |
|---|---|---|---|---|---|
| `records.CaseDocument.file` | `media/case_documents/` | `raw` (pdf/doc/docx) | `POST /api/case-documents/` (5 MB, PDF/DOC/DOCX); letter generation (shares the letter's asset) | `CaseDocumentSerializer` (PDF: permanent signed URL; others: plain URL); frontend `PatientDocumentsPage.tsx:202`, `WorkspaceDocumentsFeed.tsx:95`, `DocumentPreviewModal.tsx:49` open `doc.file` directly | API delete removes the row only; the asset stays |
| `records.Attachment.file` | `media/attachments/` | by extension | `POST /api/attachments/` (no type, size or patient-clinic check) | `AttachmentSerializer` (`fields='__all__'`); no frontend caller | API delete removes the row only |
| `letters.Letter.rendered_pdf` | `media/letters/pdfs/` | `raw` | `POST /api/letters/letters/generate/`, named `Letter_<id>_<Patient_Full_Name>.pdf` (`letters/views.py:285`) | `LetterSerializer`; `send_email` reads the bytes through storage (`views.py:447`) | API delete removes the row only; the synced `CaseDocument` keeps the same asset |
| `patients.Patient.avatar` | `media/patient_avatars/` | `image` | `PATCH /api/patients/<id>/` (`fields='__all__'`) | `PatientSerializer` | Replacement leaves the old asset |
| `reports.Report.file` | `media/reports/` | by extension | No writer found | `ReportSerializer` | — |
| `support` attachments | `media/support/attachments/` | by extension | Support tickets | Backend `FileResponse` (`support/views.py:106`), but the asset itself is public | Not reviewed |

**Not patient data:** staff `User.avatar` (`avatars/`, deleted on replace at `accounts/views.py:2322`), clinic logos, service and portal images. They can stay public.

**Not on Cloudinary:** consent signatures (base64 in the database). `notifications.CommunicationAttachment.file_url` is a text field with no writer found.

---

## 4. Findings

Severity follows the status document's model.

**Authorization**

| Id | Finding | Severity | Evidence |
|---|---|---|---|
| CF-01 | `AttachmentViewSet`, `ReportViewSet` and the legacy `records.ClinicalNoteViewSet` return **every clinic's rows when `user.is_owner`** (`records/views.py:30-34, 115-119`, `reports/views.py:104-108`). Owner Y listed and retrieved Owner X's synthetic sentinels in all three, and the reverse. | Critical (combined with CF-03) | Scratch-tested (section 6.2) |
| CF-02 | The same Owners can **change and delete** the other clinic's rows: `PATCH` 200 with the database field changed; `DELETE` 204 with the row gone, a hard delete even for soft-delete models. | Critical | Scratch-tested |
| CF-03 | Owner accounts can be self-registered: `register-admin` is `AllowAny` after email OTP verification, and creates a main clinic, an `OWNER` user and a trial subscription. | Raises CF-01/02/04 | Code-inspected (`accounts/views.py:197`) |
| CF-04 | **Any signed-in user** (Owner or staff) can `POST /api/attachments/` for another clinic's patient. The row is saved against that patient, and the other clinic's Owner and staff then see it in `/api/attachments/`. No file type or size checks. | High | Scratch-tested (write, persistence, visibility); checks Code-inspected |
| CF-05 | `/api/clinical-notes/?appointment=` is ignored (`appointment` is not in `filterset_fields`): every note in the caller's scope is returned. For an Owner, that is all clinics. The only frontend function that calls it (`appointment.api.ts:252`) has no callers. | Medium | Scratch-tested; frontend Code-inspected |
| CF-06 | Clinic-family scope is inconsistent. The Owner's intended scope is the family (`User.get_managed_branches`, `Clinic.get_all_branches`). But case documents and letters filter by `clinic=user.clinic`, so Owner X got 404 for branch XB's case document and letter, while the CF-01 endpoints showed every clinic. | Low (design input for R-27) | Scratch-tested with synthetic branch data; real branch row assignment Unverified |
| CF-07 | `ClinicalNoteViewSet.sign` lets any Owner sign a note that the CF-01 queryset exposes. | Medium | Code-inspected |

**Cloudinary storage and delivery**

| Id | Finding | Severity | Evidence |
|---|---|---|---|
| CF-10 | Uploads send `use_filename`, `resource_type`, `tags` and `folder`, but **no `type`** (so the default `upload`, public) and no `access_mode`. URLs have the form `https://res.cloudinary.com/<cloud>/<rt>/upload/v1/<public_id>`, with no signature and no expiry. | High (design) | Offline-controlled. Whether the real account serves each type without restriction is Unverified |
| CF-11 | PDF case documents use `cloudinary_url(..., sign_url=True)` (`records/serializers.py:145`). The signature (`s--…--`) is identical on every call and has **no expiry**, so it is a permanent link, not time-limited access. | High (design) | Offline-controlled |
| CF-12 | Letter PDFs are uploaded as `Letter_<id>_<Patient_Full_Name>.pdf` with `use_filename=True`. The stored name and `CaseDocument.file_name` contain the patient's name. | High (privacy) | Scratch-tested (stored name), Offline-controlled (upload request). The Cloudinary public ID derived from the file name is documented SDK behaviour, Unverified on the account |
| CF-13 | Server-side reads (`_open`, `exists`, `size`) fetch the **public unsigned URL** with `requests`. The letter email uses `_open`. Making assets authenticated without changing this breaks those reads. | Design constraint | Offline-controlled |
| CF-14 | Storage `delete` calls `destroy(public_id, invalidate=True, resource_type=…)` with **no `type`**, so it would not find an `authenticated` asset. | Design constraint | Offline-controlled |
| CF-15 | Frontend links open `doc.file` directly, so file URLs land in browser history and can be forwarded. | Medium | Code-inspected |
| CF-16 | No logging of patient file URLs found. The only file-name log line is a staff avatar (`accounts/views.py:2365`). | Informational | Code-inspected (pattern search; not exhaustive) |

**File lifecycle**

| Id | Finding | Severity | Evidence |
|---|---|---|---|
| CF-20 | No code path deletes a patient file. Spy deletes = 0 for: case document `DELETE` (upload and letter-synced), letter `DELETE`, attachment `DELETE`, patient `DELETE` (database cascade removed the rows, both files stayed), `soft_delete()`, avatar replacement (2 saves, 0 deletes, old file kept). | Medium (orphans stay public) | Scratch-tested |
| CF-21 | One letter PDF is referenced by two rows (`Letter.rendered_pdf` and its `CaseDocument.file`, same storage name). Deleting either row leaves the other reference and the file. | Design constraint | Scratch-tested |
| CF-22 | Editing a letter's content returns 200 but does **not** regenerate the PDF. `LetterViewSet.perform_update` calls `LetterGeneratorService(letter).generate_pdf()`, which fails with "LetterGeneratorService() takes no arguments" and is logged, so the stored PDF no longer matches the letter. | Medium (functional) | Scratch-tested |
| CF-23 | `POST /api/letters/letters/<id>/replicate/` returns **500**: `replicate` sets `signature_data = None` on a `NOT NULL` column (`letters/views.py:493`). | Medium (functional) | Scratch-tested |
| CF-24 | Patient-case hard delete is disabled for everyone (`CASE_HARD_DELETE_ROLES = ()`, `DELETE /api/patient-cases/<id>/` returned 403). The plan's reference to `patients/views.py:2293` as "patient delete" was wrong; that is the case delete. | Informational | Scratch-tested |

---

## 5. Step 1: offline SDK proof

**Command** (script in the scratch folder, since deleted):

```bash
env -u CLOUDINARY_URL -u CLOUDINARY_API_SECRET -u CLOUDINARY_API_KEY -u CLOUDINARY_CLOUD_NAME \
  backend/virt/bin/python -I step1_offline_sdk.py
```

**How it ran:**
- Django was configured with `settings.configure` (no project settings, no `.env`), a fake cloud name and fake keys.
- `socket.connect`, `connect_ex`, `create_connection` and `getaddrinfo` raised. The guard was proven first: a request to Cloudinary failed with the guard's error. A first run also tripped the guard on an unstubbed Admin API call, which shows that no call could leave the machine.
- `uploader.upload`, the uploader and Admin API `call_api`/`call_json_api`, and `requests.get`/`head` in the storage module were recorders.

**Results** (signatures, timestamps and keys redacted; `<cloud>` is the fake cloud name):

| Check | Result |
|---|---|
| Upload options: image, PDF, DOCX, letter PDF | `{'use_filename': True, 'resource_type': 'image'\|'raw', 'tags': 'media', 'folder': 'media/<folder>'}`; `type`, `unique_filename` and `access_mode` absent |
| Default URL (`storage.url`) | `https://res.cloudinary.com/<cloud>/raw/upload/v1/media/case_documents/<name>.pdf`; no `s--` signature, no expiry |
| Current PDF signing | `…/raw/upload/s--<sig>--/v1/…pdf`; identical in calls 1.2 s apart; no expiry |
| Authenticated signed URL (`type='authenticated', sign_url=True`) | `…/raw/authenticated/s--<sig>--/v1/…` for PDF, DOCX and image; identical 1.1 s apart; no expiry. Without `sign_url` there is no signature |
| `private_download_url(..., type='authenticated', expires_at=T)` | `https://api.cloudinary.com/v1_1/<cloud>/raw/download?timestamp=<ts>&public_id=…&type=authenticated&expires_at=<exp>&signature=<sig>&api_key=<api_key>`; images add `format` |
| Same `expires_at`, same second | Identical URL |
| Same `expires_at`, 1.1 s later | Different (the timestamp is signed) |
| Different `expires_at` | Different |
| `attachment=True` | Adds `attachment=1` (download rather than inline display; browser behaviour Unverified) |
| No `expires_at` | No expiry parameter in the URL |
| Host and key | API host, not the CDN; the URL carries the account's **API key** (not the secret) |
| Token URL (`auth_token={key, duration}`) | `…/raw/authenticated/v1/…?__cld_token__=exp=<exp>~hmac=<hmac>`; no `s--` signature unless `set_url_signature=True`. ACL token form `exp=…~acl=%2fraw%2fauthenticated%2f*~hmac=…`. Without a key the SDK raises `TypeError` |
| Rename | `rename` params `{type: 'upload', invalidate: True, from_public_id, to_public_id, to_type: 'authenticated'}` with `resource_type` in the options. Works for a neutral new ID or the same ID |
| Destroy | `{invalidate: True, public_id}` with `resource_type`; **no `type`** |
| Inventory | `GET resources/<rt>/<type>` with `prefix` and `max_results`; `GET resources/<rt>` without a type; `GET resources/by_asset_folder` with `asset_folder`; `GET resources/<rt>/upload` with `public_ids`; `GET resources/by_asset_ids` (available in 1.44.1) |
| Server reads | `_open` (GET) and `exists`/`size` (HEAD) use `…/raw/upload/v1/…`, unsigned, type `upload` |

**Not proven offline:**
- that Cloudinary enforces `expires_at`;
- that it enforces tokens (needs the token feature enabled);
- that `rename` with `to_type` succeeds on this plan;
- how the CDN caches authenticated or download responses.

These stay **Unverified** (section 13).

---

## 6. Step 2: scratch backend reproduction

### 6.1 Setup

**Commands** (scripts in the scratch folder, since deleted):

```bash
python dbctl_cloud.py create            # CREATE DATABASE "pms_scratch_cloud" (name asserted; refuses reuse)
source cloud_env.sh                     # CLOUD_SCRATCH=1, DEBUG=False, REDIS_URL=, DB_NAME=pms_scratch_cloud,
                                        # fake CLOUDINARY_*, DJANGO_SETTINGS_MODULE=cloud_settings
cd backend && virt/bin/python manage.py migrate --noinput         # exit 0
virt/bin/python -I step2_scenarios.py                             # exit 0
python dbctl_cloud.py drop              # DROP DATABASE pms_scratch_cloud (and test_ copy if present)
```

**Environment:**
- `cloud_settings` wraps `config.settings`. The default storage is a spy subclass of Django `InMemoryStorage` that records every `save` and `delete`.
- Requests go through Django's test client with real SimpleJWT access tokens.

**Synthetic data:**
- Family X: main clinic, branch XB, an Owner, a staff user, a Branch Manager of XB (with `UserBranchAccess`, `is_managed=True`) and a practitioner.
- Family Y: an Owner, a staff user and a practitioner.
- Per clinic: a patient, appointments, legacy notes, an attachment, a report, a case document and a letter.
- Each record has a random sentinel (`SENT-<family>-<kind>-<hex>`). Separate "victim" rows were used for `PATCH` and `DELETE`.
- Output records statuses, counts and sentinel presence only.

**Run history:**
1. The first run used `/api/letters/` and got 404 for every letter request. The real route is `/api/letters/letters/`.
2. The second run stopped at `replicate` (500, CF-23).
3. The final run used a fresh database and a client that returns 500s instead of raising. Its results match run 2 for every authorization scenario and are the ones below.

### 6.2 Cross-clinic list and retrieve (2a, 2b)

`GET /api/<endpoint>/`: which synthetic sentinels appear (X main, X's branch XB, Y).

| Endpoint | Owner X | Owner Y | Staff X | Staff Y | BM of XB |
|---|---|---|---|---|---|
| `attachments` | X, XB, **Y** (5 items) | **X, XB**, Y (5) | X (2) | Y (2) | X (2) |
| `reports` | X, XB, **Y** (5) | **X, XB**, Y (5) | X (2) | Y (2) | X (2) |
| `clinical-notes` | X, XB, **Y** (6) | **X, XB**, Y (6) | X (3) | Y (2) | X (3) |
| `case-documents` | X (2) | Y (2) | X (2) | Y (2) | X (2) |
| `letters/letters` | X (2) | Y (2) | X (2) | Y (2) | X (2) |

`GET /api/<endpoint>/<known foreign id>/`:

| Endpoint | Owner Y → X | Owner X → Y | Staff Y → X | Owner X → own branch XB |
|---|---|---|---|---|
| `attachments` | **200, sentinel present** | **200, present** | 404 | 200 |
| `reports` | **200, present** | **200, present** | 404 | 200 |
| `clinical-notes` | **200, present** | **200, present** | 404 | 200 |
| `case-documents` | 404 | 404 | 404 | 404 (CF-06) |
| `letters/letters` | 404 | 404 | 404 | 404 (CF-06) |

### 6.3 Cross-clinic PATCH and DELETE, then a database check (2a)

| Endpoint | Owner Y on X's row | Owner X on Y's row |
|---|---|---|
| `attachments` | PATCH 200, **field changed**; DELETE 204, **row gone** | Same |
| `reports` | PATCH 200, **changed**; DELETE 204, **gone** | Same |
| `clinical-notes` | PATCH 200, **changed**; DELETE 204, **gone** | Same |
| `case-documents` | PATCH 404, unchanged; DELETE 404, intact | Same |
| `letters/letters` | PATCH 404, unchanged; DELETE 404, intact | Same |

### 6.4 Attachment write to a foreign patient (2c)

| Request | Status | Saved | Row's patient is X's | Seen by Owner X | Seen by Staff X |
|---|---|---|---|---|---|
| Owner Y `POST /api/attachments/` (`patient=<X patient>`, synthetic DOCX) | 201 | Yes | Yes | Yes | Yes |
| Staff Y, same request | 201 | Yes | Yes | Yes | Yes |

### 6.5 `appointment` filter (2d)

`GET /api/clinical-notes/?appointment=<id>`:

| Caller and appointment | Items | Note for appt 1 | Note for appt 2 | Y note | XB note |
|---|---|---|---|---|---|
| Owner X, X appointment 1 | 4 | yes | **yes** | **yes** | yes |
| Owner X, X appointment 2 | 4 | **yes** | yes | **yes** | yes |
| Owner X, Y's appointment | 4 | yes | yes | yes | yes |
| Owner Y, X appointment 1 | 4 | yes | yes | yes | yes |
| Staff X, X appointment 1 | 2 | yes | **yes** | no | no |
| Staff Y, X appointment 1 | 1 | no | no | yes | no |

The filter is ignored in every case: results follow the caller's queryset scope only.

### 6.6 Lifecycle with the storage spy (2e)

| Case | Request | Status | Result |
|---|---|---|---|
| Upload | `POST /api/case-documents/` (synthetic PDF) | 201 | 1 save |
| Delete upload | `DELETE /api/case-documents/<id>/` | 204 | Row gone; **0 deletes; file still stored** |
| Generate letter | `POST /api/letters/letters/generate/` | 201 | 1 save; `Letter.rendered_pdf` and the synced `CaseDocument.file` have the **same storage name**; that name and `CaseDocument.file_name` contain the synthetic patient's last name |
| Delete synced document | `DELETE /api/case-documents/<letter doc>/` | 204 | Row gone; 0 deletes; the letter still references the file; file stored |
| Edit letter | `PATCH /api/letters/letters/<id>/` (`content_html`) | 200 | PDF name unchanged; 0 saves; regeneration error logged (CF-22) |
| Replicate | `POST /api/letters/letters/<id>/replicate/` | **500** | No copy (CF-23) |
| Delete letter | `DELETE /api/letters/letters/<id>/` | 204 | **Hard delete**; 0 deletes; file stored |
| Soft delete | `CaseDocument.soft_delete()` then `GET /api/case-documents/` | 200 | Not listed; 0 deletes; file stored |
| Avatar replace | `PATCH /api/patients/<id>/` twice (`avatar`) | 200, 200 | 2 saves, 0 deletes; old avatar still stored |
| Case hard delete | `DELETE /api/patient-cases/<id>/` | 403 | Row present (CF-24) |
| Patient delete | `DELETE /api/patients/<id>/` (with a case document and an attachment) | 204 | Patient, document and attachment rows gone (cascade); 0 deletes; both files stored |
| Attachment delete | `DELETE /api/attachments/<own id>/` | 204 | Hard delete; 0 deletes; file stored |

**Spy totals:** 20 saves, 0 deletes.

---

## 7. Exposure scope

**Fields and folders that hold patient data** (Code-inspected):

| Folder | Field | Notes |
|---|---|---|
| `media/case_documents/` | `CaseDocument.file` | |
| `media/attachments/` | `Attachment.file` | |
| `media/letters/pdfs/` | `Letter.rendered_pdf` | Names contain patient names |
| `media/patient_avatars/` | `Patient.avatar` | |
| `media/reports/` | `Report.file` | No writer found |
| `media/support/attachments/` | Support attachments | May contain screenshots with patient data; owner decision |

**Counts are not known.** The number of assets per folder, how many have no database row, and the number of rows behind the CF-01 endpoints are **owner-confirmation tasks** (section 13). They are not estimated here.

**Who could reach a public file:**
- anyone holding its URL, through browser history, forwarded links or a copied link;
- for letter PDFs, possibly anyone able to guess the name pattern. This is **Unverified**: the random suffix that Cloudinary normally adds with `use_filename` was not observed, because no real upload was made.

How the real account treats unsigned PDF, DOCX and image URLs depends on its "strict" delivery settings, which are **Unverified**.

---

## 8. Delivery options compared (Proposed)

| Option | Time-limited | Served from | Bandwidth on Render | Browser preview | Plan or feature needs | Verdict |
|---|---|---|---|---|---|---|
| Current public `upload` type | No | CDN | None | Inline | None | Not acceptable for patient files |
| Authenticated type + `sign_url=True` | **No**: deterministic, permanent signature (CF-11) | CDN | None | Inline | Authenticated delivery | Better than public, **not** time-limited; never treat as an access token |
| Authenticated type + `private_download_url(expires_at=…)` | Yes; `expires_at` is in the signed URL (enforcement Unverified) | API host (`api.cloudinary.com`), not the CDN; caching Unverified | None | `attachment` flag picks download or inline (browser behaviour Unverified) | Authenticated or private delivery; API rate limits Unverified | **Preferred candidate** if enforcement holds |
| Authenticated type + token (`auth_token`, `__cld_token__`) | Yes, by token `exp` (enforcement Unverified) | CDN | None | Inline | **Token-based access must be enabled on the account; do not assume it** | Good if the owner confirms the feature |
| Backend proxy (`FileResponse`, like support attachments) | Per request (session-bound) | Render | **All bytes pass through Render**, which matters on Starter | Inline | None | Strongest control; fallback if neither Cloudinary option is available |

**Target security boundary:** the asset is **authenticated** at Cloudinary, so unsigned URLs fail. The app issues a **short-lived** link only after the scoped queryset authorizes the row. The mechanism is the second-last or third-last row, chosen after the disposable-account test (section 13).

---

## 9. Recommended architecture (Proposed)

1. **Storage class for patient folders.**
   - Uploads to `case_documents/`, `attachments/`, `letters/pdfs/`, `patient_avatars/`, `reports/` and (if the owner agrees) `support/attachments/` use `type='authenticated'`.
   - Public IDs are `media/<folder>/<uuid4>`, never user or patient names: `use_filename=False`, the extension kept for `raw`.
   - Non-patient images stay on the current public storage.
2. **Delivery.**
   - Serializers stop returning `FileField.url`. They return a short-lived link (about 10 minutes), generated per response and only for rows in the scoped queryset.
   - Optional `GET …/<id>/download/` returns a 302 to a fresh link, so the frontend never stores long-lived URLs.
   - The PDF `sign_url=True` branch in `CaseDocumentSerializer` goes.
3. **Server reads.** `_open`, `exists`, `size` and the letter email use the Admin or download API with the asset's type, not the public URL. `delete` passes `type`.
4. **Display names.** `CaseDocument.file_name` and the letter file name use neutral names, for example `Letter_<id>.pdf`. The UI can still show the subject.
5. **Settings** (owner, dashboard). Keep "strict PDF/ZIP delivery"; enable "strict transformations"; confirm whether token access is enabled.

**Phase 0 authorization fix (R-27, before any Cloudinary work):**
- scope `AttachmentViewSet`, `ReportViewSet` and the legacy `ClinicalNoteViewSet` to the caller's **clinic family** for Owners, the same rule as appointments and billing, and to the caller's clinic for others;
- validate in `AttachmentSerializer` that the patient (and note) belong to the caller's scope, and add file type and size checks like `CaseDocumentSerializer`;
- add `appointment` to the legacy notes' `filterset_fields`, or retire the legacy endpoints if production row counts show they are unused (owner decision);
- confirm with the owner that no role is meant to see several unrelated clinic families.

---

## 10. Shared assets and lifecycle rules (Proposed)

- **Reference counting.** An asset may be referenced by `Letter.rendered_pdf` and `CaseDocument.file` (CF-21), and in future by any copy. Before deleting an asset, count references across every file field that can hold it, **soft-deleted rows included**.
- **Soft delete.** Keep the asset; stop issuing delivery links for soft-deleted rows. The scoped querysets already exclude them.
- **Permanent delete.** Delete the asset only when no reference remains, in `transaction.on_commit`, with the asset's `resource_type` and `type`.
- **Replacement** (avatar, regenerated letter). Remove the old asset after the new one is committed, if it is no longer referenced. Fix CF-22 first, so regeneration really creates a new asset.
- **Cascades.** Patient deletion cascades rows without touching files (CF-20). Either collect the asset names before the cascade and apply the same rule, or record them for the orphan process.
- **Retention.** How long clinical files are kept after deletion is an **owner and privacy-contact decision**. Until then, nothing is destroyed, but orphans are made authenticated.
- **Orphans.** List the assets that no row references. Make them authenticated first; delete them only after the privacy contact's evidence decision (status document R-02).

---

## 11. Inventory, aware of folder mode (Proposed)

1. **Start from the database.** For each patient file field, list `(table, primary key, field, storage name)`. This is the authoritative reference list.
2. **Then list Cloudinary.** For each `resource_type` (`image`, `raw`, `video`) and each delivery type (`upload`, `authenticated`, `private`), list by public ID prefix (`media/case_documents/`, …). Record `asset_id`, `public_id`, `resource_type`, `type`, `bytes` and `created_at`.
3. **Folder mode** (owner check, section 13):
   - **Fixed folders:** the folder is part of the public ID, so the prefix listing is complete.
   - **Dynamic folders:** the asset folder and the public ID path can differ. Cross-check with `resources_by_asset_folder`, and match assets by `public_id` and `asset_id`, not by folder.
4. **Match.**
   - Assets with no row are orphans.
   - Rows with no asset are missing files.
   - Rows sharing one asset are shared.
5. **Output.** Production counts only (per folder and type, orphans, shared), never names or URLs. Running it against production needs **separate owner authorization**.

---

## 12. Migration of existing assets (Proposed, not run)

**Manifest.** One entry per **asset**, not per row. It is stored outside Git and logs, because old public IDs contain patient names; its retention and destruction are an owner decision. Each entry holds:
- `asset_id`;
- old public ID and new neutral public ID (`media/<folder>/<uuid4>[.ext]`);
- `resource_type`, old type and new type (`authenticated`);
- **every** database reference (table, primary key, field);
- per-step status and timestamps;
- the verification results.

**Order for each asset:**
1. **Dry run.** Build the manifest from the inventory and make no write calls. The owner reviews the counts.
2. **Rename and convert.** `uploader.rename(old, new, resource_type=…, type='upload', to_type='authenticated', invalidate=True)`.
3. **Update references.** Update every recorded reference to the new name in one database transaction. If any reference is missing or extra compared with a fresh scan, stop.
4. **Verify.** A fresh authorized link returns the file (status and size match). The old public URL fails (404 or 401). Only then mark the asset migrated.
5. **Resume.** Rerun from the manifest. Stop on any unexpected API result; never skip silently.

**Other rules:**
- **Shared assets** are renamed once, and all their references are updated together.
- **Between steps 2 and 3**, the database briefly points to an old name. Run the migration in a maintenance window, or give storage reads a fallback lookup through the manifest. The choice is an owner decision.
- **The code goes first:** deploy the new storage class and delivery code before migrating, so that new uploads are already protected and migrated assets are readable.

---

## 13. Risks, owner decisions and separately authorized checks

**Risks:**
- CDN invalidation takes time to propagate. Old URLs may keep working briefly after a rename.
- Copies already downloaded (devices, email attachments, browser caches and history) cannot be recalled.
- Old shared links break by design. Clinics may need a notice.
- Plan features (authenticated delivery, token access) may not be available, which forces the backend proxy and its Render bandwidth.
- Admin API rate limits during the inventory and migration.
- The manifest holds patient names until it is destroyed.
- Fixing CF-01 removes Owner access to other clinics' legacy rows. If any workflow relies on it, it will surface as 404s.

**Owner dashboard checks** (read-only, no setting changes):
1. Cloudinary plan, and whether authenticated or private delivery and **token-based access** are available and enabled.
2. **Folder mode:** fixed or dynamic.
3. "Strict PDF/ZIP delivery" and "strict transformations" settings.
4. Account security: who has dashboard access, API key rotation history.

**Separately authorized checks (not done):**
- a disposable Cloudinary account, with synthetic files only, to verify:
  - `private_download_url` expiry for `raw` PDF and DOCX, and for images;
  - inline vs download behaviour in browsers;
  - `rename` with `to_type`;
  - invalidation timing;
  - listing in each folder mode;
  - token access, if enabled;
- production **counts only**:
  - assets per folder and delivery type;
  - orphans;
  - legacy `clinical_notes`, `clinical_attachments` and `reports` row counts;
- whether production serves an unsigned URL for each file type. This needs explicit authorization and a synthetic test asset, never a patient file.

**Decisions:**
- the delivery mechanism (section 8);
- the retention period;
- orphan handling;
- the maintenance window vs fallback;
- whether to retire the legacy endpoints;
- neutral display names;
- whether support attachments count as patient data.

---

## 14. Regression test plan

**Authorization** (R-27):
- for each of attachments, reports and legacy notes: a foreign-family sentinel is absent from list and retrieve, foreign IDs return 404, and `PATCH` and `DELETE` on foreign rows return 404 with the database unchanged;
- the Owner still sees the own family's branches;
- an attachment `POST` for a foreign patient returns 400 or 404 and nothing is saved;
- the `appointment` filter returns only that appointment's note;
- self-registered Owner accounts get no cross-clinic access.

**Delivery:**
- serializers never return a public `upload` URL for patient folders;
- links expire, and a link is issued only for rows in the scoped queryset;
- soft-deleted rows get no link;
- the frontend opens files through the new link or endpoint only.

**Storage:**
- new patient uploads send `type='authenticated'` and a UUID public ID with no names;
- `_open`, the letter email, `exists` and `size` work for authenticated assets;
- `delete` passes `type`.

**Lifecycle:**
- deleting one of two references keeps the asset; deleting the last removes it after commit;
- a rollback keeps it;
- avatar replacement removes the old asset;
- patient deletion follows the rule;
- letter edit regenerates the PDF (CF-22);
- replicate works (CF-23).

**Migration command:**
- the dry run makes no write calls;
- it resumes after an interruption;
- it stops on an unexpected result;
- a shared asset is renamed once with all references updated;
- an asset is never marked migrated without both verification checks.

**Disposable account:** the items in section 13.

The Step 1 and Step 2 scripts are the model for these tests: a socket guard plus stubs, and sentinels plus a storage spy. They should be rebuilt as proper Django tests in the implementation task.

---

## 15. Implementation follow-up: R-27 (2026-12-06)

**Status:** Implemented and tested on a scratch database (2026-12-06, about 10 PM). Committed as `c07e8d3` and pushed to both repositories (Owner-reported, 2026-12-07); deployment not yet confirmed. Superseded (2026-12-07): "Not committed, not deployed." The follow-up [file security audit](CLOUDINARY_FILE_SECURITY_AUDIT.md) (2026-12-07) extends sections 3 to 14. It covers CF-01, CF-02, CF-04, CF-05 and CF-07. It does not change any Cloudinary behaviour (CF-10 to CF-24 stay open), and it does not change owner registration (CF-03). Sections 1 to 14 above are the original investigation, unchanged.

**Code:**

| File | Change |
|---|---|
| `backend/apps/common/clinic_scope.py` (new) | `record_clinic_scope(user)`: Owners get their clinic family through `User.get_managed_branches()` (main clinic and active branches, the set appointments and billing use); other roles get their own clinic. `user_clinic_family(user)`: the user's whole family, any role. `limit_related_fields()`: restricts a serializer's writable related fields to a scope. Returns lazy querysets, so the scope runs as an SQL subquery |
| `backend/apps/records/views.py` | `ClinicalNoteViewSet` and `AttachmentViewSet` querysets use `record_clinic_scope` (by note clinic, and by the attachment's patient clinic). New `ClinicalNoteFilter` adds `appointment` as a number filter on `appointment_id` |
| `backend/apps/reports/views.py` | `ReportViewSet` queryset uses `record_clinic_scope` |
| `backend/apps/records/serializers.py` | `AttachmentSerializer`: `patient` and `clinical_note` limited to the caller's record scope, `uploaded_by` to the caller's family. `ClinicalNoteSerializer`: `clinic` limited to the record scope; `patient`, `appointment` and `practitioner` to the family |
| `backend/apps/reports/serializers.py` | `ReportSerializer`: `clinic` limited to the record scope, `generated_by` to the family |
| `backend/apps/records/test_r27_tenant_isolation.py` (new) | 20 tests (section below) |

**Resulting rules:**

| Caller | Attachments, reports, legacy notes: read, PUT, PATCH, DELETE, `sign` | Writes may reference |
|---|---|---|
| Owner X | Main clinic X and branch XB; 404 for family Y (main and branch) | Patients, notes, clinics in X's family; users, appointments, practitioners of X's family |
| Staff X, Branch Manager X (user clinic = main X) | Main clinic X only (unchanged; not widened to XB); 404 for family Y | Attachments: patients of their own clinic only (write scope = read scope). Notes: clinic = own clinic; patient, appointment, practitioner within X's family. Reports: clinic = own clinic |
| Owner Y, Staff Y | The mirror image | The mirror image |

**How foreign writes are refused:**
- A foreign patient, note, clinic, appointment, practitioner or user is outside the field's queryset. DRF answers `400` with the same "Invalid pk … object does not exist" message as for an unknown ID, so no existence oracle.
- Validation runs before `perform_create` and `perform_update`, so no row is saved and no file is written. Tested with a storage spy: 0 saves on every rejected request.
- Attachments have no clinic field. Ownership always comes from the patient record. A `clinic` value sent by the client is ignored.

**`?appointment=`:**
- It now narrows the already scoped queryset.
- A foreign or unknown appointment ID returns an empty list (200).
- A non-numeric value returns 400.
- Without the parameter, the full authorized list is returned, as before.

**Behaviour changes to note:**
1. Owners no longer see records of **inactive or deleted branches** of their own family. `get_all_branches()` filters `is_active=True, is_deleted=False`, as in appointments and billing.
2. Staff and Branch Managers can no longer attach files to patients outside their own clinic. They could not read such attachments before either.
3. A user without a clinic gets an empty list instead of rows with a null clinic.
4. The response format is unchanged.

**Test evidence** (scratch settings: `.env` not read, test database `test_pms_scratch_r27`, in-memory storage):

| Command (from `backend/`, one app per command) | Before R-27 (`git archive HEAD` copy) | With R-27 |
|---|---|---|
| `manage.py test apps.records` | Ran 15, OK | Ran 35, OK (15 existing + 20 new) |
| `manage.py test apps.records.test_r27_tenant_isolation` on the HEAD copy (the new tests against the unfixed code) | Ran 20, **FAILED (failures=53 subtests in 16 tests)**; the 4 that pass check unchanged behaviour | — |
| Related apps, each `manage.py test <app>` | Not re-run (unchanged code) | All OK: `apps.common` 35, `apps.appointments` 30, `apps.patients` 146, `apps.accounts` 183, `apps.clinical_templates` 42, `apps.letters` 27, `apps.billing` 27 (`apps.reports`, `apps.clinics`: no tests) |
| `manage.py check`; `makemigrations --check --dry-run` | — | No issues; No changes detected |

**Still open, separate from R-27:**
- Owner self-registration (CF-03): `register-admin` is `AllowAny`. It needs an email-OTP verification token, then creates a main clinic and an `OWNER` user. This is code-inspected only; not changed, and not run against production. Owner review: R-28 in the project status.
- Patient files use public delivery (CF-10); PDF links never expire (CF-11); names in public IDs (CF-12); server reads and deletes (CF-13, CF-14); lifecycle and shared assets (CF-20 to CF-21); inventory and migration: R-26a to R-26e.
- Letter PDF regeneration and `replicate` (CF-22, CF-23).
- Attachment file type and size checks (SEC-14): R-27 does not add them.
- Production row counts for these three tables are still unknown.

## 16. Clean-up and notes found out of date

**Clean-up:**
- `pms_scratch_cloud` was dropped.
- The scratch scripts, keys and result files under the session scratch folder were deleted.
- No file outside `docs/development/` changed.

**Out-of-date notes** (flagged, not edited):
- [FEATURES.md](../FEATURES.md) "Key endpoints" (letters) and [letter-templates.md](../features/letter-templates.md) list `/api/letters/generate/` and `/api/letters/`. The routes are `/api/letters/letters/…` (Scratch-tested: the former return 404).
- [FEATURES.md](../FEATURES.md) (outcome measures) says only notes and attachments are cross-clinic for Owners. Reports are too, and writes and deletes are affected as well (CF-01, CF-02).
