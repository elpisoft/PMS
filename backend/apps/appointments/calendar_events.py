"""
Utility for broadcasting calendar mutation events to connected clients via
Django Channels / Redis channel layer.

Called synchronously from DRF views; wraps the async group_send with
async_to_sync so it can be invoked from standard synchronous view code.
"""

import logging

from asgiref.sync import async_to_sync
from django.db import transaction
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

# ── Public event-type constants ───────────────────────────────────────────────

APPOINTMENT_CREATED = 'APPOINTMENT_CREATED'
APPOINTMENT_UPDATED = 'APPOINTMENT_UPDATED'
APPOINTMENT_DELETED = 'APPOINTMENT_DELETED'

BLOCK_CREATED = 'BLOCK_CREATED'
BLOCK_UPDATED = 'BLOCK_UPDATED'
BLOCK_DELETED = 'BLOCK_DELETED'

NOTE_CREATED = 'NOTE_CREATED'
NOTE_UPDATED = 'NOTE_UPDATED'
NOTE_DELETED = 'NOTE_DELETED'


# ── Delivery groups (S3-F, SEC-28, 2026-12-08) ─────────────────────────────────
# Superseded (2026-12-08): every event went to one group per customer, ``clinic_<main clinic id>``, so every connected
# user of every branch received every branch's appointments, blocks and notes. Each event now goes to the group of the
# record's own branch, ``diary_branch_<clinic id>``. CalendarConsumer joins the groups of the branches whose Diary the
# user may open (apps.appointments.live_access), so delivery follows the same rule as the Diary list.

def diary_branch_group(clinic_id: int) -> str:
    return f'diary_branch_{int(clinic_id)}'


_DELETED_EVENT_FOR = {
    'APPOINTMENT': APPOINTMENT_DELETED,
    'BLOCK': BLOCK_DELETED,
    'NOTE': NOTE_DELETED,
}


def block_event_for_user(event_type: str, data, user_id):
    """
    Block visibility on the live channel (2026-12-09, final pre-production audit): the same rule as the block list
    (BlockAppointmentViewSet.get_queryset): visibility ALL is seen by everyone who may open the branch's Diary,
    SELECTED only by the selected users, SELF only by the creator, and the creator always sees their own block.

    Returns the ``(event_type, data)`` to forward to ``user_id``, or ``None`` to forward nothing:
    - BLOCK_CREATED the user may not see: nothing;
    - BLOCK_UPDATED the user may not see (also when it just became private): BLOCK_DELETED with the id only, so a
      copy the user saw before is removed and nothing about the block is revealed;
    - every other event: unchanged.
    Superseded (2026-12-09): BLOCK_CREATED and BLOCK_UPDATED were forwarded to every user of the branch group, so a
    SELF or SELECTED block (title, notes, people) appeared live in other users' Diaries until their next refetch.
    """
    if event_type not in (BLOCK_CREATED, BLOCK_UPDATED) or not isinstance(data, dict):
        return event_type, data
    if _block_visible_to(data, user_id):
        return event_type, data
    if event_type == BLOCK_UPDATED and data.get('id') is not None:
        return BLOCK_DELETED, {'id': data['id'], 'clinic': data.get('clinic')}
    return None


def _block_visible_to(data: dict, user_id) -> bool:
    if data.get('visibility_type') == 'ALL':
        return True
    if user_id is None:
        return False
    if data.get('created_by') == user_id:
        return True
    if data.get('visibility_type') == 'SELECTED':
        return user_id in (data.get('visible_to_user_ids') or [])
    return False   # SELF of another user, or an unknown value: fail closed


def emit_calendar_event(clinic_id: int, event_type: str, data: dict, *, previous_clinic_id: int | None = None) -> None:
    """
    Broadcast a calendar event to the users who may open the Diary of ``clinic_id``, the record's own branch.

    ``previous_clinic_id``: on a move between branches, the branch the record left. Its group gets only the matching
    ``*_DELETED`` event with the id, so it removes the record without learning anything about the new branch.

    The payload forwarded to the client is unchanged:
        {"type": "calendar.update", "event": "<EVENT_TYPE>", "data": {...}}

    The send waits for the surrounding transaction to commit (``transaction.on_commit``), so a rolled-back write
    broadcasts nothing; in autocommit it runs at once, as before. Safe to call from synchronous DRF views. A missing
    channel layer or a failed send never breaks the request.
    """
    if not clinic_id:
        logger.warning('calendar_events: %s without a clinic was not sent', event_type)
        return
    messages = []
    if previous_clinic_id and int(previous_clinic_id) != int(clinic_id):
        deleted = _DELETED_EVENT_FOR.get(event_type.split('_', 1)[0])
        if deleted and isinstance(data, dict) and data.get('id') is not None:
            messages.append((int(previous_clinic_id), deleted, {'id': data['id'], 'clinic': int(previous_clinic_id)}))
    messages.append((int(clinic_id), event_type, data))
    transaction.on_commit(lambda: _send(messages))


def _send(messages) -> None:
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    for clinic_id, event_type, data in messages:
        try:
            async_to_sync(channel_layer.group_send)(
                diary_branch_group(clinic_id),
                {
                    # 'type' uses underscores — maps to the calendar_update() handler in CalendarConsumer.
                    'type': 'calendar_update',
                    'clinic_id': clinic_id,   # checked again by the consumer; never sent to the browser
                    'event': event_type,
                    'data': data,
                },
            )
        except Exception as exc:
            # Never let a WS broadcast failure break the HTTP response.
            logger.warning('calendar_events: failed to emit %s for clinic %s: %s', event_type, clinic_id, exc)
