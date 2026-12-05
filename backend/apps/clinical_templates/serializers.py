from rest_framework import serializers
from .models import ClinicalTemplate, ClinicalNote, ClinicalNoteAuditLog, ClinicalNoteVersion
from django.utils import timezone
from django.db import models
from apps.appointments.models import Appointment


class ClinicalTemplateSerializer(serializers.ModelSerializer):
    """Serializer for clinical templates"""
    
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    is_latest_version = serializers.SerializerMethodField()
    clinic_branch_name = serializers.CharField(source='clinic_branch.name', read_only=True, default=None)
    
    class Meta:
        model = ClinicalTemplate
        fields = [
            'id', 'clinic', 'created_by', 'created_by_name',
            'name', 'description', 'category', 'discipline',
            'clinic_branch', 'clinic_branch_name', 'structure',
            'version', 'parent_template', 'is_active', 'is_archived',
            'is_latest_version', 'is_system_template', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'created_at', 'updated_at', 'version',
            'clinic',              # ✅ set automatically from request.user
            'created_by',          # ✅ set automatically from request.user
            'is_system_template',  # System templates can only be managed at system level
        ]
    
    def get_is_latest_version(self, obj):
        """Check if this is the latest version of the template"""
        if not obj.parent_template:
            # Check if there are newer versions
            return not ClinicalTemplate.objects.filter(
                parent_template=obj
            ).exists()
        
        # If this has a parent, check if any sibling versions are newer
        latest = ClinicalTemplate.objects.filter(
            parent_template=obj.parent_template
        ).order_by('-version').first()
        
        return latest.id == obj.id if latest else True
    
    def validate_structure(self, value):
        """Validate template structure"""
        if not isinstance(value, dict):
            raise serializers.ValidationError('Structure must be a JSON object')
        
        if 'sections' not in value:
            raise serializers.ValidationError('Structure must contain "sections" key')
        
        if not isinstance(value['sections'], list):
            raise serializers.ValidationError('Sections must be an array')
        
        return value
    
    def create(self, validated_data):
        """Auto-set clinic from request user"""
        request = self.context.get('request')
        if request and request.user:
            validated_data['clinic'] = request.user.clinic
            validated_data['created_by'] = request.user
            validated_data['is_system_template'] = False
        
        return super().create(validated_data)


class ClinicalNoteSerializer(serializers.ModelSerializer):
    """
    Serializer for clinical notes with automatic encryption/decryption.
    
    Architecture Decision:
    - 'content' field is virtual (not stored directly)
    - Encryption happens transparently in to_representation/create/update
    """
    
    patient_name = serializers.CharField(source='patient.get_full_name', read_only=True)
    practitioner_name = serializers.CharField(source='practitioner.user.get_full_name', read_only=True)
    practitioner_avatar = serializers.SerializerMethodField()
    template_name = serializers.CharField(source='template.name', read_only=True)
    content = serializers.JSONField(write_only=True, required=False, allow_null=True, default={})  # Accepts plain JSON, encrypts internally
    decrypted_content = serializers.SerializerMethodField()
    
    # Include appointment details in the response
    appointment_date = serializers.DateField(source='appointment.date', read_only=True)
    appointment_time = serializers.TimeField(source='appointment.start_time', read_only=True)
    appointment_service = serializers.CharField(source='appointment.service_name', read_only=True)
    appointment_practitioner = serializers.CharField(source='appointment.practitioner_name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    created_by_title = serializers.SerializerMethodField()
    created_by_email = serializers.CharField(source='created_by.email', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)
    created_by_clinic_name = serializers.CharField(source='created_by.clinic.name', read_only=True)
    created_by_avatar = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()
    
    def get_updated_by_name(self, obj):
        # Return the person who created the latest version, fallback to creator/practitioner
        versions = list(obj.versions.all())
        if versions:
            latest = max(versions, key=lambda v: v.created_at)
            if latest.created_by:
                return latest.created_by.get_full_name()
        
        if obj.created_by:
            return obj.created_by.get_full_name()
            
        if obj.practitioner and obj.practitioner.user:
            return obj.practitioner.user.get_full_name()
            
        return "System"

    class Meta:
        model = ClinicalNote
        fields = [
            'id', 'patient', 'patient_name', 'practitioner', 'practitioner_name', 'practitioner_avatar',
            'created_by', 'created_by_name', 'created_by_avatar',
            'created_by_title', 'created_by_email', 'created_by_phone', 'created_by_clinic_name',
            'updated_by_name',
            'appointment', 'appointment_date', 'appointment_time', 'appointment_service', 'appointment_practitioner',
            'clinic', 'template', 'template_name', 'template_version', 'patient_case',
            'date', 'note_type', 'status', 'signed_at', 'last_autosave',
            'version_number', 'amendment_reason',
            'content', 'decrypted_content', 'chart_annotation_data', 'created_at', 'updated_at'
        ]
        extra_kwargs = {
            'content': {'required': False, 'allow_null': True, 'default': {}},
            'patient': {'required': True},
            'practitioner': {'required': False},  # Not required - can be derived from appointment
            'clinic': {'required': False},  # Not required - can be derived from appointment
            'appointment': {'required': True},  # Required - each note must be linked to an appointment
            'template': {'required': True},
            'date': {'required': True},
            'patient_case': {'required': False, 'allow_null': True},
        }
        read_only_fields = [
            'id', 'signed_at', 'last_autosave', 'created_at', 'updated_at',
            'template_version', 'version_number', 'created_by'
        ]
        
    def get_created_by_title(self, obj) -> str:
        """Get creator title, falling back to role display name if empty."""
        if obj.created_by:
            return obj.created_by.position or obj.created_by.get_role_display() or 'Practitioner'
        return 'Practitioner'
    def get_created_by_avatar(self, obj) -> str | None:
        """Get creator avatar URL."""
        if obj.created_by:
            avatar = getattr(obj.created_by, 'avatar', None)
            if avatar:
                request = self.context.get('request')
                if request and hasattr(avatar, 'url'):
                    return request.build_absolute_uri(avatar.url)
                elif hasattr(avatar, 'url'):
                    return avatar.url
                return str(avatar)
        return None
    
    def get_practitioner_avatar(self, obj) -> str | None:
        """Get practitioner avatar URL from user model."""
        if obj.practitioner and obj.practitioner.user:
            user = obj.practitioner.user
            avatar = getattr(user, 'avatar', None)
            if avatar:
                request = self.context.get('request')
                if request and hasattr(avatar, 'url'):
                    return request.build_absolute_uri(avatar.url)
                elif hasattr(avatar, 'url'):
                    return avatar.url
                return str(avatar)
        return None

    # Do not log serialized notes: they hold decrypted clinical content, body-chart images and
    # personal contact details (Phase 0 privacy fix, 2026-12-04).

    def validate(self, attrs):
        """Auto-populate clinic and practitioner from appointment if not provided"""
        request = self.context.get('request')
        
        # Get the appointment - could be an ID or object
        appointment = attrs.get('appointment')
        
        # If appointment is just an ID, fetch the actual object
        if appointment and isinstance(appointment, int):
            from apps.appointments.models import Appointment
            try:
                appointment = Appointment.objects.get(pk=appointment)
            except Appointment.DoesNotExist:
                pass
        
        if not appointment and getattr(self.instance, 'appointment', None):
            appointment = self.instance.appointment
            
        if appointment:

            # If it's an ID, fetch the object
            if isinstance(appointment, int) or isinstance(appointment, str):
                try:
                    appointment = Appointment.objects.get(id=appointment)
                except Appointment.DoesNotExist:
                    raise serializers.ValidationError({'appointment': 'Invalid appointment ID'})
            
            # If the appointment doesn't have a case, but the request provides one, link them!
            provided_case = attrs.get('patient_case')
            if not appointment.patient_case and provided_case:
                # Link the appointment to the provided case
                appointment.patient_case = provided_case
                appointment.save(update_fields=['patient_case'])
                
            # Enforce Case Requirement
            if not appointment.patient_case:
                raise serializers.ValidationError({'detail': 'Clinical Notes require the Appointment to be assigned to a Case.'})
            
            # Auto-populate patient_case from appointment
            attrs['patient_case'] = appointment.patient_case

            # Auto-populate practitioner if missing
            if not attrs.get('practitioner') and hasattr(appointment, 'practitioner'):
                attrs['practitioner'] = appointment.practitioner
            # Auto-populate clinic from appointment if missing
            if not attrs.get('clinic') and hasattr(appointment, 'clinic'):
                attrs['clinic'] = appointment.clinic
            # Auto-populate patient from appointment if not provided
            if not attrs.get('patient') and hasattr(appointment, 'patient'):
                attrs['patient'] = appointment.patient
            # Auto-populate date from appointment if not provided
            if not attrs.get('date') and hasattr(appointment, 'date'):
                attrs['date'] = appointment.date
        
        if request and request.user:
            # Auto-set clinic from user if still not set
            if not attrs.get('clinic') and hasattr(request.user, 'clinic'):
                attrs['clinic'] = request.user.clinic
            # Default to drafted if not provided
            if 'status' not in attrs:
                attrs['status'] = 'drafted'
            # Auto-set note_type to 'CLINICAL' if not provided
            if 'note_type' not in attrs:
                attrs['note_type'] = 'CLINICAL'
            # Auto-set template_version from template
            if attrs.get('template') and not attrs.get('template_version'):
                attrs['template_version'] = attrs['template'].version
        
        # Determine if content was explicitly provided in this request
        has_content = False
        final_content = None
        
        if 'content' in attrs:
            final_content = attrs.pop('content') # Remove from attrs to avoid DRF internal issues
            has_content = True
        elif hasattr(self, 'initial_data') and 'content' in self.initial_data:
            final_content = self.initial_data['content']
            has_content = True

        validated = super().validate(attrs)
        
        # Only inject extracted_content if it was actually provided!
        # This prevents PATCH requests (like assign to case) from overwriting with {}
        if has_content:
            import json
            try:
                # Deep copy by JSON serialize/deserialize
                final_content = json.loads(json.dumps(final_content))
            except Exception:
                pass
            validated['extracted_content'] = final_content if final_content is not None else {}
            validated['has_content_update'] = True
            
        # Prevent finalized notes from being reverted to drafted
        if self.instance and self.instance.status == 'finalized':
            if validated.get('status') == 'drafted':
                raise serializers.ValidationError({'status': 'A finalized clinical note cannot be reverted to a draft.'})
                
        # If finalizing, optionally set signed_at
        if validated.get('status') == 'finalized' and not getattr(self.instance, 'signed_at', None):
            from django.utils import timezone
            validated['signed_at'] = timezone.now()
            
        return validated
    
    def get_decrypted_content(self, obj):
        """Return decrypted content (only if user has permission)"""
        request = self.context.get('request')
        
        # Security check: Only return content to authorized users
        if request and request.user:
            user = request.user
            user_clinic = user.clinic
            obj_clinic = obj.clinic
            
            # Allow any user from the same clinic network (Main Clinic or Branch)
            if user_clinic and obj_clinic:
                # If user is in main clinic, they can see main clinic and its branches
                if not user_clinic.parent_clinic:
                    if obj_clinic == user_clinic or obj_clinic.parent_clinic == user_clinic:
                        return obj.content
                # If user is in a branch, they can see their branch and the main clinic
                elif user_clinic.parent_clinic:
                    if obj_clinic == user_clinic or obj_clinic == user_clinic.parent_clinic:
                        return obj.content
        
        return None
    
    def _apply_content(self, instance, content):
        """Helper to apply content payload uniformly across create and update"""
        if content is not None:
            cleaned_content, chart_annotation_data = self._extract_chart_annotations(content)
            instance.set_content(cleaned_content)
            instance.last_autosave = timezone.now()
            
            # Explicitly set chart annotation data, even if empty dict, 
            # so that it clears out removed strokes.
            if chart_annotation_data or chart_annotation_data == {}:
                instance.chart_annotation_data = chart_annotation_data

    def create(self, validated_data):
        """Create note with encrypted content"""
        # Pop the content that we safely extracted in validate()
        content = validated_data.pop('extracted_content', {})
        # Also pop 'content' just in case DRF left it there
        validated_data.pop('content', None)
        # Pop the tracking flag so it doesn't get passed to the model constructor
        validated_data.pop('has_content_update', None)
        

        # Auto-populate fields from appointment if not set
        appointment = validated_data.get('appointment')
        if appointment:
            # Fetch the appointment object if it's not already loaded
            if hasattr(appointment, 'practitioner'):
                # Already loaded
                if not validated_data.get('practitioner'):
                    validated_data['practitioner'] = appointment.practitioner
                if not validated_data.get('clinic'):
                    validated_data['clinic'] = appointment.clinic
                if not validated_data.get('patient'):
                    validated_data['patient'] = appointment.patient
                if not validated_data.get('date'):
                    validated_data['date'] = appointment.date
            else:
                # Need to fetch from database
                try:
                    appt = Appointment.objects.select_related('practitioner', 'clinic', 'patient').get(pk=appointment)
                    if not validated_data.get('practitioner'):
                        validated_data['practitioner'] = appt.practitioner
                    if not validated_data.get('clinic'):
                        validated_data['clinic'] = appt.clinic
                    if not validated_data.get('patient'):
                        validated_data['patient'] = appt.patient
                    if not validated_data.get('date'):
                        validated_data['date'] = appt.date
                except Appointment.DoesNotExist:
                    pass
        
        # Auto-populate fields from request user
        request = self.context.get('request')
        if request and request.user:
            # Set the creator to the authenticated user
            validated_data['created_by'] = request.user
            # Ensure clinic is set from user
            if not validated_data.get('clinic') and hasattr(request.user, 'clinic'):
                validated_data['clinic'] = request.user.clinic
            # Set template_version from template
            template = validated_data.get('template')
            if template and not validated_data.get('template_version'):
                validated_data['template_version'] = template.version

        # Create instance
        instance = ClinicalNote(**validated_data)

        # Apply unified content assignment logic
        self._apply_content(instance, content)


        instance.save()



        # Create initial ClinicalNoteVersion
        ClinicalNoteVersion.objects.create(
            clinical_note=instance,
            version_number=1,
            encrypted_content=instance.encrypted_content,
            chart_annotation_data=instance.chart_annotation_data,
            amendment_reason=instance.amendment_reason,
            created_by=request.user if request else None
        )

        # Log creation
        self._create_audit_log(instance, 'CREATED')

        return instance

    def update(self, instance, validated_data):
        """Update note with encrypted content"""
        # Pop the content that we safely extracted in validate()
        content = validated_data.pop('extracted_content', None)
        # Also pop 'content' just in case DRF left it there
        validated_data.pop('content', None)

        has_content_update = validated_data.pop('has_content_update', False)



        # Update fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # Apply unified content assignment logic
        if has_content_update:
            self._apply_content(instance, content)
            instance.version_number += 1

        instance.save()
        
        # Create new ClinicalNoteVersion only if content was explicitly updated
        if has_content_update:
            request = self.context.get('request')
            ClinicalNoteVersion.objects.create(
                clinical_note=instance,
                version_number=instance.version_number,
                encrypted_content=instance.encrypted_content,
                chart_annotation_data=instance.chart_annotation_data,
                amendment_reason=instance.amendment_reason,
                created_by=request.user if request else None
            )

        

        # Log update
        self._create_audit_log(instance, 'UPDATED')

        return instance

    def _extract_chart_annotations(self, content: dict) -> tuple[dict, dict]:
        """
        Separate chart doodle strokes from main content.

        For each field whose value is a dict containing 'doodle_data':
        - Keep only 'canvas_image' (base64 PNG) in the encrypted content dict.
        - Collect { chart_type, doodle_data } into chart_annotation_data.

        Returns (cleaned_content, chart_annotation_data).
        """
        chart_annotation_data: dict = {}
        cleaned: dict = {}

        for field_id, val in content.items():
            if isinstance(val, dict) and 'doodle_data' in val:
                chart_annotation_data[field_id] = {
                    'chart_type': val.get('chart_type', 'body'),
                    'doodle_data': val.get('doodle_data', []),
                }
                # Store only the composited image in encrypted content
                cleaned[field_id] = val.get('canvas_image', None)
            else:
                cleaned[field_id] = val

        return cleaned, chart_annotation_data

    def _create_audit_log(self, instance, action):
        """Create audit log entry"""
        request = self.context.get('request')
        ClinicalNoteAuditLog.objects.create(
            clinical_note=instance,
            user=request.user if request else None,
            action=action,
            ip_address=self._get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '') if request else ''
        )

    def _get_client_ip(self, request):
        """Extract client IP from request"""
        if not request:
            return None
        
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0]
        return request.META.get('REMOTE_ADDR')


class ClinicalNoteAuditLogSerializer(serializers.ModelSerializer):
    """Serializer for audit logs"""
    
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    
    class Meta:
        model = ClinicalNoteAuditLog
        fields = '__all__'
        read_only_fields = '__all__'


class ClinicalNoteVersionSerializer(serializers.ModelSerializer):
    """Serializer for clinical note version snapshots"""
    
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    content = serializers.SerializerMethodField()
    
    class Meta:
        model = ClinicalNoteVersion
        fields = [
            'id', 'clinical_note', 'version_number', 'content', 'chart_annotation_data',
            'amendment_reason', 'created_by', 'created_by_name', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'clinical_note', 'version_number', 'content', 'chart_annotation_data',
            'amendment_reason', 'created_by', 'created_by_name', 'created_at', 'updated_at'
        ]
        
    def get_content(self, obj):
        """Return decrypted content (only if user has permission)"""
        request = self.context.get('request')
        
        # Security check: Only return content to authorized users
        if request and request.user:
            note = obj.clinical_note
            user = request.user
            user_clinic = user.clinic
            obj_clinic = note.clinic
            
            # Allow any user from the same clinic network (Main Clinic or Branch)
            if user_clinic and obj_clinic:
                # If user is in main clinic, they can see main clinic and its branches
                if not user_clinic.parent_clinic:
                    if obj_clinic == user_clinic or obj_clinic.parent_clinic == user_clinic:
                        return obj.content
                # If user is in a branch, they can see their branch and the main clinic
                elif user_clinic.parent_clinic:
                    if obj_clinic == user_clinic or obj_clinic == user_clinic.parent_clinic:
                        return obj.content
        
        return None
class GlobalClinicalNoteAuditLogSerializer(serializers.ModelSerializer):
    """Serializer for global audit logs across the clinic"""
    
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    practitioner_name = serializers.CharField(source='clinical_note.practitioner.user.get_full_name', read_only=True, default='')
    patient_name = serializers.CharField(source='clinical_note.patient.get_full_name', read_only=True, default='')
    note_date = serializers.DateField(source='clinical_note.date', read_only=True)
    
    class Meta:
        model = ClinicalNoteAuditLog
        fields = [
            'id', 'clinical_note', 'action', 'created_at', 'ip_address', 'user_agent',
            'user', 'user_name', 'practitioner_name', 'patient_name', 'note_date'
        ]
        read_only_fields = fields
