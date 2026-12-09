"""
S3-F (SEC-28, 2026-12-08): who receives Diary and occupancy live updates.

Rule: a connected user receives an event only for a branch whose Diary they may open. That is the Diary *read* list,
``rbac.get_diary_branch_ids(user, write=False)`` (own branches plus a Branch Manager's extra branches at View or
Edit), limited to the user's own customer (``user_customer_clinics``). The Owner gets every clinic of their own
customer, inactive branches included. Edit rights play no part here: they decide writes (S3-A), not visibility.

Delivery:
- ``emit_calendar_event`` / ``emit_occupancy_update`` send each event to one group per branch
  (``diary_branch_<id>``, ``occupancy_branch_<id>``), so a broadcast costs no database query and no per-recipient
  check: the channel layer fans it out to the sockets of that branch only.
- On connect a consumer joins the groups of the user's branches, plus a private control group
  ``live_access_<user id>``.

Keeping access current while a socket stays open:
- When something that decides a user's branches changes (assignments, managed clinics, extra Diary branches, the
  "Other Branches' Diary" level, role, home branch, permission group, deactivation or deletion), the receivers below
  send ``live_access_changed`` to that user's control group after the change commits. The consumer then reloads the
  user's branches from the database, leaves the groups it lost and joins new ones; a deactivated or deleted user is
  disconnected.
- Fallback for changes that bypass signals (queryset ``update()``, scripts): before delivering an event, a consumer
  whose last check is older than ``LIVE_ACCESS_REVALIDATE_SECONDS`` reloads its branches first. Nothing is cached
  across sockets, and no check result is kept longer than that window.
- Every event also carries its branch id, and the consumer delivers it only if that branch is in its current set
  (defence in depth for messages already queued when a group was left).
"""
import logging
import time

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from django.db import transaction

logger = logging.getLogger(__name__)

LIVE_ACCESS_REVALIDATE_SECONDS = 60

# User fields that can change which branches a user may open in the Diary.
ACCESS_FIELDS = frozenset({
    'role', 'roles', 'clinic', 'clinic_id', 'clinic_branch', 'clinic_branch_id', 'permission_group',
    'permission_group_id', 'is_active', 'is_deleted', 'deleted_at',
})


def live_access_group(user_id: int) -> str:
    return f'live_access_{int(user_id)}'


def live_update_branch_ids(user_id):
    """
    Branch ids whose live updates the user may receive, read fresh from the database. ``None`` when the user may not
    hold a live-update socket at all (unknown, inactive, deleted, or without a clinic).
    """
    from apps.accounts.models import User
    from apps.accounts.utils.rbac import get_diary_branch_ids
    from apps.common.clinic_scope import user_customer_clinics

    user = (
        User.objects.select_related('clinic__parent_clinic__parent_clinic')
        .filter(pk=user_id, is_active=True, is_deleted=False)
        .first()
    )
    if user is None or not user.clinic_id:
        return None
    customer = set(user_customer_clinics(user).values_list('id', flat=True))
    allowed = get_diary_branch_ids(user, write=False)
    if allowed is None:          # the Owner: the whole own customer
        return customer
    return customer & set(allowed)


# ── Telling open sockets that a user's access changed ─────────────────────────

def notify_live_access_changed(user_ids) -> None:
    """After the current transaction commits, ask the user's open sockets to reload their branches."""
    ids = sorted({int(u) for u in user_ids if u})
    if not ids:
        return
    transaction.on_commit(lambda: _send_access_changed(ids))


def _send_access_changed(user_ids) -> None:
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    for user_id in user_ids:
        try:
            async_to_sync(channel_layer.group_send)(live_access_group(user_id), {'type': 'live_access_changed'})
        except Exception as exc:   # never break the write that changed the access
            logger.warning('live_access: failed to notify user %s: %s', user_id, exc)


def _on_user_saved(sender, instance, created, update_fields=None, **kwargs):
    if created:
        return
    if update_fields is not None and not (set(update_fields) & ACCESS_FIELDS):
        return   # for example last_login on every sign-in
    notify_live_access_changed([instance.pk])


def _on_user_deleted(sender, instance, **kwargs):
    notify_live_access_changed([instance.pk])


def _on_branch_access_changed(sender, instance, **kwargs):
    notify_live_access_changed([instance.user_id])


def _on_extra_diary_branches_changed(sender, instance, action, reverse, model, pk_set, **kwargs):
    if action not in ('post_add', 'post_remove', 'post_clear', 'pre_clear'):
        return
    if not reverse:                       # user.extra_diary_branches.<add/remove/set/clear>()
        if action != 'pre_clear':
            notify_live_access_changed([instance.pk])
        return
    if action == 'pre_clear':             # clinic.extra_diary_users.clear(): read the users before they are removed
        notify_live_access_changed(model.objects.filter(extra_diary_branches=instance).values_list('pk', flat=True))
    elif action != 'post_clear':
        notify_live_access_changed(pk_set or [])


def _on_feature_permission_changed(sender, instance, **kwargs):
    if instance.feature_key != 'diary_other_branches':
        return
    from apps.accounts.models import User
    notify_live_access_changed(User.objects.filter(permission_group_id=instance.group_id).values_list('pk', flat=True))


def connect_signals():
    from django.db.models.signals import m2m_changed, post_delete, post_save
    from apps.accounts.models import FeaturePermission, User, UserBranchAccess

    post_save.connect(_on_user_saved, sender=User, dispatch_uid='s3f_live_access_user_saved')
    post_delete.connect(_on_user_deleted, sender=User, dispatch_uid='s3f_live_access_user_deleted')
    post_save.connect(_on_branch_access_changed, sender=UserBranchAccess, dispatch_uid='s3f_live_access_uba_saved')
    post_delete.connect(_on_branch_access_changed, sender=UserBranchAccess, dispatch_uid='s3f_live_access_uba_deleted')
    m2m_changed.connect(_on_extra_diary_branches_changed, sender=User.extra_diary_branches.through,
                        dispatch_uid='s3f_live_access_extra_diary')
    post_save.connect(_on_feature_permission_changed, sender=FeaturePermission, dispatch_uid='s3f_live_access_fp_saved')
    post_delete.connect(_on_feature_permission_changed, sender=FeaturePermission,
                        dispatch_uid='s3f_live_access_fp_deleted')


# ── Personal sockets (SEC-36, 2026-12-09) ─────────────────────────────────────

def user_may_hold_socket(user_id) -> bool:
    """True while the user is active and not deleted (the same test the socket handshake applies)."""
    from apps.accounts.models import User
    return User.objects.filter(pk=user_id, is_active=True, is_deleted=False).exists()


class UserLiveAccessMixin:
    """
    SEC-36 (2026-12-09): for the personal sockets (notifications, chat presence, chat rooms), which carry only the
    user's own messages and have no branch. They join the same control group as the Diary sockets,
    ``live_access_<user id>``, so a deactivation or deletion (the S3-F signals above) closes them at once with code
    4001, on every worker sharing the channel layer. Before forwarding a message, a socket whose last check is older
    than ``LIVE_ACCESS_REVALIDATE_SECONDS`` checks the user again (covers changes that bypass signals).
    New connections of an inactive user are already refused by the handshake (apps.common.ws_auth).
    Works with AsyncWebsocketConsumer and AsyncJsonWebsocketConsumer. Superseded (2026-12-09): these sockets stayed
    open after deactivation until the browser disconnected.
    """

    async def join_user_access_group(self) -> bool:
        if not await database_sync_to_async(user_may_hold_socket)(self.user.pk):
            return False
        await self.channel_layer.group_add(live_access_group(self.user.pk), self.channel_name)
        self.joined_user_access_group = True
        self.user_access_checked_at = time.monotonic()
        return True

    async def leave_user_access_group(self):
        if getattr(self, 'joined_user_access_group', False):
            await self.channel_layer.group_discard(live_access_group(self.user.pk), self.channel_name)
            self.joined_user_access_group = False

    async def user_still_allowed(self) -> bool:
        """Recheck when the last check is too old; close the socket (4001) when the user may no longer hold it."""
        if getattr(self, 'user_access_closed', False):
            return False
        if time.monotonic() - getattr(self, 'user_access_checked_at', 0) < LIVE_ACCESS_REVALIDATE_SECONDS:
            return True
        return await self.recheck_user_access()

    async def recheck_user_access(self) -> bool:
        if await database_sync_to_async(user_may_hold_socket)(self.user.pk):
            self.user_access_checked_at = time.monotonic()
            return True
        self.user_access_closed = True
        await self.leave_personal_groups()
        await self.close(code=4001)
        return False

    async def leave_personal_groups(self):
        """Override to leave the consumer's own groups too; always leaves the control group."""
        await self.leave_user_access_group()

    async def live_access_changed(self, event):
        await self.recheck_user_access()


# ── Consumer side ─────────────────────────────────────────────────────────────

class BranchScopedConsumerMixin:
    """
    For AsyncJsonWebsocketConsumer subclasses that deliver per-branch events. Set ``branch_group`` to a function
    clinic_id -> group name. Use ``join_branch_groups()`` in ``connect`` and ``may_deliver(event)`` in each handler.
    """
    branch_group = None
    log_tag = 'live'

    async def join_branch_groups(self) -> bool:
        """Join the user's branch groups and their control group. False when the user may not connect."""
        self.branch_ids = set()
        ids = await database_sync_to_async(live_update_branch_ids)(self.user.pk)
        if ids is None:
            return False
        await self.channel_layer.group_add(live_access_group(self.user.pk), self.channel_name)
        self.joined_access_group = True
        await self._apply_branch_ids(ids)
        return True

    async def leave_branch_groups(self):
        for clinic_id in getattr(self, 'branch_ids', set()):
            await self.channel_layer.group_discard(self.branch_group(clinic_id), self.channel_name)
        self.branch_ids = set()
        if getattr(self, 'joined_access_group', False):
            await self.channel_layer.group_discard(live_access_group(self.user.pk), self.channel_name)
            self.joined_access_group = False

    async def _apply_branch_ids(self, ids):
        current = getattr(self, 'branch_ids', set())
        for clinic_id in current - ids:
            await self.channel_layer.group_discard(self.branch_group(clinic_id), self.channel_name)
        for clinic_id in ids - current:
            await self.channel_layer.group_add(self.branch_group(clinic_id), self.channel_name)
        self.branch_ids = set(ids)
        self.access_checked_at = time.monotonic()

    async def refresh_access(self) -> bool:
        """Reload the user's branches; disconnect a user who may no longer hold a socket."""
        ids = await database_sync_to_async(live_update_branch_ids)(self.user.pk)
        if ids is None:
            await self.leave_branch_groups()
            await self.close(code=4001)
            return False
        await self._apply_branch_ids(ids)
        logger.debug('[WS:%s] user %s branches refreshed: %s', self.log_tag, self.user.pk, sorted(ids))
        return True

    async def may_deliver(self, event) -> bool:
        if time.monotonic() - getattr(self, 'access_checked_at', 0) >= LIVE_ACCESS_REVALIDATE_SECONDS:
            if not await self.refresh_access():
                return False
        return event.get('clinic_id') in getattr(self, 'branch_ids', set())

    async def live_access_changed(self, event):
        await self.refresh_access()
