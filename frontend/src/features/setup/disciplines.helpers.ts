/**
 * Showing and choosing a discipline (client concerns 4 and 6, 2026-12-24 and 2026-12-25).
 *
 * A discipline belongs to practitioners. The staff form must keep the one that was chosen, or stay blank; it must never
 * fall back to the first item of a list, which is how "Occupational Therapy" kept appearing.
 *
 * A clinic's own disciplines are kept on the server (`/clinic-disciplines/`), shared by all of its branches, so every
 * computer shows the same names. Superseded (2026-12-25): until then they lived only in the browser that created them
 * (local storage), and another computer had to guess a name from the code.
 */
import { DISCIPLINE_OPTIONS } from './types/staff.types';
import type { DisciplineRow } from '@/features/clinics/discipline.api';

export type DisciplineChoice = { value: string; label: string; isCustom?: boolean; isActive?: boolean };

/** The server stores a discipline in a column of this many characters. A longer one is refused. */
export const DISCIPLINE_MAX_LENGTH = 50;

/** The specialty (`Practitioner.specialization`) is optional and separate from the discipline; the column holds this many. */
export const SPECIALTY_MAX_LENGTH = 200;

/** Shown in the form and returned by the server when a practitioner has no discipline. */
export const DISCIPLINE_REQUIRED_MESSAGE = 'Select a discipline';

/** What the table shows for someone with no discipline. */
export const NO_DISCIPLINE = '—';

/** "SPORTS_MEDICINE" becomes "Sports Medicine". */
const readable = (code: string): string =>
  code
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');

/**
 * A readable name for a saved discipline code, or '' when there is none.
 * Built-in codes use their fixed name. A clinic's own code uses the name the clinic gave it (pass `known`, the clinic's
 * full list), and a code nobody knows is shown in title case, never as the raw code.
 */
export const disciplineLabel = (code?: string | null, known: DisciplineChoice[] = []): string => {
  const value = (code ?? '').trim();
  if (!value) return '';
  const match = [...DISCIPLINE_OPTIONS, ...known].find(option => option.value === value);
  return match ? match.label : readable(value);
};

/**
 * The choices for a discipline list, with the saved discipline included even if it is hidden or this computer has not
 * loaded the clinic's list yet. Without this, a select showing a value that has no matching option falls back to its
 * first option. `known` gives the clinic's own name for it when there is one.
 */
export const withCurrentDiscipline = (
  options: DisciplineChoice[],
  current?: string | null,
  known: DisciplineChoice[] = [],
): DisciplineChoice[] => {
  const value = (current ?? '').trim();
  if (!value || options.some(option => option.value === value)) return options;
  return [...options, { value, label: disciplineLabel(value, known), isCustom: true }];
};

/**
 * The code a new discipline gets from the name typed for it: "Sports Medicine" becomes "SPORTS_MEDICINE".
 * Returns '' when the name has no letters or numbers to build a code from. The server makes the same code.
 */
export const disciplineCodeFor = (name: string): string =>
  name
    .trim()
    .toUpperCase()
    .replace(/\s+/g, '_')
    .replace(/[^A-Z0-9_]/g, '')
    .slice(0, DISCIPLINE_MAX_LENGTH);

/** The name with its spaces tidied: "  Sports   Medicine " becomes "Sports Medicine". */
export const cleanDisciplineName = (name: string): string => name.split(/\s+/).filter(Boolean).join(' ');

/** Why this name cannot be added, or null when it can. The server checks the same things. */
export const disciplineNameProblem = (name: string): string | null => {
  const clean = cleanDisciplineName(name);
  if (!clean) return 'Enter a discipline name.';
  if (clean.length > DISCIPLINE_MAX_LENGTH) return `Use ${DISCIPLINE_MAX_LENGTH} characters or fewer.`;
  if (!disciplineCodeFor(clean)) return 'Use letters or numbers in the name.';
  return null;
};

/**
 * The discipline already in the list under this name (by name, ignoring capitals, or by the code it would get), so
 * typing "physical therapy" selects the existing one instead of trying to add a copy.
 */
export const findExistingDiscipline = (
  name: string,
  choices: DisciplineChoice[],
): DisciplineChoice | undefined => {
  const clean = cleanDisciplineName(name);
  if (!clean) return undefined;
  const code = disciplineCodeFor(clean);
  return choices.find(choice => choice.value === code || choice.label.toLowerCase() === clean.toLowerCase());
};

/** What to do with a name typed under "Can't find your discipline? Create one." */
export type NewDisciplinePlan =
  | { kind: 'refuse'; message: string }
  | { kind: 'use-existing'; choice: DisciplineChoice }
  | { kind: 'create'; name: string };

/**
 * Refuse the name (with the reason), use the discipline that is already in the list under that name, or add it as a new
 * one. `known` is the clinic's whole list, hidden disciplines too, so a hidden one is not added a second time.
 */
export const planNewDiscipline = (name: string, known: DisciplineChoice[]): NewDisciplinePlan => {
  const problem = disciplineNameProblem(name);
  if (problem) return { kind: 'refuse', message: problem };

  const existing = findExistingDiscipline(name, known);
  if (existing) {
    if (existing.isActive === false) {
      return {
        kind: 'refuse',
        message: `"${existing.label}" already exists but is hidden. Show it again in Manage > Clinical > Disciplines.`,
      };
    }
    return { kind: 'use-existing', choice: existing };
  }
  return { kind: 'create', name: cleanDisciplineName(name) };
};

export const rowToChoice = (row: DisciplineRow): DisciplineChoice => ({
  value: row.value,
  label: row.label,
  isCustom: row.is_custom,
  isActive: row.is_active,
});

/** What a screen may offer for a NEW choice: the six built-in disciplines and the clinic's own that are not hidden. */
export const offeredChoices = (rows: DisciplineRow[]): DisciplineChoice[] =>
  rows.filter(row => row.is_active).map(rowToChoice);

/** Every name the clinic has given, hidden ones too, so a saved discipline always reads as the clinic wrote it. */
export const knownChoices = (rows: DisciplineRow[]): DisciplineChoice[] => rows.map(rowToChoice);

/** The server's reason for refusing a change to the list ("... is already in the list."), or ''. */
export const disciplineServerMessage = (data: unknown): string => {
  if (typeof data === 'string') return data;
  if (!data || typeof data !== 'object') return '';
  const body = data as Record<string, unknown>;
  for (const key of ['label', 'detail', 'is_active', 'message']) {
    const value = body[key];
    if (typeof value === 'string' && value) return value;
    if (Array.isArray(value) && typeof value[0] === 'string' && value[0]) return value[0];
  }
  return '';
};

/** "2 practitioners, 1 service", or "Not used yet". */
export const usageSummary = (row: Pick<DisciplineRow, 'practitioner_count' | 'service_count'>): string => {
  const parts: string[] = [];
  if (row.practitioner_count) parts.push(`${row.practitioner_count} practitioner${row.practitioner_count === 1 ? '' : 's'}`);
  if (row.service_count) parts.push(`${row.service_count} service${row.service_count === 1 ? '' : 's'}`);
  return parts.length ? parts.join(', ') : 'Not used yet';
};
