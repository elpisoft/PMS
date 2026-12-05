"""
Phase 0 (2026-12-04): clinical notes are never written to the logs or stdout, and the note list no longer runs an
extra COUNT query. The API still returns the decrypted content to the user who may read it.
"""
import contextlib
import io
import logging

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalTemplate
from apps.clinics.models import Clinic, Practitioner
from apps.patients.models import Patient, PatientCase

MARKER = 'SENSITIVE-CLINICAL-MARKER-7731'
CHART = 'data:image/png;base64,iVBORw0KGgoPRIVATECHART'
NOTES = '/api/clinical-templates/notes/'


@contextlib.contextmanager
def captured_logs_and_stdout():
    """Every log message from the app and Django loggers, plus stdout, while the block runs."""
    messages = []

    class Collect(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())

    handler = Collect(level=logging.DEBUG)
    apps_logger, django_logger = logging.getLogger('apps'), logging.getLogger('django')
    old_level = apps_logger.level
    apps_logger.addHandler(handler); django_logger.addHandler(handler)
    apps_logger.setLevel(logging.DEBUG)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            yield messages, out
    finally:
        apps_logger.removeHandler(handler); django_logger.removeHandler(handler)
        apps_logger.setLevel(old_level)


class ClinicalNotePrivacyTest(APITestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Privacy Clinic')
        self.owner = User.objects.create_user(email='owner@privacy.test', password='x', first_name='Olga', last_name='Owner',
                                              clinic=self.clinic, role='OWNER', phone='+639171234567')
        prac_user = User.objects.create_user(email='dr@privacy.test', password='x', first_name='Dan', last_name='Doctor',
                                             clinic=self.clinic, role='PRACTITIONER')
        self.practitioner = Practitioner.objects.create(user=prac_user, clinic=self.clinic)
        self.patient = Patient.objects.create(first_name='Pia', last_name='Patient', date_of_birth='1990-01-01', clinic=self.clinic)
        self.case = PatientCase.objects.create(patient=self.patient, title='Knee')
        self.appointment = Appointment.objects.create(patient=self.patient, clinic=self.clinic, practitioner=self.practitioner,
                                                      patient_case=self.case, date='2026-01-01', start_time='10:00:00', end_time='11:00:00')
        self.template = ClinicalTemplate.objects.create(name='SOAP', clinic=self.clinic, created_by=self.owner, is_active=True,
                                                        structure={'sections': []})
        self.client.force_authenticate(user=self.owner)

    def create_note(self):
        response = self.client.post(NOTES, {
            'patient': self.patient.id, 'template': self.template.id, 'date': '2026-01-01', 'appointment': self.appointment.id,
            'patient_case': self.case.id, 'content': {'subjective': MARKER, 'body_chart': CHART},
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response.data['id']

    def test_writing_and_reading_a_note_logs_and_prints_nothing_from_it(self):
        with captured_logs_and_stdout() as (messages, out):
            note_id = self.create_note()
            listed = self.client.get(NOTES, {'patient': self.patient.id})
            detail = self.client.get(f'{NOTES}{note_id}/')
            updated = self.client.patch(f'{NOTES}{note_id}/', {'content': {'subjective': MARKER + '-v2', 'body_chart': CHART}},
                                        format='json')
        self.assertEqual((listed.status_code, detail.status_code, updated.status_code), (200, 200, 200), updated.data)
        logged = '\n'.join(messages) + out.getvalue()
        for secret in (MARKER, 'data:image', 'decrypted_content', 'encrypted_content', 'Request.data', '+639171234567'):
            self.assertNotIn(secret, logged, f'{secret!r} reached the logs or stdout')
        self.assertNotIn('[ClinicalNote', out.getvalue())
        # Behaviour unchanged: the reader still gets the decrypted content.
        self.assertEqual(detail.data['decrypted_content']['subjective'], MARKER)
        self.assertEqual(updated.data['decrypted_content']['subjective'], MARKER + '-v2')

    def test_note_list_runs_only_the_pagination_count(self):
        self.create_note()
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(NOTES, {'patient': self.patient.id})
        self.assertEqual(response.status_code, 200)
        counts = [q['sql'] for q in ctx.captured_queries if q['sql'].lstrip().upper().startswith('SELECT COUNT(')]
        self.assertEqual(len(counts), 1, counts)
