"""
Phase 0 (2026-12-04): the presence socket (unread message badge) now sends its JWT as the `bearer` subprotocol, as the
other sockets do. These tests pin the server side the frontend relies on: the subprotocol is accepted (in production
settings too) and delivers chat messages; a ?token= query string is refused when DEBUG is off; no token is refused.
Runs through the real ASGI application and JWTAuthMiddleware, with an in-memory channel layer (never Redis).
"""
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.clinics.models import Clinic

IN_MEMORY = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class PresenceSocketTest(TransactionTestCase):
    def setUp(self):
        from config.asgi import application
        self.application = application
        clinic = Clinic.objects.create(name='Socket Clinic')
        self.user = User.objects.create_user(email='staff@socket.test', password='x', clinic=clinic, role='STAFF')
        self.token = str(AccessToken.for_user(self.user))

    async def _connect(self, path, subprotocols=None):
        # A browser's `new WebSocket(url, ['bearer', token])` sends `Sec-WebSocket-Protocol: bearer, <token>`; the ASGI
        # server passes it as a header (read by JWTAuthMiddleware) and as scope['subprotocols'] (read by the consumer).
        headers = [(b'sec-websocket-protocol', ', '.join(subprotocols).encode())] if subprotocols else []
        communicator = WebsocketCommunicator(self.application, path, headers=headers, subprotocols=subprotocols)
        connected, detail = await communicator.connect(timeout=5)
        return communicator, connected, detail

    @override_settings(DEBUG=False)
    async def test_bearer_subprotocol_is_accepted_in_production_and_delivers_messages(self):
        communicator, connected, subprotocol = await self._connect('/ws/presence/', ['bearer', self.token])
        self.assertTrue(connected)
        self.assertEqual(subprotocol, 'bearer')
        await get_channel_layer().group_send(f'user_{self.user.pk}', {'type': 'chat_message', 'message': {'conversation': 1}})
        event = await communicator.receive_json_from(timeout=5)
        self.assertEqual(event, {'type': 'chat_message', 'message': {'conversation': 1}})
        await communicator.disconnect()

    @override_settings(DEBUG=False)
    async def test_query_string_token_is_refused_in_production(self):
        communicator, connected, code = await self._connect(f'/ws/presence/?token={self.token}')
        self.assertFalse(connected)
        self.assertEqual(code, 4001)

    async def test_missing_token_is_refused(self):
        communicator, connected, code = await self._connect('/ws/presence/')
        self.assertFalse(connected)
        self.assertEqual(code, 4001)

    @override_settings(DEBUG=False)
    async def test_invalid_token_is_refused(self):
        communicator, connected, code = await self._connect('/ws/presence/', ['bearer', 'not-a-jwt'])
        self.assertFalse(connected)
        self.assertEqual(code, 4001)
