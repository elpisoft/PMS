/**
 * A number or Yes / No; for a choice item whose options have ids, the chosen option's id; for a tick-box question the
 * ticked ids; `NOT_APPLICABLE` when a numeric question's "does not apply" box is ticked.
 */
export type AnswerValue = number | boolean | string | string[];
export type Answers = Record<string, AnswerValue>;

export type ItemType = 'single_choice' | 'multi_choice' | 'yes_no' | 'numeric' | 'nrs' | 'slider' | 'text';

export const NOT_APPLICABLE = 'not_applicable';

export interface OutcomeItem {
  id: string;
  type: ItemType;
  /** The instrument's own heading for the question, shown above it. */
  title?: string;
  /** The instrument's own lead-in to a group of questions, shown above each of them. */
  lead?: string;
  prompt: string;
  required?: boolean;
  /** Text of a numeric or single-choice question's "does not apply" box, such as "not working" or "N/A". */
  not_applicable?: string;
  /**
   * With an `id` on every option, the id is the answer and several options may score the same `value`.
   * `group` is the instrument's own heading the option is shown under (VISA question 8: parts A, B and C).
   */
  options?: { id?: string; value: number; label: string; group?: string }[];
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  anchors?: { min?: string; max?: string; mid?: string };
}

export type ScoreDirection = 'higher_worse' | 'higher_better';

/** One condition of a result band: `score` is "total" or a subscale id. */
export interface BandCondition { score: string; min?: number; max?: number; above?: number; below?: number }

export interface OutcomeDefinition {
  id: number;
  code: string;
  version: string;
  name: string;
  abbreviation: string;
  category: string;
  group: string;
  group_label: string;
  subgroup_label: string;
  most_used_rank: number | null;
  /** Another name the measure goes by, so a search finds it. */
  also_known_as: string;
  language: string;
  licence_category: string;
  definition: {
    description?: string;
    instructions?: string;
    items: OutcomeItem[];
    scoring: {
      method: string;
      direction?: ScoreDirection;
      range?: [number, number];
      items?: string[];
      reverse_items?: string[];
      missing?: { max_missing: number; rule: string };
      /** The total has no score while any subscale has none. */
      total_needs_subscales?: boolean;
      /** The total is the sum of the subscale scores. */
      total_from_subscales?: boolean;
      /** What the main score is called, for an instrument that reports separate scores. */
      total_name?: string;
      /** Multipliers for some items (a function item counting half). */
      weights?: Record<string, number>;
      /** A subscale may set its own missing-answer rule. */
      subscales?: { id: string; name: string; method?: string; items: string[]; missing?: { max_missing: number; rule: string } }[];
    };
    interpretation?: { label: string; bands: { label: string; when: BandCondition[] }[] } | null;
  };
  /** A clinic's own measure from the builder. */
  is_custom: boolean;
  /** Whether this user may change or delete it. */
  can_manage: boolean;
}

/** One library measure as the Read me window reads it. */
export interface LibraryMeasure extends OutcomeDefinition {
  /** What a built-in measure is for, with the source it was written from. Null for a clinic's own measure. */
  purpose: { text: string; source: string; url: string | null } | null;
}

/** What the builder sends. The server assigns the code, version and score ranges and validates everything. */
export interface CustomMeasurePayload {
  confirm_rights: boolean;
  name: string;
  abbreviation: string;
  description: string;
  instructions: string;
  items: Record<string, unknown>[];
  scoring: Record<string, unknown>;
  interpretation: Record<string, unknown> | null;
}

export interface ScoreGroup {
  score: number | null;
  valid: boolean;
  answered: number;
  missing: number;
  /** Missing answers were filled with the average of the others (older results do not say). */
  prorated?: boolean;
  /** Missing answers were left out and the score uses the answered ones alone. */
  answered_only?: boolean;
  range?: [number, number] | null;
  name?: string;
}

export interface AssessmentScores {
  method: string;
  direction?: ScoreDirection | null;
  total: ScoreGroup | null;
  subscales: Record<string, ScoreGroup>;
  /** The result band saved with this result. Absent when the measure has none, or on results saved before bands. */
  interpretation?: { label: string; band: string | null };
}

export interface OutcomeAssessment {
  id: number;
  patient: number;
  patient_case: number | null;
  appointment: number | null;
  definition: number;
  code: string;
  version: string;
  measure_name: string;
  abbreviation: string;
  assessed_on: string;
  scores: AssessmentScores;
  status: 'COMPLETED' | 'VOIDED';
  void_reason: string;
  completed_at: string;
  created_by_name: string;
  voided_at: string | null;
  voided_by_name: string;
}

export interface OutcomeAssessmentDetail extends OutcomeAssessment {
  answers: Answers;
  items: OutcomeItem[];
}

/** `available`: it can be switched on. The other two are approved measures that are listed but not built. */
export type Availability = 'available' | 'not_available' | 'awaiting_permission';

export interface LibraryEntry {
  /** Null while the measure is not built. */
  id: number | null;
  code: string;
  version: string;
  name: string;
  abbreviation: string;
  category: string;
  group: string;
  group_label: string;
  subgroup_label: string;
  most_used_rank: number | null;
  description: string;
  licence_category: string;
  availability: Availability;
  availability_note: string;
  question_count: number | null;
  score_range: [number, number] | null;
  also_known_as: string;
  is_custom: boolean;
  /** The user may edit or delete it (custom measures only). */
  can_manage: boolean;
}

export interface TrendPoint {
  id: number;
  assessed_on: string;
  completed_at: string;
  version: string;
  score: number;
  subscales: Record<string, number | null>;
  scoring_key: string;
}

export interface TrendResponse {
  points: TrendPoint[];
  measure: {
    name: string;
    abbreviation: string;
    direction: ScoreDirection | null;
    range: [number, number] | null;
    subscale_names: Record<string, string>;
  } | null;
}
