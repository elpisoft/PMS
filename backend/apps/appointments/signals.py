"""
Signal handlers for the appointments app.
"""

import logging

from django.db import transaction

logger = logging.getLogger(__name__)

# Status values that represent a meaningful occupancy state change.
_OCCUPANCY_STATUSES = frozenset({
    'SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'ARRIVED',
    'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'NO_SHOW', 'DNA',
})


def broadcast_occupancy_on_status_change(sender, instance, created, **kwargs):
    """
    post_save signal for Appointment.

    Broadcasts an OCCUPANCY_UPDATE over the clinic's WebSocket occupancy
    channel group whenever an appointment enters a status that affects the
    live occupancy view.

    The push is sent only after the surrounding transaction commits
    (``transaction.on_commit``, 2026-12-08, S6 follow-up). Outside a transaction
    (autocommit) it is sent immediately, as before. Inside one, such as a
    clinical note save that completes the appointment, a rollback sends nothing.
    """
    if getattr(instance, 'status', None) not in _OCCUPANCY_STATUSES:
        return
    transaction.on_commit(lambda: _emit_occupancy(instance))


def _emit_occupancy(instance):
    try:
        from .occupancy_events import emit_occupancy_update
        emit_occupancy_update(instance)
    except Exception as exc:
        # Never raise from a signal — log and continue.
        logger.warning(
            '[appointments.signals] broadcast_occupancy_on_status_change error '
            'for appt %s: %s',
            getattr(instance, 'id', '?'), exc,
        )
