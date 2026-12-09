"""Final Calendar/Diary hardening (2026-12-09): O-1, O-4, O-5, O-6, S3-D (arrivals and statistics), D-2 and SEC-36.

Synthetic data only. Customer X: main clinic M, branches B1 and B2. Customer Y: main clinic Y.
  O-1  a practitioner is bookable at a branch only with an active assignment there, or at the home branch when no
       assignment row exists; the hours come from that branch (assignment schedule, or the combined schedule's
       periods at that branch). Applies to booking, edit-panel reassignment, moves, recurring and public rebooking.
  O-4  existing appointments of archived clients, archived cases and inactive practitioners stay visible and
       editable; new bookings refuse them; their appointments still make the practitioner busy.
  O-5  a cancelled appointment leaves Today's Arrivals even after arrival; the record keeps its arrival status.
  O-6  public rebooking uses the shared busy-time rule (any client, active statuses, blocks via affecting()).
  S3-D arrivals and daily statistics follow the Diary read list (Owner: every branch of the family).
  D-2  a refused recurring series creates nothing and sends nothing.
  SEC-36 socket tests: test_sec36_personal_sockets.py (kept apart so they can ship with the security deploy).
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.appointments.availability_service import (
    is_appointment_within_availability, practitioner_branch_eligibility, public_booking_busy_ranges,
)
from apps.appointments.models import Appointment, BlockAppointment, RebookingLink
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase

WED = datetime.date(2027, 1, 6)     # a Wednesday, inside the default duty days (Mon-Fri)
NEXT_WED = WED + datetime.timedelta(days=7)
APPTS = '/api/appointments/'
SMS = 'apps.appointments.sms_service.send_appointment_rescheduled_confirmation_sms'
BROADCAST_LOG = 'apps.notifications.services.notification_service.broadcast_communication_log_updated'
CONFIRM = 'apps.notifications.services.communication_service.send_booking_confirmation'


class FamilyMixin:
    """Customer X (M, B1, B2) and customer Y. Practitioners: p_m (home M), p_b1 (home B1), p_y."""

    def build(self):
        self.m = Clinic.objects.create(name='Final Synthetic M', is_main_branch=True, setup_complete=True)
        self.b1 = Clinic.objects.create(name='Final Synthetic B1', is_main_branch=False, parent_clinic=self.m,
                                        setup_complete=True)
        self.b2 = Clinic.objects.create(name='Final Synthetic B2', is_main_branch=False, parent_clinic=self.m,
                                        setup_complete=True)
        self.y = Clinic.objects.create(name='Final Synthetic Y', is_main_branch=True, setup_complete=True)
        self.owner = self.user('owner', 'OWNER', self.m, self.m)
        self.owner_y = self.user('owner-y', 'OWNER', self.y, self.y)
        self.staff_b1 = self.user('staff-b1', 'STAFF', self.m, self.b1)
        self.grant(self.staff_b1, self.m, {'diary': 'edit'})
        self.p_m = self.practitioner('pract-m', self.m)
        self.p_b1 = self.practitioner('pract-b1', self.b1)
        self.p_y = self.practitioner('pract-y', self.y, family=self.y)
        self.service = Service.objects.create(clinic=self.m, name='Final Service', duration_minutes=60,
                                              price=Decimal('100'), is_package=False, is_active=True)
        self.patient = self.new_patient(self.m)
        self.case = PatientCase.objects.create(patient=self.patient, title='Final case')

    def user(self, label, role, clinic, branch):
        user = User.objects.create_user(email=f'final-{label}-{secrets.token_hex(2)}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(12), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    @staticmethod
    def grant(user, clinic, features):
        group = PermissionGroup.objects.create(clinic=clinic, name=f'Final-{user.email}', role_template='CUSTOM')
        for key, level in features.items():
            FeaturePermission.objects.create(group=group, feature_key=key, access_level=level)
        user.permission_group = group
        user.save(update_fields=['permission_group'])

    def practitioner(self, label, branch, family=None):
        user = self.user(label, 'PRACTITIONER', family or self.m, branch)
        return Practitioner.objects.create(user=user, clinic=branch, license_number='SYN', specialization='Syn',
                                           consultation_fee=Decimal('1'))

    def new_patient(self, clinic):
        return Patient.objects.create(clinic=clinic, home_branch=clinic, first_name='Synthetic',
                                      last_name=f'Final{secrets.token_hex(3)}', date_of_birth='1990-01-01', gender='O',
                                      email='final@example.invalid', phone='+639170000000')

    def appt(self, practitioner, clinic, day=WED, hour=10, patient=None, case=None, status='SCHEDULED', **extra):
        patient = patient or self.patient
        return Appointment.objects.create(
            clinic=clinic, patient=patient, patient_case=case if case is not None else (
                self.case if patient == self.patient else None),
            practitioner=practitioner, service=self.service, date=day, start_time=datetime.time(hour),
            end_time=datetime.time(hour + 1), duration_minutes=60, status=status, **extra)

    def body(self, practitioner, clinic, hour=10, day=WED, patient=None, case=None):
        return {'clinic': clinic.id, 'patient': (patient or self.patient).id,
                'patient_case': (case or self.case).id, 'practitioner': practitioner.id,
                'service': self.service.id, 'appointment_type': 'THERAPY', 'date': str(day),
                'start_time': f'{hour:02d}:00:00', 'end_time': f'{hour + 1:02d}:00:00', 'duration_minutes': 60}

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client


class HardeningBase(FamilyMixin, TestCase):

    def setUp(self):
        mock.patch(CONFIRM).start()
        self.addCleanup(mock.patch.stopall)
        self.build()
        self.client = self.as_user(self.owner)

    def deactivate(self, practitioner):
        practitioner.user.is_active = False
        practitioner.user.save(update_fields=['is_active'])

    def archive(self, patient):
        patient.archive(self.owner)


# ── O-1 ──────────────────────────────────────────────────────────────────────

class BranchAssignmentTests(HardeningBase):

    def test_home_branch_without_assignment_row_is_bookable(self):
        r = self.client.post(APPTS, self.body(self.p_m, self.m), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_other_branch_without_assignment_is_refused(self):
        r = self.client.post(APPTS, self.body(self.p_m, self.b1), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('not assigned', str(r.data))
        self.assertEqual(Appointment.objects.count(), 0)

    def test_active_assignment_allows_the_branch(self):
        UserBranchAccess.objects.create(user=self.p_m.user, branch=self.b1, is_active=True)
        r = self.client.post(APPTS, self.body(self.p_m, self.b1), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_inactive_assignment_refuses_even_the_home_branch(self):
        UserBranchAccess.objects.create(user=self.p_m.user, branch=self.m, is_active=False)
        ok, msg = practitioner_branch_eligibility(self.p_m, self.m)
        self.assertFalse(ok)
        r = self.client.post(APPTS, self.body(self.p_m, self.m), format='json')
        self.assertEqual(r.status_code, 400, r.data)

    def test_combined_schedule_counts_only_the_branch_periods(self):
        # Wednesday: 8:00 AM - 12:00 PM at M (no branch_id: the home branch), 1:00 PM - 5:00 PM at B1.
        self.p_m.duty_schedule = {'Wed': [{'start': '08:00', 'end': '12:00'},
                                          {'start': '13:00', 'end': '17:00', 'branch_id': self.b1.id}]}
        self.p_m.save(update_fields=['duty_schedule'])
        # An assignment row without its own schedule: the combined schedule's B1 periods apply.
        UserBranchAccess.objects.create(user=self.p_m.user, branch=self.b1, is_active=True)
        check = lambda clinic, hour: is_appointment_within_availability(
            self.p_m, WED, datetime.time(hour), 60, branch=clinic)[0]
        self.assertTrue(check(self.m, 9))
        self.assertFalse(check(self.m, 14))     # the afternoon is at B1
        self.assertTrue(check(self.b1, 14))
        self.assertFalse(check(self.b1, 9))     # the morning is at M

    def test_edit_panel_reassignment_is_checked(self):
        a = self.appt(self.p_b1, self.b1)
        r = self.client.patch(f'{APPTS}{a.id}/edit/', {'practitioner': self.p_m.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('not assigned', str(r.data))
        a.refresh_from_db()
        self.assertEqual(a.practitioner_id, self.p_b1.id)
        UserBranchAccess.objects.create(user=self.p_m.user, branch=self.b1, is_active=True)
        r = self.client.patch(f'{APPTS}{a.id}/edit/', {'practitioner': self.p_m.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_edit_panel_reassignment_refuses_a_busy_practitioner(self):
        self.appt(self.p_m, self.m, hour=10)
        a = self.appt(self.p_b1, self.b1, hour=10, patient=self.new_patient(self.m))
        UserBranchAccess.objects.create(user=self.p_m.user, branch=self.b1, is_active=True)
        r = self.client.patch(f'{APPTS}{a.id}/edit/', {'practitioner': self.p_m.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('overlaps', str(r.data))

    def test_move_to_an_unassigned_branch_is_refused_but_a_note_edit_is_not(self):
        a = self.appt(self.p_m, self.m)
        r = self.client.patch(f'{APPTS}{a.id}/', {'clinic': self.b1.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        a.refresh_from_db()
        self.assertEqual(a.clinic_id, self.m.id)
        # An appointment that is already somewhere the practitioner no longer works can still get a note.
        legacy = self.appt(self.p_m, self.b2, hour=14, patient=self.new_patient(self.m))
        r = self.client.patch(f'{APPTS}{legacy.id}/', {'notes': 'Synthetic note'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_drag_to_a_new_time_rechecks_the_branch(self):
        legacy = self.appt(self.p_m, self.b2, hour=9)       # created before O-1: no assignment at B2
        r = self.client.patch(f'{APPTS}{legacy.id}/', {'start_time': '11:00:00', 'end_time': '12:00:00'},
                              format='json')
        self.assertEqual(r.status_code, 400, r.data)

    def test_recurring_needs_the_branch_assignment(self):
        r = self.client.post(f'{APPTS}create_recurring/', {
            'service_id': self.service.id, 'duration_minutes': 60, 'dates': [str(WED)],
            'practitioner_id': self.p_m.id, 'start_time': '10:00', 'patient_id': self.patient.id,
            'clinic_id': self.b1.id, 'patient_case': self.case.id, 'is_rebook': True}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(Appointment.objects.count(), 0)


# ── O-4 ──────────────────────────────────────────────────────────────────────

class ArchivedAndInactiveTests(HardeningBase):

    def calendar_ids(self, client=None):
        r = (client or self.client).get(f'{APPTS}calendar/', {'start_date': str(WED), 'end_date': str(WED)})
        self.assertEqual(r.status_code, 200, r.data)
        return {row['id'] for row in r.data['results']}

    def test_existing_appointments_stay_visible(self):
        archived_client = self.new_patient(self.m)
        a1 = self.appt(self.p_m, self.m, hour=8, patient=archived_client)
        self.archive(archived_client)
        a2 = self.appt(self.p_m, self.m, hour=10)
        self.case.is_archived = True
        self.case.save(update_fields=['is_archived'])
        former = self.practitioner('pract-former', self.m)
        a3 = self.appt(former, self.m, hour=13, patient=self.new_patient(self.m))
        self.deactivate(former)
        ids = self.calendar_ids()
        self.assertTrue({a1.id, a2.id, a3.id} <= ids)
        for a in (a1, a2, a3):
            self.assertEqual(self.client.get(f'{APPTS}{a.id}/').status_code, 200)
        r = self.client.get(APPTS, {'start_date': str(WED), 'end_date': str(WED), 'page_size': 100})
        rows = r.data.get('results', r.data) if isinstance(r.data, dict) else r.data
        self.assertTrue({a1.id, a2.id, a3.id} <= {row['id'] for row in rows})

    def test_other_customer_still_sees_nothing(self):
        archived_client = self.new_patient(self.m)
        a = self.appt(self.p_m, self.m, patient=archived_client)
        self.archive(archived_client)
        self.assertNotIn(a.id, self.calendar_ids(self.as_user(self.owner_y)))
        self.assertEqual(self.as_user(self.owner_y).get(f'{APPTS}{a.id}/').status_code, 404)

    def test_new_bookings_refuse_archived_clients_and_inactive_practitioners(self):
        self.archive(self.patient)
        r = self.client.post(APPTS, self.body(self.p_m, self.m), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('archived', str(r.data))
        other = self.new_patient(self.m)
        other_case = PatientCase.objects.create(patient=other, title='Other case')
        self.deactivate(self.p_m)
        r = self.client.post(APPTS, self.body(self.p_m, self.m, patient=other, case=other_case), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('no longer active', str(r.data))
        self.assertEqual(Appointment.objects.count(), 0)

    def test_removed_practitioner_role_counts_as_inactive(self):
        self.p_m.user.role = 'STAFF'
        self.p_m.user.roles = ['STAFF']
        self.p_m.user.save()
        r = self.client.post(APPTS, self.body(self.p_m, self.m), format='json')
        self.assertEqual(r.status_code, 400, r.data)

    def test_existing_records_remain_editable_and_cancellable(self):
        a = self.appt(self.p_m, self.m)
        self.archive(self.patient)
        self.deactivate(self.p_m)
        r = self.client.patch(f'{APPTS}{a.id}/', {'notes': 'Synthetic follow-up'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.client.patch(f'{APPTS}{a.id}/edit/', {'chief_complaint': 'Synthetic'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        with mock.patch('apps.appointments.views.send_appointment_cancellation_email', return_value=(True, None)):
            r = self.client.post(f'{APPTS}{a.id}/cancel/', {'cancellation_reason': 'Synthetic'}, format='json')
        self.assertIn(r.status_code, (200, 201), r.data)
        a.refresh_from_db()
        self.assertEqual(a.status, 'CANCELLED')

    def test_reassigning_to_an_inactive_practitioner_is_refused(self):
        a = self.appt(self.p_b1, self.b1)
        former = self.practitioner('pract-former-b1', self.b1)
        self.deactivate(former)
        r = self.client.patch(f'{APPTS}{a.id}/edit/', {'practitioner': former.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('no longer active', str(r.data))

    def test_archived_clients_appointments_still_block_the_practitioner(self):
        archived_client = self.new_patient(self.m)
        self.appt(self.p_m, self.m, patient=archived_client)
        self.archive(archived_client)
        r = self.client.post(APPTS, self.body(self.p_m, self.m), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('overlaps', str(r.data))

    def test_recurring_refuses_archived_client_and_inactive_practitioner(self):
        self.archive(self.patient)
        r = self.client.post(f'{APPTS}create_recurring/', {
            'service_id': self.service.id, 'duration_minutes': 60, 'dates': [str(WED)],
            'practitioner_id': self.p_m.id, 'start_time': '10:00', 'patient_id': self.patient.id,
            'clinic_id': self.m.id, 'patient_case': self.case.id, 'is_rebook': True}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('archived', r.data['error'])
        self.assertEqual(Appointment.objects.count(), 0)


# ── O-5 and S3-D ─────────────────────────────────────────────────────────────

class ArrivalsTests(HardeningBase):

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.pract_b1_user = self.p_b1.user

    def arrived(self, practitioner, clinic, hour, status='CHECKED_IN', patient=None):
        return self.appt(practitioner, clinic, day=self.today, hour=hour, status=status,
                         patient=patient or self.new_patient(self.m), arrival_status='ARRIVED')

    def arrival_ids(self, user):
        r = self.as_user(user).get(f'{APPTS}today-arrivals/')
        self.assertEqual(r.status_code, 200, r.data)
        return [row['id'] for row in r.data]

    def test_cancelled_after_arrival_leaves_the_list_and_keeps_history(self):
        kept = self.arrived(self.p_m, self.m, 8)
        gone = self.arrived(self.p_m, self.m, 9)
        gone.status = 'CANCELLED'
        gone.save(update_fields=['status'])
        ids = self.arrival_ids(self.owner)
        self.assertIn(kept.id, ids)
        self.assertNotIn(gone.id, ids)
        gone.refresh_from_db()
        self.assertEqual(gone.arrival_status, 'ARRIVED')     # history kept on the record

    def test_archived_clients_arrival_is_listed(self):
        a = self.arrived(self.p_m, self.m, 8)
        self.archive(a.patient)
        self.assertIn(a.id, self.arrival_ids(self.owner))

    def test_arrivals_follow_the_diary_read_list(self):
        at_m = self.arrived(self.p_m, self.m, 8)
        at_b1 = self.arrived(self.p_b1, self.b1, 9)
        at_b2 = self.arrived(self.p_m, self.b2, 10)
        at_y = self.arrived(self.p_y, self.y, 11, patient=self.new_patient(self.y))
        self.assertEqual(set(self.arrival_ids(self.owner)), {at_m.id, at_b1.id, at_b2.id})
        self.assertEqual(self.arrival_ids(self.staff_b1), [at_b1.id])
        self.assertEqual(self.arrival_ids(self.pract_b1_user), [at_b1.id])
        self.assertEqual(self.arrival_ids(self.owner_y), [at_y.id])

    def test_branch_manager_extra_branch_at_view_is_included(self):
        bm = self.user('bm', 'BRANCH_MANAGER', self.m, self.b1)
        UserBranchAccess.objects.create(user=bm, branch=self.b1, is_managed=True)
        self.grant(bm, self.m, {'diary': 'edit', 'diary_other_branches': 'view'})
        bm.extra_diary_branches.add(self.b2)
        at_b1 = self.arrived(self.p_b1, self.b1, 9)
        at_b2 = self.arrived(self.p_m, self.b2, 10)
        self.arrived(self.p_m, self.m, 8)
        self.assertEqual(set(self.arrival_ids(bm)), {at_b1.id, at_b2.id})

    def test_daily_stats_follow_the_diary_read_list(self):
        params = lambda clinic: {'start_date': str(WED), 'end_date': str(WED), 'clinic_branch': clinic.id}
        self.assertEqual(self.as_user(self.staff_b1).get(f'{APPTS}daily_stats/', params(self.b1)).status_code, 200)
        self.assertEqual(self.as_user(self.staff_b1).get(f'{APPTS}daily_stats/', params(self.b2)).status_code, 403)
        self.assertEqual(self.as_user(self.staff_b1).get(f'{APPTS}daily_stats/', params(self.y)).status_code, 404)
        for clinic in (self.m, self.b1, self.b2):
            self.assertEqual(self.client.get(f'{APPTS}daily_stats/', params(clinic)).status_code, 200)


# ── D-2 ──────────────────────────────────────────────────────────────────────

class RecurringSideEffectTests(HardeningBase):

    def test_refused_series_sends_nothing(self):
        self.appt(self.p_m, self.m, day=NEXT_WED, hour=10, patient=self.new_patient(self.m))
        before = Appointment.objects.count()
        with mock.patch('apps.appointments.views.emit_calendar_event') as emit:
            r = self.client.post(f'{APPTS}create_recurring/', {
                'service_id': self.service.id, 'duration_minutes': 60, 'dates': [str(WED), str(NEXT_WED)],
                'practitioner_id': self.p_m.id, 'start_time': '10:00', 'patient_id': self.patient.id,
                'clinic_id': self.m.id, 'patient_case': self.case.id, 'is_rebook': True}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual([d['date'] for d in r.data['unavailable_dates']], [str(NEXT_WED)])
        self.assertEqual(Appointment.objects.count(), before)
        emit.assert_not_called()
        self.assertEqual(len(mail.outbox), 0)


# ── O-6 ──────────────────────────────────────────────────────────────────────

class PublicRebookingTests(HardeningBase):

    def setUp(self):
        super().setUp()
        mock.patch(SMS).start()
        mock.patch(BROADCAST_LOG).start()
        self.original = self.appt(self.p_m, self.m, day=WED, hour=8)
        self.link = RebookingLink.objects.create(patient=self.patient, appointment=self.original)
        self.public = APIClient()

    def url(self, suffix=''):
        return f'{APPTS}rebook/{self.link.token}/{suffix}'

    def rebook(self, day=NEXT_WED, start='10:00', end='11:00'):
        return self.public.post(self.url(), {'date': str(day), 'start_time': start, 'end_time': end}, format='json')

    def slot_starts(self, day=NEXT_WED):
        r = self.public.get(self.url('slots/'), {'date': str(day)})
        self.assertEqual(r.status_code, 200, r.data)
        return {s['start_time'][:5] if isinstance(s, dict) else str(s)[:5] for s in r.data['slots']}

    def block(self, visibility, created_by=None, practitioner=None, users=()):
        b = BlockAppointment.objects.create(clinic=self.m, event_name='Synthetic block', date=NEXT_WED,
                                            start_time=datetime.time(10), end_time=datetime.time(11),
                                            visibility_type=visibility, created_by=created_by,
                                            practitioner=practitioner)
        if users:
            b.visible_to_users.set(users)
        return b

    def test_free_slot_books_and_the_server_sets_the_end(self):
        self.assertIn('10:00', self.slot_starts())
        r = self.rebook(end='10:15')      # a shortened end from the browser is ignored
        self.assertEqual(r.status_code, 201, r.data)
        new = Appointment.objects.get(pk=r.data['appointment_id'])
        self.assertEqual(new.end_time, datetime.time(11))

    def test_selected_block_including_the_practitioner_refuses(self):
        self.block('SELECTED', created_by=self.owner, users=[self.p_m.user])
        self.assertNotIn('10:00', self.slot_starts())
        self.assertEqual(self.rebook().status_code, 409)

    def test_another_users_private_block_does_not_refuse(self):
        self.block('SELF', created_by=self.staff_b1)
        self.assertIn('10:00', self.slot_starts())
        self.assertEqual(self.rebook().status_code, 201)

    def test_practitioners_own_private_block_refuses(self):
        self.block('SELF', created_by=self.p_m.user)
        self.assertEqual(self.rebook().status_code, 409)

    def test_archived_clients_appointment_conflicts_and_completed_does_not(self):
        other = self.new_patient(self.m)
        self.appt(self.p_m, self.b1, day=NEXT_WED, hour=10, patient=other)   # another branch counts too
        self.archive(other)
        self.assertNotIn('10:00', self.slot_starts())
        self.assertEqual(self.rebook().status_code, 409)
        self.assertEqual(self.rebook(start='13:00', end='14:00').status_code, 201)

    def test_completed_appointment_does_not_conflict(self):
        self.appt(self.p_m, self.m, day=NEXT_WED, hour=10, patient=self.new_patient(self.m), status='COMPLETED')
        self.assertIn('10:00', self.slot_starts())
        self.assertEqual(self.rebook().status_code, 201)

    def test_past_date_is_refused(self):
        r = self.rebook(day=timezone.localdate() - datetime.timedelta(days=1))
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data['code'], 'invalid_time')

    def test_archived_client_or_inactive_practitioner_cannot_rebook(self):
        self.archive(self.patient)
        self.assertEqual(self.slot_starts(), set())
        r = self.rebook()
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data['code'], 'not_bookable')
        self.patient.restore()
        self.deactivate(self.p_m)
        self.assertEqual(self.rebook().data['code'], 'not_bookable')

    def test_outside_branch_hours_is_refused(self):
        r = self.rebook(start='20:00', end='21:00')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data['code'], 'outside_availability')

    def test_slots_and_post_share_the_busy_rule(self):
        self.block('ALL')
        busy = public_booking_busy_ranges(self.p_m, self.m, NEXT_WED, exclude_appointment_id=self.original.id)
        self.assertIn((600, 660), busy)
        self.assertNotIn('10:00', self.slot_starts())
        self.assertEqual(self.rebook().status_code, 409)
