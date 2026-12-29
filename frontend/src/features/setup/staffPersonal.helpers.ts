/**
 * Rules for the personal details on the staff form (client concern 5, 2026-12-25).
 *
 * The staff form saves a date of birth, a middle name, a nickname and an address. The server refuses a date of
 * birth in the future or before the year 1900, and it limits the length of the three text fields. If the form does
 * not know those rules, a person who types `12/12/90` (the browser reads the year as 0090) gets a generic
 * "Request failed" message and no hint which field is wrong. These helpers hold the same rules so the form can say
 * what is wrong beside the field before anything is sent, and can show the server's own words if it refuses anyway.
 *
 * Pure functions, no React, so they can be tested without a browser.
 */

/** The server refuses a date of birth before this year (`validate_date_of_birth` in the accounts serializer). */
export const DATE_OF_BIRTH_EARLIEST_YEAR = 1900;

export const DATE_OF_BIRTH_MESSAGES = {
  invalid: 'Enter a valid date of birth',
  future: 'Date of birth cannot be in the future',
  tooEarly: `Date of birth must be ${DATE_OF_BIRTH_EARLIEST_YEAR} or later. Enter the full four-digit year, for example 1990.`,
} as const;

/** How long each free-text personal field may be. The same limits as the User model, so a long entry can't be refused. */
export const PERSONAL_FIELD_MAX_LENGTH = { middle_name: 100, nickname: 100, address: 500 } as const;

const pad = (value: number, width: number): string => String(value).padStart(width, '0');

/** Today as YYYY-MM-DD in the person's own time zone (not UTC, which can be a day behind or ahead). */
export const todayLocalIso = (now: Date = new Date()): string =>
  `${pad(now.getFullYear(), 4)}-${pad(now.getMonth() + 1, 2)}-${pad(now.getDate(), 2)}`;

type DateParts = { year: number; month: number; day: number };

const isLeapYear = (year: number): boolean => (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;

const daysInMonth = (year: number, month: number): number =>
  [31, isLeapYear(year) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];

/**
 * Reads a date input's value (YYYY-MM-DD). The year may have more than four digits because the browser's date
 * control allows them. Done by hand rather than with `new Date`, which turns the years 0 to 99 into 1900 to 1999.
 */
const parseIsoDate = (value: string): DateParts | null => {
  const match = /^(\d{4,6})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const parts = { year: Number(match[1]), month: Number(match[2]), day: Number(match[3]) };
  if (parts.month < 1 || parts.month > 12) return null;
  if (parts.day < 1 || parts.day > daysInMonth(parts.year, parts.month)) return null;
  return parts;
};

const dayNumber = ({ year, month, day }: DateParts): number => year * 10000 + month * 100 + day;

/**
 * What is wrong with a date of birth typed into the staff form, or '' when it is fine.
 * The date is optional: an empty value means "no date" and is fine. `value` is the date control's own value.
 */
export const dateOfBirthError = (value: string | null | undefined, today: string = todayLocalIso()): string => {
  const text = (value ?? '').trim();
  if (!text) return '';

  const date = parseIsoDate(text);
  if (!date) return DATE_OF_BIRTH_MESSAGES.invalid;
  if (date.year < DATE_OF_BIRTH_EARLIEST_YEAR) return DATE_OF_BIRTH_MESSAGES.tooEarly;

  const now = parseIsoDate(today);
  if (now && dayNumber(date) > dayNumber(now)) return DATE_OF_BIRTH_MESSAGES.future;
  return '';
};

// ── What the server said ────────────────────────────────────────────────────────────────────────────────────────
// A refused save comes back as { "date_of_birth": ["Enter a valid date of birth."] } (one list per field) or as
// { "detail": "..." }. Without these, the form shows the browser's "Request failed with status code 400".

const isErrorBody = (data: unknown): data is Record<string, unknown> =>
  typeof data === 'object' && data !== null && !Array.isArray(data);

const firstText = (value: unknown): string => {
  const first = Array.isArray(value) ? value[0] : value;
  return typeof first === 'string' ? first.trim() : '';
};

/** The server's first message for one field, or '' when it said nothing about that field. */
export const serverFieldMessage = (data: unknown, field: string): string =>
  isErrorBody(data) ? firstText(data[field]) : '';

const FIELD_NAMES: Record<string, string> = {
  title: 'Title',
  first_name: 'First name',
  last_name: 'Last name',
  middle_name: 'Middle name',
  nickname: 'Nickname',
  gender: 'Gender',
  date_of_birth: 'Date of birth',
  address: 'Address',
  position: 'Position',
  license_number: 'License number',
};

const readableField = (field: string): string =>
  FIELD_NAMES[field] ?? field.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase());

/** Messages that are about the whole request, so they are shown without a field name in front. */
const WHOLE_REQUEST_KEYS = new Set(['detail', 'message', 'non_field_errors']);

/**
 * The first message in a refused save, with the field's name in front ("Address: Ensure this field has no more than
 * 500 characters."), or '' when the body holds none. Used only when no field of the form claims the error.
 */
export const firstServerMessage = (data: unknown): string => {
  if (!isErrorBody(data)) return '';
  for (const [field, value] of Object.entries(data)) {
    const text = firstText(value);
    if (!text) continue;
    return WHOLE_REQUEST_KEYS.has(field) ? text : `${readableField(field)}: ${text}`;
  }
  return '';
};
