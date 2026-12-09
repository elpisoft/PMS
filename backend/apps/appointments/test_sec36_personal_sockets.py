"""SEC-36 (2026-12-09): a deactivated user's personal sockets close and cannot reconnect.

The notification, presence and chat sockets join the control group live_access_<user id> (UserLiveAccessMixin), as
the Diary sockets do since S3-F. Deactivation closes them with 4001; a change that bypasses signals is caught by the
60-second re-check (patched to 0 here); reconnecting is refused at the handshake; other users are not affected.
Real sockets through config.asgi (JWT bearer subprotocol) on an in-memory channel layer; synthetic data only.
"""
import secrets
from unittest import mock

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.clinics.models import Clinic
from apps.messages.models import Conversation, ConversationParticipant

IN_MEMORY = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class PersonalSocketTests(TransactionTestCase):

    def setUp(self):
        from config.asgi import application
        self.application = application
        clinic = Clinic.objects.create(name='SEC36 Synthetic Clinic', is_main_branch=True, setup_complete=True)
        self.target = self.user('target', clinic)
        self.other = self.user('other', clinic)
        self.conv = Conversation.objects.create(clinic=clinic)
        for u in (self.target, self.other):
            ConversationParticipant.objects.create(conversation=self.conv, user=u)

    @staticmethod
    def user(label, clinic):
        user = User.objects.create_user(email=f'sec36-{label}-{secrets.token_hex(2)}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(12), first_name='Synthetic',
                                        last_name=label, role='STAFF', clinic=clinic, clinic_branch=clinic)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def paths(self):
        return ('/ws/notifications/', '/ws/presence/', f'/ws/messages/{self.conv.id}/')

    async def open(self, user, path, expect=True):
        token = str(AccessToken.for_user(user))
        comm = WebsocketCommunicator(self.application, path,
                                     headers=[(b'sec-websocket-protocol', f'bearer, {token}'.encode())],
                                     subprotocols=['bearer', token])
        connected, code = await comm.connect(timeout=5)
        self.assertEqual(connected, expect, f'{path}: connected={connected} code={code}')
        return comm if connected else code

    async def deliver(self, user_id):
        layer = get_channel_layer()
        await layer.group_send(f'notifications_{user_id}', {'type': 'notification_new', 'notification': {'id': 1}})
        await layer.group_send(f'user_{user_id}', {'type': 'chat_message', 'message': {'id': 1}})
        await layer.group_send(f'conversation_{self.conv.id}', {'type': 'chat_message', 'message': {'id': 2}})

    @staticmethod
    def set_active(user, active, use_signal=True):
        if use_signal:
            u = User.objects.get(pk=user.pk)
            u.is_active = active
            u.save()
        else:
            User.objects.filter(pk=user.pk).update(is_active=active)

    async def test_deactivation_closes_every_personal_socket_and_spares_others(self):
        mine = [await self.open(self.target, p) for p in self.paths()]
        theirs = [await self.open(self.other, p) for p in self.paths()]
        await database_sync_to_async(self.set_active)(self.target, False)
        for comm in mine:
            self.assertEqual(await comm.receive_output(timeout=3), {'type': 'websocket.close', 'code': 4001})
        await self.deliver(self.other.pk)
        for comm in theirs:   # notification; presence chat message; chat room message
            self.assertFalse(await comm.receive_nothing(timeout=0.2))
            await comm.disconnect()

    async def test_deactivated_user_cannot_reconnect(self):
        await database_sync_to_async(self.set_active)(self.target, False, False)
        for path in self.paths():
            self.assertEqual(await self.open(self.target, path, expect=False), 4001)

    async def test_revalidation_catches_a_change_without_signals(self):
        mine = [await self.open(self.target, p) for p in self.paths()]
        await database_sync_to_async(self.set_active)(self.target, False, False)
        with mock.patch('apps.appointments.live_access.LIVE_ACCESS_REVALIDATE_SECONDS', 0):
            await self.deliver(self.target.pk)
            for comm in mine:
                self.assertEqual(await comm.receive_output(timeout=3), {'type': 'websocket.close', 'code': 4001})

    async def test_active_user_keeps_receiving(self):
        mine = [await self.open(self.target, p) for p in self.paths()]
        await self.deliver(self.target.pk)
        self.assertEqual((await mine[0].receive_json_from(timeout=3))['type'], 'notification.new')
        for comm in mine[1:]:
            self.assertFalse(await comm.receive_nothing(timeout=0.2))
        for comm in mine:
            await comm.disconnect()
