import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertCircle, Info, Package, Plus, Trash2, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAppointmentServices } from '@/features/appointments/hooks/useAppointmentServices';
import { adjustPackageSessions, privatePackageErrorMessage } from '../privatePackages.api';
import type { PrivatePackage } from '../privatePackages.api';
import {
  ADJUST_REASON_MAX,
  adjustPayload,
  adjustProblem,
  adjustRowsFromPackage,
  adjustTotal,
  describeAdjustment,
  newAdjustRow,
  sessionsText,
  summariseAdjustment,
} from '../privatePackageRights';
import type { AdjustRow } from '../privatePackageRights';

interface AdjustPackageSessionsModalProps {
  /** The live package row, or null while the window is closed. */
  pkg: PrivatePackage | null;
  onClose: () => void;
  /** Called after a save so the page reads the package again. */
  onSaved: () => void;
}

const inputBase =
  'w-full px-3 py-2 border border-gray-300 rounded-xl text-sm focus:ring-2 focus:ring-sky-500 focus:border-sky-500 outline-none disabled:bg-gray-50 disabled:text-gray-500';

let rowCounter = 0;
const newKey = () => `adjust-new-${++rowCounter}`;

/**
 * Adjust sessions (client concern 8.G, 2026-12-28): the Owner changes how many sessions each service of a package has, adds a
 * service to it, or takes away one that has no sessions in use. A reason is required, and the change, the Owner's name and
 * the time are kept in the package history.
 *
 * Sessions already completed or booked can never be taken away, so a number cannot go below them. The price does not
 * change; what is owed is changed in Payments. The server enforces every rule here and the Owner-only gate; this window
 * only says so before the Owner presses Save.
 */
export const AdjustPackageSessionsModal: React.FC<AdjustPackageSessionsModalProps> = ({ pkg, onClose, onSaved }) => {
  if (!pkg) return null;
  // Mounted only while a package is open, and again for another one, so the rows always start from the package.
  return <AdjustWindow key={pkg.id} pkg={pkg} onClose={onClose} onSaved={onSaved} />;
};

const AdjustWindow: React.FC<Omit<AdjustPackageSessionsModalProps, 'pkg'> & { pkg: PrivatePackage }> = ({
  pkg,
  onClose,
  onSaved,
}) => {
  const baseId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const { services, loading: loadingServices } = useAppointmentServices();

  // The package as it was when the window opened: every comparison is against this, not against what was typed.
  const [original] = useState(() => pkg.items);
  const [rows, setRows] = useState<AdjustRow[]>(() => adjustRowsFromPackage(pkg.items));
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !saving) onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose, saving]);

  const colourOf = useMemo(() => new Map(original.map((item) => [item.id, item.service_color])), [original]);
  const summary = useMemo(() => summariseAdjustment(rows, original), [rows, original]);
  const lines = useMemo(() => describeAdjustment(summary), [summary]);
  const before = original.reduce((sum, item) => sum + item.quantity, 0);
  const after = adjustTotal(rows);

  const updateRow = (key: string, patch: Partial<AdjustRow>) =>
    setRows((previous) => previous.map((row) => (row.key === key ? { ...row, ...patch } : row)));

  const chooseService = (key: string, value: string) => {
    const service = services.find((candidate) => String(candidate.id) === value);
    updateRow(key, { service: service ? service.id : '', serviceName: service ? service.name : '' });
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const problem = adjustProblem(rows, original, reason);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await adjustPackageSessions(pkg.id, adjustPayload(rows, reason));
      toast.success('Sessions adjusted. The change is in the package history.');
      onSaved();
      onClose();
    } catch (err: unknown) {
      setError(privatePackageErrorMessage(err, 'Could not adjust the sessions.'));
      setSaving(false);
    }
  };

  const titleId = `${baseId}-title`;
  const reasonId = `${baseId}-reason`;

  return (
    <>
      <div className="fixed inset-0 bg-black/40 backdrop-blur-sm z-[100]" onClick={!saving ? onClose : undefined} />
      <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 pointer-events-none">
        <div
          ref={dialogRef}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
          className="w-full max-w-2xl max-h-[92vh] flex flex-col bg-white rounded-2xl shadow-xl pointer-events-auto overflow-hidden outline-none"
        >
          <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gray-50/50 shrink-0">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-full bg-sky-100 flex items-center justify-center shrink-0">
                <Package className="w-4 h-4 text-sky-600" />
              </div>
              <div className="min-w-0">
                <h3 id={titleId} className="text-base font-semibold text-gray-900">
                  Adjust sessions
                </h3>
                <p className="text-xs text-gray-500 truncate">
                  {pkg.title} · {pkg.patient_name}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              aria-label="Close"
              className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-full transition-colors disabled:opacity-50"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* noValidate: the window checks everything itself in adjustProblem(), with a message that names the service. Without it
              the browser stops the submit on the input's min (the sessions already used) and shows its own tooltip instead, and
              the window's message never appears. The money forms next to it do the same. */}
          <form onSubmit={handleSubmit} noValidate className="flex flex-col min-h-0">
            <div className="p-6 space-y-5 overflow-y-auto">
              {error && (
                <div role="alert" className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-xl text-sm text-red-700">
                  <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
                  <span>{error}</span>
                </div>
              )}

              <div className="flex items-start gap-2 p-3 bg-sky-50 border border-sky-200 rounded-xl text-xs text-sky-800">
                <Info className="w-4 h-4 mt-0.5 shrink-0" />
                <p>
                  Change how many sessions each service has. Sessions already completed or booked cannot be taken away. Your
                  name, the time and your reason are kept in the package history. The price does not change; to change what
                  is owed, use Payments.
                </p>
              </div>

              <div>
                <div className="flex items-center justify-between mb-2">
                  <span className="block text-sm font-medium text-gray-700">Services and sessions</span>
                  <span className="text-xs text-gray-500">{sessionsText(after)} in total</span>
                </div>

                <ul className="space-y-3" aria-label="Services and sessions">
                  {rows.map((row) => {
                    const isExisting = row.itemId !== null;
                    const takenElsewhere = new Set(
                      rows.filter((other) => other.key !== row.key && other.service !== '').map((other) => other.service),
                    );
                    return (
                      <li key={row.key} className="border border-gray-200 rounded-xl p-3">
                        <div className="flex items-start gap-2">
                          <div className="flex-1 min-w-0">
                            {isExisting ? (
                              <div className="flex items-center gap-2 text-sm py-2">
                                <span
                                  className="w-2 h-2 rounded-full shrink-0"
                                  style={{ backgroundColor: (row.itemId !== null && colourOf.get(row.itemId)) || '#94a3b8' }}
                                  aria-hidden="true"
                                />
                                <span className="font-medium text-gray-800 truncate">{row.serviceName}</span>
                              </div>
                            ) : (
                              <select
                                value={row.service}
                                onChange={(event) => chooseService(row.key, event.target.value)}
                                className={inputBase}
                                disabled={saving || loadingServices}
                                aria-label="Clinic service to add"
                              >
                                <option value="">{loadingServices ? 'Loading services…' : 'Select a service'}</option>
                                {services
                                  .filter((service) => !takenElsewhere.has(service.id) || service.id === row.service)
                                  .map((service) => (
                                    <option key={service.id} value={service.id}>
                                      {service.name}
                                    </option>
                                  ))}
                              </select>
                            )}
                          </div>
                          <div className="w-24 shrink-0">
                            <input
                              type="number"
                              min={Math.max(1, row.used)}
                              step={1}
                              value={row.quantity}
                              onChange={(event) =>
                                updateRow(row.key, {
                                  quantity: event.target.value === '' ? '' : parseInt(event.target.value, 10),
                                })
                              }
                              className={`${inputBase} text-center`}
                              disabled={saving}
                              aria-label={`Sessions of ${row.serviceName || 'the new service'}`}
                            />
                          </div>
                          <button
                            type="button"
                            onClick={() => setRows((previous) => previous.filter((other) => other.key !== row.key))}
                            disabled={saving || rows.length === 1 || row.used > 0}
                            title={row.used > 0 ? 'Sessions are already in use, so this service cannot be removed' : 'Remove service'}
                            aria-label={`Remove ${row.serviceName || 'this row'}`}
                            className="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-lg disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-gray-400"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                        {isExisting && (
                          <p className="mt-1 text-xs text-gray-500">
                            {row.used} used or booked, so the number cannot go below {Math.max(1, row.used)}.
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>

                <button
                  type="button"
                  onClick={() => setRows((previous) => [...previous, newAdjustRow(newKey())])}
                  disabled={saving}
                  className="mt-3 inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium text-sky-700 bg-sky-50 border border-sky-200 rounded-lg hover:bg-sky-100 transition-colors disabled:opacity-50"
                >
                  <Plus className="w-4 h-4" />
                  Add a service
                </button>
              </div>

              <div>
                <label htmlFor={reasonId} className="block text-sm font-medium text-gray-700 mb-1">
                  Reason
                </label>
                <textarea
                  id={reasonId}
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  rows={3}
                  maxLength={ADJUST_REASON_MAX}
                  placeholder="e.g. Two more treatment sessions agreed with the client."
                  className={inputBase}
                  disabled={saving}
                />
                <p className="mt-1 text-xs text-gray-500">
                  Required. {reason.length}/{ADJUST_REASON_MAX}
                </p>
                {/* The reason is part of the package history, which a clinician can read (their copy has no money entries). */}
                <p className="mt-0.5 text-xs text-gray-500">
                  Everyone who can open this package can read the reason, so keep amounts and payment details out of it.
                </p>
              </div>

              <div aria-live="polite" className="p-3 bg-gray-50 border border-gray-200 rounded-xl text-sm">
                {lines.length === 0 ? (
                  <p className="text-gray-500">No changes yet.</p>
                ) : (
                  <>
                    <p className="font-semibold text-gray-900">
                      {sessionsText(before)} → {sessionsText(after)} in total
                    </p>
                    <ul className="mt-1 list-disc pl-5 text-gray-700">
                      {lines.map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            </div>

            <div className="flex gap-3 px-6 py-4 border-t border-gray-100 bg-gray-50/50 shrink-0">
              <button
                type="button"
                onClick={onClose}
                disabled={saving}
                className="flex-1 px-4 py-2.5 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-xl hover:bg-gray-50 transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="flex-1 px-4 py-2.5 text-sm font-medium text-white bg-sky-600 rounded-xl hover:bg-sky-700 transition-colors disabled:opacity-50"
              >
                {saving ? 'Saving…' : 'Save adjustment'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </>
  );
};
