"""
Client concern 2 (2026-12-24): consent form configuration.

A branch's consent form is Not configured, Enabled or Disabled (worked out, not stored); it can be typed text or
an uploaded PDF; patients on the booking page are asked to sign it only while it is Enabled; and a signed PDF
record keeps the exact file the patient viewed.

Synthetic data only.
"""
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User, UserBranchAccess
from apps.clinics.consent_files import MAX_CONSENT_PDF_BYTES
from apps.clinics.models import Clinic, ClinicConsentForm, ClinicConsentFormFile
from apps.patients.models import Patient, PatientConsentDocument, PortalLink

PHONE = '+639171234567'
PDF = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n'
SIGNATURE = 'data:image/png;base64,iVBORw0KGgo='


def pdf_upload(name='consent.pdf', data=PDF):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


class ConsentFormTestBase(TestCase):
    def setUp(self):
        self.main = Clinic.objects.create(name='Main Clinic')
        self.branch = Clinic.objects.create(name='Branch Clinic', parent_clinic=self.main, is_main_branch=False)
        self.other = Clinic.objects.create(name='Other Group')
        self.owner = self._user('owner@x.com', 'OWNER', self.main)
        self.outsider = self._user('outsider@y.com', 'OWNER', self.other)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def _user(self, email, role, clinic, branch=None):
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='Person',
            clinic=clinic, clinic_branch=branch or clinic, role=role, roles=[role], phone=PHONE,
        )

    def _as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def url(self, clinic=None, suffix=''):
        return f'/api/clinics/{(clinic or self.main).id}/consent_form/{suffix}'

    def save(self, clinic=None, client=None, **fields):
        """PATCH the consent form; a `file` in `fields` makes it multipart, as the browser does."""
        multipart = 'file' in fields
        if multipart:
            fields = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in fields.items()}
        return (client or self.client).patch(self.url(clinic), fields, format='multipart' if multipart else 'json')

    def status_of(self, clinic=None):
        return self.client.get(self.url(clinic)).data['status']

    def enabled_pdf_form(self, clinic=None, name='consent.pdf'):
        response = self.save(clinic, content_type='PDF', is_active=True, file=pdf_upload(name))
        self.assertEqual(response.status_code, 200, response.data)
        return response


class ConsentFormStatusTests(ConsentFormTestBase):
    def test_a_branch_with_no_form_is_not_configured(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'NOT_CONFIGURED')
        self.assertFalse(response.data['is_active'])

    def test_a_typed_form_that_is_switched_off_is_disabled_and_on_is_enabled(self):
        self.save(title='Consent', body_content='I agree.', is_active=False)
        self.assertEqual(self.status_of(), 'DISABLED')
        self.save(is_active=True)
        self.assertEqual(self.status_of(), 'ENABLED')

    def test_a_form_can_be_saved_disabled_with_nothing_written_yet(self):
        # Before the fix this was refused ("Body content is required"), so a clinic could not even save "off".
        response = self.save(title='Clinic Consent Form', header_content='', body_content='', is_active=False)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'NOT_CONFIGURED')

    def test_a_form_with_nothing_to_show_cannot_be_enabled(self):
        response = self.save(body_content='   ', is_active=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn('body_content', response.data)
        self.assertEqual(self.status_of(), 'NOT_CONFIGURED')

    def test_pdf_mode_without_a_file_is_not_configured_and_cannot_be_enabled(self):
        self.assertEqual(self.save(content_type='PDF', is_active=False).data['status'], 'NOT_CONFIGURED')
        response = self.save(content_type='PDF', is_active=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn('content_type', response.data)

    def test_turning_a_form_off_keeps_its_content(self):
        self.save(body_content='I agree.', is_active=True)
        self.save(is_active=False)
        data = self.client.get(self.url()).data
        self.assertEqual((data['status'], data['body_content']), ('DISABLED', 'I agree.'))

    def test_clearing_the_text_of_an_enabled_form_must_turn_it_off_too(self):
        self.save(body_content='I agree.', is_active=True)
        self.assertEqual(self.save(body_content='', is_active=True).status_code, 400)
        self.assertEqual(self.save(body_content='', is_active=False).data['status'], 'NOT_CONFIGURED')

    def test_updated_by_is_the_real_person_and_blank_for_a_form_nobody_saved(self):
        self.assertIsNone(self.client.get(self.url()).data['updated_by_name'])
        data = self.save(body_content='I agree.', is_active=True).data
        self.assertEqual(data['updated_by_name'], 'Owner Person')
        self.assertEqual(data['created_by_name'], 'Owner Person')

    def test_each_branch_has_its_own_status(self):
        self.save(self.main, body_content='Main text', is_active=True)
        self.assertEqual(self.status_of(self.main), 'ENABLED')
        self.assertEqual(self.status_of(self.branch), 'NOT_CONFIGURED')


class ConsentFormPdfUploadTests(ConsentFormTestBase):
    def test_uploading_a_pdf_stores_it_and_enables_the_form(self):
        data = self.enabled_pdf_form().data
        self.assertEqual((data['status'], data['content_type'], data['file_name']), ('ENABLED', 'PDF', 'consent.pdf'))
        self.assertEqual(data['file_size'], len(PDF))
        stored = ClinicConsentFormFile.objects.get()
        self.assertEqual(bytes(stored.data), PDF)
        self.assertEqual(len(stored.sha256), 64)
        self.assertEqual(stored.uploaded_by, self.owner)

    def test_the_pdf_can_be_opened_again_by_staff(self):
        self.enabled_pdf_form()
        response = self.client.get(self.url(suffix='file/'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('inline', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content) if response.streaming else response.content, PDF)

    def test_there_is_no_pdf_to_open_before_one_is_uploaded(self):
        self.assertEqual(self.client.get(self.url(suffix='file/')).status_code, 404)

    def test_only_a_real_pdf_is_accepted(self):
        for name, data, label in [
            ('notes.txt', PDF, 'wrong extension'),
            ('fake.pdf', b'just some text', 'not a PDF inside'),
            ('empty.pdf', b'', 'empty'),
            ('big.pdf', b'%PDF-' + b'0' * MAX_CONSENT_PDF_BYTES, 'too large'),
        ]:
            response = self.save(content_type='PDF', is_active=True, file=pdf_upload(name, data))
            self.assertEqual(response.status_code, 400, label)
            self.assertIn('file', response.data, label)
        self.assertEqual(ClinicConsentFormFile.objects.count(), 0)
        self.assertEqual(self.status_of(), 'NOT_CONFIGURED')

    def test_a_refused_upload_changes_nothing(self):
        self.save(title='Keep', body_content='Typed text', is_active=True)
        self.save(content_type='PDF', is_active=False, file=pdf_upload('bad.pdf', b'nope'))
        data = self.client.get(self.url()).data
        self.assertEqual((data['content_type'], data['is_active'], data['title']), ('TEXT', True, 'Keep'))

    def test_replacing_the_pdf_keeps_the_old_file(self):
        self.enabled_pdf_form(name='v1.pdf')
        first = ClinicConsentFormFile.objects.get()
        data = self.save(file=pdf_upload('v2.pdf', PDF + b'%v2\n')).data
        self.assertEqual(data['file_name'], 'v2.pdf')
        self.assertEqual(ClinicConsentFormFile.objects.count(), 2)
        self.assertTrue(ClinicConsentFormFile.objects.filter(pk=first.pk).exists())
        self.assertNotEqual(data['file_id'], first.pk)

    def test_a_file_name_with_folders_is_cut_down_to_the_name(self):
        data = self.save(content_type='PDF', is_active=True, file=pdf_upload('../../etc/passwd.pdf')).data
        self.assertEqual(data['file_name'], 'passwd.pdf')

    def test_the_text_survives_switching_to_pdf_and_back(self):
        self.save(body_content='Typed text', is_active=True)
        self.save(content_type='PDF', file=pdf_upload())
        self.assertEqual(self.client.get(self.url()).data['body_content'], 'Typed text')
        data = self.save(content_type='TEXT').data
        self.assertEqual((data['content_type'], data['status'], data['file_name']), ('TEXT', 'ENABLED', 'consent.pdf'))


class ConsentFormAccessTests(ConsentFormTestBase):
    def test_front_desk_can_read_but_not_change_or_upload(self):
        desk = self._user('desk@x.com', 'STAFF', self.main)
        self.enabled_pdf_form()
        self.assertEqual(self._as(desk).get(self.url()).status_code, 200)
        self.assertEqual(self._as(desk).get(self.url(suffix='file/')).status_code, 200)
        self.assertEqual(self.save(client=self._as(desk), body_content='x', is_active=True).status_code, 403)
        self.assertEqual(self.save(client=self._as(desk), content_type='PDF', file=pdf_upload('desk.pdf')).status_code, 403)
        self.assertEqual(ClinicConsentFormFile.objects.count(), 1)  # only the owner's upload

    def test_a_practitioner_can_neither_read_nor_change_it(self):
        practitioner = self._user('doc@x.com', 'PRACTITIONER', self.main)
        self.assertEqual(self._as(practitioner).get(self.url()).status_code, 403)
        self.assertEqual(self.save(client=self._as(practitioner), body_content='x', is_active=True).status_code, 403)
        self.assertEqual(self.save(client=self._as(practitioner), content_type='PDF', file=pdf_upload()).status_code, 403)
        self.assertEqual(ClinicConsentFormFile.objects.count(), 0)

    def test_a_branch_manager_manages_only_their_own_branches(self):
        manager = self._user('bm@x.com', 'BRANCH_MANAGER', self.main, branch=self.branch)
        UserBranchAccess.objects.create(user=manager, branch=self.branch, is_managed=True)
        client = self._as(manager)
        self.assertEqual(self.save(self.branch, client=client, body_content='Branch text', is_active=True).status_code, 200)
        self.assertEqual(self.save(self.main, client=client, body_content='Main text', is_active=True).status_code, 403)
        self.assertEqual(client.get(self.url(self.main, 'file/')).status_code, 403)

    def test_another_clinics_owner_cannot_read_change_or_open_it(self):
        self.enabled_pdf_form()
        other = self._as(self.outsider)
        self.assertEqual(other.get(self.url()).status_code, 404)
        self.assertEqual(self.save(client=other, body_content='x', is_active=True).status_code, 404)
        self.assertEqual(other.get(self.url(suffix='file/')).status_code, 404)


class PortalTestBase(ConsentFormTestBase):
    """A branch with a booking page, and a patient who is not signed in."""

    def setUp(self):
        super().setUp()
        self.portal, _ = PortalLink.get_or_create_for_clinic(self.branch)
        self.patient_client = APIClient()

    def form_url(self, suffix='form/'):
        return f'/api/public/portal/{self.portal.token}/clinic_consent/{suffix}'

    def portal_data(self):
        return self.patient_client.get(f'/api/public/portal/{self.portal.token}/').data

    def sign(self, **extra):
        data = {'title': 'Clinic Consent Form', 'signature': SIGNATURE, 'signer_full_name': 'Pat Example',
                'signer_email': 'pat@example.com', 'consent_version': 'v1'}
        data.update(extra)
        return self.patient_client.post(self.form_url(''), data, format='json')

    def patient_with_signed_document(self):
        patient = Patient.objects.create(
            clinic=self.branch, first_name='Pat', last_name='Example', email='pat@example.com', date_of_birth=date(1990, 1, 1),
        )
        document = PatientConsentDocument.objects.get()
        PatientConsentDocument.objects.filter(pk=document.pk).update(patient=patient)
        return patient, document


class PortalConsentFormTests(PortalTestBase):
    """What a patient sees on the booking page of a branch."""

    def test_patients_are_asked_to_sign_only_while_the_form_is_enabled(self):
        self.assertFalse(self.portal_data()['has_clinic_consent_form'])                        # Not configured
        self.save(self.branch, body_content='Typed text', is_active=False)
        self.assertFalse(self.portal_data()['has_clinic_consent_form'])                        # Disabled
        self.assertEqual(self.patient_client.get(self.form_url()).status_code, 404)
        self.save(self.branch, is_active=True)
        self.assertTrue(self.portal_data()['has_clinic_consent_form'])                         # Enabled
        self.assertEqual(self.patient_client.get(self.form_url()).status_code, 200)

    def test_the_booking_page_gets_the_form_without_staff_names(self):
        self.save(self.branch, body_content='Typed text', header_content='Header', is_active=True)
        data = self.patient_client.get(self.form_url()).data
        self.assertEqual((data['content_type'], data['body_content'], data['header_content']), ('TEXT', 'Typed text', 'Header'))
        self.assertEqual(data['clinic_name'], 'Branch Clinic')
        for private in ('created_by_name', 'updated_by_name', 'clinic', 'created_at'):
            self.assertNotIn(private, data)

    def test_a_pdf_form_is_offered_with_its_file_and_the_pdf_can_be_opened(self):
        self.enabled_pdf_form(self.branch, name='ours.pdf')
        data = self.patient_client.get(self.form_url()).data
        self.assertEqual((data['content_type'], data['file_name']), ('PDF', 'ours.pdf'))
        response = self.patient_client.get(self.form_url('file/'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response.content, PDF)

    def test_the_pdf_is_not_available_while_disabled_or_in_text_mode(self):
        self.enabled_pdf_form(self.branch)
        self.save(self.branch, is_active=False)
        self.assertEqual(self.patient_client.get(self.form_url('file/')).status_code, 404)
        self.save(self.branch, is_active=True, content_type='TEXT', body_content='Typed text')
        self.assertEqual(self.patient_client.get(self.form_url('file/')).status_code, 404)

    def test_one_clinics_pdf_is_never_served_from_another_clinics_page(self):
        self.enabled_pdf_form(self.main)            # the main clinic has a PDF; the branch has nothing
        self.assertEqual(self.patient_client.get(self.form_url('file/')).status_code, 404)


class SignedConsentTests(PortalTestBase):
    """Signing, and the record that is kept."""

    def test_signing_a_typed_form_keeps_the_text_shown(self):
        self.save(self.branch, body_content='Typed text', is_active=True)
        response = self.sign(header_snapshot='Header', body_snapshot='Typed text')
        self.assertEqual(response.status_code, 201, response.data)
        document = PatientConsentDocument.objects.get()
        self.assertEqual((document.body_snapshot, document.source_file_id), ('Typed text', None))

    def test_a_typed_form_still_needs_its_text(self):
        self.save(self.branch, body_content='Typed text', is_active=True)
        self.assertEqual(self.sign().status_code, 400)
        self.assertEqual(PatientConsentDocument.objects.count(), 0)

    def test_signing_a_pdf_records_the_exact_file_viewed(self):
        self.enabled_pdf_form(self.branch, name='ours.pdf')
        stored = ClinicConsentFormFile.objects.get()
        response = self.sign(consent_file_id=stored.pk, body_snapshot='text the patient made up')
        self.assertEqual(response.status_code, 201, response.data)
        document = PatientConsentDocument.objects.get()
        self.assertEqual(document.source_file_id, stored.pk)
        self.assertIn('ours.pdf', document.body_snapshot)
        self.assertIn(stored.sha256[:16], document.body_snapshot)
        self.assertNotIn('made up', document.body_snapshot)  # the server writes this line, not the browser

    def test_signing_a_pdf_without_naming_the_file_is_refused(self):
        self.enabled_pdf_form(self.branch)
        self.assertEqual(self.sign().status_code, 400)
        self.assertEqual(PatientConsentDocument.objects.count(), 0)

    def test_signing_an_out_of_date_pdf_is_refused_and_the_new_one_can_be_signed(self):
        self.enabled_pdf_form(self.branch, name='v1.pdf')
        old = ClinicConsentFormFile.objects.get()
        self.save(self.branch, file=pdf_upload('v2.pdf', PDF + b'%v2\n'))
        stale = self.sign(consent_file_id=old.pk)
        self.assertEqual(stale.status_code, 400)
        self.assertIn('updated its consent form', stale.data['detail'])
        new = ClinicConsentFormFile.objects.exclude(pk=old.pk).get()
        self.assertEqual(self.sign(consent_file_id=new.pk).status_code, 201)

    def test_a_file_from_another_clinic_cannot_be_named(self):
        self.enabled_pdf_form(self.branch)
        self.enabled_pdf_form(self.main, name='main.pdf')
        foreign = ClinicConsentFormFile.objects.get(name='main.pdf')
        self.assertEqual(self.sign(consent_file_id=foreign.pk).status_code, 400)
        self.assertEqual(PatientConsentDocument.objects.count(), 0)

    def test_the_signed_pdf_survives_the_clinic_replacing_its_form(self):
        self.enabled_pdf_form(self.branch, name='v1.pdf')
        first = ClinicConsentFormFile.objects.get()
        self.sign(consent_file_id=first.pk)
        self.save(self.branch, file=pdf_upload('v2.pdf', PDF + b'%v2\n'))
        document = PatientConsentDocument.objects.get()
        self.assertEqual(bytes(document.source_file.data), PDF)


class StaffSeesSignedPdfTests(PortalTestBase):
    def test_staff_can_open_the_pdf_a_patient_signed(self):
        self.enabled_pdf_form(self.branch, name='ours.pdf')
        stored = ClinicConsentFormFile.objects.get()
        self.sign(consent_file_id=stored.pk)
        patient, document = self.patient_with_signed_document()

        listing = self.client.get(f'/api/patients/{patient.pk}/consent_documents/')
        self.assertEqual(listing.status_code, 200, getattr(listing, 'data', ''))
        row = listing.data[0]
        self.assertTrue(row['has_source_file'])
        self.assertEqual(row['source_file_name'], 'ours.pdf')

        response = self.client.get(f'/api/patients/{patient.pk}/consent_documents/{document.pk}/file/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response.content, PDF)

    def test_a_typed_form_has_no_pdf_to_open(self):
        self.save(self.branch, body_content='Typed text', is_active=True)
        self.sign(body_snapshot='Typed text')
        patient, document = self.patient_with_signed_document()
        self.assertFalse(self.client.get(f'/api/patients/{patient.pk}/consent_documents/').data[0]['has_source_file'])
        self.assertEqual(self.client.get(f'/api/patients/{patient.pk}/consent_documents/{document.pk}/file/').status_code, 404)

    def test_another_clinics_staff_cannot_open_it(self):
        self.enabled_pdf_form(self.branch)
        stored = ClinicConsentFormFile.objects.get()
        self.sign(consent_file_id=stored.pk)
        patient, document = self.patient_with_signed_document()
        response = self._as(self.outsider).get(f'/api/patients/{patient.pk}/consent_documents/{document.pk}/file/')
        self.assertEqual(response.status_code, 404)


class SignedInTheClinicTests(PortalTestBase):
    """Staff have the patient sign on the clinical workspace screen (the same record, made by signed-in staff)."""

    def setUp(self):
        super().setUp()
        self.patient = Patient.objects.create(
            clinic=self.branch, first_name='Pat', last_name='Example', email='pat@example.com', date_of_birth=date(1990, 1, 1),
        )

    def sign_in_clinic(self, client=None, **extra):
        data = {'title': 'Clinic Consent Form', 'signature': SIGNATURE, 'signer_full_name': 'Pat Example',
                'signer_email': 'pat@example.com', 'consent_version': 'v1', 'type': 'CLINIC_CONSENT'}
        data.update(extra)
        return (client or self.client).post(f'/api/patients/{self.patient.pk}/create_consent_document/', data, format='json')

    def test_a_typed_form_is_signed_as_before(self):
        response = self.sign_in_clinic(body_snapshot='Typed text')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(PatientConsentDocument.objects.get().source_file_id)

    def test_a_typed_form_still_needs_its_text(self):
        self.assertEqual(self.sign_in_clinic().status_code, 400)
        self.assertEqual(PatientConsentDocument.objects.count(), 0)

    def test_a_pdf_form_records_the_file_and_staff_can_open_it(self):
        self.enabled_pdf_form(self.main, name='ours.pdf')
        stored = ClinicConsentFormFile.objects.get()
        response = self.sign_in_clinic(consent_file_id=stored.pk, body_snapshot='ignored')
        self.assertEqual(response.status_code, 201, response.data)
        document = PatientConsentDocument.objects.get()
        self.assertEqual(document.source_file_id, stored.pk)
        self.assertIn('ours.pdf', document.body_snapshot)
        self.assertNotIn('ignored', document.body_snapshot)
        opened = self.client.get(f'/api/patients/{self.patient.pk}/consent_documents/{document.pk}/file/')
        self.assertEqual((opened.status_code, opened.content), (200, PDF))

    def test_a_file_from_another_clinic_group_is_refused(self):
        OtherForm = ClinicConsentForm.objects.create(clinic=self.other, title='Other', body_content='x', is_active=True)
        foreign = ClinicConsentFormFile.objects.create(
            consent_form=OtherForm, name='theirs.pdf', size=len(PDF), sha256='0' * 64, data=PDF,
        )
        response = self.sign_in_clinic(consent_file_id=foreign.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PatientConsentDocument.objects.count(), 0)
