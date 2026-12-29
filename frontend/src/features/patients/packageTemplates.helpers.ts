import type { User } from '@/types/auth';
import type { PackageTemplate, PackageTemplateInput } from './packageTemplates.api';

/**
 * What the clinic-package form checks before it asks the server, and how a clinic package reads on screen
 * (client concern 8.A, 2026-12-26). The limits mirror backend/apps/patients/services/package_template_service.py; the
 * server checks them again and is the real gate. Kept free of React so it can be tested on its own.
 */

/**
 * Roles that may keep the clinic's packages and make a custom package for a patient. Mirrors PACKAGE_TEMPLATE_ROLES in
 * backend/apps/patients/package_views.py; the backend is the real gate, this only hides buttons.
 */
export const PACKAGE_TEMPLATE_ROLES = ['OWNER', 'BRANCH_MANAGER'];

export const canManagePackageTemplates = (user: Pick<User, 'role' | 'roles'> | null | undefined): boolean => {
  if (!user) return false;
  const roles = user.roles?.length ? user.roles : [user.role];
  return roles.some((role) => PACKAGE_TEMPLATE_ROLES.includes(role));
};

export const NAME_MAX_LENGTH = 200;
export const DESCRIPTION_MAX_LENGTH = 1000;
export const QUANTITY_MAX = 999;
export const VALIDITY_MAX_DAYS = 3650;
export const PRICE_MAX = 99999999.99;

export interface TemplateFormRow {
  /** The service's id, or '' while nothing is chosen. */
  service: number | '';
  /** The number of sessions, or '' while the box is empty. */
  quantity: number | '';
}

export interface TemplateFormValues {
  name: string;
  description: string;
  /** What was typed, so a half-typed price is not rewritten while it is being typed. */
  price: string;
  /** What was typed; empty means no expiry. */
  validityDays: string;
  isActive: boolean;
  rows: TemplateFormRow[];
}

export const emptyTemplateForm = (): TemplateFormValues => ({
  name: '',
  description: '',
  price: '',
  validityDays: '',
  isActive: true,
  rows: [{ service: '', quantity: 1 }],
});

export const formFromTemplate = (template: PackageTemplate): TemplateFormValues => ({
  name: template.name,
  description: template.description,
  price: template.price === undefined ? '' : String(template.price),
  validityDays: template.validity_days === null ? '' : String(template.validity_days),
  isActive: template.is_active,
  rows: template.items.map((item) => ({ service: item.service, quantity: item.quantity })),
});

/** Collapse runs of spaces, as the server does, so what is shown is what is saved. */
export const cleanTemplateName = (value: string): string => value.replace(/\s+/g, ' ').trim();

const wholeNumber = (value: number | string): number | null => {
  const number = typeof value === 'number' ? value : Number(String(value).trim());
  return Number.isInteger(number) ? number : null;
};

/** The sessions in a package: every row's quantity added up. A row with no valid quantity counts as 0. */
export const totalSessions = (rows: TemplateFormRow[]): number =>
  rows.reduce((sum, row) => {
    const quantity = row.quantity === '' ? null : wholeNumber(row.quantity);
    return sum + (quantity !== null && quantity > 0 ? quantity : 0);
  }, 0);

/** What the same sessions would cost at the individual service prices. `priceOf` returns undefined for an unknown service. */
export const regularTotal = (rows: TemplateFormRow[], priceOf: (serviceId: number) => number | undefined): number =>
  rows.reduce((sum, row) => {
    if (row.service === '') return sum;
    const price = priceOf(row.service);
    const quantity = row.quantity === '' ? null : wholeNumber(row.quantity);
    return sum + (price !== undefined && quantity !== null && quantity > 0 ? price * quantity : 0);
  }, 0);

/**
 * The first thing wrong with the form, in words for the person filling it in, or null when it can be sent.
 * `unavailableNames` maps a service id to its name for services that were turned off since the package was saved.
 */
export const templateFormProblem = (
  values: TemplateFormValues,
  unavailableNames: ReadonlyMap<number, string> = new Map(),
): string | null => {
  const name = cleanTemplateName(values.name);
  if (!name) return 'Enter a name for the package.';
  if (name.length > NAME_MAX_LENGTH) return `Use ${NAME_MAX_LENGTH} characters or fewer for the name.`;
  if (values.description.trim().length > DESCRIPTION_MAX_LENGTH) {
    return `Use ${DESCRIPTION_MAX_LENGTH} characters or fewer for the description.`;
  }

  const priceText = values.price.trim();
  if (priceText === '') return 'Enter the package price (0 or more).';
  if (priceText.startsWith('-')) return 'The price cannot be less than 0.';
  // Digits with at most two decimals. A comma ("8,000") or a letter is named here instead of being called "missing".
  if (!/^(\d+\.?\d{0,2}|\.\d{1,2})$/.test(priceText)) {
    return 'Enter the price as a plain amount with at most two decimal places and no commas, for example 8000.00.';
  }
  if (Number(priceText) > PRICE_MAX) return 'That price is too large.';

  if (values.validityDays.trim() !== '') {
    const days = wholeNumber(values.validityDays);
    if (days === null || days < 1 || days > VALIDITY_MAX_DAYS) {
      return `Enter the validity as a whole number of days from 1 to ${VALIDITY_MAX_DAYS}, or leave it empty for no expiry.`;
    }
  }

  if (values.rows.length === 0) return 'Add at least one service.';
  const seen = new Set<number>();
  for (const row of values.rows) {
    if (row.service === '') return 'Choose a service for every row.';
    if (seen.has(row.service)) return 'Each service can only be listed once; increase its quantity instead.';
    seen.add(row.service);
    const unavailable = unavailableNames.get(row.service);
    if (unavailable) return `"${unavailable}" is no longer an active service. Remove it or choose another one.`;
    const quantity = row.quantity === '' ? null : wholeNumber(row.quantity);
    if (quantity === null || quantity < 1) return 'Each service needs at least 1 session.';
    if (quantity > QUANTITY_MAX) return `Use ${QUANTITY_MAX} sessions or fewer for each service.`;
  }
  return null;
};

/** The body to send to the server for a form that passed `templateFormProblem`. */
export const templatePayload = (values: TemplateFormValues): PackageTemplateInput => ({
  name: cleanTemplateName(values.name),
  description: values.description.trim(),
  price: Number(values.price.trim()).toFixed(2),
  validity_days: values.validityDays.trim() === '' ? null : Number(values.validityDays.trim()),
  is_active: values.isActive,
  items: values.rows.map((row) => ({ service: row.service as number, quantity: Number(row.quantity) })),
});

/** "Initial Assessment × 1, Neuro Treatment × 6, Reassessment × 1". */
export const describeServices = (items: Pick<PackageTemplate['items'][number], 'service_name' | 'quantity'>[]): string =>
  items.map((item) => `${item.service_name} × ${item.quantity}`).join(', ');

/** How long a package stays usable, as shown on screen. */
export const validityText = (days: number | null | undefined): string => {
  if (!days) return 'No expiry';
  return `${days} day${days === 1 ? '' : 's'}`;
};

/** "₱8,000.00": the amount shown the same way on every clinic-package screen. */
export const formatPeso = (value: number | string): string =>
  `₱${Number(value).toLocaleString('en-PH', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/**
 * One line for the "Clinic package" drop-down on the Add Private Package Session screen.
 * `showPrice` is false for a person who may not see package money (client concern 8.F): they get the name and the
 * sessions only, the same as the price row below the drop-down is left out for them.
 */
export const templateOptionLabel = (template: PackageTemplate, showPrice = true): string => {
  const sessions = `${template.total_sessions} session${template.total_sessions === 1 ? '' : 's'}`;
  return showPrice && template.price !== undefined
    ? `${template.name} — ${sessions} — ${formatPeso(template.price)}`
    : `${template.name} — ${sessions}`;
};

/** True when a clinic package cannot be given to a patient right now, with the reason in words. */
export const templateBlockedReason = (template: PackageTemplate): string | null => {
  if (!template.is_active) return 'This package is turned off.';
  if (template.unavailable_services.length > 0) {
    const names = template.unavailable_services.map((name) => `"${name}"`).join(', ');
    return `It includes ${names}, which ${template.unavailable_services.length === 1 ? 'is' : 'are'} no longer active. Ask an Owner or Branch Manager to update it.`;
  }
  return null;
};
