import React, { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Loader2, X } from 'lucide-react';
import { MAX_REASON_LENGTH, readRefusal, reasonProblem } from '../record-editing.helpers';

interface ReasonDialogProps {
  title: string;
  subtitle?: string;
  icon: React.ElementType;
  label: string;
  placeholder?: string;
  /** When false the box may stay empty (the optional note of an approval). */
  required: boolean;
  confirmLabel: string;
  busyLabel: string;
  tone?: 'primary' | 'danger';
  helper?: React.ReactNode;
  /** Sends the text. Throwing keeps the dialog open and shows the server's message. */
  onSubmit: (text: string) => Promise<void>;
  onClose: () => void;
}

const FOCUSABLE = 'button:not([disabled]), textarea:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

/**
 * One box for a reason, used to ask for editing access, to approve with a note and to reject with a note
 * (client concern 12). Nothing is sent until the person presses the button; a refusal from the server is shown inside
 * the dialog and the text is kept, so a long reason is never lost to a failed call.
 */
export const ReasonDialog: React.FC<ReasonDialogProps> = ({
  title, subtitle, icon: Icon, label, placeholder, required, confirmLabel, busyLabel, tone = 'primary', helper,
  onSubmit, onClose,
}) => {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const titleId = useId();
  const fieldId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const returnFocusTo = useRef<Element | null>(null);

  // Hand focus back to whatever opened the dialog when it closes.
  useEffect(() => {
    returnFocusTo.current = document.activeElement;
    return () => {
      if (returnFocusTo.current instanceof HTMLElement) returnFocusTo.current.focus();
    };
  }, []);

  const send = async () => {
    const problem = required ? reasonProblem(text) : (text.trim().length > MAX_REASON_LENGTH ? reasonProblem(text) : null);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(text.trim());
      onClose();
    } catch (err) {
      setError(readRefusal(err).message);
      setBusy(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape' && !busy) {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== 'Tab') return;
    const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === dialogRef.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const confirmStyle = tone === 'danger'
    ? 'bg-red-600 hover:bg-red-700 focus-visible:ring-red-500'
    : 'bg-sky-600 hover:bg-sky-700 focus-visible:ring-sky-500';
  const iconStyle = tone === 'danger' ? 'bg-red-50 text-red-600' : 'bg-sky-50 text-sky-600';

  return createPortal(
    <div
      className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
      onKeyDown={handleKeyDown}
      // React events bubble through portals: keep clicks inside the dialog from reaching the row that opened it.
      onClick={(e) => e.stopPropagation()}
      // A stray click outside must not throw away a reason that was just typed.
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget || busy || text.trim()) return;
        e.preventDefault();
        onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="relative w-full max-w-lg max-h-[calc(100dvh-2rem)] flex flex-col bg-white rounded-2xl
                   shadow-2xl border border-gray-100 overflow-hidden outline-none"
      >
        <div className="shrink-0 px-6 py-4 border-b border-gray-100 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${iconStyle}`}>
              <Icon className="w-5 h-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h3 id={titleId} className="text-base font-bold text-gray-900">{title}</h3>
              {subtitle && <p className="text-xs text-gray-500">{subtitle}</p>}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close"
            className="p-1.5 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100
                       transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-4 overflow-y-auto">
          {helper && <div className="text-sm text-gray-600 leading-relaxed">{helper}</div>}

          {error && (
            <div role="alert" className="flex items-start gap-2 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
              <p className="text-sm text-red-700">{error}</p>
            </div>
          )}

          <div>
            <label htmlFor={fieldId} className="block text-sm font-semibold text-gray-800 mb-1.5">
              {label}{required && <span className="text-red-500" aria-hidden="true"> *</span>}
            </label>
            <textarea
              id={fieldId}
              autoFocus
              rows={5}
              value={text}
              disabled={busy}
              onChange={(e) => { setText(e.target.value); if (error) setError(null); }}
              placeholder={placeholder}
              aria-required={required}
              aria-invalid={!!error}
              className="w-full rounded-xl border border-gray-300 px-3.5 py-2.5 text-sm text-gray-900
                         placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-sky-500
                         focus:border-sky-500 disabled:bg-gray-50 resize-y"
            />
            <p className="mt-1 text-right text-xs text-gray-400" aria-live="off">
              {text.length}/{MAX_REASON_LENGTH}
            </p>
          </div>
        </div>

        <div className="shrink-0 px-6 py-4 border-t border-gray-100 bg-gray-50/60 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="px-4 py-2.5 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-xl
                       hover:bg-gray-50 transition-colors disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={send}
            disabled={busy}
            className={`inline-flex items-center gap-2 px-5 py-2.5 text-sm font-semibold text-white rounded-xl
                        transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2
                        disabled:opacity-60 ${confirmStyle}`}
          >
            {busy && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
            {busy ? busyLabel : confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
};
