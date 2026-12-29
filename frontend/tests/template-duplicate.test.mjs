/**
 * Duplicating a clinical note template or a letter template (client concern 10, 2026-12-26).
 *
 * Runs the real `src/lib/axios.ts`, the two template API modules and `templateDuplicate.helpers.ts` (loaded through Vite,
 * so the `@/` alias works). Only the network is replaced: a recording axios adapter answers like the backend does. The
 * naming rule itself ("Copy 1, Copy 2, ...") is the backend's and is tested there; here the calls and the reasons shown
 * to the person are checked, plus source guards that keep the Duplicate action wired into the two screens.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens are checked separately in a real browser.
 */
import { after, before, beforeEach, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

// ── Browser globals the axios module reads ────────────────────────────────────
class MemoryStorage {
  #items = new Map();
  getItem(key) { return this.#items.has(key) ? this.#items.get(key) : null; }
  setItem(key, value) { this.#items.set(key, String(value)); }
  removeItem(key) { this.#items.delete(key); }
  clear() { this.#items.clear(); }
}
Object.defineProperty(globalThis, 'localStorage', { value: new MemoryStorage(), configurable: true, writable: true });
Object.defineProperty(globalThis, 'sessionStorage', { value: new MemoryStorage(), configurable: true, writable: true });
Object.defineProperty(globalThis, 'window', {
  value: { location: { href: 'http://localhost:3000/manage', hostname: 'localhost' }, addEventListener() {}, removeEventListener() {} },
  configurable: true,
  writable: true,
});

/** `react-hot-toast` needs a DOM; the modules under test only import it, so it is replaced by an empty stub. */
const toastStub = {
  name: 'test-toast-stub',
  enforce: 'pre',
  resolveId: (id) => (id === 'react-hot-toast' ? '\0test-toast-stub' : null),
  load: (id) => (id === '\0test-toast-stub'
    ? 'const toast = { error() {}, success() {} }; export default toast;'
    : null),
};

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const source = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

let server;
let notesApi;
let lettersApi;
let helpers;
let requests;

before(async () => {
  server = await createServer({
    root: ROOT,
    logLevel: 'silent',
    appType: 'custom',
    plugins: [toastStub],
    ssr: { noExternal: ['react-hot-toast'] },
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  const axiosModule = await server.ssrLoadModule('/src/lib/axios.ts');
  axiosModule.default.defaults.adapter = async (config) => {
    requests.push({ method: config.method, url: config.url, data: config.data });
    const body = { id: 99, name: 'MD Initial Consultation Copy 1', discipline: 'Medical Doctor' };
    return { data: body, status: 201, statusText: 'Created', headers: {}, config, request: {} };
  };
  notesApi = await server.ssrLoadModule('/src/features/clinical-template/clinical-templates.api.ts');
  lettersApi = await server.ssrLoadModule('/src/features/clinical-documentation/api/letterTemplates.api.ts');
  helpers = await server.ssrLoadModule('/src/features/clinical-template/templateDuplicate.helpers.ts');
});

after(async () => { await server?.close(); });
beforeEach(() => { requests = []; });

describe('the Duplicate calls', () => {
  test('a note template is duplicated with a POST to its own duplicate address, and nothing else is sent', async () => {
    const created = await notesApi.duplicateTemplate(7);
    assert.deepEqual(requests, [{ method: 'post', url: '/clinical-templates/templates/7/duplicate/', data: undefined }]);
    assert.equal(created.name, 'MD Initial Consultation Copy 1');
    assert.equal(created.id, 99);
  });

  test('a letter template is duplicated with a POST to its own duplicate address, and nothing else is sent', async () => {
    const created = await lettersApi.duplicateLetterTemplate(12);
    assert.deepEqual(requests, [{ method: 'post', url: '/letters/templates/12/duplicate/', data: undefined }]);
    assert.equal(created.id, 99);
  });

  test('the number in the copy name is never chosen by the browser', async () => {
    // The server picks "Copy N", so two people duplicating at once cannot get the same name.
    await notesApi.duplicateTemplate(7);
    await lettersApi.duplicateLetterTemplate(7);
    assert.ok(requests.every((r) => r.data === undefined));
  });
});

const refused = (status, data) => ({ response: { status, data } });

describe('what the person is told when a template cannot be saved', () => {
  const FALLBACK = 'Failed to duplicate template';
  const msg = (error) => helpers.templateErrorMessage(error, FALLBACK);

  test('a name already in use is explained on the name field', () => {
    const text = 'A template named "Referral" already exists (it may be archived). Choose a different name.';
    assert.equal(msg(refused(400, { name: [text] })), text);
  });

  test('a refusal with a detail shows that detail', () => {
    assert.equal(msg(refused(403, { detail: 'You do not have permission to edit clinical templates.' })),
      'You do not have permission to edit clinical templates.');
  });

  test('two copies made at the same moment ask the person to try again', () => {
    assert.match(msg(refused(409, { detail: 'Several copies were being made at the same moment. Please try again.' })), /try again/i);
  });

  test('a template that is gone says so, instead of "Not found."', () => {
    assert.match(msg(refused(404, { detail: 'Not found.' })), /no longer available/);
  });

  test('another field error is shown too', () => {
    assert.equal(msg(refused(400, { structure: ['Structure must contain "sections" key'] })), 'Structure must contain "sections" key');
  });

  test('no message from the server falls back to the plain sentence', () => {
    assert.equal(msg(refused(500, '<html>Server Error</html>')), FALLBACK);
    assert.equal(msg(refused(500, {})), FALLBACK);
    assert.equal(msg(new Error('Network Error')), FALLBACK);
    assert.equal(msg(null), FALLBACK);
  });
});

describe('the screens offer Duplicate (source guards)', () => {
  test('every note template menu offers Duplicate: built-in, active and archived', () => {
    const list = source('features/clinical-template/components/TemplateList.tsx');
    assert.equal(list.match(/\{duplicateItem\(template\)\}/g)?.length, 3);
    assert.match(list, /onDuplicate: \(template: ClinicalTemplate\) => void;/);
    assert.match(list, /disabled=\{duplicatingId !== null\}/);
  });

  test('the letter list keeps its Duplicate button behind onDuplicate and waits while a copy is being made', () => {
    const list = source('features/manage/pages/clinical/components/LetterTemplateList.tsx');
    assert.match(list, /\{onDuplicate && \(/);
    assert.match(list, /disabled=\{duplicatingId !== null\}/);
  });

  test('the Manage page connects Duplicate for both kinds of template', () => {
    const page = source('features/manage/pages/clinical/ClinicalMenu2.tsx');
    assert.match(page, /onDuplicate=\{handleDuplicate\}/);
    assert.match(page, /onDuplicate=\{handleDuplicateLetter\}/);
  });

  test('duplicating saves the copy and does not open an editor behind the person', () => {
    const page = source('features/manage/pages/clinical/ClinicalMenu2.tsx');
    for (const name of ['handleDuplicate', 'handleDuplicateLetter']) {
      const body = page.slice(page.indexOf(`const ${name} =`), page.indexOf('};', page.indexOf(`const ${name} =`)));
      assert.ok(body.length > 0, name);
      assert.ok(!/setModalOpen|setEditorMode|setEditingTemplate|setEditingLetterTemplate/.test(body), `${name} opens an editor`);
    }
  });

  test('both hooks put the copy at the top of the list and allow one copy at a time', () => {
    for (const path of ['features/clinical-template/hooks/useTemplates.ts', 'features/manage/pages/clinical/hooks/useLetterTemplates.ts']) {
      const hook = source(path);
      assert.match(hook, /setTemplates\(\(prev\) => \[created, \.\.\.prev\]\)/, path);
      assert.match(hook, /if \(duplicating\.current\) return null;/, path);
      assert.match(hook, /duplicating\.current = false;/, path);
    }
  });

  test('saving a template shows the server reason (a name already in use), not a bare "Failed to save"', () => {
    const notes = source('features/clinical-template/hooks/useTemplates.ts');
    const letters = source('features/manage/pages/clinical/hooks/useLetterTemplates.ts');
    assert.match(notes, /templateErrorMessage\(err, 'Failed to create template'\)/);
    assert.match(notes, /templateErrorMessage\(err, 'Failed to update template'\)/);
    assert.match(letters, /templateErrorMessage\(err, 'Failed to create letter template'\)/);
    assert.match(letters, /templateErrorMessage\(err, 'Failed to update letter template'\)/);
  });
});
