import React, { useMemo, useState } from 'react';
import toast from 'react-hot-toast';
import { Plus, Pencil, Power, PowerOff, Loader2, AlertCircle, Package, Info, TriangleAlert } from 'lucide-react';
import { useAuthStore } from '@/store/auth.store';
import { privatePackageErrorMessage } from '@/features/patients/privatePackages.api';
import { updatePackageTemplate, type PackageTemplate } from '@/features/patients/packageTemplates.api';
import { usePackageTemplates } from '@/features/patients/hooks/usePackageTemplates';
import {
  canManagePackageTemplates,
  formatPeso,
  validityText,
} from '@/features/patients/packageTemplates.helpers';
import { PackageTemplateFormModal } from './components/PackageTemplateFormModal';
import { PackageSessionRulesCard } from './components/PackageSessionRulesCard';

type StatusFilter = 'all' | 'active' | 'off';
type FormModal = { template: PackageTemplate | null };

const FILTERS: { id: StatusFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'active', label: 'Active' },
  { id: 'off', label: 'Turned off' },
];

/**
 * Manage > Clinical > Clinic Packages (client concern 8.A, 2026-12-26).
 *
 * The standard packages the clinic sells, such as 4, 6 or 8 sessions, or a rehabilitation programme made of several
 * services. Owner and Branch Manager add, edit and turn them on or off; everyone else can read them. Staff add a package
 * to a client from the client's Private Package Sessions page, which copies the package, so nothing changed here ever
 * reaches a package a client already has. Packages are staff-only and never appear in online booking.
 */
export const ClinicPackages: React.FC = () => {
  const user = useAuthStore((state) => state.user);
  const canManage = canManagePackageTemplates(user);
  const { templates, isLoading, isError, refresh } = usePackageTemplates();

  const [filter, setFilter] = useState<StatusFilter>('all');
  const [formModal, setFormModal] = useState<FormModal | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const counts = useMemo(() => ({
    all: templates.length,
    active: templates.filter((template) => template.is_active).length,
    off: templates.filter((template) => !template.is_active).length,
  }), [templates]);

  const shown = useMemo(
    () => templates.filter((template) => filter === 'all' || (filter === 'active' ? template.is_active : !template.is_active)),
    [templates, filter],
  );

  // Client concern 8.G: the server sends a clinic package's price only to an Owner, a Branch Manager or a person who may
  // record payments. For a Practitioner or a read-only user it is left out, so the whole Price column is left out.
  const showsPrice = templates.some((template) => template.price !== undefined);

  const toggleActive = async (template: PackageTemplate) => {
    if (busyId !== null) return;
    setBusyId(template.id);
    try {
      await updatePackageTemplate(template.id, { is_active: !template.is_active });
      toast.success(
        template.is_active
          ? `"${template.name}" turned off. Staff can no longer add it to a client; packages already given are not changed.`
          : `"${template.name}" is on again. Staff can add it to clients.`,
      );
      await refresh();
    } catch (err) {
      toast.error(privatePackageErrorMessage(err, 'Could not update the package. Please try again.'));
    } finally {
      setBusyId(null);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-teal-600" />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="flex items-center gap-3 p-4 bg-red-50 border border-red-200 rounded-xl text-red-700 m-6">
        <AlertCircle className="w-5 h-5 flex-shrink-0" />
        <p className="text-sm">Could not load your clinic packages. Refresh the page and try again.</p>
      </div>
    );
  }

  return (
    <div className="p-4 space-y-4">
      {/* Page header */}
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-xs text-gray-400 uppercase tracking-wider font-medium">Items &rsaquo; Clinic Packages</p>
          <h1 className="text-2xl font-bold text-gray-900 mt-0.5">Clinic Packages</h1>
          <p className="text-sm text-gray-500 mt-1 max-w-3xl">
            The standard packages your clinic sells, such as 4, 6 or 8 sessions, or a programme that mixes several services.
            Each package has its own price. Staff add one to a client from the client&rsquo;s Private Package Sessions page.
            Packages are for your staff only and never appear in online booking.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => setFormModal({ template: null })}
            className="flex items-center gap-2 px-4 py-2.5 bg-teal-600 text-white text-xs font-semibold rounded-xl hover:bg-teal-700 transition-colors shadow-sm shrink-0"
          >
            <Plus className="w-4 h-4" />
            Add package
          </button>
        )}
      </div>

      {!canManage && (
        <div className="flex items-start gap-2 p-3 bg-sky-50 border border-sky-200 rounded-xl text-sky-800 text-xs">
          <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <p>Only an Owner or Branch Manager can add or change clinic packages.</p>
        </div>
      )}

      {templates.length > 0 && (
        <div className="flex items-center gap-2" role="group" aria-label="Show packages">
          {FILTERS.map((option) => (
            <button
              key={option.id}
              type="button"
              onClick={() => setFilter(option.id)}
              aria-pressed={filter === option.id}
              className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-colors ${
                filter === option.id
                  ? 'bg-teal-600 text-white border-teal-600'
                  : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-50'
              }`}
            >
              {option.label} <span className={filter === option.id ? 'text-teal-100' : 'text-gray-400'}>({counts[option.id]})</span>
            </button>
          ))}
        </div>
      )}

      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
        {templates.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <div className="w-12 h-12 mx-auto mb-3 rounded-full bg-teal-50 flex items-center justify-center">
              <Package className="w-6 h-6 text-teal-600" />
            </div>
            <h2 className="text-base font-semibold text-gray-800">No clinic packages yet</h2>
            <p className="text-sm text-gray-500 mt-1 max-w-md mx-auto">
              {canManage
                ? 'Add the packages your clinic sells, for example a 6-session treatment package, then staff can add them to clients.'
                : 'An Owner or Branch Manager can add the clinic’s packages here.'}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 bg-gray-50 text-xs text-gray-500 font-semibold uppercase tracking-wider">
                  <th className="px-4 py-3 text-left">Package</th>
                  <th className="px-4 py-3 text-left">Services included</th>
                  <th className="px-4 py-3 text-right w-24">Sessions</th>
                  {showsPrice && <th className="px-4 py-3 text-right w-40">Price</th>}
                  <th className="px-4 py-3 text-left w-28">Valid for</th>
                  <th className="px-4 py-3 text-right w-28">Given to clients</th>
                  <th className="px-4 py-3 text-left w-36">Status</th>
                  {canManage && <th className="px-4 py-3 text-center w-28">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50">
                {shown.map((template) => {
                  const needsAttention = template.unavailable_services.length > 0;
                  return (
                    <tr key={template.id} className={`align-top hover:bg-gray-50 transition-colors ${!template.is_active ? 'opacity-60' : ''}`}>
                      <td className="px-4 py-3 max-w-xs">
                        <p className="font-medium text-gray-800">{template.name}</p>
                        {template.description && (
                          <p className="text-xs text-gray-500 mt-0.5 line-clamp-2" title={template.description}>{template.description}</p>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <ul className="space-y-1">
                          {template.items.map((item) => (
                            <li key={item.id} className="flex items-center gap-1.5 text-xs text-gray-700">
                              <span
                                className="w-2 h-2 rounded-full shrink-0"
                                style={{ backgroundColor: item.service_color || '#94a3b8' }}
                                aria-hidden="true"
                              />
                              <span>{item.service_name}</span>
                              <span className="text-gray-400">&times; {item.quantity}</span>
                              {!item.is_available && <span className="text-amber-600">(no longer active)</span>}
                            </li>
                          ))}
                        </ul>
                      </td>
                      <td className="px-4 py-3 text-right font-medium text-gray-800">{template.total_sessions}</td>
                      {showsPrice && (
                        <td className="px-4 py-3 text-right">
                          <p className="font-semibold text-gray-900">
                            {template.price === undefined ? '—' : formatPeso(template.price)}
                          </p>
                          {Number(template.regular_total ?? 0) > 0 && (
                            <p className="text-[11px] text-gray-400">Separately {formatPeso(template.regular_total ?? 0)}</p>
                          )}
                        </td>
                      )}
                      <td className="px-4 py-3 text-gray-600">{validityText(template.validity_days)}</td>
                      <td className="px-4 py-3 text-right text-gray-600">{template.assigned_count}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col items-start gap-1">
                          <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${
                            template.is_active
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                              : 'bg-gray-100 text-gray-500 border-gray-200'
                          }`}>
                            {template.is_active ? 'Active' : 'Turned off'}
                          </span>
                          {needsAttention && (
                            <span
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border bg-amber-50 text-amber-700 border-amber-200"
                              title={`Includes ${template.unavailable_services.map((name) => `"${name}"`).join(', ')}, which ${template.unavailable_services.length === 1 ? 'is' : 'are'} no longer active. Edit the package to replace ${template.unavailable_services.length === 1 ? 'it' : 'them'}.`}
                            >
                              <TriangleAlert className="w-3 h-3" />
                              Needs attention
                            </span>
                          )}
                        </div>
                      </td>
                      {canManage && (
                        <td className="px-4 py-3">
                          <div className="flex items-center justify-center gap-1">
                            <button
                              type="button"
                              onClick={() => setFormModal({ template })}
                              className="p-1.5 hover:bg-blue-50 text-blue-500 rounded-lg transition-colors"
                              title="Edit"
                              aria-label={`Edit ${template.name}`}
                            >
                              <Pencil className="w-4 h-4" />
                            </button>
                            <button
                              type="button"
                              onClick={() => void toggleActive(template)}
                              disabled={busyId !== null}
                              className="p-1.5 hover:bg-amber-50 text-amber-500 rounded-lg transition-colors disabled:opacity-40"
                              title={template.is_active ? 'Turn off: staff can no longer add it to a client' : 'Turn on'}
                              aria-label={`${template.is_active ? 'Turn off' : 'Turn on'} ${template.name}`}
                            >
                              {busyId === template.id
                                ? <Loader2 className="w-4 h-4 animate-spin" />
                                : template.is_active ? <PowerOff className="w-4 h-4" /> : <Power className="w-4 h-4" />}
                            </button>
                          </div>
                        </td>
                      )}
                    </tr>
                  );
                })}
                {shown.length === 0 && (
                  <tr>
                    <td colSpan={(canManage ? 8 : 7) - (showsPrice ? 0 : 1)} className="px-4 py-8 text-center text-sm text-gray-500">
                      No {filter === 'active' ? 'active' : 'turned-off'} packages.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {templates.length > 0 && (
          <div className="px-4 py-3 border-t border-gray-100 text-xs text-gray-500">
            Changing a package here never changes the packages clients already have. Packages cannot be deleted; turn one off instead.
          </div>
        )}
      </div>

      <PackageSessionRulesCard canManage={canManage} />

      {formModal && (
        <PackageTemplateFormModal
          key={formModal.template ? `edit-${formModal.template.id}` : 'add'}
          template={formModal.template}
          onClose={() => setFormModal(null)}
          onSaved={(saved, mode) => {
            toast.success(mode === 'created' ? `"${saved.name}" added.` : `"${saved.name}" saved.`);
            setFormModal(null);
            void refresh();
          }}
        />
      )}
    </div>
  );
};
