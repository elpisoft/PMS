from django.db.models import Q
from rest_framework import serializers
from .models import Appointment, PractitionerSchedule, AppointmentReminder, BlockAppointment, CalendarNote
from apps.clinics.services.models import Service
from apps.accounts.models import User
from apps.patients.models import PatientCase
from apps.patients.services.package_session_rules import appointment_session_key
from apps.common.clinic_scope import (
    limit_related_fields, user_customer_clinics, customer_patients, customer_cases,
    customer_practitioners, customer_services, customer_locations, customer_users,
)


# R-30 (SEC-27, 2026-12-08): the writable related fields of the Diary serializers accept only ids of the caller's
# own customer (main clinic and its branches). Another customer's id gets the same "does not exist" error as an
# unknown id, during validation, so nothing is saved and no email or calendar event is sent. Branch rules inside the
# family (validate_diary_branch, _check_diary_write_branch, block_permissions) are separate and unchanged.
APPOINTMENT_WRITE_SCOPES = {
    'clinic': user_customer_clinics,
    'patient': customer_patients,
    'patient_case': customer_cases,
    'practitioner': customer_practitioners,
    'service': customer_services,
    'location': customer_locations,
    'created_by': customer_users,
    'updated_by': customer_users,
    'cancelled_by': customer_users,
}


BLOCK_WRITE_SCOPES = {
    'clinic': user_customer_clinics,
    'practitioner': customer_practitioners,
    'location': customer_locations,
    'created_by': customer_users,
    'modified_by': customer_users,
    'visible_to_user_ids': customer_users,
}


def _check_case_matches_patient(case, patient):
    """A case can only be attached to an appointment of its own patient."""
    if case is not None and patient is not None and case.patient_id != patient.id:
        raise serializers.ValidationError(
            {'patient_case': 'The selected case does not belong to the selected patient.'}
        )


class AppointmentPageLookups:
    """
    P2b (F-12, 2026-12-08): the values that AppointmentSerializer used to look up with one query per row, computed once
    for all rows serialized together (a list page, the Diary calendar, arrivals). Each lookup runs on first use only,
    and with exactly the rules of the per-row code it replaces, so the serialized values are identical:
      - case_session_number: position in Appointment.objects.filter(patient_case_id=…).order_by('date', 'start_time',
        'id') (all of the case's appointments, as before);
      - is_covered_by_package: a SessionConsumptionLog with action='USED' exists for the appointment;
      - package_invoices_count: distinct appointments of a PACKAGE case with a non-deleted invoice.
    The ids come from rows the view has already scoped, so no lookup can reach another customer's data.
    """

    def __init__(self, appointments):
        self.appointments = appointments
        self._numbers = self._used = self._package_counts = None

    def session_number(self, obj):
        if self._numbers is None:
            case_ids = {a.patient_case_id for a in self.appointments if a.patient_case_id}
            numbers = {}
            if case_ids:
                current, position = None, 0
                rows = (Appointment.objects.filter(patient_case_id__in=case_ids)
                        .order_by('patient_case_id', 'date', 'start_time', 'id')
                        .values_list('id', 'patient_case_id'))
                for appointment_id, case_id in rows:
                    if case_id != current:
                        current, position = case_id, 0
                    position += 1
                    numbers[appointment_id] = position
            self._numbers = numbers
        return self._numbers.get(obj.id)

    def is_used(self, obj):
        if self._used is None:
            from apps.patients.models import SessionConsumptionLog
            ids = [a.id for a in self.appointments]
            self._used = set(
                SessionConsumptionLog.objects.filter(appointment_id__in=ids, action='USED')
                .values_list('appointment_id', flat=True)
            ) if ids else set()
        return obj.id in self._used

    def package_invoices_count(self, obj):
        if self._package_counts is None:
            from django.db.models import Count
            case_ids = {a.patient_case_id for a in self.appointments
                        if a.patient_case_id and a.patient_case.session_source == 'PACKAGE'}
            counts = {}
            if case_ids:
                rows = (Appointment.objects
                        .filter(patient_case_id__in=case_ids, billing_invoices__isnull=False,
                                billing_invoices__is_deleted=False)
                        .values('patient_case_id').annotate(n=Count('id', distinct=True)).order_by())
                counts = {row['patient_case_id']: row['n'] for row in rows}
            self._package_counts = counts
        return self._package_counts.get(obj.patient_case_id, 0)


class AppointmentListSerializer(serializers.ListSerializer):
    """many=True for AppointmentSerializer and its subclasses: one AppointmentPageLookups for all the rows."""

    def to_representation(self, data):
        from django.db.models.manager import BaseManager
        items = list(data.all() if isinstance(data, BaseManager) else data)
        self.child._page_lookups = AppointmentPageLookups(items)
        try:
            return [self.child.to_representation(item) for item in items]
        finally:
            self.child._page_lookups = None


class AppointmentSerializer(serializers.ModelSerializer):
    patient_name      = serializers.CharField(source='patient.get_full_name', read_only=True)
    practitioner_name = serializers.CharField(source='practitioner.user.get_full_name', read_only=True, allow_null=True)
    practitioner_avatar = serializers.SerializerMethodField()
    location_name     = serializers.CharField(source='location.name', read_only=True, allow_null=True)
    created_by_name   = serializers.CharField(source='created_by.get_full_name', read_only=True, allow_null=True)
    updated_by_name   = serializers.CharField(source='updated_by.get_full_name', read_only=True, allow_null=True)

    service_name     = serializers.CharField(source='service.name',             read_only=True, allow_null=True)
    service_color    = serializers.CharField(source='service.color_hex',        read_only=True, allow_null=True)
    service_duration = serializers.IntegerField(source='service.duration_minutes', read_only=True, allow_null=True)

    # ── Expose the branch_id consistently ────────────────────────────────────
    branch_id = serializers.SerializerMethodField()
    clinic_name = serializers.CharField(source='clinic.name', read_only=True, allow_null=True)

    # Include arrival_status and arrival_time in the response
    arrival_status = serializers.CharField(read_only=True)
    arrival_time   = serializers.DateTimeField(read_only=True)

    # ── Patient reminder response tracking ──────────────────────────────────
    is_responded   = serializers.BooleanField(read_only=True)
    response_value = serializers.CharField(read_only=True)

    # ── DNA follow-up tracking ────────────────────────────────────────────────
    dna_followup_sent    = serializers.BooleanField(read_only=True)
    dna_followup_sent_at = serializers.DateTimeField(read_only=True, allow_null=True)

    # ── Has invoice ───────────────────────────────────────────────────────────
    has_invoice = serializers.SerializerMethodField()
    is_covered_by_package = serializers.SerializerMethodField()
    package_invoice_id = serializers.SerializerMethodField()
    private_package_id = serializers.SerializerMethodField()
    private_package_title = serializers.SerializerMethodField()
    private_package_session_state = serializers.SerializerMethodField()
    
    patient_case = serializers.PrimaryKeyRelatedField(
        queryset=PatientCase.objects.all(), required=False, allow_null=True
    )
    patient_case_title = serializers.CharField(source='patient_case.title', read_only=True)
    patient_case_payer = serializers.CharField(source='patient_case.payer', read_only=True)
    is_rebook = serializers.BooleanField(write_only=True, required=False, default=False)
    case_remaining_sessions = serializers.SerializerMethodField()
    case_is_unlimited = serializers.SerializerMethodField()
    case_session_number = serializers.SerializerMethodField()
    case_approved_sessions = serializers.SerializerMethodField()
    effective_session_limit = serializers.SerializerMethodField()
    session_limit_source = serializers.SerializerMethodField()
    session_display = serializers.SerializerMethodField()
    # Information-only notice (client concern 8.C): this client was created by an online booking and may already exist.
    patient_duplicate_notice = serializers.SerializerMethodField()

    class Meta:
        model  = Appointment
        list_serializer_class = AppointmentListSerializer   # P2b: page-level lookups for many=True
        fields = [
            'id', 'clinic', 'clinic_name', 'branch_id', 'patient', 'patient_name', 'patient_duplicate_notice',
            'practitioner', 'practitioner_name', 'practitioner_avatar',
            'location', 'location_name',
            'service', 'service_name', 'service_color', 'service_duration',
            'appointment_type', 'patient_case', 'patient_case_title', 'patient_case_payer', 'case_remaining_sessions', 'case_is_unlimited', 'package_invoices_count', 'case_session_number', 'case_approved_sessions',
            'effective_session_limit', 'session_limit_source', 'session_display',
            'status', 'arrival_status', 'arrival_time',
            'date', 'start_time', 'end_time', 'duration_minutes',
            'chief_complaint', 'notes', 'patient_notes',
            'reminder_sent', 'reminder_sent_at', 'has_invoice', 'is_covered_by_package', 'package_invoice_id',
            'private_package_id', 'private_package_title', 'private_package_session_state',
            'confirmation_sent', 'confirmation_sent_at', 'confirmation_status',
            'patient_reply', 'patient_reply_at', 'is_responded', 'response_value',
            'dna_followup_sent', 'dna_followup_sent_at',
            'is_rebook',
            'created_by', 'created_by_name',
            'updated_by', 'updated_by_name',
            'cancelled_by', 'cancellation_reason', 'cancelled_at',
            'booking_source',
            'service_overridden',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'branch_id', 'clinic_name', 'patient_name', 'patient_duplicate_notice', 'practitioner_name', 'practitioner_avatar', 'location_name',
            'service_name', 'service_color', 'service_duration',
            'created_by_name', 'updated_by_name', 'has_invoice', 'is_covered_by_package', 'package_invoice_id',
            'private_package_id', 'private_package_title', 'private_package_session_state',
            'patient_case_title', 'patient_case_payer',
            'case_remaining_sessions', 'case_is_unlimited', 'package_invoices_count', 'case_session_number', 'case_approved_sessions',
            'effective_session_limit', 'session_limit_source', 'session_display',
            'is_responded', 'response_value',
            'created_at', 'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, APPOINTMENT_WRITE_SCOPES)

    def _lookups(self):
        """The page-level lookups when serialized with many=True (P2b); None for a single appointment."""
        return getattr(self, '_page_lookups', None)

    def get_patient_duplicate_notice(self, obj):
        """None for almost every appointment: the client row already loaded says whether it is flagged (no query)."""
        patient = obj.patient
        if patient is None or not patient.possible_duplicate_of_id:
            return None
        from apps.patients.services.duplicate_notice import possible_duplicate_notice
        request = self.context.get('request')
        return possible_duplicate_notice(patient, getattr(request, 'user', None))

    def get_is_covered_by_package(self, obj) -> bool:
        """Check if this appointment is covered by a pre-approved session or legacy package."""
        if obj.patient_case_id and obj.patient_case.session_source == 'PACKAGE':
            return True
        lookups = self._lookups()
        if lookups is not None:
            return lookups.is_used(obj)
        return obj.session_logs.filter(action='USED').exists()
        
    def _private_package(self, obj):
        # Reverse one-to-one: missing row raises an AttributeError subclass, so getattr's default applies.
        usage = getattr(obj, 'private_package_usage', None)
        return usage.item.package if usage else None

    def get_private_package_id(self, obj) -> int | None:
        package = self._private_package(obj)
        return package.id if package else None

    def get_private_package_title(self, obj) -> str | None:
        package = self._private_package(obj)
        return package.title if package else None

    def get_private_package_session_state(self, obj) -> str | None:
        """
        What the appointment's package session is doing (client concern 8.D): BOOKED (held, not deducted), COMPLETED
        (deducted), NO_SHOW_USED, NO_SHOW_RETURNED or CANCELLED. None when the appointment is not in a package.
        """
        return appointment_session_key(obj, getattr(obj, 'private_package_usage', None))

    def get_package_invoice_id(self, obj) -> int | None:
        if obj.patient_case_id and obj.patient_case.session_source == 'PACKAGE':
            return obj.patient_case.package_invoice_id
        return None
        
    package_invoices_count = serializers.SerializerMethodField()
    def get_package_invoices_count(self, obj) -> int:
        if obj.patient_case_id and obj.patient_case.session_source == 'PACKAGE':
            lookups = self._lookups()
            if lookups is not None:
                return lookups.package_invoices_count(obj)
            return obj.patient_case.case_appointments.filter(billing_invoices__isnull=False, billing_invoices__is_deleted=False).distinct().count()
        return 0

    def get_has_invoice(self, obj) -> bool:
        """Check if this appointment has a non-deleted invoice.
        Uses _active_invoices prefetch when available to avoid N+1 queries.
        """
        active_invoices = getattr(obj, '_active_invoices', None)
        active_versions = getattr(obj, '_invoice_versions', None)
        
        has_direct = False
        if active_invoices is not None:
            has_direct = len(active_invoices) > 0
        else:
            has_direct = obj.billing_invoices.filter(is_deleted=False).exists()
            
        has_version = False
        if active_versions is not None:
            has_version = len(active_versions) > 0
        else:
            from apps.billing.models import InvoiceVersion
            has_version = InvoiceVersion.objects.filter(appointment=obj, invoice__is_deleted=False).exists()
            
        return has_direct or has_version

    def get_case_session_number(self, obj) -> int | None:
        if obj.patient_case_id:
            if hasattr(obj.patient_case, '_ordered_case_appointments'):
                for i, apt in enumerate(obj.patient_case._ordered_case_appointments):
                    if apt.id == obj.id:
                        return i + 1

            lookups = self._lookups()
            if lookups is not None:
                return lookups.session_number(obj)

            from apps.appointments.models import Appointment
            appointments = list(Appointment.objects.filter(patient_case_id=obj.patient_case_id).order_by('date', 'start_time', 'id').values_list('id', flat=True))
            try:
                return appointments.index(obj.id) + 1
            except ValueError:
                return None
        return None

    def _get_session_stats(self, obj):
        if not hasattr(obj, '_cached_session_stats'):
            if obj.patient_case_id:
                from apps.patients.services.session_engine import SessionEngine
                obj._cached_session_stats = SessionEngine.get_session_stats(obj.patient_case, service=obj.service)
            else:
                obj._cached_session_stats = {}
        return obj._cached_session_stats

    # ── Retired: Case session limits ──────────────────────────────────────────
    # Session limits on Cases were retired (prepaid sessions now live in Private
    # Package Sessions). These fields keep their names so existing clients do not
    # break, but they no longer carry a limit. `session_limit_source` is kept
    # because the legacy package-Case invoice screen still reads it.
    def get_case_approved_sessions(self, obj) -> int | None:
        return None

    def get_effective_session_limit(self, obj) -> int | None:
        return None

    def get_session_limit_source(self, obj) -> str | None:
        return self._get_session_stats(obj).get('allocation_source')

    def get_case_remaining_sessions(self, obj) -> int | None:
        return None

    def get_case_is_unlimited(self, obj) -> bool:
        return False

    def get_session_display(self, obj) -> str | None:
        return None

    def get_practitioner_avatar(self, obj) -> str | None:
        """Get practitioner avatar URL from user model with full absolute URL."""
        if obj.practitioner and obj.practitioner.user:
            user = obj.practitioner.user
            avatar = getattr(user, 'avatar', None)
            if avatar:
                request = self.context.get('request')
                if request:
                    if hasattr(avatar, 'url'):
                        return request.build_absolute_uri(avatar.url)
                    return str(avatar)
        return None

    def get_branch_id(self, obj) -> int | None:
        """
        Canonical branch_id for this appointment.
        Priority: appointment's clinic_id → practitioner's clinic_branch_id
        """
        if obj.clinic_id:
            return obj.clinic_id
        if obj.practitioner:
            branch_id = getattr(obj.practitioner.user, 'clinic_branch_id', None)
            if branch_id:
                return branch_id
        return None

    def validate(self, data):
        practitioner = data.get('practitioner') or (self.instance.practitioner if self.instance else None)
        service      = data.get('service')      or (self.instance.service      if self.instance else None)

        # ── Auto-set clinic from practitioner's branch only if clinic not explicitly provided ──
        if practitioner and not data.get('clinic') and not (self.instance and self.instance.clinic):
            branch_id = getattr(practitioner.user, 'clinic_branch_id', None)
            if branch_id:
                # R-30: only a clinic of the caller's own customer can be filled in.
                request = self.context.get('request')
                auto_clinic = user_customer_clinics(getattr(request, 'user', None)).filter(pk=branch_id).first()
                if auto_clinic is not None:
                    data['clinic'] = auto_clinic

        # Auto-fill duration from service: on create, or when the update changes the service.
        # Superseded (2026-12-09): it also ran on every update, which made every PATCH (a note, a status) re-run the
        # hours and overlap checks as if the appointment were being rebooked, and blocked edits of existing records.
        if service and 'duration_minutes' not in data and (self.instance is None or 'service' in data):
            data['duration_minutes'] = service.duration_minutes

        # Validate service belongs to the same clinic group
        request = self.context.get('request')
        if service and request:
            clinic = data.get('clinic') or (self.instance.clinic if self.instance else None)
            if clinic:
                from apps.clinics.models import Clinic as ClinicModel
                main = clinic.main_clinic
                all_branch_ids = list(
                    ClinicModel.objects.filter(
                        Q(id=main.id) | Q(parent_clinic=main)
                    ).values_list('id', flat=True)
                )
                if service.clinic_id not in all_branch_ids:
                    raise serializers.ValidationError(
                        {'service': 'This service does not belong to your clinic.'}
                    )

        # Disallow booking new appointments with legacy package services
        if self.instance is None and service and getattr(service, 'is_package', False):
            raise serializers.ValidationError(
                {'service': 'Package services cannot be booked for new appointments. Please select an actual clinic service.'}
            )

        # Enforce case assignment for new internal appointments
        if self.instance is None:
            # Check if this serializer is being used in a context that requires a case.
            # Online booking creates PortalBooking directly, so this serializer is mainly for internal creation.
            patient_case = data.get('patient_case')
            is_rebook = data.get('is_rebook', False)
            if not patient_case and not is_rebook:
                raise serializers.ValidationError({"patient_case": "A case must be selected when creating an appointment."})
            
            patient = data.get('patient')
            if patient and patient_case and patient_case.patient_id != patient.id:
                raise serializers.ValidationError({"patient_case": "The selected case does not belong to the selected patient."})
        elif 'patient' in data or 'patient_case' in data:
            # R-30: an update that changes the patient or the case keeps the pair consistent, so a case can never be
            # moved onto another patient's appointment (or keep pointing at the old patient after a patient change).
            _check_case_matches_patient(
                data.get('patient_case') if 'patient_case' in data else self.instance.patient_case,
                data.get('patient') if 'patient' in data else self.instance.patient,
            )

        # ── O-4 (2026-12-09): new bookings refuse archived clients and inactive practitioners ─────────
        # On an update only a change to another client or practitioner is checked, so existing appointments of an
        # archived client or a former practitioner can still be opened, edited, moved, cancelled or completed.
        from apps.appointments.availability_service import new_booking_party_errors
        new_patient = data.get('patient') if (self.instance is None or (
            'patient' in data and data.get('patient') is not None and data['patient'].pk != self.instance.patient_id)) else None
        new_practitioner = data.get('practitioner') if (self.instance is None or (
            'practitioner' in data and data.get('practitioner') is not None
            and data['practitioner'].pk != self.instance.practitioner_id)) else None
        party_errors = new_booking_party_errors(new_patient, new_practitioner)
        if party_errors:
            raise serializers.ValidationError(party_errors)

        # ── Practitioner Availability & Duty End Time Validation ──────────────
        appt_date = data.get('date') or (self.instance.date if self.instance else None)
        start_time = data.get('start_time') or (self.instance.start_time if self.instance else None)
        end_time = data.get('end_time') or (self.instance.end_time if self.instance else None)
        duration = data.get('duration_minutes') or (self.instance.duration_minutes if self.instance else None)

        if not duration and start_time and end_time:
            duration = (end_time.hour * 60 + end_time.minute) - (start_time.hour * 60 + start_time.minute)

        is_timing_set = (
            self.instance is None
            or 'date' in data
            or 'start_time' in data
            or 'end_time' in data
            or 'practitioner' in data
            or 'service' in data
            or 'duration_minutes' in data
            or 'clinic' in data   # a move to another branch is a reschedule there (O-1: assignment and hours)
        )

        if is_timing_set and appt_date and start_time and duration:
            from apps.appointments.availability_service import is_appointment_within_availability
            target_clinic = data.get('clinic') or (self.instance.clinic if self.instance else None)
            is_valid_avail, avail_reason = is_appointment_within_availability(
                practitioner, appt_date, start_time, duration, branch=target_clinic
            )
            if not is_valid_avail:
                raise serializers.ValidationError({
                    'start_time': avail_reason
                })

        # ── Conflict Detection ───────────────────────────────────────────────
        if is_timing_set and practitioner and appt_date and start_time and end_time:
            overlapping = Appointment.objects.filter(
                practitioner=practitioner,
                date=appt_date,
                status__in=['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS'],
                is_deleted=False,
            )
            if self.instance:
                overlapping = overlapping.exclude(pk=self.instance.pk)
            for apt in overlapping:
                if start_time < apt.end_time and end_time > apt.start_time:
                    raise serializers.ValidationError({
                        'start_time': 'This appointment overlaps with an existing appointment for this practitioner.'
                    })

        return data

    def create(self, validated_data):
        is_rebook = validated_data.pop('is_rebook', False)
        instance = super().create(validated_data)
        instance._is_rebook = is_rebook
        return instance


class AppointmentCalendarSerializer(AppointmentSerializer):
    """
    P2a/P2b (2026-12-08): the read-only Diary grid row (GET /api/appointments/calendar/). Only the fields the grid,
    hover card, badges, reminder dot, drag, resize, rebook and conflict checks read (field audit in the P2 proposal);
    the same definitions as AppointmentSerializer, so each value is identical. The Diary loads the full record
    (GET /api/appointments/<id>/) when an appointment is opened. Live socket events still carry the full record.
    """

    class Meta(AppointmentSerializer.Meta):
        list_serializer_class = AppointmentListSerializer
        fields = [
            'id', 'clinic', 'branch_id', 'patient', 'patient_name', 'patient_case',
            'practitioner', 'practitioner_name', 'service', 'service_name', 'service_color', 'location_name',
            'appointment_type', 'status', 'arrival_status', 'arrival_time',
            'date', 'start_time', 'end_time', 'duration_minutes',
            'chief_complaint', 'notes', 'patient_notes',
            'has_invoice', 'booking_source', 'service_overridden',
            'reminder_sent', 'confirmation_sent', 'confirmation_status',
            'patient_reply', 'patient_reply_at', 'is_responded', 'response_value',
            'created_by', 'created_by_name', 'updated_by_name', 'created_at', 'updated_at',
        ]
        read_only_fields = fields


class ArrivalSerializer(AppointmentSerializer):
    """P2d (F-35, 2026-12-08): the Diary arrivals panel (GET /api/appointments/today-arrivals/)."""

    class Meta(AppointmentSerializer.Meta):
        list_serializer_class = AppointmentListSerializer
        fields = [
            'id', 'clinic', 'branch_id', 'date', 'start_time', 'end_time', 'status',
            'arrival_status', 'arrival_time',
            'patient', 'patient_name', 'practitioner', 'practitioner_name', 'service_name', 'service_color',
        ]
        read_only_fields = fields


# ── NEW: Restricted edit serializer ──────────────────────────────────────────
class AppointmentEditSerializer(serializers.ModelSerializer):
    """
    Allows editing only the permitted fields on an existing appointment.
    updated_by is set in the view, not from the request body.

    Writable: practitioner, service, chief_complaint, notes,
              patient_notes, arrival_status.
    Read-only extras returned in response: service_name, service_color,
    service_duration, practitioner_name, updated_by_name, updated_at.
    """
    practitioner_name = serializers.SerializerMethodField(read_only=True)
    updated_by_name   = serializers.SerializerMethodField(read_only=True)
    updated_at        = serializers.DateTimeField(read_only=True)

    # ── Service read-only derived fields (returned after save) ─────────────
    service_name     = serializers.CharField(
        source='service.name', read_only=True, allow_null=True
    )
    service_color    = serializers.CharField(
        source='service.color_hex', read_only=True, allow_null=True
    )
    service_duration = serializers.IntegerField(
        source='service.duration_minutes', read_only=True, allow_null=True
    )

    class Meta:
        model  = Appointment
        fields = [
            'id',
            # ── writable ──────────────────────────────────────────────────
            'practitioner',
            'service',
            'patient_case',
            'chief_complaint',
            'notes',
            'patient_notes',
            'arrival_status',
            # ── read-only derived ─────────────────────────────────────────
            'practitioner_name',
            'service_name',
            'service_color',
            'service_duration',
            'service_overridden',
            'updated_by',
            'updated_by_name',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'practitioner_name',
            'service_name',
            'service_color',
            'service_duration',
            'service_overridden',
            'updated_by',
            'updated_by_name',
            'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, APPOINTMENT_WRITE_SCOPES)   # R-30; the edit view passes the request

    def validate(self, data):
        if 'patient_case' in data and self.instance is not None:
            _check_case_matches_patient(data['patient_case'], self.instance.patient)   # R-30
        new_practitioner = data.get('practitioner')
        if self.instance is not None and new_practitioner is not None \
                and new_practitioner.pk != self.instance.practitioner_id:
            self._check_new_practitioner(new_practitioner)
        return data

    def _check_new_practitioner(self, practitioner):
        """
        O-1 and O-4 (2026-12-09): assigning another practitioner from the appointment's edit panel gets the checks a
        booking gets. The practitioner must be active, assigned to the appointment's branch, working there at the
        appointment's time, and free. Superseded (2026-12-09): /edit/ changed the practitioner with no check.
        """
        from apps.appointments.availability_service import (
            ACTIVE_BOOKING_STATUSES, OVERLAP_MESSAGE, is_appointment_within_availability, new_booking_party_errors,
        )
        appt = self.instance
        party_errors = new_booking_party_errors(practitioner=practitioner)
        if party_errors:
            raise serializers.ValidationError(party_errors)
        duration = appt.duration_minutes or (
            (appt.end_time.hour * 60 + appt.end_time.minute) - (appt.start_time.hour * 60 + appt.start_time.minute))
        ok, reason = is_appointment_within_availability(practitioner, appt.date, appt.start_time, duration,
                                                        branch=appt.clinic)
        if not ok:
            raise serializers.ValidationError({'practitioner': reason})
        if Appointment.objects.filter(practitioner=practitioner, date=appt.date, status__in=ACTIVE_BOOKING_STATUSES,
                                      is_deleted=False, start_time__lt=appt.end_time,
                                      end_time__gt=appt.start_time).exclude(pk=appt.pk).exists():
            raise serializers.ValidationError({'practitioner': OVERLAP_MESSAGE})

    def get_practitioner_name(self, obj):
        if obj.practitioner and obj.practitioner.user:
            return obj.practitioner.user.get_full_name()
        return 'Unassigned'

    def get_updated_by_name(self, obj):
        return obj.updated_by.get_full_name() if obj.updated_by else None


# ── NEW: Cancel appointment serializer ───────────────────────────────────────
class AppointmentCancelSerializer(serializers.Serializer):
    """
    Validates the cancellation payload.
    cancellation_reason is optional.
    """
    cancellation_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
        default='',
    )


class PractitionerScheduleSerializer(serializers.ModelSerializer):
    practitioner_name = serializers.CharField(
        source='practitioner.user.get_full_name', read_only=True
    )
    location_name = serializers.CharField(source='location.name', read_only=True)
    weekday_display = serializers.CharField(source='get_weekday_display', read_only=True)

    class Meta:
        model  = PractitionerSchedule
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']


class AppointmentReminderSerializer(serializers.ModelSerializer):
    class Meta:
        model  = AppointmentReminder
        fields = '__all__'
        read_only_fields = ['id', 'sent_at']


class AppointmentPrintSerializer(serializers.ModelSerializer):
    """
    Flat, print-friendly serializer for the Print Appointments feature.
    """
    patient_full_name        = serializers.CharField(source='patient.get_full_name', read_only=True)
    patient_number           = serializers.CharField(source='patient.patient_number', read_only=True)
    patient_phone            = serializers.CharField(source='patient.phone',          read_only=True)
    patient_email            = serializers.CharField(source='patient.email',          read_only=True)
    practitioner_name        = serializers.SerializerMethodField()
    clinic_name              = serializers.CharField(source='clinic.name',            read_only=True)
    clinic_branch_code       = serializers.CharField(source='clinic.branch_code',     read_only=True)
    location_name            = serializers.SerializerMethodField()
    appointment_type_display = serializers.CharField(
        source='get_appointment_type_display', read_only=True
    )
    status_display           = serializers.CharField(source='get_status_display',     read_only=True)
    duration_label           = serializers.SerializerMethodField()

    class Meta:
        model  = Appointment
        fields = [
            'id',
            'date',
            'start_time',
            'end_time',
            'duration_minutes',
            'duration_label',
            'status',
            'status_display',
            'appointment_type',
            'appointment_type_display',
            'patient_full_name',
            'patient_number',
            'patient_phone',
            'patient_email',
            'practitioner_name',
            'clinic_name',
            'clinic_branch_code',
            'location_name',
            'chief_complaint',
            'notes',
            'reminder_sent',
        ]

    def get_practitioner_name(self, obj) -> str:
        if obj.practitioner and obj.practitioner.user:
            return obj.practitioner.user.get_full_name()
        return 'Unassigned'

    def get_location_name(self, obj) -> str:
        if obj.location:
            return obj.location.name
        return obj.clinic.name if obj.clinic else ''

    def get_duration_label(self, obj) -> str:
        mins = obj.duration_minutes or 0
        if mins < 60:
            return f"{mins}min"
        hours, remainder = divmod(mins, 60)
        return f"{hours}h {remainder}min" if remainder else f"{hours}h"


# ── Block Appointment Serializer ─────────────────────────────────────────────────

class BlockAppointmentListSerializer(serializers.ListSerializer):
    """
    P2f (2026-12-08): many=True for BlockAppointmentSerializer. The practitioners behind the blocks' participants and
    creators are read in one query (ordered as the per-row query was: Practitioner Meta ordering, id last), instead of
    two or three queries per block. Needs visible_to_users prefetched (the viewset does), as before.
    """

    def to_representation(self, data):
        from django.db.models.manager import BaseManager
        from apps.clinics.models import Practitioner
        items = list(data.all() if isinstance(data, BaseManager) else data)
        user_ids = set()
        for block in items:
            user_ids.update(user.id for user in block.visible_to_users.all())
            if block.created_by_id:
                user_ids.add(block.created_by_id)
        ordered = []
        if user_ids:
            ordered = list(
                Practitioner.objects.filter(user_id__in=user_ids, is_deleted=False)
                .order_by(*Practitioner._meta.ordering, 'id').values_list('id', 'user_id')
            )
        self.child._practitioners_by_user = ordered
        try:
            return [self.child.to_representation(item) for item in items]
        finally:
            self.child._practitioners_by_user = None


class BlockAppointmentSerializer(serializers.ModelSerializer):
    """Serializer for Block Appointments (events that block time slots)"""
    created_by_name = serializers.CharField(
        source='created_by.get_full_name',
        read_only=True,
        allow_null=True
    )
    modified_by_name = serializers.CharField(
        source='modified_by.get_full_name',
        read_only=True,
        allow_null=True
    )
    clinic_name = serializers.CharField(source='clinic.name', read_only=True, allow_null=True)
    clinic_branch_id = serializers.IntegerField(source='clinic.id', read_only=True, allow_null=True)
    clinic_branch_name = serializers.CharField(source='clinic.name', read_only=True, allow_null=True)
    
    # Visibility fields
    visible_to_user_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        source='visible_to_users',
        queryset=User.objects.all(),
        required=False,
        allow_empty=True
    )
    visible_to_user_names = serializers.SerializerMethodField()
    participant_practitioner_ids = serializers.SerializerMethodField()
    # The practitioners this block makes unavailable (the one rule Calendar, Diary and booking share),
    # and whether it blocks the whole clinic. The creator is in the first list only if they were selected.
    affected_practitioner_ids = serializers.SerializerMethodField()
    is_clinic_wide = serializers.SerializerMethodField()
    creator_included = serializers.SerializerMethodField()

    class Meta:
        model = BlockAppointment
        list_serializer_class = BlockAppointmentListSerializer   # P2f
        fields = [
            'id',
            'clinic',
            'clinic_name',
            'clinic_branch_id',
            'clinic_branch_name',
            'practitioner_id',
            'event_name',
            'event_type',
            'date',
            'start_time',
            'end_time',
            'notes',
            'location',
            'created_by',
            'created_by_name',
            'modified_by',
            'modified_by_name',
            'visibility_type',
            'visible_to_user_ids',
            'visible_to_user_names',
            'participant_practitioner_ids',
            'affected_practitioner_ids',
            'is_clinic_wide',
            'creator_included',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'event_type', 'created_by_name', 'modified_by_name',
            'visible_to_user_names', 'participant_practitioner_ids',
            'affected_practitioner_ids', 'is_clinic_wide', 'creator_included',
            'created_at', 'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, BLOCK_WRITE_SCOPES)   # R-30 (writes normally use the create serializer)

    def _batched_practitioners(self):
        """[(practitioner id, user id)] for the whole list when serialized with many=True (P2f), else None."""
        return getattr(self, '_practitioners_by_user', None)

    def get_affected_practitioner_ids(self, obj):
        ordered = self._batched_practitioners()
        if ordered is None:
            return obj.affected_practitioner_ids()
        # Same rule as BlockAppointment.affected_practitioner_ids(), from the batched practitioners.
        ids = set()
        if obj.practitioner_id:
            ids.add(obj.practitioner_id)
        if obj.visibility_type == 'SELECTED':
            users = {user.id for user in obj.visible_to_users.all()}
            ids.update(pid for pid, uid in ordered if uid in users)
        elif obj.visibility_type == 'SELF' and not obj.practitioner_id and obj.created_by_id:
            ids.update(pid for pid, uid in ordered if uid == obj.created_by_id)
        return sorted(ids)

    def get_is_clinic_wide(self, obj):
        return obj.is_clinic_wide

    def get_creator_included(self, obj):
        return bool(obj.created_by_id) and obj.visibility_type == 'SELECTED' \
            and any(u.id == obj.created_by_id for u in obj.visible_to_users.all())

    def get_visible_to_user_names(self, obj):
        """Get names of users who can see this block"""
        return [user.get_full_name() for user in obj.visible_to_users.all()]

    def get_participant_practitioner_ids(self, obj):
        """Map visible_to_users (User IDs) → Practitioner IDs.

        The participant selector works with User IDs but the calendar columns
        filter by Practitioner IDs.  This bridging field lets the frontend
        check whether a practitioner column should display a block event
        because the practitioner's user is in the participant list.
        """
        ordered = self._batched_practitioners()
        if ordered is not None:
            users = {user.id for user in obj.visible_to_users.all()}
            return [pid for pid, uid in ordered if uid in users]
        from apps.clinics.models import Practitioner
        user_ids = obj.visible_to_users.values_list('id', flat=True)
        if not user_ids:
            return []
        return list(
            Practitioner.objects.filter(
                user_id__in=user_ids,
                is_deleted=False,
            ).values_list('id', flat=True)
        )

    def validate(self, data):
        start_time = data.get('start_time')
        end_time = data.get('end_time')

        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError({
                'end_time': 'End time must be after start time'
            })

        # Validate visibility - if SELECTED, must have at least one user
        visibility_type = data.get('visibility_type', 'ALL')
        visible_to_users = data.get('visible_to_users', [])
        
        if visibility_type == 'SELECTED' and not visible_to_users:
            raise serializers.ValidationError({
                'visible_to_user_ids': 'Select at least one user when visibility type is "Selected Users"'
            })

        return data


class BlockAppointmentCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating / updating Block Appointments.

    The practitioners a block affects are the ones selected (plus `practitioner`, the clicked column).
    The creator is NOT added automatically: they are affected only when `include_creator` is true.
    A creator always sees their own blocks regardless (the viewset's queryset), so the old auto-add
    that made creators look blocked is gone.
    """

    visible_to_user_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        source='visible_to_users',
        queryset=User.objects.all(),
        required=False,
        allow_empty=True
    )
    include_creator = serializers.BooleanField(
        write_only=True, required=False, default=None, allow_null=True,
        help_text='Include the person saving this block among those it blocks. Omitted on an update = unchanged.',
    )

    class Meta:
        model = BlockAppointment
        fields = [
            'clinic',
            'practitioner',
            'event_name',
            'date',
            'start_time',
            'end_time',
            'notes',
            'location',
            'visibility_type',
            'visible_to_user_ids',
            'include_creator',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, BLOCK_WRITE_SCOPES)   # R-30

    def _actor(self):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return user if user is not None and user.is_authenticated else None

    def validate(self, data):
        from apps.clinics.models import Practitioner
        from .block_permissions import blockable_practitioner_ids

        start_time = data.get('start_time')
        end_time = data.get('end_time')

        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError({
                'end_time': 'End time must be after start time'
            })

        visibility_type = data.get('visibility_type', self.instance.visibility_type if self.instance else 'ALL')
        visible_to_users = data.get('visible_to_users')
        include_creator = data.get('include_creator')

        # Selected Users needs somebody: a selected user, or the creator (Include me).
        if visibility_type == 'SELECTED':
            has_people = bool(visible_to_users) if visible_to_users is not None else (
                bool(self.instance) and self.instance.visible_to_users.exists())
            if not has_people and not include_creator:
                raise serializers.ValidationError({
                    'visible_to_user_ids': 'Select at least one user when visibility type is "Selected Users"'
                })

        actor = self._actor()
        if actor is None:
            return data

        # People can only come from the actor's own clinic group.
        for user in visible_to_users or []:
            if user.clinic_id != actor.clinic_id:
                raise serializers.ValidationError({'visible_to_user_ids': 'Selected users must belong to your clinic.'})

        # Whose schedules does this save block? Everything newly affected must be blockable by the actor.
        requested = set()
        practitioner = data.get('practitioner')
        if practitioner is not None:
            requested.add(practitioner.id)
        if visibility_type == 'SELECTED':
            users = list(visible_to_users) if visible_to_users is not None else (
                list(self.instance.visible_to_users.all()) if self.instance else [])
            requested.update(Practitioner.objects.filter(
                user__in=users, is_deleted=False).values_list('id', flat=True))
        if include_creator:
            creator = (self.instance.created_by if self.instance and self.instance.created_by_id else actor)
            requested.update(Practitioner.objects.filter(user=creator, is_deleted=False).values_list('id', flat=True))
        if self.instance is not None:
            requested -= set(self.instance.affected_practitioner_ids())   # unchanged people are not re-checked

        allowed = blockable_practitioner_ids(actor)
        if allowed is not None:
            refused = requested - allowed
            if refused:
                names = ', '.join(sorted(
                    p.user.get_full_name() or p.user.email
                    for p in Practitioner.objects.filter(id__in=refused).select_related('user')))
                raise serializers.ValidationError({
                    'visible_to_user_ids': f"You cannot block the schedule of: {names}. "
                                           "Ask the Owner or a Branch Manager of that clinic."
                })
        return data

    @staticmethod
    def _people(visibility_type, selected, creator, include_creator, currently_in):
        """
        The visible_to_users for the stored block: the selection, with the creator in it only when they
        are wanted. `include_creator` (True / False) decides; when it was not sent, the creator stays
        in the list only if they were selected (create) or already in it (update).
        """
        if visibility_type != 'SELECTED':
            return []   # ALL: everyone; SELF: the creator sees it through created_by, nothing to store
        people = {u.id: u for u in selected if u is not None}
        if creator is not None:
            keep = include_creator if include_creator is not None else (creator.id in people or currently_in)
            if keep:
                people[creator.id] = creator
            else:
                people.pop(creator.id, None)
        return list(people.values())

    def create(self, validated_data):
        selected = validated_data.pop('visible_to_users', [])
        include_creator = validated_data.pop('include_creator', None)
        creator = self._actor()
        instance = BlockAppointment.objects.create(**validated_data)
        instance.visible_to_users.set(self._people(
            instance.visibility_type, selected, creator, include_creator, False))
        return instance

    def update(self, instance, validated_data):
        selected = validated_data.pop('visible_to_users', None)
        include_creator = validated_data.pop('include_creator', None)
        creator = instance.created_by
        current = list(instance.visible_to_users.all())

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        creator_in = creator is not None and any(u.id == creator.id for u in current)
        # A selection sent without the creator, and without an explicit include_creator, drops them.
        instance.visible_to_users.set(self._people(
            instance.visibility_type, selected if selected is not None else current, creator,
            include_creator, creator_in and selected is None))
        return instance


# ── Calendar Note Serializer ──────────────────────────────────────────────────

class CalendarNoteSerializer(serializers.ModelSerializer):
    created_by_name  = serializers.SerializerMethodField()
    modified_by_name = serializers.SerializerMethodField()

    class Meta:
        model  = CalendarNote
        fields = [
            'id', 'clinic',
            'date', 'start_time', 'end_time',
            'message',
            'practitioner',
            'created_by', 'created_by_name',
            'modified_by', 'modified_by_name',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'created_by', 'modified_by',
            'created_at', 'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, {   # R-30
            'clinic': user_customer_clinics,
            'practitioner': customer_practitioners,
        })

    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.email
        return None

    def get_modified_by_name(self, obj):
        if obj.modified_by:
            return obj.modified_by.get_full_name() or obj.modified_by.email
        return None
