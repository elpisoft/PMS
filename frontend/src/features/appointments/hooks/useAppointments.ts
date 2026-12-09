import { useEffect, useCallback, useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getAppointmentsCalendar, getPortalBookingsForDiary } from '../appointment.api';
import { format } from 'date-fns';
import type { Appointment } from '@/types';
import type { PortalBookingDiaryItem } from '../appointment.api';
import toast from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
import { DIARY_STALE_MS, diaryKeys, isCancelled, markDiaryStale, retryDiary } from './diaryQueries';

interface UseAppointmentsParams {
  startDate:       Date;
  endDate:         Date;
  practitionerId?: number | null;
  clinicBranchId?: number | null;
}

interface AppointmentsData {
  appointments:   Appointment[];
  portalBookings: PortalBookingDiaryItem[];
  /** True when the range has more appointments than the server returns in one response (P2: 3,000). */
  truncated:      boolean;
  totalCount:     number;
  limit:          number;
}

/**
 * The Diary's appointments for one branch, date range and (optional) practitioner.
 *
 * P2 (2026-12-08): one request to /appointments/calendar/ returns every non-cancelled appointment of the range for the
 * branch (the server filters the branch; before P2 the first 200 rows of the whole family were fetched and filtered
 * here, so busy ranges lost rows). Results are cached for 30 seconds per user, branch, range and practitioner (see
 * diaryQueries.ts). Nothing is requested until the branch is known.
 */
export const useAppointments = ({
  startDate,
  endDate,
  practitionerId = null,
  clinicBranchId = null,
}: UseAppointmentsParams) => {
  const queryClient = useQueryClient();
  const userId = useAuthStore((s) => s.user?.id ?? null);

  const startDateStr = format(startDate, 'yyyy-MM-dd');
  const endDateStr   = format(endDate,   'yyyy-MM-dd');

  const queryKey = useMemo(
    () => diaryKeys.appointments(userId, clinicBranchId, startDateStr, endDateStr, practitionerId),
    [userId, clinicBranchId, startDateStr, endDateStr, practitionerId],
  );

  const query = useQuery({
    queryKey,
    enabled: userId !== null && clinicBranchId !== null,
    staleTime: DIARY_STALE_MS,
    refetchOnWindowFocus: true,
    retry: retryDiary,
    queryFn: async ({ signal }): Promise<AppointmentsData> => {
      const params: { start_date: string; end_date: string; clinic_branch?: number; practitioner?: number } = {
        start_date: startDateStr,
        end_date:   endDateStr,
      };
      if (clinicBranchId !== null) params.clinic_branch = clinicBranchId;
      if (practitionerId !== null) params.practitioner = practitionerId;

      const portalParams: { start_date: string; end_date: string; practitioner?: number } = {
        start_date: startDateStr,
        end_date:   endDateStr,
      };
      if (practitionerId !== null) portalParams.practitioner = practitionerId;

      const [calendar, portalResponse] = await Promise.all([
        getAppointmentsCalendar(params, signal),
        getPortalBookingsForDiary(portalParams, signal),
      ]);

      const pendingBookings = portalResponse.filter(
        (b: PortalBookingDiaryItem) => b.status === 'PENDING'
      );
      const portalBookings = clinicBranchId === null
        ? pendingBookings
        : pendingBookings.filter((b: PortalBookingDiaryItem) => {
            const bookingBranch = b.practitioner_branch_id ?? b.portal_clinic_id ?? null;
            if (bookingBranch === null) return true;
            return bookingBranch === clinicBranchId;
          });

      return {
        appointments: calendar.results,
        portalBookings,
        truncated:    calendar.truncated,
        totalCount:   calendar.count,
        limit:        calendar.limit,
      };
    },
  });

  // One toast per failed load (a cancelled request is not a failure).
  const error = query.error && !isCancelled(query.error)
    ? ((query.error as { response?: { data?: { detail?: string } } }).response?.data?.detail
      || 'Failed to load appointments')
    : null;
  useEffect(() => {
    if (query.error && !isCancelled(query.error)) {
      console.error('Failed to fetch appointments:', query.error);
      toast.error(error ?? 'Failed to load appointments', { id: 'diary-appointments-error' });
    }
  }, [query.error, query.errorUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const data = query.data;

  const setData = useCallback((update: (old: AppointmentsData) => AppointmentsData) => {
    queryClient.setQueryData<AppointmentsData>(queryKey, (old) => (old ? update(old) : old));
    // Other cached ranges may hold the same appointment: refetch them when they are shown again.
    void markDiaryStale(queryClient, 'appointments', queryKey);
  }, [queryClient, queryKey]);

  // Stable identity (the observer's bound refetch): Calendar runs effects keyed on refetch.
  const queryRefetch = query.refetch;
  const refetch = useCallback(async () => {
    void markDiaryStale(queryClient, 'appointments');
    await queryRefetch();
  }, [queryClient, queryRefetch]);

  const removePortalBooking = useCallback((bookingId: number) => {
    setData((old) => ({ ...old, portalBookings: old.portalBookings.filter(b => b.id !== bookingId) }));
  }, [setData]);

  // ── Filter helpers (mirror the API-level filters applied during fetch) ──────
  // These ensure WS-injected items are held to the same practitioner + branch
  // constraints as the initial fetch, preventing cross-practitioner state pollution.
  const passesFilter = useCallback((apt: Appointment): boolean => {
    if (practitionerId !== null && apt.practitioner !== practitionerId) return false;
    const aptBranch = apt.branch_id ?? apt.clinic;
    if (clinicBranchId !== null && aptBranch !== clinicBranchId) return false;
    return true;
  }, [practitionerId, clinicBranchId]);

  const updateAppointmentInState = useCallback((updated: Appointment) => {
    setData((old) => {
      const prev = old.appointments;
      const fits          = passesFilter(updated);
      const existsInState = prev.some(a => a.id === updated.id);
      let next = prev;
      if (!fits &&  existsInState) next = prev.filter(a => a.id !== updated.id);  // evict (e.g. re-assigned away)
      if ( fits && !existsInState) next = [...prev, updated];                      // add  (e.g. re-assigned to current prac)
      if ( fits &&  existsInState) next = prev.map(appt => appt.id === updated.id ? updated : appt);  // normal update
      return next === prev ? old : { ...old, appointments: next };
    });
  }, [passesFilter, setData]);

  const addAppointmentToState = useCallback((appointment: Appointment) => {
    if (!passesFilter(appointment)) return;
    setData((old) => (old.appointments.some(a => a.id === appointment.id)
      ? old
      : { ...old, appointments: [...old.appointments, appointment] }));
  }, [passesFilter, setData]);

  const removeAppointmentFromState = useCallback((appointmentId: number) => {
    setData((old) => ({ ...old, appointments: old.appointments.filter(a => a.id !== appointmentId) }));
  }, [setData]);

  const appointments   = useMemo(() => data?.appointments ?? [], [data]);
  const portalBookings = useMemo(() => data?.portalBookings ?? [], [data]);

  return {
    appointments,
    portalBookings,
    // Loading: no data yet for this branch, range and filter. Rows of another branch or range are never shown in
    // the meantime (no placeholder data, P2 proposal §P2c).
    loading: query.isPending,
    error,
    truncated:  data?.truncated ?? false,
    totalCount: data?.totalCount ?? 0,
    limit:      data?.limit ?? 0,
    refetch,
    removePortalBooking,
    updateAppointmentInState,
    addAppointmentToState,
    removeAppointmentFromState,
  };
};
