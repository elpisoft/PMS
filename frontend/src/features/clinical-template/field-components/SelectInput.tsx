import React, { useState } from 'react';
import type { FieldOption } from '@/types/clinicalTemplate';
import { OtherTextInput } from './OtherTextInput';
import { OTHER_OPTION_LABEL, OTHER_VALUE, isOtherValue, makeOtherValue, otherTextOf } from '../otherOption.helpers';

interface SelectInputProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: FieldOption[];
  error?: string;
  required?: boolean;
  disabled?: boolean;
  placeholder?: string;
  helpText?: string;
  /** The template asks for a last choice, "Other (please specify)" (client concern 11). */
  allowOther?: boolean;
}

export const SelectInput: React.FC<SelectInputProps> = ({
  label, value, onChange, options, error, required, disabled, placeholder, helpText, allowOther = false,
}) => {
  const [focusOther, setFocusOther] = useState(false);
  const otherPicked = isOtherValue(value);
  // A note already saved with Other keeps showing it, even if the template has since turned the choice off.
  const showOther = allowOther || otherPicked;

  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-1">
        {label}{required && <span className="text-red-500 ml-1">*</span>}
      </label>
      <select
        value={otherPicked ? OTHER_VALUE : value}
        onChange={(e) => {
          if (e.target.value === OTHER_VALUE) {
            setFocusOther(true);
            onChange(makeOtherValue(''));
          } else {
            onChange(e.target.value);
          }
        }}
        disabled={disabled}
        className={`w-full text-sm border rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-sky-500 disabled:bg-gray-50 disabled:text-gray-500 bg-white ${
          error ? 'border-red-400' : 'border-gray-300'
        }`}
      >
        <option value="">{placeholder || 'Select an option'}</option>
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>{opt.label}</option>
        ))}
        {showOther && <option value={OTHER_VALUE}>{OTHER_OPTION_LABEL}</option>}
      </select>
      {otherPicked && (
        <OtherTextInput
          fieldLabel={label}
          value={otherTextOf(value)}
          onChange={(text) => onChange(makeOtherValue(text))}
          disabled={disabled}
          focusOnOpen={focusOther}
          indent={false}
        />
      )}
      {helpText && <p className="text-xs text-gray-400 mt-1 italic">{helpText}</p>}
      {error && <p className="text-xs text-red-500 mt-1">{error}</p>}
    </div>
  );
};
