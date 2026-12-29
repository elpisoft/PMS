/**
 * Calls for requests to edit finalised notes and letters (client concern 12, 2026-12-29).
 *
 * The note and letter payloads already carry the person's own `edit_access`; these calls ask for access, list the
 * requests an approver decides, and read or change the revision period.
 */
import axiosInstance from '@/lib/axios';
import type {
  EditRequestSummary,
  LetterVersion,
  RecordEditingSettings,
  RecordEditRequest,
  RecordEditRequestPage,
  RecordKind,
  RequestListFilter,
} from './record-editing.types';

const REQUESTS = '/clinical-templates/edit-requests';

/** `?status=` values for each tab of the Editing Requests page. */
export const STATUS_FOR_FILTER: Record<RequestListFilter, string> = {
  pending: 'pending',
  history: 'approved,expired,rejected,cancelled',
};

/** The author asks to edit a finalised note or letter whose revision period has ended. */
export const requestEditingAccess = async (
  kind: RecordKind,
  recordId: number,
  reason: string,
): Promise<EditRequestSummary> => {
  const url = kind === 'note'
    ? `/clinical-templates/notes/${recordId}/request_editing/`
    : `/letters/letters/${recordId}/request_editing/`;
  const response = await axiosInstance.post(url, { reason: reason.trim() });
  return response.data;
};

export interface ListRequestsParams {
  filter: RequestListFilter;
  kind?: RecordKind;
  search?: string;
  page?: number;
  /** Rows per page; the server's own page size when omitted. */
  pageSize?: number;
}

export const listEditRequests = async ({ filter, kind, search, page, pageSize }: ListRequestsParams): Promise<RecordEditRequestPage> => {
  const params: Record<string, string | number> = { status: STATUS_FOR_FILTER[filter] };
  if (kind) params.kind = kind;
  if (search?.trim()) params.search = search.trim();
  if (page && page > 1) params.page = page;
  if (pageSize) params.page_size = pageSize;
  const response = await axiosInstance.get(`${REQUESTS}/`, { params });
  return response.data;
};

export const approveEditRequest = async (id: number, note?: string): Promise<RecordEditRequest> => {
  const response = await axiosInstance.post(`${REQUESTS}/${id}/approve/`, { note: (note ?? '').trim() });
  return response.data;
};

export const rejectEditRequest = async (id: number, note: string): Promise<RecordEditRequest> => {
  const response = await axiosInstance.post(`${REQUESTS}/${id}/reject/`, { note: note.trim() });
  return response.data;
};

export const cancelEditRequest = async (id: number): Promise<RecordEditRequest> => {
  const response = await axiosInstance.post(`${REQUESTS}/${id}/cancel/`);
  return response.data;
};

export const getEditingSettings = async (): Promise<RecordEditingSettings> => {
  const response = await axiosInstance.get('/clinical-templates/editing-settings/');
  return response.data;
};

export const updateEditingSettings = async (revisionPeriodHours: number): Promise<RecordEditingSettings> => {
  const response = await axiosInstance.patch('/clinical-templates/editing-settings/', {
    revision_period_hours: revisionPeriodHours,
  });
  return response.data;
};

/** The saved states of a letter, newest first. */
export const getLetterVersions = async (letterId: number): Promise<LetterVersion[]> => {
  const response = await axiosInstance.get(`/letters/letters/${letterId}/versions/`);
  return response.data;
};
