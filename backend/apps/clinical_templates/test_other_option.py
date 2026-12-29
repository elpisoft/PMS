"""
The "Other (please specify)" choice of Multiple Choice, Check Boxes and Dropdown fields (client concern 11, 2026-12-27).

A template field may carry ``allowOther: true``. A note then saves a person's own answer as one entry that reads
``__other__:`` followed by what they typed, kept in the field's own value (a string, or one entry of a list). Printing
shows the option's label (not its saved value) and "Other: <text>". See ``choice_answers.py`` and ADR-022.

What is tested here:
- the formatting rule itself, over the cases in ``testdata/choice_answer_cases.json``, which ``frontend/tests/other-option.test.mjs``
  reads too (the forms and the View screen use the TypeScript copy, the print uses this one, so the two must agree);
- the printed note (the JSON and the HTML that the on-screen print and the emailed PDF are built from), including
  escaping, a template that has since dropped the option, text fields that must never be decoded, and a note whose
  template was deleted;
- that the server stores the template flag and the answers exactly as sent, and that Duplicate (item 10) copies the flag.

All fixtures are synthetic.
"""
import copy
import json
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.clinical_templates import choice_answers as ca
from apps.clinical_templates.models import ClinicalTemplate
from apps.clinical_templates.test_note_print import NotePrintFixtures, field_map
from apps.clinical_templates.test_template_duplicate import NoteTemplateFixtureMixin, TemplateDuplicateBase, TEMPLATES

NOTES = '/api/clinical-templates/notes/'

# The field and the cases are shared with frontend/tests/other-option.test.mjs, so both copies of the rule face the same table.
SHARED = json.loads((Path(__file__).resolve().parent / 'testdata' / 'choice_answer_cases.json').read_text(encoding='utf-8'))
RADIO = SHARED['field']
OBSERVATION_OPTIONS = RADIO['options']
ANSWER_CASES = [(case['name'], case['value'], case['expected']) for case in SHARED['cases']]


class OtherAnswerFormattingTests(SimpleTestCase):

    def test_every_case(self):
        for name, value, expected in ANSWER_CASES:
            with self.subTest(name):
                self.assertEqual(ca.format_choice_answer(RADIO, value), expected)

    def test_a_clinics_own_option_called_other_is_an_ordinary_option(self):
        """Clinics worked around the missing feature by adding an option called Other. It keeps working, apart from the new one."""
        field = {'id': 'f', 'type': 'radio', 'allowOther': True,
                 'options': [{'value': 'other', 'label': 'Other'}, {'value': 'fatigued', 'label': 'Fatigued'}]}
        self.assertEqual(ca.format_choice_answer(field, 'other'), 'Other')
        self.assertEqual(ca.format_choice_answer(field, ['fatigued', 'other']), 'Fatigued, Other')
        self.assertFalse(ca.is_other_value('other'))
        self.assertEqual(ca.format_choice_answer(field, '__other__:Something else'), 'Other: Something else')

    def test_a_field_without_options_prints_the_saved_value(self):
        """The older templates in the tests have no option list at all."""
        self.assertEqual(ca.format_choice_answer({'id': 'f', 'type': 'select'}, 'Mild'), 'Mild')
        self.assertEqual(ca.format_choice_answer({'id': 'f', 'type': 'checkbox_group'}, ['Lachman', 'McMurray']),
                         'Lachman, McMurray')

    def test_is_other_value_only_accepts_the_marker(self):
        for value in ('__other__', '__other__:', '__other__:x'):
            self.assertTrue(ca.is_other_value(value), value)
        for value in ('other', '_other_:x', 'x__other__:', '', None, ['__other__:x'], 5, {'a': 1}):
            self.assertFalse(ca.is_other_value(value), repr(value))

    def test_the_choice_types_are_the_three_the_builder_offers(self):
        self.assertEqual(set(ca.CHOICE_FIELD_TYPES), {'radio', 'checkbox_group', 'select'})

    def test_the_text_of_an_untyped_answer_is_empty(self):
        self.assertEqual(ca.other_text('__other__'), '')
        self.assertEqual(ca.other_text('fatigued'), '')

    def test_a_template_less_value_reads_other_entries(self):
        self.assertEqual(ca.readable_raw_value(['fatigued', '__other__:Sleeps poorly']), 'fatigued, Other: Sleeps poorly')
        self.assertEqual(ca.readable_raw_value('__other__:Sleeps poorly'), 'Other: Sleeps poorly')
        self.assertEqual(ca.readable_raw_value('Walked 2 km'), 'Walked 2 km')
        self.assertEqual(ca.readable_raw_value([3, 5]), '3, 5')


OTHER_STRUCTURE = {'version': '1.0', 'sections': [
    {'id': 'sec_obs', 'title': 'Clinical Observations', 'order': 1, 'fields': [
        {'id': 'observations', 'type': 'checkbox_group', 'label': 'Clinical Observations', 'allowOther': True,
         'options': OBSERVATION_OPTIONS},
        {'id': 'mobility', 'type': 'radio', 'label': 'Mobility', 'allowOther': True, 'options': OBSERVATION_OPTIONS},
        {'id': 'duration', 'type': 'select', 'label': 'Duration', 'allowOther': True, 'options': [
            {'value': 'acute', 'label': 'Acute (< 6 weeks)'}, {'value': 'chronic', 'label': 'Chronic (> 12 weeks)'}]},
        {'id': 'comments', 'type': 'textarea', 'label': 'Comments'},
    ]},
]}


class OtherAnswerPrintTests(NotePrintFixtures, TestCase):
    """The printed note: the JSON and the HTML behind the on-screen print and the emailed PDF."""

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.template = ClinicalTemplate.objects.create(
            name='Observation Note', clinic=self.main, created_by=self.owner, is_active=True,
            structure=copy.deepcopy(OTHER_STRUCTURE), category='CUSTOM')

    def printed(self, note):
        response = self.client.get(f'{NOTES}{note.id}/print_note/')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        return {key: field['value'] for key, field in field_map(response.data).items()}

    def printed_html(self, note):
        response = self.client.get(f'{NOTES}{note.id}/print_note_html/')
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_all_three_types_print_their_labels_and_the_other_text(self):
        note = self.make_note(self.template, {
            'observations': ['alert_and_oriented', '__other__:Sleeps poorly'],
            'mobility': '__other__:Uses a walker',
            'duration': '__other__:About 5 weeks',
        })
        values = self.printed(note)
        self.assertEqual(values['observations'], 'Alert and oriented, Other: Sleeps poorly')
        self.assertEqual(values['mobility'], 'Other: Uses a walker')
        self.assertEqual(values['duration'], 'Other: About 5 weeks')

    def test_the_html_print_shows_the_same_text(self):
        note = self.make_note(self.template, {'observations': ['fatigued', '__other__:Sleeps poorly'],
                                              'mobility': 'requires_mobility_assistance'})
        html = self.printed_html(note)
        self.assertIn('Fatigued, Other: Sleeps poorly', html)
        self.assertIn('Requires mobility assistance', html)
        self.assertNotIn('requires_mobility_assistance', html)
        self.assertNotIn('__other__', html)

    def test_an_ordinary_answer_prints_the_label_not_the_saved_value(self):
        """Before this item the print showed the saved value (`requires_mobility_assistance`) for these three types."""
        note = self.make_note(self.template, {'mobility': 'requires_mobility_assistance', 'duration': 'chronic',
                                              'observations': ['fatigued', 'alert_and_oriented']})
        values = self.printed(note)
        self.assertEqual(values['mobility'], 'Requires mobility assistance')
        self.assertEqual(values['duration'], 'Chronic (> 12 weeks)')
        self.assertEqual(values['observations'], 'Fatigued, Alert and oriented')

    def test_other_ticked_without_text_prints_other(self):
        note = self.make_note(self.template, {'observations': ['__other__:'], 'mobility': '__other__:'})
        values = self.printed(note)
        self.assertEqual(values['observations'], 'Other')
        self.assertEqual(values['mobility'], 'Other')

    def test_the_typed_text_is_escaped_in_the_html_print(self):
        note = self.make_note(self.template, {'mobility': '__other__:<script>alert(1)</script> & "quoted"'})
        html = self.printed_html(note)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;quoted&quot;', html)
        self.assertNotIn('__other__', html)

    def test_a_note_still_prints_its_other_answer_after_the_template_drops_the_option(self):
        note = self.make_note(self.template, {'mobility': '__other__:Uses a walker'})
        structure = copy.deepcopy(OTHER_STRUCTURE)
        for field in structure['sections'][0]['fields']:
            field.pop('allowOther', None)
        self.template.structure = structure
        self.template.save()
        self.assertEqual(self.printed(note)['mobility'], 'Other: Uses a walker')

    def test_text_fields_are_never_decoded(self):
        """Only the three choice types read the marker. A person who types it into a text area sees it printed as typed."""
        note = self.make_note(self.template, {'comments': '__other__:typed by hand', 'mobility': 'fatigued'})
        self.assertEqual(self.printed(note)['comments'], '__other__:typed by hand')

    def test_a_choice_field_with_nothing_chosen_is_left_out_as_before(self):
        note = self.make_note(self.template, {'observations': [], 'mobility': '', 'duration': ''})
        data = self.client.get(f'{NOTES}{note.id}/print_note/').data
        self.assertEqual(data['sections'], [])  # existing rule: empty fields are left out of custom-template prints

    def test_a_note_whose_template_was_deleted_reads_other_entries(self):
        note = self.make_note(self.template, {'observations': ['fatigued', '__other__:Sleeps poorly'],
                                              'mobility': '__other__:Uses a walker'})
        self.template.delete()
        note.refresh_from_db()
        self.assertIsNone(note.template)
        data = self.client.get(f'{NOTES}{note.id}/print_note/').data
        values = {f['label']: f['value'] for f in data['sections'][0]['fields']}
        self.assertEqual(values['Observations'], 'fatigued, Other: Sleeps poorly')  # the labels went with the template
        self.assertEqual(values['Mobility'], 'Other: Uses a walker')
        self.assertNotIn('__other__', self.printed_html(note))

    def test_the_server_saves_and_returns_the_answer_exactly_as_sent(self):
        """The autosave route stores the content as sent; nothing on the server rewrites an Other entry."""
        note = self.make_note(self.template, {'observations': [], 'mobility': ''})
        sent = {'observations': ['fatigued', '__other__:Sleeps poorly, restless'], 'mobility': '__other__:Uses a walker'}
        saved = self.client.post(f'{NOTES}{note.id}/autosave/', {'content': sent}, format='json')
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(self.client.get(f'{NOTES}{note.id}/').data['decrypted_content'], sent)
        # Choosing an ordinary option instead replaces the answer, and the typed text goes with it.
        replaced = {'observations': ['fatigued'], 'mobility': 'fatigued'}
        self.client.post(f'{NOTES}{note.id}/autosave/', {'content': replaced}, format='json')
        stored = self.client.get(f'{NOTES}{note.id}/').data['decrypted_content']
        self.assertEqual(stored, replaced)
        self.assertNotIn('__other__', str(stored))


class OtherOptionTemplateTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):
    """The flag is part of the template's structure: saved as sent, copied by Duplicate, and never shared with the copy."""

    def test_the_flag_is_saved_and_returned_as_sent(self):
        owner = self.api(self.world['A']['owner'])
        created = owner.post(TEMPLATES, {'name': 'Observation Note', 'category': 'CUSTOM',
                                         'structure': copy.deepcopy(OTHER_STRUCTURE)}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        fields = {f['id']: f for f in created.data['structure']['sections'][0]['fields']}
        self.assertIs(fields['observations']['allowOther'], True)
        self.assertIs(fields['duration']['allowOther'], True)
        self.assertNotIn('allowOther', fields['comments'])
        stored = ClinicalTemplate.objects.get(pk=created.data['id']).structure
        self.assertEqual(stored, OTHER_STRUCTURE)

    def test_turning_the_option_off_is_saved(self):
        template = self.note_template(structure=copy.deepcopy(OTHER_STRUCTURE))
        structure = copy.deepcopy(OTHER_STRUCTURE)
        del structure['sections'][0]['fields'][0]['allowOther']
        r = self.api(self.world['A']['owner']).patch(f'{TEMPLATES}{template.pk}/', {'structure': structure}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        fields = ClinicalTemplate.objects.get(pk=template.pk).structure['sections'][0]['fields']
        self.assertNotIn('allowOther', fields[0])
        self.assertIs(fields[1]['allowOther'], True)

    def test_duplicate_keeps_the_option_and_the_copy_is_independent(self):
        original = self.note_template(structure=copy.deepcopy(OTHER_STRUCTURE))
        r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        copy_id = r.data['id']
        copied_fields = ClinicalTemplate.objects.get(pk=copy_id).structure['sections'][0]['fields']
        self.assertTrue(all(f.get('allowOther') is True for f in copied_fields[:3]))
        # Switching it off in the copy leaves the original as it was.
        structure = copy.deepcopy(ClinicalTemplate.objects.get(pk=copy_id).structure)
        for field in structure['sections'][0]['fields']:
            field.pop('allowOther', None)
        self.api(self.world['A']['owner']).patch(f'{TEMPLATES}{copy_id}/', {'structure': structure}, format='json')
        original.refresh_from_db()
        self.assertEqual(original.structure, OTHER_STRUCTURE)
