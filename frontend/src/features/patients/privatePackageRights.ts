import type { User } from '@/types/auth';
import type { PrivatePackageItem, PrivatePackageStatus, UpdatePrivatePackageData } from './privatePackages.api';

/**
 * Who may do what with a patient's Private Package Session (client concern 8.G, 2026-12-28), and the checks behind the
 * Edit and Adjust sessions windows.
 *
 * The server is the real gate (apps/patients/services/package_access.py and package_views.py). This file only decides
 * which buttons and fields a person is shown, so that nothing they are shown leads to a refusal. It has no network code, so
 * the tests can load it on its own.
 *
 *   Person            Add a package, add or remove     Name and status        Price           Sessions
 *                     an appointment, edit notes       (cancel, complete)                     (Adjust sessions)
 *   Owner             yes                              yes                    yes             yes, with a reason
 *   Branch Manager    yes                              yes                    no              no
 *   Staff (desk)      yes                              no                     no              no
 *   Practitioner      no, view only                    no                     no              no
 *   Finance, Read-only no                              no                     no              no
 *
 * Superseded (2026-12-28): a Practitioner could add a package and edit everything, and any of the four roles could change a
 * package's name, price, status and session numbers. Refunds and "lower what is owed" were already Owner only (8.E).
 */

type RoleHolder = Pick<User, 'role' | 'roles'> | null | undefined;

/** Add a package from a clinic package, add or remove an appointment, edit the notes. Mirrors PACKAGE_ASSIGN_ROLES on the server. */
export const PRIVATE_PACKAGE_WRITE_ROLES: string[] = ['OWNER', 'BRANCH_MANAGER', 'STAFF'];

/** Rename a package and change its status. Mirrors PACKAGE_MANAGER_ROLES on the server. */
export const PRIVATE_PACKAGE_DETAIL_ROLES: string[] = ['OWNER', 'BRANCH_MANAGER'];

/** Change the price and the sessions of a package that was already given to a client. Mirrors PACKAGE_OWNER_ROLES. */
export const PRIVATE_PACKAGE_OWNER_ROLES: string[] = ['OWNER'];

const holdsAny = (user: RoleHolder, allowed: string[]): boolean => {
  if (!user) return false;
  const roles = user.roles?.length ? user.roles : [user.role];
  return roles.some((role) => allowed.includes(role));
};

export const canManagePrivatePackages = (user: RoleHolder): boolean => holdsAny(user, PRIVATE_PACKAGE_WRITE_ROLES);
export const canEditPackageDetails = (user: RoleHolder): boolean => holdsAny(user, PRIVATE_PACKAGE_DETAIL_ROLES);
export const canChangePackagePrice = (user: RoleHolder): boolean => holdsAny(user, PRIVATE_PACKAGE_OWNER_ROLES);
export const canAdjustPackageSessions = (user: RoleHolder): boolean => holdsAny(user, PRIVATE_PACKAGE_OWNER_ROLES);

export interface PackageEditRights {
  /** Notes. */
  notes: boolean;
  /** Name and status. */
  details: boolean;
  price: boolean;
  /** Adjust sessions (its own window, not a field of the Edit window). */
  sessions: boolean;
}

export const packageEditRights = (user: RoleHolder): PackageEditRights => ({
  notes: canManagePrivatePackages(user),
  details: canEditPackageDetails(user),
  price: canChangePackagePrice(user),
  sessions: canAdjustPackageSessions(user),
});

// ── What the Edit window sends ────────────────────────────────────────────────

export interface PackageEditForm {
  title: string;
  /** What is typed in the price box. */
  price: string;
  notes: string;
  status: PrivatePackageStatus;
}

export interface PackageEditSource {
  title: string;
  /** Absent when the package's money was left out of what the server sent. */
  price?: string;
  notes: string;
  status: PrivatePackageStatus;
}

const toCents = (value: string): number | null => {
  const text = value.trim();
  if (text === '') return null;
  const amount = Number(text);
  return Number.isFinite(amount) ? Math.round(amount * 100) : null;
};

/**
 * The fields to send: only the ones this person may change AND that differ from what was loaded. Sending the rest would
 * make an older server, or a stricter one, refuse a save that only changed the notes. It never includes the services:
 * their numbers change only through Adjust sessions.
 */
export const buildPackageUpdate = (
  original: PackageEditSource,
  form: PackageEditForm,
  rights: PackageEditRights,
): UpdatePrivatePackageData => {
  const update: UpdatePrivatePackageData = {};

  if (rights.details) {
    const title = form.title.trim();
    if (title !== original.title) update.title = title;
    if (form.status !== original.status) update.status = form.status;
  }
  if (rights.notes && form.notes !== original.notes) update.notes = form.notes;

  if (rights.price && original.price !== undefined) {
    const was = toCents(original.price);
    const now = toCents(form.price);
    if (now !== null && now !== was) update.price = (now / 100).toFixed(2);
  }
  return update;
};

// ── Adjust sessions (Owner only) ─────────────────────────────────────────────

export const ADJUST_REASON_MAX = 500;

/** One service in the Adjust sessions window. */
export interface AdjustRow {
  key: string;
  /** The package item this row started as, or null for a service added in this window. */
  itemId: number | null;
  service: number | '';
  serviceName: string;
  /** Sessions completed plus booked: the number cannot go below this, and the service cannot be removed while it is above 0. */
  used: number;
  /** What is typed; '' while the box is empty. */
  quantity: number | '';
  /** The number the package had when the window opened, or null for a new row. */
  was: number | null;
}

export const adjustRowsFromPackage = (items: PrivatePackageItem[]): AdjustRow[] =>
  items.map((item) => ({
    key: `item-${item.id}`,
    itemId: item.id,
    service: item.service,
    serviceName: item.service_name,
    used: item.used,
    quantity: item.quantity,
    was: item.quantity,
  }));

export const newAdjustRow = (key: string): AdjustRow => ({
  key,
  itemId: null,
  service: '',
  serviceName: '',
  used: 0,
  quantity: 1,
  was: null,
});

export const adjustTotal = (rows: AdjustRow[]): number =>
  rows.reduce((sum, row) => sum + (Number(row.quantity) || 0), 0);

export const sessionsText = (count: number): string => `${count} session${count === 1 ? '' : 's'}`;

export interface AdjustSummary {
  added: { service: string; quantity: number }[];
  removed: { service: string; quantity: number }[];
  changed: { service: string; from: number; to: number }[];
}

/** What the person has changed so far, compared with the package as it was when the window opened. */
export const summariseAdjustment = (rows: AdjustRow[], items: PrivatePackageItem[]): AdjustSummary => {
  const keptItemIds = new Set(rows.flatMap((row) => (row.itemId === null ? [] : [row.itemId])));
  return {
    added: rows
      .filter((row) => row.itemId === null && row.service !== '' && row.quantity !== '')
      .map((row) => ({ service: row.serviceName, quantity: Number(row.quantity) })),
    removed: items
      .filter((item) => !keptItemIds.has(item.id))
      .map((item) => ({ service: item.service_name, quantity: item.quantity })),
    changed: rows.flatMap((row) =>
      row.itemId !== null && row.was !== null && row.quantity !== '' && Number(row.quantity) !== row.was
        ? [{ service: row.serviceName, from: row.was, to: Number(row.quantity) }]
        : [],
    ),
  };
};

export const adjustHasChanges = (rows: AdjustRow[], items: PrivatePackageItem[]): boolean => {
  const summary = summariseAdjustment(rows, items);
  return summary.added.length + summary.removed.length + summary.changed.length > 0;
};

/** One readable line per change, for the summary shown above the Save button. */
export const describeAdjustment = (summary: AdjustSummary): string[] => [
  ...summary.changed.map((change) => `${change.service}: ${sessionsText(change.from)} → ${sessionsText(change.to)}`),
  ...summary.added.map((change) => `Add ${change.service}: ${sessionsText(change.quantity)}`),
  ...summary.removed.map((change) => `Remove ${change.service} (${sessionsText(change.quantity)})`),
];

/**
 * The first thing wrong with what was typed, or null. These mirror the server's rules (package_service.adjust_sessions) so
 * the person hears it before saving; the server still checks them all.
 */
export const adjustProblem = (rows: AdjustRow[], items: PrivatePackageItem[], reason: string): string | null => {
  if (rows.length === 0) return 'A package needs at least one service.';

  const seen = new Set<number>();
  for (const row of rows) {
    if (row.service === '') return 'Choose a service for every row.';
    if (seen.has(row.service)) return 'Each service can only be listed once; change its sessions instead.';
    seen.add(row.service);

    const name = row.serviceName || 'This service';
    const quantity = Number(row.quantity);
    if (row.quantity === '' || !Number.isInteger(quantity) || quantity < 1) {
      return `"${name}": enter a whole number of sessions, 1 or more.`;
    }
    if (quantity < row.used) {
      return `"${name}" has ${row.used} session${row.used === 1 ? '' : 's'} used or booked; the sessions cannot go below that.`;
    }
  }

  // A service with sessions used or booked stays in the package, however the rows were edited.
  const keptItemIds = new Set(rows.flatMap((row) => (row.itemId === null ? [] : [row.itemId])));
  const inUse = items.find((item) => !keptItemIds.has(item.id) && item.used > 0);
  if (inUse) {
    return `"${inUse.service_name}" has ${inUse.used} session${inUse.used === 1 ? '' : 's'} used or booked and cannot be removed.`;
  }

  if (!adjustHasChanges(rows, items)) return 'Nothing was changed.';

  const text = reason.trim();
  if (!text) return 'Give a reason. It is kept in the package history.';
  if (text.length > ADJUST_REASON_MAX) return `Keep the reason to ${ADJUST_REASON_MAX} characters or fewer.`;
  return null;
};

/** The request body: the whole list of services with their new numbers, and why. */
export const adjustPayload = (rows: AdjustRow[], reason: string) => ({
  items: rows.flatMap((row) => (row.service === '' ? [] : [{ service: row.service, quantity: Number(row.quantity) }])),
  reason: reason.trim(),
});
