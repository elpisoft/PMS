import copy
import json
import tempfile
from pathlib import Path

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.test import TestCase

from apps.accounts.models import User
from apps.clinics.models import Clinic
from apps.patients.models import Patient, PatientCase

from apps.outcomes.models import ClinicOutcomeMeasure, OutcomeAssessment, OutcomeAssessmentAuditLog, OutcomeDefinition
from apps.outcomes.scoring import score_assessment
from apps.outcomes.services import LIBRARY_DIR, load_library, publish_definition
from apps.outcomes.validation import DefinitionError, validate_answers, validate_definition


def synthetic(**overrides):
    """A made-up test-only measure (not a real instrument): 4 choice items, 2 subscales, one reversed."""
    options = [{'value': v, 'label': f'Option {v}'} for v in range(0, 4)]
    data = {
        'schema': 'malasakit.outcome-definition/1', 'code': 'TESTM', 'version': '1.0.0', 'name': 'Test measure',
        'abbreviation': 'TM', 'category': 'general_msk',
        'licence': {'category': 'D', 'notes': 'synthetic', 'approved_for_production': True},
        'items': [
            {'id': 'a1', 'type': 'single_choice', 'prompt': 'Item a1', 'options': options},
            {'id': 'a2', 'type': 'single_choice', 'prompt': 'Item a2', 'options': options},
            {'id': 'b1', 'type': 'single_choice', 'prompt': 'Item b1', 'options': options},
            {'id': 'b2', 'type': 'yes_no', 'prompt': 'Item b2', 'required': False},
        ],
        'scoring': {
            'method': 'sum', 'items': ['a1', 'a2', 'b1', 'b2'], 'range': [0, 10], 'direction': 'higher_worse',
            'reverse_items': ['a2'],
            'missing': {'max_missing': 0, 'rule': 'invalid'},
            'subscales': [
                {'id': 'sa', 'name': 'Sub A', 'items': ['a1', 'a2'], 'method': 'sum', 'range': [0, 6]},
                {'id': 'sb', 'name': 'Sub B', 'items': ['b1', 'b2'], 'method': 'percent_of_max'},
            ],
        },
    }
    data.update(overrides)
    return data


class DefinitionValidationTest(TestCase):
    def test_valid_definition_passes(self):
        validate_definition(synthetic())

    def test_library_files_are_valid(self):
        for path in Path(LIBRARY_DIR).glob('*.json'):
            validate_definition(json.loads(path.read_text()))

    def test_category_must_be_a_known_type_or_region(self):
        for category in ('general_msk', 'lumbar', 'cervical', 'shoulder', 'elbow', 'wrist_hand', 'hip', 'knee',
                         'foot_ankle', 'hamstring', 'neuro_balance', 'pain', 'back'):
            validate_definition(synthetic(category=category))
        for category in ('general', 'screening', 'spine', 'neck', '', None):
            with self.assertRaises(DefinitionError) as ctx:
                validate_definition(synthetic(category=category))
            self.assertTrue(any('category must be one of' in e for e in ctx.exception.errors))

    def test_problems_are_all_reported(self):
        bad = synthetic(code='bad code', version='1', items=[])
        with self.assertRaises(DefinitionError) as ctx:
            validate_definition(bad)
        text = ' '.join(ctx.exception.errors)
        self.assertIn('code', text)
        self.assertIn('version', text)
        self.assertIn('items', text)

    def test_unknown_scoring_method_is_rejected(self):
        data = synthetic()
        data['scoring']['method'] = 'eval("1+1")'
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_scoring_cannot_refer_to_unknown_item(self):
        data = synthetic()
        data['scoring']['items'] = ['a1', 'nope']
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_missing_answers_need_an_explicit_rule(self):
        data = synthetic()
        data['scoring']['missing'] = {'max_missing': 1, 'rule': 'invalid'}
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_licence_b_cannot_be_approved_without_confirmed_permission(self):
        for licence in (
            {'category': 'B', 'approved_for_production': True},
            {'category': 'B', 'approved_for_production': True, 'permission_confirmed': True},
            {'category': 'B', 'approved_for_production': True, 'permission_confirmed': True, 'permission_note': '  '},
            {'category': 'C', 'approved_for_production': True, 'permission_confirmed': True, 'permission_note': 'x'},
        ):
            data = synthetic()
            data['licence'] = licence
            with self.assertRaises(DefinitionError, msg=licence):
                validate_definition(data)

    def test_licence_b_with_recorded_permission_can_be_approved(self):
        data = synthetic()
        data['licence'] = {'category': 'B', 'approved_for_production': True, 'permission_confirmed': True,
                           'permission_note': 'Owner holds written permission.'}
        validate_definition(data)

    def test_slider_range_and_step_must_fit(self):
        data = synthetic()
        data['items'][0] = {'id': 'a1', 'type': 'slider', 'prompt': 'x', 'min': 0, 'max': 10, 'step': 3}
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_non_object_is_rejected(self):
        with self.assertRaises(DefinitionError):
            validate_definition(['not', 'an', 'object'])


class AnswerValidationTest(TestCase):
    def setUp(self):
        self.slider = synthetic(code='SLID')
        self.slider['items'] = [{
            'id': 's1', 'type': 'slider', 'prompt': 'x', 'min': 0, 'max': 100, 'step': 5, 'required': True,
        }]
        self.slider['scoring'] = {'method': 'sum', 'items': ['s1'], 'direction': 'higher_worse'}

    def test_slider_keeps_exact_value(self):
        self.assertEqual(validate_answers(self.slider, {'s1': 35}), {'s1': 35})

    def test_slider_rejects_out_of_range_and_off_step(self):
        for value in (-5, 105, 33, 'abc', True):
            with self.assertRaises(DefinitionError, msg=value):
                validate_answers(self.slider, {'s1': value})

    def test_required_item_must_be_answered(self):
        with self.assertRaises(DefinitionError):
            validate_answers(self.slider, {})

    def test_choice_must_be_an_option(self):
        with self.assertRaises(DefinitionError):
            validate_answers(synthetic(), {'a1': 9, 'a2': 1, 'b1': 1})

    def test_unknown_item_is_rejected(self):
        with self.assertRaises(DefinitionError):
            validate_answers(synthetic(), {'a1': 1, 'a2': 1, 'b1': 1, 'zzz': 1})


class ScoringTest(TestCase):
    def test_sum_with_reverse_and_subscales(self):
        answers = {'a1': 2, 'a2': 1, 'b1': 3, 'b2': True}
        result = score_assessment(synthetic(), answers)
        # a2 reversed: 0+3-1 = 2 ; total = 2 + 2 + 3 + 1
        self.assertEqual(result['total']['score'], 8)
        self.assertEqual(result['subscales']['sa']['score'], 4)
        # b: (3+1 - 0) / (3+1 - 0) * 100
        self.assertEqual(result['subscales']['sb']['score'], 100)

    def test_missing_answer_makes_score_invalid_not_zero(self):
        result = score_assessment(synthetic(), {'a1': 2, 'a2': 1, 'b1': 3})
        self.assertFalse(result['total']['valid'])
        self.assertIsNone(result['total']['score'])
        self.assertEqual(result['total']['missing'], 1)

    def test_prorate_rule_uses_mean_of_answered(self):
        data = synthetic()
        data['scoring']['missing'] = {'max_missing': 1, 'rule': 'prorate_mean'}
        result = score_assessment(data, {'a1': 2, 'a2': 1, 'b1': 3})
        # values 2, 2(rev), 3 -> total 7 over 3 -> 7/3*4
        self.assertEqual(result['total']['score'], round(7 / 3 * 4, 2))

    def test_mean_method(self):
        data = synthetic()
        data['scoring']['method'] = 'mean'
        result = score_assessment(data, {'a1': 2, 'a2': 1, 'b1': 3, 'b2': False})
        self.assertEqual(result['total']['score'], 1.75)

    def test_external_method_computes_nothing(self):
        data = synthetic()
        data['scoring'] = {'method': 'external', 'direction': 'higher_better'}
        self.assertIsNone(score_assessment(data, {})['total'])


class PublishingTest(TestCase):
    def test_publish_is_idempotent_and_immutable(self):
        first, created = publish_definition(synthetic())
        self.assertTrue(created)
        again, created = publish_definition(synthetic())
        self.assertFalse(created)
        self.assertEqual(first.pk, again.pk)

        changed = synthetic()
        changed['items'][0]['prompt'] = 'Edited wording'
        with self.assertRaises(DefinitionError):
            publish_definition(changed)

        first.definition = changed
        with self.assertRaises(ValueError):
            first.save()
        with self.assertRaises(ValueError):
            first.delete()

    def test_new_version_is_a_new_row(self):
        publish_definition(synthetic())
        v2 = synthetic(version='1.1.0')
        _, created = publish_definition(v2)
        self.assertTrue(created)
        self.assertEqual(OutcomeDefinition.objects.filter(code='TESTM').count(), 2)

    def test_load_library_command_and_rejection(self):
        # `migrate` already published the library files (post_migrate), so loading again changes nothing.
        self.assertTrue(OutcomeDefinition.objects.filter(code='NPRS').exists())
        self.assertEqual(dict(load_library())['NPRS.json'], 'unchanged')
        OutcomeDefinition.objects.all().delete()  # queryset delete skips the model's own guard
        self.assertEqual(dict(load_library())['NPRS.json'], 'created')
        call_command('load_outcome_definitions', stdout=open('/dev/null', 'w'))
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'broken.json').write_text('{"code": "x"}')
            (Path(tmp) / 'garbage.json').write_text('not json')
            outcome = dict(load_library(tmp))
        self.assertTrue(outcome['broken.json'].startswith('REJECTED'))
        self.assertTrue(outcome['garbage.json'].startswith('REJECTED'))


def make_user(email, clinic, role, **extra):
    return User.objects.create_user(email=email, password='password', first_name=role.title(), last_name='U',
                                    clinic=clinic, role=role, **extra)


class OutcomeApiTest(APITestCase):
    def setUp(self):
        cache.clear()  # the password check shares the login lockout counter
        self.clinic = Clinic.objects.create(name='Clinic A')
        self.branch1 = Clinic.objects.create(name='Branch 1', parent_clinic=self.clinic)
        self.branch2 = Clinic.objects.create(name='Branch 2', parent_clinic=self.clinic)
        self.other_clinic = Clinic.objects.create(name='Clinic B')

        self.owner = make_user('o@example.com', self.clinic, 'OWNER')
        self.manager = make_user('m@example.com', self.clinic, 'BRANCH_MANAGER')
        self.prac = make_user('p@example.com', self.clinic, 'PRACTITIONER', clinic_branch=self.branch1)
        self.finance = make_user('f@example.com', self.clinic, 'FINANCE')
        self.other_owner = make_user('ob@example.com', self.other_clinic, 'OWNER')

        self.p1 = Patient.objects.create(first_name='Ann', last_name='One', date_of_birth='1990-01-01',
                                         clinic=self.branch1, home_branch=self.branch1)
        self.p2 = Patient.objects.create(first_name='Bea', last_name='Two', date_of_birth='1990-01-01',
                                         clinic=self.branch2, home_branch=self.branch2)
        self.p_other = Patient.objects.create(first_name='Cy', last_name='Three', date_of_birth='1990-01-01',
                                              clinic=self.other_clinic, home_branch=self.other_clinic)
        self.case = PatientCase.objects.create(patient=self.p1, title='Case 1')
        self.case_other = PatientCase.objects.create(patient=self.p2, title='Case 2')

        self.defn, _ = publish_definition(synthetic())
        self.nprs, _ = publish_definition(json.loads((Path(LIBRARY_DIR) / 'NPRS.json').read_text()))
        self.vas, _ = publish_definition(json.loads((Path(LIBRARY_DIR) / 'VAS_PAIN.json').read_text()))
        self.answers = {'a1': 2, 'a2': 1, 'b1': 3, 'b2': True}

    def enable(self, code, user=None, clinic=None):
        self.client.force_authenticate(user=user or self.owner)
        return self.client.post(reverse('outcome-library-toggle', args=[code]), {'enabled': True}, format='json')

    def create(self, user=None, **overrides):
        self.client.force_authenticate(user=user or self.owner)
        body = {'patient': self.p1.id, 'definition': self.defn.id, 'answers': self.answers, 'password': 'password'}
        body.update(overrides)
        return self.client.post(reverse('outcome-assessments-list'), body, format='json')

    # ── clinic library ──
    def test_library_is_manager_only(self):
        self.client.force_authenticate(user=self.prac)
        self.assertEqual(self.client.get(reverse('outcome-library')).status_code, 403)
        self.assertEqual(self.enable('NPRS', user=self.prac).status_code, 403)
        self.assertEqual(self.enable('NPRS', user=self.manager).status_code, 200)

    def test_unapproved_measure_is_not_in_the_library(self):
        data = synthetic(code='LOCKED')
        data['licence'] = {'category': 'D', 'approved_for_production': False}
        publish_definition(data)
        self.client.force_authenticate(user=self.owner)
        codes = {row['code'] for row in self.client.get(reverse('outcome-library')).data}
        self.assertNotIn('LOCKED', codes)
        self.assertEqual(self.enable('LOCKED').status_code, 400)

    def test_enable_is_per_clinic(self):
        self.enable('NPRS')
        self.client.force_authenticate(user=self.other_owner)
        rows = {r['code']: r['enabled'] for r in self.client.get(reverse('outcome-library')).data}
        self.assertFalse(rows['NPRS'])
        self.client.force_authenticate(user=self.prac)
        ids = [d['code'] for d in self.client.get(reverse('outcome-definitions')).data]
        self.assertEqual(ids, ['NPRS'])

    def test_definitions_need_feature_access(self):
        self.client.force_authenticate(user=self.finance)
        self.assertEqual(self.client.get(reverse('outcome-definitions')).status_code, 403)

    # ── assessments ──
    def test_cannot_use_a_measure_that_is_switched_off(self):
        response = self.create()
        self.assertEqual(response.status_code, 400)
        self.assertIn('definition', response.data)

    def test_create_scores_on_the_server_and_encrypts_answers(self):
        self.enable('TESTM')
        response = self.create(patient_case=self.case.id, scores={'total': {'score': 999}})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['scores']['total']['score'], 8)
        row = OutcomeAssessment.objects.get(pk=response.data['id'])
        self.assertNotIn('"a1"', row.encrypted_answers)
        self.assertEqual(row.answers, {'a1': 2, 'a2': 1, 'b1': 3, 'b2': True})
        self.assertEqual(row.patient_case_id, self.case.id)
        self.assertEqual(row.clinic_id, self.clinic.id)
        self.assertEqual(row.scoring_snapshot['method'], 'sum')

    def test_invalid_answers_are_rejected(self):
        self.enable('TESTM')
        response = self.create(answers={'a1': 99, 'a2': 1, 'b1': 3})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(OutcomeAssessment.objects.count(), 0)

    def test_slider_value_is_stored_exactly(self):
        data = synthetic(code='SLIDER')
        data['items'] = [{'id': 'pain_vas', 'type': 'slider', 'prompt': 'x', 'min': 0, 'max': 100, 'step': 1}]
        data['scoring'] = {'method': 'sum', 'items': ['pain_vas'], 'range': [0, 100], 'direction': 'higher_worse'}
        slider, _ = publish_definition(data)
        self.enable('SLIDER')
        response = self.create(definition=slider.id, answers={'pain_vas': 37})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(OutcomeAssessment.objects.get().answers, {'pain_vas': 37})
        self.assertEqual(self.create(definition=slider.id, answers={'pain_vas': 101}).status_code, 400)
        self.assertEqual(self.create(definition=slider.id, answers={'pain_vas': 36.5}).status_code, 400)

    def test_case_must_belong_to_the_patient(self):
        self.enable('TESTM')
        self.assertEqual(self.create(patient_case=self.case_other.id).status_code, 400)

    def test_other_clinics_patient_is_refused(self):
        self.enable('TESTM')
        self.assertEqual(self.create(patient=self.p_other.id).status_code, 400)

    def test_practitioner_only_reaches_own_branch_patients(self):
        self.enable('TESTM')
        self.assertEqual(self.create(user=self.prac, patient=self.p2.id).status_code, 400)
        self.assertEqual(self.create(user=self.prac, patient=self.p1.id).status_code, 201)

    def test_history_is_clinic_scoped_and_repeat_creates_new_rows(self):
        self.enable('TESTM')
        self.create()
        self.create()
        self.client.force_authenticate(user=self.owner)
        listed = self.client.get(reverse('outcome-assessments-list'), {'patient': self.p1.id}).data
        self.assertEqual(len(listed['results'] if isinstance(listed, dict) else listed), 2)
        self.client.force_authenticate(user=self.other_owner)
        listed = self.client.get(reverse('outcome-assessments-list')).data
        self.assertEqual(len(listed['results'] if isinstance(listed, dict) else listed), 0)

    def test_history_survives_switching_off_and_a_new_version(self):
        self.enable('TESTM')
        saved = self.create().data
        # switch off
        self.client.force_authenticate(user=self.owner)
        self.client.post(reverse('outcome-library-toggle', args=['TESTM']), {'enabled': False}, format='json')
        # publish a changed version
        v2 = synthetic(version='2.0.0')
        v2['items'][0]['prompt'] = 'Reworded item a1'
        v2['scoring']['method'] = 'mean'
        publish_definition(v2)

        detail = self.client.get(reverse('outcome-assessments-detail', args=[saved['id']])).data
        self.assertEqual(detail['version'], '1.0.0')
        self.assertEqual(detail['scores']['total']['score'], 8)
        self.assertEqual(detail['items'][0]['prompt'], 'Item a1')
        self.assertEqual(detail['answers']['a1'], 2)

    def test_newer_version_is_offered_after_publishing(self):
        self.enable('TESTM')
        publish_definition(synthetic(version='1.2.0'))
        self.client.force_authenticate(user=self.owner)
        shown = self.client.get(reverse('outcome-definitions')).data
        self.assertEqual([d['version'] for d in shown], ['1.2.0'])

    def test_void_keeps_the_record_and_needs_a_reason(self):
        self.enable('TESTM')
        saved = self.create().data
        url = reverse('outcome-assessments-void', args=[saved['id']])
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'reason': 'Wrong patient'}, format='json').status_code, 200)
        row = OutcomeAssessment.objects.get(pk=saved['id'])
        self.assertEqual(row.status, 'VOIDED')
        self.assertEqual(row.void_reason, 'Wrong patient')

    def test_trend_skips_voided_and_invalid_results(self):
        self.enable('TESTM')
        ok = self.create().data
        voided = self.create().data
        self.client.post(reverse('outcome-assessments-void', args=[voided['id']]), {'reason': 'x'}, format='json')
        self.client.force_authenticate(user=self.owner)
        data = self.client.get(reverse('outcome-assessments-trend'), {'patient': self.p1.id, 'code': 'TESTM'}).data
        self.assertEqual([p['id'] for p in data['points']], [ok['id']])
        self.assertIn('completed_at', data['points'][0])
        self.assertEqual(data['measure']['direction'], 'higher_worse')

    def test_read_only_user_cannot_create(self):
        self.enable('TESTM')
        ro = make_user('ro@example.com', self.clinic, 'READ_ONLY')
        self.assertEqual(self.create(user=ro).status_code, 403)

    def test_patient_merge_moves_assessments(self):
        from apps.patients.services.merge_service import PatientMergeService
        self.enable('TESTM')
        saved = self.create().data
        self.assertEqual(PatientMergeService._transfer(OutcomeAssessment, self.p1, self.p2), [saved['id']])
        self.assertEqual(OutcomeAssessment.objects.get().patient_id, self.p2.id)

    # ── password confirmation ──
    def test_password_is_required(self):
        self.enable('TESTM')
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(reverse('outcome-assessments-list'), {
            'patient': self.p1.id, 'definition': self.defn.id, 'answers': self.answers}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.data)
        self.assertEqual(OutcomeAssessment.objects.count(), 0)

    def test_wrong_password_saves_nothing(self):
        self.enable('TESTM')
        response = self.create(password='not-the-password')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Incorrect password', str(response.data['password']))
        self.assertEqual(OutcomeAssessment.objects.count(), 0)

    def test_repeated_wrong_passwords_lock_out_even_the_right_one(self):
        self.enable('TESTM')
        for _ in range(5):
            self.assertEqual(self.create(password='nope').status_code, 400)
        locked = self.create(password='password')
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(OutcomeAssessment.objects.count(), 0)

    def test_right_password_after_a_wrong_one_saves(self):
        self.enable('TESTM')
        self.assertEqual(self.create(password='nope').status_code, 400)
        self.assertEqual(self.create().status_code, 201)

    def test_password_is_not_stored_or_returned(self):
        self.enable('TESTM')
        response = self.create()
        self.assertNotIn('password', response.data)

    # ── Bournemouth Back Questionnaire (library file) ──
    def test_bournemouth_is_in_the_library_and_scores_as_a_sum(self):
        self.enable('BQ_BACK')
        bq = OutcomeDefinition.objects.get(code='BQ_BACK')
        self.assertEqual(len(bq.definition['items']), 7)
        answers = {i['id']: 5 for i in bq.definition['items']}
        response = self.create(definition=bq.id, answers=answers)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['scores']['total']['score'], 35)
        self.assertEqual(response.data['scores']['total']['range'], [0, 70])
        self.assertEqual(response.data['scores']['direction'], 'higher_worse')

    def test_bournemouth_needs_every_answer(self):
        self.enable('BQ_BACK')
        bq = OutcomeDefinition.objects.get(code='BQ_BACK')
        answers = {i['id']: 5 for i in bq.definition['items'][:-1]}
        self.assertEqual(self.create(definition=bq.id, answers=answers).status_code, 400)

    # ── void details and the emailed report ──
    def test_list_shows_who_voided_and_when(self):
        self.enable('TESTM')
        saved = self.create().data
        self.client.post(reverse('outcome-assessments-void', args=[saved['id']]), {'reason': 'Wrong visit'}, format='json')
        listed = self.client.get(reverse('outcome-assessments-list'), {'patient': self.p1.id}).data
        row = (listed['results'] if isinstance(listed, dict) else listed)[0]
        self.assertTrue(row['voided_by_name'])
        self.assertIsNotNone(row['voided_at'])
        self.assertTrue(row['created_by_name'])

    def _email(self, user=None, assessment_id=None, **fields):
        self.client.force_authenticate(user=user or self.owner)
        if assessment_id is None:
            assessment_id = self.saved_id
        body = {'to': 'someone@example.com', 'attachment': SimpleUploadedFile('r.pdf', b'%PDF-1.4 test', content_type='application/pdf')}
        body.update(fields)
        return self.client.post(reverse('outcome-assessments-email', args=[assessment_id]), body, format='multipart')

    def _saved(self):
        self.enable('TESTM')
        self.saved_id = self.create().data['id']

    def test_email_sends_the_pdf_and_is_audited(self):
        self._saved()
        response = self._email()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['someone@example.com'])
        self.assertEqual(sent.attachments[0][2], 'application/pdf')
        self.assertTrue(OutcomeAssessmentAuditLog.objects.filter(assessment_id=self.saved_id, action='EMAILED').exists())

    def test_email_rejects_a_bad_address_a_non_pdf_and_a_missing_file(self):
        self._saved()
        self.assertEqual(self._email(to='not-an-email').status_code, 400)
        self.assertEqual(self._email(attachment=SimpleUploadedFile('r.pdf', b'hello', content_type='application/pdf')).status_code, 400)
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(reverse('outcome-assessments-email', args=[self.saved_id]), {'to': 'a@example.com'}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_defaults_to_the_patient_address_and_needs_one(self):
        self._saved()
        self.assertEqual(self._email(to='').status_code, 400)  # patient has no email on file
        self.p1.email = 'patient@example.com'
        self.p1.save()
        self.assertEqual(self._email(to='').status_code, 200)
        self.assertEqual(mail.outbox[0].to, ['patient@example.com'])

    def test_email_is_limited_to_your_clinic_and_to_editors(self):
        self._saved()
        self.assertEqual(self._email(user=self.other_owner).status_code, 404)
        ro = make_user('ro2@example.com', self.clinic, 'READ_ONLY')
        self.assertEqual(self._email(user=ro).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)


# ── Grouping by type and body region ──
class CatalogueTest(TestCase):
    def test_sections_and_spine_sub_sections(self):
        from apps.outcomes.catalogue import classify
        self.assertEqual(classify('general_msk'),
                         {'group': 'general_msk', 'group_label': 'General Musculoskeletal', 'subgroup_label': ''})
        self.assertEqual(classify('lumbar'), {'group': 'spine', 'group_label': 'Spine', 'subgroup_label': 'Lumbar'})
        self.assertEqual(classify('cervical')['subgroup_label'], 'Cervical')
        self.assertEqual(classify('wrist_hand')['group_label'], 'Wrist & Hand')
        self.assertEqual(classify('neuro_balance')['group_label'], 'Neurological & Balance')

    def test_legacy_categories_of_published_definitions(self):
        from apps.outcomes.catalogue import classify
        self.assertEqual(classify('pain'), classify('general_msk'))   # NPRS, VAS
        self.assertEqual(classify('back'), classify('lumbar'))        # Bournemouth Back

    def test_sort_order_is_section_then_sub_section_then_name(self):
        from apps.outcomes.catalogue import sort_key
        rows = [('knee', 'Kujala'), ('cervical', 'Bournemouth Neck'), ('back', 'Roland'), ('lumbar', 'Bournemouth Back'),
                ('neuro_balance', 'Berg'), ('pain', 'NPRS'), ('general_msk', 'MSK-HQ'), ('shoulder', 'SPADI')]
        ordered = [name for _, name in sorted(rows, key=lambda r: sort_key(*r))]
        self.assertEqual(ordered, ['MSK-HQ', 'NPRS', 'Bournemouth Back', 'Roland', 'Bournemouth Neck', 'SPADI',
                                   'Kujala', 'Berg'])

    def test_most_used_list(self):
        from apps.outcomes.catalogue import most_used_rank
        self.assertEqual([most_used_rank(c) for c in ('NPRS', 'PSFS', 'GROC', 'RMDQ', 'STARTBACK')], [0, 1, 2, 3, 4])
        self.assertIsNone(most_used_rank('PSEQ'))


# ── Library files added 2026-11-23: RMDQ, PSEQ, ÖMPSQ short form ──
def library_file(name):
    return json.loads((Path(LIBRARY_DIR) / name).read_text(encoding='utf-8'))


def total_of(definition, answers):
    return score_assessment(definition, validate_answers(definition, answers))['total']


class NewLibraryScoringTest(TestCase):
    def test_rmdq_counts_ticked_statements(self):
        rmdq = library_file('RMDQ.json')
        ids = [i['id'] for i in rmdq['items']]
        self.assertEqual(len(ids), 24)
        self.assertEqual(total_of(rmdq, {i: True for i in ids})['score'], 24)
        self.assertEqual(total_of(rmdq, {i: False for i in ids})['score'], 0)
        some = {i: (n < 5) for n, i in enumerate(ids)}
        self.assertEqual(total_of(rmdq, some)['score'], 5)
        self.assertEqual(rmdq['category'], 'lumbar')

    def test_rmdq_needs_every_statement_answered(self):
        rmdq = library_file('RMDQ.json')
        with self.assertRaises(DefinitionError):
            validate_answers(rmdq, {i['id']: True for i in rmdq['items'][:-1]})

    def test_pseq_sums_ten_items_zero_to_sixty_higher_better(self):
        pseq = library_file('PSEQ.json')
        ids = [i['id'] for i in pseq['items']]
        self.assertEqual(len(ids), 10)
        self.assertEqual(total_of(pseq, {i: 6 for i in ids})['score'], 60)
        self.assertEqual(total_of(pseq, {i: 0 for i in ids})['score'], 0)
        self.assertEqual(total_of(pseq, {i: n % 7 for n, i in enumerate(ids)})['score'], 0 + 1 + 2 + 3 + 4 + 5 + 6 + 0 + 1 + 2)
        self.assertEqual(pseq['scoring']['direction'], 'higher_better')
        with self.assertRaises(DefinitionError):
            validate_answers(pseq, {i: 7 for i in ids})

    def test_ompsq_reverses_items_3_4_and_8(self):
        ompsq = library_file('OMPSQ_SF.json')
        ids = [i['id'] for i in ompsq['items']]
        self.assertEqual(len(ids), 10)
        # Lowest possible: shortest duration (1), 0 on every forward item, 10 on the reversed items.
        low = {i: 0 for i in ids} | {'q01': 1, 'q03': 10, 'q04': 10, 'q08': 10}
        self.assertEqual(total_of(ompsq, low)['score'], 1)
        # Highest possible: over 1 year (10), 10 on forward items, 0 on reversed items.
        high = {i: 10 for i in ids} | {'q03': 0, 'q04': 0, 'q08': 0}
        self.assertEqual(total_of(ompsq, high)['score'], 100)
        # The form's example: 7 circled on a reversed item scores 10 - 7 = 3.
        example = dict(low) | {'q03': 7}
        self.assertEqual(total_of(ompsq, example)['score'], 1 + 3)
        self.assertEqual(ompsq['scoring']['range'], [1, 100])

    def test_ompsq_duration_must_be_one_of_the_ten_ranges(self):
        ompsq = library_file('OMPSQ_SF.json')
        answers = {i['id']: 5 for i in ompsq['items']} | {'q01': 0}
        with self.assertRaises(DefinitionError):
            validate_answers(ompsq, answers)


class GroupedLibraryApiTest(APITestCase):
    """The library and the definitions list carry the type and region, in display order."""
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_library_rows_are_grouped_and_ordered(self):
        self.client.force_authenticate(user=self.owner)
        rows = self.client.get(reverse('outcome-library')).data
        by_code = {r['code']: r for r in rows}
        for code in ('RMDQ', 'PSEQ', 'OMPSQ_SF', 'BQ_BACK', 'NPRS'):
            self.assertIn(code, by_code)
        self.assertEqual((by_code['PSEQ']['group'], by_code['PSEQ']['group_label']),
                         ('general_msk', 'General Musculoskeletal'))
        self.assertEqual(by_code['OMPSQ_SF']['group'], 'general_msk')
        self.assertEqual(by_code['NPRS']['group'], 'general_msk')
        self.assertEqual((by_code['RMDQ']['group'], by_code['RMDQ']['subgroup_label']), ('spine', 'Lumbar'))
        self.assertEqual((by_code['BQ_BACK']['group'], by_code['BQ_BACK']['subgroup_label']), ('spine', 'Lumbar'))
        self.assertEqual(by_code['NPRS']['most_used_rank'], 0)
        self.assertEqual(by_code['RMDQ']['most_used_rank'], 3)
        self.assertIsNone(by_code['PSEQ']['most_used_rank'])
        from apps.outcomes.catalogue import SECTIONS
        order = [section[0] for section in SECTIONS]
        groups = [order.index(r['group']) for r in rows if r['code'] != 'TESTM']
        self.assertEqual(groups, sorted(groups))

    def test_enabled_definitions_carry_the_group(self):
        for code in ('RMDQ', 'NPRS', 'OMPSQ_SF'):
            self.enable(code)
        self.client.force_authenticate(user=self.prac)
        data = self.client.get(reverse('outcome-definitions')).data
        self.assertEqual([d['code'] for d in data], ['OMPSQ_SF', 'NPRS', 'RMDQ'])  # the client's order
        self.assertEqual([d['group'] for d in data], ['general_msk', 'general_msk', 'spine'])
        self.assertEqual(data[2]['subgroup_label'], 'Lumbar')
        self.assertEqual([d['most_used_rank'] for d in data], [None, 0, 3])

    def test_rmdq_can_be_recorded_through_the_api(self):
        self.enable('RMDQ')
        rmdq = OutcomeDefinition.objects.get(code='RMDQ')
        answers = {i['id']: n % 2 == 0 for n, i in enumerate(rmdq.definition['items'])}
        response = self.create(definition=rmdq.id, answers=answers)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['scores']['total']['score'], 12)
        self.assertEqual(response.data['scores']['total']['range'], [0, 24])


# ── Pain VAS retired: not on the client's approved list (2026-11-26) ──
class RetiredMeasureTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_library_load_retires_pain_vas(self):
        self.assertIsNotNone(OutcomeDefinition.objects.get(code='VAS_PAIN').retired_at)
        self.client.force_authenticate(user=self.owner)
        codes = {r['code'] for r in self.client.get(reverse('outcome-library')).data}
        self.assertNotIn('VAS_PAIN', codes)
        self.assertIn('NPRS', codes)
        self.assertEqual(self.enable('VAS_PAIN').status_code, 400)

    def test_retiring_hides_it_from_new_assessments_but_keeps_history(self):
        from apps.outcomes.services import retire_measures
        OutcomeDefinition.objects.filter(code='VAS_PAIN').update(retired_at=None)
        self.assertEqual(self.enable('VAS_PAIN').status_code, 200)
        saved = self.create(definition=self.vas.id, answers={'pain_vas': 40}, patient_case=self.case.id)
        self.assertEqual(saved.status_code, 201, saved.data)

        self.assertEqual(retire_measures(), [('VAS_PAIN', 'retired')])
        self.assertEqual(retire_measures(), [])  # already retired: nothing to do

        self.client.force_authenticate(user=self.prac)
        self.assertNotIn('VAS_PAIN', [d['code'] for d in self.client.get(reverse('outcome-definitions')).data])
        refused = self.create(definition=self.vas.id, answers={'pain_vas': 10})
        self.assertEqual(refused.status_code, 400)

        self.client.force_authenticate(user=self.owner)
        detail = self.client.get(reverse('outcome-assessments-detail', args=[saved.data['id']])).data
        self.assertEqual((detail['code'], detail['scores']['total']['score']), ('VAS_PAIN', 40))
        listed = self.client.get(reverse('outcome-assessments-list'), {'patient': self.p1.id}).data
        rows = listed['results'] if isinstance(listed, dict) else listed
        self.assertIn(saved.data['id'], [r['id'] for r in rows])


# ── Phase 2 (2026-11-26): option ids, result bands, STarT Back, ÖMPSQ short form band ──
def with_option_ids():
    """The synthetic measure with item a1 turned into options that share scores (STarT Back item 9 works this way)."""
    data = synthetic()
    data['items'][0] = {'id': 'a1', 'type': 'single_choice', 'prompt': 'Item a1', 'options': [
        {'id': 'never', 'value': 0, 'label': 'Never'},
        {'id': 'rarely', 'value': 0, 'label': 'Rarely'},
        {'id': 'often', 'value': 3, 'label': 'Often'},
    ]}
    return data


def with_bands(bands, **overrides):
    data = synthetic(**overrides)
    data['interpretation'] = {'label': 'Group', 'bands': bands, 'source': 'synthetic'}
    return data


def band(label, *conditions):
    return {'label': label, 'when': list(conditions)}


class OptionIdTest(TestCase):
    answers = {'a1': 'often', 'a2': 0, 'b1': 0, 'b2': False}

    def assert_rejected(self, data, text):
        with self.assertRaises(DefinitionError) as caught:
            validate_definition(data)
        self.assertIn(text, ' '.join(caught.exception.errors))

    def test_options_with_ids_may_share_a_value(self):
        validate_definition(with_option_ids())

    def test_ids_must_be_on_every_option_or_none(self):
        data = with_option_ids()
        del data['items'][0]['options'][2]['id']
        self.assert_rejected(data, 'every option an id')

    def test_duplicate_and_malformed_ids_are_rejected(self):
        data = with_option_ids()
        data['items'][0]['options'][1]['id'] = 'never'
        self.assert_rejected(data, 'used twice')
        for bad in ('Never', '', 3):
            data['items'][0]['options'][1]['id'] = bad
            self.assert_rejected(data, 'option ids must be')

    def test_without_ids_a_repeated_value_is_still_rejected(self):
        data = synthetic()
        data['items'][0]['options'] = [{'value': 0, 'label': 'A'}, {'value': 0, 'label': 'B'}]
        self.assert_rejected(data, 'option value 0 is used twice')

    def test_the_answer_is_the_id_and_it_is_stored_as_the_id(self):
        data = with_option_ids()
        self.assertEqual(validate_answers(data, self.answers)['a1'], 'often')
        for bad in ('sometimes', 0, 3, True, ['often']):
            with self.assertRaises(DefinitionError):
                validate_answers(data, self.answers | {'a1': bad})

    def test_scoring_uses_the_value_behind_the_id(self):
        data = with_option_ids()
        for option_id, value in (('never', 0), ('rarely', 0), ('often', 3)):
            scores = score_assessment(data, validate_answers(data, self.answers | {'a1': option_id}))
            self.assertEqual(scores['subscales']['sa']['score'], value + 3)  # a2 = 0 is reversed to 3

    def test_reverse_scoring_uses_the_value_behind_the_id(self):
        data = with_option_ids()
        data['scoring']['reverse_items'] = ['a1']
        scores = score_assessment(data, validate_answers(data, self.answers | {'a1': 'rarely', 'a2': 0}))
        self.assertEqual(scores['subscales']['sa']['score'], 3)  # 0 + 3 - 0, plus a2 = 0

    def test_items_without_ids_behave_as_before(self):
        data = synthetic()
        cleaned = validate_answers(data, {'a1': '2', 'a2': 1, 'b1': 3, 'b2': True})
        self.assertEqual(cleaned['a1'], 2)
        with self.assertRaises(DefinitionError):
            validate_answers(data, {'a1': 'often', 'a2': 1, 'b1': 3, 'b2': True})


class ResultBandTest(TestCase):
    # synthetic(): total = a1 + (3 - a2) + b1 + b2, subscale sa = a1 + (3 - a2)
    def scores(self, data, a1=0, a2=3, b1=0, b2=False, **extra):
        answers = {'a1': a1, 'a2': a2, 'b1': b1, 'b2': b2} | extra
        answers = {k: v for k, v in answers.items() if v is not None}
        return score_assessment(data, answers)

    def band_of(self, data, **answers):
        return self.scores(data, **answers)['interpretation']['band']

    def test_first_matching_band_wins(self):
        data = with_bands([band('First', {'score': 'total', 'min': 0}), band('Second', {'score': 'total', 'min': 0})])
        validate_definition(data)
        self.assertEqual(self.scores(data)['interpretation'], {'label': 'Group', 'band': 'First'})

    def test_min_max_include_the_number_and_above_below_leave_it_out(self):
        for bound, matching in (('min', [3, 4]), ('max', [2, 3]), ('above', [4]), ('below', [2])):
            data = with_bands([band('Hit', {'score': 'total', bound: 3})])
            validate_definition(data)
            hits = [n for n in (2, 3, 4) if self.band_of(data, a1=min(n, 3), b1=n - min(n, 3)) == 'Hit']
            self.assertEqual(hits, matching, bound)

    def test_all_conditions_of_a_band_must_hold(self):
        data = with_bands([band('Both', {'score': 'total', 'min': 3}, {'score': 'sa', 'min': 3})])
        validate_definition(data)
        self.assertEqual(self.band_of(data, a1=3), 'Both')
        self.assertIsNone(self.band_of(data, b1=3))  # total 3, sub-score 0

    def test_no_matching_band_is_none(self):
        data = with_bands([band('High', {'score': 'total', 'above': 8})])
        self.assertEqual(self.scores(data)['interpretation'], {'label': 'Group', 'band': None})

    def test_an_invalid_score_gives_no_band_and_no_later_band_is_used(self):
        data = with_bands([
            band('Needs total', {'score': 'total', 'max': 99}),
            band('Needs sub-score only', {'score': 'sa', 'min': 0}),
        ])
        scores = self.scores(data, b1=None)
        self.assertFalse(scores['total']['valid'])
        self.assertTrue(scores['subscales']['sa']['valid'])
        self.assertIsNone(scores['interpretation']['band'])

    def test_definitions_without_bands_are_unchanged(self):
        self.assertNotIn('interpretation', self.scores(synthetic()))
        validate_definition(synthetic(interpretation=None))
        self.assertNotIn('interpretation', self.scores(synthetic(interpretation=None)))

    def test_bands_do_not_change_the_scoring_rules(self):
        self.assertEqual(with_bands([band('A', {'score': 'total', 'min': 0})])['scoring'], synthetic()['scoring'])

    def test_malformed_bands_are_rejected(self):
        good = [band('A', {'score': 'total', 'min': 1})]
        bad = {
            'not an object': 'high',
            'no label': {'bands': good, 'source': 's'},
            'no source': {'label': 'L', 'bands': good},
            'no bands': {'label': 'L', 'bands': [], 'source': 's'},
        }
        for bands in (
            [{'when': [{'score': 'total', 'min': 1}]}], [{'label': 'A', 'when': []}], [band('A', 'total')],
            [band('A', {'score': 'nope', 'min': 1})], [band('A', {'score': 'total'})],
            [band('A', {'score': 'total', 'min': '1'})], [band('A', {'score': 'total', 'max': True})],
            [band('A', {'score': 'total', 'min': 1, 'maximum': 3})],
        ):
            bad[json.dumps(bands)] = {'label': 'L', 'bands': bands, 'source': 's'}
        for name, interpretation in bad.items():
            with self.subTest(name), self.assertRaises(DefinitionError):
                validate_definition(synthetic(interpretation=interpretation))

    def test_external_scoring_cannot_have_bands(self):
        data = with_bands([band('A', {'score': 'total', 'min': 1})],
                          scoring={'method': 'external', 'direction': 'higher_worse'})
        with self.assertRaises(DefinitionError):
            validate_definition(data)


def start_answers(agreed=(), bothersome='not_at_all'):
    """STarT Back answers: "Agree" on the listed question numbers (1 to 8), "Disagree" on the rest."""
    return {f'q{n:02d}': int(n in agreed) for n in range(1, 9)} | {'q09': bothersome}


class StartBackTest(TestCase):
    definition = None

    def setUp(self):
        self.definition = library_file('STARTBACK.json')

    def result(self, *agreed, bothersome='not_at_all'):
        scores = score_assessment(self.definition, validate_answers(self.definition, start_answers(agreed, bothersome)))
        return (scores['total']['score'], scores['subscales']['psychosocial']['score'], scores['interpretation']['band'])

    def test_file_is_valid_and_has_the_form_layout(self):
        validate_definition(self.definition)
        self.assertEqual([i['id'] for i in self.definition['items']], [f'q{n:02d}' for n in range(1, 10)])
        for item in self.definition['items'][:8]:
            self.assertEqual([(o['label'], o['value']) for o in item['options']], [('Disagree', 0), ('Agree', 1)])
        self.assertEqual(
            [(o['label'], o['value']) for o in self.definition['items'][8]['options']],
            [('Not at all', 0), ('Slightly', 0), ('Moderately', 0), ('Very much', 1), ('Extremely', 1)],
        )
        self.assertEqual(self.definition['scoring']['range'], [0, 9])
        self.assertEqual(self.definition['scoring']['subscales'][0]['items'], ['q05', 'q06', 'q07', 'q08', 'q09'])

    def test_lowest_and_highest(self):
        self.assertEqual(self.result(), (0, 0, 'Low risk'))
        self.assertEqual(self.result(*range(1, 9), bothersome='extremely'), (9, 5, 'High risk'))

    def test_only_very_much_and_extremely_score_on_question_9(self):
        for option, points in (('not_at_all', 0), ('slightly', 0), ('moderately', 0), ('very_much', 1), ('extremely', 1)):
            self.assertEqual(self.result(bothersome=option)[:2], (points, points), option)

    def test_total_three_is_low_and_four_is_not(self):
        self.assertEqual(self.result(5, 6, 7), (3, 3, 'Low risk'))
        self.assertEqual(self.result(1, 5, 6, 7), (4, 3, 'Medium risk'))

    def test_total_boundary_with_no_sub_score(self):
        self.assertEqual(self.result(1, 2, 3), (3, 0, 'Low risk'))
        self.assertEqual(self.result(1, 2, 3, 4), (4, 0, 'Medium risk'))

    def test_sub_score_three_is_medium_and_four_is_high(self):
        self.assertEqual(self.result(1, 2, 3, 4, 5, 6, 7), (7, 3, 'Medium risk'))
        self.assertEqual(self.result(5, 6, 7, 8), (4, 4, 'High risk'))
        self.assertEqual(self.result(5, 6, 7, bothersome='very_much'), (4, 4, 'High risk'))

    def test_every_question_is_required(self):
        for missing in (f'q{n:02d}' for n in range(1, 10)):
            answers = start_answers()
            del answers[missing]
            with self.assertRaises(DefinitionError):
                validate_answers(self.definition, answers)


class OmpsqBandTest(TestCase):
    def result(self, total):
        """Answers that add up to `total`: duration 1, nothing on the reversed items, the rest filled in order."""
        ompsq = library_file('OMPSQ_SF.json')
        answers = {i['id']: 0 for i in ompsq['items']} | {'q01': 1, 'q03': 10, 'q04': 10, 'q08': 10}
        left = total - 1
        for item_id in ('q02', 'q05', 'q06', 'q07', 'q09', 'q10'):
            answers[item_id] = min(10, left)
            left -= answers[item_id]
        scores = score_assessment(ompsq, validate_answers(ompsq, answers))
        self.assertEqual(scores['total']['score'], total)
        return scores['interpretation']

    def test_fifty_has_no_band_and_fifty_one_does(self):
        self.assertIsNone(self.result(50)['band'])
        self.assertEqual(self.result(51), {'label': 'Risk estimate', 'band': 'Higher estimated risk of future work disability'})


class StartBackApiTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_it_is_listed_under_most_used_and_spine_lumbar(self):
        self.client.force_authenticate(user=self.owner)
        row = {r['code']: r for r in self.client.get(reverse('outcome-library')).data}['STARTBACK']
        self.assertEqual((row['group'], row['subgroup_label'], row['most_used_rank']), ('spine', 'Lumbar', 4))

    def test_recording_stores_the_option_id_and_the_band(self):
        self.enable('STARTBACK')
        definition = OutcomeDefinition.objects.get(code='STARTBACK')
        answers = start_answers((5, 6, 7), bothersome='very_much')
        response = self.create(definition=definition.id, answers=answers, patient_case=self.case.id)
        self.assertEqual(response.status_code, 201, response.data)
        expected = {'label': 'Risk group', 'band': 'High risk'}
        self.assertEqual(response.data['scores']['interpretation'], expected)
        self.assertEqual(response.data['scores']['total']['score'], 4)

        detail = self.client.get(reverse('outcome-assessments-detail', args=[response.data['id']])).data
        self.assertEqual(detail['answers']['q09'], 'very_much')
        self.assertEqual(detail['scores']['interpretation'], expected)
        listed = self.client.get(reverse('outcome-assessments-list'), {'patient': self.p1.id}).data
        rows = listed['results'] if isinstance(listed, dict) else listed
        self.assertEqual(rows[0]['scores']['interpretation'], expected)

    def test_an_unknown_option_saves_nothing(self):
        self.enable('STARTBACK')
        definition = OutcomeDefinition.objects.get(code='STARTBACK')
        response = self.create(definition=definition.id, answers=start_answers() | {'q09': 1})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(OutcomeAssessment.objects.exists())

    def test_a_result_of_a_measure_without_bands_has_no_interpretation(self):
        self.enable('TESTM')
        saved = self.create(patient_case=self.case.id)
        self.assertEqual(saved.status_code, 201, saved.data)
        detail = self.client.get(reverse('outcome-assessments-detail', args=[saved.data['id']])).data
        self.assertNotIn('interpretation', detail['scores'])


# ── Stage 1 (2026-11-26): the whole approved list in the library, MSK-HQ ──
APPROVED_ORDER = [
    'PSFS', 'MSK_HQ', 'PCS', 'PSEQ', 'CSI', 'OMPSQ', 'OMPSQ_SF', 'NPRS', 'GROC', 'RMDQ', 'STARTBACK', 'BQ_BACK',
    'BQ_NECK', 'SPADI', 'PRTEE', 'PRWE', 'BCTQ', 'VISA_G', 'KUJALA', 'VISA_P', 'FAAM', 'VISA_A', 'VISA_H', 'BERG',
    'DGI', 'HIMAT',
]
NOT_INCLUDED_WORDS = ('Oswestry', 'Neck Disability Index', 'Lower Extremity Functional', 'DASH', 'Oxford', 'KOOS', 'HOOS')


class ApprovedListTest(TestCase):
    def test_the_list_is_the_clients_in_the_clients_order(self):
        from apps.outcomes.catalogue import APPROVED, MOST_USED
        self.assertEqual([row[0] for row in APPROVED], APPROVED_ORDER)
        self.assertTrue(set(MOST_USED) <= set(APPROVED_ORDER))
        names = ' | '.join(f'{name} {abbreviation}' for _, name, abbreviation, _ in APPROVED)
        for word in NOT_INCLUDED_WORDS:
            self.assertNotIn(word, names)

    def test_every_section_has_an_approved_measure(self):
        from apps.outcomes.catalogue import APPROVED, SECTIONS, classify
        self.assertEqual({classify(c)['group'] for _, _, _, c in APPROVED}, {s[0] for s in SECTIONS})

    def test_library_files_are_on_the_list_in_the_listed_section(self):
        from apps.outcomes.catalogue import APPROVED, RETIRED, classify
        listed = {code: category for code, _, _, category in APPROVED}
        for path in Path(LIBRARY_DIR).glob('*.json'):
            data = json.loads(path.read_text(encoding='utf-8'))
            if data['code'] in RETIRED:
                continue
            self.assertIn(data['code'], listed, path.name)
            self.assertEqual(classify(data['category']), classify(listed[data['code']]), path.name)

    def test_every_built_measure_has_a_sourced_purpose(self):
        from apps.outcomes.catalogue import PURPOSES, RETIRED
        built = {json.loads(path.read_text(encoding='utf-8'))['code'] for path in Path(LIBRARY_DIR).glob('*.json')}
        self.assertEqual(set(PURPOSES), built - set(RETIRED))
        for code, (text, source, url) in PURPOSES.items():
            self.assertTrue(text and source, code)
            self.assertTrue(url is None or url.startswith('https://'), code)

    def test_item_title_must_be_text(self):
        data = synthetic()
        data['items'][0]['title'] = 'Heading'
        validate_definition(data)
        data['items'][0]['title'] = 5
        with self.assertRaises(DefinitionError):
            validate_definition(data)


class WholeLibraryApiTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable

    def rows(self, user=None):
        self.client.force_authenticate(user=user or self.owner)
        return self.client.get(reverse('outcome-library')).data

    def test_every_approved_measure_is_listed_once_in_order(self):
        codes = [r['code'] for r in self.rows() if r['code'] != 'TESTM']
        self.assertEqual(codes, APPROVED_ORDER)

    def test_built_and_unbuilt_rows(self):
        by_code = {r['code']: r for r in self.rows()}
        nprs = by_code['NPRS']
        self.assertEqual((nprs['availability'], nprs['question_count'], nprs['score_range']), ('available', 1, [0, 10]))
        self.assertIsNotNone(nprs['id'])
        berg = by_code['BERG']
        self.assertEqual((berg['group'], berg['group_label']), ('neuro_balance', 'Neurological & Balance'))
        self.assertEqual(by_code['BQ_NECK']['subgroup_label'], 'Cervical')
        self.assertEqual(by_code['RMDQ']['also_known_as'], 'RMQ')

    def test_an_unbuilt_measure_with_no_permission_finding_is_not_yet_available(self):
        OutcomeDefinition.objects.filter(code='VISA_A').delete()  # every approved measure is built; pretend one is not
        from unittest.mock import patch
        with patch.dict('apps.outcomes.services.NEEDS_PERMISSION', clear=True):
            row = {r['code']: r for r in self.rows()}['VISA_A']
        self.assertEqual((row['availability'], row['availability_note']), ('not_available', ''))

    def test_a_measure_needing_permission_says_so_and_stays_off(self):
        OutcomeDefinition.objects.filter(code='VISA_A').delete()  # every approved measure is built; pretend one is not
        from unittest.mock import patch
        with patch.dict('apps.outcomes.services.NEEDS_PERMISSION', {'VISA_A': 'The owner requires a licence.'}):
            row = {r['code']: r for r in self.rows()}['VISA_A']
        self.assertEqual((row['availability'], row['availability_note']),
                         ('awaiting_permission', 'The owner requires a licence.'))
        self.assertEqual(self.enable('VISA_A').status_code, 400)

    def test_an_unbuilt_measure_cannot_be_switched_on_or_previewed(self):
        OutcomeDefinition.objects.filter(code='VISA_A').delete()  # every approved measure is built; pretend one is not
        self.assertEqual(self.enable('VISA_A').status_code, 400)
        self.assertFalse(ClinicOutcomeMeasure.objects.filter(code='VISA_A').exists())
        self.assertEqual(self.client.get(reverse('outcome-library-toggle', args=['VISA_A'])).status_code, 404)

    def test_preview_returns_the_questions_and_is_manager_only(self):
        url = reverse('outcome-library-toggle', args=['MSK_HQ'])
        self.client.force_authenticate(user=self.manager)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['definition']['items']), 15)
        self.assertIn('musculoskeletal', response.data['purpose']['text'])
        self.assertTrue(response.data['purpose']['source'])
        self.client.force_authenticate(user=self.prac)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_toggle_returns_the_whole_library(self):
        response = self.enable('MSK_HQ')
        self.assertEqual(response.status_code, 200)
        by_code = {r['code']: r for r in response.data}
        self.assertTrue(by_code['MSK_HQ']['enabled'])
        self.assertIn('BERG', by_code)


class MskHqTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def msk(self, value, **extra):
        return {f'q{n:02d}': value for n in range(1, 15)} | extra

    def test_scores_zero_to_fifty_six_higher_better(self):
        msk = library_file('MSK_HQ.json')
        self.assertEqual(total_of(msk, self.msk(0))['score'], 0)
        self.assertEqual(total_of(msk, self.msk(4))['score'], 56)
        self.assertEqual(total_of(msk, self.msk(2, q01=4, q14=0))['score'], 28)
        self.assertEqual(msk['scoring']['direction'], 'higher_better')

    def test_each_scored_question_offers_four_down_to_zero(self):
        msk = library_file('MSK_HQ.json')
        for item in msk['items'][:14]:
            self.assertEqual([o['value'] for o in item['options']], [4, 3, 2, 1, 0], item['id'])
        self.assertEqual([o['value'] for o in msk['items'][14]['options']], list(range(8)))

    def test_activity_question_is_optional_and_never_scored(self):
        msk = library_file('MSK_HQ.json')
        self.assertEqual(total_of(msk, self.msk(1))['score'], 14)
        self.assertEqual(total_of(msk, self.msk(1, activity_days=7))['score'], 14)

    def test_all_fourteen_are_required(self):
        msk = library_file('MSK_HQ.json')
        answers = self.msk(1)
        del answers['q07']
        with self.assertRaises(DefinitionError):
            validate_answers(msk, answers)

    def test_it_can_be_recorded_through_the_api(self):
        self.enable('MSK_HQ')
        definition = OutcomeDefinition.objects.get(code='MSK_HQ')
        response = self.create(definition=definition.id, answers=self.msk(3, activity_days=2))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['scores']['total']['score'], 42)
        self.assertEqual(response.data['scores']['total']['range'], [0, 56])


# ── Stage 2 (2026-11-26): GROC (a scale below zero); PSFS held for permission ──
class GrocTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_scale_runs_from_minus_five_to_plus_five(self):
        groc = library_file('GROC.json')
        item = groc['items'][0]
        self.assertEqual((item['min'], item['max'], item['step']), (-5, 5, 1))
        self.assertEqual(item['anchors'], {'min': 'Very much worse', 'mid': 'Unchanged', 'max': 'Completely recovered'})
        for value in range(-5, 6):
            self.assertEqual(total_of(groc, {'change': value})['score'], value)
        self.assertEqual(groc['scoring']['direction'], 'higher_better')

    def test_values_off_the_scale_are_rejected(self):
        groc = library_file('GROC.json')
        for bad in (-6, 6, 0.5, 'worse', None):
            with self.assertRaises(DefinitionError):
                validate_answers(groc, {'change': bad})

    def test_zero_and_negative_results_are_saved_and_graphed(self):
        self.enable('GROC')
        definition = OutcomeDefinition.objects.get(code='GROC')
        for value in (-3, 0):
            response = self.create(definition=definition.id, answers={'change': value}, patient_case=self.case.id)
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data['scores']['total'], {
                'answered': 1, 'missing': 0, 'valid': True, 'score': value, 'range': [-5, 5],
            })
        trend = self.client.get(reverse('outcome-assessments-trend'), {'patient': self.p1.id, 'code': 'GROC'}).data
        self.assertEqual([p['score'] for p in trend['points']], [-3, 0])

    def test_most_used_is_complete(self):
        self.client.force_authenticate(user=self.owner)
        rows = self.client.get(reverse('outcome-library')).data
        most_used = sorted((r for r in rows if r['most_used_rank'] is not None), key=lambda r: r['most_used_rank'])
        self.assertEqual(
            [(r['code'], r['availability']) for r in most_used],
            [('NPRS', 'available'), ('PSFS', 'available'), ('GROC', 'available'), ('RMDQ', 'available'),
             ('STARTBACK', 'available')],
        )
        self.assertEqual(self.enable('PSFS').status_code, 200)


# ── 2026-11-29: on the client's direction, every approved measure is released once built; none is held ──
class HeldMeasuresTest(TestCase):
    def test_every_built_measure_is_released_and_nothing_is_held(self):
        from apps.outcomes.catalogue import APPROVED, NEEDS_PERMISSION, RETIRED
        files = [json.loads(p.read_text(encoding='utf-8')) for p in Path(LIBRARY_DIR).glob('*.json')]
        released = {d['code'] for d in files if d['licence']['approved_for_production']} - set(RETIRED)
        hidden = {d['code'] for d in files if not d['licence']['approved_for_production']} - set(RETIRED)
        self.assertEqual(NEEDS_PERMISSION, {})
        self.assertEqual(hidden, set())
        self.assertTrue(released <= {row[0] for row in APPROVED})
        self.assertEqual(released, {row[0] for row in APPROVED})  # all 26 approved measures are built

    def test_a_release_without_permission_records_the_clients_decision(self):
        for path in Path(LIBRARY_DIR).glob('*.json'):
            licence = json.loads(path.read_text(encoding='utf-8'))['licence']
            if licence['category'] == 'B' and not licence.get('permission_confirmed'):
                self.assertIn("client's direction", licence['client_decision'], path.name)


def himat_answers(walk, back, toes, obstacle, run, skip, hop, bound, bound_less, up, up_ind, down, down_ind):
    values = (walk, back, toes, obstacle, run, skip, hop, bound, bound_less, up, up_ind, down, down_ind)
    ids = [i['id'] for i in library_file('HIMAT.json')['items'][1:]]
    return dict(zip(ids, values))


class HimatTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def score(self, answers):
        return total_of(library_file('HIMAT.json'), answers)['score']

    def test_the_forms_columns_and_maximum(self):
        himat = library_file('HIMAT.json')
        values = {i['id']: [o['value'] for o in i['options']] for i in himat['items'][1:]}
        self.assertEqual(values.pop('walk'), [1, 2, 3, 4])  # the form crosses out 0 and 5 for walking
        for item_id, listed in values.items():
            self.assertEqual(listed, list(range(6 if item_id.endswith('_dependent') and 'independent' not in item_id else 5)), item_id)
        self.assertEqual(self.score(himat_answers(4, 4, 4, 4, 4, 4, 4, 4, 4, 5, 4, 5, 4)), 54)
        self.assertEqual(self.score(himat_answers(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)), 1)

    def test_the_developers_worked_cases(self):
        # Training and testing page, cases 1 and 2.
        self.assertEqual(self.score(himat_answers(2, 1, 0, 2, 0, 0, 0, 1, 0, 3, 0, 2, 0)), 11)
        self.assertEqual(self.score(himat_answers(3, 4, 3, 3, 2, 3, 2, 3, 2, 5, 3, 5, 2)), 40)

    def test_affected_side_is_optional_and_never_scored(self):
        answers = himat_answers(2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2)
        self.assertEqual(self.score(answers), 26)
        self.assertEqual(self.score(answers | {'affected_side': 1}), 26)

    def test_every_task_is_required_and_walking_cannot_score_zero(self):
        himat = library_file('HIMAT.json')
        answers = himat_answers(2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2)
        for bad in ({k: v for k, v in answers.items() if k != 'skip'}, answers | {'walk': 0}, answers | {'skip': 5}):
            with self.assertRaises(DefinitionError):
                validate_answers(himat, bad)

    def test_it_can_be_recorded_through_the_api(self):
        self.enable('HIMAT')
        definition = OutcomeDefinition.objects.get(code='HIMAT')
        response = self.create(definition=definition.id, answers=himat_answers(3, 4, 3, 3, 2, 3, 2, 3, 2, 5, 3, 5, 2))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['scores']['total']['score'], 40)


# ── Stage 4 (2026-11-26): the custom outcome measure builder ──
def builder_payload(**overrides):
    """What the builder sends: two scored questions, a free-text one, a sub-score and two result bands."""
    payload = {
        'confirm_rights': True,
        'name': 'Clinic Stiffness Check', 'abbreviation': 'CSC', 'description': 'Our own check.',
        'instructions': 'Answer for today.',
        'items': [
            {'id': 'q1', 'type': 'single_choice', 'prompt': 'How stiff are you?', 'options': [
                {'label': 'Not at all', 'value': 0}, {'label': 'A little', 'value': 0}, {'label': 'Very', 'value': 4},
            ]},
            {'id': 'q2', 'type': 'nrs', 'prompt': 'Rate your ease of movement.', 'min': 0, 'max': 10,
             'anchors': {'min': 'None', 'max': 'Full'}},
            {'id': 'q3', 'type': 'text', 'prompt': 'Anything else?', 'required': False},
        ],
        'scoring': {'method': 'sum', 'direction': 'higher_worse', 'subscales': [
            {'name': 'Movement', 'items': ['q2'], 'method': 'sum'},
        ]},
        'interpretation': {'label': 'Level', 'bands': [
            {'label': 'Low', 'score': 'total', 'max': 6}, {'label': 'High', 'score': 'total', 'min': 7},
        ]},
    }
    payload.update(overrides)
    return payload


class CustomMeasureApiTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def build(self, user=None, **overrides):
        self.client.force_authenticate(user=user or self.prac)
        return self.client.post(reverse('outcome-custom'), builder_payload(**overrides), format='json')

    def change(self, code, user=None, **overrides):
        self.client.force_authenticate(user=user or self.prac)
        return self.client.put(reverse('outcome-custom-detail', args=[code]), builder_payload(**overrides), format='json')

    def errors_of(self, response):
        self.assertEqual(response.status_code, 400, response.data)
        return ' '.join(str(e) for e in response.data['errors'])

    # ── creating ──
    def test_the_read_me_of_a_custom_measure_has_no_library_purpose(self):
        code = self.build().data['code']
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(reverse('outcome-library-toggle', args=[code]))
        self.assertEqual((response.status_code, response.data['purpose']), (200, None))

    def test_a_practitioner_creates_a_measure_that_is_switched_on(self):
        response = self.build()
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertTrue(data['code'].startswith(f'CUSTOM-{self.clinic.id}-'))
        self.assertEqual((data['version'], data['is_custom'], data['can_manage'], data['group'], data['group_label']),
                         ('1.0.0', True, True, 'custom', 'Custom'))
        row = OutcomeDefinition.objects.get(pk=data['id'])
        self.assertEqual((row.clinic, row.created_by), (self.clinic, self.prac))
        definition = row.definition
        self.assertEqual(definition['scoring']['items'], ['q1', 'q2'])  # text is never scored
        self.assertEqual(definition['scoring']['range'], [0, 14])
        self.assertEqual([o['id'] for o in definition['items'][0]['options']], ['o1', 'o2', 'o3'])
        listed = self.client.get(reverse('outcome-definitions')).data
        self.assertIn(data['code'], [d['code'] for d in listed])
        self.assertEqual(listed[-1]['code'], data['code'])  # custom measures come after the approved sections

    def test_scoring_bands_text_trend_and_history(self):
        measure = self.build().data
        for choice_id, rating, expected_total, level in (('o2', 3, 3, 'Low'), ('o3', 9, 13, 'High')):
            response = self.create(user=self.prac, definition=measure['id'], patient_case=self.case.id,
                                   answers={'q1': choice_id, 'q2': rating, 'q3': '  Worse in the morning  '})
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data['scores']['total']['score'], expected_total)
            self.assertEqual(response.data['scores']['subscales']['s1']['score'], rating)
            self.assertEqual(response.data['scores']['interpretation'], {'label': 'Level', 'band': level})
        detail = self.client.get(reverse('outcome-assessments-detail', args=[response.data['id']])).data
        self.assertEqual(detail['answers']['q3'], 'Worse in the morning')
        stored = OutcomeAssessment.objects.get(pk=response.data['id'])
        self.assertNotIn('Worse', stored.encrypted_answers)
        trend = self.client.get(reverse('outcome-assessments-trend'),
                                {'patient': self.p1.id, 'code': measure['code']}).data
        self.assertEqual([p['score'] for p in trend['points']], [3, 13])

    def test_text_answers_are_limited_and_blank_means_unanswered(self):
        measure = self.build().data
        base = {'q1': 'o1', 'q2': 1}
        ok = self.create(user=self.prac, definition=measure['id'], answers=base | {'q3': '   '})
        self.assertEqual(ok.status_code, 201, ok.data)
        for bad in ('x' * 2001, 5, ['a']):
            refused = self.create(user=self.prac, definition=measure['id'], answers=base | {'q3': bad})
            self.assertEqual(refused.status_code, 400)

    def test_average_percentage_reverse_and_missing_rules(self):
        items = [
            {'id': 'a', 'type': 'nrs', 'prompt': 'A', 'min': 0, 'max': 10},
            {'id': 'b', 'type': 'nrs', 'prompt': 'B', 'min': 0, 'max': 10, 'reverse': True, 'required': False},
            {'id': 'c', 'type': 'yes_no', 'prompt': 'C', 'scored': False},
        ]
        average = self.build(items=items, interpretation=None, scoring={
            'method': 'mean', 'direction': 'higher_better', 'max_missing': 1}).data['definition']
        self.assertEqual(average['scoring']['range'], [0, 10])
        self.assertEqual(average['scoring']['items'], ['a', 'b'])
        self.assertEqual(average['scoring']['missing'], {'max_missing': 1, 'rule': 'prorate_mean'})
        self.assertEqual(total_of(average, {'a': 8, 'b': 2, 'c': True})['score'], 8)  # b reversed: 10 - 2
        self.assertEqual(total_of(average, {'a': 6, 'c': False})['score'], 6)  # b filled with the average
        percent = self.build(items=items, interpretation=None, scoring={
            'method': 'percent_of_max', 'direction': 'higher_better'}).data['definition']
        self.assertEqual(percent['scoring']['range'], [0, 100])
        self.assertEqual(total_of(percent, {'a': 5, 'b': 5, 'c': True})['score'], 50)

    def test_what_is_refused(self):
        item = builder_payload()['items']
        cases = {
            'Confirm that': {'confirm_rights': False},
            'The name is required': {'name': '  '},
            'between 1 and': {'items': []},
            'choose a question type': {'items': [{'type': 'file', 'prompt': 'x'}]},
            'the question is required': {'items': [dict(item[1], prompt='')]},
            'between 2 and': {'items': [dict(item[0], options=[{'label': 'Only', 'value': 1}])]},
            'points must be a number': {'items': [dict(item[0], options=[{'label': 'A', 'value': 'x'}, {'label': 'B', 'value': 1}])]},
            'at most 21 numbers': {'items': [dict(item[1], max=100)]},
            'lowest value must be below': {'items': [dict(item[1], min=5, max=5)]},
            'used twice': {'items': [item[1], item[1]]},
            'at least one question in the score': {'items': [item[2]]},
            'higher score is better or worse': {'scoring': {'method': 'sum'}},
            'how the score is calculated': {'scoring': {'method': 'formula', 'direction': 'higher_worse'}},
            'fewer than the scored': {'scoring': {'method': 'sum', 'direction': 'higher_worse', 'max_missing': 2}},
            'choose its questions': {'scoring': {'method': 'sum', 'direction': 'higher_worse', 'subscales': [{'name': 'S', 'items': ['q3']}]}},
            'give a "from" or a "to"': {'interpretation': {'bands': [{'label': 'A'}]}},
            'must not be above': {'interpretation': {'bands': [{'label': 'A', 'min': 5, 'max': 1}]}},
            'the score it applies to': {'interpretation': {'bands': [{'label': 'A', 'score': 's9', 'min': 1}]}},
        }
        before = OutcomeDefinition.objects.count()
        for expected, change in cases.items():
            with self.subTest(expected):
                self.assertIn(expected, self.errors_of(self.build(**change)))
        self.assertEqual(OutcomeDefinition.objects.count(), before)

    def test_junk_payloads_are_errors_not_crashes(self):
        self.client.force_authenticate(user=self.prac)
        for junk in ({}, {'confirm_rights': True, 'name': 5, 'items': 'x'}, builder_payload(items=[None, 3]),
                     builder_payload(scoring='sum'), builder_payload(interpretation={'bands': 'all'}),
                     builder_payload(items=[dict(builder_payload()['items'][1], min=True, max='1e999')])):
            response = self.client.post(reverse('outcome-custom'), junk, format='json')
            self.assertIn(response.status_code, (201, 400), response.data)
        self.assertEqual(self.client.post(reverse('outcome-custom'), [1, 2], format='json').status_code, 400)

    def test_excluded_instruments_cannot_be_recreated_by_name(self):
        for name in ('Oswestry Disability Index', 'My ODI', 'Neck Disability Index', 'QuickDASH', 'DASH outcome',
                     'Oxford Knee Score', 'KOOS short', 'HOOS', 'Lower Extremity Functional Scale'):
            self.assertIn('permission', self.errors_of(self.build(name=name)), name)
        for name in ('Sprint and dash drill check', 'Odin balance check', 'Hooster screen'):
            self.assertEqual(self.build(name=name).status_code, 201, name)

    # ── who and whose ──
    def test_roles_need_edit_access(self):
        self.assertEqual(self.build(user=self.finance).status_code, 403)
        frontdesk = make_user('fd@example.com', self.clinic, 'FRONTDESK', clinic_branch=self.branch1)
        self.assertEqual(self.build(user=frontdesk).status_code, 403)  # view only by default
        self.assertEqual(self.client.get(reverse('outcome-custom')).status_code, 403)
        for user in (self.prac, self.manager, self.owner):
            self.assertEqual(self.build(user=user).status_code, 201, user.role)

    def test_another_clinic_never_sees_or_uses_it(self):
        measure = self.build().data
        self.client.force_authenticate(user=self.other_owner)
        self.assertEqual(self.client.get(reverse('outcome-custom')).data, [])
        self.assertNotIn(measure['code'], [r['code'] for r in self.client.get(reverse('outcome-library')).data])
        detail = reverse('outcome-custom-detail', args=[measure['code']])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.put(detail, builder_payload(), format='json').status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(self.enable(measure['code'], user=self.other_owner).status_code, 400)
        self.client.force_authenticate(user=self.other_owner)
        self.assertEqual(self.client.get(reverse('outcome-library-toggle', args=[measure['code']])).status_code, 404)
        # Even with a switch row forced in, the other clinic cannot record it.
        ClinicOutcomeMeasure.objects.create(clinic=self.other_clinic, code=measure['code'], enabled=True,
                                            pinned_version='1.0.0')
        self.assertNotIn(measure['code'], [d['code'] for d in self.client.get(reverse('outcome-definitions')).data])
        refused = self.create(user=self.other_owner, patient=self.p_other.id, definition=measure['id'],
                              answers={'q1': 'o1', 'q2': 1})
        self.assertEqual(refused.status_code, 400)

    def test_only_the_creator_owner_or_branch_manager_changes_it(self):
        measure = self.build().data
        colleague = make_user('p2@example.com', self.clinic, 'PRACTITIONER', clinic_branch=self.branch1)
        self.assertEqual(self.change(measure['code'], user=colleague, name='Renamed').status_code, 403)
        self.client.force_authenticate(user=colleague)
        row = next(d for d in self.client.get(reverse('outcome-custom')).data if d['code'] == measure['code'])
        self.assertFalse(row['can_manage'])
        self.assertEqual(self.client.delete(reverse('outcome-custom-detail', args=[measure['code']])).status_code, 403)
        for number, user in enumerate((self.prac, self.manager, self.owner), 2):
            response = self.change(measure['code'], user=user, name=f'Renamed {number}')
            self.assertEqual((response.status_code, response.data['version']), (200, f'{number}.0.0'), response.data)
        self.assertEqual(OutcomeDefinition.objects.filter(code=measure['code']).count(), 4)
        self.assertEqual(
            set(OutcomeDefinition.objects.filter(code=measure['code']).values_list('created_by', flat=True)),
            {self.prac.id},
        )

    # ── versions and removal ──
    def test_editing_publishes_a_new_version_and_old_results_keep_theirs(self):
        measure = self.build().data
        saved = self.create(user=self.prac, definition=measure['id'], answers={'q1': 'o3', 'q2': 2},
                            patient_case=self.case.id).data
        same = self.change(measure['code'])
        self.assertEqual((same.status_code, same.data['id'], same.data['version']), (200, measure['id'], '1.0.0'))
        items = builder_payload()['items']
        items[0]['prompt'] = 'How stiff were you today?'
        newer = self.change(measure['code'], items=items).data
        self.assertEqual(newer['version'], '2.0.0')
        offered = [d for d in self.client.get(reverse('outcome-definitions')).data if d['code'] == measure['code']]
        self.assertEqual([d['version'] for d in offered], ['2.0.0'])
        detail = self.client.get(reverse('outcome-assessments-detail', args=[saved['id']])).data
        self.assertEqual((detail['version'], detail['items'][0]['prompt']), ('1.0.0', 'How stiff are you?'))

    def test_deleting_hides_it_and_keeps_history(self):
        measure = self.build().data
        saved = self.create(user=self.prac, definition=measure['id'], answers={'q1': 'o1', 'q2': 2}).data
        detail_url = reverse('outcome-custom-detail', args=[measure['code']])
        self.assertEqual(self.client.delete(detail_url).status_code, 204)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertNotIn(measure['code'], [d['code'] for d in self.client.get(reverse('outcome-definitions')).data])
        self.assertEqual(self.create(user=self.prac, definition=measure['id'], answers={'q1': 'o1', 'q2': 2}).status_code, 400)
        kept = self.client.get(reverse('outcome-assessments-detail', args=[saved['id']])).data
        self.assertEqual(kept['measure_name'], 'Clinic Stiffness Check')

    def test_a_manager_can_switch_it_off_and_sees_it_in_the_library(self):
        measure = self.build().data
        self.client.force_authenticate(user=self.owner)
        row = next(r for r in self.client.get(reverse('outcome-library')).data if r['code'] == measure['code'])
        self.assertEqual((row['is_custom'], row['enabled'], row['availability'], row['group']),
                         (True, True, 'available', 'custom'))
        self.assertEqual(self.enable(measure['code']).status_code, 200)

    def test_the_library_loader_leaves_custom_measures_alone(self):
        measure = self.build().data
        from apps.outcomes.services import retire_measures
        self.assertEqual(retire_measures(codes=(measure['code'],)), [])
        load_library()
        self.assertIsNone(OutcomeDefinition.objects.get(pk=measure['id']).retired_at)
        for change in ({'category': 'custom'}, {'code': 'CUSTOM-1-ABC'}):
            with self.assertRaises(DefinitionError):
                publish_definition(synthetic(**change))


class TextItemTest(TestCase):
    def test_text_items_cannot_be_scored(self):
        data = synthetic()
        data['items'].append({'id': 'note', 'type': 'text', 'prompt': 'Note'})
        validate_definition(data)
        data['scoring']['items'].append('note')
        with self.assertRaises(DefinitionError):
            validate_definition(data)


# ── Full Örebro (2026-11-27): built, hidden until the developer agrees; tick-box and "not working" answers ──
def ompsq_full_answers(low=True, **changes):
    """Every scored question at its lowest (or highest) score; items 1 to 4 left out."""
    reverse = set(library_file('OMPSQ.json')['scoring']['reverse_items'])
    answers = {'q05': ['neck'] if low else ['neck', 'shoulder', 'upper_back', 'lower_back', 'leg'],
               'q06': 1 if low else 10, 'q07': 1 if low else 10}
    for number in range(8, 26):
        item_id = f'q{number:02d}'
        answers[item_id] = (10 if item_id in reverse else 0) if low else (0 if item_id in reverse else 10)
    return answers | changes


class OmpsqFullTest(TestCase):
    def scores(self, answers):
        definition = library_file('OMPSQ.json')
        return score_assessment(definition, validate_answers(definition, answers))

    def test_the_developers_range(self):
        self.assertEqual(self.scores(ompsq_full_answers())['total']['score'], 4)
        self.assertEqual(self.scores(ompsq_full_answers(low=False))['total']['score'], 210)

    def test_two_points_for_each_pain_site(self):
        self.assertEqual(self.scores(ompsq_full_answers(q05=['leg', 'neck', 'neck']))['total']['score'], 6)

    def test_the_developers_reversed_items(self):
        self.assertEqual(library_file('OMPSQ.json')['scoring']['reverse_items'],
                         ['q12', 'q16', 'q17', 'q21', 'q22', 'q23', 'q24', 'q25'])
        self.assertEqual(self.scores(ompsq_full_answers(q12=7))['total']['score'], 4 + 3)

    def test_pain_sites_must_be_listed_ones_and_at_least_one(self):
        definition = library_file('OMPSQ.json')
        for bad in ([], ['knee'], 'neck', [1]):
            with self.assertRaises(DefinitionError, msg=bad):
                validate_answers(definition, ompsq_full_answers(q05=bad))

    def test_background_questions_are_optional_and_never_scored(self):
        answers = ompsq_full_answers(q01=1980, q02='female', q03=False, q04='retired')
        self.assertEqual(self.scores(answers)['total']['score'], 4)

    def test_not_working_takes_the_average_of_the_other_scored_answers(self):
        # Highest answers: the other 19 (or 20) scored items average 210 minus the skipped ones.
        one = self.scores(ompsq_full_answers(low=False, q08='not_applicable'))['total']
        self.assertEqual((one['valid'], one['missing'], one['score']), (True, 1, 210))
        answers = ompsq_full_answers(q05=['neck'], q08='not_applicable', q17='not_applicable', q09=10, q10=9)
        # Scored answers left: 2 + 1 + 1 + 10 + 9 = 23 over 19 items, scaled to 21.
        self.assertEqual(self.scores(answers)['total']['score'], 25.42)

    def test_only_the_two_work_questions_can_be_skipped(self):
        definition = library_file('OMPSQ.json')
        self.assertEqual([i['id'] for i in definition['items'] if 'not_applicable' in i], ['q08', 'q17'])
        with self.assertRaises(DefinitionError):
            validate_answers(definition, ompsq_full_answers(q09='not_applicable'))
        missing = ompsq_full_answers()
        del missing['q08']  # unanswered is not the same as "not working"
        with self.assertRaises(DefinitionError):
            validate_answers(definition, missing)

    def test_the_developers_bands(self):
        def band(total):
            answers = ompsq_full_answers()
            left = total - 4
            for number in (9, 10, 11, 13, 14, 15, 18, 19, 20):
                step = min(left, 10)
                answers[f'q{number:02d}'] = step
                left -= step
            if left:
                answers['q06'] += min(left, 9)
                left -= min(left, 9)
            if left:
                answers['q07'] += min(left, 9)
                left -= min(left, 9)
            for number in (12, 16, 21):
                step = min(left, 10)
                answers[f'q{number:02d}'] -= step
                left -= step
            result = self.scores(answers)
            self.assertEqual((result['total']['score'], left), (total, 0))
            return result['interpretation']['band']

        self.assertIsNone(band(90))
        self.assertEqual(band(91), 'May indicate medium risk')
        self.assertEqual(band(105), 'May indicate medium risk')
        self.assertTrue(band(106).startswith('Possibly high risk'))
        self.assertTrue(band(112).startswith('Possibly high risk'))
        self.assertTrue(band(113).startswith('Relatively high risk'))

    def test_a_box_cannot_be_added_to_other_kinds_of_question(self):
        data = library_file('RMDQ.json')  # yes / no questions
        data['items'][0]['not_applicable'] = 'not working'
        with self.assertRaises(DefinitionError):
            validate_definition(data)
        data = synthetic()  # single choice: allowed since 2026-11-29 (FAAM's N/A)
        data['items'][0]['not_applicable'] = 'N/A'
        validate_definition(data)

    def test_a_tick_box_question_needs_option_ids_and_cannot_be_reversed(self):
        data = library_file('OMPSQ.json')
        data['scoring']['reverse_items'] = ['q05']
        with self.assertRaises(DefinitionError):
            validate_definition(data)
        data = library_file('OMPSQ.json')
        del data['items'][4]['options'][0]['id']
        with self.assertRaises(DefinitionError):
            validate_definition(data)


class OmpsqReleasedApiTest(APITestCase):
    """Released on the client's direction as 1.0.1 (2026-11-29); 1.0.0 was hidden until the developer replied."""
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_it_is_released_and_saves_the_new_kinds_of_answer(self):
        definition = OutcomeDefinition.objects.get(code='OMPSQ')
        self.assertEqual((definition.version, definition.platform_approved), ('1.0.1', True))
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.enable('OMPSQ').status_code, 200)
        answers = ompsq_full_answers(q05=['leg', 'neck'], q17='not_applicable')
        saved = self.create(definition=definition.id, answers=answers, patient_case=self.case.id)
        self.assertEqual(saved.status_code, 201, saved.data)
        detail = self.client.get(reverse('outcome-assessments-detail', args=[saved.data['id']])).data
        self.assertEqual((detail['answers']['q05'], detail['answers']['q17']), (['neck', 'leg'], 'not_applicable'))
        self.assertEqual(detail['scores']['total']['missing'], 1)


# ── 2026-11-29: batch 1 of the held measures, built and released on the client's direction ──
def scores_of(name, answers):
    definition = library_file(name)
    return score_assessment(definition, validate_answers(definition, answers))


def each(name, value):
    """Every scored item of a library file answered with the same value."""
    return {i: value for i in library_file(name)['scoring']['items']}


class MissingRuleAndLicenceTest(TestCase):
    def test_answered_only_scores_the_answered_items_alone(self):
        spadi = library_file('SPADI.json')
        answers = {**{f'pain_{n}': 10 for n in range(1, 5)}, **{f'disability_{n}': 0 for n in range(1, 9)}}
        out = score_assessment(spadi, validate_answers(spadi, answers))
        self.assertEqual(out['subscales']['pain']['score'], 100)  # 40 of the 40 possible for the 4 answered
        self.assertEqual(out['total']['score'], 33.33)  # 40 / 120 x 100
        self.assertEqual((out['total']['missing'], out['total'].get('prorated'), out['total']['answered_only']), (1, None, True))

    def test_a_subscale_rule_overrides_and_the_total_needs_its_subscales(self):
        spadi = library_file('SPADI.json')
        answers = {**{f'pain_{n}': 5 for n in range(1, 4)}, **{f'disability_{n}': 5 for n in range(1, 9)}}
        out = score_assessment(spadi, validate_answers(spadi, answers))
        self.assertFalse(out['subscales']['pain']['valid'])  # 2 of 5 missing: more than a third
        self.assertTrue(out['subscales']['disability']['valid'])
        self.assertEqual((out['total']['valid'], out['total']['score']), (False, None))

    def test_answered_only_is_refused_for_a_sum(self):
        data = synthetic()
        data['scoring']['missing'] = {'max_missing': 1, 'rule': 'answered_only'}
        with self.assertRaises(DefinitionError):
            validate_definition(data)
        data['scoring']['method'] = 'mean'
        validate_definition(data)

    def test_a_subscale_missing_rule_is_validated(self):
        data = synthetic()
        data['scoring']['subscales'][0]['missing'] = {'max_missing': 1, 'rule': 'invalid'}
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_prorated_results_say_so(self):
        out = scores_of('OMPSQ.json', ompsq_full_answers(q08='not_applicable'))
        self.assertTrue(out['total']['prorated'])

    def test_category_b_may_be_released_on_a_recorded_client_decision(self):
        data = synthetic()
        data['licence'] = {'category': 'B', 'approved_for_production': True, 'client_decision': '2026-11-29: the client directed it.'}
        validate_definition(data)
        data['licence']['client_decision'] = '  '
        with self.assertRaises(DefinitionError):
            validate_definition(data)

    def test_every_library_file_is_valid(self):
        for path in Path(LIBRARY_DIR).glob('*.json'):
            validate_definition(json.loads(path.read_text(encoding='utf-8')))


class BatchOneMeasuresTest(TestCase):
    def test_psfs_averages_the_activities_rated(self):
        out = scores_of('PSFS.json', {'activity_1': 'Climbing stairs', 'rating_1': 4, 'activity_2': 'Lifting a child', 'rating_2': 7})
        self.assertEqual((out['total']['score'], out['total']['missing']), (5.5, 3))
        self.assertIsNone(out['total'].get('prorated'))
        with self.assertRaises(DefinitionError):
            validate_answers(library_file('PSFS.json'), {'rating_1': 4})  # the first activity must be named

    def test_pcs_total_subscales_and_cut_off(self):
        out = scores_of('PCS.json', each('PCS.json', 4))
        self.assertEqual(out['total']['score'], 52)
        self.assertEqual({k: v['score'] for k, v in out['subscales'].items()},
                         {'rumination': 16, 'magnification': 12, 'helplessness': 24})
        self.assertEqual(out['interpretation']['band'], 'Clinically relevant level of catastrophizing')
        thirty = {**each('PCS.json', 2), 'q01': 4, 'q02': 4}  # 26 + 4
        self.assertEqual(scores_of('PCS.json', thirty)['total']['score'], 30)
        self.assertEqual(scores_of('PCS.json', thirty)['interpretation']['band'], 'Clinically relevant level of catastrophizing')
        self.assertIsNone(scores_of('PCS.json', {**thirty, 'q02': 3})['interpretation']['band'])

    def test_csi_scores_part_a_only_with_five_severity_levels(self):
        part_b = {'b03': True, 'b03_year': 2019, 'b10': False}
        for answers, total, band in (
            (each('CSI.json', 0), 0, 'Subclinical'), ({**each('CSI.json', 1), 'a01': 5 - 1}, 28, 'Subclinical'),
            ({**each('CSI.json', 1), 'a01': 4, 'a02': 3}, 30, 'Mild'), ({**each('CSI.json', 2), 'a01': 1}, 49, 'Moderate'),
            (each('CSI.json', 2), 50, 'Severe'), (each('CSI.json', 4), 100, 'Extreme'),
        ):
            out = scores_of('CSI.json', {**answers, **part_b})
            self.assertEqual((out['total']['score'], out['interpretation']['band']), (total, band))

    def test_bournemouth_neck_sums_seven_scales(self):
        self.assertEqual(scores_of('BQ_NECK.json', each('BQ_NECK.json', 10))['total']['score'], 70)
        self.assertEqual(scores_of('BQ_NECK.json', each('BQ_NECK.json', 0))['total']['score'], 0)

    def test_spadi_all_answered(self):
        out = scores_of('SPADI.json', {**each('SPADI.json', 0), 'pain_1': 10, 'disability_1': 8})
        self.assertEqual((out['subscales']['pain']['score'], out['subscales']['disability']['score'], out['total']['score']),
                         (20, 10, 13.85))

    def test_kujala_runs_from_0_to_100(self):
        kujala = library_file('KUJALA.json')
        best = {i['id']: max(o['value'] for o in i['options']) for i in kujala['items'] if i['id'] != 'knee'}
        worst = {i['id']: 0 for i in kujala['items'] if i['id'] != 'knee'}
        self.assertEqual(scores_of('KUJALA.json', {**best, 'knee': 1})['total']['score'], 100)
        self.assertEqual(scores_of('KUJALA.json', worst)['total']['score'], 0)

    def test_berg_ranges(self):
        self.assertEqual(scores_of('BERG.json', each('BERG.json', 4))['interpretation']['band'], 'Independent')
        twenty = {**each('BERG.json', 1), 'sit_to_stand': 4, 'stand_unsupported': 4}  # 12 + 6 + ... = 20
        out = scores_of('BERG.json', twenty)
        self.assertEqual((out['total']['score'], out['interpretation']['band']), (20, 'Wheelchair bound'))
        out = scores_of('BERG.json', {**twenty, 'transfers': 2})
        self.assertEqual((out['total']['score'], out['interpretation']['band']), (21, 'Walking with assistance'))

    def test_dgi_bands_leave_19_to_22_without_one(self):
        for answers, total, band in (
            (each('DGI.json', 3), 24, 'Safe ambulators'), ({**each('DGI.json', 3), 'steps': 1}, 22, None),
            ({**each('DGI.json', 2), 'steps': 3, 'step_around': 3, 'step_over': 3}, 19, None),
            ({**each('DGI.json', 2), 'steps': 3, 'step_around': 3}, 18, 'Predictive of falls in the elderly'),
        ):
            out = scores_of('DGI.json', answers)
            self.assertEqual((out['total']['score'], out['interpretation']['band']), (total, band))


class BatchOneApiTest(APITestCase):
    setUp = OutcomeApiTest.setUp
    enable = OutcomeApiTest.enable
    create = OutcomeApiTest.create

    def test_every_batch_one_measure_can_be_switched_on_and_recorded(self):
        self.client.force_authenticate(user=self.owner)
        rows = {r['code']: r for r in self.client.get(reverse('outcome-library')).data}
        cases = {
            'PSFS': {'activity_1': 'Walking', 'rating_1': 6}, 'PCS': each('PCS.json', 1), 'CSI': each('CSI.json', 1),
            'BQ_NECK': each('BQ_NECK.json', 3), 'SPADI': each('SPADI.json', 3), 'BERG': each('BERG.json', 3),
            'DGI': each('DGI.json', 2), 'KUJALA': {k: 0 for k in library_file('KUJALA.json')['scoring']['items']},
        }
        for code, answers in cases.items():
            self.assertEqual(rows[code]['availability'], 'available', code)
            self.assertEqual(self.enable(code).status_code, 200, code)
            saved = self.create(definition=rows[code]['id'], answers=answers, patient_case=self.case.id)
            self.assertEqual(saved.status_code, 201, (code, saved.data))
            self.assertTrue(saved.data['scores']['total']['valid'], code)


# ── 2026-11-29: batch 2 (weighted totals, named totals, N/A on choices, grouped options) ──
class BatchTwoMeasuresTest(TestCase):
    def test_prwe_function_counts_half_and_the_total_adds_the_parts(self):
        answers = {**each('PRWE.json', 0), 'pain_1': 1, 'pain_2': 2, 'pain_3': 7, 'pain_4': 9, 'pain_5': 5}
        for i, v in zip([f'specific_{n}' for n in range(1, 7)] + [f'usual_{n}' for n in range(1, 5)], (3, 4, 3, 7, 8, 4, 1, 3, 4, 7)):
            answers[i] = v
        out = scores_of('PRWE.json', answers)  # the manual's own sample: 24 + 22 = 46
        self.assertEqual((out['subscales']['pain']['score'], out['subscales']['function']['score'], out['total']['score']), (24, 22, 46))

    def test_prtee_uses_the_subscale_mean_for_one_missing_item(self):
        answers = each('PRTEE.json', 10)
        del answers['pain_1']
        out = scores_of('PRTEE.json', answers)
        self.assertEqual((out['subscales']['pain']['score'], out['total']['score'], out['total']['prorated']), (50, 100, True))
        del answers['pain_2']
        self.assertFalse(scores_of('PRTEE.json', answers)['total']['valid'])

    def test_bctq_reports_the_severity_scale_with_the_functional_scale_beside_it(self):
        out = scores_of('BCTQ.json', {**each('BCTQ.json', 2), 'sss_01': 5, **{f'fss_{n}': 3 for n in range(1, 9)}})
        self.assertEqual((out['total']['score'], out['total']['name'], out['subscales']['function']['score']), (2.27, 'Severity scale', 3))

    def test_faam_leaves_out_na_answers(self):
        answers = {**{f'adl_{n:02d}': 4 for n in range(1, 22)}, **{f'sports_{n}': 2 for n in range(1, 9)}}
        answers.update(adl_01='not_applicable', adl_02=0, sports_1='not_applicable')
        out = scores_of('FAAM.json', answers)
        self.assertEqual((out['total']['score'], out['total']['name'], out['subscales']['sports']['score']), (95, 'ADL subscale', 50))

    def test_visa_question_8_is_one_answer_under_its_heading(self):
        for code, best in (('VISA_A', 'a5'), ('VISA_P', 'a5'), ('VISA_H', 'a5'), ('VISA_G', 'c5')):
            definition = library_file(f'{code}.json')
            q8 = next(i for i in definition['items'] if i['id'] == 'q8')
            self.assertEqual(len({o['group'] for o in q8['options']}), 3, code)
            top = {f'q{n}': 10 for n in range(1, 7)}
            if code == 'VISA_G':
                top = {'q1': 0, **{f'q{n}': 10 for n in range(2, 8)}}
            else:
                top['q7'] = 10
            self.assertEqual(scores_of(f'{code}.json', {**top, 'q8': best})['total']['score'], 100, code)
        self.assertEqual(scores_of('VISA_H.json', {**{f'q{n}': 0 for n in range(1, 8)}, 'q8': 'c5'})['total']['score'], 10)

    def test_new_options_are_validated(self):
        data = synthetic()
        data['items'][0]['options'][0]['group'] = ' '
        with self.assertRaises(DefinitionError):
            validate_definition(data)
        data = synthetic()
        data['scoring']['weights'] = {'nope': 0.5}
        with self.assertRaises(DefinitionError):
            validate_definition(data)
