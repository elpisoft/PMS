/**
 * The geometry of the profile photo cropper (client concern 3, 2026-12-24).
 *
 * Pure functions with no browser code, so they are tested on their own (tests/profile-photo-crop.test.mjs).
 *
 * The crop is a square window over the photo, described by three numbers:
 *   zoom    1 is the largest square that fits the photo, 2 is half that side, and so on up to MAX_ZOOM
 *   cx, cy  where the centre of the window sits, as a fraction of the photo's width and height (0.5, 0.5 = the middle)
 * What is saved, and how the photo is placed on screen, are both worked out from these three numbers, so the picture the
 * person sees and the file that is saved cannot disagree.
 */

/** The saved photo is exactly this many pixels wide and tall. The server makes the same promise. */
export const CROP_OUTPUT_PX = 1080;
export const MIN_ZOOM = 1;
export const MAX_ZOOM = 5;
/** A photo with a shorter side than this is too small to make a useful picture. */
export const MIN_PHOTO_SIDE_PX = 100;
/** Same limit as the server (backend/apps/accounts/avatar_upload.py), applied before the picture is drawn. */
export const MAX_PHOTO_PIXELS = 25_000_000;
/** A crop with a side under this many pixels is enlarged more than twice to reach 1080, and may look soft. */
export const SOFT_BELOW_PX = CROP_OUTPUT_PX / 2;

export type PhotoSize = { width: number; height: number };
export type Crop = { zoom: number; cx: number; cy: number };
/** The part of the original photo that is saved, in pixels of the original. */
export type SourceSquare = { x: number; y: number; side: number };
/** A point inside the window, as a fraction of its width and height. */
export type Anchor = { across: number; down: number };

const MIDDLE: Anchor = { across: 0.5, down: 0.5 };

const clamp = (value: number, min: number, max: number): number => Math.min(max, Math.max(min, value));
const orElse = (value: number, fallback: number): number => (Number.isFinite(value) ? value : fallback);

export const centredCrop = (): Crop => ({ zoom: MIN_ZOOM, cx: 0.5, cy: 0.5 });

/** Side of the square window, in pixels of the original photo. */
export const windowSide = (photo: PhotoSize, zoom: number): number => Math.min(photo.width, photo.height) / zoom;

/** The nearest crop that stays inside the photo. Values that are not numbers fall back to the centred, unzoomed crop. */
export const keepInside = (photo: PhotoSize, crop: Crop): Crop => {
  const zoom = clamp(orElse(crop.zoom, MIN_ZOOM), MIN_ZOOM, MAX_ZOOM);
  const side = windowSide(photo, zoom);
  const halfAcross = side / 2 / photo.width;
  const halfDown = side / 2 / photo.height;
  return {
    zoom,
    cx: clamp(orElse(crop.cx, 0.5), halfAcross, 1 - halfAcross),
    cy: clamp(orElse(crop.cy, 0.5), halfDown, 1 - halfDown),
  };
};

/** The pixels of the original photo that will be saved. Always a square that lies inside the photo. */
export const sourceSquare = (photo: PhotoSize, crop: Crop): SourceSquare => {
  const { zoom, cx, cy } = keepInside(photo, crop);
  const side = windowSide(photo, zoom);
  return {
    x: clamp(cx * photo.width - side / 2, 0, photo.width - side),
    y: clamp(cy * photo.height - side / 2, 0, photo.height - side),
    side,
  };
};

/**
 * Drag the photo by (dx, dy), each a fraction of the window's width and height. The photo follows the pointer, so the
 * window moves the opposite way across it. The window never leaves the photo.
 */
export const dragBy = (photo: PhotoSize, crop: Crop, dx: number, dy: number): Crop => {
  const start = keepInside(photo, crop);
  const side = windowSide(photo, start.zoom);
  return keepInside(photo, {
    ...start,
    cx: start.cx - (orElse(dx, 0) * side) / photo.width,
    cy: start.cy - (orElse(dy, 0) * side) / photo.height,
  });
};

/**
 * Change the zoom while the spot of the photo under `anchor` stays where it is on screen, which is what zooming with a
 * mouse wheel or a pinch is expected to do. With no anchor the middle of the window stays put.
 */
export const zoomAt = (photo: PhotoSize, crop: Crop, nextZoom: number, anchor: Anchor = MIDDLE): Crop => {
  const start = keepInside(photo, crop);
  const zoom = clamp(orElse(nextZoom, start.zoom), MIN_ZOOM, MAX_ZOOM);
  const sideBefore = windowSide(photo, start.zoom);
  const sideAfter = windowSide(photo, zoom);

  // The spot of the photo (in its own pixels) that is under the anchor now...
  const spotX = start.cx * photo.width + (anchor.across - 0.5) * sideBefore;
  const spotY = start.cy * photo.height + (anchor.down - 0.5) * sideBefore;
  // ...and the window position that keeps it under the anchor after the zoom.
  return keepInside(photo, {
    zoom,
    cx: (spotX - (anchor.across - 0.5) * sideAfter) / photo.width,
    cy: (spotY - (anchor.down - 0.5) * sideAfter) / photo.height,
  });
};

/** Two fingers: moving them apart zooms in around the point between them, and moving them together drags the photo. */
export const pinchBy = (photo: PhotoSize, crop: Crop, ratio: number, anchor: Anchor, dx: number, dy: number): Crop =>
  dragBy(photo, zoomAt(photo, crop, crop.zoom * orElse(ratio, 1), anchor), dx, dy);

/** How much one tick of the mouse wheel (or a trackpad pinch) changes the zoom. Scrolling down zooms out. */
export const wheelZoomFactor = (deltaY: number, deltaMode: number, ctrlKey: boolean): number => {
  const LINE_PX = 16;
  const PAGE_PX = 400;
  const pixels = deltaMode === 1 ? deltaY * LINE_PX : deltaMode === 2 ? deltaY * PAGE_PX : deltaY;
  // A trackpad pinch arrives as a wheel event with ctrlKey set and much smaller steps.
  return Math.exp(-pixels * (ctrlKey ? 0.01 : 0.0015));
};

/**
 * Where the whole photo sits inside the window, as percentages, so the screen needs no measuring:
 * `width` and `height` are percentages of the window, `shiftX` and `shiftY` are percentages of the photo's own size
 * (the unit `transform: translate()` uses). The window then shows exactly the square returned by `sourceSquare`.
 */
export const placement = (photo: PhotoSize, crop: Crop) => {
  const { x, y, side } = sourceSquare(photo, crop);
  return {
    width: (100 * photo.width) / side,
    height: (100 * photo.height) / side,
    shiftX: (-100 * x) / photo.width,
    shiftY: (-100 * y) / photo.height,
  };
};

/** True when the saved square would have to be enlarged a lot, so the photo may look soft. */
export const isSoft = (photo: PhotoSize, crop: Crop): boolean => sourceSquare(photo, crop).side < SOFT_BELOW_PX;

/** Why this picture cannot be cropped, or null when it can. */
export const photoProblem = (photo: PhotoSize): string | null => {
  if (Math.min(photo.width, photo.height) < MIN_PHOTO_SIDE_PX) {
    return `That photo is too small. Please choose one at least ${MIN_PHOTO_SIDE_PX} pixels wide and tall.`;
  }
  if (photo.width * photo.height > MAX_PHOTO_PIXELS) {
    return 'That image is too large. Please choose a smaller photo (under 25 megapixels).';
  }
  return null;
};
