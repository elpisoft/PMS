/**
 * The "Other (please specify)" choice of Multiple Choice, Check Boxes and Dropdown fields (client concern 11, 2026-12-27).
 *
 * Runs the real helper module, the three field components, `DynamicFormRenderer` and the builder's `FieldSettings`
 * (loaded through Vite, so the `@/` alias works) and renders them to HTML. There is no DOM in Node, so a click or a
 * keystroke cannot be simulated; instead each component is called inside a render and the handlers it hands to its
 * inputs are called directly, which checks what each pick or keystroke would save. Focus, auto-growing and the look of the
 * screens are checked separately in a real browser.
 *
 * The answer-formatting cases come from `backend/apps/clinical_templates/testdata/choice_answer_cases.json`, the same file
 * the Python tests read, so the print (Python) and the screens (this code) are held to one table.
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
const SHARED = JSON.parse(
  readFileSync(new URL('../../backend/apps/clinical_templates/testdata/choice_answer_cases.json', import.meta.url), 'utf8'),
);
const PYTHON_RULE = readFileSync(new URL('../../backend/apps/clinical_templates/choice_answers.py', import.meta.url), 'utf8');

const OTHER_LABEL = 'Other (please specify)';
const OPTIONS = SHARED.field.options;

let server;
let h; // otherOption.helpers
let RadioGroup;
let CheckboxGroup;
let SelectInput;
let OtherTextInput;
let DynamicFormRenderer;
let FieldSettings;

before(async () => {
  server = await createServer({
    root: ROOT,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, open: false },
  });
  h = await server.ssrLoadModule('/src/features/clinical-template/otherOption.helpers.ts');
  ({ RadioGroup } = await server.ssrLoadModule('/src/features/clinical-template/field-components/RadioGroup.tsx'));
  ({ CheckboxGroup } = await server.ssrLoadModule('/src/features/clinical-template/field-components/CheckboxGroup.tsx'));
  ({ SelectInput } = await server.ssrLoadModule('/src/features/clinical-template/field-components/SelectInput.tsx'));
  ({ OtherTextInput } = await server.ssrLoadModule('/src/features/clinical-template/field-components/OtherTextInput.tsx'));
  ({ DynamicFormRenderer } = await server.ssrLoadModule('/src/features/clinical-template/components/DynamicFormRenderer.tsx'));
  ({ FieldSettings } = await server.ssrLoadModule('/src/features/clinical-template/components/TemplateBuilder.tsx'));
});

after(async () => {
  await server.close();
});

// ── Helpers for reading rendered HTML and component trees ─────────────────────
const count = (html, needle) => html.split(needle).length - 1;
const render = (Component, props) => renderToStaticMarkup(createElement(Component, props));

/** Every <input> of the markup as { type, value, checked, disabled }. */
const inputsIn = (html) =>
  [...html.matchAll(/<input\b[^>]*>/g)].map(([tag]) => ({
    type: /\stype="(\w+)"/.exec(tag)?.[1],
    value: /\svalue="([^"]*)"/.exec(tag)?.[1],
    checked: /\schecked(=|\s|\/|>)/.test(tag),
    disabled: /\sdisabled(=|\s|\/|>)/.test(tag),
  }));

/** The editable text box of an Other answer, or null. */
const textBoxIn = (html) => {
  const match = /<textarea\b([^>]*data-other-text[^>]*)>([\s\S]*?)<\/textarea>/.exec(html);
  return match ? { attrs: match[1], text: match[2] } : null;
};

/** The read-only text of an Other answer (a note that is only being read or printed), or null. */
const plainTextIn = (html) => {
  const match = /<div\b[^>]*data-other-text[^>]*>([\s\S]*?)<\/div>/.exec(html);
  return match ? match[1] : null;
};

/** Every <option> of the markup as { value, label, selected }. */
const optionsIn = (html) =>
  [...html.matchAll(/<option\b([^>]*)>([^<]*)<\/option>/g)].map(([, attrs, label]) => ({
    value: /\svalue="([^"]*)"/.exec(attrs)?.[1],
    label,
    selected: /\sselected(=|\s|$)/.test(attrs),
  }));

/** Calls a function component inside a render, so its hooks work, and returns the element tree it produced. */
const treeOf = (Component, props) => {
  let tree;
  const Probe = () => {
    tree = Component(props);
    return null;
  };
  renderToStaticMarkup(createElement(Probe));
  return tree;
};

const findAll = (node, test, found = []) => {
  if (Array.isArray(node)) {
    node.forEach((child) => findAll(child, test, found));
  } else if (node && typeof node === 'object' && node.props) {
    if (test(node)) found.push(node);
    findAll(node.props.children, test, found);
  }
  return found;
};

const textOf = (node) => {
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  return node && typeof node === 'object' && node.props ? textOf(node.props.children) : '';
};

const radioFor = (tree, value) => findAll(tree, (n) => n.type === 'input' && n.props.value === value)[0];
const otherBoxIn = (tree) => findAll(tree, (n) => n.type === OtherTextInput)[0];

const RADIO = { label: 'Mobility', options: OPTIONS, onChange() {} };

// ── The rule itself ───────────────────────────────────────────────────────────
describe('how an answer is written out (the cases the print is held to as well)', () => {
  for (const { name, value, expected } of SHARED.cases) {
    test(name, () => {
      assert.equal(h.formatChoiceAnswer(SHARED.field, value), expected);
    });
  }

  test('a clinic\'s own option called "Other" stays an ordinary option next to the built-in one', () => {
    const field = { options: [{ value: 'other', label: 'Other' }, { value: 'fatigued', label: 'Fatigued' }] };
    assert.equal(h.formatChoiceAnswer(field, ['fatigued', 'other']), 'Fatigued, Other');
    assert.equal(h.isOtherValue('other'), false);
    assert.equal(h.formatChoiceAnswer(field, '__other__:Something else'), 'Other: Something else');
  });

  test('a field with no option list prints the saved value, as the older templates need', () => {
    assert.equal(h.formatChoiceAnswer({}, 'Mild'), 'Mild');
    assert.equal(h.formatChoiceAnswer({}, ['Lachman', 'McMurray']), 'Lachman, McMurray');
  });

  test('the stored marker is the same one the Python print reads', () => {
    assert.equal(h.OTHER_VALUE, '__other__');
    assert.equal(h.OTHER_PREFIX, '__other__:');
    assert.match(PYTHON_RULE, /^OTHER_VALUE = '__other__'$/m);
    assert.match(PYTHON_RULE, /^OTHER_PREFIX = f'\{OTHER_VALUE\}:'$/m);
    assert.match(PYTHON_RULE, /^CHOICE_FIELD_TYPES = \('radio', 'checkbox_group', 'select'\)$/m);
    assert.deepEqual([...h.OTHER_FIELD_TYPES], ['radio', 'checkbox_group', 'select']);
  });

  test('only the marker counts as Other', () => {
    for (const value of ['__other__', '__other__:', '__other__:x']) assert.equal(h.isOtherValue(value), true, value);
    for (const value of ['other', '_other_:x', 'x__other__:', '', null, undefined, ['__other__:x'], 5, {}]) {
      assert.equal(h.isOtherValue(value), false, String(value));
    }
  });

  test('the typed text is read back exactly as typed, and trimmed only when shown', () => {
    assert.equal(h.otherTextOf('__other__:  Dizzy  '), '  Dizzy  ');
    assert.equal(h.otherTextOf('__other__'), '');
    assert.equal(h.otherTextOf('fatigued'), '');
    assert.equal(h.describeOther('__other__:  Dizzy  '), 'Other: Dizzy');
    assert.equal(h.describeOther('__other__:'), 'Other');
  });
});

describe('Check Boxes answers', () => {
  test('ticking Other adds the empty Other entry last and keeps the other ticks', () => {
    assert.deepEqual(h.toggleOtherInList(['fatigued'], true), ['fatigued', '__other__:']);
    assert.deepEqual(h.toggleOtherInList(undefined, true), ['__other__:']);
  });

  test('ticking Other again does not wipe the text already typed', () => {
    assert.deepEqual(h.toggleOtherInList(['fatigued', '__other__:abc'], true), ['fatigued', '__other__:abc']);
  });

  test('unticking Other removes its text with it and keeps the other ticks', () => {
    assert.deepEqual(h.toggleOtherInList(['fatigued', '__other__:abc'], false), ['fatigued']);
    assert.deepEqual(h.toggleOtherInList('', false), []);
  });

  test('typing replaces the text in place and never trims what is being typed', () => {
    assert.deepEqual(h.setOtherTextInList(['__other__:', 'fatigued'], 'x'), ['__other__:x', 'fatigued']);
    const typed = h.setOtherTextInList(['fatigued', '__other__:a'], 'a ');
    assert.deepEqual(typed, ['fatigued', '__other__:a ']);
    assert.equal(h.otherTextInList(typed), 'a ');
  });

  test('typing without a tick still lands in the list rather than being lost', () => {
    assert.deepEqual(h.setOtherTextInList(['fatigued'], 'x'), ['fatigued', '__other__:x']);
  });

  test('knows whether Other is ticked', () => {
    assert.equal(h.hasOther(['fatigued', '__other__:']), true);
    assert.equal(h.hasOther('__other__:x'), true);
    assert.equal(h.hasOther(['fatigued']), false);
    assert.equal(h.hasOther(''), false);
    assert.equal(h.hasOther(undefined), false);
  });
});

describe('a required field answered only with an empty Other', () => {
  test('counts as unanswered', () => {
    for (const value of ['__other__:', '__other__', ['__other__:'], ['__other__:   '], ['__other__:', '__other__']]) {
      assert.equal(h.isUnspecifiedOther(value), true, JSON.stringify(value));
    }
  });

  test('counts as answered once there is text, or another choice beside it', () => {
    for (const value of ['__other__:x', ['__other__:x'], ['fatigued', '__other__:'], 'fatigued']) {
      assert.equal(h.isUnspecifiedOther(value), false, JSON.stringify(value));
    }
  });

  test('leaves the plain empty case to the existing required check', () => {
    for (const value of ['', [], null, undefined]) assert.equal(h.isUnspecifiedOther(value), false, JSON.stringify(value));
  });
});

describe('option values made in the builder', () => {
  test('come from the label as before', () => {
    assert.equal(h.safeOptionValue('Requires mobility assistance', 'option_1'), 'requires_mobility_assistance');
    assert.equal(h.safeOptionValue('', 'option_3'), 'option_3');
  });

  test('an option can never take the built-in marker as its value', () => {
    assert.equal(h.safeOptionValue('__other__', 'option_2'), 'option___other__');
    assert.equal(h.safeOptionValue('__Other__', 'option_2'), 'option___other__');
    assert.equal(h.safeOptionValue('__other__:x', 'option_2'), 'option___other__:x');
    assert.equal(h.isOtherValue(h.safeOptionValue('__other__', 'option_2')), false);
  });

  test('an option labelled Other is an ordinary option', () => {
    assert.equal(h.safeOptionValue('Other', 'option_2'), 'other');
  });
});

describe('which fields can carry the extra choice', () => {
  test('exactly Multiple Choice, Check Boxes and Dropdown', () => {
    for (const type of ['radio', 'checkbox_group', 'select']) {
      assert.equal(h.isChoiceType(type), true, type);
      assert.equal(h.supportsOther(type), true, type);
    }
    for (const type of ['checkbox', 'text', 'textarea', 'number', 'date', 'datetime', 'scale', 'chart', 'heading', 'section_header']) {
      assert.equal(h.supportsOther(type), false, type);
    }
  });

  test('the template flag counts only on those types and only when it is on', () => {
    assert.equal(h.allowsOther({ type: 'radio', allowOther: true }), true);
    assert.equal(h.allowsOther({ type: 'select', allowOther: true }), true);
    assert.equal(h.allowsOther({ type: 'checkbox_group', allowOther: true }), true);
    assert.equal(h.allowsOther({ type: 'radio' }), false);
    assert.equal(h.allowsOther({ type: 'radio', allowOther: false }), false);
    assert.equal(h.allowsOther({ type: 'textarea', allowOther: true }), false);
    assert.equal(h.allowsOther({ type: 'checkbox', allowOther: true }), false);
  });
});

// ── Multiple Choice ───────────────────────────────────────────────────────────
describe('Multiple Choice (radio buttons)', () => {
  test('has no extra choice unless the template asks for it', () => {
    const html = render(RadioGroup, { ...RADIO, value: 'fatigued' });
    assert.equal(count(html, OTHER_LABEL), 0);
    assert.equal(textBoxIn(html), null);
    assert.deepEqual(inputsIn(html).map((i) => i.value), OPTIONS.map((o) => o.value));
  });

  test('shows the extra choice last, unselected and with no text box, until it is picked', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, value: '' });
    const radios = inputsIn(html);
    assert.deepEqual(radios.map((i) => i.value), [...OPTIONS.map((o) => o.value), '__other__']);
    assert.ok(radios.every((i) => i.checked === false));
    assert.ok(html.lastIndexOf(OTHER_LABEL) > html.lastIndexOf(OPTIONS.at(-1).label));
    assert.equal(textBoxIn(html), null);
  });

  test('opens an empty "Please specify" box under the choice once Other is picked', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:' });
    assert.equal(inputsIn(html).find((i) => i.value === '__other__').checked, true);
    const box = textBoxIn(html);
    assert.ok(box, 'a text box is expected');
    assert.match(box.attrs, /placeholder="Please specify"/);
    assert.match(box.attrs, /aria-label="Please specify: Mobility"/);
    assert.equal(box.text, '');
  });

  test('shows the saved text in the box', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:Uses a walker' });
    assert.equal(textBoxIn(html).text, 'Uses a walker');
  });

  test('hides the box again when another choice is picked', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, value: 'fatigued' });
    assert.equal(inputsIn(html).find((i) => i.value === 'fatigued').checked, true);
    assert.equal(inputsIn(html).find((i) => i.value === '__other__').checked, false);
    assert.equal(textBoxIn(html), null);
  });

  test('escapes what was typed', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:<img src=x onerror=alert(1)>' });
    assert.ok(!html.includes('<img'));
    assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
  });

  test('a saved Other answer is still shown after the template turns the choice off', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: false, value: '__other__:Uses a walker' });
    assert.equal(count(html, OTHER_LABEL), 1);
    assert.equal(textBoxIn(html).text, 'Uses a walker');
  });

  test('picking Other saves the empty Other answer; typing then saves the typed text with it', () => {
    const saved = [];
    const onChange = (value) => saved.push(value);
    radioFor(treeOf(RadioGroup, { ...RADIO, allowOther: true, value: '', onChange }), '__other__').props.onChange({ target: { checked: true } });
    otherBoxIn(treeOf(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:', onChange })).props.onChange('Uses a walker');
    assert.deepEqual(saved, ['__other__:', '__other__:Uses a walker']);
  });

  test('choosing a normal option afterwards replaces the answer, so the typed text is dropped', () => {
    const saved = [];
    const tree = treeOf(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:Uses a walker', onChange: (v) => saved.push(v) });
    radioFor(tree, 'fatigued').props.onChange({ target: { checked: true } });
    assert.deepEqual(saved, ['fatigued']);
  });

  test('does not steal the cursor when a saved note opens with Other already picked', () => {
    const tree = treeOf(RadioGroup, { ...RADIO, allowOther: true, value: '__other__:Uses a walker' });
    assert.equal(otherBoxIn(tree).props.focusOnOpen, false);
  });

  test('a note that is only being read shows the text as plain text and no input', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, disabled: true, value: '__other__:Uses a walker' });
    assert.equal(textBoxIn(html), null);
    assert.equal(plainTextIn(html), 'Uses a walker');
    assert.ok(inputsIn(html).every((i) => i.disabled));
  });

  test('a note that is only being read shows nothing extra for an empty Other', () => {
    const html = render(RadioGroup, { ...RADIO, allowOther: true, disabled: true, value: '__other__:   ' });
    assert.equal(plainTextIn(html), null);
    assert.equal(textBoxIn(html), null);
    assert.equal(inputsIn(html).find((i) => i.value === '__other__').checked, true);
  });
});

// ── Check Boxes ───────────────────────────────────────────────────────────────
const BOXES = { label: 'Clinical Observations', options: OPTIONS, onChange() {} };

describe('Check Boxes', () => {
  test('has no extra choice unless the template asks for it', () => {
    const html = render(CheckboxGroup, { ...BOXES, value: ['fatigued'] });
    assert.equal(count(html, OTHER_LABEL), 0);
    assert.equal(textBoxIn(html), null);
  });

  test('shows the extra choice last and unticked, with no text box, until it is ticked', () => {
    const html = render(CheckboxGroup, { ...BOXES, allowOther: true, value: ['fatigued'] });
    const boxes = inputsIn(html);
    assert.equal(boxes.length, OPTIONS.length + 1);
    assert.equal(boxes.find((i) => i.checked)?.checked, true);
    assert.equal(boxes.filter((i) => i.checked).length, 1);
    assert.ok(html.lastIndexOf(OTHER_LABEL) > html.lastIndexOf(OPTIONS.at(-1).label));
    assert.equal(textBoxIn(html), null);
  });

  test('opens the box with the saved text when Other is ticked, beside the other ticks', () => {
    const html = render(CheckboxGroup, { ...BOXES, allowOther: true, value: ['fatigued', '__other__:Sleeps poorly'] });
    const boxes = inputsIn(html);
    assert.equal(boxes.filter((i) => i.checked).length, 2);
    assert.equal(boxes.at(-1).checked, true);
    assert.equal(textBoxIn(html).text, 'Sleeps poorly');
  });

  test('ticking Other saves the empty entry; typing saves the text; unticking drops both', () => {
    const saved = [];
    const onChange = (value) => saved.push(value);
    const lastBox = (tree) => findAll(tree, (n) => n.type === 'input').at(-1);

    lastBox(treeOf(CheckboxGroup, { ...BOXES, allowOther: true, value: ['fatigued'], onChange })).props.onChange({ target: { checked: true } });
    otherBoxIn(treeOf(CheckboxGroup, { ...BOXES, allowOther: true, value: ['fatigued', '__other__:'], onChange })).props.onChange('Sleeps poorly');
    lastBox(treeOf(CheckboxGroup, { ...BOXES, allowOther: true, value: ['fatigued', '__other__:Sleeps poorly'], onChange })).props.onChange({ target: { checked: false } });

    assert.deepEqual(saved, [
      ['fatigued', '__other__:'],
      ['fatigued', '__other__:Sleeps poorly'],
      ['fatigued'],
    ]);
  });

  test('ticking an ordinary box keeps the Other text', () => {
    const saved = [];
    const tree = treeOf(CheckboxGroup, { ...BOXES, allowOther: true, value: ['__other__:Sleeps poorly'], onChange: (v) => saved.push(v) });
    const tickOf = (option) => findAll(tree, (n) => n.type === 'input')[OPTIONS.findIndex((o) => o.value === option)];
    tickOf('fatigued').props.onChange({ target: { checked: true } });
    assert.deepEqual(saved, [['__other__:Sleeps poorly', 'fatigued']]);
  });

  test('a saved Other answer is still shown after the template turns the choice off', () => {
    const html = render(CheckboxGroup, { ...BOXES, allowOther: false, value: ['__other__:Sleeps poorly'] });
    assert.equal(count(html, OTHER_LABEL), 1);
    assert.equal(textBoxIn(html).text, 'Sleeps poorly');
  });

  test('a note that is only being read shows the text as plain text', () => {
    const html = render(CheckboxGroup, { ...BOXES, allowOther: true, disabled: true, value: ['__other__:Sleeps poorly'] });
    assert.equal(textBoxIn(html), null);
    assert.equal(plainTextIn(html), 'Sleeps poorly');
  });
});

// ── Dropdown ──────────────────────────────────────────────────────────────────
const DROPDOWN = { label: 'Duration', options: OPTIONS, onChange() {} };

describe('Dropdown', () => {
  test('has no extra choice unless the template asks for it', () => {
    const html = render(SelectInput, { ...DROPDOWN, value: '' });
    assert.equal(count(html, OTHER_LABEL), 0);
    assert.equal(optionsIn(html).length, OPTIONS.length + 1); // the options and the "Select an option" prompt
  });

  test('lists the extra choice last, after the template\'s own options', () => {
    const choices = optionsIn(render(SelectInput, { ...DROPDOWN, allowOther: true, value: '' }));
    assert.deepEqual(choices.map((o) => o.value), ['', ...OPTIONS.map((o) => o.value), '__other__']);
    assert.equal(choices.at(-1).label, OTHER_LABEL);
  });

  test('opens the box full width under the list with the saved text when Other is selected', () => {
    const html = render(SelectInput, { ...DROPDOWN, allowOther: true, value: '__other__:About 5 weeks' });
    assert.equal(optionsIn(html).find((o) => o.selected)?.value, '__other__');
    const box = textBoxIn(html);
    assert.equal(box.text, 'About 5 weeks');
    assert.match(box.attrs, /\bw-full\b/);
    assert.doesNotMatch(box.attrs, /ml-6/);
  });

  test('has no text box while an ordinary option is selected', () => {
    const html = render(SelectInput, { ...DROPDOWN, allowOther: true, value: 'fatigued' });
    assert.equal(optionsIn(html).find((o) => o.selected)?.value, 'fatigued');
    assert.equal(textBoxIn(html), null);
  });

  test('selecting Other saves the empty Other answer, typing saves the text, selecting an option drops it', () => {
    const saved = [];
    const onChange = (value) => saved.push(value);
    const dropdown = (tree) => findAll(tree, (n) => n.type === 'select')[0];

    dropdown(treeOf(SelectInput, { ...DROPDOWN, allowOther: true, value: '', onChange })).props.onChange({ target: { value: '__other__' } });
    otherBoxIn(treeOf(SelectInput, { ...DROPDOWN, allowOther: true, value: '__other__:', onChange })).props.onChange('About 5 weeks');
    dropdown(treeOf(SelectInput, { ...DROPDOWN, allowOther: true, value: '__other__:About 5 weeks', onChange })).props.onChange({ target: { value: 'fatigued' } });
    dropdown(treeOf(SelectInput, { ...DROPDOWN, allowOther: true, value: '__other__:About 5 weeks', onChange })).props.onChange({ target: { value: '' } });

    assert.deepEqual(saved, ['__other__:', '__other__:About 5 weeks', 'fatigued', '']);
  });

  test('a saved Other answer is still shown after the template turns the choice off', () => {
    const html = render(SelectInput, { ...DROPDOWN, allowOther: false, value: '__other__:About 5 weeks' });
    assert.equal(optionsIn(html).filter((o) => o.value === '__other__').length, 1);
    assert.equal(textBoxIn(html).text, 'About 5 weeks');
  });

  test('a note that is only being read shows the text as plain text', () => {
    const html = render(SelectInput, { ...DROPDOWN, allowOther: true, disabled: true, value: '__other__:About 5 weeks' });
    assert.equal(textBoxIn(html), null);
    assert.equal(plainTextIn(html), 'About 5 weeks');
  });
});

// ── In a note: every place that draws the form ────────────────────────────────
const FIELDS = [
  { id: 'observations', type: 'checkbox_group', label: 'Clinical Observations', allowOther: true, options: OPTIONS },
  { id: 'mobility', type: 'radio', label: 'Mobility', allowOther: true, options: OPTIONS },
  { id: 'duration', type: 'select', label: 'Duration', allowOther: true, options: OPTIONS },
  // The flag is ignored on anything that is not one of the three choice fields.
  { id: 'comments', type: 'textarea', label: 'Comments', allowOther: true },
  { id: 'name', type: 'text', label: 'Name', allowOther: true },
  { id: 'score', type: 'number', label: 'Score', allowOther: true },
  { id: 'consent', type: 'checkbox', label: 'Consent given', allowOther: true },
];
const SECTIONS = [{ id: 's1', title: 'Observations', order: 1, fields: FIELDS }];
const ANSWERS = {
  observations: ['fatigued', '__other__:Sleeps poorly'],
  mobility: '__other__:Uses a walker',
  duration: '__other__:About 5 weeks',
};

describe('a note drawn by the shared form renderer', () => {
  const draw = (values, extra = {}) => render(DynamicFormRenderer, { sections: SECTIONS, values, onChange() {}, ...extra });

  test('offers the extra choice on the three choice fields and nowhere else', () => {
    assert.equal(count(draw({}), OTHER_LABEL), 3);
  });

  test('opens one text box per Other answer, each with its own text', () => {
    const html = draw(ANSWERS);
    assert.equal(count(html, 'data-other-text'), 3);
    for (const text of ['Sleeps poorly', 'Uses a walker', 'About 5 weeks']) assert.ok(html.includes(`>${text}</textarea>`), text);
  });

  test('opens no text box for an answer that is not Other', () => {
    const html = draw({ observations: ['fatigued'], mobility: 'fatigued', duration: 'fatigued' });
    assert.equal(count(html, 'data-other-text'), 0);
  });

  test('read-only (history, previous note, print) shows the text and has no editable text box', () => {
    const html = draw(ANSWERS, { disabled: true });
    assert.equal(textBoxIn(html), null); // the template's own Text Area field still draws a (disabled) <textarea>; Other's box must not
    assert.equal(count(html, 'data-other-text'), 3);
    for (const text of ['Sleeps poorly', 'Uses a walker', 'About 5 weeks']) assert.ok(html.includes(`>${text}</div>`), text);
  });

  test('the marker itself is never shown to a reader', () => {
    assert.ok(!draw(ANSWERS, { disabled: true }).includes('__other__:'));
  });

  test('a template that never turned the option on looks exactly as before', () => {
    const plain = SECTIONS.map((s) => ({ ...s, fields: s.fields.map(({ allowOther, ...field }) => field) }));
    const html = render(DynamicFormRenderer, { sections: plain, values: {}, onChange() {} });
    assert.equal(count(html, OTHER_LABEL), 0);
    assert.equal(count(html, 'data-other-text'), 0);
  });
});

// ── The template builder ──────────────────────────────────────────────────────
describe('the template builder\'s field settings', () => {
  const settings = (field) => ({ field, onChange() {}, onDelete() {} });
  const OFFER = /Include an “Other \(please specify\)” option/;

  test('offers the extra choice on Multiple Choice, Check Boxes and Dropdown', () => {
    for (const type of ['radio', 'checkbox_group', 'select']) {
      assert.match(render(FieldSettings, settings({ id: 'f', type, label: 'Q', options: OPTIONS })), OFFER, type);
    }
  });

  test('does not offer it on any other kind of field', () => {
    for (const type of ['text', 'textarea', 'number', 'scale', 'chart', 'heading', 'section_header', 'datetime', 'checkbox']) {
      assert.doesNotMatch(render(FieldSettings, settings({ id: 'f', type, label: 'Q' })), OFFER, type);
    }
  });

  test('shows the choice as it will appear, last, only while it is on', () => {
    const off = render(FieldSettings, settings({ id: 'f', type: 'radio', label: 'Q', options: OPTIONS }));
    const on = render(FieldSettings, settings({ id: 'f', type: 'radio', label: 'Q', options: OPTIONS, allowOther: true }));
    assert.equal(count(off, 'border-dashed'), 0);
    assert.equal(count(on, 'border-dashed'), 1);
    // The preview row sits below the last real option's text box.
    assert.ok(on.indexOf('border-dashed') > on.indexOf(`value="${OPTIONS.at(-1).label}"`));
  });

  const offerCheckbox = (tree) => {
    const label = findAll(tree, (n) => n.type === 'label' && textOf(n).includes('Include an “'))[0];
    return findAll(label, (n) => n.type === 'input')[0];
  };

  test('ticking it turns the template flag on, and unticking removes the flag from the saved template', () => {
    const results = [];
    const field = { id: 'f', type: 'radio', label: 'Q', options: OPTIONS };
    const onChange = (next) => results.push(next);

    offerCheckbox(FieldSettings({ field, onChange, onDelete() {} })).props.onChange({ target: { checked: true } });
    offerCheckbox(FieldSettings({ field: { ...field, allowOther: true }, onChange, onDelete() {} })).props.onChange({ target: { checked: false } });

    assert.equal(results[0].allowOther, true);
    assert.equal(results[1].allowOther, undefined);
    assert.ok(!JSON.stringify(results[1]).includes('allowOther'), 'the flag must not be saved when it is off');
    assert.deepEqual(results[1].options, OPTIONS);
  });

  const typeSelect = (tree, type) => findAll(tree, (n) => n.type === 'select' && n.props.value === type)[0];

  test('changing the field to a type that cannot carry it drops the flag; between choice types it stays', () => {
    const results = [];
    const field = { id: 'f', type: 'radio', label: 'Q', options: OPTIONS, allowOther: true };
    const tree = FieldSettings({ field, onChange: (next) => results.push(next), onDelete() {} });

    typeSelect(tree, 'radio').props.onChange({ target: { value: 'textarea' } });
    typeSelect(tree, 'radio').props.onChange({ target: { value: 'select' } });

    assert.equal(results[0].type, 'textarea');
    assert.ok(!JSON.stringify(results[0]).includes('allowOther'));
    assert.equal(results[1].type, 'select');
    assert.equal(results[1].allowOther, true);
  });

  test('typing an option label that would equal the built-in marker still gets an ordinary value', () => {
    const results = [];
    const field = { id: 'f', type: 'radio', label: 'Q', options: [{ value: 'a', label: 'A' }] };
    const tree = FieldSettings({ field, onChange: (next) => results.push(next), onDelete() {} });
    const labelBox = findAll(tree, (n) => n.type === 'input' && n.props.placeholder === 'Option 1')[0];

    labelBox.props.onChange({ target: { value: '__other__' } });
    labelBox.props.onChange({ target: { value: 'Other' } });

    assert.equal(results[0].options[0].value, 'option___other__');
    assert.equal(results[1].options[0].value, 'other');
  });
});

// ── Wiring that the browser checks cannot show on their own ───────────────────
describe('the screens that read an answer are wired to the shared rule', () => {
  test('the form renderer hands the flag to all three choice components, and only through allowsOther', () => {
    const renderer = source('features/clinical-template/components/DynamicFormRenderer.tsx');
    assert.equal(count(renderer, 'allowOther={allowsOther(field)}'), 3);
    assert.equal(count(renderer, 'allowOther='), 3);
  });

  test('the View screen prints a choice answer through the shared formatter, never the saved code', () => {
    const view = source('features/clinical-template/components/ViewClinicalNoteModal.tsx');
    assert.match(view, /formatChoiceAnswer\(field, value\)/);
    assert.match(view, /isChoiceType\(field\.type\)/);
  });

  test('the appointment notes list decodes an Other answer in its preview', () => {
    const tab = source('features/appointments/components/ClinicalNotesTab.tsx');
    assert.match(tab, /isOtherValue\(/);
    assert.match(tab, /describeOther\(/);
  });

  test('the older note page keeps a required choice from being satisfied by an empty Other', () => {
    const page = source('features/clinical-template/pages/NoteEditor.tsx');
    assert.match(page, /isUnspecifiedOther\(formValues\[field\.id\]\)/);
    assert.match(page, /Please specify your answer for \$\{field\.label\}/);
  });

  test('the builder derives option values through the guarded helper', () => {
    const builder = source('features/clinical-template/components/TemplateBuilder.tsx');
    assert.match(builder, /safeOptionValue\(newLabel, `option_\$\{index \+ 1\}`\)/);
  });

  test('the template type has the flag, documented', () => {
    assert.match(source('types/clinicalTemplate.ts'), /allowOther\?: boolean/);
  });
});
