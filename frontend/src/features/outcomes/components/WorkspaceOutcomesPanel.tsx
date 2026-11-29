import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, ChevronRight, ClipboardList, Loader2, Pencil, Search, Settings, Trash2 } from 'lucide-react';
import { usePatientProfileContext } from '@/features/patients/context/PatientProfileContext';
import { useClinicalWorkspace } from '@/features/clinical-documentation/context/ClinicalWorkspaceContext';
import { usePermissions } from '@/hooks/usePermissions';
import { getEnabledDefinitions } from '../outcomes.api';
import { groupByType, matchesSearch } from '../outcomes.utils';
import { CreateOwnPrompt } from './CreateOwnPrompt';
import { useDeleteMeasure } from './useDeleteMeasure';

/** Lists the measures this clinic has switched on. Choosing one opens the full-page questionnaire. */
export const WorkspaceOutcomesPanel: React.FC = () => {
  const { patient } = usePatientProfileContext();
  const { selectedCaseId } = useClinicalWorkspace();
  const { canEdit, isOwner, isBranchManager } = usePermissions();
  const navigate = useNavigate();
  const location = useLocation();
  const state = location.state as { appointmentId?: number } | null;
  // The builder returns to this case with the Outcomes tab open.
  const returnState = { ...state, leftTab: 'outcomes' };
  const deletion = useDeleteMeasure();
  const mayEdit = canEdit('outcome_measures');
  const definitions = useQuery({ queryKey: ['outcomes', 'definitions'], queryFn: getEnabledDefinitions });
  const [search, setSearch] = useState('');
  const [closed, setClosed] = useState<string[]>([]);

  if (!patient) return null;

  const searching = search.trim().length > 0;
  const enabled = definitions.data ?? [];
  const found = searching ? enabled.filter((d) => matchesSearch(d, search)) : enabled;
  const flip = (group: string) => setClosed((c) => (c.includes(group) ? c.filter((g) => g !== group) : [...c, group]));

  const start = (definitionId: number) =>
    navigate(`/patients/${patient.id}/cases/${selectedCaseId}/outcome-measures/${definitionId}`, {
      state: { appointmentId: state?.appointmentId },
    });

  return (
    <div className="p-4">
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-sm font-bold text-slate-800 mb-1">Outcome measures</h2>
        {(isOwner || isBranchManager) && (
          <button
            type="button"
            onClick={() => navigate('/manage', { state: { activeCategory: 'clinical', activeItem: 'clinical6' } })}
            className="flex shrink-0 items-center gap-1 rounded-lg px-1.5 py-0.5 text-xs font-medium text-sky-700 hover:bg-sky-50"
          >
            <Settings className="h-3.5 w-3.5" /> Manage library
          </button>
        )}
      </div>
      <p className="text-xs text-slate-500 mb-3">Choose a questionnaire to complete. Saved results appear in this case's History.</p>
      {definitions.isLoading ? (
        <Loader2 className="w-5 h-5 animate-spin text-sky-600" />
      ) : (definitions.data ?? []).length === 0 ? (
        <p className="text-sm text-slate-500">
          No outcome measures are switched on for this clinic. An Owner or Branch Manager can turn them on under Manage → Clinical → Outcome Measures.
        </p>
      ) : (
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
                  <ul className="space-y-1.5">
                    {section.measures.map((d) => (
                      <li key={`${section.group}-${d.id}`} className="flex items-stretch gap-1">
                        <button
                          type="button"
                          disabled={!mayEdit || !selectedCaseId}
                          onClick={() => start(d.id)}
                          title={mayEdit ? undefined : 'You can view outcome measures but not record them'}
                          className="w-full flex items-center gap-2.5 text-left px-3 py-2 rounded-lg border border-slate-200 hover:border-sky-400 hover:bg-sky-50 transition-colors disabled:opacity-60 disabled:hover:bg-white disabled:hover:border-slate-200"
                        >
                          <ClipboardList className="w-4 h-4 text-sky-600 shrink-0" />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium text-slate-800">{d.name}</span>
                            {(section.group === 'most_used' || d.subgroup_label) && (
                              <span className="block text-[11px] text-slate-500">
                                {section.group === 'most_used'
                                  ? [d.group_label, d.subgroup_label].filter(Boolean).join(' · ')
                                  : d.subgroup_label}
                              </span>
                            )}
                          </span>
                          {d.abbreviation && <span className="ml-auto pl-2 text-xs text-slate-400 shrink-0">{d.abbreviation}</span>}
                        </button>
                        {d.can_manage && (
                          <span className="flex shrink-0 flex-col justify-center">
                            <button type="button" title="Edit" aria-label={`Edit ${d.name}`} onClick={() => navigate(`/outcome-measures/builder/${d.code}`, { state: { returnTo: location.pathname, returnState } })} className="rounded-md p-1 text-slate-400 hover:bg-sky-50 hover:text-sky-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"><Pencil className="h-3.5 w-3.5" /></button>
                            <button type="button" title="Delete" aria-label={`Delete ${d.name}`} disabled={deletion.busy} onClick={() => deletion.remove(d.code, d.name)} className="rounded-md p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 disabled:opacity-40"><Trash2 className="h-3.5 w-3.5" /></button>
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>
      )}
      {mayEdit && !definitions.isLoading && <div className="mt-4"><CreateOwnPrompt returnState={returnState} /></div>}
    </div>
  );
};
