import type { DutyDay, DutySchedule } from '@/features/clinics/clinic.api';

export interface PortalAvailability {
  duty_days: DutyDay[];
  duty_start_time: string;
  duty_end_time: string;
  lunch_start_time: string;
  lunch_end_time: string;
  duty_schedule?: DutySchedule | null; // split-shift support
}

export interface PortalBranch {
  id:              number;
  name:            string;
  address:         string;
  city:            string;
  province:        string;
  phone:           string;
  email:           string;
  is_main_branch:  boolean;
  latitude?:       string | null;
  longitude?:      string | null;
  custom_location?: string;
}

export interface PortalPractitioner {
  id:             number | null;
  full_name:      string;
  title?:         string | null;
  specialization: string;
  position?:      string | null;
  occupation:     string;
  discipline?:    string | null;
  /** The clinic's own name for the discipline (the server resolves it, so a discipline the clinic added reads correctly). */
  discipline_label?: string | null;
  bio:            string;
  avatar_url:     string | null;
  branch_id?:     number | null;
  availability?:  PortalAvailability;
  services?:      Array<{ id: number; name: string }>; // assigned services
}

export interface PortalService {
  id:               number;
  name:             string;
  description:      string;
  duration_minutes: number;
  price:            string;
  image_url:        string | null;
  is_active:        boolean;
  sort_order:       number;
  category:         number | null;
  category_name:    string | null;
  color_hex:        string;
  discipline:       string | null; // matches practitioner.discipline for filtering
  /** The clinic's own name for the discipline, resolved by the server. */
  discipline_label?: string | null;
}

export interface PortalCategory {
  id:          number | null;
  name:        string;
  description: string;
  services:    PortalService[];
}

export interface PortalData {
  token:          string;
  heading:        string;
  description:    string;
  clinic_name:    string;
  clinic_logo:    string | null;
  clinic_address: string;
  clinic_phone:   string;
  clinic_email:   string;
  branches:       PortalBranch[];
  categories:     PortalCategory[];
  practitioners:  PortalPractitioner[];
  has_clinic_consent_form: boolean;
}

export interface BookingPayload {
  service:                number;
  branch?:                number | null;
  practitioner?:          number | null;
  consent_id?:            number;
  data_privacy_document_id?: number;
  clinic_consent_document_id?: number;
  patient_first_name:     string;
  patient_last_name:      string;
  patient_email:          string;
  patient_phone:          string;
  patient_date_of_birth:  string;
  notes:                  string;
  appointment_date:       string;
  appointment_time:       string;
  is_returning_patient?:  boolean;
  patient_emergency_contact_name?: string;
  patient_emergency_contact_phone?: string;
  patient_address_street?: string;
  patient_address_barangay?: string;
  patient_address_city?: string;
  patient_address_province?: string;
}

export interface BookingConfirmation {
  id:                          number;
  patient_id?:                 number | null;
  reference_number:            string;
  status:                      string;
  patient_first_name:          string;
  patient_last_name:           string;
  patient_email:               string;
  patient_phone:               string;
  appointment_date:            string;
  appointment_time:            string;
  notes:                       string;
  service_name:                string;
  service_duration:            number;
  service_price:               string;
  practitioner_name:           string | null;
  practitioner_specialization: string | null;
  clinic_name:                 string;
  branch_name:                 string | null;
  created_at:                  string;
}

export interface PortalConsentPayload {
  full_name: string;
  email: string;
  consent_text: string;
  signature: string;
}

export interface PortalConsentResponse {
  id: number;
  full_name: string;
  email: string;
  consent_text: string;
  signature: string;
  created_at: string;
  document_id?: number;
}

export interface SlotsResponse {
  date:  string;
  slots: string[];
}