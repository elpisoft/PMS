import React, { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import type { AxiosError } from 'axios';
import { Plus, Pencil, Trash2, Eye, EyeOff, Loader2, AlertCircle, Stethoscope, Info } from 'lucide-react';
import { clinicDisciplineApi, type DisciplineRow } from '@/features/clinics/discipline.api';
import { useDisciplineOptions } from '@/features/setup/hooks/useDisciplineOptions';
import { cleanDisciplineName, disciplineServerMessage, usageSummary } from '@/features/setup/disciplines.helpers';
import { DisciplineNameModal } from './components/DisciplineNameModal';

type NameModal = { mode: 'add' } | { mode: 'rename'; row: DisciplineRow };

const reasonFrom = (err: unknown, fallback: string): string =>
  disciplineServerMessage((err as AxiosError)?.response?.data) || fallback;

/**
 * Manage > Clinical > Disciplines (client concern 6, 2026-12-25).
 *
 * The clinic's disciplines: the six built-in ones, which are always there, and the clinic's own, shared by all of its
 * branches and never shown to another clinic. Owner and Branch Manager add, rename, hide and delete the clinic's own;
 * everyone else only reads. The server enforces this too.
 */
export const ClinicDisciplines: React.FC = () => {
  const queryClient = useQueryClient();
  const { rows, isLoading, isError, canManage, refresh } = useDisciplineOptions();

  const [nameModal, setNameModal] = useState<NameModal | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DisciplineRow | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  /** Reload the list, and the services that show a discipline's name. */
  const afterChange = () => {
    void refresh();
    void queryClient.invalidateQueries({ queryKey: ['clinic-services'] });
  };

  const saveName = async (name: string) => {
    const clean = cleanDisciplineName(name);
    try {
      if (nameModal?.mode === 'rename' && nameModal.row.id !== null) {
        const updated = await clinicDisciplineApi.update(nameModal.row.id, { label: clean });
        toast.success(`Renamed to "${updated.label}".`);
      } else {
        const created = await clinicDisciplineApi.create(clean);
        toast.success(`"${created.label}" added.`);
      }
    } catch (err) {
      throw new Error(reasonFrom(err, 'Could not save the discipline. Please try again.'));
    }
    setNameModal(null);
    afterChange();
  };

  const toggleActive = async (row: DisciplineRow) => {
    if (row.id === null || busyId !== null) return;
    setBusyId(row.id);
    try {
      await clinicDisciplineApi.update(row.id, { is_active: !row.is_active });
      toast.success(
        row.is_active
          ? `"${row.label}" hidden. It stays on the practitioners and services that already use it.`
          : `"${row.label}" is available again.`,
      );
      afterChange();
    } catch (err) {
      toast.error(reasonFrom(err, 'Could not update the discipline. Please try again.'));
    } finally {
      setBusyId(null);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleteTarget.id === null) return;
    setDeleting(true);
    try {
      await clinicDisciplineApi.remove(deleteTarget.id);
      toast.success(`"${deleteTarget.label}" deleted.`);
    } catch (err) {
      toast.error(reasonFrom(err, 'Could not delete the discipline. Please try again.'));
    } finally {
      setDeleting(false);
      setDeleteTarget(null);
      afterChange();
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
        <p className="text-sm">Could not load your disciplines. Refresh the page and try again.</p>
      </div>
    );
  }

  const hasCustom = rows.some(row => row.is_custom);

  return (
    <div className="p-4 space-y-4">
      {/* Page header */}
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-xs text-gray-400 uppercase tracking-wider font-medium">Items &rsaquo; Disciplines</p>
          <h1 className="text-2xl font-bold text-gray-900 mt-0.5">Disciplines</h1>
          <p className="text-sm text-gray-500 mt-1 max-w-3xl">
            The disciplines your practitioners and services belong to. The built-in ones are always available. Add your own
            for any discipline that isn&rsquo;t listed; it is shared by all of your branches and never appears for another clinic.
            A specialty, such as Orthopaedics under Medical Doctor (MD), is set separately on the practitioner.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => setNameModal({ mode: 'add' })}
            className="flex items-center gap-2 px-4 py-2.5 bg-teal-600 text-white text-xs font-semibold rounded-xl hover:bg-teal-700 transition-colors shadow-sm shrink-0"
          >
            <Plus className="w-4 h-4" />
            Add discipline
          </button>
        )}
      </div>

      {!canManage && (
        <div className="flex items-start gap-2 p-3 bg-sky-50 border border-sky-200 rounded-xl text-sky-800 text-xs">
          <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <p>Only an Owner or Branch Manager can add or change disciplines.</p>
        </div>
      )}

      {/* Table */}
      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-100 bg-gray-50 text-xs text-gray-500 font-semibold uppercase tracking-wider">
              <th className="px-4 py-3 text-left">Discipline</th>
              <th className="px-4 py-3 text-left w-28">Type</th>
              <th className="px-4 py-3 text-left">Used by</th>
              <th className="px-4 py-3 text-left w-28">Status</th>
              {canManage && <th className="px-4 py-3 text-center w-32">Actions</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-50">
            {rows.map(row => {
              const editable = canManage && row.is_custom && row.id !== null;
              const used = usageSummary(row);
              return (
                <tr key={row.value} className={`hover:bg-gray-50 transition-colors ${!row.is_active ? 'opacity-60' : ''}`}>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-1.5 font-medium text-gray-800">
                      <Stethoscope className="w-3.5 h-3.5 text-teal-500" />
                      {row.label}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${
                      row.is_custom
                        ? 'bg-teal-50 text-teal-700 border-teal-200'
                        : 'bg-slate-50 text-slate-600 border-slate-200'
                    }`}>
                      {row.is_custom ? 'Custom' : 'Built-in'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-gray-600">{used}</td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${
                      row.is_active
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-gray-100 text-gray-500 border-gray-200'
                    }`}>
                      {row.is_active ? 'Active' : 'Hidden'}
                    </span>
                  </td>
                  {canManage && (
                    <td className="px-4 py-3">
                      {editable ? (
                        <div className="flex items-center justify-center gap-1">
                          <button
                            type="button"
                            onClick={() => setNameModal({ mode: 'rename', row })}
                            className="p-1.5 hover:bg-blue-50 text-blue-500 rounded-lg transition-colors"
                            title="Rename"
                            aria-label={`Rename ${row.label}`}
                          >
                            <Pencil className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => void toggleActive(row)}
                            disabled={busyId !== null}
                            className="p-1.5 hover:bg-amber-50 text-amber-500 rounded-lg transition-colors disabled:opacity-40"
                            title={row.is_active ? 'Hide: stop offering it for new choices' : 'Show it again'}
                            aria-label={`${row.is_active ? 'Hide' : 'Show'} ${row.label}`}
                          >
                            {busyId === row.id
                              ? <Loader2 className="w-4 h-4 animate-spin" />
                              : row.is_active ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(row)}
                            disabled={!row.can_delete}
                            className="p-1.5 hover:bg-red-50 text-red-400 rounded-lg transition-colors disabled:opacity-30 disabled:hover:bg-transparent disabled:cursor-not-allowed"
                            title={row.can_delete ? 'Delete' : `In use (${used}). Hide it instead.`}
                            aria-label={`Delete ${row.label}`}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      ) : (
                        <p className="text-center text-gray-300">—</p>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>

        {!hasCustom && (
          <div className="px-4 py-4 border-t border-gray-100 text-xs text-gray-500">
            {canManage
              ? 'You have not added any disciplines of your own yet. Use "Add discipline" for any discipline that isn’t in the list.'
              : 'Your clinic has not added any disciplines of its own.'}
          </div>
        )}
      </div>

      {nameModal && (
        <DisciplineNameModal
          key={nameModal.mode === 'rename' ? `rename-${nameModal.row.value}` : 'add'}
          initialName={nameModal.mode === 'rename' ? nameModal.row.label : null}
          onClose={() => setNameModal(null)}
          onSave={saveName}
        />
      )}

      {/* Delete confirmation */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-3">
          <div role="dialog" aria-modal="true" className="bg-white rounded-2xl shadow-xl w-full max-w-sm p-4 space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-red-100 rounded-full flex items-center justify-center flex-shrink-0">
                <Trash2 className="w-5 h-5 text-red-500" />
              </div>
              <div>
                <h3 className="font-bold text-gray-900">Delete discipline</h3>
                <p className="text-sm text-gray-500">This action cannot be undone.</p>
              </div>
            </div>
            <p className="text-sm text-gray-700">
              Delete <strong>&ldquo;{deleteTarget.label}&rdquo;</strong>? No practitioner or service uses it.
            </p>
            <div className="flex gap-3 justify-end">
              <button
                type="button"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
                className="px-4 py-2 text-sm bg-gray-100 text-gray-700 rounded-xl hover:bg-gray-200 transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void confirmDelete()}
                disabled={deleting}
                className="flex items-center gap-2 px-4 py-2 text-sm bg-red-500 text-white rounded-xl hover:bg-red-600 transition-colors disabled:opacity-50"
              >
                {deleting && <Loader2 className="w-4 h-4 animate-spin" />}
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
