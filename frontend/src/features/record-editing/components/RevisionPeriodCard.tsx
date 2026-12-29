import React, { useId, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Clock, Loader2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { getEditingSettings, updateEditingSettings } from '../record-editing.api';
import { formatHours, formatWhen, readRefusal } from '../record-editing.helpers';

export const EDITING_SETTINGS_KEY = ['record-editing-settings'] as const;

/**
 * The clinic's revision period: how long the author of a final note or letter may keep editing it before an approved
 * request is needed (client concern 12). Shared by every branch of the clinic. Owner, and anyone with "Editing
 * approvals" at Edit, may change it; with View they can only read it.
 */
export const RevisionPeriodCard: React.FC = () => {
  const queryClient = useQueryClient();
  const inputId = useId();
  const { data: settings, isLoading, error } = useQuery({
    queryKey: EDITING_SETTINGS_KEY,
    queryFn: getEditingSettings,
    retry: false,
  });

  // What the person has typed; null shows the saved value (so nothing needs copying into state when it loads).
  const [draft, setDraft] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: (hours: number) => updateEditingSettings(hours),
    onSuccess: (fresh) => {
      queryClient.setQueryData(EDITING_SETTINGS_KEY, fresh);
      setDraft(null);
      toast.success('Revision period saved. It also applies to notes and letters finalised earlier.');
    },
    onError: (err) => setProblem(readRefusal(err).message),
  });

  if (isLoading) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white p-4 flex items-center gap-2 text-sm text-gray-500">
        <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> Loading the revision period...
      </div>
    );
  }
  if (error || !settings) return null;   // no right to read it: the list below still works

  const max = settings.max_revision_period_hours;
  const shown = draft ?? String(settings.revision_period_hours);
  const parsed = Number(shown);
  const valid = shown.trim() !== '' && Number.isInteger(parsed) && parsed >= 0 && parsed <= max;
  const changed = valid && parsed !== settings.revision_period_hours;
  // A number that cannot be saved is explained as it is typed; Save stays greyed, so the message must not wait for a click.
  const typedProblem = draft !== null && !valid ? `Enter a whole number of hours from 0 to ${max}.` : null;
  const shownProblem = problem ?? typedProblem;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid) {
      setProblem(`Enter a whole number of hours from 0 to ${max}.`);
      return;
    }
    setProblem(null);
    save.mutate(parsed);
  };

  return (
    <section aria-labelledby={`${inputId}-title`} className="rounded-xl border border-gray-200 bg-white p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <div className="w-10 h-10 rounded-xl bg-sky-50 flex items-center justify-center shrink-0">
          <Clock className="w-5 h-5 text-sky-600" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <h3 id={`${inputId}-title`} className="text-sm font-bold text-gray-900">Revision period</h3>
          <p className="text-xs text-gray-600 mt-0.5 leading-relaxed">
            The author of a final note or letter can keep editing it for {formatHours(settings.revision_period_hours)} after
            it was finalised. After that they must ask for editing access, and an approval unlocks only that record, only
            for its author, for {settings.approval_window_hours} hours. Drafts have no time limit.
          </p>

          {settings.can_edit ? (
            <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor={inputId} className="block text-xs font-semibold text-gray-700 mb-1">Hours after finalising</label>
                <input
                  id={inputId}
                  type="number"
                  inputMode="numeric"
                  min={0}
                  max={max}
                  step={1}
                  value={shown}
                  disabled={save.isPending}
                  onChange={(e) => { setDraft(e.target.value); setProblem(null); }}
                  aria-invalid={!!shownProblem}
                  aria-describedby={`${inputId}-help`}
                  className="w-32 rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 focus:outline-none
                             focus:ring-2 focus:ring-sky-500 focus:border-sky-500 disabled:bg-gray-50"
                />
              </div>
              <button
                type="submit"
                disabled={!changed || save.isPending}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-semibold text-white bg-sky-600
                           hover:bg-sky-700 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {save.isPending && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
                Save
              </button>
              <p id={`${inputId}-help`} className="basis-full text-xs text-gray-500">
                Default {settings.default_revision_period_hours} hours. 0 locks a record as soon as it is finalised. The most is {max} hours (30 days).
              </p>
            </form>
          ) : (
            <p className="mt-3 text-xs text-gray-500">You can read this setting but not change it.</p>
          )}

          {shownProblem && <p role="alert" className="mt-2 text-xs text-red-600">{shownProblem}</p>}
          {settings.modified_by_name && settings.modified_at && (
            <p className="mt-2 text-xs text-gray-400">
              Last changed by {settings.modified_by_name} on {formatWhen(settings.modified_at)}.
            </p>
          )}
        </div>
      </div>
    </section>
  );
};
