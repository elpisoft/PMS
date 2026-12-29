import React, { useEffect, useRef, useState } from 'react';
import { Minus, Plus, RotateCcw } from 'lucide-react';
import {
  MAX_ZOOM, MIN_ZOOM, centredCrop, dragBy, isSoft, pinchBy, placement, wheelZoomFactor, zoomAt, type Crop,
} from '../crop.helpers';
import type { LoadedPhoto } from '../crop.image';

interface PhotoCropperProps {
  photo: LoadedPhoto;
  crop: Crop;
  /** Receives the change as a function of the current crop, so a fast gesture never works from an old value. */
  onChange: (update: (previous: Crop) => Crop) => void;
}

type Point = { x: number; y: number };

const ARROW_STEP = 0.03;        // of the window's width, per key press
const ARROW_STEP_LARGE = 0.1;   // with Shift held
const BUTTON_ZOOM = 1.25;       // per press of the + and - buttons
const KEY_ZOOM = 1.1;           // per press of the + and - keys

const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const middle = (a: Point, b: Point): Point => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/**
 * Position and zoom a photo inside a square window (client concern 3, 2026-12-24). What the window shows is exactly
 * what is saved, as a 1080 x 1080 square. The circle shows how it looks around the app, where avatars are round.
 *   Mouse: drag to move, wheel to zoom.   Touch: drag to move, pinch to zoom.
 *   Keyboard: arrow keys move (Shift for bigger steps), + and - zoom.   Everyone: the zoom slider.
 */
export const PhotoCropper: React.FC<PhotoCropperProps> = ({ photo, crop, onChange }) => {
  const { size } = photo;
  const viewportRef = useRef<HTMLDivElement>(null);
  const pointers = useRef<Map<number, Point>>(new Map());
  const [isDragging, setIsDragging] = useState(false);

  const view = placement(size, crop);

  // The wheel listener must be able to cancel the page scroll, which React's own onWheel is not allowed to do.
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const handleWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const anchor = { across: (e.clientX - rect.left) / rect.width, down: (e.clientY - rect.top) / rect.height };
      const factor = wheelZoomFactor(e.deltaY, e.deltaMode, e.ctrlKey);
      onChange((previous) => zoomAt(size, previous, previous.zoom * factor, anchor));
    };
    viewport.addEventListener('wheel', handleWheel, { passive: false });
    return () => viewport.removeEventListener('wheel', handleWheel);
  }, [onChange, size]);

  // Let keyboard users start moving the photo straight away.
  useEffect(() => {
    viewportRef.current?.focus({ preventScroll: true });
  }, []);

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    setIsDragging(true);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const tracked = pointers.current;
    if (!tracked.has(e.pointerId)) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const before = [...tracked.values()];
    tracked.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = [...tracked.values()];

    if (after.length === 1) {
      const dx = (after[0].x - before[0].x) / rect.width;
      const dy = (after[0].y - before[0].y) / rect.height;
      onChange((previous) => dragBy(size, previous, dx, dy));
    } else if (after.length === 2) {
      const from = middle(before[0], before[1]);
      const to = middle(after[0], after[1]);
      const spreadBefore = distance(before[0], before[1]);
      const ratio = spreadBefore > 0 ? distance(after[0], after[1]) / spreadBefore : 1;
      const anchor = { across: (from.x - rect.left) / rect.width, down: (from.y - rect.top) / rect.height };
      const dx = (to.x - from.x) / rect.width;
      const dy = (to.y - from.y) / rect.height;
      onChange((previous) => pinchBy(size, previous, ratio, anchor, dx, dy));
    }
  };

  const handlePointerEnd = (e: React.PointerEvent<HTMLDivElement>) => {
    pointers.current.delete(e.pointerId);
    setIsDragging(pointers.current.size > 0);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? ARROW_STEP_LARGE : ARROW_STEP;
    switch (e.key) {
      case 'ArrowLeft':  onChange((c) => dragBy(size, c, -step, 0)); break;
      case 'ArrowRight': onChange((c) => dragBy(size, c, step, 0)); break;
      case 'ArrowUp':    onChange((c) => dragBy(size, c, 0, -step)); break;
      case 'ArrowDown':  onChange((c) => dragBy(size, c, 0, step)); break;
      case '+': case '=': onChange((c) => zoomAt(size, c, c.zoom * KEY_ZOOM)); break;
      case '-': case '_': onChange((c) => zoomAt(size, c, c.zoom / KEY_ZOOM)); break;
      default: return;
    }
    e.preventDefault();
  };

  const zoomPercent = Math.round(crop.zoom * 100);
  const atMinZoom = crop.zoom <= MIN_ZOOM;
  const atMaxZoom = crop.zoom >= MAX_ZOOM;

  return (
    <div className="space-y-3">
      <div
        ref={viewportRef}
        role="group"
        tabIndex={0}
        aria-label="Crop area. Drag the photo to move it. Use the arrow keys to move it and plus or minus to zoom."
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerEnd}
        onPointerCancel={handlePointerEnd}
        onLostPointerCapture={handlePointerEnd}
        onKeyDown={handleKeyDown}
        className={`relative mx-auto w-full max-w-[22rem] aspect-square overflow-hidden rounded-xl bg-gray-900
                    touch-none select-none outline-none focus-visible:ring-4 focus-visible:ring-sky-300
                    ${isDragging ? 'cursor-grabbing' : 'cursor-grab'}`}
      >
        {/* The whole photo, placed so that the window shows exactly the part that will be saved. */}
        <img
          src={photo.url}
          alt=""
          draggable={false}
          className="absolute left-0 top-0 max-w-none pointer-events-none select-none"
          style={{
            width: `${view.width}%`,
            height: `${view.height}%`,
            transform: `translate(${view.shiftX}%, ${view.shiftY}%)`,
          }}
        />
        {/* Round guide: everything outside the circle is dimmed, as it is when avatars are shown round. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 rounded-full"
          style={{ boxShadow: '0 0 0 2px rgba(255,255,255,0.9), 0 0 0 9999px rgba(0,0,0,0.45)' }}
        />
      </div>

      <p className="text-center text-xs text-gray-500">
        The circle shows how your photo appears around Malasakit.
      </p>

      {/* Zoom */}
      <div className="flex items-center gap-2.5">
        <button
          type="button"
          onClick={() => onChange((c) => zoomAt(size, c, c.zoom / BUTTON_ZOOM))}
          disabled={atMinZoom}
          aria-label="Zoom out"
          className="p-1.5 text-gray-500 rounded-lg hover:bg-gray-100 transition-colors
                     disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <Minus className="w-4 h-4" aria-hidden="true" />
        </button>
        <input
          type="range"
          min={MIN_ZOOM}
          max={MAX_ZOOM}
          step={0.01}
          value={crop.zoom}
          onChange={(e) => {
            const next = Number(e.target.value);
            onChange((c) => zoomAt(size, c, next));
          }}
          aria-label="Zoom"
          aria-valuetext={`${zoomPercent}%`}
          className="flex-1 min-w-0 accent-sky-600 cursor-pointer"
        />
        <button
          type="button"
          onClick={() => onChange((c) => zoomAt(size, c, c.zoom * BUTTON_ZOOM))}
          disabled={atMaxZoom}
          aria-label="Zoom in"
          className="p-1.5 text-gray-500 rounded-lg hover:bg-gray-100 transition-colors
                     disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => onChange(() => centredCrop())}
          aria-label="Reset position and zoom"
          title="Reset"
          className="p-1.5 text-gray-500 rounded-lg hover:bg-gray-100 transition-colors"
        >
          <RotateCcw className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      {isSoft(size, crop) && (
        <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
          This area is small, so your photo may look soft. Zoom out a little, or choose a larger photo.
        </p>
      )}
    </div>
  );
};
