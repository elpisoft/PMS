/**
 * Helpers for saving, duplicating and renaming note and letter templates (client concern 10, 2026-12-26).
 *
 * Pure functions with no React in them, so `tests/template-duplicate.test.mjs` runs the real code.
 */

type ApiError = { response?: { status?: number; data?: unknown } };

const firstMessage = (value: unknown): string | null => {
  if (typeof value === 'string' && value.trim()) return value;
  if (Array.isArray(value)) return firstMessage(value[0]);
  return null;
};

/**
 * What to tell the person when the server refused or failed a template call.
 *
 * The server explains a refusal either in `detail` ("You do not have permission to edit clinical templates.") or on the
 * field that is wrong ("name": ["A template named \"X\" already exists (it may be archived). Choose a different name."]).
 * Showing that beats a bare "Failed to save template". With no message from the server, `fallback` is used.
 */
export const templateErrorMessage = (error: unknown, fallback: string): string => {
  const response = (error as ApiError | null)?.response;
  if (!response) return fallback;
  if (response.status === 404) return 'This template is no longer available. Reload the page to see the current list.';

  const data = response.data;
  if (data && typeof data === 'object') {
    const fields = data as Record<string, unknown>;
    return firstMessage(fields.detail) ?? firstMessage(fields.name) ?? firstMessage(Object.values(fields)[0]) ?? fallback;
  }
  return fallback;
};

/** How long the new copy stays marked in the list, so the person can see where it landed. */
export const NEW_COPY_HIGHLIGHT_MS = 4000;
