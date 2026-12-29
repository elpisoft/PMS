/**
 * How a browser tab relates to the shared sign-in (client concern 7, 2026-12-25; part of auth plan task A4).
 *
 * Every tab of a browser shares one sign-in (the tokens live in `localStorage`). Each tab also has its own
 * `sessionStorage` marker, `session_active`, that is gone when the browser is closed: that is how a closed browser
 * signs the user out. A tab opened from the address bar, a bookmark or a `noopener` link has no marker either, so
 * until now every such tab wiped the shared tokens, public pages included. The user manual opened beside the app
 * ended the session of the app tab.
 *
 * The rules here:
 * - A tab with no marker on a PUBLIC page is a guest tab: it runs signed out in memory only. It never writes the
 *   shared storage, never sends the stored token and never refreshes or ends the shared session.
 * - A tab with no marker on an APP page still ends the shared session (the close-browser rule), and now tells the
 *   other tabs, which show a one-button dialog before they sign out.
 * - A different person signing in on this browser tells the other tabs too, so a tab never carries on as someone
 *   else. (The full account-switch guard is task A1; this is only the notice.)
 *
 * Events travel on a BroadcastChannel (storage events where it is missing) and carry no tokens, only what happened.
 * This module imports nothing from the app, so the store and axios can both use it.
 */
import type { StateStorage } from 'zustand/middleware';

/** Per-tab marker (in `sessionStorage`): present while this tab belongs to a sign-in. */
export const SESSION_MARKER_KEY = 'session_active';

// ─── Public pages ─────────────────────────────────────────────────────────────

/** Pages anyone can open, signed in or not. Anything not listed here is an app page (the safe default). */
const PUBLIC_PATHS = new Set([
  '/',
  '/user-manual', '/demo',
  '/login', '/register', '/register/success', '/register/set-password',
  '/forgot-password', '/forgot-password/otp', '/reset-password',
  '/features', '/pricing', '/roadmap', '/security',
  '/about', '/blog', '/contact',
  '/privacy-policy', '/terms-of-service', '/owasp-compliance', '/cookie-policy',
]);

/** Public pages that carry a link token below them, such as `/book/<token>`: the path itself and anything under it. */
const PUBLIC_PREFIXES = ['/book', '/portal', '/client-form', '/rebook', '/confirm', '/cancel'];

const normalisePath = (pathname: string): string => {
  const bare = (pathname.split(/[?#]/)[0] ?? '').toLowerCase().replace(/\/{2,}/g, '/');
  if (bare.length <= 1) return '/';
  return bare.replace(/\/+$/, '') || '/';
};

/**
 * True for a page that needs no sign-in. When the app gets a new public page, add it to the lists above; a page left
 * off the list behaves as an app page (a new tab opened on it ends the shared session, as before).
 */
export const isPublicPath = (pathname: string): boolean => {
  const path = normalisePath(pathname);
  if (PUBLIC_PATHS.has(path)) return true;
  return PUBLIC_PREFIXES.some((prefix) => path === prefix || path.startsWith(`${prefix}/`));
};

// ─── Guest tab ────────────────────────────────────────────────────────────────

let guestTab = false;

/** True while this tab runs apart from the shared sign-in. */
export const isGuestTab = (): boolean => guestTab;
export const enterGuestMode = (): void => { guestTab = true; };
export const leaveGuestMode = (): void => { guestTab = false; };

/**
 * Where the auth store keeps its persisted copy. A guest tab must not write it: the store rewrites it on every change,
 * and a guest tab's signed-out state would replace the sign-in of the tab that is really using it.
 */
export const tabAwareStorage: StateStorage = {
  getItem: (name) => localStorage.getItem(name),
  setItem: (name, value) => { if (!guestTab) localStorage.setItem(name, value); },
  removeItem: (name) => { if (!guestTab) localStorage.removeItem(name); },
};

// ─── Events between tabs ──────────────────────────────────────────────────────

export type SessionEvent =
  | { type: 'session-ended'; reason: 'new-tab' }   // another tab opened an app page and ended the shared session
  | { type: 'signed-in'; userId: string };         // someone signed in on this browser

const CHANNEL_NAME = 'malasakit-auth';
const EVENT_KEY = 'malasakit-auth-event';

let channel: BroadcastChannel | null | undefined;
let sent = 0;

const getChannel = (): BroadcastChannel | null => {
  if (channel === undefined) channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(CHANNEL_NAME) : null;
  return channel;
};

/** Reads an event from what arrived, ignoring anything that is not one of ours. */
const parseEvent = (data: unknown): SessionEvent | null => {
  if (!data || typeof data !== 'object') return null;
  const event = data as { type?: unknown; reason?: unknown; userId?: unknown };
  if (event.type === 'session-ended' && event.reason === 'new-tab') return { type: 'session-ended', reason: 'new-tab' };
  if (event.type === 'signed-in' && (typeof event.userId === 'string' || typeof event.userId === 'number')) {
    return { type: 'signed-in', userId: String(event.userId) };
  }
  return null;
};

/** Tells the other tabs. The sending tab never receives its own event. */
export const announceSessionEvent = (event: SessionEvent): void => {
  const message = { ...event, at: Date.now(), n: (sent += 1) }; // `at` and `n` make every storage write a change
  const bus = getChannel();
  if (bus) {
    bus.postMessage(message);
    return;
  }
  try {
    localStorage.setItem(EVENT_KEY, JSON.stringify(message));
    localStorage.removeItem(EVENT_KEY);
  } catch { /* storage unavailable: the other tabs find out when their next request is refused */ }
};

/** Calls `handler` for each event another tab sends. Returns the function that stops listening. */
export const listenForSessionEvents = (handler: (event: SessionEvent) => void): (() => void) => {
  const bus = getChannel();
  if (bus) {
    const onMessage = (message: MessageEvent) => {
      const event = parseEvent(message.data);
      if (event) handler(event);
    };
    bus.addEventListener('message', onMessage);
    return () => bus.removeEventListener('message', onMessage);
  }
  const onStorage = (change: StorageEvent) => {
    if (change.key !== EVENT_KEY || !change.newValue) return;
    let data: unknown = null;
    try { data = JSON.parse(change.newValue); } catch { return; }
    const event = parseEvent(data);
    if (event) handler(event);
  };
  window.addEventListener('storage', onStorage);
  return () => window.removeEventListener('storage', onStorage);
};

// ─── The notice a signed-in tab shows ─────────────────────────────────────────

export type SessionNoticeReason = 'new-tab' | 'other-user';

/** What a tab does with an event: the reason to show the notice, or null to carry on. */
export const noticeFor = (
  event: SessionEvent,
  tab: { signedIn: boolean; userId: string | null },
): SessionNoticeReason | null => {
  if (!tab.signedIn || guestTab) return null;
  if (event.type === 'session-ended') return 'new-tab';
  // The same person signing in again keeps this tab working: requests read the shared tokens on every call.
  return tab.userId !== null && tab.userId === event.userId ? null : 'other-user';
};

export type SessionNotice = { reason: SessionNoticeReason } | null;

let notice: SessionNotice = null;
const noticeListeners = new Set<() => void>();
const emitNotice = () => noticeListeners.forEach((listener) => listener());

export const getSessionNotice = (): SessionNotice => notice;

export const subscribeSessionNotice = (listener: () => void): (() => void) => {
  noticeListeners.add(listener);
  return () => { noticeListeners.delete(listener); };
};

/** Shows the notice. The first reason stays: a second event must not change what the person is reading. */
export const showSessionNotice = (reason: SessionNoticeReason): void => {
  if (notice) return;
  notice = { reason };
  emitNotice();
};

export const clearSessionNotice = (): void => {
  if (!notice) return;
  notice = null;
  emitNotice();
};

/**
 * True while this tab may use the stored tokens. A guest tab never may, and neither may a tab that is showing the
 * notice: another person's sign-in can already be in storage, and nothing this tab sends should go out under it.
 */
export const canUseSharedSession = (): boolean => !guestTab && notice === null;
