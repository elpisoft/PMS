"""S6 (SEC-35): no template clinical-note write may reach another customer, and validation writes nothing.

Two unrelated customers with synthetic data:
  X: main clinic X and branches X1 and X2 (Owner, Staff at X1, Branch Manager of X1, a practitioner per clinic);
  Y: main clinic Y and branch Y1 (the same roles).
Every clinic has a patient with a case, a scheduled appointment with that case and a scheduled appointment without a
case. Each customer has its own note template, and there is one shared system template.

Requests use real SimpleJWT access tokens (the subscription middleware runs). The occupancy socket broadcast that an
appointment status change triggers is patched and counted. After every refused request the database is checked: no
note, X's appointments keep their status and case, nothing emailed. Checks are numbered as in the 2026-12-08
pre-release review (audit §14.4).
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalNoteVersion, ClinicalTemplate
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 1, 6)
NOTES = '/api/clinical-templates/notes/'
OCCUPANCY = 'apps.appointments.occupancy_events.emit_occupancy_update'


class NoteCrossCustomerBase(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.system_template = ClinicalTemplate.objects.create(clinic=None, name='S6 system template', category='SOAP',
                                                              structure={'sections': []}, is_system_template=True)
        cls.f = {}
        for fam, branches in (('X', ('X1', 'X2')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'S6 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {fam: main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'S6 Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            first_branch = clinics[branches[0]]
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            staff = cls._user(f'staff-{fam}', 'STAFF', main, first_branch)
            bm = cls._user(f'bm-{fam}', 'BRANCH_MANAGER', main, first_branch)
            UserBranchAccess.objects.create(user=bm, branch=first_branch, is_managed=True)
            service = Service.objects.create(clinic=main, name=f'S6 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            template = ClinicalTemplate.objects.create(clinic=main, name=f'S6 template {fam}', category='SOAP',
                                                       structure={'sections': []}, created_by=owner)
            pracs, patients, cases, appts, bare = {}, {}, {}, {}, {}
            for i, (key, clinic) in enumerate(clinics.items()):
                pu = cls._user(f'pract-{key}', 'PRACTITIONER', main, clinic)
                pracs[key] = Practitioner.objects.create(user=pu, clinic=clinic, license_number='SYN',
                                                         specialization='Syn', consultation_fee=Decimal('1'))
                patients[key] = Patient.objects.create(
                    clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name=f'S6Person{key}',
                    date_of_birth='1990-01-01', gender='O', email=f's6-patient-{key.lower()}@example.invalid',
                    phone='+639170000000')
                cases[key] = PatientCase.objects.create(patient=patients[key], title=f'S6-{key}-{secrets.token_hex(3)}')
                appts[key] = Appointment.objects.create(
                    clinic=clinic, patient=patients[key], patient_case=cases[key], practitioner=pracs[key],
                    service=service, date=DAY, start_time=datetime.time(8 + i), end_time=datetime.time(9 + i),
                    status='SCHEDULED')
                bare[key] = Appointment.objects.create(
                    clinic=clinic, patient=patients[key], practitioner=pracs[key], service=service, date=DAY,
                    start_time=datetime.time(13 + i), end_time=datetime.time(14 + i), status='SCHEDULED')
            note = ClinicalNote.objects.create(clinic=main, patient=patients[fam], practitioner=pracs[fam],
                                               appointment=appts[fam], patient_case=cases[fam], template=template,
                                               date=DAY, created_by=owner)
            # The note fixture above completed the appointment through the save signal; put it back.
            Appointment.objects.filter(pk=appts[fam].pk).update(status='SCHEDULED')
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, staff=staff, bm=bm, pracs=pracs,
                              patients=patients, cases=cases, appts=appts, bare=bare, service=service,
                              template=template, note=note)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f's6-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        mail.outbox = []
        self.occupancy = mock.patch(OCCUPANCY).start()
        self.addCleanup(mock.patch.stopall)

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def note_body(self, fam_or_dict, key, *, bare=False, **override):
        d = self.f[fam_or_dict] if isinstance(fam_or_dict, str) else fam_or_dict
        appt = d['bare'][key] if bare else d['appts'][key]
        body = {'patient': d['patients'][key].id, 'appointment': appt.id, 'template': d['template'].id,
                'date': str(DAY), 'content': {'s6': 'synthetic'}}
        if bare:
            body['patient_case'] = d['cases'][key].id
        body.update(override)
        return body

    def assertRefused(self, response, *fields):
        self.assertEqual(response.status_code, 400, getattr(response, 'data', None))
        for field in fields:
            self.assertIn(field, response.data)

    def x_state(self):
        x = self.f['X']
        appts = Appointment.objects.filter(clinic__in=x['clinics'].values()).order_by('pk')
        return dict(
            notes=ClinicalNote.objects.filter(clinic__in=x['clinics'].values()).count(),
            notes_on_x=ClinicalNote.objects.filter(patient__in=x['patients'].values()).count(),
            notes_on_x_appts=ClinicalNote.objects.filter(appointment__in=appts).count(),
            appts=[(a.pk, a.status, a.patient_case_id) for a in appts],
            x_note=ClinicalNote.objects.filter(pk=x['note'].pk).values(
                'patient_id', 'clinic_id', 'appointment_id', 'patient_case_id', 'practitioner_id', 'version_number'
            ).first(),
        )

    def assertNothingHappened(self, before):
        self.assertEqual(self.x_state(), before)
        self.occupancy.assert_not_called()
        self.assertEqual(mail.outbox, [])


class OriginalExploitsTests(NoteCrossCustomerBase):
    """NOTE-1 to NOTE-3 from the 2026-12-08 pre-release review, as Owner Y."""

    def setUp(self):
        super().setUp()
        self.y = self.api(self.f['Y']['owner'])
        self.x, self.yf = self.f['X'], self.f['Y']
        self.before = self.x_state()
        self.y_note_before = ClinicalNote.objects.filter(pk=self.yf['note'].pk).values().first()

    def tearDown(self):
        self.assertNothingHappened(self.before)

    def test_note1_note_on_x_scheduled_appointment(self):
        n = ClinicalNote.objects.count()
        r = self.y.post(NOTES, self.note_body('X', 'X1', template=self.yf['template'].id), format='json')
        self.assertRefused(r, 'patient', 'appointment')
        self.assertNotIn(self.x['patients']['X1'].last_name, r.content.decode())
        self.assertEqual(ClinicalNote.objects.count(), n)

    def test_note1_own_patient_on_x_appointment(self):
        r = self.y.post(NOTES, self.note_body('Y', 'Y', appointment=self.x['appts']['X'].id), format='json')
        self.assertRefused(r, 'appointment')

    def test_note2_link_own_case_to_x_appointment_without_case(self):
        r = self.y.post(NOTES, self.note_body('Y', 'Y', bare=True, appointment=self.x['bare']['X'].id), format='json')
        self.assertRefused(r, 'appointment')
        self.assertIsNone(Appointment.objects.get(pk=self.x['bare']['X'].pk).patient_case_id)

    def test_note3_move_own_note_to_x(self):
        url = f"{NOTES}{self.yf['note'].id}/"
        for field, value in (('patient', self.x['patients']['X'].id), ('clinic', self.x['main'].id),
                             ('appointment', self.x['appts']['X'].id), ('practitioner', self.x['pracs']['X'].id),
                             ('patient_case', self.x['cases']['X'].id), ('template', self.x['template'].id)):
            with self.subTest(field=field):
                r = self.y.patch(url, {field: value}, format='json')
                self.assertRefused(r, field)
        self.assertEqual(ClinicalNote.objects.filter(pk=self.yf['note'].pk).values().first(), self.y_note_before)


class ForeignIdsTests(NoteCrossCustomerBase):
    """Each foreign id alone inside an otherwise valid Y request; foreign note ids; detail actions."""

    def setUp(self):
        super().setUp()
        self.y = self.api(self.f['Y']['owner'])
        self.x, self.yf = self.f['X'], self.f['Y']
        self.before = self.x_state()

    def tearDown(self):
        self.assertNothingHappened(self.before)

    def test_create_each_foreign_field_alone(self):
        n = ClinicalNote.objects.count()
        for field, value in (('patient', self.x['patients']['X'].id), ('appointment', self.x['appts']['X'].id),
                             ('practitioner', self.x['pracs']['X'].id), ('clinic', self.x['main'].id),
                             ('patient_case', self.x['cases']['X'].id), ('template', self.x['template'].id)):
            with self.subTest(field=field):
                bare_appt = Appointment.objects.create(
                    clinic=self.yf['main'], patient=self.yf['patients']['Y'], practitioner=self.yf['pracs']['Y'],
                    service=self.yf['service'], date=DAY, start_time=datetime.time(18), end_time=datetime.time(19),
                    status='SCHEDULED')
                self.occupancy.reset_mock()   # the fixture booking above broadcasts; the refused note must not
                body = self.note_body('Y', 'Y', bare=True, appointment=bare_appt.id)
                body[field] = value
                r = self.y.post(NOTES, body, format='json')
                self.assertRefused(r, field)
                bare_appt.refresh_from_db()
                self.assertEqual((bare_appt.status, bare_appt.patient_case_id), ('SCHEDULED', None))
        self.assertEqual(ClinicalNote.objects.count(), n)

    def test_x_note_ids_answer_404(self):
        nid = self.x['note'].id
        for method, url, body in (
            ('get', f'{NOTES}{nid}/', None),
            ('patch', f'{NOTES}{nid}/', {'content': {'s6': 'changed'}}),
            ('put', f'{NOTES}{nid}/', self.note_body('Y', 'Y')),
            ('delete', f'{NOTES}{nid}/', None),
            ('post', f'{NOTES}{nid}/archive/', {}),
            ('post', f'{NOTES}{nid}/autosave/', {'content': {'s6': 'changed'}}),
            ('post', f'{NOTES}{nid}/email_note/', {'to': 'nobody@example.invalid'}),
        ):
            with self.subTest(method=method, url=url):
                r = getattr(self.y, method)(url, body, format='json') if body is not None else getattr(self.y, method)(url)
                self.assertEqual(r.status_code, 404)


class MixedRelationshipTests(NoteCrossCustomerBase):
    """Inside one customer, the note's patient, appointment and case must agree."""

    def setUp(self):
        super().setUp()
        self.yf = self.f['Y']
        self.y = self.api(self.yf['owner'])

    def test_patient_of_another_appointment(self):
        n = ClinicalNote.objects.count()
        r = self.y.post(NOTES, self.note_body('Y', 'Y', appointment=self.yf['appts']['Y1'].id), format='json')
        self.assertRefused(r, 'appointment')
        r = self.y.patch(f"{NOTES}{self.yf['note'].id}/", {'appointment': self.yf['appts']['Y1'].id}, format='json')
        self.assertRefused(r, 'appointment')
        self.assertEqual(ClinicalNote.objects.count(), n)
        self.assertEqual(ClinicalNote.objects.get(pk=self.yf['note'].pk).appointment_id, self.yf['appts']['Y'].id)

    def test_case_of_another_patient_is_not_linked_to_the_appointment(self):
        r = self.y.post(NOTES, self.note_body('Y', 'Y', bare=True, patient_case=self.yf['cases']['Y1'].id),
                        format='json')
        self.assertRefused(r, 'patient_case')
        self.assertIsNone(Appointment.objects.get(pk=self.yf['bare']['Y'].pk).patient_case_id)
        self.assertEqual(Appointment.objects.get(pk=self.yf['bare']['Y'].pk).status, 'SCHEDULED')

    def test_failed_validation_after_the_case_check_writes_nothing(self):
        """Before S6 the case was saved onto the appointment inside validate(), so a later validation error left it.
        Here the later error is a finalized note being set back to draft. The Owner wrote this note and finalised it just
        now, so the revision period (client concern 12, 2026-12-29) has not ended and the Owner, as its author, may edit it."""
        note = self.yf['note']
        ClinicalNote.objects.filter(pk=note.pk).update(status='finalized', signed_at=timezone.now())
        r = self.y.patch(f'{NOTES}{note.id}/', {'appointment': self.yf['bare']['Y'].id,
                                                'patient_case': self.yf['cases']['Y'].id, 'status': 'drafted'},
                         format='json')
        self.assertRefused(r, 'status')
        bare = Appointment.objects.get(pk=self.yf['bare']['Y'].pk)
        self.assertEqual((bare.patient_case_id, bare.status), (None, 'SCHEDULED'))
        self.occupancy.assert_not_called()

    def test_editing_other_fields_of_an_older_mismatched_note_still_works(self):
        note = ClinicalNote.objects.create(clinic=self.yf['main'], patient=self.yf['patients']['Y'],
                                           practitioner=self.yf['pracs']['Y'], appointment=self.yf['appts']['Y1'],
                                           patient_case=self.yf['cases']['Y1'], template=self.yf['template'],
                                           date=DAY, created_by=self.yf['owner'])
        r = self.y.patch(f'{NOTES}{note.id}/', {'content': {'s6': 'edited'}}, format='json')
        self.assertEqual(r.status_code, 200, r.data)


class AtomicityTests(NoteCrossCustomerBase):
    """A failure after the first write of a note leaves no note, no case link and no appointment status change."""

    def test_rollback_when_the_version_write_fails(self):
        x = self.f['X']
        client = self.api(x['owner'])
        client.raise_request_exception = False
        n = ClinicalNote.objects.count()
        with mock.patch.object(ClinicalNoteVersion.objects, 'create', side_effect=RuntimeError('synthetic failure')):
            r = client.post(NOTES, self.note_body('X', 'X1', bare=True), format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(ClinicalNote.objects.count(), n)
        bare = Appointment.objects.get(pk=x['bare']['X1'].pk)
        self.assertEqual((bare.patient_case_id, bare.status), (None, 'SCHEDULED'))


class OtherRolesTests(NoteCrossCustomerBase):

    def test_other_roles_refused(self):
        x, y = self.f['X'], self.f['Y']
        before = self.x_state()
        for label, user in (('staff', y['staff']), ('bm', y['bm']), ('practitioner', y['pracs']['Y1'].user)):
            client = self.api(user)
            with self.subTest(role=label, op='note on X appointment'):
                r = client.post(NOTES, self.note_body('X', 'X1', template=y['template'].id), format='json')
                self.assertRefused(r, 'patient', 'appointment')
            with self.subTest(role=label, op='link own case to X appointment'):
                r = client.post(NOTES, self.note_body('Y', 'Y1', bare=True, appointment=x['bare']['X1'].id),
                                format='json')
                self.assertRefused(r, 'appointment')
            with self.subTest(role=label, op='X note id'):
                self.assertEqual(client.patch(f"{NOTES}{x['note'].id}/", {'content': {}}, format='json').status_code,
                                 404)
        self.assertNothingHappened(before)


class OwnerAccessKeptTests(NoteCrossCustomerBase):
    """Owner X keeps notes across the main clinic and every branch; practitioners and staff keep their own."""

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.o = self.api(self.x['owner'])

    def test_note_on_a_branch_appointment_completes_it(self):
        r = self.o.post(NOTES, self.note_body('X', 'X2'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        note = ClinicalNote.objects.get(pk=r.data['id'])
        self.assertEqual((note.clinic_id, note.patient_case_id), (self.x['clinics']['X2'].id, self.x['cases']['X2'].id))
        self.assertEqual(Appointment.objects.get(pk=self.x['appts']['X2'].pk).status, 'COMPLETED')
        self.assertEqual(note.versions.count(), 1)

    def test_note_links_the_case_to_an_appointment_without_one(self):
        r = self.o.post(NOTES, self.note_body('X', 'X1', bare=True), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        bare = Appointment.objects.get(pk=self.x['bare']['X1'].pk)
        self.assertEqual((bare.patient_case_id, bare.status), (self.x['cases']['X1'].id, 'COMPLETED'))

    def test_assign_to_case_edit_and_change_appointment(self):
        """The frontend's "assign to case" (PATCH of patient_case), a content edit, and re-selecting another
        appointment of the same patient."""
        note = self.x['note']
        r = self.o.patch(f'{NOTES}{note.id}/', {'appointment': self.x['bare']['X'].id,
                                                'patient_case': self.x['cases']['X'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Appointment.objects.get(pk=self.x['bare']['X'].pk).patient_case_id, self.x['cases']['X'].id)
        r = self.o.patch(f'{NOTES}{note.id}/', {'content': {'s6': 'edited'}, 'amendment_reason': 'S6'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(ClinicalNote.objects.get(pk=note.pk).version_number, note.version_number + 1)

    def test_system_template_and_branch_clinic(self):
        r = self.o.post(NOTES, self.note_body('X', 'X1', template=self.system_template.id,
                                              clinic=self.x['clinics']['X1'].id), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_branch_roles_write_notes_in_their_customer(self):
        for label, user, key in (('practitioner', self.x['pracs']['X1'].user, 'X1'), ('staff', self.x['staff'], 'X1'),
                                 ('bm', self.x['bm'], 'X1')):
            with self.subTest(role=label):
                appt = Appointment.objects.create(
                    clinic=self.x['clinics'][key], patient=self.x['patients'][key],
                    patient_case=self.x['cases'][key], practitioner=self.x['pracs'][key], service=self.x['service'],
                    date=DAY, start_time=datetime.time(19), end_time=datetime.time(20), status='SCHEDULED')
                r = self.api(user).post(NOTES, self.note_body('X', key, appointment=appt.id), format='json')
                self.assertEqual(r.status_code, 201, r.data)

    def test_patient_of_a_deactivated_branch_keeps_its_notes_writable(self):
        Clinic.objects.filter(pk=self.x['clinics']['X2'].pk).update(is_active=False)
        r = self.o.post(NOTES, self.note_body('X', 'X2'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
