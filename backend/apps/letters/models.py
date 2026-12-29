import copy

from django.db import models
from apps.common.models import TimeStampedModel, SoftDeleteModel


# ═══════════════════════════════════════════════════════════════════════
# Letter Templates
# ═══════════════════════════════════════════════════════════════════════

class LetterTemplate(TimeStampedModel, SoftDeleteModel):
    """
    Reusable letter templates with rich-text HTML content and merge fields.

    Architecture Decisions:
    - Separate from ClinicalTemplate (JSON schema forms vs HTML documents)
    - Clinic-scoped for multi-tenancy
    - Versioned via clone-on-edit pattern
    - Merge fields resolved at render time, not stored
    """

    CATEGORY_CHOICES = [
        ('REFERRAL', 'Referral Letter'),
        ('REPORT', 'Clinical Report'),
        ('GENERAL', 'General Letter'),
        ('MEDICAL_CERT', 'Medical Certificate'),
        # Custom categories can be arbitrary strings now
    ]

    clinic = models.ForeignKey(
        'clinics.Clinic',
        on_delete=models.CASCADE,
        related_name='letter_templates',
        help_text='Template is scoped to this clinic',
    )
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_letter_templates',
    )

    # Metadata
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    category = models.CharField(
        max_length=50,
        default='GENERAL',
    )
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
        related_name='branch_letter_templates',
        help_text='Specific branch this template is for. Null means all locations.'
    )

    # Layout Controls
    layout_letter_head = models.BooleanField(default=True)
    layout_remove_top_space = models.BooleanField(default=False)
    layout_date = models.BooleanField(default=True)
    layout_addressee = models.BooleanField(default=True)

    # Content
    content_html = models.TextField(
        help_text='Rich-text HTML body with merge-field placeholders e.g. {{patient.full_name}}',
    )
    header_html = models.TextField(
        blank=True,
        default='',
        help_text='Custom header HTML override. Empty = use clinic defaults.',
    )
    footer_html = models.TextField(
        blank=True,
        default='',
        help_text='Custom footer HTML override. Empty = use clinic defaults.',
    )

    # Branding options
    include_logo = models.BooleanField(default=True)
    include_signature = models.BooleanField(default=True)

    # Merge-field metadata (informational — aids the frontend picker)
    merge_fields = models.JSONField(
        default=list,
        blank=True,
        help_text='List of available merge field keys for this template',
    )

    # Versioning
    version = models.PositiveIntegerField(default=1)
    parent_template = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='versions',
    )

    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'letter_templates'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['clinic', 'is_active']),
            models.Index(fields=['category']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['clinic', 'name', 'version'],
                name='unique_letter_template_version_per_clinic',
            )
        ]

    def __str__(self):
        return f"{self.name} v{self.version} — {self.clinic.name}"

    def create_new_version(self, user):
        """Clone this template as a new version."""
        new = LetterTemplate.objects.create(
            clinic=self.clinic,
            created_by=user,
            name=self.name,
            description=self.description,
            category=self.category,
            discipline=self.discipline,
            clinic_branch=self.clinic_branch,
            layout_letter_head=self.layout_letter_head,
            layout_remove_top_space=self.layout_remove_top_space,
            layout_date=self.layout_date,
            layout_addressee=self.layout_addressee,
            content_html=self.content_html,
            header_html=self.header_html,
            footer_html=self.footer_html,
            include_logo=self.include_logo,
            include_signature=self.include_signature,
            merge_fields=list(self.merge_fields),
            version=self.version + 1,
            parent_template=self.parent_template or self,
            is_active=True,
        )
        self.is_active = False
        self.save(update_fields=['is_active'])
        return new

    def duplicate(self, user):
        """
        Save a copy of this template under the next free "Copy N" name (client concern 10, 2026-12-26).

        Everything a letter is built from comes across: description, category, discipline, location, the four layout
        switches, the body, header and footer, the logo and signature switches and the merge-field list. The copy is a
        new template, not a new version: version 1, no parent, active. The original is not touched.
        """
        from apps.common.template_copy import create_numbered_copy

        clinic = user.clinic
        return create_numbered_copy(
            LetterTemplate, clinic, self.name,
            lambda name: LetterTemplate.objects.create(
                clinic=clinic,
                created_by=user,
                name=name,
                description=self.description,
                category=self.category,
                discipline=self.discipline,
                clinic_branch=self.clinic_branch,
                layout_letter_head=self.layout_letter_head,
                layout_remove_top_space=self.layout_remove_top_space,
                layout_date=self.layout_date,
                layout_addressee=self.layout_addressee,
                content_html=self.content_html,
                header_html=self.header_html,
                footer_html=self.footer_html,
                include_logo=self.include_logo,
                include_signature=self.include_signature,
                merge_fields=copy.deepcopy(self.merge_fields),
                version=1,
                parent_template=None,
                is_active=True,
            ),
            max_length=self._meta.get_field('name').max_length,
        )


# ═══════════════════════════════════════════════════════════════════════
# Generated Letters
# ═══════════════════════════════════════════════════════════════════════

class Letter(TimeStampedModel, SoftDeleteModel):
    """
    A letter generated from a LetterTemplate, bound to a patient and optionally
    to a case/appointment.

    Architecture Decisions:
    - Content is stored as rendered HTML (merge fields already resolved)
    - PDF is generated server-side and cached in `rendered_pdf`
    - Follows the same signing/emailing pattern as ClinicalNote
    """

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('FINAL', 'Final'),
        ('SENT', 'Sent'),
    ]

    patient = models.ForeignKey(
        'patients.Patient',
        on_delete=models.CASCADE,
        related_name='letters',
    )
    patient_case = models.ForeignKey(
        'patients.PatientCase',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='letters',
    )
    appointment = models.ForeignKey(
        'appointments.Appointment',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='letters',
    )
    clinic = models.ForeignKey(
        'clinics.Clinic',
        on_delete=models.CASCADE,
        related_name='letters',
    )
    practitioner = models.ForeignKey(
        'clinics.Practitioner',
        on_delete=models.SET_NULL,
        null=True,
        related_name='letters',
    )
    # Client concern 12 (2026-12-29): the person who wrote the letter, and the only person who may edit it. It is not the
    # same as `practitioner`, which is empty when the Owner or front desk generates a letter. Letters made before this
    # column existed were given the practitioner's account where there was one; the rest stay empty and nobody may
    # edit them once final.
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_letters',
        help_text='The author: the only user who may edit this letter (client concern 12).',
    )
    template = models.ForeignKey(
        LetterTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='letters',
        help_text='Source template (audit reference only)',
    )

    # Layout Controls (Overrides the template's defaults)
    layout_letter_head = models.BooleanField(default=True)
    layout_remove_top_space = models.BooleanField(default=False)
    layout_date = models.BooleanField(default=True)
    layout_addressee = models.BooleanField(default=True)

    # Content
    subject = models.CharField(max_length=255)
    content_html = models.TextField(
        help_text='Final rendered HTML with merge fields resolved',
    )
    rendered_pdf = models.FileField(
        upload_to='letters/pdfs/',
        null=True,
        blank=True,
        help_text='Cached PDF version of this letter',
    )

    # Status
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='DRAFT',
    )
    is_signed = models.BooleanField(default=False)
    signed_at = models.DateTimeField(null=True, blank=True)
    signature_data = models.TextField(
        blank=True,
        default='',
        help_text='Base64-encoded PNG digital signature',
    )

    # Email tracking
    sent_to = models.JSONField(
        default=list,
        blank=True,
        help_text='List of recipient email addresses',
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    # Client concern 12: when the letter first became final (signed, or first sent). It is set once and never moved, so
    # sending the letter again cannot restart its revision period. ``sent_at`` is the latest send and does move.
    issued_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When the letter first became final. Starts its revision period; never changes afterwards.',
    )

    class Meta:
        db_table = 'letters'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['patient', '-created_at']),
            models.Index(fields=['patient_case', '-created_at']),
            models.Index(fields=['clinic', '-created_at']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"{self.subject} — {self.patient.get_full_name()}"


class LetterVersion(TimeStampedModel):
    """
    A saved state of a letter (client concern 12, 2026-12-29), kept so the original of an issued letter is never lost.

    A version is written before a letter is first changed (the original, if it has no version yet), after every change,
    and when the letter is signed or first sent. It holds what the letter looked like at that moment: subject, text,
    layout, status and the stored PDF file. The file itself is not copied; the version points at it, and nothing in the app
    deletes a stored letter PDF, so the original stays reachable. ``amendment_reason`` is the reason given for the change that made this
    version; it is required for any change to a final letter.
    """

    letter = models.ForeignKey(Letter, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField()
    subject = models.CharField(max_length=255)
    content_html = models.TextField(blank=True, default='')
    layout_letter_head = models.BooleanField(default=True)
    layout_remove_top_space = models.BooleanField(default=False)
    layout_date = models.BooleanField(default=True)
    layout_addressee = models.BooleanField(default=True)
    status = models.CharField(max_length=10, choices=Letter.STATUS_CHOICES, default='DRAFT')
    is_signed = models.BooleanField(default=False)
    signed_at = models.DateTimeField(null=True, blank=True)
    rendered_pdf = models.FileField(upload_to='letters/pdfs/', null=True, blank=True, max_length=255)
    amendment_reason = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_letter_versions',
    )

    class Meta:
        db_table = 'letter_versions'
        ordering = ['-version_number']
        constraints = [
            models.UniqueConstraint(fields=['letter', 'version_number'], name='unique_letter_version'),
        ]

    def __str__(self):
        return f"Version {self.version_number} of letter {self.letter_id}"

    @classmethod
    def snapshot(cls, letter, user=None, reason=''):
        """
        Save the letter's current state as its next version and return it. Call inside a transaction, after taking a
        lock on the letter (``select_for_update``) so two saves cannot take the same number.
        """
        last = cls.objects.filter(letter=letter).order_by('-version_number').values_list('version_number', flat=True).first()
        return cls.objects.create(
            letter=letter,
            version_number=(last or 0) + 1,
            subject=letter.subject,
            content_html=letter.content_html,
            layout_letter_head=letter.layout_letter_head,
            layout_remove_top_space=letter.layout_remove_top_space,
            layout_date=letter.layout_date,
            layout_addressee=letter.layout_addressee,
            status=letter.status,
            is_signed=letter.is_signed,
            signed_at=letter.signed_at,
            rendered_pdf=letter.rendered_pdf.name if letter.rendered_pdf else None,
            amendment_reason=reason or '',
            created_by=user if getattr(user, 'pk', None) else None,
        )
