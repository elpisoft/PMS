/**
 * Shared cache rules for the Diary's data (P2, 2026-12-08).
 *
 * Appointments, blocks, notes and day statistics are cached with TanStack Query:
 *  - 30 seconds fresh: going back to a week or branch seen in the last 30 seconds shows it at once, without a request;
 *  - keys carry the signed-in user, branch, date range and practitioner, so no entry is shared between users, branches
 *    or filters; signing out clears the whole cache (auth.store.ts `queryClient.clear()`);
 *  - live updates (WebSocket) change the cached rows directly; a reconnect refetches what is on screen;
 *  - coming back to the window refetches data older than 30 seconds;
 *  - a request for a range or branch that is no longer shown is cancelled (AbortSignal), and a late response can
 *    never replace newer data, because every response is stored under the key it was requested for.
 * The backend stays authoritative: availability and conflicts are always checked by the server on save.
 */
import { hashKey } from '@tanstack/react-query';
import type { QueryClient, QueryKey } from '@tanstack/react-query';

export const DIARY_STALE_MS = 30_000;

export const diaryKeys = {
  all: ['diary'] as const,
  appointments: (userId: number | null, branch: number | null, start: string, end: string,
                 practitioner: number | null) =>
    ['diary', 'appointments', userId, branch, start, end, practitioner] as const,
  blocks: (userId: number | null, branch: number | null, start: string, end: string) =>
    ['diary', 'blocks', userId, branch, start, end] as const,
  notes: (userId: number | null, branch: number | null, start: string, end: string, practitioner: number | null) =>
    ['diary', 'notes', userId, branch, start, end, practitioner] as const,
  stats: (userId: number | null, branch: number | null, start: string, end: string) =>
    ['diary', 'stats', userId, branch, start, end] as const,
};

/** Retry network and server errors twice; never retry a refusal (400, 403, 404). */
export const retryDiary = (failureCount: number, error: unknown): boolean => {
  const status = (error as { response?: { status?: number } })?.response?.status;
  if (status !== undefined && status < 500) return false;
  return failureCount < 2;
};

/** True for a request cancelled because its range, branch or filter is no longer shown. */
export const isCancelled = (error: unknown): boolean => {
  const e = error as { name?: string; code?: string } | null;
  return e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED' || e?.name === 'AbortError';
};

/**
 * Mark the other cached entries of one kind as stale, without refetching them now. After a live update or an edit,
 * a cached week that is not on screen may be out of date; it is refetched when it is shown again. The entry on screen
 * (`current`) was just updated directly, so it keeps its freshness.
 */
export const markDiaryStale = (
  queryClient: QueryClient,
  kind: 'appointments' | 'blocks' | 'notes' | 'stats',
  current?: QueryKey,
) => {
  const currentHash = current ? hashKey(current) : null;
  return queryClient.invalidateQueries({
    queryKey: ['diary', kind],
    refetchType: 'none',
    predicate: (query) => query.queryHash !== currentHash,
  });
};

/** Refetch everything the Diary shows (after a socket reconnect), and mark the rest stale. */
export const refreshDiary = (queryClient: QueryClient) =>
  Promise.all([
    queryClient.invalidateQueries({ queryKey: diaryKeys.all }),
    queryClient.invalidateQueries({ queryKey: ['today-arrivals'] }),
  ]);
