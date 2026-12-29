"""
The clinic's discipline list: `/api/clinic-disciplines/` (client concern 6, 2026-12-25).

    GET     /api/clinic-disciplines/        every discipline of the signed-in user's clinic: the six built-in ones, then the
                                            ones the clinic added (hidden ones included, marked `is_active: false`)
    POST    /api/clinic-disciplines/        add one:            {"label": "Medical Doctor (MD)"}
    PATCH   /api/clinic-disciplines/<id>/   rename or hide it:  {"label": "...", "is_active": false}
    DELETE  /api/clinic-disciplines/<id>/   delete it, only while nothing uses it

Anyone signed in may read the list (the staff form, Clinic Services, the Diary and the templates all offer it). Only an
Owner or a Branch Manager may change it. The list belongs to the main clinic, so every branch shares it and no other
clinic ever sees it. The code saved on practitioners and services is made once, from the first name, and never changes.
"""
import logging

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.common.permissions import HasRoleIn

from . import disciplines
from .models import Clinic, ClinicDiscipline, Practitioner
from .services.models import Service

logger = logging.getLogger(__name__)

NO_CLINIC = 'Your account is not linked to a clinic.'


def _family_ids(main_clinic):
    """The main clinic and its branches (hidden or closed ones too: a practitioner may still be saved there)."""
    return list(
        Clinic.objects.filter(Q(id=main_clinic.id) | Q(parent_clinic=main_clinic)).values_list('id', flat=True)
    )


def _usage(main_clinic):
    """code -> [practitioners, services] that carry it now. Archived practitioners and removed services are not counted."""
    usage = {}
    people = (
        Practitioner.objects.filter(clinic_id__in=_family_ids(main_clinic), is_deleted=False)
        .exclude(discipline='').values('discipline').annotate(n=Count('id'))
    )
    for row in people:
        usage.setdefault(row['discipline'], [0, 0])[0] = row['n']
    services = (
        Service.objects.filter(clinic=main_clinic, is_deleted=False)
        .exclude(discipline='').values('discipline').annotate(n=Count('id'))
    )
    for row in services:
        usage.setdefault(row['discipline'], [0, 0])[1] = row['n']
    return usage


def _row(value, label, usage, *, row_id=None, is_custom=False, is_active=True):
    practitioners, services = usage.get(value, [0, 0])
    return {
        'id': row_id,
        'value': value,
        'label': label,
        'is_custom': is_custom,
        'is_active': is_active,
        'practitioner_count': practitioners,
        'service_count': services,
        # Only a discipline the clinic added, and that nothing uses, can be deleted. Hiding is always possible.
        'can_delete': is_custom and practitioners == 0 and services == 0,
    }


def _custom_row(discipline, usage):
    return _row(
        discipline.code, discipline.label, usage,
        row_id=discipline.id, is_custom=True, is_active=discipline.is_active,
    )


def discipline_rows(main_clinic):
    """The whole list for a clinic: built-in first, then the clinic's own by name."""
    usage = _usage(main_clinic) if main_clinic is not None else {}
    rows = [_row(code, label, usage) for code, label in disciplines.BUILT_IN_DISCIPLINES]
    if main_clinic is not None:
        rows.extend(_custom_row(d, usage) for d in disciplines.custom_disciplines(main_clinic).order_by('label'))
    return rows


def _name_problem(main_clinic, name, *, exclude_id=None, check_code=True):
    """
    Why `name` cannot be used for a discipline of this clinic, or None. Looks at the built-in list and the clinic's own
    (hidden ones too). On a rename the code is kept, so only the name is compared; a new discipline also needs a new code.
    """
    label = disciplines.clean_name(name)
    if not label:
        return 'Enter a discipline name.'
    if len(label) > disciplines.DISCIPLINE_NAME_MAX_LENGTH:
        return f'Use {disciplines.DISCIPLINE_NAME_MAX_LENGTH} characters or fewer.'
    code = disciplines.code_for_name(label)
    if not code:
        return 'Use letters or numbers in the name.'

    taken = f'"{label}" is already in the list.'
    for built_in_code, built_in_label in disciplines.BUILT_IN_DISCIPLINES:
        if label.casefold() == built_in_label.casefold() or (check_code and code == built_in_code):
            return taken

    clash = Q(label__iexact=label)
    if check_code:
        clash |= Q(code=code)
    other = disciplines.custom_disciplines(main_clinic).filter(clash)
    if exclude_id is not None:
        other = other.exclude(pk=exclude_id)
    other = other.first()
    if other is None:
        return None
    if not other.is_active:
        return (f'"{other.label}" already exists but is hidden. '
                'Show it again in Manage > Clinical > Disciplines.')
    return taken


def _forget_cached_lists(main_clinic):
    """The services list is cached for five minutes and carries the discipline's name; drop it after a change."""
    cache.delete(f'clinic_services_{main_clinic.id}')


class ClinicDisciplineViewSet(viewsets.ViewSet):
    """See the module notes. A plain ViewSet: the list mixes built-in disciplines (no row) with the clinic's own."""

    permission_classes = [IsAuthenticated]
    rbac_allowed_roles = ['OWNER', 'BRANCH_MANAGER']

    def get_permissions(self):
        if self.action == 'list':
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasRoleIn()]

    def _main_clinic(self, request):
        clinic = getattr(request.user, 'clinic', None)
        return disciplines.main_clinic_of(clinic)

    def _own_discipline(self, request, pk):
        main_clinic = self._main_clinic(request)
        if main_clinic is None:
            return None, None
        # Scoped by the clinic, so another clinic's row is a 404, never a 403 that confirms it exists.
        return main_clinic, disciplines.custom_disciplines(main_clinic).filter(pk=pk).first()

    def list(self, request):
        return Response(discipline_rows(self._main_clinic(request)))

    def create(self, request):
        main_clinic = self._main_clinic(request)
        if main_clinic is None:
            return Response({'detail': NO_CLINIC}, status=status.HTTP_400_BAD_REQUEST)

        problem = _name_problem(main_clinic, request.data.get('label'))
        if problem:
            return Response({'label': problem}, status=status.HTTP_400_BAD_REQUEST)

        label = disciplines.clean_name(request.data.get('label'))
        try:
            with transaction.atomic():
                created = ClinicDiscipline.objects.create(
                    clinic=main_clinic,
                    code=disciplines.code_for_name(label),
                    label=label,
                    created_by=request.user,
                )
        except IntegrityError:
            # Two people added the same name at the same moment: the second one hears that it exists.
            return Response({'label': f'"{label}" is already in the list.'}, status=status.HTTP_400_BAD_REQUEST)

        logger.info("Discipline %s added for clinic %s by user %s", created.code, main_clinic.id, request.user.pk)
        return Response(_custom_row(created, _usage(main_clinic)), status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        main_clinic, discipline = self._own_discipline(request, pk)
        if discipline is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        changed = []
        if 'label' in request.data:
            problem = _name_problem(main_clinic, request.data.get('label'), exclude_id=discipline.pk, check_code=False)
            if problem:
                return Response({'label': problem}, status=status.HTTP_400_BAD_REQUEST)
            discipline.label = disciplines.clean_name(request.data.get('label'))
            changed.append('label')
        if 'is_active' in request.data:
            value = request.data.get('is_active')
            if not isinstance(value, bool):
                return Response({'is_active': 'Send true or false.'}, status=status.HTTP_400_BAD_REQUEST)
            discipline.is_active = value
            changed.append('is_active')

        if changed:
            discipline.save(update_fields=changed + ['updated_at'])
            _forget_cached_lists(main_clinic)
            logger.info("Discipline %s of clinic %s changed (%s) by user %s",
                        discipline.code, main_clinic.id, ', '.join(changed), request.user.pk)
        return Response(_custom_row(discipline, _usage(main_clinic)))

    def destroy(self, request, pk=None):
        main_clinic, discipline = self._own_discipline(request, pk)
        if discipline is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        usage = _usage(main_clinic).get(discipline.code, [0, 0])
        # Archived practitioners are not counted above, but one of them could be restored with this code, so they
        # block a delete too.
        archived = Practitioner.objects.filter(
            clinic_id__in=_family_ids(main_clinic), discipline=discipline.code, is_deleted=True,
        ).exists()
        if usage[0] or usage[1] or archived:
            return Response(
                {'detail': 'This discipline is still saved on a practitioner or a service. Hide it instead; '
                           'it stays on the records that already use it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        code = discipline.code
        discipline.delete()
        _forget_cached_lists(main_clinic)
        logger.info("Discipline %s of clinic %s deleted by user %s", code, main_clinic.id, request.user.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
