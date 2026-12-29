import React, { useEffect, useRef, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { ShieldAlert } from 'lucide-react';
import { useAuthStore } from '@/store/auth.store';
import {
  clearSessionNotice,
  getSessionNotice,
  listenForSessionEvents,
  noticeFor,
  showSessionNotice,
  subscribeSessionNotice,
  type SessionNoticeReason,
} from '@/lib/tabSession';

/** What the dialog says about why the session ended (client concern 7, 2026-12-25). */
const SESSION_ENDED_MESSAGE: Record<SessionNoticeReason, string> = {
  'new-tab': 'Malasakit was opened in another tab or window, so your session in this tab has ended to protect your clinic’s records.',
  'other-user': 'Another person signed in to Malasakit on this browser, so your session in this tab has ended to protect your clinic’s records.',
};
const SESSION_ENDED_TITLE = 'Your session has ended';
const SESSION_ENDED_BUTTON = 'Okay, sign out';
const UNSAVED_WARNING = 'Changes you had not saved on this page will be lost.';

/** The dialog on its own: one message and one button, no way to close it or to carry on. */
export const SessionEndedDialog: React.FC<{ reason: SessionNoticeReason; onConfirm: () => void }> = ({ reason, onConfirm }) => {
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => { buttonRef.current?.focus(); }, []);

  return (
    <div
      className="fixed inset-0 z-99999 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      // A click anywhere but the button must not take focus away from it.
      onMouseDown={(event) => { if (event.target !== buttonRef.current) event.preventDefault(); }}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="session-ended-title"
        aria-describedby="session-ended-message"
        className="relative bg-white rounded-xl shadow-2xl w-full max-w-md p-6"
        // One button, so Tab has nowhere to go; Escape is not handled on purpose.
        onKeyDown={(event) => { if (event.key === 'Tab') event.preventDefault(); }}
      >
        <div className="flex items-center justify-center w-14 h-14 rounded-full bg-amber-50 mx-auto mb-4">
          <ShieldAlert className="w-7 h-7 text-amber-500" aria-hidden="true" />
        </div>

        <div className="text-center mb-6">
          <h2 id="session-ended-title" className="text-lg font-semibold text-gray-900 mb-2">
            {SESSION_ENDED_TITLE}
          </h2>
          <p id="session-ended-message" className="text-sm text-gray-600">
            {SESSION_ENDED_MESSAGE[reason]}
          </p>
          <p className="text-sm text-gray-500 mt-2">{UNSAVED_WARNING}</p>
        </div>

        <button
          ref={buttonRef}
          type="button"
          onClick={onConfirm}
          className="w-full px-4 py-3 rounded-xl bg-sky-600 text-sm font-semibold text-white hover:bg-sky-700 focus:outline-none focus:ring-2 focus:ring-sky-300 transition-colors"
        >
          {SESSION_ENDED_BUTTON}
        </button>
      </div>
    </div>
  );
};

/** Leaves this tab's sign-in (the shared tokens are not touched) and replaces the page with the sign-in page. */
const signOutThisTab = () => {
  useAuthStore.getState().leaveSharedSession();
  clearSessionNotice();
  window.location.assign('/login');
};

/**
 * Shown over the whole app when this tab's session was ended by another tab: an app page opened in a new tab, or
 * someone else signing in on this browser. Mounted once, from `main.tsx`, outside the router.
 */
export const SessionEndedModal: React.FC = () => {
  const notice = useSyncExternalStore(subscribeSessionNotice, getSessionNotice, getSessionNotice);

  useEffect(() => listenForSessionEvents((event) => {
    const { isAuthenticated, user } = useAuthStore.getState();
    const reason = noticeFor(event, { signedIn: isAuthenticated, userId: user ? String(user.id) : null });
    if (reason) showSessionNotice(reason);
  }), []);

  // Nothing behind the dialog can be reached with the mouse, the keyboard or a screen reader while it is open.
  useEffect(() => {
    if (!notice) return;
    const app = document.getElementById('root');
    app?.setAttribute('inert', '');
    return () => app?.removeAttribute('inert');
  }, [notice]);

  if (!notice) return null;
  return createPortal(<SessionEndedDialog reason={notice.reason} onConfirm={signOutThisTab} />, document.body);
};
