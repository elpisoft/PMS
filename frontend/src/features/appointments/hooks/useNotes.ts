import { useEffect, useCallback, useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getCalendarNotesCalendar } from '../appointment.api';
import { format } from 'date-fns';
import type { CalendarNote } from '@/types';
import toast from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
import { DIARY_STALE_MS, diaryKeys, isCancelled, markDiaryStale, retryDiary } from './diaryQueries';

interface UseNotesParams {
  startDate:       Date;
  endDate:         Date;
  clinicBranchId?: number | null;
  /** When set, only fetch notes belonging to this practitioner (or clinic-wide null notes). */
  practitionerId?: number | null;
}

/**
 * Calendar notes of a date range.
 *
 * P2 (2026-12-08): every note of the range in one request (/calendar-notes/calendar/); before P2 only the first page
 * of 20 was read. Live notes are held to the same branch and practitioner filter as the request, as appointments are.
 * Cached for 30 seconds (diaryQueries.ts).
 */
export const useNotes = ({
  startDate,
  endDate,
  clinicBranchId = null,
  practitionerId = null,
}: UseNotesParams) => {
  const queryClient = useQueryClient();
  const userId = useAuthStore((s) => s.user?.id ?? null);

  const startDateStr = format(startDate, 'yyyy-MM-dd');
  const endDateStr   = format(endDate,   'yyyy-MM-dd');

  const queryKey = useMemo(
    () => diaryKeys.notes(userId, clinicBranchId, startDateStr, endDateStr, practitionerId),
    [userId, clinicBranchId, startDateStr, endDateStr, practitionerId],
  );

  const query = useQuery({
    queryKey,
    enabled: userId !== null && clinicBranchId !== null,
    staleTime: DIARY_STALE_MS,
    refetchOnWindowFocus: true,
    retry: retryDiary,
    queryFn: ({ signal }) => {
      const params: { start_date: string; end_date: string; clinic_branch?: number; practitioner?: number } = {
        start_date: startDateStr,
        end_date:   endDateStr,
      };
      if (clinicBranchId !== null) params.clinic_branch = clinicBranchId;
      if (practitionerId !== null) params.practitioner  = practitionerId;
      return getCalendarNotesCalendar(params, signal);
    },
  });

  const error = query.error && !isCancelled(query.error)
    ? ((query.error as { response?: { data?: { detail?: string } } }).response?.data?.detail || 'Failed to load notes')
    : null;
  useEffect(() => {
    if (query.error && !isCancelled(query.error)) {
      console.error('Failed to fetch calendar notes:', query.error);
      toast.error(error ?? 'Failed to load notes', { id: 'diary-notes-error' });
    }
  }, [query.error, query.errorUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const setNotes = useCallback((update: (old: CalendarNote[]) => CalendarNote[]) => {
    queryClient.setQueryData<CalendarNote[]>(queryKey, (old) => (old ? update(old) : old));
    void markDiaryStale(queryClient, 'notes', queryKey);
  }, [queryClient, queryKey]);

  const queryRefetch = query.refetch;
  const refetch = useCallback(async () => {
    void markDiaryStale(queryClient, 'notes');
    await queryRefetch();
  }, [queryClient, queryRefetch]);

  // Same rule as the request: this branch, and this practitioner's notes plus notes for everyone.
  const passesFilter = useCallback((note: CalendarNote): boolean => {
    if (clinicBranchId !== null && note.clinic !== clinicBranchId) return false;
    if (practitionerId !== null && note.practitioner != null && note.practitioner !== practitionerId) return false;
    return true;
  }, [clinicBranchId, practitionerId]);

  const addNoteToState = useCallback((note: CalendarNote) => {
    if (!passesFilter(note)) return;
    setNotes(prev => (prev.some(n => n.id === note.id) ? prev : [...prev, note]));
  }, [passesFilter, setNotes]);

  const removeNoteFromState = useCallback((noteId: number) => {
    setNotes(prev => prev.filter(n => n.id !== noteId));
  }, [setNotes]);

  const updateNoteInState = useCallback((updated: CalendarNote) => {
    setNotes(prev => {
      const exists = prev.some(n => n.id === updated.id);
      if (!passesFilter(updated)) return exists ? prev.filter(n => n.id !== updated.id) : prev;
      return exists ? prev.map(n => n.id === updated.id ? updated : n) : [...prev, updated];
    });
  }, [passesFilter, setNotes]);

  const notes = useMemo(() => query.data ?? [], [query.data]);

  return {
    notes,
    loading: query.isPending,
    error,
    refetch,
    addNoteToState,
    removeNoteFromState,
    updateNoteInState,
  };
};
