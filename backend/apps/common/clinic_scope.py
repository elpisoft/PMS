"""Clinic scope for clinic-owned records (R-27, 2026-12-06).

Malasakit is multi-tenant: each customer is one clinic family (a main clinic and its branches). Records of one
family must never reach another.

- ``record_clinic_scope(user)``: the clinics whose records the user may see and write on the endpoints that use it.
  Owners get their whole clinic family (``User.get_managed_branches()``: the main clinic and its active branches,
  the same set appointments and billing use). Every other role keeps its own clinic only, the rule these endpoints
  already applied to non-Owners.
- ``user_clinic_family(user)``: the user's whole clinic family whatever the role. Used to keep references
  (patients of a note, appointments, practitioners, users) inside one customer.

Both return lazy ``Clinic`` querysets, so they run as a subquery inside ``__in`` filters (no extra round trip).
"""


def _no_clinics():
    from apps.clinics.models import Clinic
    return Clinic.objects.none()


def record_clinic_scope(user):
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'clinic_id', None):
        return _no_clinics()
    if user.is_owner:
        return user.get_managed_branches()
    from apps.clinics.models import Clinic
    return Clinic.objects.filter(pk=user.clinic_id)


def user_clinic_family(user):
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'clinic_id', None):
        return _no_clinics()
    return user.clinic.main_clinic.get_all_branches()


def limit_related_fields(serializer, scopes):
    """Restrict writable related fields of ``serializer`` to the request user's scope.

    ``scopes`` maps a field name to a function ``user -> queryset``. An id outside the scope is then rejected by the
    field itself with the same "does not exist" error as an unknown id, during validation and so before anything is
    saved (no row, no file). Without a request every writable related field accepts nothing.
    """
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    for name, scope in scopes.items():
        field = serializer.fields.get(name)
        if field is None or field.read_only:
            continue
        field.queryset = scope(user)
