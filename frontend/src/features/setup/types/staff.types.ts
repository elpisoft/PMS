import type { DutyDay, DutySchedule, PractitionerAvailability } from '@/features/clinics/clinic.api';
import type { UserRole } from '@/types/auth';

export type TitleType = 'Mr' | 'Ms' | 'Mrs' | 'Miss' | 'Dr' | 'Prof' | 'Assoc Prof';

export type DisciplineType = 
  | 'OCCUPATIONAL_THERAPY'
  | 'SPEECH_LANGUAGE_PATHOLOGIST'
  | 'PHYSICAL_THERAPY'
  | 'OSTEOPATHY'
  | 'DENTISTRY'
  | 'MD_GENERAL_PRACTITIONER';

export type GenderType = 'Male' | 'Female' | 'Other' | 'Prefer not to say';

export interface StaffMember {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  middle_name?: string;
  nickname?: string;
  /** Empty string = not chosen. */
  title?: TitleType | '';
  /** Primary role — backward compat; use `roles` for multi-role checks. */
  role: 'STAFF' | 'PRACTITIONER' | 'OWNER' | 'BRANCH_MANAGER' | 'FINANCE' | 'READ_ONLY';
  /** All assigned roles (multi-role). */
  roles: UserRole[];
  phone: string;
  avatar: string | null;
  is_active: boolean;
  clinic: number;
  clinic_branch?: number | null;
  clinic_branch_name?: string | null;
  created_at: string;
  password_changed: boolean;
  permission_group?: number | null;
  permission_group_name?: string | null;
  manager_branches?: any[];
  /** Owner's view of a Branch Manager: branches picked for Diary access outside their own. */
  extra_diary_branches?: Array<{ id: number; name: string }>;
  manager_branches_ids?: any[];

  // Additional staff fields
  position?: string;
  /**
   * The clinic's discipline code. Built-in codes are `DisciplineType`; a clinic can add its own, so any string is valid.
   * Practitioners only: everyone else has none.
   */
  discipline?: string;
  /** Optional, separate from the discipline (for example "Orthopaedics" under Medical Doctor). Practitioners only. */
  specialization?: string;
  /** ISO date (YYYY-MM-DD). The server sends null when none is set, and omits it for colleagues who may not see it. */
  date_of_birth?: string | null;
  /** Empty string = not chosen. */
  gender?: GenderType | '';
  address?: string;

  // Multi-branch assignments (for PRACTITIONER and staff)
  branch_assignments?: BranchAssignment[];
  assigned_branch_ids?: number[];
  practitioner_id?: number | null;

  // Availability (for PRACTITIONER and STAFF roles)
  availability?: PractitionerAvailability;
  duty_days?: DutyDay[];
  lunch_start_time?: string;
  lunch_end_time?: string;
  duty_schedule?: DutySchedule | null;
}

/** One clash between two clinics' hours, as returned in a 400 response (`schedule_conflicts`). */
export interface ScheduleConflict {
  day: DutyDay;
  branch_id: number | null;
  branch_name: string | null;
  start: string;
  end: string;
  other_branch_id: number | null;
  other_branch_name: string | null;
  other_start: string;
  other_end: string;
}

/** An upcoming appointment that would fall outside the new working hours (no patient details). */
export interface AffectedAppointment {
  id: number;
  date: string;
  start_time: string;
  end_time: string;
  branch_id: number | null;
  branch_name: string | null;
}

/** The 409 `SCHEDULE_AFFECTS_APPOINTMENTS` response: nothing was saved, the user must confirm. */
export interface ScheduleImpact {
  detail: string;
  affected_count: number;
  affected_appointments: AffectedAppointment[];
}

/** A practitioner account that has the same first and last name as the one being created. */
export interface PractitionerMatch {
  id: number;
  name: string;
  email: string;
  clinics: string[];
}

export interface BranchAssignment {
  id?: number;
  branch_id: number;
  branch_name?: string;
  is_active: boolean;
  duty_days?: DutyDay[];
  duty_start_time?: string;
  duty_end_time?: string;
  lunch_start_time?: string;
  lunch_end_time?: string;
  duty_schedule?: DutySchedule | null;
}

export interface UserLookupResult {
  found: boolean;
  user?: {
    id: number;
    email: string;
    name: string;
    first_name: string;
    last_name: string;
    phone: string;
    roles: UserRole[];
    is_practitioner: boolean;
    practitioner_id?: number | null;
    license_number?: string;
    specialization?: string;
    discipline?: string;
    assigned_branches: BranchAssignment[];
    assigned_branch_ids: number[];
  };
}

export interface AssignBranchData {
  branch_id: number;
  duty_days?: DutyDay[];
  duty_start_time?: string;
  duty_end_time?: string;
  lunch_start_time?: string;
  lunch_end_time?: string;
  duty_schedule?: DutySchedule | null;
}

export interface CreateStaffData {
  email: string;
  first_name: string;
  last_name: string;
  middle_name?: string;
  nickname?: string;
  /** Empty string = not chosen. */
  title?: TitleType | '';
  /** All assigned clinical roles (multi-select). */
  roles: ('BRANCH_MANAGER' | 'PRACTITIONER' | 'STAFF' | 'FINANCE' | 'OWNER' | 'READ_ONLY')[];
  phone: string;
  position?: string;
  discipline?: string;
  /** Optional specialty (max 200), sent for practitioners only. Blank clears it. */
  specialization?: string;
  /** ISO date (YYYY-MM-DD). The server sends null when none is set, and omits it for colleagues who may not see it. */
  date_of_birth?: string | null;
  /** Empty string = not chosen. */
  gender?: GenderType | '';
  address?: string;
  clinic_branch?: number | null;
  /** List of branch IDs to assign (used for Branch Manager multi-branch scope). */
  branch_ids?: number[];
  /** Owner only: other branches whose Diary this Branch Manager may open (level set by the permission group). */
  extra_diary_branch_ids?: number[];
  /** Frontdesk / Finance only: every clinic the user works at (the first is the home clinic). */
  work_branch_ids?: number[];

  // Legacy single-block availability (PRACTITIONER only, kept for compat)
  duty_start_time?: string;
  duty_end_time?: string;
  // Shared availability fields (both STAFF and PRACTITIONER)
  duty_days?: DutyDay[];
  lunch_start_time?: string;
  lunch_end_time?: string;
  /** Split-shift schedule — when provided, overrides duty_start/end_time */
  duty_schedule?: DutySchedule | null;
}

export interface StaffFormErrors {
  first_name?: string;
  last_name?: string;
  title?: string;
  position?: string;
  discipline?: string;
  specialization?: string;
  email?: string;
  phone?: string;
  date_of_birth?: string;
  clinic_branch?: string;
  general?: string;
  duty_days?: string;
  duty_schedule?: string;
  lunch_start_time?: string;
  lunch_end_time?: string;
}

// Title options for dropdown
export const TITLE_OPTIONS: { value: TitleType; label: string }[] = [
  { value: 'Mr', label: 'Mr.' },
  { value: 'Ms', label: 'Ms.' },
  { value: 'Mrs', label: 'Mrs.' },
  { value: 'Miss', label: 'Miss' },
  { value: 'Dr', label: 'Dr.' },
  { value: 'Prof', label: 'Prof.' },
  { value: 'Assoc Prof', label: 'Assoc. Prof.' },
];

// Discipline options for dropdown
export const DISCIPLINE_OPTIONS: { value: DisciplineType; label: string }[] = [
  { value: 'OCCUPATIONAL_THERAPY', label: 'Occupational Therapy' },
  { value: 'SPEECH_LANGUAGE_PATHOLOGIST', label: 'Speech Language Pathologist' },
  { value: 'PHYSICAL_THERAPY', label: 'Physical Therapy' },
  { value: 'OSTEOPATHY', label: 'Osteopathy' },
  { value: 'DENTISTRY', label: 'Dentistry' },
  { value: 'MD_GENERAL_PRACTITIONER', label: 'MD: General Practitioner' },
];

// Gender options for dropdown
export const GENDER_OPTIONS: { value: GenderType; label: string }[] = [
  { value: 'Male', label: 'Male' },
  { value: 'Female', label: 'Female' },
  { value: 'Other', label: 'Other' },
  { value: 'Prefer not to say', label: 'Prefer not to say' },
];

// ── Practitioner Role Removal Impact ─────────────────────────────────────────

export interface PractitionerRoleImpact {
  practitioner_id: number | null;
  future_appointments: number;
  future_blockouts: number;
  future_calendar_events: number;
  has_impact: boolean;
}