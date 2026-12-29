/**
 * The "Other (please specify)" choice of Multiple Choice, Check Boxes and Dropdown fields (client concern 11, 2026-12-27).
 *
 * How an answer is saved. A choice answer stays what it always was: one string (Multiple Choice, Dropdown) or a list of
 * strings (Check Boxes), kept under the field's own id. A person who picks "Other" and types a reason is saved as one
 * entry that reads `__other__:` followed by what they typed, for example `__other__:Sleeps poorly`. The choice and its
 * text therefore travel together, so they cannot drift apart when a note is autosaved, copied forward, versioned or
 * printed, and unticking "Other" removes the text with it. An older screen that does not know the marker still shows
 * the typed text instead of losing it.
 *
 * The same rule is written in Python in `backend/apps/clinical_templates/choice_answers.py` (the print and the printed
 * email attachment are built there); both have tests over the same cases, so change them together.
 *
 * Nothing here touches React, so it can be tested on its own.
 */
import type { FieldOption, FieldType, TemplateField } from '@/types/clinicalTemplate';

/** The field types that can carry the extra choice. */
export const OTHER_FIELD_TYPES: readonly FieldType[] = ['radio', 'checkbox_group', 'select'];

/** The extra choice, worded as in the client's request. */
export const OTHER_OPTION_LABEL = 'Other (please specify)';
/** Shown in the empty text box. */
export const OTHER_PLACEHOLDER = 'Please specify';

/** The stored marker of an Other answer. A template option can never be given this value (see `safeOptionValue`). */
export const OTHER_VALUE = '__other__';
export const OTHER_PREFIX = `${OTHER_VALUE}:`;

/** Multiple Choice, Check Boxes and Dropdown: the three fields whose answer is picked from the template's choices. */
export const isChoiceType = (type: FieldType | string): boolean => OTHER_FIELD_TYPES.includes(type as FieldType);

/** The extra choice exists on exactly those three types. */
export const supportsOther = isChoiceType;

/** True when the template asks for the extra choice on this field. A flag left on a field whose type was changed is ignored. */
export const allowsOther = (field: Pick<TemplateField, 'type' | 'allowOther'>): boolean =>
  supportsOther(field.type) && field.allowOther === true;

export const isOtherValue = (value: unknown): value is string =>
  typeof value === 'string' && (value === OTHER_VALUE || value.startsWith(OTHER_PREFIX));

export const makeOtherValue = (text: string): string => `${OTHER_PREFIX}${text}`;

/** What was typed after "Other", exactly as typed (not trimmed, so a space typed in the middle of a word survives). */
export const otherTextOf = (value: unknown): string => (isOtherValue(value) ? value.slice(OTHER_PREFIX.length) : '');

/** An Other answer as a reader sees it: "Other: Sleeps poorly", or only "Other" when nothing was typed. */
export const describeOther = (value: string): string => {
  const text = otherTextOf(value).trim();
  return text ? `Other: ${text}` : 'Other';
};

/** True when the answer holds an Other entry: the string itself, or one entry of a Check Boxes list. */
export const hasOther = (value: unknown): boolean =>
  Array.isArray(value) ? value.some(isOtherValue) : isOtherValue(value);

/**
 * True when "Other" is the whole answer and nothing was typed for it: the only case where a required choice field still
 * counts as unanswered. Other plus another choice, or Other with text, is an answer.
 */
export const isUnspecifiedOther = (value: unknown): boolean => {
  const entries: unknown[] = Array.isArray(value) ? value : [value];
  const others = entries.filter(isOtherValue);
  if (others.length === 0) return false;
  const answeredElsewhere = entries.some((entry) => !isOtherValue(entry) && entry !== '' && entry !== null && entry !== undefined);
  return !answeredElsewhere && others.every((entry) => otherTextOf(entry).trim() === '');
};

/** The text typed for Other in a Check Boxes answer ('' when none). */
export const otherTextInList = (value: unknown): string => {
  const entry = Array.isArray(value) ? value.find(isOtherValue) : undefined;
  return otherTextOf(entry);
};

/** Ticks or unticks Other in a Check Boxes answer. Unticking drops the typed text with it. */
export const toggleOtherInList = (value: unknown, on: boolean): string[] => {
  const list: string[] = Array.isArray(value) ? value.map(String) : [];
  const without = list.filter((entry) => !isOtherValue(entry));
  if (!on) return without;
  return list.some(isOtherValue) ? list : [...without, makeOtherValue('')];
};

/** Replaces the text of the Other entry of a Check Boxes answer, keeping its place in the list. */
export const setOtherTextInList = (value: unknown, text: string): string[] => {
  const list: string[] = Array.isArray(value) ? value.map(String) : [];
  return list.some(isOtherValue) ? list.map((entry) => (isOtherValue(entry) ? makeOtherValue(text) : entry)) : [...list, makeOtherValue(text)];
};

const labelOf = (options: FieldOption[] | undefined, value: string): string =>
  options?.find((option) => option.value === value)?.label ?? value;

/**
 * The answers of a choice field as readable text, in the order they were saved, Other last. A saved value that no longer
 * matches an option (the option was removed or renamed) is shown as saved rather than hidden.
 */
export const chosenAnswers = (field: Pick<TemplateField, 'options'>, value: unknown): string[] => {
  const entries: unknown[] = Array.isArray(value) ? value : value === undefined || value === null ? [] : [value];
  const chosen: string[] = [];
  let other: string | null = null;
  for (const entry of entries) {
    if (isOtherValue(entry)) {
      other = describeOther(entry);
    } else if (entry !== '' && entry !== null && entry !== undefined) {
      chosen.push(labelOf(field.options, String(entry)));
    }
  }
  return other === null ? chosen : [...chosen, other];
};

/** The answer of a Multiple Choice, Check Boxes or Dropdown field for a note on screen or on paper ('' when nothing is chosen). */
export const formatChoiceAnswer = (field: Pick<TemplateField, 'options'>, value: unknown): string =>
  chosenAnswers(field, value).join(', ');

/**
 * The value a new option gets from its label. A label that would produce the Other marker is kept apart from it, so a
 * template option can never be mistaken for the built-in choice.
 */
export const safeOptionValue = (label: string, fallback: string): string => {
  const slug = label.toLowerCase().replace(/\s+/g, '_') || fallback;
  return isOtherValue(slug) ? `option_${slug}` : slug;
};
