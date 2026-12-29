"""
Online booking and existing clients, client concern 8.C, 2026-12-26.

Owner decisions this file protects:
  - No patient sign-in. A returning client is recognised by email + date of birth, or by the details they fill in.
  - The matching rule is unchanged: an exact match needs name, date of birth, phone and email. A partial match still
    creates a profile, and staff merge duplicates from Clients.
  - Staff see an information-only notice on the client page and the appointment. Nothing acts on it.
  - An archived client cannot get a new online booking (O-4, as for public rebooking): the clinic's contact details are
    shown and nothing is created.
  - The public booking reply is trimmed: first name and last initial, no phone, no internal client number.
  - Patients book appointments, not package sessions. Packages stay internal.

The client's six points:
  1. Packages do not appear as bookable services online.
  2. Patients keep booking individual services (initial assessments, follow-ups).
  3. An existing client's online booking links to their existing profile.
  4. Online booking does not create a duplicate when the details match.
  5. Records, appointments and packages stay with the same client.
  6. A client recognised by email + date of birth is linked by their own record, not by matching names and phone
     numbers again.
"""
import json
import logging
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.appointments.models import Appointment
from apps.billing.models import Invoice
from apps.notifications.models import Notification
from apps.patients.models import (
    Patient, PatientConsent, PatientMergeLog, PortalBooking, PortalLink,
    PrivatePackageSession, PrivatePackageSessionUsage,
)
from apps.patients.services.matching_service import PatientMatchingService
from apps.patients.services.merge_service import PatientMergeService
from apps.patients.test_private_package_api import PrivatePackageApiTestBase

# 12:00 to 1:00 PM is the lunch break of the default hours, so the helper never books in it.
HOURS = [9, 10, 11, 14, 15, 16]

EMAIL = 'maria.santos@example.com'
PHONE = '+639170000001'
DOB = date(1992, 3, 4)

TEST_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


class _Warnings(logging.Handler):
    """Collects WARNING lines from the patients views so a test can say what was NOT logged."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class OnlineBookingTestBase(PrivatePackageApiTestBase):
    """A clinic and its branch with their booking pages, and a signed-out visitor who books."""

    def setUp(self):
        super().setUp()
        from apps.clinics.models import Clinic
        self.branch = Clinic.objects.create(name="Malasakit Branch", parent_clinic=self.clinic)
        self.link, _ = PortalLink.get_or_create_for_clinic(self.clinic)
        self.branch_link, _ = PortalLink.get_or_create_for_clinic(self.branch)
        self.visitor = APIClient()          # nobody is signed in: online booking has no patient sign-in
        self._slots = 0

    # ── helpers ──────────────────────────────────────────────────────────────

    def client_record(self, first='Maria', last='Santos', dob=DOB, email=EMAIL, phone=PHONE, clinic=None, **kw):
        clinic = clinic or self.clinic
        kw.setdefault('home_branch', clinic)
        return Patient.objects.create(
            clinic=clinic, first_name=first, last_name=last, date_of_birth=dob, email=email, phone=phone, **kw,
        )

    def _consent(self, link, email):
        return PatientConsent.objects.create(
            portal_link=link, full_name='Booking Visitor', email=email, consent_text='consent', signature='sig',
        )

    def _next_slot(self):
        hour = HOURS[self._slots % len(HOURS)]
        self._slots += 1
        return f'{hour}:00:00'

    def form_payload(self, link=None, **over):
        """The full new-patient form."""
        link = link or self.link
        body = {
            'service': self.physio.id,
            'patient_first_name': 'Maria', 'patient_last_name': 'Santos',
            'patient_email': EMAIL, 'patient_phone': PHONE,
            'patient_date_of_birth': DOB.isoformat(),
            'appointment_date': (date.today() + timedelta(days=3)).isoformat(),
            'appointment_time': self._next_slot(),
        }
        body.update(over)
        body['consent_id'] = self._consent(link, body['patient_email']).id
        return body

    def returning_payload(self, link=None, **over):
        """Only an email and a date of birth, as the Welcome back step sends."""
        link = link or self.link
        body = {
            'is_returning_patient': True,
            'service': self.physio.id,
            'patient_email': EMAIL, 'patient_date_of_birth': DOB.isoformat(),
            'appointment_date': (date.today() + timedelta(days=3)).isoformat(),
            'appointment_time': self._next_slot(),
        }
        body.update(over)
        body['consent_id'] = self._consent(link, body['patient_email']).id
        return body

    def book(self, body, link=None):
        link = link or self.link
        return self.visitor.post(f'/api/public/portal/{link.token}/book/', body, format='json')

    def booked_for(self, response):
        """The client the new appointment belongs to, or None when nothing was booked."""
        if response.status_code != 201:
            return None
        booking = PortalBooking.objects.get(reference_number=response.data['reference_number'])
        return booking.appointment.patient if booking.appointment_id else None

    def check_email(self, email=EMAIL, dob=DOB, link=None):
        link = link or self.link
        return self.visitor.post(
            f'/api/public/portal/{link.token}/check-email/',
            {'email': email, 'date_of_birth': dob.isoformat()}, format='json',
        )


# ═══ Points 3 to 6: an existing client's booking links to their own profile ═════════════════════════════════════════

class ExistingClientLinkingTests(OnlineBookingTestBase):

    def test_all_four_details_matching_link_to_the_existing_client(self):
        existing = self.client_record()
        before = Patient.objects.count()
        response = self.book(self.form_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Patient.objects.count(), before)                      # no second profile
        self.assertEqual(self.booked_for(response).id, existing.id)

    def test_returning_client_is_found_by_email_and_date_of_birth_alone(self):
        existing = self.client_record()
        found = self.check_email(email=EMAIL.upper())                          # the email is not case sensitive
        self.assertEqual(found.data, {'match': True, 'initials': 'M.S.', 'phone_last4': '0001'})
        before = Patient.objects.count()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Patient.objects.count(), before)
        self.assertEqual(self.booked_for(response).id, existing.id)

    def test_a_returning_booking_is_linked_by_the_clients_own_record_not_by_matching_again(self):
        """Point 6: once email + date of birth identified the client, names and phone numbers are not matched again."""
        existing = self.client_record()
        with mock.patch.object(PatientMatchingService, 'match_patient',
                               side_effect=AssertionError('matched by name and phone again')):
            response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.booked_for(response).id, existing.id)

    def test_a_returning_client_whose_phone_is_stored_in_the_local_format_is_still_linked(self):
        """Older records may hold 0917... while a match compares +63917...; the client's own record does not care."""
        existing = self.client_record(phone='09170000001')
        before = Patient.objects.count()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Patient.objects.count(), before)
        self.assertEqual(self.booked_for(response).id, existing.id)

    def test_a_returning_client_with_no_phone_on_file_can_still_book(self):
        existing = self.client_record(phone='')
        before = Patient.objects.count()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Patient.objects.count(), before)
        self.assertEqual(self.booked_for(response).id, existing.id)

    def test_an_unknown_email_and_date_of_birth_is_not_a_match(self):
        self.client_record()
        self.assertEqual(self.check_email(email='nobody@example.com').data, {'match': False})
        response = self.book(self.returning_payload(patient_email='nobody@example.com'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['detail'], 'Patient mismatch.')

    def test_a_bad_date_of_birth_is_refused_not_a_server_error(self):
        self.client_record()
        response = self.book(self.returning_payload(patient_date_of_birth='not-a-date'))
        self.assertEqual(response.status_code, 400)

    def test_a_branch_booking_page_links_to_a_client_of_another_branch(self):
        existing = self.client_record()                                        # registered at the main clinic
        response = self.book(self.returning_payload(link=self.branch_link), link=self.branch_link)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.booked_for(response).id, existing.id)
        self.assertEqual(Appointment.objects.get(patient=existing).clinic_id, self.branch.id)

    def test_an_existing_clients_records_and_appointments_stay_on_the_same_profile(self):
        """Point 5: the new appointment joins the client's earlier ones; nothing is copied or moved."""
        existing = self.client_record()
        earlier = self._appointment_for(existing, self.consult, date.today() - timedelta(days=9))
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        online = Appointment.objects.get(patient=existing, booking_source='portal')
        self.assertEqual(
            set(Appointment.objects.filter(patient=existing).values_list('id', flat=True)), {earlier.id, online.id},
        )
        self.assertEqual(Patient.objects.filter(email=EMAIL).count(), 1)

    def _appointment_for(self, patient, service, day, hour=9):
        from datetime import time
        return Appointment.objects.create(
            clinic=self.clinic, patient=patient, practitioner=self.practitioner, service=service, status='COMPLETED',
            date=day, start_time=time(hour, 0), end_time=time(hour, 30),
        )


class ChoosingBetweenSimilarProfilesTests(OnlineBookingTestBase):
    """The same answer every time, and never a profile that was merged away."""

    def test_the_oldest_live_profile_is_chosen_every_time(self):
        older = self.client_record()
        newer = self.client_record()                                           # an earlier duplicate, same details
        for _ in range(3):
            response = self.book(self.returning_payload())
            self.assertEqual(self.booked_for(response).id, older.id, response.data)
        self.assertEqual(Appointment.objects.filter(patient=newer).count(), 0)

    def test_the_full_form_also_picks_the_oldest_of_two_exact_matches(self):
        older = self.client_record()
        self.client_record()
        response = self.book(self.form_payload())
        self.assertEqual(self.booked_for(response).id, older.id, response.data)

    def test_a_profile_merged_into_another_is_never_chosen(self):
        survivor = self.client_record()
        shell = self.client_record(phone='+639170000002')
        PatientMergeService.execute_merge(survivor.id, shell.id, self.admin, 'same person')
        shell.refresh_from_db()
        self.assertTrue(shell.is_merged and shell.is_archived)

        self.assertEqual(self.check_email().data['match'], True)
        response = self.book(self.returning_payload())
        self.assertEqual(self.booked_for(response).id, survivor.id, response.data)

        form = self.book(self.form_payload(patient_phone='+639170000002'))
        self.assertEqual(form.status_code, 201, form.data)
        self.assertNotEqual(self.booked_for(form).id, shell.id)

    def test_an_email_that_only_a_merged_away_profile_carries_is_not_reported_as_an_archived_client(self):
        """After a merge the old profile keeps its email, but the person now lives on as the survivor under another one.
        Typing the old email must lead to the full form, not to "contact the clinic"."""
        survivor = self.client_record(email='survivor.address@example.com')
        shell = self.client_record(phone='+639170000002')                      # carries EMAIL and DOB
        PatientMergeService.execute_merge(survivor.id, shell.id, self.admin, 'same person')
        shell.refresh_from_db()
        self.assertTrue(shell.is_merged and shell.is_archived)

        self.assertEqual(self.check_email().data, {'match': False})
        refused = self.book(self.returning_payload())
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.data['detail'], 'Patient mismatch.')
        self.assertNotIn('code', refused.data)

    def test_different_people_sharing_one_email_and_birth_date_are_not_guessed_between(self):
        """Twins on one parent's email: the email step cannot tell them apart, so the full form decides by name."""
        ana = self.client_record(first='Ana', phone='+639170000011')
        ben = self.client_record(first='Ben', phone='+639170000012')

        self.assertEqual(self.check_email().data, {'match': False})
        refused = self.book(self.returning_payload())
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.data['detail'], 'Patient mismatch.')

        before = Patient.objects.count()
        form = self.book(self.form_payload(patient_first_name='Ben', patient_phone='+639170000012'))
        self.assertEqual(form.status_code, 201, form.data)
        self.assertEqual(Patient.objects.count(), before)
        self.assertEqual(self.booked_for(form).id, ben.id)
        self.assertNotEqual(self.booked_for(form).id, ana.id)

    def test_matching_service_skips_merged_profiles_and_orders_equal_matches_the_same_way(self):
        older = self.client_record()
        newer = self.client_record()
        shell = self.client_record(is_merged=True, is_archived=True, merged_into=older)
        result = PatientMatchingService.match_patient('Maria', 'Santos', DOB, PHONE, self.clinic, EMAIL)
        self.assertEqual(result.status, 'EXACT_MATCH')
        self.assertEqual(result.existing_patient.id, older.id)
        self.assertNotIn(result.existing_patient.id, (newer.id, shell.id))


# ═══ Point 4 with the owner's decision: the matching rule is unchanged ══════════════════════════════════════════════

class PartialMatchTests(OnlineBookingTestBase):

    def test_a_different_email_still_creates_a_profile_and_marks_it_as_a_possible_duplicate(self):
        existing = self.client_record()
        handler = _Warnings()
        logger = logging.getLogger('apps.patients.views')
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)

        response = self.book(self.form_payload(patient_email='maria.new@example.com'))

        self.assertEqual(response.status_code, 201, response.data)
        created = self.booked_for(response)
        self.assertNotEqual(created.id, existing.id)                           # unchanged rule: a new profile
        self.assertEqual(created.possible_duplicate_of_id, existing.id)
        self.assertEqual(created.possible_duplicate_fields, 'name, date of birth, phone')
        self.assertEqual(Patient.objects.filter(clinic=self.clinic, last_name='Santos').count(), 2)
        # The old merge-log call always failed and only logged a warning; it is gone.
        self.assertEqual(PatientMergeLog.objects.count(), 0)
        self.assertFalse([line for line in handler.lines if 'audit log' in line], handler.lines)

    def test_a_new_client_is_not_marked(self):
        response = self.book(self.form_payload(patient_first_name='Ana', patient_email='ana@example.com',
                                               patient_phone='+639170000099'))
        self.assertEqual(response.status_code, 201, response.data)
        created = self.booked_for(response)
        self.assertIsNone(created.possible_duplicate_of_id)
        self.assertEqual(created.possible_duplicate_fields, '')

    def test_a_weak_match_with_an_archived_client_is_not_marked(self):
        archived = self.client_record(email='old@example.com')
        archived.archive(archived_by_user=self.admin)
        response = self.book(self.form_payload(patient_email='maria.new@example.com'))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(self.booked_for(response).possible_duplicate_of_id)

    def test_staff_creating_a_possible_duplicate_still_gets_the_warning_without_a_logged_failure(self):
        existing = self.client_record()
        handler = _Warnings()
        logger = logging.getLogger('apps.patients.views')
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        response = self.client.post('/api/patients/', {
            'first_name': 'Maria', 'last_name': 'Santos', 'date_of_birth': DOB.isoformat(),
            'phone': '+639170000999', 'email': 'another@example.com', 'gender': 'F', 'clinic': self.clinic.id,
            'emergency_contact_name': '', 'emergency_contact_phone': '',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIs(response.data['possible_duplicate'], True)
        self.assertEqual(response.data['possible_duplicate_id'], existing.id)
        self.assertFalse([line for line in handler.lines if 'audit log' in line], handler.lines)
        self.assertEqual(PatientMergeLog.objects.count(), 0)


# ═══ O-4: an archived client cannot get a new online booking ════════════════════════════════════════════════════════

class ArchivedClientTests(OnlineBookingTestBase):

    def setUp(self):
        super().setUp()
        self.archived = self.client_record()
        self.archived.archive(archived_by_user=self.admin)
        self.clinic.phone = '+639170000555'
        self.clinic.email = 'front.desk@example.com'
        self.clinic.save()

    def _nothing_was_created(self, patients_before):
        self.assertEqual(Patient.objects.count(), patients_before)
        self.assertEqual(PortalBooking.objects.count(), 0)
        self.assertEqual(Appointment.objects.count(), 0)
        # A booking that was saved and then deleted would still have told the staff about it.
        self.assertEqual(Notification.objects.filter(notification_type='ONLINE_BOOKING').count(), 0,
                         'the staff were told about a booking that was refused')

    def test_the_email_step_says_to_contact_the_clinic_and_reveals_nothing_about_the_client(self):
        response = self.check_email()
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data['match'], False)
        self.assertIs(response.data['not_bookable'], True)
        self.assertEqual(response.data['code'], 'not_bookable')
        self.assertEqual(response.data['clinic_phone'], '+639170000555')
        self.assertIn('Malasakit Health', response.data['detail'])
        self.assertIn('+639170000555', response.data['detail'])
        for leaked in ('initials', 'phone_last4', 'patient_id'):
            self.assertNotIn(leaked, response.data)

    def test_a_returning_booking_is_refused_and_nothing_is_created(self):
        before = Patient.objects.count()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'not_bookable')
        self.assertIn('contact', response.data['detail'].lower())
        self._nothing_was_created(before)

    def test_the_full_form_is_refused_when_all_details_match_the_archived_client(self):
        before = Patient.objects.count()
        response = self.book(self.form_payload())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'not_bookable')
        self._nothing_was_created(before)

    def test_a_live_profile_with_the_same_details_is_used_instead_of_refusing(self):
        live = self.client_record()                                            # re-registered after the archive
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.booked_for(response).id, live.id)

    def test_an_accepted_booking_does_tell_the_staff(self):
        """The control for the refused-booking checks: the same notification count does move for an accepted booking."""
        self.client_record()                                                   # a live client with the same details
        self.assertEqual(Notification.objects.filter(notification_type='ONLINE_BOOKING').count(), 0)
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Notification.objects.filter(notification_type='ONLINE_BOOKING').count(), 1)

    def test_confirming_a_waiting_booking_for_an_archived_client_says_to_restore_first(self):
        booking = PortalBooking.objects.create(
            portal_link=self.link, service=self.physio, patient_first_name='Maria', patient_last_name='Santos',
            patient_email=EMAIL, patient_phone=PHONE, patient_date_of_birth=DOB,
            appointment_date=date.today() + timedelta(days=3), appointment_time='10:00:00', status='PENDING',
        )
        response = self.client.patch(f'/api/portal-bookings/{booking.id}/update_status/',
                                     {'status': 'CONFIRMED'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('Restore the client', response.data['warning'])
        self.assertEqual(Appointment.objects.count(), 0)


# ═══ The information-only notice ════════════════════════════════════════════════════════════════════════════════════

class PossibleDuplicateNoticeTests(OnlineBookingTestBase):

    def setUp(self):
        super().setUp()
        self.existing = self.client_record()
        response = self.book(self.form_payload(patient_email='maria.new@example.com'))
        self.assertEqual(response.status_code, 201, response.data)
        self.flagged = self.booked_for(response)
        self.appointment = Appointment.objects.get(patient=self.flagged)
        self.assertEqual(self.flagged.possible_duplicate_of_id, self.existing.id)

    def test_the_client_page_shows_the_notice_with_the_existing_clients_name_and_number(self):
        data = self.client.get(f'/api/patients/{self.flagged.id}/').data
        self.assertEqual(data['duplicate_notice'], {
            'matched': 'name, date of birth, phone',
            'other_full_name': 'Maria Santos',
            'other_patient_number': self.existing.patient_number,
        })

    def test_the_raw_link_to_the_other_client_is_never_sent(self):
        data = self.client.get(f'/api/patients/{self.flagged.id}/').data
        self.assertNotIn('possible_duplicate_of', data)
        self.assertNotIn('possible_duplicate_fields', data)

    def test_the_appointment_shows_the_same_notice(self):
        detail = self.client.get(f'/api/appointments/{self.appointment.id}/').data
        self.assertEqual(detail['patient_duplicate_notice']['other_patient_number'], self.existing.patient_number)
        listed = self.client.get('/api/appointments/', {'date': self.appointment.date.isoformat()}).data
        rows = listed['results'] if isinstance(listed, dict) and 'results' in listed else listed
        row = next(r for r in rows if r['id'] == self.appointment.id)
        self.assertEqual(row['patient_duplicate_notice']['matched'], 'name, date of birth, phone')

    def test_other_clients_and_their_appointments_have_no_notice(self):
        data = self.client.get(f'/api/patients/{self.existing.id}/').data
        self.assertIsNone(data['duplicate_notice'])
        other_appt = self._appointment(self.consult)                            # the base class patient, unflagged
        self.assertIsNone(self.client.get(f'/api/appointments/{other_appt.id}/').data['patient_duplicate_notice'])

    def test_a_user_who_cannot_see_the_existing_clients_branch_gets_the_notice_without_the_name(self):
        """Matching looks across every branch, so the notice must not name a client of a branch the viewer cannot see."""
        branch_flagged = self.book(
            self.form_payload(link=self.branch_link, patient_email='maria.branch@example.com'), link=self.branch_link,
        )
        self.assertEqual(branch_flagged.status_code, 201, branch_flagged.data)
        flagged_here = self.booked_for(branch_flagged)
        self.assertEqual(flagged_here.home_branch_id, self.branch.id)
        self.assertEqual(flagged_here.possible_duplicate_of_id, self.existing.id)     # the main clinic's client

        manager = self._user('branch.manager@example.com', 'BRANCH_MANAGER', clinic=self.branch)
        as_manager = APIClient()
        as_manager.force_authenticate(manager)
        notice = as_manager.get(f'/api/patients/{flagged_here.id}/').data['duplicate_notice']
        self.assertEqual(notice, {'matched': 'name, date of birth, phone', 'other_full_name': '', 'other_patient_number': ''})

        owner_notice = self.client.get(f'/api/patients/{flagged_here.id}/').data['duplicate_notice']
        self.assertEqual(owner_notice['other_full_name'], 'Maria Santos')

    def test_the_notice_goes_away_when_the_two_profiles_are_merged(self):
        PatientMergeService.execute_merge(self.existing.id, self.flagged.id, self.admin, 'same person')
        self.assertIsNone(self.client.get(f'/api/patients/{self.flagged.id}/', {'include_archived': 'true'}).data['duplicate_notice'])

    def test_the_notice_goes_away_when_the_other_way_round_merge_is_done(self):
        PatientMergeService.execute_merge(self.flagged.id, self.existing.id, self.admin, 'same person')
        self.assertIsNone(self.client.get(f'/api/patients/{self.flagged.id}/').data['duplicate_notice'])

    def test_the_notice_goes_away_when_the_existing_client_is_archived(self):
        self.existing.archive(archived_by_user=self.admin)
        self.assertIsNone(self.client.get(f'/api/patients/{self.flagged.id}/').data['duplicate_notice'])

    def test_the_link_cannot_be_set_or_cleared_through_the_api(self):
        response = self.client.patch(f'/api/patients/{self.flagged.id}/', {
            'possible_duplicate_of': self.patient.id, 'possible_duplicate_fields': 'x', 'first_name': 'Maria',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.possible_duplicate_of_id, self.existing.id)
        self.assertEqual(self.flagged.possible_duplicate_fields, 'name, date of birth, phone')

    def test_a_flagged_client_costs_the_client_list_no_more_queries_than_an_unflagged_one(self):
        def queries_for_the_list():
            with CaptureQueriesContext(connection) as captured:
                response = self.client.get('/api/patients/')
                self.assertEqual(response.status_code, 200)
            return len(captured)

        def add(count, flagged, tag):
            for n in range(count):
                row = self.client_record(first=f'{tag}{n}', email=f'{tag}{n}@example.com', phone=f'+63917200{n}{len(tag)}00')
                if flagged:
                    row.possible_duplicate_of = self.existing
                    row.possible_duplicate_fields = 'name'
                    row.save()

        start = queries_for_the_list()
        add(4, flagged=True, tag='Flag')
        after_flagged = queries_for_the_list()
        add(4, flagged=False, tag='Plain')
        after_plain = queries_for_the_list()
        self.assertEqual(after_flagged - start, after_plain - after_flagged)


# ═══ Owner decision: the public reply is trimmed ════════════════════════════════════════════════════════════════════

class PublicReplyTests(OnlineBookingTestBase):

    def test_a_returning_reply_shows_first_name_and_last_initial_only(self):
        self.client_record()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['patient_first_name'], 'Maria')
        self.assertEqual(response.data['patient_last_name'], 'S.')
        self.assertEqual(response.data['patient_phone'], '')
        self.assertIsNone(response.data['patient_id'])
        self.assertNotIn('Santos', json.dumps(response.data))
        self.assertNotIn(PHONE[-7:], json.dumps(response.data))

    def test_a_form_reply_never_carries_the_internal_client_number(self):
        existing = self.client_record()
        response = self.book(self.form_payload())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data['patient_id'])
        self.assertNotEqual(response.data['patient_id'], existing.id)
        # What the person typed themselves is shown back as typed.
        self.assertEqual(response.data['patient_last_name'], 'Santos')
        self.assertEqual(response.data['patient_phone'], PHONE)

    def test_the_stored_booking_keeps_the_real_name_and_phone_for_the_clinic(self):
        self.client_record()
        response = self.book(self.returning_payload())
        booking = PortalBooking.objects.get(reference_number=response.data['reference_number'])
        self.assertEqual((booking.patient_first_name, booking.patient_last_name, booking.patient_phone),
                         ('Maria', 'Santos', PHONE))

    def test_staff_still_see_the_full_booking(self):
        existing = self.client_record()
        response = self.book(self.returning_payload())
        booking = PortalBooking.objects.get(reference_number=response.data['reference_number'])
        staff = self.client.get(f'/api/portal-bookings/{booking.id}/').data
        self.assertEqual((staff['patient_last_name'], staff['patient_phone'], staff['patient_id']),
                         ('Santos', PHONE, existing.id))


# ═══ Points 1 and 2, and the owner's note: patients book appointments, not package sessions ═════════════════════════

class PackagesStayInternalTests(OnlineBookingTestBase):

    def setUp(self):
        super().setUp()
        self.holder = self.client_record()
        # Made through the staff API, as a front desk does, so the package is real in every way.
        response = self.client.post('/api/private-packages/', {
            'patient': self.holder.id, 'title': 'Neuro Rehab Program', 'price': '12000.00',
            'items': [{'service': self.physio.id, 'quantity': 6}],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.package = PrivatePackageSession.objects.get(pk=response.data['id'])
        self.template = self._template(name='Standard Physio Package', items=[(self.physio, 6)])

    def _public_payload(self):
        return self.visitor.get(f'/api/public/portal/{self.link.token}/')

    def test_the_booking_page_offers_individual_services_only(self):
        """Points 1 and 2."""
        data = self._public_payload()
        self.assertEqual(data.status_code, 200)
        text = json.dumps(data.data)
        self.assertIn('Physio Session', text)
        self.assertIn('Initial Consultation', text)
        for hidden in ('Neuro Rehab Program', 'Standard Physio Package', 'package'):
            self.assertNotIn(hidden, text.lower() if hidden == 'package' else text)

    def test_booking_for_a_client_with_a_package_books_an_appointment_and_does_not_use_the_package(self):
        usage_before = PrivatePackageSessionUsage.objects.count()
        invoices_before = Invoice.objects.count()
        response = self.book(self.returning_payload())
        self.assertEqual(response.status_code, 201, response.data)

        appointment = Appointment.objects.get(patient=self.holder, booking_source='portal')
        self.assertEqual(self.booked_for(response).id, self.holder.id)         # the same client who holds the package
        self.assertEqual(PrivatePackageSessionUsage.objects.count(), usage_before)
        self.assertEqual(Invoice.objects.count(), invoices_before)             # no covered line, no invoice
        shown = self.client.get(f'/api/appointments/{appointment.id}/').data
        self.assertIsNone(shown['private_package_id'])
        self.assertFalse(shown['is_covered_by_package'])
        package = self.client.get(f'/api/private-packages/{self.package.id}/').data
        self.assertEqual((package['used_sessions'], package['remaining_sessions']), (0, 6))

    def test_staff_can_still_assign_the_online_appointment_to_the_package_afterwards(self):
        """Allocation and tracking are internal: the front desk does it from the appointment."""
        response = self.book(self.returning_payload())
        appointment = Appointment.objects.get(patient=self.holder, booking_source='portal')
        self.assertEqual(response.status_code, 201, response.data)
        assigned = self.client.post(
            f'/api/private-packages/{self.package.id}/assign-appointment/', {'appointment': appointment.id}, format='json',
        )
        self.assertEqual(assigned.status_code, 200, assigned.data)
        self.assertEqual(PrivatePackageSessionUsage.objects.filter(appointment=appointment).count(), 1)

    def test_the_booking_reply_carries_no_package_information(self):
        response = self.book(self.returning_payload())
        text = json.dumps(response.data).lower()
        self.assertNotIn('package', text)
        self.assertNotIn('neuro rehab', text)

    @override_settings(STORAGES=TEST_STORAGES, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_the_confirmation_email_carries_no_package_information(self):
        response = self.book(self.returning_payload())          # the client who holds the package
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(mail.outbox), 1, 'the confirmation email was not sent')
        body = (mail.outbox[0].body + ''.join(alt[0] for alt in mail.outbox[0].alternatives)).lower()
        self.assertIn('appointment confirmed', body)          # the email really was sent and rendered
        self.assertNotIn('package', body)
        self.assertNotIn('neuro rehab', body)
