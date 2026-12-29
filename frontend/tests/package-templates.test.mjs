/**
 * How a clinic package is filled in and read (client concern 8.A, 2026-12-26).
 *
 * Runs the real `src/features/patients/packageTemplates.helpers.ts` (loaded through Vite). The form checks what the server
 * checks, so a mistake is explained next to the field instead of coming back as "Request failed with status code 400", and
 * the screens read a package the same way everywhere. The client's example is the reference: one initial assessment, six
 * treatments and one reassessment, with a price that is not the sum of the service prices.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let h;
let history;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  h = await server.ssrLoadModule('/src/features/patients/packageTemplates.helpers.ts');
  history = await server.ssrLoadModule('/src/features/patients/privatePackageHistory.ts');
});

after(async () => {
  await server.close();
});

const INITIAL = 1;
const TREATMENT = 2;
const REASSESS = 3;
const PRICES = new Map([[INITIAL, 1500], [TREATMENT, 1500], [REASSESS, 1000]]);
const priceOf = (id) => PRICES.get(id);

const neuroForm = (overrides = {}) => ({
  name: 'Neurological Rehabilitation',
  description: 'One initial assessment, six treatments and one reassessment.',
  price: '8000',
  validityDays: '',
  isActive: true,
  rows: [
    { service: INITIAL, quantity: 1 },
    { service: TREATMENT, quantity: 6 },
    { service: REASSESS, quantity: 1 },
  ],
  ...overrides,
});

const neuroTemplate = (overrides = {}) => ({
  id: 7,
  name: 'Neurological Rehabilitation',
  description: 'One initial assessment, six treatments and one reassessment.',
  price: '8000.00',
  validity_days: null,
  is_active: true,
  items: [
    { id: 1, service: INITIAL, service_name: 'Initial Assessment', service_color: '#000', service_price: '1500.00', quantity: 1, is_available: true },
    { id: 2, service: TREATMENT, service_name: 'Neuro Treatment', service_color: '#000', service_price: '1500.00', quantity: 6, is_available: true },
    { id: 3, service: REASSESS, service_name: 'Reassessment', service_color: '#000', service_price: '1000.00', quantity: 1, is_available: true },
  ],
  total_sessions: 8,
  regular_total: '11500.00',
  assigned_count: 0,
  unavailable_services: [],
  created_by: 1, created_by_name: 'Olivia Owner', modified_by: 1, modified_by_name: 'Olivia Owner',
  created_at: '2026-12-26T01:00:00Z', updated_at: '2026-12-26T01:00:00Z',
  ...overrides,
});

describe('the client\'s example', () => {
  test('one initial assessment, six treatments and one reassessment make 8 sessions', () => {
    assert.equal(h.totalSessions(neuroForm().rows), 8);
  });

  test('the package price stands on its own: 8,000 is not the 11,500 the services cost one by one', () => {
    assert.equal(h.regularTotal(neuroForm().rows, priceOf), 11500);
    assert.equal(h.templateFormProblem(neuroForm({ price: '8000' })), null);
    assert.equal(h.templateFormProblem(neuroForm({ price: '20000' })), null);
    assert.equal(h.templateFormProblem(neuroForm({ price: '0' })), null);
  });

  test('the payload sent to the server keeps the order the services were entered in', () => {
    const payload = h.templatePayload(neuroForm());
    assert.deepEqual(payload.items, [
      { service: INITIAL, quantity: 1 },
      { service: TREATMENT, quantity: 6 },
      { service: REASSESS, quantity: 1 },
    ]);
    assert.equal(payload.name, 'Neurological Rehabilitation');
    assert.equal(payload.price, '8000.00');
    assert.equal(payload.validity_days, null);
    assert.equal(payload.is_active, true);
  });
});

describe('totalSessions and regularTotal', () => {
  test('an empty or invalid quantity counts as nothing, never as NaN', () => {
    const rows = [
      { service: INITIAL, quantity: '' },
      { service: TREATMENT, quantity: 2.5 },
      { service: REASSESS, quantity: -3 },
      { service: '', quantity: 4 },
    ];
    assert.equal(h.totalSessions(rows), 4);
    assert.equal(h.regularTotal(rows, priceOf), 0);
  });

  test('a service the list does not know adds nothing to the regular total', () => {
    assert.equal(h.regularTotal([{ service: 99, quantity: 3 }, { service: INITIAL, quantity: 2 }], priceOf), 3000);
  });
});

describe('templateFormProblem', () => {
  const problem = (overrides, unavailable) => h.templateFormProblem(neuroForm(overrides), unavailable);

  test('a good form has no problem', () => {
    assert.equal(h.templateFormProblem(neuroForm()), null);
  });

  test('the name is needed and limited', () => {
    assert.match(problem({ name: '' }), /name/i);
    assert.match(problem({ name: '    ' }), /name/i);
    assert.match(problem({ name: 'x'.repeat(201) }), /200/);
    assert.equal(problem({ name: 'x'.repeat(200) }), null);
  });

  test('spaces inside the name are collapsed, as the server does', () => {
    assert.equal(h.cleanTemplateName('  Neuro   Rehab  '), 'Neuro Rehab');
    assert.equal(h.templatePayload(neuroForm({ name: '  Neuro   Rehab  ' })).name, 'Neuro Rehab');
  });

  test('the description is limited', () => {
    assert.match(problem({ description: 'x'.repeat(1001) }), /1000/);
    assert.equal(problem({ description: '' }), null);
  });

  test('the price is a plain amount, 0 or more, with at most two decimals', () => {
    for (const ok of ['0', '8000', '8000.5', '8000.50', '.5', '99999999.99']) {
      assert.equal(problem({ price: ok }), null, ok);
    }
    for (const bad of ['', '   ', 'abc', '-1', '-0.01']) {
      assert.match(problem({ price: bad }), /price/i, bad);
    }
    for (const bad of ['12.345', '1e3', '1,000']) {
      assert.match(problem({ price: bad }), /two decimal/, bad);
    }
    assert.match(problem({ price: '100000000' }), /too large/);
  });

  test('the validity is optional, and otherwise whole days from 1 to 3650', () => {
    for (const ok of ['', '   ', '1', '90', '365', '3650']) {
      assert.equal(problem({ validityDays: ok }), null, JSON.stringify(ok));
    }
    for (const bad of ['0', '-5', '3651', '1.5', 'abc']) {
      assert.match(problem({ validityDays: bad }), /days/, bad);
    }
  });

  test('at least one service, each chosen, none twice', () => {
    assert.match(problem({ rows: [] }), /at least one service/i);
    assert.match(problem({ rows: [{ service: '', quantity: 1 }] }), /choose a service/i);
    assert.match(problem({ rows: [{ service: INITIAL, quantity: 1 }, { service: INITIAL, quantity: 2 }] }), /only be listed once/i);
  });

  test('each service needs a whole number of sessions from 1 to 999', () => {
    for (const bad of ['', 0, -1, 1.5]) {
      assert.match(problem({ rows: [{ service: INITIAL, quantity: bad }] }), /at least 1/, String(bad));
    }
    assert.match(problem({ rows: [{ service: INITIAL, quantity: 1000 }] }), /999/);
    assert.equal(problem({ rows: [{ service: INITIAL, quantity: 999 }] }), null);
  });

  test('a service that was turned off is named, so it can be removed or replaced', () => {
    const message = problem({}, new Map([[TREATMENT, 'Neuro Treatment']]));
    assert.match(message, /"Neuro Treatment"/);
    assert.match(message, /no longer an active service/);
  });
});

describe('templatePayload', () => {
  test('the price is sent with two decimals and the validity as a number', () => {
    const payload = h.templatePayload(neuroForm({ price: '8000.5', validityDays: ' 90 ' }));
    assert.equal(payload.price, '8000.50');
    assert.equal(payload.validity_days, 90);
  });

  test('turning a package off is carried through', () => {
    assert.equal(h.templatePayload(neuroForm({ isActive: false })).is_active, false);
  });
});

describe('formFromTemplate', () => {
  test('opening a package and saving it unchanged sends back what it had', () => {
    const template = neuroTemplate({ validity_days: 90, is_active: false });
    const payload = h.templatePayload(h.formFromTemplate(template));
    assert.deepEqual(payload, {
      name: 'Neurological Rehabilitation',
      description: 'One initial assessment, six treatments and one reassessment.',
      price: '8000.00',
      validity_days: 90,
      is_active: false,
      items: [
        { service: INITIAL, quantity: 1 },
        { service: TREATMENT, quantity: 6 },
        { service: REASSESS, quantity: 1 },
      ],
    });
  });

  test('a package with no expiry opens with the validity box empty', () => {
    assert.equal(h.formFromTemplate(neuroTemplate()).validityDays, '');
  });

  test('a new form starts with one empty service row and the package on', () => {
    const form = h.emptyTemplateForm();
    assert.equal(form.isActive, true);
    assert.deepEqual(form.rows, [{ service: '', quantity: 1 }]);
    assert.match(h.templateFormProblem(form), /name/i);
  });
});

describe('how a package reads on screen', () => {
  test('services are listed with their sessions', () => {
    assert.equal(
      h.describeServices(neuroTemplate().items),
      'Initial Assessment × 1, Neuro Treatment × 6, Reassessment × 1',
    );
  });

  test('validity reads as days, or as no expiry', () => {
    assert.equal(h.validityText(null), 'No expiry');
    assert.equal(h.validityText(0), 'No expiry');
    assert.equal(h.validityText(1), '1 day');
    assert.equal(h.validityText(90), '90 days');
  });

  test('amounts read with the peso sign, thousands separators and two decimals', () => {
    assert.equal(h.formatPeso(8000), '₱8,000.00');
    assert.equal(h.formatPeso('11500.5'), '₱11,500.50');
    assert.equal(h.formatPeso('0'), '₱0.00');
  });

  test('the drop-down line shows the name, the sessions and the price', () => {
    assert.equal(h.templateOptionLabel(neuroTemplate()), 'Neurological Rehabilitation — 8 sessions — ₱8,000.00');
    assert.equal(
      h.templateOptionLabel(neuroTemplate({ name: 'Single', total_sessions: 1, price: '500' })),
      'Single — 1 session — ₱500.00',
    );
  });

  test('a person who may not see package money gets the name and the sessions, never the price (client concern 8.F)', () => {
    assert.equal(h.templateOptionLabel(neuroTemplate(), false), 'Neurological Rehabilitation — 8 sessions');
    assert.equal(h.templateOptionLabel(neuroTemplate({ name: 'Single', total_sessions: 1, price: '500' }), false), 'Single — 1 session');
    assert.ok(!h.templateOptionLabel(neuroTemplate(), false).includes('₱'));
  });
});

describe('templateBlockedReason', () => {
  test('a working package is not blocked', () => {
    assert.equal(h.templateBlockedReason(neuroTemplate()), null);
  });

  test('a package that is turned off says so', () => {
    assert.match(h.templateBlockedReason(neuroTemplate({ is_active: false })), /turned off/);
  });

  test('a service that was turned off blocks it, and the message agrees in number', () => {
    assert.match(h.templateBlockedReason(neuroTemplate({ unavailable_services: ['Neuro Treatment'] })), /"Neuro Treatment", which is no longer active/);
    assert.match(
      h.templateBlockedReason(neuroTemplate({ unavailable_services: ['A', 'B'] })),
      /"A", "B", which are no longer active/,
    );
  });
});

describe('who may keep the clinic\'s packages', () => {
  test('Owner and Branch Manager, by role or by a list of roles', () => {
    assert.equal(h.canManagePackageTemplates({ role: 'OWNER', roles: [] }), true);
    assert.equal(h.canManagePackageTemplates({ role: 'STAFF', roles: ['STAFF', 'BRANCH_MANAGER'] }), true);
    assert.equal(h.canManagePackageTemplates({ role: 'BRANCH_MANAGER' }), true);
  });

  test('nobody else, and nobody signed out', () => {
    for (const role of ['STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY']) {
      assert.equal(h.canManagePackageTemplates({ role, roles: [role] }), false, role);
    }
    assert.equal(h.canManagePackageTemplates(null), false);
    assert.equal(h.canManagePackageTemplates(undefined), false);
  });
});

describe('what the patient\'s package history says', () => {
  const created = (changes) => ({
    id: 1, action: 'CREATED', action_display: 'Created', user: 1, user_name: 'Olivia Owner',
    appointment: null, changes, reason: '', created_at: '2026-12-26T01:00:00Z',
  });
  const items = [
    { service: 'Initial Assessment', quantity: 1 },
    { service: 'Neuro Treatment', quantity: 6 },
    { service: 'Reassessment', quantity: 1 },
  ];

  test('a package made from a clinic package says so, and when it is valid until', () => {
    const lines = history.describeHistoryEntry(created({
      title: 'Neurological Rehabilitation',
      price: '8000.00',
      items,
      clinic_package: { id: 7, name: 'Neurological Rehabilitation' },
      expires_on: '2027-03-31',
    }));
    assert.equal(lines.length, 4);
    assert.match(lines[0], /^Package "Neurological Rehabilitation" created at /);
    assert.equal(lines[1], 'Made from the clinic package "Neurological Rehabilitation".');
    assert.equal(lines[2], 'Valid until March 31, 2027.');
    assert.equal(lines[3], 'Initial Assessment × 1, Neuro Treatment × 6, Reassessment × 1');
  });

  test('a custom package has neither of those lines', () => {
    const lines = history.describeHistoryEntry(created({ title: 'One-off', price: '500.00', items: items.slice(0, 1) }));
    assert.equal(lines.length, 2);
    assert.ok(!lines.some((line) => /clinic package|Valid until/.test(line)));
  });

  test('the day is the calendar day it was saved on, whatever the time zone', () => {
    const lines = history.describeHistoryEntry(created({ title: 'X', price: '1', expires_on: '2027-01-01' }));
    assert.ok(lines.includes('Valid until January 1, 2027.'));
  });
});
