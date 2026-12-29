import React, { useState } from 'react';
import { Edit2, Hourglass, Lock } from 'lucide-react';
import { canEditRecord, describeAccess, formatWhen } from '../record-editing.helpers';
import type { EditAccess, RecordKind } from '../record-editing.types';
import { RequestEditingModal } from './RequestEditingModal';

interface RecordEditButtonProps {
  kind: RecordKind;
  recordId: number;
  access: EditAccess | null | undefined;
  /** Opens the editor. Only called when the person may edit. */
  onEdit: () => void;
  /** Called once a request has been sent, so the list can reload and show "waiting". */
  onRequested: () => void;
  /** `icon` is the small pencil of a feed row; `button` is a labelled button of a modal footer. */
  variant: 'icon' | 'button';
}

/**
 * The Edit control of a note or a letter, in the form the rules allow (client concern 12):
 * a pencil while the person may edit; for the author of a locked record, a lock that opens "Request editing access";
 * an hourglass while a request waits; and a greyed lock on someone else's record. The server enforces the same rules,
 * so a stale screen is refused rather than trusted.
 */
export const RecordEditButton: React.FC<RecordEditButtonProps> = ({ kind, recordId, access, onEdit, onRequested, variant }) => {
  const [asking, setAsking] = useState(false);
  const what = kind === 'note' ? 'note' : 'letter';
  const notice = describeAccess(access, kind);

  const mayEdit = canEditRecord(access);
  const waiting = !!access?.pending_request;
  const mayRequest = !mayEdit && !!access?.can_request;

  let title: string;
  if (mayEdit) {
    title = access?.state === 'revision_period' || access?.state === 'approved'
      ? `Edit ${what} (until ${formatWhen(access.editable_until)})`
      : `Edit ${what}`;
  } else if (waiting) {
    title = `Waiting for approval to edit this ${what}`;
  } else if (mayRequest) {
    title = `Locked. Request editing access to edit this ${what}`;
  } else {
    title = notice ? `${notice.title} ${notice.detail ?? ''}`.trim() : `You cannot edit this ${what}`;
  }

  const stop = (e: React.MouseEvent) => e.stopPropagation();

  const click = (e: React.MouseEvent) => {
    stop(e);
    if (mayEdit) onEdit();
    else if (mayRequest) setAsking(true);
  };

  const interactive = mayEdit || mayRequest;
  const Icon = mayEdit ? Edit2 : waiting ? Hourglass : Lock;

  const modal = asking && access && (
    <RequestEditingModal
      kind={kind}
      recordId={recordId}
      revisionPeriodHours={access.revision_period_hours}
      onRequested={onRequested}
      onClose={() => setAsking(false)}
    />
  );

  if (variant === 'icon') {
    const tone = mayEdit
      ? 'text-slate-400 hover:text-emerald-600 hover:bg-emerald-50'
      : mayRequest
        ? 'text-amber-500 hover:text-amber-700 hover:bg-amber-50'
        : waiting
          ? 'text-sky-500'
          : 'text-slate-300';
    return (
      <>
        <button
          type="button"
          onClick={click}
          disabled={!interactive}
          aria-disabled={!interactive}
          title={title}
          aria-label={title}
          className={`p-1.5 rounded-md transition-colors ${tone} ${interactive ? '' : 'cursor-not-allowed'}`}
        >
          <Icon className="w-4 h-4" aria-hidden="true" />
        </button>
        {modal}
      </>
    );
  }

  const label = mayEdit ? 'Edit' : waiting ? 'Request pending' : mayRequest ? 'Request editing access' : 'Edit';
  const style = mayEdit
    ? 'text-sky-700 bg-sky-50 border-sky-100 hover:bg-sky-100'
    : mayRequest
      ? 'text-amber-800 bg-amber-50 border-amber-200 hover:bg-amber-100'
      : waiting
        ? 'text-sky-700 bg-sky-50 border-sky-100'
        : 'text-gray-400 bg-gray-50 border-gray-200';
  return (
    <>
      <button
        type="button"
        onClick={click}
        disabled={!interactive}
        aria-disabled={!interactive}
        title={title}
        className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium border rounded-xl transition-colors
                    ${style} ${interactive ? '' : 'cursor-not-allowed'}`}
      >
        <Icon className="w-4 h-4" aria-hidden="true" />
        {label}
      </button>
      {modal}
    </>
  );
};
