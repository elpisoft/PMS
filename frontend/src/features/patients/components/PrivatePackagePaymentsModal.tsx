import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Banknote, HandCoins, Undo2, X } from 'lucide-react';
import { usePermissions } from '@/hooks/usePermissions';
import { getPackageMoney, privatePackageErrorMessage } from '../privatePackages.api';
import type { PackageMoney, PrivatePackage } from '../privatePackages.api';
import {
  PACKAGE_STATUS_LABEL,
  PACKAGE_STATUS_STYLE,
  PAYMENT_STATUS_LABEL,
  PAYMENT_STATUS_STYLE,
  canAdjustBalance,
  canRecordPayment,
  canRefundPackage,
  formatPeso,
  methodLine,
  moneyKey,
  packageStatusOf,
  paymentStatusOf,
  rowKindLabel,
} from '../privatePackagePayments';
import type { MoneyMode } from '../privatePackagePayments';
import { formatSessionDate, purchaseDetails } from '../privatePackageSessions';
import { AdjustBalanceForm, RecordPaymentForm, RefundForm } from './PackageMoneyForms';

interface PrivatePackagePaymentsModalProps {
  isOpen: boolean;
  onClose: () => void;
  pkg: PrivatePackage | null;
  /** Open with one of the forms already showing, for the "Record payment" button on the list. */
  startWith?: MoneyMode | null;
}

const Stat: React.FC<{ label: string; value: string; sub?: string; tone?: 'owed' | 'clear' }> = ({ label, value, sub, tone }) => (
  <div className="rounded-xl border border-gray-200 bg-white px-3 py-2.5">
    <dt className="text-xs text-gray-500">{label}</dt>
    <dd
      className={`text-base font-semibold mt-0.5 ${
        tone === 'owed' ? 'text-red-700' : tone === 'clear' ? 'text-emerald-700' : 'text-gray-900'
      }`}
    >
      {value}
    </dd>
    {sub && <p className="text-xs text-gray-500 mt-0.5">{sub}</p>}
  </div>
);

/**
 * The money of one package (client concern 8.E, 2026-12-26): what it costs, what has been paid and what is still owed,
 * every payment and refund with its receipt, and the buttons to record a payment, refund, or lower the amount owed.
 *
 * The payments belong to the package invoice, which is the same one Clients > Invoices shows, so the two can never
 * disagree. The buttons follow the client's role table: the Owner, Branch Manager, Staff and Finance record payments
 * (anyone who can edit invoices); only the Owner refunds or lowers the amount owed. The server enforces it too.
 */
export const PrivatePackagePaymentsModal: React.FC<PrivatePackagePaymentsModalProps> = ({ isOpen, onClose, pkg, startWith = null }) => {
  if (!isOpen || !pkg) return null;
  // The window below is mounted only while it is open, and again for another package or another starting form, so it
  // always begins in the right place without an effect copying props into state.
  return <PaymentsWindow key={`${pkg.id}-${startWith ?? ''}`} onClose={onClose} pkg={pkg} startWith={startWith} />;
};

const PaymentsWindow: React.FC<{ onClose: () => void; pkg: PrivatePackage; startWith: MoneyMode | null }> = ({
  onClose,
  pkg,
  startWith,
}) => {
  const queryClient = useQueryClient();
  const { canEdit, isOwner } = usePermissions();
  const [mode, setMode] = useState<MoneyMode | null>(startWith);

  const {
    data: money,
    isLoading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: moneyKey(pkg.id),
    queryFn: () => getPackageMoney(pkg.id),
  });

  // After an action the reply carries the fresh package row, so the badges and buttons follow the money straight away.
  const current = money?.package ?? pkg;
  const summary = money?.summary;
  const payment = paymentStatusOf(current);
  const status = packageStatusOf(current);
  const mayRecord = canEdit('invoices') && canRecordPayment(current);
  const mayRefund = isOwner && canRefundPackage(current);
  const mayAdjust = isOwner && canAdjustBalance(current);
  const noAction = !mayRecord && !mayRefund && !mayAdjust;

  const saved = (next: PackageMoney) => {
    queryClient.setQueryData(moneyKey(pkg.id), next);
    queryClient.invalidateQueries({ queryKey: ['private-packages'] });
    setMode(null);
  };

  const priceLowered = summary && Number(summary.invoice_total) !== Number(summary.price);

  return (
    <>
      <div className="fixed inset-0 bg-black/40 backdrop-blur-sm z-[100]" onClick={onClose} />
      <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 pointer-events-none">
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Package payments"
          className="w-full max-w-4xl max-h-[90vh] flex flex-col bg-white rounded-2xl shadow-xl pointer-events-auto overflow-hidden"
        >
          <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gray-50/50 shrink-0">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-full bg-emerald-100 flex items-center justify-center shrink-0">
                <Banknote className="w-4 h-4 text-emerald-700" />
              </div>
              <div className="min-w-0">
                <h3 className="text-base font-semibold text-gray-900">Package payments</h3>
                <p className="text-xs text-gray-500 truncate">{[current.title, ...purchaseDetails(current)].join(' · ')}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-full transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="overflow-y-auto px-6 py-5 space-y-5">
            {isLoading ? (
              <p className="text-sm text-gray-500 text-center py-10">Loading the payments…</p>
            ) : queryError || !money || !summary ? (
              <p className="text-sm text-red-600 text-center py-10">
                {privatePackageErrorMessage(queryError, 'Failed to load the payments.')}{' '}
                <button type="button" onClick={() => refetch()} className="underline">
                  Try again
                </button>
              </p>
            ) : (
              <>
                {/* The two statuses, side by side and never mixed up */}
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                  <div className="flex items-center gap-2 text-sm text-gray-600">
                    Payment
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${PAYMENT_STATUS_STYLE[payment]}`}>
                      {PAYMENT_STATUS_LABEL[payment]}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 text-sm text-gray-600">
                    Package
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${PACKAGE_STATUS_STYLE[status]}`}>
                      {PACKAGE_STATUS_LABEL[status]}
                    </span>
                  </div>
                </div>
                {status === 'PENDING' && current.payment_block_reason && (
                  <p className="text-xs text-orange-900 bg-orange-50 border border-orange-200 rounded-xl px-3 py-2">
                    {current.payment_block_reason}
                  </p>
                )}

                <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <Stat
                    label="Invoice total"
                    value={formatPeso(summary.invoice_total)}
                    sub={priceLowered ? `The price was ${formatPeso(summary.price)}` : undefined}
                  />
                  <Stat
                    label="Paid"
                    value={formatPeso(summary.paid)}
                    sub={Number(summary.refunded) > 0 ? `${formatPeso(summary.received)} received, ${formatPeso(summary.refunded)} refunded` : undefined}
                  />
                  <Stat
                    label="Still owed"
                    value={formatPeso(summary.outstanding)}
                    tone={Number(summary.outstanding) > 0 ? 'owed' : 'clear'}
                  />
                  <Stat label="Invoice" value={summary.invoice_number ?? 'None yet'} />
                </dl>

                {/* Actions */}
                {mode === null && (
                  <div className="flex flex-wrap items-center gap-2">
                    {mayRecord && (
                      <button
                        type="button"
                        onClick={() => setMode('pay')}
                        className="inline-flex items-center gap-2 px-4 py-2 bg-sky-600 text-white text-sm font-medium rounded-xl hover:bg-sky-700 shadow-sm"
                      >
                        <Banknote className="w-4 h-4" />
                        Record payment
                      </button>
                    )}
                    {mayRefund && (
                      <button
                        type="button"
                        onClick={() => setMode('refund')}
                        className="inline-flex items-center gap-2 px-4 py-2 text-red-700 text-sm font-medium rounded-xl border border-red-200 bg-white hover:bg-red-50"
                      >
                        <Undo2 className="w-4 h-4" />
                        Refund
                      </button>
                    )}
                    {mayAdjust && (
                      <button
                        type="button"
                        onClick={() => setMode('adjust')}
                        className="inline-flex items-center gap-2 px-4 py-2 text-gray-700 text-sm font-medium rounded-xl border border-gray-200 bg-white hover:bg-gray-50"
                      >
                        <HandCoins className="w-4 h-4" />
                        Lower what is owed
                      </button>
                    )}
                    {noAction && (
                      <p className="text-xs text-gray-500">
                        {payment === 'PAID' || payment === 'NO_CHARGE'
                          ? 'Nothing is owed on this package.'
                          : 'Only the Owner, a Branch Manager, front desk staff or Finance can record a payment.'}
                      </p>
                    )}
                  </div>
                )}
                {mode === 'pay' && <RecordPaymentForm pkg={current} summary={summary} onSaved={saved} onCancel={() => setMode(null)} />}
                {mode === 'refund' && <RefundForm pkg={current} summary={summary} onSaved={saved} onCancel={() => setMode(null)} />}
                {mode === 'adjust' && <AdjustBalanceForm pkg={current} summary={summary} onSaved={saved} onCancel={() => setMode(null)} />}

                {/* The history */}
                <section aria-label="Payment history">
                  <h4 className="text-sm font-semibold text-gray-900 mb-2">Payment history</h4>
                  {money.payments.length === 0 ? (
                    <p className="text-sm text-gray-500 border border-dashed border-gray-200 rounded-xl px-4 py-6 text-center">
                      No payments have been recorded for this package yet.
                    </p>
                  ) : (
                    <div className="border border-gray-200 rounded-xl overflow-x-auto">
                      <table className="min-w-full text-sm">
                        <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500">
                          <tr>
                            <th className="text-left font-semibold px-3 py-2">Date</th>
                            <th className="text-left font-semibold px-3 py-2">Receipt</th>
                            <th className="text-left font-semibold px-3 py-2">Type</th>
                            <th className="text-left font-semibold px-3 py-2">Method</th>
                            <th className="text-right font-semibold px-3 py-2">Amount</th>
                            <th className="text-left font-semibold px-3 py-2">Recorded by</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-100">
                          {money.payments.map((row) => (
                            <tr key={row.id} className="align-top">
                              <td className="px-3 py-2 whitespace-nowrap text-gray-700">{formatSessionDate(row.payment_date)}</td>
                              <td className="px-3 py-2 whitespace-nowrap text-gray-700">{row.receipt_number}</td>
                              <td className="px-3 py-2">
                                <span
                                  className={`px-2 py-0.5 rounded-full text-xs font-semibold border ${
                                    row.kind === 'REFUND'
                                      ? 'bg-red-50 text-red-700 border-red-200'
                                      : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                  }`}
                                >
                                  {rowKindLabel(row)}
                                </span>
                              </td>
                              <td className="px-3 py-2 text-gray-700">
                                {methodLine(row)}
                                {row.notes && <div className="text-xs text-gray-500 mt-0.5">{row.notes}</div>}
                              </td>
                              <td
                                className={`px-3 py-2 text-right font-semibold whitespace-nowrap ${
                                  row.kind === 'REFUND' ? 'text-red-700' : 'text-gray-900'
                                }`}
                              >
                                {formatPeso(row.amount)}
                              </td>
                              <td className="px-3 py-2 text-gray-600">{row.received_by_name || '—'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                {money.adjustments.length > 0 && (
                  <section aria-label="Price adjustments">
                    <h4 className="text-sm font-semibold text-gray-900 mb-2">What lowered the price</h4>
                    <ul className="border border-gray-200 rounded-xl divide-y divide-gray-100 text-sm">
                      {money.adjustments.map((line) => (
                        <li key={line.id} className="flex items-start justify-between gap-4 px-3 py-2">
                          <span className="text-gray-700">{line.description}</span>
                          <span className="font-semibold text-gray-900 whitespace-nowrap">{formatPeso(line.amount)}</span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </>
  );
};
