import React from 'react';
import { AlertTriangle } from 'lucide-react';
import type { PossibleDuplicateNoticeData } from '../types/patient';
import { possibleDuplicateText } from './possibleDuplicateText';

/**
 * Information-only notice (client concern 8.C, 2026-12-26). It appears on the client page and on the appointment when
 * an online booking created this client although another client matched in part. It has no buttons: staff decide
 * whether to merge the two from Clients. The server removes it once either profile is merged, archived or deleted.
 */
interface PossibleDuplicateNoticeProps {
  notice?: PossibleDuplicateNoticeData | null;
  className?: string;
}

export const PossibleDuplicateNotice: React.FC<PossibleDuplicateNoticeProps> = ({ notice, className = '' }) => {
  if (!notice) return null;
  return (
    <div
      role="note"
      data-testid="possible-duplicate-notice"
      className={`flex items-start gap-2.5 bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 ${className}`}
    >
      <AlertTriangle className="w-4 h-4 text-amber-600 mt-0.5 flex-shrink-0" aria-hidden="true" />
      <div>
        <p className="text-sm font-semibold text-amber-900">Possible duplicate client</p>
        <p className="text-xs text-amber-800 mt-0.5">{possibleDuplicateText(notice)}</p>
      </div>
    </div>
  );
};
