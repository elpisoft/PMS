"""R-30 (SEC-27): no write may reach another customer's clinic family. Diary side: appointments, recurring bookings,
the appointment edit action, block events and calendar notes.

Two unrelated customers with synthetic data:
  X: main clinic X and branches X1 and X2 (Owner, Staff at X1 with Diary edit, Branch Manager of X1, practitioners
     at X, X1 and X2);
  Y: main clinic Y and branch Y1 (Owner, Staff, Branch Manager of Y1, a practitioner).

Requests use real SimpleJWT access tokens (the subscription middleware runs). Booking confirmations and calendar
socket events are patched and counted; the database is checked after every refused request.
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
from apps.patients.models import Patient, PatientCase
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 1, 6)   # a Wednesday, inside the default duty days
CONFIRM = 'apps.notifications.services.communication_service.send_booking_confirmation'
EMIT = 'apps.appointments.views.emit_calendar_event'


class CrossFamilyBase(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('X1', 'X2')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'R30 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {fam: main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'R30 Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            first_branch = clinics[branches[0]]
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            staff = cls._user(f'staff-{fam}', 'STAFF', main, first_branch)
            cls._grant(staff, main, {'diary': 'edit'})
            bm = cls._user(f'bm-{fam}', 'BRANCH_MANAGER', main, first_branch)
            UserBranchAccess.objects.create(user=bm, branch=first_branch, is_managed=True)
            pracs, patients, cases = {}, {}, {}
            for key, clinic in clinics.items():
                pu = cls._user(f'pract-{key}', 'PRACTITIONER', main, clinic)
                pracs[key] = Practitioner.objects.create(user=pu, clinic=clinic, license_number='SYN',
                                                         specialization='Syn', consultation_fee=Decimal('1'))
                patients[key] = Patient.objects.create(
                    clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name=f'Person{key}',
                    date_of_birth='1990-01-01', gender='O', email=f'r30-patient-{key.lower()}@example.invalid',
                    phone='+639170000000')
                cases[key] = PatientCase.objects.create(patient=patients[key], title=f'R30-{key}-{secrets.token_hex(3)}')
            service = Service.objects.create(clinic=main, name=f'R30 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            appt = Appointment.objects.create(clinic=main, patient=patients[fam], patient_case=cases[fam],
                                              practitioner=pracs[fam], service=service, date=DAY,
                                              start_time=datetime.time(8), end_time=datetime.time(9))
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, staff=staff, bm=bm, pracs=pracs,
                              patients=patients, cases=cases, service=service, appt=appt)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'r30-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    @staticmethod
    def _grant(user, clinic, features):
        group = PermissionGroup.objects.create(clinic=clinic, name=f'R30-{user.email}', role_template='CUSTOM')
        for key, level in features.items():
            FeaturePermission.objects.create(group=group, feature_key=key, access_level=level)
        user.permission_group = group
        user.save(update_fields=['permission_group'])

    def setUp(self):
        mail.outbox = []
        self.confirm = mock.patch(CONFIRM).start()
        self.emit = mock.patch(EMIT).start()
        self.addCleanup(mock.patch.stopall)

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def booking(self, fam_clinic, patient, case, pract, service, hour=10):
        return {'clinic': fam_clinic.id, 'patient': patient.id, 'patient_case': case.id, 'practitioner': pract.id,
                'service': service.id, 'appointment_type': 'THERAPY', 'date': str(DAY),
                'start_time': f'{hour:02d}:00:00', 'end_time': f'{hour + 1:02d}:00:00', 'duration_minutes': 60}

    def x_booking(self, hour=10):
        x = self.f['X']
        return self.booking(x['clinics']['X1'], x['patients']['X1'], x['cases']['X1'], x['pracs']['X1'],
                            x['service'], hour)

    def y_booking(self, hour=10, **override):
        y = self.f['Y']
        data = self.booking(y['main'], y['patients']['Y'], y['cases']['Y'], y['pracs']['Y'], y['service'], hour)
        data.update(override)
        return data

    def assertRefused(self, response, *fields):
        self.assertEqual(response.status_code, 400, getattr(response, 'data', None))
        for field in fields:
            self.assertIn(field, response.data)

    def assertNoSideEffects(self):
        self.confirm.assert_not_called()
        self.emit.assert_not_called()
        self.assertEqual(mail.outbox, [])

    def x_rows(self):
        x = self.f['X']
        return dict(
            appts=Appointment.objects.filter(clinic__in=x['clinics'].values()).count(),
            appts_on_x_patients=Appointment.objects.filter(patient__in=x['patients'].values()).count(),
            blocks=BlockAppointment.objects.filter(clinic__in=x['clinics'].values()).count(),
            notes=CalendarNote.objects.filter(clinic__in=x['clinics'].values()).count(),
        )


class OriginalExploitsTests(CrossFamilyBase):
    """C-W1 to C-W5 from the 2026-12-08 audit, as Owner Y. Each must be refused with nothing saved or sent."""

    def test_c_w1_book_into_another_family(self):
        before = self.x_rows()
        r = self.api(self.f['Y']['owner']).post('/api/appointments/', self.x_booking(), format='json')
        self.assertRefused(r, 'clinic', 'patient', 'patient_case', 'practitioner', 'service')
        self.assertEqual(self.x_rows(), before)
        self.assertNoSideEffects()

    def test_c_w2_book_another_familys_patient_and_case_inside_own_clinic(self):
        x = self.f['X']
        before = self.x_rows()
        r = self.api(self.f['Y']['owner']).post(
            '/api/appointments/', self.y_booking(patient=x['patients']['X'].id, patient_case=x['cases']['X'].id),
            format='json')
        self.assertRefused(r, 'patient', 'patient_case')
        self.assertEqual(self.x_rows(), before)
        self.assertNotIn(x['patients']['X'].last_name, r.content.decode())
        self.assertNoSideEffects()

    def test_c_w3_repoint_own_appointment_at_another_familys_patient(self):
        y_appt = self.f['Y']['appt']
        r = self.api(self.f['Y']['owner']).patch(f'/api/appointments/{y_appt.id}/',
                                                 {'patient': self.f['X']['patients']['X'].id}, format='json')
        self.assertRefused(r, 'patient')
        y_appt.refresh_from_db()
        self.assertEqual(y_appt.patient_id, self.f['Y']['patients']['Y'].id)
        self.assertNoSideEffects()

    def test_c_w4_block_in_another_familys_diary(self):
        before = self.x_rows()
        r = self.api(self.f['Y']['owner']).post('/api/block-appointments/', {
            'clinic': self.f['X']['clinics']['X1'].id, 'event_name': 'R30', 'date': str(DAY),
            'start_time': '09:00:00', 'end_time': '17:00:00', 'visibility_type': 'ALL'}, format='json')
        self.assertRefused(r, 'clinic')
        self.assertEqual(self.x_rows(), before)
        self.assertNoSideEffects()

    def test_c_w5_calendar_note_in_another_familys_diary(self):
        before = self.x_rows()
        r = self.api(self.f['Y']['owner']).post('/api/calendar-notes/', {
            'clinic': self.f['X']['clinics']['X1'].id, 'date': str(DAY), 'start_time': '09:00:00', 'end_time': '09:30:00',
            'message': 'R30'}, format='json')
        self.assertRefused(r, 'clinic')
        self.assertEqual(self.x_rows(), before)
        self.assertNoSideEffects()


class RelatedObjectTests(CrossFamilyBase):
    """Every writable related field, one foreign id at a time, inside an otherwise valid request of family Y."""

    def test_each_foreign_field_on_create_is_refused(self):
        x = self.f['X']
        foreign = {
            'clinic': x['clinics']['X2'].id, 'patient': x['patients']['X'].id, 'patient_case': x['cases']['X'].id,
            'practitioner': x['pracs']['X'].id, 'service': x['service'].id,
            'created_by': x['owner'].id, 'cancelled_by': x['owner'].id,
        }
        owner_y = self.api(self.f['Y']['owner'])
        for field, value in foreign.items():
            with self.subTest(field=field):
                before = Appointment.objects.count()
                r = owner_y.post('/api/appointments/', self.y_booking(**{field: value}), format='json')
                self.assertRefused(r, field)
                self.assertEqual(Appointment.objects.count(), before)
        self.assertNoSideEffects()

    def test_each_foreign_field_on_update_is_refused(self):
        x = self.f['X']
        y_appt = self.f['Y']['appt']
        foreign = {
            'clinic': x['main'].id, 'patient_case': x['cases']['X'].id, 'practitioner': x['pracs']['X1'].id,
            'service': x['service'].id, 'cancelled_by': x['bm'].id,
        }
        owner_y = self.api(self.f['Y']['owner'])
        for field, value in foreign.items():
            with self.subTest(field=field):
                r = owner_y.patch(f'/api/appointments/{y_appt.id}/', {field: value}, format='json')
                self.assertRefused(r, field)
        fresh = Appointment.objects.get(pk=y_appt.pk)
        self.assertEqual((fresh.clinic_id, fresh.patient_case_id, fresh.practitioner_id, fresh.service_id,
                          fresh.cancelled_by_id),
                         (y_appt.clinic_id, y_appt.patient_case_id, y_appt.practitioner_id, y_appt.service_id, None))
        self.assertNoSideEffects()

    def test_edit_action_refuses_foreign_practitioner_service_and_case(self):
        x = self.f['X']
        y_appt = self.f['Y']['appt']
        owner_y = self.api(self.f['Y']['owner'])
        for field, value in (('practitioner', x['pracs']['X'].id), ('service', x['service'].id),
                             ('patient_case', x['cases']['X'].id)):
            with self.subTest(field=field):
                r = owner_y.patch(f'/api/appointments/{y_appt.id}/edit/', {field: value}, format='json')
                self.assertRefused(r, field)
        fresh = Appointment.objects.get(pk=y_appt.pk)
        self.assertEqual((fresh.practitioner_id, fresh.service_id, fresh.patient_case_id),
                         (y_appt.practitioner_id, y_appt.service_id, y_appt.patient_case_id))

    def test_foreign_appointment_id_cannot_be_changed(self):
        x_appt = self.f['X']['appt']
        owner_y = self.api(self.f['Y']['owner'])
        self.assertEqual(owner_y.patch(f'/api/appointments/{x_appt.id}/', {'notes': 'R30'}, format='json').status_code, 404)
        self.assertEqual(owner_y.patch(f'/api/appointments/{x_appt.id}/edit/', {'notes': 'R30'}, format='json').status_code, 404)
        x_appt.refresh_from_db()
        self.assertEqual(x_appt.notes, '')

    def test_mixed_request_own_patient_with_foreign_case_is_refused(self):
        r = self.api(self.f['Y']['owner']).post(
            '/api/appointments/', self.y_booking(patient_case=self.f['X']['cases']['X1'].id), format='json')
        self.assertRefused(r, 'patient_case')

    def test_case_of_another_patient_in_the_same_family_is_refused_on_update(self):
        x = self.f['X']
        r = self.api(x['owner']).patch(f"/api/appointments/{x['appt'].id}/",
                                       {'patient_case': x['cases']['X1'].id}, format='json')
        self.assertRefused(r, 'patient_case')
        r = self.api(x['owner']).patch(f"/api/appointments/{x['appt'].id}/edit/",
                                       {'patient_case': x['cases']['X1'].id}, format='json')
        self.assertRefused(r, 'patient_case')

    def test_block_foreign_practitioner_and_selected_user_are_refused(self):
        x = self.f['X']
        y = self.f['Y']
        owner_y = self.api(y['owner'])
        base = {'clinic': y['main'].id, 'event_name': 'R30', 'date': str(DAY), 'start_time': '09:00:00',
                'end_time': '10:00:00'}
        r = owner_y.post('/api/block-appointments/', {**base, 'visibility_type': 'SELF',
                                                      'practitioner': x['pracs']['X'].id}, format='json')
        self.assertRefused(r, 'practitioner')
        r = owner_y.post('/api/block-appointments/', {**base, 'visibility_type': 'SELECTED',
                                                      'visible_to_user_ids': [x['pracs']['X'].user_id]}, format='json')
        self.assertRefused(r, 'visible_to_user_ids')
        self.assertEqual(BlockAppointment.objects.count(), 0)
        self.assertNoSideEffects()

    def test_block_update_cannot_move_into_another_family(self):
        y = self.f['Y']
        block = BlockAppointment.objects.create(clinic=y['main'], event_name='R30', date=DAY,
                                                start_time=datetime.time(9), end_time=datetime.time(10),
                                                created_by=y['owner'])
        r = self.api(y['owner']).patch(f'/api/block-appointments/{block.id}/',
                                       {'clinic': self.f['X']['clinics']['X1'].id}, format='json')
        self.assertRefused(r, 'clinic')
        block.refresh_from_db()
        self.assertEqual(block.clinic_id, y['main'].id)
        self.assertNoSideEffects()

    def test_calendar_note_foreign_practitioner_and_update_are_refused(self):
        x = self.f['X']
        y = self.f['Y']
        owner_y = self.api(y['owner'])
        r = owner_y.post('/api/calendar-notes/', {'clinic': y['main'].id, 'date': str(DAY), 'message': 'R30',
                                                  'start_time': '09:00:00', 'end_time': '09:30:00',
                                                  'practitioner': x['pracs']['X'].id}, format='json')
        self.assertRefused(r, 'practitioner')
        note = CalendarNote.objects.create(clinic=y['main'], date=DAY, message='R30', created_by=y['owner'],
                                           start_time=datetime.time(9), end_time=datetime.time(9, 30))
        r = owner_y.patch(f'/api/calendar-notes/{note.id}/', {'clinic': x['main'].id}, format='json')
        self.assertRefused(r, 'clinic')
        note.refresh_from_db()
        self.assertEqual(note.clinic_id, y['main'].id)
        self.assertNoSideEffects()


class RecurringBookingTests(CrossFamilyBase):
    """create_recurring looked every id up without any customer check."""

    def recurring(self, user, **override):
        y = self.f['Y']
        data = {'service_id': y['service'].id, 'duration_minutes': 60, 'dates': [str(DAY), '2027-01-13'],
                'practitioner_id': y['pracs']['Y'].id, 'start_time': '14:00', 'patient_id': y['patients']['Y'].id,
                'clinic_id': y['main'].id, 'patient_case': y['cases']['Y'].id}
        data.update(override)
        return self.api(user).post('/api/appointments/create_recurring/', data, format='json')

    def test_foreign_patient_or_clinic_is_not_found(self):
        x = self.f['X']
        owner_y = self.f['Y']['owner']
        before = Appointment.objects.count()
        self.assertEqual(self.recurring(owner_y, patient_id=x['patients']['X'].id).status_code, 404)
        self.assertEqual(self.recurring(owner_y, clinic_id=x['clinics']['X1'].id).status_code, 404)
        self.assertEqual(Appointment.objects.count(), before)
        self.emit.assert_not_called()

    def test_foreign_practitioner_service_and_case_are_never_stored(self):
        x = self.f['X']
        r = self.recurring(self.f['Y']['owner'], practitioner_id=x['pracs']['X'].id, service_id=x['service'].id,
                           patient_case=x['cases']['X'].id)
        self.assertEqual(r.status_code, 200, r.data)
        made = Appointment.objects.filter(pk__in=[a['id'] for a in r.data['appointments']])
        self.assertEqual(made.count(), 2)
        self.assertFalse(made.filter(practitioner__in=x['pracs'].values()).exists())
        self.assertFalse(made.filter(service=x['service']).exists())
        self.assertFalse(made.filter(patient_case__in=x['cases'].values()).exists())

    def test_case_of_another_patient_is_refused(self):
        y = self.f['Y']
        other = PatientCase.objects.create(patient=y['patients']['Y1'], title='R30 other patient')
        before = Appointment.objects.count()
        r = self.recurring(y['owner'], patient_case=other.id)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Appointment.objects.count(), before)

    def test_owner_recurring_booking_at_a_branch_still_works(self):
        x = self.f['X']
        r = self.api(x['owner']).post('/api/appointments/create_recurring/', {
            'service_id': x['service'].id, 'duration_minutes': 60, 'dates': [str(DAY)],
            'practitioner_id': x['pracs']['X2'].id, 'start_time': '14:00', 'patient_id': x['patients']['X2'].id,
            'clinic_id': x['clinics']['X2'].id, 'patient_case': x['cases']['X2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['created'], 1)


class OwnerFamilyAccessTests(CrossFamilyBase):
    """Owner X keeps full write access to the main clinic and every branch of the family."""

    def test_owner_books_at_main_and_every_branch(self):
        x = self.f['X']
        owner = self.api(x['owner'])
        for key, clinic in x['clinics'].items():
            with self.subTest(clinic=key):
                r = owner.post('/api/appointments/', self.booking(clinic, x['patients'][key], x['cases'][key],
                                                                   x['pracs'][key], x['service']), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                self.assertEqual(r.data['clinic'], clinic.id)
        self.assertEqual(self.confirm.call_count, 3)
        self.assertEqual(self.emit.call_count, 3)

    def test_owner_books_across_branches_of_the_family(self):
        # Branch X2 booking with the main clinic's patient, case and service and a practitioner of branch X1.
        # O-1 (2026-12-09): the practitioner must be assigned to X2; without the assignment the booking is refused.
        x = self.f['X']
        body = self.booking(x['clinics']['X2'], x['patients']['X'], x['cases']['X'], x['pracs']['X1'], x['service'])
        r = self.api(x['owner']).post('/api/appointments/', body, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('not assigned', str(r.data))
        UserBranchAccess.objects.create(user=x['pracs']['X1'].user, branch=x['clinics']['X2'], is_active=True)
        r = self.api(x['owner']).post('/api/appointments/', body, format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_owner_reschedules_and_edits_across_branches(self):
        x = self.f['X']
        # O-1 (2026-12-09): practitioners of X1 and X2 assigned to the appointment's branch (the main clinic).
        for key in ('X1', 'X2'):
            UserBranchAccess.objects.create(user=x['pracs'][key].user, branch=x['appt'].clinic, is_active=True)
        owner = self.api(x['owner'])
        r = owner.patch(f"/api/appointments/{x['appt'].id}/",
                        {'start_time': '15:00:00', 'end_time': '16:00:00', 'practitioner': x['pracs']['X2'].id},
                        format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = owner.patch(f"/api/appointments/{x['appt'].id}/edit/", {'practitioner': x['pracs']['X1'].id,
                                                                    'notes': 'R30 edit'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        x['appt'].refresh_from_db()
        self.assertEqual(x['appt'].practitioner_id, x['pracs']['X1'].id)

    def test_owner_case_resolution_patch_still_works(self):
        x = self.f['X']
        new_case = PatientCase.objects.create(patient=x['patients']['X'], title='R30 second case')
        r = self.api(x['owner']).patch(f"/api/appointments/{x['appt'].id}/", {'patient_case': new_case.id},
                                       format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_owner_blocks_and_notes_at_every_clinic(self):
        x = self.f['X']
        owner = self.api(x['owner'])
        for key, clinic in x['clinics'].items():
            with self.subTest(clinic=key):
                r = owner.post('/api/block-appointments/', {
                    'clinic': clinic.id, 'event_name': f'R30 {key}', 'date': str(DAY), 'start_time': '09:00:00',
                    'end_time': '10:00:00', 'visibility_type': 'SELECTED',
                    'visible_to_user_ids': [x['pracs']['X1'].user_id, x['pracs']['X2'].user_id]}, format='json')
                self.assertEqual(r.status_code, 201, r.data)
                r = owner.post('/api/calendar-notes/', {'clinic': clinic.id, 'date': str(DAY), 'message': key,
                                                        'start_time': '09:00:00', 'end_time': '09:30:00',
                                                        'practitioner': x['pracs'][key].id}, format='json')
                self.assertEqual(r.status_code, 201, r.data)
        block = BlockAppointment.objects.filter(clinic=x['clinics']['X1']).first()
        r = owner.patch(f'/api/block-appointments/{block.id}/', {'clinic': x['clinics']['X2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)


class OtherRoleTests(CrossFamilyBase):
    """Staff, Branch Manager and Practitioner: own scope unchanged, other customer refused."""

    def test_other_roles_of_y_cannot_book_into_x(self):
        y = self.f['Y']
        for label in ('staff', 'bm'):
            with self.subTest(role=label):
                r = self.api(y[label]).post('/api/appointments/', self.x_booking(), format='json')
                self.assertRefused(r, 'clinic', 'patient')
        r = self.api(y['pracs']['Y'].user).post('/api/appointments/', self.x_booking(), format='json')
        self.assertRefused(r, 'clinic', 'patient')
        self.assertEqual(Appointment.objects.filter(clinic__in=self.f['X']['clinics'].values()).count(), 1)
        self.assertNoSideEffects()

    def test_rbac_grant_never_reaches_another_customer(self):
        # A Branch Manager of Y with Diary edit on "other branches", misconfigured to list a branch of X.
        y = self.f['Y']
        bm = y['bm']
        self._grant(bm, y['main'], {'diary': 'edit', 'diary_other_branches': 'edit'})
        bm.extra_diary_branches.add(self.f['X']['clinics']['X1'])
        r = self.api(bm).post('/api/appointments/', self.x_booking(), format='json')
        self.assertRefused(r, 'clinic')
        r = self.api(bm).post('/api/block-appointments/', {
            'clinic': self.f['X']['clinics']['X1'].id, 'event_name': 'R30', 'date': str(DAY),
            'start_time': '09:00:00', 'end_time': '10:00:00', 'visibility_type': 'ALL'}, format='json')
        self.assertRefused(r, 'clinic')
        self.assertNoSideEffects()

    def test_staff_bm_and_practitioner_keep_their_own_bookings(self):
        x = self.f['X']
        cases = (
            ('staff', x['staff'], 'X1', 10),
            ('bm', x['bm'], 'X1', 14),
            ('practitioner', x['pracs']['X2'].user, 'X2', 10),
        )
        for label, user, key, hour in cases:
            with self.subTest(role=label):
                r = self.api(user).post('/api/appointments/', self.booking(
                    x['clinics'][key], x['patients'][key], x['cases'][key], x['pracs'][key], x['service'], hour),
                    format='json')
                self.assertEqual(r.status_code, 201, r.data)

    def test_branch_rules_inside_the_family_are_unchanged(self):
        x = self.f['X']
        # S3-A (SEC-28 / B-6, policy D-2, 2026-12-08): Staff at X1 can no longer book at X2; nothing is saved.
        # Superseded (2026-12-08): this test recorded the old behaviour (201) as the known issue left for S3.
        before = self.x_rows()
        r = self.api(x['staff']).post('/api/appointments/', self.booking(
            x['clinics']['X2'], x['patients']['X2'], x['cases']['X2'], x['pracs']['X2'], x['service'], 15),
            format='json')
        self.assertEqual(r.status_code, 403, getattr(r, 'data', None))
        self.assertEqual(self.x_rows(), before)
        # A Branch Manager's extra branch at "view" stays read-only (403), as before.
        bm = x['bm']
        self._grant(bm, x['main'], {'diary': 'edit', 'diary_other_branches': 'view'})
        bm.extra_diary_branches.add(x['clinics']['X2'])
        r = self.api(bm).post('/api/appointments/', self.booking(
            x['clinics']['X2'], x['patients']['X2'], x['cases']['X2'], x['pracs']['X2'], x['service'], 16),
            format='json')
        self.assertEqual(r.status_code, 403, getattr(r, 'data', None))
