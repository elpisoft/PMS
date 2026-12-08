"""P2-0: the appointment list has a total, deterministic order, so pages never repeat or skip a row.

Before P2-0 the list sorted by (-date, -start_time) only. Appointments that share a date and start time (several
practitioners at 9:00 AM, or several branches) had no defined order, so PostgreSQL could place a tied row on two pages
and leave another tied row on none (measured 2026-12-08: 5 duplicated and 5 missing in a 1,125-row month).

Synthetic data, two unrelated customers:
  X: main clinic M and branches B1, B2. Owner; Staff at B1 (Diary edit); practitioners at M, B1 (two) and B2.
     January 2027. In the week of Monday 4 January every day has, per clinic, 4 appointments at 8:00 AM and 4 at
     9:00 AM. Every other January day has 2 appointments at 10:00 AM at B1. Rows are inserted in a shuffled order, so
     primary keys do not follow dates or times. A few cancelled rows check that the list still hides them.
  Y: main clinic and branch Y1 with appointments at the same dates and times as X.

These tests check that pages are exact and repeatable on an unchanged dataset. They do not claim that offset pagination
is consistent while rows are being created, deleted or moved between page requests (see apps.common.ordering).
"""
import datetime
import random
import re
import secrets
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import FeaturePermission, PermissionGroup, User
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.common.ordering import with_tiebreaker
from apps.patients.models import Patient
from apps.subscriptions.models import Subscription

URL = '/api/appointments/'
MONTH = (datetime.date(2027, 1, 1), datetime.date(2027, 1, 31))
WEEK = (datetime.date(2027, 1, 4), datetime.date(2027, 1, 10))   # Monday to Sunday
DAY = datetime.date(2027, 1, 6)


class StableAppointmentOrderingTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        cls.rows = []   # (id, family, clinic key, practitioner key, date, start_time, status)
        pending = []
        for fam, branches in (('X', ('B1', 'B2')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'P20 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {'M': main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'P20 Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            service = Service.objects.create(clinic=main, name=f'P20 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            pracs, patients = {}, {}
            prac_keys = [('M', 'M')] + [(b, b) for b in branches]
            if fam == 'X':
                prac_keys.append(('B1b', 'B1'))
            for pkey, ckey in prac_keys:
                user = cls._user(f'pract-{fam}{pkey}', 'PRACTITIONER', main, clinics[ckey])
                pracs[pkey] = Practitioner.objects.create(user=user, clinic=clinics[ckey], license_number='SYN',
                                                          specialization='Syn', consultation_fee=Decimal('1'))
            for ckey, clinic in clinics.items():
                patients[ckey] = Patient.objects.create(
                    clinic=main, home_branch=clinic, first_name='Synthetic', last_name=f'P20{fam}{ckey}',
                    date_of_birth='1990-01-01', gender='O', email=f'p20-{fam.lower()}{ckey.lower()}@example.invalid',
                    phone='+639170000000')
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, service=service, pracs=pracs, patients=patients)

            def add(ckey, pkey, day, hour, status='SCHEDULED'):
                pending.append((fam, ckey, pkey, day, datetime.time(hour), status))

            day = MONTH[0]
            while day <= MONTH[1]:
                if WEEK[0] <= day <= WEEK[1]:
                    for hour in (8, 9):
                        for ckey in clinics:
                            # four appointments per clinic share this date and start time
                            pkeys = ['B1', 'B1b', 'B1', 'B1b'] if ckey == 'B1' and fam == 'X' else [ckey] * 4
                            for pkey in pkeys:
                                add(ckey, pkey, day, hour)
                elif fam == 'X':
                    add('B1', 'B1', day, 10)
                    add('B1', 'B1b', day, 10)
                day += datetime.timedelta(days=1)
            if fam == 'X':
                for hour in (8, 9):   # cancelled rows at a tied time: still hidden from the Diary list
                    add('B1', 'B1', DAY, hour, status='CANCELLED')

        random.Random(20261208).shuffle(pending)
        objs = []
        for fam, ckey, pkey, day, start, status in pending:
            d = cls.f[fam]
            objs.append(Appointment(
                clinic=d['clinics'][ckey], patient=d['patients'][ckey], practitioner=d['pracs'][pkey],
                service=d['service'], date=day, start_time=start,
                end_time=(datetime.datetime.combine(day, start) + datetime.timedelta(hours=1)).time(),
                duration_minutes=60, status=status))
        created = Appointment.objects.bulk_create(objs)
        for obj, (fam, ckey, pkey, day, start, status) in zip(created, pending):
            cls.rows.append(dict(id=obj.id, fam=fam, clinic=ckey, prac=pkey, date=day, start=start, status=status))

        # Staff at B1 with Diary edit: restricted to B1.
        x = cls.f['X']
        cls.staff = cls._user('staff-X', 'STAFF', x['main'], x['clinics']['B1'])
        group = PermissionGroup.objects.create(clinic=x['main'], name='P20-staff', role_template='CUSTOM')
        FeaturePermission.objects.create(group=group, feature_key='diary', access_level='edit')
        cls.staff.permission_group = group
        cls.staff.save(update_fields=['permission_group'])

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'p20-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    # ── helpers ───────────────────────────────────────────────────────────────
    def api(self, user):
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def pages(self, user, **params):
        """Follow `next` from the first page; return the list of pages (each a list of ids) and the reported count."""
        client = self.api(user)
        query = '&'.join(f'{k}={v}' for k, v in params.items())
        url = f'{URL}?{query}'
        pages, count = [], None
        while url:
            response = client.get(url)
            self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
            count = response.data['count'] if count is None else count
            pages.append([row['id'] for row in response.data['results']])
            url = response.data['next']
            if url:
                url = url.split('testserver', 1)[-1]
            self.assertLessEqual(len(pages), 200, 'runaway pagination')
        return pages, count

    def expected(self, fam='X', clinic=None, prac=None, start=MONTH[0], end=MONTH[1], key=None, cancelled=False):
        rows = [r for r in self.rows
                if r['fam'] == fam and (cancelled or r['status'] != 'CANCELLED') and start <= r['date'] <= end
                and (clinic is None or r['clinic'] == clinic) and (prac is None or r['prac'] == prac)]
        key = key or (lambda r: (-r['date'].toordinal(), -(r['start'].hour * 60 + r['start'].minute), -r['id']))
        return [r['id'] for r in sorted(rows, key=key)]

    def assertExactPages(self, pages, count, expected):
        ids = [i for page in pages for i in page]
        self.assertEqual(len(ids), len(set(ids)), 'an appointment appeared on more than one page')
        self.assertEqual(set(ids), set(expected), 'an appointment was skipped or does not belong here')
        self.assertEqual(ids, expected, 'the order is not the business order with the id tie-breaker')
        self.assertEqual(count, len(expected))

    # ── the dataset really has ties ───────────────────────────────────────────
    def test_dataset_has_tied_dates_and_times_with_shuffled_ids(self):
        week_b1 = [r for r in self.rows if r['fam'] == 'X' and r['clinic'] == 'B1' and r['date'] == DAY
                   and r['start'].hour == 9 and r['status'] != 'CANCELLED']
        self.assertEqual(len(week_b1), 4)
        x_ids_in_time_order = self.expected()
        self.assertNotEqual(x_ids_in_time_order, sorted(x_ids_in_time_order, reverse=True),
                            'ids must not follow time order, or the tie-breaker would not be exercised')

    # ── every row exactly once, in a fixed order ──────────────────────────────
    def test_default_order_returns_every_row_once_for_several_page_sizes(self):
        owner = self.f['X']['owner']
        expected = self.expected()
        self.assertGreater(len(expected), 100, 'more rows than one page of the maximum size')
        for size in (7, 20, 100):
            with self.subTest(page_size=size):
                pages, count = self.pages(owner, start_date=MONTH[0], end_date=MONTH[1], page_size=size)
                self.assertExactPages(pages, count, expected)
                self.assertGreater(len(pages), 1)

    def test_default_page_size_and_maximum_are_unchanged(self):
        owner = self.f['X']['owner']
        default_pages, _ = self.pages(owner, start_date=MONTH[0], end_date=MONTH[1])
        self.assertEqual(len(default_pages[0]), 20)
        capped_pages, _ = self.pages(owner, start_date=MONTH[0], end_date=MONTH[1], page_size=200)
        self.assertEqual(len(capped_pages[0]), 100)

    def test_repeated_requests_give_identical_pages(self):
        owner = self.f['X']['owner']
        params = dict(start_date=WEEK[0], end_date=WEEK[1], page_size=7)
        first, _ = self.pages(owner, **params)
        for _ in range(3):
            again, _ = self.pages(owner, **params)
            self.assertEqual(again, first, 'page boundaries moved between identical requests')

    def test_sql_order_ends_with_the_primary_key(self):
        owner = self.api(self.f['X']['owner'])
        cases = {
            '': r'ORDER BY "appointments"\."date" DESC, "appointments"\."start_time" DESC, '
                r'"appointments"\."id" DESC',
            '&ordering=date,start_time': r'ORDER BY "appointments"\."date" ASC, '
                                         r'"appointments"\."start_time" ASC, "appointments"\."id" ASC',
        }
        for extra, pattern in cases.items():
            with self.subTest(ordering=extra or 'default'):
                with CaptureQueriesContext(connection) as ctx:
                    response = owner.get(f'{URL}?start_date={WEEK[0]}&end_date={WEEK[1]}{extra}')
                self.assertEqual(response.status_code, 200)
                page_sql = [q['sql'] for q in ctx.captured_queries
                            if 'FROM "appointments"' in q['sql'] and 'LIMIT' in q['sql']]
                self.assertTrue(page_sql)
                self.assertRegex(page_sql[-1], pattern)

    # ── supported custom orderings stay total ─────────────────────────────────
    def test_supported_custom_orderings_are_stable_and_complete(self):
        owner = self.f['X']['owner']
        minutes = lambda r: r['start'].hour * 60 + r['start'].minute   # noqa: E731
        cases = {
            'date,start_time': lambda r: (r['date'].toordinal(), minutes(r), r['id']),
            '-date,start_time': lambda r: (-r['date'].toordinal(), minutes(r), -r['id']),
            'start_time': lambda r: (minutes(r), r['id']),
            '-start_time,date': lambda r: (-minutes(r), r['date'].toordinal(), -r['id']),
        }
        for ordering, key in cases.items():
            with self.subTest(ordering=ordering):
                params = dict(start_date=WEEK[0], end_date=WEEK[1], page_size=9, ordering=ordering)
                pages, count = self.pages(owner, **params)
                self.assertExactPages(pages, count, self.expected(start=WEEK[0], end=WEEK[1], key=key))
                self.assertEqual(self.pages(owner, **params)[0], pages)

    def test_created_at_ordering_with_identical_timestamps(self):
        stamp = timezone.now()
        Appointment.objects.filter(clinic__in=self.f['X']['clinics'].values()).update(created_at=stamp)
        owner = self.f['X']['owner']
        for ordering, key in (('created_at', lambda r: r['id']), ('-created_at', lambda r: -r['id'])):
            with self.subTest(ordering=ordering):
                pages, count = self.pages(owner, start_date=WEEK[0], end_date=WEEK[1], page_size=11, ordering=ordering)
                self.assertExactPages(pages, count, self.expected(start=WEEK[0], end=WEEK[1], key=key))

    def test_unsupported_ordering_falls_back_to_the_stable_default(self):
        owner = self.f['X']['owner']
        for ordering in ('patient__last_name', 'id', 'status'):
            with self.subTest(ordering=ordering):
                pages, count = self.pages(owner, start_date=WEEK[0], end_date=WEEK[1], page_size=13, ordering=ordering)
                self.assertExactPages(pages, count, self.expected(start=WEEK[0], end=WEEK[1]))

    # ── day, week and month ranges ────────────────────────────────────────────
    def test_day_week_and_month_ranges_for_a_branch(self):
        owner = self.f['X']['owner']
        b1 = self.f['X']['clinics']['B1'].id
        for label, (start, end) in (('day', (DAY, DAY)), ('week', WEEK), ('month', MONTH)):
            with self.subTest(range=label):
                pages, count = self.pages(owner, start_date=start, end_date=end, clinic_branch=b1, page_size=5)
                self.assertExactPages(pages, count, self.expected(clinic='B1', start=start, end=end))

    # ── filters and scope are unchanged ───────────────────────────────────────
    def test_branch_filter(self):
        x = self.f['X']
        for key in ('M', 'B1', 'B2'):
            with self.subTest(branch=key):
                pages, count = self.pages(x['owner'], start_date=MONTH[0], end_date=MONTH[1],
                                          clinic_branch=x['clinics'][key].id, page_size=17)
                self.assertExactPages(pages, count, self.expected(clinic=key))

    def test_practitioner_filter(self):
        # Unchanged pre-existing behaviour: with ?practitioner= the list does not exclude CANCELLED rows (the exclusion
        # sits in the no-practitioner branch of get_queryset); the Diary grid hides them in the browser. P2-0 keeps it.
        x = self.f['X']
        for pkey in ('B1', 'B1b', 'B2'):
            with self.subTest(practitioner=pkey):
                pages, count = self.pages(x['owner'], start_date=MONTH[0], end_date=MONTH[1],
                                          practitioner=x['pracs'][pkey].id, page_size=6)
                self.assertExactPages(pages, count, self.expected(prac=pkey, cancelled=True))

    def test_branch_and_practitioner_filters_together(self):
        x = self.f['X']
        pages, count = self.pages(x['owner'], start_date=WEEK[0], end_date=WEEK[1],
                                  clinic_branch=x['clinics']['B1'].id, practitioner=x['pracs']['B1b'].id, page_size=4)
        self.assertExactPages(pages, count, self.expected(clinic='B1', prac='B1b', start=WEEK[0], end=WEEK[1],
                                                          cancelled=True))

    def test_restricted_staff_keeps_branch_scope(self):
        x = self.f['X']
        pages, count = self.pages(self.staff, start_date=MONTH[0], end_date=MONTH[1], page_size=8)
        self.assertExactPages(pages, count, self.expected(clinic='B1'))
        refused = self.api(self.staff).get(f'{URL}?start_date={WEEK[0]}&end_date={WEEK[1]}'
                                           f'&clinic_branch={x["clinics"]["B2"].id}')
        self.assertEqual(refused.status_code, 403)

    def test_customers_stay_isolated(self):
        x, y = self.f['X'], self.f['Y']
        x_ids = {r['id'] for r in self.rows if r['fam'] == 'X'}
        pages, count = self.pages(y['owner'], start_date=MONTH[0], end_date=MONTH[1], page_size=10)
        self.assertExactPages(pages, count, self.expected(fam='Y'))
        self.assertFalse(x_ids & {i for page in pages for i in page})
        # Another customer's branch id gives an empty list, as before.
        pages, count = self.pages(x['owner'], start_date=WEEK[0], end_date=WEEK[1],
                                  clinic_branch=y['clinics']['Y1'].id)
        self.assertEqual((pages, count), ([[]], 0))

    def test_cancelled_rows_stay_hidden(self):
        cancelled = {r['id'] for r in self.rows if r['status'] == 'CANCELLED'}
        self.assertEqual(len(cancelled), 2)
        pages, _ = self.pages(self.f['X']['owner'], start_date=DAY, end_date=DAY, page_size=3)
        self.assertFalse(cancelled & {i for page in pages for i in page})


class TiebreakerHelperTests(APITestCase):

    def test_with_tiebreaker(self):
        self.assertEqual(with_tiebreaker(['-date', '-start_time']), ['-date', '-start_time', '-id'])
        self.assertEqual(with_tiebreaker(['date', 'start_time']), ['date', 'start_time', 'id'])
        self.assertEqual(with_tiebreaker(['-date', 'start_time']), ['-date', 'start_time', '-id'])
        self.assertEqual(with_tiebreaker(['date', '-id']), ['date', '-id'])
        self.assertEqual(with_tiebreaker(['pk']), ['pk'])
        self.assertEqual(with_tiebreaker([]), ['id'])
        self.assertEqual(with_tiebreaker(None), ['id'])
