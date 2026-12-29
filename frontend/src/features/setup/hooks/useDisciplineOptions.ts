import { useCallback, useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { AxiosError } from 'axios';
import { clinicDisciplineApi, type DisciplineRow } from '@/features/clinics/discipline.api';
import { usePermissions } from '@/hooks/usePermissions';
import { useAuthStore } from '@/store/auth.store';
import { DISCIPLINE_OPTIONS } from '../types/staff.types';
import {
  disciplineServerMessage,
  knownChoices,
  offeredChoices,
  planNewDiscipline,
  rowToChoice,
  type DisciplineChoice,
} from '../disciplines.helpers';

/** The query every screen shares, so the clinic's list is fetched once and refreshed everywhere after a change. */
export const DISCIPLINES_QUERY_KEY = ['clinic-disciplines'] as const;

/** Shown while the list loads, or if it cannot: the six built-in disciplines are always there. */
const BUILT_IN_ROWS: DisciplineRow[] = DISCIPLINE_OPTIONS.map(option => ({
  id: null,
  value: option.value,
  label: option.label,
  is_custom: false,
  is_active: true,
  practitioner_count: 0,
  service_count: 0,
  can_delete: false,
}));

export type DisciplineOption = DisciplineChoice;

/**
 * The clinic's disciplines (client concern 6, 2026-12-25): the six built-in ones and the ones this clinic added, kept on
 * the server and shared by all of its branches.
 *
 * - `allOptions`: what to offer for a NEW choice (hidden disciplines left out).
 * - `knownOptions`: every name the clinic has given, hidden ones too, for showing a saved discipline by its real name.
 * - `canManage`: Owner and Branch Manager only; the server enforces it as well.
 * - `addDiscipline(name)`: adds one to the clinic's list and returns it. If the name is already in the list it returns
 *   that one instead of adding a copy. Throws an Error whose message is the reason when it cannot be added.
 */
export const useDisciplineOptions = () => {
  const queryClient = useQueryClient();
  const isSignedIn = useAuthStore(s => !!s.user);
  const { isOwner, isBranchManager } = usePermissions();

  const query = useQuery({
    queryKey: DISCIPLINES_QUERY_KEY,
    queryFn: clinicDisciplineApi.list,
    enabled: isSignedIn,
    staleTime: 60_000,
  });

  const rows = query.data ?? BUILT_IN_ROWS;
  const allOptions = useMemo(() => offeredChoices(rows), [rows]);
  const knownOptions = useMemo(() => knownChoices(rows), [rows]);

  const refresh = useCallback(
    () => queryClient.invalidateQueries({ queryKey: DISCIPLINES_QUERY_KEY }),
    [queryClient],
  );

  const addDiscipline = useCallback(async (name: string): Promise<DisciplineChoice> => {
    // Refused with a reason, already in the list (any capitals: use that one, never add a copy), or new.
    const plan = planNewDiscipline(name, knownOptions);
    if (plan.kind === 'refuse') throw new Error(plan.message);
    if (plan.kind === 'use-existing') return plan.choice;

    try {
      const created = await clinicDisciplineApi.create(plan.name);
      queryClient.setQueryData<DisciplineRow[]>(DISCIPLINES_QUERY_KEY, old => [...(old ?? BUILT_IN_ROWS), created]);
      void queryClient.invalidateQueries({ queryKey: DISCIPLINES_QUERY_KEY });
      return rowToChoice(created);
    } catch (err) {
      const reason = disciplineServerMessage((err as AxiosError).response?.data);
      throw new Error(reason || 'Could not add the discipline. Please try again.');
    }
  }, [knownOptions, queryClient]);

  return {
    rows,
    allOptions,
    knownOptions,
    isLoading: query.isLoading,
    isError: query.isError,
    canManage: isOwner || isBranchManager,
    addDiscipline,
    refresh,
  };
};
