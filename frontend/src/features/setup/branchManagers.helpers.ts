/**
 * Who manages which clinic (client concern 9, 2026-12-26).
 *
 * A clinic can have several Branch Managers and a Branch Manager can manage several clinics, so "who manages this clinic"
 * is always a list, never one name. All of them hold the same Branch Manager role; the clinics the Owner assigns set how far
 * each one reaches. Superseded (2026-12-26): the staff form and the Permissions panel assumed one manager per clinic and
 * locked a clinic that already had one.
 *
 * These helpers only word and order what the server sends. The server decides every rule.
 */
import type { StaffMember } from './types/staff.types';

export type ClinicManager = { id: number; name: string; isActive: boolean };

const personName = (s: Pick<StaffMember, 'first_name' | 'last_name' | 'email'>) =>
  `${s.first_name ?? ''} ${s.last_name ?? ''}`.trim() || s.email;

const holdsBranchManagerRole = (s: StaffMember) => {
  const roles = s.roles && s.roles.length > 0 ? s.roles : [s.role];
  return roles.includes('BRANCH_MANAGER');
};

/**
 * Clinic id -> every Branch Manager who manages it, by name.
 * Only people who hold the Branch Manager role count: the server also fills `manager_branches` with the clinics a
 * practitioner or front-desk person works at, and working at a clinic is not managing it.
 */
export const managersByClinic = (staff: StaffMember[]): Record<number, ClinicManager[]> => {
  const map: Record<number, ClinicManager[]> = {};
  for (const member of staff) {
    if (!holdsBranchManagerRole(member)) continue;
    const manager: ClinicManager = { id: member.id, name: personName(member), isActive: member.is_active !== false };
    for (const branch of member.manager_branches ?? []) {
      (map[branch.id] ??= []).push(manager);
    }
  }
  for (const list of Object.values(map)) list.sort((a, b) => a.name.localeCompare(b.name));
  return map;
};

/**
 * "Also managed by Ana Cruz" for a clinic, leaving out the person being edited. Empty when nobody else manages it.
 * An inactive manager is named too, with "(inactive)": a deactivated Branch Manager keeps their clinics.
 */
export const alsoManagedBy = (managers: ClinicManager[] | undefined, exceptId?: number | null): string => {
  const others = (managers ?? []).filter((m) => m.id !== exceptId);
  if (others.length === 0) return '';
  const names = others.map((m) => (m.isActive ? m.name : `${m.name} (inactive)`));
  if (names.length === 1) return `Also managed by ${names[0]}`;
  // Up to three people are named; only from four up are the rest counted ("and 1 other" would hide one name for no reason).
  if (names.length <= 3) return `Also managed by ${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
  const rest = names.length - 2;
  return `Also managed by ${names[0]}, ${names[1]} and ${rest} others`;
};

/**
 * `current` plus every clinic of `branches` that is not in it. The clinics already chosen keep their place, so the first
 * one (the manager's home clinic) does not change, and a clinic the manager already holds that is no longer in `branches`
 * (for example one that was deactivated) is not dropped.
 */
export const withAllBranches = (current: number[], branches: { id: number }[]): number[] => {
  const have = new Set(current);
  return [...current, ...branches.map((b) => b.id).filter((id) => !have.has(id))];
};
