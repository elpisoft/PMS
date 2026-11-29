import { NOT_APPLICABLE, type Answers, type BandCondition, type OutcomeAssessment, type OutcomeDefinition, type OutcomeItem, type ScoreDirection } from './outcomes.types';

export const directionText = (d?: ScoreDirection | null): string =>
  d === 'higher_worse' ? 'A higher score means more symptoms or disability.'
    : d === 'higher_better' ? 'A higher score means better function or health.'
      : '';

type Range = [number, number] | null | undefined;

/** On a scale that goes below zero (a rating of change) a gain is written "+3", so it cannot be read as a loss. */
export const formatScore = (score: number, range: Range): string => (range && range[0] < 0 && score > 0 ? `+${score}` : String(score));

/** The graph's marked values: the two ends and zero on a scale that goes below zero, otherwise the chart's own. */
export const scaleTicks = (range: Range): number[] | undefined => (range && range[0] < 0 ? [range[0], 0, range[1]] : undefined);

/** "out of 24", or "scale -5 to +5" when the scale goes below zero. */
export const scaleText = (range: [number, number]): string =>
  range[0] < 0 ? `scale ${range[0]} to ${formatScore(range[1], range)}` : `out of ${range[1]}`;

type Definition = OutcomeDefinition['definition'];

const list = (parts: (string | number)[]): string =>
  parts.length < 2 ? String(parts[0] ?? '') : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;

/** "total score 4 or more", "Sub Score (Q5-9) from 0 to 3". */
const conditionText = (c: BandCondition, definition: Definition): string => {
  const name = c.score === 'total' ? 'total score' : definition.scoring.subscales?.find((s) => s.id === c.score)?.name ?? c.score;
  const parts = [
    c.min !== undefined && c.max !== undefined ? `from ${c.min} to ${c.max}` : '',
    c.min !== undefined && c.max === undefined ? `${c.min} or more` : '',
    c.max !== undefined && c.min === undefined ? `${c.max} or less` : '',
    c.above !== undefined ? `above ${c.above}` : '',
    c.below !== undefined ? `below ${c.below}` : '',
  ].filter(Boolean);
  return `${name} ${parts.join(' and ')}`;
};

/** How a measure is answered and scored, one sentence a line, worked out from its definition. */
export const scoringFacts = (definition: Definition): string[] => {
  const { items, scoring } = definition;
  const questions = items.length === 1 ? '1 question' : `${items.length} questions`;
  if (scoring.method === 'external') return [`${questions}.`, 'The score is not worked out in Malasakit.'];

  const subscales = scoring.subscales ?? [];
  const scored = new Set([...(scoring.items ?? []), ...subscales.flatMap((s) => s.items)]);
  const numbers = (ids: string[]) => items.flatMap((item, i) => (ids.includes(item.id) ? [i + 1] : []));
  const unscored = numbers(items.filter((item) => !scored.has(item.id)).map((item) => item.id));
  const reversed = numbers(scoring.reverse_items ?? []);
  const maxMissing = scoring.missing?.max_missing ?? 0;
  const answeredOnly = scoring.missing?.rule === 'answered_only';
  const range = scoring.range;
  const tickBoxes = items.flatMap((item, i) => {
    if (item.type !== 'multi_choice' || !scored.has(item.id)) return [];
    const points = [...new Set((item.options ?? []).map((o) => o.value))];
    return [points.length === 1
      ? `Question ${i + 1} counts ${points[0]} ${points[0] === 1 ? 'point' : 'points'} for each box ticked.`
      : `Question ${i + 1} adds up the points of the boxes ticked.`];
  });
  const skippable = items.flatMap((item, i) => (item.not_applicable && scored.has(item.id) ? [{ number: i + 1, label: item.not_applicable }] : []));

  const weighted = numbers(Object.keys(scoring.weights ?? {}));
  const weights = [...new Set(Object.values(scoring.weights ?? {}))];
  return [
    `${questions}.`,
    scoring.total_name ? `The main score is the ${scoring.total_name}; ${subscales.length === 1 ? 'the other is' : 'the others are'} shown beside it.` : '',
    scoring.total_from_subscales ? `The total adds up the ${list(subscales.map((s) => s.name))} scores.`
      : items.length === 1 ? 'The score is the answer to that question.'
      : scoring.method === 'mean' ? 'The score is the average of the scored answers.'
        : scoring.method === 'percent_of_max' ? 'The score is the scored answers as a percentage of the highest total possible.'
          : 'The score is the total of the scored answers.',
    ...tickBoxes,
    weighted.length && weights.length === 1
      ? `${weighted.length === 1 ? 'Question' : 'Questions'} ${list(weighted)} ${weighted.length === 1 ? 'counts' : 'count'} ${weights[0] === 0.5 ? 'half' : `× ${weights[0]}`}.`
      : '',
    reversed.length ? `${reversed.length === 1 ? 'Question' : 'Questions'} ${list(reversed)} ${reversed.length === 1 ? 'is' : 'are'} scored in reverse.` : '',
    unscored.length ? `${unscored.length === 1 ? 'Question' : 'Questions'} ${list(unscored)} ${unscored.length === 1 ? 'is' : 'are'} recorded but not scored.` : '',
    range ? `Scores run from ${range[0]} to ${formatScore(range[1], range)}.` : '',
    directionText(scoring.direction),
    ...subscales.map((s) => `${s.name} is also scored, from ${numbers(s.items).length === 1 ? 'question' : 'questions'} ${list(numbers(s.items))}.`),
    maxMissing > 0 && skippable.length
      ? `${skippable.length === 1 ? 'Question' : 'Questions'} ${list(skippable.map((s) => s.number))} can be answered "${skippable[0].label}"; the score then uses the average of the other scored answers in ${skippable.length === 1 ? 'its' : 'their'} place.`
      : '',
    maxMissing > 0 && !skippable.length && answeredOnly
      ? `Up to ${maxMissing} scored ${maxMissing === 1 ? 'question' : 'questions'} may be left unanswered; the score then uses the answered ones. With more unanswered, there is no score.`
      : '',
    maxMissing > 0 && !skippable.length && !answeredOnly
      ? `Up to ${maxMissing} missing ${maxMissing === 1 ? 'answer is' : 'answers are'} filled with the average of the others. With more missing, there is no score.`
      : '',
    ...subscales.flatMap((s) => (s.missing && s.missing.max_missing !== maxMissing
      ? [`${s.name} allows up to ${s.missing.max_missing} unanswered.`] : [])),
    scoring.total_needs_subscales && subscales.length ? `The total needs every part (${list(subscales.map((s) => s.name))}) to have a score.` : '',
    maxMissing === 0 ? 'Every scored question needs an answer, otherwise there is no score.' : '',
  ].filter(Boolean);
};

/** The result bands in reading order: the label and what a result needs to get it. */
export const bandRules = (definition: Definition): { label: string; rule: string }[] =>
  (definition.interpretation?.bands ?? []).map((b) => ({
    label: b.label,
    rule: b.when.map((c) => conditionText(c, definition)).join(' and '),
  }));

/** How a saved answer reads to a person (the option's label, Yes / No, or the number with its unit). */
export const answerText = (item: OutcomeItem, answers: Answers): string => {
  const v = answers[item.id];
  if (v === undefined) return 'Not answered';
  if (item.not_applicable && v === NOT_APPLICABLE) return item.not_applicable;
  if (Array.isArray(v)) return v.map((id) => item.options?.find((o) => o.id === id)?.label ?? id).join(', ');
  if (item.type === 'yes_no') return v ? 'Yes' : 'No';
  if (item.type === 'single_choice') {
    const option = item.options?.find((o) => (o.id ?? o.value) === v);
    return option ? (option.group ? `${option.label} (${option.group})` : option.label) : String(v);
  }
  const shown = typeof v === 'number' && item.min !== undefined && item.max !== undefined ? formatScore(v, [item.min, item.max]) : v;
  return `${shown}${item.unit ? ` ${item.unit}` : ''}`;
};

/** Lower case without accents, so "orebro" finds "Örebro". */
const plain = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

interface Searchable { name: string; abbreviation: string; also_known_as: string; group_label: string; subgroup_label: string }

/** True when every word of the search is in the measure's names or section. */
export const matchesSearch = (m: Searchable, search: string): boolean => {
  const text = plain([m.name, m.abbreviation, m.also_known_as, m.group_label, m.subgroup_label].join(' '));
  return plain(search).split(/\s+/).every((word) => text.includes(word));
};

interface Groupable { group: string; group_label: string; most_used_rank: number | null }

/**
 * Measures split into the library sections (General Musculoskeletal, Spine, Shoulder … Neurological & Balance). The
 * server already sends them in display order, so sections keep the order in which their first measure appears.
 * With `mostUsed`, a "Most Used" section comes first; its measures also stay in their own section.
 */
export const groupByType = <T extends Groupable>(measures: T[], options: { mostUsed?: boolean } = {}): { group: string; label: string; measures: T[] }[] => {
  const sections: { group: string; label: string; measures: T[] }[] = [];
  for (const m of measures) {
    const section = sections.find((s) => s.group === m.group);
    if (section) section.measures.push(m);
    else sections.push({ group: m.group, label: m.group_label, measures: [m] });
  }
  if (options.mostUsed) {
    const top = measures
      .filter((m) => m.most_used_rank !== null)
      .sort((a, b) => (a.most_used_rank ?? 0) - (b.most_used_rank ?? 0));
    if (top.length > 0) sections.unshift({ group: 'most_used', label: 'Most Used', measures: top });
  }
  return sections;
};

/** "5 Aug 2026, 4:27 PM": always a 12-hour clock with AM / PM. */
export const formatStamp = (iso: string): string => {
  const d = new Date(iso);
  const time = d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit', hour12: true }).replace(/\b(am|pm)\b/i, (m) => m.toUpperCase());
  return `${d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}, ${time}`;
};

export interface Stamp { by: string; at: string }

/** All the results of one measure in one case, shown as a single History card. */
export interface OutcomeGroup {
  code: string;
  name: string;
  abbreviation: string;
  patientId: number;
  caseId: number | null;
  /** Newest first, voided ones included. */
  results: OutcomeAssessment[];
  /** Newest first, voided ones left out. */
  active: OutcomeAssessment[];
  latest: OutcomeAssessment | null;
  previous: OutcomeAssessment | null;
  created: Stamp;
  modified: Stamp;
  /** When the card last changed (milliseconds): places it in the timeline. */
  lastActivity: number;
}

const scoreOf = (a: OutcomeAssessment | null) => (a && a.scores.total?.valid && a.scores.total.score !== null ? a.scores.total.score : null);
export const resultScore = scoreOf;

/** "Risk group: Low risk" for a result that was given a band, otherwise null. */
export const bandText = (a: OutcomeAssessment | null): string | null => {
  const i = a?.scores.interpretation;
  return i?.band ? `${i.label}: ${i.band}` : null;
};

/**
 * Groups saved results by measure (the list is already limited to one case). Each result stays its own saved record;
 * the card is created by the first result and modified by the latest result or void.
 */
export const groupAssessments = (assessments: OutcomeAssessment[]): OutcomeGroup[] => {
  const byCode = new Map<string, OutcomeAssessment[]>();
  for (const a of assessments) byCode.set(a.code, [...(byCode.get(a.code) ?? []), a]);

  const groups: OutcomeGroup[] = [];
  for (const [code, rows] of byCode) {
    const results = [...rows].sort((a, b) => new Date(b.completed_at).getTime() - new Date(a.completed_at).getTime());
    const active = results.filter((r) => r.status === 'COMPLETED');
    const oldest = results[results.length - 1];

    // every change to the card: a result being recorded, or being voided
    const events: Stamp[] = results.flatMap((r) => [
      { by: r.created_by_name, at: r.completed_at },
      ...(r.voided_at ? [{ by: r.voided_by_name, at: r.voided_at }] : []),
    ]);
    const modified = events.reduce((latest, e) => (new Date(e.at) > new Date(latest.at) ? e : latest));
    const head = results[0];

    groups.push({
      code,
      name: head.measure_name,
      abbreviation: head.abbreviation,
      patientId: head.patient,
      caseId: head.patient_case,
      results,
      active,
      latest: active[0] ?? null,
      previous: active[1] ?? null,
      created: { by: oldest.created_by_name, at: oldest.completed_at },
      modified,
      lastActivity: new Date(modified.at).getTime(),
    });
  }
  return groups.sort((a, b) => b.lastActivity - a.lastActivity);
};
