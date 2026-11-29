import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, Plus, Trash2, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { apiErrorLines, createCustomMeasure, getCustomMeasure, updateCustomMeasure } from '../outcomes.api';
import type { Answers, OutcomeDefinition, OutcomeItem } from '../outcomes.types';
import { AnswerInput } from '../components/answers/AnswerInput';
import {
  METHOD_LABELS, draftFrom, emptyDraft, isScored, newQuestion, nextKey, possibleRange, toItem, toPayload,
} from './builderModel';
import type { Draft, DraftBand, DraftQuestion, DraftSubscore, Method } from './builderModel';
import { QuestionEditor } from './QuestionEditor';
import { Check, Field, Section, iconButton, input, smallButton } from './fields';

interface ReturnState { returnTo?: string; returnState?: unknown }

const methodOptions = Object.entries(METHOD_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>);

/** True when a preview question has enough filled in to be shown. */
const previewable = (item: OutcomeItem) => {
  if (item.type === 'single_choice') return (item.options ?? []).every((o) => o.label);
  if (item.type === 'nrs' || item.type === 'slider') {
    const { min, max, step } = item;
    return typeof min === 'number' && typeof max === 'number' && min < max && (step ?? 1) > 0 && (max - min) / (step ?? 1) <= 1000
      && (item.type !== 'nrs' || max - min <= 20);
  }
  return true;
};

const Preview: React.FC<{ questions: DraftQuestion[] }> = ({ questions }) => {
  const [answers, setAnswers] = useState<Answers>({});
  return (
    <ol className="space-y-6">
      {questions.map((q, i) => {
        const raw = toItem(q);
        // The preview gives choice answers ids the way the server will, so two answers may share points.
        const item = { ...raw, options: raw.options?.map((o, n) => ({ ...o, id: `o${n + 1}` })) } as unknown as OutcomeItem;
        return (
          <li key={q.id}>
            {item.title && <p className="text-sm font-semibold text-sky-700">{item.title}</p>}
            <p className="mb-2 text-sm font-medium text-slate-900">{i + 1}. {item.prompt || 'Question text'}</p>
            {previewable(item) ? (
              <AnswerInput
                item={item}
                value={answers[q.id]}
                onChange={(v) => setAnswers((a) => {
                  const next = { ...a };
                  if (v === undefined) delete next[q.id];
                  else next[q.id] = v;
                  return next;
                })}
              />
            ) : <p className="text-xs text-slate-400">Finish this question's answers or range to preview it.</p>}
          </li>
        );
      })}
    </ol>
  );
};

const BuilderForm: React.FC<{ existing: OutcomeDefinition | null; onDone: () => void }> = ({ existing, onDone }) => {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => (existing ? draftFrom(existing) : emptyDraft()));
  const [confirmed, setConfirmed] = useState(false);
  const [touched, setTouched] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [trying, setTrying] = useState(false);
  const errorBox = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!touched) return undefined;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [touched]);

  useEffect(() => { if (errors.length) errorBox.current?.scrollIntoView({ block: 'center' }); }, [errors]);

  const change = (patch: Partial<Draft>) => { setTouched(true); setErrors([]); setDraft((d) => ({ ...d, ...patch })); };
  const setQuestion = (id: string, patch: Partial<DraftQuestion>) =>
    change({ questions: draft.questions.map((q) => (q.id === id ? { ...q, ...patch } : q)) });
  const moveQuestion = (index: number, by: -1 | 1) => {
    const questions = [...draft.questions];
    [questions[index], questions[index + by]] = [questions[index + by], questions[index]];
    change({ questions });
  };
  const removeQuestion = (id: string) => change({
    questions: draft.questions.filter((q) => q.id !== id),
    subscores: draft.subscores.map((s) => ({ ...s, items: s.items.filter((i) => i !== id) })),
  });
  const setSubscore = (key: string, patch: Partial<DraftSubscore>) =>
    change({ subscores: draft.subscores.map((s) => (s.key === key ? { ...s, ...patch } : s)) });
  const setBand = (key: number, patch: Partial<DraftBand>) =>
    change({ bands: draft.bands.map((b) => (b.key === key ? { ...b, ...patch } : b)) });

  const save = useMutation({
    mutationFn: () => {
      const payload = toPayload(draft, confirmed);
      return existing ? updateCustomMeasure(existing.code, payload) : createCustomMeasure(payload);
    },
    onSuccess: (saved) => {
      setTouched(false);
      void queryClient.invalidateQueries({ queryKey: ['outcomes'] });
      toast.success(existing ? `Saved as version ${saved.version}` : 'Outcome measure created and switched on');
      onDone();
    },
    onError: (err) => setErrors(apiErrorLines(err)),
  });

  const exit = () => {
    if (touched && !window.confirm('Leave without saving? Your changes will be lost.')) return;
    onDone();
  };

  const scored = draft.questions.filter(isScored);
  const range = possibleRange(draft.questions, draft.method);

  return (
    <div className="fixed inset-0 z-[70] overflow-y-auto bg-slate-100">
      <div className="mx-auto w-full max-w-3xl space-y-4 px-4 py-6 sm:py-8">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-slate-900 sm:text-2xl">{existing ? 'Edit outcome measure' : 'Create your own outcome measure'}</h1>
            <p className="mt-0.5 text-sm text-slate-500">
              {existing ? 'Saving a change makes a new version. Results already recorded keep their version.' : 'Only your clinic group can see and use it.'}
            </p>
          </div>
          <button type="button" onClick={exit} aria-label="Exit builder" className="flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm text-slate-500 hover:bg-white hover:text-slate-800">
            <X className="h-4 w-4" /> Exit
          </button>
        </div>

        <Section title="1. Details">
          <div className="grid gap-3 sm:grid-cols-[1fr_11rem]">
            <Field label="Name"><input value={draft.name} onChange={(e) => change({ name: e.target.value })} maxLength={200} className={input} /></Field>
            <Field label="Short name (optional)"><input value={draft.abbreviation} onChange={(e) => change({ abbreviation: e.target.value })} maxLength={40} className={input} /></Field>
          </div>
          <Field label="Description (optional)"><input value={draft.description} onChange={(e) => change({ description: e.target.value })} maxLength={500} className={input} /></Field>
          <Field label="Instructions shown before the first question (optional)"><textarea value={draft.instructions} onChange={(e) => change({ instructions: e.target.value })} maxLength={2000} rows={2} className={input} /></Field>
        </Section>

        <Section title="2. Questions">
          {draft.questions.map((q, i) => (
            <QuestionEditor
              key={q.id}
              question={q}
              number={i + 1}
              total={draft.questions.length}
              onChange={(patch) => setQuestion(q.id, patch)}
              onMove={(by) => moveQuestion(i, by)}
              onRemove={() => removeQuestion(q.id)}
            />
          ))}
          <button type="button" className={smallButton} disabled={draft.questions.length >= 100} onClick={() => change({ questions: [...draft.questions, newQuestion(draft.questions)] })}>
            <Plus className="h-3.5 w-3.5" /> Add question
          </button>
        </Section>

        <Section title="3. Scoring" hint="The score is worked out automatically and drawn on the progress graph.">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="How the score is calculated">
              <select value={draft.method} onChange={(e) => change({ method: e.target.value as Method })} className={input}>{methodOptions}</select>
            </Field>
            <Field label="A higher score means">
              <select value={draft.direction} onChange={(e) => change({ direction: e.target.value as Draft['direction'] })} className={input}>
                <option value="higher_worse">More symptoms or disability</option>
                <option value="higher_better">Better function or health</option>
              </select>
            </Field>
          </div>
          <Field label="Unanswered questions allowed" hint="Only questions that are not required can be left. Missing answers are filled with the average of the others." className="sm:max-w-xs">
            <input type="number" min={0} value={draft.maxMissing} onChange={(e) => change({ maxMissing: e.target.value })} className={input} />
          </Field>
          <p className="text-sm text-slate-700">{scored.length} scored {scored.length === 1 ? 'question' : 'questions'}{range ? ` · possible score ${range}` : ''}</p>

          <div className="border-t border-slate-100 pt-3">
            <p className="text-sm font-semibold text-slate-800">Sub-scores (optional)</p>
            <div className="mt-2 space-y-3">
              {draft.subscores.map((s, i) => (
                <div key={s.key} className="rounded-xl border border-slate-200 p-3">
                  <div className="flex items-end gap-2">
                    <Field label={`Sub-score ${i + 1} name`} className="flex-1"><input value={s.name} onChange={(e) => setSubscore(s.key, { name: e.target.value })} maxLength={80} className={input} /></Field>
                    <Field label="Calculation" className="w-52"><select value={s.method} onChange={(e) => setSubscore(s.key, { method: e.target.value as Method })} className={input}>{methodOptions}</select></Field>
                    <button type="button" className={iconButton} aria-label={`Remove sub-score ${i + 1}`} onClick={() => change({ subscores: draft.subscores.filter((x) => x.key !== s.key), bands: draft.bands.filter((b) => b.score !== s.key) })}><Trash2 className="h-4 w-4" /></button>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5">
                    {scored.map((q) => (
                      <Check
                        key={q.id}
                        label={`Question ${draft.questions.indexOf(q) + 1}`}
                        checked={s.items.includes(q.id)}
                        onChange={(on) => setSubscore(s.key, { items: on ? [...s.items, q.id] : s.items.filter((x) => x !== q.id) })}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <button type="button" className={`${smallButton} mt-2`} disabled={draft.subscores.length >= 10} onClick={() => change({ subscores: [...draft.subscores, { key: `new${nextKey()}`, name: '', method: 'sum', items: [] }] })}>
              <Plus className="h-3.5 w-3.5" /> Add sub-score
            </button>
          </div>
        </Section>

        <Section title="4. Interpretation rules (optional)" hint="Name score ranges, for example Low or High. The first rule that matches is shown with the result.">
          {draft.bands.length > 0 && (
            <Field label="Heading shown before the result" className="sm:max-w-xs"><input value={draft.bandHeading} onChange={(e) => change({ bandHeading: e.target.value })} maxLength={60} className={input} /></Field>
          )}
          {draft.bands.map((b, i) => (
            <div key={b.key} className="grid grid-cols-2 items-end gap-2 rounded-xl border border-slate-200 p-3 sm:grid-cols-[1fr_10rem_6rem_6rem_auto]">
              <Field label={`Rule ${i + 1} name`}><input value={b.label} onChange={(e) => setBand(b.key, { label: e.target.value })} maxLength={80} className={input} /></Field>
              <Field label="Score">
                <select value={b.score} onChange={(e) => setBand(b.key, { score: e.target.value })} className={input}>
                  <option value="total">Total</option>
                  {draft.subscores.map((s, n) => <option key={s.key} value={s.key}>{s.name || `Sub-score ${n + 1}`}</option>)}
                </select>
              </Field>
              <Field label="From"><input value={b.min} onChange={(e) => setBand(b.key, { min: e.target.value })} inputMode="decimal" className={input} /></Field>
              <Field label="To"><input value={b.max} onChange={(e) => setBand(b.key, { max: e.target.value })} inputMode="decimal" className={input} /></Field>
              <button type="button" className={iconButton} aria-label={`Remove rule ${i + 1}`} onClick={() => change({ bands: draft.bands.filter((x) => x.key !== b.key) })}><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
          <button type="button" className={smallButton} disabled={draft.bands.length >= 10} onClick={() => change({ bands: [...draft.bands, { key: nextKey(), label: '', score: 'total', min: '', max: '' }] })}>
            <Plus className="h-3.5 w-3.5" /> Add rule
          </button>
        </Section>

        <Section title="5. Preview" hint="Try the questions as a patient would see them. Nothing here is saved.">
          {trying ? <Preview questions={draft.questions} /> : null}
          <button type="button" className={smallButton} aria-expanded={trying} onClick={() => setTrying((v) => !v)}>{trying ? 'Hide preview' : 'Show preview'}</button>
        </Section>

        <section className="rounded-2xl bg-white p-5 shadow-sm sm:p-6">
          <label className="flex cursor-pointer items-start gap-2.5 text-sm text-slate-700">
            <input type="checkbox" checked={confirmed} onChange={(e) => { setConfirmed(e.target.checked); setErrors([]); }} className="mt-0.5 accent-sky-600" />
            <span>Our clinic wrote these questions or holds permission to use them.</span>
          </label>
          <p className="mt-2 text-xs text-slate-500">
            Published questionnaires are often protected. ODI, NDI, LEFS, DASH / QuickDASH, the Oxford Shoulder, Hip and
            Knee Scores, KOOS and HOOS need their owner's permission and cannot be created here.
          </p>
          {errors.length > 0 && (
            <div ref={errorBox} role="alert" className="mt-4 space-y-0.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
              {errors.map((e) => <p key={e}>{e}</p>)}
            </div>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" onClick={exit} className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Cancel</button>
            <button type="button" onClick={() => save.mutate()} disabled={!confirmed || !draft.name.trim() || save.isPending} className="flex items-center gap-1.5 rounded-lg bg-sky-600 px-5 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-40">
              {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              {existing ? 'Save changes' : 'Create measure'}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
};

/** Full-page builder for a clinic's own outcome measure: new, or the next version of an existing one. */
export const MeasureBuilderPage: React.FC = () => {
  const { code } = useParams();
  const navigate = useNavigate();
  const state = useLocation().state as ReturnState | null;
  const existing = useQuery({
    queryKey: ['outcomes', 'custom', code],
    queryFn: () => getCustomMeasure(code!),
    enabled: !!code,
    // The form is filled once; a refetch must not overwrite what is being typed.
    staleTime: Infinity,
    gcTime: 0,
  });
  const done = () => navigate(state?.returnTo ?? '/manage', { replace: true, state: state?.returnState });

  if (code && existing.isLoading) {
    return <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-100"><Loader2 className="h-8 w-8 animate-spin text-sky-600" /></div>;
  }
  if (code && !existing.data) {
    return (
      <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-100 p-4">
        <div className="rounded-2xl bg-white p-8 text-center shadow-sm">
          <p className="text-slate-700">This custom measure is not available.</p>
          <button type="button" onClick={done} className="mt-4 rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-700">Go back</button>
        </div>
      </div>
    );
  }
  if (existing.data && !existing.data.can_manage) {
    return (
      <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-100 p-4">
        <div className="rounded-2xl bg-white p-8 text-center shadow-sm">
          <p className="text-slate-700">Only its creator, an Owner or a Branch Manager can change this measure.</p>
          <button type="button" onClick={done} className="mt-4 rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-700">Go back</button>
        </div>
      </div>
    );
  }
  return <BuilderForm key={code ?? 'new'} existing={existing.data ?? null} onDone={done} />;
};

export default MeasureBuilderPage;
