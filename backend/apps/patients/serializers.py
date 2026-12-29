from rest_framework import serializers
from apps.clinics import disciplines
from apps.clinics.services.models import Service as ClinicService
from apps.common.validators import normalize_international_phone
from apps.common.clinic_scope import (
    limit_related_fields, user_customer_clinics, customer_patients, customer_practitioners,
)
from .models import (
    Patient, IntakeForm,
    ServiceCategory, PortalService,
    PortalLink, PortalBooking, PatientConsent,
    ClientFormRequest, PatientCase,
    PatientConsentDocument,
    PatientCaseSessionLog,
)


class PatientSerializer(serializers.ModelSerializer):
    full_name       = serializers.CharField(source='get_full_name', read_only=True)
    age             = serializers.SerializerMethodField()
    archived_by_name = serializers.SerializerMethodField()
    phone                   = serializers.CharField(max_length=20)
    emergency_contact_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    # Email is required for all new patient records.
    email = serializers.EmailField(required=True)
    # Information-only notice (client concern 8.C): the other client this online-booking profile may duplicate.
    duplicate_notice = serializers.SerializerMethodField()

    class Meta:
        model  = Patient
        fields = '__all__'
        read_only_fields = [
            'id', 'patient_number', 'created_at', 'updated_at',
            # Archive fields are set server-side via the archive/restore actions
            'is_archived', 'archived_at', 'archived_by',
            'is_merged', 'merged_into', 'merged_at', 'merged_by',
            'possible_duplicate_of', 'possible_duplicate_fields',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # R-30 (SEC-27): a patient can only be registered in, or moved to, a clinic of the caller's own customer.
        # Which branch inside the family a role may use is unchanged (branch rules live in the views).
        limit_related_fields(self, {
            'clinic': user_customer_clinics,
            'home_branch': user_customer_clinics,
        })

    def get_age(self, obj):
        from datetime import date
        today = date.today()
        return today.year - obj.date_of_birth.year - (
            (today.month, today.day) < (obj.date_of_birth.month, obj.date_of_birth.day)
        )

    def get_archived_by_name(self, obj) -> str | None:
        if obj.archived_by:
            return obj.archived_by.get_full_name()
        return None

    def get_duplicate_notice(self, obj):
        from apps.patients.services.duplicate_notice import possible_duplicate_notice
        request = self.context.get('request')
        return possible_duplicate_notice(obj, getattr(request, 'user', None))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # The raw link names another client's record, possibly in a branch the viewer cannot see. Only the guarded
        # duplicate_notice is sent.
        data.pop('possible_duplicate_of', None)
        data.pop('possible_duplicate_fields', None)
        return data

    def validate_phone(self, value):
        return normalize_international_phone(value) if value else value

    def validate_emergency_contact_phone(self, value):
        return normalize_international_phone(value) if value else value

    def validate_email(self, value):
        """Normalize patient email to lowercase and enforce required + format rules."""
        if not value or not value.strip():
            raise serializers.ValidationError('Email address is required.')
        value = value.strip()
        if ' ' in value:
            raise serializers.ValidationError('Email must not contain spaces.')
        if '@' not in value:
            raise serializers.ValidationError('Email must contain @')
        local, _, domain = value.partition('@')
        if not local:
            raise serializers.ValidationError('Please enter a valid email address.')
        if not domain or '.' not in domain:
            raise serializers.ValidationError('Email must include a valid domain (e.g., .com)')
        tld = domain.rsplit('.', 1)[-1]
        if len(tld) < 2:
            raise serializers.ValidationError('Please enter a valid email address.')
        return value.lower()

    def validate(self, attrs):
        """Enforce emergency contact only for minor patients (age < 18)."""
        from datetime import date

        # Resolve date_of_birth from incoming data or existing instance (PATCH support).
        dob = attrs.get('date_of_birth')
        if dob is None and self.instance is not None:
            dob = self.instance.date_of_birth

        if dob is not None:
            today = date.today()
            age = today.year - dob.year - (
                (today.month, today.day) < (dob.month, dob.day)
            )
            if age < 18:
                errors = {}
                # For PATCH, fall back to the existing value when a field is absent.
                def _get(field):
                    if field in attrs:
                        return (attrs[field] or '').strip()
                    if self.instance:
                        return (getattr(self.instance, field, '') or '').strip()
                    return ''

                if not _get('emergency_contact_name'):
                    errors['emergency_contact_name'] = (
                        'Emergency contact name is required for minor patients.'
                    )
                if not _get('emergency_contact_phone'):
                    errors['emergency_contact_phone'] = (
                        'Emergency contact phone is required for minor patients.'
                    )
                if not _get('emergency_contact_relationship'):
                    errors['emergency_contact_relationship'] = (
                        'Emergency contact relationship is required for minor patients.'
                    )
                if errors:
                    raise serializers.ValidationError(errors)

        return attrs


class IntakeFormSerializer(serializers.ModelSerializer):
    patient_name      = serializers.CharField(source='patient.get_full_name', read_only=True)
    completed_by_name = serializers.CharField(source='completed_by.get_full_name', read_only=True)

    class Meta:
        model  = IntakeForm
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']


# ─── Portal serializers ───────────────────────────────────────────────────────

class ServiceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model  = ServiceCategory
        fields = ['id', 'name', 'description', 'is_active']


class PortalServiceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    image_url     = serializers.SerializerMethodField()

    class Meta:
        model  = PortalService
        fields = [
            'id', 'name', 'description', 'duration_minutes',
            'price', 'image_url', 'is_active',
            'category', 'category_name',
        ]

    def get_image_url(self, obj) -> str | None:
        request = self.context.get('request')
        if obj.image and request:
            return request.build_absolute_uri(obj.image.url)
        return None


def public_portal_services(main_clinic):
    """
    Services a clinic exposes for public online booking.
    Single source of truth for the portal listing, the practitioner service
    list and booking validation, so a service hidden in one place can't be
    booked through another.
    """
    return ClinicService.objects.filter(
        clinic=main_clinic,
        is_active=True,
        show_in_portal=True,
        is_deleted=False,
        is_package=False,
    )


class PortalPractitionerSerializer(serializers.Serializer):
    """
    Serializes practitioner data for the public portal response.
    Includes branch_id so the frontend can filter by selected branch.
    """
    id             = serializers.SerializerMethodField()
    full_name      = serializers.SerializerMethodField()
    title          = serializers.SerializerMethodField()
    specialization = serializers.SerializerMethodField()
    position       = serializers.SerializerMethodField()
    occupation     = serializers.SerializerMethodField()
    discipline     = serializers.SerializerMethodField()
    discipline_label = serializers.SerializerMethodField()
    bio            = serializers.SerializerMethodField()
    avatar_url     = serializers.SerializerMethodField()
    branch_id      = serializers.SerializerMethodField()   # ← critical field
    availability    = serializers.SerializerMethodField() # ← NEW
    services        = serializers.SerializerMethodField() # ← NEW: assigned services

    def get_id(self, obj):
        return obj.id

    def get_full_name(self, obj):
        return obj.user.get_full_name()

    def get_title(self, obj):
        # title lives on User (from staff.types: TitleType)
        return getattr(obj.user, 'title', None)

    def get_specialization(self, obj):
        return obj.specialization or ''

    def get_position(self, obj):
        return getattr(obj.user, 'position', None)

    def get_occupation(self, obj):
        # occupation == position for display purposes
        return getattr(obj.user, 'position', None) or ''

    def get_discipline(self, obj):
        # The practitioner's own value, the same one the Diary and the staff form read. This used to read the
        # copy on the user row, which only some write paths kept equal (client concern 4).
        return obj.discipline or None

    def get_discipline_label(self, obj):
        # The public booking page cannot ask for the clinic's list, so the name travels with the code. A discipline the
        # clinic added reads as the clinic wrote it ("MRI Technician"), not as a title-cased code.
        return disciplines.label_for(obj.discipline, labels=self.context.get('discipline_labels')) or None

    def get_bio(self, obj):
        return getattr(obj, 'bio', '') or ''

    def get_avatar_url(self, obj):
        request = self.context.get('request')
        avatar  = obj.user.avatar
        if avatar and request:
            return request.build_absolute_uri(avatar.url)
        return None

    def get_branch_id(self, obj):
        """
        User.clinic_branch_id = the branch the staff member belongs to.
        This is what the frontend filters on when a branch is selected.
        Falls back to Practitioner.clinic_id if clinic_branch is not set.
        """
        branch_id = obj.user.clinic_branch_id
        if branch_id is not None:
            return branch_id
        # Fallback: use the practitioner's own clinic FK
        return obj.clinic_id

    def get_availability(self, obj):
        """Return practitioner availability for booking restrictions."""
        return obj.availability

    def get_services(self, obj):
        """Return list of publicly bookable services assigned to this practitioner."""
        return [
            {'id': svc.id, 'name': svc.name}
            for svc in getattr(obj, 'prefetched_services', obj.services.filter(
                is_deleted=False, is_active=True, show_in_portal=True, is_package=False,
            ))
        ]


class PortalClinicServiceSerializer(serializers.ModelSerializer):
    image_url     = serializers.SerializerMethodField()
    category      = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    sort_order    = serializers.IntegerField()
    discipline_label = serializers.SerializerMethodField()

    class Meta:
        model  = ClinicService
        fields = [
            'id', 'name', 'description', 'duration_minutes',
            'price', 'image_url', 'is_active',
            'category', 'category_name', 'color_hex', 'sort_order',
            'discipline', 'discipline_label',
        ]

    def get_discipline_label(self, obj):
        return disciplines.label_for(obj.discipline, labels=self.context.get('discipline_labels')) or None

    def get_image_url(self, obj) -> str | None:
        request = self.context.get('request')
        if obj.image and request:
            return request.build_absolute_uri(obj.image.url)
        return None

    def get_category(self, obj):
        return None

    def get_category_name(self, obj):
        return None


class PortalBranchSerializer(serializers.Serializer):
    id              = serializers.IntegerField()
    name            = serializers.CharField()
    address         = serializers.SerializerMethodField()
    city            = serializers.CharField()
    province        = serializers.CharField()
    phone           = serializers.SerializerMethodField()
    email           = serializers.SerializerMethodField()
    is_main_branch  = serializers.BooleanField()
    latitude        = serializers.DecimalField(max_digits=9,  decimal_places=6, allow_null=True)
    longitude       = serializers.DecimalField(max_digits=10, decimal_places=6, allow_null=True)
    custom_location = serializers.CharField(allow_blank=True, default='')

    def get_address(self, obj) -> str:
        # Return only the street address — city/province shown separately
        return obj.address or ''

    def get_phone(self, obj) -> str:
        return obj.phone or ''

    def get_email(self, obj) -> str:
        return obj.email or ''


class PortalLinkPublicSerializer(serializers.ModelSerializer):
    clinic_name    = serializers.CharField(source='clinic.name',   read_only=True)
    clinic_logo    = serializers.SerializerMethodField()
    clinic_address = serializers.SerializerMethodField()
    clinic_phone   = serializers.CharField(source='clinic.phone',  read_only=True)
    clinic_email   = serializers.EmailField(source='clinic.email', read_only=True)
    branches       = serializers.SerializerMethodField()   # ← NEW
    categories     = serializers.SerializerMethodField()
    practitioners  = serializers.SerializerMethodField()
    has_clinic_consent_form = serializers.SerializerMethodField()

    class Meta:
        model  = PortalLink
        fields = [
            'token', 'heading', 'description',
            'clinic_name', 'clinic_logo', 'clinic_address',
            'clinic_phone', 'clinic_email',
            'branches',       # ← NEW
            'categories', 'practitioners',
            'has_clinic_consent_form',
        ]

    def get_has_clinic_consent_form(self, obj) -> bool:
        from apps.clinics.models import ClinicConsentForm
        # Only a form that is Enabled counts: one that is Disabled, or has nothing to show, does not.
        return ClinicConsentForm.enabled_for(obj.clinic) is not None

    def get_clinic_logo(self, obj) -> str | None:
        request = self.context.get('request')
        if obj.clinic.logo and request:
            return request.build_absolute_uri(obj.clinic.logo.url)
        return None

    def get_clinic_address(self, obj) -> str:
        c     = obj.clinic
        parts = [c.address, c.city, c.province, c.postal_code]
        return ', '.join(p for p in parts if p)

    def get_branches(self, obj):
        """Return only the current branch to lock the portal to this specific branch."""
        return PortalBranchSerializer([obj.clinic], many=True).data

    def get_categories(self, obj):
        # The clinic context is now the specific branch. Wait, services might be assigned 
        # to the main clinic. Let's use obj.clinic.main_clinic for services if they are shared.
        main_clinic = obj.clinic.main_clinic
        services = public_portal_services(main_clinic).order_by('discipline', 'name')

        if not services.exists():
            return []

        serialized = PortalClinicServiceSerializer(
            list(services), many=True,
            context={**self.context, 'discipline_labels': disciplines.labels_for(main_clinic)},
        ).data

        return [
            {
                'id':          None,
                'name':        'Our Services',
                'description': '',
                'services':    serialized,
            }
        ]

    def get_practitioners(self, obj):
        """
        Return ONLY active practitioners assigned to this specific branch.
        Also prepend the 'Any Available' pseudo-entry.
        """
        from apps.clinics.models import Practitioner
        from django.db.models import Q

        # A practitioner is in this branch if clinic_branch == branch 
        # OR branch_accesses contains branch
        practitioners  = Practitioner.objects.filter(
            user__is_active=True,
            is_deleted=False,
            is_accepting_patients=True,
        ).filter(
            Q(user__branch_accesses__branch=obj.clinic, user__branch_accesses__is_active=True) |
            (Q(user__clinic_branch=obj.clinic) & ~Q(user__branch_accesses__branch=obj.clinic, user__branch_accesses__is_active=False))
        ).distinct().select_related(
            'user',
            'user__clinic_branch',
            'clinic',
        ).prefetch_related('services')

        # Prepend "Any Available" pseudo-entry
        any_available = {
            'id':             None,
            'full_name':      'Any Available',
            'title':          None,
            'specialization': '',
            'position':       None,
            'occupation':     '',
            'discipline':     None,
            'bio':            '',
            'avatar_url':     None,
            'branch_id':      None,
            'services':       [],
        }

        # Attach prefetched services for use in get_services()
        # Only include practitioners who still have the PRACTITIONER role
        practitioners_list = [
            p for p in practitioners
            if 'PRACTITIONER' in p.user.get_effective_roles()
        ]
        for p in practitioners_list:
            p.prefetched_services = list(p.services.filter(
                is_deleted=False, is_active=True, show_in_portal=True, is_package=False,
            ))

        serialized = PortalPractitionerSerializer(
            practitioners_list,
            many=True,
            context={**self.context, 'discipline_labels': disciplines.labels_for(obj.clinic)},
        ).data

        return [any_available] + list(serialized)



class PortalLinkAdminSerializer(serializers.ModelSerializer):
    portal_url   = serializers.SerializerMethodField()
    # Clinic display data — used by the branded QR PNG export card
    clinic_name    = serializers.CharField(source='clinic.name',    read_only=True)
    clinic_city    = serializers.CharField(source='clinic.city',    read_only=True)
    clinic_address = serializers.CharField(source='clinic.address', read_only=True)

    clinic_slug    = serializers.CharField(source='clinic.slug',    read_only=True)

    class Meta:
        model  = PortalLink
        fields = [
            'id', 'clinic', 'token', 'heading',
            'description', 'is_active', 'portal_url',
            'clinic_name', 'clinic_city', 'clinic_address', 'clinic_slug',
            'created_at',
        ]
        read_only_fields = ['id', 'clinic', 'token', 'created_at',
                            'clinic_name', 'clinic_city', 'clinic_address', 'clinic_slug']

    def get_portal_url(self, obj) -> str:
        slug = obj.clinic.slug if obj.clinic.slug else obj.token
        request = self.context.get('request')
        if request:
            base = f"{request.scheme}://{request.get_host()}"
            return f"{base}/book/{slug}"
        return f"/book/{slug}"


class PortalBookingCreateSerializer(serializers.ModelSerializer):
    consent_id = serializers.IntegerField(write_only=True, required=True)
    data_privacy_document_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    clinic_consent_document_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    patient_first_name = serializers.CharField(required=False, max_length=100)
    patient_last_name = serializers.CharField(required=False, max_length=100)
    patient_phone = serializers.CharField(required=False, max_length=20)

    class Meta:
        model  = PortalBooking
        fields = [
            'consent_id', 'data_privacy_document_id', 'clinic_consent_document_id',
            'service', 'practitioner', 'branch',
            'patient_first_name', 'patient_last_name',
            'patient_email', 'patient_phone', 'patient_date_of_birth',
            'patient_emergency_contact_name', 'patient_emergency_contact_phone',
            'patient_address_street', 'patient_address_barangay',
            'patient_address_city', 'patient_address_province',
            'notes', 'appointment_date', 'appointment_time',
        ]

    def create(self, validated_data):
        # We pop them here so they don't break the PortalBooking model save
        validated_data.pop('consent_id', None)
        validated_data.pop('data_privacy_document_id', None)
        validated_data.pop('clinic_consent_document_id', None)
        return super().create(validated_data)

    def validate_service(self, value):
        if not value.is_active:
            raise serializers.ValidationError("This service is no longer available.")
        return value

    def validate(self, attrs):
        portal_link = self.context.get('portal_link')
        if portal_link:
            # Force the branch to match the portal's clinic context
            attrs['branch'] = portal_link.clinic

            service = attrs.get('service')
            if service and not public_portal_services(
                portal_link.clinic.main_clinic
            ).filter(pk=service.pk).exists():
                raise serializers.ValidationError(
                    {'service': 'This service is not available for online booking.'}
                )

        # Minor validation
        is_returning = self.context.get('is_returning_patient', False)
        if not is_returning and attrs.get('patient_date_of_birth'):
            from datetime import date
            dob = attrs['patient_date_of_birth']
            today = date.today()
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            
            if age < 18:
                missing_fields = []
                if not attrs.get('patient_emergency_contact_name'): missing_fields.append('Emergency Contact Name')
                if not attrs.get('patient_emergency_contact_phone'): missing_fields.append('Emergency Contact Phone')
                if not attrs.get('patient_address_street'): missing_fields.append('Street Address')
                if not attrs.get('patient_address_barangay'): missing_fields.append('Barangay')
                if not attrs.get('patient_address_city'): missing_fields.append('City')
                if not attrs.get('patient_address_province'): missing_fields.append('Province')
                
                if missing_fields:
                    raise serializers.ValidationError(
                        f"The following fields are required for minors: {', '.join(missing_fields)}"
                    )

        # ── Practitioner Availability & Duty End Time Validation ──────────────
        prac = attrs.get('practitioner')
        svc = attrs.get('service')
        appt_date = attrs.get('appointment_date')
        appt_time = attrs.get('appointment_time')
        duration = svc.duration_minutes if svc else 60

        if appt_date and appt_time:
            from apps.appointments.availability_service import is_appointment_within_availability, time_to_minutes
            portal_branch = portal_link.clinic if portal_link else None
            is_valid_avail, avail_reason = is_appointment_within_availability(
                prac, appt_date, appt_time, duration, branch=portal_branch
            )
            if not is_valid_avail:
                raise serializers.ValidationError({'appointment_time': avail_reason})

            start_min = time_to_minutes(appt_time)
            end_min = start_min + duration

            from apps.appointments.models import Appointment, BlockAppointment
            from django.db import models

            conflicting_appts = Appointment.objects.filter(
                date=appt_date,
                status__in=['SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS'],
                is_deleted=False,
                # O-4 (2026-12-09): an archived client's appointment still holds its time.
            )
            if prac:
                conflicting_appts = conflicting_appts.filter(practitioner=prac)
            elif portal_link:
                conflicting_appts = conflicting_appts.filter(clinic=portal_link.clinic)

            for existing in conflicting_appts:
                e_start = time_to_minutes(existing.start_time)
                e_end = time_to_minutes(existing.end_time)
                if start_min < e_end and end_min > e_start:
                    raise serializers.ValidationError({
                        'appointment_time': 'The selected time slot is already booked.'
                    })

            block_qs = BlockAppointment.objects.filter(
                date=appt_date,
                is_deleted=False,
            )
            if prac:
                block_qs = block_qs.filter(BlockAppointment.affecting(prac)).distinct()
            elif portal_link:
                block_qs = block_qs.filter(clinic=portal_link.clinic)

            for blk in block_qs:
                b_start = time_to_minutes(blk.start_time)
                b_end = time_to_minutes(blk.end_time)
                if start_min < b_end and end_min > b_start:
                    raise serializers.ValidationError({
                        'appointment_time': 'The selected time slot is blocked and unavailable.'
                    })

        return attrs


class PortalBookingResponseSerializer(serializers.ModelSerializer):
    service_name                = serializers.CharField(source='service.name',               read_only=True)
    service_duration            = serializers.IntegerField(source='service.duration_minutes', read_only=True)
    service_price               = serializers.DecimalField(
        source='service.price', max_digits=10, decimal_places=2, read_only=True
    )
    practitioner_name           = serializers.SerializerMethodField()
    practitioner_specialization = serializers.SerializerMethodField()
    patient_id                 = serializers.SerializerMethodField()
    clinic_name                 = serializers.CharField(source='portal_link.clinic.name', read_only=True)
    branch_name                = serializers.SerializerMethodField()

    class Meta:
        model  = PortalBooking
        fields = [
            'id', 'reference_number', 'status',
            'patient_first_name', 'patient_last_name',
            'patient_email', 'patient_phone',
            'appointment_date', 'appointment_time',
            'notes',
            'service_name', 'service_duration', 'service_price',
            'practitioner_name', 'practitioner_specialization',
            'patient_id',
            'clinic_name', 'branch_name',
            'created_at',
        ]

    def get_practitioner_name(self, obj) -> str | None:
        return obj.practitioner.user.get_full_name() if obj.practitioner else None

    def get_practitioner_specialization(self, obj) -> str | None:
        return obj.practitioner.specialization if obj.practitioner else None

    def get_branch_name(self, obj) -> str | None:
        return obj.branch.name if obj.branch else None

    def get_patient_id(self, obj):
        if obj.appointment and obj.appointment.patient_id:
            return obj.appointment.patient_id
        return None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # The public booking reply (client concern 8.C, owner decision 2026-12-26). Staff lists keep every field.
        # A returning client typed only an email and a date of birth, so what comes back is first name and last
        # initial, no phone number. The internal client number is never sent to the public page.
        if self.context.get('public_reply'):
            data['patient_id'] = None
            if self.context.get('mask_identity'):
                last = (data.get('patient_last_name') or '').strip()
                data['patient_last_name'] = f"{last[0].upper()}." if last else ''
                data['patient_phone'] = ''
        return data


class PatientConsentSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source='patient.get_full_name', read_only=True)
    clinic_name  = serializers.SerializerMethodField()

    class Meta:
        model = PatientConsent
        fields = [
            'id',
            'patient',
            'patient_name',
            'clinic_name',
            'portal_link',
            'type',
            'full_name',
            'email',
            'consent_text',
            'signature',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'patient_name', 'clinic_name']

    def get_clinic_name(self, obj) -> str | None:
        if obj.patient and obj.patient.clinic:
            return obj.patient.clinic.name
        return None


class PatientConsentCreateSerializer(serializers.ModelSerializer):
    """Used by authenticated clinic staff to create/update a patient consent."""

    class Meta:
        model = PatientConsent
        fields = ['full_name', 'email', 'consent_text', 'signature', 'type']

    def validate_signature(self, value: str):
        if not value or not value.strip():
            raise serializers.ValidationError('Signature is required.')
        return value


class PublicPatientConsentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = PatientConsent
        fields = ['id', 'full_name', 'email', 'consent_text', 'signature', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_signature(self, value: str):
        if not value or not value.strip():
            raise serializers.ValidationError('Signature is required.')
        return value


class PublicPortalCheckEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()
    date_of_birth = serializers.DateField()


# ─── Client Form Request serializers ─────────────────────────────────────────

class ClientFormRequestSerializer(serializers.ModelSerializer):
    patient_name   = serializers.CharField(source='patient.get_full_name', read_only=True)
    patient_email  = serializers.EmailField(source='patient.email', read_only=True)
    sent_by_name   = serializers.SerializerMethodField()
    is_expired     = serializers.BooleanField(read_only=True)

    class Meta:
        model  = ClientFormRequest
        fields = [
            'id', 'patient', 'patient_name', 'patient_email',
            'token', 'expires_at', 'is_completed', 'completed_at',
            'sent_by', 'sent_by_name', 'is_expired', 'created_at',
            'accepted_terms', 'accepted_privacy', 'accepted_at',
        ]
        read_only_fields = ['id', 'token', 'completed_at', 'created_at', 'accepted_at']

    def get_sent_by_name(self, obj):
        if obj.sent_by:
            return obj.sent_by.get_full_name()
        return None


class PublicClientFormVerifySerializer(serializers.Serializer):
    """Validates that the submitted email matches the token's patient."""
    email = serializers.EmailField()


class PublicClientFormSubmitSerializer(serializers.Serializer):
    """Patient-submitted profile data from the public form."""

    # ── Personal info ─────────────────────────────────────────────────────
    first_name      = serializers.CharField(max_length=100)
    last_name       = serializers.CharField(max_length=100)
    date_of_birth   = serializers.DateField()
    gender          = serializers.ChoiceField(choices=['M', 'F', 'O'])
    address         = serializers.CharField(max_length=500)
    province        = serializers.CharField(max_length=100)
    city            = serializers.CharField(max_length=100)
    postal_code     = serializers.CharField(max_length=10, required=False, allow_blank=True)

    # ── Emergency contact (required only for minor patients, age < 18) ───────
    emergency_contact_name         = serializers.CharField(max_length=200,  required=False, allow_blank=True)
    emergency_contact_phone        = serializers.CharField(max_length=15,   required=False, allow_blank=True)
    emergency_contact_relationship = serializers.CharField(max_length=100,  required=False, allow_blank=True)

    # ── Medical information ───────────────────────────────────────────────
    philhealth_number  = serializers.CharField(max_length=50,   required=False, allow_blank=True)
    medical_conditions = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    allergies          = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    medications        = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    # ── Consent ───────────────────────────────────────────────────────────
    accepted_terms   = serializers.BooleanField()
    accepted_privacy = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs.get('accepted_terms') or not attrs.get('accepted_privacy'):
            raise serializers.ValidationError(
                'You must accept the Terms & Conditions and Data Privacy Policy.'
            )

        # Enforce emergency contact for minor patients.
        from datetime import date as _date
        dob = attrs.get('date_of_birth')
        if dob is not None:
            today = _date.today()
            age = today.year - dob.year - (
                (today.month, today.day) < (dob.month, dob.day)
            )
            if age < 18:
                errors = {}
                if not (attrs.get('emergency_contact_name') or '').strip():
                    errors['emergency_contact_name'] = (
                        'Emergency contact name is required for minor patients.'
                    )
                if not (attrs.get('emergency_contact_phone') or '').strip():
                    errors['emergency_contact_phone'] = (
                        'Emergency contact phone is required for minor patients.'
                    )
                if not (attrs.get('emergency_contact_relationship') or '').strip():
                    errors['emergency_contact_relationship'] = (
                        'Emergency contact relationship is required for minor patients.'
                    )
                if errors:
                    raise serializers.ValidationError(errors)

        return attrs


class PatientCaseSessionLogSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)

    class Meta:
        model = PatientCaseSessionLog
        fields = [
            'id', 'patient_case', 'user', 'user_name',
            'action', 'amount', 'previous_limit', 'new_limit',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class PatientCaseSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source='patient.get_full_name', read_only=True)
    primary_practitioner_name = serializers.SerializerMethodField()
    
    remaining_sessions = serializers.SerializerMethodField()
    progress_text = serializers.SerializerMethodField()
    allocation_status = serializers.SerializerMethodField()
    effective_session_limit = serializers.SerializerMethodField()
    session_limit_source = serializers.SerializerMethodField()
    
    class Meta:
        model = PatientCase
        fields = [
            'id', 'patient', 'patient_name', 'title', 'description',
            'status', 'primary_practitioner', 'primary_practitioner_name',
            'payer', 'alert_notes', 'approved_sessions',
            'completed_sessions', 'remaining_sessions', 'progress_text',
            'allocation_status', 'is_unlimited', 'session_source',
            'effective_session_limit', 'session_limit_source',
            'referred_by', 'referral_info', 'created_at', 'updated_at',
            # Financial Fields
            'package_invoice', 'package_cost', 'amount_paid',
            'outstanding_balance', 'package_status', 'is_archived'
        ]
        # Case session limits and Case-level packages were retired (prepaid sessions now live in
        # Private Package Sessions). The old columns are kept as history and are read-only here.
        read_only_fields = [
            'id', 'created_at', 'updated_at', 'completed_sessions',
            'remaining_sessions', 'progress_text', 'allocation_status',
            'effective_session_limit', 'session_limit_source',
            'approved_sessions', 'is_unlimited', 'session_source',
            'package_invoice', 'package_cost', 'amount_paid',
            'outstanding_balance', 'package_status', 'is_archived'
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # R-30 (SEC-27): a case can only be opened on, or moved to, a patient of the caller's own customer, with a
        # practitioner of the same customer.
        limit_related_fields(self, {
            'patient': customer_patients,
            'primary_practitioner': customer_practitioners,
        })

    # Retired limit fields keep their names so existing clients do not break, but no longer carry a limit.
    def get_remaining_sessions(self, obj) -> int | None:
        return None

    def get_progress_text(self, obj) -> str:
        return ''

    def get_allocation_status(self, obj) -> str:
        return 'ACTIVE'

    def get_effective_session_limit(self, obj) -> int | None:
        return None

    def get_session_limit_source(self, obj) -> str:
        return obj.session_source

    def get_primary_practitioner_name(self, obj) -> str | None:
        if obj.primary_practitioner and obj.primary_practitioner.user:
            return obj.primary_practitioner.user.get_full_name()
        return None


class PatientConsentDocumentSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source='patient.get_full_name', read_only=True)
    clinic_name = serializers.CharField(source='clinic.name', read_only=True)
    appointment_id = serializers.IntegerField(source='appointment.id', read_only=True, allow_null=True)
    patient_case_id = serializers.IntegerField(source='patient_case.id', read_only=True, allow_null=True)
    # Set when the patient signed an uploaded PDF: staff can open that exact file.
    has_source_file = serializers.SerializerMethodField()
    source_file_name = serializers.SerializerMethodField()

    class Meta:
        model = PatientConsentDocument
        fields = [
            'id', 'patient', 'patient_name', 'appointment', 'appointment_id',
            'patient_case', 'patient_case_id',
            'clinic', 'clinic_name', 'type', 'title',
            'header_snapshot', 'body_snapshot',
            'signature', 'signed_at', 'consent_version',
            'signer_full_name', 'signer_email',
            'has_source_file', 'source_file_name',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'patient_name', 'clinic_name']

    def get_has_source_file(self, obj) -> bool:
        return obj.source_file_id is not None

    def get_source_file_name(self, obj):
        # Lists load the file without its content (see consent_documents), so this is cheap.
        return obj.source_file.name if obj.source_file_id else None


class PatientConsentDocumentCreateSerializer(serializers.ModelSerializer):
    """Used to create a new patient consent document (snapshot)."""

    appointment_id = serializers.IntegerField(required=False, allow_null=True)
    patient_case_id = serializers.IntegerField(required=False, allow_null=True)
    signed_at = serializers.DateTimeField(required=False, allow_null=True)
    # The clinic's PDF the patient signed in the clinic (PDF forms only); the server writes the snapshot text then.
    consent_file_id = serializers.IntegerField(required=False, allow_null=True)

    class Meta:
        model = PatientConsentDocument
        fields = [
            'title', 'header_snapshot', 'body_snapshot',
            'signature', 'signed_at', 'consent_version',
            'signer_full_name', 'signer_email',
            'type', 'appointment_id', 'patient_case_id', 'consent_file_id',
        ]
        extra_kwargs = {'body_snapshot': {'required': False, 'allow_blank': True}}

    def validate_signature(self, value: str):
        if not value or not value.strip():
            raise serializers.ValidationError('Signature is required.')
        return value


class PublicPatientConsentDocumentCreateSerializer(serializers.Serializer):
    """Used by public portal to create a clinic consent document."""

    title = serializers.CharField(max_length=255)
    header_snapshot = serializers.CharField(allow_blank=True, default='')
    # Typed-text forms send the text they showed. A PDF form sends none: the server records the file instead.
    body_snapshot = serializers.CharField(allow_blank=True, required=False, default='')
    signature = serializers.CharField()
    consent_version = serializers.CharField(max_length=100, allow_blank=True, default='')
    # The PDF the patient viewed (PDF forms only).
    consent_file_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    signer_full_name = serializers.CharField(max_length=255)
    signer_email = serializers.EmailField()

    def validate_signature(self, value: str):
        if not value or not value.strip():
            raise serializers.ValidationError('Signature is required.')
        return value

class PatientMergeSerializer(serializers.Serializer):
    """Serializer for merging duplicate patient records."""
    primary_patient_id = serializers.IntegerField(required=True)
    duplicate_patient_id = serializers.IntegerField(required=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="")