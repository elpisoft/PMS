# Regression and data-integrity checklist

**Status:** Proposed. Use it for every task in the [roadmap](OPTIMIZATION_ROADMAP.md): tick the sections the task touches, before merging and again after deployment. Back to the [summary](EXECUTIVE_SUMMARY.md).

**Existing automated tests** (run one app per command, per `CLAUDE.md`, with `REDIS_URL=` and a scratch database): `python manage.py test apps.accounts` (branch-manager rules, delegation, diary branch access, permission-group RBAC, practitioner clinics, schedule conflicts, throttling), `apps.appointments`, `apps.patients` (private package billing), `apps.clinical_templates` (~~one known failing test, `test_print_note_displays_creator`, also failing on a clean HEAD~~ Superseded (2026-12-06): it passes with the Release 1 print fix and fails only without it; see `CLAUDE.md`), `apps.outcomes`, `apps.billing`, `apps.notifications` and the rest. Frontend: `npm run build` and `npm run lint` (baseline 518 problems).

---

## Critical business workflows (manual, on staging)

- [ ] Sign in as Owner, Branch Manager, Practitioner, Staff and Read-only; each lands on the right screen with the right menu.
- [ ] Diary: week view for each branch; every appointment, block, calendar note and pending portal booking appears once, in the right branch and column.
- [ ] Book, move, resize, cancel and rebook appointments; recurring series; block appointments.
- [ ] Client search, list paging, profile, cases, documents, consents, timeline.
- [ ] Clinical documentation: open, write, autosave, finalise, amend, print, email; templates; letters; outcome measures.
- [ ] Invoice from appointment, bulk invoicing, payments, receipts, credits, PhilHealth and HMO claims.
- [ ] Inventory: products, stock in, stock out, adjustment, history.
- [ ] Messaging and notifications: send, receive live, unread badges, mark as read.
- [ ] Reports with a 12-month range; exports and prints.
- [ ] Patient portal: online booking end to end; confirmation and cancellation links.

## Security and authorization

- [ ] Every changed queryset keeps its branch scope (`get_all_branches`, `DiaryBranchScopeMixin`, `validate_diary_branch`, `get_assigned_branch_ids`). Test with a user of another clinic group: no rows, 403 or 404.
- [ ] Branch Manager and Practitioner limits on extra diary branches, read versus write, still apply.
- [ ] `HasFeaturePermission` decisions are unchanged for every role and permission group (`apps.accounts` permission tests pass); a change to a permission group takes effect on the next request.
- [ ] Expired subscription: reads allowed, writes blocked on every `/api/` path except the exempt ones, whatever moved the check.
- [ ] JWT: expiry, refresh rotation, blacklist, logout; WebSocket auth only through the `bearer` subprotocol in production.
- [ ] No token, password, patient data or note content in logs, URLs, analytics or error reports (check the new timing middleware too).
- [ ] Any cache key includes the clinic and, for user-specific data, the user; nothing patient-identifying in shared keys; logout clears the frontend query cache (`queryClient.clear()` remains).

## Patient data integrity

- [ ] Lists that load more than one page return every row once (no gaps, no duplicates) with stable ordering.
- [ ] Patient merge, archive and unarchive behave as before; archived patients and cases stay hidden where they were hidden.
- [ ] Encrypted fields (`FieldEncryptor`) are still encrypted at rest; serializers that stop returning content do not change what is stored.

## Appointments and scheduling

- [ ] Overlap rules unchanged: the same practitioner cannot be double-booked; blocks and leave are respected; cross-clinic duty-hour checks (`accounts/utils/schedule.py`) still apply.
- [ ] Concurrent booking test (after roadmap 2.5): two parallel requests for the same slot, exactly one succeeds, the other gets the existing validation message.
- [ ] Session number per case is identical before and after the appointment list change (compare on staging data; ordering by date, start time, id; deleted appointments counted as today).
- [ ] Package badge, `has_invoice`, package invoice id and count unchanged.
- [ ] Calendar real-time updates (`/ws/calendar/`) and occupancy (`/ws/occupancy/`) still arrive.
- [ ] Reminders and follow-ups are sent once a day, not twice and not never (after roadmap 5.4).

## Clinical notes

- [ ] No note is lost: autosave, finalise and amend keep every version; `last_autosave` updates when content changed.
- [ ] **Autosave side effect:** today every note save (autosave included) runs the `post_save` signal that marks a linked Scheduled, Confirmed, Checked-in, In-progress or Arrived appointment as Completed (`clinical_templates/signals.py`). A "save only on change" autosave changes *when* this happens for untouched drafts. Decide with the owner whether that is acceptable or whether to keep the old timing.
- [ ] Notes always attach to the right patient, case and appointment.
- [ ] A patient with more than 20 notes shows all of them in the profile, the notes page and the workspace.
- [ ] Print and email of notes produce the same document; body charts appear.
- [ ] Audit log and version history are complete.

## Messaging and notifications

- [ ] Messages persist and arrive in real time; unread counts match the server after reload.
- [ ] Notifications arrive live; the badge falls back to polling when the socket is down.
- [ ] Navigation does not drop or duplicate socket messages after the layout change.

## Inventory and financial transactions

- [ ] Stock balance equals the sum of movements after parallel adjustments (after roadmap 2.6); insufficient-stock rule unchanged.
- [ ] Invoice totals, versions, payments, credits and audit logs unchanged; invoice numbering stays unique.
- [ ] Bulk invoicing skips package-covered appointments (existing rule).

## Required automated tests per change type

| Change | Test |
|---|---|
| Serializer or queryset optimisation | Same JSON for a fixed dataset (snapshot of field values) + `assertNumQueries` constant in rows + branch-scope test |
| Pagination or list loading | Dataset larger than one page: every id returned once |
| Permission memoisation | Permission matrix tests for each role and a group change between requests |
| Concurrency | Two threads or processes against a real database (transaction test case) |
| Frontend loading | Build, lint, headless journey recording with request and socket counts |
| Logging | Test that note serialization emits no log record containing content |
