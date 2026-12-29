import React, { useState, useEffect } from 'react';
import { FileText, Loader2, Eye, X, AlertCircle } from 'lucide-react';
import { getBranchConsentForm, getBranchConsentFile } from '@/features/clinics/clinic.api';
import type { ClinicConsentContentType, ClinicConsentFormStatus } from '@/features/clinics/clinic.api';
import { ConsentStatusBadge } from './ConsentStatusBadge';
import { STATUS_EXPLANATION, formatConsentDateTime } from './consentForm.helpers';
import { ClinicConsentFormViewer } from '@/features/patient-portal/components/ClinicConsentFormViewer';

interface BranchConsentFormViewModalProps {
  isOpen: boolean;
  onClose: () => void;
  branchId: number;
  branchName: string;
}

export const BranchConsentFormViewModal: React.FC<BranchConsentFormViewModalProps> = ({
  isOpen,
  onClose,
  branchId,
  branchName,
}) => {
  const [loading, setLoading] = useState(true);
  
  // Consent data
  const [status, setStatus] = useState<ClinicConsentFormStatus>('NOT_CONFIGURED');
  const [contentType, setContentType] = useState<ClinicConsentContentType>('TEXT');
  const [fileName, setFileName] = useState<string | null>(null);
  const [headerContent, setHeaderContent] = useState('');
  const [bodyContent, setBodyContent] = useState('');
  
  // Audit data
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [updatedByName, setUpdatedByName] = useState<string | null>(null);
  const [createdAt, setCreatedAt] = useState<string | null>(null);
  const [createdByName, setCreatedByName] = useState<string | null>(null);

  // Live preview state
  const [previewOpen, setPreviewOpen] = useState(false);

  useEffect(() => {
    let isMounted = true;

    const loadConsent = async () => {
      try {
        setLoading(true);
        const consent = await getBranchConsentForm(branchId);
        if (!isMounted) return;
        setStatus(consent.status);
        setContentType(consent.content_type ?? 'TEXT');
        setFileName(consent.file_name);
        setHeaderContent(consent.header_content || '');
        setBodyContent(consent.body_content || '');
        setUpdatedAt(consent.updated_at);
        setCreatedAt(consent.created_at ?? null);
        setUpdatedByName(consent.updated_by_name);
        setCreatedByName(consent.created_by_name);
      } catch (e) {
        if (isMounted) {
          console.error('Failed to load branch consent', e);
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    };

    if (isOpen) {
      loadConsent();
    }

    return () => { isMounted = false; };
  }, [isOpen, branchId]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-5">
      {/* Backdrop */}
      <div 
        className="absolute inset-0 bg-gray-900/40 backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />
      
      {/* Modal Window */}
      <div className="relative w-full max-w-2xl bg-white rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]" role="dialog" aria-modal="true" aria-labelledby="consent-view-title">
        
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-white">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-indigo-50 rounded-xl flex items-center justify-center flex-shrink-0 border border-indigo-100/50">
              <FileText className="w-5 h-5 text-indigo-600" />
            </div>
            <div>
              <h3 id="consent-view-title" className="text-lg font-bold text-gray-900">View Consent Form</h3>
              <p className="text-sm text-gray-500">Read-only view for {branchName}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-5 bg-gray-50/50">
          
          {/* Information Card */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm mb-6 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Branch</p>
                <p className="text-sm font-medium text-gray-900 mt-0.5">{branchName}</p>
              </div>
              <div className="text-right">
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1">Status</p>
                <ConsentStatusBadge status={status} />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4 border-t border-gray-100 pt-3">
              <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1">Created By</p>
                <div className="flex flex-col">
                  <span className="text-sm font-medium text-gray-900">{createdByName ?? '—'}</span>
                  <span className="text-xs text-gray-500">
                    {createdByName ? formatConsentDateTime(createdAt) : 'Never'}
                  </span>
                </div>
              </div>
              <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1">Last Updated By</p>
                <div className="flex flex-col">
                  <span className="text-sm font-medium text-gray-900">{updatedByName ?? '—'}</span>
                  <span className="text-xs text-gray-500">
                    {updatedByName ? formatConsentDateTime(updatedAt) : 'Never'}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {loading ? (
            <div className="flex justify-center p-5">
              <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
            </div>
          ) : (
            <div className="space-y-4 pt-2">
              <div>
                <h4 className="text-sm font-semibold text-gray-800">Consent Signature Requirement</h4>
                <p className="text-xs text-gray-500 mt-0.5">{STATUS_EXPLANATION[status]}</p>
              </div>

              {status !== 'NOT_CONFIGURED' && (
                <div className="space-y-3 pt-2 border-t border-gray-100 flex flex-col items-center justify-center p-5">
                  <p className="text-sm text-gray-600 text-center">
                    {contentType === 'PDF'
                      ? <>This branch uses the uploaded PDF <span className="font-medium">{fileName}</span>.</>
                      : 'This branch uses the typed consent text.'}
                  </p>
                  <button
                    type="button"
                    onClick={() => setPreviewOpen(true)}
                    className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-indigo-600 border border-transparent rounded-lg shadow-sm hover:bg-indigo-700 transition-colors"
                  >
                    <Eye className="w-4 h-4" /> Open Document Preview
                  </button>
                </div>
              )}

              {status === 'NOT_CONFIGURED' && (
                <div className="flex items-start gap-2 p-4 bg-amber-50 border border-amber-200 rounded-lg text-sm text-amber-900">
                  <AlertCircle className="w-5 h-5 flex-shrink-0 text-amber-600" />
                  <span>Nothing has been set up for this branch yet. Use Set up to write the consent text or upload a PDF.</span>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-100 flex items-center justify-end bg-gray-50/50 rounded-b-xl">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50 transition-colors"
          >
            Close
          </button>
        </div>
      </div>

      {previewOpen && (
        <ClinicConsentFormViewer
          isOpen={previewOpen}
          onClose={() => setPreviewOpen(false)}
          clinicName={branchName}
          title="Patient Consent Form"
          headerContent={headerContent}
          bodyContent={bodyContent}
          contentType={contentType}
          loadPdf={() => getBranchConsentFile(branchId)}
          pdfName={fileName}
          patientFullName="John Doe (Preview)"
          patientEmail="john.doe@example.com"
          onSigned={() => {
            // Read-only, no-op
          }}
        />
      )}
    </div>
  );
};
