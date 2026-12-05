"""
Phase 0 (2026-12-04): logs must not carry patient or clinical data.

- ScrubSensitiveFilter masks email addresses and phone numbers (and still redacts ?token=) on every handler.
- Specific log lines no longer write names, free text or whole request payloads.
- A static guard keeps the removed patterns from coming back.
"""
import contextlib
import io
import logging
import re
from datetime import date
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics.models import Clinic
from apps.common.log_filters import ScrubSensitiveFilter
from apps.patients.models import Patient

NAME_FIRST, NAME_LAST = 'Zephyrine', 'Quillfeather'
PHONE = '+639998887766'


@contextlib.contextmanager
def captured_logs_and_stdout():
    """Raw log messages (before handler filters) from the app and Django loggers, plus stdout."""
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


def filtered(msg, args=None):
    record = logging.LogRecord('apps.test', logging.INFO, __file__, 1, msg, args, None)
    ScrubSensitiveFilter().filter(record)
    return record.getMessage()


class ScrubSensitiveFilterTest(TestCase):
    def test_masks_emails_and_phone_numbers_in_message_and_arguments(self):
        self.assertEqual(filtered('Reset email failed for jane.doe@clinic.example.com'),
                         'Reset email failed for j***@clinic.example.com')
        self.assertEqual(filtered('SMS sent to %s sid=%s', ('+639171234567', 'SM1')), 'SMS sent to +*********567 sid=SM1')
        self.assertEqual(filtered('No patient for %(phone)s', ({'phone': '09171234567'},)), 'No patient for ********567')

    def test_keeps_ids_dates_amounts_and_still_redacts_tokens(self):
        plain = 'invoice #INV-2026-000123 patient 12345678901 total 1500.00 at 2026-12-04T08:12:19+08:00'
        self.assertEqual(filtered(plain), plain)
        self.assertEqual(filtered('GET /ws/x/?token=abc.def.ghi&y=1'), 'GET /ws/x/?token=[REDACTED]&y=1')

    def test_every_configured_handler_uses_the_filter(self):
        handlers = settings.LOGGING['handlers']
        self.assertTrue(handlers)
        for name, handler in handlers.items():
            self.assertIn('scrub_sensitive', handler.get('filters', []), name)


class LogSitePrivacyTest(TestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Log Clinic')
        self.owner = User.objects.create_user(email='owner@log.test', password='x', first_name='Olga', last_name='Owner',
                                              clinic=self.clinic, clinic_branch=self.clinic, role='OWNER', phone='+639171111111')
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def assert_absent(self, text, *secrets):
        for secret in secrets:
            self.assertNotIn(secret, text, f'{secret!r} reached the logs or stdout')

    def test_patient_matching_logs_ids_not_names(self):
        from apps.patients.services.matching_service import PatientMatchingService
        existing = Patient.objects.create(first_name=NAME_FIRST, last_name=NAME_LAST, date_of_birth=date(1990, 1, 1),
                                          phone=PHONE, clinic=self.clinic)
        with captured_logs_and_stdout() as (messages, out):
            result = PatientMatchingService.match_patient(NAME_FIRST, NAME_LAST, date(1990, 1, 1), PHONE, self.clinic)
        self.assertEqual(result.existing_patient, existing)
        # The service lowercases names before matching, so compare without case.
        self.assert_absent(('\n'.join(messages) + out.getvalue()).lower(), NAME_FIRST.lower(), NAME_LAST.lower())

    @override_settings(TWILIO_AUTH_TOKEN='')
    def test_sms_reply_webhook_does_not_log_the_reply_text(self):
        with captured_logs_and_stdout() as (messages, out):
            response = self.client.post('/api/sms/reply-webhook/', {'From': PHONE, 'Body': 'my knee still hurts', 'To': '+15550000000'})
        self.assertEqual(response.status_code, 200)
        self.assert_absent('\n'.join(messages) + out.getvalue(), 'KNEE', 'knee')

    def test_profile_update_does_not_log_names_or_phone(self):
        # The profile form sends multipart (it may carry an avatar); JSON is the other supported path.
        for fmt in ('multipart', 'json'):
            with self.subTest(fmt=fmt), captured_logs_and_stdout() as (messages, out):
                response = self.client.patch('/api/users/me/', {'first_name': NAME_FIRST, 'last_name': NAME_LAST, 'phone': PHONE},
                                             format=fmt)
                self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
                self.owner.refresh_from_db()
                self.assertEqual((self.owner.first_name, self.owner.phone), (NAME_FIRST, PHONE))
                self.assert_absent('\n'.join(messages) + out.getvalue(), NAME_FIRST, NAME_LAST, PHONE)

    def test_creating_a_user_does_not_log_the_payload(self):
        with captured_logs_and_stdout() as (messages, out):
            response = self.client.post('/api/users/', {
                'email': 'new.staff@log.test', 'first_name': NAME_FIRST, 'last_name': NAME_LAST, 'role': 'STAFF', 'roles': ['STAFF'],
                'phone': PHONE, 'clinic_branch': self.clinic.id}, format='json')
        self.assertEqual(response.status_code, 201, getattr(response, 'data', None))
        self.assert_absent('\n'.join(messages) + out.getvalue(), NAME_FIRST, NAME_LAST, PHONE, 'Incoming Payload')

    def test_invalid_consent_document_logs_field_names_only(self):
        patient = Patient.objects.create(first_name='Pia', last_name='Patient', date_of_birth=date(1990, 1, 1), clinic=self.clinic,
                                         home_branch=self.clinic)
        with captured_logs_and_stdout() as (messages, out):
            response = self.client.post(f'/api/patients/{patient.id}/create_consent_document/', {'type': NAME_FIRST}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(out.getvalue(), '')
        self.assert_absent('\n'.join(messages), NAME_FIRST)


class LoggingHygieneGuardTest(TestCase):
    """Static guard: the patterns removed in Phase 0 must not come back in application code."""

    FORBIDDEN = [
        (re.compile(r'logger\.\w+\(.*request\.data\s*[}),]'), 'logging a whole request payload'),
        (re.compile(r'logger\.\w+\(.*\{representation\}'), 'logging a serialized response'),
        (re.compile(r'logger\.\w+\(.*encrypted_content\s*[}=]'), 'logging encrypted clinical content'),
        (re.compile(r'logger\.\w+\(.*html_content\['), 'logging document HTML'),
        (re.compile(r'logger\.\w+\(.*\{first_name\} \{last_name\}'), 'logging a patient name'),
    ]
    NO_PRINT = ['clinical_templates/views.py', 'clinical_templates/serializers.py', 'patients/views.py', 'accounts/views.py']

    def app_sources(self):
        root = Path(settings.BASE_DIR) / 'apps'
        for path in root.rglob('*.py'):
            rel = path.relative_to(root).as_posix()
            if '/migrations/' in rel or '/management/' in rel or Path(rel).name.startswith('test'):
                continue
            yield rel, path.read_text(encoding='utf-8')

    def test_no_forbidden_logging_patterns(self):
        problems = []
        for rel, text in self.app_sources():
            for number, line in enumerate(text.splitlines(), 1):
                for pattern, why in self.FORBIDDEN:
                    if pattern.search(line):
                        problems.append(f'{rel}:{number} {why}')
        self.assertEqual(problems, [])

    def test_no_print_in_request_code_that_handled_patient_data(self):
        sources = dict(self.app_sources())
        problems = [f'{rel}:{n}' for rel in self.NO_PRINT for n, line in enumerate(sources[rel].splitlines(), 1)
                    if re.match(r'\s*print\(', line)]
        self.assertEqual(problems, [])
