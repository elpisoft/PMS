import axios from 'axios';
import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { User, AuthTokens, AuthState } from '@/types';
import { authService } from '@/services/authService';
import { queryClient } from '@/lib/queryClient';
import { invalidateClinicSettingsCache } from '@/hooks/useClinicSettings';
import { resetClinicUsersCache } from '@/features/appointments/hooks/useClinicUsers';
import { normalizeUser } from '@/lib/roles';
import { isRefreshTokenReplaced, waitForRefreshTokenReplacement } from '@/lib/axios';
import {
  SESSION_MARKER_KEY, announceSessionEvent, enterGuestMode, isGuestTab, isPublicPath, leaveGuestMode, tabAwareStorage,
} from '@/lib/tabSession';

const AUTH_API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api';

/**
 * The Diary's remembered practitioner filter (diary_practitioner_<userId>_<branchId>) lasts for the signed-in session
 * only: cleared at sign-out for every role (owner decision, 2026-12-08).
 */
const clearRememberedDiaryFilter = (userId: string | number | null | undefined) => {
  if (userId == null) return;
  const prefix = `diary_practitioner_${userId}_`;
  Object.keys(localStorage)
    .filter((key) => key.startsWith(prefix))
    .forEach((key) => localStorage.removeItem(key));
};

/** Attempt a silent access-token refresh. Returns new access token or null on failure. */
async function silentRefresh(): Promise<string | null> {
  const refreshToken =
    localStorage.getItem('refresh_token') ??
    (() => {
      try {
        const s = localStorage.getItem('auth-storage');
        if (s) {
          const p = JSON.parse(s);
          return p?.state?.tokens?.refresh || p?.tokens?.refresh || null;
        }
      } catch { /* ignore */ }
      return null;
    })();

  if (!refreshToken) return null;

  try {
    const res = await axios.post(`${AUTH_API_BASE}/auth/token/refresh/`, { refresh: refreshToken });
    const newAccess: string   = res.data.access;
    const newRefresh: string  = res.data.refresh ?? refreshToken;

    localStorage.setItem('access_token',  newAccess);
    localStorage.setItem('refresh_token', newRefresh);

    // Patch Zustand persisted store
    try {
      const raw = localStorage.getItem('auth-storage');
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed?.state?.tokens) {
          parsed.state.tokens.access  = newAccess;
          parsed.state.tokens.refresh = newRefresh;
          localStorage.setItem('auth-storage', JSON.stringify(parsed));
        }
      }
    } catch { /* ignore */ }

    return newAccess;
  } catch (error) {
    // Another tab may have used this refresh token first (tabs loading together after the access token expired).
    // If it stores its newer pair, now or within the grace period after a refusal, use that pair: returning null
    // here makes verifyAuth() call logout(), which would delete the newer tokens for every tab (A3a, 2026-12-06).
    const refused = axios.isAxiosError(error) && (error.response?.status === 400 || error.response?.status === 401);
    const replaced = refused ? await waitForRefreshTokenReplacement(refreshToken) : isRefreshTokenReplaced(refreshToken);
    return replaced ? localStorage.getItem('access_token') : null;
  }
}

interface AuthStore extends AuthState {
  setAuth: (user: User, tokens: AuthTokens) => void;
  logout: () => void;
  /**
   * Ends this tab's use of the sign-in without touching the shared tokens (they may be gone already, or belong to
   * whoever signed in elsewhere). Used by the "session ended" dialog; the page is replaced right after.
   */
  leaveSharedSession: () => void;
  updateUser: (user: User) => void;
  setLoading: (isLoading: boolean) => void;
  verifyAuth: () => Promise<boolean>;
  /** Fetch the latest user data (including permissions_map) from /auth/me/ and update the store. */
  refreshPermissions: () => Promise<void>;
  /**
   * Increments on every successful permissions refresh.
   * Components that show permission data can watch this to re-fetch when
   * an external session updates permissions via the WebSocket event.
   * Not persisted — resets to 0 on page reload.
   */
  permissionsVersion: number;
}

export const useAuthStore = create<AuthStore>()(
  persist(
    (set, get) => ({
      user: null,
      tokens: null,
      isAuthenticated: false,
      isLoading: true,
      permissionsVersion: 0,

      setAuth: (rawUser, tokens) => {
        const user = normalizeUser(rawUser);
        // Signing in makes this tab part of the shared sign-in (a tab opened on a public page ran apart from it).
        leaveGuestMode();
        const before = get();
        const isNewSignIn = !(before.isAuthenticated && String(before.user?.id) === String(user.id));
        localStorage.setItem('access_token', tokens.access);
        localStorage.setItem('refresh_token', tokens.refresh);
        localStorage.setItem('user', JSON.stringify(user));
        // Reset the inactivity timer when logging in
        localStorage.setItem('last_activity', String(Date.now()));
        // Mark the session as active. sessionStorage is cleared automatically
        // when the browser is closed, ensuring users must log in again.
        sessionStorage.setItem(SESSION_MARKER_KEY, '1');
        set({
          user,
          tokens,
          isAuthenticated: true,
          isLoading: false,
        });
        // Tell the other tabs. One that belongs to a different person shows the "session ended" dialog; one that
        // belongs to the same person carries on (client concern 7). Saving the same user again says nothing.
        if (isNewSignIn) announceSessionEvent({ type: 'signed-in', userId: String(user.id) });
      },

      logout: () => {
        clearRememberedDiaryFilter(get().user?.id);
        // A guest tab does not belong to the shared sign-in, so it never ends it.
        if (!isGuestTab()) {
          localStorage.removeItem('access_token');
          localStorage.removeItem('refresh_token');
          localStorage.removeItem('user');
          localStorage.removeItem('auth-storage');
          localStorage.removeItem('last_activity');
        }
        sessionStorage.removeItem(SESSION_MARKER_KEY);
        // Clear all React Query caches to prevent cross-clinic data leakage
        queryClient.clear();
        // Reset module-level clinic settings cache
        invalidateClinicSettingsCache();
        // Reset the module-level staff list used by the block-event pickers (P2: it was kept across sign-ins, so a
        // different user signing in on the same tab could see the previous customer's staff list).
        resetClinicUsersCache();
        set({
          user: null,
          tokens: null,
          isAuthenticated: false,
          isLoading: false,
        });
      },

      leaveSharedSession: () => {
        clearRememberedDiaryFilter(get().user?.id);
        // Guest first, so the signed-out state below is not written over the shared copy of the sign-in.
        enterGuestMode();
        sessionStorage.removeItem(SESSION_MARKER_KEY);
        queryClient.clear();
        invalidateClinicSettingsCache();
        resetClinicUsersCache();
        set({
          user: null,
          tokens: null,
          isAuthenticated: false,
          isLoading: false,
        });
      },

      updateUser: (rawUser) => {
        const user = normalizeUser(rawUser);
        // 1. Update standalone 'user' key
        localStorage.setItem('user', JSON.stringify(user));

        // 2. CRITICAL: Also patch the zustand persisted 'auth-storage' key
        //    so that on page refresh, rehydration uses the updated user
        try {
          const raw = localStorage.getItem('auth-storage');
          if (raw) {
            const parsed = JSON.parse(raw);
            parsed.state = { ...parsed.state, user };
            localStorage.setItem('auth-storage', JSON.stringify(parsed));
          }
        } catch (e) {
          console.error('Failed to patch auth-storage:', e);
        }

        // 3. Update zustand in-memory state
        set({ user });
      },

      setLoading: (isLoading) => {
        set({ isLoading });
      },

      refreshPermissions: async () => {
        const token = localStorage.getItem('access_token');
        if (!token) return;
        try {
          const freshUser = await authService.getMe(token);
          get().updateUser(freshUser);
          // Increment version so subscribed components (e.g. Permissions.tsx)
          // know to re-fetch their own data.
          set((state) => ({ permissionsVersion: state.permissionsVersion + 1 }));
          console.debug('🔄 [auth] Permissions refreshed from /auth/me/');
        } catch (err) {
          console.warn('⚠️ [auth] Could not refresh permissions:', err);
        }
      },

      verifyAuth: async () => {
        console.log('🔐 Verifying authentication...');

        // No marker: this tab did not sign in and was not opened from a tab that did (a new tab from the address bar,
        // a bookmark or a noopener link), or the browser was closed since (sessionStorage is wiped with it).
        if (!sessionStorage.getItem(SESSION_MARKER_KEY)) {
          if (isPublicPath(window.location.pathname)) {
            // A public page (the user manual, the video guides, the landing page, booking links) must never end a
            // sign-in used in another tab. This tab runs signed out, in memory only: the shared tokens stay where
            // they are and nothing is persisted from here (client concern 7, 2026-12-25).
            enterGuestMode();
            set({ isAuthenticated: false, isLoading: false, user: null, tokens: null });
            return false;
          }
          // An app page: the close-browser rule. End the shared sign-in, and tell the other tabs why.
          const hadSession = !!(localStorage.getItem('access_token') || localStorage.getItem('refresh_token'));
          localStorage.removeItem('access_token');
          localStorage.removeItem('refresh_token');
          localStorage.removeItem('user');
          localStorage.removeItem('auth-storage');
          set({ isAuthenticated: false, isLoading: false, user: null, tokens: null });
          if (hadSession) announceSessionEvent({ type: 'session-ended', reason: 'new-tab' });
          return false;
        }

        const token        = localStorage.getItem('access_token');
        const refreshToken = localStorage.getItem('refresh_token');

        if (!token && !refreshToken) {
          console.log('❌ No credentials found');
          set({ isAuthenticated: false, isLoading: false, user: null, tokens: null });
          return false;
        }

        // Resolve a valid access token — refresh silently if expired.
        let activeToken: string | null = token;

        if (token) {
          const tokenCheck = await authService.verifyToken(token);
          if (!tokenCheck.valid) {
            console.log('🔄 Access token expired — attempting silent refresh...');
            activeToken = await silentRefresh();
            if (!activeToken) {
              console.log('❌ Silent refresh failed — logging out');
              get().logout();
              return false;
            }
            console.log('✅ Token silently refreshed');
          }
        } else {
          // No access token but have refresh token — try to obtain new tokens.
          console.log('🔄 No access token — attempting silent refresh...');
          activeToken = await silentRefresh();
          if (!activeToken) {
            console.log('❌ Silent refresh failed — logging out');
            get().logout();
            return false;
          }
        }

        try {
          // ── CRITICAL: Fetch FRESH user data from server ─────────────────
          // This ensures the latest permissions_map is applied even if the
          // admin changed the user's permission group since last login.
          let freshUser: User;
          try {
            freshUser = await authService.getMe(activeToken!);
            console.log('✅ Token valid, session refreshed with latest permissions');
          } catch (meError) {
            // Fallback to cached user only if /auth/me/ is unreachable (offline)
            console.warn('⚠️ Could not refresh user from server, using cached data:', meError);
            const userStr = localStorage.getItem('user');
            if (!userStr) {
              get().logout();
              return false;
            }
            freshUser = JSON.parse(userStr);
          }

          freshUser = normalizeUser(freshUser);

          // Sync fresh user to localStorage for subsequent cold-starts
          localStorage.setItem('user', JSON.stringify(freshUser));

          set({
            user: freshUser,
            tokens: {
              access:  activeToken!,
              refresh: localStorage.getItem('refresh_token')!,
            },
            isAuthenticated: true,
            isLoading: false,
          });
          return true;
        } catch (error: any) {
          console.error('❌ Auth verification failed:', error);
          if (error.response) {
            console.error('Response error:', error.response.status, error.response.data);
          } else if (error.request) {
            console.error('Request error - no response received');
          } else {
            console.error('Error:', error.message);
          }
          get().logout();
          return false;
        }
      },
    }),
    {
      name: 'auth-storage',
      // Not `localStorage` itself: a guest tab (public page opened in a new tab) must not rewrite the shared copy.
      storage: createJSONStorage(() => tabAwareStorage),
      partialize: (state) => ({
        user: state.user,
        tokens: state.tokens,
        isAuthenticated: state.isAuthenticated,
      }),
      // A cached login from before the Owner / Branch Manager rename still holds the old role codes.
      merge: (persisted, current) => {
        const saved = (persisted ?? {}) as Partial<AuthState>;
        return { ...current, ...saved, user: saved.user ? normalizeUser(saved.user) : (current.user ?? null) };
      },
    }
  )
);