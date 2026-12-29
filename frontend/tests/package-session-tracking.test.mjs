/**
 * How a package session reads on screen: booked, completed, remaining (client concern 8.D, 2026-12-26).
 *
 * Runs the real `src/features/patients/privatePackageSessions.ts` and `privatePackageHistory.ts` (loaded through Vite).
 * A session is *booked* from the moment an appointment is added to a package and *completed* only when that appointment
 * is marked Completed. The server decides every rule; these helpers only word it, so the words must never say a session
 * is used while it is only held, and must never show a time in 24-hour form.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let s;
let history;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  s = await server.ssrLoadModule('/src/features/patients/privatePackageSessions.ts');
  history = await server.ssrLoadModule('/src/features/patients/privatePackageHistory.ts');
});

after(async () => {
  await server.close();
});

const pkg = (completed, booked, total = 6) => ({
  total_sessions: total,
  completed_sessions: completed,
  booked_sessions: booked,
  remaining_sessions: total - completed - booked,
});

describe('purchased, completed, booked and remaining', () => {
  test('the four numbers come straight from the package', () => {
    assert.deepEqual(s.packageTally(pkg(2, 1)), { purchased: 6, completed: 2, booked: 1, remaining: 3 });
  });

  test('remaining is purchased minus completed minus booked', () => {
    const tally = s.packageTally(pkg(2, 1));
    assert.equal(tally.purchased - tally.completed - tally.booked, tally.remaining);
  });

  test('the line under "remaining" names completed and booked', () => {
    assert.equal(s.tallyLine(s.packageTally(pkg(2, 1))), '2 completed · 1 booked of 6');
  });

  test('nothing booked leaves the booked part out', () => {
    assert.equal(s.tallyLine(s.packageTally(pkg(2, 0))), '2 completed of 6');
  });

  test('a package nobody has used says 0 completed', () => {
    assert.equal(s.tallyLine(s.packageTally(pkg(0, 0))), '0 completed of 6');
  });

  test('one service of a package reads completed, then booked when there is one', () => {
    assert.equal(s.itemLine({ completed: 2, booked: 1, quantity: 6 }), '2/6 completed · 1 booked');
    assert.equal(s.itemLine({ completed: 2, booked: 0, quantity: 6 }), '2/6 completed');
  });

  test('the progress bar has a completed part and a booked part', () => {
    const bar = s.progressSegments(s.packageTally(pkg(3, 1, 8)));
    assert.equal(bar.completedPct, 37.5);
    assert.equal(bar.bookedPct, 12.5);
  });

  test('the two parts never add up to more than the whole bar', () => {
    const bar = s.progressSegments({ purchased: 4, completed: 3, booked: 5, remaining: -4 });
    assert.ok(bar.completedPct + bar.bookedPct <= 100);
  });

  test('a package with no sessions draws an empty bar, not a broken one', () => {
    assert.deepEqual(s.progressSegments({ purchased: 0, completed: 0, booked: 0, remaining: 0 }), { completedPct: 0, bookedPct: 0 });
  });
});

describe('a row of the sessions window', () => {
  test('a completed appointment is Completed', () => {
    const badge = s.sessionBadge({ session_state: 'COMPLETED', is_overdue: false });
    assert.equal(badge.label, 'Completed');
    assert.equal(badge.tone, 'done');
  });

  test('a booked appointment is Booked and says it is not used yet', () => {
    const badge = s.sessionBadge({ session_state: 'BOOKED', is_overdue: false });
    assert.equal(badge.label, 'Booked');
    assert.equal(badge.tone, 'held');
    assert.match(badge.hint, /used when the appointment is marked Completed/);
  });

  test('a booked appointment whose date has passed is flagged and asks staff to mark it', () => {
    const badge = s.sessionBadge({ session_state: 'BOOKED', is_overdue: true });
    assert.equal(badge.label, 'Booked, overdue');
    assert.equal(badge.tone, 'late');
    assert.match(badge.hint, /Completed or Cancelled/);
  });

  test('a no-show the clinic counts is shown as used', () => {
    const badge = s.sessionBadge({ session_state: 'NO_SHOW', is_overdue: false });
    assert.equal(badge.label, 'No-show, used');
    assert.equal(badge.tone, 'counted');
  });

  test('a completed session is never called overdue, whatever the flag says', () => {
    assert.equal(s.sessionBadge({ session_state: 'COMPLETED', is_overdue: true }).label, 'Completed');
  });
});

describe('what the appointment screen says about its session', () => {
  const states = ['BOOKED', 'COMPLETED', 'NO_SHOW_USED', 'NO_SHOW_RETURNED', 'CANCELLED'];

  test('every state the server reports has wording', () => {
    for (const state of states) {
      const copy = s.appointmentSessionCopy(state);
      assert.ok(copy && copy.title && copy.detail, state);
    }
  });

  test('an appointment in no package has none', () => {
    assert.equal(s.appointmentSessionCopy(null), null);
    assert.equal(s.appointmentSessionCopy(undefined), null);
  });

  test('a booked appointment is not described as used', () => {
    const copy = s.appointmentSessionCopy('BOOKED');
    assert.doesNotMatch(copy.title, /^Used/);
    assert.match(copy.detail, /used when the appointment is marked Completed/);
  });

  test('a completed appointment says how to undo a mistake', () => {
    assert.match(s.appointmentSessionCopy('COMPLETED').detail, /marked Completed by mistake/);
  });

  test('a no-show says which rule applied', () => {
    assert.match(s.appointmentSessionCopy('NO_SHOW_USED').title, /used/);
    assert.match(s.appointmentSessionCopy('NO_SHOW_RETURNED').title, /given back/);
  });

  test('a cancelled appointment says the session was given back', () => {
    assert.match(s.appointmentSessionCopy('CANCELLED').title, /given back/);
  });

  test('the question before taking an appointment out of its package names the session it returns', () => {
    assert.match(s.removeFromPackageQuestion('BOOKED'), /held for it goes back/);
    assert.match(s.removeFromPackageQuestion('COMPLETED'), /it used goes back/);
    assert.match(s.removeFromPackageQuestion('NO_SHOW_USED'), /it used goes back/);
    assert.equal(s.removeFromPackageQuestion('CANCELLED'), 'Remove this appointment from the package?');
    assert.equal(s.removeFromPackageQuestion(null), 'Remove this appointment from the package?');
  });
});

describe('the clinic no-show rule', () => {
  test('there are two choices, and using a session is first (the default)', () => {
    assert.deepEqual(s.NO_SHOW_POLICY_OPTIONS.map((o) => o.value), ['COUNTS', 'RETURNS']);
  });

  test('each choice says in plain words what it does', () => {
    for (const option of s.NO_SHOW_POLICY_OPTIONS) {
      assert.ok(option.label.startsWith('A no-show'), option.value);
      assert.ok(option.description.length > 20, option.value);
    }
  });
});

describe('appointment status names', () => {
  test('known statuses read as words', () => {
    assert.equal(s.appointmentStatusLabel('CHECKED_IN'), 'Checked in');
    assert.equal(s.appointmentStatusLabel('NO_SHOW'), 'No-show');
    assert.equal(s.appointmentStatusLabel('DNA'), 'Did not arrive');
    assert.equal(s.appointmentStatusLabel('DELETED'), 'Deleted');
  });

  test('an unknown status is shown as it is rather than hidden', () => {
    assert.equal(s.appointmentStatusLabel('SOMETHING_NEW'), 'SOMETHING_NEW');
  });
});

describe('the history of a session', () => {
  const entry = (action, changes, overrides = {}) => ({
    id: 1,
    action,
    action_display: action,
    user: 7,
    user_name: 'Test Staff',
    appointment: 41,
    changes,
    reason: '',
    created_at: '2026-12-26T10:00:00Z',
    ...overrides,
  });

  const when = { appointment_date: '2026-12-28', appointment_time: '15:30', case: { id: 1, title: 'Right shoulder rehabilitation' } };

  test('a used session names the appointment, the status change and the case', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSION_USED', { service: 'Physio Session', status: { from: 'IN_PROGRESS', to: 'COMPLETED' }, ...when }),
    );
    assert.deepEqual(lines, [
      'Appointment #41 on December 28, 2026, 3:30 PM: session used (Physio Session).',
      'Appointment status: In progress → Completed.',
      'Clinical case: Right shoulder rehabilitation.',
    ]);
  });

  test('a restored session says so', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSION_RESTORED', { service: 'Physio Session', status: { from: 'COMPLETED', to: 'SCHEDULED' }, ...when }),
    );
    assert.equal(lines[0], 'Appointment #41 on December 28, 2026, 3:30 PM: session restored (Physio Session).');
    assert.equal(lines[1], 'Appointment status: Completed → Scheduled.');
  });

  test('a released booking says the booked session is free', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSION_RELEASED', { service: 'Physio Session', status: { from: 'SCHEDULED', to: 'CANCELLED' }, ...when }),
    );
    assert.match(lines[0], /booked session released/);
    assert.equal(lines[1], 'Appointment status: Scheduled → Cancelled.');
  });

  test('a no-show names the clinic rule that was applied', () => {
    const counted = history.describeHistoryEntry(
      entry('SESSION_USED', { status: { from: 'SCHEDULED', to: 'NO_SHOW' }, no_show_rule: 'COUNTS', ...when }),
    );
    const returned = history.describeHistoryEntry(
      entry('SESSION_RELEASED', { status: { from: 'SCHEDULED', to: 'NO_SHOW' }, no_show_rule: 'RETURNS', ...when }),
    );
    assert.ok(counted.includes('Clinic rule: a no-show uses a session.'));
    assert.ok(returned.includes('Clinic rule: a no-show gives the session back.'));
  });

  test('a deleted appointment has no number but keeps its date and time', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSION_RESTORED', { status: { from: 'COMPLETED', to: 'DELETED' }, ...when }, { appointment: null }),
    );
    assert.equal(lines[0], 'Appointment on December 28, 2026, 3:30 PM: session restored.');
    assert.equal(lines[1], 'Appointment status: Completed → Deleted.');
  });

  test('an appointment already Completed when it was added says so', () => {
    const lines = history.describeHistoryEntry(entry('SESSION_USED', { status: { from: null, to: 'COMPLETED' }, ...when }));
    assert.ok(lines.includes('Appointment status when added: Completed.'));
  });

  test('an appointment taken out of the package says what it was', () => {
    const lines = history.describeHistoryEntry(entry('SESSION_RESTORED', { status: { from: 'COMPLETED', to: null }, ...when }));
    assert.ok(lines.includes('Appointment status when removed: Completed.'));
  });

  test('no time of day is ever shown in 24-hour form', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSION_USED', { status: { from: 'SCHEDULED', to: 'COMPLETED' }, ...when, appointment_time: '23:05' }),
    );
    const text = lines.join(' ');
    assert.match(text, /11:05 PM/);
    assert.doesNotMatch(text, /23:05/);
  });

  test('earlier kinds of entry read exactly as before', () => {
    const lines = history.describeHistoryEntry(
      entry('APPOINTMENT_ASSIGNED', { service: 'Physio Session', session: '1 of 6', ...when }),
    );
    assert.equal(lines[0], 'Appointment #41 on December 28, 2026, 3:30 PM assigned (Physio Session, session 1 of 6).');
  });
});
