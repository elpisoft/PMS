/**
 * The information-only "possible duplicate client" notice (client concern 8.C, 2026-12-26).
 *
 * Runs the real `src/components/PossibleDuplicateNotice.tsx` (loaded through Vite) and renders it to HTML. The owner asked
 * for a notice on the client page and on the appointment, "only notification, no other function", so the notice must
 * show what matched, name the existing client only when the server provides the name, and offer no buttons or links.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

let server;
let mod;
let text;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  mod = await server.ssrLoadModule('/src/components/PossibleDuplicateNotice.tsx');
  text = await server.ssrLoadModule('/src/components/possibleDuplicateText.ts');
});

after(async () => {
  await server.close();
});

const render = (notice) => renderToStaticMarkup(createElement(mod.PossibleDuplicateNotice, { notice }));

const NAMED = { matched: 'name, date of birth, phone', other_full_name: 'Maria Santos', other_patient_number: '20261226-0001' };
const UNNAMED = { matched: 'name, date of birth, phone', other_full_name: '', other_patient_number: '' };

describe('possible duplicate notice', () => {
  test('shows nothing when the server sends no notice', () => {
    assert.equal(render(null), '');
    assert.equal(render(undefined), '');
  });

  test('names the existing client, their Client ID and what matched', () => {
    const html = render(NAMED);
    assert.match(html, /Possible duplicate client/);
    assert.match(html, /online booking/);
    assert.match(html, /Maria Santos \(20261226-0001\)/);
    assert.match(html, /Matching details: name, date of birth, phone\./);
    assert.match(html, /merge them from Clients/);
  });

  test('without a name it still reads well and shows no placeholder text', () => {
    const html = render(UNNAMED);
    assert.match(html, /may already be registered as a client of your clinic\./);
    assert.doesNotMatch(html, /undefined|null|\(\)/);
  });

  test('leaves out the matching sentence when nothing is recorded', () => {
    const html = render({ ...UNNAMED, matched: '' });
    assert.doesNotMatch(html, /Matching details/);
  });

  test('is information only: no buttons, no links, no form controls', () => {
    const html = render(NAMED);
    assert.doesNotMatch(html, /<(button|a|input|select|textarea)[\s>]/i);
  });

  test('is announced to assistive technology as a note', () => {
    assert.match(render(NAMED), /role="note"/);
  });

  test('the sentence helper is the same text the component shows', () => {
    const sentence = text.possibleDuplicateText(NAMED);
    assert.ok(render(NAMED).includes(sentence));
  });
});
