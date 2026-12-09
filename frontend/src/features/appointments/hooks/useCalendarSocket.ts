/**
 * useCalendarSocket — real-time calendar synchronisation via WebSocket.
 *
 * Connects to  ws/calendar/  using the same JWT-subprotocol auth as the
 * existing notification and chat WebSocket hooks.  On receiving a
 * calendar.update event the appropriate state-update handler is called so
 * the calendar grid refreshes instantly — no full refetch required.
 *
 * Reconnection uses exponential back-off (3 s → … → 48 s). P2 (2026-12-08): it keeps retrying while the tab is
 * visible (before P2 it gave up after 5 tries and the Diary silently stopped updating), reconnects at once when the
 * tab becomes visible again, and stops for good when the server closes with 4001 (account deactivated or no longer
 * allowed a socket). After a reconnect `onReconnect` runs, so the Diary refetches what may have changed meanwhile.
 * Handler callbacks are kept in a ref so they never force a reconnect.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type { Appointment, BlockAppointment, CalendarNote } from '@/types';

const WS_BASE     = (import.meta.env.VITE_WS_URL as string | undefined) ?? 'ws://127.0.0.1:8000';
const BASE_DELAY_MS = 3_000;
const MAX_DELAY_MS  = 48_000;
/** Close code the server uses when the user may no longer hold a socket (S3-F). Never retried. */
const CLOSE_NOT_ALLOWED = 4001;

// ── Token helper (mirrors the pattern used in useWebSocket.ts) ────────────────
const getToken = (): string | null => {
  const direct = localStorage.getItem('access_token');
  if (direct) return direct;
  try {
    const raw = localStorage.getItem('auth-storage');
    if (raw) {
      const parsed = JSON.parse(raw);
      return parsed?.state?.tokens?.access ?? parsed?.tokens?.access ?? null;
    }
  } catch { /* ignore */ }
  return null;
};

// ── Types ─────────────────────────────────────────────────────────────────────

export interface CalendarSocketHandlers {
  /** Called when a new appointment is created by any user in the clinic. */
  onAppointmentCreated?:  (apt: Appointment)        => void;
  /** Called when an existing appointment is updated (any field). */
  onAppointmentUpdated?:  (apt: Appointment)        => void;
  /** Called when an appointment is deleted; receives its numeric id. */
  onAppointmentDeleted?:  (id: number)              => void;
  /** Called when a new block-appointment event is created. */
  onBlockCreated?:        (block: BlockAppointment) => void;
  /** Called when an existing block-appointment event is updated. */
  onBlockUpdated?:        (block: BlockAppointment) => void;
  /** Called when a block-appointment event is deleted; receives its numeric id. */
  onBlockDeleted?:        (id: number)              => void;
  /** Called when a new patient record is created via portal booking. */
  onPatientCreated?:      () => void;
  /** Called when a new calendar note is created. */
  onNoteCreated?:         (note: CalendarNote) => void;
  /** Called when a calendar note is updated. */
  onNoteUpdated?:         (note: CalendarNote) => void;
  /** Called when a calendar note is deleted; receives its numeric id. */
  onNoteDeleted?:         (id: number)         => void;
  /** Called when the socket connects again after a drop (events may have been missed meanwhile). */
  onReconnect?:           () => void;
}

// ── Hook ──────────────────────────────────────────────────────────────────────

/**
 * Establishes and maintains a WebSocket connection to  ws/calendar/.
 * Returns `{ isConnected }` so the parent can render a live-status indicator.
 *
 * @example
 * const { isConnected } = useCalendarSocket({
 *   onAppointmentCreated: addAppointmentToState,
 *   onAppointmentUpdated: updateAppointmentInState,
 *   onAppointmentDeleted: removeAppointmentFromState,
 *   onBlockCreated:       addBlockAppointmentToState,
 *   onBlockUpdated:       updateBlockAppointmentInState,
 *   onBlockDeleted:       removeBlockAppointmentFromState,
 * });
 */
export const useCalendarSocket = ({
  onAppointmentCreated,
  onAppointmentUpdated,
  onAppointmentDeleted,
  onBlockCreated,
  onBlockUpdated,
  onBlockDeleted,
  onPatientCreated,
  onNoteCreated,
  onNoteUpdated,
  onNoteDeleted,
  onReconnect,
}: CalendarSocketHandlers): { isConnected: boolean } => {
  const wsRef        = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mountedRef   = useRef(true);
  const retriesRef   = useRef(0);
  const connectedOnceRef = useRef(false);   // a later open is a reconnect
  const stoppedRef   = useRef(false);       // closed with CLOSE_NOT_ALLOWED: never reconnect
  const [isConnected, setIsConnected] = useState(false);

  // Keep handler callbacks in a ref so they stay fresh without triggering
  // a reconnect whenever the parent re-renders.
  const handlersRef = useRef<CalendarSocketHandlers>({
    onAppointmentCreated,
    onAppointmentUpdated,
    onAppointmentDeleted,
    onBlockCreated,
    onBlockUpdated,
    onBlockDeleted,
    onPatientCreated,
    onNoteCreated,
    onNoteUpdated,
    onNoteDeleted,
    onReconnect,
  });

  useEffect(() => {
    handlersRef.current = {
      onAppointmentCreated,
      onAppointmentUpdated,
      onAppointmentDeleted,
      onBlockCreated,
      onBlockUpdated,
      onBlockDeleted,
      onPatientCreated,
      onNoteCreated,
      onNoteUpdated,
      onNoteDeleted,
      onReconnect,
    };
  }, [
    onAppointmentCreated,
    onAppointmentUpdated,
    onAppointmentDeleted,
    onBlockCreated,
    onBlockUpdated,
    onBlockDeleted,
    onPatientCreated,
    onNoteCreated,
    onNoteUpdated,
    onNoteDeleted,
    onReconnect,
  ]);

  // ── Cleanup helper ────────────────────────────────────────────────────────

  const cleanup = useCallback(() => {
    if (reconnectRef.current) {
      clearTimeout(reconnectRef.current);
      reconnectRef.current = null;
    }
    if (wsRef.current) {
      wsRef.current.onopen    = null;
      wsRef.current.onmessage = null;
      wsRef.current.onerror   = null;
      wsRef.current.onclose   = null;
      wsRef.current.close();
      wsRef.current = null;
    }
  }, []);

  // ── Connect ───────────────────────────────────────────────────────────────

  const connect = useCallback(() => {
    if (!mountedRef.current) return;

    // Don't open a second socket while one is already connecting / open.
    if (
      wsRef.current &&
      (wsRef.current.readyState === WebSocket.OPEN ||
       wsRef.current.readyState === WebSocket.CONNECTING)
    ) return;

    if (stoppedRef.current) return;

    const token = getToken();
    if (!token) {
      // Token not ready yet — retry shortly.
      reconnectRef.current = setTimeout(() => {
        if (mountedRef.current) connect();
      }, 1_000);
      return;
    }

    // Pass the JWT as a WebSocket subprotocol — the server reads it from the
    // Sec-WebSocket-Protocol header and never from the URL, so it won't
    // appear in access logs or browser history.
    const ws = new WebSocket(`${WS_BASE}/ws/calendar/`, ['bearer', token]);
    wsRef.current = ws;

    ws.onopen = () => {
      if (!mountedRef.current) return;
      retriesRef.current = 0;
      setIsConnected(true);
      if (connectedOnceRef.current) handlersRef.current.onReconnect?.();
      connectedOnceRef.current = true;
    };

    ws.onmessage = (event) => {
      if (!mountedRef.current) return;
      try {
        const msg = JSON.parse(event.data as string) as {
          type:  string;
          event: string;
          data:  unknown;
        };

        // Silently discard anything that isn't our calendar update event
        // (e.g. the pong response to keepalive pings).
        if (msg.type !== 'calendar.update') return;

        const h = handlersRef.current;

        switch (msg.event) {
          case 'APPOINTMENT_CREATED':
            h.onAppointmentCreated?.(msg.data as Appointment);
            break;
          case 'APPOINTMENT_UPDATED':
            h.onAppointmentUpdated?.(msg.data as Appointment);
            break;
          case 'APPOINTMENT_DELETED':
            h.onAppointmentDeleted?.((msg.data as { id: number }).id);
            break;
          case 'BLOCK_CREATED':
            h.onBlockCreated?.(msg.data as BlockAppointment);
            break;
          case 'BLOCK_UPDATED':
            h.onBlockUpdated?.(msg.data as BlockAppointment);
            break;
          case 'BLOCK_DELETED':
            h.onBlockDeleted?.((msg.data as { id: number }).id);
            break;
          case 'PATIENT_CREATED':
            h.onPatientCreated?.();
            break;
          case 'NOTE_CREATED':
            h.onNoteCreated?.(msg.data as CalendarNote);
            break;
          case 'NOTE_UPDATED':
            h.onNoteUpdated?.(msg.data as CalendarNote);
            break;
          case 'NOTE_DELETED':
            h.onNoteDeleted?.((msg.data as { id: number }).id);
            break;
          default:
            break;
        }
      } catch {
        // Ignore malformed frames.
      }
    };

    ws.onerror = () => {
      // Let onclose handle the reconnect schedule.
      ws.close();
    };

    ws.onclose = (event: CloseEvent) => {
      if (!mountedRef.current) return;
      wsRef.current = null;
      setIsConnected(false);
      if (event.code === CLOSE_NOT_ALLOWED) {
        stoppedRef.current = true;
        return;
      }
      retriesRef.current += 1;
      // A hidden tab waits: it reconnects as soon as it is visible again (see the visibility effect).
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;

      // Exponential back-off: 3 s → 6 s → 12 s → 24 s → 48 s, then every 48 s
      const delay = Math.min(BASE_DELAY_MS * 2 ** Math.min(retriesRef.current - 1, 5), MAX_DELAY_MS);
      reconnectRef.current = setTimeout(() => {
        if (mountedRef.current) connect();
      }, delay);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Mount / unmount ───────────────────────────────────────────────────────

  // Back on the tab: reconnect at once instead of waiting for the back-off timer.
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== 'visible' || !mountedRef.current || stoppedRef.current) return;
      if (wsRef.current) return;   // open or connecting
      if (reconnectRef.current) {
        clearTimeout(reconnectRef.current);
        reconnectRef.current = null;
      }
      retriesRef.current = 0;
      connect();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [connect]);

  useEffect(() => {
    mountedRef.current = true;
    retriesRef.current = 0;
    stoppedRef.current = false;
    connectedOnceRef.current = false;

    // Short initial delay to ensure the JWT is available in localStorage
    // before attempting the first connection.
    reconnectRef.current = setTimeout(() => {
      if (mountedRef.current) connect();
    }, 300);

    return () => {
      mountedRef.current = false;
      cleanup();
    };
  }, [connect, cleanup]);

  return { isConnected };
};
