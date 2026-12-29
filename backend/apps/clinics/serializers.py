from rest_framework import serializers
from . import disciplines
from .models import Clinic, Practitioner, Location, ClinicConsentForm, ClinicConsentFormFile
from apps.common.validators import normalize_international_phone, validate_international_phone, validate_email_detailed
from django.core.exceptions import ValidationError as DjangoValidationError
import logging

logger = logging.getLogger(__name__)


class ClinicBranchSerializer(serializers.ModelSerializer):
    """Lightweight serializer for clinic branches"""

    is_branch     = serializers.BooleanField(read_only=True)
    parent_name   = serializers.CharField(source='parent_clinic.name', read_only=True)
    patient_count = serializers.SerializerMethodField()

    class Meta:
        model  = Clinic
        fields = [
            'id', 'name', 'branch_code', 'is_main_branch', 'is_branch',
            'parent_clinic', 'parent_name', 'is_active', 'city', 'province',
            'email', 'phone', 'address', 'postal_code', 'website', 'tin',
            'custom_location', 'latitude', 'longitude',
            'email_notifications_enabled', 'sms_notifications_enabled',
            'patient_count',
        ]
        read_only_fields = ['id', 'branch_code', 'is_branch', 'parent_name', 'patient_count']

    def get_patient_count(self, obj) -> int:
        from apps.patients.models import Patient
        from django.db.models import Q
        return Patient.objects.filter(
            Q(home_branch=obj) | (Q(home_branch__isnull=True) & Q(clinic=obj)),
            is_deleted=False,
            is_archived=False,
        ).distinct().count()


class ClinicSerializer(serializers.ModelSerializer):
    branches         = ClinicBranchSerializer(many=True, read_only=True)
    is_branch        = serializers.BooleanField(read_only=True)
    main_clinic_name = serializers.CharField(source='main_clinic.name', read_only=True)
    logo_url         = serializers.SerializerMethodField()

    class Meta:
        model  = Clinic
        fields = '__all__'
        read_only_fields = [
            'id', 'branch_code', 'created_at', 'updated_at',
            'is_branch', 'main_clinic_name',
        ]

    def get_logo_url(self, obj) -> str | None:
        request = self.context.get('request')
        if obj.logo and request:
            return request.build_absolute_uri(obj.logo.url)
        return None

    def validate_email(self, value):
        """Normalize clinic email to lowercase; validate format with specific messages."""
        if value:
            normalized = value.strip().lower()
            try:
                validate_email_detailed(normalized)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(exc.message)
            return normalized
        return value



class ClinicProfileSetupSerializer(serializers.ModelSerializer):
    """
    Used exclusively for the initial clinic profile setup.
    - name, email, phone are required.
    - At least one of: address+city+province OR custom_location must be provided.
    - latitude/longitude are optional (set when map pin is placed).
    - timezone, tin, philhealth_accreditation are managed elsewhere.
    """

    email       = serializers.EmailField(required=True)
    phone       = serializers.CharField(max_length=20)
    remove_logo = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model  = Clinic
        fields = [
            'name', 'email', 'phone',
            'address', 'city', 'province', 'postal_code',
            'custom_location',
            'latitude', 'longitude',
            'website', 'logo', 'remove_logo',
            'email_notifications_enabled', 'sms_notifications_enabled',
        ]

    def validate_name(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Clinic name cannot be blank.")
        return value.strip()

    def validate_email(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Clinic email is required.")
        normalized = value.lower().strip()
        try:
            validate_email_detailed(normalized)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message)
        return normalized

    def validate_phone(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Clinic phone number is required.")
        try:
            validate_international_phone(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.message)
        return normalize_international_phone(value)

    def validate(self, attrs):
        has_standard  = attrs.get('address', '').strip() and attrs.get('city', '').strip() and attrs.get('province', '').strip()
        has_custom    = attrs.get('custom_location', '').strip()
        if not has_standard and not has_custom:
            raise serializers.ValidationError(
                "Provide a street address + city + province, or enter a custom location."
            )
        return attrs

    def update(self, instance, validated_data):
        remove_logo = validated_data.pop('remove_logo', False)
        if remove_logo and instance.logo:
            instance.logo.delete(save=True)

        new_name = validated_data.get('name')
        if new_name and new_name != instance.name:
            old_name = instance.name
            old_prefix = old_name + ' - '
            branches = Clinic.objects.filter(parent_clinic=instance)
            for branch in branches:
                if branch.name.startswith(old_prefix):
                    suffix = branch.name[len(old_prefix):]
                    branch.name = new_name + ' - ' + suffix
                else:
                    branch.name = new_name
                branch.save(update_fields=['name'])
            logger.info(f"Updated clinic name '{old_name}' -> '{new_name}' for {branches.count()} branches")

        return super().update(instance, validated_data)



class PractitionerSerializer(serializers.ModelSerializer):
    user_name  = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    avatar_url = serializers.SerializerMethodField()
    availability = serializers.SerializerMethodField()

    class Meta:
        model  = Practitioner
        fields = '__all__'
        # Working hours are changed only through the user update, which checks them against the
        # practitioner's other clinics (accounts/utils/schedule.py); never through this serializer.
        read_only_fields = [
            'id', 'created_at', 'updated_at',
            'duty_days', 'duty_start_time', 'duty_end_time', 'lunch_start_time', 'lunch_end_time', 'duty_schedule',
        ]

    def get_availability(self, obj):
        return obj.availability

    def get_avatar_url(self, obj):
        request = self.context.get('request')
        if obj.user and getattr(obj.user, 'avatar', None):
            if request and hasattr(obj.user.avatar, 'url'):
                return request.build_absolute_uri(obj.user.avatar.url)
            elif hasattr(obj.user.avatar, 'url'):
                return obj.user.avatar.url
        return None

    def validate_discipline(self, value):
        """
        This endpoint can also write a practitioner's discipline. It used to refuse anything outside the six built-in
        ones (the field had a fixed list); now it accepts the clinic's own too, and still nothing else (client concern 6).
        """
        value = (value or '').strip()
        if not value:
            return ''
        if self.instance is not None:
            clinic, current = self.instance.clinic, self.instance.discipline
        else:
            clinic, current = getattr(getattr(self.context.get('request'), 'user', None), 'clinic', None), ''
        if not disciplines.is_allowed(value, clinic, current=current):
            raise serializers.ValidationError(disciplines.UNKNOWN_DISCIPLINE)
        return value

    def validate_duty_days(self, value):
        valid_days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        if not isinstance(value, list):
            raise serializers.ValidationError("duty_days must be a list.")
        for day in value:
            if day not in valid_days:
                raise serializers.ValidationError(f"Invalid day: {day}. Must be one of {valid_days}")
        return value

    def validate(self, attrs):
        duty_start = attrs.get('duty_start_time') or (self.instance.duty_start_time if self.instance else None)
        duty_end = attrs.get('duty_end_time') or (self.instance.duty_end_time if self.instance else None)
        lunch_start = attrs.get('lunch_start_time') or (self.instance.lunch_start_time if self.instance else None)
        lunch_end = attrs.get('lunch_end_time') or (self.instance.lunch_end_time if self.instance else None)

        if duty_start and duty_end:
            if duty_start >= duty_end:
                raise serializers.ValidationError({
                    'duty_end_time': 'Duty end time must be after duty start time.'
                })

        if lunch_start and lunch_end and duty_start and duty_end:
            if lunch_start >= lunch_end:
                raise serializers.ValidationError({
                    'lunch_end_time': 'Lunch end time must be after lunch start time.'
                })
            if not (duty_start <= lunch_start and lunch_end <= duty_end):
                raise serializers.ValidationError({
                    'lunch_start_time': 'Lunch must be within duty hours.'
                })

        return attrs


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Location
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']


def _person_name(user):
    """A user's full name (or email), or None when nobody is recorded."""
    if user is None:
        return None
    return f"{user.first_name} {user.last_name}".strip() or user.email


def _file_without_bytes(form):
    """The form's current PDF, loaded without its (up to 5 MB) content, since lists only need its name and size."""
    if form.active_file_id is None:
        return None
    if not hasattr(form, '_active_file_meta'):
        form._active_file_meta = ClinicConsentFormFile.objects.defer('data').filter(pk=form.active_file_id).first()
    return form._active_file_meta


class ClinicConsentFormSerializer(serializers.ModelSerializer):
    """What staff see. `status` is NOT_CONFIGURED, ENABLED or DISABLED (worked out, not stored)."""

    clinic_name = serializers.CharField(source='clinic.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    file_id = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    file_size = serializers.SerializerMethodField()
    file_uploaded_at = serializers.SerializerMethodField()

    class Meta:
        model = ClinicConsentForm
        fields = [
            'id', 'clinic', 'clinic_name', 'title',
            'header_content', 'body_content', 'content_type', 'is_active', 'status',
            'file_id', 'file_name', 'file_size', 'file_uploaded_at',
            'created_at', 'updated_at', 'created_by_name', 'updated_by_name'
        ]
        read_only_fields = ['id', 'clinic_name', 'created_at', 'updated_at', 'created_by_name', 'updated_by_name']

    def get_created_by_name(self, obj):
        return _person_name(obj.created_by)

    def get_updated_by_name(self, obj):
        return _person_name(obj.updated_by)

    def get_file_id(self, obj):
        return obj.active_file_id

    def get_file_name(self, obj):
        file = _file_without_bytes(obj)
        return file.name if file else None

    def get_file_size(self, obj):
        file = _file_without_bytes(obj)
        return file.size if file else None

    def get_file_uploaded_at(self, obj):
        file = _file_without_bytes(obj)
        return file.created_at if file else None


class PublicClinicConsentFormSerializer(serializers.ModelSerializer):
    """What a patient sees on the booking page. No staff names and no internal ids beyond the form and file."""

    clinic_name = serializers.CharField(source='clinic.name', read_only=True)
    file_id = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    file_size = serializers.SerializerMethodField()

    class Meta:
        model = ClinicConsentForm
        fields = [
            'id', 'title', 'header_content', 'body_content', 'content_type', 'is_active',
            'clinic_name', 'file_id', 'file_name', 'file_size',
        ]
        read_only_fields = fields

    def get_file_id(self, obj):
        return obj.active_file_id if obj.content_type == ClinicConsentForm.CONTENT_PDF else None

    def get_file_name(self, obj):
        file = _file_without_bytes(obj) if obj.content_type == ClinicConsentForm.CONTENT_PDF else None
        return file.name if file else None

    def get_file_size(self, obj):
        file = _file_without_bytes(obj) if obj.content_type == ClinicConsentForm.CONTENT_PDF else None
        return file.size if file else None


class ClinicConsentFormCreateSerializer(serializers.ModelSerializer):
    """
    Saving a consent form. Nothing is required just to save a draft or to turn the form off; turning it ON needs
    something to show patients (typed text, or a PDF already stored or uploaded in the same request).
    Pass `context={'has_new_file': True}` when the request carries a PDF.
    """

    class Meta:
        model = ClinicConsentForm
        fields = ['title', 'header_content', 'body_content', 'content_type', 'is_active']
        extra_kwargs = {
            'title': {'required': False},
            'header_content': {'required': False, 'allow_blank': True},
            'body_content': {'required': False, 'allow_blank': True},
        }

    def validate_title(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Title is required.")
        return value.strip()

    def validate(self, attrs):
        current = self.instance
        content_type = attrs.get('content_type', current.content_type if current else ClinicConsentForm.CONTENT_TEXT)
        is_active = attrs.get('is_active', current.is_active if current else False)
        if not is_active:
            return attrs

        if content_type == ClinicConsentForm.CONTENT_PDF:
            has_pdf = bool(self.context.get('has_new_file')) or bool(current and current.active_file_id)
            if not has_pdf:
                raise serializers.ValidationError({'content_type': 'Upload the consent form PDF before enabling it.'})
        else:
            body = attrs.get('body_content', current.body_content if current else '')
            if not (body or '').strip():
                raise serializers.ValidationError({'body_content': 'Write the consent text before enabling the form.'})
        return attrs