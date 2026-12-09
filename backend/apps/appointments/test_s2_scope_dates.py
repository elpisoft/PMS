"""S2 (SEC-30, SEC-31, SEC-32): Diary statistics scope, Diary date validation, practitioner schedules and reminders.

Two unrelated customers with synthetic data:
  X: main clinic X, branch X1 and an inactive branch X9 (Owner, Staff, Branch Manager of X1, Practitioner);
  Y: main clinic Y and branch Y1 (the same roles).
Every clinic has a practitioner with a location and a weekly schedule, a patient with a contact email and phone, an
appointment on DAY with a reminder, a Diary block and a calendar note. Two inconsistent rows that only older data can
hold are added on purpose: an X practitioner's schedule at a Y location, and a reminder for an X-clinic appointment of
a Y patient.

Requests use real SimpleJWT access tokens (the subscription middleware runs). The test client returns 500 responses
instead of raising, so an unhandled error shows up as a failed status check.
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import (
    Appointment, AppointmentReminder, BlockAppointment, CalendarNote, PractitionerSchedule,
)
from apps.clinics.models import Clinic, Location, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 1, 6)  # a Wednesday
STATS = '/api/appointments/daily_stats/'
APPTS = '/api/appointments/'
PORTAL = '/api/appointments/portal_bookings/'
BLOCKS = '/api/block-appointments/'
NOTES = '/api/calendar-notes/'
SCHEDULES = '/api/practitioner-schedules/'
REMINDERS = '/api/appointment-reminders/'
OCCUPANCY = 'apps.appointments.occupancy_events.emit_occupancy_update'


def rows(response):
    data = response.data
    return data['results'] if isinstance(data, dict) and 'results' in data else data


def ids(response):
    return {row['id'] for row in rows(response)}


class S2Base(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('X1', 'X9')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'S2 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {fam: main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'S2 Synthetic Branch {b}', is_main_branch=False,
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
            service = Service.objects.create(clinic=main, name=f'S2 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            d = dict(main=main, clinics=clinics, owner=owner, staff=staff, bm=bm, service=service, pracs={},
                     pract_users={}, locations={}, patients={}, appts={}, schedules={}, reminders={}, blocks={},
                     notes={})
            for i, (key, clinic) in enumerate(clinics.items()):
                pu = cls._user(f'pract-{key}', 'PRACTITIONER', main, clinic)
                d['pract_users'][key] = pu
                d['pracs'][key] = prac = Practitioner.objects.create(
                    user=pu, clinic=clinic, license_number='SYN', specialization='Syn', consultation_fee=Decimal('1'))
                d['locations'][key] = loc = Location.objects.create(
                    clinic=clinic, name=f'S2 Room {key}', address='Synthetic address', city='Synthetic',
                    province='Synthetic', postal_code='0000', phone='+639170000000')
                d['schedules'][key] = PractitionerSchedule.objects.create(
                    practitioner=prac, location=loc, weekday=DAY.weekday(), start_time=datetime.time(8),
                    end_time=datetime.time(17))
                d['patients'][key] = patient = Patient.objects.create(
                    clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name=f'S2Person{key}',
                    date_of_birth='1990-01-01', gender='O', email=f's2-patient-{key.lower()}@example.invalid',
                    phone='+639170000001')
                d['appts'][key] = appt = Appointment.objects.create(
                    clinic=clinic, patient=patient, practitioner=prac, service=service, date=DAY,
                    start_time=datetime.time(8 + i), end_time=datetime.time(9 + i), status='SCHEDULED')
                d['reminders'][key] = AppointmentReminder.objects.create(
                    appointment=appt, reminder_type='EMAIL', error_message=f'S2-SENTINEL-{key}')
                d['blocks'][key] = BlockAppointment.objects.create(
                    clinic=clinic, event_name=f'S2 block {key}', date=DAY, start_time=datetime.time(12),
                    end_time=datetime.time(13), created_by=owner)
                d['notes'][key] = CalendarNote.objects.create(
                    clinic=clinic, date=DAY, start_time=datetime.time(7), end_time=datetime.time(8),
                    message=f'S2 note {key}', created_by=owner)
            cls.f[fam] = d
        x, y = cls.f['X'], cls.f['Y']
        Clinic.objects.filter(pk=x['clinics']['X9'].pk).update(is_active=False)
        # Inconsistent rows older data can hold: they belong to no single customer and must reach nobody.
        cls.mixed_schedule = PractitionerSchedule.objects.create(
            practitioner=x['pracs']['X'], location=y['locations']['Y'], weekday=DAY.weekday(),
            start_time=datetime.time(18), end_time=datetime.time(19))
        mixed_appt = Appointment.objects.create(
            clinic=x['clinics']['X'], patient=y['patients']['Y'], practitioner=x['pracs']['X'], service=x['service'],
            date=DAY, start_time=datetime.time(19), end_time=datetime.time(20), status='SCHEDULED')
        cls.mixed_reminder = AppointmentReminder.objects.create(appointment=mixed_appt, reminder_type='SMS',
                                                                error_message='S2-SENTINEL-MIXED')

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f's2-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        mock.patch(OCCUPANCY).start()
        self.addCleanup(mock.patch.stopall)

    def api(self, user):
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def assertSafe400(self, response, field=None):
        self.assertEqual(response.status_code, 400, getattr(response, 'data', response.content[:300]))
        body = response.content.decode()
        self.assertNotIn('Traceback', body)
        self.assertNotIn('File "', body)
        if field:
            self.assertIn(field, response.data)


# ── SEC-30: daily statistics ──────────────────────────────────────────────────────────────────────────────────────

class DailyStatsScopeTests(S2Base):

    def stats(self, user, branch, start=DAY, end=DAY, **extra):
        params = {'start_date': str(start), 'end_date': str(end), 'clinic_branch': branch, **extra}
        return self.api(user).get(STATS, params)

    def test_owner_reads_own_main_branch_and_inactive_branch(self):
        x = self.f['X']
        for key in ('X', 'X1', 'X9'):
            with self.subTest(branch=key):
                r = self.stats(x['owner'], x['clinics'][key].pk)
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual(set(r.data[str(DAY)]), {x['pracs'][key].pk})
                # X main also holds the inconsistent appointment of a Y patient (setUpTestData), so it counts two.
                self.assertEqual(r.data[str(DAY)][x['pracs'][key].pk]['total_clients'], 2 if key == 'X' else 1)

    def test_foreign_and_unknown_branch_get_the_same_404(self):
        x, y = self.f['X'], self.f['Y']
        unknown = Clinic.objects.order_by('-pk').first().pk + 1000
        for label, user, branch in (
            ('Owner Y -> X main', y['owner'], x['clinics']['X'].pk),
            ('Owner Y -> X1', y['owner'], x['clinics']['X1'].pk),
            ('Owner Y -> inactive X9', y['owner'], x['clinics']['X9'].pk),
            ('Owner X -> Y1', x['owner'], y['clinics']['Y1'].pk),
            ('Owner Y -> unknown', y['owner'], unknown),
            ('Owner X -> unknown', x['owner'], unknown),
        ):
            with self.subTest(label):
                r = self.stats(user, branch)
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.data, {'error': 'Clinic branch not found.'})

    def test_foreign_branch_with_foreign_practitioner_leaks_nothing(self):
        x, y = self.f['X'], self.f['Y']
        r = self.stats(y['owner'], x['clinics']['X1'].pk, practitioner=x['pracs']['X1'].pk)
        self.assertEqual(r.status_code, 404)
        self.assertNotIn(str(x['pracs']['X1'].pk), r.content.decode().replace('Clinic branch not found.', ''))

    def test_own_branch_with_foreign_practitioner_returns_no_foreign_stats(self):
        x, y = self.f['X'], self.f['Y']
        r = self.stats(x['owner'], x['clinics']['X1'].pk, practitioner=y['pracs']['Y1'].pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {})

    def test_other_roles_are_held_to_their_customer(self):
        x, y = self.f['X'], self.f['Y']
        for role in ('staff', 'bm'):
            with self.subTest(role=role):
                self.assertEqual(self.stats(x[role], x['clinics']['X1'].pk).status_code, 200)
                self.assertEqual(self.stats(x[role], y['clinics']['Y1'].pk).status_code, 404)
                self.assertEqual(self.stats(y[role], x['clinics']['X1'].pk).status_code, 404)
        self.assertEqual(self.stats(x['pract_users']['X1'], x['clinics']['X1'].pk).status_code, 200)
        self.assertEqual(self.stats(x['pract_users']['X1'], y['clinics']['Y'].pk).status_code, 404)

    def test_branch_rules_inside_the_family(self):
        # S3-D (owner policy, 2026-12-09): a branch user reads only branches whose Diary they may open; the Owner
        # reads every branch of the family. Superseded (2026-12-09): B-5, any branch of the family was readable.
        x = self.f['X']
        self.assertEqual(self.stats(x['pract_users']['X1'], x['clinics']['X'].pk).status_code, 403)
        self.assertEqual(self.stats(x['pract_users']['X1'], x['clinics']['X1'].pk).status_code, 200)
        self.assertEqual(self.stats(x['owner'], x['clinics']['X'].pk).status_code, 200)

    def test_missing_and_malformed_parameters(self):
        x = self.f['X']
        c = self.api(x['owner'])
        b = x['clinics']['X1'].pk
        for params in ({}, {'start_date': str(DAY), 'end_date': str(DAY)},
                       {'start_date': str(DAY), 'clinic_branch': b}):
            with self.subTest(params=params):
                self.assertSafe400(c.get(STATS, params), 'error')
        for start, end, branch in (('garbage', str(DAY), b), ('2027-02-30', '2027-03-01', b),
                                   (str(DAY), '2027-13-01', b), (str(DAY), str(DAY), 'abc')):
            with self.subTest(start=start, end=end, branch=branch):
                self.assertSafe400(c.get(STATS, {'start_date': start, 'end_date': end, 'clinic_branch': branch}),
                                   'error')

    def test_reversed_and_oversized_ranges(self):
        x = self.f['X']
        b = x['clinics']['X1'].pk
        self.assertSafe400(self.stats(x['owner'], b, DAY, DAY - datetime.timedelta(days=1)), 'error')
        self.assertSafe400(self.stats(x['owner'], b, DAY, DAY + datetime.timedelta(days=62)), 'error')
        self.assertSafe400(self.stats(x['owner'], b, DAY, DAY + datetime.timedelta(days=3650)), 'error')

    def test_week_month_grid_and_limit_ranges_still_work(self):
        x = self.f['X']
        b = x['clinics']['X1'].pk
        for days in (7, 42, 62):
            with self.subTest(days=days):
                r = self.stats(x['owner'], b, DAY, DAY + datetime.timedelta(days=days - 1))
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual(len(r.data), days)
        # A range ending the day before an appointment does not count it; a range starting on it does.
        before = self.stats(x['owner'], b, DAY - datetime.timedelta(days=6), DAY - datetime.timedelta(days=1))
        self.assertNotIn(str(DAY), before.data)
        on = self.stats(x['owner'], b, DAY, DAY + datetime.timedelta(days=6))
        self.assertEqual(on.data[str(DAY)][x['pracs']['X1'].pk]['total_clients'], 1)


# ── SEC-31: Diary date parameters ─────────────────────────────────────────────────────────────────────────────────

class DiaryDateValidationTests(S2Base):

    ENDPOINTS = (APPTS, BLOCKS, NOTES)

    def test_malformed_and_impossible_dates_return_400(self):
        x = self.f['X']
        c = self.api(x['owner'])
        bad = ('garbage', '2027-02-30', '2027-13-01', '2027-1-32', "2027-01-06' OR 1=1--", '06/01/2027')
        for url in self.ENDPOINTS:
            for name in ('start_date', 'date_from', 'end_date', 'date_to'):
                for value in bad:
                    with self.subTest(url=url, name=name, value=value):
                        self.assertSafe400(c.get(url, {name: value}), name)
        for value in bad:
            for name in ('start_date', 'end_date'):
                with self.subTest(url=PORTAL, name=name, value=value):
                    self.assertSafe400(c.get(PORTAL, {name: value}), name)

    def test_reversed_range_returns_400(self):
        c = self.api(self.f['X']['owner'])
        for url in self.ENDPOINTS + (PORTAL,):
            with self.subTest(url=url):
                self.assertSafe400(c.get(url, {'start_date': '2027-01-07', 'end_date': '2027-01-06'}), 'end_date')
        self.assertSafe400(c.get(APPTS, {'date_from': '2027-01-07', 'date_to': '2027-01-06'}), 'end_date')

    def test_missing_dates_keep_working(self):
        c = self.api(self.f['X']['owner'])
        for url in self.ENDPOINTS + (PORTAL,):
            with self.subTest(url=url):
                self.assertEqual(c.get(url).status_code, 200)
                self.assertEqual(c.get(url, {'start_date': ''}).status_code, 200)

    def test_valid_day_week_month_and_boundaries(self):
        x = self.f['X']
        c = self.api(x['owner'])
        # The Diary lists cover the active branches only (get_all_branches, unchanged), so X9 is left out.
        active = ('X', 'X1')
        own = {APPTS: {x['appts'][k].pk for k in active},
               BLOCKS: {x['blocks'][k].pk for k in active},
               NOTES: {x['notes'][k].pk for k in active}}
        week_start = DAY - datetime.timedelta(days=DAY.weekday())
        ranges_with_day = (
            (DAY, DAY),                                            # day view
            (week_start, week_start + datetime.timedelta(days=6)),  # week view
            (datetime.date(2026, 12, 28), datetime.date(2027, 2, 7)),  # month grid
            (DAY, DAY + datetime.timedelta(days=30)),               # starts on the day
            (DAY - datetime.timedelta(days=30), DAY),               # ends on the day
        )
        for url, expected in own.items():
            for start, end in ranges_with_day:
                for s_name, e_name in (('start_date', 'end_date'), ('date_from', 'date_to')):
                    with self.subTest(url=url, start=start, end=end, names=s_name):
                        r = c.get(url, {s_name: str(start), e_name: str(end)})
                        self.assertEqual(r.status_code, 200)
                        self.assertTrue(expected <= ids(r), (expected, ids(r)))
            for start, end in ((DAY + datetime.timedelta(days=1), DAY + datetime.timedelta(days=7)),
                               (DAY - datetime.timedelta(days=7), DAY - datetime.timedelta(days=1))):
                with self.subTest(url=url, outside=(start, end)):
                    r = c.get(url, {'start_date': str(start), 'end_date': str(end)})
                    self.assertEqual(r.status_code, 200)
                    self.assertFalse(expected & ids(r))
        r = c.get(PORTAL, {'start_date': str(DAY), 'end_date': str(DAY)})
        self.assertEqual(r.status_code, 200)

    def test_single_bound_and_unpadded_iso_dates_still_work(self):
        x = self.f['X']
        c = self.api(x['owner'])
        appt_ids = {x['appts']['X'].pk, x['appts']['X1'].pk}
        self.assertTrue(appt_ids <= ids(c.get(APPTS, {'start_date': str(DAY)})))
        self.assertTrue(appt_ids <= ids(c.get(APPTS, {'end_date': str(DAY)})))
        # The ORM accepted 2027-1-6 before; the parser accepts the same forms.
        self.assertTrue(appt_ids <= ids(c.get(APPTS, {'start_date': '2027-1-6', 'end_date': '2027-1-6'})))

    def test_other_roles_get_the_same_validation(self):
        x = self.f['X']
        for user in (x['staff'], x['bm'], x['pract_users']['X1']):
            c = self.api(user)
            with self.subTest(user=user.last_name):
                self.assertSafe400(c.get(APPTS, {'start_date': 'garbage'}), 'start_date')
                self.assertEqual(c.get(APPTS, {'start_date': str(DAY), 'end_date': str(DAY)}).status_code, 200)

    def test_foreign_customer_rows_never_appear_in_a_valid_range(self):
        x, y = self.f['X'], self.f['Y']
        c = self.api(x['owner'])
        foreign = {APPTS: {a.pk for a in y['appts'].values()}, BLOCKS: {b.pk for b in y['blocks'].values()},
                   NOTES: {n.pk for n in y['notes'].values()}}
        for url, foreign_ids in foreign.items():
            with self.subTest(url=url):
                r = c.get(url, {'start_date': str(DAY), 'end_date': str(DAY)})
                self.assertFalse(foreign_ids & ids(r))


# ── SEC-32: practitioner schedules and reminders ──────────────────────────────────────────────────────────────────

class ScheduleReminderScopeTests(S2Base):

    def test_owner_lists_own_customer_schedules_only(self):
        x, y = self.f['X'], self.f['Y']
        for fam, other in (('X', 'Y'), ('Y', 'X')):
            d = self.f[fam]
            with self.subTest(owner=fam):
                r = self.api(d['owner']).get(SCHEDULES)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(ids(r), {s.pk for s in d['schedules'].values()})
                self.assertNotIn(self.mixed_schedule.pk, ids(r))
                body = r.content.decode()
                for key in self.f[other]['locations']:
                    self.assertNotIn(f'S2 Room {key}', body)
        # The inactive branch's schedule stays visible to its own Owner.
        self.assertIn(x['schedules']['X9'].pk, ids(self.api(x['owner']).get(SCHEDULES)))
        self.assertNotIn(x['schedules']['X9'].pk, ids(self.api(y['owner']).get(SCHEDULES)))

    def test_schedule_detail_refuses_foreign_and_mixed_ids(self):
        x, y = self.f['X'], self.f['Y']
        self.assertEqual(self.api(x['owner']).get(f"{SCHEDULES}{x['schedules']['X1'].pk}/").status_code, 200)
        for user, pk in ((y['owner'], x['schedules']['X1'].pk), (y['owner'], x['schedules']['X9'].pk),
                         (x['owner'], y['schedules']['Y'].pk), (x['owner'], self.mixed_schedule.pk),
                         (y['owner'], self.mixed_schedule.pk), (y['staff'], x['schedules']['X'].pk)):
            with self.subTest(user=user.last_name, pk=pk):
                self.assertEqual(self.api(user).get(f'{SCHEDULES}{pk}/').status_code, 404)

    def test_schedule_filters_treat_foreign_ids_as_unknown(self):
        x, y = self.f['X'], self.f['Y']
        c = self.api(y['owner'])
        unknown = Practitioner.objects.order_by('-pk').first().pk + 1000
        foreign = c.get(SCHEDULES, {'practitioner': x['pracs']['X1'].pk})
        missing = c.get(SCHEDULES, {'practitioner': unknown})
        self.assertEqual(foreign.status_code, 400)
        self.assertEqual((foreign.status_code, foreign.data), (missing.status_code, missing.data))
        self.assertEqual(c.get(SCHEDULES, {'location': x['locations']['X1'].pk}).status_code, 400)
        own = c.get(SCHEDULES, {'practitioner': y['pracs']['Y1'].pk})
        self.assertEqual(ids(own), {y['schedules']['Y1'].pk})
        own_loc = self.api(x['owner']).get(SCHEDULES, {'location': x['locations']['X'].pk})
        self.assertEqual(ids(own_loc), {x['schedules']['X'].pk})

    def test_other_roles_keep_their_own_clinic_rule(self):
        # Non-Owners saw schedules of practitioners of their own clinic (user.clinic) before S2; that is unchanged.
        x, y = self.f['X'], self.f['Y']
        for role in ('staff', 'bm'):
            for fam in ('X', 'Y'):
                d = self.f[fam]
                with self.subTest(role=role, fam=fam):
                    r = self.api(d[role]).get(SCHEDULES)
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(ids(r), {d['schedules'][fam].pk})
        # The X practitioner's schedule at a Y location is no longer shown to X's own-clinic users either.
        self.assertNotIn(self.mixed_schedule.pk, ids(self.api(x['staff']).get(SCHEDULES)))
        self.assertEqual(ids(self.api(y['pract_users']['Y1']).get(SCHEDULES)), {y['schedules']['Y'].pk})

    def test_owner_lists_own_customer_reminders_only(self):
        for fam, other in (('X', 'Y'), ('Y', 'X')):
            d = self.f[fam]
            with self.subTest(owner=fam):
                r = self.api(d['owner']).get(REMINDERS)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(ids(r), {rem.pk for rem in d['reminders'].values()})
                body = r.content.decode()
                self.assertNotIn('S2-SENTINEL-MIXED', body)
                for key in self.f[other]['reminders']:
                    self.assertNotIn(f'S2-SENTINEL-{key}', body)
                    self.assertNotIn(f's2-patient-{key.lower()}@example.invalid', body)

    def test_reminder_detail_refuses_foreign_and_mixed_ids(self):
        x, y = self.f['X'], self.f['Y']
        self.assertEqual(self.api(x['owner']).get(f"{REMINDERS}{x['reminders']['X1'].pk}/").status_code, 200)
        for user, pk in ((y['owner'], x['reminders']['X1'].pk), (y['owner'], x['reminders']['X9'].pk),
                         (x['owner'], y['reminders']['Y1'].pk), (x['owner'], self.mixed_reminder.pk),
                         (y['owner'], self.mixed_reminder.pk), (y['staff'], x['reminders']['X'].pk)):
            with self.subTest(user=user.last_name, pk=pk):
                r = self.api(user).get(f'{REMINDERS}{pk}/')
                self.assertEqual(r.status_code, 404)
                self.assertNotIn('S2-SENTINEL', r.content.decode())

    def test_reminder_filter_treats_foreign_appointments_as_unknown(self):
        x, y = self.f['X'], self.f['Y']
        c = self.api(y['owner'])
        unknown = Appointment.objects.order_by('-pk').first().pk + 1000
        foreign = c.get(REMINDERS, {'appointment': x['appts']['X1'].pk})
        missing = c.get(REMINDERS, {'appointment': unknown})
        self.assertEqual(foreign.status_code, 400)
        self.assertEqual((foreign.status_code, foreign.data), (missing.status_code, missing.data))
        own = c.get(REMINDERS, {'appointment': y['appts']['Y1'].pk})
        self.assertEqual(ids(own), {y['reminders']['Y1'].pk})

    def test_reminders_for_other_roles(self):
        x, y = self.f['X'], self.f['Y']
        for role in ('staff', 'bm'):
            for fam in ('X', 'Y'):
                d = self.f[fam]
                with self.subTest(role=role, fam=fam):
                    r = self.api(d[role]).get(REMINDERS)
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(ids(r), {d['reminders'][fam].pk})
        # The X-clinic appointment of a Y patient is hidden from X's main-clinic users too.
        self.assertNotIn(self.mixed_reminder.pk, ids(self.api(x['staff']).get(REMINDERS)))

    def test_endpoints_stay_read_only(self):
        x = self.f['X']
        c = self.api(x['owner'])
        self.assertEqual(c.post(SCHEDULES, {}).status_code, 405)
        self.assertEqual(c.delete(f"{SCHEDULES}{x['schedules']['X'].pk}/").status_code, 405)
        self.assertEqual(c.post(REMINDERS, {}).status_code, 405)
        self.assertEqual(c.delete(f"{REMINDERS}{x['reminders']['X'].pk}/").status_code, 405)
