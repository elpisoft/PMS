"""
Information-only "possible duplicate" notice for client records (client concern 8.C, 2026-12-26).

An online booking that matches an existing client only in part still creates a new profile (the matching rule is
unchanged and staff merge duplicates from Clients). It records which client it may duplicate, and the client page and
the appointment show a notice. Nothing acts on it: no buttons, no automatic merge.
"""
from apps.accounts.utils.rbac import get_assigned_branch_ids


def patient_scope_branch_ids(user):
    """
    The branches whose clients this user may see in the client list; None means every branch (the Owner).
    One rule for the client list (PatientViewSet.get_queryset) and for the notice below.
    """
    if user.is_owner:
        return None
    if user.is_branch_manager:
        return list(user.get_managed_branches().values_list('id', flat=True))
    branch_ids = get_assigned_branch_ids(user)
    if not branch_ids and user.clinic_branch_id:
        branch_ids = [user.clinic_branch_id]
    return branch_ids


def possible_duplicate_notice(patient, user):
    """
    The notice for a client record, or None.

    - It shows only while both profiles are live: it stops when either one is archived, merged or deleted, so a merge
      removes it without any extra step.
    - It names the existing client only to a user who may see that client's branch. Everyone else gets the same notice
      without the name and number, because matching looks across every branch of the clinic.
    """
    if patient is None or not getattr(patient, 'possible_duplicate_of_id', None):
        return None
    if patient.is_deleted or patient.is_archived or patient.is_merged:
        return None
    other = patient.possible_duplicate_of
    if other is None or other.is_deleted or other.is_archived or other.is_merged:
        return None

    can_see_other = False
    if user is not None and getattr(user, 'is_authenticated', False):
        scope = patient_scope_branch_ids(user)
        can_see_other = scope is None or other.home_branch_id in scope

    return {
        'matched': patient.possible_duplicate_fields or '',
        'other_full_name': other.get_full_name() if can_see_other else '',
        'other_patient_number': other.patient_number if can_see_other else '',
    }
