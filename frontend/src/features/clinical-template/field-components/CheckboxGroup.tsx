import React, { useState } from 'react';
import type { FieldOption } from '@/types/clinicalTemplate';
import { OtherTextInput } from './OtherTextInput';
import { OTHER_OPTION_LABEL, hasOther, otherTextInList, setOtherTextInList, toggleOtherInList } from '../otherOption.helpers';

interface CheckboxGroupProps {
  label: string;
  value: string[];
  onChange: (value: string[]) => void;
  options: FieldOption[];
  error?: string;
  required?: boolean;
  disabled?: boolean;
  helpText?: string;
  /** The template asks for a last choice, "Other (please specify)" (client concern 11). */
  allowOther?: boolean;
}

export const CheckboxGroup: React.FC<CheckboxGroupProps> = ({
  label, value = [], onChange, options, error, required, disabled, helpText, allowOther = false,
}) => {
  const [focusOther, setFocusOther] = useState(false);
  const toggle = (val: string) => {
    const current = Array.isArray(value) ? value : [];
    onChange(
      current.includes(val) ? current.filter((v) => v !== val) : [...current, val]
    );
  };

  const otherTicked = hasOther(value);
  // A note already saved with Other keeps showing it, even if the template has since turned the choice off.
  const showOther = allowOther || otherTicked;

  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-2">
        {label}{required && <span className="text-red-500 ml-1">*</span>}
      </label>
      <div className="space-y-2">
        {options.map((opt) => (
          <label key={opt.value} className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={Array.isArray(value) && value.includes(opt.value)}
              onChange={() => toggle(opt.value)}
              disabled={disabled}
              className="w-4 h-4 text-sky-600 border-gray-300 rounded focus:ring-sky-500"
            />
            <span className="text-sm text-gray-700">{opt.label}</span>
          </label>
        ))}
        {showOther && (
          <div>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={otherTicked}
                onChange={(e) => {
                  setFocusOther(e.target.checked);
                  onChange(toggleOtherInList(value, e.target.checked));
                }}
                disabled={disabled}
                className="w-4 h-4 text-sky-600 border-gray-300 rounded focus:ring-sky-500"
              />
              <span className="text-sm text-gray-700">{OTHER_OPTION_LABEL}</span>
            </label>
            {otherTicked && (
              <OtherTextInput
                fieldLabel={label}
                value={otherTextInList(value)}
                onChange={(text) => onChange(setOtherTextInList(value, text))}
                disabled={disabled}
                focusOnOpen={focusOther}
              />
            )}
          </div>
        )}
      </div>
      {helpText && <p className="text-xs text-gray-400 mt-1 italic">{helpText}</p>}
      {error && <p className="text-xs text-red-500 mt-1">{error}</p>}
    </div>
  );
};
