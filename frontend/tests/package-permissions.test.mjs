/**
 * Package roles, what the Edit window sends, and Adjust sessions (client concern 8.G, 2026-12-28).
 *
 * Runs the real `src/features/patients/privatePackageRights.ts` (loaded through Vite), plus the history and template helpers
 * that changed with it. The server is the real gate (apps/patients/services/package_access.py); these helpers only decide
 * which buttons and fields a person is shown and what a save sends, so what must hold here is:
 *   - each of the six roles gets exactly the rights of the client's table (and the role lists match the server's);
 *   - the Edit window sends only the fields the person may change AND that changed, and never the services;
 *   - Adjust sessions refuses, before saving, everything the server would refuse: a missing or too-long reason, nothing
 *     changed, a number below what is used or booked, a used service removed, a duplicate;
 *   - a session adjustment reads clearly in the history and sits with the session entries;
 *   - a clinic package without a price (a Practitioner is not sent it) never produces "NaN", "undefined" or "₱0.00".
 *
 * Run from `frontend/`: `npm test`. No browser involved; the windows themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let r;
let history;
let dash;
let tpl;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  r = await server.ssrLoadModule('/src/features/patients/privatePackageRights.ts');
  history = await server.ssrLoadModule('/src/features/patients/privatePackageHistory.ts');
  dash = await server.ssrLoadModule('/src/features/patients/privatePackageDashboard.ts');
  tpl = await server.ssrLoadModule('/src/features/patients/packageTemplates.helpers.ts');
});

after(async () => {
  await server.close();
});

const user = (role, roles = [role]) => ({ role, roles });
const ROLES = ['OWNER', 'BRANCH_MANAGER', 'STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY'];

// The client's table, as decided on 2026-12-28 (Owner: everything; Branch Manager: name and status; front desk: notes only).
const EXPECTED = {
  OWNER: { write: true, details: true, price: true, sessions: true },
  BRANCH_MANAGER: { write: true, details: true, price: false, sessions: false },
  STAFF: { write: true, details: false, price: false, sessions: false },
  PRACTITIONER: { write: false, details: false, price: false, sessions: false },
  FINANCE: { write: false, details: false, price: false, sessions: false },
  READ_ONLY: { write: false, details: false, price: false, sessions: false },
};

// ── Who may do what ──────────────────────────────────────────────────────────

describe('who may do what with a package', () => {
  test('each role gets exactly the rights of the client table', () => {
    for (const role of ROLES) {
      const want = EXPECTED[role];
      assert.equal(r.canManagePrivatePackages(user(role)), want.write, `${role}: add a package, appointments, notes`);
      assert.equal(r.canEditPackageDetails(user(role)), want.details, `${role}: name and status`);
      assert.equal(r.canChangePackagePrice(user(role)), want.price, `${role}: price`);
      assert.equal(r.canAdjustPackageSessions(user(role)), want.sessions, `${role}: sessions`);
      assert.deepEqual(
        r.packageEditRights(user(role)),
        { notes: want.write, details: want.details, price: want.price, sessions: want.sessions },
        `${role}: the rights in one place`,
      );
    }
  });

  test('a Practitioner can no longer add or edit a package (superseded 2026-12-28)', () => {
    assert.equal(r.canManagePrivatePackages(user('PRACTITIONER')), false);
    assert.equal(r.PRIVATE_PACKAGE_WRITE_ROLES.includes('PRACTITIONER'), false);
  });

  test('a person with several roles gets the widest of them', () => {
    assert.equal(r.canManagePrivatePackages(user('PRACTITIONER', ['PRACTITIONER', 'STAFF'])), true);
    assert.equal(r.canEditPackageDetails(user('PRACTITIONER', ['PRACTITIONER', 'STAFF'])), false);
    assert.equal(r.canEditPackageDetails(user('STAFF', ['STAFF', 'BRANCH_MANAGER'])), true);
    assert.equal(r.canChangePackagePrice(user('STAFF', ['STAFF', 'BRANCH_MANAGER'])), false);
    assert.equal(r.canChangePackagePrice(user('BRANCH_MANAGER', ['BRANCH_MANAGER', 'OWNER'])), true);
  });

  test('a user whose roles list is empty falls back to the main role', () => {
    assert.equal(r.canManagePrivatePackages({ role: 'STAFF', roles: [] }), true);
    assert.equal(r.canManagePrivatePackages({ role: 'PRACTITIONER', roles: [] }), false);
  });

  test('nobody signed in has no rights', () => {
    for (const nobody of [null, undefined]) {
      assert.equal(r.canManagePrivatePackages(nobody), false);
      assert.equal(r.canEditPackageDetails(nobody), false);
      assert.equal(r.canChangePackagePrice(nobody), false);
      assert.equal(r.canAdjustPackageSessions(nobody), false);
    }
  });

  test('the role lists are the same as the server uses', () => {
    const source = readFileSync(new URL('../../backend/apps/patients/services/package_access.py', import.meta.url), 'utf8');
    const serverRoles = (name) => {
      const match = new RegExp(`^${name}\\s*=\\s*\\(([^)]*)\\)`, 'm').exec(source);
      assert.ok(match, `${name} was not found in package_access.py`);
      return [...match[1].matchAll(/'([A-Z_]+)'/g)].map((found) => found[1]).sort();
    };
    assert.deepEqual([...r.PRIVATE_PACKAGE_WRITE_ROLES].sort(), serverRoles('PACKAGE_ASSIGN_ROLES'));
    assert.deepEqual([...r.PRIVATE_PACKAGE_DETAIL_ROLES].sort(), serverRoles('PACKAGE_MANAGER_ROLES'));
    assert.deepEqual([...r.PRIVATE_PACKAGE_OWNER_ROLES].sort(), serverRoles('PACKAGE_OWNER_ROLES'));
  });
});

// ── What the Edit window sends ───────────────────────────────────────────────

const ORIGINAL = { title: 'Neurological Rehabilitation', price: '8000.00', notes: 'Paid in two parts', status: 'ACTIVE' };
const form = (patch = {}) => ({ title: ORIGINAL.title, price: '8000.00', notes: ORIGINAL.notes, status: 'ACTIVE', ...patch });
const rightsOf = (role) => r.packageEditRights(user(role));
const EVERYTHING = { title: '  Neuro Plus  ', price: '9000', notes: 'Another note', status: 'CANCELLED' };

describe('what the Edit window sends', () => {
  test('nothing changed sends nothing, whoever it is', () => {
    for (const role of ROLES) {
      assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form(), rightsOf(role)), {}, role);
    }
  });

  test('the Owner sends every field that changed, the price as a two-place amount', () => {
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form(EVERYTHING), rightsOf('OWNER')), {
      title: 'Neuro Plus',
      status: 'CANCELLED',
      notes: 'Another note',
      price: '9000.00',
    });
  });

  test('a Branch Manager sends the name, status and notes, never the price', () => {
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form(EVERYTHING), rightsOf('BRANCH_MANAGER')), {
      title: 'Neuro Plus',
      status: 'CANCELLED',
      notes: 'Another note',
    });
  });

  test('front desk sends the notes only', () => {
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form(EVERYTHING), rightsOf('STAFF')), { notes: 'Another note' });
  });

  test('a Practitioner, Finance and a read-only user send nothing at all', () => {
    for (const role of ['PRACTITIONER', 'FINANCE', 'READ_ONLY']) {
      assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form(EVERYTHING), rightsOf(role)), {}, role);
    }
  });

  test('only what changed is sent, so a notes-only save does not carry the price or name', () => {
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ notes: 'Only this' }), rightsOf('OWNER')), { notes: 'Only this' });
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ status: 'COMPLETED' }), rightsOf('OWNER')), { status: 'COMPLETED' });
  });

  test('the same amount typed another way is not a change', () => {
    for (const same of ['8000', '8000.0', '8000.00', ' 8000.00 ', '8000.004']) {
      assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ price: same }), rightsOf('OWNER')), {}, same);
    }
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ price: '8000.5' }), rightsOf('OWNER')), { price: '8000.50' });
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ price: '0' }), rightsOf('OWNER')), { price: '0.00' });
  });

  test('a blank or unreadable price is never sent', () => {
    for (const bad of ['', '   ', 'abc', 'NaN']) {
      assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ price: bad }), rightsOf('OWNER')), {}, JSON.stringify(bad));
    }
  });

  test('a package whose money was left out never sends a price, even from the Owner', () => {
    const hidden = { title: ORIGINAL.title, notes: ORIGINAL.notes, status: 'ACTIVE' };
    assert.deepEqual(r.buildPackageUpdate(hidden, form({ price: '1234' }), rightsOf('OWNER')), {});
  });

  test('spaces around the name are not a change', () => {
    assert.deepEqual(r.buildPackageUpdate(ORIGINAL, form({ title: `  ${ORIGINAL.title}   ` }), rightsOf('OWNER')), {});
  });

  test('the services are never part of an edit', () => {
    const extra = { ...form(EVERYTHING), items: [{ service: 1, quantity: 99 }] };
    for (const role of ROLES) {
      const update = r.buildPackageUpdate(ORIGINAL, extra, rightsOf(role));
      assert.equal('items' in update, false, role);
    }
  });
});

// ── Adjust sessions ──────────────────────────────────────────────────────────

// The client's example, part-way through: the assessment done, three treatments done or booked, the reassessment not yet.
const ITEMS = [
  { id: 1, service: 11, service_name: 'Initial Assessment', service_color: '#2563EB', quantity: 1, used: 1, completed: 1, booked: 0, remaining: 0 },
  { id: 2, service: 12, service_name: 'Treatment', service_color: '#16A34A', quantity: 6, used: 3, completed: 2, booked: 1, remaining: 3 },
  { id: 3, service: 13, service_name: 'Reassessment', service_color: '#F59E0B', quantity: 1, used: 0, completed: 0, booked: 0, remaining: 1 },
];
const REASON = 'Two more treatment sessions agreed with the client.';
const fresh = () => r.adjustRowsFromPackage(ITEMS);
const problem = (rows, reason = REASON) => r.adjustProblem(rows, ITEMS, reason);
const setQuantity = (rows, itemId, quantity) => rows.map((row) => (row.itemId === itemId ? { ...row, quantity } : row));
const without = (rows, itemId) => rows.filter((row) => row.itemId !== itemId);
const added = (service, serviceName, quantity, key = 'new-1') => ({ ...r.newAdjustRow(key), service, serviceName, quantity });

describe('Adjust sessions: the rows', () => {
  test('start as the package, each remembering what it was and what is used', () => {
    const rows = fresh();
    assert.deepEqual(rows.map((row) => row.key), ['item-1', 'item-2', 'item-3']);
    assert.deepEqual(rows.map((row) => row.itemId), [1, 2, 3]);
    assert.deepEqual(rows.map((row) => row.was), [1, 6, 1]);
    assert.deepEqual(rows.map((row) => row.used), [1, 3, 0]);
    assert.deepEqual(rows.map((row) => row.serviceName), ['Initial Assessment', 'Treatment', 'Reassessment']);
  });

  test('count the sessions in total, an empty box as none', () => {
    assert.equal(r.adjustTotal(fresh()), 8);
    assert.equal(r.adjustTotal(setQuantity(fresh(), 2, '')), 2);
    assert.equal(r.adjustTotal(setQuantity(fresh(), 2, 8)), 10);
  });

  test('"1 session" and "8 sessions"', () => {
    assert.equal(r.sessionsText(1), '1 session');
    assert.equal(r.sessionsText(8), '8 sessions');
    assert.equal(r.sessionsText(0), '0 sessions');
  });
});

describe('Adjust sessions: what is refused before saving', () => {
  test('a real change with a reason is accepted', () => {
    assert.equal(problem(setQuantity(fresh(), 2, 8)), null);
  });

  test('nothing changed is refused, before the reason is even asked for', () => {
    assert.equal(problem(fresh()), 'Nothing was changed.');
    assert.equal(problem(fresh(), ''), 'Nothing was changed.');
  });

  test('a change with no reason is refused, and spaces are no reason', () => {
    for (const blank of ['', '   ', '\n']) {
      assert.match(problem(setQuantity(fresh(), 2, 8), blank), /Give a reason/);
    }
  });

  test('a reason of 500 characters is accepted and 501 is not', () => {
    assert.equal(r.ADJUST_REASON_MAX, 500);
    assert.equal(problem(setQuantity(fresh(), 2, 8), 'x'.repeat(500)), null);
    assert.match(problem(setQuantity(fresh(), 2, 8), 'x'.repeat(501)), /500 characters/);
  });

  test('a number can go down to what is used or booked, and no lower', () => {
    assert.equal(problem(setQuantity(fresh(), 2, 3)), null);
    assert.match(problem(setQuantity(fresh(), 2, 2)), /"Treatment" has 3 sessions used or booked/);
    assert.match(problem(setQuantity(fresh(), 1, 0)), /whole number/);
  });

  test('a number that is not a whole number of 1 or more is refused', () => {
    for (const bad of ['', 0, -1, 1.5]) {
      assert.match(problem(setQuantity(fresh(), 2, bad)), /whole number/, JSON.stringify(bad));
    }
  });

  test('a service listed twice is refused', () => {
    assert.match(problem([...fresh(), added(13, 'Reassessment', 1)]), /only be listed once/);
  });

  test('a new row with no service chosen is refused', () => {
    assert.match(problem([...fresh(), r.newAdjustRow('blank')]), /Choose a service/);
  });

  test('a package with no services left is refused', () => {
    assert.equal(problem([]), 'A package needs at least one service.');
  });

  test('a service with sessions used or booked cannot be removed', () => {
    assert.match(problem(without(fresh(), 2)), /"Treatment" has 3 sessions used or booked and cannot be removed/);
    assert.match(problem(without(fresh(), 1)), /"Initial Assessment" has 1 session used or booked and cannot be removed/);
  });

  test('a service with nothing used can be removed, and a new one added', () => {
    assert.equal(problem(without(fresh(), 3)), null);
    assert.equal(problem([...fresh(), added(14, 'Follow-up', 2)]), null);
  });
});

describe('Adjust sessions: what the person is shown and what is sent', () => {
  test('the summary names every change', () => {
    const rows = [...without(setQuantity(fresh(), 2, 8), 3), added(14, 'Follow-up', 2)];
    const summary = r.summariseAdjustment(rows, ITEMS);

    assert.deepEqual(summary.changed, [{ service: 'Treatment', from: 6, to: 8 }]);
    assert.deepEqual(summary.added, [{ service: 'Follow-up', quantity: 2 }]);
    assert.deepEqual(summary.removed, [{ service: 'Reassessment', quantity: 1 }]);
    assert.deepEqual(r.describeAdjustment(summary), [
      'Treatment: 6 sessions → 8 sessions',
      'Add Follow-up: 2 sessions',
      'Remove Reassessment (1 session)',
    ]);
  });

  test('an unchanged package has no changes to show', () => {
    assert.equal(r.adjustHasChanges(fresh(), ITEMS), false);
    assert.deepEqual(r.describeAdjustment(r.summariseAdjustment(fresh(), ITEMS)), []);
  });

  test('raising a number and putting it back is no change', () => {
    assert.equal(r.adjustHasChanges(setQuantity(setQuantity(fresh(), 2, 9), 2, 6), ITEMS), false);
  });

  test('the request is the whole list of services and the trimmed reason', () => {
    const payload = r.adjustPayload(setQuantity(fresh(), 2, 8), `  ${REASON}  `);
    assert.deepEqual(payload, {
      items: [
        { service: 11, quantity: 1 },
        { service: 12, quantity: 8 },
        { service: 13, quantity: 1 },
      ],
      reason: REASON,
    });
  });

  test('a row with no service chosen is not sent', () => {
    const payload = r.adjustPayload([...fresh(), r.newAdjustRow('blank')], REASON);
    assert.equal(payload.items.length, 3);
  });
});

// ── The history ──────────────────────────────────────────────────────────────

const entry = (action, changes = {}, extra = {}) => ({
  id: 1,
  action,
  action_display: action,
  user: 5,
  user_name: 'Owner One',
  appointment: null,
  changes,
  reason: '',
  created_at: '2026-12-28T10:30:00+08:00',
  ...extra,
});

describe('the history of an adjustment', () => {
  test('lists what was added, removed and raised or lowered', () => {
    const lines = history.describeHistoryEntry(
      entry('SESSIONS_ADJUSTED', {
        items: {
          added: [{ service: 'Follow-up', quantity: 2 }],
          removed: [{ service: 'Reassessment', quantity: 1 }],
          quantity_changed: [{ service: 'Treatment', from: 6, to: 8 }],
        },
      }),
    );
    assert.deepEqual(lines, ['Added Follow-up × 2', 'Removed Reassessment × 1', 'Treatment: 6 → 8 sessions']);
  });

  test('an entry with no service changes says nothing extra', () => {
    assert.deepEqual(history.describeHistoryEntry(entry('SESSIONS_ADJUSTED')), []);
    assert.deepEqual(history.describeHistoryEntry(entry('SESSIONS_ADJUSTED', { items: [] })), []);
  });

  test('an older edit that changed the services reads as it did before', () => {
    const lines = history.describeHistoryEntry(
      entry('UPDATED', {
        title: { from: 'A', to: 'B' },
        notes: { from: 'x', to: 'y' },
        items: { quantity_changed: [{ service: 'Treatment', from: 6, to: 8 }] },
      }),
    );
    assert.deepEqual(lines, ['Title: "A" → "B"', 'Notes were edited.', 'Treatment: 6 → 8 sessions']);
  });

  test('is kept with the session entries, not with the package edits', () => {
    assert.equal(dash.historyCategory('SESSIONS_ADJUSTED'), 'SESSIONS');
    assert.equal(dash.historyCategory('UPDATED'), 'CHANGES');
    assert.equal(dash.historyCategory('STATUS_CHANGED'), 'CHANGES');
    assert.equal(dash.historyCategory('PAYMENT_RECORDED'), 'PAYMENTS');
    const entries = [entry('SESSIONS_ADJUSTED'), entry('SESSION_USED'), entry('UPDATED')];
    assert.equal(dash.filterHistory(entries, 'SESSIONS').length, 2);
    assert.equal(dash.filterHistory(entries, 'CHANGES').length, 1);
  });
});

// ── A clinic package whose price the person is not sent ──────────────────────

describe('a clinic package without a price', () => {
  const noPrice = { name: 'Neurological Rehabilitation', total_sessions: 8, description: '', validity_days: null, is_active: true, items: [] };

  test('the drop-down line names the sessions and no price, even if a price was asked for', () => {
    for (const asked of [true, false]) {
      const label = tpl.templateOptionLabel(noPrice, asked);
      assert.equal(label, 'Neurological Rehabilitation — 8 sessions');
      assert.doesNotMatch(label, /NaN|undefined|₱/);
    }
  });

  test('with a price the line shows it', () => {
    assert.equal(
      tpl.templateOptionLabel({ ...noPrice, price: '8000.00' }, true),
      'Neurological Rehabilitation — 8 sessions — ₱8,000.00',
    );
    assert.equal(tpl.templateOptionLabel({ ...noPrice, price: '8000.00' }, false), 'Neurological Rehabilitation — 8 sessions');
  });

  test('the edit form starts with an empty price box, not "undefined"', () => {
    assert.equal(tpl.formFromTemplate(noPrice).price, '');
    assert.equal(tpl.formFromTemplate({ ...noPrice, price: '8000.00' }).price, '8000.00');
  });
});

// ── A package's invoice stays read-only on the Invoices screens (source guards) ──
//
// The server refuses every change to a Private Package Session's invoice (HTTP 403, `PackageInvoiceGuard`), so a button that
// leads there would only end in a refusal. These guards keep the buttons away from the screens. The windows themselves are
// checked in a real browser.

describe('the Invoices screens keep a package invoice read-only (source guards)', () => {
  const screen = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

  test('the invoice window has no Edit Invoice button and mounts no edit window for a package invoice', () => {
    const modal = screen('features/billing/components/InvoiceDetailModal.tsx');
    assert.equal(modal.match(/setShowEditModal\(true\)/g)?.length, 1);
    assert.match(modal, /\{!invoice\.is_private_package_invoice && \(\s*<button\s+onClick=\{\(\) => setShowEditModal\(true\)\}/);
    assert.match(modal, /\{isCurrentVersion && !invoice\.is_private_package_invoice && \(\s*<EditInvoiceModal/);
  });

  test('the invoice window keeps Print and Send Email for a package invoice', () => {
    const modal = screen('features/billing/components/InvoiceDetailModal.tsx');
    const gate = modal.indexOf('{!invoice.is_private_package_invoice && (');
    assert.ok(gate > -1, 'the Edit Invoice gate is gone');
    const afterGate = modal.slice(gate);
    assert.match(afterGate, /onClick=\{\(\) => onSendEmail\(invoice\)\}/);
    assert.match(afterGate, /onClick=\{\(\) => onPrint\(invoice\)\}/);
  });

  test('the invoice window swaps Add Payment and Mark as Paid for the sentence that says where to pay', () => {
    const modal = screen('features/billing/components/InvoiceDetailModal.tsx');
    assert.match(modal, /\{invoice\.is_private_package_invoice \? \(\s*<p /);
    assert.match(modal, /Record payments and refunds from the client&rsquo;s\s+Private Package Sessions page/);
  });

  test('the invoice list gives a package invoice Print and Send Email and keeps Edit and Delete away from it', () => {
    const list = screen('features/billing/Invoices.tsx');
    for (const call of ['onPrint', 'onSendEmail', 'onEdit', 'onDelete']) {
      assert.equal(list.match(new RegExp(`onClick=\\{\\(\\) => ${call}\\(invoice\\)\\}`, 'g'))?.length, 1, call);
    }
    const gate = list.indexOf('{!invoice.is_private_package_invoice && (');
    assert.ok(gate > -1, 'the Edit and Delete gate is gone');
    assert.ok(list.indexOf('onClick={() => onPrint(invoice)}') < gate, 'Print must stay outside the gate');
    assert.ok(list.indexOf('onClick={() => onSendEmail(invoice)}') < gate, 'Send Email must stay outside the gate');
    assert.ok(list.indexOf('onClick={() => onEdit(invoice)}') > gate, 'Edit must be inside the gate');
    assert.ok(list.indexOf('onClick={() => onDelete(invoice)}') > gate, 'Delete must be inside the gate');
  });

  test('the list marks a package invoice with the Private package badge', () => {
    const list = screen('features/billing/Invoices.tsx');
    assert.match(list, /\{invoice\.is_private_package_invoice && \(\s*<span\s+title="Private Package Session invoice\./);
    assert.match(list, /Private package\s*<\/span>/);
  });
});
