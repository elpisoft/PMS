"""R-27: tenant isolation for /api/attachments/, /api/reports/ and the legacy /api/clinical-notes/.

Two unrelated customers (clinic families X and Y), each with a main clinic and a branch. Owners keep their whole
family; nobody reaches the other customer. Requests use real SimpleJWT access tokens (the subscription middleware
runs), records carry random sentinels, and file storage is an in-memory spy (never Cloudinary or the disk).
"""
import datetime
import importlib
import secrets

from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic, Practitioner
from apps.patients.models import Patient
from apps.records.models import Attachment, ClinicalNote
from apps.reports.models import Report
from apps.subscriptions.models import Subscription

SPY_EVENTS = []


class SpyStorage(InMemoryStorage):
    """Records every save and delete; keeps files in memory only."""

    def _save(self, name, content):
        saved = super()._save(name, content)
        SPY_EVENTS.append(('save', saved))
        return saved

    def delete(self, name):
        SPY_EVENTS.append(('delete', name))
        return super().delete(name)


SPY_MODULE = 'apps.records.test_r27_tenant_isolation'
TEST_STORAGES = {
    'default': {'BACKEND': f'{SPY_MODULE}.SpyStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

TODAY = datetime.date(2026, 12, 7)


def spy_events():
    # The test runner may import this file under a second module name; storage always loads SPY_MODULE, so read
    # the events from that module, not from this module's globals.
    return importlib.import_module(SPY_MODULE).SPY_EVENTS


def _sentinel(label):
    return f'R27-{label}-{secrets.token_hex(4)}'


@override_settings(STORAGES=TEST_STORAGES)
class TenantIsolationBase(APITestCase):
    """Fixture: families X (main X, branch XB) and Y (main Y, branch YB) with no relationship between them."""

    @classmethod
    def setUpTestData(cls):
        cls.s = {}
        cls.fam = {}   # family-level: main, branch, owner, staff, bm, pract
        cls.rec = {}   # per clinic (X, XB, Y, YB): clinic, patient, appts, notes, att, rep
        for fam in ('X', 'Y'):
            main = Clinic.objects.create(name=f'R27 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            branch = Clinic.objects.create(name=f'R27 Synthetic Branch {fam}B', is_main_branch=False,
                                           parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            staff = cls._user(f'staff-{fam}', 'STAFF', main, main)
            bm = cls._user(f'bm-{fam}', 'BRANCH_MANAGER', main, branch)
            UserBranchAccess.objects.create(user=bm, branch=branch, is_managed=True)
            pract_user = cls._user(f'pract-{fam}', 'PRACTITIONER', main, main)
            pract = Practitioner.objects.create(user=pract_user, clinic=main, license_number='SYN', specialization='Syn')
            cls.fam[fam] = dict(main=main, branch=branch, owner=owner, staff=staff, bm=bm, pract=pract)

            for where, clinic in ((fam, main), (f'{fam}B', branch)):
                patient = Patient.objects.create(clinic=clinic, home_branch=clinic, first_name='Synthetic',
                                                 last_name=f'Person{where}', date_of_birth='1990-01-01', gender='O',
                                                 email=f'r27-patient-{where.lower()}@example.invalid',
                                                 phone='+639170000000')
                appts = [Appointment.objects.create(clinic=clinic, patient=patient, practitioner=pract, date=TODAY,
                                                    start_time=datetime.time(9 + i), end_time=datetime.time(10 + i))
                         for i in range(2)]
                notes = []
                for i, appt in enumerate(appts):
                    key = f'{where}-NOTE{i + 1}'
                    cls.s[key] = _sentinel(key)
                    notes.append(ClinicalNote.objects.create(patient=patient, appointment=appt, practitioner=pract,
                                                             clinic=clinic, date=TODAY, subjective=cls.s[key]))
                cls.s[f'{where}-ATT'] = _sentinel(f'{where}-ATT')
                att = Attachment.objects.create(patient=patient, file=ContentFile(b'PK synthetic', name='syn.docx'),
                                                file_name='syn.docx', file_type='DOCUMENT', file_size=12,
                                                description=cls.s[f'{where}-ATT'])
                cls.s[f'{where}-REP'] = _sentinel(f'{where}-REP')
                rep = Report.objects.create(clinic=clinic, report_type='CANCELLATIONS', title=cls.s[f'{where}-REP'],
                                            start_date=TODAY, end_date=TODAY, data={'synthetic': True})
                cls.rec[where] = dict(clinic=clinic, patient=patient, appts=appts, notes=notes, att=att, rep=rep)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'r27-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        spy_events().clear()

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def body(self, response):
        return response.content.decode('utf-8', errors='ignore')

    # endpoint -> (fixture key, sentinel kind, model, text field)
    ENDPOINTS = {
        'attachments': ('att', 'ATT', Attachment, 'description'),
        'reports': ('rep', 'REP', Report, 'title'),
        'clinical-notes': ('notes', 'NOTE1', ClinicalNote, 'subjective'),
    }

    def obj(self, where, key):
        o = self.rec[where][key]
        return o[0] if isinstance(o, list) else o

    def saves(self):
        return [e for e in spy_events() if e[0] == 'save']


class OwnerFamilyIsolationTests(TenantIsolationBase):
    def test_owner_lists_own_family_only(self):
        for owner_fam, foreign_fam in (('X', 'Y'), ('Y', 'X')):
            owner = self.fam[owner_fam]['owner']
            for ep, (_key, kind, _m, _f) in self.ENDPOINTS.items():
                with self.subTest(owner=owner_fam, endpoint=ep):
                    r = self.api(owner).get(f'/api/{ep}/')
                    self.assertEqual(r.status_code, 200)
                    body = self.body(r)
                    self.assertIn(self.s[f'{owner_fam}-{kind}'], body)       # own main clinic
                    self.assertIn(self.s[f'{owner_fam}B-{kind}'], body)      # own branch
                    self.assertNotIn(self.s[f'{foreign_fam}-{kind}'], body)  # other customer's main clinic
                    self.assertNotIn(self.s[f'{foreign_fam}B-{kind}'], body)  # other customer's branch

    def test_owner_retrieves_own_family_and_gets_404_for_other_customer(self):
        for owner_fam, foreign_fam in (('X', 'Y'), ('Y', 'X')):
            client = self.api(self.fam[owner_fam]['owner'])
            for ep, (key, kind, _m, _f) in self.ENDPOINTS.items():
                for where in (owner_fam, f'{owner_fam}B'):
                    with self.subTest(owner=owner_fam, endpoint=ep, target=where):
                        r = client.get(f'/api/{ep}/{self.obj(where, key).id}/')
                        self.assertEqual(r.status_code, 200)
                        self.assertIn(self.s[f'{where}-{kind}'], self.body(r))
                for where in (foreign_fam, f'{foreign_fam}B'):
                    with self.subTest(owner=owner_fam, endpoint=ep, target=where):
                        r = client.get(f'/api/{ep}/{self.obj(where, key).id}/')
                        self.assertEqual(r.status_code, 404)
                        self.assertNotIn(self.s[f'{where}-{kind}'], self.body(r))

    def test_owner_cannot_put_patch_or_delete_other_customer_records(self):
        for owner_fam, foreign_fam in (('X', 'Y'), ('Y', 'X')):
            client = self.api(self.fam[owner_fam]['owner'])
            for ep, (key, kind, model, field) in self.ENDPOINTS.items():
                for where in (foreign_fam, f'{foreign_fam}B'):
                    target = self.obj(where, key)
                    url = f'/api/{ep}/{target.id}/'
                    with self.subTest(owner=owner_fam, endpoint=ep, target=where):
                        r = client.patch(url, {field: 'R27-TAMPERED'}, format='json')
                        self.assertEqual(r.status_code, 404)
                        r = client.put(url, {field: 'R27-TAMPERED'}, format='json')
                        self.assertEqual(r.status_code, 404)
                        r = client.delete(url)
                        self.assertEqual(r.status_code, 404)
                        self.assertNotIn(self.s[f'{where}-{kind}'], self.body(r))
                        row = model.objects.get(pk=target.pk)
                        self.assertEqual(getattr(row, field), self.s[f'{where}-{kind}'])
                        self.assertFalse(getattr(row, 'is_deleted', False))

    def test_owner_can_change_and_delete_records_in_own_branch(self):
        client = self.api(self.fam['X']['owner'])
        for ep, (key, _kind, model, field) in self.ENDPOINTS.items():
            with self.subTest(endpoint=ep):
                target = self.obj('XB', key)
                r = client.patch(f'/api/{ep}/{target.id}/', {field: f'R27-EDITED-{ep}'}, format='json')
                self.assertEqual(r.status_code, 200)
                self.assertEqual(getattr(model.objects.get(pk=target.pk), field), f'R27-EDITED-{ep}')
                r = client.delete(f'/api/{ep}/{target.id}/')
                self.assertEqual(r.status_code, 204)
                self.assertFalse(model.objects.filter(pk=target.pk).exists())

    def test_sign_action_cannot_reach_other_customer_note(self):
        note = self.obj('Y', 'notes')
        r = self.api(self.fam['X']['owner']).post(f'/api/clinical-notes/{note.id}/sign/')
        self.assertEqual(r.status_code, 404)
        note.refresh_from_db()
        self.assertFalse(note.is_signed)
        r = self.api(self.fam['X']['owner']).post(f'/api/clinical-notes/{self.obj("XB", "notes").id}/sign/')
        self.assertEqual(r.status_code, 200)


class StaffAndBranchManagerScopeTests(TenantIsolationBase):
    """Non-Owner roles keep the rule they had before R-27: their own clinic only."""

    def test_staff_and_branch_manager_see_own_clinic_only(self):
        for fam, foreign in (('X', 'Y'), ('Y', 'X')):
            for role in ('staff', 'bm'):
                client = self.api(self.fam[fam][role])
                for ep, (key, kind, _m, _f) in self.ENDPOINTS.items():
                    with self.subTest(family=fam, role=role, endpoint=ep):
                        r = client.get(f'/api/{ep}/')
                        self.assertEqual(r.status_code, 200)
                        body = self.body(r)
                        self.assertIn(self.s[f'{fam}-{kind}'], body)
                        self.assertNotIn(self.s[f'{fam}B-{kind}'], body)  # unchanged: not widened to the family
                        self.assertNotIn(self.s[f'{foreign}-{kind}'], body)
                        self.assertNotIn(self.s[f'{foreign}B-{kind}'], body)
                        for where in (foreign, f'{foreign}B'):
                            r = client.get(f'/api/{ep}/{self.obj(where, key).id}/')
                            self.assertEqual(r.status_code, 404)

    def test_staff_cannot_change_other_customer_records(self):
        client = self.api(self.fam['Y']['staff'])
        for ep, (key, kind, model, field) in self.ENDPOINTS.items():
            target = self.obj('X', key)
            with self.subTest(endpoint=ep):
                self.assertEqual(client.patch(f'/api/{ep}/{target.id}/', {field: 'R27-TAMPERED'},
                                              format='json').status_code, 404)
                self.assertEqual(client.delete(f'/api/{ep}/{target.id}/').status_code, 404)
                self.assertEqual(getattr(model.objects.get(pk=target.pk), field), self.s[f'X-{kind}'])


class AttachmentWriteValidationTests(TenantIsolationBase):
    def upload(self, user, patient_id, marker, **extra):
        data = {'file': SimpleUploadedFile('r27.docx', b'PK synthetic upload',
                                           content_type='application/vnd.openxmlformats-officedocument.'
                                                        'wordprocessingml.document'),
                'file_name': 'r27.docx', 'file_type': 'DOCUMENT', 'description': marker, **extra}
        if patient_id is not None:
            data['patient'] = patient_id
        return self.api(user).post('/api/attachments/', data, format='multipart')

    def test_create_matrix(self):
        cases = [
            ('owner X -> patient X', 'X', 'owner', 'X', True),
            ('owner X -> patient in branch XB', 'X', 'owner', 'XB', True),
            ('staff X -> patient X (own clinic)', 'X', 'staff', 'X', True),
            ('owner Y -> patient Y', 'Y', 'owner', 'Y', True),
            ('owner Y -> patient in branch YB', 'Y', 'owner', 'YB', True),
            ('owner Y -> patient X', 'Y', 'owner', 'X', False),
            ('owner Y -> patient in branch XB', 'Y', 'owner', 'XB', False),
            ('staff Y -> patient X', 'Y', 'staff', 'X', False),
            ('owner X -> patient Y', 'X', 'owner', 'Y', False),
            ('owner X -> patient in branch YB', 'X', 'owner', 'YB', False),
            ('staff X -> patient Y', 'X', 'staff', 'Y', False),
            # Staff write scope equals their read scope on this endpoint (own clinic), as before for reads.
            ('staff X -> patient in branch XB', 'X', 'staff', 'XB', False),
        ]
        for label, fam, role, target, allowed in cases:
            with self.subTest(label):
                spy_events().clear()
                marker = _sentinel('WRITE')
                patient = self.rec[target]['patient']
                r = self.upload(self.fam[fam][role], patient.id, marker)
                rows = Attachment.objects.filter(description=marker)
                if allowed:
                    self.assertEqual(r.status_code, 201, self.body(r))
                    self.assertEqual(rows.count(), 1)
                    self.assertEqual(rows.get().patient_id, patient.id)
                    self.assertEqual(len(self.saves()), 1)
                else:
                    self.assertEqual(r.status_code, 400)
                    self.assertIn('patient', r.json())
                    self.assertFalse(rows.exists())
                    self.assertEqual(self.saves(), [])  # no file written, so no orphan
                    self.assertFalse(Attachment.objects.filter(patient=patient, description=marker).exists())

    def test_foreign_patient_error_is_identical_to_unknown_patient(self):
        foreign = self.upload(self.fam['Y']['owner'], self.rec['X']['patient'].id, _sentinel('W'))
        unknown = self.upload(self.fam['Y']['owner'], 99999999, _sentinel('W'))
        self.assertEqual(foreign.status_code, 400)
        self.assertEqual(unknown.status_code, 400)
        self.assertEqual(foreign.json()['patient'][0].replace(str(self.rec['X']['patient'].id), '<id>'),
                         unknown.json()['patient'][0].replace('99999999', '<id>'))
        self.assertEqual(self.saves(), [])

    def test_missing_and_malformed_patient(self):
        r = self.upload(self.fam['X']['owner'], None, _sentinel('W'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('patient', r.json())
        r = self.upload(self.fam['X']['owner'], 'not-a-number', _sentinel('W'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.saves(), [])

    def test_client_supplied_clinic_is_ignored(self):
        # Attachment has no clinic field; ownership comes from the patient record only.
        marker = _sentinel('W')
        r = self.upload(self.fam['Y']['owner'], self.rec['X']['patient'].id, marker,
                        clinic=self.fam['Y']['main'].id)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Attachment.objects.filter(description=marker).exists())
        marker = _sentinel('W')
        r = self.upload(self.fam['X']['owner'], self.rec['X']['patient'].id, marker,
                        clinic=self.fam['Y']['main'].id)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Attachment.objects.get(description=marker).patient.clinic_id, self.fam['X']['main'].id)

    def test_foreign_clinical_note_link_is_rejected(self):
        marker = _sentinel('W')
        r = self.upload(self.fam['X']['owner'], self.rec['X']['patient'].id, marker,
                        clinical_note=self.obj('Y', 'notes').id)
        self.assertEqual(r.status_code, 400)
        self.assertIn('clinical_note', r.json())
        self.assertFalse(Attachment.objects.filter(description=marker).exists())
        self.assertEqual(self.saves(), [])

    def test_patch_cannot_move_attachment_to_other_customer(self):
        att = self.rec['X']['att']
        r = self.api(self.fam['X']['owner']).patch(f'/api/attachments/{att.id}/',
                                                   {'patient': self.rec['Y']['patient'].id}, format='json')
        self.assertEqual(r.status_code, 400)
        att.refresh_from_db()
        self.assertEqual(att.patient_id, self.rec['X']['patient'].id)
        # Moving within the family still works.
        r = self.api(self.fam['X']['owner']).patch(f'/api/attachments/{att.id}/',
                                                   {'patient': self.rec['XB']['patient'].id}, format='json')
        self.assertEqual(r.status_code, 200)

    def test_patch_cannot_set_uploader_to_other_customer_user(self):
        att = self.rec['X']['att']
        r = self.api(self.fam['X']['owner']).patch(f'/api/attachments/{att.id}/',
                                                   {'uploaded_by': self.fam['Y']['owner'].id}, format='json')
        self.assertEqual(r.status_code, 400)
        att.refresh_from_db()
        self.assertNotEqual(att.uploaded_by_id, self.fam['Y']['owner'].id)

    def test_put_cannot_move_attachment_to_other_customer(self):
        att = self.rec['X']['att']
        data = {'patient': self.rec['Y']['patient'].id, 'file_name': 'r27.docx', 'file_type': 'DOCUMENT',
                'file': SimpleUploadedFile('r27.docx', b'PK put', content_type='application/octet-stream')}
        r = self.api(self.fam['X']['owner']).put(f'/api/attachments/{att.id}/', data, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.saves(), [])
        att.refresh_from_db()
        self.assertEqual(att.patient_id, self.rec['X']['patient'].id)


class NoteAndReportWriteValidationTests(TenantIsolationBase):
    def note_payload(self, fam, clinic_where, patient_where, appt=None):
        data = {'clinic': self.rec[clinic_where]['clinic'].id, 'patient': self.rec[patient_where]['patient'].id,
                'practitioner': self.fam[fam]['pract'].id, 'date': str(TODAY), 'subjective': _sentinel('NEWNOTE')}
        if appt is not None:
            data['appointment'] = appt.id
        return data

    def test_note_create_stays_inside_own_customer(self):
        owner_y = self.api(self.fam['Y']['owner'])
        before = ClinicalNote.objects.count()
        for label, payload in (
            ('clinic X', self.note_payload('Y', 'X', 'Y')),
            ('patient X', self.note_payload('Y', 'Y', 'X')),
            ('appointment X', self.note_payload('Y', 'Y', 'Y', appt=Appointment.objects.create(
                clinic=self.fam['X']['main'], patient=self.rec['X']['patient'], practitioner=self.fam['X']['pract'],
                date=TODAY, start_time=datetime.time(15), end_time=datetime.time(16)))),
            ('practitioner X', {**self.note_payload('Y', 'Y', 'Y'), 'practitioner': self.fam['X']['pract'].id}),
        ):
            with self.subTest(label):
                r = owner_y.post('/api/clinical-notes/', payload, format='json')
                self.assertEqual(r.status_code, 400)
        self.assertEqual(ClinicalNote.objects.count(), before)
        r = self.api(self.fam['X']['owner']).post('/api/clinical-notes/', self.note_payload('X', 'XB', 'XB'),
                                                  format='json')
        self.assertEqual(r.status_code, 201, self.body(r))

    def test_note_patch_cannot_move_note_to_other_customer(self):
        note = self.obj('X', 'notes')
        r = self.api(self.fam['X']['owner']).patch(f'/api/clinical-notes/{note.id}/',
                                                   {'clinic': self.fam['Y']['main'].id}, format='json')
        self.assertEqual(r.status_code, 400)
        note.refresh_from_db()
        self.assertEqual(note.clinic_id, self.fam['X']['main'].id)

    def test_report_create_and_move_stay_inside_own_customer(self):
        payload = {'report_type': 'CANCELLATIONS', 'title': _sentinel('NEWREP'), 'start_date': str(TODAY),
                   'end_date': str(TODAY)}
        r = self.api(self.fam['Y']['owner']).post('/api/reports/', {**payload, 'clinic': self.fam['X']['main'].id},
                                                  format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Report.objects.filter(title=payload['title']).exists())
        r = self.api(self.fam['Y']['owner']).post('/api/reports/', {**payload, 'clinic': self.rec['YB']['clinic'].id,
                                                                    'generated_by': self.fam['X']['owner'].id},
                                                  format='json')
        self.assertEqual(r.status_code, 400)
        r = self.api(self.fam['X']['owner']).post('/api/reports/', {**payload, 'clinic': self.rec['XB']['clinic'].id},
                                                  format='json')
        self.assertEqual(r.status_code, 201, self.body(r))
        rep = self.rec['X']['rep']
        r = self.api(self.fam['X']['owner']).patch(f'/api/reports/{rep.id}/', {'clinic': self.fam['Y']['main'].id},
                                                   format='json')
        self.assertEqual(r.status_code, 400)
        rep.refresh_from_db()
        self.assertEqual(rep.clinic_id, self.fam['X']['main'].id)


class AppointmentFilterTests(TenantIsolationBase):
    def notes_for(self, user, appointment_id):
        r = self.api(user).get('/api/clinical-notes/', {'appointment': appointment_id})
        return r, self.body(r)

    def test_filter_applies_and_respects_scope(self):
        owner_x, owner_y = self.fam['X']['owner'], self.fam['Y']['owner']
        x1, x2 = self.rec['X']['appts']
        xb1 = self.rec['XB']['appts'][0]
        y1 = self.rec['Y']['appts'][0]

        r, body = self.notes_for(owner_x, x1.id)            # 1. own appointment
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.s['X-NOTE1'], body)
        self.assertNotIn(self.s['X-NOTE2'], body)
        self.assertNotIn(self.s['XB-NOTE1'], body)

        r, body = self.notes_for(owner_x, xb1.id)           # 2. appointment in own branch
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.s['XB-NOTE1'], body)
        self.assertNotIn(self.s['X-NOTE1'], body)

        r, body = self.notes_for(owner_x, x2.id)            # 3. another appointment of the main clinic
        self.assertIn(self.s['X-NOTE2'], body)
        self.assertNotIn(self.s['X-NOTE1'], body)

        r, body = self.notes_for(owner_x, y1.id)            # 4. other customer's appointment
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json().get('count', len(r.json().get('results', []))), 0)
        self.assertNotIn(self.s['Y-NOTE1'], body)

        r, body = self.notes_for(owner_y, y1.id)            # 5. Owner Y, own appointment
        self.assertIn(self.s['Y-NOTE1'], body)
        self.assertNotIn(self.s['Y-NOTE2'], body)

        r, body = self.notes_for(owner_y, x1.id)            # 6. Owner Y, Family X appointment
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.s['X-NOTE1'], body)
        self.assertEqual(r.json().get('count', len(r.json().get('results', []))), 0)

        r = self.api(owner_x).get('/api/clinical-notes/')   # 7. no parameter: the whole authorised set
        body = self.body(r)
        for key in ('X-NOTE1', 'X-NOTE2', 'XB-NOTE1', 'XB-NOTE2'):
            self.assertIn(self.s[key], body)
        for key in ('Y-NOTE1', 'Y-NOTE2', 'YB-NOTE1', 'YB-NOTE2'):
            self.assertNotIn(self.s[key], body)

        r, _ = self.notes_for(owner_x, 'abc')                # 8a. malformed id
        self.assertEqual(r.status_code, 400)
        r, body = self.notes_for(owner_x, 99999999)          # 8b. unknown id
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('R27-', body)

    def test_staff_filter_within_own_clinic(self):
        x1, x2 = self.rec['X']['appts']
        r, body = self.notes_for(self.fam['X']['staff'], x2.id)
        self.assertIn(self.s['X-NOTE2'], body)
        self.assertNotIn(self.s['X-NOTE1'], body)
        r, body = self.notes_for(self.fam['Y']['staff'], x1.id)
        self.assertNotIn(self.s['X-NOTE1'], body)
