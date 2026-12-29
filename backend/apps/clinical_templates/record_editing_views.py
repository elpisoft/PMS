"""Endpoints for editing requests and the revision-period setting (client concern 12, 2026-12-29)."""
from django.db.models import Q
from django.utils import timezone
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import record_editing
from .models import RecordEditingSettings, RecordEditRequest
from .record_editing_serializers import RecordEditingSettingsSerializer, RecordEditRequestSerializer


class RequestPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class RecordEditRequestViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Requests to edit finalised notes and letters.

    GET  /api/clinical-templates/edit-requests/                   list (?status=pending,approved,expired,rejected,cancelled, ?kind=note|letter)
    POST /api/clinical-templates/edit-requests/<id>/approve/      body {note?}      Owner, or an authorised Branch Manager
    POST /api/clinical-templates/edit-requests/<id>/reject/       body {note}       the note is required
    POST /api/clinical-templates/edit-requests/<id>/cancel/       the author withdraws a waiting request

    Who sees what: the Owner sees every request of their clinics; someone with "Editing approvals" at View or above sees
    those of their clinics; everyone sees their own. An id outside that answers 404.
    """

    serializer_class = RecordEditRequestSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = RequestPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        'clinical_note__patient__first_name', 'clinical_note__patient__last_name',
        'letter__patient__first_name', 'letter__patient__last_name',
        'requested_by__first_name', 'requested_by__last_name', 'reason',
    ]
    ordering_fields = ['created_at', 'decided_at']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = record_editing.visible_requests(self.request.user)
        params = self.request.query_params

        kind = params.get('kind')
        if kind == 'note':
            qs = qs.filter(clinical_note__isnull=False)
        elif kind == 'letter':
            qs = qs.filter(letter__isnull=False)

        wanted = {s.strip().lower() for s in (params.get('status') or '').split(',') if s.strip()}
        if wanted:
            now = timezone.now()
            condition = Q(pk__in=[])
            if 'pending' in wanted:
                condition |= Q(status=RecordEditRequest.PENDING)
            if 'approved' in wanted:
                condition |= Q(status=RecordEditRequest.APPROVED, expires_at__gt=now)
            if 'expired' in wanted:
                condition |= Q(status=RecordEditRequest.APPROVED) & ~Q(expires_at__gt=now)
            if 'rejected' in wanted:
                condition |= Q(status=RecordEditRequest.REJECTED)
            if 'cancelled' in wanted:
                condition |= Q(status=RecordEditRequest.CANCELLED)
            qs = qs.filter(condition)
        return qs

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        req = record_editing.approve(self.get_object(), request.user, request.data.get('note', ''), http_request=request)
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        req = record_editing.reject(self.get_object(), request.user, request.data.get('note', ''), http_request=request)
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        req = record_editing.cancel(self.get_object(), request.user, http_request=request)
        return Response(self.get_serializer(req).data)


class RecordEditingSettingsView(APIView):
    """
    The clinic's revision period.

    GET   Owner, or "Editing approvals" at View or above.
    PATCH Owner, or "Editing approvals" at Edit. Body {revision_period_hours: 0..720}. The period is shared by every
          branch of the clinic and also applies to records finalised earlier, because it is worked out when someone edits.
    """

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _allowed(user, level):
        return bool(user.clinic) and (user.is_owner or user.has_feature_permission(record_editing.APPROVAL_FEATURE, level))

    @staticmethod
    def _payload(user, row):
        return {
            'revision_period_hours': row.revision_period_hours if row else RecordEditingSettings.DEFAULT_REVISION_HOURS,
            'default_revision_period_hours': RecordEditingSettings.DEFAULT_REVISION_HOURS,
            'max_revision_period_hours': RecordEditingSettings.MAX_REVISION_HOURS,
            'approval_window_hours': int(record_editing.APPROVAL_WINDOW.total_seconds() // 3600),
            'modified_by_name': row.modified_by.get_full_name() if row and row.modified_by_id else None,
            'modified_at': row.updated_at if row else None,
            'can_edit': RecordEditingSettingsView._allowed(user, 'edit'),
        }

    def get(self, request):
        if not self._allowed(request.user, 'view'):
            raise PermissionDenied('You do not have access to the editing rules.')
        row = RecordEditingSettings.objects.filter(clinic_id=request.user.clinic.main_clinic.pk).select_related('modified_by').first()
        return Response(self._payload(request.user, row))

    def patch(self, request):
        if not self._allowed(request.user, 'edit'):
            raise PermissionDenied('You do not have permission to change the revision period.')
        serializer = RecordEditingSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = RecordEditingSettings.get_for_clinic(request.user.clinic)
        row.revision_period_hours = serializer.validated_data['revision_period_hours']
        row.modified_by = request.user
        row.save()
        return Response(self._payload(request.user, row), status=status.HTTP_200_OK)
