import { useEffect, useCallback, useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getBlockAppointmentsCalendar } from '../appointment.api';
import { format } from 'date-fns';
import type { BlockAppointment } from '@/types';
import toast from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
import { DIARY_STALE_MS, diaryKeys, isCancelled, markDiaryStale, retryDiary } from './diaryQueries';

interface UseBlockAppointmentsParams {
  startDate: Date;
  endDate: Date;
  clinicBranchId?: number | null;
}

/**
 * Block events of a date range.
 *
 * P2 (2026-12-08): every block of the range in one request (/block-appointments/calendar/); before P2 only the first
 * page of 20 was read, so a busy range could miss blocks. Blocks stay family-wide (the Diary passes no branch); the
 * branch-tab rule for "only me" blocks is applied in Calendar.tsx as before. Cached for 30 seconds (diaryQueries.ts).
 */
export const useBlockAppointments = ({
  startDate,
  endDate,
  clinicBranchId = null,
}: UseBlockAppointmentsParams) => {
  const queryClient = useQueryClient();
  const userId = useAuthStore((s) => s.user?.id ?? null);

  const startDateStr = format(startDate, 'yyyy-MM-dd');
  const endDateStr = format(endDate, 'yyyy-MM-dd');

  const queryKey = useMemo(
    () => diaryKeys.blocks(userId, clinicBranchId, startDateStr, endDateStr),
    [userId, clinicBranchId, startDateStr, endDateStr],
  );

  const query = useQuery({
    queryKey,
    enabled: userId !== null,
    staleTime: DIARY_STALE_MS,
    refetchOnWindowFocus: true,
    retry: retryDiary,
    queryFn: ({ signal }) => {
      const params: { start_date: string; end_date: string; clinic_branch?: number } = {
        start_date: startDateStr,
        end_date: endDateStr,
      };
      if (clinicBranchId !== null) params.clinic_branch = clinicBranchId;
      return getBlockAppointmentsCalendar(params, signal);
    },
  });

  const error = query.error && !isCancelled(query.error)
    ? ((query.error as { response?: { data?: { detail?: string } } }).response?.data?.detail
      || 'Failed to load blocked events')
    : null;
  useEffect(() => {
    if (query.error && !isCancelled(query.error)) {
      console.error('Failed to fetch block appointments:', query.error);
      toast.error(error ?? 'Failed to load blocked events', { id: 'diary-blocks-error' });
    }
  }, [query.error, query.errorUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const setBlocks = useCallback((update: (old: BlockAppointment[]) => BlockAppointment[]) => {
    queryClient.setQueryData<BlockAppointment[]>(queryKey, (old) => (old ? update(old) : old));
    void markDiaryStale(queryClient, 'blocks', queryKey);
  }, [queryClient, queryKey]);

  const queryRefetch = query.refetch;
  const refetch = useCallback(async () => {
    void markDiaryStale(queryClient, 'blocks');
    await queryRefetch();
  }, [queryClient, queryRefetch]);

  const addBlockAppointmentToState = useCallback((event: BlockAppointment) => {
    setBlocks(prev => (prev.some(e => e.id === event.id) ? prev : [...prev, event]));
  }, [setBlocks]);

  const removeBlockAppointmentFromState = useCallback((eventId: number) => {
    setBlocks(prev => prev.filter(e => e.id !== eventId));
  }, [setBlocks]);

  // Upsert: the server forwards a block update only to users who may see the block, so a block this user could not
  // see before (for example one changed from "Myself only" to "All users") is added rather than ignored.
  const updateBlockAppointmentInState = useCallback((updated: BlockAppointment) => {
    setBlocks(prev => (prev.some(e => e.id === updated.id)
      ? prev.map(e => e.id === updated.id ? updated : e)
      : [...prev, updated]));
  }, [setBlocks]);

  const blockAppointments = useMemo(() => query.data ?? [], [query.data]);

  return {
    blockAppointments,
    loading: query.isPending,
    error,
    refetch,
    addBlockAppointmentToState,
    removeBlockAppointmentFromState,
    updateBlockAppointmentInState,
  };
};
