/**
 * The staff form's date of birth and personal-detail rules (client concern 5, 2026-12-25).
 *
 * Runs the real `src/features/setup/staffPersonal.helpers.ts` (loaded through Vite). The staff date of birth used to
 * be dropped by the server. After that was fixed, a date the server refuses (a two-digit year typed as `12/12/90` is
 * read by the browser as the year 0090, or a year before 1900) still came back as "Request failed with status code
 * 400" with no hint which field was wrong. These checks cover the rules that stop that: the form knows what the server
 * will refuse, says so beside the date, and shows the server's own words if it refuses anyway.
 *
 * Run from `frontend/`: `npm test`. No browser involved; the form itself is checked separately in a real browser.
 */
import { after, before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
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
  h = await server.ssrLoadModule('/src/features/setup/staffPersonal.helpers.ts');
});

after(async () => {
  await server.close();
});

const TODAY = '2026-12-25';

describe('dateOfBirthError: dates that are fine', () => {
  test('no date is fine (the date of birth is optional)', () => {
    for (const none of [undefined, null, '', '   ']) assert.equal(h.dateOfBirthError(none, TODAY), '');
  });

  test('the client\'s dates', () => {
    assert.equal(h.dateOfBirthError('1992-03-14', TODAY), '');
    assert.equal(h.dateOfBirthError('1990-12-12', TODAY), '');
  });

  test('the first and last accepted days', () => {
    assert.equal(h.dateOfBirthError('1900-01-01', TODAY), '');
    assert.equal(h.dateOfBirthError(TODAY, TODAY), '');
  });

  test('a leap day is real in a leap year, including the year 2000', () => {
    assert.equal(h.dateOfBirthError('1996-02-29', TODAY), '');
    assert.equal(h.dateOfBirthError('2000-02-29', TODAY), '');
  });
});

describe('dateOfBirthError: the two-digit year the client is likely to type', () => {
  test('12/12/90 reaches the form as the year 0090 and is refused with a hint about the year', () => {
    const message = h.dateOfBirthError('0090-12-12', TODAY);
    assert.equal(message, h.DATE_OF_BIRTH_MESSAGES.tooEarly);
    assert.match(message, /1900/);
    assert.match(message, /four-digit year/);
  });

  test('any year before 1900 is refused', () => {
    for (const early of ['0001-01-01', '0090-12-12', '1850-01-01', '1899-12-31']) {
      assert.equal(h.dateOfBirthError(early, TODAY), h.DATE_OF_BIRTH_MESSAGES.tooEarly, early);
    }
  });
});

describe('dateOfBirthError: the future', () => {
  test('tomorrow and later are refused', () => {
    for (const later of ['2026-12-26', '2027-01-01', '2099-01-01']) {
      assert.equal(h.dateOfBirthError(later, TODAY), h.DATE_OF_BIRTH_MESSAGES.future, later);
    }
  });

  test('a year with more than four digits (the browser allows it) is in the future', () => {
    assert.equal(h.dateOfBirthError('10000-01-01', TODAY), h.DATE_OF_BIRTH_MESSAGES.future);
  });

  test('today is taken from the person\'s own clock, not UTC', () => {
    // 11:30 PM on 24 December in the local time zone is still the 24th, whatever UTC says.
    const lateEvening = new Date(2026, 11, 24, 23, 30);
    assert.equal(h.todayLocalIso(lateEvening), '2026-12-24');
    assert.equal(h.dateOfBirthError('2026-12-24', h.todayLocalIso(lateEvening)), '');
    assert.equal(h.dateOfBirthError('2026-12-25', h.todayLocalIso(lateEvening)), h.DATE_OF_BIRTH_MESSAGES.future);
  });

  test('todayLocalIso pads the month and day', () => {
    assert.equal(h.todayLocalIso(new Date(2026, 0, 5, 9, 0)), '2026-01-05');
  });
});

describe('dateOfBirthError: values that are not dates', () => {
  test('text, a wrong shape and impossible days are called invalid, not accepted', () => {
    for (const bad of ['not a date', '12/12/1990', '1990-13-01', '1990-00-10', '1990-02-30', '1991-02-29', '1900-02-29', '1990-04-31']) {
      assert.equal(h.dateOfBirthError(bad, TODAY), h.DATE_OF_BIRTH_MESSAGES.invalid, bad);
    }
  });
});

describe('the length limits match the server', () => {
  test('middle name and nickname hold 100 characters, the address 500', () => {
    assert.deepEqual({ ...h.PERSONAL_FIELD_MAX_LENGTH }, { middle_name: 100, nickname: 100, address: 500 });
  });
});

describe('serverFieldMessage', () => {
  test('reads the first message for a field from a refused save', () => {
    const body = { date_of_birth: ['Enter a valid date of birth.'], phone: ['Bad number.'] };
    assert.equal(h.serverFieldMessage(body, 'date_of_birth'), 'Enter a valid date of birth.');
    assert.equal(h.serverFieldMessage(body, 'phone'), 'Bad number.');
  });

  test('a message that is not in a list works too', () => {
    assert.equal(h.serverFieldMessage({ date_of_birth: 'Too early.' }, 'date_of_birth'), 'Too early.');
  });

  test('nothing for a field the server did not mention, or for a body that is not an error body', () => {
    assert.equal(h.serverFieldMessage({ phone: ['x'] }, 'date_of_birth'), '');
    for (const odd of [undefined, null, 'text', 42, [], ['a']]) assert.equal(h.serverFieldMessage(odd, 'date_of_birth'), '');
  });
});

describe('firstServerMessage', () => {
  test('names the field so the person knows where to look', () => {
    assert.equal(
      h.firstServerMessage({ address: ['Ensure this field has no more than 500 characters.'] }),
      'Address: Ensure this field has no more than 500 characters.',
    );
    assert.equal(h.firstServerMessage({ date_of_birth: ['Enter a valid date of birth.'] }), 'Date of birth: Enter a valid date of birth.');
  });

  test('a field without a prepared name is made readable from its code', () => {
    assert.equal(h.firstServerMessage({ lunch_start_time: ['Required.'] }), 'Lunch start time: Required.');
  });

  test('a message about the whole request is shown as it is', () => {
    assert.equal(h.firstServerMessage({ detail: 'You do not have permission.' }), 'You do not have permission.');
    assert.equal(h.firstServerMessage({ non_field_errors: ['Something is wrong.'] }), 'Something is wrong.');
  });

  test('empty lists and non-text values are skipped, and an empty body gives nothing', () => {
    assert.equal(h.firstServerMessage({ phone: [], nickname: [''], address: ['Too long.'] }), 'Address: Too long.');
    for (const none of [undefined, null, '', 'text', {}, [], { phone: [] }, { phone: [42] }]) assert.equal(h.firstServerMessage(none), '');
  });
});
