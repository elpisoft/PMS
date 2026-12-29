import type { ClinicConsentFormResponse, ClinicConsentFormStatus } from '@/features/clinics/clinic.api';

/** The consent PDF limit, as the server enforces it. */
export const MAX_CONSENT_PDF_BYTES = 5 * 1024 * 1024;

export const STATUS_LABEL: Record<ClinicConsentFormStatus, string> = {
  NOT_CONFIGURED: 'Not configured',
  ENABLED: 'Enabled',
  DISABLED: 'Disabled',
};

/** What each state means for patients, in plain words. */
export const STATUS_EXPLANATION: Record<ClinicConsentFormStatus, string> = {
  NOT_CONFIGURED:
    'No consent form has been set up for this branch yet. Patients are not asked to sign one when they book online. Write the text or upload a PDF, then switch it on.',
  ENABLED: 'Patients are asked to read and sign this consent form when they book online.',
  DISABLED:
    'The consent form is saved but switched off. Patients are not asked to sign it when they book online. Switch it on when you are ready.',
};

/** "Aug 3, 2026, 4:27 PM". Times are always 12-hour with AM/PM. */
export const formatConsentDateTime = (iso: string | null | undefined): string => {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true,
  });
};

export const formatFileSize = (bytes: number | null | undefined): string => {
  if (!bytes) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

/** A message for a PDF that cannot be uploaded, or null when it is fine (the server checks again). */
export const pdfProblem = (file: File): string | null => {
  if (!file.name.toLowerCase().endsWith('.pdf')) return 'Please choose a PDF file (the name must end in .pdf).';
  if (file.size === 0) return 'That file is empty.';
  if (file.size > MAX_CONSENT_PDF_BYTES) return `That PDF is too large. The most allowed is ${MAX_CONSENT_PDF_BYTES / (1024 * 1024)} MB.`;
  return null;
};

/** One branch's consent form, trimmed to what the lists show. `null` means it could not be loaded. */
export type ConsentRow = Pick<
  ClinicConsentFormResponse,
  'status' | 'is_active' | 'content_type' | 'file_name' | 'created_at' | 'updated_at' | 'created_by_name' | 'updated_by_name'
>;

/** What the Content column says: "Typed text", or "PDF: name". */
export const contentSummary = (row: ConsentRow | null | undefined): string => {
  if (!row || row.status === 'NOT_CONFIGURED') return '—';
  return row.content_type === 'PDF' ? `PDF: ${row.file_name ?? 'uploaded file'}` : 'Typed text';
};

/** The first branch that still needs a consent form, for the "Set up now" button. */
export const firstUnconfigured = (branchIds: number[], rows: Record<number, ConsentRow | null>): number | null =>
  branchIds.find((id) => rows[id]?.status === 'NOT_CONFIGURED') ?? null;
