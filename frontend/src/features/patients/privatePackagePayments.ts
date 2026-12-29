import type {
  PackageDisplayStatus,
  PackageMoneySummary,
  PackagePaymentMethod,
  PackagePaymentRow,
  PackagePaymentStatus,
  PaymentPolicy,
  PrivatePackage,
} from './privatePackages.api';

/**
 * How the money of a Private Package Session reads on screen (client concern 8.E, 2026-12-26).
 *
 * A package has two statuses that are shown side by side and never mixed up: the payment status (Unpaid, Partially paid,
 * Paid, or No charge) and the package status (Pending, Active, Completed, Expired, Cancelled). The server works out both
 * and every rule; this file only words them for the screens, picks which buttons to offer, and checks what is typed in
 * the forms before it is sent. The server checks it all again.
 */

/** Which of the three money forms is open in the payments window. */
export type MoneyMode = 'pay' | 'refund' | 'adjust';

/** The React Query key of one package's payments, used by the window and by the forms that refresh it. */
export const moneyKey = (packageId: number | undefined) => ['private-package-money', packageId] as const;

const CENTS = 100;
/** The invoice amounts have ten digits and two decimals, so nothing above 99,999,999.99 can be saved. */
const MAX_CENTS = 9_999_999_999;

const toCents = (value: string | number | null | undefined): number => Math.round(Number(value ?? 0) * CENTS);

/** "₱7,200.00", or "−₱4,800.00" for a negative amount such as a refund. */
export const formatPeso = (value: string | number | null | undefined): string => {
  const cents = toCents(value);
  const body = (Math.abs(cents) / CENTS).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${cents < 0 ? '−' : ''}₱${body}`;
};

// ── The two statuses ────────────────────────────────────────────────────────

export const PAYMENT_STATUS_LABEL: Record<PackagePaymentStatus, string> = {
  UNPAID: 'Unpaid',
  PARTIALLY_PAID: 'Partially paid',
  PAID: 'Paid',
  NO_CHARGE: 'No charge',
};

export const PAYMENT_STATUS_STYLE: Record<PackagePaymentStatus, string> = {
  UNPAID: 'bg-red-50 text-red-700 border-red-200',
  PARTIALLY_PAID: 'bg-amber-100 text-amber-800 border-amber-200',
  PAID: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  NO_CHARGE: 'bg-gray-100 text-gray-600 border-gray-200',
};

export const PACKAGE_STATUS_LABEL: Record<PackageDisplayStatus, string> = {
  PENDING: 'Pending',
  ACTIVE: 'Active',
  COMPLETED: 'Completed',
  EXPIRED: 'Expired',
  CANCELLED: 'Cancelled',
};

export const PACKAGE_STATUS_STYLE: Record<PackageDisplayStatus, string> = {
  PENDING: 'bg-orange-100 text-orange-800 border-orange-200',
  ACTIVE: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  COMPLETED: 'bg-purple-100 text-purple-800 border-purple-200',
  EXPIRED: 'bg-red-50 text-red-700 border-red-200',
  CANCELLED: 'bg-gray-100 text-gray-600 border-gray-200',
};

type StatusFields = Pick<PrivatePackage, 'status' | 'is_expired'> & Partial<Pick<PrivatePackage, 'package_status'>>;

/**
 * The status to show. The server sends `package_status`; a reply from a server that does not know about it yet falls back
 * to the stored status, with Expired shown for an active package past its last day, so the screen still reads sensibly.
 */
export const packageStatusOf = (pkg: StatusFields): PackageDisplayStatus => {
  if (pkg.package_status) return pkg.package_status;
  if (pkg.status === 'ACTIVE' && pkg.is_expired) return 'EXPIRED';
  return pkg.status;
};

type PaymentFields = Pick<PrivatePackage, 'invoice' | 'invoice_total' | 'invoice_amount_paid' | 'invoice_balance_due' | 'price'> &
  Partial<Pick<PrivatePackage, 'payment_status' | 'outstanding_amount'>>;

/** The payment status; for an older server it is read from the invoice amounts, the way the list always did. */
export const paymentStatusOf = (pkg: PaymentFields): PackagePaymentStatus => {
  if (pkg.payment_status) return pkg.payment_status;
  if (!pkg.invoice) return Number(pkg.price) > 0 ? 'UNPAID' : 'NO_CHARGE';
  const balance = Number(pkg.invoice_balance_due ?? 0);
  if (balance <= 0) return Number(pkg.invoice_total ?? 0) > 0 ? 'PAID' : 'NO_CHARGE';
  return Number(pkg.invoice_amount_paid ?? 0) > 0 ? 'PARTIALLY_PAID' : 'UNPAID';
};

/** What is still owed, in pesos. */
export const outstandingOf = (pkg: PaymentFields): number => Number(pkg.outstanding_amount ?? pkg.invoice_balance_due ?? 0);

/** The one line that sums up the money of a package: "No charge", "Paid in full", "₱4,200.00 due" or "₱3,000.00 paid · ₱4,200.00 due". */
export const paymentLine = (pkg: PaymentFields): string => {
  const status = paymentStatusOf(pkg);
  if (status === 'NO_CHARGE') return 'No charge';
  if (status === 'PAID') return 'Paid in full';
  if (status === 'PARTIALLY_PAID') return `${formatPeso(pkg.invoice_amount_paid)} paid · ${formatPeso(outstandingOf(pkg))} due`;
  return `${formatPeso(outstandingOf(pkg))} due`;
};

/** A short hint for a status badge: why a package is Pending, or until when an Expired one was valid. */
export const packageStatusHint = (pkg: StatusFields & Pick<PrivatePackage, 'expires_on'> & Partial<Pick<PrivatePackage, 'payment_block_reason'>>): string => {
  const status = packageStatusOf(pkg);
  if (status === 'PENDING') return pkg.payment_block_reason || "Waiting for payment, under the clinic's payment rule.";
  if (status === 'EXPIRED') return `Expired on ${pkg.expires_on ?? 'its last day'}. No new appointment can be added.`;
  if (status === 'COMPLETED') return 'All the sessions are used.';
  return '';
};

// ── Filters ──────────────────────────────────────────────────────────────────

export const PACKAGE_FILTERS = ['ALL', 'PENDING', 'ACTIVE', 'COMPLETED', 'EXPIRED', 'CANCELLED'] as const;
export type PackageFilter = (typeof PACKAGE_FILTERS)[number];

export const packageFilterLabel = (filter: PackageFilter): string => (filter === 'ALL' ? 'All' : PACKAGE_STATUS_LABEL[filter]);

export const matchesPackageFilter = (pkg: StatusFields, filter: PackageFilter): boolean =>
  filter === 'ALL' || packageStatusOf(pkg) === filter;

// ── Which buttons to offer ───────────────────────────────────────────────────

/** A payment can be recorded while something is owed. A package with no invoice yet gets its invoice with the first payment. */
export const canRecordPayment = (pkg: PaymentFields): boolean => {
  const status = paymentStatusOf(pkg);
  return (status === 'UNPAID' || status === 'PARTIALLY_PAID') && outstandingOf(pkg) > 0;
};

/** Money can be handed back only while the net amount paid is more than nothing. */
export const canRefundPackage = (pkg: PaymentFields): boolean => !!pkg.invoice && Number(pkg.invoice_amount_paid ?? 0) > 0;

/** The amount owed can be lowered only on a real, open invoice that still has something owing. */
export const canAdjustBalance = (pkg: PaymentFields & Pick<PrivatePackage, 'invoice_status'>): boolean =>
  !!pkg.invoice && pkg.invoice_status !== 'CANCELLED' && outstandingOf(pkg) > 0;

// ── The clinic's payment rule (Manage > Clinical > Clinic Packages) ──────────

export const PAYMENT_POLICY_OPTIONS: { value: PaymentPolicy; label: string; description: string }[] = [
  {
    value: 'ANY',
    label: 'Any time',
    description: 'A package can be used whatever has been paid. This is how packages worked before the rule existed.',
  },
  {
    value: 'PARTIAL',
    label: 'After a first payment',
    description: 'A package can be used once a first payment is recorded, even while a balance is still owed.',
  },
  {
    value: 'FULL',
    label: 'Only when fully paid',
    description: 'A package can be used only when its invoice is paid in full.',
  },
];

// ── Forms ─────────────────────────────────────────────────────────────────────

export const PAYMENT_METHOD_OPTIONS: { value: PackagePaymentMethod; label: string }[] = [
  { value: 'CASH', label: 'Cash' },
  { value: 'GCASH', label: 'GCash' },
  { value: 'PAYMAYA', label: 'PayMaya' },
  { value: 'CREDIT_CARD', label: 'Credit card' },
  { value: 'DEBIT_CARD', label: 'Debit card' },
  { value: 'BANK_TRANSFER', label: 'Bank transfer' },
  { value: 'CHECK', label: 'Check' },
];

/** The banks the billing module knows. Only a bank transfer or a check asks for one. */
export const BANK_OPTIONS: { value: string; label: string }[] = [
  { value: 'BDO', label: 'BDO Unibank' },
  { value: 'METROBANK', label: 'Metrobank' },
  { value: 'BPI', label: 'BPI' },
  { value: 'LANDBANK', label: 'Landbank' },
  { value: 'PNB', label: 'PNB' },
  { value: 'SECURITY', label: 'Security Bank' },
  { value: 'CHINABANK', label: 'Chinabank' },
  { value: 'UNIONBANK', label: 'UnionBank' },
  { value: 'RCBC', label: 'RCBC' },
  { value: 'EASTWEST', label: 'EastWest Bank' },
  { value: 'DBP', label: 'DBP' },
  { value: 'AUB', label: 'AUB' },
];

export const methodAsksForBank = (method: PackagePaymentMethod): boolean => method === 'BANK_TRANSFER' || method === 'CHECK';

export type MoneyParse = { ok: true; value: string } | { ok: false; message: string };

/**
 * Read an amount typed in pesos: "1500", "1,500.50". It must be more than zero, have at most two decimals and, when `max`
 * is given, not be more than it. The result is a two-decimal string, which is what the server takes.
 */
export const parseMoneyInput = (text: string, max?: number | string): MoneyParse => {
  const cleaned = text.trim().replace(/,/g, '');
  if (!cleaned) return { ok: false, message: 'Enter an amount.' };
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) {
    return { ok: false, message: 'Enter the amount in pesos with at most two decimal places, for example 1500 or 1500.50.' };
  }
  const cents = toCents(cleaned);
  if (cents <= 0) return { ok: false, message: 'The amount must be more than zero.' };
  if (cents > MAX_CENTS) return { ok: false, message: 'That amount is too large.' };
  if (max !== undefined && cents > toCents(max)) return { ok: false, message: `The amount is more than ${formatPeso(max)}.` };
  return { ok: true, value: (cents / CENTS).toFixed(2) };
};

export type MoneyPreview = {
  invoiceTotal: number;
  paid: number;
  outstanding: number;
  /** The invoice drops to nothing, so it is voided. */
  voided: boolean;
};

const preview = (invoiceCents: number, paidCents: number): MoneyPreview => ({
  invoiceTotal: invoiceCents / CENTS,
  paid: paidCents / CENTS,
  outstanding: Math.max(invoiceCents - paidCents, 0) / CENTS,
  voided: invoiceCents <= 0,
});

/** The figures after a refund: what was paid goes down, and so does the invoice unless the price is kept. */
export const previewRefund = (summary: PackageMoneySummary, amount: number | string, lowerPrice: boolean): MoneyPreview => {
  const cents = toCents(amount);
  return preview(toCents(summary.invoice_total) - (lowerPrice ? cents : 0), toCents(summary.paid) - cents);
};

/** The figures after lowering what is owed: the invoice drops, what was paid does not. */
export const previewAdjustment = (summary: PackageMoneySummary, amount: number | string): MoneyPreview =>
  preview(toCents(summary.invoice_total) - toCents(amount), toCents(summary.paid));

export const previewLine = (p: MoneyPreview): string =>
  p.voided
    ? 'The invoice drops to ₱0.00 and is voided. Cancel the package as well if its unused sessions should not be used.'
    : `Afterwards: the invoice is ${formatPeso(p.invoiceTotal)}, ${formatPeso(p.paid)} paid, ${formatPeso(p.outstanding)} still owed.`;

// ── The history ──────────────────────────────────────────────────────────────

/** "GCash · BDO Unibank · Ref G-100", leaving out what was not given. */
export const methodLine = (row: Pick<PackagePaymentRow, 'method_display' | 'bank_display' | 'reference_number'>): string =>
  [row.method_display, row.bank_display, row.reference_number ? `Ref ${row.reference_number}` : ''].filter(Boolean).join(' · ');

export const rowKindLabel = (row: Pick<PackagePaymentRow, 'kind'>): string => (row.kind === 'REFUND' ? 'Refund' : 'Payment');
