from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.clinics.services.models import Service as ClinicService
from .models import (
    Patient, IntakeForm,
    ServiceCategory, PortalService,
    PortalLink, PortalBooking,
    PatientConsent,
    PatientConsentDocument,
    ClientFormRequest,
    PatientCase,
    PatientCaseSessionLog,
)
from .serializers import (
    PatientSerializer, IntakeFormSerializer,
    ServiceCategorySerializer, PortalServiceSerializer,
    PortalLinkPublicSerializer, PortalLinkAdminSerializer,
    PortalBookingCreateSerializer, PortalBookingResponseSerializer,
    PublicPortalCheckEmailSerializer,
    PatientConsentSerializer, PatientConsentCreateSerializer,
    PublicPatientConsentCreateSerializer,
    PatientConsentDocumentSerializer, PatientConsentDocumentCreateSerializer,
    PublicPatientConsentDocumentCreateSerializer,
    ClientFormRequestSerializer,
    PublicClientFormVerifySerializer, PublicClientFormSubmitSerializer,
    PatientCaseSerializer,
    PatientCaseSessionLogSerializer,
)
import logging
import traceback
from django.db import models, transaction
from django.db.models import Q
from apps.common.validators import normalize_international_phone
from apps.accounts.utils.rbac import get_assigned_branch_ids
from apps.patients.services.duplicate_notice import patient_scope_branch_ids
from apps.patients.services.matching_service import ArchivedClientError
from apps.appointments.calendar_events import emit_calendar_event

logger = logging.getLogger(__name__)


# ─── Helper ───────────────────────────────────────────────────────────────────

def _confirm_portal_booking(booking, confirmed_by_user, known_patient=None):
    """
    When a PortalBooking is CONFIRMED:
      1. Find or create a Patient record.
      2. Find or create a proper Appointment in the diary.
      3. Link the appointment back to the booking.

    known_patient (client concern 8.C, 2026-12-26): the client the email + date of birth step already identified. The
    booking is linked to that client's own record; names and phone numbers are not matched again. Without it the
    booking is matched exactly as before (name, date of birth, phone and email). Raises ArchivedClientError when the
    client is archived (O-4: new bookings refuse archived clients).
    """
    from datetime import datetime, timedelta
    from apps.appointments.models import Appointment

    # Use the specific branch the patient selected; fall back to the portal's main clinic.
    try:
        clinic = booking.branch or booking.portal_link.clinic
    except Exception:
        clinic = booking.portal_link.clinic

    # Normalize phone to +63XXXXXXXXXX (13 chars) so it fits Patient.phone max_length=15
    normalized_phone = normalize_international_phone(booking.patient_phone) if booking.patient_phone else ''

    # ── 1. Find or create Patient (race-condition-safe) ─────────────────────
    # Uses PatientMatchingService for intelligent duplicate detection
    from apps.patients.services.matching_service import (
        PatientMatchingService, describe_matched_fields, MATCH_EXACT, MATCH_POSSIBLE,
    )

    is_new_patient = False
    with transaction.atomic():
        patient = None
        match_result = None

        if known_patient is not None:
            patient = Patient.objects.select_for_update().filter(
                id=known_patient.id, is_deleted=False, is_merged=False,
            ).first()

        if patient is None:
            match_result = PatientMatchingService.match_patient(
                first_name=booking.patient_first_name,
                last_name=booking.patient_last_name,
                dob=booking.patient_date_of_birth,
                phone=normalized_phone,
                clinic=clinic,
                email=booking.patient_email,
            )

            if match_result.status == MATCH_EXACT and match_result.existing_patient:
                # Re-fetch with select_for_update for safety
                patient = Patient.objects.select_for_update().filter(id=match_result.existing_patient.id).first()

        if patient is not None and patient.is_archived:
            raise ArchivedClientError(patient.id)

        if patient is None:
            # Possible duplicate: the new profile is still created (the matching rule is unchanged and staff merge
            # duplicates from Clients), but it records which client it may duplicate so the client page and the
            # appointment can show an information-only notice. An archived client is not flagged: staff cannot see it.
            possible_of = None
            possible_fields = ''
            if (match_result is not None and match_result.status == MATCH_POSSIBLE
                    and match_result.existing_patient and not match_result.existing_patient.is_archived):
                possible_of = match_result.existing_patient
                possible_fields = describe_matched_fields(match_result.matched_fields)

            patient = Patient.objects.create(
                clinic=clinic,
                home_branch=clinic,
                first_name=booking.patient_first_name,
                last_name=booking.patient_last_name,
                date_of_birth=booking.patient_date_of_birth or '2000-01-01',
                gender='O',
                email=booking.patient_email or '',
                phone=normalized_phone,
                address=booking.patient_address_street or '',
                barangay=booking.patient_address_barangay or '',
                city=booking.patient_address_city or clinic.city or '',
                province=booking.patient_address_province or clinic.province or '',
                emergency_contact_name=booking.patient_emergency_contact_name or '',
                emergency_contact_phone=booking.patient_emergency_contact_phone or '',
                emergency_contact_relationship='',
                is_active=True,
                possible_duplicate_of=possible_of,
                possible_duplicate_fields=possible_fields,
            )
            is_new_patient = True
            logger.info(
                f"Patient created from portal booking #{booking.reference_number}: "
                f"{patient.get_full_name()} ({patient.patient_number})"
            )

            if possible_of is not None:
                # Superseded (2026-12-26): a PatientMergeLog row was created here with fields it does not have
                # (user, payload), so the call always failed and only a warning was logged. The merge log records
                # executed merges only; this is recorded on the new client instead (possible_duplicate_of).
                logger.info(f"Portal Booking created possible duplicate for {patient.id}. Existing: {possible_of.id}")

    # Emit real-time event so Clients list updates without a page refresh.
    if is_new_patient:
        try:
            emit_calendar_event(   # S3-F: to the booking's branch only
                clinic.id,
                'PATIENT_CREATED',
                {'id': patient.id, 'clinic': clinic.id},
            )
        except Exception as _ws_err:
            logger.warning(
                f"Patient WS emit failed for portal booking "
                f"#{booking.reference_number}: {_ws_err}"
            )

    # ── 1b. Link unsigned consent records to the patient ──────────────────
    # Consent documents were created before the patient existed (portal flow).
    # Now that we have a patient, back-fill the patient FK on all matching records.
    if booking.patient_email and patient:
        main_clinic = booking.portal_link.clinic

        # Link Data Privacy Consent records (PatientConsent)
        privacy_updated = PatientConsent.objects.filter(
            portal_link=booking.portal_link,
            email__iexact=booking.patient_email,
            patient__isnull=True,
        ).update(patient=patient)
        logger.info(
            f"[CONSENT LINK] Data Privacy Consent linked: {privacy_updated} records for "
            f"patient_id={patient.id}, email={booking.patient_email}, "
            f"booking_ref={booking.reference_number}"
        )

        # Link Clinic Consent Document records (PatientConsentDocument)
        # NOTE: Documents are created with portal_link.clinic (main clinic), not booking.branch
        clinic_updated = PatientConsentDocument.objects.filter(
            clinic=main_clinic,
            signer_email__iexact=booking.patient_email,
            patient__isnull=True,
        ).update(patient=patient)
        logger.info(
            f"[CONSENT LINK] Clinic Consent Document linked: {clinic_updated} records for "
            f"patient_id={patient.id}, email={booking.patient_email}, "
            f"clinic_id={main_clinic.id}, booking_ref={booking.reference_number}"
        )

    # ── 2. Find or create Appointment ─────────────────────────────────────
    if booking.appointment_id:
        return patient, booking.appointment

    appointment = Appointment.objects.filter(
        clinic=clinic,
        patient=patient,
        date=booking.appointment_date,
        start_time=booking.appointment_time,
        is_deleted=False,
    ).first()

    if appointment is None:
        duration = booking.service.duration_minutes if booking.service else 60
        start_dt = datetime.combine(booking.appointment_date, booking.appointment_time)
        end_dt   = start_dt + timedelta(minutes=duration)

        appointment = Appointment.objects.create(
            clinic=clinic,
            patient=patient,
            practitioner=booking.practitioner,
            service=booking.service,
            appointment_type='INITIAL',
            status='CONFIRMED',
            date=booking.appointment_date,
            start_time=booking.appointment_time,
            end_time=end_dt.time(),
            duration_minutes=duration,
            chief_complaint=booking.notes or '',
            notes=f'Created from portal booking #{booking.reference_number}',
            booking_source='portal',
            # confirmed_by_user may be None for auto-confirms
            created_by=confirmed_by_user,
            updated_by=confirmed_by_user,
        )
        logger.info(
            f"Appointment #{appointment.id} created from portal booking "
            f"#{booking.reference_number} for {patient.get_full_name()}"
        )

    # ── 3. Link appointment back to booking ───────────────────────────────
    booking.appointment = appointment
    booking.save(update_fields=['appointment'])

    # ── 4. Link or create the PatientCase (appointments need a Case) ──
    if not appointment.patient_case:
        # Find active open case for this patient
        existing_case = PatientCase.objects.filter(
            patient=patient,
            status='OPEN',
            is_archived=False,
        ).order_by('-created_at').first()

        if not existing_case:
            service_name = booking.service.name if booking.service else 'General Consultation'
            existing_case = PatientCase.objects.create(
                patient=patient,
                title=f"{service_name} Care",
                description=f"Auto-generated case from portal booking #{booking.reference_number}",
                status='OPEN',
                primary_practitioner=booking.practitioner,
                payer='PRIVATE',
                session_source='MANUAL',
            )

        appointment.patient_case = existing_case
        appointment.save(update_fields=['patient_case'])

    return patient, appointment



# ─── Patient Pagination ───────────────────────────────────────────────────────

class PatientPagination(PageNumberPagination):
    page_size            = 10
    page_size_query_param = 'page_size'
    max_page_size        = 100


# ─── Patient ViewSet ──────────────────────────────────────────────────────────

class PatientViewSet(viewsets.ModelViewSet):
    queryset = Patient.objects.filter(is_deleted=False).select_related(
        'clinic', 'archived_by', 'possible_duplicate_of'
    )
    serializer_class   = PatientSerializer
    permission_classes = [IsAuthenticated]
    pagination_class   = PatientPagination
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields   = ['clinic', 'gender', 'is_active', 'is_archived']
    search_fields      = ['first_name', 'last_name', 'patient_number', 'phone', 'email']
    ordering_fields    = ['last_name', 'created_at']

    def get_queryset(self):
        user = self.request.user
        qs   = self.queryset

        if not user.clinic:
            return qs.none()

        # Scope to all branches of the main clinic so patients created at a
        # branch (e.g. from a portal booking) are visible to all staff.
        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        base_qs = qs.filter(clinic_id__in=all_branch_ids)

        # ── RBAC Patient Visibility Scoping ───────────────────────────────
        # One rule shared with the possible-duplicate notice (patients/services/duplicate_notice.py).
        assigned_branches = patient_scope_branch_ids(user)
        if assigned_branches is not None:
            base_qs = base_qs.filter(home_branch_id__in=assigned_branches)

        # ── Clinic / Branch scoping filter ─────────────────────────────────
        branch_id = (
            self.request.query_params.get('branch') or
            self.request.query_params.get('home_branch') or
            self.request.query_params.get('clinic_branch')
        )
        if branch_id:
            from django.db.models import Q
            base_qs = base_qs.filter(
                Q(home_branch_id=branch_id) | (Q(home_branch__isnull=True) & Q(clinic_id=branch_id))
            )

        # ── Default: exclude archived patients unless explicitly requested ──
        # Pass ?include_archived=true  → return ALL (active + archived)
        # Pass ?archived=true          → return ONLY archived
        # Default (no param)           → return ONLY active (not archived)
        include_archived = self.request.query_params.get('include_archived', 'false').lower()
        only_archived    = self.request.query_params.get('archived', 'false').lower()

        if only_archived == 'true':
            base_qs = base_qs.filter(is_archived=True)
        elif include_archived != 'true':
            base_qs = base_qs.filter(is_archived=False)

        return base_qs

    
    @action(detail=True, methods=['get'], url_path='activity_timeline')
    def activity_timeline(self, request, pk=None):
        """
        GET /api/patients/{id}/activity_timeline/
        Returns a chronologically ordered list of all clinical activities for the patient.
        Activities include: Notes, Letters, Documents, and Case Session Changes.

        Fixed 2026-12-04 (Phase 0): the endpoint failed on every call (wrong module paths and field names).
        Deleted records are left out, and a branch-restricted user sees only notes, letters and documents
        recorded in their own branches (the same rule as the clinical note list).
        """
        from apps.accounts.utils.rbac import validate_branch_access
        from apps.clinical_templates.models import ClinicalNote
        from apps.letters.models import Letter
        from apps.records.models import CaseDocument
        from .models import PatientCaseSessionLog

        patient = self.get_object()

        # We can pass an optional case_id to filter
        case_id = request.query_params.get('case_id')
        if case_id is not None:
            try:
                case_id = int(case_id)
            except (TypeError, ValueError):
                return Response({'case_id': 'Must be a whole number.'}, status=status.HTTP_400_BAD_REQUEST)

        allowed_branches, is_restricted = validate_branch_access(request.user)

        def scoped(queryset):
            queryset = queryset.filter(patient=patient, is_deleted=False)
            if case_id is not None:
                queryset = queryset.filter(patient_case_id=case_id)
            if is_restricted:
                queryset = queryset.filter(clinic_id__in=allowed_branches or [])
            return queryset

        activities = []

        # 1. Notes
        for note in scoped(ClinicalNote.objects.select_related('template', 'created_by')):
            is_locked = note.status == 'finalized'
            activities.append({
                'id': f"note_{note.id}",
                'type': 'NOTE',
                'title': note.template.name if note.template else 'Clinical Note',
                'description': f"Note {'locked' if is_locked else 'drafted'} by {note.created_by.get_full_name() if note.created_by else 'Unknown'}",
                'date': note.updated_at or note.created_at,
                'case_id': note.patient_case_id,
                'metadata': {
                    'note_id': note.id,
                    'is_locked': is_locked,
                }
            })

        # 2. Letters
        for letter in scoped(Letter.objects.select_related('template')):
            activities.append({
                'id': f"letter_{letter.id}",
                'type': 'LETTER',
                'title': letter.subject or (letter.template.name if letter.template else 'Letter'),
                'description': f"Letter generated ({letter.status})",
                'date': letter.created_at,
                'case_id': letter.patient_case_id,
                'metadata': {
                    'letter_id': letter.id,
                    'status': letter.status,
                }
            })

        # 3. Documents
        for doc in scoped(CaseDocument.objects.all()):
            activities.append({
                'id': f"doc_{doc.id}",
                'type': 'DOCUMENT',
                'title': doc.title,
                'description': f"Uploaded document ({doc.get_category_display()})",
                'date': doc.created_at,
                'case_id': doc.patient_case_id,
                'metadata': {
                    'document_id': doc.id,
                    'file_name': doc.file_name,
                }
            })

        # 4. Case Session Logs (case-level records: scoped by the patient, they carry no clinic)
        logs_qs = PatientCaseSessionLog.objects.filter(patient_case__patient=patient)
        if case_id is not None:
            logs_qs = logs_qs.filter(patient_case_id=case_id)

        for log in logs_qs.select_related('patient_case', 'user'):
            if log.action == 'ADDED_SESSIONS':
                action_desc = f"Added {log.amount} approved sessions"
            elif log.action == 'REMOVED_SESSIONS':
                action_desc = f"Removed {log.amount} approved sessions"
            elif log.action == 'REMOVED_LIMIT':
                action_desc = "Removed session limit"
            else:
                action_desc = "Session tracking updated"

            activities.append({
                'id': f"log_{log.id}",
                'type': 'SESSION_LOG',
                'title': log.patient_case.title,
                'description': action_desc,
                'date': log.created_at,
                'case_id': log.patient_case_id,
                'metadata': {
                    'log_id': log.id,
                    'action': log.action,
                    'recorded_by': log.user.get_full_name() if log.user else 'System'
                }
            })

        # Sort chronologically, descending (newest first)
        activities.sort(key=lambda x: x['date'], reverse=True)

        return Response(activities)

    def create(self, request, *args, **kwargs):
        from apps.patients.services.matching_service import PatientMatchingService, MATCH_EXACT, MATCH_POSSIBLE
        from rest_framework import status
        from rest_framework.response import Response
        
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        first_name = serializer.validated_data.get('first_name', '')
        last_name = serializer.validated_data.get('last_name', '')
        dob = serializer.validated_data.get('date_of_birth')
        phone = serializer.validated_data.get('phone', '')
        
        match_result = PatientMatchingService.match_patient(
            first_name=first_name,
            last_name=last_name,
            dob=dob,
            phone=phone,
            clinic=request.user.clinic
        )
        
        if match_result.status == MATCH_EXACT and match_result.existing_patient:
            # Rule 1: Exact match, return existing patient instead of creating new
            existing_serializer = self.get_serializer(match_result.existing_patient)
            return Response(existing_serializer.data, status=status.HTTP_200_OK)
            
        # Proceed with creation for POSSIBLE_DUPLICATE or NEW_PATIENT
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        
        data = serializer.data
        if match_result.status == MATCH_POSSIBLE and match_result.existing_patient:
            data['possible_duplicate'] = True
            data['possible_duplicate_id'] = match_result.existing_patient.id
            # Superseded (2026-12-26): a PatientMergeLog row was created here with fields it does not have (user,
            # payload), so the call always failed and only logged a warning. The merge log records executed merges.
            # The staff member who creates the client sees the possible-duplicate toast built from the fields above.

        return Response(data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        user = self.request.user
        kwargs = {}
        if not serializer.validated_data.get('home_branch'):
            if user.clinic_branch_id:
                kwargs['home_branch_id'] = user.clinic_branch_id
            elif user.is_branch_manager and user.get_managed_branches().exists():
                kwargs['home_branch'] = user.get_managed_branches().first()
            elif user.branch_accesses.exists():
                kwargs['home_branch_id'] = user.branch_accesses.first().branch_id
        
        patient = serializer.save(**kwargs)
        # Send welcome email in the background (fire-and-forget)
        try:
            from apps.common.email_utils import send_new_client_welcome_email
            send_new_client_welcome_email(patient)
        except Exception as e:
            logger.warning(f"Welcome email failed for patient {patient.id}: {e}")

    @action(detail=False, methods=['get'], url_path='import-template')
    def import_template(self, request):
        """
        GET /api/patients/import-template/?format=csv
        GET /api/patients/import-template/?file_format=xlsx
        Returns a blank template for patient import with the exact required columns.
        """
        fmt = request.query_params.get('file_format', 'csv').lower()
        
        headers = [
            "First Name", "Middle Initial", "Last Name", "Date of Birth", "Gender",
            "Phone Number", "Email Address", "Street Address", "Province", "City",
            "Postal Code", "Emergency Contact Name", "Emergency Contact Phone",
            "Emergency Contact Relationship"
        ]

        if fmt == 'xlsx':
            import openpyxl
            from openpyxl.styles import Font, PatternFill
            from django.http import HttpResponse
            
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Patients Import"
            ws.append(headers)
            
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0EA5E9", end_color="0EA5E9", fill_type="solid")
            
            for col_num, cell in enumerate(ws[1], 1):
                cell.font = header_font
                cell.fill = header_fill
                ws.column_dimensions[openpyxl.utils.get_column_letter(col_num)].width = 20
                
            response = HttpResponse(
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = 'attachment; filename="patient_import_template.xlsx"'
            wb.save(response)
            return response

        # Default to CSV
        import csv
        from django.http import HttpResponse
        
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="patient_import_template.csv"'
        
        # Use UTF-8 with BOM for Excel compatibility
        response.write('\ufeff'.encode('utf8'))
        writer = csv.writer(response)
        writer.writerow(headers)
        
        return response

    @action(detail=False, methods=['post'], url_path='import')
    def import_patients(self, request):
        from django.db import transaction
        from apps.patients.services.matching_service import PatientMatchingService, MATCH_EXACT, MATCH_POSSIBLE
        from rest_framework import status
        import csv
        import io
        import openpyxl

        if 'file' not in request.FILES:
            return Response({'detail': 'No file provided.'}, status=status.HTTP_400_BAD_REQUEST)
            
        file_obj = request.FILES['file']
        filename = file_obj.name.lower()
        
        parsed_data = []
        
        if filename.endswith('.csv'):
            try:
                decoded_file = file_obj.read().decode('utf-8-sig')
                io_string = io.StringIO(decoded_file)
                reader = csv.DictReader(io_string)
                for row in reader:
                    parsed_data.append(row)
            except Exception as e:
                return Response({'detail': f'Error reading CSV file: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)
        elif filename.endswith('.xlsx'):
            try:
                wb = openpyxl.load_workbook(file_obj, data_only=True)
                ws = wb.active
                headers_row = [cell.value for cell in ws[1]]
                for row in ws.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    row_dict = dict(zip(headers_row, row))
                    parsed_data.append(row_dict)
            except Exception as e:
                return Response({'detail': f'Error reading XLSX file: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)
        else:
            return Response({'detail': 'Invalid file format. Please upload a .csv or .xlsx file.'}, status=status.HTTP_400_BAD_REQUEST)
            
        if not parsed_data:
            return Response({'detail': 'The uploaded file is empty or has no data rows.'}, status=status.HTTP_400_BAD_REQUEST)
            
        header_mapping = {
            "first name": "first_name",
            "first_name": "first_name",
            "middle initial": "middle_name",
            "middle_initial": "middle_name",
            "middle name": "middle_name",
            "middle_name": "middle_name",
            "last name": "last_name",
            "last_name": "last_name",
            "date of birth": "date_of_birth",
            "date_of_birth": "date_of_birth",
            "dob": "date_of_birth",
            "gender": "gender",
            "phone number": "phone",
            "phone_number": "phone",
            "phone": "phone",
            "email address": "email",
            "email_address": "email",
            "email": "email",
            "street address": "address",
            "street_address": "address",
            "address": "address",
            "province": "province",
            "city": "city",
            "postal code": "postal_code",
            "postal_code": "postal_code",
            "zip code": "postal_code",
            "emergency contact name": "emergency_contact_name",
            "emergency_contact_name": "emergency_contact_name",
            "emergency contact phone": "emergency_contact_phone",
            "emergency_contact_phone": "emergency_contact_phone",
            "emergency contact relationship": "emergency_contact_relationship",
            "emergency_contact_relationship": "emergency_contact_relationship",
        }
        
        errors = []
        success_count = 0
        
        user = request.user
        base_kwargs = {}
        if user.clinic_branch_id:
            base_kwargs['home_branch_id'] = user.clinic_branch_id
        elif user.is_branch_manager and user.get_managed_branches().exists():
            base_kwargs['home_branch'] = user.get_managed_branches().first()
        elif user.branch_accesses.exists():
            base_kwargs['home_branch_id'] = user.branch_accesses.first().branch_id

        try:
            with transaction.atomic():
                for index, raw_row in enumerate(parsed_data, start=2):
                    row_data = {}
                    for raw_col, val in raw_row.items():
                        if raw_col is None:
                            continue
                            
                        # Normalize column name
                        normalized_col = str(raw_col).replace('\ufeff', '').strip().lower()
                        if normalized_col in header_mapping:
                            field_name = header_mapping[normalized_col]
                            
                            if val is None:
                                val = ""
                                
                            if field_name == 'date_of_birth' and hasattr(val, 'strftime'):
                                val = val.strftime('%Y-%m-%d')
                                
                            if field_name == 'postal_code' and val:
                                val = str(val).split('.')[0] if str(val) != 'None' else ""
                                
                            if field_name == 'gender' and val:
                                g = str(val).strip().lower()
                                if g in ['m', 'male']: val = 'M'
                                elif g in ['f', 'female']: val = 'F'
                                elif g in ['o', 'other']: val = 'O'
                                
                            # Set only if not already populated by a duplicate column match
                            if field_name not in row_data or row_data[field_name] == "":
                                row_data[field_name] = str(val).strip() if val != "" else ""

                    # Inject clinic so serializer validates it properly
                    row_data['clinic'] = request.user.clinic.id

                    serializer = self.get_serializer(data=row_data)
                    if not serializer.is_valid():
                        for field, field_errors in serializer.errors.items():
                            err_msg = field_errors[0] if isinstance(field_errors, list) else field_errors
                            errors.append({
                                'row': index,
                                'details': f"{field}: {err_msg}"
                            })
                        continue
                        
                    match_result = PatientMatchingService.match_patient(
                        first_name=serializer.validated_data.get('first_name', ''),
                        last_name=serializer.validated_data.get('last_name', ''),
                        dob=serializer.validated_data.get('date_of_birth'),
                        phone=serializer.validated_data.get('phone', ''),
                        clinic=request.user.clinic
                    )
                    
                    if match_result.status in [MATCH_EXACT, MATCH_POSSIBLE] and match_result.existing_patient:
                        errors.append({
                            'row': index,
                            'details': f"Duplicate found: matches existing patient {match_result.existing_patient.get_full_name()} (Fields: {', '.join(match_result.matched_fields)})"
                        })
                        continue
                        
                    patient = serializer.save(**base_kwargs)
                    success_count += 1
                    
                if errors:
                    raise Exception("Validation errors occurred")
                    
        except Exception as e:
            if errors:
                return Response({"errors": errors}, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({"errors": [{"row": 0, "details": str(e)}]}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "detail": f"Successfully imported {success_count} clients."
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='export')
    def export_patients(self, request):
        import csv
        import openpyxl
        from django.http import HttpResponse
        
        fmt = request.query_params.get('file_format', 'csv').lower()
        
        # 1. Reuse existing scoping and filtering logic to respect RBAC
        queryset = self.filter_queryset(self.get_queryset())
        
        headers = [
            "First Name", "Middle Initial", "Last Name", "Date of Birth", "Gender",
            "Phone Number", "Email Address", "Street Address", "Province", "City",
            "Postal Code", "Emergency Contact Name", "Emergency Contact Phone",
            "Emergency Contact Relationship"
        ]
        
        def row_generator():
            for patient in queryset:
                yield [
                    patient.first_name,
                    patient.middle_name,
                    patient.last_name,
                    patient.date_of_birth.strftime('%Y-%m-%d') if patient.date_of_birth else '',
                    patient.gender,
                    patient.phone,
                    patient.email,
                    patient.address,
                    patient.province,
                    patient.city,
                    str(patient.postal_code) if patient.postal_code else '',
                    patient.emergency_contact_name,
                    patient.emergency_contact_phone,
                    patient.emergency_contact_relationship
                ]

        if fmt == 'xlsx':
            from openpyxl.styles import Font, PatternFill
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Patients Export"
            
            # Write Headers
            ws.append(headers)
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0EA5E9", end_color="0EA5E9", fill_type="solid")
            for col_num, cell in enumerate(ws[1], 1):
                cell.font = header_font
                cell.fill = header_fill
                ws.column_dimensions[openpyxl.utils.get_column_letter(col_num)].width = 20
                
            # Write Data
            for row in row_generator():
                ws.append(row)
                
            # Force Postal Code (Column K / 11) to Text
            for row in range(2, ws.max_row + 1):
                cell = ws.cell(row=row, column=11)
                cell.number_format = '@'
                
            response = HttpResponse(
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = 'attachment; filename="patient_export.xlsx"'
            wb.save(response)
            return response

        # Default to CSV
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="patient_export.csv"'
        response.write('\ufeff'.encode('utf8')) # UTF-8 BOM
        writer = csv.writer(response)
        writer.writerow(headers)
        for row in row_generator():
            writer.writerow(row)
            
        return response

    @action(detail=True, methods=['get'])
    def intake_forms(self, request, pk=None):
        patient    = self.get_object()
        forms      = patient.intake_forms.all()
        serializer = IntakeFormSerializer(forms, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'], url_path='consents')
    def consents(self, request, pk=None):
        patient = self.get_object()
        consents = PatientConsent.objects.filter(
            patient=patient,
            patient__clinic=request.user.clinic,
        ).order_by('-created_at')
        serializer = PatientConsentSerializer(consents, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='create_consent')
    def create_consent(self, request, pk=None):
        """
        POST /api/patients/{id}/create_consent/
        Creates or replaces the patient's consent form (1 per patient).
        """
        patient = self.get_object()

        serializer = PatientConsentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        consent, _created = PatientConsent.objects.update_or_create(
            patient=patient,
            type=serializer.validated_data.get('type', PatientConsent.CONSENT_FORM),
            defaults={
                'full_name':    serializer.validated_data['full_name'],
                'email':        serializer.validated_data['email'],
                'consent_text': serializer.validated_data['consent_text'],
                'signature':    serializer.validated_data['signature'],
            },
        )

        # Also create/update a PatientConsentDocument so it appears in the
        # unified consent documents list alongside Clinic Consent Forms.
        PatientConsentDocument.objects.update_or_create(
            patient=patient,
            type=PatientConsentDocument.TYPE_DATA_PRIVACY,
            defaults={
                'clinic':            patient.clinic,
                'title':             'Data Privacy Consent Form',
                'header_snapshot':   '',
                'body_snapshot':     serializer.validated_data['consent_text'],
                'signature':         serializer.validated_data['signature'],
                'signed_at':         consent.updated_at or timezone.now(),
                'signer_full_name':  serializer.validated_data['full_name'],
                'signer_email':      serializer.validated_data['email'],
            },
        )

        return Response(
            PatientConsentSerializer(consent).data,
            status=status.HTTP_201_CREATED if _created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=['get'], url_path='consent_documents')
    def consent_documents(self, request, pk=None):
        """
        GET /api/patients/{id}/consent_documents/
        Returns all consent documents (historical snapshots) for a patient.
        """
        patient = self.get_object()
        from django.db.models import Q
        documents = self._patient_consent_documents(patient).select_related('source_file').defer('source_file__data')
        serializer = PatientConsentDocumentSerializer(documents, many=True)
        return Response(serializer.data)

    @staticmethod
    def _patient_consent_documents(patient):
        from django.db.models import Q
        return PatientConsentDocument.objects.filter(
            Q(patient=patient) |
            Q(appointment__patient=patient) |
            Q(patient_case__patient=patient)
        ).distinct().order_by('-signed_at')

    @action(detail=True, methods=['get'], url_path=r'consent_documents/(?P<doc_id>[0-9]+)/file')
    def consent_document_file(self, request, pk=None, doc_id=None):
        """
        GET /api/patients/{id}/consent_documents/{doc_id}/file/
        The exact PDF the patient signed (only for consent documents signed against an uploaded PDF).
        """
        from apps.clinics.consent_files import pdf_response
        from apps.clinics.models import ClinicConsentFormFile
        patient = self.get_object()
        document = self._patient_consent_documents(patient).filter(pk=doc_id, source_file__isnull=False).first()
        if document is None:
            return Response({'detail': 'No signed PDF found for this consent document.'}, status=status.HTTP_404_NOT_FOUND)
        return pdf_response(ClinicConsentFormFile.objects.get(pk=document.source_file_id))

    @action(detail=True, methods=['post'], url_path='assign_consent_document')
    def assign_consent_document(self, request, pk=None):
        """
        POST /api/patients/{id}/assign_consent_document/
        Assigns an orphaned consent document to a patient case.
        Requires 'document_id' and 'patient_case_id' in request data.
        """
        patient = self.get_object()
        document_id = request.data.get('document_id')
        case_id = request.data.get('patient_case_id')

        if not document_id or not case_id:
            return Response(
                {'detail': 'document_id and patient_case_id are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from django.db.models import Q
        document = PatientConsentDocument.objects.filter(
            Q(patient=patient) | 
            Q(appointment__patient=patient) | 
            Q(patient_case__patient=patient),
            id=document_id
        ).first()

        if not document:
            return Response(
                {'detail': 'Document not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        from apps.patients.models import PatientCase
        case = PatientCase.objects.filter(id=case_id, patient=patient).first()
        if not case:
            return Response(
                {'detail': 'Case not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        document.patient_case = case
        document.save(update_fields=['patient_case'])
        
        return Response(
            PatientConsentDocumentSerializer(document).data,
            status=status.HTTP_200_OK
        )

    @action(detail=True, methods=['post'], url_path='create_consent_document')
    def create_consent_document(self, request, pk=None):
        """
        POST /api/patients/{id}/create_consent_document/
        Creates a new patient consent document (snapshot for legal audit).
        """
        patient = self.get_object()

        serializer = PatientConsentDocumentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            logger.warning("create_consent_document: invalid fields %s for patient %s", sorted(serializer.errors), patient.pk)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
        patient_case_id = serializer.validated_data.get('patient_case_id')
        doc_type = serializer.validated_data.get('type', PatientConsentDocument.TYPE_CLINIC_CONSENT)
        
        # Enforce ONE form per type per case
        if patient_case_id:
            if PatientConsentDocument.objects.filter(patient_case_id=patient_case_id, type=doc_type).exists():
                return Response(
                    {'error': f'A {doc_type} already exists for this case.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # Signed against an uploaded PDF: the file must belong to this patient's clinic group, and the server
        # (not the browser) writes the line that says which file was signed.
        header_snapshot = serializer.validated_data.get('header_snapshot', '')
        body_snapshot = serializer.validated_data.get('body_snapshot', '')
        source_file = None
        consent_file_id = serializer.validated_data.get('consent_file_id')
        if consent_file_id:
            from apps.clinics.models import ClinicConsentFormFile
            family_ids = list(patient.clinic.main_clinic.get_all_branches().values_list('id', flat=True))
            source_file = (
                ClinicConsentFormFile.objects.defer('data')
                .filter(pk=consent_file_id, consent_form__clinic_id__in=family_ids)
                .first()
            )
            if source_file is None:
                return Response({'detail': 'That consent form file was not found.'}, status=status.HTTP_400_BAD_REQUEST)
            header_snapshot = ''
            body_snapshot = f"Signed the clinic's PDF consent form \"{source_file.name}\" (SHA-256 {source_file.sha256[:16]})."
        elif not body_snapshot.strip():
            return Response({'body_snapshot': ['This field may not be blank.']}, status=status.HTTP_400_BAD_REQUEST)

        document = PatientConsentDocument.objects.create(
            patient=patient,
            clinic=patient.clinic,
            source_file=source_file,
            header_snapshot=header_snapshot,
            body_snapshot=body_snapshot,
            signature=serializer.validated_data['signature'],
            signed_at=serializer.validated_data.get('signed_at', timezone.now()),
            consent_version=serializer.validated_data.get('consent_version', ''),
            signer_full_name=serializer.validated_data['signer_full_name'],
            signer_email=serializer.validated_data['signer_email'],
            type=serializer.validated_data.get('type', PatientConsentDocument.TYPE_CLINIC_CONSENT),
            title=serializer.validated_data.get('title', 'Clinic Consent Form'),
            appointment_id=serializer.validated_data.get('appointment_id'),
            patient_case_id=serializer.validated_data.get('patient_case_id'),
        )
        return Response(
            PatientConsentDocumentSerializer(document).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='email_consent')
    def email_consent(self, request, pk=None):
        """
        POST /api/patients/{id}/email_consent/
        Send a consent form PDF to one or more recipients.
        Accepts multipart/form-data: to, subject, body, attachment (PDF).
        """
        from django.conf import settings
        from django.core.mail import EmailMessage
        import threading

        patient = self.get_object()
        clinic  = patient.clinic

        is_multipart = request.content_type and 'multipart/form-data' in request.content_type
        if is_multipart:
            to_raw  = request.POST.get('to', '')
            subject = request.POST.get('subject', '')
            body    = request.POST.get('body', '')
        else:
            to_raw  = request.data.get('to', '')
            subject = request.data.get('subject', '')
            body    = request.data.get('body', '')

        recipients = [e.strip() for e in to_raw.replace(';', ',').split(',') if e.strip()]
        if not recipients:
            return Response(
                {'detail': 'No recipient email address provided.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not subject:
            subject = f"Data Privacy Consent Form – {patient.get_full_name()}"
        if not body:
            body = (
                f"Dear {patient.get_full_name()},\n\n"
                f"Please find attached your signed Data Privacy Consent Form.\n\n"
                f"Best regards,\n{clinic.name if clinic else 'Clinic Team'}"
            )

        attachment_bytes = None
        patient_slug = patient.get_full_name().replace(' ', '-').lower()
        if is_multipart and 'attachment' in request.FILES:
            attachment_bytes = request.FILES['attachment'].read()

        def _send():
            try:
                email_msg = EmailMessage(
                    subject=subject,
                    body=body,
                    from_email=getattr(clinic, 'email', None) or settings.DEFAULT_FROM_EMAIL,
                    to=recipients,
                )
                if attachment_bytes:
                    email_msg.attach(
                        f"consent-form-{patient_slug}.pdf",
                        attachment_bytes,
                        'application/pdf',
                    )
                email_msg.send(fail_silently=True)
            except Exception:
                pass

        threading.Thread(target=_send, daemon=True).start()

        return Response({'detail': f"Consent form sent to {', '.join(recipients)}"})

    @action(detail=True, methods=['post'], url_path='send_client_form')
    def send_client_form(self, request, pk=None):
        """
        POST /api/patients/{id}/send_client_form/
        Generates a secure single-use token, persists a ClientFormRequest, and
        emails the patient a link to the public form.
        """
        from django.conf import settings as django_settings
        from django.core.mail import EmailMultiAlternatives
        from django.utils import timezone
        from datetime import timedelta
        import threading

        patient = self.get_object()
        clinic  = patient.clinic

        if not patient.email:
            return Response(
                {'detail': 'This patient has no email address on file.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Custom recipient from request body (optional) ──────────────────
        to_email = (request.data.get('to') or patient.email).strip()
        body_override = request.data.get('body', '').strip()

        # ── Create a fresh token valid for 72 hours ────────────────────────
        expires_at = timezone.now() + timedelta(hours=72)
        form_request = ClientFormRequest.objects.create(
            patient=patient,
            expires_at=expires_at,
            sent_by=request.user,
        )

        frontend_base = getattr(django_settings, 'FRONTEND_URL', 'http://localhost:5173')
        form_url = f"{frontend_base}/client-form/{form_request.token}"

        clinic_name = clinic.name if clinic else 'The Clinic'
        patient_name = patient.get_full_name()

        subject = f"Please Complete Your Client Form — {clinic_name}"

        plain_body = body_override or (
            f"Dear {patient_name},\n\n"
            f"We kindly ask you to complete this form prior to your booking so that "
            f"we can ensure we have all necessary information for your session.\n\n"
            f"Please click the link below to begin:\n{form_url}\n\n"
            f"This link expires in 72 hours and can only be used once.\n\n"
            f"Best regards,\n{clinic_name}"
        )

        html_body = f"""
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f6;padding:32px 16px">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 4px 6px rgba(0,0,0,.07)">

        <!-- Header -->
        <tr><td style="background:linear-gradient(135deg,#0ea5e9,#2563eb);padding:32px 40px;text-align:center">
          <h1 style="margin:0;color:#ffffff;font-size:22px;font-weight:700">{clinic_name}</h1>
          <p style="margin:8px 0 0;color:#bae6fd;font-size:14px">Client Information Form</p>
        </td></tr>

        <!-- Body -->
        <tr><td style="padding:40px">
          <p style="margin:0 0 16px;font-size:16px;color:#374151">Dear <strong>{patient_name}</strong>,</p>
          <p style="margin:0 0 24px;font-size:15px;color:#6b7280;line-height:1.6">
            We kindly ask you to complete this form prior to your booking so that we can ensure
            we have all the necessary information for your session.
          </p>

          <!-- CTA Button -->
          <table cellpadding="0" cellspacing="0" style="margin:0 auto 32px">
            <tr><td align="center" style="border-radius:10px;background:#0ea5e9">
              <a href="{form_url}"
                 style="display:inline-block;padding:14px 32px;color:#ffffff;font-size:15px;font-weight:600;text-decoration:none;border-radius:10px">
                Click Here To Start Filling Out
              </a>
            </td></tr>
          </table>

          <p style="margin:0 0 8px;font-size:13px;color:#9ca3af;text-align:center">
            Or copy this link into your browser:
          </p>
          <p style="margin:0 0 32px;font-size:12px;color:#6b7280;text-align:center;word-break:break-all">
            <a href="{form_url}" style="color:#0ea5e9">{form_url}</a>
          </p>

          <div style="background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:16px;font-size:13px;color:#6b7280">
            <strong>Note:</strong> This link expires in <strong>72 hours</strong> and can only be used once.
            If you have any questions, please contact us directly.
          </div>
        </td></tr>

        <!-- Footer -->
        <tr><td style="background:#f9fafb;padding:20px 40px;text-align:center;font-size:12px;color:#9ca3af;border-top:1px solid #e5e7eb">
          Best regards, <strong>{clinic_name}</strong>
        </td></tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""

        def _send():
            try:
                msg = EmailMultiAlternatives(
                    subject=subject,
                    body=plain_body,
                    from_email=getattr(clinic, 'email', None) or django_settings.DEFAULT_FROM_EMAIL,
                    to=[to_email],
                )
                msg.attach_alternative(html_body, 'text/html')
                msg.send(fail_silently=True)
            except Exception:
                pass

        threading.Thread(target=_send, daemon=True).start()

        return Response(
            ClientFormRequestSerializer(form_request).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['get'], url_path='client_form_requests')
    def client_form_requests(self, request, pk=None):
        """GET /api/patients/{id}/client_form_requests/ — list form requests for a patient."""
        patient = self.get_object()
        qs = ClientFormRequest.objects.filter(patient=patient).order_by('-created_at')
        return Response(ClientFormRequestSerializer(qs, many=True).data)

    @action(detail=True, methods=['post'], url_path='archive')
    def archive(self, request, pk=None):
        """
        POST /api/patients/{id}/archive/
        Archives a patient — hides them and their appointments from the diary.
        Any authenticated user can archive.
        """
        patient = self.get_object()

        if patient.is_archived:
            return Response(
                {'detail': 'Patient is already archived.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        patient.archive(archived_by_user=request.user)

        logger.info(
            f"Patient #{patient.patient_number} ({patient.get_full_name()}) "
            f"archived by {request.user.email}"
        )

        return Response(
            {
                'detail':      f'{patient.get_full_name()} has been archived.',
                'patient_id':  patient.id,
                'is_archived': True,
                'archived_at': patient.archived_at,
                'archived_by': request.user.get_full_name(),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='restore')
    def restore(self, request, pk=None):
        """
        POST /api/patients/{id}/restore/
        Restores an archived patient — makes them and their appointments visible again.
        Any authenticated user can restore.
        """
        # get_object() by default uses get_queryset() which excludes archived —
        # we need to fetch directly so archived patients are reachable.
        patient = get_object_or_404(
            Patient,
            pk=pk,
            clinic=request.user.clinic,
            is_deleted=False,
        )

        if not patient.is_archived:
            return Response(
                {'detail': 'Patient is not archived.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        patient.restore()

        logger.info(
            f"Patient #{patient.patient_number} ({patient.get_full_name()}) "
            f"restored by {request.user.email}"
        )

        return Response(
            {
                'detail':      f'{patient.get_full_name()} has been restored.',
                'patient_id':  patient.id,
                'is_archived': False,
            },
            status=status.HTTP_200_OK,
        )


# ─── Intake Form ViewSet ──────────────────────────────────────────────────────

class IntakeFormViewSet(viewsets.ModelViewSet):
    queryset           = IntakeForm.objects.all().select_related('patient', 'completed_by')
    serializer_class   = IntakeFormSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend]
    filterset_fields   = ['patient', 'completed_by']

    def get_queryset(self):
        user = self.request.user
        if user.is_owner:
            return self.queryset
        return self.queryset.filter(patient__clinic=user.clinic)


# ─── Portal Service Management (admin) ───────────────────────────────────────

class ServiceCategoryViewSet(viewsets.ModelViewSet):
    queryset           = ServiceCategory.objects.filter(is_deleted=False)
    serializer_class   = ServiceCategorySerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields   = ['is_active']
    search_fields      = ['name']

    def get_queryset(self):
        return self.queryset.filter(clinic=self.request.user.clinic)

    def perform_create(self, serializer):
        serializer.save(clinic=self.request.user.clinic)


class PortalServiceViewSet(viewsets.ModelViewSet):
    queryset           = PortalService.objects.filter(is_deleted=False).select_related('category', 'clinic')
    serializer_class   = PortalServiceSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields   = ['is_active', 'category']
    search_fields      = ['name', 'description']

    def get_queryset(self):
        return self.queryset.filter(clinic=self.request.user.clinic)

    def perform_create(self, serializer):
        serializer.save(clinic=self.request.user.clinic)


# ─── Portal Link management (admin) ──────────────────────────────────────────

class PortalLinkViewSet(viewsets.ModelViewSet):
    queryset           = PortalLink.objects.select_related('clinic')
    serializer_class   = PortalLinkAdminSerializer
    permission_classes = [IsAuthenticated]
    http_method_names  = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        if not user.clinic:
            return self.queryset.none()

        main_clinic = user.clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        base_qs = self.queryset.filter(clinic_id__in=all_branch_ids)

        if not user.is_owner:
            if user.is_branch_manager:
                assigned_branches = list(user.get_managed_branches().values_list('id', flat=True))
            else:
                assigned_branches = get_assigned_branch_ids(user)
                if not assigned_branches and user.clinic_branch_id:
                    assigned_branches = [user.clinic_branch_id]
            base_qs = base_qs.filter(clinic_id__in=assigned_branches)

        return base_qs

    def list(self, request, *args, **kwargs):
        user = request.user
        if not user.clinic:
            return Response([])

        from apps.clinics.models import Clinic
        main_clinic = user.clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        branches_qs = Clinic.objects.filter(id__in=all_branch_ids, is_active=True, is_deleted=False)

        if not user.is_owner:
            if user.is_branch_manager:
                assigned_branches = list(user.get_managed_branches().values_list('id', flat=True))
            else:
                assigned_branches = get_assigned_branch_ids(user)
                if not assigned_branches and user.clinic_branch_id:
                    assigned_branches = [user.clinic_branch_id]
            branches_qs = branches_qs.filter(id__in=assigned_branches)

        # Auto-create missing portal links for authorized active branches
        for branch in branches_qs:
            portal_link, created = PortalLink.get_or_create_for_clinic(branch)
            if created:
                logger.info(f"Portal link auto-created for branch: {branch.name}")

        queryset = self.get_queryset().filter(clinic__is_active=True, clinic__is_deleted=False)
        serializer = self.get_serializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        instance   = self.get_object()
        serializer = self.get_serializer(instance, context={'request': request})
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance   = self.get_object()
        serializer = self.get_serializer(
            instance, data=request.data, partial=True, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        logger.info(
            f"Portal link updated for clinic: {instance.clinic.name} "
            f"by {request.user.email}"
        )
        return Response(serializer.data)

    # ── POST /api/portal-links/<id>/regenerate/ ───────────────────────────────
    @action(detail=True, methods=['post'], url_path='regenerate')
    def regenerate(self, request, pk=None):
        """
        Rotate the portal token.  The old token is immediately invalidated —
        any previously distributed QR codes / links will stop working.
        A fresh, cryptographically-random token is generated and saved.

        Architecture note: PortalLink.regenerate_token() already exists on the
        model; this action simply exposes it via the REST API.
        Future hooks (e.g. QR analytics reset, campaign token support) belong
        in the model method, not here.
        """
        instance = self.get_object()
        instance.regenerate_token()          # updates token + saves in-place
        serializer = self.get_serializer(instance, context={'request': request})
        logger.info(
            "Portal link token regenerated for clinic '%s' by %s",
            instance.clinic.name, request.user.email,
        )
        return Response(serializer.data)


# ─── Portal Booking management (admin) ───────────────────────────────────────

class PortalBookingAdminViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PortalBooking.objects.select_related(
        'portal_link__clinic', 'service', 'practitioner__user'
    )
    serializer_class   = PortalBookingResponseSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields   = ['status']
    ordering_fields    = ['appointment_date', 'created_at']

    def get_queryset(self):
        user = self.request.user
        if not user.clinic:
            return self.queryset.none()
        main_clinic    = user.clinic.main_clinic
        all_branch_ids = list(
            main_clinic.get_all_branches().values_list('id', flat=True)
        )
        return self.queryset.filter(portal_link__clinic_id__in=all_branch_ids)

    @action(detail=True, methods=['patch'])
    def update_status(self, request, pk=None):
        booking    = self.get_object()
        # S3-A (SEC-28, D-2): confirming creates the client and the appointment at the booking's branch (or the
        # portal's clinic), so any status change needs the right to change that branch's Diary. The Owner passes.
        from apps.accounts.utils.rbac import require_diary_write_branch
        require_diary_write_branch(request.user, booking.branch or getattr(booking.portal_link, 'clinic', None))
        new_status = request.data.get('status')
        allowed    = [s[0] for s in PortalBooking.STATUS_CHOICES]

        if new_status not in allowed:
            return Response(
                {'status': f'Must be one of: {", ".join(allowed)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        booking.status = new_status
        booking.save(update_fields=['status', 'updated_at'])

        result = {'id': booking.id, 'status': booking.status}

        if new_status == 'CONFIRMED':
            try:
                patient, appointment = _confirm_portal_booking(booking, request.user)
                result['patient_id']     = patient.id
                result['patient_number'] = patient.patient_number
                result['patient_name']   = patient.get_full_name()
                result['appointment_id'] = appointment.id if appointment else None
                logger.info(
                    f"Portal booking #{booking.reference_number} confirmed. "
                    f"Patient: {patient.patient_number}, "
                    f"Appointment: {appointment.id if appointment else 'N/A'}"
                )
            except ArchivedClientError:
                # O-4: new bookings refuse archived clients; staff restore the client first.
                result['warning'] = 'This client is archived. Restore the client before confirming this booking.'
            except Exception as e:
                logger.error(f"Failed to create patient/appointment from portal booking: {e}")
                result['warning'] = 'Booking confirmed but failed to auto-create patient record.'

        return Response(result)


# ─── Public Portal endpoints (no auth) ───────────────────────────────────────

def _get_portal_link(token_or_slug):
    from django.db.models import Q
    from apps.clinics.models import Clinic
    from django.http import Http404

    portal_link = PortalLink.objects.filter(
        Q(token=token_or_slug) | Q(clinic__slug=token_or_slug),
        is_active=True
    ).first()

    if portal_link:
        return portal_link

    clinic = Clinic.objects.filter(slug=token_or_slug, is_active=True, is_deleted=False).first()
    if clinic:
        portal_link, created = PortalLink.get_or_create_for_clinic(clinic)
        if created:
            logger.info(f"Portal link auto-created on public access for branch: {clinic.name}")
        if portal_link.is_active:
            return portal_link

    raise Http404("No active patient portal found for this link.")

class PublicPortalView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)
        serializer  = PortalLinkPublicSerializer(portal_link, context={'request': request})
        return Response(serializer.data)


def _not_bookable_response(clinic):
    """
    O-4 applied to online booking (2026-12-26): an archived client cannot get a new booking. Same answer as public
    rebooking: a 400 with code `not_bookable` and the clinic's contact details, and no new profile.
    """
    phone = (getattr(clinic, 'phone', '') or '').strip()
    email = (getattr(clinic, 'email', '') or '').strip()
    contact = ' or '.join(part for part in (phone, email) if part)
    name = (getattr(clinic, 'name', '') or '').strip() or 'the clinic'
    detail = (
        f"We can't complete this booking online. Please contact {name}"
        + (f" on {contact}" if contact else "")
        + " to book your appointment."
    )
    return Response(
        {'detail': detail, 'code': 'not_bookable', 'clinic_phone': phone, 'clinic_email': email},
        status=status.HTTP_400_BAD_REQUEST,
    )


class PublicPortalCheckEmailView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token_or_slug: str):
        from apps.patients.services.matching_service import PatientMatchingService

        portal_link = _get_portal_link(token_or_slug)
        serializer = PublicPortalCheckEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data['email'].strip().lower()
        date_of_birth = serializer.validated_data['date_of_birth']

        # The client is found by email AND date of birth across the whole clinic group, without signing in.
        # 8.C (2026-12-26): merged-away profiles are skipped, the oldest live profile is chosen every time, different
        # people sharing the email and date of birth (twins) are not guessed between, and an archived client is told
        # to contact the clinic (O-4). Archived and twin cases answer "no match", so nothing about them is revealed.
        lookup = PatientMatchingService.find_returning_patient(portal_link.clinic, email, date_of_birth)

        if lookup.archived:
            refusal = _not_bookable_response(portal_link.clinic)
            return Response(
                {"match": False, "not_bookable": True, **refusal.data},
                status=status.HTTP_200_OK,
            )

        patient = lookup.patient
        if patient:
            # Mask phone: e.g. "09171234567" -> "********4567"
            masked_phone = patient.phone
            if masked_phone and len(masked_phone) > 4:
                masked_phone = "*" * (len(masked_phone) - 4) + masked_phone[-4:]
            
            # Get initials
            initials = ""
            if patient.first_name:
                initials += patient.first_name[0].upper() + "."
            if patient.last_name:
                initials += patient.last_name[0].upper() + "."
            
            return Response({
                "match": True,
                "initials": initials,
                "phone_last4": masked_phone[-4:] if masked_phone else ""
            })
        
        return Response({"match": False})


class PublicPortalBookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        
        from apps.patients.services.matching_service import PatientMatchingService, MATCH_EXACT

        is_returning = data.get('is_returning_patient') in (True, 'true', 'True', 1, '1')
        known_patient = None
        if is_returning:
            email = (data.get('patient_email') or '').strip().lower()
            dob = data.get('patient_date_of_birth')

            # The same lookup as the email check, so the booking goes to the client that step welcomed back.
            lookup = PatientMatchingService.find_returning_patient(portal_link.clinic, email, dob)
            if lookup.archived:
                return _not_bookable_response(portal_link.clinic)
            patient = lookup.patient
            if patient:
                known_patient = patient
                data['patient_first_name'] = patient.first_name
                data['patient_last_name'] = patient.last_name
                if patient.phone:
                    data['patient_phone'] = patient.phone
                else:
                    # Nothing on file (an older record): leave it blank rather than refuse the booking, and never keep
                    # the masked number the page shows.
                    data.pop('patient_phone', None)
            else:
                return Response({'detail': 'Patient mismatch.'}, status=status.HTTP_400_BAD_REQUEST)

        serializer = PortalBookingCreateSerializer(
            data=data,
            context={
                'request': request,
                'portal_link': portal_link,
                'is_returning_patient': is_returning
            },
        )

        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # ── Validate practitioner is assigned to the service (if service restricts) ──
        validated  = serializer.validated_data
        service_obj = validated.get('service')
        prac_obj    = validated.get('practitioner')
        consent_id  = validated.get('consent_id')
        dp_doc_id   = request.data.get('data_privacy_document_id')
        cc_doc_id   = request.data.get('clinic_consent_document_id')

        consent = None
        if consent_id:
            consent = PatientConsent.objects.filter(
                id=consent_id,
                portal_link=portal_link,
            ).first()
            if not consent:
                return Response(
                    {'detail': 'Consent record not found or invalid.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if service_obj and prac_obj:
            assigned_ids = list(service_obj.assigned_practitioners.values_list('id', flat=True))
            if assigned_ids and prac_obj.id not in assigned_ids:
                return Response(
                    {'detail': 'The selected practitioner does not offer this service.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── O-4: an archived client cannot get a new booking (checked before anything is saved) ──
        if known_patient is None:
            archived_check = PatientMatchingService.match_patient(
                first_name=validated.get('patient_first_name'),
                last_name=validated.get('patient_last_name'),
                dob=validated.get('patient_date_of_birth'),
                phone=normalize_international_phone(validated.get('patient_phone') or ''),
                clinic=validated.get('branch') or portal_link.clinic,
                email=validated.get('patient_email'),
            )
            if (archived_check.status == MATCH_EXACT and archived_check.existing_patient
                    and archived_check.existing_patient.is_archived):
                return _not_bookable_response(portal_link.clinic)

        booking = serializer.save(portal_link=portal_link)

        # ── Auto-confirm: skip PENDING, immediately create patient + appointment ──
        try:
            # Set status to CONFIRMED right away
            booking.status = 'CONFIRMED'
            booking.save(update_fields=['status', 'updated_at'])

            # Create patient + diary appointment
            patient, _appointment = _confirm_portal_booking(
                booking, confirmed_by_user=None, known_patient=known_patient,
            )

            # ── Broadcast real-time calendar event ─────────────────────────
            try:
                from apps.appointments.serializers import AppointmentSerializer
                emit_calendar_event(   # S3-F: to the appointment's branch only
                    _appointment.clinic_id,
                    'APPOINTMENT_CREATED',
                    dict(AppointmentSerializer(_appointment).data),
                )
            except Exception as _ws_err:
                logger.warning(
                    f"Calendar WS emit failed for portal booking "
                    f"#{booking.reference_number}: {_ws_err}"
                )

            if consent and consent.patient_id is None:
                consent.patient = patient
                consent.save(update_fields=['patient', 'updated_at'])

            # Bind consent documents to the appointment and case
            if dp_doc_id or cc_doc_id:
                docs_to_update = PatientConsentDocument.objects.filter(
                    id__in=[id_ for id_ in [dp_doc_id, cc_doc_id] if id_]
                )
                for doc in docs_to_update:
                    if not doc.patient_id:
                        doc.patient = patient
                    doc.appointment = _appointment
                    doc.patient_case = _appointment.patient_case
                    doc.save(update_fields=['patient', 'appointment', 'patient_case'])

            logger.info(
                f"Portal booking #{booking.reference_number} auto-confirmed "
                f"for clinic '{portal_link.clinic.name}'"
            )

            # Send booking confirmation email
            try:
                from apps.common.email_utils import send_booking_confirmation_email
                send_booking_confirmation_email(booking)
            except Exception as email_err:
                logger.warning(
                    f"Booking confirmation email failed for #{booking.reference_number}: {email_err}"
                )
        except ArchivedClientError:
            # Archived after the check above (a second or two apart): nothing was confirmed, so drop the booking.
            booking.delete()
            return _not_bookable_response(portal_link.clinic)
        except Exception as e:
            logger.error(
                f"Auto-confirm failed for portal booking #{booking.reference_number}: {e}\n"
                f"{traceback.format_exc()}"
            )

        # Public reply (2026-12-26, owner decision): a returning client typed only an email and a date of birth, so the
        # reply shows first name and last initial only, no phone number, and never the internal client number.
        response_serializer = PortalBookingResponseSerializer(
            booking, context={'request': request, 'public_reply': True, 'mask_identity': is_returning}
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class PublicPortalConsentCreateView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)

        serializer = PublicPatientConsentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Try to find existing patient by email to link the consent
        patient = None
        email = serializer.validated_data.get('email')
        if email:
            patient = Patient.objects.filter(
                email__iexact=email,
                clinic=portal_link.clinic,
            ).first()

        # Get client IP for audit trail
        ip_address = None
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip_address = x_forwarded_for.split(',')[0].strip()
        else:
            ip_address = request.META.get('REMOTE_ADDR')

        # Create the consent directly to ensure portal_link is properly set
        # (serializer.save() may not properly handle the portal_link kwarg)
        consent = PatientConsent.objects.create(
            portal_link=portal_link,
            patient=patient,
            full_name=serializer.validated_data['full_name'],
            email=email,
            consent_text=serializer.validated_data['consent_text'],
            signature=serializer.validated_data['signature'],
            type=PatientConsent.CONSENT_FORM,
        )

        # Also create a PatientConsentDocument so it appears in the unified
        # consent documents list alongside Clinic Consent Forms.
        document = PatientConsentDocument.objects.create(
            patient=patient,
            clinic=portal_link.clinic,
            type=PatientConsentDocument.TYPE_DATA_PRIVACY,
            title='Data Privacy Consent Form',
            header_snapshot='',
            body_snapshot=serializer.validated_data['consent_text'],
            signature=serializer.validated_data['signature'],
            signed_at=consent.created_at,
            signer_full_name=serializer.validated_data['full_name'],
            signer_email=email,
            ip_address=ip_address,
        )

        response_data = PublicPatientConsentCreateSerializer(consent).data
        response_data['document_id'] = document.id

        return Response(
            response_data,
            status=status.HTTP_201_CREATED,
        )


class PublicClinicConsentDocumentCreateView(APIView):
    """
    POST /api/public/portal/{token}/clinic_consent/
    Creates a clinic consent document snapshot during portal booking.
    """
    permission_classes = [AllowAny]

    def post(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)

        serializer = PublicPatientConsentDocumentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Get client IP for audit
        ip_address = None
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip_address = x_forwarded_for.split(',')[0].strip()
        else:
            ip_address = request.META.get('REMOTE_ADDR')

        # Try to find existing patient by email to link the consent document
        patient = None
        email = serializer.validated_data.get('signer_email')
        if email:
            patient = Patient.objects.filter(
                email__iexact=email,
                clinic=portal_link.clinic,
            ).first()

        # What the patient signed. For an uploaded PDF the server decides this (the patient only names the file
        # they viewed): the record keeps a link to that exact file and a plain-words line, never client-made text.
        header_snapshot = serializer.validated_data.get('header_snapshot', '')
        body_snapshot = serializer.validated_data.get('body_snapshot', '')
        source_file = None
        from apps.clinics.models import ClinicConsentForm
        enabled_form = ClinicConsentForm.enabled_for(portal_link.clinic)
        if enabled_form is not None and enabled_form.content_type == ClinicConsentForm.CONTENT_PDF:
            viewed_id = serializer.validated_data.get('consent_file_id')
            if viewed_id != enabled_form.active_file_id:
                return Response(
                    {'detail': 'The clinic has updated its consent form. Please open it again and sign the new version.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            source_file = enabled_form.active_file
            header_snapshot = ''
            body_snapshot = f"Signed the clinic's PDF consent form \"{source_file.name}\" (SHA-256 {source_file.sha256[:16]})."
        elif not body_snapshot.strip():
            return Response({'body_snapshot': ['This field may not be blank.']}, status=status.HTTP_400_BAD_REQUEST)

        document = PatientConsentDocument.objects.create(
            patient=patient,
            clinic=portal_link.clinic,
            source_file=source_file,
            header_snapshot=header_snapshot,
            body_snapshot=body_snapshot,
            signature=serializer.validated_data['signature'],
            signed_at=timezone.now(),
            consent_version=serializer.validated_data.get('consent_version', ''),
            signer_full_name=serializer.validated_data['signer_full_name'],
            signer_email=serializer.validated_data['signer_email'],
            type=PatientConsentDocument.TYPE_CLINIC_CONSENT,
            title=serializer.validated_data.get('title', 'Clinic Consent Form'),
            ip_address=ip_address,
        )
        return Response(
            PatientConsentDocumentSerializer(document).data,
            status=status.HTTP_201_CREATED,
        )


class PublicClinicConsentFormView(APIView):
    """
    GET /api/public/portal/{token}/clinic_consent/
    Returns the active clinic consent form for the portal, if any.
    """
    permission_classes = [AllowAny]

    def get(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)

        from apps.clinics.models import ClinicConsentForm
        from apps.clinics.serializers import PublicClinicConsentFormSerializer

        # Only a form that is Enabled and has something to show; Disabled and Not configured both give 404.
        consent = ClinicConsentForm.enabled_for(portal_link.clinic)

        if not consent:
            return Response(
                {'detail': 'No active clinic consent form found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        data = PublicClinicConsentFormSerializer(consent, context={'request': request}).data
        data['clinic_name'] = portal_link.clinic.name
        return Response(data)


class PublicClinicConsentFileView(APIView):
    """
    GET /api/public/portal/{token}/clinic_consent/file/
    The clinic's consent PDF for the booking page, only while the form is Enabled and set to PDF.
    """
    permission_classes = [AllowAny]

    def get(self, request, token_or_slug: str):
        from apps.clinics.consent_files import pdf_response
        from apps.clinics.models import ClinicConsentForm, ClinicConsentFormFile
        portal_link = _get_portal_link(token_or_slug)

        consent = ClinicConsentForm.enabled_for(portal_link.clinic)
        if consent is None or consent.content_type != ClinicConsentForm.CONTENT_PDF:
            return Response({'detail': 'No consent form PDF is available.'}, status=status.HTTP_404_NOT_FOUND)
        return pdf_response(ClinicConsentFormFile.objects.get(pk=consent.active_file_id))


class PublicAvailableSlotsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token_or_slug: str):
        portal_link = _get_portal_link(token_or_slug)

        service_id      = request.query_params.get('service')
        date_str        = request.query_params.get('date')
        practitioner_id = request.query_params.get('practitioner')

        if not service_id or not date_str:
            return Response(
                {'detail': 'service and date query params are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Services are owned by the main clinic family, not the individual branch
        main_clinic = portal_link.clinic.parent_clinic if portal_link.clinic.parent_clinic_id else portal_link.clinic

        service = get_object_or_404(
            ClinicService,
            pk=service_id,
            clinic=main_clinic,
            is_active=True,
            show_in_portal=True,
            is_package=False,
        )

        from datetime import time, date as date_type, timedelta, datetime
        from apps.appointments.models import Appointment
        from apps.appointments.models import PractitionerSchedule
        from apps.appointments.models import BlockAppointment
        from apps.clinics.models import Practitioner

        try:
            target_date = date_type.fromisoformat(date_str)
        except ValueError:
            return Response({'detail': 'Invalid date format. Use YYYY-MM-DD.'}, status=400)

        if target_date < date_type.today():
            return Response({'detail': 'Cannot book a past date.'}, status=400)

        duration = service.duration_minutes

        # ── Practitioner availability ──────────────────────────────────────────
        practitioner_obj = None
        if practitioner_id:
            try:
                practitioner_obj = Practitioner.objects.select_related('user').get(
                    id=practitioner_id,
                    is_deleted=False,
                    user__is_active=True,
                )
            except Practitioner.DoesNotExist:
                pass

        from apps.appointments.availability_service import generate_available_slots, time_to_minutes
        booked_ranges = []

        if practitioner_id:
            diary_qs = Appointment.objects.filter(
                date=target_date,
                practitioner_id=practitioner_id,
                status__in=['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS'],
                is_deleted=False,   # O-4 (2026-12-09): archived clients' appointments still hold their time
            )
        else:
            diary_qs = Appointment.objects.filter(
                date=target_date,
                clinic=portal_link.clinic,
                status__in=['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS'],
                is_deleted=False,   # O-4 (2026-12-09): archived clients' appointments still hold their time
            )

        for appt in diary_qs:
            booked_ranges.append((
                time_to_minutes(appt.start_time),
                time_to_minutes(appt.end_time),
            ))

        if practitioner_id:
            portal_qs = PortalBooking.objects.filter(
                appointment_date=target_date,
                practitioner_id=practitioner_id,
                status__in=['PENDING', 'CONFIRMED'],
            )
        else:
            portal_qs = PortalBooking.objects.filter(
                portal_link=portal_link,
                appointment_date=target_date,
                status__in=['PENDING', 'CONFIRMED'],
            )

        for booking in portal_qs:
            booking_start            = time_to_minutes(booking.appointment_time)
            booking_service_duration = (
                booking.service.duration_minutes if booking.service else duration
            )
            booking_end = booking_start + booking_service_duration
            booked_ranges.append((booking_start, booking_end))

        # Add block appointments to blocked ranges
        block_qs = BlockAppointment.objects.filter(
            clinic=portal_link.clinic,
            date=target_date,
            is_deleted=False,
        )
        if practitioner_obj:
            block_qs = block_qs.filter(BlockAppointment.affecting(practitioner_obj)).distinct()

        for block in block_qs:
            booked_ranges.append((
                time_to_minutes(block.start_time),
                time_to_minutes(block.end_time),
            ))

        available = generate_available_slots(
            practitioner=practitioner_obj,
            target_date=target_date,
            duration_minutes=duration,
            booked_ranges=booked_ranges,
            slot_interval=15,
            branch=portal_link.clinic,
        )

        return Response({'date': date_str, 'slots': available})


class PortalBookingDiaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        date_from = request.query_params.get('date_from')
        date_to   = request.query_params.get('date_to')

        if not date_from or not date_to:
            return Response(
                {'detail': 'date_from and date_to are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        bookings = PortalBooking.objects.filter(
            portal_link__clinic=request.user.clinic,
            appointment_date__gte=date_from,
            appointment_date__lte=date_to,
            status='PENDING',
        ).select_related('service', 'practitioner__user')

        practitioner_id = request.query_params.get('practitioner')
        if practitioner_id:
            bookings = bookings.filter(practitioner_id=practitioner_id)

        clinic_branch = request.query_params.get('clinic_branch')
        if clinic_branch:
            bookings = bookings.filter(portal_link__clinic_id=clinic_branch)

        from datetime import datetime, timedelta
        data = []
        for b in bookings:
            duration = b.service.duration_minutes if b.service else 60
            start_dt = datetime.combine(b.appointment_date, b.appointment_time)
            end_dt   = start_dt + timedelta(minutes=duration)

            data.append({
                'id':               b.id,
                'reference_number': b.reference_number,
                'status':           b.status,
                'patient_name':     f"{b.patient_first_name} {b.patient_last_name}",
                'patient_phone':    b.patient_phone,
                'patient_email':    b.patient_email,
                'service_name':     b.service.name if b.service else '—',
                'practitioner_id':  b.practitioner_id,
                'practitioner_name': (
                    b.practitioner.user.get_full_name() if b.practitioner else 'Any Available'
                ),
                'date':             b.appointment_date.strftime('%Y-%m-%d'),
                'start_time':       b.appointment_time.strftime('%H:%M'),
                'end_time':         end_dt.strftime('%H:%M'),
                'duration_minutes': duration,
                'notes':            b.notes,
            })

        return Response(data)


# ─── Public Client Form endpoints (no auth) ───────────────────────────────────

class PublicClientFormView(APIView):
    """
    GET /api/public/client-form/{token}/
    Returns minimal info (clinic name, patient first name) so the email-verify
    page can display a friendly greeting — without leaking sensitive data.
    """
    permission_classes = [AllowAny]

    def get(self, request, token):
        from django.utils import timezone as tz

        try:
            form_request = ClientFormRequest.objects.select_related(
                'patient__clinic'
            ).get(token=token)
        except ClientFormRequest.DoesNotExist:
            return Response({'detail': 'Invalid or expired link.'}, status=status.HTTP_404_NOT_FOUND)

        if form_request.is_completed:
            return Response({'detail': 'This form has already been completed.'}, status=status.HTTP_410_GONE)

        if tz.now() > form_request.expires_at:
            return Response({'detail': 'This link has expired.'}, status=status.HTTP_410_GONE)

        patient     = form_request.patient
        clinic_name = patient.clinic.name if patient.clinic else 'The Clinic'

        return Response({
            'clinic_name':   clinic_name,
            'patient_first': patient.first_name,
            'expires_at':    form_request.expires_at,
        })


class PublicClientFormVerifyView(APIView):
    """
    POST /api/public/client-form/{token}/verify/
    Body: { "email": "patient@example.com" }
    If the email matches the patient linked to the token, returns the patient's
    current profile data for pre-filling the form.
    """
    permission_classes = [AllowAny]

    def post(self, request, token):
        from django.utils import timezone as tz

        serializer = PublicClientFormVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            form_request = ClientFormRequest.objects.select_related('patient').get(token=token)
        except ClientFormRequest.DoesNotExist:
            return Response({'detail': 'Invalid or expired link.'}, status=status.HTTP_404_NOT_FOUND)

        if form_request.is_completed:
            return Response({'detail': 'This form has already been completed.'}, status=status.HTTP_410_GONE)

        if tz.now() > form_request.expires_at:
            return Response({'detail': 'This link has expired.'}, status=status.HTTP_410_GONE)

        submitted_email = serializer.validated_data['email'].strip().lower()
        patient_email   = (form_request.patient.email or '').strip().lower()

        if submitted_email != patient_email:
            return Response(
                {'detail': 'The email address does not match our records.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        patient = form_request.patient
        return Response({
            'first_name':    patient.first_name,
            'last_name':     patient.last_name,
            'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else '',
            'gender':        patient.gender,
            'address':       patient.address,
            'province':      patient.province,
            'city':          patient.city,
            'postal_code':   patient.postal_code,
            # Emergency contact
            'emergency_contact_name':         patient.emergency_contact_name,
            'emergency_contact_phone':        patient.emergency_contact_phone,
            'emergency_contact_relationship': patient.emergency_contact_relationship,
            # Medical info
            'philhealth_number':  patient.philhealth_number,
            'medical_conditions': patient.medical_conditions,
            'allergies':          patient.allergies,
            'medications':        patient.medications,
        })


class PublicClientFormSubmitView(APIView):
    """
    POST /api/public/client-form/{token}/submit/
    Validates the email and updates the patient record, then marks the token used.
    """
    permission_classes = [AllowAny]

    def post(self, request, token):
        from django.utils import timezone as tz

        try:
            form_request = ClientFormRequest.objects.select_related('patient').get(token=token)
        except ClientFormRequest.DoesNotExist:
            return Response({'detail': 'Invalid or expired link.'}, status=status.HTTP_404_NOT_FOUND)

        if form_request.is_completed:
            return Response({'detail': 'This form has already been completed.'}, status=status.HTTP_410_GONE)

        if tz.now() > form_request.expires_at:
            return Response({'detail': 'This link has expired.'}, status=status.HTTP_410_GONE)

        # Email re-verification on submit (prevents someone guessing the URL)
        submitted_email = (request.data.get('email') or '').strip().lower()
        patient_email   = (form_request.patient.email or '').strip().lower()
        if submitted_email != patient_email:
            return Response(
                {'detail': 'Email verification failed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PublicClientFormSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data    = serializer.validated_data
        patient = form_request.patient

        # Update patient profile
        patient.first_name    = data['first_name']
        patient.last_name     = data['last_name']
        patient.date_of_birth = data['date_of_birth']
        patient.gender        = data['gender']
        patient.address       = data['address']
        patient.province      = data['province']
        patient.city          = data['city']
        if data.get('postal_code'):
            patient.postal_code = data['postal_code']
        # Emergency contact
        patient.emergency_contact_name         = data['emergency_contact_name']
        patient.emergency_contact_phone        = data['emergency_contact_phone']
        patient.emergency_contact_relationship = data['emergency_contact_relationship']
        # Medical info
        if data.get('philhealth_number'):
            patient.philhealth_number = data['philhealth_number']
        patient.medical_conditions = data.get('medical_conditions', '')
        patient.allergies          = data.get('allergies', '')
        patient.medications        = data.get('medications', '')
        patient.save(update_fields=[
            'first_name', 'last_name', 'date_of_birth', 'gender',
            'address', 'province', 'city', 'postal_code',
            'emergency_contact_name', 'emergency_contact_phone', 'emergency_contact_relationship',
            'philhealth_number', 'medical_conditions', 'allergies', 'medications',
        ])

        # Mark token as used and record consent
        now = tz.now()
        form_request.is_completed  = True
        form_request.completed_at  = now
        form_request.accepted_terms   = data['accepted_terms']
        form_request.accepted_privacy = data['accepted_privacy']
        form_request.accepted_at      = now
        form_request.save(update_fields=[
            'is_completed', 'completed_at',
            'accepted_terms', 'accepted_privacy', 'accepted_at',
        ])

        return Response({'detail': 'Your information has been saved. Thank you!'})


# ─── Patient Case ViewSet ──────────────────────────────────────────────────────

# Roles allowed to permanently delete a case. Intentionally empty: the check this replaces compared
# against the codes OWNER and MANAGER, which no user held at the time, so the answer was always 403. The
# 2026-10-22 Owner / Branch Manager rename keeps that behavior; add ROLE_OWNER here to enable it.
CASE_HARD_DELETE_ROLES = ()


class PatientCaseViewSet(viewsets.ModelViewSet):
    """ViewSet for managing patient clinical cases."""
    queryset = PatientCase.objects.all()
    serializer_class = PatientCaseSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['patient', 'status', 'is_archived']
    ordering_fields = ['created_at', '-created_at']

    def get_queryset(self):
        user = self.request.user
        if not user.clinic:
            return self.queryset.none()

        main_clinic = user.clinic.main_clinic
        all_branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        return self.queryset.filter(patient__clinic_id__in=all_branch_ids)

    @action(detail=True, methods=['get'])
    def session_logs(self, request, pk=None):
        patient_case = self.get_object()
        logs = patient_case.session_logs.all()
        serializer = PatientCaseSessionLogSerializer(logs, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        case = self.get_object()
        case.is_archived = True
        case.save(update_fields=['is_archived'])
        return Response({'status': 'archived'})

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        case = self.get_object()
        case.is_archived = False
        case.save(update_fields=['is_archived'])
        return Response({'status': 'restored'})

    @action(detail=True, methods=['get'], url_path='payment-summary')
    def payment_summary(self, request, pk=None):
        """GET /api/cases/{id}/payment-summary/ — Returns package payment totals for a case."""
        from decimal import Decimal
        from apps.billing.models import Invoice
        
        case = self.get_object()
        
        latest_apt = case.case_appointments.order_by('-created_at').first()
        service = latest_apt.service if latest_apt else None
        
        from apps.patients.services.session_engine import SessionEngine
        stats = SessionEngine.get_session_stats(case, service=service)
        
        if stats.get('allocation_source') != 'PACKAGE':
            return Response({
                'is_package': False,
                'package_total': 0,
                'total_paid': 0,
                'outstanding_balance': 0,
            })
        
        # Find all non-deleted invoices linked to this case
        from django.db.models import Q
        case_invoices = Invoice.objects.filter(
            Q(patient_case=case) | Q(appointment__patient_case=case),
            is_deleted=False,
        ).prefetch_related('payments').distinct()
        
        # If case.package_cost is empty, fallback to the first invoice's total amount
        package_total = case.package_cost
        if not package_total:
            first_invoice = case_invoices.order_by('created_at').first()
            if first_invoice:
                package_total = first_invoice.total_amount
            else:
                package_total = service.price if service and service.price else Decimal('0')

        total_paid = sum(
            sum(p.amount for p in inv.payments.all())
            for inv in case_invoices
        )
        outstanding_balance = max(Decimal('0'), package_total - total_paid)
        
        return Response({
            'is_package': True,
            'package_total': str(package_total),
            'total_paid': str(total_paid),
            'outstanding_balance': str(outstanding_balance),
        })

    @action(detail=True, methods=['get'])
    def deletion_impact(self, request, pk=None):
        case = self.get_object()
        return Response({
            'appointments': case.case_appointments.count() if hasattr(case, 'case_appointments') else 0,
            'notes': case.clinical_notes.count() if hasattr(case, 'clinical_notes') else 0,
            'letters': case.letters.count() if hasattr(case, 'letters') else 0,
            'documents': case.documents.count() if hasattr(case, 'documents') else 0,
            'invoices': case.package_cases.count() if hasattr(case, 'package_cases') else (1 if case.package_invoice else 0),
            'completed_sessions': case.completed_sessions,
            'remaining_sessions': case.approved_sessions - case.completed_sessions if case.approved_sessions else 0
        })

    def destroy(self, request, *args, **kwargs):
        user = request.user
        if user.role not in CASE_HARD_DELETE_ROLES:
            return Response({'detail': 'You do not have permission to permanently delete cases.'}, status=status.HTTP_403_FORBIDDEN)
            
        case = self.get_object()
        
        with transaction.atomic():
            # 1. Delete associated appointments
            if hasattr(case, 'case_appointments'):
                case.case_appointments.all().delete()
                
            # 2. Delete clinical notes
            if hasattr(case, 'clinical_notes'):
                case.clinical_notes.all().delete()
                
            # 3. Delete letters
            if hasattr(case, 'letters'):
                case.letters.all().delete()
                
            # 4. Delete documents
            if hasattr(case, 'documents'):
                case.documents.all().delete()
                
            if hasattr(case, 'consent_documents'):
                case.consent_documents.all().delete()
                
            # 5. Delete invoices
            if case.package_invoice:
                case.package_invoice.delete()
                
            # Now delete the case itself
            case.delete()
            
        return Response(status=status.HTTP_204_NO_CONTENT)

def _merge_patients_in_customer(user, primary_id, duplicate_id):
    """R-30 (SEC-27): a merge (and its preview) only works on two patients of the caller's own customer.

    The merge service already refuses two patients of different customers; this stops a user from merging, or
    counting the records of, another customer's patients. Same answer as for unknown ids, so nothing leaks.
    """
    from apps.common.clinic_scope import customer_patients
    ids = {primary_id, duplicate_id}
    return customer_patients(user).filter(pk__in=ids).count() == len(ids)


class PatientMergePreviewView(APIView):
    """
    Returns a preview of the records that will be transferred during a merge.
    (Phase 4)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        from .serializers import PatientMergeSerializer
        from .services.merge_service import PatientMergeService

        serializer = PatientMergeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        primary_id = serializer.validated_data['primary_patient_id']
        duplicate_id = serializer.validated_data['duplicate_patient_id']
        if not _merge_patients_in_customer(request.user, primary_id, duplicate_id):
            return Response({'detail': 'One or both patients could not be found.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            summary = PatientMergeService.preview_merge(primary_id, duplicate_id)
            return Response(summary, status=status.HTTP_200_OK)
        except ValidationError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class PatientMergeExecuteView(APIView):
    """
    Executes the enterprise merge operation, transferring all dependencies
    and archiving the duplicate record. (Phase 3-11)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        from .serializers import PatientMergeSerializer
        from .services.merge_service import PatientMergeService
        from django.core.exceptions import ValidationError

        serializer = PatientMergeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        primary_id = serializer.validated_data['primary_patient_id']
        duplicate_id = serializer.validated_data['duplicate_patient_id']
        reason = serializer.validated_data.get('reason', '')
        if not _merge_patients_in_customer(request.user, primary_id, duplicate_id):
            return Response({'detail': 'One or both patients could not be found.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            log = PatientMergeService.execute_merge(
                primary_id=primary_id,
                duplicate_id=duplicate_id,
                user=request.user,
                reason=reason
            )
            return Response({
                'detail': 'Patients successfully merged.',
                'merge_id': log.merge_id
            }, status=status.HTTP_200_OK)
        except ValidationError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            # Fallback for unexpected errors during transaction
            return Response({'detail': f'Merge failed: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BookingPatientLookupView(APIView):
    """
    GET /api/patients/booking-lookup/?branch=<id>&search=<text>[&patient=<id>]

    Lets a user who may CHANGE the Diary of a branch (a Branch Manager with 'Other Branches' Diary'
    set to edit, or the Owner) find that branch's patients to book them, even though the
    patient list is limited to the user's own branches. Returns only what booking needs:
    name, patient number, date of birth and open cases. Patient records, invoices and reports
    of that branch stay hidden.
    """
    permission_classes = [IsAuthenticated]
    MAX_RESULTS = 50

    def get(self, request):
        from rest_framework.exceptions import PermissionDenied, ValidationError
        from apps.accounts.utils.rbac import validate_diary_branch

        user = request.user
        if not user.clinic:
            return Response({'results': []})
        try:
            branch_id = int(request.query_params.get('branch', ''))
        except (TypeError, ValueError):
            raise ValidationError({'branch': 'A branch id is required.'})

        group_ids = set(user.clinic.main_clinic.get_all_branches().values_list('id', flat=True))
        if branch_id not in group_ids:
            raise PermissionDenied('You do not have permission to access this branch.')
        validate_diary_branch(user, branch_id, write=True)

        qs = Patient.objects.filter(
            clinic_id__in=group_ids, home_branch_id=branch_id,
            is_deleted=False, is_archived=False, is_active=True,
        )
        patient_id = request.query_params.get('patient')
        if patient_id and patient_id.isdigit():
            qs = qs.filter(id=int(patient_id))
        term = (request.query_params.get('search') or '').strip()
        if term:
            for word in term.split():
                qs = qs.filter(
                    Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(patient_number__icontains=word)
                )
        qs = qs.order_by('last_name', 'first_name')[:self.MAX_RESULTS]

        patients = list(qs)
        cases = PatientCase.objects.filter(
            patient__in=patients, status='OPEN', is_archived=False,
        ).order_by('-created_at')
        by_patient = {}
        for case in cases:
            by_patient.setdefault(case.patient_id, []).append({'id': case.id, 'title': case.title})

        return Response({'results': [
            {
                'id': p.id,
                'first_name': p.first_name,
                'last_name': p.last_name,
                'patient_number': p.patient_number,
                'date_of_birth': p.date_of_birth,
                'cases': by_patient.get(p.id, []),
            }
            for p in patients
        ]})
