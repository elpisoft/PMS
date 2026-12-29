from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.billing.models import InvoiceItem, Payment
from apps.patients.models import (
    NO_SHOW_STATUSES,
    ClinicPackageSettings,
    PackageTemplate,
    PackageTemplateItem,
    PrivatePackageSession,
    PrivatePackageSessionAuditLog,
    PrivatePackageSessionItem,
    PrivatePackageSessionUsage,
)
from apps.patients.services import package_access
from apps.patients.services import package_payment_rules as payment_rules
from apps.patients.services import package_template_service


def _user_name(user) -> str | None:
    return user.get_full_name() if user else None


class PrivatePackageItemSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source='service.name', read_only=True)
    service_color = serializers.CharField(source='service.color_hex', read_only=True)
    used = serializers.SerializerMethodField()
    completed = serializers.SerializerMethodField()
    booked = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()

    class Meta:
        model = PrivatePackageSessionItem
        fields = ['id', 'service', 'service_name', 'service_color', 'quantity', 'used', 'completed', 'booked', 'remaining']

    def get_used(self, obj) -> int:
        """Sessions held: Completed plus booked. A booked session is held for its appointment but not yet deducted."""
        # `used_count` is annotated by package_service.with_balances for list screens.
        return obj.used_count if hasattr(obj, 'used_count') else obj.used

    def get_completed(self, obj) -> int:
        """Sessions deducted: appointments marked Completed, plus no-shows the clinic counts (client concern 8.D)."""
        return obj.completed_count if hasattr(obj, 'completed_count') else obj.completed

    def get_booked(self, obj) -> int:
        """Sessions held for appointments that are not marked Completed (or counted as a no-show) yet."""
        return self.get_used(obj) - self.get_completed(obj)

    def get_remaining(self, obj) -> int:
        return obj.quantity - self.get_used(obj)


class PrivatePackageSessionSerializer(serializers.ModelSerializer):
    """Read serializer. Balances are computed, never stored."""
    patient_name = serializers.CharField(source='patient.get_full_name', read_only=True)
    items = PrivatePackageItemSerializer(many=True, read_only=True)
    total_sessions = serializers.SerializerMethodField()
    used_sessions = serializers.SerializerMethodField()
    completed_sessions = serializers.SerializerMethodField()
    booked_sessions = serializers.SerializerMethodField()
    remaining_sessions = serializers.SerializerMethodField()
    invoice_number = serializers.CharField(source='invoice.invoice_number', read_only=True, default=None)
    invoice_status = serializers.CharField(source='invoice.status', read_only=True, default=None)
    invoice_total = serializers.DecimalField(
        source='invoice.total_amount', max_digits=10, decimal_places=2, read_only=True, default=None,
    )
    invoice_amount_paid = serializers.DecimalField(
        source='invoice.amount_paid', max_digits=10, decimal_places=2, read_only=True, default=None,
    )
    invoice_balance_due = serializers.DecimalField(
        source='invoice.balance_due', max_digits=10, decimal_places=2, read_only=True, default=None,
    )
    # The clinic package this one was made from (client concern 8.A). The package keeps its own copy of the name, price
    # and services, so this is only a pointer; it is empty for a custom package and after the template is removed.
    source_template_name = serializers.CharField(source='source_template.name', read_only=True, default=None)
    is_expired = serializers.SerializerMethodField()
    # Client concern 8.E. Two statuses, worked out separately and never stored: the payment status (from the invoice)
    # and the package status. `status` stays the stored value (Active, Completed or Cancelled) that the Edit window sets.
    payment_status = serializers.SerializerMethodField()
    package_status = serializers.SerializerMethodField()
    outstanding_amount = serializers.SerializerMethodField()
    refunded_amount = serializers.SerializerMethodField()
    payment_block_reason = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    modified_by_name = serializers.SerializerMethodField()
    # Client concern 8.F: whether this reply carries the package's money. False for a person who may not record payments,
    # and then none of package_access.PACKAGE_MONEY_FIELDS is in the reply at all.
    money_visible = serializers.SerializerMethodField()

    class Meta:
        model = PrivatePackageSession
        fields = [
            'id', 'patient', 'patient_name', 'clinic', 'title', 'price', 'notes', 'status', 'money_visible',
            'package_status', 'payment_status', 'outstanding_amount', 'refunded_amount', 'payment_block_reason',
            'items', 'total_sessions', 'used_sessions', 'completed_sessions', 'booked_sessions', 'remaining_sessions',
            'source_template', 'source_template_name', 'expires_on', 'is_expired',
            'source_case', 'invoice', 'invoice_number', 'invoice_status', 'invoice_total',
            'invoice_amount_paid', 'invoice_balance_due',
            'created_by', 'created_by_name', 'modified_by', 'modified_by_name',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # One child serializer renders a whole list, so these hold each package's money and each clinic's payment rule
        # once per request instead of once per field.
        self._figures_cache = {}
        self._policy_cache = {}

    def _shows_money(self) -> bool:
        """Closed unless the view said so: a serializer used without that context never leaks a price."""
        return bool(self.context.get('show_package_money', False))

    def get_money_visible(self, obj) -> bool:
        return self._shows_money()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self._shows_money():
            for field in package_access.PACKAGE_MONEY_FIELDS:
                data.pop(field, None)
        return data

    def _figures(self, obj) -> dict:
        if obj.pk not in self._figures_cache:
            # `refunded_total` is annotated by package_service.with_balances; without it the figure costs one query.
            self._figures_cache[obj.pk] = payment_rules.payment_figures(obj, refunded_total=getattr(obj, 'refunded_total', None))
        return self._figures_cache[obj.pk]

    def _policy(self, obj) -> str:
        if obj.clinic_id not in self._policy_cache:
            self._policy_cache[obj.clinic_id] = payment_rules.payment_policy_for(obj.clinic)
        return self._policy_cache[obj.clinic_id]

    def _block_reason(self, obj) -> str | None:
        return payment_rules.payment_block_reason(self._figures(obj)['payment_status'], self._policy(obj))

    def _items(self, obj):
        return list(obj.items.all())  # uses the prefetch when present

    def get_payment_status(self, obj) -> str:
        """UNPAID, PARTIALLY_PAID, PAID, or NO_CHARGE when there is nothing to pay."""
        return self._figures(obj)['payment_status']

    def get_outstanding_amount(self, obj) -> str:
        return f"{self._figures(obj)['outstanding']:.2f}"

    def get_refunded_amount(self, obj) -> str:
        return f"{self._figures(obj)['refunded']:.2f}"

    def get_package_status(self, obj) -> str:
        """PENDING, ACTIVE, COMPLETED, EXPIRED or CANCELLED. Expired, Pending and an automatic Completed are computed."""
        return payment_rules.package_status(
            obj.status, obj.expires_on, timezone.localdate(),
            self.get_total_sessions(obj), self.get_completed_sessions(obj),
            blocked_by_payment=self._block_reason(obj) is not None,
        )

    def get_payment_block_reason(self, obj) -> str | None:
        """Why the clinic's payment rule is holding this package back; set only while its package status is PENDING."""
        return self._block_reason(obj) if self.get_package_status(obj) == payment_rules.PENDING else None

    def get_total_sessions(self, obj) -> int:
        return sum(i.quantity for i in self._items(obj))

    def get_used_sessions(self, obj) -> int:
        item_ser = PrivatePackageItemSerializer()
        return sum(item_ser.get_used(i) for i in self._items(obj))

    def get_completed_sessions(self, obj) -> int:
        item_ser = PrivatePackageItemSerializer()
        return sum(item_ser.get_completed(i) for i in self._items(obj))

    def get_booked_sessions(self, obj) -> int:
        return self.get_used_sessions(obj) - self.get_completed_sessions(obj)

    def get_remaining_sessions(self, obj) -> int:
        return self.get_total_sessions(obj) - self.get_used_sessions(obj)

    def get_is_expired(self, obj) -> bool:
        return bool(obj.expires_on and obj.expires_on < timezone.localdate())

    def get_created_by_name(self, obj) -> str | None:
        return _user_name(obj.created_by)

    def get_modified_by_name(self, obj) -> str | None:
        return _user_name(obj.modified_by)


class PrivatePackageItemInputSerializer(serializers.Serializer):
    service = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class PrivatePackageWriteSerializer(serializers.Serializer):
    """
    Shape check only; the business rules (clinic scope, duplicates, quantity
    floor, invoice handling) live in services/package_service.py.
    """
    patient = serializers.IntegerField(required=False)
    # Add the package from a clinic package (template). Then the name, price and services come from it.
    template = serializers.IntegerField(required=False)
    title = serializers.CharField(required=False, allow_blank=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=PrivatePackageSession.STATUS_CHOICES, required=False)
    items = PrivatePackageItemInputSerializer(many=True, required=False)


class PrivatePackageAuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)

    class Meta:
        model = PrivatePackageSessionAuditLog
        fields = [
            'id', 'action', 'action_display', 'user', 'user_name',
            'appointment', 'changes', 'reason', 'created_at',
        ]

    def get_user_name(self, obj) -> str | None:
        return _user_name(obj.user)


class PrivatePackageUsedSessionSerializer(serializers.ModelSerializer):
    """
    One session in use: the appointment that holds it and the clinical case that appointment belongs to (client
    concern 8.B). The case is read from the appointment, so it is always the one the appointment shows now; the
    history keeps a copy of the case as it was when the appointment was added to the package.
    """
    service = serializers.IntegerField(source='item.service_id', read_only=True)
    service_name = serializers.CharField(source='item.service.name', read_only=True)
    service_color = serializers.CharField(source='item.service.color_hex', read_only=True)
    appointment_date = serializers.DateField(source='appointment.date', read_only=True)
    appointment_start_time = serializers.TimeField(source='appointment.start_time', read_only=True)
    appointment_status = serializers.CharField(source='appointment.status', read_only=True)
    appointment_status_display = serializers.CharField(source='appointment.get_status_display', read_only=True)
    practitioner_name = serializers.SerializerMethodField()
    case = serializers.SerializerMethodField()
    assigned_by_name = serializers.SerializerMethodField()
    assigned_at = serializers.DateTimeField(source='created_at', read_only=True)
    session_state = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = PrivatePackageSessionUsage
        fields = [
            'id', 'appointment', 'appointment_date', 'appointment_start_time',
            'appointment_status', 'appointment_status_display',
            'session_state', 'is_overdue',
            'service', 'service_name', 'service_color',
            'practitioner_name', 'case', 'assigned_by_name', 'assigned_at',
        ]
        read_only_fields = fields

    def get_session_state(self, obj) -> str:
        """
        COMPLETED (deducted), NO_SHOW (deducted because the clinic counts it) or BOOKED (held, not deducted yet). Only
        sessions that are held or deducted are listed, so a cancelled appointment or a returned no-show never appears.
        """
        status = obj.appointment.status
        if status == 'COMPLETED':
            return 'COMPLETED'
        return 'NO_SHOW' if status in NO_SHOW_STATUSES else 'BOOKED'

    def get_is_overdue(self, obj) -> bool:
        """A booked session whose appointment date has passed: it was never marked Completed or Cancelled, so it is still held."""
        return self.get_session_state(obj) == 'BOOKED' and obj.appointment.date < timezone.localdate()

    def get_practitioner_name(self, obj) -> str | None:
        practitioner = obj.appointment.practitioner
        return _user_name(practitioner.user) if practitioner and practitioner.user else None

    def get_case(self, obj) -> dict | None:
        case = obj.appointment.patient_case
        if case is None:
            return None
        return {'id': case.id, 'title': case.title, 'status': case.status, 'is_archived': case.is_archived}

    def get_assigned_by_name(self, obj) -> str | None:
        return _user_name(obj.created_by)


# ── Clinic packages (templates), client concern 8.A ──────────────────────────

class PackageTemplateItemSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source='service.name', read_only=True)
    service_color = serializers.CharField(source='service.color_hex', read_only=True)
    service_price = serializers.DecimalField(source='service.price', max_digits=10, decimal_places=2, read_only=True)
    is_available = serializers.SerializerMethodField()

    class Meta:
        model = PackageTemplateItem
        fields = ['id', 'service', 'service_name', 'service_color', 'service_price', 'quantity', 'is_available']

    def get_is_available(self, obj) -> bool:
        """False once the service was turned off or removed: the package cannot be given to a patient until it is fixed."""
        return obj.service.is_active and not obj.service.is_deleted


class PackageTemplateSerializer(serializers.ModelSerializer):
    """Read serializer. The totals are computed from the services, never stored."""
    items = PackageTemplateItemSerializer(many=True, read_only=True)
    total_sessions = serializers.SerializerMethodField()
    regular_total = serializers.SerializerMethodField()
    assigned_count = serializers.SerializerMethodField()
    unavailable_services = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    modified_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PackageTemplate
        fields = [
            'id', 'name', 'description', 'price', 'validity_days', 'is_active',
            'items', 'total_sessions', 'regular_total', 'assigned_count', 'unavailable_services',
            'created_by', 'created_by_name', 'modified_by', 'modified_by_name',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Client concern 8.G: "Practitioner: no prices". The people who keep the clinic packages, and anyone who may record
        # payments, see the price; everyone else gets the services and sessions without it (fail closed: no request, no
        # price). The price and the "regular total" (the same sessions at the individual service prices) go together.
        request = self.context.get('request')
        if not package_access.can_see_template_price(getattr(request, 'user', None)):
            for field in package_access.TEMPLATE_PRICE_FIELDS:
                data.pop(field, None)
        return data

    def _items(self, obj):
        return list(obj.items.all())  # uses the prefetch when present

    def get_total_sessions(self, obj) -> int:
        return sum(item.quantity for item in self._items(obj))

    def get_regular_total(self, obj) -> str:
        """What the same sessions would cost at the individual service prices, for comparison with the package price."""
        total = sum(item.service.price * item.quantity for item in self._items(obj))
        return f'{total:.2f}'

    def get_assigned_count(self, obj) -> int:
        """How many patient packages were made from this template (annotated for lists)."""
        count = getattr(obj, 'assigned_count', None)
        return count if count is not None else obj.packages.count()

    def get_unavailable_services(self, obj) -> list:
        return package_template_service.unavailable_service_names(obj)

    def get_created_by_name(self, obj) -> str | None:
        return _user_name(obj.created_by)

    def get_modified_by_name(self, obj) -> str | None:
        return _user_name(obj.modified_by)


class PackageTemplateItemInputSerializer(serializers.Serializer):
    service = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class PackageTemplateWriteSerializer(serializers.Serializer):
    """Shape check only; the rules (clinic scope, unique name, limits) live in services/package_template_service.py."""
    name = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    validity_days = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)
    items = PackageTemplateItemInputSerializer(many=True, required=False)


# ── The clinic's package rules, client concern 8.D ───────────────────────────

class ClinicPackageSettingsSerializer(serializers.ModelSerializer):
    """The clinic's package rules: what a no-show does (8.D) and whether a package not fully paid may be used (8.E). Read by every signed-in user, changed by an Owner or Branch Manager."""
    modified_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ClinicPackageSettings
        fields = ['no_show_policy', 'payment_policy', 'modified_by', 'modified_by_name', 'updated_at']
        read_only_fields = ['modified_by', 'modified_by_name', 'updated_at']

    def get_modified_by_name(self, obj) -> str | None:
        return _user_name(obj.modified_by)


# ── Money on a package, client concern 8.E ───────────────────────────────────

def _amount_field():
    return serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'),
        error_messages={'min_value': 'The amount must be more than zero.'},
    )


def _reason_field():
    return serializers.CharField(
        max_length=500, error_messages={'blank': 'A reason is required.', 'required': 'A reason is required.'},
    )


class PackagePaymentInputSerializer(serializers.Serializer):
    """Shape check for a payment on a package; the rules (balance due, invoice) live in package_payment_service."""
    amount = _amount_field()
    payment_method = serializers.ChoiceField(choices=Payment.PAYMENT_METHOD_CHOICES)
    payment_date = serializers.DateField(required=False)
    bank_name = serializers.ChoiceField(choices=Payment.BANK_CHOICES, required=False, allow_blank=True)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)


class PackageRefundInputSerializer(serializers.Serializer):
    """A refund: the money going back, why, and whether the package invoice also drops by the same amount (the default)."""
    amount = _amount_field()
    payment_method = serializers.ChoiceField(choices=Payment.PAYMENT_METHOD_CHOICES)
    payment_date = serializers.DateField(required=False)
    bank_name = serializers.ChoiceField(choices=Payment.BANK_CHOICES, required=False, allow_blank=True)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True)
    reason = _reason_field()
    lower_price = serializers.BooleanField(required=False, default=True)


class PackageAdjustmentInputSerializer(serializers.Serializer):
    """Lowering what is owed with no money moving: an amount and why."""
    amount = _amount_field()
    reason = _reason_field()


class PackageSessionAdjustInputSerializer(serializers.Serializer):
    """
    Adjust sessions (client concern 8.G): the whole list of services with their new quantities, and why. Shape check only;
    the floor (sessions already completed or booked) and the other rules live in package_service.adjust_sessions.
    """
    items = PrivatePackageItemInputSerializer(many=True, allow_empty=False)
    reason = _reason_field()


class PackagePaymentRowSerializer(serializers.ModelSerializer):
    """One row of the payment history: a payment, or a refund (a negative amount)."""
    kind = serializers.SerializerMethodField()
    method_display = serializers.CharField(source='get_payment_method_display', read_only=True)
    bank_display = serializers.CharField(source='get_bank_name_display', read_only=True)
    received_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            'id', 'receipt_number', 'payment_date', 'amount', 'kind', 'payment_method', 'method_display',
            'bank_name', 'bank_display', 'reference_number', 'notes', 'received_by_name', 'created_at',
        ]
        read_only_fields = fields

    def get_kind(self, obj) -> str:
        return 'REFUND' if obj.amount < 0 else 'PAYMENT'

    def get_received_by_name(self, obj) -> str | None:
        return _user_name(obj.received_by)


class PackageCreditLineSerializer(serializers.ModelSerializer):
    """A line that lowered the package price: a refund line or an adjustment. `amount` is negative."""
    amount = serializers.DecimalField(source='total', max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = InvoiceItem
        fields = ['id', 'description', 'amount', 'created_at']
        read_only_fields = fields

