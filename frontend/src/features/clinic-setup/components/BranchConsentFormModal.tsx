import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Eye, Loader2, AlertCircle, X, ChevronDown, FileText, Upload, FileUp, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import {
  getBranchConsentForm,
  getBranchConsentFile,
  updateBranchConsentForm,
} from '@/features/clinics/clinic.api';
import type {
  ClinicConsentContentType,
  ClinicConsentFormResponse,
  ClinicConsentFormStatus,
} from '@/features/clinics/clinic.api';
import ClinicConsentFormViewer from '@/features/patient-portal/components/ClinicConsentFormViewer';
import { ConsentStatusBadge } from './ConsentStatusBadge';
import { ConsentPdfPreview } from './ConsentPdfPreview';
import {
  MAX_CONSENT_PDF_BYTES,
  STATUS_EXPLANATION,
  formatConsentDateTime,
  formatFileSize,
  pdfProblem,
} from './consentForm.helpers';

interface BranchConsentFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  // All accessible branches
  accessibleBranches: { id: number; name: string }[];
  // The initially selected branch ID
  initialBranchId: number | null;
  onSuccess: () => void;
}

/** What the form will be once saved, so the screen can say so before the person clicks Save. */
const statusAfterSave = (configured: boolean, enabled: boolean): ClinicConsentFormStatus => {
  if (!configured) return 'NOT_CONFIGURED';
  return enabled ? 'ENABLED' : 'DISABLED';
};

export const BranchConsentFormModal: React.FC<BranchConsentFormModalProps> = ({
  isOpen,
  onClose,
  accessibleBranches,
  initialBranchId,
  onSuccess,
}) => {
  // Which branch's form is on screen. Until it matches the chosen branch the form is still loading, so nobody
  // can type into (and save over) a form that has not arrived yet.
  const [loadedFor, setLoadedFor] = useState<number | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [saving, setSaving] = useState(false);

  const [selectedBranchId, setSelectedBranchId] = useState<number | null>(initialBranchId);
  const [saved, setSaved] = useState<ClinicConsentFormResponse | null>(null);
  const [contentType, setContentType] = useState<ClinicConsentContentType>('TEXT');
  const [consentEnabled, setConsentEnabled] = useState(false);
  const [headerContent, setHeaderContent] = useState('');
  const [bodyContent, setBodyContent] = useState('');
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [showCurrentPdf, setShowCurrentPdf] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const hasMultipleAccessibleBranches = accessibleBranches.length > 1;

  // Load this branch's consent form whenever the branch changes.
  useEffect(() => {
    if (!isOpen || !selectedBranchId) return;
    let isMounted = true;
    getBranchConsentForm(selectedBranchId)
      .then((form) => {
        if (!isMounted) return;
        setSaved(form);
        setContentType(form.content_type ?? 'TEXT');
        setConsentEnabled(form.is_active);
        setHeaderContent(form.header_content || '');
        setBodyContent(form.body_content || '');
        setPendingFile(null);
        setFileError(null);
        setShowCurrentPdf(false);
        setLoadFailed(false);
        setLoadedFor(selectedBranchId);
      })
      .catch((e) => {
        console.error('Failed to load branch consent', e);
        if (isMounted) setLoadFailed(true);
      });
    return () => { isMounted = false; };
  }, [isOpen, selectedBranchId]);

  // Pick the branch when the modal opens.
  useEffect(() => {
    if (!isOpen) return;
    if (initialBranchId) setSelectedBranchId(initialBranchId);
    else if (accessibleBranches.length > 0) setSelectedBranchId(accessibleBranches[0].id);
  }, [isOpen, initialBranchId, accessibleBranches]);

  const loading = selectedBranchId !== null && loadedFor !== selectedBranchId && !loadFailed;
  const hasStoredPdf = Boolean(saved?.file_id);
  const hasPdf = hasStoredPdf || pendingFile !== null;
  const configured = contentType === 'PDF' ? hasPdf : bodyContent.trim().length > 0;
  // A form with nothing to show cannot be switched on, so it is never saved as "on".
  const effectiveEnabled = consentEnabled && configured;
  const resultingStatus = statusAfterSave(configured, effectiveEnabled);

  const chooseFile = (file: File | null | undefined) => {
    if (!file) return;
    const problem = pdfProblem(file);
    if (problem) {
      setFileError(problem);
      return;
    }
    setFileError(null);
    setPendingFile(file);
    setShowCurrentPdf(false);
  };

  const changeBranch = (id: number) => {
    setLoadFailed(false);
    setSelectedBranchId(id);
  };

  const loadPdfForPreview = useMemo(
    () => (): Promise<Blob> =>
      pendingFile ? Promise.resolve(pendingFile) : getBranchConsentFile(selectedBranchId as number),
    [pendingFile, selectedBranchId],
  );

  const handleSave = async () => {
    if (!selectedBranchId) return;
    try {
      setSaving(true);
      await updateBranchConsentForm(
        selectedBranchId,
        {
          title: 'Clinic Consent Form',
          header_content: headerContent.trim(),
          body_content: bodyContent.trim(),
          content_type: contentType,
          is_active: effectiveEnabled,
        },
        contentType === 'PDF' ? pendingFile : null,
      );
      toast.success(
        resultingStatus === 'ENABLED'
          ? 'Consent form saved and switched on.'
          : resultingStatus === 'DISABLED'
            ? 'Consent form saved. It is switched off.'
            : 'Saved. The consent form is not configured yet.',
      );
      onSuccess();
      onClose();
    } catch (e: unknown) {
      console.error(e);
      const data = (e as { response?: { data?: Record<string, unknown> } }).response?.data;
      const first = (v: unknown): string | undefined => (Array.isArray(v) ? first(v[0]) : typeof v === 'string' ? v : undefined);
      toast.error(first(data?.file) || first(data?.body_content) || first(data?.content_type) || first(data?.detail) || 'Failed to update consent form.');
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  const selectedBranchName = accessibleBranches.find((b) => b.id === selectedBranchId)?.name || 'Unknown Branch';

  const switchHint = !configured
    ? contentType === 'PDF'
      ? 'Upload a PDF first, then you can switch this on.'
      : 'Write the consent text first, then you can switch this on.'
    : 'When on, patients must read and sign this during online booking.';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-gray-900/50 backdrop-blur-sm">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] flex flex-col" role="dialog" aria-modal="true" aria-labelledby="consent-modal-title">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <h2 id="consent-modal-title" className="text-lg font-bold text-gray-900">Configure Clinic Consent Form</h2>
          <button onClick={onClose} aria-label="Close" className="text-gray-400 hover:text-gray-600 transition-colors">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {/* Which branch */}
          <div>
            <label htmlFor="consent-branch" className="block text-sm font-semibold text-gray-700 mb-1.5">Assign Clinic Consent Form To</label>
            {!hasMultipleAccessibleBranches ? (
              <input
                id="consent-branch"
                type="text"
                value={selectedBranchName}
                readOnly
                disabled
                className="w-full px-3 py-2 bg-gray-100 border border-gray-200 text-gray-500 rounded-lg text-sm cursor-not-allowed"
              />
            ) : (
              <div className="relative">
                <select
                  id="consent-branch"
                  value={selectedBranchId || ''}
                  onChange={(e) => changeBranch(Number(e.target.value))}
                  className="w-full pl-3 pr-10 py-2 border border-gray-200 rounded-lg text-sm text-gray-700 appearance-none focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                >
                  {accessibleBranches.map((branch) => (
                    <option key={branch.id} value={branch.id}>{branch.name}</option>
                  ))}
                </select>
                <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
              </div>
            )}
          </div>

          {/* Saved state */}
          <div className="bg-gray-50 rounded-lg border border-gray-200 p-4 flex flex-col gap-3">
            <p className="text-[11px] font-bold text-gray-500 uppercase tracking-widest">Clinic Consent Information</p>
            <div className="grid grid-cols-2 gap-y-4 gap-x-6">
              <div>
                <p className="text-xs text-gray-500 mb-0.5">Assigned Branch:</p>
                <p className="text-sm font-medium text-gray-900">{selectedBranchName}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500 mb-1">Status:</p>
                {saved ? <ConsentStatusBadge status={saved.status} /> : <span className="text-sm text-gray-400">—</span>}
              </div>
              <div>
                <p className="text-xs text-gray-500 mb-0.5">Updated By:</p>
                <p className="text-sm font-medium text-gray-900">{saved?.updated_by_name ?? '—'}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500 mb-0.5">Last Updated:</p>
                <p className="text-sm font-medium text-gray-900">{formatConsentDateTime(saved?.updated_at)}</p>
              </div>
            </div>
          </div>

          {loading ? (
            <div className="flex justify-center p-5">
              <Loader2 className="w-6 h-6 animate-spin text-blue-500" aria-label="Loading" />
            </div>
          ) : loadFailed ? (
            <div role="alert" className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
              <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
              <span>This branch's consent form could not be loaded, so it cannot be saved right now. Close this window and try again.</span>
            </div>
          ) : (
            <div className="space-y-4 pt-1">
              {/* What patients see: typed text or a PDF */}
              <fieldset>
                <legend className="block text-sm font-semibold text-gray-700 mb-1.5">Consent form content</legend>
                <div role="radiogroup" aria-label="Consent form content" className="inline-flex rounded-lg border border-gray-200 bg-gray-50 p-1 gap-1">
                  {([
                    { value: 'TEXT', label: 'Write text', icon: <FileText className="w-4 h-4" aria-hidden /> },
                    { value: 'PDF', label: 'Upload PDF', icon: <FileUp className="w-4 h-4" aria-hidden /> },
                  ] as const).map((option) => (
                    <button
                      key={option.value}
                      type="button"
                      role="radio"
                      aria-checked={contentType === option.value}
                      onClick={() => setContentType(option.value)}
                      className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 text-sm font-medium rounded-md transition-colors ${
                        contentType === option.value ? 'bg-white text-blue-700 shadow-sm border border-gray-200' : 'text-gray-600 hover:text-gray-800'
                      }`}
                    >
                      {option.icon}
                      {option.label}
                    </button>
                  ))}
                </div>
                <p className="text-xs text-gray-500 mt-1.5">
                  Patients see only the one you choose here. The other is kept, so you can switch back.
                </p>
              </fieldset>

              {contentType === 'TEXT' ? (
                <div className="space-y-4">
                  <div>
                    <label htmlFor="consent-header" className="block text-sm font-medium text-gray-700 mb-1">
                      Header Content <span className="text-xs font-normal text-gray-400">(optional, plain text)</span>
                    </label>
                    <textarea
                      id="consent-header"
                      value={headerContent}
                      onChange={(e) => setHeaderContent(e.target.value)}
                      rows={3}
                      placeholder="e.g. Acknowledgment of Policies and Procedures"
                      className="w-full px-3 py-2 rounded-md border border-[#E5E7EB] text-sm focus:outline-none focus:ring-2 focus:ring-blue-400"
                    />
                  </div>
                  <div>
                    <label htmlFor="consent-body" className="block text-sm font-medium text-gray-700 mb-1">
                      Body Content <span className="text-gray-400 text-xs font-normal">(plain text; line breaks are kept)</span>
                    </label>
                    <textarea
                      id="consent-body"
                      value={bodyContent}
                      onChange={(e) => setBodyContent(e.target.value)}
                      rows={7}
                      placeholder="Enter the main terms and conditions..."
                      className="w-full px-3 py-2 rounded-md border border-[#E5E7EB] text-sm focus:outline-none focus:ring-2 focus:ring-blue-400"
                    />
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="application/pdf,.pdf"
                    className="sr-only"
                    aria-label="Choose a consent form PDF"
                    onChange={(e) => {
                      chooseFile(e.target.files?.[0]);
                      e.target.value = '';
                    }}
                  />

                  {pendingFile ? (
                    <div className="flex items-center justify-between gap-3 p-3 rounded-lg border border-blue-200 bg-blue-50/60">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-gray-900 truncate">{pendingFile.name}</p>
                        <p className="text-xs text-blue-700">{formatFileSize(pendingFile.size)} · will be uploaded when you save</p>
                      </div>
                      <button type="button" onClick={() => setPendingFile(null)} className="text-xs font-medium text-gray-600 hover:text-gray-900 underline shrink-0">
                        Remove
                      </button>
                    </div>
                  ) : hasStoredPdf ? (
                    <div className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-200 bg-white">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-gray-900 truncate">{saved?.file_name}</p>
                        <p className="text-xs text-gray-500">
                          {formatFileSize(saved?.file_size)} · uploaded {formatConsentDateTime(saved?.file_uploaded_at)}
                        </p>
                      </div>
                      <div className="flex items-center gap-3 shrink-0">
                        <button type="button" onClick={() => setShowCurrentPdf((v) => !v)} className="text-xs font-medium text-blue-600 hover:text-blue-700">
                          {showCurrentPdf ? 'Hide' : 'View'}
                        </button>
                        <button type="button" onClick={() => fileInputRef.current?.click()} className="inline-flex items-center gap-1 text-xs font-medium text-gray-700 hover:text-gray-900">
                          <RefreshCw className="w-3.5 h-3.5" aria-hidden /> Replace PDF
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                      onDragLeave={() => setDragging(false)}
                      onDrop={(e) => { e.preventDefault(); setDragging(false); chooseFile(e.dataTransfer.files?.[0]); }}
                      className={`w-full flex flex-col items-center gap-1.5 px-4 py-8 rounded-lg border-2 border-dashed text-sm transition-colors ${
                        dragging ? 'border-blue-400 bg-blue-50' : 'border-gray-300 bg-gray-50 hover:border-blue-300 hover:bg-blue-50/40'
                      }`}
                    >
                      <Upload className="w-6 h-6 text-gray-400" aria-hidden />
                      <span className="font-medium text-gray-700">Choose a PDF, or drop it here</span>
                      <span className="text-xs text-gray-500">PDF only, up to {MAX_CONSENT_PDF_BYTES / (1024 * 1024)} MB</span>
                    </button>
                  )}

                  {fileError && (
                    <p role="alert" className="text-xs text-red-600 flex items-center gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5" aria-hidden /> {fileError}
                    </p>
                  )}
                  {hasStoredPdf && !pendingFile && showCurrentPdf && (
                    <ConsentPdfPreview load={() => getBranchConsentFile(selectedBranchId as number)} name={saved?.file_name} heightClass="h-[45vh]" />
                  )}
                  {hasStoredPdf && pendingFile && (
                    <p className="text-xs text-gray-500">
                      Saving replaces <span className="font-medium">{saved?.file_name}</span> for new patients. Records patients have already signed keep the file they signed.
                    </p>
                  )}
                </div>
              )}

              {configured && (
                <div>
                  <button
                    type="button"
                    onClick={() => setPreviewOpen(true)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#0575E6] bg-blue-50 border border-blue-200 rounded-md hover:bg-blue-100 transition-colors"
                  >
                    <Eye className="w-3.5 h-3.5" /> Live Preview
                  </button>
                </div>
              )}

              {/* The on/off switch */}
              <div className="flex items-center justify-between gap-4 pt-3 border-t border-gray-100">
                <div>
                  <h4 id="consent-switch-label" className="text-sm font-semibold text-gray-800">Require Consent Signature</h4>
                  <p id="consent-switch-hint" className="text-xs text-gray-500 mt-0.5">{switchHint}</p>
                </div>
                <label className={`relative inline-flex items-center shrink-0 ${configured ? 'cursor-pointer' : 'cursor-not-allowed opacity-50'}`}>
                  <input
                    type="checkbox"
                    role="switch"
                    className="sr-only peer"
                    aria-labelledby="consent-switch-label"
                    aria-describedby="consent-switch-hint"
                    checked={effectiveEnabled}
                    disabled={!configured}
                    onChange={(e) => setConsentEnabled(e.target.checked)}
                  />
                  <div className="w-9 h-5 bg-gray-200 peer-focus-visible:ring-2 peer-focus-visible:ring-blue-400 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-blue-600"></div>
                </label>
              </div>

              {/* What saving will do, in plain words */}
              <div className="flex items-start gap-2.5 p-3 bg-gray-50 border border-gray-200 rounded-lg text-xs text-gray-600" aria-live="polite">
                <ConsentStatusBadge status={resultingStatus} />
                <span className="pt-0.5">{STATUS_EXPLANATION[resultingStatus]}</span>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-100 flex items-center justify-end gap-3 bg-gray-50/50 rounded-b-xl">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50 transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving || loading || loadFailed}
            className="flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-blue-600 to-blue-500 text-white text-sm font-semibold rounded-md hover:opacity-90 transition-all disabled:opacity-50"
          >
            {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
            {saving ? 'Saving...' : 'Save Configuration'}
          </button>
        </div>
      </div>

      {previewOpen && (
        <ClinicConsentFormViewer
          isOpen={previewOpen}
          onClose={() => setPreviewOpen(false)}
          clinicName={selectedBranchName}
          title="Patient Consent Form"
          headerContent={headerContent}
          bodyContent={bodyContent}
          contentType={contentType}
          loadPdf={loadPdfForPreview}
          pdfName={pendingFile?.name ?? saved?.file_name}
          patientFullName="John Doe (Preview)"
          patientEmail="john.doe@example.com"
          onSigned={() => {
            toast.success('Signature preview triggered');
          }}
        />
      )}
    </div>
  );
};
