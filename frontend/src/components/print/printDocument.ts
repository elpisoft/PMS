/**
 * Printable documents rendered by the backend (clinical notes, invoices).
 *
 * Print remediation, Release 1 (2026-12-05): the HTML is fetched with the normal `Authorization` header through
 * `axiosInstance` (so the silent token refresh applies) and shown in `PrintPreviewModal`. No sign-in token is ever
 * placed in a URL, a new-tab address, an iframe `src` or the console.
 */
import axios from 'axios';
import axiosInstance from '@/lib/axios';

export type PrintErrorKind = 'session' | 'forbidden' | 'not_found' | 'network' | 'server' | 'malformed';

/** A print failure reduced to its kind. The original error (request headers, server text) is not kept. */
export class PrintDocumentError extends Error {
  readonly kind: PrintErrorKind;

  constructor(kind: PrintErrorKind) {
    super(`Print document unavailable (${kind})`);
    this.name = 'PrintDocumentError';
    this.kind = kind;
  }
}

const kindFromStatus = (status: number | undefined): PrintErrorKind => {
  if (status === undefined) return 'network';
  if (status === 401) return 'session';
  if (status === 403) return 'forbidden';
  if (status === 404) return 'not_found';
  return 'server';
};

/**
 * GET a backend print page as HTML. Throws `PrintDocumentError` on failure, or axios' cancel error when `signal`
 * aborts (the caller closed the preview).
 */
export const fetchPrintHtml = async (path: string, signal?: AbortSignal): Promise<string> => {
  let response;
  try {
    response = await axiosInstance.get<string>(path, { responseType: 'text', signal });
  } catch (error) {
    if (axios.isCancel(error)) throw error;
    throw new PrintDocumentError(kindFromStatus(axios.isAxiosError(error) ? error.response?.status : undefined));
  }
  const contentType = String(response.headers['content-type'] ?? '');
  const html = response.data;
  if (!contentType.includes('text/html') || typeof html !== 'string' || !/<html[\s>]/i.test(html)) {
    throw new PrintDocumentError('malformed');
  }
  return html;
};

/** Fixed, user-facing wording for each failure. Never includes server-provided text. */
export const printErrorMessage = (kind: PrintErrorKind, documentLabel: string): string => {
  switch (kind) {
    case 'session':
      return 'Your session has ended. Please sign in again, then print.';
    case 'forbidden':
      return `You don't have permission to print this ${documentLabel}.`;
    case 'not_found':
      return `This ${documentLabel} could not be found. It may have been deleted, or it is no longer available to you.`;
    case 'network':
      return 'Malasakit could not reach the server. Check your connection and try again.';
    case 'malformed':
      return 'The print preview could not be displayed. Please try again.';
    default:
      return `The ${documentLabel} could not be prepared for printing. Please try again.`;
  }
};

/** Failures that may succeed on a second attempt. */
export const canRetryPrint = (kind: PrintErrorKind): boolean =>
  kind === 'network' || kind === 'server' || kind === 'malformed';
