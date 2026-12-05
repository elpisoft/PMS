"""
Phase 0 (2026-12-04): GET /api/patients/{id}/activity_timeline/ used to fail on every call. It now returns notes,
letters, documents and case session changes, newest first, without deleted records, and a branch-restricted user
sees only items recorded in their own branches (the clinical note list's rule).
"""
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalTemplate
from apps.clinics.models import Clinic, Practitioner
from apps.letters.models import Letter
from apps.patients.models import Patient, PatientCase, PatientCaseSessionLog
from apps.records.models import CaseDocument


class ActivityTimelineTest(TestCase):
    def setUp(self):
        self.main = Clinic.objects.create(name='Main')
        self.branch = Clinic.objects.create(name='Branch', parent_clinic=self.main, is_main_branch=False)
        self.owner = User.objects.create_user(email='owner@timeline.test', password='x', first_name='Olga', last_name='Owner',
                                              clinic=self.main, clinic_branch=self.main, role='OWNER')
        self.prac = User.objects.create_user(email='dr@timeline.test', password='x', first_name='Dan', last_name='Doctor',
                                             clinic=self.main, clinic_branch=self.branch, role='PRACTITIONER')
        UserBranchAccess.objects.create(user=self.prac, branch=self.branch, is_active=True)
        self.patient = Patient.objects.create(first_name='Pia', last_name='Patient', date_of_birth=date(1990, 1, 1),
                                              clinic=self.main, home_branch=self.branch)
        self.case = PatientCase.objects.create(patient=self.patient, title='Knee')
        template = ClinicalTemplate.objects.create(name='SOAP', clinic=self.main, created_by=self.owner, is_active=True,
                                                   structure={'sections': []})
        practitioner = Practitioner.objects.create(user=self.prac, clinic=self.branch)

        def note(clinic, case=None, **extra):
            appointment = Appointment.objects.create(patient=self.patient, clinic=clinic, practitioner=practitioner, patient_case=case,
                                                     date=date(2026, 1, 1), start_time='10:00:00', end_time='11:00:00')
            return ClinicalNote.objects.create(patient=self.patient, template=template, date=date(2026, 1, 1), created_by=self.owner,
                                               clinic=clinic, patient_case=case, appointment=appointment, practitioner=practitioner, **extra)

        self.note_branch = note(self.branch, self.case, status='finalized')
        self.note_main = note(self.main, self.case)
        self.note_deleted = note(self.branch, self.case, is_deleted=True)
        self.note_no_case = note(self.branch)
        self.letter = Letter.objects.create(patient=self.patient, clinic=self.branch, patient_case=self.case, subject='Referral')
        self.document = CaseDocument.objects.create(patient=self.patient, clinic=self.branch, patient_case=self.case,
                                                    title='X-ray', file='case_documents/xray.pdf', file_name='xray.pdf')
        self.log = PatientCaseSessionLog.objects.create(patient_case=self.case, user=self.owner, action='ADDED_SESSIONS', amount=3)
        self.client = APIClient()

    def timeline(self, user, **params):
        self.client.force_authenticate(user)
        return self.client.get(f'/api/patients/{self.patient.id}/activity_timeline/', params)

    def test_owner_gets_every_kind_of_activity_newest_first(self):
        response = self.timeline(self.owner)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        ids = [item['id'] for item in response.data]
        self.assertEqual(set(ids), {f'note_{self.note_branch.id}', f'note_{self.note_main.id}', f'note_{self.note_no_case.id}',
                                    f'letter_{self.letter.id}', f'doc_{self.document.id}', f'log_{self.log.id}'})
        self.assertNotIn(f'note_{self.note_deleted.id}', ids)
        dates = [item['date'] for item in response.data]
        self.assertEqual(dates, sorted(dates, reverse=True))
        by_id = {item['id']: item for item in response.data}
        finalized = by_id[f'note_{self.note_branch.id}']
        self.assertEqual((finalized['type'], finalized['metadata']['is_locked'], finalized['description']),
                         ('NOTE', True, 'Note locked by Olga Owner'))
        self.assertFalse(by_id[f'note_{self.note_main.id}']['metadata']['is_locked'])
        self.assertEqual(by_id[f'letter_{self.letter.id}']['title'], 'Referral')
        self.assertEqual(by_id[f'doc_{self.document.id}']['metadata']['file_name'], 'xray.pdf')
        log = by_id[f'log_{self.log.id}']
        self.assertEqual((log['description'], log['metadata']['recorded_by']), ('Added 3 approved sessions', 'Olga Owner'))

    def test_case_filter(self):
        response = self.timeline(self.owner, case_id=self.case.id)
        self.assertEqual(response.status_code, 200)
        ids = {item['id'] for item in response.data}
        self.assertNotIn(f'note_{self.note_no_case.id}', ids)
        self.assertTrue({item['case_id'] for item in response.data} <= {self.case.id})

    def test_invalid_case_id_is_a_bad_request_not_a_crash(self):
        self.assertEqual(self.timeline(self.owner, case_id='abc').status_code, 400)

    def test_branch_restricted_user_sees_only_their_branch(self):
        response = self.timeline(self.prac)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        ids = {item['id'] for item in response.data}
        self.assertIn(f'note_{self.note_branch.id}', ids)
        self.assertNotIn(f'note_{self.note_main.id}', ids)

    def test_other_clinic_group_cannot_see_the_patient(self):
        other = Clinic.objects.create(name='Elsewhere')
        stranger = User.objects.create_user(email='x@elsewhere.test', password='x', clinic=other, clinic_branch=other, role='OWNER')
        self.assertEqual(self.timeline(stranger).status_code, 404)
