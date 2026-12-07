# Cloudinary file security audit (R-26)

**Status:** Proposed (read-only audit, 2026-12-07). Nothing in this document is implemented. **R-26a record added 2026-12-07 (section 11). R-26 deferred by owner decision the same day:**
- the account is the owner's **personal Free-plan** account with **one API key**;
- the remaining checks and all fixes are on hold;
- every finding stays open.

Superseded (2026-12-07): "R-26a … Pending".
**Code baseline:** `main` at `c07e8d3` (R-27 tenant isolation, committed and pushed by the owner).
**Companion document:** [CLOUDINARY_FILE_SECURITY_INVESTIGATION.md](CLOUDINARY_FILE_SECURITY_INVESTIGATION.md) (2026-12-06) holds the offline SDK proof, the scratch-backend reproduction and the original finding ids (CF-xx). This audit reuses that evidence and does not repeat the runs. It adds a full upload and delivery inventory, new findings, a risk classification and a detailed R-26a to R-26e plan.
**Roadmap entry:** R-26 in [PROJECT_STATUS_AND_ROADMAP.md](../PROJECT_STATUS_AND_ROADMAP.md) (findings SEC-22, SEC-24, SEC-25).

**How this audit was done:**
- Read-only code review of `backend/`, `frontend/` and `android/`.
- No source code, configuration, dependency, migration, environment variable or Git change.
- No connection to Cloudinary, production or any real database. `.env` was not read.
- No new tests were run. Evidence marked Offline-controlled or Scratch-tested comes from the 2026-12-06 investigation runs (investigation sections 5 and 6).
- The document contains no credentials, cloud name, public IDs, signed URLs or patient data. URL shapes use `<cloud>` and `<public_id>` placeholders.

**Evidence labels** (the same as the investigation):

| Label | Meaning |
|---|---|
| Code-inspected | Read in the source; not executed |
| Offline-controlled | Executed with the real SDK, fake credentials, network blocked (2026-12-06) |
| Scratch-tested | Reproduced on a scratch backend with synthetic data and in-memory storage (2026-12-06) |
| Owner-confirmed | Confirmed by the owner from the dashboard or a decision |
| Vendor-documented | Stated in Cloudinary's public documentation (read 2026-12-07, section 11). Describes documented behaviour; it was **not** tested on any account |
| Unverified | Needs the owner's dashboard check or a disposable Cloudinary account (R-26a) |

**Assumption rule.** A file is not treated as private because its URL is long or hard to guess. URLs travel through browser history, shared screens, forwarded links, logs and copies. Only a control that runs **when the file is fetched** counts as access control.

---

## 1. Executive Summary

**Bottom line:** every patient file in Malasakit is stored on Cloudinary as a **public asset**. The app checks who may **list** a record. Since R-27, that check is correctly scoped to the clinic family. But nothing checks who **fetches the file**. Anyone who holds a file URL can open the file, from any device, without signing in, and the URL never expires. Access cannot be revoked once a URL has left the app.

**What is protected today:**
- The API that issues file URLs requires sign-in (JWT) and is scoped by clinic. R-27 (`c07e8d3`) closed the cross-customer read and write gaps for attachments, reports and legacy notes.
- Case document uploads are limited to 5 MB and PDF, DOC or DOCX. Support attachments are limited to 5 MB and JPEG, PNG or WebP.
- The Cloudinary keys live only on the backend, read from environment variables. The frontend and Android app never talk to Cloudinary directly, and there is no unsigned upload preset in the code.

**What is not protected:**
1. **Public delivery** (High). No delivery type is sent on upload, so Cloudinary uses its default public `upload` type (AF-01).
2. **Permanent links** (High). Unsigned URLs never expire. PDF case documents get a signed URL, but the signature is deterministic and permanent. It exists to *bypass* the account's strict PDF delivery setting (AF-02).
3. **No check at fetch time** (High). The browser receives raw Cloudinary URLs in `<a href>`, `<img src>` and `<iframe src>`. Several screens and four APIs do this (AF-03).
4. **Patient names in file identifiers** (High). Letter PDFs are named `Letter_<id>_<Patient_Full_Name>.pdf` (AF-04). Uploaded documents keep the uploader's original file name, which often contains a patient's name (AF-05).
5. **Gaps around the edges** (Medium):
   - The support attachment API returns the raw URL beside its authorized download endpoint (AF-06).
   - Patient photos are public images (AF-07).
   - Legacy attachment uploads have no type or size check (AF-08).
   - No code ever deletes a patient file (AF-09).
   - Edited letters keep a stale PDF, and replicate fails (AF-10).

**What is not known:**
- How the real account serves each file type (strict PDF and ZIP delivery, strict transformations).
- The plan's features (authenticated delivery, token-based access).
- Folder mode.
- How many files exist in each folder.

All of these are **Unverified**. They are R-26a owner checks (section 11.2, Pending). Cloudinary's documentation already settles some general questions (section 11.1, Vendor-documented): `upload`-type assets are public by default; images are not covered by the Free-plan PDF/ZIP block. This audit does not claim that any real file is reachable. It shows that the code gives no protection beyond the secrecy of the URL.

**Findings by risk** (section 7):

| Critical | High | Medium | Low | Design constraints | Informational |
|---|---|---|---|---|---|
| 0 confirmed (AF-01 to AF-03 become Critical if R-26a confirms unsigned clinical files are served) | 4 | 6 | 5 | 5 | 6 |

**Recommendation in one line:**
- Store patient files as Cloudinary **authenticated** assets with **random (UUID) public IDs**.
- Issue only **short-lived links** (`private_download_url` with `expires_at`, or token-based access if the plan has it). Issue them only for rows that the clinic-scoped queryset returns.
- Use the **backend proxy** as the fallback.
- Migrate existing files with a verified, resumable manifest (section 11).

---

## 2. Existing Cloudinary Architecture

### 2.1 Packages and configuration

| Item | Where | What it does | Evidence |
|---|---|---|---|
| `cloudinary` SDK 1.44.1, `django-cloudinary-storage` 0.3.0 | `backend/requirements.txt` | SDK and Django storage backend. `django-storages` and `boto3` are also listed but not used for media | Code-inspected |
| `INSTALLED_APPS` | `backend/config/settings.py:63-64` | `cloudinary`, `cloudinary_storage` | Code-inspected |
| SDK credentials | `backend/config/settings.py:198-202` (`cloudinary.config(...)`) | Cloud name, API key and API secret from environment variables | Code-inspected (values not read) |
| `CLOUDINARY_STORAGE` | `backend/config/settings.py:204-208` | The same three values for `django-cloudinary-storage` | Code-inspected |
| `CLOUDINARY_URL` | `backend/config/settings.py:411` | Also read from the environment | Code-inspected |
| `STORAGES` | `backend/config/settings.py:415-430` | `DEBUG` on: `FileSystemStorage` under `MEDIA_ROOT`. `DEBUG` off (production): `config.storage.AutoMediaCloudinaryStorage` for **every** `FileField` and `ImageField`. Static files: WhiteNoise. A Cloudinary static storage is commented out (`:434-436`) | Code-inspected |

There is **one storage for all media**. Patient files, clinic logos, service images and staff avatars all go through the same class and are delivered the same way.

### 2.2 Storage class behaviour

`AutoMediaCloudinaryStorage` (`backend/config/storage.py:4-23`) subclasses `cloudinary_storage.storage.MediaCloudinaryStorage`. It overrides only `_get_resource_type(name)`: `raw` for `.pdf .doc .docx .xls .xlsx .csv .txt .zip`, `video` for common video formats, and `image` for everything else.

| Operation | Implementation (inherited unless noted) | Effect | Evidence |
|---|---|---|---|
| Upload (`_save` → `_upload`) | Options `{'use_filename': True, 'resource_type': <by extension>, 'tags': 'media', 'folder': 'media/<upload_to>'}`. **No `type`** and no `access_mode` | Cloudinary default type `upload`: public delivery | Offline-controlled (CF-10) |
| Public ID | `media/<upload_to>/<original file name>` plus random characters that Cloudinary appends for uniqueness (`unique_filename` defaults to true, Vendor-documented; not observed on the real account) | The original file name, or the generated letter name, becomes part of the URL. The suffix makes guessing harder but is **not** a control | Offline-controlled; suffix Vendor-documented (CF-12) |
| Stored database value | The public ID (for `raw`, with its extension) | Rows hold Cloudinary names, not URLs | Scratch-tested |
| `url(name)` / `_get_url` | `CloudinaryResource(name, resource_type=…).url` | `https://res.cloudinary.com/<cloud>/<resource_type>/upload/v1/<public_id>`: no signature, no expiry | Offline-controlled (CF-10) |
| `_open`, `exists`, `size` | HTTP `GET`/`HEAD` with `requests` on that **public** URL | Server-side reads only work while assets are public | Offline-controlled (CF-13) |
| `delete(name)` | `uploader.destroy(name, invalidate=True, resource_type=…)`, **no `type`** | Would not find an `authenticated` asset | Offline-controlled (CF-14) |
| Metadata | Tag `media` only. No `context` and no structured metadata | No patient data in tags. The original file name may also be kept by Cloudinary as an asset attribute (Unverified, AF-14) | Code-inspected |

### 2.3 Clients

- **Frontend** (`frontend/src`): no Cloudinary SDK, no upload widget, no upload preset, no direct upload. Every upload goes to the Django API as multipart. It **displays** raw Cloudinary URLs that the API returns (section 4).
- **Android** (`android/`): no Cloudinary references (Code-inspected, pattern search).
- **Emails**: clinic logo URLs are built as absolute HTTPS URLs for letter PDFs and emails (`backend/apps/letters/services.py:292-322`, `backend/apps/appointments/email_service.py:20`, `backend/apps/common/email_utils.py:20`). These must stay publicly reachable (I-04).

### 2.4 Request flow today

```
Upload:   browser ──multipart──▶ Django view/serializer (JWT, clinic scope) ──SDK upload (type=upload)──▶ Cloudinary
Listing:  browser ──JWT──▶ Django API (clinic-scoped queryset) ──JSON with raw Cloudinary URL──▶ browser
Fetch:    browser ──plain GET, no credentials──▶ res.cloudinary.com ──file──▶ browser   (no app check here)
Server:   Django (letter email, support download) ──requests.get(public URL)──▶ Cloudinary
```

---

## 3. Complete File Upload Inventory

### 3.1 Files stored on Cloudinary

| # | Field | Model (file:line) | Folder (`media/…`) | Writer (file:function) | Upload checks | Patient data | Evidence |
|---|---|---|---|---|---|---|---|
| U1 | `CaseDocument.file` | `backend/apps/records/models.py:257` | `case_documents/` | `CaseDocumentSerializer.validate` / `create` (`backend/apps/records/serializers.py:112-161`) through `CaseDocumentViewSet` (`backend/apps/records/views.py:141`); also `LetterViewSet.generate` (U3) | 5 MB; client `content_type` **and** extension in PDF, DOC, DOCX | **Yes**: clinical documents, referrals, results | Code-inspected; Scratch-tested |
| U2 | `Attachment.file` | `backend/apps/records/models.py:168` | `attachments/` | `AttachmentViewSet.perform_create` (`backend/apps/records/views.py:132`), `AttachmentSerializer` (`backend/apps/records/serializers.py:74-93`) | **None** (no type or size check). Patient and note scope enforced since R-27 | **Yes** | Code-inspected; Scratch-tested (SEC-24) |
| U3 | `Letter.rendered_pdf` | `backend/apps/letters/models.py:224` | `letters/pdfs/` | `LetterViewSet.generate` (`backend/apps/letters/views.py:180`). Name built at `:285`, saved at `:286`, the same asset linked to a new `CaseDocument` at `:289-301` | Server-generated PDF | **Yes**: clinical letter, **patient full name in the file name** | Scratch-tested (CF-12, CF-21) |
| U4 | `Patient.avatar` | `backend/apps/patients/models.py:60` | `patient_avatars/` | `PatientSerializer` (`fields='__all__'`, `backend/apps/patients/serializers.py:25`). No frontend upload path found | `ImageField` (Pillow decode) only; no size limit | **Yes**: patient photo | Code-inspected |
| U5 | `Report.file` | `backend/apps/reports/models.py:61` | `reports/` | **No writer found** (`ReportSerializer` exposes it) | None | Potentially (reports) | Code-inspected |
| U6 | `UserFeedbackAttachment.file` | `backend/apps/support/models.py:136` | `support/attachments/` | `UserFeedbackViewSet.upload_attachment` (`backend/apps/support/views.py:58-104`) | 5 MB; MIME guessed from the **file name** (`mimetypes.guess_type`), with the client `content_type` as fallback; JPEG, PNG, WebP | **Possibly**: screenshots of patient screens | Code-inspected |
| U7 | `User.avatar` | `backend/apps/accounts/models.py:456` | `avatars/` | `UserViewSet.me` (`backend/apps/accounts/views.py:2315-2365`); the old file is deleted on replace (`:2322`, `:2359`) | `ImageField` | Staff photo; **patient-portal users' own photo** (exposed as `avatar_url`, `backend/apps/patients/serializers.py:209-213`) | Code-inspected |
| U8 | `Clinic.logo` | `backend/apps/clinics/models.py:54` | `clinic_logos/` | Clinic settings serializer (not traced) | `ImageField` | No | Code-inspected |
| U9 | Service image | `backend/apps/clinics/services/models.py:38` | `service_images/` | Service serializer (not traced) | `ImageField` | No | Code-inspected |
| U10 | Portal service image | `backend/apps/patients/models.py:277` | `portal_service_images/` | Portal settings serializer (not traced) | `ImageField` | No | Code-inspected |

### 3.2 File inputs that are **not** stored

| Input | Where | What happens | Patient data in name |
|---|---|---|---|
| Patient CSV/XLSX import | `backend/apps/patients/views.py:572` | Parsed in memory | n/a |
| Email attachments (patient, letter, clinical note, invoice) | `backend/apps/patients/views.py:1020`, `backend/apps/letters/views.py:443`, `backend/apps/clinical_templates/views.py:410`, `backend/apps/billing/views.py:932` | Attached to the outgoing email in memory | Varies |
| Outcome report email | `backend/apps/outcomes/views.py:253-274` | PDF checked (size, PDF signature), attached as `<measure>-<patient-full-name>.pdf` (`:274`) | **Yes** (AF-12) |
| Clinical notes v2 PDFs | `backend/apps/clinical_templates` | Generated on demand for print or email; no file stored | n/a |
| Consent signatures | consent models | Base64 in the database, not Cloudinary | n/a |

### 3.3 Patient-data folders (scope of R-26)

`case_documents/`, `attachments/`, `letters/pdfs/`, `patient_avatars/` and `reports/` are always in scope. `support/attachments/` is in scope if the owner agrees (screenshots). `avatars/` is in scope for patient-portal users, which cannot be split by folder because staff and portal users share one field (owner decision, section 9).

---

## 4. File Retrieval and Delivery Mechanisms

### 4.1 Every path by which a file leaves Cloudinary

| # | Path | Backend source | What the client receives | App check at fetch time? | Frontend consumer |
|---|---|---|---|---|---|
| D1 | Case documents API (`/api/case-documents/`) | `CaseDocumentSerializer.to_representation` (`backend/apps/records/serializers.py:163-188`) | PDF: `cloudinary_url(..., sign_url=True)`, a **permanent** signed CDN URL. DOC, DOCX and old image-type files: the unsigned URL | **No** | `PatientDocumentsPage.tsx:202` (`href={doc.file}` for case documents), `WorkspaceDocumentsFeed.tsx:95`, `DocumentPreviewModal.tsx:44-50, 148-149, 221-246` (`<img>` or `<iframe>` of `doc.file`, `http` forced to `https`) |
| D2 | Attachments API (`/api/attachments/`) | `AttachmentSerializer` (`fields='__all__'`) | Unsigned URL | **No** | **None found** in the frontend (pattern search) |
| D3 | Letters API (`/api/letters/letters/`) | `LetterSerializer` field `rendered_pdf` (`backend/apps/letters/serializers.py:60`, read-only `:69`) | **Unsigned** raw PDF URL. The PDF signing in D1 does not apply here | **No** | Typed in `letters.api.ts:18`; the same asset is shown through D1 |
| D4 | Reports API | `ReportSerializer` | Unsigned URL | **No** | No writer, so no file in practice (I-02) |
| D5 | Patient photo | `PatientSerializer` (`avatar`) | Unsigned image URL | **No** | `PatientList.tsx:104`, `PatientProfileLayout.tsx:54`, `PatientDetailsModal.tsx:63`, `PatientCommunicationHistoryPage.tsx:530`, `components/PatientAvatar.tsx` |
| D6 | Portal user photo | `get_avatar_url` (`backend/apps/patients/serializers.py:209-213`), `request.build_absolute_uri(avatar.url)` | Unsigned image URL | **No** | Patient portal |
| D7 | Support attachments: authorized path | `UserFeedbackViewSet.download_attachment` (`backend/apps/support/views.py:106-117`): `get_object()` (own feedback only, `IsOwnerOrAdmin`), then `FileResponse(attachment.file)` | File bytes streamed by Django | **Yes** (session-bound) | `support.api.ts:36-38` |
| D8 | Support attachments: raw path | `UserFeedbackAttachmentSerializer.fields` includes `file` (`backend/apps/support/serializers.py:6-10`). Returned by `upload_attachment` (`views.py:102-103`) and in feedback detail | Unsigned image URL | **No**, so it **bypasses D7** | Not used by the UI, but present in every API response (AF-06) |
| D9 | Letter email | `LetterViewSet.send_email` (`backend/apps/letters/views.py:417-449`): `letter.rendered_pdf.read()` → storage `_open` → `requests.get(public URL)` | Bytes attached to the email | n/a (server) | `SendLetterEmailModal.tsx:181` relies on this fallback |
| D10 | Communication attachments | `CommunicationAttachment.file_url` (`backend/apps/notifications/models.py:373`), serializer `:168`, `CommunicationLogViewSet.attachments` (`backend/apps/notifications/views.py:409-416`) | Whatever URL text is stored | **No** | `CommunicationDetailModal.tsx:364-366` (`<a href={att.file_url}>`). **No writer found** (I-01) |
| D11 | Patient activity feed | `backend/apps/patients/views.py:391-403` | `file_name` only, no URL | n/a | Activity timeline |
| D12 | Emails and letter PDFs | `letters/services.py:292-322`, `email_service.py:20`, `email_utils.py:20` | Public clinic logo URL | n/a | Email clients |
| D13 | Frontend `signed_document_url` | **No backend source** | `undefined` | n/a | `PatientDocumentsPage.tsx:202` for non-case rows: a dead link (DC-05) |

All frontend paths above are under `frontend/src/features/`.

### 4.2 Is authorization enforced before delivery?

- **Before the URL is issued: yes.**
  - API defaults are `JWTAuthentication` and `IsAuthenticated` (`backend/config/settings.py:345-350`).
  - Querysets are clinic-scoped: `CaseDocumentViewSet` and `LetterViewSet` by the user's clinic; `AttachmentViewSet` (`records/views.py:127-130`), `ReportViewSet` (`reports/views.py:105-108`) and the legacy `ClinicalNoteViewSet` (`records/views.py:43-46`) by `record_clinic_scope` since R-27.
  - Soft-deleted case documents are excluded.
- **When the file is fetched: no**, except D7. The browser fetches straight from `res.cloudinary.com` without credentials. Cloudinary cannot know whether the requester is signed in, still employed, or in the right clinic.
- **Revocation: impossible.** Removing a user, soft-deleting a document or ending a clinic's subscription does not invalidate any URL already handed out.

### 4.3 Signed URL and authenticated delivery support

| Capability | SDK support (1.44.1) | Used by the app | Account support |
|---|---|---|---|
| `type='authenticated'` upload | Yes | No | Documented: originals and derived versions need a signature or token (Vendor-documented). Plan availability Unverified |
| `sign_url=True` (CDN signature) | Yes; deterministic, **no expiry** | Yes, PDF case documents only (D1) | Works (the code comment says it bypasses strict PDF delivery; the bypass itself is Unverified) |
| `private_download_url(..., expires_at=…)` | Yes; API host, signed per call, carries the public API key (not the secret) | No | Documented: default expiry one hour; served from the API host and not cached on the CDN; `attachment=false` (the default) displays rather than downloads (Vendor-documented). Expiry enforcement, inline PDF preview and rate limits Unverified |
| Token-based access (`auth_token`, `__cld_token__`) | Yes | No | Documented: Advanced plan or higher, and Cloudinary enables it per product environment through support (Vendor-documented). **Do not assume it** |
| `uploader.rename(..., to_type='authenticated', invalidate=True)` | Yes | No | Documented: `to_type` and `invalidate` supported; the old URL stops working, CDN copies may linger (Vendor-documented). Not tested |
| Backend proxy (`FileResponse`) | n/a | Yes, support only (D7), and it reads the public URL | n/a |

Source: investigation section 5 (Offline-controlled) and section 8.

---

## 5. Current Security Controls

| Control | Where | Effective against | Not effective against | Evidence |
|---|---|---|---|---|
| JWT sign-in on the API | `settings.py:345-350` | Anonymous API use | Anyone holding a file URL | Code-inspected |
| Clinic-family scoping (R-27) | `backend/apps/common/clinic_scope.py`; `records/views.py:43-46, 127-130`; `reports/views.py:105-108`; related-field limits in `records/serializers.py:28-40, 83-93` and `reports/serializers.py:22-30` | Cross-customer listing, retrieval and writes through the API | Direct URL fetches | Scratch-tested (20 tests, `apps/records/test_r27_tenant_isolation.py`) |
| Clinic scoping for case documents and letters | `CaseDocumentViewSet.get_queryset` (`records/views.py:156`), `LetterViewSet` | The same | The same | Scratch-tested (investigation 2a) |
| Upload validation | `CaseDocumentSerializer.validate` (5 MB, type); support `upload_attachment` (5 MB, image types); outcome email (PDF signature) | Oversized or unexpected files on those paths | `Attachment` uploads (none); spoofed `content_type`; content sniffing | Code-inspected |
| Keys on the server only | `settings.py:198-208` from the environment; no frontend SDK or preset | Key theft from the client; unsigned client uploads | n/a | Code-inspected |
| HTTPS delivery | SDK `secure=True`; preview modal forces `https` | Network sniffing | Leaks of the URL itself | Code-inspected |
| Cache invalidation on delete | `destroy(..., invalidate=True)` | Stale CDN copies after a delete | Only staff avatars are ever deleted (AF-09) | Offline-controlled |
| Account security settings (strict PDF/ZIP delivery, strict transformations) | Cloudinary dashboard | Unsigned PDF delivery, if enabled | Defeated for case-document PDFs by the permanent signature (AF-02) | **Unverified** (the code comment at `records/serializers.py:167-168` implies strict PDF delivery was on) |
| URL obscurity (random suffix) | Cloudinary `unique_filename` default | Casual guessing | Everything else; **not counted as a control** | Unverified |

---

## 6. Identified Vulnerabilities

Ids: **AF-xx** findings, **DC-xx** design constraints, **I-xx** informational. Each finding cross-references the investigation (CF) and the roadmap (SEC) where one exists.

### AF-01 Patient files use Cloudinary's public delivery type — High

- **Source:** `backend/config/storage.py:4-23` `AutoMediaCloudinaryStorage` (inherits `MediaCloudinaryStorage._upload` / upload options; no `type`); `backend/config/settings.py:415-430` `STORAGES['default']`.
- **Evidence:** Offline-controlled (upload options, URL shape). Real-account serving Unverified. CF-10, SEC-22.
- **Issue:** Fields U1 to U7 upload with no `type`, so they are public `upload` assets. Their URL is `https://res.cloudinary.com/<cloud>/<resource_type>/upload/v1/<public_id>`.
- **Impact:** Anyone with the URL can download clinical documents, letters and patient photos, without signing in, from anywhere.
- **Escalation:** Critical if R-26a confirms the account serves unsigned PDFs and DOCX (strict PDF delivery off, or bypassed as in AF-02).

### AF-02 Links never expire; PDF signatures are permanent and bypass strict PDF delivery — High

- **Source:** `backend/apps/records/serializers.py:163-188` `CaseDocumentSerializer.to_representation` (`cloudinary_url(public_id, resource_type=res_type, sign_url=True, secure=True)` at `:184`); `_get_url` (inherited) for every other field.
- **Evidence:** Offline-controlled (identical signature on every call, no expiry parameter). CF-11.
- **Issue:**
  - Every URL is valid indefinitely.
  - For PDFs, the code comment says the signature exists to bypass "Strict delivery of PDF and ZIP files". So the one account-level control that blocks public PDFs is deliberately defeated by a link that never expires and cannot be revoked short of renaming the asset.

### AF-03 No authorization when a file is fetched — High

- **Source:** D1, D2, D3, D5, D6, D8 in section 4.1. Frontend: `features/patients/PatientDocumentsPage.tsx:202`, `features/clinical-documentation/components/WorkspaceDocumentsFeed.tsx:95`, `features/clinical-documentation/components/DocumentPreviewModal.tsx:49-50, 221`, avatar components.
- **Evidence:** Code-inspected. CF-15.
- **Issue:** The API hands raw Cloudinary URLs to the browser. They land in browser history, the HTTP cache, screenshots, copied links, forwarded chats and possibly referrer headers. Iframes are opened from `<iframe src>`.
- **Impact:** A user who loses access keeps every URL they once saw: a departed employee, a removed branch, or a clinic whose subscription ended. So does anyone they share it with.

### AF-04 Patient full names in letter PDF public IDs and file names — High (privacy)

- **Source:** `backend/apps/letters/views.py:285` in `LetterViewSet.generate`: `file_name = f"Letter_{letter.id}_{patient.get_full_name().replace(' ', '_')}.pdf"`. Saved at `:286`; also stored in `CaseDocument.file_name` at `:299`.
- **Evidence:** Scratch-tested (stored name), Offline-controlled (upload request); public ID on the real account Unverified. CF-12, SEC-25.
- **Impact:**
  - The patient's name is in the URL. It is visible in history, logs, proxies and the Cloudinary Media Library.
  - Sequential letter ids plus names make URLs partly guessable if the random suffix is absent (Unverified).
  - Under the Philippine Data Privacy Act, a name tied to a clinical letter is personal information linked to health data (sensitive personal information).

### AF-05 Uploaded file names are kept in public IDs — Medium

- **Source:** `use_filename: True` in the inherited `MediaCloudinaryStorage` upload options. `CaseDocumentSerializer.create` sets `file_name = file_obj.name` (`backend/apps/records/serializers.py:148-161`).
- **Evidence:** Code-inspected (upload option Offline-controlled).
- **Issue:** Staff typically name files after the patient or test ("DelaCruz_MRI_Lumbar.pdf"). That name becomes the public ID and URL.

### AF-06 Support attachment API returns the raw URL beside the authorized download — Medium

- **Source:**
  - `backend/apps/support/serializers.py:6-10` `UserFeedbackAttachmentSerializer` (`fields` includes `file`);
  - `backend/apps/support/views.py:102-103` (`upload_attachment` response);
  - nested attachments in `UserFeedbackSerializer`.
  The authorized path is `download_attachment` (`views.py:106-117`).
- **Evidence:** Code-inspected. **New in this audit.**
- **Issue:**
  - The backend proxy (D7) is the right pattern, but every response also carries the public URL (D8), which bypasses it.
  - The proxy itself reads the public URL through `_open`, so it cannot survive a switch to authenticated delivery unchanged (DC-01).
- **Impact:** Screenshots attached to feedback may show patient screens.

### AF-07 Patient photos are public images — Medium

- **Source:** `Patient.avatar` (`backend/apps/patients/models.py:60`) through `PatientSerializer` (`serializers.py:25`); portal user photo `get_avatar_url` (`serializers.py:209-213`). Displayed by raw `<img src>` (D5, D6).
- **Evidence:** Code-inspected. **New in this audit.**
- **Impact:** A face plus the clinic context identifies a patient. These URLs are also likely to be cached by browsers.

### AF-08 Legacy attachment uploads have no type or size check — Medium

- **Source:** `backend/apps/records/serializers.py:74-93` `AttachmentSerializer` (no `validate` for `file`); `backend/apps/records/views.py:132` `AttachmentViewSet.perform_create`.
- **Evidence:** Code-inspected; Scratch-tested (SEC-24). R-27 fixed the patient and note scope only.
- **Issue:** Any signed-in user can upload any file of any size to public storage. An `.svg` goes to the `image` resource type. HTML and other types become `image` uploads that Cloudinary may reject, or `raw` if the extension is listed (Unverified).
- **Mitigation:** The frontend does not call this endpoint (D2), so exposure is API-only.

### AF-09 No code deletes a patient file; orphans stay public forever — Medium

- **Source:**
  - `CaseDocumentViewSet` has no `perform_destroy` (`backend/apps/records/views.py:141-`);
  - `SoftDeleteModel.soft_delete` (`backend/apps/common/models.py:26-31`) only flags the row;
  - case delete cascades (`backend/apps/patients/views.py:2293-2325`) remove rows only;
  - only `User.avatar` is deleted (`backend/apps/accounts/views.py:2322, 2359`).
- **Evidence:** Scratch-tested: 0 storage deletes for document, letter, attachment and patient deletes, soft delete and avatar replacement. CF-20, SEC-25.
- **Impact:** Files deleted in the app remain public at their old URLs.

### AF-10 Edited letters keep a stale PDF; replicate fails — Medium (integrity)

- **Source:** `LetterViewSet.perform_update` calls `LetterGeneratorService(letter).generate_pdf()`, which raises "takes no arguments" and is logged. `LetterViewSet.replicate` sets `signature_data = None` on a `NOT NULL` column (`backend/apps/letters/views.py:493`). Duplicate clears `rendered_pdf` (`:501-503`).
- **Evidence:** Scratch-tested. CF-22, CF-23.
- **Impact:** The PDF that is delivered and emailed (D9) can differ from the letter in the database. This must be fixed before the new storage, which relies on regeneration creating a new asset.

### AF-11 File types trusted from the client — Low

- **Source:** `CaseDocumentSerializer.validate` checks `file_obj.content_type` and the extension (`records/serializers.py:112-146`). Support checks `mimetypes.guess_type(name)` (`support/views.py:80-90`). `_get_resource_type` picks the Cloudinary type by extension (`config/storage.py:13-23`).
- **Evidence:** Code-inspected.
- **Issue:** No magic-byte check, so a renamed file passes. Files are served from Cloudinary's domain, not the app's, which limits script risk to that origin.

### AF-12 Outcome report email attachment named after the patient — Low

- **Source:** `backend/apps/outcomes/views.py:274` (`message.attach(f'{slug}-{patient.get_full_name()...}.pdf', ...)`).
- **Evidence:** Code-inspected. Not stored on Cloudinary; email only, to the patient.
- **Issue:** The name appears in mail server logs and in forwarded copies. Consistent naming rules should apply (neutral names).

### AF-13 Staff avatar file names logged — Low

- **Source:** `backend/apps/accounts/views.py:2348, 2357` (`logger.info` with the avatar file name).
- **Evidence:** Code-inspected (CF-16).
- **Issue:** Staff photos only. Patient files are not logged.

### AF-14 Original file names may persist in Cloudinary after a rename — Low (migration risk)

- **Source:** `use_filename=True` uploads (AF-04, AF-05). Cloudinary records an `original_filename` attribute for uploads.
- **Evidence:** The docs do not say whether `original_filename` survives a rename. The documented rename example response still shows the **old `display_name`** after the public ID changed (Vendor-documented, example only). Retention on this account is Unverified; the test account was skipped (section 11).
- **Issue:** Renaming to a UUID public ID removes the name from URLs, but the name may stay in the account as `display_name` (shown in the Media Library) and possibly as `original_filename`.
- **Plan assumption until verified:** treat the name as retained. R-26e must reset `display_name` explicitly and verify the asset's details after the rename. If `original_filename` cannot be cleared, re-upload under a new ID and then destroy the old asset.

### AF-15 Patient merge keeps the duplicate's file names — Low

- **Source:** `backend/apps/patients/services/merge_service.py:95-96` (`_transfer(Attachment, …)`, `_transfer(CaseDocument, …)`).
- **Evidence:** Code-inspected.
- **Issue:** Rows move to the primary patient. Public IDs still carry the duplicate's name if it was in the file name (AF-04, AF-05). This is resolved by the R-26e rename.

### Design constraints (not vulnerabilities; they shape the fix)

| Id | Constraint | Source | Evidence |
|---|---|---|---|
| DC-01 | Server reads (`_open`, `exists`, `size`) fetch the public URL. The letter email (D9) and the support proxy (D7) break once assets are authenticated unless the storage reads through the API | `MediaCloudinaryStorage._open/exists/size` (inherited) | Offline-controlled (CF-13) |
| DC-02 | `delete` omits `type`, so it cannot delete authenticated assets | `MediaCloudinaryStorage.delete` (inherited) | Offline-controlled (CF-14) |
| DC-03 | One letter PDF is referenced by `Letter.rendered_pdf` **and** `CaseDocument.file` | `letters/views.py:286-301` | Scratch-tested (CF-21) |
| DC-04 | The PDF signing branch guesses `resource_type` from the public ID suffix (`raw` if it ends in `.pdf`, else `image`) to support older image-type PDFs | `records/serializers.py:176-182` | Code-inspected |
| DC-05 | The frontend opens files through stored `href` and `src` values and expects a `file` field. `signed_document_url` has no backend source. API auth is a Bearer header (`frontend/src/lib/axios.ts:58`), so `<a>`, `<img>` and `<iframe>` cannot call an authorized API endpoint directly | Section 4.1 | Code-inspected |

### Informational

| Id | Note | Source |
|---|---|---|
| I-01 | `CommunicationAttachment.file_url` is shown as a link but has no writer. Any future writer must store an API path, never a Cloudinary URL | `notifications/models.py:373`; `CommunicationDetailModal.tsx:364-366` |
| I-02 | `Report.file` has no writer; the folder is expected to be empty (confirm in R-26d) | `reports/models.py:61` |
| I-03 | The legacy `/api/attachments/` API is not called by the frontend | Pattern search of `frontend/src` |
| I-04 | Clinic logos, service images and portal service images are meant to be public, and emails and letter PDFs embed their URLs. Keep them on public storage | U8 to U10; `letters/services.py:292-322` |
| I-05 | `billing/authentication.py:5` `QueryParamJWTAuthentication` accepts a JWT in the URL query. **Do not reuse it for file delivery**: tokens in URLs leak like file URLs (AF-03) | `backend/apps/billing/authentication.py` |
| I-06 | The investigation's R-27 section (§15) and the roadmap's R-27 card were written before the commit and said "not committed". Corrected 2026-12-07 with this audit: committed as `c07e8d3` and pushed (Owner-reported); deployment not yet confirmed | Investigation §15; roadmap R-27 |

---

## 7. Risk Classification

**Scale used here:**
- **Critical:** patient data readable or changeable by unauthorized parties, confirmed in this deployment.
- **High:** patient data reachable without authentication by anyone who obtains a URL, or access that cannot be revoked.
- **Medium:** a narrower exposure, a missing control, or an integrity problem.
- **Low:** minor exposure or a hardening gap.

| Risk | Id | Finding | Evidence | Roadmap |
|---|---|---|---|---|
| **Critical** | none confirmed | AF-01 to AF-03 become Critical if R-26a shows the real account serves unsigned clinical files. Cross-customer API access (formerly Critical, SEC-23) was fixed by R-27 in `c07e8d3`; its post-deployment check is pending | — | R-26a |
| **High** | AF-01 | Public delivery type for all patient files | Offline-controlled | SEC-22 |
| **High** | AF-02 | Non-expiring links; permanent PDF signature bypassing strict delivery | Offline-controlled | SEC-22 |
| **High** | AF-03 | No authorization at fetch time; raw URLs in the browser | Code-inspected | SEC-22 |
| **High** | AF-04 | Patient full names in letter public IDs and file names | Scratch-tested | SEC-25 |
| **Medium** | AF-05 | Uploaded file names kept in public IDs | Code-inspected | SEC-25 (extend) |
| **Medium** | AF-06 | Support attachment raw URL bypasses the authorized download | Code-inspected | new (SEC-22 scope) |
| **Medium** | AF-07 | Patient photos public | Code-inspected | SEC-22 |
| **Medium** | AF-08 | Attachment uploads: no type or size check | Scratch-tested | SEC-24 |
| **Medium** | AF-09 | No patient file deletion; orphans stay public | Scratch-tested | SEC-25 |
| **Medium** | AF-10 | Stale letter PDFs after edit; replicate 500 | Scratch-tested | SEC-25 |
| **Low** | AF-11 | Client-supplied file types trusted | Code-inspected | SEC-14 |
| **Low** | AF-12 | Outcome email attachment named after the patient | Code-inspected | — |
| **Low** | AF-13 | Staff avatar file names logged | Code-inspected | — |
| **Low** | AF-14 | Original file name may persist after rename | Unverified | R-26a, R-26e |
| **Low** | AF-15 | Merge keeps the duplicate's file names | Code-inspected | R-26e |

---

## 8. Recommended Remediation

### 8.1 Target design

1. **Two storages, not one.**
   - A new **patient-file storage** for U1 to U6. U7 too, if the owner agrees: portal users and staff share `User.avatar`, so it is all or nothing.
   - Clinic logos and service images (U8 to U10) stay on the current public storage (I-04).
2. **Authenticated assets.** The patient storage uploads with `type='authenticated'`, so unsigned and `upload`-type URLs fail at Cloudinary. Authenticated is preferred over `private`: with `private`, derived versions (transformations) can still be public unless strict transformations are on.
3. **Neutral public IDs.**
   - Format: `use_filename=False`, public ID `media/<distinct prefix>/<folder>/<uuid4>`, with the extension kept for `raw`.
   - A **distinct prefix** for the new storage (for example `media/p/…`, final name to be decided) lets the storage tell new authenticated assets from legacy public ones without an API lookup. This matters during the migration window.
   - Original file names stay **only in the database** (`file_name`), visible only through the scoped API. Letter file names become `Letter_<id>.pdf`.
4. **Authorization, then a short-lived link.**
   - Serializers stop returning `FileField.url`.
   - For rows in the clinic-scoped queryset (R-27), they return `file_link` and `file_link_expires_at`: a fresh short-lived link.
     - Option A: `private_download_url(..., type='authenticated', expires_at=now + ~5-10 min)`, computed locally with no API call.
     - Option B: a token-based CDN URL, if R-26a confirms the plan has it.
   - A refresh endpoint per resource (for example `GET /api/case-documents/<id>/file-link/`) returns a new link as JSON. The frontend calls it through axios (Bearer header, DC-05) when a link has expired.
   - **No token goes in a URL** (I-05). Soft-deleted rows get no link.
5. **Backend proxy where appropriate.**
   - Keep the support proxy (D7), but read through the API with the asset type, and drop the raw `file` field (AF-06).
   - A proxy is also the fallback for every file type if R-26a shows `private_download_url` cannot preview PDFs inline acceptably and token access is unavailable. Its cost is that all bytes pass through Render.
6. **Server reads and deletes use the asset type.** The patient storage's `_open`, `exists` and `size` use the Admin or download API with `type='authenticated'`. `delete` passes `type`. This fixes DC-01 and DC-02. The letter email (D9) keeps working.
7. **Remove the permanent PDF signature** (`records/serializers.py:169-188`, DC-04). Keep the account's strict PDF delivery setting **on**.
8. **Response headers** on file-link and proxy responses: `Cache-Control: no-store, private` and `Referrer-Policy: no-referrer`. Proxied downloads use `Content-Disposition` with the neutral name.

### 8.2 Finding-to-remediation map

| Finding | Remediation | Phase |
|---|---|---|
| AF-01 | Patient storage with `type='authenticated'`; migrate old assets | R-26b, R-26e |
| AF-02 | Short-lived links only; remove the `sign_url` branch; strict PDF delivery stays on | R-26b |
| AF-03 | Links issued per response after scoped authorization; refresh endpoint; frontend never stores links | R-26b |
| AF-04, AF-05, AF-15 | UUID public IDs for new uploads; `Letter_<id>.pdf` display names; rename existing assets | R-26b, R-26e |
| AF-06 | Drop `file` from the support serializer; proxy reads through the API | R-26b |
| AF-07 | Patient photos on the patient storage with short-lived links (photos refresh with list responses) | R-26b |
| AF-08 | Attachment upload checks matching case documents (size, type list), plus content sniffing (AF-11) | R-26b |
| AF-09 | Reference-counted deletion in `transaction.on_commit`; orphan process | R-26c |
| AF-10 | Fix `generate_pdf` call and `replicate`; regeneration creates a new asset and retires the old one | R-26b (fix), R-26c (cleanup) |
| AF-11 | Magic-byte check for PDF, DOC/DOCX (ZIP container) and images | R-26b |
| AF-12 | Neutral attachment name (`<measure>-report.pdf`) | R-26b (small) |
| AF-13 | Log ids, not file names | R-26b (small) |
| AF-14 | Test in R-26a; if the attribute persists, migrate by re-upload instead of rename | R-26a, R-26e |

---

## 9. Proposed R-26a to R-26e Implementation Plan

**Order:** R-26a first. It can start now and changes no code. R-26b follows R-26a and R-27. R-26c goes with or right after R-26b. R-26d can run any time after R-26a (read-only). R-26e comes last and needs R-26b, R-26c and R-26d.

Each phase is a separate, owner-approved change with its own CHANGELOG entry and tests. Claude does not stage, commit, push or deploy.

### R-26a — Owner checks and disposable-account test (no app code)

**Owner dashboard checks** (read-only, Owner-confirmed):
1. The Cloudinary plan, and whether **authenticated delivery** and **token-based access** are available or enabled.
2. Folder mode: fixed or dynamic.
3. Security settings: strict PDF/ZIP delivery, strict transformations, restricted media types. Report as on or off; no screenshots of assets.
4. Upload presets: confirm that no unsigned preset exists.
5. Asset counts per folder from the Media Library. **Counts only.**

**Disposable account test.** **Skipped by owner decision (2026-12-07).** These questions are answered from vendor documentation where possible (section 11.1). The rest remain Unverified (section 11.3). The original plan follows (separate free account, synthetic files only, no production keys):
1. Upload a synthetic PDF, DOCX and PNG as `authenticated`. Confirm the unsigned URL fails.
2. Confirm that `sign_url` URLs work and never expire. This is a negative control.
3. `private_download_url`:
   - expiry is enforced (works before `expires_at`, fails after);
   - `attachment=False` previews inline in Chrome, Safari, the Android WebView and the iframe in `DocumentPreviewModal`;
   - rate limits apply.
4. Token-based access, if available: CDN delivery, expiry and caching.
5. `rename(..., to_type='authenticated', invalidate=True)`:
   - the old URL fails;
   - how long invalidation takes;
   - whether `original_filename` survives (AF-14).
6. `destroy` with and without `type`.
7. Listing by prefix for each `resource_type` and `type`, and `resources_by_asset_folder` in the account's folder mode.

**Output:** a decision record appended to this document: the link mechanism (Option A, Option B or proxy), link lifetime, rename vs re-upload, and invalidation delay.
**Exit:** the decisions are recorded. No production asset or key was touched.
**Record:** section 11 (2026-12-07). Owner checks Pending.

### R-26b — New uploads protected, authorized delivery (code)

**Backend:**
- `backend/config/storage.py`:
  - add `PatientFileStorage`: `type='authenticated'`, `use_filename=False`, a UUID public ID with the distinct prefix, the extension kept for `raw`;
  - `_open`, `exists` and `size` through the API with the type;
  - `delete` with the type;
  - `url()` refuses to build an unsigned URL;
  - legacy names (without the prefix) still read through the old public path until R-26e.
- Assign the storage (a callable, for testability) to the patient fields: `records/models.py` `Attachment.file` and `CaseDocument.file`; `letters/models.py` `Letter.rendered_pdf`; `patients/models.py` `Patient.avatar`; `reports/models.py` `Report.file`; `support/models.py` attachments (owner decision); `accounts/models.py` `User.avatar` (owner decision). Django records this as a state-only `AlterField` migration (no schema change).
- Link service, for example in `backend/apps/common/`. Given a row that the scoped queryset already returned, it issues the short-lived link, or returns none for soft-deleted rows.
- Serializers:
  - `CaseDocumentSerializer` (remove the `sign_url` branch);
  - `AttachmentSerializer`;
  - `LetterSerializer` (`rendered_pdf` becomes a link field);
  - `ReportSerializer`;
  - `PatientSerializer` (`avatar`);
  - `get_avatar_url`;
  - `UserFeedbackAttachmentSerializer` (drop `file`).
- Refresh endpoints (`file-link` actions) on `CaseDocumentViewSet`, `AttachmentViewSet`, `LetterViewSet` and `ReportViewSet`. They use `get_object()`, so the R-27 scope applies. They are rate-limited, and their responses are not cached.
- `letters/views.py:285`: `Letter_<id>.pdf`. Fix `perform_update` regeneration and `replicate` (AF-10).
- `AttachmentSerializer`: size and type checks, plus magic-byte checks there and in `CaseDocumentSerializer` (AF-08, AF-11).
- Small fixes: outcome email attachment name (AF-12); avatar log lines (AF-13).

**Frontend:**
- Use `file_link` instead of `file` in `PatientDocumentsPage.tsx`, `WorkspaceDocumentsFeed.tsx` and `DocumentPreviewModal.tsx`.
- On expiry, call the refresh endpoint and open the result. Never persist links in local storage.
- Remove `signed_document_url` (DC-05).
- Patient photo components (`PatientList.tsx`, `PatientProfileLayout.tsx`, `PatientDetailsModal.tsx`, `PatientCommunicationHistoryPage.tsx`, `PatientAvatar.tsx`) use the short-lived link, with the existing initials fallback when it fails.

**Tests** (backend, one app per command; investigation §14):
- New uploads in patient folders use `type='authenticated'` and a UUID public ID with no name (SpyStorage).
- No serializer returns an `upload`-type or `res.cloudinary.com/…/upload/` URL for patient fields.
- Links carry an expiry and are issued only for scoped rows; foreign-family and soft-deleted rows get none.
- The refresh endpoint returns 404 for foreign ids.
- The letter email still attaches the PDF.
- The support raw URL is gone and the proxy works.
- Attachment uploads reject wrong type and size.
- Letter edit regenerates; replicate works.
- The R-27 suite stays green.

**Exit:** on a staging or disposable account, a new upload's unsigned URL fails and its app link works and expires. Existing files are still readable.

### R-26c — Lifecycle

- A reference-counting helper across `Letter.rendered_pdf` and `CaseDocument.file` (DC-03), and any future copy, **soft-deleted rows included**.
- Permanent deletes (case document `DELETE`, letter `DELETE`, attachment `DELETE`, case cascade at `patients/views.py:2293-2325`): collect asset names before the delete, then delete in `transaction.on_commit` only if unreferenced, with `resource_type` and `type`.
- Soft delete keeps the asset; no links are issued.
- Replacement (patient photo, regenerated letter): remove the old asset after commit if unreferenced.
- Retention period: an **owner and privacy-contact decision**. Until it is made, nothing is destroyed beyond the explicit hard-delete paths.
- **Tests:**
  - deleting one of two references keeps the asset;
  - deleting the last one removes it after commit;
  - a rollback deletes nothing;
  - photo replacement cleans up.

### R-26d — Inventory (read-only command)

- A management command, dry-run only, counts only:
  - database references per patient field (`table, pk, field, storage name`), held in memory;
  - Cloudinary listing by prefix for each `resource_type` (`image`, `raw`, `video`) and `type` (`upload`, `authenticated`, `private`);
  - in dynamic folder mode, a cross-check with `resources_by_asset_folder`.
- It matches assets to rows and reports **counts only**: per folder and type, orphans, missing files, shared assets.
- Production run: **separate owner authorization**, with output reviewed before R-26e.
- **Tests:** a mocked API; shared assets counted once; no names or URLs in the output.

### R-26e — Migration of existing assets

- A management command: `--dry-run` by default, resumable, driven by a manifest stored **outside Git and logs**. Old IDs contain names; manifest retention is an owner decision.
- **Per asset (not per row):**
  1. Rename (or re-upload, if AF-14 holds) to the new prefix and UUID with `to_type='authenticated'` and `invalidate=True`.
  2. Update **every** database reference in one transaction. Stop if a fresh scan finds more or fewer references.
  3. Verify that a fresh app link works and the old public URL fails.
  4. Only then mark the asset migrated.
- **Orphans** are made authenticated without database changes. They are deleted only after the privacy contact's decision.
- Letter `CaseDocument.file_name` values are neutralized.
- The command stops on any unexpected API result; nothing is skipped silently.
- Run it in a maintenance window, or rely on the R-26b legacy read path (owner decision).
- **Tests:**
  - the dry run makes no write calls;
  - it resumes after an interruption;
  - it stops on an unexpected result;
  - a shared asset is renamed once and all its references are updated;
  - verification is required before an asset is marked migrated.
- **After the run:**
  - R-26d shows zero `upload`-type assets in patient folders;
  - the owner spot-checks that a known old URL now fails;
  - the R-26b legacy public read path is removed.

**Risks to keep visible:**
- CDN invalidation takes time to propagate.
- Copies already downloaded cannot be recalled.
- Old shared links break by design.
- The plan may need an upgrade.
- API rate limits during migration.
- Render bandwidth if the proxy fallback is chosen.

---

## 10. Files and Components Affected

**Backend (R-26b to R-26e):**

| File | Change |
|---|---|
| `backend/config/storage.py` | New `PatientFileStorage`; `AutoMediaCloudinaryStorage` stays for public images |
| `backend/config/settings.py` | Storage registration if needed (no credential changes) |
| `backend/apps/records/models.py`, `serializers.py`, `views.py` | `Attachment` and `CaseDocument` storage; link fields; remove `sign_url`; refresh actions; upload checks; delete hooks |
| `backend/apps/letters/models.py`, `serializers.py`, `views.py` | `rendered_pdf` storage; neutral names; link field; regeneration and `replicate` fixes; delete hooks |
| `backend/apps/patients/models.py`, `serializers.py`, `views.py` | `Patient.avatar` storage; photo link; case cascade file collection |
| `backend/apps/reports/models.py`, `serializers.py`, `views.py` | `Report.file` storage; link field |
| `backend/apps/support/serializers.py`, `views.py`, `models.py` | Drop raw `file`; proxy reads through the API; storage (owner decision) |
| `backend/apps/accounts/models.py`, `views.py`, `serializers.py` | `User.avatar` storage (owner decision); log lines |
| `backend/apps/outcomes/views.py` | Neutral email attachment name |
| `backend/apps/common/` | Link service; reference-counting helper; shared delete-on-commit |
| `backend/apps/*/migrations/` | State-only `AlterField` for the storage changes |
| New management commands | Inventory (R-26d) and migration (R-26e) |
| New tests | Per app, one app per command |

**Frontend:**
- `features/patients/PatientDocumentsPage.tsx`
- `features/clinical-documentation/components/WorkspaceDocumentsFeed.tsx`
- `features/clinical-documentation/components/DocumentPreviewModal.tsx`
- `features/clinical-documentation/api/letters.api.ts`
- the patient photo components (`PatientList.tsx`, `PatientProfileLayout.tsx`, `components/PatientDetailsModal.tsx`, `PatientCommunicationHistoryPage.tsx`, `components/PatientAvatar.tsx`)
- the patient portal avatar display
- `features/support/support.api.ts` (type only)

**Not affected:**
- Clinic logos, service images and portal service images, and their email and letter use.
- The Android app.
- R-27 code: the link service relies on its scoped querysets and must not bypass them.

**Cloudinary dashboard (owner):** keep strict PDF/ZIP delivery on; enable strict transformations; token access per R-26a; no unsigned presets.

**Documentation:**
- this file (R-26a decision record);
- `PROJECT_STATUS_AND_ROADMAP.md` (R-26 phases, SEC-22, SEC-24, SEC-25);
- `ARCHITECTURE.md` (storage row);
- `FEATURES.md` (document delivery behaviour);
- `CHANGELOG.md`.

---

## Recommendation: safest implementation approach

1. **Do R-26a now.** It is owner-side and changes no code. The owner reports the plan, token-access availability, folder mode, strict settings and per-folder counts. A disposable account answers the link, preview, rename and `original_filename` questions. Nothing else should be built until the delivery mechanism is decided.
2. **Then protect new files first (R-26b).**
   - A dedicated patient-file storage: **authenticated** assets with **UUID public IDs** and no names.
   - **Short-lived links issued only for rows the R-27 clinic-scoped querysets return.** Prefer `private_download_url` with a 5 to 10 minute expiry, or token-based CDN links if the plan supports them.
   - The permanent `sign_url` branch and every raw `FileField.url` are removed.
   - Server-side reads and deletes use the asset type.
   - Keep the **backend proxy** for support attachments, and use it as the general fallback if neither Cloudinary option works for inline PDF preview.
   - Do not put app login tokens (JWT) in URLs, and do not rely on URL obscurity.
   - **Updated 2026-12-07 after R-26a (section 11.4):** the test account was skipped, so inline PDF preview through `private_download_url` cannot be confirmed in advance. The proposed default for R-26b is therefore the **backend proxy for patient documents**, which is subject to owner approval.
3. **Add lifecycle rules (R-26c)** before migrating, so migrated assets are never orphaned or deleted while still referenced.
4. **Inventory, then migrate (R-26d, R-26e)** with a dry-run-first, resumable manifest kept out of Git. Each asset is renamed or re-uploaded once, all references are updated in one transaction, and the asset is verified (new link works, old URL fails) before it is marked done.
5. **Accept the limits.** Copies already downloaded or forwarded cannot be recalled. After migration, every old URL stops working, which is intended.

This order closes the largest exposure (new clinical files) soonest. It keeps the app working throughout, because legacy files stay readable until they are migrated. And it never relies on a file being private only because its URL is hard to guess.

---

## 11. R-26a verification record (2026-12-07)

**Status:** **Stopped. R-26 deferred by owner decision (2026-12-07).** Superseded (2026-12-07): "Pending" (owner dashboard checks outstanding).
- **Owner dashboard checks** (11.2): not carried out, apart from the three facts in 11.0.
- **Disposable test account:** skipped by owner decision (2026-12-07).
- **Vendor documentation:** reviewed. Section 11.1 records what Cloudinary's documentation states; it is not a test result.
- **Every finding AF-01 to AF-15 stays open.** Deferring R-26 means the risks in section 7 remain in production as they are; none is accepted as fixed.

### 11.0 Owner-confirmed facts and the deferral decision (2026-12-07)

| Fact | Label | Consequence |
|---|---|---|
| The account is on the **Free plan** | Owner-confirmed | Token-based access (Option B) is **not available**; it needs the Advanced plan or higher (T7). Free accounts block PDF and ZIP delivery by default unless "Allow delivery of PDF and ZIP files" is switched on. That setting was **not checked**, so unsigned PDF exposure is still Unverified. Images (patient photos, support screenshots) are public by documented default on any plan (T1). The signed case-document PDF links work in the app and never expire (AF-02). The Free plan's storage, bandwidth and usage terms for a commercial clinic product were not reviewed |
| The account is the owner's **personal** Cloudinary account | Owner-confirmed | Client clinics' patient files sit in an account owned by an individual, not by the company. Risks: continuity (lock-out, loss or compromise of the personal sign-in), data-ownership and processing arrangements under the Data Privacy Act, and handover if responsibilities change. **Not a code issue.** It is recorded as a governance risk for the owner and the privacy contact |
| **One API key**, kept in the backend `.env` | Owner-confirmed (Claude did not read `.env`) | One key with full read, write and delete rights over every patient file. Whoever holds any copy of that `.env` (a laptop, a backup, a shared folder) holds the whole file store. If the same key is set on Render, local and production cannot be separated: rotating it affects both, and a local run with `DEBUG` off would write to the production cloud. Whether Render uses the same key was not confirmed |

**Decision:** the owner skips the remaining Cloudinary work for now (2026-12-07). The 11.2 checklist, R-26b to R-26e and the proxy decision in 11.4 are on hold. Nothing was changed in code, configuration or the account.

**Low-cost steps that need no code and no file changes** (recommended, owner's choice, can be done any time):
1. Turn on two-factor sign-in for the personal Cloudinary account and the email account behind it.
2. Create separate API keys for production (Render) and local development. Cloudinary allows several keys per environment. Then retire the shared key. Never paste key values into chat, documents or Git.
3. Keep `.env` out of backups and shared folders, and confirm it stays ignored by Git.
4. When R-26 resumes, plan the move to a **company-owned** Cloudinary account at the same time. The R-26e migration (new IDs, authenticated type) is the natural moment to change accounts.

**App fixes that do not depend on Cloudinary** (optional, separate approval): attachment upload checks (AF-08), letter PDF regeneration and `replicate` (AF-10), the neutral outcome email name (AF-12), and avatar log lines (AF-13).

**What was done, and what was not:**
- Claude read the public Cloudinary documentation pages listed in 11.5.
- No access to the production account or console. No test account, no API calls, and no change to code, configuration or files.
- **Screenshots:** Claude took none, because it has no console access. Owner screenshots should stay **outside Git**. Before sharing one, crop out the cloud name, API keys, user names and emails, asset names and thumbnails. The answers are recorded as text in 11.2.

### 11.1 Test-account questions, answered from vendor documentation

| # | Question | What the documentation says | Label | Still unverified | Effect on the plan |
|---|---|---|---|---|---|
| T1 | Are unsigned files publicly accessible? | Assets are reachable on the public CDN by default once uploaded with the `upload` delivery type, and random public IDs alone do not prevent access. With `authenticated`, originals and derived versions need a signature or token. With `private`, only the original is protected; derived versions are public by default. **Exception:** Free accounts block delivery of PDF and archive formats (ZIP and similar) by default. The "Allow delivery of PDF and ZIP files" Security setting lifts the block, and paid plans remove it | Vendor-documented. The app's lack of a `type` is Offline-controlled | The production plan and the PDF/ZIP setting (11.2 #1, #6); whether DOCX falls under the block (not named) | **Images** (patient photos, support screenshots) under `upload` are public by documented default, regardless of plan. **PDFs** are public if the plan is paid or the setting is on; then AF-01 to AF-03 become **Critical** for PDFs. Confirms `authenticated` (not `private`) as the target type |
| T2 | Do signed URLs expire? | `sign_url`: the docs describe no expiry. They warn that a signed URL "doesn't prevent link sharing" once exposed. `private_download_url`: `expires_at`, default one hour. Token access: `duration` or `expiration` | Vendor-documented. The `sign_url` part is also Offline-controlled (CF-11): the URL has no time component and is identical on every call, so nothing exists for Cloudinary to expire | Whether `private_download_url` expiry is enforced at the second (documented, not tested) | AF-02 stands: the current PDF links are permanent. **Inference, Unverified:** rotating the API secret would invalidate every existing `sign_url` signature, because the signature depends on the secret. It is an emergency lever for signed PDFs only (11.4) |
| T3 | Do PDF previews work with protected delivery? | `private_download_url`: `attachment` defaults to false, meaning the asset "is displayed" rather than downloaded. The documented example is an image. It is served from the API host and not cached on the CDN. Token URLs are ordinary CDN URLs (Advanced plan or higher, enabled by support) | Vendor-documented, for images only | **Inline PDF preview** through `private_download_url` in Chrome, Safari, the Android WebView and the `DocumentPreviewModal` iframe; API-host rate limits and latency | Without a test, inline PDF preview cannot be promised for Option A. A **backend proxy** controls `Content-Type` and `Content-Disposition` itself, so preview works by construction (as the support download does today) |
| T4 | Do renamed files keep their original file names? | Rename changes the public ID and supports `to_type` and `invalidate`. The old URL stops working; CDN copies may persist until invalidated. The docs do not state whether `original_filename` is kept. The documented example response keeps the **old `display_name`** | Vendor-documented (example only) | `original_filename` and `display_name` retention on this account | AF-14: assume the name is retained. R-26e resets `display_name` and verifies, or re-uploads |
| T5 | Folder mode | Fixed mode: the folder is the public ID path. Dynamic mode: folders are decoupled from public IDs. Accounts created after **4 June 2024** use dynamic mode. The mode is set when the environment is created, is shown on the Dashboard, and is returned by the Admin API `config` call with `settings=true` (`folder_mode`) | Vendor-documented | The production mode (11.2 #5) | In dynamic mode, R-26d must cross-check by asset folder as well as by public ID prefix (section 9, R-26d) |
| T6 | Random suffix on public IDs | With `use_filename`, `unique_filename` defaults to true and appends random characters | Vendor-documented | — | It makes guessing harder but is **not** a control (assumption rule). No change |
| T7 | Token-based access | Advanced plan or higher; Cloudinary enables it per product environment through support. Setting `access_type: token` on an account without token support makes the asset completely inaccessible | Vendor-documented | Plan (11.2 #1, #9) | Option B is only possible on Advanced or higher with support enablement. Never set `access_type: token` before that is confirmed |

### 11.2 Owner dashboard checklist (on hold: R-26 deferred 2026-12-07)

Kept for when R-26 resumes. Only items 1 and 3 are answered (see 11.0).

Read-only. Console menu names may differ slightly by console version. Record answers as text; never copy keys, emails, file names or URLs.

| # | Check | Where (console) | Record | Answer | Label |
|---|---|---|---|---|---|
| 1 | Plan | Dashboard, or Account → Billing | Free / Plus / Advanced / Enterprise (or the name shown) | **Free** (personal account) | Owner-confirmed |
| 2 | Console users and roles | Settings → Users | Number of users per role; any you don't recognise (yes or no) | *pending* | — |
| 3 | API keys | Settings → API Keys | Number of keys; any unknown or unused (yes or no). **Do not copy values** | **One** key, in the backend `.env` | Owner-confirmed |
| 4 | Product environments | Settings → Product environments | How many; is production shared with local development, testing or another app (yes or no) | *pending* | — |
| 5 | Folder mode | Dashboard ("Folder mode" indicator) | Fixed / Dynamic | *pending* | — |
| 6 | PDF and ZIP delivery | Settings → Security → "Allow delivery of PDF and ZIP files" | On / Off | *pending* | — |
| 7 | Strict transformations | Settings → Security | On / Off | *pending* | — |
| 8 | Restricted media types | Settings → Security | Which types are restricted (or none) | *pending* | — |
| 9 | Token-based access | Settings → Security (an access control or token section, or a "contact support" note) | Available / Not shown | *pending* | — |
| 10 | Unsigned upload presets | Settings → Upload → Upload presets | Number of presets with signing mode "Unsigned" (expected 0) | *pending* | — |
| 11 | Patient file counts | Media Library, by folder (in dynamic mode, also search by public ID prefix) | Count for each of `media/case_documents`, `media/attachments`, `media/letters/pdfs`, `media/patient_avatars`, `media/reports`, `media/support/attachments`, `media/avatars` | *pending* | — |
| 12 | Already protected assets | Media Library, filtered by delivery type | Count of `authenticated` or `private` assets (expected 0) | *pending* | — |
| 13 | Storage and bandwidth | Dashboard, usage | Total storage and monthly bandwidth (rounded); needed to size the proxy option | *pending* | — |
| 14 | *Optional, owner decision:* live exposure check | Private browser window, not signed in to Cloudinary or the app | Open the direct file URL of one PDF and one patient photo that you are already authorized to see (for example, copied from the document preview). Record only "loads" or the error code. **Do not paste the URL anywhere.** This touches real patient files, so it is entirely your call | *pending* | — |

When answers arrive, Claude records them here as **Owner-confirmed**, re-rates AF-01 to AF-03 and AF-07 (section 7), and updates section 11.4.

### 11.3 Unresolved questions

1. **Is unsigned PDF delivery on?** This depends on 11.2 #1 and #6, and decides whether AF-01 to AF-03 are Critical for PDFs.
2. **Does `sign_url` bypass the PDF/ZIP block?** The code comment at `records/serializers.py:167-168` claims so. The documentation does not say.
3. **Is DOCX covered by the PDF/ZIP block?** DOCX is a ZIP container, but the docs name only PDF and archive formats.
4. **Does `private_download_url` preview PDFs inline** in browsers, the iframe and the Android WebView, and what are its rate limits and latency? It is not cached on the CDN.
5. **Are `original_filename` and `display_name` retained** after a rename, and can they be cleared?
6. **How long does CDN invalidation take** after a rename or delete?
7. **What are the Admin API rate limits** on this plan? They bound the R-26d inventory and R-26e migration speed.
8. **In dynamic folder mode, does the `folder` upload parameter still prefix the public ID?** The stored names suggest it does. Unverified.
9. **Does any other environment** (local development, an old staging setup) write to the production cloud? (11.2 #4)

Questions 2 to 6 would be answered in about an hour with a free test account. The owner declined it on 2026-12-07; it remains the cheapest way to close them.

### 11.4 Recommended next steps

1. **Owner:** complete 11.2, items 1 to 13 (14 is optional), and send the answers as text. Claude records them and re-rates the findings.
2. **Decision for R-26b (proposed, awaiting approval): use the backend proxy for patient documents.**
   - **Why:** with the test account skipped, the inline PDF behaviour of `private_download_url` (T3) cannot be confirmed. The proxy is also the strongest control: every view is authorized at fetch time, no shareable link exists, and it does not depend on plan features.
   - **How:**
     - Patient files are uploaded as `authenticated` with UUID public IDs (unchanged from section 8).
     - Django fetches each file server-side through a short-lived `private_download_url` that never reaches the browser, then streams it with `Content-Type`, `Content-Disposition: inline` and `Cache-Control: no-store, private`.
     - The frontend loads it with axios (Bearer header, DC-05) as a blob and shows it through an object URL in the existing `<iframe>`, `<img>` or download link.
   - **Cost:** every byte passes through Render. Files are at most 5 MB (case documents, support); 11.2 #11 and #13 size the load. Patient photos could later move to Option A, since image display is documented (T3).
   - **Revisit:** if the owner later runs the test account, or the plan is Advanced with token access, Option A or B can replace the proxy for large or frequent files without changing the storage design.
3. **Interim levers before R-26b.** None is recommended without a test:
   - Turning **off** "Allow delivery of PDF and ZIP files" might block unsigned PDFs. But server reads go through the public URL (DC-01), so it would likely break the letter email (D9). It may also not affect signed case-document PDFs (question 2).
   - **Rotating the API secret** would invalidate existing signed PDF links (T2, inference). It does not affect unsigned URLs, and it needs a coordinated environment update on Render.
   - Either lever is an owner decision with its own rollback plan.
4. **Exposure response (owner and privacy contact).** If 11.2 #6 or #14 shows that unsigned PDFs load, record it in the roadmap as a confirmed exposure. Then follow the privacy-contact process in roadmap R-02 and decide whether it is a notifiable incident.
5. **R-26b stays blocked** until the owner approves the delivery decision in step 2.

### 11.5 Sources (read 2026-12-07)

- [Media access control and authentication](https://cloudinary.com/documentation/control_access_to_media): delivery types, `private_download_url`, token-based access, strict transformations.
- [Rename assets](https://cloudinary.com/documentation/rename_assets) and [Upload API: rename](https://cloudinary.com/documentation/image_upload_api_reference): `to_type`, `invalidate`, old URL behaviour, example response.
- [Upload API: upload parameters](https://cloudinary.com/documentation/image_upload_api_reference): `type`, `use_filename`, `unique_filename` defaults.
- [Folder modes](https://cloudinary.com/documentation/folder_modes): fixed and dynamic modes, the default for new accounts, how to check.
- [Admin API: resource details](https://cloudinary.com/documentation/admin_api): `asset_id`, `asset_folder` and `display_name` in the example response; `original_filename` not shown.
- [Product environment settings](https://cloudinary.com/documentation/dam_admin_product_environment_settings) and [Cloudinary support: PDF or ZIP download URLs return an error](https://support.cloudinary.com/hc/en-us/articles/360016480179-Why-are-PDF-or-ZIP-files-appearing-in-the-Media-Library-but-their-download-URLs-return-an-error): the Free-plan PDF/ZIP block and its Security setting.

---

**R-26 deferred (2026-12-07).** No fix has been implemented, and every finding remains open. When the work resumes, start from 11.0 (the facts already confirmed), then complete 11.2 and decide the delivery mechanism in 11.4. On the Free plan the choice is between the backend proxy and `private_download_url`; token access is not available. Superseded (2026-12-07): "STOP after R-26a … R-26b awaits the owner's 11.2 answers".
