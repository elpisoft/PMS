/**
 * Several Branch Managers per clinic, one Branch Manager over several clinics (client concern 9, 2026-12-26).
 *
 * Runs the real `src/features/setup/branchManagers.helpers.ts` (loaded through Vite). The staff form and the Permissions
 * panel used to assume one manager per clinic and locked a clinic that already had one. These checks cover the rules
 * that replace it: a clinic's managers are a list, only people who hold the Branch Manager role count as managers,
 * "also managed by" never names the person being edited, and "Select all" keeps the clinics already chosen first.
 * The last block reads the three screens and fails if the old lock comes back.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the screens themselves are checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let h;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  h = await server.ssrLoadModule('/src/features/setup/branchManagers.helpers.ts');
});

after(async () => {
  await server.close();
});

const clinic = (id) => ({ id, name: `Clinic ${id}` });
const person = (id, first, roles, clinics, extra = {}) => ({
  id, first_name: first, last_name: 'Cruz', email: `${first.toLowerCase()}@x.com`,
  role: roles[0], roles, is_active: true, manager_branches: clinics.map(clinic), ...extra,
});

describe('managersByClinic', () => {
  test('two managers of one clinic are both listed, in name order', () => {
    const map = h.managersByClinic([
      person(1, 'Zed', ['BRANCH_MANAGER'], [2]),
      person(2, 'Ana', ['BRANCH_MANAGER'], [2]),
    ]);
    assert.deepEqual(map[2].map((m) => m.name), ['Ana Cruz', 'Zed Cruz']);
  });

  test('one manager of several clinics appears under each of them', () => {
    const map = h.managersByClinic([person(1, 'Ana', ['BRANCH_MANAGER'], [1, 2, 3])]);
    for (const id of [1, 2, 3]) assert.deepEqual(map[id].map((m) => m.id), [1]);
    assert.equal(map[4], undefined);
  });

  test('a practitioner or front-desk person does not count: working at a clinic is not managing it', () => {
    const map = h.managersByClinic([
      person(1, 'Ana', ['PRACTITIONER'], [2, 3]),
      person(2, 'Ben', ['STAFF'], [2]),
      person(3, 'Cy', ['OWNER'], [1, 2, 3]),
    ]);
    assert.deepEqual(map, {});
  });

  test('a person who is a Branch Manager and a practitioner counts as a manager', () => {
    const map = h.managersByClinic([person(1, 'Ana', ['BRANCH_MANAGER', 'PRACTITIONER'], [2])]);
    assert.deepEqual(map[2].map((m) => m.id), [1]);
  });

  test('falls back to the single `role` when `roles` is empty', () => {
    const map = h.managersByClinic([{ ...person(1, 'Ana', ['BRANCH_MANAGER'], [2]), roles: [] }]);
    assert.deepEqual(map[2].map((m) => m.id), [1]);
  });

  test('an inactive manager is kept and flagged', () => {
    const map = h.managersByClinic([person(1, 'Ana', ['BRANCH_MANAGER'], [2], { is_active: false })]);
    assert.equal(map[2][0].isActive, false);
  });

  test('a manager with no clinic, or no staff at all, gives nothing', () => {
    assert.deepEqual(h.managersByClinic([person(1, 'Ana', ['BRANCH_MANAGER'], [])]), {});
    assert.deepEqual(h.managersByClinic([]), {});
  });
});

describe('alsoManagedBy', () => {
  const m = (id, name, isActive = true) => ({ id, name, isActive });

  test('is empty when nobody else manages the clinic', () => {
    assert.equal(h.alsoManagedBy(undefined, 1), '');
    assert.equal(h.alsoManagedBy([], 1), '');
    assert.equal(h.alsoManagedBy([m(1, 'Ana Cruz')], 1), '');            // only the person being edited
  });

  test('never names the person being edited', () => {
    assert.equal(h.alsoManagedBy([m(1, 'Ana Cruz'), m(2, 'Ben Lim')], 1), 'Also managed by Ben Lim');
  });

  test('names up to three people, and counts the rest from four up', () => {
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim')], 9), 'Also managed by Ben Lim');
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim'), m(3, 'Cy Ong')], 9), 'Also managed by Ben Lim and Cy Ong');
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim'), m(3, 'Cy Ong'), m(4, 'Di Poe')], 9), 'Also managed by Ben Lim, Cy Ong and Di Poe');
    assert.equal(h.alsoManagedBy([m(2, 'Ben'), m(3, 'Cy'), m(4, 'Di'), m(5, 'Ed')], 9), 'Also managed by Ben, Cy and 2 others');
    assert.equal(h.alsoManagedBy([m(2, 'Ben'), m(3, 'Cy'), m(4, 'Di'), m(5, 'Ed'), m(6, 'Flo')], 9), 'Also managed by Ben, Cy and 3 others');
  });

  test('marks an inactive manager', () => {
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim', false)], 9), 'Also managed by Ben Lim (inactive)');
  });

  test('when creating (no person yet) everyone is named', () => {
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim')], undefined), 'Also managed by Ben Lim');
    assert.equal(h.alsoManagedBy([m(2, 'Ben Lim')], null), 'Also managed by Ben Lim');
  });
});

describe('withAllBranches', () => {
  const all = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }];

  test('adds every missing clinic and keeps the chosen ones first, so the home clinic does not change', () => {
    assert.deepEqual(h.withAllBranches([3, 1], all), [3, 1, 2, 4]);
  });

  test('from nothing it gives every clinic', () => {
    assert.deepEqual(h.withAllBranches([], all), [1, 2, 3, 4]);
  });

  test('never repeats a clinic', () => {
    assert.deepEqual(h.withAllBranches([1, 2, 3, 4], all), [1, 2, 3, 4]);
  });

  test('keeps a clinic the manager already holds that is no longer in the list (for example deactivated)', () => {
    assert.deepEqual(h.withAllBranches([9, 2], all), [9, 2, 1, 3, 4]);
  });
});

describe('the screens no longer lock a clinic that has a manager', () => {
  const read = (path) => readFileSync(fileURLToPath(new URL(`../src/features/setup/${path}`, import.meta.url)), 'utf8');
  const form = read('components/modals/CreateStaffAccountModal.tsx');
  const panel = read('pages/users/permissions/BranchAccessPanel.tsx');
  const staffPage = read('pages/users/Staff.tsx');

  test('the staff form has no "taken by another manager" lock', () => {
    assert.ok(!form.includes('takenByOther'), 'the form must not disable a clinic held by another manager');
    assert.ok(!form.includes('A clinic can have only one'), 'the old rule must not be written in the form');
    assert.ok(form.includes('alsoManagedBy('), 'the form should say who else manages a clinic');
  });

  test('the Permissions panel offers every clinic and no longer says one manager per clinic', () => {
    assert.ok(!panel.includes('One Branch Manager per clinic'));
    assert.ok(!panel.includes('managedByOther'), 'the panel must not block a clinic held by another manager');
    assert.ok(panel.includes('managersByClinic('));
  });

  test('the Staff page builds a list of managers per clinic, not one', () => {
    assert.ok(staffPage.includes('managersByClinic('));
    assert.ok(!staffPage.includes('a clinic can have only one'));
  });
});
