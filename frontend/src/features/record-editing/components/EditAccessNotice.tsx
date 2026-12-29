import React, { useState } from 'react';
import { Hourglass, Lock, LockOpen } from 'lucide-react';
import { describeAccess, type NoticeTone } from '../record-editing.helpers';
import type { EditAccess, RecordKind } from '../record-editing.types';
import { RequestEditingModal } from './RequestEditingModal';

interface EditAccessNoticeProps {
  kind: RecordKind;
  recordId: number;
  access: EditAccess | null | undefined;
  /** Called once a request has been sent, so the screen can reload the record and show "waiting for approval". */
  onRequested: () => void;
  className?: string;
}

const TONE: Record<NoticeTone, { box: string; icon: string; Icon: React.ElementType }> = {
  ok:      { box: 'bg-emerald-50 border-emerald-200 text-emerald-900', icon: 'text-emerald-600', Icon: LockOpen },
  info:    { box: 'bg-sky-50 border-sky-200 text-sky-900',             icon: 'text-sky-600',     Icon: Hourglass },
  warn:    { box: 'bg-amber-50 border-amber-200 text-amber-900',       icon: 'text-amber-600',   Icon: Lock },
  neutral: { box: 'bg-slate-50 border-slate-200 text-slate-800',       icon: 'text-slate-500',   Icon: Lock },
};

/**
 * The one line above a note or a letter that says where the viewer stands: free to edit until a time, locked with a
 * button to ask for access, waiting for a decision, or someone else's record to read only (client concern 12).
 * Shows nothing for the author's own draft.
 */
export const EditAccessNotice: React.FC<EditAccessNoticeProps> = ({ kind, recordId, access, onRequested, className = '' }) => {
  const [asking, setAsking] = useState(false);
  const notice = describeAccess(access, kind);
  if (!notice || !access) return null;

  const { box, icon, Icon } = TONE[notice.tone];
  return (
    <>
      <div role="status" className={`flex items-start gap-3 rounded-xl border px-4 py-3 ${box} ${className}`}>
        <Icon className={`w-5 h-5 mt-0.5 shrink-0 ${icon}`} aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold leading-snug">{notice.title}</p>
          {notice.detail && <p className="text-xs leading-relaxed mt-0.5 opacity-90">{notice.detail}</p>}
        </div>
        {notice.canRequest && (
          <button
            type="button"
            onClick={() => setAsking(true)}
            className="shrink-0 px-3.5 py-2 text-xs font-semibold text-white bg-amber-600 hover:bg-amber-700
                       rounded-lg transition-colors focus:outline-none focus-visible:ring-2
                       focus-visible:ring-amber-500 focus-visible:ring-offset-2"
          >
            Request editing access
          </button>
        )}
      </div>
      {asking && (
        <RequestEditingModal
          kind={kind}
          recordId={recordId}
          revisionPeriodHours={access.revision_period_hours}
          onRequested={onRequested}
          onClose={() => setAsking(false)}
        />
      )}
    </>
  );
};
