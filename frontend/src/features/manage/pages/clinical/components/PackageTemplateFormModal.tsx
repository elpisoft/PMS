import React, { useEffect, useMemo, useRef, useState } from 'react';
import { X, Save, Loader2, Plus, Trash2, Info, AlertCircle } from 'lucide-react';
import { useAppointmentServices } from '@/features/appointments/hooks/useAppointmentServices';
import { privatePackageErrorMessage } from '@/features/patients/privatePackages.api';
import {
  createPackageTemplate,
  updatePackageTemplate,
  type PackageTemplate,
} from '@/features/patients/packageTemplates.api';
import {
  DESCRIPTION_MAX_LENGTH,
  NAME_MAX_LENGTH,
  QUANTITY_MAX,
  VALIDITY_MAX_DAYS,
  emptyTemplateForm,
  formFromTemplate,
  formatPeso,
  regularTotal,
  templateFormProblem,
  templatePayload,
  totalSessions,
  type TemplateFormValues,
} from '@/features/patients/packageTemplates.helpers';

interface PackageTemplateFormModalProps {
  /** The clinic package being edited, or null to add a new one. */
  template: PackageTemplate | null;
  onClose: () => void;
  /** Called with the package the server saved. The caller closes the dialog and reloads its list. */
  onSaved: (saved: PackageTemplate, mode: 'created' | 'updated') => void;
}

interface ServiceChoice {
  id: number;
  name: string;
  price: number;
  /** False for a service that was turned off after the package was saved. */
  active: boolean;
}

const inputClass = (invalid = false) =>
  `w-full px-3 py-2.5 border rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-teal-500 disabled:bg-gray-50 ${
    invalid ? 'border-rose-400 bg-rose-50' : 'border-gray-200'
  }`;

/**
 * Add or edit a clinic package (client concern 8.A, 2026-12-26): a name, the services it includes with how many sessions
 * of each, one package price that is not tied to the service prices, an optional validity period and an on/off switch.
 * Mount it only while it is open: it starts from `template` every time.
 *
 * Editing never touches the packages already given to clients; the notice at the top says so when some exist.
 */
export const PackageTemplateFormModal: React.FC<PackageTemplateFormModalProps> = ({ template, onClose, onSaved }) => {
  const isEdit = template !== null;
  const { services, loading: servicesLoading, error: servicesError } = useAppointmentServices();

  const [values, setValues] = useState<TemplateFormValues>(() => (template ? formFromTemplate(template) : emptyTemplateForm()));
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.body.style.overflow = 'hidden';
    const focusTimer = setTimeout(() => nameRef.current?.focus(), 0);
    return () => {
      clearTimeout(focusTimer);
      document.body.style.overflow = '';
    };
  }, []);

  // The services to choose from: the clinic's active ones, plus any service already in this package that is not in
  // that list (turned off since, or not visible to this account), so its row still shows a name.
  const catalogue = useMemo(() => {
    const byId = new Map<number, ServiceChoice>();
    services.forEach((service) => byId.set(service.id, { id: service.id, name: service.name, price: Number(service.price), active: true }));
    template?.items.forEach((item) => {
      if (!byId.has(item.service)) {
        byId.set(item.service, { id: item.service, name: item.service_name, price: Number(item.service_price), active: item.is_available });
      }
    });
    return byId;
  }, [services, template]);

  const choices = useMemo(() => [...catalogue.values()].sort((a, b) => a.name.localeCompare(b.name)), [catalogue]);
  const unavailableNames = useMemo(
    () => new Map(choices.filter((choice) => !choice.active).map((choice) => [choice.id, choice.name] as const)),
    [choices],
  );

  const sessions = totalSessions(values.rows);
  const separately = regularTotal(values.rows, (id) => catalogue.get(id)?.price);

  const change = (patch: Partial<TemplateFormValues>) => {
    setValues((current) => ({ ...current, ...patch }));
    if (error) setError('');
  };

  const changeRow = (index: number, patch: Partial<TemplateFormValues['rows'][number]>) =>
    change({ rows: values.rows.map((row, i) => (i === index ? { ...row, ...patch } : row)) });

  const addRow = () => change({ rows: [...values.rows, { service: '', quantity: 1 }] });
  const removeRow = (index: number) => change({ rows: values.rows.filter((_, i) => i !== index) });

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const problem = templateFormProblem(values, unavailableNames);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError('');
    try {
      const payload = templatePayload(values);
      const saved = template ? await updatePackageTemplate(template.id, payload) : await createPackageTemplate(payload);
      onSaved(saved, template ? 'updated' : 'created');
    } catch (err) {
      setError(privatePackageErrorMessage(err, 'Could not save the package. Please try again.'));
      setSaving(false);
    }
  };

  const noServicesYet = !servicesLoading && !servicesError && choices.length === 0;

  return (
    <div
      className="fixed inset-0 z-50 backdrop-blur-sm flex items-center justify-center bg-black/40 p-4"
      onKeyDown={(event) => { if (event.key === 'Escape' && !saving) onClose(); }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="package-template-title"
        className="bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[92vh] flex flex-col"
      >
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 shrink-0">
          <h2 id="package-template-title" className="text-lg font-bold text-gray-900">
            {isEdit ? 'Edit clinic package' : 'Add clinic package'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            aria-label="Close"
            className="p-1.5 hover:bg-gray-100 rounded-lg transition-colors disabled:opacity-50"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <form onSubmit={submit} className="flex flex-col min-h-0 flex-1">
          <div className="p-5 space-y-4 overflow-y-auto">
            {isEdit && template.assigned_count > 0 && (
              <div className="flex items-start gap-2 p-3 bg-sky-50 border border-sky-200 rounded-xl text-sky-800 text-xs">
                <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <p>
                  {template.assigned_count} client package{template.assigned_count === 1 ? ' was' : 's were'} made from this one.
                  Your changes apply only to packages added from now on; the packages already given keep what they were given.
                </p>
              </div>
            )}

            <div>
              <label htmlFor="package-template-name" className="block text-xs font-semibold text-gray-600 mb-1">
                Package name <span className="text-rose-500">*</span>
              </label>
              <input
                id="package-template-name"
                ref={nameRef}
                type="text"
                value={values.name}
                onChange={(event) => change({ name: event.target.value })}
                maxLength={NAME_MAX_LENGTH}
                disabled={saving}
                placeholder="e.g. Neurological Rehabilitation Package"
                className={inputClass()}
              />
            </div>

            <div>
              <label htmlFor="package-template-description" className="block text-xs font-semibold text-gray-600 mb-1">
                Description <span className="text-gray-400 font-normal">(optional)</span>
              </label>
              <textarea
                id="package-template-description"
                value={values.description}
                onChange={(event) => change({ description: event.target.value })}
                maxLength={DESCRIPTION_MAX_LENGTH}
                rows={2}
                disabled={saving}
                placeholder="e.g. One initial assessment, six treatments and one reassessment."
                className={`${inputClass()} resize-none`}
              />
            </div>

            <fieldset>
              <legend className="block text-xs font-semibold text-gray-600 mb-1">
                Services included <span className="text-rose-500">*</span>
              </legend>
              <p className="text-[11px] text-gray-400 mb-2">
                Choose from your Clinic Services. Sessions are counted separately for each service.
              </p>

              {servicesError && (
                <div className="flex items-center gap-2 p-2.5 mb-2 bg-red-50 border border-red-200 rounded-xl text-red-700 text-xs">
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                  <p>Could not load your services. Close this window and try again.</p>
                </div>
              )}
              {noServicesYet && (
                <div className="flex items-start gap-2 p-2.5 mb-2 bg-amber-50 border border-amber-200 rounded-xl text-amber-800 text-xs">
                  <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
                  <p>You have no active services yet. Add them first in Manage &rsaquo; Clinical &rsaquo; Clinic Services.</p>
                </div>
              )}

              <div className="grid grid-cols-[1fr_5.5rem_2.25rem] gap-2 px-0.5 mb-1 text-[11px] font-medium text-gray-400" aria-hidden="true">
                <span>Service</span>
                <span>Sessions</span>
                <span />
              </div>
              <div className="space-y-2">
                {values.rows.map((row, index) => {
                  const chosenElsewhere = new Set(values.rows.filter((_, i) => i !== index).map((other) => other.service));
                  return (
                    <div key={index} className="grid grid-cols-[1fr_5.5rem_2.25rem] gap-2 items-center">
                      <select
                        aria-label={`Service ${index + 1}`}
                        value={row.service}
                        onChange={(event) => changeRow(index, { service: event.target.value === '' ? '' : Number(event.target.value) })}
                        disabled={saving || servicesLoading}
                        className={inputClass()}
                      >
                        <option value="">{servicesLoading ? 'Loading services…' : 'Choose a service'}</option>
                        {choices.map((choice) => (
                          <option key={choice.id} value={choice.id} disabled={chosenElsewhere.has(choice.id)}>
                            {choice.name} ({formatPeso(choice.price)}){choice.active ? '' : ' — no longer active'}
                          </option>
                        ))}
                      </select>
                      <input
                        type="number"
                        aria-label={`Sessions for service ${index + 1}`}
                        min={1}
                        max={QUANTITY_MAX}
                        step={1}
                        inputMode="numeric"
                        value={row.quantity}
                        onChange={(event) => changeRow(index, { quantity: event.target.value === '' ? '' : Number(event.target.value) })}
                        disabled={saving}
                        className={inputClass()}
                      />
                      <button
                        type="button"
                        onClick={() => removeRow(index)}
                        disabled={saving || values.rows.length === 1}
                        aria-label={`Remove service ${index + 1}`}
                        title={values.rows.length === 1 ? 'A package needs at least one service' : 'Remove this service'}
                        className="p-2 text-red-400 hover:bg-red-50 rounded-lg transition-colors disabled:opacity-30 disabled:hover:bg-transparent disabled:cursor-not-allowed"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  );
                })}
              </div>

              <button
                type="button"
                onClick={addRow}
                disabled={saving}
                className="mt-2 inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:text-teal-800 disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" />
                Add another service
              </button>

              <p className="mt-2 text-xs text-gray-600" aria-live="polite">
                <strong>{sessions}</strong> session{sessions === 1 ? '' : 's'} in total
                {separately > 0 && <> &middot; the same sessions bought one by one cost <strong>{formatPeso(separately)}</strong></>}
              </p>
            </fieldset>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="package-template-price" className="block text-xs font-semibold text-gray-600 mb-1">
                  Package price <span className="text-rose-500">*</span>
                </label>
                <div className="relative">
                  <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-gray-400" aria-hidden="true">₱</span>
                  <input
                    id="package-template-price"
                    type="text"
                    inputMode="decimal"
                    value={values.price}
                    onChange={(event) => change({ price: event.target.value })}
                    disabled={saving}
                    placeholder="0.00"
                    aria-describedby="package-template-price-help"
                    className={`${inputClass()} pl-7`}
                  />
                </div>
                <p id="package-template-price-help" className="mt-1 text-[11px] text-gray-400">
                  Set on its own. It does not have to match the service prices.
                </p>
              </div>

              <div>
                <label htmlFor="package-template-validity" className="block text-xs font-semibold text-gray-600 mb-1">
                  Valid for <span className="text-gray-400 font-normal">(days, optional)</span>
                </label>
                <input
                  id="package-template-validity"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={VALIDITY_MAX_DAYS}
                  step={1}
                  value={values.validityDays}
                  onChange={(event) => change({ validityDays: event.target.value })}
                  disabled={saving}
                  placeholder="No expiry"
                  aria-describedby="package-template-validity-help"
                  className={inputClass()}
                />
                <p id="package-template-validity-help" className="mt-1 text-[11px] text-gray-400">
                  Counted from the day it is added to a client. Leave empty for no expiry.
                </p>
              </div>
            </div>

            <label className="flex items-start gap-2.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={values.isActive}
                onChange={(event) => change({ isActive: event.target.checked })}
                disabled={saving}
                className="mt-0.5 w-4 h-4 rounded border-gray-300 text-teal-600 focus:ring-teal-500"
              />
              <span>
                <span className="block text-sm font-medium text-gray-800">Available to staff</span>
                <span className="block text-[11px] text-gray-400">
                  When off, staff cannot add it to a client. Packages already given to clients are not affected.
                </span>
              </span>
            </label>

            {error && (
              <div role="alert" className="flex items-start gap-2 p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-xs">
                <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <p>{error}</p>
              </div>
            )}
          </div>

          <div className="flex justify-end gap-3 px-5 py-4 border-t border-gray-100 shrink-0">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="px-4 py-2 text-sm text-gray-600 bg-gray-100 rounded-xl hover:bg-gray-200 transition-colors disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || servicesLoading}
              className="flex items-center gap-2 px-5 py-2 bg-teal-600 text-white text-sm font-medium rounded-xl hover:bg-teal-700 transition-colors disabled:opacity-50"
            >
              {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              {isEdit ? 'Save changes' : 'Add package'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
