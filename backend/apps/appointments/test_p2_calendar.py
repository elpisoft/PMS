"""P2 (2026-12-08): Diary calendar retrieval, query batching, blocks, notes, arrivals and the practitioner list cache.

Synthetic data, two unrelated customers:
  X: main clinic M and branches B1, B2. Owner; Staff at B1 with Diary edit (restricted to B1); practitioners at B1
     (two) and B2. On DAY, B1 has appointments at shared start times across three cases (a manual case, a PACKAGE case
     with invoices, and a case with a USED session log), plus a cancelled and a soft-deleted row. B2 has its own rows.
  Y: a main clinic with appointments on the same day.

The central checks compare the new code paths with the per-row code they replace: a row serialized in a list (one
batched lookup for the page) must equal the same row serialized alone (the per-row queries used before P2).
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

import pytz
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.appointments.models import Appointment, BlockAppointment, CalendarNote
from apps.appointments.serializers import (
    AppointmentCalendarSerializer, AppointmentSerializer, ArrivalSerializer, BlockAppointmentSerializer,
    CalendarNoteSerializer,
)
from apps.billing.models import Invoice
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase, SessionConsumptionLog
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 2, 3)          # a Wednesday
WEEK = (datetime.date(2027, 2, 1), datetime.date(2027, 2, 7))
CAL = '/api/appointments/calendar/'


def week(**extra):
    params = {'start_date': WEEK[0], 'end_date': WEEK[1], **extra}
    return '&'.join(f'{k}={v}' for k, v in params.items())


class P2Base(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('B1', 'B2')), ('Y', ())):
            main = Clinic.objects.create(name=f'P2 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {'M': main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'P2 Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            service = Service.objects.create(clinic=main, name=f'P2 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            patient = Patient.objects.create(clinic=main, home_branch=main, first_name='Synthetic', last_name=f'P2{fam}',
                                             date_of_birth='1990-01-01', gender='O',
                                             email=f'p2-{fam.lower()}@example.invalid', phone='+639170000000')
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, service=service, patient=patient, pracs={})

        x = cls.f['X']
        for key, ckey in (('B1', 'B1'), ('B1b', 'B1'), ('B2', 'B2')):
            user = cls._user(f'pract-X{key}', 'PRACTITIONER', x['main'], x['clinics'][ckey])
            x['pracs'][key] = Practitioner.objects.create(user=user, clinic=x['clinics'][ckey], license_number='SYN',
                                                          specialization='Syn', consultation_fee=Decimal('1'))
        y = cls.f['Y']
        user = cls._user('pract-YM', 'PRACTITIONER', y['main'], y['main'])
        y['pracs']['M'] = Practitioner.objects.create(user=user, clinic=y['main'], license_number='SYN',
                                                      specialization='Syn', consultation_fee=Decimal('1'))

        patient = x['patient']
        cls.manual_case = PatientCase.objects.create(patient=patient, title='P2 manual', approved_sessions=10)
        cls.package_case = PatientCase.objects.create(patient=patient, title='P2 package', approved_sessions=10,
                                                      session_source='PACKAGE', package_cost=Decimal('5000'))
        cls.logged_case = PatientCase.objects.create(patient=patient, title='P2 logged', approved_sessions=10)

        cls.b1_rows = []
        cases = [cls.manual_case, cls.package_case, cls.logged_case, None]
        for i in range(16):   # four per start time: ties on (date, start_time)
            hour = 8 + i // 4
            cls.b1_rows.append(cls.appointment('X', 'B1', 'B1' if i % 2 else 'B1b', DAY, hour, case=cases[i % 4]))
        # earlier sessions of the same cases on another day (session numbers count every appointment of the case)
        for i, case in enumerate(cases[:3]):
            cls.b1_rows.append(cls.appointment('X', 'B1', 'B1', WEEK[0], 9 + i, case=case))
        cls.cancelled = cls.appointment('X', 'B1', 'B1', DAY, 8, status='CANCELLED')
        cls.deleted = cls.appointment('X', 'B1', 'B1', DAY, 9)
        cls.deleted.is_deleted = True
        cls.deleted.save(update_fields=['is_deleted'])
        cls.b2_rows = [cls.appointment('X', 'B2', 'B2', DAY, h) for h in (8, 9, 10)]
        cls.y_rows = [cls.appointment('Y', 'M', 'M', DAY, h) for h in (8, 9)]

        package_rows = [a for a in cls.b1_rows if a.patient_case_id == cls.package_case.id]
        for appointment in package_rows[:2]:
            Invoice.objects.create(clinic=x['clinics']['B1'], patient=patient, invoice_date=DAY,
                                   patient_case=cls.package_case, appointment=appointment)
        Invoice.objects.create(clinic=x['clinics']['B1'], patient=patient, invoice_date=DAY,
                               appointment=cls.b1_rows[0])
        logged_rows = [a for a in cls.b1_rows if a.patient_case_id == cls.logged_case.id]
        SessionConsumptionLog.objects.create(patient_case=cls.logged_case, appointment=logged_rows[0], action='USED',
                                             reason='p2')
        SessionConsumptionLog.objects.create(patient_case=cls.logged_case, appointment=logged_rows[1],
                                             action='REMOVED', reason='p2')

        # Staff at B1 with Diary edit: the Diary is restricted to B1.
        cls.staff = cls._user('staff-X', 'STAFF', x['main'], x['clinics']['B1'])
        group = PermissionGroup.objects.create(clinic=x['main'], name='P2-staff', role_template='CUSTOM')
        FeaturePermission.objects.create(group=group, feature_key='diary', access_level='edit')
        cls.staff.permission_group = group
        cls.staff.save(update_fields=['permission_group'])

    @classmethod
    def appointment(cls, fam, ckey, pkey, day, hour, case=None, status='SCHEDULED', arrival=None):
        d = cls.f[fam]
        extra = {'arrival_status': arrival} if arrival else {}
        return Appointment.objects.create(
            clinic=d['clinics'][ckey], patient=d['patient'], practitioner=d['pracs'][pkey], service=d['service'],
            patient_case=case, date=day, start_time=datetime.time(hour), end_time=datetime.time(hour + 1),
            duration_minutes=60, status=status, **extra)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'p2-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        cache.clear()

    def api(self, user):
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def get(self, user, url):
        return self.api(user).get(url)

    def queries(self, user, url):
        """Queries of one request, after a first request has filled the per-user caches (and outside token setup)."""
        client = self.api(user)
        self.assertEqual(client.get(url).status_code, 200)
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(client.get(url).status_code, 200)
        return len(ctx.captured_queries)

    def b(self, key, fam='X'):
        return self.f[fam]['clinics'][key].id

    @staticmethod
    def request_for(user):
        request = mock.Mock()
        request.user = user
        return request

    def alone(self, serializer_class, obj, user=None, **context):
        """The row serialized on its own: the per-row lookups that P2 batches."""
        if user is not None:
            context['request'] = self.request_for(user)
        return serializer_class(obj, context=context).data


class AppointmentCalendarTests(P2Base):

    def test_calendar_returns_the_branch_range_without_cancelled_or_deleted_rows(self):
        r = self.get(self.f['X']['owner'], f'{CAL}?{week(clinic_branch=self.b("B1"))}')
        self.assertEqual(r.status_code, 200, r.data)
        ids = [row['id'] for row in r.data['results']]
        self.assertEqual(sorted(ids), sorted(a.id for a in self.b1_rows))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn(self.cancelled.id, ids)
        self.assertNotIn(self.deleted.id, ids)
        self.assertEqual((r.data['count'], r.data['truncated'], r.data['limit']), (len(self.b1_rows), False, 3000))
        # ordered by date, start time, id
        rows = Appointment.objects.in_bulk(ids)
        keys = [(rows[i].date, rows[i].start_time, i) for i in ids]
        self.assertEqual(keys, sorted(keys))

    def test_calendar_rows_equal_the_full_appointment_values(self):
        owner = self.f['X']['owner']
        r = self.get(owner, f'{CAL}?{week(clinic_branch=self.b("B1"))}')
        fields = set(AppointmentCalendarSerializer.Meta.fields)
        self.assertEqual(set(r.data['results'][0]), fields)
        for row in r.data['results']:
            obj = Appointment.objects.get(pk=row['id'])
            full = self.alone(AppointmentSerializer, obj, owner)
            self.assertEqual(dict(row), {k: full[k] for k in fields}, row['id'])

    def test_every_list_row_equals_the_row_serialized_alone(self):
        # P2b: the page-level lookups give exactly the values of the per-row queries they replace.
        owner = self.f['X']['owner']
        r = self.get(owner, f'/api/appointments/?{week(clinic_branch=self.b("B1"), page_size=100)}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['results']), len(self.b1_rows))
        seen = {'session': set(), 'covered': set(), 'package_invoices': set()}
        for row in r.data['results']:
            obj = Appointment.objects.get(pk=row['id'])
            self.assertEqual(dict(row), dict(self.alone(AppointmentSerializer, obj, owner)), row['id'])
            seen['session'].add(row['case_session_number'])
            seen['covered'].add(row['is_covered_by_package'])
            seen['package_invoices'].add(row['package_invoices_count'])
        # the data exercises every branch of the batched lookups
        self.assertTrue({None, 1, 2, 3, 4, 5}.issubset(seen['session']), seen['session'])
        self.assertEqual(seen['covered'], {True, False})
        self.assertEqual(seen['package_invoices'], {0, 2})

    def test_query_count_does_not_grow_with_rows(self):
        owner = self.f['X']['owner']
        url = f'{CAL}?{week(clinic_branch=self.b("B1"))}'
        list_url = f'/api/appointments/?{week(clinic_branch=self.b("B1"), page_size=100)}'

        def count(u):
            return self.queries(owner, u)

        before = (count(url), count(list_url))
        for i in range(20):
            a = self.appointment('X', 'B1', 'B1b', WEEK[0] + datetime.timedelta(days=2 + i % 3), 13 + i % 4,
                                 case=(self.manual_case, self.package_case, self.logged_case)[i % 3])
            Invoice.objects.create(clinic=self.f['X']['clinics']['B1'], patient=self.f['X']['patient'],
                                   invoice_date=DAY, appointment=a)
        after = (count(url), count(list_url))
        self.assertEqual(before, after)
        self.assertLessEqual(after[0], 12)

    def test_both_dates_are_required(self):
        owner = self.f['X']['owner']
        for query in ('', f'start_date={WEEK[0]}', f'end_date={WEEK[1]}', f'start_date={WEEK[1]}&end_date={WEEK[0]}',
                      'start_date=2027-02-31&end_date=2027-03-01'):
            for url in (CAL, '/api/block-appointments/calendar/', '/api/calendar-notes/calendar/'):
                with self.subTest(url=url, query=query):
                    self.assertEqual(self.get(owner, f'{url}?{query}').status_code, 400)

    def test_above_the_limit_the_response_says_truncated(self):
        owner = self.f['X']['owner']
        with mock.patch('apps.appointments.views.CALENDAR_MAX_APPOINTMENTS', 5):
            r = self.get(owner, f'{CAL}?{week(clinic_branch=self.b("B1"))}')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['truncated'])
        self.assertEqual((r.data['count'], r.data['limit'], len(r.data['results'])), (len(self.b1_rows), 5, 5))
        expected = list(Appointment.objects.filter(pk__in=[a.id for a in self.b1_rows])
                        .order_by('date', 'start_time', 'id').values_list('id', flat=True)[:5])
        self.assertEqual([row['id'] for row in r.data['results']], expected)
        with mock.patch('apps.appointments.views.CALENDAR_MAX_APPOINTMENTS', len(self.b1_rows)):
            r = self.get(owner, f'{CAL}?{week(clinic_branch=self.b("B1"))}')
        self.assertFalse(r.data['truncated'])
        self.assertEqual(len(r.data['results']), len(self.b1_rows))

    def test_practitioner_filter(self):
        prac = self.f['X']['pracs']['B1b']
        r = self.get(self.f['X']['owner'], f'{CAL}?{week(clinic_branch=self.b("B1"), practitioner=prac.id)}')
        self.assertEqual(r.status_code, 200)
        expected = sorted(a.id for a in self.b1_rows if a.practitioner_id == prac.id)
        self.assertEqual(sorted(row['id'] for row in r.data['results']), expected)
        self.assertTrue(expected)

    def test_scope_follows_the_list_rules(self):
        x = self.f['X']
        # Owner: each branch tab, and the whole family without a branch
        r = self.get(x['owner'], f'{CAL}?{week(clinic_branch=self.b("B2"))}')
        self.assertEqual(sorted(row['id'] for row in r.data['results']), sorted(a.id for a in self.b2_rows))
        r = self.get(x['owner'], f'{CAL}?{week()}')
        self.assertEqual(sorted(row['id'] for row in r.data['results']),
                         sorted(a.id for a in self.b1_rows + self.b2_rows))
        # Staff restricted to B1: B1 allowed, B2 refused, no branch means B1 only
        self.assertEqual(self.get(self.staff, f'{CAL}?{week(clinic_branch=self.b("B1"))}').status_code, 200)
        self.assertEqual(self.get(self.staff, f'{CAL}?{week(clinic_branch=self.b("B2"))}').status_code, 403)
        r = self.get(self.staff, f'{CAL}?{week()}')
        self.assertEqual(sorted(row['id'] for row in r.data['results']), sorted(a.id for a in self.b1_rows))
        # Another customer sees none of X's rows, by branch id or without one
        y_owner = self.f['Y']['owner']
        for query in (week(clinic_branch=self.b('B1')), week()):
            r = self.get(y_owner, f'{CAL}?{query}')
            ids = {row['id'] for row in r.data.get('results', [])} if r.status_code == 200 else set()
            self.assertFalse(ids & {a.id for a in self.b1_rows + self.b2_rows}, query)
        r = self.get(y_owner, f'{CAL}?{week()}')
        self.assertEqual(sorted(row['id'] for row in r.data['results']), sorted(a.id for a in self.y_rows))

    def test_calendar_is_read_only(self):
        r = self.api(self.f['X']['owner']).post(f'{CAL}?{week()}', {}, format='json')
        self.assertEqual(r.status_code, 405)

    def test_available_slots_endpoint_is_removed(self):
        r = self.get(self.f['X']['owner'],
                     f'/api/appointments/available_slots/?date={DAY}&practitioner={self.f["X"]["pracs"]["B1"].id}')
        self.assertEqual(r.status_code, 404)


class ArrivalsTests(P2Base):

    def test_arrivals_are_slim_and_equal_the_full_values(self):
        today = datetime.datetime.now(pytz.timezone('Asia/Manila')).date()
        arrived = [self.appointment('X', 'B1', 'B1', today, h, case=self.manual_case, arrival='ARRIVED')
                   for h in (10, 8, 9)]
        self.appointment('X', 'B1', 'B1', today, 11)                     # not arrived
        y = self.appointment('Y', 'M', 'M', today, 8, arrival='ARRIVED')  # another customer
        owner = self.f['X']['owner']
        r = self.get(owner, '/api/appointments/today-arrivals/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([row['id'] for row in r.data], [a.id for a in sorted(arrived, key=lambda a: a.start_time)])
        self.assertNotIn(y.id, [row['id'] for row in r.data])
        fields = set(ArrivalSerializer.Meta.fields)
        for row in r.data:
            self.assertEqual(set(row), fields)
            full = self.alone(AppointmentSerializer, Appointment.objects.get(pk=row['id']), owner)
            self.assertEqual(dict(row), {k: full[k] for k in fields})


class BlockTests(P2Base):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        x = cls.f['X']
        owner, pracs = x['owner'], x['pracs']
        cls.blocks = []
        for i in range(27):   # more than one page, with ties on date and start time
            kind = ('ALL', 'SELECTED', 'SELF')[i % 3]
            block = BlockAppointment.objects.create(
                clinic=x['clinics']['B1' if i % 2 else 'B2'], event_name=f'P2 block {i}',
                date=WEEK[0] + datetime.timedelta(days=i % 3), start_time=datetime.time(9 + i % 2),
                end_time=datetime.time(10 + i % 2), visibility_type=kind,
                created_by=pracs['B1'].user if kind == 'SELF' else owner,
                practitioner=pracs['B2'] if i % 5 == 0 else None, modified_by=owner if i % 4 == 0 else None)
            if kind == 'SELECTED':
                block.visible_to_users.set([owner, pracs['B1'].user, pracs['B1b'].user, cls.staff][: 2 + i % 3])
            cls.blocks.append(block)
        BlockAppointment.objects.create(clinic=cls.f['Y']['main'], event_name='P2 Y', date=DAY,
                                        start_time=datetime.time(9), end_time=datetime.time(10),
                                        created_by=cls.f['Y']['owner'])

    def test_calendar_rows_equal_the_block_serialized_alone(self):
        kinds = set()
        for user in (self.f['X']['owner'], self.f['X']['pracs']['B1'].user, self.staff):
            r = self.get(user, f'/api/block-appointments/calendar/?{week()}')
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.data)
            for row in r.data:
                block = BlockAppointment.objects.get(pk=row['id'])
                self.assertEqual(dict(row), dict(self.alone(BlockAppointmentSerializer, block)), row['id'])
                kinds.add((row['visibility_type'], bool(row['participant_practitioner_ids']),
                           bool(row['affected_practitioner_ids'])))
        # SELECTED with practitioner participants, SELF without a practitioner (the creator), ALL with one
        self.assertTrue({('SELECTED', True, True), ('SELF', False, True), ('ALL', False, True),
                         ('ALL', False, False)} <= kinds, kinds)

    def test_list_pages_are_complete_and_match_the_calendar(self):
        owner = self.f['X']['owner']
        cal = self.get(owner, f'/api/block-appointments/calendar/?{week()}').data
        ids, url = [], f'/api/block-appointments/?{week()}'
        while url:
            r = self.get(owner, url)
            ids += [row['id'] for row in r.data['results']]
            url = r.data['next']
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sorted(ids), sorted(row['id'] for row in cal))
        # Owner: ALL, SELECTED including the Owner, and nothing of another customer; others' "only me" blocks stay hidden
        self.assertEqual(sorted(ids), sorted(b.id for b in self.blocks if b.visibility_type != 'SELF'))
        self.assertEqual(ids, [row['id'] for row in cal])                  # same order: -date, -start_time, -id

    def test_query_count_does_not_grow_with_blocks(self):
        owner = self.f['X']['owner']

        def count():
            return self.queries(owner, f'/api/block-appointments/calendar/?{week()}')

        before = count()
        for i in range(10):
            block = BlockAppointment.objects.create(
                clinic=self.f['X']['clinics']['B1'], event_name='P2 extra', date=WEEK[1],
                start_time=datetime.time(14), end_time=datetime.time(15), visibility_type='SELECTED',
                created_by=owner, modified_by=owner)
            block.visible_to_users.set([owner, self.f['X']['pracs']['B1b'].user])
        self.assertEqual(count(), before)


class NoteTests(P2Base):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        x = cls.f['X']
        cls.notes = []
        for i in range(25):   # more than one page of 20; ties on date and start time
            cls.notes.append(CalendarNote.objects.create(
                clinic=x['clinics']['B1'], date=WEEK[0] + datetime.timedelta(days=i % 2),
                start_time=datetime.time(9), end_time=datetime.time(10), message=f'P2 note {i}',
                practitioner=x['pracs']['B1'] if i % 3 == 0 else (x['pracs']['B1b'] if i % 3 == 1 else None),
                created_by=x['owner'], modified_by=cls.staff if i % 2 else x['owner']))
        CalendarNote.objects.create(clinic=x['clinics']['B2'], date=DAY, start_time=datetime.time(9),
                                    end_time=datetime.time(10), message='P2 B2 note', created_by=x['owner'])

    def test_calendar_returns_every_note_of_the_range(self):
        owner = self.f['X']['owner']
        r = self.get(owner, f'/api/calendar-notes/calendar/?{week(clinic_branch=self.b("B1"))}')
        self.assertEqual(r.status_code, 200)
        ids = [row['id'] for row in r.data]
        self.assertEqual(sorted(ids), sorted(n.id for n in self.notes))
        for row in r.data:
            self.assertEqual(dict(row), dict(self.alone(CalendarNoteSerializer, CalendarNote.objects.get(pk=row['id']))))
        # the paginated list gives the same rows, in the same order, without repeats
        listed, url = [], f'/api/calendar-notes/?{week(clinic_branch=self.b("B1"))}'
        while url:
            page = self.get(owner, url).data
            listed += [row['id'] for row in page['results']]
            url = page['next']
        self.assertEqual(listed, ids)

    def test_calendar_practitioner_filter_keeps_notes_without_a_practitioner(self):
        prac = self.f['X']['pracs']['B1']
        r = self.get(self.f['X']['owner'],
                     f'/api/calendar-notes/calendar/?{week(clinic_branch=self.b("B1"), practitioner=prac.id)}')
        expected = sorted(n.id for n in self.notes if n.practitioner_id in (prac.id, None))
        self.assertEqual(sorted(row['id'] for row in r.data), expected)

    def test_calendar_scope(self):
        self.assertEqual(self.get(self.staff, f'/api/calendar-notes/calendar/?{week(clinic_branch=self.b("B2"))}')
                         .status_code, 403)
        r = self.get(self.f['Y']['owner'], f'/api/calendar-notes/calendar/?{week(clinic_branch=self.b("B1"))}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, [])

    def test_query_count_does_not_grow_with_notes(self):
        owner = self.f['X']['owner']
        url = f'/api/calendar-notes/calendar/?{week(clinic_branch=self.b("B1"))}'
        before = self.queries(owner, url)
        for i in range(10):
            CalendarNote.objects.create(clinic=self.f['X']['clinics']['B1'], date=WEEK[1], start_time=datetime.time(9),
                                        end_time=datetime.time(10), message='extra', created_by=self.staff,
                                        modified_by=self.staff)
        self.assertEqual(self.queries(owner, url), before)


class PractitionerListCacheTests(P2Base):

    def listed(self, branch='B1'):
        r = self.get(self.f['X']['owner'], f'/api/appointments/practitioners/?clinic_branch={self.b(branch)}')
        self.assertEqual(r.status_code, 200)
        return {str(p['id']): p for p in r.data['practitioners']}

    def test_new_practitioner_shows_without_waiting_for_the_cache(self):
        self.assertIn(str(self.f['X']['pracs']['B1'].id), self.listed())
        user = self._user('pract-new', 'PRACTITIONER', self.f['X']['main'], self.f['X']['clinics']['B1'])
        new = Practitioner.objects.create(user=user, clinic=self.f['X']['clinics']['B1'], license_number='SYN',
                                          specialization='Syn', consultation_fee=Decimal('1'))
        self.assertIn(str(new.id), self.listed())

    def test_deactivated_user_and_new_hours_show_at_once(self):
        prac = self.f['X']['pracs']['B1b']
        self.assertIn(str(prac.id), self.listed())
        access = UserBranchAccess.objects.create(user=prac.user, branch=self.f['X']['clinics']['B1'], is_active=True,
                                                 duty_days=['Mon'], duty_start_time=datetime.time(7),
                                                 duty_end_time=datetime.time(11))
        self.assertEqual(self.listed()[str(prac.id)]['availability']['duty_start_time'], '07:00')
        self.assertEqual([b['branch_id'] for b in self.listed()[str(prac.id)]['assigned_branches']],
                         [access.branch_id])
        user = User.objects.get(pk=prac.user_id)
        user.is_active = False
        user.save()
        self.assertNotIn(str(prac.id), self.listed())

    def test_sign_in_bookkeeping_keeps_the_cache(self):
        self.listed()
        with mock.patch('apps.appointments.practitioner_cache.invalidate') as invalidate:
            user = User.objects.get(pk=self.f['X']['owner'].pk)
            user.last_login = timezone.now()
            user.save(update_fields=['last_login'])
            invalidate.assert_not_called()
            user.first_name = 'Renamed'
            user.save(update_fields=['first_name'])
            invalidate.assert_called()

    def test_other_customer_change_keeps_this_customer_cache(self):
        from apps.appointments import practitioner_cache
        key = practitioner_cache.cache_key(self.f['X']['main'].id, str(self.b('B1')))
        user = User.objects.get(pk=self.f['Y']['pracs']['M'].user_id)
        user.first_name = 'Renamed'
        user.save()
        self.assertEqual(practitioner_cache.cache_key(self.f['X']['main'].id, str(self.b('B1'))), key)

    def test_all_branches_hours_and_branch_list_match_the_access_rows(self):
        prac = self.f['X']['pracs']['B2']
        for ckey, start in (('B2', 8), ('B1', 13)):
            UserBranchAccess.objects.create(user=prac.user, branch=self.f['X']['clinics'][ckey], is_active=True,
                                            duty_days=['Tue'], duty_start_time=datetime.time(start),
                                            duty_end_time=datetime.time(start + 3))
        UserBranchAccess.objects.create(user=prac.user, branch=self.f['X']['main'], is_active=False,
                                        duty_days=['Fri'], duty_start_time=datetime.time(7),
                                        duty_end_time=datetime.time(9))
        r = self.get(self.f['X']['owner'], '/api/appointments/practitioners/')
        row = next(p for p in r.data['practitioners'] if p['id'] == prac.id)
        from apps.accounts.utils.schedule import schedule_from_accesses
        self.assertEqual(row['availability']['duty_schedule'], schedule_from_accesses(prac.user))
        self.assertEqual(row['assigned_branches'],
                         list(prac.user.branch_accesses.filter(is_active=True).values('branch_id', 'branch__name')))
        self.assertEqual([b['branch__name'] for b in row['assigned_branches']],
                         sorted(b['branch__name'] for b in row['assigned_branches']))


class PrintOrderingTests(P2Base):

    def test_print_pages_are_exact_with_ties(self):
        owner = self.f['X']['owner']
        ids, url = [], f'/api/appointments-print/?date_from={DAY}&date_to={DAY}&page_size=5'
        while url:
            r = self.get(owner, url)
            self.assertEqual(r.status_code, 200)
            ids += [row['id'] for row in r.data['results']]
            url = r.data['next']
        expected = list(Appointment.objects.filter(
            clinic__in=self.f['X']['clinics'].values(), date=DAY, is_deleted=False)
            .order_by('date', 'start_time', 'id').values_list('id', flat=True))
        self.assertEqual(ids, expected)
