"""S3-F (SEC-28): Diary, occupancy and notification live updates reach only users who may open the branch.

Real sockets through config.asgi (JWTAuthMiddleware, bearer subprotocol) on an in-memory channel layer, real JWTs,
synthetic data:
  X: main clinic M, branches B1, B2, B3.
     Owner; Staff at B1; Frontdesk working at B1 and B2; Branch Manager of B1 with B2 as an extra Diary branch at View;
     Branch Manager of M with B2 as an extra Diary branch at Edit; Practitioner at B2.
  Y: main clinic YM with an Owner and a Staff user.

Who may open which branch's Diary (the expected recipients of each branch's events):
  M:  Owner X, BM-edit                      B1: Owner X, Staff B1, Frontdesk, BM-view
  B2: Owner X, Frontdesk, BM-view, BM-edit, Practitioner B2          B3: Owner X          YM: Owner Y, Staff Y
"""
import asyncio
import datetime
import json
import secrets
from decimal import Decimal
from unittest import mock

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.appointments.calendar_events import emit_calendar_event
from apps.appointments.live_access import live_update_branch_ids
from apps.appointments.models import Appointment, BlockAppointment, CalendarNote
from apps.appointments.occupancy_events import emit_occupancy_update
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.notifications.services.notification_service import create_notification, notification_push_recipient_ids
from apps.patients.models import Patient, PatientCase
from apps.subscriptions.models import Subscription

IN_MEMORY = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
CAL, OCC, NOTIF = '/ws/calendar/', '/ws/occupancy/', '/ws/notifications/'
DAY = datetime.date(2027, 1, 6)   # a Wednesday, inside the default duty days
LISTENERS = ('owner_x', 'staff_b1', 'frontdesk', 'bm_view', 'bm_edit', 'pract_b2', 'owner_y', 'staff_y')
EXPECTED = {
    'M': {'owner_x', 'bm_edit'},
    'B1': {'owner_x', 'staff_b1', 'frontdesk', 'bm_view'},
    'B2': {'owner_x', 'frontdesk', 'bm_view', 'bm_edit', 'pract_b2'},
    'B3': {'owner_x'},
    'YM': {'owner_y', 'staff_y'},
}
ALL_CAL_EVENTS = ('APPOINTMENT_CREATED', 'APPOINTMENT_UPDATED', 'APPOINTMENT_DELETED', 'BLOCK_CREATED',
                  'BLOCK_UPDATED', 'BLOCK_DELETED', 'NOTE_CREATED', 'NOTE_UPDATED', 'NOTE_DELETED', 'PATIENT_CREATED')
CONFIRM = 'apps.notifications.services.communication_service.send_booking_confirmation'
CANCEL_EMAIL = 'apps.appointments.views.send_appointment_cancellation_email'
QUIET = 0.05


@override_settings(CHANNEL_LAYERS=IN_MEMORY, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LiveUpdateBranchBase(TransactionTestCase):

    def setUp(self):
        from config.asgi import application
        self.application = application
        mock.patch(CONFIRM).start()
        mock.patch(CANCEL_EMAIL, return_value=(True, None)).start()
        self.addCleanup(mock.patch.stopall)
        self.c, self.u, self.pr, self.pa, self.cs = {}, {}, {}, {}, {}
        for fam, main_key, branches in (('X', 'M', ('B1', 'B2', 'B3')), ('Y', 'YM', ())):
            main = Clinic.objects.create(name=f'S3F Synthetic {main_key}', is_main_branch=True, setup_complete=True)
            self.c[main_key] = main
            for b in branches:
                self.c[b] = Clinic.objects.create(name=f'S3F Synthetic {b}', is_main_branch=False,
                                                  parent_clinic=main, setup_complete=True)
            owner = self._user(f'owner_{fam.lower()}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
        x, y = self.c['M'], self.c['YM']
        self.service = {k: Service.objects.create(clinic=m, name=f'S3F Service {k}', duration_minutes=60,
                                                  price=Decimal('100'), is_package=False, is_active=True)
                        for k, m in (('X', x), ('Y', y))}
        self._grant(self._user('staff_b1', 'STAFF', x, self.c['B1']), x, {'diary': 'edit'})
        self._grant(self._user('staff_y', 'STAFF', y, y), y, {'diary': 'edit'})
        frontdesk = self._user('frontdesk', 'STAFF', x, self.c['B1'])
        self._grant(frontdesk, x, {'diary': 'edit'})
        for b in ('B1', 'B2'):
            UserBranchAccess.objects.create(user=frontdesk, branch=self.c[b], is_active=True)
        bm_view = self._user('bm_view', 'BRANCH_MANAGER', x, self.c['B1'])
        UserBranchAccess.objects.create(user=bm_view, branch=self.c['B1'], is_managed=True)
        self._grant(bm_view, x, {'diary': 'edit', 'diary_other_branches': 'view'})
        bm_view.extra_diary_branches.add(self.c['B2'])
        bm_edit = self._user('bm_edit', 'BRANCH_MANAGER', x, x)
        UserBranchAccess.objects.create(user=bm_edit, branch=x, is_managed=True)
        self._grant(bm_edit, x, {'diary': 'edit', 'diary_other_branches': 'edit'})
        bm_edit.extra_diary_branches.add(self.c['B2'])
        # One practitioner and one client per clinic. Only the B2 practitioner listens.
        for key, clinic in self.c.items():
            fam_main = y if key == 'YM' else x
            name = 'pract_b2' if key == 'B2' else f'pract_{key.lower()}'
            user = self._user(name, 'PRACTITIONER', fam_main, clinic)
            self.pr[key] = Practitioner.objects.create(user=user, clinic=clinic, license_number='SYN',
                                                       specialization='Syn', consultation_fee=Decimal('1'))
            self.pa[key] = Patient.objects.create(
                clinic=fam_main, home_branch=clinic, first_name='Synthetic',
                last_name=f'S3FSENTINEL{key}{secrets.token_hex(3)}', date_of_birth='1990-01-01', gender='O',
                email=f's3f-{key.lower()}@example.invalid', phone='+639170000000')
            self.cs[key] = PatientCase.objects.create(patient=self.pa[key], title=f'S3F-{key}')

    def _user(self, label, role, clinic, branch):
        user = User.objects.create_user(email=f's3f-{label}@example.invalid', password='Syn-' + secrets.token_urlsafe(16),
                                        first_name='Synthetic', last_name=label, role=role, clinic=clinic,
                                        clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        self.u[label] = user
        return user

    @staticmethod
    def _grant(user, clinic, features):
        group = PermissionGroup.objects.create(clinic=clinic, name=f'S3F-{user.email}', role_template='CUSTOM')
        for key, level in features.items():
            FeaturePermission.objects.create(group=group, feature_key=key, access_level=level)
        user.permission_group = group
        user.save(update_fields=['permission_group'])

    # ── sockets ───────────────────────────────────────────────────────────────

    async def open(self, name, path):
        token = str(AccessToken.for_user(self.u[name]))
        comm = WebsocketCommunicator(self.application, path, headers=[(b'sec-websocket-protocol', f'bearer, {token}'.encode())],
                                     subprotocols=['bearer', token])
        connected, _ = await comm.connect(timeout=5)
        self.assertTrue(connected, f'{name} could not connect to {path}')
        return comm

    async def open_all(self, path, names=LISTENERS):
        return {name: await self.open(name, path) for name in names}

    @staticmethod
    async def close_all(socks):
        for comm in socks.values():
            await comm.disconnect()

    async def expect(self, socks, expected):
        """expected: {name: [event names in order]} (calendar) or {name: n frames}; others must receive nothing."""
        frames = {}
        for name, comm in socks.items():
            want = expected.get(name, [])
            got = []
            for _ in (want if isinstance(want, list) else range(want)):
                got.append(await comm.receive_json_from(timeout=3))
            self.assertTrue(await comm.receive_nothing(timeout=QUIET), f'{name}: unexpected extra frame')
            if isinstance(want, list) and want:
                self.assertEqual([f.get('event') for f in got], want, name)
            frames[name] = got
        return frames

    def cal_expect(self, key, event):
        return {name: [event] for name in EXPECTED[key]}

    def move_expect(self, old, new, kind):
        out = {}
        for name in LISTENERS:
            events = ([f'{kind}_DELETED'] if name in EXPECTED[old] else []) + \
                     ([f'{kind}_UPDATED'] if name in EXPECTED[new] else [])
            if events:
                out[name] = events
        return out

    def api(self, name):
        client = APIClient(raise_request_exception=False)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(self.u[name]).access_token}')
        return client

    async def call(self, name, method, url, body=None):
        return await database_sync_to_async(lambda: getattr(self.api(name), method)(url, body, format='json'))()

    @staticmethod
    async def settle():
        # A socket applies an access change when it processes the change notice. A *grant* therefore takes effect a
        # moment later (events in between are not delivered); a *revocation* is safe at once because every event's
        # branch is re-checked before delivery. Give the consumers that moment before the next event.
        await asyncio.sleep(0.2)

    def booking(self, key, hour=10, fam='X'):
        return {'clinic': self.c[key].id, 'patient': self.pa[key].id, 'patient_case': self.cs[key].id,
                'practitioner': self.pr[key].id, 'service': self.service[fam].id, 'appointment_type': 'THERAPY',
                'date': str(DAY), 'start_time': f'{hour:02d}:00:00', 'end_time': f'{hour + 1:02d}:00:00',
                'duration_minutes': 60}

    def make_appointment(self, key, hour=8, status='SCHEDULED'):
        fam = 'Y' if key == 'YM' else 'X'
        return Appointment.objects.create(clinic=self.c[key], patient=self.pa[key], patient_case=self.cs[key],
                                          practitioner=self.pr[key], service=self.service[fam], date=DAY,
                                          start_time=datetime.time(hour), end_time=datetime.time(hour + 1),
                                          status=status)


class CalendarRoutingTests(LiveUpdateBranchBase):

    async def test_each_branch_reaches_only_users_who_may_open_it(self):
        socks = await self.open_all(CAL)
        for key in EXPECTED:
            with self.subTest(branch=key):
                await database_sync_to_async(emit_calendar_event)(
                    self.c[key].id, 'APPOINTMENT_CREATED', {'id': 1, 'clinic': self.c[key].id, 'marker': key})
                frames = await self.expect(socks, self.cal_expect(key, 'APPOINTMENT_CREATED'))
                for name in EXPECTED[key]:   # one copy each, and the payload is the branch's own
                    self.assertEqual(frames[name][0]['data']['marker'], key)
        await self.close_all(socks)

    async def test_every_calendar_event_type_is_branch_scoped(self):
        socks = await self.open_all(CAL)
        for event in ALL_CAL_EVENTS:
            with self.subTest(event=event):
                # visibility_type: block payloads always carry it (block events also follow block visibility, see
                # test_block_event_visibility); appointment and note events ignore it.
                await database_sync_to_async(emit_calendar_event)(
                    self.c['B2'].id, event, {'id': 7, 'clinic': self.c['B2'].id, 'visibility_type': 'ALL'})
                await self.expect(socks, self.cal_expect('B2', event))
        await self.close_all(socks)

    async def test_a_move_tells_the_old_branch_only_the_id(self):
        socks = await self.open_all(CAL)
        for kind in ('APPOINTMENT', 'BLOCK', 'NOTE'):
            with self.subTest(kind=kind):
                await database_sync_to_async(emit_calendar_event)(
                    self.c['B2'].id, f'{kind}_UPDATED',
                    {'id': 9, 'clinic': self.c['B2'].id, 'secret': 'B2 details', 'visibility_type': 'ALL'},
                    previous_clinic_id=self.c['B1'].id)
                frames = await self.expect(socks, self.move_expect('B1', 'B2', kind))
                self.assertEqual(frames['staff_b1'][0]['data'], {'id': 9, 'clinic': self.c['B1'].id})


class OccupancyRoutingTests(LiveUpdateBranchBase):

    async def test_occupancy_reaches_only_users_who_may_open_the_branch(self):
        appts = {key: await database_sync_to_async(self.make_appointment)(key, status='IN_PROGRESS') for key in EXPECTED}
        socks = await self.open_all(OCC)
        for key in EXPECTED:
            with self.subTest(branch=key):
                appt = await database_sync_to_async(
                    lambda: Appointment.objects.select_related('clinic', 'patient', 'practitioner__user', 'service')
                    .get(pk=appts[key].pk))()
                await database_sync_to_async(emit_occupancy_update)(appt)
                frames = await self.expect(socks, {name: 1 for name in EXPECTED[key]})
                for name in EXPECTED[key]:
                    self.assertEqual(frames[name][0]['type'], 'OCCUPANCY_UPDATE')
                    self.assertEqual(frames[name][0]['appointment_id'], appts[key].pk)
                    self.assertNotIn('clinic_id', frames[name][0])
        await self.close_all(socks)


class RealWriteTests(LiveUpdateBranchBase):

    async def test_api_writes_broadcast_to_the_record_branch_only(self):
        socks = await self.open_all(CAL)
        r = await self.call('owner_x', 'post', '/api/appointments/', self.booking('B1'))
        self.assertEqual(r.status_code, 201, r.data)
        appt_id = r.data['id']
        await self.expect(socks, self.cal_expect('B1', 'APPOINTMENT_CREATED'))
        # O-1 (2026-12-09): the move is a reschedule at B2, so the B1 practitioner needs an assignment there.
        await database_sync_to_async(UserBranchAccess.objects.create)(
            user=self.pr['B1'].user, branch=self.c['B2'], is_active=True)
        r = await self.call('owner_x', 'patch', f'/api/appointments/{appt_id}/', {'clinic': self.c['B2'].id})
        self.assertEqual(r.status_code, 200, r.data)
        frames = await self.expect(socks, self.move_expect('B1', 'B2', 'APPOINTMENT'))
        self.assertEqual(frames['staff_b1'][0]['data'], {'id': appt_id, 'clinic': self.c['B1'].id})
        for action in ('confirm', 'check_in'):
            r = await self.call('owner_x', 'post', f'/api/appointments/{appt_id}/{action}/')
            self.assertEqual(r.status_code, 200, r.data)
            await self.expect(socks, self.cal_expect('B2', 'APPOINTMENT_UPDATED'))
        r = await self.call('owner_x', 'post', f'/api/appointments/{appt_id}/cancel/', {'cancellation_reason': 'S3F'})
        self.assertEqual(r.status_code, 200, r.data)
        await self.expect(socks, self.cal_expect('B2', 'APPOINTMENT_UPDATED'))
        r = await self.call('owner_x', 'delete', f'/api/appointments/{appt_id}/')
        self.assertIn(r.status_code, (200, 204))
        await self.expect(socks, self.cal_expect('B2', 'APPOINTMENT_DELETED'))

        block = {'clinic': self.c['B1'].id, 'event_name': 'S3F', 'date': str(DAY), 'start_time': '09:00:00',
                 'end_time': '10:00:00', 'visibility_type': 'ALL'}
        r = await self.call('staff_b1', 'post', '/api/block-appointments/', block)
        self.assertEqual(r.status_code, 201, r.data)
        block_id = r.data['id']
        await self.expect(socks, self.cal_expect('B1', 'BLOCK_CREATED'))
        r = await self.call('owner_x', 'patch', f'/api/block-appointments/{block_id}/', {'clinic': self.c['B3'].id})
        self.assertEqual(r.status_code, 200, r.data)
        await self.expect(socks, self.move_expect('B1', 'B3', 'BLOCK'))
        r = await self.call('owner_x', 'delete', f'/api/block-appointments/{block_id}/')
        self.assertIn(r.status_code, (200, 204))
        await self.expect(socks, self.cal_expect('B3', 'BLOCK_DELETED'))

        note = {'clinic': self.c['B2'].id, 'date': str(DAY), 'start_time': '09:00:00', 'end_time': '09:30:00',
                'message': 'S3F note'}
        r = await self.call('pract_b2', 'post', '/api/calendar-notes/', note)
        self.assertEqual(r.status_code, 201, r.data)
        note_id = r.data['id']
        await self.expect(socks, self.cal_expect('B2', 'NOTE_CREATED'))
        r = await self.call('owner_x', 'patch', f'/api/calendar-notes/{note_id}/', {'clinic': self.c['M'].id})
        self.assertEqual(r.status_code, 200, r.data)
        await self.expect(socks, self.move_expect('B2', 'M', 'NOTE'))
        r = await self.call('owner_x', 'delete', f'/api/calendar-notes/{note_id}/')
        self.assertIn(r.status_code, (200, 204))
        await self.expect(socks, self.cal_expect('M', 'NOTE_DELETED'))

        r = await self.call('owner_y', 'post', '/api/appointments/', self.booking('YM', fam='Y'))
        self.assertEqual(r.status_code, 201, r.data)
        await self.expect(socks, self.cal_expect('YM', 'APPOINTMENT_CREATED'))
        await self.close_all(socks)

    async def test_payloads_never_carry_another_branch_client(self):
        socks = await self.open_all(CAL)
        occ = await self.open_all(OCC, names=('staff_b1', 'owner_y'))
        r = await self.call('owner_x', 'post', '/api/appointments/', self.booking('B2'))
        self.assertEqual(r.status_code, 201, r.data)
        await self.call('owner_x', 'post', f'/api/appointments/{r.data["id"]}/check_in/')
        sentinel = self.pa['B2'].last_name
        for name in ('staff_b1', 'owner_y', 'staff_y'):
            self.assertTrue(await socks[name].receive_nothing(timeout=QUIET), name)
        for name, comm in occ.items():
            self.assertTrue(await comm.receive_nothing(timeout=QUIET), name)
        frames = []
        for name in EXPECTED['B2']:
            frames.append(await socks[name].receive_json_from(timeout=3))
        self.assertTrue(any(sentinel in json.dumps(f) for f in frames))   # authorized users do get it
        await self.close_all(socks)
        await self.close_all(occ)

    async def test_refused_writes_broadcast_nothing(self):
        own = await database_sync_to_async(self.make_appointment)('B1')
        socks = await self.open_all(CAL)
        occ = await self.open_all(OCC)
        attempts = [
            ('post', '/api/appointments/', self.booking('B2')),                       # S3-A: 403
            ('patch', f'/api/appointments/{own.pk}/', {'clinic': self.c['B2'].id}),  # S3-A move: 403
            ('post', '/api/block-appointments/', {'clinic': self.c['B2'].id, 'event_name': 'x', 'date': str(DAY),
                                                  'start_time': '09:00:00', 'end_time': '10:00:00',
                                                  'visibility_type': 'ALL'}),
            ('post', '/api/calendar-notes/', {'clinic': self.c['B2'].id, 'date': str(DAY), 'start_time': '09:00:00',
                                              'end_time': '09:30:00', 'message': 'x'}),
            ('post', '/api/appointments/', self.booking('B1') | {'clinic': self.c['YM'].id}),   # R-30: 400
        ]
        for method, url, body in attempts:
            with self.subTest(url=url, method=method):
                r = await self.call('staff_b1', method, url, body)
                self.assertIn(r.status_code, (400, 403), getattr(r, 'data', None))
                await self.expect(socks, {})
                await self.expect(occ, {})
        await self.close_all(socks)
        await self.close_all(occ)


class AccessChangeTests(LiveUpdateBranchBase):

    async def emit(self, key):
        await database_sync_to_async(emit_calendar_event)(self.c[key].id, 'NOTE_UPDATED', {'id': 1, 'clinic': self.c[key].id})

    async def test_removed_extra_branch_stops_at_once(self):
        socks = await self.open_all(CAL, names=('bm_view',))
        await self.emit('B2')
        await self.expect(socks, {'bm_view': ['NOTE_UPDATED']})
        await database_sync_to_async(lambda: self.u['bm_view'].extra_diary_branches.remove(self.c['B2']))()
        await self.emit('B2')
        await self.emit('B1')
        await self.expect(socks, {'bm_view': ['NOTE_UPDATED']})   # only the B1 event
        await self.close_all(socks)

    async def test_lowered_other_branches_level_stops_at_once(self):
        socks = await self.open_all(CAL, names=('bm_edit',))

        def lower():
            fp = FeaturePermission.objects.get(group=self.u['bm_edit'].permission_group, feature_key='diary_other_branches')
            fp.access_level = 'none'
            fp.save()
        await database_sync_to_async(lower)()
        await self.emit('B2')
        await self.emit('M')
        await self.expect(socks, {'bm_edit': ['NOTE_UPDATED']})   # only the M event
        await self.close_all(socks)

    async def test_deactivated_assignment_and_reassignment(self):
        socks = await self.open_all(CAL, names=('frontdesk', 'staff_b1'))

        def change():
            access = UserBranchAccess.objects.get(user=self.u['frontdesk'], branch=self.c['B2'])
            access.is_active = False
            access.save()
            staff = User.objects.get(pk=self.u['staff_b1'].pk)
            staff.clinic_branch = self.c['B2']
            staff.save()
        await database_sync_to_async(change)()
        await self.settle()
        await self.emit('B2')
        await self.expect(socks, {'staff_b1': ['NOTE_UPDATED']})     # frontdesk lost B2; staff moved to B2
        await self.emit('B1')
        await self.expect(socks, {'frontdesk': ['NOTE_UPDATED']})    # staff no longer at B1
        await self.close_all(socks)

    async def test_access_granted_while_connected_starts_at_once(self):
        socks = await self.open_all(CAL, names=('staff_b1',))
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.create(user=self.u['staff_b1'], branch=self.c['B3'], is_active=True))()
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.get_or_create(user=self.u['staff_b1'], branch=self.c['B1'],
                                                           defaults={'is_active': True}))()
        await self.settle()
        await self.emit('B3')
        await self.expect(socks, {'staff_b1': ['NOTE_UPDATED']})
        await self.close_all(socks)

    async def test_deactivated_user_is_disconnected(self):
        socks = await self.open_all(CAL, names=('staff_b1',))
        occ = await self.open_all(OCC, names=('staff_b1',))

        def deactivate():
            user = User.objects.get(pk=self.u['staff_b1'].pk)
            user.is_active = False
            user.save()
        await database_sync_to_async(deactivate)()
        for comm in (socks['staff_b1'], occ['staff_b1']):
            output = await comm.receive_output(timeout=3)
            self.assertEqual(output, {'type': 'websocket.close', 'code': 4001})
        await self.emit('B1')
        self.assertTrue(await socks['staff_b1'].receive_nothing(timeout=QUIET))

    async def test_changes_that_bypass_signals_are_caught_by_revalidation(self):
        socks = await self.open_all(CAL, names=('frontdesk',))
        # A queryset update() sends no signal, so the socket is not told. The periodic re-check catches it.
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.filter(user=self.u['frontdesk'], branch=self.c['B2']).update(is_active=False))()
        with mock.patch('apps.appointments.live_access.LIVE_ACCESS_REVALIDATE_SECONDS', 0):
            await self.emit('B2')
            await self.emit('B1')
            await self.expect(socks, {'frontdesk': ['NOTE_UPDATED']})   # only the B1 event
        await self.close_all(socks)

    async def test_other_customer_is_never_joined(self):
        # A stray assignment row pointing at another customer's clinic must not open that customer's events.
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.create(user=self.u['staff_b1'], branch=self.c['YM'], is_active=True))()
        socks = await self.open_all(CAL, names=('staff_b1',))
        await self.emit('YM')
        await self.expect(socks, {})
        await self.close_all(socks)



class StaleAccessTests(LiveUpdateBranchBase):
    """Verification added 2026-12-08: role change, client subscription attempts, and reconnecting."""

    async def emit(self, key):
        await database_sync_to_async(emit_calendar_event)(self.c[key].id, 'NOTE_UPDATED', {'id': 1, 'clinic': self.c[key].id})

    async def test_role_change_while_connected(self):
        # Extra Diary branches belong to Branch Managers only: demoted to Staff, BM-view loses B2 at once.
        socks = await self.open_all(CAL, names=('bm_view',))
        occ = await self.open_all(OCC, names=('bm_view',))

        def demote():
            user = User.objects.get(pk=self.u['bm_view'].pk)
            user.role = 'STAFF'
            user.roles = ['STAFF']
            user.save()
        await database_sync_to_async(demote)()
        await self.emit('B2')
        await self.emit('B1')
        await self.expect(socks, {'bm_view': ['NOTE_UPDATED']})   # only the B1 event
        b2 = await database_sync_to_async(self.make_appointment)('B2', status='IN_PROGRESS')
        await database_sync_to_async(emit_occupancy_update)(
            await database_sync_to_async(lambda: Appointment.objects.select_related(
                'clinic', 'patient', 'practitioner__user', 'service').get(pk=b2.pk))())
        await self.expect(occ, {})
        await self.close_all(socks)
        await self.close_all(occ)

    async def test_client_messages_cannot_subscribe_to_other_branches(self):
        socks = await self.open_all(CAL, names=('staff_b1',))
        occ = await self.open_all(OCC, names=('staff_b1',))
        b2 = self.c['B2'].id
        for comm in (socks['staff_b1'], occ['staff_b1']):
            for message in ({'type': 'subscribe', 'group': f'diary_branch_{b2}'},
                            {'type': 'group_add', 'group': f'occupancy_branch_{b2}'},
                            {'type': 'join', 'clinic_id': b2, 'branch': b2},
                            {'type': 'live_access_changed'},
                            {'type': 'calendar_update', 'clinic_id': b2, 'event': 'X', 'data': {}}):
                await comm.send_json_to(message)
            self.assertTrue(await comm.receive_nothing(timeout=QUIET))   # no reply except to ping
        await self.emit('B2')
        await self.expect(socks, {})
        await self.close_all(socks)
        await self.close_all(occ)

    async def test_reconnect_uses_current_access(self):
        socks = await self.open_all(CAL, names=('frontdesk',))
        await socks['frontdesk'].disconnect()
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.filter(user=self.u['frontdesk'], branch=self.c['B2']).update(is_active=False))()
        socks = await self.open_all(CAL, names=('frontdesk',))   # reconnect after the revocation
        await self.emit('B2')
        await self.emit('B1')
        await self.expect(socks, {'frontdesk': ['NOTE_UPDATED']})   # B1 only
        await socks['frontdesk'].disconnect()
        await database_sync_to_async(
            lambda: UserBranchAccess.objects.filter(user=self.u['frontdesk'], branch=self.c['B2']).update(is_active=True))()
        socks = await self.open_all(CAL, names=('frontdesk',))   # reconnect after the grant
        await self.emit('B2')
        await self.expect(socks, {'frontdesk': ['NOTE_UPDATED']})
        await self.close_all(socks)

    async def test_deactivated_user_cannot_reconnect(self):
        await database_sync_to_async(lambda: User.objects.filter(pk=self.u['staff_b1'].pk).update(is_active=False))()
        token = str(AccessToken.for_user(self.u['staff_b1']))
        for path in (CAL, OCC):
            comm = WebsocketCommunicator(self.application, path,
                                         headers=[(b'sec-websocket-protocol', f'bearer, {token}'.encode())],
                                         subprotocols=['bearer', token])
            connected, code = await comm.connect(timeout=5)
            self.assertFalse(connected)
            self.assertEqual(code, 4001)


class NotificationPushTests(LiveUpdateBranchBase):

    async def test_push_follows_the_notification_list(self):
        socks = await self.open_all(NOTIF)
        cases = [
            dict(clinic=self.c['B1'], clinic_branch=self.c['B1']),
            dict(clinic=self.c['B2'], clinic_branch=self.c['B2'], practitioner=self.pr['B2']),
            dict(clinic=self.c['B2'], clinic_branch=self.c['B2'], practitioner=self.pr['M']),
            dict(clinic=self.c['M'], clinic_branch=self.c['M']),
            dict(clinic=self.c['B3'], clinic_branch=self.c['B3']),
            dict(clinic=self.c['YM'], clinic_branch=self.c['YM']),
        ]
        for i, extra in enumerate(cases):
            with self.subTest(case=i):
                note = await database_sync_to_async(lambda: create_notification(
                    notification_type='NEW_BOOKING', title=f'S3F {i}', message='S3F', **extra))()
                received = set()
                for name, comm in socks.items():
                    if not await comm.receive_nothing(timeout=QUIET):
                        frame = await comm.receive_json_from(timeout=3)
                        self.assertEqual(frame['notification']['id'], note.id)
                        received.add(name)
                listed = set()
                for name in LISTENERS:
                    r = await self.call(name, 'get', '/api/notifications/?page_size=200')
                    rows = r.data.get('results', r.data) if isinstance(r.data, dict) else r.data
                    if any(row['id'] == note.id for row in rows):
                        listed.add(name)
                self.assertEqual(received, listed)
        await self.close_all(socks)


class QueryCountTests(LiveUpdateBranchBase):

    def test_query_overhead(self):
        counts = {}
        for name in LISTENERS:
            with CaptureQueriesContext(connection) as ctx:
                live_update_branch_ids(self.u[name].pk)
            counts[name] = len(ctx.captured_queries)
        self.assertLessEqual(max(counts.values()), 6, counts)
        self.assertEqual(live_update_branch_ids(self.u['owner_x'].pk),
                         {self.c[k].id for k in ('M', 'B1', 'B2', 'B3')})
        self.assertEqual(live_update_branch_ids(self.u['bm_view'].pk), {self.c['B1'].id, self.c['B2'].id})

        with self.assertNumQueries(0):   # a calendar broadcast reads nothing
            emit_calendar_event(self.c['B1'].id, 'NOTE_UPDATED', {'id': 1})

        note = create_notification(clinic=self.c['B1'], notification_type='NEW_BOOKING', title='q', message='q',
                                   clinic_branch=self.c['B1'])
        with CaptureQueriesContext(connection) as ctx:
            notification_push_recipient_ids(note, self.c['M'])
        before = len(ctx.captured_queries)
        for i in range(10):
            self._user(f'extra_{i}', 'STAFF', self.c['M'], self.c['B1'])
        with CaptureQueriesContext(connection) as ctx:
            notification_push_recipient_ids(note, self.c['M'])
        self.assertEqual(len(ctx.captured_queries), before)   # constant in the number of users
        self.assertLessEqual(before, 4)
        print(f'\nS3F_QUERIES connect={counts} notification_recipients={before}')
