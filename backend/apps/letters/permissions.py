from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied


class CanEditLetter(permissions.BasePermission):
    """
    Only the author may change a letter (client concern 12, 2026-12-29); everyone who can see it may read it.

    The author is ``Letter.created_by`` (the Owner stands in for a letter with no known author). A draft is open to its
    author without a time limit; a final letter (signed or sent) for the clinic's revision period, and after that only with an
    approved editing request, for 24 hours. The rules are shared with clinical notes in
    ``clinical_templates.record_editing``. Before this change anyone who could see a letter could change it, whatever its
    status, and sign it.
    """

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True

        from apps.clinical_templates.record_editing import require_edit_access
        require_edit_access(obj, request.user)

        # A final letter is never deleted. It stays on the record, with its versions.
        if getattr(view, 'action', None) == 'destroy' and obj.status in ('FINAL', 'SENT'):
            raise PermissionDenied({'detail': 'A final letter cannot be deleted.', 'code': 'final_letter'})
        return True
