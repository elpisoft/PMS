from rest_framework import permissions


class IsAdminOrReadOnly(permissions.BasePermission):
    """
    All authenticated users can create and read templates.
    Only admins can delete templates.
    """
    
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        
        # Allow read and create for all authenticated users
        if request.method in permissions.SAFE_METHODS or request.method == 'POST':
            return True
        
        # Allow update for all authenticated users
        if request.method in ('PUT', 'PATCH'):
            return True
        
        # Only admins can delete
        return request.user.is_owner


class IsSameClinic(permissions.BasePermission):
    """
    User can only access resources from their own clinic,
    except system templates which are readable by all authenticated users.
    """
    
    def has_object_permission(self, request, view, obj):
        if getattr(obj, 'is_system_template', False):
            return request.method in permissions.SAFE_METHODS
        return obj.clinic == request.user.clinic


class IsPractitionerOrAdmin(permissions.BasePermission):
    """
    Only practitioners, admins, or staff can create clinical notes.
    """
    
    def has_permission(self, request, view):
        return (request.user and 
                (request.user.is_practitioner or request.user.is_owner or request.user.role == 'STAFF'))


class CanEditClinicalNote(permissions.BasePermission):
    """
    Only the author may change a note (client concern 12, 2026-12-29). Everyone in the clinic may read it.

    Reading: anyone in the note's clinic network (main clinic or branch). Writing (update, delete, autosave): the
    author only, whatever the caller's role, and only while the note is a draft, inside its revision period, or covered
    by an approved editing request. The Owner and Branch Managers have no special right to change another clinician's
    note. The rules live in ``record_editing`` so notes and letters share them.

    Before this change the Owner and every front-desk user could edit any note, a finalised note had no time limit, and
    autosave checked nothing.
    """

    def has_object_permission(self, request, view, obj):
        user = request.user

        # Read access: Same clinic (main clinic or branch)
        if request.method in permissions.SAFE_METHODS:
            user_clinic = user.clinic
            obj_clinic = obj.clinic

            # User's clinic is main clinic
            if user_clinic and not user_clinic.parent_clinic:
                return obj_clinic == user_clinic or obj_clinic.parent_clinic == user_clinic
            # User's clinic is a branch
            elif user_clinic and user_clinic.parent_clinic:
                return obj_clinic == user_clinic or obj_clinic == user_clinic.parent_clinic
            return False

        from .record_editing import require_edit_access
        from rest_framework.exceptions import PermissionDenied

        require_edit_access(obj, user)   # raises 403 with a code: not_author, request_pending or locked

        # Autosave is a quick save of a draft; a final note changes only through a normal save, which keeps a version.
        # Deleting is for a draft; a final note is taken out of the record with Archive.
        if getattr(view, 'action', None) in ('autosave', 'destroy') and obj.status == 'finalized':
            raise PermissionDenied({
                'detail': (
                    'A final note cannot be autosaved. Save it to keep a new version.'
                    if view.action == 'autosave'
                    else 'A final note cannot be deleted. Archive it instead.'
                ),
                'code': 'final_note',
            })
        return True
