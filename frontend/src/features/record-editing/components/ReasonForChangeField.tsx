import React, { useId } from 'react';
import { MAX_REASON_LENGTH } from '../record-editing.helpers';
import type { RecordKind } from '../record-editing.types';

interface ReasonForChangeFieldProps {
  kind: RecordKind;
  value: string;
  onChange: (value: string) => void;
  error?: string | null;
  disabled?: boolean;
}

/**
 * The "Reason for this change" box above the Save button of a final note or letter (client concern 12). The server
 * refuses a change to a final record without one and keeps the reason with the saved version, so the history says why.
 */
export const ReasonForChangeField: React.FC<ReasonForChangeFieldProps> = ({ kind, value, onChange, error, disabled }) => {
  const id = useId();
  const what = kind === 'note' ? 'note' : 'letter';
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <label htmlFor={id} className="block text-sm font-semibold text-slate-800">
        Reason for this change <span className="text-red-500" aria-hidden="true">*</span>
      </label>
      <p className="text-xs text-slate-500 mt-0.5 mb-2">
        This {what} is final. Your reason is saved with the change in its history.
      </p>
      <textarea
        id={id}
        rows={2}
        value={value}
        disabled={disabled}
        maxLength={MAX_REASON_LENGTH}
        onChange={(e) => onChange(e.target.value)}
        placeholder="For example: corrected the side, added a late result."
        aria-required="true"
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        className={`w-full rounded-lg border px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400
                    focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 disabled:bg-slate-100 resize-y
                    ${error ? 'border-red-400 bg-red-50/40' : 'border-slate-300 bg-white'}`}
      />
      {error && <p id={`${id}-error`} role="alert" className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  );
};
