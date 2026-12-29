import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import toast from 'react-hot-toast';
import { normalizeRolesDeep } from '@/lib/roles';
import { canUseSharedSession } from '@/lib/tabSession';

const getApiBaseUrl = (): string => {
  const envUrl = import.meta.env.VITE_API_BASE_URL;
  if (envUrl && !envUrl.includes('127.0.0.1') && !envUrl.includes('localhost') && !envUrl.startsWith('/')) {
    return envUrl;
  }
  if (typeof window !== 'undefined' && (window.location.hostname.includes('malasakitsystems.com') || window.location.hostname.includes('vercel.app'))) {
    return 'https://malasakit-webservice.onrender.com/api';
  }
  return '/api';
};

const API_BASE_URL = getApiBaseUrl();

export const axiosInstance = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  // Note: Do NOT set default Content-Type here - let axios determine it automatically
  // based on the request body (JSON vs FormData)
});

// ─── Helper: get token from any known storage location ────────────────────────
const getStoredToken = (): string | null => {
  // 1. Direct key (authService.ts stores here)
  const direct = localStorage.getItem('access_token');
  if (direct) return direct;

  // 2. Zustand persisted store (auth.store.ts may persist here)
  try {
    const authStorage = localStorage.getItem('auth-storage');
    if (authStorage) {
      const parsed = JSON.parse(authStorage);
      const token =
        parsed?.state?.tokens?.access ||
        parsed?.tokens?.access ||
        null;
      if (token) return token;
    }
  } catch {
    // ignore parse errors
  }

  return null;
};

// ─── Request interceptor — attach token ───────────────────────────────────────
// `synchronous: true` is accurate (the interceptor only reads localStorage) and it matters: axios 1.13.3 chains
// asynchronous request interceptors in a way that discards the value a response interceptor recovers with, so a
// request retried after a silent refresh resolved with its own config instead of the response. Keep every request
// interceptor on this instance synchronous while axios 1.13.3 is installed (print remediation follow-up, 2026-12-05).
axiosInstance.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    // A guest tab (a public page opened in a new tab) and a tab showing the "session ended" dialog do not use the
    // stored sign-in: it belongs to another tab, or to another person (client concern 7, 2026-12-25).
    const token = canUseSharedSession() ? getStoredToken() : null;
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error: AxiosError) => Promise.reject(error),
  { synchronous: true }
);

// ─── Silent session refresh ───────────────────────────────────────────────────
// The backend rotates refresh tokens and blacklists the old one (SIMPLE_JWT ROTATE_REFRESH_TOKENS and
// BLACKLIST_AFTER_ROTATION). So (print remediation follow-up, 2026-12-05):
// - one refresh at a time in this tab; requests that meet a 401 meanwhile wait for it and reuse its token;
// - the rotated refresh token is stored, or the next refresh would be refused and end the session;
// - a request sent with a token that has since been replaced is retried with the current one, without a refresh.
// Only a refused refresh ends the session. A network or server error during refresh keeps it, and the caller gets a
// retryable error built on its own request (the refresh request's config holds the refresh token).
type RetryableRequest = InternalAxiosRequestConfig & { _retry?: boolean };

const getStoredRefreshToken = (): string | null => {
  const direct = localStorage.getItem('refresh_token');
  if (direct) return direct;
  try {
    const authStorage = localStorage.getItem('auth-storage');
    if (authStorage) {
      const parsed = JSON.parse(authStorage);
      return parsed?.state?.tokens?.refresh || parsed?.tokens?.refresh || null;
    }
  } catch {
    // ignore parse errors
  }
  return null;
};

/** The refresh endpoint answered without an access token. */
class InvalidRefreshResponseError extends Error {}

const storeRefreshedTokens = (access: string, refresh: string | null) => {
  localStorage.setItem('access_token', access);
  if (refresh) localStorage.setItem('refresh_token', refresh);
  // Also update Zustand persisted storage if present
  try {
    const authStorage = localStorage.getItem('auth-storage');
    if (authStorage) {
      const parsed = JSON.parse(authStorage);
      if (parsed?.state?.tokens) {
        parsed.state.tokens.access = access;
        if (refresh) parsed.state.tokens.refresh = refresh;
        localStorage.setItem('auth-storage', JSON.stringify(parsed));
      }
    }
  } catch { /* ignore */ }
};

let refreshInFlight: Promise<string> | null = null;

/** Refresh the access token once for every request waiting on it. Resolves with the new access token. */
const refreshAccessToken = (refreshToken: string): Promise<string> => {
  if (!refreshInFlight) {
    refreshInFlight = axios
      .post(`${API_BASE_URL}/auth/token/refresh/`, { refresh: refreshToken }, { timeout: 30000 })
      .then((response) => {
        const { access, refresh } = (response.data ?? {}) as { access?: unknown; refresh?: unknown };
        if (typeof access !== 'string' || !access) throw new InvalidRefreshResponseError('No access token in the refresh response');
        storeRefreshedTokens(access, typeof refresh === 'string' && refresh ? refresh : null);
        return access;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
};

/** The server refused the refresh token (expired, blacklisted, invalid): the session is over. */
const isRefreshRefused = (error: unknown): boolean =>
  error instanceof InvalidRefreshResponseError ||
  (axios.isAxiosError(error) && (error.response?.status === 400 || error.response?.status === 401));

/** A refresh that failed for another reason (network, timeout, server error), reported on the caller's request. */
const refreshUnavailableError = (refreshError: unknown, request: RetryableRequest): AxiosError => {
  const source = axios.isAxiosError(refreshError) ? refreshError : undefined;
  const response = source?.response ? { ...source.response, config: request, request: undefined } : undefined;
  return new AxiosError(source?.message ?? 'Session refresh failed', source?.code, request, undefined, response);
};

// ─── Hand-off between tabs after a refused refresh (A3a, 2026-12-06) ─────────
// Every tab shares the tokens in localStorage. When two tabs refresh with the same refresh token, the server accepts
// one and refuses the other (401), and the loser's refusal can arrive a few milliseconds before the winner's new
// token is visible to it (Firefox especially). So a refused tab first waits briefly for another tab's newer refresh
// token and carries on with it; it signs out only if the stored token is still the refused one (or was removed by
// a sign-out elsewhere) when the grace period ends. Plan: AUTHENTICATION_HARDENING_PLAN.md, 8.3 (Task D) and 8.4.
export const REFRESH_HANDOFF = { graceMs: 3000, pollMs: 100 };

/** True when another tab has stored a different refresh token than the refused one. */
export const isRefreshTokenReplaced = (refused: string): boolean => {
  const stored = getStoredRefreshToken();
  return !!stored && stored !== refused;
};

/**
 * After a refused refresh: resolves true as soon as another tab stores a newer refresh token, or false once the
 * grace period ends (or the tokens are removed, i.e. the session was ended elsewhere). Watches the `storage` event
 * and re-reads on a short poll, because a write by another tab can become visible before its event arrives.
 */
export const waitForRefreshTokenReplacement = (refused: string): Promise<boolean> =>
  new Promise((resolve) => {
    const deadline = Date.now() + REFRESH_HANDOFF.graceMs;
    /** true: replaced; false: removed or grace period over; null: keep waiting. */
    const outcome = (): boolean | null => {
      const stored = getStoredRefreshToken();
      if (stored && stored !== refused) return true;
      if (!stored || Date.now() >= deadline) return false;
      return null;
    };
    const now = outcome();
    if (now !== null) {
      resolve(now);
      return;
    }
    const check = () => {
      const result = outcome();
      if (result === null) return;
      clearInterval(timer);
      window.removeEventListener('storage', check);
      resolve(result);
    };
    const timer = setInterval(check, REFRESH_HANDOFF.pollMs);
    window.addEventListener('storage', check);
  });

/**
 * Ends the session after a refused refresh, unless another tab has meanwhile stored a newer refresh token: that token
 * is never deleted. Returns false (nothing cleared) in that case.
 */
const endSession = (refused: string): boolean => {
  if (isRefreshTokenReplaced(refused)) return false;
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('user');
  localStorage.removeItem('auth-storage');
  window.location.href = '/login';
  return true;
};

// ─── Response interceptor — token refresh + 401 handling ─────────────────────
axiosInstance.interceptors.response.use(
  (response) => {
    // Legacy role codes (ADMIN, ADMIN_ASSISTANT) are shown as Owner / Branch Manager everywhere.
    response.data = normalizeRolesDeep(response.data);
    return response;
  },
  async (error: AxiosError) => {
    const responseData = error.response?.data as { error?: string; message?: string; detail?: string } | undefined;

    if (error.response?.status === 403 && responseData?.detail?.includes('Your subscription has ended')) {
      toast.error(responseData.detail, { id: 'subscription-expired-error' });
      return Promise.reject(error);
    }

    const originalRequest = error.config as RetryableRequest | undefined;

    // Those tabs never refresh the shared tokens or end the shared session, so a refused request just fails here.
    if (error.response?.status === 401 && originalRequest && !originalRequest._retry && canUseSharedSession()) {
      originalRequest._retry = true;
      const refreshToken = getStoredRefreshToken();

      if (refreshToken) {
        const currentToken = getStoredToken();
        const sentWithCurrentToken = originalRequest.headers?.get('Authorization') === `Bearer ${currentToken}`;
        try {
          // Sent with a token another request has already replaced: the retry below is enough.
          if (!currentToken || sentWithCurrentToken) await refreshAccessToken(refreshToken);
        } catch (refreshError) {
          if (!isRefreshRefused(refreshError)) return Promise.reject(refreshUnavailableError(refreshError, originalRequest));
          // Refused. If another tab refreshed first (and its refresh blacklisted this tab's copy), its newer refresh
          // token is stored now or within the grace period: retry with it instead of ending the session (A3a).
          if (!(await waitForRefreshTokenReplacement(refreshToken)) && endSession(refreshToken)) {
            // Still the refused token after the grace period: the session is over.
            return Promise.reject(error);
          }
        }
        // The request interceptor attaches the current access token.
        return axiosInstance(originalRequest);
      }
    }

    return Promise.reject(error);
  }
);

export default axiosInstance;