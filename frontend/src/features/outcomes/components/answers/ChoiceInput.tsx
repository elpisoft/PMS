import React from 'react';
import type { AnswerValue, OutcomeItem } from '../../outcomes.types';

interface Props {
  item: OutcomeItem;
  value: AnswerValue | undefined;
  onChange: (v: AnswerValue) => void;
  disabled?: boolean;
}

/**
 * Single choice (the instrument's own options) and yes / no, shown as a list of radio options. Options with a `group`
 * are shown under that heading; there is still one answer for the whole question.
 */
export const ChoiceInput: React.FC<Props> = ({ item, value, onChange, disabled }) => {
  const options: { key: string; label: string; group?: string; selected: boolean; pick: () => void }[] =
    item.type === 'yes_no'
      ? [
          { key: 'yes', label: 'Yes', selected: value === true, pick: () => onChange(true) },
          { key: 'no', label: 'No', selected: value === false, pick: () => onChange(false) },
        ]
      : (item.options ?? []).map((o) => {
          const answer = o.id ?? o.value;
          return { key: String(answer), label: o.label, group: o.group, selected: value === answer, pick: () => onChange(answer) };
        });

  return (
    <div role="radiogroup" aria-label={item.prompt} className="space-y-1.5">
      {options.map((o, i) => (
        <React.Fragment key={o.key}>
        {o.group && o.group !== options[i - 1]?.group && (
          <p className={`text-sm font-medium text-slate-700 ${i > 0 ? 'pt-3' : ''}`}>{o.group}</p>
        )}
        <label
          className={`flex items-start gap-2.5 rounded-lg border px-3 py-2 text-sm cursor-pointer transition-colors ${
            o.selected ? 'border-sky-500 bg-sky-50 text-slate-900' : 'border-slate-200 bg-white text-slate-700 hover:border-sky-300'
          } ${disabled ? 'opacity-50 cursor-not-allowed' : ''}`}
        >
          <input
            type="radio"
            name={`item-${item.id}`}
            checked={o.selected}
            disabled={disabled}
            onChange={o.pick}
            className="mt-0.5 accent-sky-600"
          />
          <span>{o.label}</span>
        </label>
        </React.Fragment>
      ))}
    </div>
  );
};
