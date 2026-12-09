"""
Cache of the Diary's practitioner list (`GET /api/appointments/practitioners/`), P2 (2026-12-08).

The list is cached per customer (main clinic) and branch tab. Before P2 the entry lived 5 minutes and nothing cleared
it, so a new practitioner, a changed role, a deactivated account or new working hours could take up to 5 minutes to
show in the Diary. Each customer now has a version token in the key; any saved or deleted Practitioner, User, clinic
access row or clinic of that customer replaces the token, so the next request rebuilds the list. The 5-minute expiry
stays as a backstop for bulk `QuerySet.update()` calls, which send no signals.
"""
import uuid

from django.core.cache import cache

CACHE_SECONDS = 300
_VERSION_KEY = 'practitioners_ver_{}'

# Saving only these User fields cannot change the list (sign-in, password, token bookkeeping).
_USER_FIELDS_NOT_LISTED = {'last_login', 'password', 'updated_at'}


def cache_key(main_clinic_id, branch_param):
    """The cache key for one customer's list in one branch tab, under the customer's current version."""
    version_key = _VERSION_KEY.format(main_clinic_id)
    version = cache.get(version_key)
    if version is None:
        cache.add(version_key, uuid.uuid4().hex, None)
        version = cache.get(version_key) or 'none'
    return f'practitioners_v5_{main_clinic_id}_{version}_{branch_param}'


def invalidate(main_clinic_id):
    """Make every cached list of this customer stale."""
    if main_clinic_id:
        cache.set(_VERSION_KEY.format(main_clinic_id), uuid.uuid4().hex, None)


def _main_id(clinic):
    try:
        return clinic.main_clinic.id if clinic is not None else None
    except Exception:
        return None


def _on_practitioner(sender, instance, **kwargs):
    invalidate(_main_id(getattr(instance, 'clinic', None)))
    user = getattr(instance, 'user', None)
    if user is not None:
        invalidate(_main_id(getattr(user, 'clinic', None)))


def _on_user(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and set(update_fields) <= _USER_FIELDS_NOT_LISTED:
        return
    invalidate(_main_id(getattr(instance, 'clinic', None)))


def _on_access(sender, instance, **kwargs):
    invalidate(_main_id(getattr(instance, 'branch', None)))


def _on_clinic(sender, instance, **kwargs):
    invalidate(_main_id(instance))


def connect_signals():
    from django.db.models.signals import post_delete, post_save
    from apps.accounts.models import User, UserBranchAccess
    from apps.clinics.models import Clinic, Practitioner

    for model, handler in ((Practitioner, _on_practitioner), (User, _on_user),
                           (UserBranchAccess, _on_access), (Clinic, _on_clinic)):
        uid = f'p2_practitioner_cache_{model.__name__}'
        post_save.connect(handler, sender=model, dispatch_uid=f'{uid}_save')
        post_delete.connect(handler, sender=model, dispatch_uid=f'{uid}_delete')
