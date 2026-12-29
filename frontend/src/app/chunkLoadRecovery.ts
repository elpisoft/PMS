import { lazy, type LazyExoticComponent } from 'react';

/** The component type React.lazy accepts, taken from its own signature. */
type LazyComponent = Parameters<typeof lazy>[0] extends () => Promise<{ default: infer C }> ? C : never;

/**
 * Recovery for lazily loaded chunks that fail to load (A2-2, 2026-12-07).
 *
 * After a deploy, a tab opened earlier still asks for the old hashed chunk
 * files. They no longer exist, and the Vercel rewrite answers with index.html,
 * so the dynamic import fails. One automatic reload fetches the new
 * index.html and the new chunk names. A timestamp in sessionStorage stops
 * reload loops: if the reload does not fix it, RouteChunkBoundary shows an
 * error screen with a manual reload button instead.
 *
 * Only chunk-load failures are handled here. Ordinary application errors are
 * never reloaded.
 */

const RELOAD_KEY = 'malasakit:chunk-reload-at';
const RELOAD_WINDOW_MS = 60_000;

const CHUNK_ERROR_PATTERN =
  /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed|Unable to preload CSS|Loading (CSS )?chunk [\w-]+ failed/i;

let reloadInProgress = false;

/** True for errors raised when a dynamic import or its preloaded CSS cannot be loaded. */
export function isChunkLoadError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const { name, message } = error as { name?: unknown; message?: unknown };
  if (name === 'ChunkLoadError') return true;
  return typeof message === 'string' && CHUNK_ERROR_PATTERN.test(message);
}

/**
 * Reloads the page once to pick up a new deployment.
 * Returns true when a reload is under way, false when the caller should show an error instead
 * (already retried within the last minute, the browser is offline, or sessionStorage is unavailable).
 */
export function reloadOnceForChunkError(): boolean {
  if (reloadInProgress) return true;
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return false;
  try {
    const lastAttempt = Number(sessionStorage.getItem(RELOAD_KEY) || 0);
    if (lastAttempt && Date.now() - lastAttempt < RELOAD_WINDOW_MS) return false;
    sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
  } catch {
    // Without storage there is no loop guard, so never reload automatically.
    return false;
  }
  reloadInProgress = true;
  window.location.reload();
  return true;
}

/**
 * React.lazy with one automatic reload when the chunk cannot be loaded.
 * While the reload is under way the promise never settles, so React keeps the
 * current screen (or the Suspense fallback) instead of flashing an error.
 */
export function lazyWithRecovery<T extends LazyComponent>(
  factory: () => Promise<{ default: T }>,
): LazyExoticComponent<T> {
  return lazy(() =>
    factory().catch((error: unknown) => {
      if (isChunkLoadError(error) && reloadOnceForChunkError()) {
        return new Promise<never>(() => {});
      }
      throw error;
    }),
  );
}
