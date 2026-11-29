import React from 'react';
import { BookOpen, Pencil, Trash2 } from 'lucide-react';
import type { Availability, LibraryEntry } from '../outcomes.types';
import { ClinicalDoodles } from './ClinicalDoodles';

const UNBUILT_LABEL: Record<Exclude<Availability, 'available'>, string> = {
  not_available: 'Not yet available',
  awaiting_permission: 'Awaiting permission',
};

/** The short name for the colour block; a custom measure may have none, so its initials stand in. */
const shortName = (m: LibraryEntry): string =>
  m.abbreviation || m.name.split(/\s+/).slice(0, 4).map((word) => word.charAt(0).toUpperCase()).join('');

const focus = 'focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-1';
const iconButton = `rounded-full p-1.5 text-slate-500 ${focus}`;

interface Props {
  measure: LibraryEntry;
  /** In "Most Used" the card says which section the measure belongs to. */
  showSection: boolean;
  busy: boolean;
  onToggle: () => void;
  onReadMe: () => void;
  /** Given for custom measures the user may change. */
  onEdit?: () => void;
  onDelete?: () => void;
}

/**
 * One library measure: a block in the Malasakit gradient with its short name over clinical doodles, then its name, state and actions. A measure that is not
 * built is drawn greyed out, with nothing to press. The description is in the Read me window, not on the card.
 */
export const MeasureCard: React.FC<Props> = ({ measure: m, showSection, busy, onToggle, onReadMe, onEdit, onDelete }) => {
  const available = m.availability === 'available';
  const section = showSection ? [m.group_label, m.subgroup_label].filter(Boolean).join(' · ') : '';
  const count = m.question_count ? `${m.question_count} ${m.question_count === 1 ? 'question' : 'questions'}` : '';

  return (
    <li
      className={`group flex flex-col overflow-hidden rounded-md border transition-shadow ${
        available
          ? 'border-sky-100 bg-sky-50 hover:shadow-md focus-within:border-sky-500 focus-within:ring-2 focus-within:ring-sky-300'
          : 'border-slate-200 bg-slate-100'
      }`}
    >
      <div
        className={`relative flex h-24 items-center justify-center px-3 transition-[filter] ${
          available ? 'bg-primary-gradient text-white group-hover:brightness-95 group-active:brightness-90' : 'bg-slate-200 text-slate-500'
        }`}
      >
        <span className={available ? 'text-white/40' : 'text-slate-400/50'}>
          <ClinicalDoodles seed={m.code} />
        </span>
        <span aria-hidden={!m.abbreviation} className="relative line-clamp-2 break-words text-center text-2xl font-bold tracking-tight">{shortName(m)}</span>
      </div>
      <div className="flex flex-1 flex-col p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className={`text-sm font-semibold leading-snug ${available ? 'text-slate-900' : 'text-slate-500'}`}>{m.name}</p>
            {(section || count) && (
              <p className="mt-0.5 text-xs text-slate-500">
                {section}{section && count ? ' · ' : ''}<span className="whitespace-nowrap">{count}</span>
              </p>
            )}
          </div>
          {available && (
            <span
              aria-hidden="true"
              className={`shrink-0 rounded-full border px-3 py-0.5 text-[11px] font-medium ${
                m.enabled ? 'border-emerald-600 bg-white text-emerald-700' : 'border-slate-300 bg-white text-slate-500'
              }`}
            >
              {m.enabled ? 'On' : 'Off'}
            </span>
          )}
        </div>
        <div className="mt-auto flex items-center justify-between gap-2 pt-4">
          {m.availability === 'available' ? (
            <>
              <span className="flex items-center gap-0.5">
                <button type="button" onClick={onReadMe} className={`inline-flex items-center gap-1.5 rounded-full bg-care-blue px-4 py-1.5 text-xs font-semibold text-white hover:brightness-90 active:brightness-75 ${focus}`}>
                  <BookOpen className="h-3.5 w-3.5" aria-hidden="true" /> Read me<span className="sr-only">: {m.name}</span>
                </button>
                {onEdit && (
                  <button type="button" onClick={onEdit} title="Edit" aria-label={`Edit ${m.name}`} className={`${iconButton} hover:bg-white hover:text-sky-700`}><Pencil className="h-3.5 w-3.5" /></button>
                )}
                {onDelete && (
                  <button type="button" onClick={onDelete} title="Delete" aria-label={`Delete ${m.name}`} className={`${iconButton} hover:bg-white hover:text-rose-600`}><Trash2 className="h-3.5 w-3.5" /></button>
                )}
              </span>
              <button
                type="button"
                role="switch"
                aria-checked={m.enabled}
                aria-label={`Use ${m.name}`}
                title={m.enabled ? 'Switch off' : 'Switch on'}
                disabled={busy}
                onClick={onToggle}
                className={`flex h-6 w-11 shrink-0 items-center rounded-full px-0.5 transition-colors disabled:opacity-60 ${focus} ${m.enabled ? 'bg-emerald-500' : 'bg-slate-300'}`}
              >
                <span className={`h-5 w-5 transform rounded-full bg-white shadow-sm transition-transform ${m.enabled ? 'translate-x-5' : 'translate-x-0'}`} />
              </button>
            </>
          ) : (
            <span title={m.availability_note || undefined} className="inline-block rounded-full bg-slate-200 px-4 py-1.5 text-xs font-semibold text-slate-500">
              {UNBUILT_LABEL[m.availability]}
              {m.availability_note && <span className="sr-only">. {m.availability_note}</span>}
            </span>
          )}
        </div>
      </div>
    </li>
  );
};
