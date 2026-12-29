"""
When a package session is used (client concern 8.D, 2026-12-26).

An appointment that is assigned to a package is always in one of three states for that package:

    BOOKED    The appointment has not been marked yet. One session is *held* for it, so the same session cannot go to
              a second appointment. **Nothing is deducted.**
    USED      The session is deducted: the appointment was marked Completed, or it is a no-show that the clinic counts.
    RELEASED  The session is free again: the appointment was cancelled or deleted, or it is a no-show that the clinic
              gives back.

The state is worked out from the appointment's status every time (see `_counted_usages` in models.py) and never stored,
so a status can be changed and changed back without a counter drifting, and one appointment can never be deducted twice.

This module does the two things that cannot be worked out afterwards:

  * `guard_reactivation` (before the save): an appointment that gave its session back cannot be brought back while the
    package has no free session of that service. The balance can therefore never go below zero.
  * `follow_status_change` and `follow_deletion` (after the save): keep the no-show rule's copy on the session and write
    the audit line (Session used, restored or released), in the same transaction as the status change.

They run from signals on `Appointment` (see signals.py), so every way a status can change is covered: the Diary, the
check-in / start / complete buttons, a saved clinical note, a cancellation, a patient's link, a deleted appointment.
"""
import logging

from django.db import transaction
from rest_framework import status as http_status
from rest_framework.exceptions import APIException

from apps.patients.models import (
    NO_SHOW_STATUSES,
    ClinicPackageSettings,
    PrivatePackageSessionAuditLog,
    PrivatePackageSessionUsage,
    _counted_usages,
)

logger = logging.getLogger(__name__)

BOOKED = 'BOOKED'
USED = 'USED'
RELEASED = 'RELEASED'


class PackageSessionUnavailable(APIException):
    """An appointment cannot go back to a package that has no free session for it. Shown to the user as a plain message."""
    status_code = http_status.HTTP_400_BAD_REQUEST
    default_code = 'package_session_unavailable'


def session_state(status, is_deleted, no_show_counted=True) -> str:
    """BOOKED, USED or RELEASED for an appointment's status. `no_show_counted` is only read for a no-show or DNA."""
    if is_deleted or status == 'CANCELLED':
        return RELEASED
    if status == 'COMPLETED':
        return USED
    if status in NO_SHOW_STATUSES:
        return USED if no_show_counted else RELEASED
    return BOOKED


def appointment_session_key(appointment, usage) -> str | None:
    """
    How an appointment's package session reads on the appointment screen: BOOKED, COMPLETED, NO_SHOW_USED,
    NO_SHOW_RETURNED or CANCELLED. None when the appointment is not in a package.
    """
    if usage is None:
        return None
    if appointment.status == 'CANCELLED':
        return 'CANCELLED'
    if appointment.status == 'COMPLETED':
        return 'COMPLETED'
    if appointment.status in NO_SHOW_STATUSES:
        return 'NO_SHOW_USED' if usage.no_show_counted else 'NO_SHOW_RETURNED'
    return 'BOOKED'


def no_show_counts(clinic) -> bool:
    """True when the clinic counts a no-show as a used session (the default)."""
    return ClinicPackageSettings.get_for_clinic(clinic).no_show_counts


def appointment_snapshot(appointment) -> dict:
    """
    What the history keeps about an appointment when its session changes hands: its date and time and the clinical case
    it belongs to (client concern 8.B). Kept as a copy, so the history still reads correctly after the appointment is
    moved to another case or the case is renamed. The case is optional; an appointment can have none.
    """
    case = appointment.patient_case
    return {
        'appointment_date': appointment.date.isoformat(),
        'appointment_time': appointment.start_time.strftime('%H:%M'),
        'case': {'id': case.id, 'title': case.title} if case else None,
    }


_STATUS_NAMES = {
    'SCHEDULED': 'Scheduled', 'CONFIRMED': 'Confirmed', 'CHECKED_IN': 'Checked in', 'IN_PROGRESS': 'In progress',
    'COMPLETED': 'Completed', 'CANCELLED': 'Cancelled', 'NO_SHOW': 'No-show', 'ARRIVED': 'Arrived', 'DNA': 'Did not arrive',
}


def write_session_log(package, user_id, action, appointment, usage, changes, reason):
    """One audit line for a session that was used, restored or released. `appointment` may be None (hard-deleted)."""
    base = {'service': usage.item.service.name}
    PrivatePackageSessionAuditLog.objects.create(
        package=package, user_id=user_id, action=action, appointment=appointment,
        changes={**base, **changes}, reason=reason,
    )


# ── Before the save ──────────────────────────────────────────────────────────

def remember_previous(instance, update_fields=None) -> None:
    """
    Keep what the appointment looked like in the database before this save, and its package session if it has one, so
    the hooks know what changed. Costs one indexed lookup for an appointment that is in no package (nearly all of
    them), nothing for a new appointment, and nothing for a save that cannot change the status or the deleted flag.
    """
    instance._package_prev = None
    if instance.pk is None:
        return
    if update_fields is not None and not ({'status', 'is_deleted'} & set(update_fields)):
        return
    usage = (
        PrivatePackageSessionUsage.objects
        .select_related('item__package__clinic', 'item__service')
        .filter(appointment_id=instance.pk).first()
    )
    if usage is None:
        return
    from apps.appointments.models import Appointment
    row = Appointment._base_manager.filter(pk=instance.pk).values('status', 'is_deleted').first()
    if row is None:
        return
    instance._package_prev = {
        'status': row['status'],
        'is_deleted': row['is_deleted'],
        'usage': usage,
        'update_fields': None if update_fields is None else set(update_fields),
    }


def _no_show_counted_after(prev, instance, usage) -> bool:
    """What `no_show_counted` is once the appointment has its new status."""
    if instance.status not in NO_SHOW_STATUSES:
        return True
    if prev['status'] in NO_SHOW_STATUSES:
        return usage.no_show_counted        # No-show to DNA (or back): the rule applied the first time still stands
    return no_show_counts(usage.item.package.clinic)


def guard_reactivation(instance) -> None:
    """
    Refuse to take a session that is no longer free. An appointment that gave its session back (cancelled, deleted, or a
    no-show the clinic returns) holds nothing; bringing it back holds a session again, and by then that session may have
    gone to another appointment. Without this check the package would show a negative balance. Marking an appointment
    Completed is never refused here: the appointment is in the package, and the rules above only ever refuse a return.
    """
    prev = getattr(instance, '_package_prev', None)
    if not prev:
        return
    usage = prev['usage']
    if session_state(prev['status'], prev['is_deleted'], usage.no_show_counted) != RELEASED:
        return
    counted = _no_show_counted_after(prev, instance, usage)
    if session_state(instance.status, instance.is_deleted, counted) == RELEASED:
        return
    item = usage.item
    held_by_others = _counted_usages(item.usages.exclude(pk=usage.pk)).count()
    if held_by_others >= item.quantity:
        raise PackageSessionUnavailable(
            f'This appointment is in the package "{item.package.title}", which has no free session of '
            f'"{item.service.name}" now (its sessions went to other appointments after this one was released). '
            'Remove the appointment from the package first, or add a session to the package.'
        )


# ── After the save ───────────────────────────────────────────────────────────

_ACTIONS = {
    (BOOKED, USED): 'SESSION_USED',
    (RELEASED, USED): 'SESSION_USED',
    (USED, BOOKED): 'SESSION_RESTORED',
    (USED, RELEASED): 'SESSION_RESTORED',
    (BOOKED, RELEASED): 'SESSION_RELEASED',
}


def _reason(action, prev_status, instance, counted) -> str:
    if instance.is_deleted:
        return 'The appointment was deleted.'
    if instance.status in NO_SHOW_STATUSES:
        return ('No-show: the clinic counts it as a used session.' if counted
                else 'No-show: the clinic gives the session back, so no session is used.')
    if action == 'SESSION_USED':
        return 'The appointment was marked Completed.'
    if action == 'SESSION_RESTORED':
        if instance.status == 'CANCELLED':
            return 'The appointment was cancelled after it had used the session.'
        before = _STATUS_NAMES.get(prev_status, prev_status)
        return f'The appointment is no longer {before} (now {_STATUS_NAMES.get(instance.status, instance.status)}).'
    return 'The appointment was cancelled, so its booked session is free again.'


def _actor_id(instance, prev):
    """
    Who made the change, as far as the save itself says. A save that lists its fields only counts when it names the
    field, so a patient's own cancellation link (which records nobody) is not blamed on the last staff member who
    edited the appointment.
    """
    fields = prev['update_fields']
    if instance.status == 'CANCELLED' and instance.cancelled_by_id and (fields is None or 'cancelled_by' in fields):
        return instance.cancelled_by_id
    if fields is None or 'updated_by' in fields:
        return instance.updated_by_id
    return None


def follow_status_change(instance, created=False) -> None:
    """
    After an appointment is saved: when its status (or deleted flag) changed and it is in a package, keep the no-show
    rule's copy on the session and write the audit line. Never raises: a bookkeeping failure must not undo or block a
    status change, and the balance does not depend on it (it is worked out from the status).
    """
    prev = getattr(instance, '_package_prev', None)
    instance._package_prev = None
    if created or not prev:
        return
    if prev['status'] == instance.status and prev['is_deleted'] == instance.is_deleted:
        return
    usage = prev['usage']
    try:
        with transaction.atomic():
            old_state = session_state(prev['status'], prev['is_deleted'], usage.no_show_counted)
            counted = _no_show_counted_after(prev, instance, usage)
            if counted != usage.no_show_counted:
                usage.no_show_counted = counted
                usage.save(update_fields=['no_show_counted', 'updated_at'])
            new_state = session_state(instance.status, instance.is_deleted, counted)

            action = _ACTIONS.get((old_state, new_state))
            if action is not None:
                changes = {'status': {'from': prev['status'], 'to': instance.status}}
                if instance.status in NO_SHOW_STATUSES:
                    changes['no_show_rule'] = 'COUNTS' if counted else 'RETURNS'
                changes.update(appointment_snapshot(instance))
                write_session_log(
                    usage.item.package, _actor_id(instance, prev), action, instance, usage, changes,
                    _reason(action, prev['status'], instance, counted),
                )
    except Exception:  # noqa: BLE001  (see the docstring)
        logger.exception('Package session bookkeeping failed for appointment #%s', getattr(instance, 'pk', '?'))
        return
    # The appointment may have been loaded with its own copy of the package link (the appointment screen does this to
    # show the package badge). That copy still holds the rule from before this save, so the answer to this very save
    # would say "counted" for a no-show the clinic gives back. Hand the appointment the link as it is now. No query.
    instance.private_package_usage = usage


def follow_deletion(instance) -> None:
    """
    An appointment that is deleted for good (not soft-deleted) takes its package link with it: the link keeps no
    appointment, so it no longer counts and the session is free. Write the audit line first, while the appointment can
    still be read. The line keeps the date and time but no appointment link, because that link is about to be removed.
    """
    try:
        usage = (
            PrivatePackageSessionUsage.objects
            .select_related('item__package__clinic', 'item__service')
            .filter(appointment_id=instance.pk).first()
        )
        if usage is None:
            return
        state = session_state(instance.status, instance.is_deleted, usage.no_show_counted)
        action = {USED: 'SESSION_RESTORED', BOOKED: 'SESSION_RELEASED'}.get(state)
        if action is None:
            return
        with transaction.atomic():
            changes = {'status': {'from': instance.status, 'to': 'DELETED'}, **appointment_snapshot(instance)}
            write_session_log(
                usage.item.package, getattr(instance, 'updated_by_id', None), action, None, usage, changes,
                'The appointment was deleted.',
            )
    except Exception:  # noqa: BLE001
        logger.exception('Package session bookkeeping failed for deleted appointment #%s', getattr(instance, 'pk', '?'))
