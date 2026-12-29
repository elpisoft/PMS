import React, { useMemo, useState } from 'react';
import { Package, Plus, Search, Pencil, LayoutDashboard, Banknote } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useAuthStore } from '@/store/auth.store';
import { usePermissions } from '@/hooks/usePermissions';
import { usePatientProfileContext } from '../context/PatientProfileContext';
import { PrivatePackageModal } from '../components/PrivatePackageModal';
import { PrivatePackageDashboard } from '../components/PrivatePackageDashboard';
import { PrivatePackagePaymentsModal } from '../components/PrivatePackagePaymentsModal';
import { AdjustPackageSessionsModal } from '../components/AdjustPackageSessionsModal';
import { getPrivatePackages } from '../privatePackages.api';
import { canAdjustPackageSessions, canManagePrivatePackages } from '../privatePackageRights';
import type { PrivatePackage } from '../privatePackages.api';
import {
  PACKAGE_FILTERS,
  PACKAGE_STATUS_LABEL,
  PACKAGE_STATUS_STYLE,
  PAYMENT_STATUS_LABEL,
  PAYMENT_STATUS_STYLE,
  canRecordPayment,
  formatPeso,
  matchesPackageFilter,
  packageFilterLabel,
  packageStatusHint,
  packageStatusOf,
  paymentLine,
  paymentStatusOf,
} from '../privatePackagePayments';
import type { MoneyMode, PackageFilter } from '../privatePackagePayments';
import { packageTally, progressSegments, tallyLine } from '../privatePackageSessions';
import { purchasedLine, serviceRows, showsMoney, validityLine } from '../privatePackageDashboard';

export const PatientPrivatePackagesPage: React.FC = () => {
  const { patientId, patient, cases, refreshCases } = usePatientProfileContext();
  const { user } = useAuthStore();
  // Client concern 8.G: front desk, Branch Manager and Owner add and edit packages; a Practitioner only reads them; only the
  // Owner changes a package's sessions. The server enforces it; these only decide which buttons are shown.
  const canManage = canManagePrivatePackages(user);
  const canAdjust = canAdjustPackageSessions(user);
  const { canEdit } = usePermissions();
  const mayRecordPayments = canEdit('invoices');

  const [filter, setFilter] = useState<PackageFilter>('ALL');
  const [search, setSearch] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [toEdit, setToEdit] = useState<PrivatePackage | null>(null);
  // The package whose dashboard is open, by id: the window reads the live row from the list, so it never shows a stale copy.
  const [dashboardId, setDashboardId] = useState<number | null>(null);
  const [paymentsFor, setPaymentsFor] = useState<{ pkg: PrivatePackage; startWith: MoneyMode | null } | null>(null);
  // The package whose Adjust sessions window is open, by id, for the same reason as the dashboard above.
  const [adjustId, setAdjustId] = useState<number | null>(null);

  const { data: packages = [], isLoading, isError, refetch } = useQuery({
    queryKey: ['private-packages', patientId],
    queryFn: () => getPrivatePackages(patientId),
  });

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return packages.filter((p) => {
      if (!matchesPackageFilter(p, filter)) return false;
      if (!q) return true;
      return p.title.toLowerCase().includes(q) || p.items.some((i) => i.service_name.toLowerCase().includes(q));
    });
  }, [packages, filter, search]);

  // Client concern 8.F: the server sends a package's money only to a person who may record payments (a clinician is not sent
  // it), so the price and payment column is shown only when the rows carry it.
  const showMoneyColumn = packages.some(showsMoney);

  const handleSaved = () => {
    refetch();
    refreshCases(); // the modal may have created a Case
  };

  return (
    <>
      <div className="space-y-4">
        {/* Header */}
        <div className="bg-white border border-gray-200 rounded-2xl p-5">
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <h1 className="text-xl font-heading text-gray-900">Private Package Sessions</h1>
              <p className="text-sm text-gray-500 mt-1">
                {patient?.full_name || 'Patient'} • {packages.length} package{packages.length === 1 ? '' : 's'}
              </p>
              <p className="text-xs text-gray-500 mt-2 max-w-2xl">
                Adding an appointment to a package books a session for it. The session is used when the appointment is marked
                Completed, and given back if the appointment is cancelled. Open a package to see its services, sessions,
                appointments and history.
                {showMoneyColumn && ' Payments are recorded against the package invoice, separately from the package status.'}
              </p>
            </div>
            {canManage && (
              <button
                onClick={() => setShowCreate(true)}
                className="inline-flex items-center gap-2 px-4 py-2 bg-sky-600 text-white text-sm font-medium rounded-xl hover:bg-sky-700 transition-colors shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Add Private Package Session
              </button>
            )}
          </div>
        </div>

        {/* Filters */}
        <div className="bg-white border border-gray-200 rounded-2xl p-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-1 overflow-x-auto pb-2 sm:pb-0">
              {PACKAGE_FILTERS.map((s) => (
                <button
                  key={s}
                  onClick={() => setFilter(s)}
                  className={`whitespace-nowrap text-xs px-3 py-1.5 rounded-lg font-medium transition-colors ${
                    filter === s ? 'bg-sky-600 text-white' : 'bg-white border border-gray-200 text-gray-600 hover:bg-gray-50'
                  }`}
                >
                  {packageFilterLabel(s)}
                </button>
              ))}
            </div>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                <Search className="h-4 w-4 text-gray-400" />
              </div>
              <input
                type="text"
                placeholder="Search packages…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-9 pr-4 py-2 border border-gray-300 rounded-xl text-sm focus:ring-sky-500 focus:border-sky-500 w-full sm:w-64"
              />
            </div>
          </div>
        </div>

        {/* Table */}
        {isLoading ? (
          <div className="bg-white border border-gray-200 rounded-2xl p-12 text-center text-sm text-gray-500">Loading packages…</div>
        ) : isError ? (
          <div className="bg-white border border-red-200 rounded-2xl p-12 text-center text-sm text-red-600">
            Failed to load the packages.{' '}
            <button onClick={() => refetch()} className="underline">
              Try again
            </button>
          </div>
        ) : visible.length === 0 ? (
          <div className="bg-white border border-gray-200 rounded-2xl p-12 text-center">
            <div className="w-16 h-16 bg-gray-50 rounded-full flex items-center justify-center mx-auto mb-4">
              <Package className="w-8 h-8 text-gray-400" />
            </div>
            <h3 className="text-lg font-medium text-gray-900 mb-1">No Private Package Sessions found</h3>
            <p className="text-gray-500 text-sm mb-4">
              {search || filter !== 'ALL'
                ? 'Try adjusting your filters or search.'
                : 'Packages added for this patient will appear here.'}
            </p>
            {canManage && !search && filter === 'ALL' && (
              <button
                onClick={() => setShowCreate(true)}
                className="inline-flex items-center gap-2 px-4 py-2 bg-sky-50 text-sky-700 text-sm font-medium rounded-xl hover:bg-sky-100 transition-colors"
              >
                <Plus className="w-4 h-4" />
                Add the first package
              </button>
            )}
          </div>
        ) : (
          <div className="bg-white border border-gray-200 rounded-2xl overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500">
                <tr>
                  <th className="text-left font-semibold px-4 py-3">Package</th>
                  <th className="text-left font-semibold px-4 py-3">Services</th>
                  <th className="text-left font-semibold px-4 py-3">Sessions</th>
                  {showMoneyColumn && <th className="text-left font-semibold px-4 py-3">Price / Payment</th>}
                  <th className="text-left font-semibold px-4 py-3">Package status</th>
                  <th className="text-left font-semibold px-4 py-3">Created / Modified by</th>
                  <th className="text-right font-semibold px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {visible.map((pkg) => {
                  const payment = paymentStatusOf(pkg);
                  const status = packageStatusOf(pkg);
                  const hint = packageStatusHint(pkg);
                  const tally = packageTally(pkg);
                  const bar = progressSegments(tally);
                  return (
                    <tr key={pkg.id} className="align-top hover:bg-gray-50/60">
                      <td className="px-4 py-3 max-w-[14rem]">
                        <button
                          type="button"
                          onClick={() => setDashboardId(pkg.id)}
                          className="font-semibold text-gray-900 text-left hover:text-sky-700 hover:underline"
                          aria-label={`Open the dashboard of ${pkg.title}`}
                        >
                          {pkg.title}
                        </button>
                        {pkg.notes && <div className="text-xs text-gray-500 line-clamp-2 mt-0.5">{pkg.notes}</div>}
                        <div className="text-xs text-gray-400 mt-0.5">{purchasedLine(pkg)}</div>
                        {pkg.expires_on && (
                          <div className={`text-xs mt-0.5 ${pkg.is_expired ? 'text-red-600 font-medium' : 'text-gray-500'}`}>
                            {validityLine(pkg)}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <ul className="space-y-1.5">
                          {serviceRows(pkg).map((row) => (
                            <li key={row.id} className="flex items-start gap-2 text-gray-700">
                              <span className="w-2 h-2 rounded-full shrink-0 mt-1.5" style={{ background: row.color }} />
                              <div>
                                <div>{row.name}</div>
                                <div className="text-xs font-semibold text-gray-900">{row.headline}</div>
                                <div className="text-xs text-gray-500">
                                  {row.detail.split(' · ').map((part, index) => (
                                    <React.Fragment key={part}>
                                      {index > 0 && ' · '}
                                      <span className="whitespace-nowrap">{part}</span>
                                    </React.Fragment>
                                  ))}
                                </div>
                              </div>
                            </li>
                          ))}
                        </ul>
                      </td>
                      <td className="px-4 py-3 w-44">
                        <div className="font-semibold text-gray-900">{tally.remaining} remaining</div>
                        <div className="text-xs text-gray-500">{tallyLine(tally)}</div>
                        <div
                          role="img"
                          aria-label={`${tally.completed} completed, ${tally.booked} booked, ${tally.remaining} remaining of ${tally.purchased} sessions`}
                          className="flex w-full bg-gray-100 rounded-full h-1.5 mt-1.5 overflow-hidden"
                        >
                          <div
                            className={`h-1.5 ${tally.remaining <= 0 ? 'bg-red-500' : tally.remaining <= 2 ? 'bg-amber-500' : 'bg-emerald-500'}`}
                            style={{ width: `${bar.completedPct}%` }}
                          />
                          <div className="h-1.5 bg-sky-300" style={{ width: `${bar.bookedPct}%` }} />
                        </div>
                      </td>
                      {showMoneyColumn && (
                        <td className="px-4 py-3">
                          {/* Nothing in this cell breaks across lines: a pill, a button or an invoice number split in two reads as a mistake. */}
                          <div className="font-semibold text-gray-900 whitespace-nowrap">{formatPeso(pkg.price)}</div>
                          <span
                            className={`inline-block mt-1 px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${PAYMENT_STATUS_STYLE[payment]}`}
                          >
                            {PAYMENT_STATUS_LABEL[payment]}
                          </span>
                          <div className="text-xs text-gray-600 mt-1">
                            {paymentLine(pkg)
                              .split(' · ')
                              .map((part) => (
                                <div key={part} className="whitespace-nowrap">
                                  {part}
                                </div>
                              ))}
                          </div>
                          {Number(pkg.refunded_amount ?? 0) > 0 && (
                            <div className="text-xs text-gray-500 whitespace-nowrap">{formatPeso(pkg.refunded_amount)} refunded</div>
                          )}
                          {pkg.invoice_number && <div className="text-xs text-gray-400 whitespace-nowrap">{pkg.invoice_number}</div>}
                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2">
                            {mayRecordPayments && canRecordPayment(pkg) && (
                              <button
                                type="button"
                                onClick={() => setPaymentsFor({ pkg, startWith: 'pay' })}
                                className="inline-flex items-center gap-1 whitespace-nowrap text-xs font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
                                aria-label={`Record a payment for ${pkg.title}`}
                              >
                                <Banknote className="w-3.5 h-3.5 shrink-0" />
                                Record payment
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => setPaymentsFor({ pkg, startWith: null })}
                              className="whitespace-nowrap text-xs font-medium text-sky-700 hover:text-sky-800 hover:underline"
                              aria-label={`View the payments of ${pkg.title}`}
                            >
                              Payments
                            </button>
                          </div>
                        </td>
                      )}
                      <td className="px-4 py-3">
                        <div className="flex flex-col items-start gap-1">
                          <span
                            title={hint || undefined}
                            className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${PACKAGE_STATUS_STYLE[status]}`}
                          >
                            {PACKAGE_STATUS_LABEL[status]}
                          </span>
                          {/* A short note here; the full reason is on the badge's hover text and in the Payments window. */}
                          {status === 'PENDING' && (
                            <span className="text-xs text-orange-800 max-w-[8rem]" title={pkg.payment_block_reason || undefined}>
                              Waiting for payment
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-600">
                        <div>Created: {pkg.created_by_name || '—'}</div>
                        <div>Modified: {pkg.modified_by_name || '—'}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center justify-end gap-2">
                          {canManage && (
                            <button
                              onClick={() => setToEdit(pkg)}
                              className="inline-flex items-center gap-1.5 whitespace-nowrap px-3 py-1.5 text-gray-700 font-medium rounded-lg hover:bg-gray-100 transition-colors border border-gray-200"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                              Edit
                            </button>
                          )}
                          <button
                            onClick={() => setDashboardId(pkg.id)}
                            aria-label={`Open the dashboard of ${pkg.title}`}
                            className="inline-flex items-center gap-1.5 whitespace-nowrap px-3 py-1.5 bg-sky-50 text-sky-700 font-medium rounded-lg hover:bg-sky-100 transition-colors border border-sky-200"
                          >
                            <LayoutDashboard className="w-3.5 h-3.5" />
                            Dashboard
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <PrivatePackageModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        mode="create"
        patientId={patientId}
        cases={cases}
        onSaved={handleSaved}
      />
      <PrivatePackageModal
        isOpen={!!toEdit}
        onClose={() => setToEdit(null)}
        mode="edit"
        patientId={patientId}
        cases={cases}
        pkg={toEdit}
        onSaved={handleSaved}
        onAdjustSessions={
          canAdjust
            ? (pkg) => {
                setToEdit(null);
                setAdjustId(pkg.id);
              }
            : undefined
        }
      />
      <PrivatePackageDashboard
        pkg={packages.find((p) => p.id === dashboardId) ?? null}
        onClose={() => setDashboardId(null)}
        onOpenPayments={(pkg, startWith) => setPaymentsFor({ pkg, startWith })}
        paymentsOpen={!!paymentsFor}
        onAdjustSessions={canAdjust ? (pkg) => setAdjustId(pkg.id) : undefined}
        adjustOpen={adjustId !== null}
      />
      {/* After the dashboard in the page, so it opens above it. */}
      <PrivatePackagePaymentsModal
        isOpen={!!paymentsFor}
        onClose={() => setPaymentsFor(null)}
        pkg={paymentsFor?.pkg ?? null}
        startWith={paymentsFor?.startWith ?? null}
      />
      <AdjustPackageSessionsModal
        pkg={packages.find((p) => p.id === adjustId) ?? null}
        onClose={() => setAdjustId(null)}
        onSaved={handleSaved}
      />
    </>
  );
};

export default PatientPrivatePackagesPage;
