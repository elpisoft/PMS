/**
 * The geometry of the profile photo cropper (client concern 3, 2026-12-24).
 *
 * Runs the real `src/features/profile/crop.helpers.ts` (loaded through Vite). These functions decide which pixels of the
 * photo are saved as the 1080 x 1080 picture and how the photo is placed on screen, so the checks that matter most are
 * that the saved square always lies inside the photo, and that what the screen shows is what is saved.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the canvas export is checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let crop;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  crop = await server.ssrLoadModule('/src/features/profile/crop.helpers.ts');
});

after(async () => {
  await server.close();
});

const near = (actual, expected, message, tolerance = 1e-9) =>
  assert.ok(Math.abs(actual - expected) <= tolerance, `${message}: expected ${expected}, got ${actual}`);

const LANDSCAPE = { width: 4000, height: 3000 };
const PORTRAIT = { width: 3000, height: 4000 };
const SQUARE = { width: 2000, height: 2000 };
const PHOTOS = [LANDSCAPE, PORTRAIT, SQUARE, { width: 100, height: 5000 }, { width: 6000, height: 120 }, { width: 640, height: 640 }];

/** The saved square lies inside the photo, is a real square, and is not empty. */
const assertInside = (photo, state, label) => {
  const { x, y, side } = crop.sourceSquare(photo, state);
  assert.ok(side > 0, `${label}: side must be positive`);
  assert.ok(x >= 0 && y >= 0, `${label}: starts inside the photo (${x}, ${y})`);
  assert.ok(x + side <= photo.width + 1e-6, `${label}: ends inside the width (${x + side} > ${photo.width})`);
  assert.ok(y + side <= photo.height + 1e-6, `${label}: ends inside the height (${y + side} > ${photo.height})`);
};

describe('the saved size', () => {
  test('is 1080 x 1080, the same as the server promises', () => {
    assert.equal(crop.CROP_OUTPUT_PX, 1080);
  });

  test('a crop is soft when the saved square would be enlarged more than twice', () => {
    assert.equal(crop.SOFT_BELOW_PX, 540);
    assert.equal(crop.isSoft({ width: 2000, height: 2000 }, { zoom: 1, cx: 0.5, cy: 0.5 }), false);
    assert.equal(crop.isSoft({ width: 2000, height: 2000 }, { zoom: 3, cx: 0.5, cy: 0.5 }), false); // 667 px
    assert.equal(crop.isSoft({ width: 2000, height: 2000 }, { zoom: 4, cx: 0.5, cy: 0.5 }), true);  // 500 px
    assert.equal(crop.isSoft({ width: 400, height: 400 }, { zoom: 1, cx: 0.5, cy: 0.5 }), true);    // a small photo
  });
});

describe('the first crop', () => {
  test('is the largest centred square', () => {
    assert.deepEqual(crop.sourceSquare(LANDSCAPE, crop.centredCrop()), { x: 500, y: 0, side: 3000 });
    assert.deepEqual(crop.sourceSquare(PORTRAIT, crop.centredCrop()), { x: 0, y: 500, side: 3000 });
    assert.deepEqual(crop.sourceSquare(SQUARE, crop.centredCrop()), { x: 0, y: 0, side: 2000 });
  });

  test('zooming in halves the side and stays centred', () => {
    assert.deepEqual(crop.sourceSquare(LANDSCAPE, { zoom: 2, cx: 0.5, cy: 0.5 }), { x: 1250, y: 750, side: 1500 });
  });
});

describe('keepInside', () => {
  test('pulls a crop that sits past an edge back inside', () => {
    const left = crop.keepInside(LANDSCAPE, { zoom: 1, cx: -3, cy: 0.5 });
    near(left.cx, 0.375, 'cx at the left edge');          // half the 3000 px window is 1500 of 4000 px
    const right = crop.keepInside(LANDSCAPE, { zoom: 1, cx: 9, cy: 0.5 });
    near(right.cx, 0.625, 'cx at the right edge');
  });

  test('cannot move across a photo that the window already fills', () => {
    const state = crop.keepInside(LANDSCAPE, { zoom: 1, cx: 0.5, cy: 0.9 });
    near(state.cy, 0.5, 'a landscape photo is as tall as the window');
  });

  test('keeps the zoom between 1 and 5', () => {
    assert.equal(crop.keepInside(SQUARE, { zoom: 0.2, cx: 0.5, cy: 0.5 }).zoom, 1);
    assert.equal(crop.keepInside(SQUARE, { zoom: 99, cx: 0.5, cy: 0.5 }).zoom, 5);
  });

  test('turns values that are not numbers into the centred, unzoomed crop', () => {
    assert.deepEqual(crop.keepInside(SQUARE, { zoom: NaN, cx: NaN, cy: Infinity }), { zoom: 1, cx: 0.5, cy: 0.5 });
  });
});

describe('the saved square', () => {
  test('always lies inside the photo, for every photo shape, zoom and position', () => {
    for (const photo of PHOTOS) {
      for (let zoom = 0.5; zoom <= 6; zoom += 0.37) {
        for (const cx of [-1, 0, 0.13, 0.5, 0.87, 1, 2]) {
          for (const cy of [-1, 0, 0.29, 0.5, 0.71, 1, 2]) {
            assertInside(photo, { zoom, cx, cy }, `${photo.width}x${photo.height} zoom ${zoom} at ${cx},${cy}`);
          }
        }
      }
    }
  });
});

describe('dragBy', () => {
  const zoomed = { zoom: 2, cx: 0.5, cy: 0.5 };

  test('dragging the photo right moves the window left across it', () => {
    const moved = crop.dragBy(LANDSCAPE, zoomed, 0.1, 0);
    assert.ok(moved.cx < zoomed.cx);
    assert.equal(moved.cy, zoomed.cy);
  });

  test('dragging the photo down moves the window up across it', () => {
    assert.ok(crop.dragBy(LANDSCAPE, zoomed, 0, 0.1).cy < zoomed.cy);
  });

  test('a drag across the whole window moves the photo by exactly one window side', () => {
    const before = crop.sourceSquare(LANDSCAPE, zoomed);
    const after = crop.sourceSquare(LANDSCAPE, crop.dragBy(LANDSCAPE, zoomed, 0.25, 0));
    near(before.x - after.x, 0.25 * before.side, 'the photo follows the pointer', 1e-6);
  });

  test('stops at the edge of the photo instead of leaving it', () => {
    const farLeft = crop.dragBy(LANDSCAPE, zoomed, -50, 0);
    const farRight = crop.dragBy(LANDSCAPE, zoomed, 50, 0);
    assertInside(LANDSCAPE, farLeft, 'dragged far left');
    assertInside(LANDSCAPE, farRight, 'dragged far right');
    assert.equal(crop.sourceSquare(LANDSCAPE, farRight).x, 0);
    near(crop.sourceSquare(LANDSCAPE, farLeft).x + crop.sourceSquare(LANDSCAPE, farLeft).side, 4000, 'right edge', 1e-6);
  });

  test('ignores a drag that is not a number', () => {
    assert.deepEqual(crop.dragBy(LANDSCAPE, zoomed, NaN, Infinity), crop.keepInside(LANDSCAPE, zoomed));
  });
});

describe('zoomAt', () => {
  /** The spot of the photo (in photo pixels) under a point of the window. */
  const spotUnder = (photo, state, anchor) => {
    const { x, y, side } = crop.sourceSquare(photo, state);
    return { x: x + anchor.across * side, y: y + anchor.down * side };
  };

  test('keeps the spot under the pointer where it is, wherever the pointer is', () => {
    const start = { zoom: 1.5, cx: 0.5, cy: 0.5 };
    for (const anchor of [{ across: 0.5, down: 0.5 }, { across: 0.25, down: 0.4 }, { across: 0.5, down: 0.5 }, { across: 0.6, down: 0.3 }]) {
      const before = spotUnder(LANDSCAPE, start, anchor);
      const after = spotUnder(LANDSCAPE, crop.zoomAt(LANDSCAPE, start, 2.5, anchor), anchor);
      near(after.x, before.x, `x under ${JSON.stringify(anchor)}`, 1e-6);
      near(after.y, before.y, `y under ${JSON.stringify(anchor)}`, 1e-6);
    }
  });

  test('zooms around the middle when there is no pointer', () => {
    const state = crop.zoomAt(SQUARE, crop.centredCrop(), 2);
    assert.deepEqual(crop.sourceSquare(SQUARE, state), { x: 500, y: 500, side: 1000 });
  });

  test('never goes beyond the zoom limits', () => {
    assert.equal(crop.zoomAt(SQUARE, crop.centredCrop(), 50).zoom, 5);
    assert.equal(crop.zoomAt(SQUARE, { zoom: 3, cx: 0.5, cy: 0.5 }, 0.01).zoom, 1);
  });

  test('zooming out to the start brings the window back inside the photo', () => {
    // Zoomed in near a corner, then all the way out: it must not stay hanging off the photo.
    const corner = crop.dragBy(LANDSCAPE, { zoom: 4, cx: 0.5, cy: 0.5 }, 9, 9);
    const out = crop.zoomAt(LANDSCAPE, corner, 1, { across: 0.1, down: 0.1 });
    assert.equal(out.zoom, 1);
    assertInside(LANDSCAPE, out, 'zoomed all the way out');
  });

  test('keeps the saved square inside the photo for any anchor and zoom', () => {
    for (const photo of PHOTOS) {
      for (const anchor of [{ across: 0, down: 0 }, { across: 1, down: 1 }, { across: 0.3, down: 0.8 }]) {
        for (const next of [1, 1.7, 3.3, 5]) {
          assertInside(photo, crop.zoomAt(photo, { zoom: 2.2, cx: 0.8, cy: 0.2 }, next, anchor), `${photo.width}x${photo.height}`);
        }
      }
    }
  });

  test('ignores a zoom that is not a number', () => {
    const start = { zoom: 2, cx: 0.5, cy: 0.5 };
    assert.equal(crop.zoomAt(SQUARE, start, NaN).zoom, 2);
  });
});

describe('pinchBy', () => {
  test('spreading two fingers zooms in, and bringing them together zooms out', () => {
    const start = { zoom: 2, cx: 0.5, cy: 0.5 };
    const mid = { across: 0.5, down: 0.5 };
    assert.ok(crop.pinchBy(SQUARE, start, 1.5, mid, 0, 0).zoom > 2);
    assert.ok(crop.pinchBy(SQUARE, start, 0.5, mid, 0, 0).zoom < 2);
  });

  test('moving both fingers together drags the photo', () => {
    const start = { zoom: 2, cx: 0.5, cy: 0.5 };
    assert.ok(crop.pinchBy(SQUARE, start, 1, { across: 0.5, down: 0.5 }, 0.1, 0).cx < 0.5);
  });

  test('no change when the fingers neither spread nor move', () => {
    const start = { zoom: 2, cx: 0.4, cy: 0.6 };
    assert.deepEqual(crop.pinchBy(SQUARE, start, 1, { across: 0.5, down: 0.5 }, 0, 0), crop.keepInside(SQUARE, start));
  });
});

describe('wheelZoomFactor', () => {
  test('scrolling down zooms out and scrolling up zooms in', () => {
    assert.ok(crop.wheelZoomFactor(100, 0, false) < 1);
    assert.ok(crop.wheelZoomFactor(-100, 0, false) > 1);
    assert.equal(crop.wheelZoomFactor(0, 0, false), 1);
  });

  test('a trackpad pinch (ctrl held) changes the zoom more per step than a wheel notch', () => {
    assert.ok(crop.wheelZoomFactor(-5, 0, true) > crop.wheelZoomFactor(-5, 0, false));
  });

  test('a wheel that counts in lines changes the zoom as much as one that counts in pixels', () => {
    near(crop.wheelZoomFactor(-3, 1, false), crop.wheelZoomFactor(-48, 0, false), 'three lines are 48 pixels');
  });
});

describe('placement', () => {
  test('a square photo with no zoom fills the window exactly', () => {
    assert.deepEqual(crop.placement(SQUARE, crop.centredCrop()), { width: 100, height: 100, shiftX: -0, shiftY: -0 });
  });

  test('a landscape photo is wider than the window and shifted so its middle shows', () => {
    const view = crop.placement(LANDSCAPE, crop.centredCrop());
    near(view.width, (100 * 4000) / 3000, 'width');
    near(view.height, 100, 'height');
    near(view.shiftX, -12.5, 'shiftX');   // 500 of 4000 px is off to the left
    near(view.shiftY, 0, 'shiftY');
  });

  test('shows exactly the square that is saved, for every photo, zoom and position', () => {
    // The photo is `width`% of the window wide, so one photo pixel is width/photo.width % of the window. The photo's
    // left edge sits at shiftX% of ITS OWN width, which must put photo pixel `x` at the window's left edge.
    for (const photo of PHOTOS) {
      for (const state of [{ zoom: 1, cx: 0.5, cy: 0.5 }, { zoom: 2.5, cx: 0.2, cy: 0.9 }, { zoom: 5, cx: 1, cy: 0 }]) {
        const { x, y, side } = crop.sourceSquare(photo, state);
        const view = crop.placement(photo, state);
        near((-view.shiftX / 100) * photo.width, x, `${photo.width}x${photo.height} left edge`, 1e-6);
        near((-view.shiftY / 100) * photo.height, y, `${photo.width}x${photo.height} top edge`, 1e-6);
        near(view.width / 100 * side, photo.width, `${photo.width}x${photo.height} scale across`, 1e-6);
        near(view.height / 100 * side, photo.height, `${photo.width}x${photo.height} scale down`, 1e-6);
      }
    }
  });
});

describe('photoProblem', () => {
  test('accepts an ordinary photo', () => {
    assert.equal(crop.photoProblem({ width: 4032, height: 3024 }), null);
    assert.equal(crop.photoProblem({ width: 100, height: 100 }), null);
  });

  test('turns away a photo that is too small to be useful', () => {
    assert.match(crop.photoProblem({ width: 99, height: 4000 }), /too small/);
    assert.match(crop.photoProblem({ width: 80, height: 80 }), /100 pixels/);
    assert.match(crop.photoProblem({ width: 0, height: 0 }), /too small/);
  });

  test('turns away a photo with more than 25 megapixels, like the server', () => {
    assert.equal(crop.photoProblem({ width: 5000, height: 5000 }), null);                      // exactly 25 MP
    assert.match(crop.photoProblem({ width: 5001, height: 5000 }), /25 megapixels/);
  });
});
