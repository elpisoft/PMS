from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
from django.db import transaction
from django.db.models import Q, Prefetch
from datetime import datetime, timedelta
import pytz
from .models import Appointment, PractitionerSchedule, AppointmentReminder, BlockAppointment, RebookingLink, CalendarNote, AppointmentConfirmToken, AppointmentCancelToken
from .serializers import (
    AppointmentSerializer,
    AppointmentEditSerializer,
    AppointmentCancelSerializer,
    PractitionerScheduleSerializer,
    AppointmentReminderSerializer,
    AppointmentPrintSerializer,
    AppointmentCalendarSerializer,
    ArrivalSerializer,
    BlockAppointmentSerializer,
    BlockAppointmentCreateSerializer,
    CalendarNoteSerializer,
)
from apps.patients.models import PortalBooking
from apps.clinics.models import Clinic
from apps.billing.models import Invoice, InvoiceVersion
from apps.appointments.email_service import (
    send_appointment_reminder_email,
    send_appointment_cancellation_email,
    send_bulk_reminders,
)
from apps.appointments.sms_service import send_appointment_reminder_sms
from apps.appointments.reminder_service import send_all_reminders, send_bulk_all_reminders
from apps.appointments.filters import AppointmentFilter, PractitionerScheduleFilter, AppointmentReminderFilter
from apps.appointments.calendar_events import emit_calendar_event
from django.core.cache import cache

from rest_framework.exceptions import PermissionDenied
import logging
logger = logging.getLogger(__name__)

from apps.accounts.utils.rbac import (
    validate_diary_branch, get_diary_branch_ids, require_diary_write_branch,
    diary_write_reference_errors,
)
from apps.common.clinic_scope import user_customer_clinics
from apps.common.ordering import StableOrderingFilter, with_tiebreaker


# Diary query dates (S2 / SEC-31, 2026-12-08). A malformed or impossible date used to reach the ORM and
# return a 500 with a stack trace in DEBUG. parse_date accepts the same ISO formats the ORM accepted, so every
# valid range behaves as before.
def _query_date(params, *names):
    """First non-empty query parameter among `names` as a date, None when all are absent. 400 when invalid."""
    from django.utils.dateparse import parse_date
    from rest_framework.exceptions import ValidationError
    for name in names:
        raw = params.get(name)
        if not raw:
            continue
        try:
            value = parse_date(raw)
        except ValueError:  # well formed but not a calendar date, e.g. 2026-02-30
            value = None
        if value is None:
            raise ValidationError({name: 'Enter a valid date in YYYY-MM-DD format.'})
        return value
    return None


def query_date_range(params, start_names=('start_date', 'date_from'), end_names=('end_date', 'date_to')):
    """(start, end) dates from the query string, either may be None. 400 when invalid or end is before start."""
    from rest_framework.exceptions import ValidationError
    start = _query_date(params, *start_names)
    end = _query_date(params, *end_names)
    if start and end and end < start:
        raise ValidationError({'end_date': 'end_date must be on or after start_date.'})
    return start, end


def required_date_range(params):
    """(start, end) for the Diary calendar endpoints (P2a): both dates are required. 400 when missing or invalid."""
    from rest_framework.exceptions import ValidationError
    start, end = query_date_range(params)
    missing = {name: 'This parameter is required.' for name, value in (('start_date', start), ('end_date', end))
               if value is None}
    if missing:
        raise ValidationError(missing)
    return start, end


# P2a (2026-12-08, owner decision Q4): the most appointments one Diary calendar request returns. Above it the response
# says `truncated: true` and the Diary shows a notice; rows are never dropped silently.
CALENDAR_MAX_APPOINTMENTS = 3000


# Longest range daily_stats aggregates in one request. The Diary asks for at most a six-week month grid (42 days).
DAILY_STATS_MAX_DAYS = 62


class DiaryBranchScopeMixin:
    """
    Reads and writes in the Diary use different branch lists for a Branch Manager: the extra branches
    the Owner granted are readable at 'view' and changeable only at 'edit'
    (permission group row 'Other Branches' Diary').
    """

    def _diary_write(self):
        return self.request.method not in ('GET', 'HEAD', 'OPTIONS')

    def _check_diary_write_branch(self, clinic):
        """
        S3-A (SEC-28, policy D-2): raise PermissionDenied unless the user may change the Diary of `clinic`.
        The Owner may change every branch of their customer; everyone else only the branches whose Diary they may
        change (own branches, plus a Branch Manager's extra branches at Edit level). A view-level extra branch keeps
        its "view-only access" message. Superseded (2026-12-08): only view-level extra branches were refused, so a
        user could create or move records into any other branch of the customer (B-6, B-9).
        """
        require_diary_write_branch(self.request.user, clinic)

    def _check_diary_write_move(self, instance, validated_data):
        """An update must start in, and end in, a branch the user may change (moving a record between branches)."""
        self._check_diary_write_branch(getattr(instance, 'clinic', None))
        if 'clinic' in validated_data:
            self._check_diary_write_branch(validated_data['clinic'])

    def _check_diary_write_references(self, validated_data, instance=None, fields=('patient', 'practitioner', 'location')):
        """
        S3-A: the patient, practitioner and location a write sets must belong to branches the user may change.
        On an update only references that change are checked, so editing other fields of an older row never fails.
        The customer boundary (R-30) was already applied by the serializer.
        """
        from rest_framework.exceptions import ValidationError
        refs = {}
        for field in fields:
            if field not in validated_data:
                continue
            value = validated_data[field]
            if value is None:
                continue
            if instance is not None and getattr(instance, f'{field}_id', None) == value.pk:
                continue
            refs[field] = value
        errors = diary_write_reference_errors(self.request.user, **refs)
        if errors:
            raise ValidationError(errors)


class AppointmentViewSet(DiaryBranchScopeMixin, viewsets.ModelViewSet):
    """CRUD operations for appointments"""

    queryset = Appointment.objects.filter(is_deleted=False).select_related(
        'patient',
        'practitioner__user',
        'practitioner__user__clinic_branch',  # avoids extra query for branch_id / avatar
        'service',                             # avoids extra queries for service_name/color/duration
        'location',
        'clinic',
        'patient_case',
        'created_by',
        'updated_by',
        'cancelled_by',
        'private_package_usage__item__package',  # avoids a query per appointment for the package badge
    ).prefetch_related(
        # Prefetch only non-deleted invoices (just the id) to resolve has_invoice without N+1
        Prefetch(
            'billing_invoices',
            # P2b (2026-12-08): appointment_id is loaded too; with only('id') Django read the deferred foreign key
            # back once per invoiced appointment to attach the invoice to its row (one extra query each).
            queryset=Invoice.objects.filter(is_deleted=False).only('id', 'appointment_id'),
            to_attr='_active_invoices',
        ),
        Prefetch(
            'invoiceversion_set',
            queryset=InvoiceVersion.objects.filter(invoice__is_deleted=False).only('id', 'appointment_id', 'invoice_id'),
            to_attr='_invoice_versions',
        ),
    )
    serializer_class   = AppointmentSerializer
    permission_classes = [IsAuthenticated]
    # P2-0: StableOrderingFilter ends every ordering with the primary key, so rows sharing a date and start time keep
    # one order across pages and requests (no duplicated or skipped rows from tied sort values).
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter, StableOrderingFilter]
    filterset_fields   = ['patient', 'practitioner', 'status', 'date', 'appointment_type']
    search_fields      = ['patient__first_name', 'patient__last_name', 'chief_complaint']
    ordering_fields    = ['date', 'start_time', 'created_at']
    ordering           = ['-date', '-start_time']   # the model's Meta.ordering, unchanged; the filter adds '-id'

    # ── Queryset ──────────────────────────────────────────────────────────────
    def get_queryset(self):
        user     = self.request.user
        queryset = self.queryset

        if not user.clinic:
            return queryset.none()

        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )
        queryset = queryset.filter(clinic_id__in=all_branch_ids)

        # O-4 (owner decision 2026-12-09): existing appointments stay visible to the users who may open their branch
        # even when the client or the case is archived, or the practitioner is no longer active. They still hold
        # their time (every booking check counts them). New bookings refuse archived clients and inactive
        # practitioners (AppointmentSerializer.validate). Superseded (2026-12-09): appointments of archived clients
        # and archived cases were filtered out here, and the Diary/Calendar also dropped those of inactive
        # practitioners, so booked time looked free.

        # Filter by specific clinic branch
        clinic_branch_param = self.request.query_params.get('clinic_branch')
        
        if clinic_branch_param:
            try:
                branch_id = int(clinic_branch_param)
                if branch_id in all_branch_ids:
                    validate_diary_branch(user, branch_id, write=self._diary_write())
                    queryset = queryset.filter(clinic_id=branch_id)
                else:
                    return queryset.none()
            except (ValueError, TypeError):
                pass
        else:
            # If no branch specified, enforce practitioner scope across all returned data
            practitioner_branches, is_restricted = validate_diary_branch(user, write=self._diary_write())
            if is_restricted:
                if practitioner_branches:
                    queryset = queryset.filter(clinic_id__in=practitioner_branches)
                else:
                    return queryset.none()

        # Filter by practitioner
        practitioner_param = self.request.query_params.get('practitioner')
        if practitioner_param:
            try:
                queryset = queryset.filter(practitioner_id=int(practitioner_param))
            except (ValueError, TypeError):
                pass
        else:
            # Patient Profile queries (patient filter) show every status; the Diary list hides cancelled ones.
            # O-4: no active-practitioner filter any more (see above).
            patient_param = self.request.query_params.get('patient')
            if not patient_param and self.action == 'list':
                queryset = queryset.exclude(status='CANCELLED')

        # Filter by date range (400 on an invalid or reversed range, SEC-31)
        start_date, end_date = query_date_range(self.request.query_params)
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)

        return queryset

    # ── Audit hooks ───────────────────────────────────────────────────────────
    def perform_create(self, serializer):
        # S3-A: the branch, client, practitioner and location must all be within the branches the user may change.
        self._check_diary_write_branch(serializer.validated_data.get('clinic'))
        self._check_diary_write_references(serializer.validated_data)
        appointment = serializer.save(created_by=self.request.user, updated_by=self.request.user)

        # ── Set patient's home_branch if not already set ──────────────────
        if appointment.patient.home_branch is None:
            appointment.patient.home_branch = appointment.clinic
            appointment.patient.save(update_fields=['home_branch'])

        # ── Trigger booking confirmation (non-blocking) ───────────────────
        try:
            from apps.notifications.services.communication_service import send_booking_confirmation
            send_booking_confirmation(appointment)
        except Exception as e:
            logger.warning("Booking confirmation failed for appt #%s: %s", appointment.id, e)

        # ── Broadcast real-time calendar event ───────────────────────────
        try:
            # S3-F: to the appointment's own branch only.
            data = AppointmentSerializer(appointment, context={'request': self.request}).data
            emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_CREATED', dict(data))
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s: %s', appointment.id, exc)

    def perform_update(self, serializer):
        # S3-A: the appointment's current branch and a new one (a move) must both be changeable by the user, and a
        # client, practitioner or location the update sets must be within those branches.
        self._check_diary_write_move(serializer.instance, serializer.validated_data)
        self._check_diary_write_references(serializer.validated_data, serializer.instance)
        old_clinic_id = serializer.instance.clinic_id
        old_status = serializer.instance.status
        old_date = serializer.instance.date
        old_time = serializer.instance.start_time

        # Check if date or time is being updated
        if 'date' in serializer.validated_data or 'start_time' in serializer.validated_data:
            new_date = serializer.validated_data.get('date', old_date)
            new_time = serializer.validated_data.get('start_time', old_time)
            
            if new_date != old_date or new_time != old_time:
                serializer.validated_data['reminder_sent'] = False
                serializer.validated_data['reminder_sent_at'] = None

        appointment = serializer.save(updated_by=self.request.user)

        # ── Trigger DNA follow-up when status changes to DNA/NO_SHOW ──────
        new_status = appointment.status
        if new_status in ('DNA', 'NO_SHOW') and old_status not in ('DNA', 'NO_SHOW'):
            try:
                from apps.notifications.services.communication_service import send_dna_followup
                from apps.notifications.models import CommunicationLog
                CommunicationLog.objects.create(
                    clinic=appointment.clinic,
                    patient=appointment.patient,
                    appointment=appointment,
                    comm_type='DNA_EVENT',
                    channel='SYSTEM',
                    direction='SYSTEM',
                    status='SENT',
                )
                send_dna_followup(appointment)
            except Exception as e:
                logger.warning("DNA follow-up failed for appt #%s: %s", appointment.id, e)

        # ── Update patient last_visit_date when completed ─────────────────
        if new_status == 'COMPLETED' and old_status != 'COMPLETED':
            try:
                patient = appointment.patient
                patient.last_visit_date = appointment.date
                patient.save(update_fields=['last_visit_date'])
            except Exception as e:
                logger.warning("Failed to update last_visit_date for patient: %s", e)

        # ── Broadcast real-time calendar event ───────────────────────────
        try:
            # S3-F: to the appointment's branch; on a move the old branch gets only APPOINTMENT_DELETED with the id.
            data = AppointmentSerializer(appointment, context={'request': self.request}).data
            emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_UPDATED', dict(data),
                                previous_clinic_id=old_clinic_id)
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s: %s', appointment.id, exc)

    # ── NEW: Partial edit action (restricted fields only) ─────────────────────
    @action(detail=True, methods=['patch'], url_path='edit')
    def edit(self, request, pk=None):
        appointment = self.get_object()

        if appointment.status == 'CANCELLED':
            return Response(
                {'detail': 'Cannot edit a cancelled appointment.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── service added to editable fields ────────────────────────────────
        allowed_fields = {'practitioner', 'service', 'chief_complaint', 'notes', 'patient_notes', 'arrival_status', 'patient_case'}
        filtered_data  = {k: v for k, v in request.data.items() if k in allowed_fields}

        if not filtered_data:
            return Response(
                {'detail': 'No editable fields provided. '
                           'Allowed: practitioner, service, chief_complaint, notes, patient_notes, arrival_status, patient_case'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Capture old arrival_status before any changes for transition detection
        old_arrival_status = appointment.arrival_status

        # Handle arrival_status change - set arrival_time when status is 'ARRIVED'
        new_arrival_status = filtered_data.get('arrival_status')
        if new_arrival_status == 'ARRIVED' and old_arrival_status != 'ARRIVED':
            # Setting arrival to ARRIVED - capture the timestamp
            appointment.arrival_time = timezone.now()
        elif new_arrival_status and new_arrival_status != 'ARRIVED':
            # Changing away from ARRIVED - clear the timestamp
            appointment.arrival_time = None

        serializer = AppointmentEditSerializer(
            appointment, data=filtered_data, partial=True, context={'request': request},   # R-30 scope needs the user
        )
        serializer.is_valid(raise_exception=True)
        # S3-A: the appointment's branch must be one the user may change, and so must a new practitioner's.
        self._check_diary_write_branch(appointment.clinic)
        self._check_diary_write_references(serializer.validated_data, appointment, fields=('practitioner',))

        # Save appointment with updated arrival_time if set
        if new_arrival_status == 'ARRIVED' and old_arrival_status != 'ARRIVED':
            serializer.save(updated_by=request.user)
            appointment.arrival_time = timezone.now()
            appointment.save(update_fields=['arrival_time', 'updated_at'])
        else:
            serializer.save(updated_by=request.user)

        # ── Auto-set service_overridden flag ─────────────────────────────────
        # When a practitioner manually changes the service on a portal booking,
        # flag it so the calendar renders the service color instead of portal blue.
        if 'service' in filtered_data and appointment.booking_source == 'portal':
            appointment.service_overridden = True
            appointment.save(update_fields=['service_overridden', 'updated_at'])

        # ── DNA hard-sync: arrival_status=DNA → status=DNA ───────────────────
        # Business rule: DNA is never a soft marker.  When a patient is marked
        # as Did Not Arrive, the top-level appointment status must also become
        # DNA so the calendar, diary, reporting and analytics are consistent.
        if new_arrival_status == 'DNA' and old_arrival_status != 'DNA':
            appointment.status = 'DNA'
            appointment.save(update_fields=['status', 'updated_by', 'updated_at'])   # updated_by: who is on the package history line
            logger.info(
                "Appointment #%s status hard-synced to DNA (arrival_status transition %s → DNA)",
                appointment.id, old_arrival_status,
            )

            # ── Trigger DNA follow-up notification (non-blocking) ─────────────
            logger.info(f"[EDIT] Triggering DNA follow-up for appointment #{appointment.id}")
            try:
                from apps.notifications.services.communication_service import send_dna_followup
                from apps.notifications.models import CommunicationLog
                CommunicationLog.objects.create(
                    clinic=appointment.clinic,
                    patient=appointment.patient,
                    appointment=appointment,
                    comm_type='DNA_EVENT',
                    channel='SYSTEM',
                    direction='SYSTEM',
                    status='SENT',
                )
                result = send_dna_followup(appointment)
                logger.info(f"[EDIT] DNA follow-up result: {result}")
            except Exception as exc:
                logger.warning(
                    "DNA follow-up notification failed for appointment #%s: %s",
                    appointment.id, exc,
                )

        # ── Reverse DNA sync: arrival_status transitioning FROM DNA ───────────
        # When arrival_status is cleared from DNA (back to ARRIVED or NO_STATUS),
        # also reset the top-level status from DNA → SCHEDULED so every color
        # check (getBlockColors in Calendar.tsx, isDNA in AppointmentView.tsx)
        # clears correctly without requiring a page refresh.
        elif (
            old_arrival_status == 'DNA'
            and new_arrival_status in ('ARRIVED', 'NO_STATUS')
            and appointment.status == 'DNA'
        ):
            appointment.status = 'SCHEDULED'
            appointment.save(update_fields=['status', 'updated_by', 'updated_at'])
            logger.info(
                "Appointment #%s status reset DNA → SCHEDULED (arrival_status transition DNA → %s)",
                appointment.id, new_arrival_status,
            )

        # Refresh from DB so related objects (service, practitioner) reflect
        # the newly-committed FK values — not the stale in-memory cache.
        appointment.refresh_from_db()

        full_serializer = AppointmentSerializer(appointment, context={'request': request})

        # ── Broadcast real-time calendar event ───────────────────────────
        try:
            emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_UPDATED', dict(full_serializer.data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s: %s', appointment.id, exc)

        return Response(full_serializer.data, status=status.HTTP_200_OK)

    # ── ENHANCED: Cancel with reason + email ─────────────────────────────────
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """
        POST /api/appointments/{id}/cancel/
        Body: { "cancellation_reason": "..." }

        - Validates reason is present & non-empty.
        - Sets status=CANCELLED, records cancelled_by / cancelled_at.
        - Sends cancellation email to the patient (non-blocking — failure
          is logged and returned as a warning, not an error).
        """
        appointment = self.get_object()

        if appointment.status == 'CANCELLED':
            return Response(
                {'detail': 'Appointment is already cancelled.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate payload
        cancel_serializer = AppointmentCancelSerializer(data=request.data)
        cancel_serializer.is_valid(raise_exception=True)
        reason = cancel_serializer.validated_data['cancellation_reason']

        # Apply cancellation
        appointment.status              = 'CANCELLED'
        appointment.cancelled_by        = request.user
        appointment.cancellation_reason = reason
        appointment.cancelled_at        = timezone.now()
        appointment.updated_by          = request.user
        appointment.save(update_fields=[
            'status', 'cancelled_by', 'cancellation_reason',
            'cancelled_at', 'updated_by', 'updated_at',
        ])

        logger.info(
            "Appointment #%s CANCELLED by %s. Reason: %s",
            appointment.id,
            request.user.email,
            reason,
        )

        # ── Send cancellation email (non-blocking) ────────────────────────
        email_sent    = False
        email_warning = None

        patient_email = getattr(appointment.patient, 'email', None)
        if patient_email:
            ok, err = send_appointment_cancellation_email(appointment, reason)
            email_sent = ok
            if not ok:
                email_warning = err
                logger.warning(
                    "Cancellation email failed for appointment #%s: %s",
                    appointment.id, err,
                )
        else:
            email_warning = 'Patient has no email address — cancellation email not sent.'

        # Return full updated appointment
        full_serializer = AppointmentSerializer(
            appointment,
            context={'request': request},
        )
        response_data = full_serializer.data
        response_data['email_sent']    = email_sent
        if email_warning:
            response_data['email_warning'] = email_warning

        # ── Broadcast real-time calendar event ───────────────────────────
        try:
            emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_UPDATED', dict(full_serializer.data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s (cancel): %s', appointment.id, exc)

        return Response(response_data, status=status.HTTP_200_OK)

    # ── BULK CANCEL: Cancel multiple appointments ────────────────────────────────
    @action(detail=False, methods=['post'], url_path='bulk_cancel')
    def bulk_cancel(self, request):
        """
        POST /api/appointments/bulk_cancel/
        Body: { "appointment_ids": [1, 2, 3], "cancellation_reason": "..." }

        Cancels multiple appointments at once with the same reason.
        Sends cancellation emails to each patient (non-blocking).
        """
        appointment_ids = request.data.get('appointment_ids', [])
        reason = request.data.get('cancellation_reason', '').strip()

        if not appointment_ids:
            return Response(
                {'detail': 'appointment_ids is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Get all appointments that can be cancelled (not already cancelled).
        # S3-A: only appointments of the caller's customer in branches whose Diary they may change; any other id is
        # skipped like an unknown id. Superseded (2026-12-08): the lookup used the unscoped base queryset, so any
        # signed-in user could cancel (and email the client of) any appointment by id, in any customer.
        appointments = self.queryset.filter(
            id__in=appointment_ids, clinic__in=user_customer_clinics(request.user),
        )
        write_branch_ids = get_diary_branch_ids(request.user, write=True)
        if write_branch_ids is not None:
            appointments = appointments.filter(clinic_id__in=write_branch_ids)
        appointments = appointments.select_related('patient', 'practitioner__user')

        cancelled_count = 0
        failed_count = 0
        results = []

        for apt in appointments:
            if apt.status == 'CANCELLED':
                results.append({
                    'appointment_id': apt.id,
                    'success': False,
                    'error': 'Already cancelled',
                })
                failed_count += 1
                continue

            # Apply cancellation
            apt.status = 'CANCELLED'
            apt.cancelled_by = request.user
            apt.cancellation_reason = reason
            apt.cancelled_at = timezone.now()
            apt.updated_by = request.user
            apt.save(update_fields=[
                'status', 'cancelled_by', 'cancellation_reason',
                'cancelled_at', 'updated_by', 'updated_at',
            ])

            logger.info(
                "Appointment #%s CANCELLED by %s (bulk). Reason: %s",
                apt.id, request.user.email, reason,
            )

            # Send cancellation email (non-blocking)
            email_sent = False
            patient_email = getattr(apt.patient, 'email', None)
            if patient_email:
                ok, err = send_appointment_cancellation_email(apt, reason)
                email_sent = ok
                if not ok:
                    logger.warning(
                        "Cancellation email failed for appointment #%s: %s",
                        apt.id, err,
                    )

            results.append({
                'appointment_id': apt.id,
                'success': True,
                'email_sent': email_sent,
            })
            cancelled_count += 1

            # ── Broadcast real-time calendar event ───────────────────────
            try:
                apt_data = AppointmentSerializer(apt, context={'request': request}).data
                emit_calendar_event(apt.clinic_id, 'APPOINTMENT_UPDATED', dict(apt_data))   # S3-F
            except Exception as exc:
                logger.warning('Calendar WS emit failed for bulk-cancel appt #%s: %s', apt.id, exc)

        # Handle IDs that weren't found
        found_ids = {r['appointment_id'] for r in results}
        for apt_id in appointment_ids:
            if apt_id not in found_ids:
                results.append({
                    'appointment_id': apt_id,
                    'success': False,
                    'error': 'Appointment not found or access denied',
                })
                failed_count += 1

        return Response({
            'cancelled_count': cancelled_count,
            'failed_count': failed_count,
            'results': results,
        }, status=status.HTTP_200_OK)

    # ── Portal bookings (existing) ────────────────────────────────────────────
    @action(detail=False, methods=['get'])
    def portal_bookings(self, request):
        user = request.user

        if not user.clinic:
            return Response([])

        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        qs = PortalBooking.objects.filter(
            portal_link__clinic_id__in=all_branch_ids,
            status='PENDING',
        ).select_related(
            'service',
            'practitioner__user__clinic_branch',
            'portal_link__clinic',
        )

        start_date, end_date = query_date_range(request.query_params, ('start_date',), ('end_date',))
        if start_date:
            qs = qs.filter(appointment_date__gte=start_date)
        if end_date:
            qs = qs.filter(appointment_date__lte=end_date)

        # ── clinic_branch filter REMOVED ──────────────────────────────────────
        # Portal bookings link to the MAIN clinic via portal_link — branch filtering
        # is handled client-side using practitioner_branch_id in the response payload.

        # Practitioner filter (still useful for practitioner-specific diary views)
        practitioner_id = request.query_params.get('practitioner')
        if practitioner_id:
            try:
                qs = qs.filter(practitioner_id=int(practitioner_id))
            except (ValueError, TypeError):
                pass

        data = []
        for booking in qs:
            duration = booking.service.duration_minutes if booking.service else 60
            start_dt = datetime.combine(booking.appointment_date, booking.appointment_time)
            end_dt   = start_dt + timedelta(minutes=duration)

            practitioner_branch_id = None
            if booking.practitioner and booking.practitioner.user.clinic_branch_id:
                practitioner_branch_id = booking.practitioner.user.clinic_branch_id

            portal_clinic_id = (
                booking.portal_link.clinic.id
                if booking.portal_link and booking.portal_link.clinic
                else None
            )

            data.append({
                'id':                     booking.id,
                'type':                   'portal_booking',
                'reference_number':       booking.reference_number,
                'patient_name':           f"{booking.patient_first_name} {booking.patient_last_name}",
                'patient_email':          booking.patient_email,
                'patient_phone':          booking.patient_phone,
                'service_name':           booking.service.name if booking.service else '',
                'service_id':             booking.service_id,
                'practitioner_id':        booking.practitioner_id,
                'practitioner_name':      (
                    booking.practitioner.user.get_full_name()
                    if booking.practitioner else 'Any Available'
                ),
                'practitioner_branch_id': practitioner_branch_id,
                'portal_clinic_id':       portal_clinic_id,
                'date':                   booking.appointment_date.isoformat(),
                'start_time':             booking.appointment_time.strftime('%H:%M'),
                'end_time':               end_dt.time().strftime('%H:%M'),
                'duration_minutes':       duration,
                'status':                 booking.status,
                'notes':                  booking.notes,
            })

        return Response(data)

    @action(detail=False, methods=['patch'], url_path='portal_bookings/(?P<booking_id>[^/.]+)/update')
    def update_portal_booking(self, request, booking_id=None):
        from django.shortcuts import get_object_or_404
        # S3-A: only the caller's customer's bookings (another customer's id answers 404 like an unknown one), and
        # only at a branch whose Diary the caller may change. Superseded (2026-12-08): any booking id was accepted.
        booking    = get_object_or_404(
            PortalBooking.objects.select_related('branch', 'portal_link__clinic'),
            pk=booking_id, portal_link__clinic__in=user_customer_clinics(request.user),
        )
        self._check_diary_write_branch(booking.branch or getattr(booking.portal_link, 'clinic', None))
        new_status = request.data.get('status')

        allowed = ['CONFIRMED', 'CANCELLED']
        if new_status not in allowed:
            return Response(
                {'detail': f'status must be one of: {", ".join(allowed)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        booking.status = new_status
        booking.save(update_fields=['status'])
        return Response({'id': booking.id, 'status': booking.status})

    # ── Status transitions (existing) ────────────────────────────────────────
    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        appointment        = self.get_object()
        appointment.status = 'CONFIRMED'
        appointment.updated_by = request.user
        appointment.save(update_fields=['status', 'updated_by', 'updated_at'])
        self._emit_appointment_update(request, appointment)
        return Response({'status': 'appointment confirmed'})

    @action(detail=True, methods=['post'])
    def check_in(self, request, pk=None):
        appointment        = self.get_object()
        appointment.status = 'CHECKED_IN'
        appointment.updated_by = request.user
        appointment.save(update_fields=['status', 'updated_by', 'updated_at'])
        self._emit_appointment_update(request, appointment)
        return Response({'status': 'patient checked in'})

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        appointment        = self.get_object()
        appointment.status = 'IN_PROGRESS'
        appointment.updated_by = request.user
        appointment.save(update_fields=['status', 'updated_by', 'updated_at'])
        self._emit_appointment_update(request, appointment)
        return Response({'status': 'appointment started'})

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        appointment        = self.get_object()
        appointment.status = 'COMPLETED'
        appointment.updated_by = request.user
        appointment.save(update_fields=['status', 'updated_by', 'updated_at'])
        self._emit_appointment_update(request, appointment)
        return Response({'status': 'appointment completed'})

    def _emit_appointment_update(self, request, appointment):
        """Helper to broadcast APPOINTMENT_UPDATED without repeating try/except boilerplate."""
        try:
            data = AppointmentSerializer(appointment, context={'request': request}).data
            emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_UPDATED', dict(data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s: %s', appointment.id, exc)

    def perform_destroy(self, instance):
        """Emit APPOINTMENT_DELETED before soft-deleting the appointment."""
        try:
            emit_calendar_event(   # S3-F: to the appointment's branch
                instance.clinic_id,
                'APPOINTMENT_DELETED',
                {'id': instance.id, 'clinic': instance.clinic_id},
            )
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt delete #%s: %s', instance.id, exc)
        super().perform_destroy(instance)

    # P2 (2026-12-08, owner decision Q7): the unused GET /api/appointments/available_slots/ was removed. No frontend,
    # Android or backend caller existed; it raised a server error and read other customers' bookings without a
    # practitioner. Booking availability is validated on every save (is_appointment_within_availability, overlap check).

    # ── Check availability for recurring appointments ───────────────────────────
    @action(detail=False, methods=['post'], url_path='check_recurring_availability')
    def check_recurring_availability(self, request):
        """
        POST /api/appointments/check_recurring_availability/
        Body: {
            practitioner_id: number,
            dates: ["2024-01-15", "2024-01-22", ...],  // List of dates to check
            start_time: "09:00",  // Time to check (HH:MM format)
            duration_minutes: 60
        }
        Returns: {
            slots: [
                { date: "2024-01-15", day_name: "Monday", time: "09:00", status: "AVAILABLE" | "BOOKED" },
                ...
            ]
        }
        """
        from datetime import time, timedelta
        from apps.appointments.availability_service import is_appointment_within_availability
        from apps.clinics.models import Practitioner
        
        practitioner_id = request.data.get('practitioner_id')
        dates = request.data.get('dates', [])  # List of date strings
        start_time_str = request.data.get('start_time')
        duration = request.data.get('duration_minutes', 60)
        
        if not dates:
            return Response({'error': 'dates parameter is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        if not start_time_str:
            return Response({'error': 'start_time parameter is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Parse start time
        try:
            start_time_obj = datetime.strptime(start_time_str, '%H:%M').time()
        except ValueError:
            return Response({'error': 'Invalid time format. Use HH:MM.'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Calculate end time (a non-numeric or out-of-day duration is a 400; it raised a server error before)
        start_minutes = start_time_obj.hour * 60 + start_time_obj.minute
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            duration = 0
        end_minutes = start_minutes + duration
        if duration <= 0 or end_minutes >= 24 * 60:
            return Response({'error': 'duration_minutes must be a positive number of minutes that ends the same day.'},
                            status=status.HTTP_400_BAD_REQUEST)
        end_time_obj = time(end_minutes // 60, end_minutes % 60)

        # Day names mapping
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

        # Final pre-production audit (2026-12-09): everything below stays inside the caller's own customer (R-30),
        # and the preview counts the same appointments the booking check counts (archived clients' too).
        # Superseded (2026-12-09): the practitioner was looked up in any customer, and without a practitioner the
        # appointments and blocks of every customer were checked.
        from apps.common.clinic_scope import user_customer_clinics, customer_practitioners
        customer_clinics = user_customer_clinics(request.user)
        booked_qs = Appointment.objects.filter(
            status__in=['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS'],
            is_deleted=False,
            clinic__in=customer_clinics,
        )

        practitioner_obj = None
        # Filter by practitioner if provided (handle None, 0, and valid IDs); another customer's id counts as unknown
        if practitioner_id is not None:
            try:
                practitioner_obj = customer_practitioners(request.user).get(pk=int(practitioner_id))
                booked_qs = booked_qs.filter(practitioner=practitioner_obj)
            except (ValueError, TypeError, Practitioner.DoesNotExist):
                pass

        # The branch whose working hours apply: the booking's branch when the form sends it (clinic_branch), else
        # the caller's own branch as before. Superseded (2026-12-09): the form sent no branch, so a series at
        # another branch was previewed against the caller's branch hours.
        target_branch = None
        requested_branch = request.data.get('clinic_branch') or request.data.get('branch')
        if requested_branch:
            try:
                target_branch = customer_clinics.filter(pk=int(requested_branch)).first()
            except (TypeError, ValueError):
                target_branch = None
        if target_branch is None:
            target_branch = getattr(request.user, 'clinic_branch', None) or getattr(request.user, 'clinic', None)

        slots = []

        for date_str in dates:
            try:
                target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                continue

            weekday = target_date.weekday()
            day_name = day_names[weekday]

            # 1. Enforce Practitioner Availability & Duty End Time boundary
            is_within_avail, _ = is_appointment_within_availability(
                practitioner_obj, target_date, start_time_obj, duration, branch=target_branch
            )
            if not is_within_avail:
                slots.append({
                    'date': date_str,
                    'day_name': day_name,
                    'time': start_time_str,
                    'status': 'BOOKED'
                })
                continue
            
            # 2. Check if there's a conflicting appointment on this date/time
            conflicting = booked_qs.filter(
                date=target_date,
            )
            
            is_booked = False
            for apt in conflicting:
                apt_start_min = apt.start_time.hour * 60 + apt.start_time.minute
                apt_end_min = apt.end_time.hour * 60 + apt.end_time.minute
                
                if start_minutes < apt_end_min and end_minutes > apt_start_min:
                    is_booked = True
                    break

            # 3. Check if there's a block appointment conflict
            if not is_booked:
                block_qs = BlockAppointment.objects.filter(
                    date=target_date,
                    is_deleted=False,
                    clinic__in=customer_clinics,
                )
                if practitioner_obj:
                    block_qs = block_qs.filter(BlockAppointment.affecting(practitioner_obj)).distinct()
                for blk in block_qs:
                    b_start = blk.start_time.hour * 60 + blk.start_time.minute
                    b_end = blk.end_time.hour * 60 + blk.end_time.minute
                    if start_minutes < b_end and end_minutes > b_start:
                        is_booked = True
                        break
            
            slots.append({
                'date': date_str,
                'day_name': day_name,
                'time': start_time_str,
                'status': 'BOOKED' if is_booked else 'AVAILABLE'
            })
        
        return Response({'slots': slots})

    # ── Create recurring appointments ─────────────────────────────────────────────
    @action(detail=False, methods=['post'], url_path='create_recurring')
    def create_recurring(self, request):
        """
        POST /api/appointments/create_recurring/
        Body: {
            service_id: number,
            duration_minutes: number,
            dates: string[],  // ["2024-01-15", "2024-01-22", ...]
            practitioner_id: number | null,
            start_time: "09:00",  // HH:MM format
            patient_id: number,
            clinic_id: number
        }
        Returns: {
            created: number,  // Number of appointments created
            appointments: [Appointment, ...]
        }
        """
        from datetime import time, timedelta, date
        from apps.clinics.models import Practitioner
        from apps.patients.models import Patient
        from apps.clinics.services.models import Service
        
        service_id = request.data.get('service_id')
        duration_minutes = request.data.get('duration_minutes', 60)
        dates = request.data.get('dates', [])
        practitioner_id = request.data.get('practitioner_id')
        start_time_str = request.data.get('start_time')
        patient_id = request.data.get('patient_id')
        clinic_id = request.data.get('clinic_id')
        patient_case_id = request.data.get('patient_case')
        
        logger.info(f"[DEBUG Backend] Payload received for create_recurring: dates={dates}, start_time={start_time_str}")

        # Validation
        if not all([service_id, dates, start_time_str, patient_id, clinic_id]):
            return Response(
                {'error': 'service_id, dates, start_time, patient_id, and clinic_id are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Parse start time
        try:
            start_time_obj = datetime.strptime(start_time_str, '%H:%M').time()
        except ValueError:
            return Response(
                {'error': 'Invalid time format. Use HH:MM.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Calculate end time. A non-numeric or out-of-day duration is a 400 (it raised a server error before).
        start_minutes = start_time_obj.hour * 60 + start_time_obj.minute
        try:
            duration_minutes = int(duration_minutes)
        except (TypeError, ValueError):
            duration_minutes = 0
        end_minutes = start_minutes + duration_minutes
        if duration_minutes <= 0 or end_minutes >= 24 * 60:
            return Response(
                {'error': 'duration_minutes must be a positive number of minutes that ends the same day.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        end_time_obj = time(end_minutes // 60, end_minutes % 60)

        # Get related objects. R-30 (SEC-27): every id must belong to the caller's own customer (main clinic and
        # its branches). Another customer's id is treated exactly like an unknown id, and all of them are checked
        # before the first appointment is created, so a rejected request saves nothing and sends nothing.
        from apps.common.clinic_scope import (
            user_customer_clinics, customer_patients, customer_practitioners, customer_services, customer_cases,
        )
        try:
            patient = customer_patients(request.user).get(pk=patient_id)
        except (Patient.DoesNotExist, ValueError, TypeError):
            return Response(
                {'error': 'Patient not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            clinic = user_customer_clinics(request.user).get(pk=clinic_id)
        except (Clinic.DoesNotExist, ValueError, TypeError):
            return Response(
                {'error': 'Clinic not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        practitioner = None
        if practitioner_id:
            try:
                practitioner = customer_practitioners(request.user).get(pk=practitioner_id)
            except (Practitioner.DoesNotExist, ValueError, TypeError):
                pass

        service = None
        if service_id:
            try:
                service = customer_services(request.user).get(pk=service_id)
            except (Service.DoesNotExist, ValueError, TypeError):
                pass

        patient_case = None
        if patient_case_id:
            from apps.patients.models import PatientCase
            try:
                patient_case = customer_cases(request.user).get(pk=patient_case_id)
            except (PatientCase.DoesNotExist, ValueError, TypeError):
                pass
            if patient_case is not None and patient_case.patient_id != patient.id:
                return Response(
                    {'error': 'The selected case does not belong to the selected patient.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # S3-A (SEC-28): the series' branch, client and practitioner must be within the branches whose Diary the user
        # may change, checked before the first appointment is created. Superseded (2026-12-08): recurring bookings had
        # no branch check at all, not even the view-only one single bookings applied.
        from rest_framework.exceptions import ValidationError as DRFValidationError
        self._check_diary_write_branch(clinic)
        reference_errors = diary_write_reference_errors(request.user, patient=patient, practitioner=practitioner)
        if reference_errors:
            raise DRFValidationError(reference_errors)

        # Parse dates
        generated_dates = []
        for d_str in dates:
            try:
                dt_obj = datetime.strptime(d_str, '%Y-%m-%d').date()
                generated_dates.append(dt_obj)
            except ValueError:
                pass
        
        logger.info(f"[DEBUG Backend] Total generated/parsed dates: {len(generated_dates)}")
        logger.info(f"[DEBUG Backend] Generated dates: {[str(d) for d in generated_dates]}")

        # Final pre-production audit (2026-12-09): every date must pass the checks a single booking passes
        # (AppointmentSerializer.validate): the practitioner's working hours at this branch, and no overlap with the
        # practitioner's scheduled, confirmed, checked-in or in-progress appointments. If any date fails, nothing is
        # created and the dates are listed. Superseded (2026-12-09): the series was saved without either check, so a
        # stale or failed preview (the form then sends every date) double-booked the practitioner.
        from apps.appointments.availability_service import new_booking_party_errors, recurring_unavailable_dates
        # O-4: a series is a set of new bookings: an archived client or an inactive practitioner is refused.
        party_errors = new_booking_party_errors(patient, practitioner)
        if party_errors:
            return Response(
                {'error': ' '.join(party_errors.values()), **party_errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        generated_dates = sorted(set(generated_dates))
        unavailable = recurring_unavailable_dates(
            practitioner, clinic, generated_dates, start_time_obj, end_time_obj, duration_minutes,
        )
        if unavailable:
            return Response(
                {
                    'error': 'Some dates are not available. Check availability again; nothing was booked.',
                    'unavailable_dates': unavailable,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Create appointments
        created_appointments = []
        logger.info(f"[DEBUG Backend] Appointments queued for insert: {len(generated_dates)}")

        # One transaction: a failure part-way saves none of the series (socket events are sent after the commit).
        with transaction.atomic():
            for appt_date in generated_dates:
                appointment = Appointment.objects.create(
                    clinic=clinic,
                    patient=patient,
                    patient_case=patient_case,
                    practitioner=practitioner,
                    service=service,
                    appointment_type=service.name if service else 'INITIAL',
                    status='SCHEDULED',
                    date=appt_date,
                    start_time=start_time_obj,
                    end_time=end_time_obj,
                    duration_minutes=duration_minutes,
                    chief_complaint=service.name if service else '',
                    created_by=request.user,
                    updated_by=request.user,
                )
                created_appointments.append(appointment)
                # Emit a lightweight calendar event for this new appointment so
                # connected clients update instantly without a full refetch.
                try:
                    data = AppointmentSerializer(appointment, context={'request': request}).data
                    emit_calendar_event(appointment.clinic_id, 'APPOINTMENT_CREATED', dict(data))   # S3-F
                except Exception:
                    logger.exception('Failed to emit APPOINTMENT_CREATED for recurring appt #%s', getattr(appointment, 'id', '?'))

        logger.info(f"[DEBUG Backend] Appointments successfully inserted: {len(created_appointments)}")
        
        # Serialize the created appointments
        serializer = AppointmentSerializer(created_appointments, many=True, context={'request': request})
        
        return Response({
            'created': len(created_appointments),
            'appointments': serializer.data
        })

    # ── Practitioners list (existing) ─────────────────────────────────────────
    @action(detail=False, methods=['get'])
    def practitioners(self, request):
        from apps.clinics.models import Practitioner
        from apps.accounts.models import UserBranchAccess
        from apps.accounts.utils.schedule import schedule_from_accesses
        from . import practitioner_cache

        user = request.user
        if not user.clinic:
            return Response({'practitioners': []})

        main_clinic    = user.clinic.main_clinic
        clinic_branch_param = request.query_params.get('clinic_branch', '')

        # The prefix was bumped when the roles were renamed (OWNER / BRANCH_MANAGER) so cached lists with old codes are
        # never served. P2 (2026-12-08): the key also carries the customer's version, replaced whenever a practitioner,
        # user, clinic access row or clinic of the customer is saved or deleted (practitioner_cache.py).
        cache_key = practitioner_cache.cache_key(main_clinic.id, clinic_branch_param)
        cached    = cache.get(cache_key)
        if cached is not None:
            return Response(cached)

        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        base_qs = Practitioner.objects.filter(
            Q(clinic_id__in=all_branch_ids) |
            Q(user__branch_accesses__branch_id__in=all_branch_ids, user__branch_accesses__is_active=True),
            user__is_active=True,
            user__is_deleted=False,
            # Exclude soft-deleted Practitioner profiles — this covers the case
            # where an Owner+Practitioner user has their PRACTITIONER role removed
            # (the profile is soft-deleted in UserViewSet.update) but the User row
            # still exists.  Without this filter those stale profiles would be
            # returned and the user would keep appearing in the Diary filter.
            is_deleted=False,
            # FIX: Also ensure the user still has PRACTITIONER in their roles.
            # This is the authoritative check - even if the Practitioner profile
            # exists, if the user no longer has PRACTITIONER role, don't show them.
            user__roles__contains=['PRACTITIONER'],
        ).select_related('user', 'clinic', 'user__clinic_branch').distinct()
        # P2 (2026-12-08): the debug loop that logged every practitioner's email and roles on each uncached request
        # was removed (personal data in logs, and one extra query).

        if clinic_branch_param:
            try:
                branch_id = int(clinic_branch_param)
            except ValueError:
                return Response({'practitioners': []})

            base_qs = base_qs.filter(
                Q(user__branch_accesses__branch_id=branch_id, user__branch_accesses__is_active=True) |
                (Q(user__clinic_branch_id=branch_id) & ~Q(user__branch_accesses__branch_id=branch_id, user__branch_accesses__is_active=False)) |
                Q(clinic_id=branch_id, user__clinic_branch__isnull=True) |
                # Owner+Practitioner users have no branch restriction — they should
                # appear in every branch view so they can be selected as a practitioner
                # regardless of which branch tab the admin is viewing.
                Q(user__clinic_branch__isnull=True, user__roles__contains=['OWNER'])
            ).distinct()

        branch_id_num = None
        if clinic_branch_param:
            try:
                branch_id_num = int(clinic_branch_param)
            except ValueError:
                pass

        # P2 (2026-12-08): every practitioner's active clinic rows in one query, in the model's order (clinic name),
        # instead of two or three queries per practitioner. Same rows, same order, same output.
        base_qs = base_qs.prefetch_related(Prefetch(
            'user__branch_accesses',
            queryset=UserBranchAccess.objects.filter(is_active=True).select_related('branch'),
            to_attr='p2_active_accesses',
        ))

        practitioners_data = []
        for p in base_qs:
            active_accesses = p.user.p2_active_accesses
            # Resolve branch-specific availability if branch filter is applied
            avail = p.availability
            if branch_id_num:
                uba = next((a for a in active_accesses if a.branch_id == branch_id_num), None)
                if uba and (uba.duty_schedule or uba.duty_days):
                    avail = uba.availability
            else:
                # All branches: the hours come from the active clinic rows (the source of truth), not
                # the combined copy on the profile, which can lag behind them.
                rows = schedule_from_accesses(p.user, accesses=active_accesses)
                if rows:
                    avail = {**avail, 'duty_schedule': rows}

            assigned_branches = [{'branch_id': a.branch_id, 'branch__name': a.branch.name} for a in active_accesses]

            practitioners_data.append({
                'id':                 p.id,
                # The user behind the practitioner: Block Events list people by user id.
                'user_id':            p.user_id,
                'name':               p.user.get_full_name(),
                'email':              p.user.email,
                'specialization':     p.specialization or None,
                'clinic_id':          p.clinic_id,
                'clinic_name':        p.clinic.name if p.clinic else None,
                'clinic_branch_id':   branch_id_num or p.user.clinic_branch_id,
                'clinic_branch_name': p.user.clinic_branch.name
                                      if p.user.clinic_branch else None,
                'availability':       avail,
                'role':               'PRACTITIONER',
                'roles':              p.user.get_effective_roles() if p.user.roles else ['PRACTITIONER'],
                # ── Discipline is stored on the Practitioner profile, not the User. ──
                # Without this field the frontend AppointmentView receives undefined
                # for practitioner.discipline and incorrectly shows the
                # "no discipline configured" warning even when one is set.
                'discipline':         p.discipline or None,
                'assigned_branches':  assigned_branches,
            })

        # ── Also include STAFF users so they appear in the diary filter ──
        from apps.accounts.models import User as UserModel
        # Use roles__contains to correctly match multi-role users who have STAFF
        # in their roles array, rather than relying only on the primary `role` field.
        staff_qs = UserModel.objects.filter(
            clinic_id__in=all_branch_ids,
            roles__contains=['STAFF'],
            is_active=True,
            is_deleted=False,
        ).exclude(
            # Exclude users already listed as PRACTITIONERs to avoid duplicates
            roles__contains=['PRACTITIONER'],
        ).exclude(
            # FIX: Also exclude users who have a non-soft-deleted Practitioner profile.
            # When PRACTITIONER role is removed, the user becomes STAFF but their
            # Practitioner profile is soft-deleted. We must not show them in
            # the filter as STAFF because they were a practitioner.
            practitioner_profile__isnull=False,
            practitioner_profile__is_deleted=False,
        ).select_related('clinic_branch', 'clinic')

        if clinic_branch_param:
            try:
                branch_id = int(clinic_branch_param)
            except ValueError:
                branch_id = None
            if branch_id:
                staff_qs = staff_qs.filter(
                    Q(clinic_branch_id=branch_id) |
                    Q(branch_accesses__branch_id=branch_id, branch_accesses__is_active=True) |
                    Q(clinic_id=branch_id, clinic_branch__isnull=True)
                ).distinct()

        default_days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']
        for staff_user in staff_qs:
            practitioners_data.append({
                # Use negative user id to avoid collision with Practitioner ids
                'id':                 f'staff-{staff_user.id}',
                'user_id':            staff_user.id,
                'name':               staff_user.get_full_name(),
                'email':              staff_user.email,
                'specialization':     None,
                'clinic_id':          staff_user.clinic_id,
                'clinic_name':        staff_user.clinic.name if staff_user.clinic else None,
                'clinic_branch_id':   staff_user.clinic_branch_id,
                'clinic_branch_name': staff_user.clinic_branch.name
                                      if staff_user.clinic_branch else None,
                'availability': {
                    'duty_days':        staff_user.duty_days or default_days,
                    'duty_start_time':  '08:00',
                    'duty_end_time':    '17:00',
                    'lunch_start_time': staff_user.lunch_start_time or '12:00',
                    'lunch_end_time':   staff_user.lunch_end_time or '13:00',
                    'duty_schedule':    staff_user.duty_schedule,
                },
                'role':  'STAFF',
                'roles': staff_user.get_effective_roles() if staff_user.roles else ['STAFF'],
            })

        result = {'practitioners': practitioners_data}
        cache.set(cache_key, result, timeout=practitioner_cache.CACHE_SECONDS)  # 5 minutes, cleared on changes (P2)
        return Response(result)

    # ── Reminders (existing) ──────────────────────────────────────────────────
    @action(detail=True, methods=['post'], url_path='send_reminder')
    def send_reminder(self, request, pk=None):
        appointment = self.get_object()

        if appointment.status not in ['SCHEDULED', 'CONFIRMED']:
            return Response(
                {'detail': 'Reminders can only be sent for Scheduled or Confirmed appointments.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        channel = request.data.get('channel', 'both').lower()
        if channel not in ['email', 'sms', 'both']:
            return Response(
                {'detail': "channel must be 'email', 'sms', or 'both'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment.reminder_sent = False
        appointment.save(update_fields=['reminder_sent'])

        result = {}

        if channel in ['email', 'both']:
            if not getattr(appointment.patient, 'email', None):
                result['email'] = {'success': False, 'message': 'Patient has no email address on file.'}
            else:
                ok, msg = send_appointment_reminder_email(appointment)
                result['email'] = {'success': ok, 'message': msg or 'Sent successfully.'}

        if channel in ['sms', 'both']:
            ok, msg = send_appointment_reminder_sms(appointment)
            result['sms'] = {'success': ok, 'message': msg or 'Sent successfully.'}

        any_success = any(v.get('success') for v in result.values())
        return Response(
            result,
            status=status.HTTP_200_OK if any_success else status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @action(detail=False, methods=['post'], url_path='send_bulk_reminders')
    def send_bulk_reminders_action(self, request):
        if not request.user.is_owner:
            return Response({'detail': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        date_str = request.data.get('date')
        channel  = request.data.get('channel', 'both').lower()

        if channel not in ['email', 'sms', 'both']:
            return Response(
                {'detail': "channel must be 'email', 'sms', or 'both'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if date_str:
            try:
                from datetime import datetime
                target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                return Response(
                    {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            from datetime import timedelta
            target_date = timezone.now().date() + timedelta(days=1)

        user   = request.user
        clinic = user.clinic
        if not clinic:
            return Response({'detail': 'User has no clinic.'}, status=400)

        main_clinic    = clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))

        qs = Appointment.objects.filter(
            clinic_id__in=all_branch_ids,
            date=target_date,
            status__in=['SCHEDULED', 'CONFIRMED'],
            reminder_sent=False,
            is_deleted=False,
        ).select_related('patient', 'practitioner__user', 'clinic', 'location')

        if channel == 'both':
            summary = send_bulk_all_reminders(qs)
        elif channel == 'email':
            raw     = send_bulk_reminders(qs)
            summary = {'email': raw}
        else:
            from apps.appointments.sms_service import send_bulk_sms_reminders
            raw     = send_bulk_sms_reminders(qs)
            summary = {'sms': raw}

        return Response({'target_date': str(target_date), 'channel': channel, **summary})

    # ── Today's Arrivals ─────────────────────────────────────────────────────────
    @action(detail=False, methods=['get'], url_path='calendar')
    def calendar(self, request):
        """
        GET /api/appointments/calendar/?start_date=&end_date=[&clinic_branch=][&practitioner=]   (P2a, 2026-12-08)

        Every appointment of the range in one response, for the Diary grid: the same scope as the list (customer
        family, archived cases and patients excluded, validate_diary_branch, the active-practitioner rule), CANCELLED
        excluded (the grid never shows them), ordered by date, start time and id. At most CALENDAR_MAX_APPOINTMENTS
        rows; above that `truncated` is true and `count` gives the full number.
        """
        required_date_range(request.query_params)   # get_queryset applies the dates; here both are required
        queryset = self.get_queryset().exclude(status='CANCELLED').order_by('date', 'start_time', 'id')
        rows = list(queryset[:CALENDAR_MAX_APPOINTMENTS + 1])
        truncated = len(rows) > CALENDAR_MAX_APPOINTMENTS
        if truncated:
            rows = rows[:CALENDAR_MAX_APPOINTMENTS]
        serializer = AppointmentCalendarSerializer(rows, many=True, context=self.get_serializer_context())
        return Response({
            'count': queryset.count() if truncated else len(rows),
            'limit': CALENDAR_MAX_APPOINTMENTS,
            'truncated': truncated,
            'results': serializer.data,
        })

    @action(detail=False, methods=['get'], url_path='today-arrivals')
    def today_arrivals(self, request):
        """
        GET /api/appointments/today-arrivals/
        Returns appointments with arrival_status='ARRIVED' for today.
        Uses Philippine timezone (UTC+8) to determine today's date.
        """
        user = request.user
        if not user.clinic:
            return Response([])

        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        # Get today's date in Philippine timezone (UTC+8)
        # This ensures consistency with the frontend's Philippine date
        import pytz
        ph_tz = pytz.timezone('Asia/Manila')
        today = datetime.now(ph_tz).date()

        # S3-D (owner policy, 2026-12-09): the Owner sees the whole clinic family; everyone else only the branches
        # whose Diary they may open (the Diary read list: own branches plus a Branch Manager's extra branches at View
        # or Edit). Superseded (2026-12-09): every user saw the arrivals of every branch of the family (B-4).
        read_branch_ids = get_diary_branch_ids(user, write=False)
        if read_branch_ids is not None:
            all_branch_ids = [b for b in all_branch_ids if b in set(read_branch_ids)]

        # Query appointments with ARRIVED status for today.
        # O-5 (2026-12-09): a cancelled appointment leaves the active list even if the client had arrived; its arrival
        # status and history are kept on the record. O-4: archived clients' arrivals are listed like any other.
        # Superseded (2026-12-09): cancelled-after-arrival appointments stayed listed, archived clients were hidden.
        appointments = Appointment.objects.filter(
            clinic_id__in=all_branch_ids,
            is_deleted=False,
            date=today,
            arrival_status='ARRIVED',
        ).exclude(status='CANCELLED').select_related(
            'patient', 'practitioner__user', 'clinic', 'service'
        ).order_by('start_time', 'id')

        # P2d (F-35): the panel's fields only, without per-row queries. Same rows and order (id breaks ties).
        serializer = ArrivalSerializer(appointments, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='daily_stats')
    def daily_stats(self, request):
        """
        GET /api/appointments/daily_stats/?start_date=2026-07-01&end_date=2026-07-07&clinic_branch=1
        Returns daily occupancy stats for calendar day footers.
        """
        from datetime import datetime
        from apps.appointments.occupancy_service import get_occupancy_stats
        
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')
        branch_id = request.query_params.get('clinic_branch')
        
        if not start_date_str or not end_date_str or not branch_id:
            return Response({"error": "start_date, end_date, and clinic_branch are required."}, status=400)
            
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
            branch_id = int(branch_id)
        except ValueError:
            return Response({"error": "Invalid date or branch format."}, status=400)
        if end_date < start_date:
            return Response({"error": "end_date must be on or after start_date."}, status=400)
        if (end_date - start_date).days + 1 > DAILY_STATS_MAX_DAYS:
            return Response({"error": f"The date range can cover at most {DAILY_STATS_MAX_DAYS} days."}, status=400)

        # SEC-30: the branch must belong to the caller's customer (main clinic and branches, inactive included).
        # A foreign id and an id that does not exist get the same answer. Branch rules inside the family are S3.
        if not user_customer_clinics(request.user).filter(pk=branch_id).exists():
            return Response({"error": "Clinic branch not found."}, status=404)
        # S3-D (owner policy, 2026-12-09): inside the family, only a branch whose Diary the user may open (403
        # otherwise; the Owner may open every branch). Superseded (2026-12-09): any branch of the family.
        validate_diary_branch(request.user, branch_id, write=False)

        # Optional practitioner filter (the service only counts practitioners of branch_id)
        prac_id_str = request.query_params.get('practitioner')
        practitioner_ids = [int(prac_id_str)] if prac_id_str and prac_id_str.isdigit() else None

        stats = get_occupancy_stats(branch_id, start_date, end_date, practitioner_ids)
        return Response(stats)


# ── Other ViewSets (unchanged) ────────────────────────────────────────────────

# Read-only: hours are set per clinic through the user update, which checks overlaps across clinics.
class PractitionerScheduleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset           = PractitionerSchedule.objects.all().select_related('practitioner__user', 'location')
    serializer_class   = PractitionerScheduleSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend]
    filterset_class    = PractitionerScheduleFilter

    def get_queryset(self):
        # SEC-32: the Owner used to get every customer's schedules. Owners now get their own customer (main
        # clinic and branches, inactive included); other roles keep their own clinic. The location must be in
        # the same customer too.
        user = self.request.user
        customer = user_customer_clinics(user)
        queryset = self.queryset.filter(practitioner__clinic__in=customer, location__clinic__in=customer)
        if user.is_owner:
            return queryset
        return queryset.filter(practitioner__clinic=user.clinic)


class AppointmentReminderViewSet(viewsets.ReadOnlyModelViewSet):
    queryset           = AppointmentReminder.objects.all().select_related('appointment')
    serializer_class   = AppointmentReminderSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend]
    filterset_class    = AppointmentReminderFilter

    def get_queryset(self):
        # SEC-32: same customer boundary as schedules, on the appointment and on its patient.
        user = self.request.user
        customer = user_customer_clinics(user)
        queryset = self.queryset.filter(appointment__clinic__in=customer, appointment__patient__clinic__in=customer)
        if user.is_owner:
            return queryset
        return queryset.filter(appointment__clinic=user.clinic)


class AppointmentPrintViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class   = AppointmentPrintSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend, filters.OrderingFilter, filters.SearchFilter]
    filterset_class    = AppointmentFilter
    ordering_fields    = ['date', 'start_time', 'patient__last_name', 'status']
    ordering           = ['date', 'start_time']
    search_fields      = ['patient__first_name', 'patient__last_name', 'patient__patient_number']

    def get_queryset(self):
        user = self.request.user
        if not user.clinic:
            return Appointment.objects.none()

        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        return (
            Appointment.objects
            .filter(
                clinic_id__in=all_branch_ids,
                is_deleted=False,
                patient__is_archived=False,
            )
            .select_related('patient', 'practitioner__user', 'clinic', 'location')
        )

    @action(detail=False, methods=['get'], url_path='summary')
    def summary(self, request):
        qs = self.filter_queryset(self.get_queryset())

        from django.db.models import Count
        counts = (
            qs.values('status')
            .annotate(count=Count('id'))
            .order_by('status')
        )
        total = qs.count()

        return Response({
            'total':    total,
            'by_status': {row['status']: row['count'] for row in counts},
        })


# ── Block Appointment ViewSet ────────────────────────────────────────────────────

class BlockAppointmentViewSet(DiaryBranchScopeMixin, viewsets.ModelViewSet):
    """
    CRUD operations for Block Appointments (events that block time slots).
    
    - All authenticated users can create, view, update, and delete block appointments.
    - Users only see events they have access to (visibility_type='ALL' or they're in visible_to_users).
    - Creators always see their own events regardless of visibility settings.
    """

    # P2f (2026-12-08): modified_by joined (read for modified_by_name on every row); stable ordering with the id last.
    queryset = BlockAppointment.objects.filter(is_deleted=False).select_related(
        'clinic', 'created_by', 'modified_by'
    ).prefetch_related('visible_to_users')
    serializer_class = BlockAppointmentSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, StableOrderingFilter]
    filterset_fields = ['clinic', 'date']
    ordering_fields = ['date', 'start_time', 'created_at']
    ordering = ['-date', '-start_time']

    def get_queryset(self):
        """
        Filter queryset to show only events the user has access to:
        1. Events with visibility_type='ALL'
        2. Events where user is in visible_to_users
        3. Events created by the user (creator always sees their events)
        Also filtered by clinic branches the user has access to.
        """
        from django.db.models import Q
        user = self.request.user

        if not user.clinic:
            return self.queryset.none()

        main_clinic = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )

        # Base filter: clinic branches
        queryset = self.queryset.filter(clinic_id__in=all_branch_ids)

        # Uniform visibility filter — applies to ALL roles including Admin/Staff.
        # Visibility rules are determined by visibility_type, not by user role:
        #   ALL      → visible to every user
        #   SELECTED → visible only to users in visible_to_users
        #   SELF     → visible only to the creator
        #   creator  → always sees (and can edit) what they created, whether or not they are blocked by it
        queryset = queryset.filter(
            Q(visibility_type='ALL') |
            Q(visibility_type='SELECTED', visible_to_users=user) |
            Q(visibility_type='SELF', created_by=user) |
            Q(created_by=user)
        ).distinct()

        # Filter by specific clinic branch
        clinic_branch_param = self.request.query_params.get('clinic_branch')
        if clinic_branch_param:
            try:
                branch_id = int(clinic_branch_param)
                if branch_id in all_branch_ids:
                    validate_diary_branch(user, branch_id, write=self._diary_write())
                    queryset = queryset.filter(clinic_id=branch_id)
                else:
                    return self.queryset.none()
            except (ValueError, TypeError):
                pass
        else:
            # If no branch specified, enforce practitioner scope across all returned data
            practitioner_branches, is_restricted = validate_diary_branch(user, write=self._diary_write())
            if is_restricted:
                if practitioner_branches:
                    queryset = queryset.filter(clinic_id__in=practitioner_branches)
                else:
                    return self.queryset.none()

        # Filter by date range (400 on an invalid or reversed range, SEC-31)
        start_date, end_date = query_date_range(self.request.query_params)

        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)

        return queryset

    def get_serializer_class(self):
        """Use different serializers for create/update vs retrieve"""
        if self.action in ['create', 'update', 'partial_update']:
            return BlockAppointmentCreateSerializer
        return BlockAppointmentSerializer

    # The write serializer has no id or display fields; always answer with the read serializer.
    def _read(self, block):
        return BlockAppointmentSerializer(block, context=self.get_serializer_context()).data

    def create(self, request, *args, **kwargs):
        # View-only access to a branch's Diary is reported as such before anything else is validated.
        # S3-A: looked up inside the caller's customer only, so another customer's id (or a malformed one) is left to
        # the serializer and answers "does not exist" like an unknown id (R-30), never 403.
        clinic_id = request.data.get('clinic')
        if clinic_id and str(clinic_id).isdigit():
            self._check_diary_write_branch(user_customer_clinics(request.user).filter(pk=int(clinic_id)).first())
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(self._read(serializer.instance), status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(self._read(serializer.instance))

    def perform_create(self, serializer):
        """Set created_by and broadcast BLOCK_CREATED event."""
        # S3-A: the branch must be one the user may change. The practitioner and the selected users were checked by
        # the serializer (blockable_practitioner_ids follows the same branches).
        self._check_diary_write_branch(serializer.validated_data.get('clinic'))
        block = serializer.save(created_by=self.request.user)
        try:
            data = BlockAppointmentSerializer(block, context={'request': self.request}).data
            emit_calendar_event(block.clinic_id, 'BLOCK_CREATED', dict(data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for block #%s: %s', block.id, exc)

    def perform_update(self, serializer):
        """Set modified_by and broadcast BLOCK_UPDATED event."""
        self._check_diary_write_move(serializer.instance, serializer.validated_data)   # S3-A: from and to
        old_clinic_id = serializer.instance.clinic_id
        block = serializer.save(modified_by=self.request.user)
        try:
            # S3-F: to the block's branch; on a move the old branch gets only BLOCK_DELETED with the id.
            data = BlockAppointmentSerializer(block, context={'request': self.request}).data
            emit_calendar_event(block.clinic_id, 'BLOCK_UPDATED', dict(data), previous_clinic_id=old_clinic_id)
        except Exception as exc:
            logger.warning('Calendar WS emit failed for block #%s: %s', block.id, exc)

    def perform_destroy(self, instance):
        """Emit BLOCK_DELETED before soft-deleting the block appointment."""
        try:
            emit_calendar_event(   # S3-F: to the block's branch
                instance.clinic_id,
                'BLOCK_DELETED',
                {'id': instance.id, 'clinic': instance.clinic_id},
            )
        except Exception as exc:
            logger.warning('Calendar WS emit failed for block delete #%s: %s', instance.id, exc)
        super().perform_destroy(instance)

    # ── Custom action: Get block appointments for calendar ───────────────────────
    @action(detail=False, methods=['get'], url_path='calendar')
    def calendar_events(self, request):
        """
        Get block appointments formatted for calendar display.
        Query params: start_date, end_date (both required, P2), clinic_branch

        Unpaginated: every block of the range the user may see. P2 (2026-12-08): both dates are required so the
        response is always bounded by the range; the Diary is the only caller.
        """
        required_date_range(request.query_params)
        queryset = self.filter_queryset(self.get_queryset())
        serializer = BlockAppointmentSerializer(queryset, many=True)
        return Response(serializer.data)


# ── Calendar Note ViewSet ─────────────────────────────────────────────────────

class CalendarNoteViewSet(DiaryBranchScopeMixin, viewsets.ModelViewSet):
    """CRUD for lightweight calendar sticky notes."""

    serializer_class   = CalendarNoteSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend]
    filterset_fields   = ['clinic', 'date']

    def get_queryset(self):
        user = self.request.user
        if not user.clinic:
            return CalendarNote.objects.none()

        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        # P2f (2026-12-08): the users behind created_by_name / modified_by_name are joined, and the id is the last
        # ordering key (Meta ordering is date and start time only), so pages never repeat or skip a note.
        qs = (
            CalendarNote.objects.filter(clinic_id__in=all_branch_ids)
            .select_related('created_by', 'modified_by')
            .order_by(*with_tiebreaker(CalendarNote._meta.ordering))
        )

        start_date, end_date = query_date_range(self.request.query_params)  # 400 when invalid (SEC-31)
        if start_date:
            qs = qs.filter(date__gte=start_date)
        if end_date:
            qs = qs.filter(date__lte=end_date)

        clinic_branch_param = self.request.query_params.get('clinic_branch')
        if clinic_branch_param:
            try:
                branch_id = int(clinic_branch_param)
                if branch_id in all_branch_ids:
                    validate_diary_branch(user, branch_id, write=self._diary_write())
                    qs = qs.filter(clinic_id=branch_id)
                else:
                    return CalendarNote.objects.none()
            except (ValueError, TypeError):
                pass
        else:
            # If no branch specified, enforce practitioner scope across all returned data
            practitioner_branches, is_restricted = validate_diary_branch(user, write=self._diary_write())
            if is_restricted:
                if practitioner_branches:
                    qs = qs.filter(clinic_id__in=practitioner_branches)
                else:
                    return CalendarNote.objects.none()

        practitioner_param = self.request.query_params.get('practitioner')
        if practitioner_param:
            try:
                practitioner_id = int(practitioner_param)
                qs = qs.filter(
                    Q(practitioner_id=practitioner_id) | Q(practitioner__isnull=True)
                )
            except (ValueError, TypeError):
                pass

        return qs

    @action(detail=False, methods=['get'], url_path='calendar')
    def calendar(self, request):
        """
        P2f (2026-12-08): every note of a range in one response, for the Diary (the paginated list returned only the
        first 20). Same scope, filters and fields as the list. Query params: start_date, end_date (both required),
        clinic_branch, practitioner.
        """
        required_date_range(request.query_params)
        queryset = self.filter_queryset(self.get_queryset())
        return Response(CalendarNoteSerializer(queryset, many=True, context=self.get_serializer_context()).data)

    def perform_create(self, serializer):
        # S3-A: the branch and a chosen practitioner must be within the branches the user may change.
        self._check_diary_write_branch(serializer.validated_data.get('clinic'))
        self._check_diary_write_references(serializer.validated_data, fields=('practitioner',))
        note = serializer.save(created_by=self.request.user, modified_by=self.request.user)
        try:
            data = CalendarNoteSerializer(note).data
            emit_calendar_event(note.clinic_id, 'NOTE_CREATED', dict(data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for note #%s: %s', note.id, exc)

    def perform_update(self, serializer):
        self._check_diary_write_move(serializer.instance, serializer.validated_data)   # S3-A: from and to
        self._check_diary_write_references(serializer.validated_data, serializer.instance, fields=('practitioner',))
        old_clinic_id = serializer.instance.clinic_id
        note = serializer.save(modified_by=self.request.user)
        try:
            # S3-F: to the note's branch; on a move the old branch gets only NOTE_DELETED with the id.
            data = CalendarNoteSerializer(note).data
            emit_calendar_event(note.clinic_id, 'NOTE_UPDATED', dict(data), previous_clinic_id=old_clinic_id)
        except Exception as exc:
            logger.warning('Calendar WS emit failed for note #%s: %s', note.id, exc)

    def perform_destroy(self, instance):
        try:
            emit_calendar_event(   # S3-F: to the note's branch
                instance.clinic_id,
                'NOTE_DELETED',
                {'id': instance.id, 'clinic': instance.clinic_id},
            )
        except Exception as exc:
            logger.warning('Calendar WS emit failed for note delete #%s: %s', instance.id, exc)
        instance.delete()


# ── Public Rebooking Views (no auth required) ─────────────────────────────────

class PublicRebookingSlotsView(APIView):
    """
    GET /api/appointments/rebook/<uuid:token>/slots/?date=YYYY-MM-DD — return available slots.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def _get_valid_link(self, token):
        """Return RebookingLink or None if invalid."""
        try:
            link = RebookingLink.objects.select_related(
                'patient', 'appointment__practitioner__user',
                'appointment__clinic', 'appointment__service',
            ).get(token=token)
        except RebookingLink.DoesNotExist:
            return None, Response(
                {'detail': 'Invalid rebooking link.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        if link.is_used:
            return None, Response(
                {'detail': 'This rebooking link has already been used.', 'code': 'used'},
                status=status.HTTP_410_GONE,
            )
        if link.is_expired:
            return None, Response(
                {'detail': 'This rebooking link has expired.', 'code': 'expired'},
                status=status.HTTP_410_GONE,
            )
        return link, None

    def get(self, request, token: str):
        """GET /api/appointments/rebook/<uuid:token>/slots/?date=YYYY-MM-DD — return available slots."""
        from datetime import date as date_type, time
        from apps.clinics.models import Practitioner
        from apps.appointments.models import Appointment, BlockAppointment

        link, err = self._get_valid_link(token)
        if err:
            return err

        date_str = request.query_params.get('date')
        if not date_str:
            return Response({'detail': 'date query param is required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            target_date = date_type.fromisoformat(date_str)
        except ValueError:
            return Response({'detail': 'Invalid date format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)

        # Clinic-local date (settings.TIME_ZONE, Asia/Manila). Superseded (2026-12-09): the server's own date.
        if target_date < timezone.localdate():
            return Response({'date': date_str, 'slots': []})

        appt = link.appointment
        clinic = appt.clinic
        practitioner = appt.practitioner or getattr(appt.patient_case, 'primary_practitioner', getattr(appt.patient, 'primary_practitioner', None))
        service = appt.service
        duration = appt.duration_minutes or (service.duration_minutes if service else 60)

        from apps.appointments.availability_service import (
            generate_available_slots, new_booking_party_errors, public_booking_busy_ranges,
        )
        # O-4: no slots for an archived client or an inactive practitioner (the booking would be refused).
        if new_booking_party_errors(appt.patient, practitioner):
            return Response({'date': date_str, 'slots': []})

        # O-6 (2026-12-09): the same busy time and the same branch hours as the booking itself (see the POST).
        # Superseded (2026-12-09): an own block rule, archived clients skipped, and the practitioner's hours at any
        # branch (no branch passed), so offered slots could differ from what the POST accepts.
        available = generate_available_slots(
            practitioner=practitioner,
            target_date=target_date,
            duration_minutes=duration,
            booked_ranges=public_booking_busy_ranges(practitioner, clinic, target_date, exclude_appointment_id=appt.id),
            slot_interval=15,
            branch=clinic,
        )

        return Response({'date': date_str, 'slots': available})


class PublicRebookingLinkView(APIView):
    """
    GET  /api/appointments/rebook/<uuid:token>/  — validate token & return prefill data
    POST /api/appointments/rebook/<uuid:token>/  — submit rebooking
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def _get_valid_link(self, token):
        """Return RebookingLink or None if invalid."""
        try:
            link = RebookingLink.objects.select_related(
                'patient', 'appointment__practitioner__user',
                'appointment__clinic', 'appointment__service',
            ).get(token=token)
        except RebookingLink.DoesNotExist:
            return None, Response(
                {'detail': 'Invalid rebooking link.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        if link.is_used:
            return None, Response(
                {'detail': 'This rebooking link has already been used.', 'code': 'used'},
                status=status.HTTP_410_GONE,
            )
        if link.is_expired:
            return None, Response(
                {'detail': 'This rebooking link has expired.', 'code': 'expired'},
                status=status.HTTP_410_GONE,
            )
        appt = link.appointment
        if appt.confirmation_status == 'CONFIRMED' or appt.status == 'CONFIRMED':
            return None, Response(
                {
                    'detail': 'This appointment has already been confirmed.',
                    'code': 'already_confirmed',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )
            
        if appt.confirmation_status == 'CANCELLED' or appt.status == 'CANCELLED':
            return None, Response(
                {
                    'detail': 'This appointment was already cancelled.',
                    'code': 'already_cancelled',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        return link, None

    def get(self, request, token):
        link, err = self._get_valid_link(token)
        if err:
            return err

        appt = link.appointment
        return Response({
            'patient_first_name': link.patient.first_name,
            'service_name':       appt.service.name if appt.service else appt.appointment_type,
            'service_id':        appt.service_id,
            'practitioner_name':  (
                appt.practitioner.user.get_full_name()
                if appt.practitioner else 'Any Available'
            ),
            'practitioner_id':  appt.practitioner_id,
            'clinic_name':        appt.clinic.name if appt.clinic else '',
            'clinic_id':         appt.clinic_id,
            'original_date':      str(appt.date),
            'original_start_time': appt.start_time.strftime('%H:%M'),
            'duration_minutes':  appt.duration_minutes,
            'expires_at':         link.expires_at.isoformat(),
        })

    def post(self, request, token):
        link, err = self._get_valid_link(token)
        if err:
            return err

        date_str       = request.data.get('date', '').strip()
        start_time_str = request.data.get('start_time', '').strip()
        end_time_str   = request.data.get('end_time', '').strip()

        if not date_str or not start_time_str or not end_time_str:
            return Response(
                {'detail': 'date, start_time, and end_time are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            new_date       = datetime.strptime(date_str, '%Y-%m-%d').date()
            new_start_time = datetime.strptime(start_time_str, '%H:%M').time()
            new_end_time   = datetime.strptime(end_time_str, '%H:%M').time()
        except ValueError:
            return Response(
                {'detail': 'Invalid date/time format. Use YYYY-MM-DD and HH:MM.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        original = link.appointment
        old_date_str = str(original.date)
        old_time_str = original.start_time.strftime('%H:%M')

        duration = (
            original.duration_minutes
            if original.duration_minutes
            else int((datetime.combine(new_date, new_end_time) -
                      datetime.combine(new_date, new_start_time)).total_seconds() // 60)
        )

        practitioner = original.practitioner or getattr(original.patient_case, 'primary_practitioner', getattr(original.patient, 'primary_practitioner', None))

        from apps.appointments.availability_service import (
            is_appointment_within_availability, minutes_to_time, new_booking_party_errors, public_booking_busy_ranges,
            time_to_minutes,
        )

        # The server decides the end: start + the appointment's duration (the hours check uses that duration).
        # Superseded (2026-12-09): the end time sent by the browser was stored, unchecked against the duration.
        if original.duration_minutes:
            end_min = time_to_minutes(new_start_time) + int(original.duration_minutes)
            if end_min < 24 * 60:
                new_end_time = minutes_to_time(end_min)

        # Clinic-local date (settings.TIME_ZONE). A past date or an end before the start is refused (2026-12-09).
        if new_date < timezone.localdate() or new_end_time <= new_start_time:
            return Response(
                {'detail': 'Choose a future date and a valid time.', 'code': 'invalid_time'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # O-4: a rebooking is a new booking, so an archived client or an inactive practitioner is refused.
        party_errors = new_booking_party_errors(original.patient, practitioner)
        if party_errors:
            return Response(
                {'detail': 'This appointment cannot be rebooked online. Please contact the clinic.',
                 'code': 'not_bookable',
                 'clinic_email': original.clinic.email if original.clinic else '',
                 'clinic_phone': original.clinic.phone if original.clinic else ''},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Practitioner Availability & Duty End Time Validation ──────────────
        # (branch assignment and that branch's hours, O-1; split shifts and lunch as for every booking)
        is_valid_avail, avail_reason = is_appointment_within_availability(
            practitioner, new_date, new_start_time, duration, branch=original.clinic
        )
        if not is_valid_avail:
            return Response(
                {'detail': avail_reason, 'code': 'outside_availability'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Backend Conflict Enforcement (O-6: the shared rule, same as the slot list) ──
        new_start_min = time_to_minutes(new_start_time)
        new_end_min = time_to_minutes(new_end_time)
        has_conflict = any(
            new_start_min < b_end and new_end_min > b_start
            for b_start, b_end in public_booking_busy_ranges(
                practitioner, original.clinic, new_date, exclude_appointment_id=original.id,
            )
        )

        if has_conflict:
            return Response(
                {'detail': 'The selected time slot is no longer available.', 'code': 'conflict'},
                status=status.HTTP_409_CONFLICT,
            )
        # ────────────────────────────────────────────────────────────────────

        # Create a new appointment instead of mutating the original
        new_appointment = Appointment.objects.create(
            clinic=original.clinic,
            patient=original.patient,
            patient_case=original.patient_case,
            practitioner=original.practitioner,
            service=original.service,
            location=original.location,
            date=new_date,
            start_time=new_start_time,
            end_time=new_end_time,
            duration_minutes=duration,
            status='SCHEDULED',
            arrival_status='NO_STATUS',
            confirmation_status='PENDING',
            notes=f'Rescheduled from {old_date_str} {old_time_str} via secure link'
        )

        # Emit calendar event so clients see the new appointment instantly.
        try:
            data = AppointmentSerializer(new_appointment, context={'request': request}).data
            emit_calendar_event(new_appointment.clinic_id, 'APPOINTMENT_CREATED', dict(data))   # S3-F
        except Exception:
            logger.exception('Failed to emit APPOINTMENT_CREATED for rebooked appt #%s', new_appointment.id)

        link.new_appointment = new_appointment
        link.is_used = True
        link.used_at = timezone.now()
        link.save(update_fields=['is_used', 'used_at', 'new_appointment'])

        # Mark original appointment as cancelled / rescheduled and invalidate unused tokens
        if original.status in ['SCHEDULED', 'CONFIRMED']:
            original.status = 'CANCELLED'
            original.cancellation_reason = f'Rescheduled to {new_appointment.date} {new_appointment.start_time.strftime("%H:%M")} via secure link'
            original.cancelled_at = timezone.now()
            original.save(update_fields=['status', 'cancellation_reason', 'cancelled_at', 'updated_at'])

            from apps.appointments.models import AppointmentCancelToken
            AppointmentCancelToken.objects.filter(appointment=original, is_used=False).update(
                is_used=True, used_at=timezone.now()
            )

        try:
            from apps.appointments.sms_service import send_appointment_rescheduled_confirmation_sms
            send_appointment_rescheduled_confirmation_sms(new_appointment, old_appointment=original)
        except Exception as sms_err:
            logger.warning('Failed to dispatch reschedule confirmation SMS for appt #%s: %s', new_appointment.id, sms_err)

        # Log the patient response and reschedule confirmation
        try:
            from apps.notifications.models import CommunicationLog
            from apps.notifications.services.notification_service import broadcast_communication_log_updated
            
            # 1. Log patient response
            log_response = CommunicationLog.objects.create(
                clinic=original.clinic,
                patient=original.patient,
                appointment=original,
                related_appointment=new_appointment,
                comm_type='PATIENT_RESPONSE',
                channel='SYSTEM',
                direction='INBOUND',
                status='DELIVERED',
                patient_reply='RESCHEDULE',
                replied_at=timezone.now(),
            )
            broadcast_communication_log_updated(log_response)

            # 2. Log reschedule confirmation
            log_reschedule = CommunicationLog.objects.create(
                clinic=original.clinic,
                patient=original.patient,
                appointment=original,
                related_appointment=new_appointment,
                comm_type='RESCHEDULE_CONFIRMATION',
                channel='SYSTEM',
                direction='SYSTEM',
                status='SENT',
                event_metadata={
                    'old_date': old_date_str,
                    'old_time': old_time_str,
                    'new_date': str(new_date),
                    'new_time': new_start_time.strftime('%H:%M')
                }
            )
            broadcast_communication_log_updated(log_reschedule)

            # 3. Update the old reminder log so it registers as replied
            old_log = CommunicationLog.objects.filter(
                appointment=original,
                comm_type__in=['APPOINTMENT_REMINDER', 'DNA_FOLLOWUP'],
                status__in=['SENT', 'DELIVERED']
            ).order_by('-created_at').first()
            if old_log:
                old_log.status = 'REPLIED'
                old_log.patient_reply = 'RESCHEDULE'
                old_log.replied_at = timezone.now()
                old_log.related_appointment = new_appointment
                meta = old_log.event_metadata or {}
                meta['new_date'] = str(new_date)
                meta['new_time'] = new_start_time.strftime('%H:%M')
                old_log.event_metadata = meta
                old_log.save(update_fields=['status', 'patient_reply', 'replied_at', 'related_appointment', 'event_metadata'])
                broadcast_communication_log_updated(old_log)

        except Exception as e:
            logger.warning('Failed to create/update CommunicationLogs for rebook token #%s: %s', link.id, e)

        return Response({
            'detail': 'Appointment successfully booked!',
            'appointment_id': new_appointment.id,
            'date': str(new_appointment.date),
            'start_time': new_appointment.start_time.strftime('%H:%M'),
            'end_time': new_appointment.end_time.strftime('%H:%M'),
        }, status=status.HTTP_201_CREATED)

    def delete(self, request, token):
        """
        DELETE /api/appointments/rebook/<uuid:token>/
        Patient cancels the original appointment via the rebook link.
        """
        link, err = self._get_valid_link(token)
        if err:
            return err

        original = link.appointment

        # Only allow cancel if appointment is not already cancelled/completed
        if original.status in ('CANCELLED', 'COMPLETED', 'DNA'):
            return Response(
                {'detail': f'Cannot cancel — appointment is already {original.status.lower()}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Mark the original appointment as cancelled
        original.status = 'CANCELLED'
        original.cancellation_reason = 'Cancelled by patient via rebook link'
        original.cancelled_at = timezone.now()
        original.save(update_fields=['status', 'cancellation_reason', 'cancelled_at', 'updated_at'])

        # Mark the rebook link as used
        link.is_used = True
        link.used_at = timezone.now()
        link.save(update_fields=['is_used', 'used_at'])

        logger.info(
            "Appointment #%s cancelled by patient (rebook link).",
            original.id,
        )

        return Response({
            'detail': 'Your appointment has been cancelled.',
            'appointment_id': original.id,
        }, status=status.HTTP_200_OK)


class PublicAppointmentConfirmView(APIView):
    """
    POST /api/appointments/confirm-email/<uuid:token>/

    Called by the frontend /confirm/<token> page (no auth required).
    Validates the one-time confirm token and marks the appointment CONFIRMED.
    Logs the confirmation in CommunicationLog.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, token):
        try:
            ct = AppointmentConfirmToken.objects.select_related(
                'appointment__patient',
                'appointment__clinic',
            ).get(token=token)
        except AppointmentConfirmToken.DoesNotExist:
            return Response(
                {'detail': 'Invalid confirmation token.', 'code': 'invalid'},
                status=status.HTTP_404_NOT_FOUND,
            )

        appt = ct.appointment

        # Check if rescheduled AFTER this token was created
        rebook_link = appt.rebooking_links.filter(is_used=True, used_at__gte=ct.created_at).order_by('-used_at').first()
        if rebook_link:
            return Response(
                {
                    'detail': 'This appointment has already been rescheduled.',
                    'code': 'already_rescheduled',
                    'new_date': str(rebook_link.new_appointment.date) if rebook_link.new_appointment else '',
                    'new_time': rebook_link.new_appointment.start_time.strftime('%H:%M') if rebook_link.new_appointment else '',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )
        if appt.confirmation_status == 'CANCELLED' or appt.status == 'CANCELLED' or appt.patient_reply == 'N' or appt.confirmation_status == 'DECLINED':
            return Response(
                {
                    'detail': 'This appointment was already cancelled.',
                    'code': 'already_cancelled',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if appt.confirmation_status == 'CONFIRMED' or appt.status == 'CONFIRMED':
            return Response(
                {
                    'detail': 'Your appointment has already been confirmed.',
                    'code': 'already_confirmed',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if ct.is_used:
            return Response(
                {'detail': 'This confirmation link has already been used.', 'code': 'used'},
                status=status.HTTP_410_GONE,
            )

        if ct.is_expired:
            return Response(
                {'detail': 'This confirmation link has expired.', 'code': 'expired'},
                status=status.HTTP_410_GONE,
            )

        # Mark token used
        ct.is_used = True
        ct.used_at = timezone.now()
        ct.save(update_fields=['is_used', 'used_at'])

        # Confirm the appointment
        if appt.status == 'SCHEDULED':
            appt.status = 'CONFIRMED'
        appt.confirmation_status = 'CONFIRMED'
        appt.patient_reply = 'Y'
        appt.patient_reply_at = timezone.now()
        appt.save(update_fields=[
            'status', 'confirmation_status', 'patient_reply', 'patient_reply_at',
        ])

        # Mark other tokens used (one decision per reminder)
        from apps.appointments.models import AppointmentCancelToken, RebookingLink
        AppointmentCancelToken.objects.filter(appointment=appt, is_used=False).update(is_used=True, used_at=timezone.now())
        RebookingLink.objects.filter(appointment=appt, is_used=False).update(is_used=True, used_at=timezone.now())

        # Log the patient response
        try:
            from apps.notifications.models import CommunicationLog
            from apps.notifications.services.notification_service import broadcast_communication_log_updated
            
            log_response = CommunicationLog.objects.create(
                clinic=appt.clinic,
                patient=appt.patient,
                appointment=appt,
                practitioner=appt.practitioner,
                comm_type='PATIENT_RESPONSE',
                channel='SYSTEM',
                direction='INBOUND',
                status='DELIVERED',
                patient_reply='Y',
                replied_at=timezone.now(),
            )
            broadcast_communication_log_updated(log_response)

            # Update the old reminder log so it registers as replied
            old_log = CommunicationLog.objects.filter(
                appointment=appt,
                comm_type__in=['APPOINTMENT_REMINDER', 'DNA_FOLLOWUP'],
                status__in=['SENT', 'DELIVERED']
            ).order_by('-created_at').first()
            if old_log:
                old_log.status = 'REPLIED'
                old_log.patient_reply = 'Y'
                old_log.replied_at = timezone.now()
                old_log.save(update_fields=['status', 'patient_reply', 'replied_at'])
                broadcast_communication_log_updated(old_log)

        except Exception as e:
            logger.warning('Failed to log PATIENT_RESPONSE for confirm token #%s: %s', ct.id, e)

        logger.info(
            'Appointment #%s confirmed via email link by patient %s',
            appt.id, appt.patient_id,
        )

        return Response({
            'detail': 'Your appointment has been confirmed!',
            'appointment_id': appt.id,
            'appointment_date': str(appt.date),
            'appointment_time': appt.start_time.strftime('%H:%M'),
            'clinic_name': appt.clinic.name if appt.clinic else '',
            'patient_name': appt.patient.get_full_name() if appt.patient else '',
        }, status=status.HTTP_200_OK)


class PublicAppointmentCancelView(APIView):
    """
    POST /api/appointments/cancel-email/<uuid:token>/

    Called by the frontend /cancel/<token> page (no auth required).
    Validates the one-time cancel token and marks the appointment CANCELLED.
    Logs the cancellation in CommunicationLog.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        try:
            ct = AppointmentCancelToken.objects.select_related(
                'appointment__patient',
                'appointment__clinic',
            ).get(token=token)
        except AppointmentCancelToken.DoesNotExist:
            return Response(
                {'detail': 'Invalid cancellation token.', 'code': 'invalid'},
                status=status.HTTP_404_NOT_FOUND,
            )

        appt = ct.appointment

        # Check if rescheduled AFTER this token was created
        rebook_link = appt.rebooking_links.filter(is_used=True, used_at__gte=ct.created_at).order_by('-used_at').first()
        if rebook_link:
            return Response(
                {
                    'detail': 'This appointment has already been rescheduled.',
                    'code': 'already_rescheduled',
                    'new_date': str(rebook_link.new_appointment.date) if rebook_link.new_appointment else '',
                    'new_time': rebook_link.new_appointment.start_time.strftime('%H:%M') if rebook_link.new_appointment else '',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if appt.status == 'CANCELLED' or appt.confirmation_status == 'CANCELLED':
            return Response(
                {
                    'detail': 'This appointment was already cancelled.',
                    'code': 'already_cancelled',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if appt.confirmation_status == 'CONFIRMED' or appt.status == 'CONFIRMED':
            return Response(
                {
                    'detail': 'This appointment has already been confirmed.',
                    'code': 'already_confirmed',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if ct.is_used:
            return Response(
                {
                    'detail': 'This cancellation link has already been used.',
                    'code': 'used',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if ct.is_expired:
            return Response(
                {'detail': 'This cancellation link has expired.', 'code': 'expired'},
                status=status.HTTP_410_GONE,
            )

        return Response({
            'detail': 'Appointment details fetched successfully.',
            'appointment_id': appt.id,
            'appointment_date': str(appt.date),
            'appointment_time': appt.start_time.strftime('%H:%M'),
            'clinic_name': appt.clinic.name if appt.clinic else '',
            'patient_name': appt.patient.get_full_name() if appt.patient else '',
        }, status=status.HTTP_200_OK)

    def post(self, request, token):
        try:
            ct = AppointmentCancelToken.objects.select_related(
                'appointment__patient',
                'appointment__clinic',
            ).get(token=token)
        except AppointmentCancelToken.DoesNotExist:
            return Response(
                {'detail': 'Invalid cancellation token.', 'code': 'invalid'},
                status=status.HTTP_404_NOT_FOUND,
            )

        appt = ct.appointment

        # Check if rescheduled AFTER this token was created
        rebook_link = appt.rebooking_links.filter(is_used=True, used_at__gte=ct.created_at).order_by('-used_at').first()
        if rebook_link:
            return Response(
                {
                    'detail': 'This appointment has already been rescheduled.',
                    'code': 'already_rescheduled',
                    'new_date': str(rebook_link.new_appointment.date) if rebook_link.new_appointment else '',
                    'new_time': rebook_link.new_appointment.start_time.strftime('%H:%M') if rebook_link.new_appointment else '',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if appt.status == 'CANCELLED' or appt.confirmation_status == 'CANCELLED':
            return Response(
                {
                    'detail': 'This appointment was already cancelled.',
                    'code': 'already_cancelled',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if appt.confirmation_status == 'CONFIRMED' or appt.status == 'CONFIRMED':
            return Response(
                {
                    'detail': 'This appointment has already been confirmed.',
                    'code': 'already_confirmed',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if ct.is_used:
            return Response(
                {
                    'detail': 'This cancellation link has already been used.',
                    'code': 'used',
                    'clinic_email': appt.clinic.email if appt.clinic else '',
                    'clinic_phone': appt.clinic.phone if appt.clinic else ''
                },
                status=status.HTTP_410_GONE,
            )

        if ct.is_expired:
            return Response(
                {'detail': 'This cancellation link has expired.', 'code': 'expired'},
                status=status.HTTP_410_GONE,
            )

        # Mark token used
        ct.is_used = True
        ct.used_at = timezone.now()
        ct.save(update_fields=['is_used', 'used_at'])

        # Cancel the appointment
        if appt.status in ['SCHEDULED', 'CONFIRMED']:
            appt.status = 'CANCELLED'
        appt.confirmation_status = 'CANCELLED'
        appt.patient_reply = 'N'
        appt.patient_reply_at = timezone.now()
        appt.save(update_fields=[
            'status', 'confirmation_status', 'patient_reply', 'patient_reply_at',
        ])

        # Log the patient response and cancellation event
        try:
            from apps.notifications.models import CommunicationLog
            from apps.notifications.services.notification_service import broadcast_communication_log_updated
            
            # 1. Log patient response
            log_response = CommunicationLog.objects.create(
                clinic=appt.clinic,
                patient=appt.patient,
                appointment=appt,
                practitioner=appt.practitioner,
                comm_type='PATIENT_RESPONSE',
                channel='SYSTEM',
                direction='INBOUND',
                status='DELIVERED',
                patient_reply='N',
                replied_at=timezone.now(),
            )
            broadcast_communication_log_updated(log_response)

            # 2. Log cancellation event
            log_cancellation = CommunicationLog.objects.create(
                clinic=appt.clinic,
                patient=appt.patient,
                appointment=appt,
                practitioner=appt.practitioner,
                comm_type='CANCELLATION',
                channel='SYSTEM',
                direction='SYSTEM',
                status='SENT',
                event_metadata={
                    'cancelled_by': 'Patient',
                    'reason': 'Cancelled via email link'
                }
            )
            broadcast_communication_log_updated(log_cancellation)

            # 3. Update the old reminder log so it registers as replied
            old_log = CommunicationLog.objects.filter(
                appointment=appt,
                comm_type__in=['APPOINTMENT_REMINDER', 'DNA_FOLLOWUP'],
                status__in=['SENT', 'DELIVERED']
            ).order_by('-created_at').first()
            if old_log:
                old_log.status = 'REPLIED'
                old_log.patient_reply = 'N'
                old_log.replied_at = timezone.now()
                old_log.save(update_fields=['status', 'patient_reply', 'replied_at'])
                broadcast_communication_log_updated(old_log)

        except Exception as e:
            logger.warning('Failed to log PATIENT_RESPONSE and CANCELLATION for cancel token #%s: %s', ct.id, e)

        logger.info(
            'Appointment #%s cancelled via email link by patient %s',
            appt.id, appt.patient_id,
        )

        # Dispatch cancellation confirmation SMS
        try:
            from apps.appointments.sms_service import send_appointment_cancellation_confirmation_sms
            send_appointment_cancellation_confirmation_sms(appt)
        except Exception as sms_err:
            logger.warning('Failed to dispatch cancellation confirmation SMS for appt #%s: %s', appt.id, sms_err)

        # ── Broadcast real-time calendar event ───────────────────────────
        try:
            from apps.appointments.calendar_events import emit_calendar_event
            from apps.appointments.serializers import AppointmentSerializer
            serializer = AppointmentSerializer(appt, context={'request': request})
            emit_calendar_event(appt.clinic_id, 'APPOINTMENT_UPDATED', dict(serializer.data))   # S3-F
        except Exception as exc:
            logger.warning('Calendar WS emit failed for appt #%s (public cancel): %s', appt.id, exc)

        return Response({
            'detail': 'Your appointment has been successfully cancelled.',
            'appointment_id': appt.id,
            'appointment_date': str(appt.date),
            'appointment_time': appt.start_time.strftime('%H:%M'),
            'clinic_name': appt.clinic.name if appt.clinic else '',
            'patient_name': appt.patient.get_full_name() if appt.patient else '',
        }, status=status.HTTP_200_OK)


class TriggerRemindersWebhookView(APIView):
    """
    GET /api/appointments/trigger-reminders/?secret=<your_secret>
    POST /api/appointments/trigger-reminders/ (with Bearer token)
    
    A secure webhook endpoint designed to be called by an external cron service
    (like cron-job.org) to execute the daily appointment reminders.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return self._handle_trigger(request)
        
    def post(self, request):
        return self._handle_trigger(request)

    def _handle_trigger(self, request):
        from django.conf import settings
        from django.core.management import call_command
        import os
        
        # 1. Verify Secret Token
        expected_secret = os.getenv('CRON_SECRET')
        if not expected_secret:
            logger.error("CRON_SECRET environment variable is not set!")
            return Response(
                {'detail': 'Server misconfiguration.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Allow passing the secret either in the Authorization Header OR as a URL parameter
        provided_secret = None
        
        # Check Header
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('Bearer '):
            provided_secret = auth_header.split('Bearer ')[1]
            
        # Fallback to Query Parameter
        if not provided_secret:
            provided_secret = request.query_params.get('secret')

        if not provided_secret:
            return Response(
                {'detail': 'Missing secret token.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if provided_secret != expected_secret:
            return Response(
                {'detail': 'Invalid cron secret.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # 2. Execute the Management Command
        logger.info("Webhook triggered: Starting appointment reminders...")
        try:
            call_command('send_appointment_reminders', email_only=True)
            return Response(
                {'detail': 'Reminders triggered successfully.'},
                status=status.HTTP_200_OK
            )
        except Exception as e:
            logger.exception("Failed to run send_appointment_reminders via webhook")
            return Response(
                {'detail': 'Failed to execute command.', 'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )