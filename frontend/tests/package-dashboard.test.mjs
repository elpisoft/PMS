/**
 * The patient package dashboard (client concern 8.F, 2026-12-27).
 *
 * Runs the real `src/features/patients/privatePackageDashboard.ts`, plus the helpers it sits beside:
 * `privatePackageHistory.ts`, `privatePackagePayments.ts` and `privatePackageSessions.ts` (loaded through Vite).
 *
 * The server works out every number and decides who is sent the money (a Practitioner or a read-only user gets a package
 * reply with `money_visible: false` and none of the price, invoice, payment status or amounts). These helpers only word
 * what the server sends, so what must hold here is: the per-service allocations read right, a clinician's package (with
 * no money in it) never produces "₱0.00", "NaN" or "undefined" anywhere, the history chips sort every entry into one
 * place, and the lists are read again whenever something that changes them changes.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the window itself is checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let d;
let history;
let pay;
let sessions;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  d = await server.ssrLoadModule('/src/features/patients/privatePackageDashboard.ts');
  history = await server.ssrLoadModule('/src/features/patients/privatePackageHistory.ts');
  pay = await server.ssrLoadModule('/src/features/patients/privatePackagePayments.ts');
  sessions = await server.ssrLoadModule('/src/features/patients/privatePackageSessions.ts');
});

after(async () => {
  await server.close();
});

// The client's own example: one initial assessment, six treatments, one reassessment, part-way through.
const items = [
  { id: 1, service: 11, service_name: 'Initial Assessment', service_color: '#2563EB', quantity: 1, used: 1, completed: 1, booked: 0, remaining: 0 },
  { id: 2, service: 12, service_name: 'Treatment', service_color: '', quantity: 6, used: 3, completed: 2, booked: 1, remaining: 3 },
  { id: 3, service: 13, service_name: 'Reassessment', service_color: '#16A34A', quantity: 1, used: 0, completed: 0, booked: 0, remaining: 1 },
];

/** The package as the server sends it to someone who may see the money. */
const full = (overrides = {}) => ({
  id: 7,
  patient: 3,
  patient_name: 'Juan Dela Cruz',
  title: 'Neurological Rehabilitation',
  money_visible: true,
  price: '8000.00',
  notes: '',
  status: 'ACTIVE',
  package_status: 'ACTIVE',
  payment_status: 'PARTIALLY_PAID',
  outstanding_amount: '5000.00',
  refunded_amount: '0.00',
  payment_block_reason: null,
  items,
  total_sessions: 8,
  used_sessions: 4,
  completed_sessions: 3,
  booked_sessions: 1,
  remaining_sessions: 4,
  expires_on: '2027-01-26',
  is_expired: false,
  invoice: 41,
  invoice_number: 'INV-0041',
  invoice_status: 'DRAFT',
  invoice_total: '8000.00',
  invoice_amount_paid: '3000.00',
  invoice_balance_due: '5000.00',
  created_at: '2026-12-27T12:00:00Z',
  updated_at: '2026-12-27T12:30:00Z',
  ...overrides,
});

/** The same package as a clinician receives it: the server leaves out every money field. */
const clinician = (overrides = {}) => {
  const row = full({ money_visible: false, ...overrides });
  for (const key of [
    'price', 'invoice', 'invoice_number', 'invoice_status', 'invoice_total', 'invoice_amount_paid',
    'invoice_balance_due', 'payment_status', 'outstanding_amount', 'refunded_amount',
  ]) {
    delete row[key];
  }
  return row;
};

const entry = (action, changes = {}, extra = {}) => ({
  id: 1, action, action_display: action, user: 1, user_name: 'Test User', appointment: null, changes, reason: '',
  created_at: '2026-12-27T01:00:00Z', ...extra,
});

describe('who is shown the money', () => {
  test('a package sent with the money shows it', () => {
    assert.equal(d.showsMoney(full()), true);
  });

  test('a package the server marked as having no money for this person does not', () => {
    assert.equal(d.showsMoney(clinician()), false);
  });

  test('a reply from a server that predates the flag still carries the money, so it is shown', () => {
    const older = full();
    delete older.money_visible;
    assert.equal(d.showsMoney(older), true);
  });

  test('the note a clinician sees where the payment panel would be names no amount and no role it should not', () => {
    assert.match(d.MONEY_HIDDEN_NOTE, /not shown to your role/);
    assert.doesNotMatch(d.MONEY_HIDDEN_NOTE, /₱|Admin/);
  });
});

describe('the purchase date and the expiry', () => {
  test('the purchase date is labelled', () => {
    assert.equal(d.purchasedLine(full()), 'Purchased Dec 27, 2026');
  });

  test('a package with an expiry says until when it is valid', () => {
    assert.equal(d.validityLine(full()), 'Valid until Jan 26, 2027');
  });

  test('an expired package says it expired', () => {
    assert.equal(d.validityLine(full({ expires_on: '2026-12-01', is_expired: true })), 'Expired Dec 1, 2026');
  });

  test('a package that does not expire says so', () => {
    assert.equal(d.validityLine(full({ expires_on: null })), 'No expiry date');
  });
});

describe("the services and each one's own sessions", () => {
  let rows;
  before(() => {
    rows = d.serviceRows(full());
  });

  test('there is one row per service, in the order the package lists them', () => {
    assert.deepEqual(rows.map((r) => r.name), ['Initial Assessment', 'Treatment', 'Reassessment']);
  });

  test('each row carries its own allocation, completed, booked and remaining', () => {
    assert.deepEqual(
      rows.map((r) => [r.allocated, r.completed, r.booked, r.remaining]),
      [[1, 1, 0, 0], [6, 2, 1, 3], [1, 0, 0, 1]],
    );
  });

  test('the headline says how many are left of how many', () => {
    assert.deepEqual(rows.map((r) => r.headline), ['0 left of 1', '3 left of 6', '1 left of 1']);
  });

  test('the detail says what is completed, and what is booked only when something is', () => {
    assert.deepEqual(rows.map((r) => r.detail), ['1 completed', '2 completed · 1 booked', '0 completed']);
  });

  test("the bar widths add up to the service's own share, never more than the whole", () => {
    for (const row of rows) {
      assert.ok(row.completedPct >= 0 && row.bookedPct >= 0 && row.completedPct + row.bookedPct <= 100 + 1e-9, row.name);
    }
    assert.ok(Math.abs(rows[1].completedPct - (2 / 6) * 100) < 1e-9);
    assert.ok(Math.abs(rows[1].bookedPct - (1 / 6) * 100) < 1e-9);
  });

  test('a service with no colour gets the default one', () => {
    assert.equal(rows[1].color, '#0D9488');
    assert.equal(rows[0].color, '#2563EB');
  });

  test('a package with no services gives no rows', () => {
    assert.deepEqual(d.serviceRows({ items: [] }), []);
  });
});

describe('the history chips', () => {
  const everyAction = [
    'CREATED', 'UPDATED', 'STATUS_CHANGED', 'APPOINTMENT_ASSIGNED', 'APPOINTMENT_UNASSIGNED', 'SESSION_USED',
    'SESSION_RESTORED', 'SESSION_RELEASED', 'PAYMENT_RECORDED', 'REFUND_ISSUED', 'BALANCE_ADJUSTED',
  ];

  test('every kind of entry belongs to exactly one chip', () => {
    assert.deepEqual(
      everyAction.map((action) => [action, d.historyCategory(action)]),
      [
        ['CREATED', 'CHANGES'], ['UPDATED', 'CHANGES'], ['STATUS_CHANGED', 'CHANGES'],
        ['APPOINTMENT_ASSIGNED', 'SESSIONS'], ['APPOINTMENT_UNASSIGNED', 'SESSIONS'], ['SESSION_USED', 'SESSIONS'],
        ['SESSION_RESTORED', 'SESSIONS'], ['SESSION_RELEASED', 'SESSIONS'],
        ['PAYMENT_RECORDED', 'PAYMENTS'], ['REFUND_ISSUED', 'PAYMENTS'], ['BALANCE_ADJUSTED', 'PAYMENTS'],
      ],
    );
  });

  test('an entry kind the screen has not heard of is a change, not lost', () => {
    assert.equal(d.historyCategory('SOMETHING_NEW'), 'CHANGES');
  });

  test('the payments chip is offered only to a person who is sent the money entries', () => {
    assert.deepEqual(d.historyFilters(true), ['ALL', 'SESSIONS', 'PAYMENTS', 'CHANGES']);
    assert.deepEqual(d.historyFilters(false), ['ALL', 'SESSIONS', 'CHANGES']);
  });

  const entries = everyAction.map((action, i) => entry(action, {}, { id: i + 1 }));

  test('each chip shows its own entries and All shows every one', () => {
    assert.equal(d.filterHistory(entries, 'ALL').length, 11);
    assert.deepEqual(d.filterHistory(entries, 'SESSIONS').map((e) => e.action), [
      'APPOINTMENT_ASSIGNED', 'APPOINTMENT_UNASSIGNED', 'SESSION_USED', 'SESSION_RESTORED', 'SESSION_RELEASED',
    ]);
    assert.deepEqual(d.filterHistory(entries, 'PAYMENTS').map((e) => e.action), ['PAYMENT_RECORDED', 'REFUND_ISSUED', 'BALANCE_ADJUSTED']);
    assert.deepEqual(d.filterHistory(entries, 'CHANGES').map((e) => e.action), ['CREATED', 'UPDATED', 'STATUS_CHANGED']);
  });

  test('the counts on the chips add up to All', () => {
    const counts = d.historyCounts(entries);
    assert.deepEqual(counts, { ALL: 11, SESSIONS: 5, PAYMENTS: 3, CHANGES: 3 });
    assert.equal(counts.SESSIONS + counts.PAYMENTS + counts.CHANGES, counts.ALL);
  });

  test("a clinician's history (no money entries) counts zero payments and the rest still adds up", () => {
    const received = entries.filter((e) => d.historyCategory(e.action) !== 'PAYMENTS');
    const counts = d.historyCounts(received);
    assert.deepEqual(counts, { ALL: 8, SESSIONS: 5, PAYMENTS: 0, CHANGES: 3 });
  });

  test('every chip has its own sentence for when it is empty', () => {
    const sentences = ['ALL', 'SESSIONS', 'PAYMENTS', 'CHANGES'].map(d.emptyHistoryText);
    assert.equal(new Set(sentences).size, 4);
    for (const text of sentences) assert.ok(text.length > 10);
  });

  test('the chip names read as words', () => {
    assert.deepEqual(d.HISTORY_FILTER_LABEL, { ALL: 'All', SESSIONS: 'Sessions', PAYMENTS: 'Payments', CHANGES: 'Changes' });
  });
});

describe('a clinician package never reads as money or as broken', () => {
  const pkg = clinician();

  test('the page and the window can say its status and sessions with no money in the reply', () => {
    assert.equal(pay.packageStatusOf(pkg), 'ACTIVE');
    assert.equal(sessions.tallyLine(sessions.packageTally(pkg)), '3 completed · 1 booked of 8');
    assert.equal(d.purchasedLine(pkg), 'Purchased Dec 27, 2026');
    assert.equal(d.validityLine(pkg), 'Valid until Jan 26, 2027');
  });

  test('a package waiting for payment says why, in words that carry no amount', () => {
    const held = clinician({
      package_status: 'PENDING',
      payment_block_reason: 'This package must be fully paid before it can be used. Record the payment, then add the appointment again.',
    });
    const hint = pay.packageStatusHint(held);
    assert.match(hint, /must be fully paid/);
    assert.doesNotMatch(hint, /₱|\d/);
  });

  test('the picker label of a package with no invoice shows the purchase day and no money', () => {
    const label = sessions.packageChoiceLabel(pkg, 12);
    assert.match(label, /Neurological Rehabilitation · bought Dec 27, 2026/);
    assert.doesNotMatch(label, /₱|undefined|null|NaN/);
  });

  test('the sessions picker still works for a clinician: the service is found and sessions are left', () => {
    const choices = sessions.choosePackagesFor([pkg], 12);
    assert.equal(choices.eligible.length, 1);
  });

  test('every line built from a clinician package is free of the signs of a missing number', () => {
    const lines = [
      ...d.serviceRows(pkg).flatMap((row) => [row.headline, row.detail]),
      d.purchasedLine(pkg),
      d.validityLine(pkg),
      sessions.tallyLine(sessions.packageTally(pkg)),
      ...sessions.purchaseDetails(pkg),
    ];
    for (const line of lines) assert.doesNotMatch(line, /undefined|NaN|null|₱/, line);
  });
});

describe('the history text of an entry with no price', () => {
  test('a package created for someone who may not see the price says it was created, with no price', () => {
    const lines = history.describeHistoryEntry(entry('CREATED', { title: 'Neurological Rehabilitation' }));
    assert.equal(lines[0], 'Package "Neurological Rehabilitation" created.');
  });

  test('the same entry with the price still says it', () => {
    const lines = history.describeHistoryEntry(entry('CREATED', { title: 'Neurological Rehabilitation', price: '8000.00' }));
    assert.equal(lines[0], 'Package "Neurological Rehabilitation" created at ₱8,000.00.');
  });
});

describe('when the lists are read again', () => {
  const base = full();

  test('the same package gives the same stamp, so nothing is read again for nothing', () => {
    assert.equal(d.activityStamp(base), d.activityStamp(full()));
  });

  test('an edit, a completed visit, a booked visit, a payment, a refund or a lowered balance each change it', () => {
    const stamps = new Set([
      d.activityStamp(base),
      d.activityStamp(full({ updated_at: '2026-12-27T13:00:00Z' })),
      d.activityStamp(full({ completed_sessions: 4, booked_sessions: 0 })),
      d.activityStamp(full({ booked_sessions: 2 })),
      d.activityStamp(full({ invoice_amount_paid: '4000.00' })),
      d.activityStamp(full({ outstanding_amount: '4000.00' })),
      d.activityStamp(full({ refunded_amount: '500.00' })),
    ]);
    assert.equal(stamps.size, 7);
  });

  test("a clinician's package has a stamp too, from the session numbers and the edit time alone", () => {
    const stamp = d.activityStamp(clinician());
    assert.doesNotMatch(stamp, /undefined|NaN/);
    assert.notEqual(stamp, d.activityStamp(clinician({ completed_sessions: 4 })));
  });
});

describe('the two tabs', () => {
  test('they are the sessions and the edit history, in that order', () => {
    assert.deepEqual(d.DASHBOARD_TABS.map((t) => t.label), ['Sessions', 'Edit History']);
  });

  test('the arrow keys move between them and wrap around', () => {
    assert.equal(d.nextTab('sessions', 'ArrowRight'), 'history');
    assert.equal(d.nextTab('history', 'ArrowRight'), 'sessions');
    assert.equal(d.nextTab('sessions', 'ArrowLeft'), 'history');
    assert.equal(d.nextTab('history', 'ArrowLeft'), 'sessions');
  });
});
