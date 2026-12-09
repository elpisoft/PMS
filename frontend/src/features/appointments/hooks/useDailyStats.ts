import { useCallback, useMemo } from 'react';
import { format } from 'date-fns';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getDailyStats } from '@/features/appointments/appointment.api';
import type { DailyStatsResponse } from '@/features/appointments/appointment.api';
import { useAuthStore } from '@/store/auth.store';
import { DIARY_STALE_MS, diaryKeys, retryDiary } from './diaryQueries';

interface UseDailyStatsParams {
  startDate: Date;
  endDate: Date;
  clinicBranchId?: number | null;
}

const EMPTY: DailyStatsResponse = {};

/** Day statistics of the branch for the visible range. Cached for 30 seconds (P2, diaryQueries.ts). */
export const useDailyStats = ({
  startDate,
  endDate,
  clinicBranchId,
}: UseDailyStatsParams) => {
  const queryClient = useQueryClient();
  const userId = useAuthStore((s) => s.user?.id ?? null);
  const startStr = format(startDate, 'yyyy-MM-dd');
  const endStr = format(endDate, 'yyyy-MM-dd');
  const branch = clinicBranchId ?? null;

  const queryKey = useMemo(
    () => diaryKeys.stats(userId, branch, startStr, endStr),
    [userId, branch, startStr, endStr],
  );

  const query = useQuery({
    queryKey,
    enabled: userId !== null && !!branch,
    staleTime: DIARY_STALE_MS,
    refetchOnWindowFocus: true,
    retry: retryDiary,
    queryFn: ({ signal }) => getDailyStats({ start_date: startStr, end_date: endStr, clinic_branch: branch as number }, signal),
  });

  // Refetch the statistics on screen; other cached ranges are refetched when shown again.
  const refetchStats = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['diary', 'stats'], refetchType: 'none' });
    void queryClient.invalidateQueries({ queryKey, exact: true });
  }, [queryClient, queryKey]);

  return {
    dailyStats: query.data ?? EMPTY,
    isLoadingStats: query.isFetching,
    statsError: (query.error as Error | null) ?? null,
    refetchStats,
  };
};
