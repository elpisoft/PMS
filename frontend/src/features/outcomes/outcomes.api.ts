import api from '@/lib/axios';
import type {
  Answers, CustomMeasurePayload, LibraryEntry, LibraryMeasure, OutcomeAssessment, OutcomeAssessmentDetail, OutcomeDefinition,
  TrendResponse,
} from './outcomes.types';

/** Every measure the clinic can use now (latest version), with its questions, for the questionnaire screen. */
export const getDefinitions = async (): Promise<OutcomeDefinition[]> =>
  (await api.get('/outcomes/definitions/')).data;

/** The Outcomes tab list: every approved measure, built or not, plus the clinic's custom measures. */
export const getLibrary = async (): Promise<LibraryEntry[]> => (await api.get('/outcomes/library/')).data;

/** One built measure with its questions and purpose, for the Read me window. */
export const getLibraryMeasure = async (code: string): Promise<LibraryMeasure> =>
  (await api.get(`/outcomes/library/${code}/`)).data;

export const getCustomMeasure = async (code: string): Promise<OutcomeDefinition> => (await api.get(`/outcomes/custom/${code}/`)).data;

export const createCustomMeasure = async (payload: CustomMeasurePayload): Promise<OutcomeDefinition> =>
  (await api.post('/outcomes/custom/', payload)).data;

export const updateCustomMeasure = async (code: string, payload: CustomMeasurePayload): Promise<OutcomeDefinition> =>
  (await api.put(`/outcomes/custom/${code}/`, payload)).data;

export const deleteCustomMeasure = async (code: string): Promise<void> => {
  await api.delete(`/outcomes/custom/${code}/`);
};

/**
 * Every result for the patient (and case), across all pages. The list endpoint is paginated (20 a page by default);
 * reading only the first page dropped older results, and with them whole History cards.
 */
export const getAssessments = async (params: { patient: number; patient_case?: number; code?: string }): Promise<OutcomeAssessment[]> => {
  const all: OutcomeAssessment[] = [];
  for (let page = 1; ; page += 1) {
    const data = (await api.get('/outcomes/assessments/', { params: { ...params, page, page_size: 100 } })).data;
    if (Array.isArray(data)) return data;
    all.push(...data.results);
    if (!data.next) return all;
  }
};

export const getAssessment = async (id: number): Promise<OutcomeAssessmentDetail> =>
  (await api.get(`/outcomes/assessments/${id}/`)).data;

export interface CreateAssessmentPayload {
  patient: number;
  definition: number;
  answers: Answers;
  assessed_on?: string;
  patient_case?: number | null;
  appointment?: number | null;
  /** The recording user's own password; checked by the server before anything is saved. */
  password: string;
}

export const createAssessment = async (payload: CreateAssessmentPayload): Promise<OutcomeAssessment> =>
  (await api.post('/outcomes/assessments/', payload)).data;

export const voidAssessment = async (id: number, reason: string): Promise<OutcomeAssessment> =>
  (await api.post(`/outcomes/assessments/${id}/void/`, { reason })).data;

export const emailAssessment = async (
  id: number,
  payload: { to: string; subject: string; body: string; attachment: File },
): Promise<{ detail: string }> => {
  const form = new FormData();
  form.append('to', payload.to);
  form.append('subject', payload.subject);
  form.append('body', payload.body);
  form.append('attachment', payload.attachment);
  return (await api.post(`/outcomes/assessments/${id}/email/`, form)).data;
};

export const getTrend = async (patient: number, code: string, patientCase?: number | null): Promise<TrendResponse> =>
  (await api.get('/outcomes/assessments/trend/', { params: { patient, code, ...(patientCase ? { patient_case: patientCase } : {}) } })).data;

/** Turn an API error into readable lines. */
export const apiErrorLines = (err: unknown): string[] => {
  const data = (err as { response?: { data?: unknown } })?.response?.data;
  if (!data || typeof data !== 'object') return ['Something went wrong. Please try again.'];
  const lines: string[] = [];
  Object.values(data as Record<string, unknown>).forEach((v) => {
    if (Array.isArray(v)) v.forEach((x) => lines.push(String(x)));
    else if (typeof v === 'string') lines.push(v);
  });
  return lines.length ? lines : ['Something went wrong. Please try again.'];
};
