/**
 * Where a package's sessions went, and which package an appointment can use (client concern 8.B, 2026-12-26).
 *
 * Runs the real `src/features/patients/privatePackageSessions.ts` and `privatePackageHistory.ts` (loaded through Vite).
 * A package belongs to the patient, not to a clinical case, so the same package can serve several cases. The client's
 * example is the reference: six physiotherapy sessions, three used for a right shoulder case, one for a left knee case,
 * two still on the patient's profile.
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

const PHYSIO = 1;
const MASSAGE = 2;

const shoulder = { id: 11, title: 'Right shoulder rehabilitation', status: 'OPEN', is_archived: false };
const knee = { id: 12, title: 'Left knee rehabilitation', status: 'OPEN', is_archived: false };

const row = (id, clinicalCase, overrides = {}) => ({
  id,
  appointment: 100 + id,
  appointment_date: '2026-12-28',
  appointment_start_time: '09:00:00',
  appointment_status: 'SCHEDULED',
  appointment_status_display: 'Scheduled',
  service: PHYSIO,
  service_name: 'Physio Session',
  service_color: '#0D9488',
  practitioner_name: 'Dr. Test Practitioner',
  case: clinicalCase,
  assigned_by_name: 'Test Staff',
  assigned_at: '2026-12-26T01:00:00Z',
  ...overrides,
});

const pkg = (id, overrides = {}) => ({
  id,
  title: '6 Physiotherapy Sessions',
  status: 'ACTIVE',
  is_expired: false,
  expires_on: null,
  created_at: '2026-12-20T12:00:00Z',
  items: [{ id: id * 10, service: PHYSIO, service_name: 'Physio Session', service_color: '#0D9488', quantity: 6, used: 0, remaining: 6 }],
  ...overrides,
});

const withRemaining = (remaining, extra = {}) => ({
  items: [{ id: 1, service: PHYSIO, service_name: 'Physio Session', service_color: '#0D9488', quantity: 6, used: 6 - remaining, remaining }],
  ...extra,
});

describe('times and dates', () => {
  test('every time of day is 12-hour with AM or PM', () => {
    assert.equal(s.formatClock12('08:00:00'), '8:00 AM');
    assert.equal(s.formatClock12('08:00'), '8:00 AM');
    assert.equal(s.formatClock12('00:05:00'), '12:05 AM');
    assert.equal(s.formatClock12('12:00:00'), '12:00 PM');
    assert.equal(s.formatClock12('13:30:00'), '1:30 PM');
    assert.equal(s.formatClock12('23:59:00'), '11:59 PM');
  });

  test('a missing or malformed time gives nothing rather than a wrong time', () => {
    for (const bad of [null, undefined, '', 'soon', '24:00', '9:75', '-1:00']) {
      assert.equal(s.formatClock12(bad), '', String(bad));
    }
  });

  test('a calendar date is read as that day, whatever the time zone', () => {
    assert.equal(s.formatSessionDate('2026-12-26'), 'Dec 26, 2026');
    assert.equal(s.formatSessionDate('2027-01-01'), 'Jan 1, 2027');
  });

  test('the date and time of an appointment read together', () => {
    assert.equal(s.formatSessionWhen('2026-12-28', '09:00:00'), 'Dec 28, 2026, 9:00 AM');
    assert.equal(s.formatSessionWhen('2026-12-28', null), 'Dec 28, 2026');
  });
});

describe('sessions by clinical case', () => {
  test("the client's example: three for the right shoulder, one for the left knee", () => {
    const rows = [row(1, shoulder), row(2, shoulder), row(3, knee), row(4, shoulder)];
    const groups = s.groupSessionsByCase(rows);
    assert.deepEqual(
      groups.map((g) => [g.title, g.sessions]),
      [['Right shoulder rehabilitation', 3], ['Left knee rehabilitation', 1]],
    );
  });

  test('sessions with no clinical case are counted last, whatever their number', () => {
    const rows = [row(1, null), row(2, null), row(3, null), row(4, knee)];
    const groups = s.groupSessionsByCase(rows);
    assert.deepEqual(groups.map((g) => g.title), ['Left knee rehabilitation', s.NO_CASE_LABEL]);
    assert.equal(groups[1].caseId, null);
    assert.equal(groups[1].sessions, 3);
  });

  test('a discharged or archived case is marked closed; its sessions are still counted', () => {
    const discharged = { ...shoulder, status: 'DISCHARGED' };
    const archived = { ...knee, is_archived: true };
    const groups = s.groupSessionsByCase([row(1, discharged), row(2, archived), row(3, null)]);
    assert.deepEqual(groups.map((g) => [g.title, g.isClosed]), [
      ['Right shoulder rehabilitation', true],
      ['Left knee rehabilitation', true],
      [s.NO_CASE_LABEL, false],
    ]);
  });

  test('an open case is not marked closed', () => {
    assert.equal(s.groupSessionsByCase([row(1, shoulder)])[0].isClosed, false);
  });

  test('nothing used gives nothing to group', () => {
    assert.deepEqual(s.groupSessionsByCase([]), []);
  });
});

describe('which package an appointment can use', () => {
  test('a package that includes the service and has a session left can be used', () => {
    const choices = s.choosePackagesFor([pkg(1)], PHYSIO);
    assert.deepEqual(choices.eligible.map((p) => p.id), [1]);
    assert.deepEqual([choices.expired, choices.usedUp, choices.notIncluded], [0, 0, 0]);
  });

  test('a service the package does not include cannot use it (point 5)', () => {
    const choices = s.choosePackagesFor([pkg(1)], MASSAGE);
    assert.equal(choices.eligible.length, 0);
    assert.equal(choices.notIncluded, 1);
  });

  test('an appointment with no service cannot use any package', () => {
    for (const none of [null, undefined]) {
      const choices = s.choosePackagesFor([pkg(1), pkg(2)], none);
      assert.equal(choices.eligible.length, 0);
      assert.equal(choices.notIncluded, 2);
    }
  });

  test('an expired package is not offered, and is counted as expired', () => {
    const choices = s.choosePackagesFor([pkg(1, { is_expired: true, expires_on: '2026-12-01' })], PHYSIO);
    assert.equal(choices.eligible.length, 0);
    assert.equal(choices.expired, 1);
  });

  test('a package with no session left for the service is not offered, and is counted as used up', () => {
    const choices = s.choosePackagesFor([pkg(1, withRemaining(0))], PHYSIO);
    assert.equal(choices.eligible.length, 0);
    assert.equal(choices.usedUp, 1);
  });

  test('a completed or cancelled package is left out of every count', () => {
    const choices = s.choosePackagesFor([pkg(1, { status: 'COMPLETED' }), pkg(2, { status: 'CANCELLED' })], PHYSIO);
    assert.deepEqual([choices.eligible.length, choices.expired, choices.usedUp, choices.notIncluded], [0, 0, 0, 0]);
  });

  test('two purchases of the same package are both offered, the older one first (point 2)', () => {
    const newer = pkg(7, { created_at: '2026-12-26T12:00:00Z' });
    const older = pkg(5, { created_at: '2026-12-20T12:00:00Z' });
    const choices = s.choosePackagesFor([newer, older], PHYSIO);
    assert.deepEqual(choices.eligible.map((p) => p.id), [5, 7]);
  });

  test('purchases made at the same moment keep a stable order', () => {
    const at = '2026-12-20T12:00:00Z';
    const choices = s.choosePackagesFor([pkg(9, { created_at: at }), pkg(8, { created_at: at })], PHYSIO);
    assert.deepEqual(choices.eligible.map((p) => p.id), [8, 9]);
  });

  test('each package is judged on its own', () => {
    const choices = s.choosePackagesFor(
      [pkg(1, withRemaining(0)), pkg(2, { is_expired: true }), pkg(3), pkg(4, { items: [] })],
      PHYSIO,
    );
    assert.deepEqual(choices.eligible.map((p) => p.id), [3]);
    assert.deepEqual([choices.usedUp, choices.expired, choices.notIncluded], [1, 1, 1]);
  });
});

describe('telling two purchases apart', () => {
  test('two purchases of the same package get different labels', () => {
    const first = pkg(5, { created_at: '2026-12-20T12:00:00Z' });
    const second = pkg(7, { created_at: '2026-12-26T12:00:00Z' });
    const a = s.packageChoiceLabel(first, PHYSIO);
    const b = s.packageChoiceLabel(second, PHYSIO);
    assert.notEqual(a, b);
    assert.match(a, /bought Dec 20, 2026/);
    assert.match(b, /bought Dec 26, 2026/);
  });

  test('the label names the package, the sessions left and the service', () => {
    assert.equal(
      s.packageChoiceLabel(pkg(1), PHYSIO),
      '6 Physiotherapy Sessions · bought Dec 20, 2026 — 6 sessions left for Physio Session',
    );
  });

  test('one session left is singular', () => {
    assert.match(s.packageChoiceLabel(pkg(1, withRemaining(1)), PHYSIO), /— 1 session left for Physio Session$/);
  });

  test('two purchases made on the same day are told apart by their invoice numbers', () => {
    const sameDay = '2026-12-26T12:00:00Z';
    const first = pkg(5, { created_at: sameDay, invoice_number: 'INV-20261226-0001' });
    const second = pkg(6, { created_at: sameDay, invoice_number: 'INV-20261226-0002' });
    const a = s.packageChoiceLabel(first, PHYSIO);
    const b = s.packageChoiceLabel(second, PHYSIO);
    assert.notEqual(a, b);
    assert.equal(a, '6 Physiotherapy Sessions · INV-20261226-0001 · bought Dec 26, 2026 — 6 sessions left for Physio Session');
    assert.match(b, /INV-20261226-0002/);
  });

  test('a free package has no invoice number, so only the day is shown', () => {
    assert.deepEqual(s.purchaseDetails(pkg(1, { invoice_number: null })), ['bought Dec 20, 2026']);
    assert.deepEqual(s.purchaseDetails(pkg(1, { invoice_number: 'INV-1' })), ['INV-1', 'bought Dec 20, 2026']);
  });

  test('a package that expires says until when', () => {
    assert.match(s.packageChoiceLabel(pkg(1, { expires_on: '2027-01-20' }), PHYSIO), /· valid until Jan 20, 2027 —/);
  });

  test('a missing service does not break the label', () => {
    assert.match(s.packageChoiceLabel(pkg(1), null), /— 0 sessions left for this service$/);
  });
});

describe('why no package can be used', () => {
  const none = { eligible: [], expired: 0, usedUp: 0, notIncluded: 0 };

  test('a service no package includes', () => {
    assert.equal(
      s.noPackageMessage({ ...none, notIncluded: 1 }, 'Massage'),
      "None of this patient's active packages can be used for Massage: one does not include it.",
    );
  });

  test('every reason is named, with its count', () => {
    assert.equal(
      s.noPackageMessage({ ...none, usedUp: 1, expired: 2, notIncluded: 3 }, 'Physio Session'),
      "None of this patient's active packages can be used for Physio Session: " +
        'one has no session left for it; 2 have expired; 3 do not include it.',
    );
  });

  test('a missing service name still reads naturally', () => {
    assert.match(s.noPackageMessage({ ...none, usedUp: 1 }, null), /used for this service: one has no session left for it\.$/);
  });

  test('no active package at all says so', () => {
    assert.equal(s.noPackageMessage(none, 'Physio Session'), 'This patient has no active package.');
  });
});

describe('the history of an appointment added to a package', () => {
  const assigned = (changes, appointment = 142) => ({
    id: 1, action: 'APPOINTMENT_ASSIGNED', action_display: 'Appointment Assigned', user: 1, user_name: 'Test Owner',
    appointment, changes, reason: '', created_at: '2026-12-26T01:00:00Z',
  });

  test('a new entry names the appointment, its time and its clinical case', () => {
    const lines = history.describeHistoryEntry(assigned({
      service: 'Physio Session', session: '1 of 6',
      appointment_date: '2026-12-28', appointment_time: '09:00', case: { id: 11, title: 'Right shoulder rehabilitation' },
    }));
    assert.deepEqual(lines, [
      'Appointment #142 on December 28, 2026, 9:00 AM assigned (Physio Session, session 1 of 6).',
      'Clinical case: Right shoulder rehabilitation.',
    ]);
  });

  test('an appointment with no case says so', () => {
    const lines = history.describeHistoryEntry(assigned({
      service: 'Physio Session', session: '2 of 6', appointment_date: '2026-12-28', appointment_time: '15:30', case: null,
    }));
    assert.deepEqual(lines, [
      'Appointment #142 on December 28, 2026, 3:30 PM assigned (Physio Session, session 2 of 6).',
      'No clinical case.',
    ]);
  });

  test('an entry from before the case was recorded keeps its old wording and invents no case', () => {
    const lines = history.describeHistoryEntry(assigned({ service: 'Physio Session', session: '1 of 6' }));
    assert.deepEqual(lines, ['Appointment #142 assigned (Physio Session, session 1 of 6).']);
  });

  test('removing an appointment records the same facts', () => {
    const lines = history.describeHistoryEntry({
      ...assigned({
        service: 'Physio Session', appointment_date: '2026-12-28', appointment_time: '09:00', case: { id: 12, title: 'Left knee rehabilitation' },
      }),
      action: 'APPOINTMENT_UNASSIGNED',
    });
    assert.deepEqual(lines, [
      'Appointment #142 on December 28, 2026, 9:00 AM removed from the package (Physio Session).',
      'Clinical case: Left knee rehabilitation.',
    ]);
  });

  test('a time of day is never shown in 24-hour form', () => {
    const lines = history.describeHistoryEntry(assigned({ appointment_date: '2026-12-28', appointment_time: '17:45', case: null }));
    assert.ok(lines[0].includes('5:45 PM'), lines[0]);
    assert.ok(!lines.join(' ').includes('17:45'));
  });
});
