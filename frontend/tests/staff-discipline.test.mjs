/**
 * How a staff member's discipline is named and listed (client concern 4, 2026-12-24).
 *
 * Runs the real `src/features/setup/disciplines.helpers.ts` (loaded through Vite). The client saw "Occupational Therapy"
 * on people who never had it. One cause was a select showing a saved value that had no matching option, so it fell back
 * to its first option. These checks cover the rules that stop that: a saved discipline is always an option, a blank
 * stays blank, and a custom discipline reads as a name on any computer.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the form itself is checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

let server;
let d;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  d = await server.ssrLoadModule('/src/features/setup/disciplines.helpers.ts');
});

after(async () => {
  await server.close();
});

const BUILT_IN = [
  { value: 'OCCUPATIONAL_THERAPY', label: 'Occupational Therapy' },
  { value: 'PHYSICAL_THERAPY', label: 'Physical Therapy' },
];

describe('disciplineLabel', () => {
  test('nothing chosen reads as blank, not as a discipline', () => {
    for (const none of [undefined, null, '', '   ']) assert.equal(d.disciplineLabel(none), '');
  });

  test('a built-in discipline uses its fixed name', () => {
    assert.equal(d.disciplineLabel('PHYSICAL_THERAPY'), 'Physical Therapy');
    assert.equal(d.disciplineLabel('OCCUPATIONAL_THERAPY'), 'Occupational Therapy');
  });

  test('a built-in name is not title-cased from its code ("MD: General Practitioner")', () => {
    assert.equal(d.disciplineLabel('MD_GENERAL_PRACTITIONER'), 'MD: General Practitioner');
    assert.equal(d.disciplineLabel('SPEECH_LANGUAGE_PATHOLOGIST'), 'Speech Language Pathologist');
  });

  test('a clinic\'s own discipline reads as a name on a computer that has never seen it (client example 2)', () => {
    assert.equal(d.disciplineLabel('PHYSIOTHERAPY'), 'Physiotherapy');
    assert.equal(d.disciplineLabel('SPORTS_MEDICINE'), 'Sports Medicine');
  });

  test('the exact spelling known on this computer wins over the title-cased code', () => {
    const known = [{ value: 'MRI_TECHNICIAN', label: 'MRI Technician', isCustom: true }];
    assert.equal(d.disciplineLabel('MRI_TECHNICIAN', known), 'MRI Technician');
    assert.equal(d.disciplineLabel('MRI_TECHNICIAN'), 'Mri Technician');
  });

  test('a built-in code keeps its fixed name even if a custom list uses the same code differently', () => {
    const known = [{ value: 'DENTISTRY', label: 'Teeth', isCustom: true }];
    assert.equal(d.disciplineLabel('DENTISTRY', known), 'Dentistry');
  });

  test('extra spaces and underscores do not leave odd gaps', () => {
    assert.equal(d.disciplineLabel('  SPEECH__LANGUAGE  '), 'Speech Language');
  });
});

describe('withCurrentDiscipline', () => {
  test('with nothing chosen the list is left as it is, so the select can show its blank option', () => {
    for (const none of [undefined, null, '', '  ']) assert.equal(d.withCurrentDiscipline(BUILT_IN, none), BUILT_IN);
  });

  test('a discipline already in the list adds nothing', () => {
    assert.equal(d.withCurrentDiscipline(BUILT_IN, 'PHYSICAL_THERAPY'), BUILT_IN);
  });

  test('a saved discipline this computer has never seen is added, so the select does not fall back to the first option', () => {
    const list = d.withCurrentDiscipline(BUILT_IN, 'PHYSIOTHERAPY');

    assert.equal(list.length, BUILT_IN.length + 1);
    assert.deepEqual(list.at(-1), { value: 'PHYSIOTHERAPY', label: 'Physiotherapy', isCustom: true });
    assert.ok(list.some(option => option.value === 'PHYSIOTHERAPY'));
  });

  test('the original list is not changed', () => {
    const before = BUILT_IN.map(option => ({ ...option }));
    d.withCurrentDiscipline(BUILT_IN, 'PHYSIOTHERAPY');
    assert.deepEqual(BUILT_IN, before);
  });
});

describe('disciplineCodeFor', () => {
  test('a name becomes the code the server stores', () => {
    assert.equal(d.disciplineCodeFor('Sports Medicine'), 'SPORTS_MEDICINE');
    assert.equal(d.disciplineCodeFor('  Physiotherapy '), 'PHYSIOTHERAPY');
  });

  test('symbols are dropped', () => {
    assert.equal(d.disciplineCodeFor('Speech & Language'), 'SPEECH__LANGUAGE');
  });

  test('a name with no letters or numbers has no code, so no blank discipline is created', () => {
    for (const name of ['', '   ', '!!!', '---']) assert.equal(d.disciplineCodeFor(name), '');
  });

  test('a very long name still fits the 50 characters the server stores', () => {
    const code = d.disciplineCodeFor('A discipline with an extremely long and detailed name that goes on and on');
    assert.ok(code.length > 0 && code.length <= d.DISCIPLINE_MAX_LENGTH, code.length);
    assert.equal(d.DISCIPLINE_MAX_LENGTH, 50);
  });
});

describe('what the table shows', () => {
  test('there is one marker for "no discipline"', () => {
    assert.equal(d.NO_DISCIPLINE, '—');
  });

  test('a code made from a name reads back as that name (the round trip behind client example 2)', () => {
    for (const name of ['Physiotherapy', 'Sports Medicine', 'Psychology']) {
      assert.equal(d.disciplineLabel(d.disciplineCodeFor(name)), name);
    }
  });
});

// ── Client concern 6 (2026-12-25): the clinic's own disciplines and the optional specialty ──────────────────────────

describe('code rule shared with the server (backend `code_for_name`)', () => {
  // The same samples are asserted in apps/clinics/test_clinic_disciplines.py. If these two ever disagree, the form would
  // look for a code the server never made, and a discipline could be added twice.
  const SAMPLES = [
    ['Sports Medicine', 'SPORTS_MEDICINE'],
    ['Medical Doctor (MD)', 'MEDICAL_DOCTOR_MD'],
    ['  Sports   Medicine ', 'SPORTS_MEDICINE'],
    ['MRI Technician', 'MRI_TECHNICIAN'],
    ['Physio-therapy!', 'PHYSIOTHERAPY'],
    ['!!!', ''],
  ];

  test('each sample name gets the code the server gives it', () => {
    for (const [name, code] of SAMPLES) assert.equal(d.disciplineCodeFor(name), code, name);
  });

  test('an 80-character name is cut to the 50 characters the server stores', () => {
    assert.equal(d.disciplineCodeFor('a'.repeat(80)), 'A'.repeat(50));
  });

  test('the specialty column holds 200 characters', () => {
    assert.equal(d.SPECIALTY_MAX_LENGTH, 200);
  });
});

describe('cleanDisciplineName and disciplineNameProblem', () => {
  test('spaces are tidied the way the server tidies them', () => {
    assert.equal(d.cleanDisciplineName('  Sports   Medicine '), 'Sports Medicine');
    assert.equal(d.cleanDisciplineName('   '), '');
  });

  test('a normal name, with brackets, is fine', () => {
    assert.equal(d.disciplineNameProblem('Medical Doctor (MD)'), null);
  });

  test('an empty name is refused', () => {
    for (const none of ['', '   ']) assert.equal(d.disciplineNameProblem(none), 'Enter a discipline name.');
  });

  test('a name with no letters or numbers is refused, so no blank discipline is created', () => {
    assert.equal(d.disciplineNameProblem('!!!'), 'Use letters or numbers in the name.');
  });

  test('50 characters is the most that can be saved', () => {
    assert.equal(d.disciplineNameProblem('a'.repeat(50)), null);
    assert.equal(d.disciplineNameProblem('a'.repeat(51)), 'Use 50 characters or fewer.');
  });
});

describe('findExistingDiscipline', () => {
  const CHOICES = [
    { value: 'PHYSICAL_THERAPY', label: 'Physical Therapy' },
    { value: 'MRI_TECHNICIAN', label: 'MRI Technician', isCustom: true },
  ];

  test('the same name in other capitals finds the existing discipline', () => {
    assert.equal(d.findExistingDiscipline('physical therapy', CHOICES), CHOICES[0]);
    assert.equal(d.findExistingDiscipline('  mri   technician ', CHOICES), CHOICES[1]);
  });

  test('a different spelling that makes the same code finds it too', () => {
    assert.equal(d.findExistingDiscipline('Physical Therapy!', CHOICES), CHOICES[0]);
  });

  test('a new name finds nothing', () => {
    assert.equal(d.findExistingDiscipline('Sports Medicine', CHOICES), undefined);
    assert.equal(d.findExistingDiscipline('', CHOICES), undefined);
  });
});

describe('planNewDiscipline (what "Can\'t find your discipline? Create one." does with a typed name)', () => {
  const KNOWN = [
    { value: 'PHYSICAL_THERAPY', label: 'Physical Therapy', isCustom: false, isActive: true },
    { value: 'MRI_TECHNICIAN', label: 'MRI Technician', isCustom: true, isActive: true },
    { value: 'SHELVED', label: 'Shelved', isCustom: true, isActive: false },
  ];

  test('a new name is added, with its spaces tidied', () => {
    assert.deepEqual(d.planNewDiscipline('  Medical   Doctor (MD) ', KNOWN), { kind: 'create', name: 'Medical Doctor (MD)' });
  });

  test('a name already in the list uses that discipline instead of adding a copy', () => {
    assert.deepEqual(d.planNewDiscipline('mri technician', KNOWN), { kind: 'use-existing', choice: KNOWN[1] });
    assert.deepEqual(d.planNewDiscipline('Physical Therapy', KNOWN), { kind: 'use-existing', choice: KNOWN[0] });
  });

  test('a hidden discipline is not added again; the person is told where to show it', () => {
    const plan = d.planNewDiscipline('shelved', KNOWN);
    assert.equal(plan.kind, 'refuse');
    assert.match(plan.message, /"Shelved" already exists but is hidden/);
    assert.match(plan.message, /Manage > Clinical > Disciplines/);
  });

  test('a bad name is refused with the reason', () => {
    assert.deepEqual(d.planNewDiscipline('', KNOWN), { kind: 'refuse', message: 'Enter a discipline name.' });
    assert.deepEqual(d.planNewDiscipline('???', KNOWN), { kind: 'refuse', message: 'Use letters or numbers in the name.' });
  });
});

describe('the clinic\'s list from the server', () => {
  const row = (over) => ({
    id: null, value: 'X', label: 'X', is_custom: false, is_active: true,
    practitioner_count: 0, service_count: 0, can_delete: false, ...over,
  });
  const ROWS = [
    row({ value: 'PHYSICAL_THERAPY', label: 'Physical Therapy' }),
    row({ id: 7, value: 'MRI_TECHNICIAN', label: 'MRI Technician', is_custom: true }),
    row({ id: 8, value: 'OLD_ONE', label: 'Old One', is_custom: true, is_active: false }),
  ];

  test('a hidden discipline is not offered for a new choice', () => {
    assert.deepEqual(d.offeredChoices(ROWS).map(c => c.value), ['PHYSICAL_THERAPY', 'MRI_TECHNICIAN']);
  });

  test('every name stays known, hidden ones too, so a saved discipline keeps the clinic\'s wording', () => {
    const known = d.knownChoices(ROWS);
    assert.deepEqual(known.map(c => c.value), ['PHYSICAL_THERAPY', 'MRI_TECHNICIAN', 'OLD_ONE']);
    assert.equal(d.disciplineLabel('MRI_TECHNICIAN', known), 'MRI Technician');
    assert.equal(d.disciplineLabel('OLD_ONE', known), 'Old One');
  });

  test('a hidden discipline that is saved on someone is still an option when editing them', () => {
    const list = d.withCurrentDiscipline(d.offeredChoices(ROWS), 'OLD_ONE', d.knownChoices(ROWS));
    assert.deepEqual(list.at(-1), { value: 'OLD_ONE', label: 'Old One', isCustom: true });
  });

  test('a row becomes a choice with its type and state', () => {
    assert.deepEqual(d.rowToChoice(ROWS[2]), { value: 'OLD_ONE', label: 'Old One', isCustom: true, isActive: false });
  });
});

describe('disciplineServerMessage', () => {
  test('the reason the server gives is shown as it is written', () => {
    assert.equal(d.disciplineServerMessage({ label: ['"MRI" is already in the list.'] }), '"MRI" is already in the list.');
    assert.equal(d.disciplineServerMessage({ label: 'Too long.' }), 'Too long.');
    assert.equal(d.disciplineServerMessage({ detail: 'You do not have permission.' }), 'You do not have permission.');
    assert.equal(d.disciplineServerMessage({ is_active: ['Send true or false.'] }), 'Send true or false.');
    assert.equal(d.disciplineServerMessage('Plain text'), 'Plain text');
  });

  test('the name\'s own problem comes before a general one', () => {
    assert.equal(d.disciplineServerMessage({ detail: 'General', label: ['Specific'] }), 'Specific');
  });

  test('nothing useful gives an empty message so the caller can use its own', () => {
    for (const none of [undefined, null, {}, [], { label: [] }, 42]) assert.equal(d.disciplineServerMessage(none), '');
  });
});

describe('usageSummary', () => {
  test('says what uses a discipline', () => {
    assert.equal(d.usageSummary({ practitioner_count: 0, service_count: 0 }), 'Not used yet');
    assert.equal(d.usageSummary({ practitioner_count: 1, service_count: 0 }), '1 practitioner');
    assert.equal(d.usageSummary({ practitioner_count: 2, service_count: 1 }), '2 practitioners, 1 service');
    assert.equal(d.usageSummary({ practitioner_count: 0, service_count: 3 }), '3 services');
  });
});
