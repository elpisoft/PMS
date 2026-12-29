import { isAxiosError } from 'axios';
import type { ClinicService, ClinicServicePayload } from './clinic-services.api';

/**
 * Helpers for Manage → Clinical → Clinic Services and the Clinic Setup services step (2026-12-29).
 */

/**
 * The edit form's starting values: everything the service has now.
 *
 * Until 2026-12-29 the form started every edit with Active and Online booking switched on (the form has no switch for
 * either), so saving any change to a switched-off service switched it back on and showed it on the booking page again.
 */
export const formFromService = (service: ClinicService): ClinicServicePayload => ({
  name: service.name,
  description: service.description,
  duration_minutes: service.duration_minutes,
  price: service.price,
  color_hex: service.color_hex,
  is_active: service.is_active,
  show_in_portal: service.show_in_portal,
  discipline: service.discipline ?? '',
});

const FORM_FIELDS = ['name', 'description', 'duration_minutes', 'price', 'color_hex', 'discipline'] as const;
export type ServiceFormField = typeof FORM_FIELDS[number];

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** The first message in a DRF error value: a string, or the first string in a (nested) list. */
const firstMessage = (value: unknown): string | null => {
  if (typeof value === 'string') return value.trim() || null;
  if (Array.isArray(value)) {
    for (const item of value) {
      const text = firstMessage(item);
      if (text) return text;
    }
  }
  return null;
};

/** The body of a failed request, or undefined when it never reached the server. */
export const responseBody = (error: unknown): unknown => (isAxiosError(error) ? error.response?.data : undefined);

/** The server's reason for each form field it named, to show under that field. */
export const fieldErrorsFrom = (body: unknown): Partial<Record<ServiceFormField, string>> => {
  if (!isRecord(body)) return {};
  const errors: Partial<Record<ServiceFormField, string>> = {};
  for (const field of FORM_FIELDS) {
    const text = firstMessage(body[field]);
    if (text) errors[field] = text;
  }
  return errors;
};

/**
 * One readable sentence for a failed request: the server's `detail`, otherwise its first field message. Never the raw
 * JSON (the toast used to read `Failed to create: {"name":["A service with…"]}`) and never an HTML error page.
 */
export const apiErrorMessage = (body: unknown, fallback = 'Please try again.'): string => {
  if (typeof body === 'string') return /^\s*</.test(body) ? fallback : (body.trim() || fallback);
  if (!isRecord(body)) return fallback;
  const detail = firstMessage(body.detail) ?? firstMessage(body.non_field_errors);
  if (detail) return detail;
  for (const value of Object.values(body)) {
    const text = firstMessage(value);
    if (text) return text;
  }
  return fallback;
};
