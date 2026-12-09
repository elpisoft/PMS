"""S3-A (SEC-28, policy D-2): no one but the Owner may create a Diary record in, or move one into, a branch whose Diary
they may not change. Branch checks run in addition to the R-30 customer boundary, never instead of it.

Two unrelated customers with synthetic data:
  X: main clinic X, branches B1 and B2, and an inactive branch B3.
     Owner; Staff at B1 (Diary edit); multi-clinic Frontdesk at B1 and B2; Branch Manager of B1 with B2 as an extra
     Diary branch at View; Branch Manager of the main clinic with B2 as an extra Diary branch at Edit; a practitioner
     at the main clinic, B1 and B2. One client per clinic (home branch = that clinic) with a case.
  Y: main clinic Y and branch Y1 with an Owner, a Staff user, a practitioner and a client.

Requests use real SimpleJWT access tokens. Booking confirmations, cancellation emails and calendar socket events are
patched and counted; after every refused request the database is compared with its state before.
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.appointments.models import Appointment, BlockAppointment, CalendarNote
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase, PortalBooking, PortalLink
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 1, 6)   # a Wednesday, inside the default duty days
APPTS = '/api/appointments/'
BLOCKS = '/api/block-appointments/'
NOTES = '/api/calendar-notes/'
CONFIRM = 'apps.notifications.services.communication_service.send_booking_confirmation'
EMIT = 'apps.appointments.views.emit_calendar_event'
CANCEL_EMAIL = 'apps.appointments.views.send_appointment_cancellation_email'
OCCUPANCY = 'apps.appointments.occupancy_events.emit_occupancy_update'
VIEW_ONLY = "You have view-only access to this branch's Diary."
NO_WRITE = "You do not have permission to change this branch's Diary."


class DiaryBranchWriteBase(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('B1', 'B2', 'B3')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'S3A Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {'M': main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'S3A Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            first = clinics[branches[0]]
            staff = cls._user(f'staff-{fam}', 'STAFF', main, first)
            cls._grant(staff, main, {'diary': 'edit'})
            service = Service.objects.create(clinic=main, name=f'S3A Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            pracs, pract_users, patients, cases = {}, {}, {}, {}
            for key in [k for k in clinics if k != 'B3']:
                clinic = clinics[key]
                pract_users[key] = cls._user(f'pract-{fam}{key}', 'PRACTITIONER', main, clinic)
                pracs[key] = Practitioner.objects.create(user=pract_users[key], clinic=clinic, license_number='SYN',
                                                         specialization='Syn', consultation_fee=Decimal('1'))
                patients[key] = Patient.objects.create(
                    clinic=main, home_branch=clinic, first_name='Synthetic', last_name=f'S3A{fam}{key}',
                    date_of_birth='1990-01-01', gender='O', email=f's3a-{fam.lower()}{key.lower()}@example.invalid',
                    phone='+639170000000')
                cases[key] = PatientCase.objects.create(patient=patients[key], title=f'S3A-{fam}{key}-{secrets.token_hex(3)}')
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, staff=staff, service=service, pracs=pracs,
                              pract_users=pract_users, patients=patients, cases=cases)
        x = cls.f['X']
        Clinic.objects.filter(pk=x['clinics']['B3'].pk).update(is_active=False)
        # Multi-clinic Frontdesk: works at B1 and B2 (UserBranchAccess rows, as work_branch_ids writes them).
        cls.multi = cls._user('multi-X', 'STAFF', x['main'], x['clinics']['B1'])
        cls._grant(cls.multi, x['main'], {'diary': 'edit'})
        for b in ('B1', 'B2'):
            UserBranchAccess.objects.create(user=cls.multi, branch=x['clinics'][b], is_active=True)
        # Branch Manager of B1 with B2 as an extra Diary branch at View.
        cls.bm_view = cls._user('bm-view-X', 'BRANCH_MANAGER', x['main'], x['clinics']['B1'])
        UserBranchAccess.objects.create(user=cls.bm_view, branch=x['clinics']['B1'], is_managed=True)
        cls._grant(cls.bm_view, x['main'], {'diary': 'edit', 'diary_other_branches': 'view'})
        cls.bm_view.extra_diary_branches.add(x['clinics']['B2'])
        # Branch Manager of the main clinic with B2 as an extra Diary branch at Edit.
        cls.bm_edit = cls._user('bm-edit-X', 'BRANCH_MANAGER', x['main'], x['main'])
        UserBranchAccess.objects.create(user=cls.bm_edit, branch=x['main'], is_managed=True)
        cls._grant(cls.bm_edit, x['main'], {'diary': 'edit', 'diary_other_branches': 'edit'})
        cls.bm_edit.extra_diary_branches.add(x['clinics']['B2'])

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f's3a-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    @staticmethod
    def _grant(user, clinic, features):
        group = PermissionGroup.objects.create(clinic=clinic, name=f'S3A-{user.email}', role_template='CUSTOM')
        for key, level in features.items():
            FeaturePermission.objects.create(group=group, feature_key=key, access_level=level)
        user.permission_group = group
        user.save(update_fields=['permission_group'])

    def setUp(self):
        mail.outbox = []
        self.confirm = mock.patch(CONFIRM).start()
        self.emit = mock.patch(EMIT).start()
        self.cancel_email = mock.patch(CANCEL_EMAIL, return_value=(True, None)).start()
        mock.patch(OCCUPANCY).start()
        self.addCleanup(mock.patch.stopall)

    def api(self, user):
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def x(self, key='B1'):
        return self.f['X']['clinics'][key]

    def booking(self, clinic_key, hour=10, fam='X', patient_key=None, pract_key=None, **override):
        d = self.f[fam]
        patient_key = patient_key or clinic_key
        pract_key = pract_key or clinic_key
        body = {'clinic': d['clinics'][clinic_key].id, 'patient': d['patients'][patient_key].id,
                'patient_case': d['cases'][patient_key].id, 'practitioner': d['pracs'][pract_key].id,
                'service': d['service'].id, 'appointment_type': 'THERAPY', 'date': str(DAY),
                'start_time': f'{hour:02d}:00:00', 'end_time': f'{hour + 1:02d}:00:00', 'duration_minutes': 60}
        body.update(override)
        return body

    def appointment(self, clinic_key, hour=8, patient_key=None, pract_key=None):
        d = self.f['X']
        patient_key = patient_key or clinic_key
        return Appointment.objects.create(
            clinic=d['clinics'][clinic_key], patient=d['patients'][patient_key], patient_case=d['cases'][patient_key],
            practitioner=d['pracs'][pract_key or clinic_key], service=d['service'], date=DAY,
            start_time=datetime.time(hour), end_time=datetime.time(hour + 1), status='SCHEDULED')

    def state(self):
        return dict(
            appts=sorted(Appointment.objects.values_list('id', 'clinic_id', 'practitioner_id', 'patient_id', 'status')),
            blocks=sorted(BlockAppointment.objects.values_list('id', 'clinic_id', 'is_deleted')),
            notes=sorted(CalendarNote.objects.values_list('id', 'clinic_id', 'practitioner_id')),
            bookings=sorted(PortalBooking.objects.values_list('id', 'status', 'appointment_id')),
            patients=Patient.objects.count(),
        )

    def assertRefused(self, response, before, status_code=403, field=None, message=None):
        self.assertEqual(response.status_code, status_code, getattr(response, 'data', None))
        if field:
            self.assertIn(field, response.data)
        if message:
            self.assertEqual(str(response.data.get('detail')), message)
        self.assertEqual(self.state(), before)
        self.confirm.assert_not_called()
        self.emit.assert_not_called()
        self.cancel_email.assert_not_called()
        self.assertEqual(mail.outbox, [])


class AppointmentCreateTests(DiaryBranchWriteBase):

    def test_owner_books_in_main_clinic_and_every_branch(self):
        owner = self.api(self.f['X']['owner'])
        for key in ('M', 'B1', 'B2'):   # one practitioner per clinic, so the same hour does not overlap
            with self.subTest(clinic=key):
                r = owner.post(APPTS, self.booking(key, 10), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                self.assertEqual(Appointment.objects.get(pk=r.data['id']).clinic_id, self.x(key).id)

    def test_staff_books_in_own_branch(self):
        r = self.api(self.f['X']['staff']).post(APPTS, self.booking('B1'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.confirm.assert_called_once()

    def test_staff_cannot_book_in_another_branch_or_the_main_clinic(self):
        staff = self.api(self.f['X']['staff'])
        for key in ('B2', 'M'):
            with self.subTest(clinic=key):
                before = self.state()
                self.assertRefused(staff.post(APPTS, self.booking(key), format='json'), before, message=NO_WRITE)

    def test_booking_without_a_clinic_is_refused_and_creates_nothing(self):
        body = self.booking('B2')
        del body['clinic']   # 'clinic' is a required field: no path fills it in from the practitioner
        before = self.state()
        self.assertRefused(self.api(self.f['X']['staff']).post(APPTS, body, format='json'), before,
                           status_code=400, field='clinic')

    def test_staff_cannot_book_a_client_of_a_branch_they_cannot_change(self):
        before = self.state()
        r = self.api(self.f['X']['staff']).post(APPTS, self.booking('B1', patient_key='B2'), format='json')
        self.assertRefused(r, before, status_code=400, field='patient')

    def test_visiting_client_with_an_appointment_in_the_branch_can_be_rebooked(self):
        self.appointment('B1', hour=8, patient_key='B2', pract_key='B1')   # booked earlier by the Owner
        r = self.api(self.f['X']['staff']).post(APPTS, self.booking('B1', patient_key='B2'), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_multi_clinic_frontdesk_books_in_each_assigned_branch_only(self):
        multi = self.api(self.multi)
        for i, key in enumerate(('B1', 'B2')):
            with self.subTest(clinic=key):
                self.assertEqual(multi.post(APPTS, self.booking(key, 10 + i), format='json').status_code, 201)
        self.confirm.reset_mock(); self.emit.reset_mock()
        before = self.state()
        self.assertRefused(multi.post(APPTS, self.booking('M', 14), format='json'), before)

    def test_branch_manager_books_in_managed_branch_not_in_view_only_branch(self):
        bm = self.api(self.bm_view)
        self.assertEqual(bm.post(APPTS, self.booking('B1'), format='json').status_code, 201)
        self.confirm.reset_mock(); self.emit.reset_mock()
        before = self.state()
        self.assertRefused(bm.post(APPTS, self.booking('B2', 11), format='json'), before, message=VIEW_ONLY)

    def test_branch_manager_books_in_extra_branch_at_edit_level(self):
        r = self.api(self.bm_edit).post(APPTS, self.booking('B2'), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_practitioner_books_in_own_branch_only(self):
        pract = self.api(self.f['X']['pract_users']['B2'])
        self.assertEqual(pract.post(APPTS, self.booking('B2'), format='json').status_code, 201)
        self.confirm.reset_mock(); self.emit.reset_mock()
        before = self.state()
        self.assertRefused(pract.post(APPTS, self.booking('B1', 11), format='json'), before)

    def test_foreign_customer_references_still_answer_like_unknown_ids(self):
        staff = self.api(self.f['X']['staff'])
        y = self.f['Y']
        for field, value in (('clinic', y['clinics']['Y1'].id), ('patient', y['patients']['Y1'].id),
                             ('practitioner', y['pracs']['Y1'].id), ('patient_case', y['cases']['Y1'].id)):
            with self.subTest(field=field):
                before = self.state()
                r = staff.post(APPTS, self.booking('B1', **{field: value}), format='json')
                self.assertRefused(r, before, status_code=400, field=field)
        before = self.state()
        r = self.api(self.f['X']['owner']).post(APPTS, self.booking('Y1', fam='Y'), format='json')
        self.assertRefused(r, before, status_code=400, field='clinic')


class AppointmentUpdateTests(DiaryBranchWriteBase):

    def assign_everywhere(self, appt):
        # O-1 (2026-12-09): a move is a reschedule at the new branch, so the practitioner needs an assignment there.
        # Given here so these tests keep checking the branch-write rule (S3-A), not the assignment rule.
        for key in ('M', 'B1', 'B2', 'B3'):
            UserBranchAccess.objects.get_or_create(user=appt.practitioner.user, branch=self.x(key),
                                                   defaults={'is_active': True})

    def test_owner_moves_appointments_between_own_branches(self):
        appt = self.appointment('B1')
        self.assign_everywhere(appt)
        owner = self.api(self.f['X']['owner'])
        # B3 is inactive: the customer boundary still allows the move (unchanged). Afterwards the row is outside the
        # Diary queryset (get_all_branches leaves out inactive branches), so it is the last move here.
        for key in ('B2', 'M', 'B1', 'B3'):
            with self.subTest(to=key):
                r = owner.patch(f'{APPTS}{appt.id}/', {'clinic': self.x(key).id}, format='json')
                self.assertEqual(r.status_code, 200, r.data)
                appt.refresh_from_db()
                self.assertEqual(appt.clinic_id, self.x(key).id)

    def test_users_cannot_move_an_appointment_into_a_branch_they_cannot_change(self):
        # The appointment's practitioner (the main clinic's) is assigned everywhere and is none of the users below, so
        # the only rule that can refuse these moves is the branch-write rule.
        appt = self.appointment('B1', pract_key='M')
        self.assign_everywhere(appt)
        for label, user, to, message in (
            ('Staff B1 -> B2', self.f['X']['staff'], 'B2', NO_WRITE),
            ('Staff B1 -> main', self.f['X']['staff'], 'M', NO_WRITE),
            ('Branch Manager -> view-only B2', self.bm_view, 'B2', VIEW_ONLY),
            ('Practitioner B1 -> B2', self.f['X']['pract_users']['B1'], 'B2', NO_WRITE),
        ):
            with self.subTest(label):
                before = self.state()
                r = self.api(user).patch(f'{APPTS}{appt.id}/', {'clinic': self.x(to).id}, format='json')
                self.assertRefused(r, before, message=message)
        before = self.state()
        r = self.api(self.f['X']['staff']).put(f'{APPTS}{appt.id}/', self.booking('B2'), format='json')
        self.assertRefused(r, before)

    def test_edits_inside_an_editable_branch_still_work(self):
        appt = self.appointment('B1')
        r = self.api(self.f['X']['staff']).patch(f'{APPTS}{appt.id}/', {'notes': 'S3A edit',
                                                                        'start_time': '13:00:00',
                                                                        'end_time': '14:00:00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.api(self.bm_view).patch(f'{APPTS}{appt.id}/', {'notes': 'S3A edit 2'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        # An unchanged reference to a client of another branch does not block other edits of an older row.
        visiting = self.appointment('B1', hour=15, patient_key='B2', pract_key='B1')
        r = self.api(self.f['X']['staff']).patch(f'{APPTS}{visiting.id}/', {'notes': 'kept', 'patient':
                                                                            self.f['X']['patients']['B2'].id},
                                                 format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_appointments_of_other_branches_stay_out_of_reach(self):
        appt = self.appointment('B2')
        before = self.state()
        r = self.api(self.f['X']['staff']).patch(f'{APPTS}{appt.id}/', {'clinic': self.x('B1').id}, format='json')
        self.assertRefused(r, before, status_code=404)
        r = self.api(self.bm_view).patch(f'{APPTS}{appt.id}/', {'notes': 'x'}, format='json')
        self.assertRefused(r, before, status_code=404)

    def test_update_cannot_switch_to_a_client_of_another_branch(self):
        appt = self.appointment('B1')
        before = self.state()
        r = self.api(self.f['X']['staff']).patch(
            f'{APPTS}{appt.id}/', {'patient': self.f['X']['patients']['B2'].id,
                                   'patient_case': self.f['X']['cases']['B2'].id}, format='json')
        self.assertRefused(r, before, status_code=400, field='patient')

    def test_edit_action_checks_a_new_practitioner(self):
        appt = self.appointment('B1')
        staff = self.api(self.f['X']['staff'])
        for key in ('B2', 'M'):
            with self.subTest(practitioner=key):
                before = self.state()
                r = staff.patch(f'{APPTS}{appt.id}/edit/', {'practitioner': self.f['X']['pracs'][key].id}, format='json')
                self.assertRefused(r, before, status_code=400, field='practitioner')
        r = staff.patch(f'{APPTS}{appt.id}/edit/', {'notes': 'S3A'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        owner = self.api(self.f['X']['owner'])
        # O-1 (2026-12-09): the Owner too needs a practitioner assigned to the appointment's branch.
        r = owner.patch(f'{APPTS}{appt.id}/edit/', {'practitioner': self.f['X']['pracs']['B2'].id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('not assigned', str(r.data['practitioner']))
        UserBranchAccess.objects.get_or_create(user=self.f['X']['pracs']['B2'].user, branch=appt.clinic,
                                               defaults={'is_active': True})
        r = owner.patch(f'{APPTS}{appt.id}/edit/', {'practitioner': self.f['X']['pracs']['B2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_foreign_customer_moves_still_answer_like_unknown_ids(self):
        appt = self.appointment('B1')
        before = self.state()
        r = self.api(self.f['X']['owner']).patch(f'{APPTS}{appt.id}/', {'clinic': self.f['Y']['clinics']['Y1'].id},
                                                 format='json')
        self.assertRefused(r, before, status_code=400, field='clinic')


class RecurringAndBulkTests(DiaryBranchWriteBase):

    def recurring(self, clinic_key, patient_key=None, pract_key=None):
        d = self.f['X']
        patient_key = patient_key or clinic_key
        return {'clinic_id': d['clinics'][clinic_key].id, 'patient_id': d['patients'][patient_key].id,
                'patient_case_id': d['cases'][patient_key].id, 'practitioner_id': d['pracs'][pract_key or clinic_key].id,
                'service_id': d['service'].id, 'dates': [str(DAY), str(DAY + datetime.timedelta(days=7))],
                'start_time': '10:00', 'end_time': '11:00', 'duration_minutes': 60}

    def test_recurring_series_stays_in_editable_branches(self):
        staff = self.api(self.f['X']['staff'])
        before = self.state()
        self.assertRefused(staff.post(f'{APPTS}create_recurring/', self.recurring('B2'), format='json'), before)
        self.assertRefused(staff.post(f'{APPTS}create_recurring/', self.recurring('B1', patient_key='B2'),
                                      format='json'), before, status_code=400, field='patient')
        self.assertRefused(self.api(self.bm_view).post(f'{APPTS}create_recurring/', self.recurring('B2'),
                                                       format='json'), before, message=VIEW_ONLY)
        r = staff.post(f'{APPTS}create_recurring/', self.recurring('B1'), format='json')
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertEqual(Appointment.objects.filter(clinic=self.x('B1'), patient=self.f['X']['patients']['B1']).count(), 2)

    def test_bulk_cancel_only_reaches_editable_appointments_of_own_customer(self):
        own, other_branch = self.appointment('B1'), self.appointment('B2')
        y = self.f['Y']
        foreign = Appointment.objects.create(clinic=y['clinics']['Y1'], patient=y['patients']['Y1'],
                                             patient_case=y['cases']['Y1'], practitioner=y['pracs']['Y1'],
                                             service=y['service'], date=DAY, start_time=datetime.time(8),
                                             end_time=datetime.time(9), status='SCHEDULED')
        before = self.state()
        r = self.api(self.f['X']['staff']).post(f'{APPTS}bulk_cancel/', {
            'appointment_ids': [other_branch.id, foreign.id], 'cancellation_reason': 'S3A'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertRefused(r, before, status_code=200)
        r = self.api(y['owner']).post(f'{APPTS}bulk_cancel/', {
            'appointment_ids': [own.id, other_branch.id], 'cancellation_reason': 'S3A'}, format='json')
        self.assertRefused(r, before, status_code=200)
        r = self.api(self.f['X']['staff']).post(f'{APPTS}bulk_cancel/', {
            'appointment_ids': [own.id], 'cancellation_reason': 'S3A'}, format='json')
        self.assertEqual(r.status_code, 200)
        own.refresh_from_db()
        self.assertEqual(own.status, 'CANCELLED')
        r = self.api(self.f['X']['owner']).post(f'{APPTS}bulk_cancel/', {
            'appointment_ids': [other_branch.id], 'cancellation_reason': 'S3A'}, format='json')
        other_branch.refresh_from_db()
        self.assertEqual(other_branch.status, 'CANCELLED')


class BlockAndNoteTests(DiaryBranchWriteBase):

    def block(self, clinic, **extra):
        return {'clinic': clinic.id, 'event_name': 'S3A', 'date': str(DAY), 'start_time': '09:00:00',
                'end_time': '10:00:00', 'visibility_type': 'ALL', **extra}

    def note(self, clinic, **extra):
        return {'clinic': clinic.id, 'date': str(DAY), 'start_time': '09:00:00', 'end_time': '09:30:00',
                'message': 'S3A', **extra}

    def test_blocks_are_created_only_in_editable_branches(self):
        staff = self.api(self.f['X']['staff'])
        self.assertEqual(staff.post(BLOCKS, self.block(self.x('B1')), format='json').status_code, 201)
        self.emit.reset_mock()
        for label, user, key, message in (('Staff -> B2', self.f['X']['staff'], 'B2', NO_WRITE),
                                          ('Staff -> main', self.f['X']['staff'], 'M', NO_WRITE),
                                          ('BM -> view-only B2', self.bm_view, 'B2', VIEW_ONLY),
                                          ('Practitioner B2 -> B1', self.f['X']['pract_users']['B2'], 'B1', NO_WRITE)):
            with self.subTest(label):
                before = self.state()
                self.assertRefused(self.api(user).post(BLOCKS, self.block(self.x(key)), format='json'), before,
                                   message=message)
        owner = self.api(self.f['X']['owner'])
        for key in ('M', 'B1', 'B2'):
            self.assertEqual(owner.post(BLOCKS, self.block(self.x(key)), format='json').status_code, 201)
        self.assertEqual(self.api(self.bm_edit).post(BLOCKS, self.block(self.x('B2')), format='json').status_code, 201)

    def test_blocks_cannot_be_moved_into_another_branch(self):
        block = BlockAppointment.objects.create(clinic=self.x('B1'), event_name='S3A', date=DAY,
                                                start_time=datetime.time(9), end_time=datetime.time(10),
                                                created_by=self.f['X']['staff'])
        for user, key in ((self.f['X']['staff'], 'B2'), (self.bm_view, 'B2'), (self.f['X']['staff'], 'M')):
            with self.subTest(to=key, user=user.last_name):
                before = self.state()
                r = self.api(user).patch(f'{BLOCKS}{block.id}/', {'clinic': self.x(key).id}, format='json')
                self.assertRefused(r, before)
        r = self.api(self.f['X']['owner']).patch(f'{BLOCKS}{block.id}/', {'clinic': self.x('B2').id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        block.refresh_from_db()
        self.assertEqual(block.clinic_id, self.x('B2').id)

    def test_foreign_customer_block_still_answers_like_an_unknown_id(self):
        before = self.state()
        r = self.api(self.f['X']['staff']).post(BLOCKS, self.block(self.f['Y']['clinics']['Y1']), format='json')
        self.assertRefused(r, before, status_code=400, field='clinic')

    def test_calendar_notes_are_created_and_moved_only_in_editable_branches(self):
        staff = self.api(self.f['X']['staff'])
        r = staff.post(NOTES, self.note(self.x('B1')), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        note_id = r.data['id']
        self.emit.reset_mock()
        for key, message in (('B2', NO_WRITE), ('M', NO_WRITE)):
            with self.subTest(create=key):
                before = self.state()
                self.assertRefused(staff.post(NOTES, self.note(self.x(key)), format='json'), before, message=message)
        before = self.state()
        self.assertRefused(self.api(self.bm_view).post(NOTES, self.note(self.x('B2')), format='json'), before,
                           message=VIEW_ONLY)
        self.assertRefused(staff.patch(f'{NOTES}{note_id}/', {'clinic': self.x('B2').id}, format='json'), before)
        # A practitioner who does not work at an editable branch cannot be put on a note.
        self.assertRefused(staff.post(NOTES, self.note(self.x('B1'), practitioner=self.f['X']['pracs']['B2'].id),
                                      format='json'), before, status_code=400, field='practitioner')
        self.assertRefused(staff.patch(f'{NOTES}{note_id}/', {'practitioner': self.f['X']['pracs']['B2'].id},
                                       format='json'), before, status_code=400, field='practitioner')
        r = staff.patch(f'{NOTES}{note_id}/', {'message': 'S3A edit', 'practitioner': self.f['X']['pracs']['B1'].id},
                        format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.api(self.f['X']['owner']).patch(f'{NOTES}{note_id}/', {'clinic': self.x('B2').id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_foreign_customer_note_still_answers_like_an_unknown_id(self):
        before = self.state()
        r = self.api(self.f['X']['staff']).post(NOTES, self.note(self.f['Y']['clinics']['Y1']), format='json')
        self.assertRefused(r, before, status_code=400, field='clinic')


class PortalBookingTests(DiaryBranchWriteBase):

    def booking_at(self, fam, key):
        d = self.f[fam]
        link, _ = PortalLink.get_or_create_for_clinic(d['main'])
        return PortalBooking.objects.create(
            portal_link=link, service=d['service'], practitioner=d['pracs'][key], branch=d['clinics'][key],
            patient_first_name='Synthetic', patient_last_name='S3A portal', patient_email='s3a-portal@example.invalid',
            patient_phone='+639170000000', appointment_date=DAY, appointment_time=datetime.time(10))

    def test_status_changes_need_the_right_to_change_the_branch(self):
        b2 = self.booking_at('X', 'B2')
        before = self.state()
        r = self.api(self.f['X']['staff']).patch(f'/api/portal-bookings/{b2.id}/update_status/',
                                                 {'status': 'CONFIRMED'}, format='json')
        self.assertRefused(r, before)
        r = self.api(self.bm_view).patch(f'/api/portal-bookings/{b2.id}/update_status/',
                                         {'status': 'CANCELLED'}, format='json')
        self.assertRefused(r, before, message=VIEW_ONLY)
        b1 = self.booking_at('X', 'B1')
        r = self.api(self.f['X']['staff']).patch(f'/api/portal-bookings/{b1.id}/update_status/',
                                                 {'status': 'CANCELLED'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.api(self.f['X']['owner']).patch(f'/api/portal-bookings/{b2.id}/update_status/',
                                                 {'status': 'CANCELLED'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_legacy_status_endpoint_is_scoped_to_customer_and_branch(self):
        b2 = self.booking_at('X', 'B2')
        before = self.state()
        url = f'{APPTS}portal_bookings/{b2.id}/update/'
        self.assertRefused(self.api(self.f['Y']['owner']).patch(url, {'status': 'CANCELLED'}, format='json'),
                           before, status_code=404)
        self.assertRefused(self.api(self.f['X']['staff']).patch(url, {'status': 'CANCELLED'}, format='json'), before)
        r = self.api(self.f['X']['owner']).patch(url, {'status': 'CANCELLED'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
