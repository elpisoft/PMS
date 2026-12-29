/**
 * Profile photo rules and messages (client concern 3, 2026-12-24).
 *
 * Runs the real `src/features/profile/avatar.helpers.ts` (loaded through Vite). The server applies the same rules in
 * `backend/apps/accounts/avatar_upload.py`; these tests cover the browser side that runs before anything is sent.
 *
 * Run from `frontend/`: `npm test`. Synthetic files only.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const MB = 1024 * 1024;
let server;
let helpers;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  helpers = await server.ssrLoadModule('/src/features/profile/avatar.helpers.ts');
});

after(async () => {
  await server.close();
});

const file = (name, type, size = 1000) => ({ name, type, size });

describe('avatarFileProblem', () => {
  test('accepts a JPG, PNG or WebP photo', () => {
    assert.equal(helpers.avatarFileProblem(file('me.jpg', 'image/jpeg')), null);
    assert.equal(helpers.avatarFileProblem(file('me.png', 'image/png')), null);
    assert.equal(helpers.avatarFileProblem(file('me.webp', 'image/webp')), null);
  });

  // The photo is cropped and shrunk in the browser before it is sent, so what a person may choose is generous.
  test('accepts a file of exactly 20 MB and refuses one byte more', () => {
    assert.equal(helpers.avatarFileProblem(file('me.png', 'image/png', 20 * MB)), null);
    const problem = helpers.avatarFileProblem(file('me.png', 'image/png', 20 * MB + 1));
    assert.match(problem, /20 MB/);
  });

  test('accepts an ordinary 8 MB phone photo, which the old 5 MB limit turned away', () => {
    assert.equal(helpers.avatarFileProblem(file('IMG_1234.jpg', 'image/jpeg', 8 * MB)), null);
  });

  test('refuses other kinds of file with a plain message', () => {
    for (const [name, type] of [
      ['me.gif', 'image/gif'], ['logo.svg', 'image/svg+xml'], ['scan.pdf', 'application/pdf'],
      ['IMG_1.heic', 'image/heic'], ['page.html', 'text/html'], ['notes.txt', 'text/plain'],
    ]) {
      assert.equal(helpers.avatarFileProblem(file(name, type)), 'Please choose a JPG, PNG or WebP photo.', name);
    }
  });

  test('refuses an empty file', () => {
    assert.match(helpers.avatarFileProblem(file('me.png', 'image/png', 0)), /empty/);
  });

  test('falls back to the extension when the system reports no type', () => {
    assert.equal(helpers.avatarFileProblem(file('Me.JPG', '')), null);
    assert.equal(helpers.avatarFileProblem(file('me.jpeg', '')), null);
    assert.equal(helpers.avatarFileProblem(file('me.webp', '')), null);
    assert.ok(helpers.avatarFileProblem(file('notes.txt', '')));
    assert.ok(helpers.avatarFileProblem(file('no-extension', '')));
  });

  test('matches the limits the screen shows', () => {
    assert.equal(helpers.AVATAR_PICK_MAX_MB, 20);
    assert.equal(helpers.AVATAR_PICK_MAX_BYTES, 20 * MB);
    assert.equal(helpers.AVATAR_ACCEPT, 'image/jpeg,image/png,image/webp');
  });

  test('keeps the server limit separate from the choosing limit', () => {
    // backend/apps/accounts/avatar_upload.py refuses more than 5 MB; the cropped photo is a few hundred KB.
    assert.equal(helpers.AVATAR_UPLOAD_MAX_MB, 5);
    assert.ok(helpers.AVATAR_UPLOAD_MAX_MB < helpers.AVATAR_PICK_MAX_MB);
  });
});

describe('avatarErrorMessage', () => {
  const FALLBACK = 'Could not upload your photo. Please try again.';
  const failed = (status, data) => ({ response: { status, data } });

  test('shows the server message for the photo field', () => {
    assert.equal(helpers.avatarErrorMessage(failed(400, { avatar: ['Only JPG, PNG or WebP images are allowed.'] }), FALLBACK),
      'Only JPG, PNG or WebP images are allowed.');
  });

  test('shows the server detail message', () => {
    assert.equal(helpers.avatarErrorMessage(failed(500, { detail: 'Could not save your changes. Please try again.' }), FALLBACK),
      'Could not save your changes. Please try again.');
  });

  test('says so when the server cannot be reached', () => {
    assert.match(helpers.avatarErrorMessage(new Error('Network Error'), FALLBACK), /internet connection/);
  });

  test('explains a photo the server refused as too large without blaming the size the person chose', () => {
    // The cropped photo is small, so a 413 comes from something between the browser and the server.
    assert.match(helpers.avatarErrorMessage(failed(413, '<html>Request Entity Too Large</html>'), FALLBACK), /could not accept/);
  });

  test('uses the fallback for an answer it does not understand', () => {
    assert.equal(helpers.avatarErrorMessage(failed(502, '<html>Bad gateway</html>'), FALLBACK), FALLBACK);
    assert.equal(helpers.avatarErrorMessage(failed(500, {}), FALLBACK), FALLBACK);
    assert.equal(helpers.avatarErrorMessage(failed(400, { avatar: [] }), FALLBACK), FALLBACK);
    assert.equal(helpers.avatarErrorMessage(failed(400, { detail: '   ' }), FALLBACK), FALLBACK);
  });
});
