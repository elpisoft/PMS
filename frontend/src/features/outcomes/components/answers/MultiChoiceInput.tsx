import React from 'react';
import type { OutcomeItem } from '../../outcomes.types';

interface Props {
  item: OutcomeItem;
  value: string[] | undefined;
  onChange: (v: string[]) => void;
}

/** A tick-box question: any number of the instrument's options. */
export const MultiChoiceInput: React.FC<Props> = ({ item, value, onChange }) => {
  const ticked = value ?? [];
  return (
    <div role="group" aria-label={item.prompt} className="space-y-1.5">
      <p className="text-xs text-slate-500">Choose all that apply.</p>
      {(item.options ?? []).map((o) => {
        const id = String(o.id);
        const checked = ticked.includes(id);
        return (
          <label
            key={id}
            className={`flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2 text-sm transition-colors ${
              checked ? 'border-sky-500 bg-sky-50 text-slate-900' : 'border-slate-200 bg-white text-slate-700 hover:border-sky-300'
            }`}
          >
            <input
              type="checkbox"
              checked={checked}
              onChange={() => onChange(checked ? ticked.filter((t) => t !== id) : [...ticked, id])}
              className="mt-0.5 accent-sky-600"
            />
            <span>{o.label}</span>
          </label>
        );
      })}
    </div>
  );
};
