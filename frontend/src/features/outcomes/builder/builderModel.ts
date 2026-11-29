/**
 * The builder's draft of a custom measure, and the conversion to and from the server's format. The server assigns
 * codes, versions, option ids and score ranges and checks everything; nothing here is trusted.
 */
import type { CustomMeasurePayload, OutcomeDefinition, OutcomeItem } from '../outcomes.types';

/** The question types the builder offers. Tick-box questions are used by library measures only. */
export type QuestionType = Exclude<OutcomeItem['type'], 'multi_choice'>;
export type Method = 'sum' | 'mean' | 'percent_of_max';

export const TYPE_LABELS: Record<QuestionType, string> = {
  single_choice: 'Single choice',
  yes_no: 'Yes / No',
  nrs: 'Numbered scale',
  slider: 'Slider',
  numeric: 'Number',
  text: 'Free text (not scored)',
};

export const METHOD_LABELS: Record<Method, string> = {
  sum: 'Add up the points',
  mean: 'Average of the points',
  percent_of_max: 'Percentage of the highest possible',
};

export interface DraftOption { key: number; label: string; value: string }

export interface DraftQuestion {
  id: string;
  type: QuestionType;
  title: string;
  prompt: string;
  required: boolean;
  scored: boolean;
  reverse: boolean;
  options: DraftOption[];
  min: string;
  max: string;
  step: string;
  unit: string;
  anchorMin: string;
  anchorMid: string;
  anchorMax: string;
}

export interface DraftSubscore { key: string; name: string; method: Method; items: string[] }
export interface DraftBand { key: number; label: string; score: string; min: string; max: string }

export interface Draft {
  name: string;
  abbreviation: string;
  description: string;
  instructions: string;
  questions: DraftQuestion[];
  method: Method;
  direction: 'higher_worse' | 'higher_better';
  maxMissing: string;
  subscores: DraftSubscore[];
  bandHeading: string;
  bands: DraftBand[];
}

let counter = 0;
/** A key that is unique while the page is open (for list rows). */
export const nextKey = () => (counter += 1);

export const newOption = (label = '', value = ''): DraftOption => ({ key: nextKey(), label, value });

/** The first "q<n>" no question uses yet. An id is never changed once a question exists. */
export const nextQuestionId = (questions: DraftQuestion[]) => {
  let n = questions.length + 1;
  while (questions.some((q) => q.id === `q${n}`)) n += 1;
  return `q${n}`;
};

export const newQuestion = (questions: DraftQuestion[]): DraftQuestion => ({
  id: nextQuestionId(questions), type: 'single_choice', title: '', prompt: '', required: true, scored: true,
  reverse: false, options: [newOption('', '0'), newOption('', '1')], min: '0', max: '10', step: '1', unit: '',
  anchorMin: '', anchorMid: '', anchorMax: '',
});

export const emptyDraft = (): Draft => ({
  name: '', abbreviation: '', description: '', instructions: '', questions: [newQuestion([])], method: 'sum',
  direction: 'higher_worse', maxMissing: '0', subscores: [], bandHeading: 'Result', bands: [],
});

const text = (n: number | undefined | null) => (n === undefined || n === null ? '' : String(n));

export const draftFrom = (definition: OutcomeDefinition): Draft => {
  const d = definition.definition;
  const scored = new Set(d.scoring.items ?? []);
  const reversed = new Set(d.scoring.reverse_items ?? []);
  const base = newQuestion([]);
  return {
    name: definition.name,
    abbreviation: definition.abbreviation,
    description: d.description ?? '',
    instructions: d.instructions ?? '',
    questions: d.items.map((item) => ({
      ...base,
      id: item.id,
      type: item.type as QuestionType,
      title: item.title ?? '',
      prompt: item.prompt,
      required: item.required !== false,
      scored: scored.has(item.id),
      reverse: reversed.has(item.id),
      options: item.options ? item.options.map((o) => newOption(o.label, String(o.value))) : [newOption('', '0'), newOption('', '1')],
      min: item.min !== undefined ? String(item.min) : base.min,
      max: item.max !== undefined ? String(item.max) : base.max,
      step: item.step !== undefined ? String(item.step) : base.step,
      unit: item.unit ?? '',
      anchorMin: item.anchors?.min ?? '',
      anchorMid: item.anchors?.mid ?? '',
      anchorMax: item.anchors?.max ?? '',
    })),
    method: (d.scoring.method as Method) ?? 'sum',
    direction: d.scoring.direction ?? 'higher_worse',
    maxMissing: String(d.scoring.missing?.max_missing ?? 0),
    subscores: (d.scoring.subscales ?? []).map((s) => ({ key: s.id, name: s.name, method: (s.method as Method) ?? 'sum', items: s.items })),
    bandHeading: d.interpretation?.label ?? 'Result',
    bands: (d.interpretation?.bands ?? []).map((band) => ({
      key: nextKey(), label: band.label, score: band.when[0]?.score ?? 'total',
      min: text(band.when[0]?.min), max: text(band.when[0]?.max),
    })),
  };
};

/** Empty stays empty so the server can say what is missing; anything else is sent as a number. */
const num = (value: string): number | string | null => {
  const trimmed = value.trim();
  if (trimmed === '') return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : trimmed;
};

const isRange = (type: QuestionType) => type === 'nrs' || type === 'slider' || type === 'numeric';

/** One question in the server's item format. Used for the request and for the live preview. */
export const toItem = (q: DraftQuestion) => ({
  id: q.id,
  type: q.type,
  title: q.title.trim() || undefined,
  prompt: q.prompt,
  required: q.required,
  ...(q.type === 'single_choice' ? { options: q.options.map((o) => ({ label: o.label, value: num(o.value) })) } : {}),
  ...(isRange(q.type)
    ? {
        min: num(q.min), max: num(q.max), step: q.type === 'nrs' ? 1 : num(q.step), unit: q.unit.trim() || undefined,
        anchors: { min: q.anchorMin, mid: q.anchorMid, max: q.anchorMax },
      }
    : {}),
});

export const isScored = (q: DraftQuestion) => q.type !== 'text' && q.scored;

export const toPayload = (draft: Draft, confirmRights: boolean): CustomMeasurePayload => {
  const scoredIds = new Set(draft.questions.filter(isScored).map((q) => q.id));
  // The server numbers sub-scores in order, so bands are re-pointed to the same positions.
  const position = new Map(draft.subscores.map((s, i) => [s.key, `s${i + 1}`]));
  return {
    confirm_rights: confirmRights,
    name: draft.name,
    abbreviation: draft.abbreviation,
    description: draft.description,
    instructions: draft.instructions,
    items: draft.questions.map((q) => ({ ...toItem(q), scored: isScored(q), reverse: isScored(q) && q.reverse })),
    scoring: {
      method: draft.method,
      direction: draft.direction,
      max_missing: Number(draft.maxMissing) || 0,
      subscales: draft.subscores.map((s) => ({ name: s.name, method: s.method, items: s.items.filter((id) => scoredIds.has(id)) })),
    },
    interpretation: draft.bands.length
      ? {
          label: draft.bandHeading,
          bands: draft.bands.map((b) => ({
            label: b.label,
            score: b.score === 'total' ? 'total' : position.get(b.score) ?? b.score,
            min: num(b.min),
            max: num(b.max),
          })),
        }
      : null,
  };
};

/** "0 to 24" for the questions that count, or null while a number is missing. Shown as a guide; the server computes it. */
export const possibleRange = (questions: DraftQuestion[], method: Method): string | null => {
  const scored = questions.filter(isScored);
  if (scored.length === 0) return null;
  if (method === 'percent_of_max') return '0 to 100';
  let low = 0;
  let high = 0;
  for (const q of scored) {
    const values = q.type === 'yes_no' ? [0, 1]
      : q.type === 'single_choice' ? q.options.map((o) => Number(o.value.trim() === '' ? NaN : o.value))
        : [Number(q.min), Number(q.max)];
    if (values.some((v) => !Number.isFinite(v))) return null;
    low += Math.min(...values);
    high += Math.max(...values);
  }
  if (method === 'mean') { low /= scored.length; high /= scored.length; }
  const round = (n: number) => Math.round(n * 100) / 100;
  return `${round(low)} to ${round(high)}`;
};
