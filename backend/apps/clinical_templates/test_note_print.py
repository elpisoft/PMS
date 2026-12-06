"""
Clinical note printing: print URL token remediation, Release 1 (2026-12-05).

Chunk 0: `print_note` no longer fails for notes whose template is neither "General SOAP" nor a system template
         (it read `note.template_name`, which does not exist), nor for template-less notes holding non-text lists.
Chunk 1: characterisation of authentication and access rules, so the preview change cannot weaken them. Release 1
         keeps the legacy `?token=` on `print_note_html` for the previous frontend; Release 2 removes it and must
         invert `test_legacy_query_token_still_accepted_in_release_1`.
Chunks 2-3: response hardening (no caching, no referrer, a restrictive CSP in the header and, for the app's sandboxed
         preview, in a <meta> tag) and an absolute default body chart address.

All fixtures are synthetic: no real names, contacts, clinical text or tokens.
"""
import logging
import time
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalTemplate
from apps.clinics.models import Clinic, Practitioner
from apps.common.test_print_security import PrintResponseAssertions, csp_directives
from apps.patients.models import Patient, PatientCase

DRAWN_CHART = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='
DEFAULT_CHART_PATH = '/static/charts/body-chart.webp'

SOAP_STRUCTURE = {'sections': [
    {'title': 'Subjective', 'fields': [{'id': 'subjective', 'type': 'textarea', 'label': 'Subjective'}]},
    {'title': 'Body chart', 'fields': [{'id': 'body_chart', 'type': 'chart', 'label': 'Body Chart'}]},
    {'title': 'Plan', 'fields': [
        {'id': 'diagnosis_analysis', 'type': 'textarea', 'label': 'Diagnosis / Analysis'},
        {'id': 'treatment', 'type': 'textarea', 'label': 'Treatment'},
    ]},
]}
CUSTOM_STRUCTURE = {'sections': [
    {'title': 'Knee findings', 'fields': [
        {'id': 'swelling', 'type': 'select', 'label': 'Swelling'},
        {'id': 'special_tests', 'type': 'checkbox_group', 'label': 'Special tests'},
        {'id': 'knee_chart', 'type': 'chart', 'label': 'Knee chart'},
        {'id': 'not_filled', 'type': 'text', 'label': 'Not filled'},
    ]},
]}


class NotePrintFixtures:
    """Clinic group X (main clinic and branch B) and clinic group Y, with branch-limited staff."""

    def make_fixtures(self):
        self.main = Clinic.objects.create(name='Print Main')
        self.branch_b = Clinic.objects.create(name='Print Branch B', parent_clinic=self.main, is_main_branch=False)
        self.group_y = Clinic.objects.create(name='Other Group')

        def user(email, role, clinic, branch, first, last, access=None):
            u = User.objects.create_user(email=email, password='x', first_name=first, last_name=last,
                                         clinic=clinic, clinic_branch=branch, role=role)
            if access:
                UserBranchAccess.objects.create(user=u, branch=access, is_active=True)
            return u

        self.owner = user('owner@print.test', 'OWNER', self.main, self.main, 'Olive', 'Owner')
        self.prac_main = user('dr.main@print.test', 'PRACTITIONER', self.main, self.main, 'Mara', 'Main', access=self.main)
        self.prac_main_2 = user('dr.main2@print.test', 'PRACTITIONER', self.main, self.main, 'Milo', 'Second', access=self.main)
        self.prac_b = user('dr.b@print.test', 'PRACTITIONER', self.main, self.branch_b, 'Bea', 'Branch', access=self.branch_b)
        self.manager_b = user('mgr.b@print.test', 'BRANCH_MANAGER', self.main, self.branch_b, 'Ben', 'Manager', access=self.branch_b)
        self.owner_y = user('owner.y@print.test', 'OWNER', self.group_y, self.group_y, 'Yara', 'Other')
        self.prac_y = user('dr.y@print.test', 'PRACTITIONER', self.group_y, self.group_y, 'Yul', 'Doctor', access=self.group_y)

        self.practitioner = Practitioner.objects.create(user=self.prac_main, clinic=self.main)
        self.practitioner_2 = Practitioner.objects.create(user=self.prac_main_2, clinic=self.main)
        self.practitioner_b = Practitioner.objects.create(user=self.prac_b, clinic=self.branch_b)
        self.practitioner_y = Practitioner.objects.create(user=self.prac_y, clinic=self.group_y)

        self.patient = Patient.objects.create(first_name='Paz', last_name='Sample', date_of_birth=date(1990, 1, 1),
                                              clinic=self.main, home_branch=self.main)
        self.patient_y = Patient.objects.create(first_name='Yen', last_name='Sample', date_of_birth=date(1991, 2, 2),
                                                clinic=self.group_y)

        self.soap = ClinicalTemplate.objects.create(name='General SOAP', clinic=self.main, created_by=self.owner,
                                                    is_active=True, structure=SOAP_STRUCTURE, category='SOAP')
        self.system = ClinicalTemplate.objects.create(name='Print Test System Note', clinic=None, is_system_template=True,
                                                      is_active=True, structure=SOAP_STRUCTURE, category='SOAP')
        self.custom = ClinicalTemplate.objects.create(name='Knee Assessment', clinic=self.main, created_by=self.owner,
                                                      is_active=True, structure=CUSTOM_STRUCTURE, category='CUSTOM')
        self.soap_y = ClinicalTemplate.objects.create(name='General SOAP', clinic=self.group_y, created_by=self.owner_y,
                                                      is_active=True, structure=SOAP_STRUCTURE, category='SOAP')

    def make_note(self, template, content, *, clinic=None, patient=None, practitioner=None, created_by='owner', **extra):
        clinic = clinic or self.main
        patient = patient or self.patient
        practitioner = practitioner or self.practitioner
        appointment = Appointment.objects.create(patient=patient, clinic=clinic, practitioner=practitioner,
                                                 date=date(2026, 3, 2), start_time='10:00:00', end_time='11:00:00')
        creator = self.owner if created_by == 'owner' else created_by
        note = ClinicalNote(patient=patient, template=template, date=date(2026, 3, 2), created_by=creator, clinic=clinic,
                            appointment=appointment, practitioner=practitioner, **extra)
        note.set_content(content)
        note.save()
        return note


def field_map(data):
    """{field id: field dict} across all printed sections."""
    return {f.get('id', f.get('label')): f for s in data['sections'] for f in s['fields']}


class NotePrintTemplateTypesTest(NotePrintFixtures, TestCase):
    """Chunk 0: every template type prints, with the same content rules as before for the types that worked."""

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def print_json(self, note):
        response = self.client.get(f'/api/clinical-templates/notes/{note.id}/print_note/')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        return response.data

    def print_html(self, note):
        response = self.client.get(f'/api/clinical-templates/notes/{note.id}/print_note_html/')
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_general_soap_note(self):
        note = self.make_note(self.soap, {'subjective': 'Knee pain on stairs', 'diagnosis_analysis': 'Patellofemoral pain',
                                          'treatment': 'Hidden in General SOAP prints'})
        data = self.print_json(note)
        fields = field_map(data)
        self.assertTrue(data['is_general_soap'])
        self.assertEqual(data['template_name'], 'General SOAP')
        self.assertEqual(fields['subjective']['value'], 'Knee pain on stairs')
        self.assertEqual(fields['assessment']['label'], 'Assessment')  # Diagnosis / Analysis shown as Assessment
        self.assertEqual(fields['assessment']['value'], 'Patellofemoral pain')
        self.assertNotIn('treatment', fields)
        self.assertTrue(fields['body_chart']['image'].endswith(DEFAULT_CHART_PATH))  # undrawn chart: default image
        self.assertIn('Knee pain on stairs', self.print_html(note))

    def test_system_template_note(self):
        note = self.make_note(self.system, {'subjective': 'Neck stiffness', 'body_chart': DRAWN_CHART})
        data = self.print_json(note)
        self.assertTrue(data['is_general_soap'])
        self.assertEqual(field_map(data)['body_chart']['image'], DRAWN_CHART)  # a drawn chart is printed as drawn
        self.assertIn('Neck stiffness', self.print_html(note))

    def test_custom_template_note(self):
        """Used to return 500 (note.template_name)."""
        note = self.make_note(self.custom, {'swelling': 'Mild', 'special_tests': ['Lachman', 'McMurray'],
                                            'knee_chart': DRAWN_CHART})
        data = self.print_json(note)
        fields = field_map(data)
        self.assertFalse(data['is_general_soap'])
        self.assertEqual(data['template_name'], 'Knee Assessment')
        self.assertEqual(fields['swelling']['value'], 'Mild')
        self.assertEqual(fields['special_tests']['value'], 'Lachman, McMurray')
        self.assertEqual(fields['knee_chart']['image'], DRAWN_CHART)
        self.assertNotIn('not_filled', fields)  # existing rule: empty fields are left out of custom-template prints
        html = self.print_html(note)
        self.assertIn('Knee findings', html)
        self.assertIn('Lachman, McMurray', html)

    def test_custom_template_note_without_drawn_chart(self):
        note = self.make_note(self.custom, {'swelling': 'None'})
        fields = field_map(self.print_json(note))
        self.assertNotIn('knee_chart', fields)  # existing rule: no default image outside General SOAP
        self.assertEqual(fields['swelling']['value'], 'None')

    def test_note_whose_template_was_deleted(self):
        """The template link is SET_NULL on delete: the raw content is printed instead of failing."""
        note = self.make_note(self.custom, {'swelling': 'Moderate', 'scores': [3, 5]})
        self.custom.delete()
        note.refresh_from_db()
        self.assertIsNone(note.template)
        data = self.print_json(note)
        self.assertFalse(data['is_general_soap'])
        self.assertEqual(data['template_name'], 'Clinical Note')
        values = {f['label']: f['value'] for f in data['sections'][0]['fields']}
        self.assertEqual(values['Swelling'], 'Moderate')
        self.assertEqual(values['Scores'], '3, 5')  # used to raise TypeError (joining numbers)
        self.assertIn('Moderate', self.print_html(note))

    def test_content_outside_the_template_is_still_printed(self):
        """A template with no matching fields falls back to the raw content rather than printing nothing."""
        empty = ClinicalTemplate.objects.create(name='Empty Layout', clinic=self.main, created_by=self.owner, is_active=True,
                                                structure={'sections': []}, category='CUSTOM')
        note = self.make_note(empty, {'free_text': 'Walked 2 km'})
        data = self.print_json(note)
        self.assertEqual(data['sections'][0]['title'], 'Clinical Note Content')
        self.assertEqual(data['sections'][0]['fields'][0]['value'], 'Walked 2 km')

    def test_creator_and_practitioner_are_both_shown(self):
        note = self.make_note(self.custom, {'swelling': 'Mild'})  # created by the Owner for the practitioner
        data = self.print_json(note)
        self.assertEqual(data['created_by_name'], self.owner.get_full_name())
        self.assertEqual(data['practitioner_name'], self.prac_main.get_full_name())
        self.assertEqual(data['created_by_initials'], 'OO')
        self.assertIn(self.owner.get_full_name(), self.print_html(note))

    def test_creator_falls_back_to_practitioner(self):
        note = self.make_note(self.custom, {'swelling': 'Mild'}, created_by=None)
        data = self.print_json(note)
        self.assertEqual(data['created_by_name'], self.prac_main.get_full_name())
        self.assertEqual(data['created_by_initials'], 'MM')


class CaptureLogs(logging.Handler):
    """Collects formatted log records from the loggers a request can write to."""
    LOGGERS = ('', 'django', 'django.request', 'django.server', 'apps')

    def __enter__(self):
        self.messages = []
        for name in self.LOGGERS:
            logging.getLogger(name).addHandler(self)
        return self

    def __exit__(self, *exc):
        for name in self.LOGGERS:
            logging.getLogger(name).removeHandler(self)

    def emit(self, record):
        self.messages.append(record.getMessage())


class NotePrintAuthenticationTest(NotePrintFixtures, TestCase):
    """Chunk 1: real JWTs through the full middleware stack (no force_authenticate)."""

    ENDPOINTS = ('print_note_html', 'print_note')

    def setUp(self):
        self.make_fixtures()
        self.note = self.make_note(self.soap, {'subjective': 'Synthetic'})
        self.client = APIClient()

    def url(self, endpoint):
        return f'/api/clinical-templates/notes/{self.note.id}/{endpoint}/'

    def get(self, endpoint, header=None, query=None):
        extra = {'HTTP_AUTHORIZATION': f'Bearer {header}'} if header else {}
        return self.client.get(self.url(endpoint), {'token': query} if query else {}, **extra)

    @staticmethod
    def expired(user):
        token = AccessToken.for_user(user)
        token['exp'] = int(time.time()) - 60
        return str(token)

    def test_valid_access_token_in_header(self):
        token = str(AccessToken.for_user(self.owner))
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header=token).status_code, 200, endpoint)

    def test_missing_token(self):
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint).status_code, 401, endpoint)

    def test_invalid_token(self):
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header='not-a-token').status_code, 401, endpoint)

    def test_expired_token(self):
        token = self.expired(self.owner)
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header=token).status_code, 401, endpoint)

    def test_refresh_token_is_not_an_access_token(self):
        token = str(RefreshToken.for_user(self.owner))
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header=token).status_code, 401, endpoint)

    def test_token_of_deactivated_user(self):
        token = str(AccessToken.for_user(self.owner))
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header=token).status_code, 401, endpoint)

    def test_legacy_query_token_still_accepted_in_release_1(self):
        """Backward compatibility with the previous frontend. Release 2 inverts this test (expects 401)."""
        token = str(AccessToken.for_user(self.owner))
        self.assertEqual(self.get('print_note_html', query=token).status_code, 200)
        self.assertEqual(self.get('print_note', query=token).status_code, 401)  # the JSON endpoint never accepted it

    def test_legacy_query_token_rejects_bad_tokens(self):
        for token in ('not-a-token', self.expired(self.owner), str(RefreshToken.for_user(self.owner))):
            self.assertEqual(self.get('print_note_html', query=token).status_code, 401)

    def test_rejections_do_not_echo_the_token(self):
        for token in (self.expired(self.owner), str(RefreshToken.for_user(self.owner))):
            for response in (self.get('print_note_html', header=token), self.get('print_note_html', query=token)):
                self.assertEqual(response.status_code, 401)
                self.assertNotIn(token, response.content.decode())
                self.assertFalse(any(token in str(value) for value in response.headers.values()))

    def test_tokens_are_not_logged(self):
        good, bad = str(AccessToken.for_user(self.owner)), self.expired(self.owner)
        with CaptureLogs() as logs:
            self.get('print_note_html', header=good)
            self.get('print_note_html', query=good)
            self.get('print_note_html', query=bad)
            self.get('print_note', header=bad)
        self.assertFalse([m for m in logs.messages if good in m or bad in m])


class NotePrintAccessTest(NotePrintFixtures, TestCase):
    """Chunk 1: who may print which note (the clinical note list's branch rules), on both print endpoints."""

    def setUp(self):
        self.make_fixtures()
        self.note_main = self.make_note(self.soap, {'subjective': 'Main'})  # practitioner: prac_main
        self.note_main_colleague = self.make_note(self.soap, {'subjective': 'Colleague'}, practitioner=self.practitioner_2,
                                                  created_by=self.prac_main_2)
        self.note_b = self.make_note(self.soap, {'subjective': 'Branch B'}, clinic=self.branch_b, practitioner=self.practitioner_b,
                                     created_by=self.prac_b)
        self.note_y = self.make_note(self.soap_y, {'subjective': 'Other group'}, clinic=self.group_y, patient=self.patient_y,
                                     practitioner=self.practitioner_y, created_by=self.prac_y)
        self.note_deleted = self.make_note(self.soap, {'subjective': 'Deleted'}, is_deleted=True)
        archived = PatientCase.objects.create(patient=self.patient, title='Closed case', is_archived=True)
        self.note_archived = self.make_note(self.soap, {'subjective': 'Archived'}, patient_case=archived)
        self.client = APIClient()

    def status(self, user, note):
        self.client.force_authenticate(user)
        codes = {self.client.get(f'/api/clinical-templates/notes/{note.id}/{endpoint}/').status_code
                 for endpoint in ('print_note_html', 'print_note')}
        self.assertEqual(len(codes), 1, f'endpoints disagree: {codes}')
        return codes.pop()

    def test_owner_prints_every_branch_of_their_group(self):
        self.assertEqual(self.status(self.owner, self.note_main), 200)
        self.assertEqual(self.status(self.owner, self.note_b), 200)

    def test_practitioner_prints_any_note_in_their_branch(self):
        """Current rule: branch scope, not authorship."""
        self.assertEqual(self.status(self.prac_main, self.note_main), 200)
        self.assertEqual(self.status(self.prac_main, self.note_main_colleague), 200)

    def test_practitioner_cannot_print_another_branch(self):
        self.assertEqual(self.status(self.prac_main, self.note_b), 404)
        self.assertEqual(self.status(self.prac_b, self.note_main), 404)

    def test_branch_manager_limited_to_their_branch(self):
        self.assertEqual(self.status(self.manager_b, self.note_b), 200)
        self.assertEqual(self.status(self.manager_b, self.note_main), 404)

    def test_other_clinic_group_cannot_print(self):
        self.assertEqual(self.status(self.owner_y, self.note_main), 404)
        self.assertEqual(self.status(self.prac_y, self.note_main), 404)
        self.assertEqual(self.status(self.owner, self.note_y), 404)  # another group's patient

    def test_deleted_and_archived_case_notes_are_not_printable(self):
        self.assertEqual(self.status(self.owner, self.note_deleted), 404)
        self.assertEqual(self.status(self.owner, self.note_archived), 404)


class NotePrintResponseSecurityTest(NotePrintFixtures, PrintResponseAssertions, TestCase):
    """Chunks 2-3: headers and CSP on the final responses, and the absolute default chart address."""

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def get_html(self, note, **extra):
        response = self.client.get(f'/api/clinical-templates/notes/{note.id}/print_note_html/', **extra)
        self.assertEqual(response.status_code, 200)
        return response, response.content.decode()

    def test_html_headers_and_policy(self):
        note = self.make_note(self.soap, {'subjective': 'Stiff neck'})
        response, html = self.get_html(note)
        self.assertEqual(response['Content-Type'], 'text/html; charset=utf-8')
        self.assert_never_cached_and_no_referrer(response)
        header = self.assert_print_csp(response, html)
        self.assertEqual(header['style-src'], ["'unsafe-inline'"])  # inline styles only; no external stylesheet
        self.assertNotIn('font-src', header)  # system fonts

    def test_json_used_by_the_in_app_note_view_is_not_cached(self):
        note = self.make_note(self.soap, {'subjective': 'Stiff neck'})
        response = self.client.get(f'/api/clinical-templates/notes/{note.id}/print_note/')
        self.assertEqual(response.status_code, 200)
        self.assert_never_cached_and_no_referrer(response)

    def test_legacy_query_token_response_is_hardened_too(self):
        note = self.make_note(self.soap, {'subjective': 'Stiff neck'})
        client = APIClient()
        response = client.get(f'/api/clinical-templates/notes/{note.id}/print_note_html/',
                              {'token': str(AccessToken.for_user(self.owner))})
        self.assertEqual(response.status_code, 200)
        self.assert_never_cached_and_no_referrer(response)
        self.assert_print_csp(response, response.content.decode())

    def test_default_body_chart_is_an_absolute_address_on_this_backend(self):
        note = self.make_note(self.soap, {'subjective': 'Stiff neck'})
        response, html = self.get_html(note)
        self.assertIn(f'src="http://testserver{DEFAULT_CHART_PATH}"', html)
        self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'], ['http://testserver'])
        self.assert_no_relative_asset_addresses(html)

    def test_default_body_chart_follows_https_behind_the_proxy(self):
        """Render terminates TLS; SECURE_PROXY_SSL_HEADER makes the address https, so there is no mixed content."""
        note = self.make_note(self.soap, {'subjective': 'Stiff neck'})
        # Browsers always send Host; the test client does not, and would otherwise report port 80.
        for extra in ({'secure': True}, {'HTTP_X_FORWARDED_PROTO': 'https', 'HTTP_HOST': 'testserver'}):
            response, html = self.get_html(note, **extra)
            self.assertIn(f'src="https://testserver{DEFAULT_CHART_PATH}"', html)
            self.assertNotIn('src="http://', html)
            self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'], ['https://testserver'])

    def test_drawn_chart_allows_data_images_only(self):
        note = self.make_note(self.system, {'subjective': 'Neck', 'body_chart': DRAWN_CHART})
        response, html = self.get_html(note)
        self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'], ['data:'])
        self.assertIn(DRAWN_CHART, html)
        self.assert_no_relative_asset_addresses(html)

    def test_custom_note_without_images_allows_none(self):
        note = self.make_note(self.custom, {'swelling': 'Mild'})
        response, html = self.get_html(note)
        self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'], ["'none'"])
        self.assert_no_relative_asset_addresses(html)

    def test_creator_avatar_origin_is_allowed(self):
        self.owner.avatar = 'avatars/print-test.png'
        self.owner.save(update_fields=['avatar'])
        note = self.make_note(self.custom, {'swelling': 'Mild'})
        response, html = self.get_html(note)
        self.assertIn('src="http://testserver/', html)
        self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'], ['http://testserver'])

    def test_script_markup_in_a_note_is_printed_as_text(self):
        note = self.make_note(self.custom, {'swelling': '<script>alert(1)</script><img src=x onerror=alert(2)>'})
        response, html = self.get_html(note)
        self.assertNotIn('<script', html.lower())
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;script&gt;', html)
