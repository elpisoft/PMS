import React from 'react';
import type { OutcomeItem } from '../../outcomes.types';

interface Props {
  item: OutcomeItem;
  value: string | undefined;
  onChange: (v: string | undefined) => void;
  disabled?: boolean;
}

/** A typed answer. It is saved with the result and never scored. */
export const TextInput: React.FC<Props> = ({ item, value, onChange, disabled }) => (
  <textarea
    value={value ?? ''}
    onChange={(e) => onChange(e.target.value === '' ? undefined : e.target.value)}
    disabled={disabled}
    rows={4}
    maxLength={2000}
    aria-label={item.prompt}
    placeholder="Type your answer"
    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-sky-500"
  />
);
