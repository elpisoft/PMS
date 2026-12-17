import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, ChevronRight, ClipboardList, Info, Loader2, Pencil, Search, Trash2 } from 'lucide-react';
import { usePatientProfileContext } from '@/features/patients/context/PatientProfileContext';
import { useClinicalWorkspace } from '@/features/clinical-documentation/context/ClinicalWorkspaceContext';
import { usePermissions } from '@/hooks/usePermissions';
import { getLibrary } from '../outcomes.api';
import type { LibraryEntry } from '../outcomes.types';
import { groupByType, matchesSearch } from '../outcomes.utils';
import { CreateOwnPrompt } from './CreateOwnPrompt';
import { MeasureReadMeModal } from './MeasureReadMeModal';
import { useDeleteMeasure } from './useDeleteMeasure';

const UNBUILT_LABEL = { not_available: 'Not yet available', awaiting_permission: 'Awaiting permission' } as const;

const iconButton =
  'rounded-md p-1 text-slate-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 disabled:opacity-40';

/**
 * Every outcome measure, by section (Most Used first): the built ones open the full-page questionnaire, the ones not
 * built yet are listed greyed out. Each built measure has a Read me window.
 */
export const WorkspaceOutcomesPanel: React.FC = () => {
  const { patient } = usePatientProfileContext();
  const { selectedCaseId } = useClinicalWorkspace();
  const { canEdit } = usePermissions();
  const navigate = useNavigate();
  const location = useLocation();
  const state = location.state as { appointmentId?: number } | null;
  // The builder returns to this case with the Outcomes tab open.
  const returnState = { ...state, leftTab: 'outcomes' };
  const deletion = useDeleteMeasure();
  const mayEdit = canEdit('outcome_measures');
  const library = useQuery({ queryKey: ['outcomes', 'library'], queryFn: getLibrary });
  const [search, setSearch] = useState('');
  const [closed, setClosed] = useState<string[]>([]);
  const [reading, setReading] = useState<LibraryEntry | null>(null);

  if (!patient) return null;

  const searching = search.trim().length > 0;
  const all = library.data ?? [];
  const found = searching ? all.filter((m) => matchesSearch(m, search)) : all;
  const flip = (group: string) => setClosed((c) => (c.includes(group) ? c.filter((g) => g !== group) : [...c, group]));

  const start = (definitionId: number) =>
    navigate(`/patients/${patient.id}/cases/${selectedCaseId}/outcome-measures/${definitionId}`, {
      state: { appointmentId: state?.appointmentId },
    });

  const sectionLine = (m: LibraryEntry, inMostUsed: boolean) =>
    inMostUsed ? [m.group_label, m.subgroup_label].filter(Boolean).join(' · ') : m.subgroup_label;

  /** One measure as a tile: icon, name, then the short name and section. Actions sit in the top-right corner. */
  const tile = (m: LibraryEntry, inMostUsed: boolean) => {
    const meta = [m.abbreviation, sectionLine(m, inMostUsed)].filter(Boolean).join(' · ');
    if (m.availability !== 'available' || m.id === null) {
      return (
        <div className="flex h-full flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 px-1.5 py-2 @min-[28rem]:p-2" title={m.availability_note || undefined}>
          <ClipboardList className="h-4 w-4 shrink-0 text-slate-300" aria-hidden="true" />
          <span className="w-full hyphens-auto break-words text-[11px] font-medium @min-[28rem]:text-xs leading-snug text-slate-500">{m.name}</span>
          {meta && <span className="text-[11px] leading-snug text-slate-400">{meta}</span>}
          {m.availability !== 'available' && (
            <span className="mt-auto pt-1 text-[11px] font-medium text-slate-500">{UNBUILT_LABEL[m.availability]}</span>
          )}
        </div>
      );
    }
    const id = m.id;
    return (
      <>
        <button
          type="button"
          disabled={!mayEdit || !selectedCaseId}
          onClick={() => start(id)}
          title={mayEdit ? undefined : 'You can view outcome measures but not record them'}
          className="flex h-full w-full flex-col items-start gap-1 rounded-lg border border-slate-200 px-1.5 py-2 text-left @min-[28rem]:p-2 transition-colors hover:border-sky-400 hover:bg-sky-50 disabled:opacity-60 disabled:hover:border-slate-200 disabled:hover:bg-white"
        >
          <ClipboardList className="h-4 w-4 shrink-0 text-sky-600" />
          <span className="w-full hyphens-auto break-words text-[11px] font-medium @min-[28rem]:text-xs leading-snug text-slate-800">{m.name}</span>
          {meta && <span className="text-[11px] leading-snug text-slate-500">{meta}</span>}
        </button>
        <span className="absolute right-1 top-1 flex gap-0.5">
          <button type="button" title="Read me" aria-label={`Read me: ${m.name}`} onClick={() => setReading(m)} className={`${iconButton} hover:bg-sky-50 hover:text-sky-700`}>
            <Info className="h-3.5 w-3.5" />
          </button>
          {m.can_manage && (
            <>
              <button type="button" title="Edit" aria-label={`Edit ${m.name}`} onClick={() => navigate(`/outcome-measures/builder/${m.code}`, { state: { returnTo: location.pathname, returnState } })} className={`${iconButton} hover:bg-sky-50 hover:text-sky-700`}>
                <Pencil className="h-3.5 w-3.5" />
              </button>
              <button type="button" title="Delete" aria-label={`Delete ${m.name}`} disabled={deletion.busy} onClick={() => deletion.remove(m.code, m.name)} className={`${iconButton} hover:bg-rose-50 hover:text-rose-600`}>
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </span>
      </>
    );
  };

  return (
    <div className="@container p-4">
      <h2 className="mb-1 text-sm font-bold text-slate-800">Outcome measures</h2>
      <p className="mb-3 text-xs text-slate-500">Choose a questionnaire to complete. Saved results appear in this case's History.</p>
      {library.isLoading && <Loader2 className="h-5 w-5 animate-spin text-sky-600" />}
      {library.isError && <p className="text-sm text-rose-600">The outcome measures could not be loaded.</p>}
      {library.data && all.length === 0 && <p className="text-sm text-slate-500">No outcome measures are available yet.</p>}
      {all.length > 0 && (
        <div className="space-y-4">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search measures"
              aria-label="Search outcome measures"
              className="h-9 w-full rounded-lg border border-slate-200 bg-white pl-8 pr-2 text-sm focus:outline-none focus:ring-2 focus:ring-sky-500"
            />
          </div>
          {found.length === 0 && <p className="text-sm text-slate-500">No measure matches your search.</p>}
          {groupByType(found, { mostUsed: !searching }).map((section) => {
            // While searching every section is open, so a match is never hidden.
            const open = searching || !closed.includes(section.group);
            return (
              <section key={section.group} aria-labelledby={`outcome-type-${section.group}`}>
                <h3 id={`outcome-type-${section.group}`} className="mb-1.5">
                  <button
                    type="button"
                    aria-expanded={open}
                    disabled={searching}
                    onClick={() => flip(section.group)}
                    className="flex w-full items-center gap-1 rounded text-left text-[11px] font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 disabled:hover:text-slate-500"
                  >
                    {open ? <ChevronDown className="h-3.5 w-3.5 shrink-0" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0" />}
                    <span>{section.label}</span>
                    <span className="ml-auto font-normal normal-case tracking-normal text-slate-400">{section.measures.length}</span>
                  </button>
                </h3>
                {open && (
                  <ul className="grid grid-cols-1 gap-1.5 @min-[12rem]:grid-cols-2 @min-[18rem]:grid-cols-3">
                    {section.measures.map((m) => (
                      <li key={`${section.group}-${m.code}`} className="relative">
                        {tile(m, section.group === 'most_used')}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>
      )}
      {mayEdit && library.data && <div className="mt-4"><CreateOwnPrompt returnState={returnState} /></div>}
      {reading && <MeasureReadMeModal code={reading.code} name={reading.name} onClose={() => setReading(null)} />}
    </div>
  );
};
