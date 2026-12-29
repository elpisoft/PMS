import { format, parseISO } from 'date-fns';
import type { PrivatePackage, PrivatePackageHistoryEntry, PrivatePackageItem } from './privatePackages.api';
import { progressSegments } from './privatePackageSessions';

/**
 * What the package dashboard shows and how it words it (client concern 8.F, 2026-12-27).
 *
 * The dashboard is one window per package. It reads the numbers the server already works out (sessions purchased,
 * completed, booked and remaining for each service, the package status and expiry, the payment status and what is
 * owed, the appointments, and the history) and only arranges and words them. Nothing is calculated here that the server
 * does not already say, and nothing is hidden here that the server still sends: the server leaves the money out of the
 * reply for a person who may not record payments, and `showsMoney` only follows that.
 */

/**
 * Whether this package reply carries the money (price, invoice, payment status, what is owed). The server sets
 * `money_visible` to false for a Practitioner or a read-only user and then sends none of it. A reply from a server that
 * predates the flag still carries the money, so only an explicit false hides it.
 */
export const showsMoney = (pkg: Pick<PrivatePackage, 'money_visible'>): boolean => pkg.money_visible !== false;

/** Said where the payment panel would be, so a clinician understands why there is none. */
export const MONEY_HIDDEN_NOTE =
  'Prices and payments are not shown to your role. The front desk and Branch Manager handle them.';

// ── The package's own dates ──────────────────────────────────────────────────

/** "Purchased Dec 27, 2026". */
export const purchasedLine = (pkg: Pick<PrivatePackage, 'created_at'>): string =>
  `Purchased ${format(new Date(pkg.created_at), 'MMM d, yyyy')}`;

/** "Valid until Jan 26, 2027", "Expired Dec 1, 2026", or "No expiry date" when the package does not expire. */
export const validityLine = (pkg: Pick<PrivatePackage, 'expires_on' | 'is_expired'>): string => {
  if (!pkg.expires_on) return 'No expiry date';
  return `${pkg.is_expired ? 'Expired' : 'Valid until'} ${format(parseISO(pkg.expires_on), 'MMM d, yyyy')}`;
};

// ── The services of the package ──────────────────────────────────────────────

export type ServiceRow = {
  id: number;
  service: number;
  name: string;
  color: string;
  allocated: number;
  completed: number;
  booked: number;
  remaining: number;
  /** "3 left of 6". */
  headline: string;
  /** "2 completed · 1 booked": the booked part is left out when nothing is booked. */
  detail: string;
  completedPct: number;
  bookedPct: number;
};

const DEFAULT_SERVICE_COLOR = '#0D9488';

const serviceRow = (item: PrivatePackageItem): ServiceRow => {
  const { completedPct, bookedPct } = progressSegments({
    purchased: item.quantity,
    completed: item.completed,
    booked: item.booked,
    remaining: item.remaining,
  });
  return {
    id: item.id,
    service: item.service,
    name: item.service_name,
    color: item.service_color || DEFAULT_SERVICE_COLOR,
    allocated: item.quantity,
    completed: item.completed,
    booked: item.booked,
    remaining: item.remaining,
    headline: `${item.remaining} left of ${item.quantity}`,
    detail: item.booked > 0 ? `${item.completed} completed · ${item.booked} booked` : `${item.completed} completed`,
    completedPct,
    bookedPct,
  };
};

/** One row per service of the package, in the order the package lists them, each with its own allocation. */
export const serviceRows = (pkg: Pick<PrivatePackage, 'items'>): ServiceRow[] => pkg.items.map(serviceRow);

// ── The history ──────────────────────────────────────────────────────────────

export type HistoryFilter = 'ALL' | 'SESSIONS' | 'PAYMENTS' | 'CHANGES';

export const HISTORY_FILTER_LABEL: Record<HistoryFilter, string> = {
  ALL: 'All',
  SESSIONS: 'Sessions',
  PAYMENTS: 'Payments',
  CHANGES: 'Changes',
};

const SESSION_ACTIONS = [
  'APPOINTMENT_ASSIGNED',
  'APPOINTMENT_UNASSIGNED',
  'SESSION_USED',
  'SESSION_RESTORED',
  'SESSION_RELEASED',
  // The Owner changed how many sessions the package has (client concern 8.G): kept with the deductions and reversals.
  'SESSIONS_ADJUSTED',
];
const PAYMENT_ACTIONS = ['PAYMENT_RECORDED', 'REFUND_ISSUED', 'BALANCE_ADJUSTED'];

/** Where an entry belongs: the appointments and sessions, the money, or an edit of the package itself. */
export const historyCategory = (action: string): Exclude<HistoryFilter, 'ALL'> => {
  if (SESSION_ACTIONS.includes(action)) return 'SESSIONS';
  if (PAYMENT_ACTIONS.includes(action)) return 'PAYMENTS';
  return 'CHANGES';
};

/** The filter chips on offer. The Payments chip is left out for a person who is not sent the money entries at all. */
export const historyFilters = (showMoney: boolean): HistoryFilter[] =>
  showMoney ? ['ALL', 'SESSIONS', 'PAYMENTS', 'CHANGES'] : ['ALL', 'SESSIONS', 'CHANGES'];

export const filterHistory = (entries: PrivatePackageHistoryEntry[], filter: HistoryFilter): PrivatePackageHistoryEntry[] =>
  filter === 'ALL' ? entries : entries.filter((entry) => historyCategory(entry.action) === filter);

export const historyCounts = (entries: PrivatePackageHistoryEntry[]): Record<HistoryFilter, number> => ({
  ALL: entries.length,
  SESSIONS: filterHistory(entries, 'SESSIONS').length,
  PAYMENTS: filterHistory(entries, 'PAYMENTS').length,
  CHANGES: filterHistory(entries, 'CHANGES').length,
});

/** The sentence under the chips when a filter has nothing in it. */
export const emptyHistoryText = (filter: HistoryFilter): string => {
  if (filter === 'SESSIONS') return 'No appointment has been added to this package yet.';
  if (filter === 'PAYMENTS') return 'No payment, refund or adjustment has been recorded yet.';
  if (filter === 'CHANGES') return 'The package has not been edited since it was added.';
  return 'No history recorded.';
};

/**
 * One value that changes whenever something shown in the dashboard's lists changes: an edit, a session used or given
 * back, a payment or a refund. It goes into the query keys of the appointment list and the history, so they are read
 * again at once instead of showing what they showed before. The money parts are empty for a person who is not sent them.
 */
export const activityStamp = (
  pkg: Pick<
    PrivatePackage,
    'updated_at' | 'completed_sessions' | 'booked_sessions' | 'invoice_amount_paid' | 'outstanding_amount' | 'refunded_amount'
  >,
): string =>
  [
    pkg.updated_at,
    pkg.completed_sessions,
    pkg.booked_sessions,
    pkg.invoice_amount_paid ?? '',
    pkg.outstanding_amount ?? '',
    pkg.refunded_amount ?? '',
  ].join('|');

// ── Tabs ─────────────────────────────────────────────────────────────────────

export type DashboardTab = 'sessions' | 'history';

export const DASHBOARD_TABS: { id: DashboardTab; label: string }[] = [
  { id: 'sessions', label: 'Sessions' },
  { id: 'history', label: 'Edit History' },
];

/** The tab after pressing an arrow key on the current one. The tabs wrap around. */
export const nextTab = (current: DashboardTab, key: 'ArrowLeft' | 'ArrowRight'): DashboardTab => {
  const index = DASHBOARD_TABS.findIndex((tab) => tab.id === current);
  const step = key === 'ArrowRight' ? 1 : -1;
  return DASHBOARD_TABS[(index + step + DASHBOARD_TABS.length) % DASHBOARD_TABS.length].id;
};
