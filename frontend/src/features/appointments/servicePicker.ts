import type { ClinicService } from '@/features/manage/services/clinic-services.api';

/**
 * What the Service part of the new-appointment window shows (2026-12-29).
 *
 * Services are matched to the chosen practitioner's discipline. Before this, every way of having nothing to offer
 * showed "No services configured … Setup → Clinic Services": the list still loading again, the request failing, the
 * clinic having no services, and (the usual case) the practitioner's discipline having none while other disciplines
 * do. The last one sent the Owner to add services that already existed, through a menu that does not exist.
 */

/** Where services are added, as the menus name it. */
export const CLINIC_SERVICES_PATH = 'Manage → Clinical → Clinic Services';
/** Where a practitioner's discipline is set, as the menus name it. */
export const STAFF_PATH = 'Setup → Users → Staff';

export type ServicePickerState =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'no-services' }
  | { kind: 'none-for-discipline'; discipline: string; activeCount: number }
  | { kind: 'ready'; services: ClinicService[] };

export type ServicePickerInput = {
  /** The clinic's active services. */
  services: ClinicService[];
  /** The discipline code of the practitioner the appointment is for, or null when none is chosen or it has none. */
  discipline: string | null;
  /** The first read has not finished, so there is nothing to show yet. */
  loading: boolean;
  /** The list is being read again; the services given may be out of date. */
  refreshing: boolean;
  /** The last read failed. */
  failed: boolean;
};

export const servicePickerState = ({
  services, discipline, loading, refreshing, failed,
}: ServicePickerInput): ServicePickerState => {
  if (loading) return { kind: 'loading' };
  const offered = discipline ? services.filter((s) => s.discipline === discipline) : services;
  if (offered.length > 0) return { kind: 'ready', services: offered };
  // Nothing to offer from what is known. A read still running may bring services, so wait for it rather than say
  // there are none.
  if (refreshing) return { kind: 'loading' };
  if (failed) return { kind: 'failed' };
  if (services.length === 0 || !discipline) return { kind: 'no-services' };
  return { kind: 'none-for-discipline', discipline, activeCount: services.length };
};

/** Says that the clinic does have services, all for other disciplines. */
export const otherDisciplinesSentence = (count: number): string =>
  count === 1
    ? "The clinic's only active service is for another discipline."
    : `The clinic's ${count} active services are all for other disciplines.`;
