import React, { useEffect, useLayoutEffect, useRef } from 'react';
import { OTHER_PLACEHOLDER } from '../otherOption.helpers';

// A layout effect only matters in a browser, and React warns when one runs while a page is rendered to a string.
const useBrowserLayoutEffect = typeof window === 'undefined' ? useEffect : useLayoutEffect;

interface OtherTextInputProps {
  /** The field's label, so a screen reader hears which question the box answers. */
  fieldLabel: string;
  value: string;
  onChange: (text: string) => void;
  /** A note that is only being read or printed: the text is shown as plain wrapped text, not as a box that could cut it off. */
  disabled?: boolean;
  /** Move the cursor into the box as it opens. Set only when the person has just picked Other, never for a saved note. */
  focusOnOpen?: boolean;
  /** Choice lists indent the box under their "Other" row; a Dropdown puts it full width under the list. */
  indent?: boolean;
}

/** The text box that opens under "Other (please specify)" while that choice is picked. */
export const OtherTextInput: React.FC<OtherTextInputProps> = ({
  fieldLabel,
  value,
  onChange,
  disabled = false,
  focusOnOpen = false,
  indent = true,
}) => {
  const box = useRef<HTMLTextAreaElement>(null);

  // One line to start with, growing with what is typed, so a longer answer is never hidden behind a scroll.
  useBrowserLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);

  useEffect(() => {
    if (focusOnOpen) box.current?.focus();
  }, [focusOnOpen]);

  const spacing = indent ? 'ml-6 mt-1.5' : 'mt-1.5';

  if (disabled) {
    return value.trim() ? (
      <div data-other-text className={`${spacing} text-sm text-gray-800 whitespace-pre-wrap break-words`}>
        {value}
      </div>
    ) : null;
  }

  return (
    <textarea
      ref={box}
      data-other-text
      rows={1}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={OTHER_PLACEHOLDER}
      aria-label={`${OTHER_PLACEHOLDER}: ${fieldLabel}`}
      className={`${spacing} ${indent ? 'w-[calc(100%-1.5rem)]' : 'w-full'} resize-none overflow-hidden text-sm border border-gray-300 rounded-lg px-3 py-1.5 focus:outline-none focus:ring-2 focus:ring-sky-500`}
    />
  );
};
