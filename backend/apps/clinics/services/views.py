from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from django.core.cache import cache
from apps.clinics import disciplines
from .models import Service
from .serializers import ServiceSerializer
import logging

logger = logging.getLogger(__name__)

# How long the clinic's plain services list is kept in the cache. Every write through this API clears it.
SERVICES_CACHE_SECONDS = 300


def services_cache_key(clinic_id):
    """The cache entry for a clinic's plain services list. Also cleared by `discipline_api` when a discipline is renamed."""
    return f'clinic_services_{clinic_id}'


class ServiceViewSet(viewsets.ModelViewSet):
    """
    CRUD for clinic services.
    Admin can create/edit/delete; all authenticated users can read.

    GET    /api/clinic-services/            — list
    POST   /api/clinic-services/            — create
    GET    /api/clinic-services/{id}/       — detail
    PATCH  /api/clinic-services/{id}/       — update
    DELETE /api/clinic-services/{id}/       — soft-delete
    PATCH  /api/clinic-services/{id}/toggle_active/  — toggle is_active
    GET    /api/clinic-services/portal_services/     — portal-visible only
    GET    /api/clinic-services/discipline_choices/  — available discipline options
    """

    serializer_class   = ServiceSerializer
    permission_classes = [IsAuthenticated]
    # The whole list in one plain answer, never a page of 20 (2026-12-29). The new-appointment window, the invoice
    # price lookup and Manage → Clinical → Clinic Services each need every service; with the default page size a
    # clinic's 21st service never appeared in any of them.
    pagination_class   = None
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields   = ['is_active', 'show_in_portal', 'discipline']
    search_fields      = ['name', 'description']
    ordering_fields    = ['sort_order', 'name', 'price', 'created_at']

    def get_queryset(self):
        user = self.request.user
        qs   = Service.objects.filter(is_deleted=False).select_related('clinic').prefetch_related('assigned_practitioners')
        if user.clinic:
            return qs.filter(clinic=user.clinic)
        return qs.none()

    def list(self, request, *args, **kwargs):
        """
        The clinic's services. Only the plain list (no query parameters) is cached, for 5 minutes per clinic.

        A filtered, searched or ordered list (`?is_active=true`, `?search=`, `?discipline=` …) is always read from the
        database. Until 2026-12-29 every list shared one cache entry whatever its parameters, so the invoice page's
        active-only list could be served to Manage → Clinical → Clinic Services (switched-off services vanished from
        it) and the full list to the invoice page (switched-off services offered for billing).
        """
        user = request.user
        clinic_id = user.clinic_id if user.clinic else None
        use_cache = clinic_id is not None and not request.query_params
        if use_cache:
            cached = cache.get(services_cache_key(clinic_id))
            if cached is not None:
                return Response(cached)

        response = super().list(request, *args, **kwargs)

        if use_cache and response.status_code == 200:
            cache.set(services_cache_key(clinic_id), response.data, timeout=SERVICES_CACHE_SECONDS)

        return response

    def perform_create(self, serializer):
        # assigned_practitioners no longer driven from the UI — strip silently
        serializer.validated_data.pop('assigned_practitioners', [])
        serializer.save(clinic=self.request.user.clinic)
        cache.delete(services_cache_key(self.request.user.clinic_id))

    def perform_update(self, serializer):
        # assigned_practitioners no longer driven from the UI — strip silently
        serializer.validated_data.pop('assigned_practitioners', None)
        serializer.save()
        cache.delete(services_cache_key(self.request.user.clinic_id))

    def destroy(self, request, *args, **kwargs):
        """Soft-delete instead of hard delete."""
        instance = self.get_object()
        instance.is_deleted = True
        instance.is_active  = False
        instance.save()
        cache.delete(services_cache_key(request.user.clinic_id))
        logger.info(
            f"Service '{instance.name}' soft-deleted by {request.user.email}"
        )
        return Response(
            {'detail': f"Service '{instance.name}' has been removed."},
            status=status.HTTP_204_NO_CONTENT,
        )

    @action(detail=True, methods=['patch'], url_path='toggle_active')
    def toggle_active(self, request, pk=None):
        """Quick toggle for the is_active flag."""
        service = self.get_object()
        service.is_active = not service.is_active
        service.save(update_fields=['is_active'])
        cache.delete(services_cache_key(request.user.clinic_id))
        return Response(
            {
                'id':        service.id,
                'is_active': service.is_active,
                'detail':    f"Service {'activated' if service.is_active else 'deactivated'}.",
            }
        )

    @action(detail=False, methods=['get'], url_path='portal_services')
    def portal_services(self, request):
        """Return only services visible in the patient portal (excludes legacy packages)."""
        qs = self.get_queryset().filter(is_active=True, show_in_portal=True, is_package=False)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='discipline_choices')
    def discipline_choices(self, request):
        """
        Return the disciplines to offer for a new choice, so the frontend can populate the Assigned Discipline
        dropdown: the six built-in ones, then the ones this clinic added and has not hidden.

        Response: [{ "value": "OCCUPATIONAL_THERAPY", "label": "Occupational Therapy" }, …]
        """
        return Response(disciplines.choices_for(request.user.clinic))

    @action(detail=False, methods=['get'], url_path='by_discipline')
    def by_discipline(self, request):
        """
        Filter services by discipline query param.
        Used by appointment scheduling to show only services matching the
        selected practitioner's discipline.

        GET /api/clinic-services/by_discipline/?discipline=OCCUPATIONAL_THERAPY
        """
        discipline = request.query_params.get('discipline')
        qs = self.get_queryset().filter(is_active=True)
        if discipline:
            qs = qs.filter(discipline=discipline)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)