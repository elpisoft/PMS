import React from 'react';
import { NOT_APPLICABLE, type AnswerValue, type OutcomeItem } from '../../outcomes.types';
import { ChoiceInput } from './ChoiceInput';
import { MultiChoiceInput } from './MultiChoiceInput';
import { NrsInput } from './NrsInput';
import { NumberInput } from './NumberInput';
import { SliderInput } from './SliderInput';
import { TextInput } from './TextInput';

interface Props {
  item: OutcomeItem;
  value: AnswerValue | undefined;
  onChange: (v: AnswerValue | undefined) => void;
}

const TypeInput: React.FC<Props> = ({ item, value, onChange }) => {
  switch (item.type) {
    case 'multi_choice': return <MultiChoiceInput item={item} value={value as string[] | undefined} onChange={onChange} />;
    case 'nrs': return <NrsInput item={item} value={value as number | undefined} onChange={onChange} />;
    case 'slider': return <SliderInput item={item} value={value as number | undefined} onChange={onChange} />;
    case 'numeric': return <NumberInput item={item} value={value as number | undefined} onChange={onChange} />;
    case 'text': return <TextInput item={item} value={value as string | undefined} onChange={onChange} />;
    default: return <ChoiceInput item={item} value={value} onChange={onChange} />;
  }
};

/** The control for a question's type. The questionnaire and the builder's preview use the same one. */
export const AnswerInput: React.FC<Props> = ({ item, value, onChange }) => {
  if (!item.not_applicable) return <TypeInput item={item} value={value} onChange={onChange} />;
  const ticked = value === NOT_APPLICABLE;
  return (
    <div className="space-y-5">
      <TypeInput item={item} value={ticked ? undefined : value} onChange={onChange} />
      <label className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-700">
        <input type="checkbox" checked={ticked} onChange={(e) => onChange(e.target.checked ? NOT_APPLICABLE : undefined)} className="h-4 w-4 accent-sky-600" />
        <span>{item.not_applicable}</span>
      </label>
    </div>
  );
};
