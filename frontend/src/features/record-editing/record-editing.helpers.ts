/**
 * Pure helpers for the editing rules of finalised notes and letters (client concern 12, 2026-12-29): the wording of
 * the notice beside an Edit button, the reading of the server's refusals, and small formatting helpers. No React and no
 * network, so the rules the screens follow can be tested on their own (`tests/record-editing.test.mjs`).
 *
 * The server decides everything; these helpers only describe what it answered. A record that arrives without an
 * `edit_access` block (an older payload) gets no notice and no block, and the server still refuses a wrong save.
 */
import type {
  EditAccess,
  EditRequestStatus,
  EditRequestSummary,
  RecordKind,
  RecordEditRequest,
} from './record-editing.types';

/** The server accepts reasons up to this long. */
export const MAX_REASON_LENGTH = 1000;

/** Fallback for a failed call whose body has no text. */
const GENERIC_FAILURE = 'Something went wrong. Please try again.';

// ─── Times and numbers ────────────────────────────────────────────────────────────────────────────────────────────

/** "Dec 30, 2026, 4:27 PM". Always 12-hour with AM/PM, whatever the browser's locale (the app's rule). */
export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true,
  });
}

/** 48 → "48 hours (2 days)", 1 → "1 hour", 0 → "no time". */
export function formatHours(hours: number): string {
  if (!Number.isFinite(hours) || hours <= 0) return 'no time';
  if (hours === 1) return '1 hour';
  const days = hours / 24;
  return hours >= 48 && Number.isInteger(days) ? `${hours} hours (${days} days)` : `${hours} hours`;
}

/**
 * The period as it reads inside a sentence, without nesting brackets: 48 → "revision period of 48 hours (2 days)",
 * 1 → "revision period of 1 hour". A clinic that locks records as soon as they are final (0) has "revision period".
 */
export function revisionPeriodPhrase(hours: number): string {
  return Number.isFinite(hours) && hours > 0 ? `revision period of ${formatHours(hours)}` : 'revision period';
}

// ─── The notice beside the Edit button ───────────────────────────────────────────────────────────────────────────────

export type NoticeTone = 'ok' | 'info' | 'warn' | 'neutral';

export interface AccessNotice {
  tone: NoticeTone;
  title: string;
  detail?: string;
  /** Show the "Request editing access" button. */
  canRequest: boolean;
}

const noun = (kind: RecordKind): string => (kind === 'note' ? 'note' : 'letter');

/** What the last request means for the person looking at a locked record, in one sentence (or nothing). */
function lastRequestLine(last: EditRequestSummary | null): string | undefined {
  if (!last) return undefined;
  if (last.status === 'REJECTED') {
    const by = last.decided_by_name ? ` by ${last.decided_by_name}` : '';
    const why = last.decision_note ? `: "${last.decision_note}"` : '.';
    return `Your last request was rejected${by}${why}`;
  }
  if (last.status === 'EXPIRED') {
    return `Your editing access ended on ${formatWhen(last.expires_at)}.`;
  }
  return undefined;
}

/**
 * The line shown above a note or a letter that tells its viewer where they stand: may they edit it, until when, or what
 * to do next. `null` means nothing needs saying (the author's own draft, or a payload without `edit_access`).
 */
export function describeAccess(access: EditAccess | null | undefined, kind: RecordKind): AccessNotice | null {
  if (!access) return null;
  const what = noun(kind);

  switch (access.state) {
    case 'draft':
      return null;

    case 'revision_period':
      if (!access.can_edit) return null;
      return {
        tone: 'ok',
        title: `You can edit this ${what} until ${formatWhen(access.editable_until)}.`,
        detail: `Its revision period is ${formatHours(access.revision_period_hours)}. Every change needs a reason and is kept in the history.`,
        canRequest: false,
      };

    case 'approved': {
      if (!access.can_edit) return null;
      const request = access.last_request;
      const approver = request?.self_approved
        ? 'Approved by you.'
        : request?.decided_by_name ? `Approved by ${request.decided_by_name}.` : 'Approved.';
      const note = request?.decision_note?.trim();
      return {
        tone: 'ok',
        title: `Editing access approved. You can edit this ${what} until ${formatWhen(access.editable_until)}.`,
        detail: `${approver}${note ? ` Their note: ${note}` : ''} Every change needs a reason and is kept in the history.`,
        canRequest: false,
      };
    }

    case 'locked': {
      if (access.pending_request) {
        return {
          tone: 'info',
          title: `Your request to edit this ${what} is waiting for approval.`,
          detail: `Sent ${formatWhen(access.pending_request.requested_at)}. An Owner or Branch Manager will decide, and you will be notified.`,
          canRequest: false,
        };
      }
      const earlier = lastRequestLine(access.last_request);
      return {
        tone: 'warn',
        title: `This ${what} is locked.`,
        detail: [
          `Its ${revisionPeriodPhrase(access.revision_period_hours)} has ended. Request editing access to correct it; if it is approved you can edit it for 24 hours.`,
          earlier,
        ].filter(Boolean).join(' '),
        canRequest: access.can_request,
      };
    }

    case 'not_author': {
      const who = access.author_name || 'its author';
      return {
        tone: 'neutral',
        title: `Only ${who} can edit this ${what}.`,
        detail: 'You can read it, but not change it.',
        canRequest: false,
      };
    }

    default:
      return null;
  }
}

/** Whether the Edit control should be usable. Without an `edit_access` block the server is left to decide. */
export function canEditRecord(access: EditAccess | null | undefined): boolean {
  return access ? access.can_edit : true;
}

/** Whether a save of this record must carry a reason for the change. */
export function needsReason(access: EditAccess | null | undefined): boolean {
  return !!access && access.can_edit && access.requires_reason;
}

// ─── Reasons ──────────────────────────────────────────────────────────────────────────────────────────────────────

/** The message beside a reason box, or `null` when the reason is acceptable. */
export function reasonProblem(reason: string, blankMessage = 'Enter a reason.'): string | null {
  const text = reason.trim();
  if (!text) return blankMessage;
  if (text.length > MAX_REASON_LENGTH) return `Keep the reason under ${MAX_REASON_LENGTH} characters.`;
  return null;
}

// ─── Reading the server's refusals ─────────────────────────────────────────────────────────────────────────────────

export interface Refusal {
  status: number | null;
  /** The server's `code` (for example `locked`), or null. */
  code: string | null;
  /** Text fit to show the person. */
  message: string;
}

function firstText(value: unknown): string {
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return firstText(value[0]);
  if (value && typeof value === 'object') {
    for (const inner of Object.values(value as Record<string, unknown>)) {
      const text = firstText(inner);
      if (text) return text;
    }
  }
  return '';
}

/**
 * Reads a failed call (an Axios error, or anything) into a status, a code and one message. A refusal from these rules
 * carries `{ detail, code }`; a missing reason carries `{ amendment_reason: [...] }` or `{ reason: [...] }`.
 */
export function readRefusal(error: unknown): Refusal {
  const response = (error as { response?: { status?: number; data?: unknown } } | null | undefined)?.response;
  const data = response?.data;
  const status = typeof response?.status === 'number' ? response.status : null;

  let code: string | null = null;
  let message = '';
  if (data && typeof data === 'object' && !Array.isArray(data)) {
    const { code: rawCode, ...body } = data as Record<string, unknown>;
    code = firstText(rawCode) || null;
    // The code is never text for a person, so it is kept out of the fallback below.
    message = firstText(body.detail) || firstText(body.amendment_reason) || firstText(body.reason) || firstText(body);
  } else if (typeof data === 'string' && data.length < 300 && !data.trimStart().startsWith('<')) {
    message = data;
  }
  return { status, code, message: message || GENERIC_FAILURE };
}

/** The server's complaint about the reason field (`amendment_reason`), or null when it did not complain about it. */
export function readReasonError(error: unknown): string | null {
  const data = (error as { response?: { data?: unknown } } | null | undefined)?.response?.data;
  if (!data || typeof data !== 'object' || Array.isArray(data)) return null;
  return firstText((data as Record<string, unknown>).amendment_reason) || null;
}

/** A refusal that means "this record can no longer be edited by you": the screen should refresh its access block. */
export function isAccessRefusal(refusal: Refusal): boolean {
  return refusal.status === 403 && ['locked', 'not_author', 'request_pending'].includes(refusal.code ?? '');
}

// ─── The requests list ─────────────────────────────────────────────────────────────────────────────────────────────

export const REQUEST_STATUS_LABEL: Record<EditRequestStatus, string> = {
  PENDING: 'Waiting',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
  CANCELLED: 'Cancelled',
  EXPIRED: 'Expired',
};

export const REQUEST_STATUS_STYLE: Record<EditRequestStatus, string> = {
  PENDING: 'bg-amber-50 text-amber-800 border-amber-200',
  APPROVED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  REJECTED: 'bg-red-50 text-red-700 border-red-200',
  CANCELLED: 'bg-gray-100 text-gray-600 border-gray-200',
  EXPIRED: 'bg-gray-100 text-gray-600 border-gray-200',
};

/** Where "Open" should take a person who wants to read the record behind a request. */
export function recordLocation(request: Pick<RecordEditRequest, 'patient' | 'case_id'>): string {
  return request.case_id
    ? `/patients/${request.patient}/cases/${request.case_id}/clinical-documentation`
    : `/clients/${request.patient}`;
}

/** "Approved by Dr. Cruz" / "Approved by the author (Owner)" for the history column. */
export function describeDecision(request: Pick<RecordEditRequest, 'effective_status' | 'decided_by_name' | 'self_approved'>): string {
  const by = request.decided_by_name || 'someone';
  switch (request.effective_status) {
    case 'APPROVED':
    case 'EXPIRED':
      return request.self_approved ? `Approved by the author (Owner)` : `Approved by ${by}`;
    case 'REJECTED':
      return `Rejected by ${by}`;
    case 'CANCELLED':
      return 'Withdrawn by the author';
    default:
      return 'Waiting for a decision';
  }
}
