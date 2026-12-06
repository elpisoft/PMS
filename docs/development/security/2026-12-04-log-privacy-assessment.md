# Security and privacy assessment: personal and clinical data written to application logs

**Status:** Pending (assessment for the Data Protection Officer or privacy contact). This is not a breach determination.
**Date:** 2026-12-04
**Update 2026-12-06 (time-sensitive):** Phase 0 was deployed on 2026-12-06 (owner-reported), so no new note content should reach the logs. Lines written **before** the deployment remain only until Render's retention (7, 14 or 30 days by workspace plan) removes them, unless log streams copied them elsewhere. **The evidence decision in section 7 must be taken before that window closes.** Actions in section 8 are still Pending. Tracked as R-02 in the [project status and roadmap](../PROJECT_STATUS_AND_ROADMAP.md).
**Sources:** the repository (code and git history), the local development log file (line counts and pattern counts only; no log line was copied into this note) and Render's public documentation (read 2026-12-04). Production (the Render dashboard, its logs and log streams) was **not** accessed.
**Related:** Phase 0 fix ([CHANGELOG](../CHANGELOG.md), [implementation notes](../performance-audit/IMPLEMENTATION_NOTES.md#phase-0-implementation-2026-12-04)) · [print URL token investigation](2026-12-04-print-url-token-investigation.md)

> **For the Data Protection Officer or privacy contact.** This note records what the code wrote to logs, for how long, and where copies may be. It does **not** decide whether this is a personal data breach that must be reported, or to whom. That decision belongs to you. Some breach rules count their deadlines from the moment the organisation becomes aware of a possible breach, so please review this promptly. The clinics that use Malasakit may be the controllers of this patient data; how and whether they are informed is also your decision.

This note contains no patient information, no log contents, no tokens and no credentials. Keep it that way when updating it.

---

## 1. Summary

- Application code wrote personal data to the application log from **2026-03-26** (first commit date) and **decrypted clinical note content from 2026-07-04**. The lines were written at INFO level (or with `print()`) to the console, which on Render is the service's log stream.
- The note line ran **every time a clinical note was serialized**: lists, detail views and print. Note autosave also logged the submitted note text.
- **Phase 0 removes these lines** and masks email addresses and phone numbers in every log handler. It was committed locally by the owner as `b24bd8b` on 2026-12-05 (staging status Superseded 2026-12-05) and ~~is not pushed or deployed. Until it is deployed, production keeps writing these lines. Deploying it needs separate approval.~~ Superseded (2026-12-06): it was **deployed on 2026-12-06** (owner-reported). New production log lines should no longer contain these details (Requires production confirmation: Render's log stream was not checked). Lines written before the deployment stay in Render's logs until they expire.
- In the code there is **no other log destination**: no Sentry or other error tracker, no `ADMINS` email of errors, no external log handler. Whether Render forwards logs elsewhere (log streams) is **unknown** and must be checked in the dashboard.
- Render keeps logs for **7, 14 or 30 days depending on the plan**. Older lines cannot be recovered from Render, even after a plan upgrade, unless they were forwarded somewhere.

## 2. What was written (categories only)

All the statements below are removed or changed by Phase 0. Dates are the first **commit** that contained the line, not the deployment date.

| # | Where (before Phase 0) | Categories of data | Route | First commit | How often |
|---|---|---|---|---|---|
| 1 | Clinical note serializer, `to_representation` | The whole serialized note: decrypted clinical content, body-chart images, patient name and ids, practitioner and author details including email and phone | `logger.info` (`apps`) | 2026-07-04 | Every note in every list, detail and print response |
| 2 | Clinical note viewset, `create` / `update` | The submitted note (plain clinical text as typed) | `logger.info` | 2026-07-04 | Every create, edit and autosave |
| 3 | Clinical note serializer, `update` | Encrypted note content before and after save (ciphertext; readable only with the field encryption key) | `logger.info` | 2026-07-04 | Every note update |
| 4 | User creation | The staff account request: names, email, phone, roles, branch. No password: the server generates the temporary password, and no password field is sent by the frontend (searched). | `logger.info` | 2026-07-06 | Each new staff account |
| 5 | Own profile update | Staff names and phone | `logger.info` | 2026-03-26 | Each profile update |
| 6 | Patient duplicate matching | Patient names | `logger.info` | 2026-07-28 | Each patient match |
| 7 | SMS reply webhook | Sender phone number and the reply text sent by the patient | `logger.info` | 2026-04-18 | Each inbound SMS |
| 8 | Invoice HTML generation | First 200 characters of the invoice page (may include clinic and patient details) | `logger.info` | 2026-03-28 | Each invoice render that reached this line |
| 9 | Practitioner removal | Staff email addresses | `print()` (bypasses the log filter) | 2026-06-22 | Each removal |
| 10 | Consent form validation | Submitted consent field values | `print()` | Not traced | Each failed consent validation |

Not found: no line logs a password, one-time code or reset code value (searched in `backend/apps`). Several account lines log staff email addresses for security events (for example failed sign-ins); since Phase 0 the filter masks them as `j***@domain`. Replacing them with user ids is an owner decision recorded in the implementation notes.

## 3. Affected period

| | Date | Evidence |
|---|---|---|
| Logging configuration sends `apps` INFO to the console | Since the first commit, 2026-01-26 | `LOGGING` in `backend/config/settings.py`; not conditional on `DEBUG` (verified in code) |
| Earliest personal data line (#5) | First deploy after 2026-03-26 | git history; **deploy date unknown** |
| Clinical note content (#1, #2) | First deploy after 2026-07-04 | git history; **deploy date unknown** |
| Token scrubbing filter added | 2026-04-26 (commit) | Before this, the filter did not exist; it never covered names or clinical text |
| End | When Phase 0 is deployed | **Not yet**; exposure continues |

The production log level was not confirmed on Render itself. The code sets the level as a constant, so INFO lines reach the console unless production overrides `LOGGING` in a way not visible in the repository.

Render's deploy history shows the date and commit of each deploy; the owner should record these to fix the real start dates (section 7).

## 4. Where copies may exist

| Location | What is known | To check (read-only, owner) |
|---|---|---|
| Render service logs | Retention by Render workspace plan (not the service's instance type): Hobby 7 days, Pro 14 days, Scale and Enterprise 30 days. Logs are stored in the service's region. Older logs are not recoverable, even after upgrading. | Current plan, region, and whether any lines with note content are still inside the retention window (search for a marker, do not copy contents) |
| Render log streams | Configured under Integrations → Observability → Log Streams: a workspace default destination, per-service overrides (Pro and above) and custom per-service streams (Scale and Enterprise). | Whether any stream exists, its destination, who can read it and its retention. **Copies there are not limited by Render's retention.** |
| Render HTTP request logs | Available on Pro and above. Render's documentation does not say whether query strings are recorded. | Whether enabled; relevant mainly to the [token investigation](2026-12-04-print-url-token-investigation.md) |
| Instance disk (`backend/logs/django.log`) | The file handler records ERROR and above only (tracebacks, not the INFO lines above). Render's service filesystem is ephemeral unless a disk is attached. | Whether a persistent disk is attached to the web service |
| Copies made by people | Render's documentation reviewed describes no log export, API or CLI for logs; anyone who can view logs can still copy, download or screenshot them. | Whether log extracts were pasted into tickets, chats, emails, support threads or AI tools |
| Developer machines | This Mac's `backend/logs/django.log`: ERROR level, 24,319 lines from 2026-07-22 to 2026-12-04; no matches for email or phone patterns or for the note-logging markers; 529 tracebacks; 4 database errors that echo a full table row ("Failing row contains", which can include personal data; not opened). | Other developers' machines and any shared logs |
| Error trackers and email | None configured in the code. | Confirm nothing was added outside the repository |

Render's documentation also notes a rate limit of 6,000 log lines per 60 seconds per instance; lines above it are dropped. It does not change the assessment.

## 5. Access to the logs

- **Render workspace:** anyone with access to the service can view its logs. The documentation reviewed does not say which workspace roles can view logs. The owner should list the current members and their roles, and anyone who had access during the period and has since left.
- **Log stream destinations:** their own access lists, if any stream exists.
- **Render as a service provider:** Render processes the logs under its terms. Where the service region is outside the Philippines, the DPO may want to consider cross-border transfer.
- **Helpful for scope:** `ClinicalNoteAuditLog` records a `VIEWED` action. It may help estimate which patients' notes were read during the period. It is likely a lower bound, because list responses also logged notes; when `VIEWED` is recorded must be checked before relying on it.

## 6. Remaining exposure after Phase 0

Phase 0 fixes the known statements. These risks remain and are **Proposed** for separate approval:

1. **Tracebacks are not scrubbed.** `ScrubSensitiveFilter` rewrites the message and its arguments only, not `exc_info`. Exception text can echo data, for example a database error that prints the failing row (4 such lines locally).
2. **Exception text in messages.** 22 log calls in `backend/apps` put the exception text into an f-string (`{e}`). Most are harmless; any of them can carry data from the failing record.
3. **Free text cannot be detected.** The filter masks tokens, emails and phone numbers. Names, addresses, dates of birth and clinical text are not detectable by pattern; the protection is not logging them.
4. **`print()` bypasses the filter.** 11 calls remain in application code outside tests and management commands. Two print SMS recipient numbers, message text and webhook payloads (`apps/gateway/services.py`, `LocalGatewayProvider`); no caller of that provider was found, so it does not appear to run. The others print ids, counts or exception text (practitioner deactivation, letter PDF errors, two data migrations).
5. **Access log referrer field.** Gunicorn's access log omits query strings but records the `Referer` header, which can carry a print page's `?token=` (see the token investigation).
6. **Staff emails in account and audit lines** are masked by the filter but still partly visible (first letter and domain). Owner decision pending.

## 7. Evidence to preserve before deleting anything

**Do not delete or purge historical logs until the DPO has decided what evidence to keep and the assessment is complete.**

1. **Record facts, not contents:** Render plan and retention, service region, workspace members and roles (current and during the period), log stream configuration (destinations, owners, retention), whether a persistent disk is attached, and the deploy history with dates and commit ids. Store this record with the DPO.
2. **Code evidence:** the commits listed in section 2 identify the code exactly. Do not rewrite git history.
3. **Log samples, only if the DPO asks for them:** export the minimum needed into restricted, encrypted storage with a record of who accessed it. Never into this repository, tickets, chats, email or AI tools. Otherwise record only counts and time ranges.
4. **Afterwards, as the DPO decides:** purge stream destinations where possible; let Render retention age out the remainder (whether Render can delete logs early is not covered by the documentation reviewed); delete developer copies securely.

## 8. Actions

| # | Action | Who | Status |
|---|---|---|---|
| 1 | Name the DPO or privacy contact and give them this note | Owner | Pending |
| 2 | Deploy Phase 0 so no new lines are written | Owner, separate approval | Pending |
| 3 | Record the facts in section 7.1 | Owner | Pending |
| 4 | Check Render log streams and HTTP request logs | Owner | Pending |
| 5 | Decide evidence preservation, then purge | DPO | Pending |
| 6 | Decide whether anyone must be notified (clinics, regulator, patients, staff) | DPO | Pending; not concluded here |
| 7 | After deploying: read a clinical note in production and confirm the logs show no note content or full contact details (check without copying) | Owner | Pending |
| 8 | Remaining exposure fixes in section 6 | Development, separate approval | Proposed |

## 9. Limits of this assessment

- Production was not accessed. Deploy dates, the plan, region, log streams and access lists are unknown.
- Commit dates are not deploy dates; the real start is later.
- No log content was read for this note, so the number of patients, notes or staff affected is not estimated here.
- Render facts come from its public documentation as read on 2026-12-04 and may change.
