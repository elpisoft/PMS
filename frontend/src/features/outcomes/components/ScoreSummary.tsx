import React from 'react';
import type { AssessmentScores } from '../outcomes.types';
import { directionText, formatScore, scaleText } from '../outcomes.utils';

/** Shows the saved score(s), and the result band when the measure defines one. No "improvement" wording. */
export const ScoreSummary: React.FC<{ scores: AssessmentScores }> = ({ scores }) => {
  const total = scores.total;
  const subs = Object.entries(scores.subscales ?? {});
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
      {scores.method === 'external' ? (
        <p className="text-sm text-slate-600">This measure is scored by its owner's scoring service; no score is calculated here.</p>
      ) : total && total.valid && total.score !== null ? (
        <div className="flex flex-wrap items-baseline gap-2">
          {total.name && <span className="text-sm font-medium text-slate-700">{total.name}</span>}
          <span className="text-3xl font-bold text-sky-700 tabular-nums">{formatScore(total.score, total.range)}</span>
          {total.range && <span className="text-sm text-slate-500">{scaleText(total.range)}</span>}
        </div>
      ) : (
        <p className="text-sm text-amber-700">No score: too many answers were missing for this measure's scoring rule.</p>
      )}
      {total?.valid && total.score !== null && total.missing > 0 && (
        <p className="text-xs text-slate-500">
          {total.answered_only
            ? `${total.missing === 1 ? '1 question was' : `${total.missing} questions were`} left unanswered; the score uses the answered ones.`
            : `${total.missing === 1 ? '1 question had no number, so' : `${total.missing} questions had no number, so`} the average of the other answers was used in ${total.missing === 1 ? 'its' : 'their'} place.`}
        </p>
      )}
      {scores.interpretation?.band && (
        <p className="text-sm text-slate-700">{scores.interpretation.label}: <span className="font-semibold text-slate-900">{scores.interpretation.band}</span></p>
      )}
      {subs.length > 0 && (
        <ul className="text-sm text-slate-700 space-y-0.5">
          {subs.map(([id, s]) => (
            <li key={id} className="flex justify-between gap-4">
              <span>{s.name ?? id}</span>
              <span className="font-semibold tabular-nums">{s.valid && s.score !== null ? s.score : 'no score'}</span>
            </li>
          ))}
        </ul>
      )}
      {directionText(scores.direction) && <p className="text-xs text-slate-500">{directionText(scores.direction)}</p>}
    </div>
  );
};
