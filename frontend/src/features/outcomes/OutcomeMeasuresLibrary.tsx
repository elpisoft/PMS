import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation, useNavigate } from 'react-router-dom';
import { Loader2, Search } from 'lucide-react';
import toast from 'react-hot-toast';
import { usePermissions } from '@/hooks/usePermissions';
import { apiErrorLines, getLibrary, setLibraryEnabled } from './outcomes.api';
import { groupByType, matchesSearch } from './outcomes.utils';
import type { LibraryEntry } from './outcomes.types';
import { CreateOwnPrompt } from './components/CreateOwnPrompt';
import { MeasureCard } from './components/MeasureCard';
import { MeasureReadMeModal } from './components/MeasureReadMeModal';
import { useDeleteMeasure } from './components/useDeleteMeasure';

const chip = (active: boolean) =>
  `whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
    active ? 'border-sky-600 bg-sky-600 text-white' : 'border-slate-200 bg-white text-slate-600 hover:border-sky-300 hover:text-sky-700'
  }`;

/** Sub-sections in list order (only Spine has them: Lumbar, then Cervical). */
const bySubsection = (measures: LibraryEntry[]) => {
  const parts: { label: string; measures: LibraryEntry[] }[] = [];
  for (const m of measures) {
    const part = parts.find((p) => p.label === m.subgroup_label);
    if (part) part.measures.push(m);
    else parts.push({ label: m.subgroup_label, measures: [m] });
  }
  return parts;
};

/**
 * Manage → Clinical → Outcome Measures: the whole approved library as cards by section, each built measure with a
 * Read me window and an on / off switch.
 */
export const OutcomeMeasuresLibrary: React.FC = () => {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const mayBuild = usePermissions().canEdit('outcome_measures');
  const deletion = useDeleteMeasure();
  // Where the builder returns to: this page, opened again on this item.
  const returnState = { activeCategory: 'clinical', activeItem: 'clinical6' };
  const { data, isLoading, isError } = useQuery({ queryKey: ['outcomes', 'library'], queryFn: getLibrary });
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [reading, setReading] = useState<LibraryEntry | null>(null);

  const toggle = useMutation({
    mutationFn: ({ code, enabled }: { code: string; enabled: boolean }) => setLibraryEnabled(code, enabled),
    onSuccess: (rows) => {
      queryClient.setQueryData(['outcomes', 'library'], rows);
      void queryClient.invalidateQueries({ queryKey: ['outcomes', 'definitions'] });
    },
    onError: (err) => toast.error(apiErrorLines(err).join(' ')),
  });

  const all = data ?? [];
  const found = search.trim() ? all.filter((m) => matchesSearch(m, search)) : all;
  const sections = filter === 'all'
    ? groupByType(found, { mostUsed: !search.trim() })
    : groupByType(found).filter((s) => s.group === filter);
  const approved = all.filter((m) => !m.is_custom);
  const available = approved.filter((m) => m.availability === 'available').length;
  const custom = all.length - approved.length;
  const switchedOn = all.filter((m) => m.enabled).length;

  return (
    <div className="mx-auto w-full max-w-[88rem] px-4 py-6 sm:px-6 lg:px-10">
      <h1 className="text-lg font-bold text-slate-900">Outcome Measures</h1>
      <p className="mt-1 max-w-3xl text-sm text-slate-500">
        Choose which measures your practitioners can use. Turning a measure off hides it from new assessments only;
        every result already recorded stays in the patient's history.
      </p>
      {isLoading && <Loader2 className="mt-5 h-6 w-6 animate-spin text-sky-600" />}
      {isError && <p className="mt-5 text-sm text-rose-600">The library could not be loaded. Only an Owner or Branch Manager can open this page.</p>}
      {data && (
        <>
          <p className="mt-3 text-xs font-medium text-slate-600">{available} of {approved.length} approved measures available{custom ? ` · ${custom} custom` : ''} · {switchedOn} switched on</p>
          <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative w-full max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search measures"
                aria-label="Search measures"
                className="h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-sky-500"
              />
            </div>
            {mayBuild && <CreateOwnPrompt inline returnState={returnState} />}
          </div>
          <div className="mt-4 flex gap-1.5 overflow-x-auto pb-1 sm:flex-wrap" role="group" aria-label="Filter by section">
            <button type="button" aria-pressed={filter === 'all'} onClick={() => setFilter('all')} className={chip(filter === 'all')}>All</button>
            {groupByType(all).map((s) => (
              <button key={s.group} type="button" aria-pressed={filter === s.group} onClick={() => setFilter(s.group)} className={chip(filter === s.group)}>{s.label}</button>
            ))}
          </div>
          {sections.length === 0 && <p className="mt-5 text-sm text-slate-500">No measure matches your search.</p>}
          <div className="mt-8 space-y-12">
            {sections.map((section) => (
              <section key={section.group} aria-labelledby={`library-type-${section.group}`}>
                {/* A ruled heading, so each category is easy to find while scrolling. */}
                <div className="mb-5 flex items-center gap-3">
                  <span aria-hidden="true" className="bg-primary-gradient h-5 w-1.5 shrink-0 rounded-full" />
                  <h2 id={`library-type-${section.group}`} className="text-sm font-bold uppercase tracking-wide text-slate-800">
                    {section.label}
                  </h2>
                  <span className="shrink-0 rounded-full bg-sky-100 px-2.5 py-0.5 text-[11px] font-semibold text-sky-800">
                    {section.measures.length}<span className="sr-only"> {section.measures.length === 1 ? 'measure' : 'measures'}</span>
                  </span>
                  <span aria-hidden="true" className="h-px flex-1 bg-slate-300" />
                </div>
                {(section.group === 'most_used' ? [{ label: '', measures: section.measures }] : bySubsection(section.measures)).map((part) => (
                  <div key={part.label} className="mb-8 last:mb-0">
                    {part.label && (
                      <div className="mb-3 flex items-center gap-3">
                        <h3 className="text-sm font-semibold text-slate-700">{part.label}</h3>
                        <span aria-hidden="true" className="flex-1 border-t border-dashed border-slate-300" />
                      </div>
                    )}
                    <ul className="grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-6">
                      {part.measures.map((m) => (
                        <MeasureCard
                          key={m.code}
                          measure={m}
                          showSection={section.group === 'most_used'}
                          busy={toggle.isPending}
                          onToggle={() => toggle.mutate({ code: m.code, enabled: !m.enabled })}
                          onReadMe={() => setReading(m)}
                          onEdit={m.is_custom && mayBuild ? () => navigate(`/outcome-measures/builder/${m.code}`, { state: { returnTo: location.pathname, returnState } }) : undefined}
                          onDelete={m.is_custom && mayBuild && !deletion.busy ? () => deletion.remove(m.code, m.name) : undefined}
                        />
                      ))}
                    </ul>
                  </div>
                ))}
              </section>
            ))}
          </div>
        </>
      )}
      {reading && <MeasureReadMeModal code={reading.code} name={reading.name} onClose={() => setReading(null)} />}
    </div>
  );
};

export default OutcomeMeasuresLibrary;
