import React, { useEffect, useRef, useState } from 'react';
import { X, Save, Loader2 } from 'lucide-react';
import { DISCIPLINE_MAX_LENGTH, disciplineNameProblem } from '@/features/setup/disciplines.helpers';

interface DisciplineNameModalProps {
  /** The current name when renaming; null when adding a new discipline. */
  initialName: string | null;
  onClose: () => void;
  /** Saves the name. Throws an Error whose message is shown under the field when the server refuses it. */
  onSave: (name: string) => Promise<void>;
}

/**
 * Add a discipline, or rename one of the clinic's own. The code the discipline is saved under never changes.
 * Mount it only while it is open (give it a `key` per target): it starts from `initialName` every time.
 */
export const DisciplineNameModal: React.FC<DisciplineNameModalProps> = ({ initialName, onClose, onSave }) => {
  const isRename = initialName !== null;
  const [name, setName] = useState(initialName ?? '');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.body.style.overflow = 'hidden';
    const focusTimer = setTimeout(() => inputRef.current?.focus(), 0);
    return () => {
      clearTimeout(focusTimer);
      document.body.style.overflow = '';
    };
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    const problem = disciplineNameProblem(name);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError('');
    try {
      await onSave(name);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the discipline. Please try again.');
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 backdrop-blur-sm flex items-center justify-center bg-black/40 p-4"
      onKeyDown={e => { if (e.key === 'Escape' && !saving) onClose(); }}
    >
      <div role="dialog" aria-modal="true" aria-labelledby="discipline-modal-title" className="bg-white rounded-xl shadow-xl w-full max-w-md">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <h2 id="discipline-modal-title" className="text-lg font-bold text-gray-900">
            {isRename ? 'Rename discipline' : 'Add discipline'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            aria-label="Close"
            className="p-1.5 hover:bg-gray-100 rounded-lg transition-colors disabled:opacity-50"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <form onSubmit={submit} className="p-5 space-y-3">
          <div>
            <label htmlFor="discipline-name" className="block text-xs font-semibold text-gray-600 mb-1">
              Discipline name <span className="text-rose-500">*</span>
            </label>
            <input
              id="discipline-name"
              ref={inputRef}
              type="text"
              value={name}
              onChange={e => { setName(e.target.value); if (error) setError(''); }}
              maxLength={DISCIPLINE_MAX_LENGTH}
              disabled={saving}
              placeholder="e.g. Medical Doctor (MD)"
              aria-invalid={!!error}
              aria-describedby={error ? 'discipline-name-error' : 'discipline-name-help'}
              className={`w-full px-3 py-2.5 border rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-teal-500 ${
                error ? 'border-rose-400 bg-rose-50' : 'border-gray-200'
              }`}
            />
            {error ? (
              <p id="discipline-name-error" role="alert" className="mt-1 text-xs text-rose-500">{error}</p>
            ) : (
              <p id="discipline-name-help" className="mt-1 text-[11px] text-gray-400">
                {isRename
                  ? 'Practitioners and services that already use it keep it and show the new name.'
                  : "Added to your clinic's list only, for every branch. Add a specialty (such as Orthopaedics) on the practitioner instead of creating a discipline for it."}
              </p>
            )}
          </div>

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="px-4 py-2 text-sm text-gray-600 bg-gray-100 rounded-xl hover:bg-gray-200 transition-colors disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || !name.trim()}
              className="flex items-center gap-2 px-5 py-2 bg-teal-600 text-white text-sm font-medium rounded-xl hover:bg-teal-700 transition-colors disabled:opacity-50"
            >
              {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              {isRename ? 'Save name' : 'Add discipline'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
