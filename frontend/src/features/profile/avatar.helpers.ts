/**
 * Rules and messages for a profile photo (client concern 3, 2026-12-24).
 *
 * The server checks the same rules (backend/apps/accounts/avatar_upload.py) and is the one that decides. Checking here
 * first saves a round trip and shows the message next to the photo.
 *
 * Two different limits are involved:
 *   - what a person may CHOOSE (20 MB). The browser crops the photo to a 1080 x 1080 square and shrinks it before
 *     anything is sent, so a large original is no cost to the network, and a phone photo of 6 to 8 MB is normal.
 *   - what the SERVER accepts (5 MB). The cropped photo is a few hundred KB, far below it; the number only matters to a
 *     caller that does not crop.
 */
export const AVATAR_PICK_MAX_MB = 20;
export const AVATAR_PICK_MAX_BYTES = AVATAR_PICK_MAX_MB * 1024 * 1024;
export const AVATAR_UPLOAD_MAX_MB = 5;
export const AVATAR_ACCEPT = 'image/jpeg,image/png,image/webp';

const TYPE_BY_EXTENSION: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
};
const ALLOWED_TYPES = new Set(Object.values(TYPE_BY_EXTENSION));

export type ChosenFile = { name: string; type: string; size: number };

/** Some systems report no type for a perfectly good photo, so fall back to the file extension. */
const typeOf = (file: ChosenFile): string => {
  if (file.type) return file.type.toLowerCase();
  const extension = file.name.split('.').pop()?.toLowerCase() ?? '';
  return TYPE_BY_EXTENSION[extension] ?? '';
};

/** Why this file cannot be a profile photo, or null when it can. */
export const avatarFileProblem = (file: ChosenFile): string | null => {
  if (!ALLOWED_TYPES.has(typeOf(file))) return 'Please choose a JPG, PNG or WebP photo.';
  if (file.size === 0) return 'That file is empty. Please choose another photo.';
  if (file.size > AVATAR_PICK_MAX_BYTES) {
    return `Image exceeds the ${AVATAR_PICK_MAX_MB} MB limit. Please choose a smaller file.`;
  }
  return null;
};

/** The outcome of saving or removing a photo. A failure carries the message to show inside the photo dialog. */
export type PhotoChange = { saved: true } | { saved: false; message: string };

type ApiError = { response?: { status?: number; data?: unknown } };

const firstMessage = (value: unknown): string | null => {
  if (typeof value === 'string' && value.trim()) return value;
  if (Array.isArray(value)) return firstMessage(value[0]);
  return null;
};

/** What to tell the person when the server refused or failed a photo change. */
export const avatarErrorMessage = (error: unknown, fallback: string): string => {
  const response = (error as ApiError | null)?.response;
  if (!response) return 'Could not reach the server. Check your internet connection and try again.';
  // The cropped photo is small, so this means something between the browser and the server refused the upload.
  if (response.status === 413) return 'The server could not accept that photo. Please try a different one.';

  const data = response.data;
  if (data && typeof data === 'object') {
    const fields = data as Record<string, unknown>;
    return firstMessage(fields.avatar) ?? firstMessage(fields.detail) ?? fallback;
  }
  return fallback;
};
