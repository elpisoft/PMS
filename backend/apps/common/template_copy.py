"""
Numbered copies of a template: "MD Initial Consultation Copy 1", "... Copy 2", "... Copy 3" (client concern 10, 2026-12-26).

One rule for clinical note templates and letter templates, so the two cannot drift apart.

The rules (see ADR-020 in docs/development/ARCHITECTURE.md):
- A copy of "Name" is "Name Copy 1", then "Name Copy 2", and so on.
- A copy of a copy continues the same series. "Name Copy 2" copied again gives "Name Copy 3", not "Name Copy 2 Copy 1".
- The number is the smallest one whose name is not in use. A name counts as in use when ANY row of the clinic has it,
  archived, soft-deleted or an older version included, because the database refuses a second row with the same
  (clinic, name, version). Capitals are ignored, so "name copy 1" blocks "Name Copy 1" too.
- The number is chosen on the server. If two copies are made at the same moment and both pick the same name, the
  database refuses the second one and the loop looks again, so neither request fails and no name is used twice.
"""
import re

from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException

# A trailing " Copy 3" is the number of an earlier copy, not part of the template's own name.
_COPY_SUFFIX = re.compile(r'\s+copy\s+\d+\s*$', re.IGNORECASE)

# Room left for " Copy 99999" when a name is already near the column's limit.
_ROOM_FOR_NUMBER = len(' Copy 99999')

ATTEMPTS = 6


class CopyNameBusy(APIException):
    status_code = 409
    default_detail = 'Several copies were being made at the same moment. Please try again.'
    default_code = 'copy_name_busy'


def duplicate_refusal(user):
    """
    Why ``user`` may not duplicate a template, or None when they may.

    Duplicating adds a template to the clinic, so it needs the same access the Manage > Clinical pages ask for on screen:
    edit access to ``manage_clinical`` (Owner and Practitioner by default; Branch Manager and Front Desk only view).
    Create and update on these two APIs do not check this yet (SEC-29 / R-32, open); duplicate does from the start.
    """
    if not getattr(user, 'clinic', None):
        return 'Your account is not linked to a clinic, so it has no templates to copy into.'
    if not user.has_feature_permission('manage_clinical', 'edit'):
        return 'You do not have permission to edit clinical templates.'
    return None


def name_in_use(model, clinic, name, version, exclude_pk=None):
    """
    True when the database would refuse a template of ``clinic`` with this name and version.

    Matches the (clinic, name, version) unique constraint of both template tables: exact name, and every row counts,
    archived, soft-deleted and older versions included. ``exclude_pk`` leaves out the template being edited.
    """
    if clinic is None:
        return False   # the constraint does not apply to a template with no clinic (NULLs are never equal)
    rows = model.objects.filter(clinic=clinic, name=name, version=version)
    if exclude_pk is not None:
        rows = rows.exclude(pk=exclude_pk)
    return rows.exists()


def name_taken_message(name):
    return f'A template named "{name}" already exists (it may be archived). Choose a different name.'


def copy_base_name(name):
    """The name a numbered copy is built from: ``"MD Initial Consultation Copy 2"`` -> ``"MD Initial Consultation"``."""
    name = (name or '').strip()
    base = _COPY_SUFFIX.sub('', name).strip()
    return base or name   # a template whose whole name is "Copy 1" keeps it


def _stem(base, max_length):
    return base[:max_length - _ROOM_FOR_NUMBER].rstrip()


def first_free_copy_name(base, taken_lower, max_length=200):
    """``"<base> Copy N"`` for the smallest N >= 1 whose name is not in ``taken_lower`` (lower-case names)."""
    stem = _stem(base, max_length)
    number = 1
    while f'{stem} Copy {number}'.lower() in taken_lower:
        number += 1
    return f'{stem} Copy {number}'


def _taken_names(model, clinic, stem):
    """Lower-cased names in ``clinic`` that start like a copy of ``stem``; every row counts, whatever its state."""
    names = model.objects.filter(clinic=clinic, name__istartswith=f'{stem} Copy ').values_list('name', flat=True)
    return {name.lower() for name in names}


def create_numbered_copy(model, clinic, source_name, create, max_length=200):
    """
    Save a copy of a template under the next free "Copy N" name and return it.

    ``create(name)`` must save the new row with that name and return it. The row is saved inside its own savepoint, so a
    refused name does not spoil the caller's transaction.
    """
    base = copy_base_name(source_name)
    stem = _stem(base, max_length)
    for _ in range(ATTEMPTS):
        name = first_free_copy_name(base, _taken_names(model, clinic, stem), max_length)
        try:
            with transaction.atomic():
                return create(name)
        except IntegrityError:
            # Only a name that was taken in the meantime is worth another look. Any other refusal is a real error.
            if not model.objects.filter(clinic=clinic, name=name).exists():
                raise
    raise CopyNameBusy()
