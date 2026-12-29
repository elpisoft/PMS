from decimal import Decimal
from rest_framework import serializers
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic
from apps.common.clinic_scope import (
    clinic_customer_clinics, customer_appointments, customer_cases, customer_invoice_batches, customer_invoices,
    customer_patients, customer_users, limit_related_fields, user_customer_clinics,
)
from apps.patients.models import Patient
from .models import Invoice, InvoiceItem, InvoiceVersion, InvoiceAuditLog, Payment, Service, InvoiceBatch, AgeingDebtEntry


# S5 (SEC-33, 2026-12-08): every id a billing write refers to must belong to the caller's customer (main clinic and
# all its branches, inactive ones included: the R-30 boundary in apps.common.clinic_scope). Another customer's id is
# refused by the field like an unknown id, during validation and so before anything is saved. Reads are unchanged.
INVOICE_WRITE_SCOPES = {
    'clinic': user_customer_clinics,
    'patient': customer_patients,
    'appointment': customer_appointments,
    'patient_case': customer_cases,
    'bulk_batch': customer_invoice_batches,
    'created_by': customer_users,
    'modified_by': customer_users,
}
INVOICE_CREATE_SCOPES = {
    'clinic': user_customer_clinics,
    'patient': customer_patients,
    'appointment': customer_appointments,
}
PAYMENT_WRITE_SCOPES = {'invoice': customer_invoices, 'received_by': customer_users}
INVOICE_ITEM_WRITE_SCOPES = {'invoice': customer_invoices}
DEBT_WRITE_SCOPES = {
    'clinic': user_customer_clinics,
    'patient': customer_patients,
    'created_by': customer_users,
    'paid_by': customer_users,
}

PATIENT_MISMATCH = 'The appointment does not belong to this patient.'
CASE_MISMATCH = 'The selected case does not belong to this patient.'


def _check_invoice_links(attrs, instance=None):
    """The appointment and the case must belong to the invoice's patient (S5).

    Checked only when the request sends one of these fields, so an edit of other fields never fails on an older row."""
    if not any(name in attrs for name in ('patient', 'appointment', 'patient_case')):
        return
    patient = attrs.get('patient', getattr(instance, 'patient', None))
    appointment = attrs.get('appointment', getattr(instance, 'appointment', None))
    case = attrs.get('patient_case', getattr(instance, 'patient_case', None))
    if patient is None:
        return  # the view derives the patient from the appointment
    if appointment is not None and appointment.patient_id != patient.pk:
        raise serializers.ValidationError({'appointment': PATIENT_MISMATCH})
    if case is not None and case.patient_id != patient.pk:
        raise serializers.ValidationError({'patient_case': CASE_MISMATCH})


def _outstanding_invoices(invoice):
    """Unpackaged invoices with a balance for the invoice's patient, inside the invoice's own customer only."""
    return Invoice.objects.filter(
        patient_id=invoice.patient_id,
        clinic__in=clinic_customer_clinics(invoice.clinic),
        is_deleted=False,
        patient_case__isnull=True,
        balance_due__gt=0,
    ).exclude(pk=invoice.pk)


class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model            = InvoiceItem
        fields           = '__all__'
        read_only_fields = ['id', 'total', 'created_at', 'updated_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, INVOICE_ITEM_WRITE_SCOPES)


class InvoiceItemWriteSerializer(serializers.ModelSerializer):
    """Used when creating/updating line items inline with an invoice."""
    id = serializers.IntegerField(required=False)  # allow update of existing items

    class Meta:
        model  = InvoiceItem
        fields = ['id', 'description', 'quantity', 'unit_price', 'discount_percent', 'tax_percent', 'service_code']


class InvoiceSerializer(serializers.ModelSerializer):
    patient_name     = serializers.CharField(source='patient.get_full_name', read_only=True)
    patient_number   = serializers.CharField(source='patient.patient_number', read_only=True)
    patient_email    = serializers.CharField(source='patient.email', read_only=True)
    clinic_name      = serializers.CharField(source='clinic.name',            read_only=True)
    case_name        = serializers.CharField(source='patient_case.case_name', read_only=True)
    package_name     = serializers.CharField(source='patient_case.session_source', read_only=True)
    version_count    = serializers.IntegerField(source='versions.count', read_only=True)
    created_by_name  = serializers.SerializerMethodField()
    modified_by_name = serializers.SerializerMethodField()
    status_display   = serializers.CharField(source='get_status_display',     read_only=True)
    items            = InvoiceItemSerializer(many=True, read_only=True)
    payments         = serializers.SerializerMethodField()

    appointment_date              = serializers.DateField(source='appointment.date',                                         read_only=True, allow_null=True)
    appointment_start_time        = serializers.TimeField(source='appointment.start_time',                                   read_only=True, allow_null=True)
    appointment_practitioner_name = serializers.SerializerMethodField()
    appointment_service_name      = serializers.SerializerMethodField()
    
    previous_outstanding_balances = serializers.SerializerMethodField()
    patient_previous_outstanding_total = serializers.SerializerMethodField()

    # Not required in the request body — set by perform_create or passed explicitly
    clinic  = serializers.PrimaryKeyRelatedField(queryset=Clinic.objects.all(),      required=False)
    patient = serializers.PrimaryKeyRelatedField(queryset=Patient.objects.all(),     required=False)
    appointment = serializers.PrimaryKeyRelatedField(
        queryset=Appointment.objects.all(), required=False, allow_null=True,
    )

    # Optional inline items for creation
    inline_items = InvoiceItemWriteSerializer(many=True, required=False, write_only=True)
    is_package_invoice = serializers.SerializerMethodField()
    # Client concern 8.G: the invoice of a Private Package Session (not the older case "package billing" above). The
    # Invoices screen uses it to point the user to the package instead of offering to change what it may not change.
    is_private_package_invoice = serializers.SerializerMethodField()

    class Meta:
        model            = Invoice
        fields           = '__all__'
        read_only_fields = [
            'id', 'invoice_number', 'subtotal', 'total_amount',
            'amount_paid', 'balance_due', 'created_at', 'updated_at',
            'is_package_invoice', 'is_private_package_invoice', 'version_number',
        ]
        extra_kwargs = {
            'inline_items': {'write_only': True},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, INVOICE_WRITE_SCOPES)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        _check_invoice_links(attrs, self.instance)
        return attrs

    def get_is_package_invoice(self, obj) -> bool:
        return obj.patient_case_id is not None or getattr(obj, 'package_cases', obj.package_cases.all()).exists()

    def get_is_private_package_invoice(self, obj) -> bool:
        flag = getattr(obj, 'has_private_package', None)   # annotated by the invoice list, so a list costs no extra query
        if flag is not None:
            return bool(flag)
        from apps.patients.services import package_access
        return package_access.is_private_package_invoice(obj)

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.get_full_name() if obj.created_by else None

    def get_modified_by_name(self, obj) -> str | None:
        return obj.modified_by.get_full_name() if obj.modified_by else None

    def get_payments(self, obj):
        qs = obj.payments.all().order_by('-payment_date')
        return PaymentSerializer(qs, many=True).data

    def get_appointment_practitioner_name(self, obj) -> str | None:
        if obj.appointment and obj.appointment.practitioner:
            user = obj.appointment.practitioner.user
            return user.get_full_name() if user else None
        if obj.patient_case and obj.patient_case.primary_practitioner:
            user = obj.patient_case.primary_practitioner.user
            return user.get_full_name() if user else None
        return None

    def get_appointment_service_name(self, obj) -> str | None:
        if obj.appointment and obj.appointment.service:
            name = obj.appointment.service.name
            if obj.appointment.patient_case:
                name += f" : {obj.appointment.patient_case.title}"
            return name
        # fallback to legacy appointment_type display
        if obj.appointment:
            name = obj.appointment.get_appointment_type_display()
            if obj.appointment.patient_case:
                name += f" : {obj.appointment.patient_case.title}"
            return name
        if obj.patient_case:
            return f"Package: {obj.patient_case.title}"
        return None

    def get_previous_outstanding_balances(self, obj):
        if obj.patient_case_id is not None:
            return []

        qs = _outstanding_invoices(obj).order_by('invoice_date', 'created_at')

        return [
            {
                'invoice_number': inv.invoice_number,
                'invoice_date': inv.invoice_date.isoformat() if inv.invoice_date else None,
                'balance_due': str(inv.balance_due),
                'appointment_date': inv.appointment.date.isoformat() if inv.appointment and inv.appointment.date else None,
            }
            for inv in qs
        ]

    def get_patient_previous_outstanding_total(self, obj) -> str:
        if obj.patient_case_id is not None:
            return "0.00"

        qs = _outstanding_invoices(obj)
        total = sum((inv.balance_due for inv in qs), Decimal('0.00'))
        return str(total)


class InvoiceCreateSerializer(serializers.Serializer):
    """
    Simplified serializer for creating an individual invoice from an appointment.
    Used by the AppointmentView → "Generate Invoice" button.
    """
    appointment  = serializers.PrimaryKeyRelatedField(queryset=Appointment.objects.all())
    patient      = serializers.PrimaryKeyRelatedField(queryset=Patient.objects.all(), required=False)
    clinic       = serializers.PrimaryKeyRelatedField(queryset=Clinic.objects.all(), required=False)
    invoice_date = serializers.DateField()
    due_date     = serializers.DateField(required=False, allow_null=True)
    notes        = serializers.CharField(required=False, allow_blank=True, default='')
    account_notes = serializers.CharField(required=False, allow_blank=True, default='')

    # Optional line items to add immediately
    items = InvoiceItemWriteSerializer(many=True, required=False, default=list)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # S5: another customer's appointment, patient or clinic fails here, in the field, before validate_appointment
        # could name an invoice number of that customer.
        limit_related_fields(self, INVOICE_CREATE_SCOPES)

    def validate_appointment(self, value):
        """Check appointment doesn't already have a non-deleted invoice."""
        qs = Invoice.objects.filter(appointment=value, is_deleted=False)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        existing = qs.first()
        if existing:
            request = self.context.get('request')
            if existing.clinic_id in set(user_customer_clinics(getattr(request, 'user', None)).values_list('pk', flat=True)):
                raise serializers.ValidationError(
                    f"Appointment already has invoice {existing.invoice_number}. "
                    f"Delete it first or edit the existing one."
                )
            # An invoice of another customer on this appointment (possible only for rows written before S5): refuse
            # without naming it.
            raise serializers.ValidationError("Appointment already has an invoice.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        patient = attrs.get('patient')
        if patient is not None and attrs['appointment'].patient_id != patient.pk:
            raise serializers.ValidationError({'appointment': PATIENT_MISMATCH})
        return attrs


class InvoiceVersionSerializer(serializers.ModelSerializer):
    """Read-only serializer for a single invoice version snapshot."""
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model  = InvoiceVersion
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.get_full_name() if obj.created_by else None


class InvoiceCreateVersionSerializer(serializers.Serializer):
    """Payload for creating a new invoice version (edit action)."""
    invoice_date     = serializers.DateField(required=False)
    due_date         = serializers.DateField(required=False, allow_null=True)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False)
    tax_percent      = serializers.DecimalField(max_digits=5, decimal_places=2, required=False)
    notes            = serializers.CharField(required=False, allow_blank=True)
    account_notes    = serializers.CharField(required=False, allow_blank=True)
    terms_conditions = serializers.CharField(required=False, allow_blank=True)
    philhealth_coverage = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    hmo_coverage        = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    items = InvoiceItemWriteSerializer(many=True, required=False)


class InvoiceAuditLogSerializer(serializers.ModelSerializer):
    """Read-only serializer for invoice audit trail."""
    user_name = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)

    class Meta:
        model  = InvoiceAuditLog
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_user_name(self, obj) -> str | None:
        return obj.user.get_full_name() if obj.user else None


class PaymentSerializer(serializers.ModelSerializer):
    invoice_number   = serializers.CharField(source='invoice.invoice_number', read_only=True)

    received_by_name = serializers.SerializerMethodField()

    class Meta:
        model            = Payment
        fields           = '__all__'
        read_only_fields = ['id', 'receipt_number', 'created_at', 'updated_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, PAYMENT_WRITE_SCOPES)

    def get_received_by_name(self, obj) -> str | None:
        return obj.received_by.get_full_name() if obj.received_by else None


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model            = Service
        fields           = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']


class InvoiceBatchSerializer(serializers.ModelSerializer):
    clinic_name     = serializers.CharField(source='clinic.name',        read_only=True)
    created_by_name = serializers.SerializerMethodField()
    status_display  = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model            = InvoiceBatch
        fields           = '__all__'
        read_only_fields = ['id', 'batch_number', 'created_at']

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.get_full_name() if obj.created_by else None


class BulkInvoiceRequestSerializer(serializers.Serializer):
    date_from        = serializers.DateField()
    date_to          = serializers.DateField()
    clinic_ids       = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)
    status_filter    = serializers.ListField(child=serializers.CharField(),    required=False, default=lambda: ['COMPLETED'])
    invoice_date     = serializers.DateField(required=False, allow_null=True)
    due_date         = serializers.DateField(required=False, allow_null=True)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, default=0)
    tax_percent      = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, default=0)
    skip_existing    = serializers.BooleanField(default=True)
    dry_run          = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if attrs['date_from'] > attrs['date_to']:
            raise serializers.ValidationError({'date_to': 'date_to must be on or after date_from.'})

        allowed = ['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS', 'COMPLETED']
        for s in attrs.get('status_filter', []):
            if s not in allowed:
                raise serializers.ValidationError(
                    {'status_filter': f"'{s}' is not a valid appointment status."}
                )
        return attrs


# ── Print Appointments ────────────────────────────────────────────────────────

class AppointmentPrintSerializer(serializers.ModelSerializer):
    """Flat, print-ready serializer for the Print Appointments feature."""

    patient_name     = serializers.CharField(source='patient.get_full_name',  read_only=True)
    patient_number   = serializers.CharField(source='patient.patient_number', read_only=True)
    practitioner_name = serializers.SerializerMethodField()
    clinic_name      = serializers.CharField(source='clinic.name',            read_only=True)
    location_name    = serializers.SerializerMethodField()
    status_display   = serializers.CharField(source='get_status_display',     read_only=True)
    appointment_type_display = serializers.CharField(
        source='get_appointment_type_display', read_only=True,
    )
    has_invoice      = serializers.SerializerMethodField()

    class Meta:
        model  = Appointment
        fields = [
            'id',
            'date', 'start_time', 'end_time', 'duration_minutes',
            'status', 'status_display',
            'appointment_type', 'appointment_type_display',
            'patient_id', 'patient_name', 'patient_number',
            'practitioner_id', 'practitioner_name',
            'clinic_id', 'clinic_name',
            'location_name',
            'chief_complaint',
            'has_invoice',
        ]

    def get_practitioner_name(self, obj) -> str:
        if obj.practitioner and obj.practitioner.user:
            return obj.practitioner.user.get_full_name()
        return 'Unassigned'

    def get_location_name(self, obj) -> str:
        return obj.location.name if obj.location else ''

    def get_has_invoice(self, obj) -> bool:
        return obj.billing_invoices.filter(is_deleted=False).exists()


class AgeingDebtEntrySerializer(serializers.ModelSerializer):
    patient_name   = serializers.CharField(source='patient.get_full_name', read_only=True)
    patient_number = serializers.CharField(source='patient.patient_number', read_only=True)
    clinic_name    = serializers.CharField(source='clinic.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    paid_by_name   = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    bucket_display = serializers.CharField(source='get_bucket_display', read_only=True)

    class Meta:
        model            = AgeingDebtEntry
        fields           = '__all__'
        read_only_fields = ['id', 'balance_due', 'bucket', 'created_at', 'updated_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, DEBT_WRITE_SCOPES)

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.get_full_name() if obj.created_by else None

    def get_paid_by_name(self, obj) -> str | None:
        return obj.paid_by.get_full_name() if obj.paid_by else None


class AgeingDebtEntryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = AgeingDebtEntry
        fields = [
            'patient', 'invoice_number', 'invoice_date', 'due_date',
            'total_amount', 'category', 'notes',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, DEBT_WRITE_SCOPES)   # imported by the views but unused today; scoped all the same

    def validate_total_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Total amount must be greater than zero.")
        return value


class AgeingDebtPaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))