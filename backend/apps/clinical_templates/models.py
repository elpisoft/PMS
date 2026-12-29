from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from apps.common.models import TimeStampedModel, SoftDeleteModel
from apps.common.encryption import FieldEncryptor
import copy
import json


class ClinicalTemplate(TimeStampedModel, SoftDeleteModel):
    """
    Reusable clinical note templates with versioning support.
    
    Architecture Decisions:
    - JSON structure allows dynamic form rendering on frontend
    - Versioning ensures historical notes remain intact
    - Clinic-scoped to prevent cross-clinic access
    - Archived templates are soft-deleted but remain in DB for audit
    """
    
    CATEGORY_CHOICES = [
        ('INITIAL', 'Initial Assessment'),
        ('FOLLOW_UP', 'Follow-up Note'),
        ('PROGRESS', 'Progress Note'),
        ('DISCHARGE', 'Discharge Summary'),
        ('SOAP', 'SOAP Note'),
        ('CUSTOM', 'Custom Template'),
    ]
    
    clinic = models.ForeignKey(
        'clinics.Clinic',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='clinical_templates',
        help_text='Template is scoped to this clinic. Null indicates a system-wide default template.'
    )
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_clinical_templates_v2'  # ✅ CHANGED: Unique related_name
    )
    is_system_template = models.BooleanField(
        default=False,
        help_text='System-wide default template available to all clinics'
    )
    
    # Template metadata
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    discipline = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text='Practitioner discipline this template is designed for'
    )
    clinic_branch = models.ForeignKey(
        'clinics.Clinic',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='branch_clinical_templates',
        help_text='Specific branch this template is for. Null means all locations.'
    )
    
    # Template structure as JSON schema
    # Example: See TEMPLATE_STRUCTURE_EXAMPLE below
    structure = models.JSONField(
        default=dict,
        help_text='JSON schema defining form fields and sections'
    )
    
    # Versioning
    version = models.PositiveIntegerField(default=1)
    parent_template = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='versions',
        help_text='Reference to original template if this is a new version'
    )
    
    # Status
    is_active = models.BooleanField(default=True)
    is_archived = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'clinical_templates'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['clinic', 'is_active', 'is_archived']),
            models.Index(fields=['category']),
            models.Index(fields=['parent_template', 'version']),
            models.Index(fields=['is_system_template', 'is_active']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['clinic', 'name', 'version'],
                name='unique_template_version_per_clinic'
            ),
            models.UniqueConstraint(
                fields=['name', 'version'],
                condition=models.Q(is_system_template=True),
                name='unique_system_template_version'
            )
        ]
    
    def __str__(self):
        clinic_name = self.clinic.name if self.clinic else "System"
        return f"{self.name} v{self.version} - {clinic_name}"
    
    def clean(self):
        """Validate template structure"""
        if not self.structure:
            raise ValidationError('Template structure cannot be empty')
        
        # Validate JSON structure has required keys
        required_keys = ['sections']
        if not all(key in self.structure for key in required_keys):
            raise ValidationError('Template structure must contain "sections" key')
    
    def create_new_version(self, user):
        """
        Create a new version of this template.
        Original template remains unchanged for historical notes.
        """
        new_version = ClinicalTemplate.objects.create(
            clinic=self.clinic,
            created_by=user,
            name=self.name,
            description=self.description,
            category=self.category,
            discipline=self.discipline,
            clinic_branch=self.clinic_branch,
            structure=self.structure.copy(),
            version=self.version + 1,
            parent_template=self.parent_template or self,
            is_active=True
        )
        
        # Optionally deactivate old version
        self.is_active = False
        self.save(update_fields=['is_active'])
        
        return new_version

    def duplicate(self, user):
        """
        Save a copy of this template under the next free "Copy N" name (client concern 10, 2026-12-26).

        The copy belongs to ``user``'s clinic, so duplicating a built-in (system) template gives the clinic its own
        template that it can edit. Everything a note is built from comes across: description, category, discipline,
        location and the whole structure (sections, fields, options and their ids), copied so that editing the copy can
        never change the original. The copy is a new template, not a new version: version 1, no parent, active,
        not archived. The original is not touched.
        """
        from apps.common.template_copy import create_numbered_copy

        clinic = user.clinic
        return create_numbered_copy(
            ClinicalTemplate, clinic, self.name,
            lambda name: ClinicalTemplate.objects.create(
                clinic=clinic,
                created_by=user,
                is_system_template=False,
                name=name,
                description=self.description,
                category=self.category,
                discipline=self.discipline,
                clinic_branch=self.clinic_branch,
                structure=copy.deepcopy(self.structure),
                version=1,
                parent_template=None,
                is_active=True,
                is_archived=False,
            ),
            max_length=self._meta.get_field('name').max_length,
        )


class ClinicalNote(TimeStampedModel, SoftDeleteModel):
    """
    Individual clinical notes created from templates.
    
    Architecture Decisions:
    - Content is encrypted at field level (HIPAA-aligned practice)
    - Template reference is FK but content is independent (clone pattern)
    - Version tracking ensures audit trail
    - One-to-one with Appointment for easy navigation
    """
    
    patient = models.ForeignKey(
        'patients.Patient',
        on_delete=models.CASCADE,
        related_name='clinical_notes_v2'
    )
    practitioner = models.ForeignKey(
        'clinics.Practitioner',
        on_delete=models.CASCADE,
        related_name='clinical_notes_v2'
    )
    appointment = models.ForeignKey(
        'appointments.Appointment',
        on_delete=models.CASCADE,  # Delete notes if appointment is deleted
        related_name='clinical_notes_v2'
    )
    clinic = models.ForeignKey(
        'clinics.Clinic',
        on_delete=models.CASCADE,
        related_name='clinical_notes_v2'
    )
    
    # The authenticated user who actually created the note
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_clinical_notes'
    )

    # Case assignment (optional - notes can exist without a case)
    patient_case = models.ForeignKey(
        'patients.PatientCase',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='clinical_notes'
    )

    # Template reference (historical, does not affect content)
    template = models.ForeignKey(
        ClinicalTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notes',
        help_text='Reference to template used (for audit only)'
    )
    template_version = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Snapshot of template version at creation'
    )
    
    # Encrypted content (cloned from template structure)
    # This is the actual clinical data entered by practitioner
    encrypted_content = models.TextField(
        blank=True,  # ✅ ADDED: Allow blank for new notes
        default='',  # ✅ ADDED: Default empty string
        help_text='AES encrypted JSON content'
    )
    
    # Metadata
    date = models.DateField()
    note_type = models.CharField(max_length=20, default='CLINICAL')
    
    # Status
    STATUS_CHOICES = [
        ('drafted', 'Drafted'),
        ('finalized', 'Finalized/Signed'),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='drafted')
    signed_at = models.DateTimeField(null=True, blank=True)
    
    last_autosave = models.DateTimeField(null=True, blank=True)

    # Chart annotation stroke data (non-encrypted, structural doodle JSON)
    # Format: { "<field_id>": { "chart_type": "body|head|spine", "doodle_data": [...strokes] } }
    chart_annotation_data = models.JSONField(null=True, blank=True)
    
    # Level 2 Audit History
    version_number = models.PositiveIntegerField(default=1)
    amendment_reason = models.TextField(blank=True, default='')
    
    class Meta:
        db_table = 'clinical_notes_v2'
        ordering = ['-date', '-created_at']
        indexes = [
            models.Index(fields=['patient', 'date']),
            models.Index(fields=['practitioner', 'date']),
            models.Index(fields=['clinic', 'date']),
            models.Index(fields=['status']),
            models.Index(fields=['appointment']),
            models.Index(fields=['patient_case']),
        ]
    
    def __str__(self):
        return f"{self.patient.get_full_name()} - {self.date}"
    
    @property
    def content(self):
        """Decrypt and return content as dict"""
        if not self.encrypted_content:
            return {}
        return FieldEncryptor.decrypt(self.encrypted_content)
    
    def set_content(self, content_dict):
        """Encrypt and save content"""
        self.encrypted_content = FieldEncryptor.encrypt(content_dict)
    



class ClinicalNoteVersion(TimeStampedModel):
    """
    Immutable snapshots of ClinicalNotes for Level 2 Audit History.
    """
    clinical_note = models.ForeignKey(
        ClinicalNote,
        on_delete=models.CASCADE,
        related_name='versions'
    )
    version_number = models.PositiveIntegerField()
    encrypted_content = models.TextField(
        blank=True,
        default='',
        help_text='AES encrypted JSON content snapshot'
    )
    chart_annotation_data = models.JSONField(null=True, blank=True)
    amendment_reason = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_clinical_note_versions'
    )

    class Meta:
        db_table = 'clinical_note_versions'
        ordering = ['-version_number']
        indexes = [
            models.Index(fields=['clinical_note', 'version_number']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['clinical_note', 'version_number'],
                name='unique_note_version'
            )
        ]

    def __str__(self):
        return f"Version {self.version_number} of {self.clinical_note}"
    
    @property
    def content(self):
        """Decrypt and return content as dict"""
        if not self.encrypted_content:
            return {}
        return FieldEncryptor.decrypt(self.encrypted_content)


class ClinicalNoteAuditLog(TimeStampedModel):
    """
    Audit trail for clinical note modifications.
    
    Architecture: Immutable log for compliance and security.
    """
    
    ACTION_CHOICES = [
        ('CREATED', 'Note Created'),
        ('UPDATED', 'Note Updated'),
        ('SIGNED', 'Note Signed'),
        ('VIEWED', 'Note Viewed'),
        ('DELETED', 'Note Deleted'),
        ('EMAILED', 'Note Emailed'),
        # Client concern 12 (2026-12-29): the life of a request for editing access. "Expired" is not written; it is
        # worked out from the approved request's expiry time.
        ('EDIT_REQUESTED', 'Editing Access Requested'),
        ('EDIT_APPROVED', 'Editing Access Approved'),
        ('EDIT_REJECTED', 'Editing Access Rejected'),
        ('EDIT_CANCELLED', 'Editing Access Request Cancelled'),
    ]
    
    clinical_note = models.ForeignKey(
        ClinicalNote,
        on_delete=models.CASCADE,
        related_name='audit_logs'
    )
    user = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='clinical_note_audits_v2'  # ✅ CHANGED: Unique related_name
    )
    
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    changes = models.JSONField(
        default=dict,
        blank=True,
        help_text='Snapshot of changes made (encrypted fields logged as "ENCRYPTED")'
    )
    
    class Meta:
        db_table = 'clinical_note_audit_logs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['clinical_note', 'action', 'created_at']),
        ]
    
    def __str__(self):
        return f"{self.action} - {self.clinical_note} by {self.user}"


class RecordEditingSettings(TimeStampedModel):
    """
    The clinic's revision period for finalised notes and letters (client concern 12, 2026-12-29). One row per main
    clinic, shared by all of its branches, made with the default the first time it is asked for.

    The author of a finalised record may edit it for ``revision_period_hours`` after it was finalised. The period is
    worked out when someone edits (finalised time plus this period), so changing it also changes records finalised
    earlier. 0 means a finalised record is locked at once.
    """

    DEFAULT_REVISION_HOURS = 48
    MAX_REVISION_HOURS = 720   # 30 days

    clinic = models.OneToOneField(
        'clinics.Clinic',
        on_delete=models.CASCADE,
        related_name='record_editing_settings',
        help_text='The main clinic; all of its branches share the period.',
    )
    revision_period_hours = models.PositiveSmallIntegerField(
        default=DEFAULT_REVISION_HOURS,
        validators=[MaxValueValidator(MAX_REVISION_HOURS)],
        help_text='Hours after finalising during which the author may still edit a note or letter. 0 to 720.',
    )
    modified_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='modified_record_editing_settings',
    )

    class Meta:
        db_table = 'record_editing_settings'

    def __str__(self):
        return f"Record editing settings of clinic {self.clinic_id} ({self.revision_period_hours} h)"

    @classmethod
    def get_for_clinic(cls, clinic):
        """The settings of the clinic's main clinic, made with the default period the first time they are asked for."""
        settings_row, _ = cls.objects.get_or_create(clinic=clinic.main_clinic)
        return settings_row


class RecordEditRequest(TimeStampedModel):
    """
    A request by the author of a finalised note or letter to edit it after its revision period (client concern 12).

    One row is the whole story of one request: who asked and why, who decided, what they decided, when, and until when
    the access lasts. Approval unlocks only this record, only for its author, and ends ``expires_at`` (24 hours after
    the decision). An approved request whose time has passed is shown as Expired; the status itself stays Approved, so
    the history keeps what was decided.
    """

    PENDING = 'PENDING'
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'
    CANCELLED = 'CANCELLED'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (APPROVED, 'Approved'),
        (REJECTED, 'Rejected'),
        (CANCELLED, 'Cancelled'),
    ]
    EXPIRED = 'EXPIRED'   # a display value only, see effective_status()

    clinical_note = models.ForeignKey(
        ClinicalNote, on_delete=models.CASCADE, null=True, blank=True, related_name='edit_requests',
    )
    letter = models.ForeignKey(
        'letters.Letter', on_delete=models.CASCADE, null=True, blank=True, related_name='edit_requests',
    )
    clinic = models.ForeignKey(
        'clinics.Clinic', on_delete=models.CASCADE, related_name='record_edit_requests',
        help_text="The record's own clinic (a branch), kept here so requests can be listed by branch without a join.",
    )
    requested_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='record_edit_requests',
    )
    reason = models.TextField(help_text='Why the author needs to edit the finalised record.')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    decided_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='decided_record_edit_requests',
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default='', help_text='Required when rejecting; optional when approving.')
    expires_at = models.DateTimeField(null=True, blank=True, help_text='End of the editing access; set when approved.')
    self_approved = models.BooleanField(
        default=False, help_text='True when the Owner approved their own request.',
    )

    class Meta:
        db_table = 'record_edit_requests'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['clinic', 'status', '-created_at']),
            models.Index(fields=['clinical_note', 'status']),
            models.Index(fields=['letter', 'status']),
            models.Index(fields=['requested_by', '-created_at']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (models.Q(clinical_note__isnull=False) & models.Q(letter__isnull=True))
                    | (models.Q(clinical_note__isnull=True) & models.Q(letter__isnull=False))
                ),
                name='record_edit_request_one_record',
            ),
            # At most one waiting request per record.
            models.UniqueConstraint(
                fields=['clinical_note'], condition=models.Q(status='PENDING'), name='one_pending_edit_request_per_note',
            ),
            models.UniqueConstraint(
                fields=['letter'], condition=models.Q(status='PENDING'), name='one_pending_edit_request_per_letter',
            ),
        ]

    def __str__(self):
        return f"Edit request {self.pk} ({self.status}) for {'note' if self.clinical_note_id else 'letter'} {self.clinical_note_id or self.letter_id}"

    @property
    def kind(self):
        return 'note' if self.clinical_note_id else 'letter'

    @property
    def record(self):
        return self.clinical_note if self.clinical_note_id else self.letter

    def grants_access(self, now):
        """True while this request is approved and its 24 hours have not run out."""
        return self.status == self.APPROVED and self.expires_at is not None and self.expires_at > now

    def effective_status(self, now):
        """The status to show: Approved becomes Expired once ``expires_at`` has passed."""
        if self.status == self.APPROVED and not self.grants_access(now):
            return self.EXPIRED
        return self.status


# ============================================
# EXAMPLE TEMPLATE STRUCTURE (JSON Schema)
# ============================================

TEMPLATE_STRUCTURE_EXAMPLE = {
    "version": "1.0",
    "sections": [
        {
            "id": "subjective",
            "title": "Subjective",
            "description": "Patient-reported symptoms and history",
            "order": 1,
            "fields": [
                {
                    "id": "chief_complaint",
                    "type": "textarea",
                    "label": "Chief Complaint",
                    "placeholder": "Patient's main concern...",
                    "required": True,
                    "rows": 3
                },
                {
                    "id": "pain_level",
                    "type": "pain_scale",
                    "label": "Pain Level (0-10)",
                    "required": True,
                    "min": 0,
                    "max": 10
                },
                {
                    "id": "symptoms_duration",
                    "type": "select",
                    "label": "Duration of Symptoms",
                    "required": True,
                    "options": [
                        {"value": "acute", "label": "Acute (< 6 weeks)"},
                        {"value": "subacute", "label": "Subacute (6-12 weeks)"},
                        {"value": "chronic", "label": "Chronic (> 12 weeks)"}
                    ]
                }
            ]
        },
        {
            "id": "objective",
            "title": "Objective",
            "description": "Clinical observations and measurements",
            "order": 2,
            "fields": [
                {
                    "id": "rom_assessment",
                    "type": "nested_group",
                    "label": "Range of Motion Assessment",
                    "fields": [
                        {
                            "id": "rom_flexion",
                            "type": "number",
                            "label": "Flexion (degrees)",
                            "min": 0,
                            "max": 180
                        },
                        {
                            "id": "rom_extension",
                            "type": "number",
                            "label": "Extension (degrees)",
                            "min": 0,
                            "max": 180
                        }
                    ]
                },
                {
                    "id": "vital_signs",
                    "type": "checkbox_group",
                    "label": "Vital Signs",
                    "options": [
                        {"value": "bp_normal", "label": "Blood Pressure Normal"},
                        {"value": "temp_normal", "label": "Temperature Normal"},
                        {"value": "pulse_normal", "label": "Pulse Normal"}
                    ]
                }
            ]
        },
        {
            "id": "assessment",
            "title": "Assessment",
            "description": "Clinical diagnosis and impression",
            "order": 3,
            "fields": [
                {
                    "id": "diagnosis",
                    "type": "textarea",
                    "label": "Primary Diagnosis",
                    "required": True,
                    "rows": 2
                },
                {
                    "id": "icd10_codes",
                    "type": "tags",
                    "label": "ICD-10 Codes",
                    "placeholder": "Type and press Enter..."
                }
            ]
        },
        {
            "id": "plan",
            "title": "Plan",
            "description": "Treatment plan and recommendations",
            "order": 4,
            "fields": [
                {
                    "id": "treatment_plan",
                    "type": "rich_text",
                    "label": "Treatment Plan",
                    "required": True
                },
                {
                    "id": "follow_up",
                    "type": "date",
                    "label": "Follow-up Date",
                    "required": False
                }
            ]
        }
    ]
}