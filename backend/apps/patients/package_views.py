from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.appointments.models import Appointment
from apps.common.permissions import HasFeaturePermission, HasRoleIn, IsOwnerOnly
from apps.patients.models import PrivatePackageSession
from apps.patients.package_serializers import (
    PackageAdjustmentInputSerializer,
    PackageCreditLineSerializer,
    PackagePaymentInputSerializer,
    PackagePaymentRowSerializer,
    PackageRefundInputSerializer,
    PackageSessionAdjustInputSerializer,
    PrivatePackageAuditLogSerializer,
    PrivatePackageSessionSerializer,
    PrivatePackageUsedSessionSerializer,
    PrivatePackageWriteSerializer,
)
from apps.patients.services import package_access, package_payment_service, package_service

# Who may add a package from a clinic package, add or remove an appointment, and edit the notes: the Owner, Branch Manager
# and Staff (front desk). Client concern 8.G, 2026-12-28, from the client's role table: a Practitioner only views.
# Superseded (2026-12-28): decision D3 (2026-10-20) also let a Practitioner create and edit. The role list is used instead of
# a feature key because Staff only has `client_cases: view` by default. See services/package_access.py for every rule.
PACKAGE_WRITE_ROLES = list(package_access.PACKAGE_ASSIGN_ROLES)

# Clinic packages (templates) are kept by the Owner and Branch Manager only (client concern 8.A, 2026-12-26). The same two
# roles may still make a one-off package that is not from a template, and rename, cancel, complete or reopen a package
# that was given (8.G); everyone else adds a package from an active template.
PACKAGE_TEMPLATE_ROLES = list(package_access.PACKAGE_MANAGER_ROLES)

CUSTOM_PACKAGE_DENIED = (
    'Only an Owner or Branch Manager can make a custom package. Choose one of your clinic\'s packages '
    '(set up in Manage > Clinical > Clinic Packages).'
)


def _client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or '127.0.0.1'


class PrivatePackageSessionViewSet(viewsets.ModelViewSet):
    """
    Private Package Sessions: prepaid packages owned by a patient.

    GET    /api/private-packages/?patient=<id>&status=<s>   list (with balances)
    POST   /api/private-packages/                           create (+ package invoice). {patient, template, notes?} adds a
                                                            package from a clinic package; without `template` it is a
                                                            custom package (Owner and Branch Manager only)
    GET    /api/private-packages/{id}/                      detail
    PATCH  /api/private-packages/{id}/                      edit: notes (Owner, Branch Manager, Staff); name and status
                                                            (Owner, Branch Manager); price (Owner). Never the sessions.
    GET    /api/private-packages/{id}/history/              audit log
    GET    /api/private-packages/{id}/used-sessions/        the sessions in use: appointment and clinical case of each
    POST   /api/private-packages/{id}/assign-appointment/   explicitly assign an appointment  {appointment, reason?}
    POST   /api/private-packages/{id}/unassign-appointment/ undo an assignment               {appointment, reason?}
    GET    /api/private-packages/{id}/payments/             the package's money and payment history (invoices: edit, 8.F)
    POST   /api/private-packages/{id}/payments/             record a payment on the package invoice (invoices: edit)
    POST   /api/private-packages/{id}/refund/               refund money (Owner only)  {amount, payment_method, reason, lower_price?}
    POST   /api/private-packages/{id}/adjust-balance/       lower what is owed (Owner only)  {amount, reason}
    POST   /api/private-packages/{id}/adjust-sessions/      change the session numbers (Owner only)  {items, reason}

    Packages are cancelled by setting status=CANCELLED, never deleted.

    Client concern 8.F: a package's money (price, invoice, payment status, what is owed, refunds, and the payment entries of
    the history) is sent only to a person who may record payments (invoices: edit). Everyone else who may read packages gets
    the sessions, the status, the expiry, the appointments and the session history, with `money_visible` false and none of
    the money fields. See services/package_access.py.
    """

    serializer_class = PrivatePackageSessionSerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['patient', 'status']
    ordering_fields = ['created_at', 'updated_at', 'title']

    def get_permissions(self):
        action_name = getattr(self, 'action', None)
        if action_name == 'payments':
            # Client concerns 8.E and 8.F: the package's money is for the people who may record a payment (invoices: edit:
            # Owner, Branch Manager, Staff and Finance by default), for reading as well as for recording. Superseded
            # (2026-12-27): reading needed only invoices: view, which a Practitioner has, so a clinician could read every
            # payment and refund; 8.F keeps the money out of a clinician's view.
            self.rbac_feature = package_access.MONEY_FEATURE
            self.rbac_min_level = package_access.MONEY_LEVEL
            return [IsAuthenticated(), HasFeaturePermission()]
        if action_name in ('refund', 'adjust_balance', 'adjust_sessions'):
            return [IsAuthenticated(), IsOwnerOnly()]
        if self.request.method in SAFE_METHODS:
            self.rbac_feature = 'patients'
            self.rbac_min_level = 'view'
            return [IsAuthenticated(), HasFeaturePermission()]
        self.rbac_allowed_roles = PACKAGE_WRITE_ROLES
        return [IsAuthenticated(), HasRoleIn()]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        # Client concern 8.F: the package's money is sent only to a person who may record payments.
        context['show_package_money'] = package_access.can_see_package_money(self.request.user)
        return context

    def get_queryset(self):
        user = self.request.user
        group_ids = package_service.clinic_group_ids(user.clinic)
        qs = PrivatePackageSession.objects.filter(patient__clinic_id__in=group_ids)
        branches = package_service.visible_branch_ids(user)
        if branches is not None:
            # Same rule as the patient list: a package is visible when its patient is.
            qs = qs.filter(patient__home_branch_id__in=branches)
        return package_service.with_balances(qs)

    def create(self, request, *args, **kwargs):
        ser = PrivatePackageWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if data.get('template') is not None:
            package = self._create_from_template(request, data)
            return Response(self._read(package.pk), status=status.HTTP_201_CREATED)
        if not set(request.user.get_effective_roles()) & set(PACKAGE_TEMPLATE_ROLES):
            raise PermissionDenied(CUSTOM_PACKAGE_DENIED)
        package = package_service.create_package(
            user=request.user,
            patient_id=data.get('patient'),
            title=data.get('title'),
            price=data.get('price', 0),
            notes=data.get('notes', ''),
            raw_items=data.get('items'),
            ip_address=_client_ip(request),
        )
        return Response(self._read(package.pk), status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        package = self.get_object()
        ser = PrivatePackageWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = {k: v for k, v in ser.validated_data.items() if k not in ('patient', 'template')}
        # A value equal to what is saved is not a change. An older screen sends every field with every edit, so an unchanged
        # name, price, status or list of services must not be refused for a person who may only edit the notes.
        data = self._only_changes(package, data)
        self._check_who_may_change(request.user, data)
        package_service.update_package(request.user, package, data, ip_address=_client_ip(request))
        return Response(self._read(package.pk))

    @staticmethod
    def _only_changes(package, data):
        changed = dict(data)
        if 'title' in changed and (changed['title'] or '').strip() == package.title:
            changed.pop('title')
        if 'price' in changed and package_service.price_matches(package, changed['price']):
            changed.pop('price')
        if 'notes' in changed and (changed['notes'] or '').strip() == package.notes:
            changed.pop('notes')
        if 'status' in changed and changed['status'] == package.status:
            changed.pop('status')
        if 'items' in changed and package_service.items_match(package, changed['items']):
            changed.pop('items')
        return changed

    @staticmethod
    def _check_who_may_change(user, changes):
        """Client concern 8.G, Owner's answer 2026-12-28: notes for the three package roles; name and status for managers; price and sessions for the Owner."""
        if ('title' in changes or 'status' in changes) and not package_access.is_package_manager(user):
            raise PermissionDenied(package_access.NAME_STATUS_DENIED)
        if 'price' in changes and not package_access.is_package_owner(user):
            raise PermissionDenied(package_access.PRICE_OWNER_ONLY)
        if 'items' in changes:
            if not package_access.is_package_owner(user):
                raise PermissionDenied(package_access.SESSIONS_OWNER_ONLY)
            raise ValidationError({'items': package_access.USE_ADJUST_SESSIONS})

    @action(detail=True, methods=['get'], url_path='history')
    def history(self, request, pk=None):
        package = self.get_object()
        logs = package.audit_logs.select_related('user')
        entries = PrivatePackageAuditLogSerializer(logs, many=True).data
        if not package_access.can_see_package_money(request.user):
            # Client concern 8.F: no payment, refund or balance entry, and no price, for a person who may not see the money.
            entries = package_access.without_money(entries)
        return Response(entries)

    @action(detail=True, methods=['get'], url_path='used-sessions')
    def used_sessions(self, request, pk=None):
        """Which appointment, and which clinical case, each used session of this package relates to (client concern 8.B)."""
        package = self.get_object()
        rows = package_service.used_sessions(package)
        return Response(PrivatePackageUsedSessionSerializer(rows, many=True).data)

    @action(detail=True, methods=['get', 'post'], url_path='payments')
    def payments(self, request, pk=None):
        """GET: the package's money and every payment and refund. POST: record a payment on the package invoice."""
        package = self.get_object()
        if request.method == 'POST':
            ser = PackagePaymentInputSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            package_payment_service.record_payment(request.user, package, ser.validated_data, ip_address=_client_ip(request))
            return Response(self._money(package.pk), status=status.HTTP_201_CREATED)
        return Response(self._money(package.pk))

    @action(detail=True, methods=['post'], url_path='refund')
    def refund(self, request, pk=None):
        """Money back to the patient. Owner only. By default the package invoice drops by the same amount."""
        package = self.get_object()
        ser = PackageRefundInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        package_payment_service.refund_package(request.user, package, ser.validated_data, ip_address=_client_ip(request))
        return Response(self._money(package.pk), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='adjust-balance')
    def adjust_balance(self, request, pk=None):
        """Lower what is owed with no money moving (a write-off or one-off discount). Owner only."""
        package = self.get_object()
        ser = PackageAdjustmentInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        package_payment_service.adjust_balance(request.user, package, ser.validated_data, ip_address=_client_ip(request))
        return Response(self._money(package.pk), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='adjust-sessions')
    def adjust_sessions(self, request, pk=None):
        """Change the session numbers of a package that was already given. Owner only; a reason is required (8.G)."""
        package = self.get_object()
        ser = PackageSessionAdjustInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        package_service.adjust_sessions(
            request.user, package, ser.validated_data['items'], ser.validated_data['reason'], ip_address=_client_ip(request),
        )
        return Response(self._read(package.pk))

    def _money(self, pk):
        """The refreshed package row plus its money and payment history, so one reply updates the list and the window."""
        package = self.get_queryset().get(pk=pk)
        overview = package_payment_service.payment_overview(package)
        figures = overview['figures']
        invoice = overview['invoice']
        received = figures['paid'] + figures['refunded']
        return {
            'package': PrivatePackageSessionSerializer(package, context=self.get_serializer_context()).data,
            'summary': {
                'invoice_number': invoice.invoice_number if invoice else None,
                'price': f"{figures['price']:.2f}",
                'invoice_total': f"{figures['total']:.2f}",
                'received': f'{received:.2f}',
                'refunded': f"{figures['refunded']:.2f}",
                'paid': f"{figures['paid']:.2f}",
                'outstanding': f"{figures['outstanding']:.2f}",
                'payment_status': figures['payment_status'],
            },
            'payments': PackagePaymentRowSerializer(overview['payments'], many=True).data,
            'adjustments': PackageCreditLineSerializer(overview['credit_lines'], many=True).data,
        }

    def _appointment_from_request(self, request):
        try:
            appointment_id = int(request.data.get('appointment'))
        except (TypeError, ValueError):
            raise ValidationError({'appointment': 'An appointment is required.'})
        group_ids = package_service.clinic_group_ids(request.user.clinic)
        appointment = Appointment.objects.filter(
            pk=appointment_id, is_deleted=False, clinic_id__in=group_ids,
        ).first()
        if appointment is None:
            raise ValidationError({'appointment': 'Appointment not found.'})
        return appointment

    @action(detail=True, methods=['post'], url_path='assign-appointment')
    def assign_appointment(self, request, pk=None):
        package = self.get_object()
        appointment = self._appointment_from_request(request)
        package_service.assign_appointment(
            request.user, package, appointment,
            reason=(request.data.get('reason') or '').strip(), ip_address=_client_ip(request),
        )
        return Response(self._read(package.pk))

    @action(detail=True, methods=['post'], url_path='unassign-appointment')
    def unassign_appointment(self, request, pk=None):
        package = self.get_object()
        appointment = self._appointment_from_request(request)
        package_service.unassign_appointment(
            request.user, package, appointment,
            reason=(request.data.get('reason') or '').strip(), ip_address=_client_ip(request),
        )
        return Response(self._read(package.pk))

    def _create_from_template(self, request, data):
        """The server builds the package from the template; a name, price or services sent along are refused, not ignored."""
        sent = [field for field in ('title', 'price', 'items') if field in data]
        if sent:
            raise ValidationError({
                'template': 'A package made from a clinic package takes its name, price and services from it. '
                            'Leave those out, or make a custom package instead.',
            })
        return package_service.create_package_from_template(
            user=request.user,
            patient_id=data.get('patient'),
            template_id=data['template'],
            notes=data.get('notes', ''),
            ip_address=_client_ip(request),
        )

    def _read(self, pk):
        """Re-read with annotated balances so the response matches the list."""
        package = self.get_queryset().get(pk=pk)
        return PrivatePackageSessionSerializer(package, context=self.get_serializer_context()).data
