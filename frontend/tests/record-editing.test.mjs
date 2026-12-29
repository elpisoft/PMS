/**
 * Editing rules for finalised notes and letters, as the screens show them (client concern 12, 2026-12-29).
 *
 * Runs the real helper module and renders the real notice and edit button (loaded through Vite, so the `@/` alias
 * works) to HTML. There is no DOM in Node, so a click cannot be simulated; the wording, the states and the disabled
 * attributes are checked here, and clicks, focus and the dialogs are checked in a real browser. The server enforces the
 * same rules (`backend/apps/clinical_templates/test_record_editing.py`), so a stale screen is refused, never trusted.
 *
 * Run from `frontend/`: `npm test`. Synthetic data only.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const source = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

let server;
let h;            // record-editing.helpers
let EditAccessNotice;
let RecordEditButton;
let meta;         // permissions/meta.ts
let notificationTypes;

before(async () => {
  server = await createServer({
    root: ROOT,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  h = await server.ssrLoadModule('/src/features/record-editing/record-editing.helpers.ts');
  ({ EditAccessNotice } = await server.ssrLoadModule('/src/features/record-editing/components/EditAccessNotice.tsx'));
  ({ RecordEditButton } = await server.ssrLoadModule('/src/features/record-editing/components/RecordEditButton.tsx'));
  meta = await server.ssrLoadModule('/src/features/setup/pages/users/permissions/meta.ts');
  notificationTypes = await server.ssrLoadModule('/src/features/notifications/types/notifications.types.ts');
});

after(async () => {
  await server.close();
});

// A time written in the local zone, so the expected text does not depend on where the tests run.
const at = (month, day, hour, minute) => new Date(2026, month - 1, day, hour, minute).toISOString();

const request = (over = {}) => ({
  id: 1, status: 'PENDING', reason: 'Wrong side', requested_at: at(12, 29, 9, 5), requested_by_name: 'Dr. Reyes',
  decided_by_name: null, decided_at: null, decision_note: '', expires_at: null, self_approved: false, ...over,
});

const access = (over = {}) => ({
  can_edit: false, state: 'locked', is_author: true, author_name: 'Dr. Reyes', requires_reason: false,
  editable_until: null, can_request: true, revision_period_hours: 48, pending_request: null, last_request: null, ...over,
});

describe('formatWhen and formatHours', () => {
  test('times are 12-hour with AM or PM, never 24-hour', () => {
    assert.equal(h.formatWhen(at(12, 30, 16, 27)), 'Dec 30, 2026, 4:27 PM');
    assert.equal(h.formatWhen(at(1, 2, 0, 5)), 'Jan 2, 2026, 12:05 AM');
    assert.equal(h.formatWhen(at(1, 2, 12, 0)), 'Jan 2, 2026, 12:00 PM');
    assert.equal(h.formatWhen(at(6, 15, 23, 59)), 'Jun 15, 2026, 11:59 PM');
    assert.doesNotMatch(h.formatWhen(at(12, 30, 16, 27)), /\b16:/);
  });

  test('a missing or broken time is empty text, not "Invalid Date"', () => {
    assert.equal(h.formatWhen(null), '');
    assert.equal(h.formatWhen(undefined), '');
    assert.equal(h.formatWhen('not a date'), '');
  });

  test('the revision period reads in whole hours, with days from two days up', () => {
    assert.equal(h.formatHours(48), '48 hours (2 days)');
    assert.equal(h.formatHours(72), '72 hours (3 days)');
    assert.equal(h.formatHours(24), '24 hours');
    assert.equal(h.formatHours(50), '50 hours');
    assert.equal(h.formatHours(1), '1 hour');
    assert.equal(h.formatHours(0), 'no time');
    assert.equal(h.formatHours(720), '720 hours (30 days)');
  });

  test('inside a sentence the period never nests brackets, and a period of none reads plainly', () => {
    assert.equal(h.revisionPeriodPhrase(48), 'revision period of 48 hours (2 days)');
    assert.equal(h.revisionPeriodPhrase(1), 'revision period of 1 hour');
    assert.equal(h.revisionPeriodPhrase(50), 'revision period of 50 hours');
    assert.equal(h.revisionPeriodPhrase(0), 'revision period');
    assert.equal(h.revisionPeriodPhrase(Number.NaN), 'revision period');
    assert.doesNotMatch(h.revisionPeriodPhrase(48), /\(.*\(/);
  });
});

describe('describeAccess: the notice beside a note or a letter', () => {
  test('no notice without an edit_access block (an older server) and none for the author\'s own draft', () => {
    assert.equal(h.describeAccess(null, 'note'), null);
    assert.equal(h.describeAccess(undefined, 'letter'), null);
    assert.equal(h.describeAccess(access({ state: 'draft', can_edit: true }), 'note'), null);
  });

  test('inside the revision period it says until when, and that a reason is needed', () => {
    const notice = h.describeAccess(access({
      state: 'revision_period', can_edit: true, requires_reason: true, can_request: false, editable_until: at(12, 31, 9, 0),
    }), 'note');
    assert.equal(notice.tone, 'ok');
    assert.equal(notice.title, 'You can edit this note until Dec 31, 2026, 9:00 AM.');
    assert.match(notice.detail, /48 hours \(2 days\)/);
    assert.match(notice.detail, /reason/);
    assert.equal(notice.canRequest, false);
  });

  test('an approved request names the approver, and a self-approval says "you"', () => {
    const base = { state: 'approved', can_edit: true, requires_reason: true, can_request: false, editable_until: at(12, 30, 16, 27) };
    const byManager = h.describeAccess(access({
      ...base, last_request: request({ status: 'APPROVED', decided_by_name: 'Ana Cruz' }),
    }), 'letter');
    assert.equal(byManager.title, 'Editing access approved. You can edit this letter until Dec 30, 2026, 4:27 PM.');
    assert.match(byManager.detail, /Approved by Ana Cruz\./);
    const self = h.describeAccess(access({
      ...base, last_request: request({ status: 'APPROVED', decided_by_name: 'Owner', self_approved: true }),
    }), 'note');
    assert.match(self.detail, /Approved by you\./);
  });

  test("the approver's note is shown to the author, and nothing is added when there is none", () => {
    const base = { state: 'approved', can_edit: true, requires_reason: true, can_request: false, editable_until: at(12, 30, 16, 27) };
    const withNote = h.describeAccess(access({
      ...base, last_request: request({ status: 'APPROVED', decided_by_name: 'Ana Cruz', decision_note: 'Please correct only the side.' }),
    }), 'note');
    assert.match(withNote.detail, /Approved by Ana Cruz\. Their note: Please correct only the side\./);
    const without = h.describeAccess(access({
      ...base, last_request: request({ status: 'APPROVED', decided_by_name: 'Ana Cruz', decision_note: '   ' }),
    }), 'note');
    assert.doesNotMatch(without.detail, /Their note/);
  });

  test('an approved state the viewer cannot use draws no notice (it is for the author who can edit)', () => {
    const readOnly = h.describeAccess(access({
      state: 'approved', can_edit: false, requires_reason: true, can_request: false, editable_until: at(12, 30, 16, 27),
      last_request: request({ status: 'APPROVED', decided_by_name: 'Ana Cruz' }),
    }), 'note');
    assert.equal(readOnly, null);
  });

  test('a locked record of the author offers the request button', () => {
    const notice = h.describeAccess(access(), 'note');
    assert.equal(notice.tone, 'warn');
    assert.equal(notice.title, 'This note is locked.');
    assert.match(notice.detail, /Its revision period of 48 hours \(2 days\) has ended/);
    assert.doesNotMatch(notice.detail, /\(48 hours \(2 days\)\)/);
    assert.match(notice.detail, /24 hours/);
    assert.equal(notice.canRequest, true);
    assert.match(h.describeAccess(access({ revision_period_hours: 0 }), 'note').detail, /^Its revision period has ended\./);
  });

  test('a waiting request replaces the button with a plain "waiting" message', () => {
    const notice = h.describeAccess(access({ can_request: false, pending_request: request() }), 'note');
    assert.equal(notice.tone, 'info');
    assert.match(notice.title, /waiting for approval/);
    assert.match(notice.detail, /Dec 29, 2026, 9:05 AM/);
    assert.equal(notice.canRequest, false);
  });

  test('after a rejection the author sees who said no and why, and may ask again', () => {
    const notice = h.describeAccess(access({
      last_request: request({ status: 'REJECTED', decided_by_name: 'Ana Cruz', decision_note: 'Ask the clinical lead' }),
    }), 'note');
    assert.match(notice.detail, /Your last request was rejected by Ana Cruz: "Ask the clinical lead"/);
    assert.equal(notice.canRequest, true);
  });

  test('after an approval ran out the author is told when, and may ask again', () => {
    const notice = h.describeAccess(access({
      last_request: request({ status: 'EXPIRED', decided_by_name: 'Ana Cruz', expires_at: at(12, 28, 10, 0) }),
    }), 'letter');
    assert.match(notice.detail, /Your editing access ended on Dec 28, 2026, 10:00 AM\./);
    assert.equal(notice.canRequest, true);
  });

  test('someone else\'s record can be read but never edited, and offers no request button', () => {
    const notice = h.describeAccess(access({ state: 'not_author', is_author: false, can_request: false, author_name: 'Dr. Reyes' }), 'note');
    assert.equal(notice.tone, 'neutral');
    assert.equal(notice.title, 'Only Dr. Reyes can edit this note.');
    assert.equal(notice.detail, 'You can read it, but not change it.');
    assert.equal(notice.canRequest, false);
    const unknown = h.describeAccess(access({ state: 'not_author', is_author: false, can_request: false, author_name: null }), 'letter');
    assert.equal(unknown.title, 'Only its author can edit this letter.');
  });
});

describe('what the Edit control and the Save button may do', () => {
  test('without an edit_access block the server is left to decide', () => {
    assert.equal(h.canEditRecord(undefined), true);
    assert.equal(h.needsReason(undefined), false);
  });

  test('canEditRecord follows can_edit, and a reason is needed only when final and editable', () => {
    assert.equal(h.canEditRecord(access({ can_edit: false })), false);
    assert.equal(h.canEditRecord(access({ can_edit: true, state: 'revision_period' })), true);
    assert.equal(h.needsReason(access({ can_edit: true, requires_reason: true })), true);
    assert.equal(h.needsReason(access({ can_edit: true, requires_reason: false })), false);
    assert.equal(h.needsReason(access({ can_edit: false, requires_reason: true })), false);
  });
});

describe('reasons', () => {
  test('a blank reason is refused with the message the screen asks for', () => {
    assert.equal(h.reasonProblem(''), 'Enter a reason.');
    assert.equal(h.reasonProblem('   \n '), 'Enter a reason.');
    assert.equal(h.reasonProblem('', 'Enter the reason for this change.'), 'Enter the reason for this change.');
  });

  test('1000 characters is the most the server accepts', () => {
    assert.equal(h.MAX_REASON_LENGTH, 1000);
    assert.equal(h.reasonProblem('x'.repeat(1000)), null);
    assert.match(h.reasonProblem('x'.repeat(1001)), /under 1000 characters/);
    assert.equal(h.reasonProblem('  Wrong side recorded  '), null);
  });
});

describe('readRefusal: the server\'s answers become one honest message', () => {
  const failure = (status, data) => ({ response: { status, data } });

  test('a refusal carries its code and the server\'s own sentence', () => {
    const r = h.readRefusal(failure(403, { detail: 'Only Dr. Reyes can edit this note. You can read it, but not change it.', code: 'not_author' }));
    assert.deepEqual(r, {
      status: 403, code: 'not_author', message: 'Only Dr. Reyes can edit this note. You can read it, but not change it.',
    });
  });

  test('a missing reason reads as the reason\'s own message', () => {
    const r = h.readRefusal(failure(400, { amendment_reason: ['Please give a reason for changing a finalized clinical note.'] }));
    assert.equal(r.status, 400);
    assert.equal(r.code, null);
    assert.equal(r.message, 'Please give a reason for changing a finalized clinical note.');
    assert.equal(h.readReasonError(failure(400, { amendment_reason: ['Enter a reason.'] })), 'Enter a reason.');
    assert.equal(h.readReasonError(failure(403, { detail: 'x', code: 'locked' })), null);
  });

  test('a code is never shown as if it were a sentence', () => {
    const r = h.readRefusal(failure(403, { code: 'locked' }));
    assert.equal(r.code, 'locked');
    assert.equal(r.message, 'Something went wrong. Please try again.');
  });

  test('plain text, nested lists and strange bodies are all survived', () => {
    assert.equal(h.readRefusal(failure(400, { detail: ['Already answered.'], code: ['already_decided'] })).message, 'Already answered.');
    assert.equal(h.readRefusal(failure(400, 'Bad request')).message, 'Bad request');
    assert.equal(h.readRefusal(failure(502, '<html><body>Bad gateway</body></html>')).message, 'Something went wrong. Please try again.');
    assert.equal(h.readRefusal(failure(500, null)).message, 'Something went wrong. Please try again.');
    assert.equal(h.readRefusal(new Error('Network Error')).status, null);
    assert.equal(h.readRefusal(undefined).message, 'Something went wrong. Please try again.');
  });

  test('only a 403 about the record\'s access asks the screen to reload its access block', () => {
    assert.equal(h.isAccessRefusal(h.readRefusal(failure(403, { detail: 'x', code: 'locked' }))), true);
    assert.equal(h.isAccessRefusal(h.readRefusal(failure(403, { detail: 'x', code: 'not_author' }))), true);
    assert.equal(h.isAccessRefusal(h.readRefusal(failure(403, { detail: 'x', code: 'request_pending' }))), true);
    assert.equal(h.isAccessRefusal(h.readRefusal(failure(403, { detail: 'x', code: 'final_note' }))), false);
    assert.equal(h.isAccessRefusal(h.readRefusal(failure(400, { detail: 'x', code: 'locked' }))), false);
  });
});

describe('the requests list', () => {
  test('a request opens its case page, or the client when it has no case', () => {
    assert.equal(h.recordLocation({ patient: 9, case_id: 4 }), '/patients/9/cases/4/clinical-documentation');
    assert.equal(h.recordLocation({ patient: 9, case_id: null }), '/clients/9');
  });

  test('every status has a label and a style, and the decision reads plainly', () => {
    for (const status of ['PENDING', 'APPROVED', 'REJECTED', 'CANCELLED', 'EXPIRED']) {
      assert.ok(h.REQUEST_STATUS_LABEL[status], status);
      assert.ok(h.REQUEST_STATUS_STYLE[status], status);
    }
    assert.equal(h.REQUEST_STATUS_LABEL.PENDING, 'Waiting');
    assert.equal(h.describeDecision({ effective_status: 'APPROVED', decided_by_name: 'Ana Cruz', self_approved: false }), 'Approved by Ana Cruz');
    assert.equal(h.describeDecision({ effective_status: 'EXPIRED', decided_by_name: 'Ana Cruz', self_approved: false }), 'Approved by Ana Cruz');
    assert.equal(h.describeDecision({ effective_status: 'APPROVED', decided_by_name: 'Owner', self_approved: true }), 'Approved by the author (Owner)');
    assert.equal(h.describeDecision({ effective_status: 'REJECTED', decided_by_name: 'Ana Cruz', self_approved: false }), 'Rejected by Ana Cruz');
    assert.equal(h.describeDecision({ effective_status: 'CANCELLED', decided_by_name: null, self_approved: false }), 'Withdrawn by the author');
    assert.equal(h.describeDecision({ effective_status: 'PENDING', decided_by_name: null, self_approved: false }), 'Waiting for a decision');
  });
});

describe('EditAccessNotice (rendered)', () => {
  const render = (a, kind = 'note') => renderToStaticMarkup(createElement(EditAccessNotice, {
    kind, recordId: 7, access: a, onRequested: () => undefined,
  }));

  test('shows nothing for a draft or for a payload without edit_access', () => {
    assert.equal(render(access({ state: 'draft', can_edit: true })), '');
    assert.equal(render(undefined), '');
  });

  test('a locked record shows the warning and the Request editing access button', () => {
    const html = render(access());
    assert.match(html, /This note is locked\./);
    assert.match(html, /Request editing access/);
    assert.match(html, /role="status"/);
  });

  test('a record the person may edit, a waiting request and someone else\'s record show no button', () => {
    const editable = render(access({ state: 'revision_period', can_edit: true, can_request: false, editable_until: at(12, 31, 9, 0) }));
    assert.match(editable, /You can edit this note until Dec 31, 2026, 9:00 AM\./);
    assert.doesNotMatch(editable, /<button/);
    assert.doesNotMatch(render(access({ can_request: false, pending_request: request() })), /<button/);
    const other = render(access({ state: 'not_author', is_author: false, can_request: false }), 'letter');
    assert.match(other, /Only Dr\. Reyes can edit this letter\./);
    assert.doesNotMatch(other, /<button/);
  });
});

describe('RecordEditButton (rendered)', () => {
  const render = (a, variant = 'icon') => renderToStaticMarkup(createElement(RecordEditButton, {
    kind: 'note', recordId: 7, access: a, variant, onEdit: () => undefined, onRequested: () => undefined,
  }));
  const disabled = (html) => /<button[^>]*\sdisabled/.test(html);

  test('the author inside the revision period gets a working Edit control that says until when', () => {
    const html = render(access({ state: 'revision_period', can_edit: true, can_request: false, editable_until: at(12, 31, 9, 0) }));
    assert.equal(disabled(html), false);
    assert.match(html, /Edit note \(until Dec 31, 2026, 9:00 AM\)/);
  });

  test('a payload without edit_access leaves the control working (the server decides)', () => {
    assert.equal(disabled(render(undefined)), false);
    assert.match(render(undefined), /aria-label="Edit note"/);
  });

  test('the author of a locked record gets a working lock that asks for editing access', () => {
    const html = render(access());
    assert.equal(disabled(html), false);
    assert.match(html, /Locked\. Request editing access to edit this note/);
    const labelled = render(access(), 'button');
    assert.match(labelled, />Request editing access</);
    assert.equal(disabled(labelled), false);
  });

  test('a waiting request and another person\'s record are disabled, with the reason in the tooltip', () => {
    const waiting = render(access({ can_request: false, pending_request: request() }));
    assert.equal(disabled(waiting), true);
    assert.match(waiting, /Waiting for approval to edit this note/);
    const other = render(access({ state: 'not_author', is_author: false, can_request: false }));
    assert.equal(disabled(other), true);
    assert.match(other, /Only Dr\. Reyes can edit this note\./);
    const otherButton = render(access({ state: 'not_author', is_author: false, can_request: false }), 'button');
    assert.equal(disabled(otherButton), true);
    assert.match(otherButton, />Edit</);
  });
});

describe('the Editing approvals permission on the screens', () => {
  test('it is a feature key and a row of the permission screen, with the same defaults as the server', () => {
    assert.match(source('types/auth.ts'), /'record_edit_approvals'/);
    assert.match(source('hooks/usePermissions.ts'), /'record_edit_approvals'/);
    assert.ok(meta.ALL_FEATURE_KEYS.includes('record_edit_approvals'));
    const defaults = meta.TEMPLATE_DEFAULT_PERMS;
    assert.equal(defaults.OWNER.record_edit_approvals, 'edit');
    assert.equal(defaults.BRANCH_MANAGER.record_edit_approvals, 'edit');
    assert.equal(defaults.READ_ONLY.record_edit_approvals, 'view');
    for (const role of ['FRONTDESK', 'PRACTITIONER', 'FINANCE', 'CUSTOM']) {
      assert.equal(defaults[role].record_edit_approvals, 'none', role);
    }
    const row = meta.FEATURE_SECTIONS.flatMap((s) => s.keys).find((k) => k.key === 'record_edit_approvals');
    assert.equal(row.label, 'Editing approvals');
  });

  test('every starting template answers the new key (none left to fall back to "none" by accident)', () => {
    for (const [role, map] of Object.entries(meta.TEMPLATE_DEFAULT_PERMS)) {
      assert.ok(['none', 'view', 'edit'].includes(map.record_edit_approvals), role);
    }
  });

  test('Manage lists Editing Requests under Communications and gates it by its own permission', () => {
    const manage = source('features/manage/Manage.tsx');
    assert.match(manage, /id: 'editing-requests', label: 'Editing Requests'/);
    assert.match(manage, /'editing-requests': \{ feature: 'record_edit_approvals'/);
    assert.match(manage, /params\.get\('category'\)/);
  });

  test('the two new notification types are drawn: a request needs action, a decision is information', () => {
    assert.equal(notificationTypes.getCategory('EDIT_REQUEST'), 'reminder');
    assert.equal(notificationTypes.getCategory('EDIT_DECISION'), 'system');
  });
});

describe('the editors keep a final record final and ask for the reason', () => {
  test('the note editor sends the reason, keeps status final, hides Save Draft for a final note', () => {
    const editor = source('features/clinical-documentation/components/ClinicalNoteEditor.tsx');
    assert.match(editor, /status: isFinalize \|\| editingFinal \? 'finalized' : 'drafted'/);
    assert.match(editor, /if \(reasonRequired\) noteData\.amendment_reason = amendmentReason\.trim\(\)/);
    assert.match(editor, /\{mayEdit && !editingFinal && \(/);
    assert.match(editor, /editingFinal \? 'Save changes' : 'Finalize'/);
    assert.match(editor, /isEditing \? 'Edit Clinical Note' : 'Create Clinical Note'/);
  });

  test('the letter editor sends the reason only for a final letter and reloads access after a refusal', () => {
    const editor = source('features/clinical-documentation/components/ClinicalLetterEditor.tsx');
    assert.match(editor, /\.\.\.\(reasonRequired \? \{ amendment_reason: amendmentReason\.trim\(\) \} : \{\}\)/);
    assert.match(editor, /if \(isAccessRefusal\(refusal\)\) void reloadAccess\(\)/);
    assert.match(editor, /editedLetter\.status !== 'DRAFT'/);
  });

  test('the note feed and the letter viewer use the rule-aware Edit control', () => {
    assert.match(source('features/clinical-documentation/components/ClinicalNoteFeedItem.tsx'), /<RecordEditButton[\s\S]*kind="note"/);
    const viewer = source('features/clinical-documentation/components/ViewClinicalLetterModal.tsx');
    assert.match(viewer, /<RecordEditButton[\s\S]*kind="letter"/);
    assert.match(viewer, /LetterVersionHistoryModal/);
  });
});
