import React from 'react';
import { ArrowDown, ArrowUp, Plus, Trash2, X } from 'lucide-react';
import { TYPE_LABELS, newOption } from './builderModel';
import type { DraftQuestion, QuestionType } from './builderModel';
import { Check, Field, iconButton, input, smallButton } from './fields';

interface Props {
  question: DraftQuestion;
  number: number;
  total: number;
  onChange: (patch: Partial<DraftQuestion>) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}

const MAX_OPTIONS = 20;

export const QuestionEditor: React.FC<Props> = ({ question: q, number, total, onChange, onMove, onRemove }) => {
  const scale = q.type === 'nrs' || q.type === 'slider' || q.type === 'numeric';
  const setOption = (key: number, patch: { label?: string; value?: string }) =>
    onChange({ options: q.options.map((o) => (o.key === key ? { ...o, ...patch } : o)) });

  return (
    <fieldset className="rounded-xl border border-slate-200 p-4">
      <legend className="sr-only">Question {number}</legend>
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold text-slate-800" aria-hidden="true">Question {number}</p>
        <div className="flex items-center">
          <button type="button" className={iconButton} disabled={number === 1} onClick={() => onMove(-1)} aria-label={`Move question ${number} up`}><ArrowUp className="h-4 w-4" /></button>
          <button type="button" className={iconButton} disabled={number === total} onClick={() => onMove(1)} aria-label={`Move question ${number} down`}><ArrowDown className="h-4 w-4" /></button>
          <button type="button" className={iconButton} disabled={total === 1} onClick={onRemove} aria-label={`Delete question ${number}`}><Trash2 className="h-4 w-4" /></button>
        </div>
      </div>

      <div className="mt-2 grid gap-3 sm:grid-cols-[1fr_13rem]">
        <Field label="Question">
          <textarea value={q.prompt} onChange={(e) => onChange({ prompt: e.target.value })} maxLength={1000} rows={2} className={input} />
        </Field>
        <Field label="Type">
          <select value={q.type} onChange={(e) => onChange({ type: e.target.value as QuestionType })} className={input}>
            {Object.entries(TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Heading shown above the question (optional)" className="mt-3">
        <input value={q.title} onChange={(e) => onChange({ title: e.target.value })} maxLength={120} className={input} />
      </Field>

      {q.type === 'single_choice' && (
        <div className="mt-3">
          <p className="mb-1 text-xs font-medium text-slate-600">Answers and their points</p>
          <ul className="space-y-1.5">
            {q.options.map((o, i) => (
              <li key={o.key} className="flex items-center gap-2">
                <input value={o.label} onChange={(e) => setOption(o.key, { label: e.target.value })} maxLength={200} aria-label={`Question ${number}, answer ${i + 1}`} placeholder={`Answer ${i + 1}`} className={input} />
                <input value={o.value} onChange={(e) => setOption(o.key, { value: e.target.value })} inputMode="decimal" aria-label={`Question ${number}, answer ${i + 1} points`} placeholder="Points" className={`${input} !w-24`} />
                <button type="button" className={iconButton} disabled={q.options.length <= 2} onClick={() => onChange({ options: q.options.filter((x) => x.key !== o.key) })} aria-label={`Remove answer ${i + 1}`}><X className="h-4 w-4" /></button>
              </li>
            ))}
          </ul>
          <button type="button" className={`${smallButton} mt-1`} disabled={q.options.length >= MAX_OPTIONS} onClick={() => onChange({ options: [...q.options, newOption('', String(q.options.length))] })}>
            <Plus className="h-3.5 w-3.5" /> Add answer
          </button>
        </div>
      )}
      {q.type === 'yes_no' && <p className="mt-3 text-xs text-slate-500">Yes counts 1 point, No counts 0.</p>}
      {q.type === 'text' && <p className="mt-3 text-xs text-slate-500">The patient types an answer. It is saved with the result and never scored.</p>}

      {scale && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Field label="Lowest"><input value={q.min} onChange={(e) => onChange({ min: e.target.value })} inputMode="decimal" className={input} /></Field>
            <Field label="Highest"><input value={q.max} onChange={(e) => onChange({ max: e.target.value })} inputMode="decimal" className={input} /></Field>
            {q.type !== 'nrs' && <Field label="Step"><input value={q.step} onChange={(e) => onChange({ step: e.target.value })} inputMode="decimal" className={input} /></Field>}
            {q.type !== 'nrs' && <Field label="Unit (optional)"><input value={q.unit} onChange={(e) => onChange({ unit: e.target.value })} maxLength={20} className={input} /></Field>}
          </div>
          {q.type === 'nrs' && <p className="text-[11px] text-slate-400">One button per whole number, at most 21 numbers.</p>}
          {q.type !== 'numeric' && (
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Label at the lowest"><input value={q.anchorMin} onChange={(e) => onChange({ anchorMin: e.target.value })} maxLength={80} className={input} /></Field>
              <Field label="Label in the middle"><input value={q.anchorMid} onChange={(e) => onChange({ anchorMid: e.target.value })} maxLength={80} className={input} /></Field>
              <Field label="Label at the highest"><input value={q.anchorMax} onChange={(e) => onChange({ anchorMax: e.target.value })} maxLength={80} className={input} /></Field>
            </div>
          )}
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 border-t border-slate-100 pt-3">
        <Check label="Answer required" checked={q.required} onChange={(required) => onChange({ required })} />
        {q.type !== 'text' && <Check label="Count in the score" checked={q.scored} onChange={(scored) => onChange({ scored })} />}
        {q.type !== 'text' && q.scored && <Check label="Reverse scored (highest answer counts lowest)" checked={q.reverse} onChange={(reverse) => onChange({ reverse })} />}
      </div>
    </fieldset>
  );
};
