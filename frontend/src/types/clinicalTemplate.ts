import type { EditAccess } from '@/features/record-editing/record-editing.types';
export type FieldType =
  | 'section_header'
  | 'heading'
  | 'text'
  | 'textarea'
  | 'number'
  | 'date'
  | 'datetime'
  | 'select'
  | 'checkbox'
  | 'checkbox_group'
  | 'radio'
  | 'scale'
  | 'chart'
  | 'rich_text'
  | 'tags';

export type ChartType = 'body' | 'head' | 'hand' | 'feet' | 'back';

export interface FieldOption {
  value: string;
  label: string;
}

export interface ClinicalTemplate {
  id: number;
  clinic: number | null;
  created_by: number | null;
  created_by_name: string;
  name: string;
  description: string;
  category: 'INITIAL' | 'FOLLOW_UP' | 'PROGRESS' | 'DISCHARGE' | 'SOAP' | 'CUSTOM';
  discipline: string;
  clinic_branch: number | null;
  clinic_branch_name: string | null;
  structure: TemplateStructure;
  version: number;
  parent_template: number | null;
  is_active: boolean;
  is_archived: boolean;
  is_latest_version: boolean;
  is_system_template?: boolean;
  created_at: string;
  updated_at: string;
}

export interface TemplateField {
  id: string;
  type: FieldType;
  label: string;
  placeholder?: string;
  required?: boolean;
  helpText?: string;
  min?: number;
  max?: number;
  rows?: number;
  options?: FieldOption[];
  /**
   * Multiple Choice, Check Boxes and Dropdown only: adds a last choice, "Other (please specify)", that opens a text box
   * when picked (client concern 11, 2026-12-27). Left out of the saved template when off.
   */
  allowOther?: boolean;
  fields?: TemplateField[];
  defaultValue?: any;
  chartType?: ChartType;
  mirrored?: boolean;
}

export interface TemplateSection {
  id: string;
  title: string;
  description?: string;
  order: number;
  fields: TemplateField[];
}

export interface TemplateStructure {
  version: string;
  sections: TemplateSection[];
}

export interface ClinicalNote {
  id: number;
  patient: number;
  patient_name: string;
  practitioner: number;
  practitioner_name: string;
  practitioner_avatar: string | null;
  created_by?: number | null;
  created_by_name?: string | null;
  created_by_avatar?: string | null;
  created_by_title?: string | null;
  created_by_email?: string | null;
  created_by_phone?: string | null;
  created_by_clinic_name?: string | null;
  appointment: number | null;
  appointment_date?: string | null;
  appointment_time?: string | null;
  appointment_service?: string | null;
  appointment_practitioner?: string | null;
  patient_case?: number | null;
  patient_case_id?: number | null;
  clinic: number;
  template: number | null;
  template_name: string | null;
  template_version: number | null;
  date: string;
  note_type: string;
  status: 'drafted' | 'finalized';
  signed_at: string | null;
  last_autosave: string | null;
  version_number?: number;
  amendment_reason?: string;
  decrypted_content: Record<string, any> | null;
  /** Stroke JSON for each chart field: { [fieldId]: { chart_type, doodle_data } } */
  chart_annotation_data: Record<string, { chart_type: string; doodle_data: Record<string, unknown>[] }> | null;
  created_at: string;
  updated_at: string;
  updated_by_name?: string;
  /** Who may edit this note now, and why (client concern 12). Absent on payloads from an older server. */
  edit_access?: EditAccess;
}

export interface CreateClinicalNoteData {
  patient: number;
  practitioner?: number;
  appointment: number;
  template: number;
  date: string;
  content: Record<string, any>;
  status?: 'drafted' | 'finalized';
  patient_case?: number;
  amendment_reason?: string;
}