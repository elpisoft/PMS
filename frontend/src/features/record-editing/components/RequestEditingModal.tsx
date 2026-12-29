import React from 'react';
import { KeyRound } from 'lucide-react';
import toast from 'react-hot-toast';
import { revisionPeriodPhrase } from '../record-editing.helpers';
import { requestEditingAccess } from '../record-editing.api';
import type { RecordKind } from '../record-editing.types';
import { ReasonDialog } from './ReasonDialog';

interface RequestEditingModalProps {
  kind: RecordKind;
  recordId: number;
  revisionPeriodHours: number;
  onRequested: () => void;
  onClose: () => void;
}

/** The author's request to edit a final note or letter after its revision period (client concern 12). */
export const RequestEditingModal: React.FC<RequestEditingModalProps> = ({
  kind, recordId, revisionPeriodHours, onRequested, onClose,
}) => {
  const what = kind === 'note' ? 'note' : 'letter';
  return (
    <ReasonDialog
      title="Request editing access"
      subtitle={`Ask to correct this ${what}`}
      icon={KeyRound}
      label="Why do you need to edit it?"
      placeholder="For example: the wrong side was recorded, or a result was added late."
      required
      confirmLabel="Send request"
      busyLabel="Sending..."
      helper={(
        <>
          This {what} is final and its {revisionPeriodPhrase(revisionPeriodHours)} has ended. An Owner or Branch
          Manager will review your reason. If it is approved, only this {what} opens for you, for 24 hours, and every
          change is kept in its history.
        </>
      )}
      onSubmit={async (reason) => {
        await requestEditingAccess(kind, recordId, reason);
        toast.success('Request sent. You will be notified when it is decided.');
        onRequested();
      }}
      onClose={onClose}
    />
  );
};
