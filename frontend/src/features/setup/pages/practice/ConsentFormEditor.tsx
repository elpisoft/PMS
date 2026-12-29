import React, { useState, useEffect, useMemo, Suspense } from 'react';
import { FileText, Loader2, Edit } from 'lucide-react';
import { getClinicBranches } from '@/features/clinics/clinic.api';
import type { ClinicBranch } from '@/types/clinic';
import { BranchConsentFormModal } from '@/features/clinic-setup/components/BranchConsentFormModal';
import { BranchConsentFormViewModal } from '@/features/clinic-setup/components/BranchConsentFormViewModal';
import { ConsentStatusBadge } from '@/features/clinic-setup/components/ConsentStatusBadge';
import { useConsentStatuses } from '@/features/clinic-setup/components/useConsentStatuses';
import { contentSummary, formatConsentDateTime } from '@/features/clinic-setup/components/consentForm.helpers';

export const ConsentFormEditor: React.FC = () => {
  const [loadingBranches, setLoadingBranches] = useState(true);
  const [branches, setBranches] = useState<ClinicBranch[]>([]);

  // Modal state
  const [consentModalOpen, setConsentModalOpen] = useState(false);
  const [viewModalOpen, setViewModalOpen] = useState(false);
  const [selectedConsentBranchId, setSelectedConsentBranchId] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    getClinicBranches()
      .catch(() => ({ branches: [] as ClinicBranch[], main_clinic_id: 0 }))
      .then((res) => {
        if (cancelled) return;
        setBranches(res.branches);
        setLoadingBranches(false);
      });
    return () => { cancelled = true; };
  }, []);

  const accessibleBranches = useMemo(() => {
    return branches.map(b => ({
      id: b.id,
      name: b.is_main_branch ? `${b.name} (Main Branch)` : b.name
    }));
  }, [branches]);

  const branchIds = useMemo(() => accessibleBranches.map(b => b.id), [accessibleBranches]);
  const { rows, loaded, reload } = useConsentStatuses(branchIds);
  const loading = loadingBranches || (branchIds.length > 0 && !loaded);

  return (
    <div className="p-4 space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-indigo-600 rounded-xl flex items-center justify-center flex-shrink-0">
            <FileText className="w-5 h-5 text-white" />
          </div>
          <div>
            <h2 className="text-base font-bold text-gray-900">Clinic Consent Forms</h2>
            <p className="text-xs text-gray-500">
              Write a consent form or upload your own PDF for each branch, and switch it on when it is ready.
              Patients are asked to sign only while it is Enabled.
            </p>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-16">
          <Loader2 className="w-8 h-8 text-indigo-500 animate-spin" aria-label="Loading" />
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-gray-200 overflow-x-auto">
          <table className="w-full text-left text-sm whitespace-nowrap">
            <thead className="bg-gray-50 border-b border-gray-200">
              <tr>
                <th className="px-4 py-2.5 font-semibold text-gray-600">Branch Name</th>
                <th className="px-4 py-2.5 font-semibold text-gray-600">Status</th>
                <th className="px-4 py-2.5 font-semibold text-gray-600">Content</th>
                <th className="px-4 py-2.5 font-semibold text-gray-600">Created By</th>
                <th className="px-4 py-2.5 font-semibold text-gray-600">Last Modified By</th>
                <th className="px-4 py-2.5 font-semibold text-gray-600 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 bg-white">
              {accessibleBranches.map((branch) => {
                const row = rows[branch.id];
                const notConfigured = row?.status === 'NOT_CONFIGURED';

                return (
                  <tr key={branch.id} className="hover:bg-gray-50/50 transition-colors">
                    <td className="px-4 py-2.5 font-medium text-gray-900">{branch.name}</td>
                    <td className="px-4 py-2.5">
                      {row ? <ConsentStatusBadge status={row.status} /> : <span className="text-xs text-gray-400">Could not load</span>}
                    </td>
                    <td className="px-4 py-2.5 text-gray-500">{contentSummary(row)}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col">
                        <span className="text-gray-900 font-medium">{row?.created_by_name ?? '—'}</span>
                        <span className="text-xs text-gray-500">{row?.created_by_name ? formatConsentDateTime(row.created_at) : ''}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col">
                        <span className="text-gray-900 font-medium">{row?.updated_by_name ?? '—'}</span>
                        <span className="text-xs text-gray-500">{row?.updated_by_name ? formatConsentDateTime(row.updated_at) : ''}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {!notConfigured && (
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedConsentBranchId(branch.id);
                              setViewModalOpen(true);
                            }}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50 transition-colors"
                          >
                            <FileText className="w-3.5 h-3.5" /> View
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedConsentBranchId(branch.id);
                            setConsentModalOpen(true);
                          }}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-indigo-600 bg-indigo-50 border border-indigo-200 rounded-md hover:bg-indigo-100 transition-colors"
                        >
                          <Edit className="w-3.5 h-3.5" /> {notConfigured ? 'Set up' : 'Edit'}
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

      <Suspense fallback={null}>
        {consentModalOpen && (
          <BranchConsentFormModal
            isOpen={consentModalOpen}
            onClose={() => setConsentModalOpen(false)}
            accessibleBranches={accessibleBranches}
            initialBranchId={selectedConsentBranchId}
            onSuccess={reload}
          />
        )}
        {viewModalOpen && selectedConsentBranchId && (
          <BranchConsentFormViewModal
            isOpen={viewModalOpen}
            onClose={() => setViewModalOpen(false)}
            branchId={selectedConsentBranchId}
            branchName={accessibleBranches.find(b => b.id === selectedConsentBranchId)?.name || 'Unknown Branch'}
          />
        )}
      </Suspense>
    </div>
  );
};
