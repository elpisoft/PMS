from rest_framework import serializers

from apps.common.clinic_scope import (
    customer_appointments, customer_cases, customer_letter_templates, customer_patients, customer_practitioners,
    limit_related_fields, user_customer_clinics,
)

from .models import LetterTemplate, Letter

# S7 (SEC-34, 2026-12-08): every id a letter or letter template refers to must belong to the caller's customer
# (main clinic and all branches, inactive ones included). Another customer's id fails as "does not exist", before
# anything is saved. Same mechanism as R-30 S1, S5 and S6.
LETTER_TEMPLATE_WRITE_SCOPES = {
    'clinic_branch': user_customer_clinics,
    'parent_template': customer_letter_templates,
}
LETTER_WRITE_SCOPES = {
    'patient': customer_patients,
    'patient_case': customer_cases,
    'appointment': customer_appointments,
    'practitioner': customer_practitioners,
    'template': customer_letter_templates,
}


class LetterTemplateSerializer(serializers.ModelSerializer):
    """Serializer for letter templates."""

    created_by_name = serializers.CharField(
        source='created_by.get_full_name', read_only=True
    )

    class Meta:
        model = LetterTemplate
        fields = [
            'id', 'clinic', 'created_by', 'created_by_name',
            'name', 'description', 'category', 'discipline', 'clinic_branch',
            'layout_letter_head', 'layout_remove_top_space',
            'layout_date', 'layout_addressee',
            'content_html', 'header_html', 'footer_html',
            'include_logo', 'include_signature',
            'merge_fields', 'version', 'parent_template',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'clinic', 'created_by', 'version',
            'created_at', 'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, LETTER_TEMPLATE_WRITE_SCOPES)

    def create(self, validated_data):
        request = self.context.get('request')
        if request and request.user:
            validated_data['clinic'] = request.user.clinic
            validated_data['created_by'] = request.user
        return super().create(validated_data)


class LetterSerializer(serializers.ModelSerializer):
    """Serializer for generated letters."""

    patient_name = serializers.CharField(
        source='patient.get_full_name', read_only=True
    )
    practitioner_name = serializers.SerializerMethodField()
    template_name = serializers.CharField(
        source='template.name', read_only=True, default=None
    )
    case_title = serializers.CharField(
        source='patient_case.title', read_only=True, default=None
    )
    clinic_profile = serializers.SerializerMethodField()

    class Meta:
        model = Letter
        fields = [
            'id', 'patient', 'patient_name',
            'patient_case', 'case_title',
            'appointment', 'clinic',
            'practitioner', 'practitioner_name',
            'template', 'template_name',
            'subject', 'content_html', 'rendered_pdf',
            'clinic_profile',
            'layout_letter_head', 'layout_remove_top_space',
            'layout_date', 'layout_addressee',
            'status', 'is_signed', 'signed_at', 'signature_data',
            'sent_to', 'sent_at',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'clinic', 'rendered_pdf',
            'signed_at', 'sent_at',
            'created_at', 'updated_at',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        limit_related_fields(self, LETTER_WRITE_SCOPES)

    def validate(self, attrs):
        """The case and the appointment must be the letter's own patient's (S7). Checked when the request sends the
        patient, case or appointment, so editing other fields of an older letter still works."""
        if {'patient', 'patient_case', 'appointment'} & set(attrs):
            current = lambda name: attrs[name] if name in attrs else getattr(self.instance, name, None)
            patient, case, appointment = current('patient'), current('patient_case'), current('appointment')
            errors = {}
            if patient is not None and case is not None and case.patient_id != patient.pk:
                errors['patient_case'] = 'This case belongs to another client.'
            if patient is not None and appointment is not None and appointment.patient_id != patient.pk:
                errors['appointment'] = 'This appointment belongs to another client.'
            if errors:
                raise serializers.ValidationError(errors)
        return attrs

    def get_practitioner_name(self, obj):
        if obj.practitioner and obj.practitioner.user:
            return obj.practitioner.user.get_full_name()
        return None

    def get_clinic_profile(self, obj):
        from .services import LetterGeneratorService
        # The appointment's branch, else the patient's own branch (never the writer's clinic)
        clinic = LetterGeneratorService.letterhead_clinic(obj.patient, obj.clinic, obj.appointment)
        request = self.context.get('request')
        return LetterGeneratorService.get_clinic_profile(clinic, request=request)

    def create(self, validated_data):
        request = self.context.get('request')
        if request and request.user:
            validated_data['clinic'] = request.user.clinic
            # Auto-populate practitioner from user's profile
            if not validated_data.get('practitioner'):
                if hasattr(request.user, 'practitioner_profile'):
                    validated_data['practitioner'] = request.user.practitioner_profile
        return super().create(validated_data)
