import axios from 'axios';
import type {
  PortalData,
  BookingPayload,
  BookingConfirmation,
  PortalConsentPayload,
  PortalConsentResponse,
} from './types/portal';

const BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api';

const publicApi = axios.create({ baseURL: BASE });

export interface ClinicConsentFormData {
  id: number;
  title: string;
  header_content: string;
  body_content: string;
  /** TEXT shows the typed text; PDF shows the clinic's uploaded file. */
  content_type: 'TEXT' | 'PDF';
  is_active: boolean;
  clinic_name: string;
  file_id: number | null;
  file_name: string | null;
  file_size: number | null;
}

export interface ClinicConsentDocumentPayload {
  title: string;
  header_snapshot: string;
  body_snapshot: string;
  signature: string;
  consent_version: string;
  /** The PDF the patient viewed (PDF forms only); the server records exactly this file. */
  consent_file_id?: number | null;
  signer_full_name: string;
  signer_email: string;
}

export interface ClinicConsentDocumentResponse {
  id: number;
  title: string;
  header_snapshot: string;
  body_snapshot: string;
  signature: string;
  signed_at: string;
  consent_version: string;
  signer_full_name: string;
  signer_email: string;
  created_at: string;
}

export const fetchPortal = async (token: string): Promise<PortalData> => {
  const res = await publicApi.get<PortalData>(`/public/portal/${token}/`);
  return res.data;
};

export const fetchAvailableSlots = async (
  token:          string,
  serviceId:      number,
  date:           string,
  practitionerId?: number | null,
): Promise<{ date: string; slots: string[] }> => {
  const params: Record<string, string | number> = {
    service: serviceId,
    date,
  };
  if (practitionerId != null) {
    params.practitioner = practitionerId;
  }
  const res = await publicApi.get(`/public/portal/${token}/slots/`, { params });
  return res.data;
};

export const submitBooking = async (
  token:   string,
  payload: BookingPayload,
): Promise<BookingConfirmation> => {
  const res = await publicApi.post<BookingConfirmation>(
    `/public/portal/${token}/book/`,
    payload,
  );
  return res.data;
};

export const createPortalConsent = async (
  token: string,
  payload: PortalConsentPayload,
): Promise<PortalConsentResponse> => {
  const res = await publicApi.post<PortalConsentResponse>(
    `/public/portal/${token}/consent/`,
    payload,
  );
  return res.data;
};

export const fetchActiveClinicConsent = async (
  token: string,
): Promise<ClinicConsentFormData | null> => {
  try {
    const res = await publicApi.get<ClinicConsentFormData>(
      `/public/portal/${token}/clinic_consent/form/`,
    );
    return res.data;
  } catch {
    return null;
  }
};

/** The clinic's consent PDF for this booking page (only while the form is enabled and set to PDF). */
export const fetchClinicConsentFile = async (token: string): Promise<Blob> => {
  const res = await publicApi.get<Blob>(`/public/portal/${token}/clinic_consent/file/`, { responseType: 'blob' });
  return res.data;
};

export const createClinicConsentDocument = async (
  token: string,
  payload: ClinicConsentDocumentPayload,
): Promise<ClinicConsentDocumentResponse> => {
  const res = await publicApi.post<ClinicConsentDocumentResponse>(
    `/public/portal/${token}/clinic_consent/`,
    payload,
  );
  return res.data;
};

export interface PortalCheckEmailPayload {
  email: string;
  date_of_birth: string;
}

export interface PortalCheckEmailResponse {
  match: boolean;
  initials?: string;
  phone_last4?: string;
  /** The client is archived: new bookings are refused (O-4) and `detail` tells them to contact the clinic. */
  not_bookable?: boolean;
  detail?: string;
}

export const checkPortalEmail = async (
  token: string,
  payload: PortalCheckEmailPayload,
): Promise<PortalCheckEmailResponse> => {
  const res = await publicApi.post<PortalCheckEmailResponse>(
    `/public/portal/${token}/check-email/`,
    payload,
  );
  return res.data;
};