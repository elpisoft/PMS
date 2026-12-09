"""
CalendarConsumer — real-time calendar event push via WebSocket.

S3-F (SEC-28, 2026-12-08): each authenticated user joins one group per branch whose Diary they may open:
    diary_branch_{clinic_id}
plus a private control group, live_access_{user_id} (see apps.appointments.live_access). Superseded (2026-12-08):
every user joined one group for the whole customer, clinic_{main_clinic_id}, and received every branch's events.

The backend broadcasts appointment, block, calendar-note and new-client events to the group of the record's own
branch via calendar_events.emit_calendar_event(). This consumer forwards them to the connected browser in the same
format as before.

URL:  ws/calendar/
Auth: JWT subprotocol (same mechanism as NotificationConsumer), unchanged.
"""

import logging

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth.models import AnonymousUser

from .calendar_events import block_event_for_user, diary_branch_group
from .live_access import BranchScopedConsumerMixin

logger = logging.getLogger(__name__)


class CalendarConsumer(BranchScopedConsumerMixin, AsyncJsonWebsocketConsumer):
    """WebSocket consumer for real-time calendar synchronisation."""

    branch_group = staticmethod(diary_branch_group)
    log_tag = 'calendar'

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self):
        self.user = self.scope.get('user', AnonymousUser())

        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)
            return

        if not await self.join_branch_groups():
            # Unknown, inactive or deleted user, or no clinic: cannot receive calendar events.
            await self.close(code=4002)
            return

        # Echo the agreed subprotocol so the browser handshake completes.
        subprotocol = 'bearer' if 'bearer' in self.scope.get('subprotocols', []) else None
        await self.accept(subprotocol=subprotocol)

        logger.debug('[WS:calendar] user %s connected → branches %s', self.user.id, sorted(self.branch_ids))

    async def disconnect(self, close_code):
        if getattr(self, 'user', None) is not None and getattr(self.user, 'is_authenticated', False):
            await self.leave_branch_groups()

        logger.debug(
            '[WS:calendar] user %s disconnected (code=%s)',
            getattr(self.user, 'id', '?'), close_code,
        )

    async def receive_json(self, content, **kwargs):
        """Handle messages from the client — currently only keepalive pings."""
        if content.get('type') == 'ping':
            await self.send_json({'type': 'pong'})

    # ── Channel-layer event handler ───────────────────────────────────────────

    async def calendar_update(self, event):
        """
        Called by the channel layer when calendar_events.emit_calendar_event() sends to a branch group.
        Forwarded only while the user may still open that branch's Diary (re-checked, see live_access), and block
        events only to users who may see the block (block_event_for_user: ALL / SELECTED / SELF, creator always).
        """
        if not await self.may_deliver(event):
            return
        forwarded = block_event_for_user(event['event'], event['data'], getattr(self.user, 'id', None))
        if forwarded is None:
            return
        event_type, data = forwarded
        await self.send_json({
            'type':  'calendar.update',
            'event': event_type,
            'data':  data,
        })
