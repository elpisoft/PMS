"""
Core low-level service for creating clinic-wide Notification records.
After creation, pushes the notification to ALL active users in the clinic
via their individual WebSocket channels.

✅ ONE notification record per clinic — WebSocket push to ALL clinic users
"""
import logging
from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from apps.notifications.models import Notification

logger = logging.getLogger(__name__)
User = get_user_model()


def _get_main_clinic(clinic):
    """Resolve to the root/main clinic."""
    if clinic.parent_clinic_id:
        return clinic.parent_clinic
    return clinic


def _push_to_all_clinic_users(notification: Notification) -> None:
    """
    Push the notification via WebSocket to every active user in the clinic.
    Each user has their own private channel group: notifications_<user_id>
    """
    try:
        from channels.layers import get_channel_layer
        from apps.notifications.serializers import NotificationSerializer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            logger.warning('Channel layer is None — WebSocket push skipped')
            return

        # Serialize WITHOUT request context — is_read will default to False
        # which is correct: it's a brand-new notification, nobody has read it yet
        payload = NotificationSerializer(notification).data
        # Force is_read=False and read_at=None for the broadcast
        payload['is_read'] = False
        payload['read_at'] = None

        main_clinic = notification.clinic

        # S3-F (SEC-28, 2026-12-08): only the users who would see this notification in their notification list
        # (NotificationViewSet.get_queryset). Superseded (2026-12-08): every active user of the clinic family was
        # sent every branch's booking, online-booking, new-client and daily-summary notification, with client and
        # practitioner names, although their list hides other branches' notifications.
        users = notification_push_recipient_ids(notification, main_clinic)

        for user_id in users:
            async_to_sync(channel_layer.group_send)(
                f'notifications_{user_id}',
                {
                    'type': 'notification.new',
                    'notification': payload,
                }
            )

        logger.debug(
            'Notification %s pushed to %d users in clinic %s via WebSocket',
            notification.id, len(users), main_clinic.id
        )

    except Exception as exc:
        logger.exception('_push_to_all_clinic_users failed: %s', exc)


def notification_push_recipient_ids(notification, main_clinic) -> list:
    """
    S3-F: ids of the active users of the clinic family who see ``notification`` in their notification list, by the
    same rule as ``NotificationViewSet.get_queryset`` for a notification without a recipient:
      - the Owner: every notification of the family;
      - a Branch Manager: notifications of the clinics they manage;
      - everyone else: notifications of their home branch (``clinic_branch``); a Practitioner only those about
        themselves or about no practitioner.
    At most four queries, whatever the number of users. Kept in step with the list by a test
    (apps/appointments/test_s3f_live_update_branches.py).
    """
    from apps.accounts.models import UserBranchAccess
    from apps.accounts.roles import ROLE_BRANCH_MANAGER, ROLE_OWNER, normalize_roles
    from apps.clinics.models import Practitioner

    all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
    rows = list(
        User.objects.filter(is_active=True, is_deleted=False, clinic_id__in=all_branch_ids)
        .values_list('id', 'role', 'roles', 'clinic_branch_id')
    )
    branch_id = notification.clinic_branch_id
    practitioner_id = notification.practitioner_id

    def effective(role, roles):
        return normalize_roles(roles or ([role] if role else []))

    managers = [uid for uid, role, roles, _ in rows
                if ROLE_OWNER not in effective(role, roles) and ROLE_BRANCH_MANAGER in effective(role, roles)]
    managed = set(
        UserBranchAccess.objects.filter(user_id__in=managers, is_managed=True, branch__is_deleted=False)
        .values_list('user_id', 'branch_id')
    ) if managers else set()
    practitioners = [uid for uid, role, roles, _ in rows if 'PRACTITIONER' in (roles or [role])]
    profile_of = dict(
        Practitioner._base_manager.filter(user_id__in=practitioners).values_list('user_id', 'id')
    ) if practitioners else {}

    ids = []
    for uid, role, roles, home_branch_id in rows:
        eff = effective(role, roles)
        if ROLE_OWNER in eff:
            ids.append(uid)
        elif ROLE_BRANCH_MANAGER in eff:
            if (uid, branch_id) in managed:
                ids.append(uid)
        elif branch_id == home_branch_id:
            if 'PRACTITIONER' in (roles or [role]):
                if uid in profile_of and practitioner_id in (None, profile_of[uid]):
                    ids.append(uid)
            else:
                ids.append(uid)
    return ids


def _push_to_single_user(notification: Notification, user) -> None:
    """
    Push the notification via WebSocket only to a specific user.
    """
    try:
        from channels.layers import get_channel_layer
        from apps.notifications.serializers import NotificationSerializer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            logger.warning('Channel layer is None — WebSocket push skipped')
            return

        payload = NotificationSerializer(notification).data
        payload['is_read'] = False
        payload['read_at'] = None

        async_to_sync(channel_layer.group_send)(
            f'notifications_{user.id}',
            {
                'type': 'notification.new',
                'notification': payload,
            }
        )

        logger.debug(
            'Notification %s pushed directly to user %s via WebSocket',
            notification.id, user.id
        )

    except Exception as exc:
        logger.exception('_push_to_single_user failed: %s', exc)


def create_notification(
    *,
    clinic,
    notification_type: str,
    title: str,
    message: str,
    link_url: str = '',
    appointment=None,
    patient=None,
    practitioner=None,
    clinic_branch=None,
    recipient=None,
    related_feedback_id=None,
) -> Notification:
    """
    Create a single clinic-wide Notification and push it to all clinic users.
    If recipient is provided, it creates a direct notification for that user only.

    Args:
        clinic:            The clinic (branch or main) — will be resolved to main clinic.
        notification_type: 'NEW_BOOKING' or 'DAILY_SUMMARY' or 'FEEDBACK_RESOLVED'
        title:             Notification title
        message:           Notification body
        link_url:          Frontend route to navigate to
        appointment:       Optional Appointment FK
        clinic_branch:     Optional — which branch this concerns (for display)
        recipient:         Optional User FK for direct notifications
        related_feedback_id: Optional Integer field to link to feedback
    """
    main_clinic = _get_main_clinic(clinic)

    notification = Notification.objects.create(
        clinic=main_clinic,
        notification_type=notification_type,
        title=title,
        message=message,
        link_url=link_url,
        appointment=appointment,
        patient=patient,
        practitioner=practitioner,
        clinic_branch=clinic_branch,
        recipient=recipient,
        related_feedback_id=related_feedback_id,
    )

    if recipient:
        _push_to_single_user(notification, recipient)
    else:
        _push_to_all_clinic_users(notification)

    return notification


def broadcast_communication_log_updated(comm_log) -> None:
    """
    Broadcasts a CommunicationLog update (e.g. status change to REPLIED) 
    via WebSocket to all active users in the clinic.
    """
    try:
        from channels.layers import get_channel_layer
        from apps.notifications.serializers import CommunicationLogSerializer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            return

        payload = CommunicationLogSerializer(comm_log).data
        main_clinic = _get_main_clinic(comm_log.clinic)

        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        users = User.objects.filter(
            is_active=True,
            is_deleted=False,
            clinic_id__in=all_branch_ids,
        ).values_list('id', flat=True)

        for user_id in users:
            async_to_sync(channel_layer.group_send)(
                f'notifications_{user_id}',
                {
                    'type': 'communication.updated',
                    'communication_log': payload,
                }
            )

        logger.debug(
            'CommunicationLog %s pushed to %d users in clinic %s via WebSocket',
            comm_log.id, len(users), main_clinic.id
        )

    except Exception as exc:
        logger.exception('broadcast_communication_log_updated failed: %s', exc)