from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status, viewsets
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import HasRoleIn
from apps.patients.models import ClinicPackageSettings
from apps.patients.package_serializers import (
    ClinicPackageSettingsSerializer,
    PackageTemplateSerializer,
    PackageTemplateWriteSerializer,
)
from apps.patients.package_views import PACKAGE_TEMPLATE_ROLES
from apps.patients.services import package_template_service


class PackageTemplateViewSet(viewsets.ModelViewSet):
    """
    Clinic packages: the standard packages a clinic defines once (client concern 8.A, 2026-12-26).

    GET    /api/package-templates/?is_active=true   list (the Add Private Package Session screen asks for the active ones)
    POST   /api/package-templates/                  create  {name, description?, price, validity_days?, is_active?, items}
    GET    /api/package-templates/{id}/             detail
    PATCH  /api/package-templates/{id}/             edit; `items` replaces the whole list of services

    Anyone signed in may read the list of their own clinic, like Clinic Services. Only an Owner or Branch Manager may
    change it. The list belongs to the main clinic and is shared by all of its branches. There is no DELETE: a package
    that is no longer wanted is turned off, and patient packages made from it are never affected either way.
    This is staff-only data. Nothing here is reachable from online booking.
    """

    serializer_class = PackageTemplateSerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['is_active']
    rbac_allowed_roles = PACKAGE_TEMPLATE_ROLES

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasRoleIn()]

    def get_queryset(self):
        return package_template_service.templates_for(self.request.user)

    def create(self, request, *args, **kwargs):
        ser = PackageTemplateWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        template = package_template_service.create_template(request.user, ser.validated_data)
        return Response(self._read(template.pk), status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        template = self.get_object()
        ser = PackageTemplateWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        package_template_service.update_template(request.user, template, ser.validated_data)
        return Response(self._read(template.pk))

    def _read(self, pk):
        """Re-read with the totals loaded, so the response matches the list."""
        template = self.get_queryset().get(pk=pk)
        return PackageTemplateSerializer(template, context=self.get_serializer_context()).data


class PackageSettingsView(APIView):
    """
    The clinic's package rules (client concern 8.D, 2026-12-26).

    GET   /api/package-settings/   {no_show_policy: 'COUNTS' | 'RETURNS', payment_policy: 'ANY' | 'PARTIAL' | 'FULL',
                                    modified_by_name, updated_at}
    PATCH /api/package-settings/   {no_show_policy?, payment_policy?}

    The rules belong to the main clinic and are shared by all of its branches. Anyone signed in may read them, so the
    appointment screen can say what a no-show will do. Only an Owner or Branch Manager may change them. A change to the
    no-show rule applies to no-shows from then on: a session that already took a no-show keeps the rule it was given at
    that moment. The payment rule (client concern 8.E) is checked when an appointment is added to a package and nowhere
    else, so a session that was already added stands when it changes.
    Staff-only data; nothing here is reachable from online booking.
    """

    rbac_allowed_roles = PACKAGE_TEMPLATE_ROLES

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasRoleIn()]

    def _settings(self, request):
        clinic = request.user.clinic
        return ClinicPackageSettings.get_for_clinic(clinic) if clinic else None

    def get(self, request):
        settings_row = self._settings(request)
        if settings_row is None:
            return Response({'detail': 'Your account has no clinic assigned.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ClinicPackageSettingsSerializer(settings_row).data)

    def patch(self, request):
        settings_row = self._settings(request)
        if settings_row is None:
            return Response({'detail': 'Your account has no clinic assigned.'}, status=status.HTTP_400_BAD_REQUEST)
        ser = ClinicPackageSettingsSerializer(settings_row, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(modified_by=request.user)
        return Response(ser.data)
