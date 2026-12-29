import React, { useEffect, useId, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Banknote, Package, X } from 'lucide-react';
import { usePermissions } from '@/hooks/usePermissions';
import {
  getPrivatePackageHistory,
  getPrivatePackageUsedSessions,
  privatePackageErrorMessage,
} from '../privatePackages.api';
import type { PrivatePackage } from '../privatePackages.api';
import {
  PACKAGE_STATUS_LABEL,
  PACKAGE_STATUS_STYLE,
  PAYMENT_STATUS_LABEL,
  PAYMENT_STATUS_STYLE,
  canRecordPayment,
  formatPeso,
  outstandingOf,
  packageStatusHint,
  packageStatusOf,
  paymentStatusOf,
} from '../privatePackagePayments';
import type { MoneyMode } from '../privatePackagePayments';
import { packageTally, progressSegments } from '../privatePackageSessions';
import {
  DASHBOARD_TABS,
  MONEY_HIDDEN_NOTE,
  activityStamp,
  nextTab,
  purchasedLine,
  serviceRows,
  showsMoney,
  validityLine,
} from '../privatePackageDashboard';
import type { DashboardTab } from '../privatePackageDashboard';
import { PackageHistorySection } from './PackageHistorySection';
import { PackageSessionsSection } from './PackageSessionsSection';

interface PrivatePackageDashboardProps {
  /** The live row from the package list. The window follows it, so a payment or a completed visit shows at once. */
  pkg: PrivatePackage | null;
  onClose: () => void;
  /** Open the payments window above this one. `startWith: 'pay'` opens its Record payment form straight away. */
  onOpenPayments: (pkg: PrivatePackage, startWith: MoneyMode | null) => void;
  /** True while the payments window is open above this one, so Escape is left to it. */
  paymentsOpen: boolean;
  /**
   * Open the Adjust sessions window above this one. Given only to the Owner (client concern 8.G): without it there is no
   * button, and the server refuses anyone else anyway.
   */
  onAdjustSessions?: (pkg: PrivatePackage) => void;
  /** True while the Adjust sessions window is open above this one, so Escape is left to it. */
  adjustOpen?: boolean;
}

type ServiceRowView = ReturnType<typeof serviceRows>[number];

/** A service's colour dot, its name and its small progress bar: the same in the table and in the narrow-screen card. */
const ServiceLabel: React.FC<{ row: ServiceRowView }> = ({ row }) => (
  <>
    <span className="inline-flex items-center gap-2 text-gray-900 font-medium">
      <span className="w-2 h-2 rounded-full shrink-0" style={{ background: row.color }} />
      {row.name}
    </span>
    <div
      role="img"
      aria-label={`${row.name}: ${row.completed} completed, ${row.booked} booked, ${row.remaining} remaining of ${row.allocated}`}
      className="flex w-full max-w-[10rem] bg-gray-100 rounded-full h-1 mt-1.5 overflow-hidden"
    >
      <div className="h-1 bg-emerald-500" style={{ width: `${row.completedPct}%` }} />
      <div className="h-1 bg-sky-300" style={{ width: `${row.bookedPct}%` }} />
    </div>
  </>
);

const Tile: React.FC<{ label: string; value: string | number; hint?: string; tone?: 'alert' | 'good'; small?: boolean }> = ({
  label,
  value,
  hint,
  tone,
  small,
}) => (
  <div className="rounded-xl border border-gray-200 bg-white px-3 py-2.5">
    <dt className="text-xs text-gray-500">{label}</dt>
    <dd
      className={`${small ? 'text-sm break-all' : 'text-lg'} font-semibold mt-0.5 tabular-nums ${
        tone === 'alert' ? 'text-red-700' : tone === 'good' ? 'text-emerald-700' : 'text-gray-900'
      }`}
    >
      {value}
    </dd>
    {hint && <p className="text-xs text-gray-500 mt-0.5">{hint}</p>}
  </div>
);

/**
 * One window with everything about a package (client concern 8.F, 2026-12-27), opened from the patient's Private Package
 * Sessions page: its name, purchase date, expiry and status; the services and how many sessions each has, has completed,
 * has booked and has left; the payment status and what is still owed; the appointments that use it; and the history of
 * every deduction, reversal, payment and edit.
 *
 * It replaces the separate "View sessions" and "Edit History" windows, which are now its two tabs. What each person sees
 * follows the client's table: the Owner, Branch Manager, front desk and Finance see the money and can record a payment; a
 * clinician sees the balances, the status, the expiry, the appointments and the session history, and no price, invoice,
 * payment status or amount (the server does not send them, see services/package_access.py).
 */
export const PrivatePackageDashboard: React.FC<PrivatePackageDashboardProps> = ({ pkg, ...rest }) => {
  if (!pkg) return null;
  // Mounted only while a package is open and again for another one, so the tab always starts on Sessions.
  return <DashboardWindow key={pkg.id} pkg={pkg} {...rest} />;
};

const DashboardWindow: React.FC<Omit<PrivatePackageDashboardProps, 'pkg'> & { pkg: PrivatePackage }> = ({
  pkg,
  onClose,
  onOpenPayments,
  paymentsOpen,
  onAdjustSessions,
  adjustOpen = false,
}) => {
  const { canEdit } = usePermissions();
  const baseId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const [tab, setTab] = useState<DashboardTab>('sessions');

  const money = showsMoney(pkg);
  const stamp = activityStamp(pkg);
  const status = packageStatusOf(pkg);
  const hint = packageStatusHint(pkg);
  const tally = packageTally(pkg);
  const bar = progressSegments(tally);
  const services = serviceRows(pkg);

  const sessions = useQuery({
    queryKey: ['private-package-used-sessions', pkg.id, stamp],
    queryFn: () => getPrivatePackageUsedSessions(pkg.id),
  });
  const history = useQuery({
    queryKey: ['private-package-history', pkg.id, stamp],
    queryFn: () => getPrivatePackageHistory(pkg.id),
  });

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !paymentsOpen && !adjustOpen) onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose, paymentsOpen, adjustOpen]);

  const tabId = (id: DashboardTab) => `${baseId}-tab-${id}`;
  const panelId = (id: DashboardTab) => `${baseId}-panel-${id}`;

  const onTabKey = (event: React.KeyboardEvent) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    const next = nextTab(tab, event.key);
    setTab(next);
    requestAnimationFrame(() => document.getElementById(tabId(next))?.focus());
  };

  const payment = money ? paymentStatusOf(pkg) : null;
  const mayRecord = money && canEdit('invoices') && canRecordPayment(pkg);
  const owed = money ? outstandingOf(pkg) : 0;
  const refunded = Number(pkg.refunded_amount ?? 0);
  const tabCount = (id: DashboardTab): number | null => (id === 'sessions' ? pkg.used_sessions : history.data?.length ?? null);

  return (
    <>
      <div className="fixed inset-0 bg-black/40 backdrop-blur-sm z-[100]" onClick={onClose} />
      <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 pointer-events-none">
        <div
          ref={dialogRef}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby={`${baseId}-title`}
          className="w-full max-w-4xl max-h-[90vh] flex flex-col bg-white rounded-2xl shadow-xl pointer-events-auto overflow-hidden outline-none"
        >
          {/* Header: the package, when it was bought and until when it is valid, and its status */}
          <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-gray-100 bg-gray-50/50 shrink-0">
            <div className="flex items-start gap-3 min-w-0">
              <div className="w-9 h-9 rounded-full bg-sky-100 flex items-center justify-center shrink-0">
                <Package className="w-4 h-4 text-sky-600" />
              </div>
              <div className="min-w-0">
                <h3 id={`${baseId}-title`} className="text-base font-semibold text-gray-900">
                  {pkg.title}
                </h3>
                <p className="text-xs text-gray-500">
                  {[pkg.patient_name, purchasedLine(pkg), validityLine(pkg)].filter(Boolean).join(' · ')}
                </p>
                {money && pkg.invoice_number && <p className="text-xs text-gray-400">Invoice {pkg.invoice_number}</p>}
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span
                title={hint || undefined}
                className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${PACKAGE_STATUS_STYLE[status]}`}
              >
                {PACKAGE_STATUS_LABEL[status]}
              </span>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close"
                className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-full transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          <div className="overflow-y-auto px-6 py-5 space-y-5">
            {(status === 'PENDING' || status === 'EXPIRED') && hint && (
              <p
                role="status"
                className={`text-xs rounded-xl px-3 py-2 border ${
                  status === 'PENDING' ? 'text-orange-900 bg-orange-50 border-orange-200' : 'text-red-800 bg-red-50 border-red-200'
                }`}
              >
                {hint}
              </p>
            )}

            {/* Sessions: bought, done, held and left */}
            <section aria-label="Sessions">
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <Tile label="Purchased" value={tally.purchased} />
                <Tile label="Completed" value={tally.completed} />
                <Tile label="Booked" value={tally.booked} hint={tally.booked > 0 ? 'Held, used when completed' : undefined} />
                <Tile label="Remaining" value={tally.remaining} tone={tally.remaining <= 0 ? 'alert' : 'good'} />
              </dl>
              <div
                role="img"
                aria-label={`${tally.completed} completed, ${tally.booked} booked, ${tally.remaining} remaining of ${tally.purchased} sessions`}
                className="flex w-full bg-gray-100 rounded-full h-2 mt-3 overflow-hidden"
              >
                <div
                  className={`h-2 ${tally.remaining <= 0 ? 'bg-red-500' : tally.remaining <= 2 ? 'bg-amber-500' : 'bg-emerald-500'}`}
                  style={{ width: `${bar.completedPct}%` }}
                />
                <div className="h-2 bg-sky-300" style={{ width: `${bar.bookedPct}%` }} />
              </div>
            </section>

            {/* The services and each one's own allocation */}
            <section aria-label="Services in this package">
              <div className="flex items-center justify-between gap-3 mb-2">
                <h4 className="text-xs font-semibold uppercase tracking-wide text-gray-500">Services in this package</h4>
                {onAdjustSessions && (
                  <button
                    type="button"
                    onClick={() => onAdjustSessions(pkg)}
                    className="whitespace-nowrap text-xs font-semibold text-sky-700 hover:text-sky-800 hover:underline"
                  >
                    Adjust sessions
                  </button>
                )}
              </div>
              {/* A narrow screen: one card per service, so the four numbers never need a sideways scroll */}
              <ul className="sm:hidden border border-gray-200 rounded-xl divide-y divide-gray-100">
                {services.map((row) => (
                  <li key={row.id} className="px-3 py-2.5">
                    <ServiceLabel row={row} />
                    <dl className="mt-2 grid grid-cols-4 gap-1 text-center text-xs text-gray-500">
                      <div>
                        <dt>Allocated</dt>
                        <dd className="text-sm tabular-nums text-gray-700">{row.allocated}</dd>
                      </div>
                      <div>
                        <dt>Completed</dt>
                        <dd className="text-sm tabular-nums text-gray-700">{row.completed}</dd>
                      </div>
                      <div>
                        <dt>Booked</dt>
                        <dd className="text-sm tabular-nums text-gray-700">{row.booked}</dd>
                      </div>
                      <div>
                        <dt>Remaining</dt>
                        <dd className={`text-sm tabular-nums font-semibold ${row.remaining > 0 ? 'text-emerald-700' : 'text-gray-400'}`}>
                          {row.remaining}
                        </dd>
                      </div>
                    </dl>
                  </li>
                ))}
              </ul>
              <div className="hidden sm:block border border-gray-200 rounded-xl overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500">
                    <tr>
                      <th className="text-left font-semibold px-3 py-2.5">Service</th>
                      <th className="text-right font-semibold px-3 py-2.5">Allocated</th>
                      <th className="text-right font-semibold px-3 py-2.5">Completed</th>
                      <th className="text-right font-semibold px-3 py-2.5">Booked</th>
                      <th className="text-right font-semibold px-3 py-2.5">Remaining</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {services.map((row) => (
                      <tr key={row.id} className="align-middle">
                        <td className="px-3 py-2.5 min-w-[11rem]">
                          <ServiceLabel row={row} />
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-gray-700">{row.allocated}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-gray-700">{row.completed}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-gray-700">{row.booked}</td>
                        <td
                          className={`px-3 py-2.5 text-right tabular-nums font-semibold ${
                            row.remaining > 0 ? 'text-emerald-700' : 'text-gray-400'
                          }`}
                        >
                          {row.remaining}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-gray-500 mt-2">
                Each service has its own sessions: a session of one service cannot be used for another. Remaining is what was
                purchased, less what is completed or booked.
              </p>
            </section>

            {/* Payment: only for a person the server sends the money to */}
            {money && payment ? (
              <section aria-label="Payment" className="rounded-xl border border-gray-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-sm text-gray-600">
                    Payment
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${PAYMENT_STATUS_STYLE[payment]}`}>
                      {PAYMENT_STATUS_LABEL[payment]}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {mayRecord && (
                      <button
                        type="button"
                        onClick={() => onOpenPayments(pkg, 'pay')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-sky-600 text-white text-xs font-semibold rounded-lg hover:bg-sky-700 shadow-sm"
                      >
                        <Banknote className="w-3.5 h-3.5" />
                        Record payment
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onOpenPayments(pkg, null)}
                      className="px-3 py-1.5 text-xs font-medium text-sky-700 rounded-lg border border-sky-200 bg-sky-50 hover:bg-sky-100"
                    >
                      Payments and refunds
                    </button>
                  </div>
                </div>
                <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-3">
                  <Tile label="Price" value={formatPeso(pkg.price)} />
                  <Tile label="Paid" value={formatPeso(pkg.invoice_amount_paid)} />
                  <Tile label="Still owed" value={formatPeso(owed)} tone={owed > 0 ? 'alert' : 'good'} />
                  {refunded > 0 ? (
                    <Tile label="Refunded" value={formatPeso(refunded)} />
                  ) : (
                    <Tile label="Invoice" value={pkg.invoice_number ?? 'None yet'} small />
                  )}
                </dl>
              </section>
            ) : (
              <p className="text-xs text-gray-500 rounded-xl border border-dashed border-gray-200 px-3 py-2">{MONEY_HIDDEN_NOTE}</p>
            )}

            {/* The appointments and the history */}
            <section aria-label="Appointments and history">
              <div role="tablist" aria-label="Package details" className="flex gap-1 border-b border-gray-200" onKeyDown={onTabKey}>
                {DASHBOARD_TABS.map((item) => {
                  const selected = tab === item.id;
                  const count = tabCount(item.id);
                  return (
                    <button
                      key={item.id}
                      id={tabId(item.id)}
                      type="button"
                      role="tab"
                      aria-selected={selected}
                      aria-controls={panelId(item.id)}
                      tabIndex={selected ? 0 : -1}
                      onClick={() => setTab(item.id)}
                      className={`px-4 py-2 text-sm font-medium -mb-px border-b-2 transition-colors ${
                        selected ? 'border-sky-600 text-sky-700' : 'border-transparent text-gray-500 hover:text-gray-800'
                      }`}
                    >
                      {item.label}
                      {count !== null && (
                        <>
                          {' '}
                          <span className={`ml-0.5 text-xs ${selected ? 'text-sky-500' : 'text-gray-400'}`}>{count}</span>
                        </>
                      )}
                    </button>
                  );
                })}
              </div>
              <div role="tabpanel" id={panelId(tab)} aria-labelledby={tabId(tab)} className="pt-4">
                {tab === 'sessions' ? (
                  <PackageSessionsSection
                    rows={sessions.data ?? []}
                    isLoading={sessions.isLoading}
                    error={sessions.error ? privatePackageErrorMessage(sessions.error, 'Failed to load the sessions.') : null}
                  />
                ) : (
                  <PackageHistorySection
                    entries={history.data ?? []}
                    isLoading={history.isLoading}
                    error={history.error ? privatePackageErrorMessage(history.error, 'Failed to load the edit history.') : null}
                    showMoney={money}
                  />
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </>
  );
};
