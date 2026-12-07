"""R-30 (SEC-27): no write may reach another customer's clinic family. Clients side: patient registration, moving a
patient, cases, and patient merge.

Two unrelated customers with synthetic data: X (main X, branches X1 and X2) and Y (main Y, branch Y1), each with an
Owner, a Staff user at the first branch, a Branch Manager of the first branch and a practitioner per clinic.
Requests use real SimpleJWT access tokens. The welcome email is patched and counted.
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
from apps.clinics.models import Clinic, Practitioner
from apps.patients.models import Patient, PatientCase
from apps.subscriptions.models import Subscription

WELCOME = 'apps.common.email_utils.send_new_client_welcome_email'


class PatientWriteBase(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('X1', 'X2')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'R30P Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {fam: main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'R30P Synthetic Branch {b}', is_main_branch=False,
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
            pracs, patients, cases = {}, {}, {}
            for key, clinic in clinics.items():
                pu = cls._user(f'pract-{key}', 'PRACTITIONER', main, clinic)
                pracs[key] = Practitioner.objects.create(user=pu, clinic=clinic, license_number='SYN',
                                                         specialization='Syn', consultation_fee=Decimal('1'))
                patients[key] = Patient.objects.create(
                    clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name=f'Person{key}',
                    date_of_birth='1990-01-01', gender='O', email=f'r30p-patient-{key.lower()}@example.invalid',
                    phone='+639170000000')
                cases[key] = PatientCase.objects.create(patient=patients[key], title=f'R30P-{key}')
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, staff=staff, bm=bm, pracs=pracs,
                              patients=patients, cases=cases)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'r30p-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        mail.outbox = []
        self.welcome = mock.patch(WELCOME).start()
        self.addCleanup(mock.patch.stopall)

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def new_patient(self, clinic, **extra):
        data = {'clinic': clinic.id, 'first_name': 'Synthetic', 'last_name': f'New{secrets.token_hex(3)}',
                'date_of_birth': '1991-02-03', 'gender': 'O', 'phone': '+639171234567',
                'email': f'r30p-new-{secrets.token_hex(3)}@example.invalid'}
        data.update(extra)
        return data

    def assertRefused(self, response, *fields):
        self.assertEqual(response.status_code, 400, getattr(response, 'data', None))
        for field in fields:
            self.assertIn(field, response.data)

    def x_counts(self):
        x = self.f['X']
        return (Patient.objects.filter(clinic__in=x['clinics'].values()).count(),
                PatientCase.objects.filter(patient__clinic__in=x['clinics'].values()).count())


class OriginalExploitsTests(PatientWriteBase):
    """C-W6 to C-W8 from the 2026-12-08 audit, as Owner Y."""

    def test_c_w6_register_a_patient_in_another_family(self):
        before = self.x_counts()
        r = self.api(self.f['Y']['owner']).post('/api/patients/', self.new_patient(self.f['X']['main']), format='json')
        self.assertRefused(r, 'clinic')
        self.assertEqual(self.x_counts(), before)
        self.welcome.assert_not_called()
        self.assertEqual(mail.outbox, [])

    def test_c_w7_move_own_patient_into_another_family(self):
        y_patient = self.f['Y']['patients']['Y']
        owner_y = self.api(self.f['Y']['owner'])
        r = owner_y.patch(f'/api/patients/{y_patient.id}/', {'clinic': self.f['X']['main'].id}, format='json')
        self.assertRefused(r, 'clinic')
        r = owner_y.patch(f'/api/patients/{y_patient.id}/', {'home_branch': self.f['X']['clinics']['X1'].id},
                          format='json')
        self.assertRefused(r, 'home_branch')
        y_patient.refresh_from_db()
        self.assertEqual((y_patient.clinic_id, y_patient.home_branch_id), (self.f['Y']['main'].id, self.f['Y']['main'].id))

    def test_c_w8_open_a_case_on_another_familys_patient(self):
        before = self.x_counts()
        r = self.api(self.f['Y']['owner']).post('/api/patient-cases/', {
            'patient': self.f['X']['patients']['X1'].id, 'title': 'R30P foreign case'}, format='json')
        self.assertRefused(r, 'patient')
        self.assertEqual(self.x_counts(), before)


class RelatedObjectTests(PatientWriteBase):

    def test_register_with_foreign_home_branch_is_refused(self):
        y = self.f['Y']
        r = self.api(y['owner']).post('/api/patients/', self.new_patient(
            y['main'], home_branch=self.f['X']['clinics']['X2'].id), format='json')
        self.assertRefused(r, 'home_branch')
        self.assertFalse(Patient.objects.filter(home_branch__in=self.f['X']['clinics'].values(),
                                                clinic__in=y['clinics'].values()).exists())
        self.welcome.assert_not_called()

    def test_case_with_foreign_practitioner_or_moved_to_foreign_patient_is_refused(self):
        x = self.f['X']
        y = self.f['Y']
        owner_y = self.api(y['owner'])
        r = owner_y.post('/api/patient-cases/', {'patient': y['patients']['Y'].id, 'title': 'R30P',
                                                 'primary_practitioner': x['pracs']['X'].id}, format='json')
        self.assertRefused(r, 'primary_practitioner')
        y_case = y['cases']['Y']
        r = owner_y.patch(f'/api/patient-cases/{y_case.id}/', {'patient': x['patients']['X'].id}, format='json')
        self.assertRefused(r, 'patient')
        y_case.refresh_from_db()
        self.assertEqual(y_case.patient_id, y['patients']['Y'].id)

    def test_foreign_patient_and_case_ids_cannot_be_changed(self):
        x = self.f['X']
        owner_y = self.api(self.f['Y']['owner'])
        r = owner_y.patch(f"/api/patients/{x['patients']['X'].id}/", {'first_name': 'Changed'}, format='json')
        self.assertEqual(r.status_code, 404)
        r = owner_y.patch(f"/api/patient-cases/{x['cases']['X'].id}/", {'title': 'Changed'}, format='json')
        self.assertEqual(r.status_code, 404)
        x['patients']['X'].refresh_from_db()
        x['cases']['X'].refresh_from_db()
        self.assertEqual((x['patients']['X'].first_name, x['cases']['X'].title), ('Synthetic', 'R30P-X'))

    def test_other_roles_of_y_cannot_write_into_x(self):
        y = self.f['Y']
        x = self.f['X']
        before = self.x_counts()
        for label, user in (('staff', y['staff']), ('bm', y['bm']), ('practitioner', y['pracs']['Y'].user)):
            with self.subTest(role=label):
                client = self.api(user)
                self.assertRefused(client.post('/api/patients/', self.new_patient(x['clinics']['X1']),
                                               format='json'), 'clinic')
                self.assertRefused(client.post('/api/patient-cases/', {'patient': x['patients']['X1'].id,
                                                                      'title': 'R30P'}, format='json'), 'patient')
        self.assertEqual(self.x_counts(), before)
        self.welcome.assert_not_called()


class MergeTests(PatientWriteBase):
    """Patient merge checked that both patients share a customer, but not that it is the caller's."""

    def test_another_customer_cannot_preview_or_merge_its_patients(self):
        x = self.f['X']
        dup = x['patients']['X1']
        owner_y = self.api(self.f['Y']['owner'])
        body = {'primary_patient_id': x['patients']['X'].id, 'duplicate_patient_id': dup.id}
        r = owner_y.post('/api/merge/preview/', body, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertNotIn('cases', r.data)
        r = owner_y.post('/api/merge/execute/', body, format='json')
        self.assertEqual(r.status_code, 400)
        dup.refresh_from_db()
        self.assertFalse(dup.is_merged)
        self.assertEqual(PatientCase.objects.get(pk=x['cases']['X1'].pk).patient_id, dup.id)

    def test_mixed_customer_pair_is_refused(self):
        y = self.f['Y']
        r = self.api(y['owner']).post('/api/merge/execute/', {
            'primary_patient_id': y['patients']['Y'].id, 'duplicate_patient_id': self.f['X']['patients']['X'].id},
            format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Patient.objects.get(pk=self.f['X']['patients']['X'].pk).is_merged)

    def test_owner_merges_across_own_branches(self):
        x = self.f['X']
        dup = x['patients']['X2']
        body = {'primary_patient_id': x['patients']['X'].id, 'duplicate_patient_id': dup.id}
        owner = self.api(x['owner'])
        r = owner.post('/api/merge/preview/', body, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['cases'], 1)
        r = owner.post('/api/merge/execute/', body, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        dup.refresh_from_db()
        self.assertTrue(dup.is_merged)


class OwnerFamilyAccessTests(PatientWriteBase):
    """Owner X keeps full access to the main clinic and every branch."""

    def test_owner_registers_at_main_and_every_branch(self):
        x = self.f['X']
        owner = self.api(x['owner'])
        for key, clinic in x['clinics'].items():
            with self.subTest(clinic=key):
                r = owner.post('/api/patients/', self.new_patient(x['main'], home_branch=clinic.id), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                self.assertEqual(r.data['home_branch'], clinic.id)
        self.assertEqual(self.welcome.call_count, 3)

    def test_owner_moves_a_patient_between_own_clinics(self):
        x = self.f['X']
        patient = x['patients']['X1']
        r = self.api(x['owner']).patch(f'/api/patients/{patient.id}/', {
            'clinic': x['clinics']['X2'].id, 'home_branch': x['clinics']['X2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        patient.refresh_from_db()
        self.assertEqual((patient.clinic_id, patient.home_branch_id), (x['clinics']['X2'].id, x['clinics']['X2'].id))

    def test_owner_opens_cases_with_practitioners_of_other_branches(self):
        x = self.f['X']
        owner = self.api(x['owner'])
        for key in x['clinics']:
            with self.subTest(clinic=key):
                r = owner.post('/api/patient-cases/', {'patient': x['patients'][key].id, 'title': f'R30P {key}',
                                                       'primary_practitioner': x['pracs']['X2'].id}, format='json')
                self.assertEqual(r.status_code, 201, r.data)
        r = owner.patch(f"/api/patient-cases/{x['cases']['X'].id}/", {'primary_practitioner': x['pracs']['X1'].id},
                        format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_other_roles_keep_their_own_writes(self):
        x = self.f['X']
        for label, user, key in (('staff', x['staff'], 'X1'), ('bm', x['bm'], 'X1'),
                                 ('practitioner', x['pracs']['X2'].user, 'X2')):
            with self.subTest(role=label):
                client = self.api(user)
                r = client.post('/api/patients/', self.new_patient(x['main']), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                r = client.post('/api/patient-cases/', {'patient': x['patients'][key].id, 'title': 'R30P'},
                                format='json')
                self.assertEqual(r.status_code, 201, r.data)

    def test_import_still_saves_into_the_callers_clinic(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        x = self.f['X']
        csv = ('First Name,Last Name,Date of Birth,Gender,Phone Number,Email Address\n'
               'Synthetic,Imported,1992-03-04,O,+639179876543,r30p-import@example.invalid\n').encode()
        r = self.api(x['owner']).post('/api/patients/import/',
                                      {'file': SimpleUploadedFile('r30p.csv', csv, content_type='text/csv')},
                                      format='multipart')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(Patient.objects.filter(last_name='Imported', clinic=x['main']).exists())
