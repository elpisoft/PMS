/**
 * Clinic services in the new-appointment window and in Manage → Clinical → Clinic Services (2026-12-29).
 *
 * Runs the real helper modules and renders the window's Service notice to HTML (loaded through Vite, so the `@/` alias
 * works). There is no DOM in Node, so the notice component is also called as a function and the handler it gives its
 * button is called directly. The wiring inside AppointmentModal (which needs the whole app around it) is checked in
 * its source, and in a real browser separately.
 *
 * Run from `frontend/`: `npm test`.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const source = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

let server;
let picker; // servicePicker.ts
let ServicePickerNotice;
let helpers; // clinicServices.helpers.ts

before(async () => {
  server = await createServer({
    root: ROOT,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  picker = await server.ssrLoadModule('/src/features/appointments/servicePicker.ts');
  ({ ServicePickerNotice } = await server.ssrLoadModule('/src/features/appointments/components/ServicePickerNotice.tsx'));
  helpers = await server.ssrLoadModule('/src/features/manage/services/clinicServices.helpers.ts');
});

after(async () => {
  await server.close();
});

const service = (id, name, discipline, extra = {}) => ({
  id, name, discipline, discipline_label: discipline, clinic: 1, clinic_name: 'Clinic', description: '', duration_minutes: 60,
  price: '1500.00', image: null, image_url: null, color_hex: '#0D9488', sort_order: 0, is_active: true,
  show_in_portal: true, assigned_practitioners: [], created_at: '', updated_at: '', ...extra,
});
const PT_FIRST = service(1, 'Initial Consultation', 'PHYSICAL_THERAPY');
const PT_FOLLOW = service(2, 'Follow-up Visit', 'PHYSICAL_THERAPY');
const DENTAL = service(3, 'Dental Cleaning', 'DENTISTRY');
const ALL = [PT_FIRST, PT_FOLLOW, DENTAL];
const IDLE = { loading: false, refreshing: false, failed: false };
const state = (over) => picker.servicePickerState({ services: ALL, discipline: null, ...IDLE, ...over });
const html = (props) => renderToStaticMarkup(createElement(ServicePickerNotice, props));

describe('what the Service part of the new-appointment window shows', () => {
  test('every active service when no practitioner (or one without a discipline) is chosen', () => {
    assert.deepEqual(state({}), { kind: 'ready', services: ALL });
  });

  test("only the practitioner's discipline's services when the practitioner has one", () => {
    assert.deepEqual(state({ discipline: 'PHYSICAL_THERAPY' }), { kind: 'ready', services: [PT_FIRST, PT_FOLLOW] });
    assert.deepEqual(state({ discipline: 'DENTISTRY' }), { kind: 'ready', services: [DENTAL] });
  });

  test('"none for this discipline", not "no services", when the clinic has services for other disciplines only', () => {
    assert.deepEqual(state({ discipline: 'OCCUPATIONAL_THERAPY' }),
      { kind: 'none-for-discipline', discipline: 'OCCUPATIONAL_THERAPY', activeCount: 3 });
    assert.deepEqual(state({ services: [DENTAL], discipline: 'OCCUPATIONAL_THERAPY' }),
      { kind: 'none-for-discipline', discipline: 'OCCUPATIONAL_THERAPY', activeCount: 1 });
  });

  test('"no services" only when the clinic has no active service at all', () => {
    assert.deepEqual(state({ services: [] }), { kind: 'no-services' });
    assert.deepEqual(state({ services: [], discipline: 'PHYSICAL_THERAPY' }), { kind: 'no-services' });
  });

  test('loading during the first read, whatever the discipline', () => {
    assert.deepEqual(state({ loading: true }), { kind: 'loading' });
    assert.deepEqual(state({ loading: true, services: [] }), { kind: 'loading' });
  });

  test('while the list is read again, waits instead of saying there are none', () => {
    assert.deepEqual(state({ services: [], refreshing: true }), { kind: 'loading' });
    assert.deepEqual(state({ discipline: 'OCCUPATIONAL_THERAPY', refreshing: true }), { kind: 'loading' });
  });

  test('while the list is read again, keeps offering the services it already has', () => {
    assert.deepEqual(state({ discipline: 'PHYSICAL_THERAPY', refreshing: true }), { kind: 'ready', services: [PT_FIRST, PT_FOLLOW] });
  });

  test('a failed read says so (with nothing to offer) instead of claiming there are no services', () => {
    assert.deepEqual(state({ services: [], failed: true }), { kind: 'failed' });
    assert.deepEqual(state({ discipline: 'OCCUPATIONAL_THERAPY', failed: true }), { kind: 'failed' });
  });

  test('a failed re-read keeps offering the services already loaded', () => {
    assert.deepEqual(state({ failed: true }), { kind: 'ready', services: ALL });
  });

  test('the sentence about services of other disciplines reads right for one and for several', () => {
    assert.equal(picker.otherDisciplinesSentence(1), "The clinic's only active service is for another discipline.");
    assert.equal(picker.otherDisciplinesSentence(4), "The clinic's 4 active services are all for other disciplines.");
  });
});

describe('the notice shown instead of the service list', () => {
  test('loading', () => {
    const out = html({ state: { kind: 'loading' } });
    assert.match(out, /Loading services…/);
    assert.match(out, /role="status"/);
  });

  test('a failed read offers Try again, which reads the list again', () => {
    let retried = 0;
    const out = html({ state: { kind: 'failed' }, onRetry: () => { retried += 1; } });
    assert.match(out, /Could not load services/);
    assert.match(out, />Try again</);
    // Find the button the notice renders and press it.
    const findButton = (node) => {
      if (!node || typeof node !== 'object') return null;
      if (Array.isArray(node)) return node.map(findButton).find(Boolean) ?? null;
      if (node.type === 'button') return node;
      return findButton(node.props?.children);
    };
    const button = findButton(ServicePickerNotice({ state: { kind: 'failed' }, onRetry: () => { retried += 1; } }));
    assert.ok(button, 'the notice has a button');
    button.props.onClick();
    assert.equal(retried, 1);
    assert.doesNotMatch(html({ state: { kind: 'failed' } }), /Try again/, 'no button without a way to retry');
  });

  test('no services at all: names the real menu and the roles that can add them', () => {
    const out = html({ state: { kind: 'no-services' } });
    assert.match(out, /No services yet/);
    assert.match(out, /An Owner or Branch Manager can add services in <strong>Manage → Clinical → Clinic Services<\/strong>/);
  });

  test("none for the practitioner's discipline: says which, why, and the two ways to fix it", () => {
    const out = html({
      state: { kind: 'none-for-discipline', discipline: 'OCCUPATIONAL_THERAPY', activeCount: 1 },
      practitionerName: 'Oscar Therapist',
      disciplineName: 'Occupational Therapy',
    });
    assert.match(out, /No services for Occupational Therapy/);
    assert.match(out, /Oscar Therapist&#x27;s discipline is <strong>Occupational Therapy<\/strong>/);
    assert.match(out, /The clinic&#x27;s only active service is for another discipline\./);
    assert.match(out, /add a service for Occupational Therapy in <strong>Manage → Clinical → Clinic Services<\/strong>/);
    assert.match(out, /discipline in <strong>Setup → Users → Staff<\/strong>/);
    assert.doesNotMatch(out, /choose another practitioner/, 'the practitioner is set by the Diary here');
  });

  test('suggests choosing another practitioner only when the window lets you', () => {
    const out = html({
      state: { kind: 'none-for-discipline', discipline: 'DENTISTRY', activeCount: 2 },
      practitionerName: 'Dana Dentist', disciplineName: 'Dentistry', canChangePractitioner: true,
    });
    assert.match(out, /You can also choose another practitioner\./);
    assert.match(out, /The clinic&#x27;s 2 active services are all for other disciplines\./);
  });

  test('without a practitioner name or a readable discipline name it still reads as a sentence', () => {
    const out = html({ state: { kind: 'none-for-discipline', discipline: 'SPORTS_MEDICINE', activeCount: 3 } });
    assert.match(out, /This practitioner&#x27;s discipline is <strong>SPORTS_MEDICINE<\/strong>/);
  });

  test('no notice uses the old wrong menu or says "admin"', () => {
    const states = [{ kind: 'loading' }, { kind: 'failed' }, { kind: 'no-services' },
      { kind: 'none-for-discipline', discipline: 'DENTISTRY', activeCount: 1 }];
    for (const s of states) {
      const out = html({ state: s, onRetry: () => {}, canChangePractitioner: true });
      assert.doesNotMatch(out, /Setup → Clinic Services/);
      assert.doesNotMatch(out, /\badmin\b/i);
      assert.doesNotMatch(out, /No services configured/);
    }
  });
});

describe('the paths named in the notices are the real menus', () => {
  test('Manage → Clinical → Clinic Services', () => {
    assert.equal(picker.CLINIC_SERVICES_PATH, 'Manage → Clinical → Clinic Services');
    const manage = source('features/manage/Manage.tsx');
    assert.match(manage, /label: 'Clinical'/);
    assert.match(manage, /label: 'Clinic Services'/);
  });

  test('Setup → Users → Staff', () => {
    assert.equal(picker.STAFF_PATH, 'Setup → Users → Staff');
    const setup = source('features/setup/Setup.tsx');
    assert.match(setup, /title: 'Users'/);
    assert.match(setup, /label: 'Staff'/);
  });
});

describe('the new-appointment window and the appointment editor (source)', () => {
  const modal = source('features/appointments/components/AppointmentModal.tsx');
  const view = source('features/appointments/components/AppointmentView.tsx');
  const hook = source('features/appointments/hooks/useAppointmentServices.ts');

  test('the window decides with servicePickerState and shows ServicePickerNotice when there is nothing to choose', () => {
    assert.match(modal, /servicePickerState\(\{/);
    assert.match(modal, /<ServicePickerNotice/);
    assert.match(modal, /servicePicker\.kind === 'ready' \? servicePicker\.services : NO_SERVICES/);
    assert.doesNotMatch(modal, /Setup → Clinic Services/);
    assert.doesNotMatch(modal, /No services configured/);
  });

  test('the window reads the services again each time it opens', () => {
    const openEffect = modal.slice(modal.indexOf('if (isOpen) {'), modal.indexOf('}, [isOpen]);'));
    assert.match(openEffect, /void refetchServices\(\);/);
  });

  test('the services hook gives the window a way to read again and says when it is doing so', () => {
    assert.match(hook, /refreshing: isFetching && !isLoading/);
    assert.match(hook, /^\s+refetch,$/m);
  });

  test('the editor names the real menus and the Owner or Branch Manager, never "an admin"', () => {
    assert.doesNotMatch(view, /Ask an admin/);
    assert.doesNotMatch(view, /Setup → Practitioners/);
    assert.match(view, /An Owner or Branch Manager can set one\s+in <strong>\{STAFF_PATH\}<\/strong>/);
    assert.match(view, /An Owner or Branch Manager can add one in <strong>\{CLINIC_SERVICES_PATH\}<\/strong>/);
  });
});

describe('the service form and its messages', () => {
  test('editing starts from the service as it is, switched-off and hidden-online settings included', () => {
    const off = service(9, 'Home Visit', 'PHYSICAL_THERAPY', { is_active: false, show_in_portal: false, description: 'At home' });
    assert.deepEqual(helpers.formFromService(off), {
      name: 'Home Visit', description: 'At home', duration_minutes: 60, price: '1500.00', color_hex: '#0D9488',
      is_active: false, show_in_portal: false, discipline: 'PHYSICAL_THERAPY',
    });
    assert.equal(helpers.formFromService({ ...off, discipline: null }).discipline, '');
    const form = source('features/manage/pages/clinical/components/ServiceFormModal.tsx');
    assert.match(form, /setForm\(formFromService\(editing\)\)/);
    assert.doesNotMatch(form, /is_active:\s+true,\s+show_in_portal:\s+true,\s+discipline:\s+editing/);
  });

  test("the server's reason is shown under the field it names", () => {
    assert.deepEqual(helpers.fieldErrorsFrom({ name: ['A service with this name already exists in your clinic.'] }),
      { name: 'A service with this name already exists in your clinic.' });
    assert.deepEqual(helpers.fieldErrorsFrom({ discipline: ["That discipline is not in your clinic's list."], other: ['x'] }),
      { discipline: "That discipline is not in your clinic's list." });
    assert.deepEqual(helpers.fieldErrorsFrom('<!DOCTYPE html>'), {});
    assert.deepEqual(helpers.fieldErrorsFrom(undefined), {});
  });

  test('a failed request becomes one readable sentence, never raw JSON or an HTML page', () => {
    assert.equal(helpers.apiErrorMessage({ name: ['A service with this name already exists in your clinic.'] }),
      'A service with this name already exists in your clinic.');
    assert.equal(helpers.apiErrorMessage({ detail: 'Not found.' }), 'Not found.');
    assert.equal(helpers.apiErrorMessage({ non_field_errors: ['Pick a discipline.'] }), 'Pick a discipline.');
    assert.equal(helpers.apiErrorMessage({ price: [['Ensure this value is greater than or equal to 0.']] }),
      'Ensure this value is greater than or equal to 0.');
    assert.equal(helpers.apiErrorMessage('Service unavailable'), 'Service unavailable');
    assert.equal(helpers.apiErrorMessage('<!DOCTYPE html><html>…IntegrityError…</html>'), 'Please try again.');
    assert.equal(helpers.apiErrorMessage(undefined), 'Please try again.');
    assert.equal(helpers.apiErrorMessage({}), 'Please try again.');
  });

  test('the body of a failed request is read only from a request error', () => {
    assert.deepEqual(helpers.responseBody({ isAxiosError: true, response: { data: { name: ['x'] } } }), { name: ['x'] });
    assert.equal(helpers.responseBody({ isAxiosError: true }), undefined);
    assert.equal(helpers.responseBody(new Error('boom')), undefined);
  });

  test('the Manage hook no longer prints raw JSON in its messages', () => {
    const hook = source('features/manage/hooks/useClinicServices.ts');
    assert.doesNotMatch(hook, /JSON\.stringify/);
    assert.match(hook, /apiErrorMessage\(responseBody\(err\)\)/);
  });
});
