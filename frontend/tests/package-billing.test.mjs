/**
 * How the money of a package reads on screen (client concern 8.E, 2026-12-26).
 *
 * Runs the real `src/features/patients/privatePackagePayments.ts`, `privatePackageHistory.ts` and
 * `privatePackageSessions.ts` (loaded through Vite). The server works out the payment status, the package status and
 * every money rule; these helpers only word them, choose which buttons to offer and check what is typed before it is
 * sent. So what must hold here is: the two statuses never get mixed up, an amount is never misread, a form never offers
 * a button the server would refuse, and a package waiting for payment is explained instead of silently missing.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let m;
let history;
let s;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  m = await server.ssrLoadModule('/src/features/patients/privatePackagePayments.ts');
  history = await server.ssrLoadModule('/src/features/patients/privatePackageHistory.ts');
  s = await server.ssrLoadModule('/src/features/patients/privatePackageSessions.ts');
});

after(async () => {
  await server.close();
});

/** A package as the list sends it. Pass only what a test is about. */
const money = (overrides = {}) => ({
  status: 'ACTIVE',
  is_expired: false,
  package_status: 'ACTIVE',
  payment_status: 'UNPAID',
  price: '7200.00',
  invoice: 41,
  invoice_status: 'DRAFT',
  invoice_total: '7200.00',
  invoice_amount_paid: '0.00',
  invoice_balance_due: '7200.00',
  outstanding_amount: '7200.00',
  expires_on: null,
  payment_block_reason: null,
  ...overrides,
});

const summary = (overrides = {}) => ({
  invoice_number: 'INV-1',
  price: '6000.00',
  invoice_total: '6000.00',
  received: '6000.00',
  refunded: '0.00',
  paid: '6000.00',
  outstanding: '0.00',
  payment_status: 'PAID',
  ...overrides,
});

describe('pesos', () => {
  test('an amount reads with the peso sign, thousands and two decimals', () => {
    assert.equal(m.formatPeso(7200), '₱7,200.00');
    assert.equal(m.formatPeso('7200.5'), '₱7,200.50');
    assert.equal(m.formatPeso('0'), '₱0.00');
    assert.equal(m.formatPeso(1234567.8), '₱1,234,567.80');
  });

  test('a refund reads as a minus before the peso sign', () => {
    assert.equal(m.formatPeso('-4800.00'), '−₱4,800.00');
    assert.equal(m.formatPeso(-0.5), '−₱0.50');
  });

  test('nothing given reads as zero, never as NaN', () => {
    for (const none of [null, undefined, '']) assert.equal(m.formatPeso(none), '₱0.00', String(none));
  });

  test('cents are rounded, not shown with floating-point leftovers', () => {
    assert.equal(m.formatPeso(0.1 + 0.2), '₱0.30');
    assert.equal(m.formatPeso(4.35), '₱4.35');
  });

  test('the history and the payments window format an amount the same way', () => {
    const entry = {
      id: 1,
      action: 'BALANCE_ADJUSTED',
      action_display: 'Balance adjusted',
      user: 1,
      user_name: 'Owner',
      appointment: null,
      reason: 'Goodwill',
      created_at: '2026-12-26T01:00:00Z',
      changes: { amount: '1234.5', invoice_total_before: '7200.00', invoice_total: '5965.50' },
    };
    const lines = history.describeHistoryEntry(entry);
    assert.ok(lines[0].includes(m.formatPeso('1234.5')), lines[0]);
    assert.ok(lines[0].includes(m.formatPeso('5965.50')), lines[0]);
  });
});

describe('payment status and package status are two separate things', () => {
  test('the client lists exactly these package statuses, in this order', () => {
    assert.deepEqual(Object.keys(m.PACKAGE_STATUS_LABEL), ['PENDING', 'ACTIVE', 'COMPLETED', 'EXPIRED', 'CANCELLED']);
    assert.deepEqual(Object.values(m.PACKAGE_STATUS_LABEL), ['Pending', 'Active', 'Completed', 'Expired', 'Cancelled']);
  });

  test('the client lists these payment statuses, with "No charge" for a free package', () => {
    assert.equal(m.PAYMENT_STATUS_LABEL.UNPAID, 'Unpaid');
    assert.equal(m.PAYMENT_STATUS_LABEL.PARTIALLY_PAID, 'Partially paid');
    assert.equal(m.PAYMENT_STATUS_LABEL.PAID, 'Paid');
    assert.equal(m.PAYMENT_STATUS_LABEL.NO_CHARGE, 'No charge');
  });

  test('every status has a badge style', () => {
    for (const key of Object.keys(m.PACKAGE_STATUS_LABEL)) assert.ok(m.PACKAGE_STATUS_STYLE[key], key);
    for (const key of Object.keys(m.PAYMENT_STATUS_LABEL)) assert.ok(m.PAYMENT_STATUS_STYLE[key], key);
  });

  test('the package status is the one the server sends, whatever has been paid', () => {
    // A partly paid package can be Active (the clinic allows it) or Pending (the clinic does not): payment never decides it here.
    assert.equal(m.packageStatusOf(money({ package_status: 'ACTIVE', payment_status: 'PARTIALLY_PAID' })), 'ACTIVE');
    assert.equal(m.packageStatusOf(money({ package_status: 'PENDING', payment_status: 'PARTIALLY_PAID' })), 'PENDING');
    assert.equal(m.packageStatusOf(money({ package_status: 'ACTIVE', payment_status: 'UNPAID' })), 'ACTIVE');
  });

  test('the payment status is the one the server sends, whatever the package status is', () => {
    assert.equal(m.paymentStatusOf(money({ package_status: 'CANCELLED', payment_status: 'PAID' })), 'PAID');
    assert.equal(m.paymentStatusOf(money({ package_status: 'EXPIRED', payment_status: 'UNPAID' })), 'UNPAID');
  });

  test('an older server without package_status still reads sensibly', () => {
    const old = (overrides) => ({ status: 'ACTIVE', is_expired: false, ...overrides });
    assert.equal(m.packageStatusOf(old({})), 'ACTIVE');
    assert.equal(m.packageStatusOf(old({ is_expired: true })), 'EXPIRED');
    assert.equal(m.packageStatusOf(old({ status: 'COMPLETED' })), 'COMPLETED');
    assert.equal(m.packageStatusOf(old({ status: 'CANCELLED', is_expired: true })), 'CANCELLED');
  });

  test('an older server without payment_status is read from the invoice amounts', () => {
    const old = (overrides) => ({
      price: '7200.00',
      invoice: 41,
      invoice_total: '7200.00',
      invoice_amount_paid: '0.00',
      invoice_balance_due: '7200.00',
      ...overrides,
    });
    assert.equal(m.paymentStatusOf(old({})), 'UNPAID');
    assert.equal(m.paymentStatusOf(old({ invoice_amount_paid: '3000.00', invoice_balance_due: '4200.00' })), 'PARTIALLY_PAID');
    assert.equal(m.paymentStatusOf(old({ invoice_amount_paid: '7200.00', invoice_balance_due: '0.00' })), 'PAID');
    assert.equal(m.paymentStatusOf(old({ invoice: null, invoice_total: null, invoice_amount_paid: null, invoice_balance_due: null })), 'UNPAID');
    assert.equal(m.paymentStatusOf(old({ price: '0.00', invoice: null, invoice_total: null, invoice_amount_paid: null, invoice_balance_due: null })), 'NO_CHARGE');
    assert.equal(m.paymentStatusOf(old({ invoice_total: '0.00', invoice_balance_due: '0.00' })), 'NO_CHARGE');
  });

  test('what is still owed comes from the server, and falls back to the invoice balance', () => {
    assert.equal(m.outstandingOf(money({ outstanding_amount: '4200.00', invoice_balance_due: '9.00' })), 4200);
    assert.equal(m.outstandingOf(money({ outstanding_amount: undefined, invoice_balance_due: '4200.00' })), 4200);
    assert.equal(m.outstandingOf(money({ outstanding_amount: undefined, invoice_balance_due: null })), 0);
  });
});

describe('the one line that sums up the money of a package', () => {
  test('a free package says No charge', () => {
    assert.equal(m.paymentLine(money({ payment_status: 'NO_CHARGE', outstanding_amount: '0.00' })), 'No charge');
  });

  test('a paid package says Paid in full', () => {
    assert.equal(m.paymentLine(money({ payment_status: 'PAID', outstanding_amount: '0.00' })), 'Paid in full');
  });

  test('a part-paid package says how much is paid and how much is due', () => {
    const line = m.paymentLine(
      money({ payment_status: 'PARTIALLY_PAID', invoice_amount_paid: '3000.00', outstanding_amount: '4200.00' }),
    );
    assert.equal(line, '₱3,000.00 paid · ₱4,200.00 due');
  });

  test('an unpaid package says how much is due', () => {
    assert.equal(m.paymentLine(money({ payment_status: 'UNPAID', outstanding_amount: '7200.00' })), '₱7,200.00 due');
  });
});

describe('what a status badge says when you hover it', () => {
  test('a Pending package gives the reason the server sent', () => {
    const hint = m.packageStatusHint(money({ package_status: 'PENDING', payment_block_reason: 'This package must be fully paid before it can be used.' }));
    assert.equal(hint, 'This package must be fully paid before it can be used.');
  });

  test('a Pending package without a reason still says why', () => {
    assert.match(m.packageStatusHint(money({ package_status: 'PENDING' })), /payment/i);
  });

  test('an Expired package says no new appointment can be added', () => {
    const hint = m.packageStatusHint(money({ package_status: 'EXPIRED', expires_on: '2026-12-01' }));
    assert.match(hint, /Expired on 2026-12-01/);
    assert.match(hint, /No new appointment/);
  });

  test('a Completed package says all the sessions are used', () => {
    assert.match(m.packageStatusHint(money({ package_status: 'COMPLETED' })), /sessions are used/);
  });

  test('an Active package needs no hint', () => {
    assert.equal(m.packageStatusHint(money()), '');
  });
});

describe('the list filter', () => {
  test('the filters are All, then the five package statuses in the client order', () => {
    assert.deepEqual([...m.PACKAGE_FILTERS], ['ALL', 'PENDING', 'ACTIVE', 'COMPLETED', 'EXPIRED', 'CANCELLED']);
    assert.deepEqual(m.PACKAGE_FILTERS.map(m.packageFilterLabel), ['All', 'Pending', 'Active', 'Completed', 'Expired', 'Cancelled']);
  });

  test('All shows every package', () => {
    for (const status of ['PENDING', 'ACTIVE', 'COMPLETED', 'EXPIRED', 'CANCELLED']) {
      assert.ok(m.matchesPackageFilter(money({ package_status: status }), 'ALL'), status);
    }
  });

  test('a filter shows only the packages with that displayed status', () => {
    const pending = money({ package_status: 'PENDING' });
    assert.ok(m.matchesPackageFilter(pending, 'PENDING'));
    assert.ok(!m.matchesPackageFilter(pending, 'ACTIVE'), 'a Pending package is not listed as Active');
    assert.ok(!m.matchesPackageFilter(money(), 'PENDING'));
  });

  test('an active package past its last day is listed under Expired, not Active', () => {
    const lapsed = { status: 'ACTIVE', is_expired: true };
    assert.ok(m.matchesPackageFilter(lapsed, 'EXPIRED'));
    assert.ok(!m.matchesPackageFilter(lapsed, 'ACTIVE'));
  });
});

describe('which buttons are offered', () => {
  test('a payment can be recorded while something is owed', () => {
    assert.ok(m.canRecordPayment(money({ payment_status: 'UNPAID', outstanding_amount: '7200.00' })));
    assert.ok(m.canRecordPayment(money({ payment_status: 'PARTIALLY_PAID', outstanding_amount: '4200.00' })));
  });

  test('a priced package with no invoice yet can take its first payment, which creates the invoice', () => {
    const noInvoice = money({ invoice: null, invoice_total: null, invoice_amount_paid: null, invoice_balance_due: null, outstanding_amount: '7200.00' });
    assert.ok(m.canRecordPayment(noInvoice));
  });

  test('no payment button on a paid or free package, or when nothing is owed', () => {
    assert.ok(!m.canRecordPayment(money({ payment_status: 'PAID', outstanding_amount: '0.00' })));
    assert.ok(!m.canRecordPayment(money({ payment_status: 'NO_CHARGE', outstanding_amount: '0.00' })));
    assert.ok(!m.canRecordPayment(money({ payment_status: 'UNPAID', outstanding_amount: '0.00' })));
  });

  test('a refund needs an invoice with money paid on it', () => {
    assert.ok(m.canRefundPackage(money({ invoice_amount_paid: '3000.00' })));
    assert.ok(!m.canRefundPackage(money({ invoice_amount_paid: '0.00' })));
    assert.ok(!m.canRefundPackage(money({ invoice: null, invoice_amount_paid: null })));
  });

  test('lowering what is owed needs an open invoice with something owing', () => {
    assert.ok(m.canAdjustBalance(money({ outstanding_amount: '7200.00' })));
    assert.ok(!m.canAdjustBalance(money({ outstanding_amount: '0.00' })), 'nothing owed');
    assert.ok(!m.canAdjustBalance(money({ invoice_status: 'CANCELLED', outstanding_amount: '7200.00' })), 'a voided invoice');
    assert.ok(!m.canAdjustBalance(money({ invoice: null, outstanding_amount: '7200.00' })), 'no invoice yet');
  });
});

describe("the clinic's payment rule", () => {
  test('there are three choices and Any time is first, because it is the default', () => {
    assert.deepEqual(m.PAYMENT_POLICY_OPTIONS.map((o) => o.value), ['ANY', 'PARTIAL', 'FULL']);
    assert.deepEqual(m.PAYMENT_POLICY_OPTIONS.map((o) => o.label), ['Any time', 'After a first payment', 'Only when fully paid']);
  });

  test('each choice explains itself', () => {
    for (const option of m.PAYMENT_POLICY_OPTIONS) assert.ok(option.description.length > 20, option.value);
  });
});

describe('payment methods and banks', () => {
  test('the methods are exactly the ones the billing module accepts', () => {
    assert.deepEqual(
      m.PAYMENT_METHOD_OPTIONS.map((o) => o.value).sort(),
      ['BANK_TRANSFER', 'CASH', 'CHECK', 'CREDIT_CARD', 'DEBIT_CARD', 'GCASH', 'PAYMAYA'],
    );
  });

  test('the banks are exactly the ones the billing module accepts', () => {
    assert.deepEqual(
      m.BANK_OPTIONS.map((o) => o.value).sort(),
      ['AUB', 'BDO', 'BPI', 'CHINABANK', 'DBP', 'EASTWEST', 'LANDBANK', 'METROBANK', 'PNB', 'RCBC', 'SECURITY', 'UNIONBANK'],
    );
  });

  test('only a bank transfer or a check asks for a bank', () => {
    for (const option of m.PAYMENT_METHOD_OPTIONS) {
      assert.equal(m.methodAsksForBank(option.value), option.value === 'BANK_TRANSFER' || option.value === 'CHECK', option.value);
    }
  });
});

describe('an amount typed in a form', () => {
  test('whole pesos, thousands commas and one or two decimals are read', () => {
    assert.deepEqual(m.parseMoneyInput('1500'), { ok: true, value: '1500.00' });
    assert.deepEqual(m.parseMoneyInput('1,500.50'), { ok: true, value: '1500.50' });
    assert.deepEqual(m.parseMoneyInput('  250  '), { ok: true, value: '250.00' });
    assert.deepEqual(m.parseMoneyInput('100.5'), { ok: true, value: '100.50' });
    assert.deepEqual(m.parseMoneyInput('0.29'), { ok: true, value: '0.29' });
    assert.deepEqual(m.parseMoneyInput('4.35'), { ok: true, value: '4.35' });
  });

  test('nothing, words, a minus sign, or a malformed number are refused', () => {
    for (const bad of ['', '   ', 'abc', '-5', '+5', '1e3', '1.2.3', '.5', '5.', '10.999', '₱100', '1 000']) {
      const result = m.parseMoneyInput(bad);
      assert.equal(result.ok, false, JSON.stringify(bad));
      assert.ok(result.message.length > 5, JSON.stringify(bad));
    }
  });

  test('zero is refused', () => {
    for (const zero of ['0', '0.00', '0.0']) assert.equal(m.parseMoneyInput(zero).ok, false, zero);
    assert.match(m.parseMoneyInput('0').message, /more than zero/);
  });

  test('an amount over the limit is refused and names the limit', () => {
    const over = m.parseMoneyInput('300', 250);
    assert.equal(over.ok, false);
    assert.match(over.message, /₱250\.00/);
    assert.equal(m.parseMoneyInput('250', 250).ok, true, 'exactly the limit is allowed');
    assert.equal(m.parseMoneyInput('250.01', '250.00').ok, false, 'a limit sent as text works too');
    assert.equal(m.parseMoneyInput('0.01', 0).ok, false, 'a limit of zero allows nothing');
  });

  test('an amount too big for the invoice is refused', () => {
    assert.equal(m.parseMoneyInput('99999999.99').ok, true);
    const big = m.parseMoneyInput('100000000');
    assert.equal(big.ok, false);
    assert.match(big.message, /too large/);
  });
});

describe('what the forms say will happen', () => {
  test('a refund that also lowers the price brings the invoice down with it', () => {
    // Paid ₱6,000 for six sessions, used two, and ₱4,000 is handed back.
    const p = m.previewRefund(summary(), '4000', true);
    assert.deepEqual(p, { invoiceTotal: 2000, paid: 2000, outstanding: 0, voided: false });
    assert.equal(m.previewLine(p), 'Afterwards: the invoice is ₱2,000.00, ₱2,000.00 paid, ₱0.00 still owed.');
  });

  test('a refund that keeps the price shows the unpaid amount again', () => {
    const p = m.previewRefund(summary(), '4000', false);
    assert.deepEqual(p, { invoiceTotal: 6000, paid: 2000, outstanding: 4000, voided: false });
  });

  test('refunding everything while lowering the price voids the invoice and says so', () => {
    const p = m.previewRefund(summary(), '6000', true);
    assert.equal(p.voided, true);
    assert.equal(p.invoiceTotal, 0);
    assert.equal(p.paid, 0);
    assert.match(m.previewLine(p), /voided/);
  });

  test('refunding everything while keeping the price does not void it', () => {
    const p = m.previewRefund(summary(), '6000', false);
    assert.equal(p.voided, false);
    assert.equal(p.outstanding, 6000);
  });

  test('lowering what is owed brings the invoice down and leaves what was paid alone', () => {
    const p = m.previewAdjustment(summary({ invoice_total: '7200.00', paid: '3000.00', outstanding: '4200.00' }), '1000');
    assert.deepEqual(p, { invoiceTotal: 6200, paid: 3000, outstanding: 3200, voided: false });
  });

  test('lowering everything that is owed on an unpaid package voids the invoice', () => {
    const p = m.previewAdjustment(summary({ invoice_total: '7200.00', paid: '0.00', outstanding: '7200.00' }), '7200');
    assert.equal(p.voided, true);
  });

  test('what is still owed is never shown below zero', () => {
    const p = m.previewAdjustment(summary({ invoice_total: '1000.00', paid: '1000.00' }), '500');
    assert.equal(p.outstanding, 0);
  });
});

describe('a row of the payment history', () => {
  test('the method line joins what was given and leaves out what was not', () => {
    assert.equal(m.methodLine({ method_display: 'GCash', bank_display: '', reference_number: 'G-100' }), 'GCash · Ref G-100');
    assert.equal(m.methodLine({ method_display: 'Bank Transfer', bank_display: 'BDO Unibank', reference_number: 'T-7' }), 'Bank Transfer · BDO Unibank · Ref T-7');
    assert.equal(m.methodLine({ method_display: 'Cash', bank_display: '', reference_number: '' }), 'Cash');
  });

  test('a refund row says Refund and a payment row says Payment', () => {
    assert.equal(m.rowKindLabel({ kind: 'REFUND' }), 'Refund');
    assert.equal(m.rowKindLabel({ kind: 'PAYMENT' }), 'Payment');
  });
});

describe('the package history words money entries', () => {
  const entry = (action, changes) => ({
    id: 1,
    action,
    action_display: action,
    user: 1,
    user_name: 'Owner',
    appointment: null,
    reason: '',
    created_at: '2026-12-26T01:00:00Z',
    changes,
  });

  test('a payment says how much, how it was paid, the receipt and what is still owed', () => {
    const lines = history.describeHistoryEntry(
      entry('PAYMENT_RECORDED', { amount: '3000.00', method: 'GCASH', receipt_number: 'R-1', reference_number: 'G-100', balance_due: '4200.00' }),
    );
    assert.equal(lines[0], 'Payment of ₱3,000.00 recorded (GCash).');
    assert.ok(lines.includes('Receipt R-1, reference G-100.'), lines.join(' | '));
    assert.ok(lines.includes('₱4,200.00 still owed.'), lines.join(' | '));
  });

  test('a note typed with a payment is shown as a note, not as a reason', () => {
    const lines = history.describeHistoryEntry(entry('PAYMENT_RECORDED', { amount: '100.00', method: 'CASH', payment_note: 'Paid at the front desk' }));
    assert.ok(lines.includes('Note: Paid at the front desk'), lines.join(' | '));
    assert.ok(!lines.some((l) => /reason/i.test(l)), lines.join(' | '));
  });

  test('a payment that clears the invoice says nothing is owed', () => {
    const lines = history.describeHistoryEntry(entry('PAYMENT_RECORDED', { amount: '4200.00', method: 'CASH', balance_due: '0.00' }));
    assert.ok(lines.includes('Nothing is owed.'), lines.join(' | '));
  });

  test('a refund that lowered the price says from what to what', () => {
    const lines = history.describeHistoryEntry(
      entry('REFUND_ISSUED', { amount: '4000.00', method: 'CASH', lowered_price: true, invoice_total_before: '6000.00', invoice_total: '2000.00', balance_due: '0.00' }),
    );
    assert.equal(lines[0], 'Refund of ₱4,000.00 given (Cash).');
    assert.ok(lines.includes('The invoice was lowered by the same amount, from ₱6,000.00 to ₱2,000.00.'), lines.join(' | '));
  });

  test('a refund that kept the price says so', () => {
    const lines = history.describeHistoryEntry(entry('REFUND_ISSUED', { amount: '500.00', method: 'CASH', lowered_price: false, balance_due: '500.00' }));
    assert.ok(lines.includes('The package price was kept.'), lines.join(' | '));
    assert.ok(lines.includes('₱500.00 still owed.'), lines.join(' | '));
  });

  test('lowering what is owed says by how much and from what to what', () => {
    const lines = history.describeHistoryEntry(entry('BALANCE_ADJUSTED', { amount: '500.00', invoice_total_before: '7200.00', invoice_total: '6700.00' }));
    assert.equal(lines[0], 'Amount owed lowered by ₱500.00, from ₱7,200.00 to ₱6,700.00.');
  });

  test('an older entry without the totals still reads', () => {
    const lines = history.describeHistoryEntry(entry('BALANCE_ADJUSTED', { amount: '500.00' }));
    assert.equal(lines[0], 'Amount owed lowered by ₱500.00.');
  });
});

describe('picking a package for an appointment when payment is required first', () => {
  const PHYSIO = 1;
  const MASSAGE = 2;
  const item = (service, remaining) => ({ id: service, service, service_name: 'Service', service_color: '#000', quantity: 6, used: 6 - remaining, remaining });
  const pkg = (id, overrides = {}) => ({
    id,
    title: '6 Physiotherapy Sessions',
    status: 'ACTIVE',
    package_status: 'ACTIVE',
    is_expired: false,
    expires_on: null,
    created_at: '2026-12-20T12:00:00Z',
    payment_block_reason: null,
    items: [item(PHYSIO, 6)],
    ...overrides,
  });

  test('a Pending package that fits the service is listed as waiting for payment, not as a choice', () => {
    const choices = s.choosePackagesFor([pkg(1, { package_status: 'PENDING', payment_block_reason: 'Pay first.' })], PHYSIO);
    assert.equal(choices.eligible.length, 0);
    assert.equal(choices.awaitingPayment.length, 1);
    assert.equal(choices.awaitingPayment[0].id, 1);
  });

  test('an Active package is a choice, a Pending one beside it is not', () => {
    const choices = s.choosePackagesFor([pkg(1, { package_status: 'PENDING' }), pkg(2)], PHYSIO);
    assert.deepEqual(choices.eligible.map((p) => p.id), [2]);
    assert.deepEqual(choices.awaitingPayment.map((p) => p.id), [1]);
  });

  test('the service, the expiry and the sessions left are checked before payment, as the server does', () => {
    const pending = { package_status: 'PENDING' };
    const notIncluded = s.choosePackagesFor([pkg(1, pending)], MASSAGE);
    assert.equal(notIncluded.notIncluded, 1);
    assert.equal(notIncluded.awaitingPayment.length, 0);

    const expired = s.choosePackagesFor([pkg(1, { ...pending, is_expired: true })], PHYSIO);
    assert.equal(expired.expired, 1);
    assert.equal(expired.awaitingPayment.length, 0);

    const usedUp = s.choosePackagesFor([pkg(1, { ...pending, items: [item(PHYSIO, 0)] })], PHYSIO);
    assert.equal(usedUp.usedUp, 1);
    assert.equal(usedUp.awaitingPayment.length, 0);
  });

  test('an older server without package_status keeps working: the package is a choice', () => {
    const old = pkg(1);
    delete old.package_status;
    const choices = s.choosePackagesFor([old], PHYSIO);
    assert.equal(choices.eligible.length, 1);
    assert.equal(choices.awaitingPayment.length, 0);
  });

  test('packages waiting for payment are listed oldest purchase first', () => {
    const newer = pkg(2, { package_status: 'PENDING', created_at: '2026-12-22T12:00:00Z' });
    const older = pkg(1, { package_status: 'PENDING', created_at: '2026-12-21T12:00:00Z' });
    assert.deepEqual(s.choosePackagesFor([newer, older], PHYSIO).awaitingPayment.map((p) => p.id), [1, 2]);
  });

  test('when only a package waiting for payment is left, the message says so', () => {
    const choices = s.choosePackagesFor([pkg(1, { package_status: 'PENDING' })], PHYSIO);
    assert.equal(
      s.noPackageMessage(choices, 'Physio Session'),
      "None of this patient's active packages can be used for Physio Session: one is waiting for payment.",
    );
  });

  test('several packages waiting for payment are counted, and listed with the other reasons', () => {
    const choices = s.choosePackagesFor(
      [pkg(1, { package_status: 'PENDING' }), pkg(2, { package_status: 'PENDING' }), pkg(3, { is_expired: true })],
      PHYSIO,
    );
    assert.equal(
      s.noPackageMessage(choices, 'Physio Session'),
      "None of this patient's active packages can be used for Physio Session: 2 are waiting for payment; one has expired.",
    );
  });

  test('a caller that sends no awaitingPayment list still gets the old messages', () => {
    const old = { eligible: [], expired: 0, usedUp: 0, notIncluded: 0 };
    assert.equal(s.noPackageMessage(old, 'Physio Session'), 'This patient has no active package.');
    assert.equal(
      s.noPackageMessage({ ...old, usedUp: 1 }, 'Physio Session'),
      "None of this patient's active packages can be used for Physio Session: one has no session left for it.",
    );
  });
});
