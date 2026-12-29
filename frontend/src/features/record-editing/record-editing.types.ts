/**
 * Types for who may edit a finalised clinical note or letter, and the requests that unlock one
 * (client concern 12, 2026-12-29). They mirror the `edit_access` block the note and letter payloads carry and the
 * `/clinical-templates/edit-requests/` endpoints. Times are ISO strings in UTC.
 */

export type RecordKind = 'note' | 'letter';

/**
 * Where the signed-in user stands with one record:
 * - `draft`           the author's own draft (no time limit);
 * - `revision_period` final, but still inside the revision period (48 hours by default);
 * - `approved`        final and past the period, with an approved request that has not run out (24 hours);
 * - `locked`          the author's final record, past the period and with no access;
 * - `not_author`      someone else's record: it can be read, never edited.
 */
export type EditAccessState = 'draft' | 'revision_period' | 'approved' | 'locked' | 'not_author';

/** `EXPIRED` is a display value: an approved request whose 24 hours have passed. */
export type EditRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED' | 'EXPIRED';

/** A request as the note and letter payloads describe it (inside `edit_access`). */
export interface EditRequestSummary {
  id: number;
  status: EditRequestStatus;
  reason: string;
  requested_at: string;
  requested_by_name: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  expires_at: string | null;
  self_approved: boolean;
}

/** The `edit_access` block of a note or a letter. */
export interface EditAccess {
  can_edit: boolean;
  state: EditAccessState;
  is_author: boolean;
  author_name: string | null;
  /** True when a save must carry a reason (the record is final and the user may edit it). */
  requires_reason: boolean;
  /** End of the revision period or of the approved access; null for drafts. */
  editable_until: string | null;
  can_request: boolean;
  revision_period_hours: number;
  pending_request: EditRequestSummary | null;
  last_request: EditRequestSummary | null;
}

/** One row of the editing-requests list (the Manage page). */
export interface RecordEditRequest {
  id: number;
  kind: RecordKind;
  record_id: number;
  record_label: string;
  patient: number;
  patient_name: string;
  case_id: number | null;
  clinic: number;
  clinic_name: string;
  requested_by: number | null;
  requested_by_name: string | null;
  reason: string;
  created_at: string;
  status: Exclude<EditRequestStatus, 'EXPIRED'>;
  effective_status: EditRequestStatus;
  decided_by: number | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  expires_at: string | null;
  self_approved: boolean;
  /** Whether the signed-in user may approve or reject this request now. */
  can_decide: boolean;
}

export interface RecordEditRequestPage {
  count: number;
  next: string | null;
  previous: string | null;
  results: RecordEditRequest[];
}

/** The tabs of the Editing Requests page, each a set of `?status=` values. */
export type RequestListFilter = 'pending' | 'history';

export interface RecordEditingSettings {
  revision_period_hours: number;
  default_revision_period_hours: number;
  max_revision_period_hours: number;
  /** How long an approval lasts (24). Fixed, shown so the page can explain it. */
  approval_window_hours: number;
  modified_by_name: string | null;
  modified_at: string | null;
  can_edit: boolean;
}

/** One saved state of a letter (the original as issued, then every change). */
export interface LetterVersion {
  id: number;
  letter: number;
  version_number: number;
  subject: string;
  content_html: string;
  layout_letter_head: boolean;
  layout_remove_top_space: boolean;
  layout_date: boolean;
  layout_addressee: boolean;
  status: 'DRAFT' | 'FINAL' | 'SENT';
  is_signed: boolean;
  signed_at: string | null;
  has_pdf: boolean;
  amendment_reason: string;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
}

/** Codes the server puts beside a refusal (`{ detail, code }`), so a screen can react without reading the text. */
export type RefusalCode =
  | 'not_author'
  | 'request_pending'
  | 'locked'
  | 'final_note'
  | 'final_letter'
  | 'already_final'
  | 'not_final'
  | 'already_editable'
  | 'already_decided'
  | 'not_requester'
  | 'own_request'
  | 'not_approver';
