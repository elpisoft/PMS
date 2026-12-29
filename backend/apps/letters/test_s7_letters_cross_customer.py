"""S7 (SEC-34): no letter write, generation or email may reach another customer.

Fixtures are the S6 synthetic customers (apps/clinical_templates/test_s6_note_cross_customer.py):
  X: main clinic X and branches X1 and X2; Y: main clinic Y and branch Y1. Owner, Staff and Branch Manager (X1 / Y1)
  and a practitioner per clinic; a patient (synthetic @example.invalid email), case and scheduled appointment per clinic.
Added here: a letter template and a letter per customer (main patient, case, appointment, practitioner).

Files go to an in-memory storage that records every save (never Cloudinary). The letter email thread is replaced by
a synchronous stand-in, so mail.outbox shows exactly what would be sent. Real SimpleJWT tokens.
Checks LET-1 to LET-4 are numbered as in the 2026-12-08 pre-release review (audit §14.4).
"""
import importlib
import unittest
from unittest import mock

from django.core import mail
from django.core.files.storage import InMemoryStorage
from django.test import override_settings

from apps.clinical_templates.test_s6_note_cross_customer import NoteCrossCustomerBase
from apps.clinics.models import Clinic
from apps.letters.models import Letter, LetterTemplate
from apps.patients.models import PatientCase
from apps.records.models import CaseDocument

LETTERS = '/api/letters/letters/'
LETTER_TEMPLATES = '/api/letters/templates/'
SAVED_FILES = []


class SpyStorage(InMemoryStorage):
    def _save(self, name, content):
        saved = super()._save(name, content)
        SAVED_FILES.append(saved)
        return saved


SPY_MODULE = 'apps.letters.test_s7_letters_cross_customer'
TEST_STORAGES = {
    'default': {'BACKEND': f'{SPY_MODULE}.SpyStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


def saved_files():
    return importlib.import_module(SPY_MODULE).SAVED_FILES


class SyncThread:
    """Stand-in for threading.Thread in send_email: runs the target at start(), so the email is in mail.outbox."""
    started = 0

    def __init__(self, target=None, daemon=None, **kwargs):
        self.target = target

    def start(self):
        SyncThread.started += 1
        self.target()


@override_settings(STORAGES=TEST_STORAGES)
class LetterCrossCustomerBase(NoteCrossCustomerBase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for fam in ('X', 'Y'):
            d = cls.f[fam]
            d['letter_template'] = LetterTemplate.objects.create(clinic=d['main'], name=f'S7 letter template {fam}',
                                                                 content_html='<p>S7 {{patient.full_name}}</p>')
            d['letter'] = Letter.objects.create(
                clinic=d['main'], patient=d['patients'][fam], patient_case=d['cases'][fam],
                appointment=d['appts'][fam], practitioner=d['pracs'][fam], template=d['letter_template'],
                subject=f'S7 letter {fam}', content_html='<p>S7 synthetic</p>', status='DRAFT')

    def setUp(self):
        super().setUp()
        importlib.import_module(SPY_MODULE).SAVED_FILES.clear()
        SyncThread.started = 0
        mock.patch('threading.Thread', SyncThread).start()
        self.x, self.y = self.f['X'], self.f['Y']

    # ── helpers ──────────────────────────────────────────────────────────────
    def letter_refs(self, letter):
        letter = Letter.objects.get(pk=letter.pk)
        return (letter.patient_id, letter.patient_case_id, letter.appointment_id, letter.practitioner_id,
                letter.template_id, letter.status, letter.subject, list(letter.sent_to or []))

    def x_names(self):
        return [p.last_name for p in self.x['patients'].values()] + \
               [p.email for p in self.x['patients'].values()] + [c.title for c in self.x['cases'].values()]

    def assertNoXLeak(self, response):
        body = response.content.decode()
        for value in self.x_names():
            self.assertNotIn(value, body)

    def counts(self):
        return Letter.objects.count(), CaseDocument.objects.count(), len(saved_files()), len(mail.outbox)

    def generate_body(self, d, key, **override):
        body = {'template_id': d['letter_template'].id, 'patient_id': d['patients'][key].id, 'subject': 'S7 generated',
                'patient_case_id': d['cases'][key].id, 'appointment_id': d['appts'][key].id}
        body.update(override)
        return body

    def send(self, client, letter, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return client.post(f'{LETTERS}{letter.id}/send_email/', data, format='multipart')

    def point_letter_at_x(self, letter):
        """A row written before S7 that already refers to X's records (the state LET-1 left behind)."""
        Letter.objects.filter(pk=letter.pk).update(patient=self.x['patients']['X'], patient_case=self.x['cases']['X'],
                                                   appointment=self.x['appts']['X'],
                                                   practitioner=self.x['pracs']['X'])


class OriginalExploitsTests(LetterCrossCustomerBase):
    """LET-1 to LET-4 as Owner Y against customer X."""

    def test_let1_edit_own_letter_to_x_records(self):
        y = self.api(self.y['owner'])
        letter = self.y['letter']
        before = self.letter_refs(letter)
        body = {'patient': self.x['patients']['X'].id, 'patient_case': self.x['cases']['X'].id,
                'appointment': self.x['appts']['X'].id, 'practitioner': self.x['pracs']['X'].id}
        r = y.patch(f'{LETTERS}{letter.id}/', body, format='json')
        self.assertRefused(r, 'patient', 'patient_case', 'appointment', 'practitioner')
        self.assertNoXLeak(r)
        self.assertEqual(self.letter_refs(letter), before)

    def test_let2_email_never_reaches_x_patient(self):
        y = self.api(self.y['owner'])
        letter = self.y['letter']
        y.patch(f'{LETTERS}{letter.id}/', {'patient': self.x['patients']['X'].id}, format='json')
        r = self.send(y, letter)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([m.to for m in mail.outbox], [[self.y['patients']['Y'].email]])
        self.assertNoXLeak(r)

    def test_let2_letter_already_pointing_at_x_is_not_sent(self):
        y = self.api(self.y['owner'])
        letter = self.y['letter']
        self.point_letter_at_x(letter)
        before = self.letter_refs(letter)
        for data in ({}, {'to': 'someone@example.invalid'}):
            with self.subTest(data=data):
                r = self.send(y, letter, **data)
                self.assertEqual(r.status_code, 400, r.data)
                self.assertNoXLeak(r)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(SyncThread.started, 0)
        self.assertEqual(self.letter_refs(letter), before)

    def test_let3_generate_with_x_case(self):
        y = self.api(self.y['owner'])
        before = self.counts()
        r = y.post(f'{LETTERS}generate/', self.generate_body(self.y, 'Y', patient_case_id=self.x['cases']['X'].id),
                   format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertNoXLeak(r)
        self.assertEqual(self.counts(), before)
        self.assertFalse(CaseDocument.objects.filter(patient_case=self.x['cases']['X']).exists())

    def test_let4_generate_for_x_patient_still_refused(self):
        y = self.api(self.y['owner'])
        before = self.counts()
        r = y.post(f'{LETTERS}generate/', self.generate_body(self.x, 'X'), format='json')
        self.assertEqual(r.status_code, 404)
        self.assertNoXLeak(r)
        self.assertEqual(self.counts(), before)


class LetterForeignReferenceTests(LetterCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.yc = self.api(self.y['owner'])
        self.letter = self.y['letter']
        self.before = self.letter_refs(self.letter)

    def tearDown(self):
        self.assertEqual(self.letter_refs(self.letter), self.before)

    def foreign_values(self):
        return (('patient', self.x['patients']['X1'].id), ('patient_case', self.x['cases']['X1'].id),
                ('appointment', self.x['appts']['X1'].id), ('practitioner', self.x['pracs']['X1'].id),
                ('template', self.x['letter_template'].id))

    def put_body(self, **override):
        body = {'patient': self.y['patients']['Y'].id, 'patient_case': self.y['cases']['Y'].id,
                'appointment': self.y['appts']['Y'].id, 'practitioner': self.y['pracs']['Y'].id,
                'template': self.y['letter_template'].id, 'subject': 'S7 put', 'content_html': '<p>S7</p>'}
        body.update(override)
        return body

    def test_each_foreign_field_on_patch_and_put(self):
        for method in ('patch', 'put'):
            for field, value in self.foreign_values():
                with self.subTest(method=method, field=field):
                    body = {field: value} if method == 'patch' else self.put_body(**{field: value})
                    r = getattr(self.yc, method)(f'{LETTERS}{self.letter.id}/', body, format='json')
                    self.assertRefused(r, field)
                    self.assertNoXLeak(r)

    def test_create_with_foreign_references(self):
        n = Letter.objects.count()
        for field, value in self.foreign_values():
            with self.subTest(field=field):
                r = self.yc.post(LETTERS, self.put_body(**{field: value}), format='json')
                self.assertRefused(r, field)
        self.assertEqual(Letter.objects.count(), n)

    def test_mixed_references(self):
        y, x = self.y, self.x
        other_case = PatientCase.objects.create(patient=y['patients']['Y1'], title='S7 other Y1 case')
        for label, body, field in (
                ('own patient, X case', {'patient_case': x['cases']['X'].id}, 'patient_case'),
                ('X patient, own case', {'patient': x['patients']['X'].id, 'patient_case': y['cases']['Y'].id},
                 'patient'),
                ('own case of another client', {'patient_case': other_case.id}, 'patient_case'),
                ('own appointment of another client', {'appointment': y['appts']['Y1'].id}, 'appointment'),
                ('new own patient, old case kept', {'patient': y['patients']['Y1'].id}, 'patient_case')):
            with self.subTest(label):
                r = self.yc.patch(f'{LETTERS}{self.letter.id}/', body, format='json')
                self.assertRefused(r, field)
                self.assertNoXLeak(r)

    def test_replicate_of_a_letter_pointing_at_x_is_refused(self):
        self.point_letter_at_x(self.letter)
        self.before = self.letter_refs(self.letter)
        n = Letter.objects.count()
        r = self.yc.post(f'{LETTERS}{self.letter.id}/replicate/', {}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertNoXLeak(r)
        self.assertEqual(Letter.objects.count(), n)

    def test_other_roles_refused(self):
        for label, user in (('staff', self.y['staff']), ('bm', self.y['bm'])):
            with self.subTest(role=label):
                client = self.api(user)
                # Client concern 12 (2026-12-29): only a letter's author may change it, so the role is made the author of
                # this draft first; what is under test is the cross-customer check, which applies to every role.
                Letter.objects.filter(pk=self.letter.pk).update(created_by=user)
                r = client.patch(f'{LETTERS}{self.letter.id}/', {'patient': self.x['patients']['X'].id}, format='json')
                self.assertRefused(r, 'patient')
                r = client.post(f'{LETTERS}generate/',
                                self.generate_body(self.y, 'Y1', patient_case_id=self.x['cases']['X1'].id),
                                format='json')
                self.assertEqual(r.status_code, 400, r.data)
        prac = self.y['pracs']['Y1'].user
        own = Letter.objects.create(clinic=self.y['main'], patient=self.y['patients']['Y1'],
                                    practitioner=self.y['pracs']['Y1'], subject='S7 prac letter', created_by=prac)
        client = self.api(prac)
        r = client.patch(f'{LETTERS}{own.id}/', {'patient_case': self.x['cases']['X1'].id}, format='json')
        self.assertRefused(r, 'patient_case')
        r = client.post(f'{LETTERS}generate/',
                        self.generate_body(self.y, 'Y1', appointment_id=self.x['appts']['X1'].id), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(mail.outbox, [])


class GenerateTests(LetterCrossCustomerBase):

    def test_refusals_create_nothing(self):
        y, x = self.y, self.x
        other_case = PatientCase.objects.create(patient=y['patients']['Y1'], title='S7 other Y1 case')
        client = self.api(y['owner'])
        for label, override in (
                ('X case', {'patient_case_id': x['cases']['X'].id}),
                ('own case of another client', {'patient_case_id': other_case.id}),
                ('X appointment', {'appointment_id': x['appts']['X'].id}),
                ('own appointment of another client', {'appointment_id': y['appts']['Y1'].id}),
                ('unknown case', {'patient_case_id': 999999}),
                ('malformed case', {'patient_case_id': 'abc'}),
                ('X template', {'template_id': x['letter_template'].id})):
            with self.subTest(label):
                before = self.counts()
                r = client.post(f'{LETTERS}generate/', self.generate_body(y, 'Y', **override), format='json')
                self.assertIn(r.status_code, (400, 404), r.data)
                self.assertNoXLeak(r)
                self.assertEqual(self.counts(), before)

    def test_authorised_case_with_x_patient_refused(self):
        before = self.counts()
        r = self.api(self.y['owner']).post(f'{LETTERS}generate/', self.generate_body(
            self.y, 'Y', patient_id=self.x['patients']['X'].id), format='json')
        self.assertEqual(r.status_code, 404)
        self.assertNoXLeak(r)
        self.assertEqual(self.counts(), before)

    def test_owner_generates_at_a_branch_and_the_document_is_linked_correctly(self):
        x = self.x
        before = self.counts()
        r = self.api(x['owner']).post(f'{LETTERS}generate/', self.generate_body(x, 'X1'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        letter = Letter.objects.get(pk=r.data['id'])
        self.assertEqual((letter.clinic_id, letter.patient_id, letter.patient_case_id, letter.appointment_id),
                         (x['main'].id, x['patients']['X1'].id, x['cases']['X1'].id, x['appts']['X1'].id))
        doc = CaseDocument.objects.get(source_type='LETTER', source_id=letter.id)
        self.assertEqual((doc.clinic_id, doc.patient_id, doc.patient_case_id, doc.uploaded_by_id, doc.file.name),
                         (x['main'].id, x['patients']['X1'].id, x['cases']['X1'].id, x['owner'].id,
                          letter.rendered_pdf.name))
        self.assertEqual(self.counts(), (before[0] + 1, before[1] + 1, before[2] + 1, before[3]))

    def test_generate_without_case_or_appointment(self):
        r = self.api(self.x['owner']).post(f'{LETTERS}generate/', self.generate_body(
            self.x, 'X2', patient_case_id=None, appointment_id=None), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        doc = CaseDocument.objects.get(source_type='LETTER', source_id=r.data['id'])
        self.assertIsNone(doc.patient_case_id)

    def test_failure_after_the_letter_row_leaves_nothing(self):
        x = self.x
        client = self.api(x['owner'])
        client.raise_request_exception = False
        before = self.counts()
        with mock.patch.object(CaseDocument.objects, 'create', side_effect=RuntimeError('synthetic failure')):
            r = client.post(f'{LETTERS}generate/', self.generate_body(x, 'X1'), format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.counts()[:2], before[:2])        # no letter row, no case document

    def test_inactive_branch_keeps_the_existing_rule(self):
        """generate (unchanged) finds patients in active branches only; an existing letter of a since-deactivated
        branch can still be edited (customer scope, as S1/S5/S6)."""
        x = self.x
        letter = Letter.objects.create(clinic=x['main'], patient=x['patients']['X2'], subject='S7 X2 letter')
        Clinic.objects.filter(pk=x['clinics']['X2'].pk).update(is_active=False)
        client = self.api(x['owner'])
        r = client.post(f'{LETTERS}generate/', self.generate_body(x, 'X2'), format='json')
        self.assertEqual(r.status_code, 404)
        r = client.patch(f'{LETTERS}{letter.id}/', {'patient_case': x['cases']['X2'].id,
                                                    'appointment': x['appts']['X2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)


class AccessKeptTests(LetterCrossCustomerBase):

    def test_owner_edits_own_letter_across_branches(self):
        x = self.x
        extra_case = PatientCase.objects.create(patient=x['patients']['X'], title='S7 second case')
        client = self.api(x['owner'])
        for body in ({'patient_case': extra_case.id}, {'appointment': x['bare']['X'].id},
                     {'practitioner': x['pracs']['X2'].id}, {'subject': 'S7 edited', 'content_html': '<p>S7 2</p>'},
                     {'patient': x['patients']['X1'].id, 'patient_case': x['cases']['X1'].id,
                      'appointment': x['appts']['X1'].id},
                     {'patient_case': None, 'appointment': None}):
            with self.subTest(body=body):
                r = client.patch(f"{LETTERS}{x['letter'].id}/", body, format='json')
                self.assertEqual(r.status_code, 200, r.data)
        r = client.put(f"{LETTERS}{x['letter'].id}/", {'patient': x['patients']['X'].id, 'subject': 'S7 put',
                                                       'content_html': '<p>S7 put</p>',
                                                       'template': x['letter_template'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_owner_creates_a_letter_directly(self):
        x = self.x
        r = self.api(x['owner']).post(LETTERS, {'patient': x['patients']['X2'].id, 'patient_case': x['cases']['X2'].id,
                                                'subject': 'S7 direct', 'content_html': '<p>S7</p>'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_email_default_and_custom_recipients(self):
        x = self.x
        client = self.api(x['owner'])
        r = self.send(client, x['letter'], subject='S7 mail', body='S7 body')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([m.to for m in mail.outbox], [[x['patients']['X'].email]])
        letter = Letter.objects.get(pk=x['letter'].pk)
        self.assertEqual((letter.status, letter.sent_to), ('SENT', [x['patients']['X'].email]))
        mail.outbox = []
        r = self.send(client, x['letter'], to='a@example.invalid; b@example.invalid')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([m.to for m in mail.outbox], [['a@example.invalid', 'b@example.invalid']])

    def test_no_recipient_still_answers_400(self):
        x = self.x
        letter = Letter.objects.create(clinic=x['main'], patient=x['patients']['X1'], subject='S7 no email')
        x['patients']['X1'].__class__.objects.filter(pk=x['patients']['X1'].pk).update(email='')
        r = self.send(self.api(x['owner']), letter)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(mail.outbox, [])

    def test_sign(self):
        r = self.api(self.x['owner']).post(f"{LETTERS}{self.x['letter'].id}/sign/", {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    @unittest.expectedFailure
    def test_replicate_own_letter(self):
        """Pre-existing bug, not caused by S7 (2026-12-08): replicate sets signature_data = None on a NOT NULL column,
        so every replicate answers 500 (IntegrityError). The app's Replicate button is affected. Remove
        expectedFailure when the separate fix lands."""
        client = self.api(self.x['owner'])
        client.raise_request_exception = False
        r = client.post(f"{LETTERS}{self.x['letter'].id}/replicate/", {}, format='json')
        self.assertEqual(r.status_code, 201)

    def test_staff_and_branch_manager(self):
        x = self.x
        for label, user in (('staff', x['staff']), ('bm', x['bm'])):
            with self.subTest(role=label):
                client = self.api(user)
                r = client.post(f'{LETTERS}generate/', self.generate_body(x, 'X1'), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                # Client concern 12 (2026-12-29): each role changes and sends the letter it wrote itself (the
                # fixture letter belongs to nobody, so only the Owner could edit it).
                own = Letter.objects.get(pk=r.data['id'])
                self.assertEqual(own.created_by_id, user.id)
                r = client.patch(f"{LETTERS}{own.id}/", {'subject': f'S7 by {label}'}, format='json')
                self.assertEqual(r.status_code, 200, r.data)
                r = self.send(client, own)
                self.assertEqual(r.status_code, 200, r.data)

    def test_practitioner_keeps_own_letters_only(self):
        x = self.x
        prac = x['pracs']['X1']
        client = self.api(prac.user)
        r = client.post(f'{LETTERS}generate/', self.generate_body(x, 'X1'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        own = Letter.objects.get(pk=r.data['id'])
        self.assertEqual(own.practitioner_id, prac.id)
        r = client.patch(f'{LETTERS}{own.id}/', {'subject': 'S7 prac edit'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.send(client, own).status_code, 200)
        # Unchanged rule: a practitioner does not see another practitioner's letters.
        self.assertEqual(client.patch(f"{LETTERS}{x['letter'].id}/", {'subject': 'S7'}, format='json').status_code,
                         404)

    def test_x_letter_ids_answer_404_to_y(self):
        y = self.api(self.y['owner'])
        letter = self.x['letter']
        before = self.letter_refs(letter)
        for method, url in (('get', f'{LETTERS}{letter.id}/'), ('patch', f'{LETTERS}{letter.id}/'),
                            ('post', f'{LETTERS}{letter.id}/send_email/'), ('post', f'{LETTERS}{letter.id}/replicate/'),
                            ('post', f'{LETTERS}{letter.id}/sign/'), ('delete', f'{LETTERS}{letter.id}/')):
            with self.subTest(method=method, url=url):
                self.assertEqual(getattr(y, method)(url, {}, format='json').status_code, 404)
        self.assertEqual(self.letter_refs(letter), before)
        self.assertEqual(mail.outbox, [])


class LetterTemplateReferenceTests(LetterCrossCustomerBase):
    """Sweep: letter templates name a branch and a parent template; both must be the caller's customer's."""

    def body(self, **override):
        b = {'name': 'S7 template', 'content_html': '<p>S7</p>'}
        b.update(override)
        return b

    def test_foreign_branch_or_parent_refused(self):
        y = self.api(self.y['owner'])
        n = LetterTemplate.objects.count()
        own = self.y['letter_template']
        for field, value in (('clinic_branch', self.x['clinics']['X1'].id),
                             ('parent_template', self.x['letter_template'].id)):
            with self.subTest(field=field):
                self.assertRefused(y.post(LETTER_TEMPLATES, self.body(**{field: value}), format='json'), field)
                self.assertRefused(y.patch(f'{LETTER_TEMPLATES}{own.id}/', {field: value}, format='json'), field)
        self.assertEqual(LetterTemplate.objects.count(), n)
        own.refresh_from_db()
        self.assertEqual((own.clinic_branch_id, own.parent_template_id), (None, None))

    def test_owner_uses_own_branches_and_templates(self):
        x = self.api(self.x['owner'])
        Clinic.objects.filter(pk=self.x['clinics']['X2'].pk).update(is_active=False)
        r = x.post(LETTER_TEMPLATES, self.body(clinic_branch=self.x['clinics']['X2'].id,
                                               parent_template=self.x['letter_template'].id), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        r = x.patch(f"{LETTER_TEMPLATES}{self.x['letter_template'].id}/",
                    {'clinic_branch': self.x['clinics']['X1'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = x.post(f"{LETTER_TEMPLATES}{self.x['letter_template'].id}/create_version/", {}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
