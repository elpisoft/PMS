import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { getLibraryMeasure } from '../outcomes.api';
import { bandRules, formatScore, scoringFacts } from '../outcomes.utils';
import type { LibraryMeasure, OutcomeItem } from '../outcomes.types';
import { OutcomeModal } from './OutcomeModal';

const choice = 'rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs text-slate-600';

/** The answers a question offers, read-only. */
const Answers: React.FC<{ item: OutcomeItem }> = ({ item }) => {
  if (item.type === 'single_choice' || item.type === 'multi_choice' || item.type === 'yes_no') {
    const options = item.type === 'yes_no' ? [{ label: 'Yes' }, { label: 'No' }] : item.options ?? [];
    const groups = [...new Set(options.map((o) => ('group' in o ? o.group : undefined) ?? ''))];
    return (
      <>
        {item.type === 'multi_choice' && <p className="mt-1 text-xs text-slate-500">Choose all that apply</p>}
        {groups.map((group) => (
          <div key={group}>
            {group && <p className="mt-2 text-xs font-medium text-slate-600">{group}</p>}
            <ul className="mt-1 flex flex-wrap gap-1">
              {options.filter((o) => (('group' in o ? o.group : undefined) ?? '') === group).map((o, i) => <li key={i} className={choice}>{o.label}</li>)}
            </ul>
          </div>
        ))}
        {item.not_applicable && <p className="mt-1 text-xs text-slate-500">or "{item.not_applicable}"</p>}
      </>
    );
  }
  if (item.type === 'text') return <p className="mt-1 text-xs text-slate-500">Free text answer (not scored)</p>;
  const range: [number, number] = [item.min ?? 0, item.max ?? 10];
  const anchors = [
    item.anchors?.min && `${range[0]} = ${item.anchors.min}`,
    item.anchors?.mid && `0 = ${item.anchors.mid}`,
    item.anchors?.max && `${formatScore(range[1], range)} = ${item.anchors.max}`,
  ].filter(Boolean);
  return (
    <p className="mt-1 text-xs text-slate-500">
      {range[0]} to {formatScore(range[1], range)}{item.unit ? ` ${item.unit}` : ''}{anchors.length ? ` · ${anchors.join(' · ')}` : ''}
      {item.not_applicable ? ` · or "${item.not_applicable}"` : ''}
    </p>
  );
};

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <section>
    <h3 className="text-xs font-semibold uppercase tracking-wide text-sky-700">{title}</h3>
    <div className="mt-1.5 text-sm text-slate-700">{children}</div>
  </section>
);

const Content: React.FC<{ measure: LibraryMeasure }> = ({ measure }) => {
  const { definition, purpose, is_custom: isCustom } = measure;
  const bands = bandRules(definition);

  return (
    <div className="space-y-5">
      <Section title="Description">
        <p>{definition.description || 'No description was written for this measure.'}</p>
        {isCustom && <p className="mt-1 text-xs text-slate-500">A custom measure made by your clinic.</p>}
      </Section>

      {purpose && (
        <Section title="Purpose">
          <p>{purpose.text}</p>
          <p className="mt-1 text-xs text-slate-500">
            Source:{' '}
            {purpose.url
              ? <a href={purpose.url} target="_blank" rel="noreferrer" className="text-sky-700 underline hover:text-sky-800">{purpose.source}</a>
              : purpose.source}
          </p>
        </Section>
      )}

      <Section title="How it works">
        {definition.instructions && (
          <p className="mb-2 rounded-lg bg-slate-50 px-3 py-2 text-slate-600"><span className="font-semibold">Instructions: </span>{definition.instructions}</p>
        )}
        <ul className="list-disc space-y-1 pl-5">
          {scoringFacts(definition).map((fact) => <li key={fact}>{fact}</li>)}
        </ul>
        {bands.length > 0 && (
          <>
            <p className="mt-3 font-semibold text-slate-800">{definition.interpretation?.label}</p>
            <ul className="mt-1 space-y-1">
              {bands.map((band) => (
                <li key={band.label}><span className="font-medium">{band.label}:</span> {band.rule}</li>
              ))}
            </ul>
          </>
        )}
      </Section>

      <details className="rounded-lg border border-slate-200">
        <summary className="cursor-pointer rounded-lg px-3 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400">
          {definition.items.length === 1 ? 'Show the question' : `Show the ${definition.items.length} questions`}
        </summary>
        <ol className="space-y-3 border-t border-slate-200 px-3 py-3">
          {definition.items.map((item, i) => (
            <li key={item.id} className="text-sm">
              {item.title && <p className="text-xs font-semibold text-sky-700">{item.title}</p>}
              {item.lead && item.lead !== definition.items[i - 1]?.lead && <p className="mb-1 text-xs text-slate-600">{item.lead}</p>}
              <p className="text-slate-900">
                {definition.items.length > 1 ? `${i + 1}. ` : ''}{item.prompt}
                {item.required === false && <span className="ml-1 text-xs text-slate-400">(optional)</span>}
              </p>
              <Answers item={item} />
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
};

/** What a library measure is, what it is for and how it works, so it can be read before switching it on. */
export const MeasureReadMeModal: React.FC<{ code: string; name: string; onClose: () => void }> = ({ code, name, onClose }) => {
  const { data, isLoading, isError } = useQuery({ queryKey: ['outcomes', 'library', code], queryFn: () => getLibraryMeasure(code) });

  return (
    <OutcomeModal title={name} subtitle={data ? `Read me · Version ${data.version}` : 'Read me'} wide onClose={onClose}>
      {isLoading && <div className="flex justify-center py-8"><Loader2 className="h-6 w-6 animate-spin text-sky-600" /></div>}
      {isError && <p className="text-sm text-rose-600">This measure could not be loaded.</p>}
      {data && <Content measure={data} />}
    </OutcomeModal>
  );
};
