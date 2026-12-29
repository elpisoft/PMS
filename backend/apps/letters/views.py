from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend

from apps.clinical_templates import record_editing
from apps.clinical_templates.models import RecordEditRequest
from .models import LetterTemplate, Letter, LetterVersion
from .permissions import CanEditLetter
from .serializers import LetterTemplateSerializer, LetterSerializer, LetterVersionSerializer
from apps.records.models import CaseDocument
from .services import LetterGeneratorService
from apps.patients.models import Patient
from apps.clinics.models import Clinic
from apps.common.clinic_scope import foreign_letter_references, user_customer_clinics
from apps.common.template_copy import duplicate_refusal
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Prefetch

import logging

logger = logging.getLogger(__name__)


def _first_or_none(queryset, pk):
    """``queryset.filter(pk=pk).first()``, or None for a malformed id (S7: a bad id is refused, not a 500)."""
    try:
        return queryset.filter(pk=int(pk)).first()
    except (TypeError, ValueError):
        return None


class LetterTemplateViewSet(viewsets.ModelViewSet):
    """
    CRUD operations for letter templates.

    Permissions:
    - All authenticated clinic users: Create, Read, Update
    - Admin only: Delete
    Security: Scoped to user's clinic
    """

    queryset = LetterTemplate.objects.filter(is_deleted=False)
    serializer_class = LetterTemplateSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'is_active']
    search_fields = ['name', 'description']
    ordering_fields = ['name', 'created_at', 'version']

    def get_queryset(self):
        return self.queryset.filter(clinic=self.request.user.clinic)

    @action(detail=True, methods=['post'])
    def create_version(self, request, pk=None):
        """Create a new version of an existing letter template."""
        template = self.get_object()
        new_version = template.create_new_version(request.user)
        serializer = self.get_serializer(new_version)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        """
        Save a copy of a letter template under the next free "Copy N" name (client concern 10).

        POST /api/letters/templates/{id}/duplicate/   ->   201 with the new template

        Needs edit access to the Manage > Clinical pages (checked here, as the screen does). Inactive (archived) templates
        can be copied; the copy is always active. The original is not changed. The copy is a new template (version 1),
        not a new version. Another clinic's template id is a 404.
        """
        refusal = duplicate_refusal(request.user)
        if refusal:
            return Response({'detail': refusal}, status=status.HTTP_403_FORBIDDEN)

        template = get_object_or_404(self.get_queryset(), pk=pk)
        new_template = template.duplicate(request.user)
        return Response(self.get_serializer(new_template).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def active(self, request):
        """Get only active templates."""
        templates = self.get_queryset().filter(is_active=True)
        serializer = self.get_serializer(templates, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def letterhead(self, request):
        """
        The clinic letterhead (logo, name, address, phone, email) the template editor previews.
        `?patient=<id>` (+ optional `&appointment=<id>`) gives the letterhead of that appointment's branch, else the patient's branch; `?branch=<id>` selects a branch of the user's clinic group; omitted = the user's own clinic.
        """
        clinic = request.user.clinic
        if not clinic:
            return Response({'detail': 'No clinic found for this account.'}, status=status.HTTP_404_NOT_FOUND)
        branch_id = request.query_params.get('branch')
        patient_id = request.query_params.get('patient')
        if patient_id:
            # A letter carries the letterhead of its appointment's branch, else of the patient's own branch.
            from apps.appointments.models import Appointment
            group_ids = list(clinic.main_clinic.get_all_branches().values_list('id', flat=True))
            try:
                patient = Patient.objects.get(pk=int(patient_id), clinic_id__in=group_ids)
                appointment_id = request.query_params.get('appointment')
                appointment = (Appointment.objects.filter(pk=int(appointment_id), patient=patient).first()
                               if appointment_id else None)
            except (ValueError, TypeError, Patient.DoesNotExist):
                return Response({'detail': 'Patient not found.'}, status=status.HTTP_404_NOT_FOUND)
            return Response(LetterGeneratorService.get_clinic_profile(
                LetterGeneratorService.letterhead_clinic(patient, clinic, appointment), request=request))
        if branch_id:
            try:
                branch = clinic.main_clinic.get_all_branches().get(pk=int(branch_id))
            except (ValueError, TypeError, Clinic.DoesNotExist):
                return Response({'detail': 'Branch not found.'}, status=status.HTTP_404_NOT_FOUND)
            clinic = branch
        return Response(LetterGeneratorService.get_clinic_profile(clinic, request=request))

    @action(detail=False, methods=['get'])
    def merge_field_options(self, request):
        """
        Return the list of all available merge fields for the template editor.
        """
        fields = {
            'patient': [
                {'key': '{{patient.full_name}}', 'label': 'Patient Full Name'},
                {'key': '{{patient.first_name}}', 'label': 'Patient First Name'},
                {'key': '{{patient.last_name}}', 'label': 'Patient Last Name'},
                {'key': '{{patient.date_of_birth}}', 'label': 'Date of Birth'},
                {'key': '{{patient.email}}', 'label': 'Patient Email'},
                {'key': '{{patient.phone}}', 'label': 'Patient Phone'},
                {'key': '{{patient.address}}', 'label': 'Patient Address'},
                {'key': '{{patient.patient_number}}', 'label': 'Patient Number'},
            ],
            'clinic': [
                {'key': '{{clinic.name}}', 'label': 'Clinic Name'},
                {'key': '{{clinic.address}}', 'label': 'Clinic Address'},
                {'key': '{{clinic.phone}}', 'label': 'Clinic Phone'},
                {'key': '{{clinic.email}}', 'label': 'Clinic Email'},
            ],
            'practitioner': [
                {'key': '{{practitioner.full_name}}', 'label': 'Practitioner Full Name'},
                {'key': '{{practitioner.title}}', 'label': 'Practitioner Title'},
                {'key': '{{practitioner.specialization}}', 'label': 'Specialization'},
            ],
            'case': [
                {'key': '{{case.title}}', 'label': 'Case Title'},
                {'key': '{{case.status}}', 'label': 'Case Status'},
            ],
            'date': [
                {'key': '{{today.date}}', 'label': "Today's Date (long)"},
                {'key': '{{today.date_short}}', 'label': "Today's Date (short)"},
            ],
        }
        return Response(fields)


class LetterViewSet(viewsets.ModelViewSet):
    """
    CRUD operations for generated letters.

    Permissions (client concern 12, 2026-12-29):
    - Everyone who can see a letter may read it.
    - Only its author may change, sign or delete it. A draft is open to its author without a time limit; a final letter
      (signed or sent) for the clinic's revision period (48 hours by default), and after that only while an approved
      editing request is running (24 hours). The Owner and Branch Managers cannot edit another person's letter.
    - Changing a final letter needs a reason; its original and every change are kept as versions.
    Security: Scoped to user's clinic
    """

    queryset = Letter.objects.filter(is_deleted=False).select_related(
        'patient', 'practitioner__user', 'template', 'patient_case', 'clinic', 'created_by'
    ).prefetch_related(
        Prefetch('edit_requests', queryset=RecordEditRequest.objects.select_related('requested_by', 'decided_by')),
    )
    serializer_class = LetterSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['patient', 'patient_case', 'practitioner', 'status', 'template']
    search_fields = ['subject', 'patient__first_name', 'patient__last_name']
    ordering_fields = ['created_at', 'sent_at']

    def get_permissions(self):
        """CanEditLetter for every action that changes a letter: author only (client concern 12)."""
        if self.action in ('update', 'partial_update', 'destroy', 'sign'):
            return [IsAuthenticated(), CanEditLetter()]
        return super().get_permissions()

    def get_queryset(self):
        user = self.request.user
        qs = self.queryset.filter(clinic=user.clinic)
        # Practitioners see only their own letters
        if user.is_practitioner and not user.is_owner:
            qs = qs.filter(practitioner__user=user)
        return qs

    def perform_update(self, serializer):
        """
        Save a change to a letter (client concern 12, 2026-12-29).

        ``CanEditLetter`` has already checked that the caller is the author and may edit now; the check is repeated on the
        locked row, so access that ended a moment ago cannot be used. A **final** letter (signed or sent) needs a reason
        with every change: its original is stored as version 1 before the first change, and each change is stored as a
        new version with the reason and the editor, so nothing that was issued is lost. A draft is saved without
        versions. A save that changes nothing writes nothing and needs no reason.
        """
        data = serializer.validated_data
        reason = (data.pop('amendment_reason', '') or '').strip()

        with transaction.atomic():
            letter = Letter.objects.select_for_update().get(pk=serializer.instance.pk)
            access = record_editing.require_edit_access(letter, self.request.user)

            if 'content_html' in data:
                from .services import LetterGeneratorService
                data['content_html'] = LetterGeneratorService.replace_variables(
                    data['content_html'],
                    patient=letter.patient,
                    practitioner=letter.practitioner,
                    patient_case=letter.patient_case,
                    appointment=letter.appointment,
                    letter=letter,
                )

            if not any(getattr(letter, name) != value for name, value in data.items()):
                serializer.instance = letter
                return
            if access.is_final and not reason:
                raise ValidationError({'amendment_reason': 'Please say why you are changing this final letter.'})

            if access.is_final and not letter.versions.exists():
                LetterVersion.snapshot(letter, user=letter.created_by)      # the letter as it was issued
            serializer.instance = letter
            letter = serializer.save()
            if access.is_final:
                LetterVersion.snapshot(letter, user=self.request.user, reason=reason)

        # Regenerate PDF if content or layout changed
        if any(field in serializer.validated_data for field in ['content_html', 'layout_letter_head', 'layout_remove_top_space', 'layout_date', 'layout_addressee', 'subject']):
            try:
                from .services import LetterGeneratorService
                generator = LetterGeneratorService(letter)
                generator.generate_pdf()
            except Exception as e:
                logger.error(f"Failed to regenerate PDF on letter update {letter.id}: {e}")

    @action(detail=False, methods=['post'])
    def generate(self, request):
        """
        Generates a new Letter from a template.
        Expects: template_id, patient_id, subject
        Optional: patient_case_id
        """
        template_id = request.data.get('template_id')
        patient_id = request.data.get('patient_id')
        subject = request.data.get('subject')
        patient_case_id = request.data.get('patient_case_id')
        appointment_id = request.data.get('appointment_id')

        if not all([template_id, patient_id, subject]):
            return Response({'error': 'Missing required fields'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            main_clinic = request.user.clinic.main_clinic
            branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))

            template = LetterTemplate.objects.get(id=template_id, clinic=request.user.clinic)
            patient = Patient.objects.get(id=patient_id, clinic_id__in=branch_ids)
            practitioner = getattr(request.user, 'practitioner_profile', None)
            
            # Fetch Case and Appointment. S7 (SEC-34, 2026-12-08): both must be this patient's (the patient is already
            # limited to the caller's clinic group above) and the appointment must be at one of the caller's
            # customer's clinics. An id that does not match is refused before anything is rendered or saved; before,
            # it was dropped from the letter but the raw case id was still written on the case document (LET-3).
            from apps.patients.models import PatientCase
            from apps.appointments.models import Appointment
            patient_case = appointment = None
            if patient_case_id:
                patient_case = _first_or_none(PatientCase.objects.filter(patient=patient), patient_case_id)
                if patient_case is None:
                    return Response({'patient_case_id': 'Case not found for this client.'},
                                    status=status.HTTP_400_BAD_REQUEST)
            if appointment_id:
                appointment = _first_or_none(Appointment.objects.filter(
                    patient=patient, clinic__in=user_customer_clinics(request.user)), appointment_id)
                if appointment is None:
                    return Response({'appointment_id': 'Appointment not found for this client.'},
                                    status=status.HTTP_400_BAD_REQUEST)

            # Layout Controls Injection
            layout_letter_head = request.data.get('layout_letter_head', template.layout_letter_head)
            layout_remove_top_space = request.data.get('layout_remove_top_space', template.layout_remove_top_space)
            layout_date = request.data.get('layout_date', template.layout_date)
            layout_addressee = request.data.get('layout_addressee', template.layout_addressee)
            
            clinic_profile = LetterGeneratorService.get_clinic_profile(LetterGeneratorService.letterhead_clinic(patient, request.user.clinic, appointment), request=request)
            layout_html = LetterGeneratorService.build_layout_html(
                clinic_profile, patient,
                letter_head=layout_letter_head, date=layout_date, addressee=layout_addressee,
            )

            # 1. Render content for Header, Body, Footer
            rendered_header = LetterGeneratorService.replace_variables(
                template.header_html or '',
                patient=patient,
                practitioner=practitioner,
                patient_case=patient_case,
                appointment=appointment
            )
            
            # Use provided content_html if given, otherwise render it
            custom_content = request.data.get('content_html')
            if custom_content is not None:
                rendered_content = LetterGeneratorService.replace_variables(
                    custom_content,
                    patient=patient,
                    practitioner=practitioner,
                    patient_case=patient_case,
                    appointment=appointment
                )
            else:
                rendered_content = LetterGeneratorService.replace_variables(
                    template.content_html or '',
                    patient=patient,
                    practitioner=practitioner,
                    patient_case=patient_case,
                    appointment=appointment
                )
                
            rendered_footer = LetterGeneratorService.replace_variables(
                template.footer_html or '',
                patient=patient,
                practitioner=practitioner,
                patient_case=patient_case,
                appointment=appointment
            )
            
            # Wrap content if removing top space
            wrapper_start = LetterGeneratorService.top_spacer_html(layout_remove_top_space)
            wrapper_end = ""
            
            # Optionally wrap in header/footer
            full_html = f"{wrapper_start}{layout_html}{rendered_header}{rendered_content}{rendered_footer}{wrapper_end}"
            
            # 2. Generate PDF
            pdf_bytes = LetterGeneratorService.generate_pdf(full_html)
            
            # 3. Create Letter record, its PDF and the synced case document together (S7: no letter without its
            # document if a write fails).
            with transaction.atomic():
                letter = self._create_generated_letter(
                    request, patient, patient_case, appointment, practitioner, template, subject, rendered_content,
                    layout_letter_head, layout_remove_top_space, layout_date, layout_addressee, pdf_bytes)

            return Response(self.get_serializer(letter).data, status=status.HTTP_201_CREATED)

        except LetterTemplate.DoesNotExist:
            return Response({'error': 'Template not found'}, status=status.HTTP_404_NOT_FOUND)
        except Patient.DoesNotExist:
            return Response({'error': 'Patient not found'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Letter generation error: {e}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @staticmethod
    def _create_generated_letter(request, patient, patient_case, appointment, practitioner, template, subject,
                                 rendered_content, layout_letter_head, layout_remove_top_space, layout_date,
                                 layout_addressee, pdf_bytes):
        """The letter, its PDF and the synced case document. Call inside a transaction; every reference is checked."""
        letter = Letter.objects.create(
            clinic=request.user.clinic,
            created_by=request.user,
            patient=patient,
            patient_case=patient_case,
            appointment=appointment,
            practitioner=practitioner,
            template=template,
            subject=subject,
            content_html=rendered_content,
            status='DRAFT',
            layout_letter_head=layout_letter_head,
            layout_remove_top_space=layout_remove_top_space,
            layout_date=layout_date,
            layout_addressee=layout_addressee
        )

        # Save PDF file
        file_name = f"Letter_{letter.id}_{patient.get_full_name().replace(' ', '_')}.pdf"
        letter.rendered_pdf.save(file_name, ContentFile(pdf_bytes), save=True)

        # 4. Sync to CaseDocument. S7: the checked case (this patient's), never the raw request id.
        CaseDocument.objects.create(
            patient=patient,
            patient_case=patient_case,
            clinic=request.user.clinic,
            uploaded_by=request.user,
            title=subject,
            category='LETTER',
            source_type='LETTER',
            source_id=letter.id,
            file=letter.rendered_pdf,
            file_name=file_name,
            file_size=len(pdf_bytes),
            mime_type='application/pdf'
        )
        return letter

    @action(detail=False, methods=['post'])
    def preview(self, request):
        """
        Returns the rendered content_html with dynamic variables replaced.
        """
        template_id = request.data.get('template_id')
        patient_id = request.data.get('patient_id')
        patient_case_id = request.data.get('patient_case_id')
        appointment_id = request.data.get('appointment_id')

        if not all([template_id, patient_id]):
            return Response({'error': 'Missing required fields'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            main_clinic = request.user.clinic.main_clinic
            branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))

            template = LetterTemplate.objects.get(id=template_id, clinic=request.user.clinic)
            patient = Patient.objects.get(id=patient_id, clinic_id__in=branch_ids)
            practitioner = getattr(request.user, 'practitioner_profile', None)
            
            from apps.patients.models import PatientCase
            from apps.appointments.models import Appointment
            patient_case = PatientCase.objects.filter(id=patient_case_id, patient__clinic_id__in=branch_ids).first() if patient_case_id else None
            appointment = Appointment.objects.filter(id=appointment_id, patient__clinic_id__in=branch_ids).first() if appointment_id else None

            # Layout Controls Injection
            layout_letter_head = request.data.get('layout_letter_head', template.layout_letter_head)
            layout_remove_top_space = request.data.get('layout_remove_top_space', template.layout_remove_top_space)
            layout_date = request.data.get('layout_date', template.layout_date)
            layout_addressee = request.data.get('layout_addressee', template.layout_addressee)
            
            clinic_profile = LetterGeneratorService.get_clinic_profile(LetterGeneratorService.letterhead_clinic(patient, request.user.clinic, appointment), request=request)
            layout_html = LetterGeneratorService.build_layout_html(
                clinic_profile, patient,
                letter_head=layout_letter_head, date=layout_date, addressee=layout_addressee,
            )

            # Render content for Header, Body, Footer
            rendered_header = LetterGeneratorService.replace_variables(
                template.header_html or '',
                patient=patient,
                practitioner=practitioner,
                patient_case=patient_case,
                appointment=appointment
            )
            rendered_content = LetterGeneratorService.replace_variables(
                template.content_html or '',
                patient=patient,
                practitioner=practitioner,
                patient_case=patient_case,
                appointment=appointment
            )
            rendered_footer = LetterGeneratorService.replace_variables(
                template.footer_html or '',
                patient=patient,
                practitioner=practitioner,
                patient_case=patient_case,
                appointment=appointment
            )
            
            # Wrap content if removing top space
            wrapper_start = LetterGeneratorService.top_spacer_html(layout_remove_top_space)
            wrapper_end = ""
            
            # Optionally wrap in header/footer for preview display
            full_html = f"{wrapper_start}{layout_html}{rendered_header}\n<br>\n{rendered_content}\n<br>\n{rendered_footer}{wrapper_end}"

            return Response({
                'content_html': rendered_content, 
                'full_html': full_html,
                'clinic_profile': clinic_profile,
                'layout_letter_head': layout_letter_head,
                'layout_remove_top_space': layout_remove_top_space,
                'layout_date': layout_date,
                'layout_addressee': layout_addressee
            })

        except Exception as e:
            logger.error(f"Letter preview error: {e}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'])
    def sign(self, request, pk=None):
        """
        Sign and finalize a draft letter. Only its author may (``CanEditLetter``). A letter that is already final is not
        signed again: signing again would restart its revision period. The signed state is saved as a version, so the
        letter as it was issued is kept.
        """
        from django.utils import timezone

        signature = request.data.get('signature_data', '')

        with transaction.atomic():
            letter = Letter.objects.select_for_update().get(pk=self.get_object().pk)
            if letter.status != 'DRAFT':
                return Response(
                    {'detail': 'This letter is already final.', 'code': 'already_final'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            now = timezone.now()
            letter.is_signed = True
            letter.signed_at = now
            letter.issued_at = letter.issued_at or now
            letter.status = 'FINAL'
            if signature:
                letter.signature_data = signature
            letter.save(update_fields=[
                'is_signed', 'signed_at', 'issued_at', 'status', 'signature_data',
            ])
            LetterVersion.snapshot(letter, user=request.user, reason='Signed')

        serializer = self.get_serializer(letter)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def send_email(self, request, pk=None):
        """Send letter via email with PDF attachment."""
        from django.utils import timezone
        import threading
        from django.core.mail import EmailMessage
        from django.conf import settings

        letter = self.get_object()

        # Client concern 12: sending a draft issues it, so only its author may. A letter that is already final may be
        # sent again by anyone who can see it; that does not change what it says.
        if letter.status == 'DRAFT':
            record_editing.require_edit_access(letter, request.user)

        # S7 (SEC-34, 2026-12-08): the letter is the caller's clinic's (get_object). Its patient, case, appointment,
        # practitioner and template must be the caller's customer's too; a letter written before S7 may point at
        # another customer's records. Refused before any recipient is looked up or anything is sent or saved, and
        # the answer names no record. Applies whatever the recipients, since the PDF is about that patient.
        if foreign_letter_references(letter, request.user):
            logger.warning('Letter %s not sent: it refers to records outside the caller\'s clinic group', letter.id)
            return Response(
                {'detail': 'This letter refers to records outside your clinic and cannot be sent.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Parse multipart form data
        recipients_raw = request.data.get('to', '')
        subject = request.data.get('subject', f"Clinical Letter - {letter.subject}")
        body = request.data.get('body', '')
        
        if recipients_raw:
            recipients = [e.strip() for e in recipients_raw.replace(';', ',').split(',') if e.strip()]
        else:
            recipients = [letter.patient.email] if letter.patient and letter.patient.email else []

        if not recipients:
            return Response(
                {'detail': 'No recipient email provided.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attachment_bytes = None
        if 'attachment' in request.FILES:
            attachment_bytes = request.FILES['attachment'].read()
        elif letter.rendered_pdf:
            try:
                attachment_bytes = letter.rendered_pdf.read()
            except Exception as e:
                logger.error(f"Could not read rendered_pdf for letter {letter.id}: {e}")

        def _send():
            try:
                clinic = request.user.clinic if hasattr(request.user, 'clinic') else None
                from_email = getattr(clinic, 'email', None) or settings.DEFAULT_FROM_EMAIL
                email_msg = EmailMessage(
                    subject=subject,
                    body=body,
                    from_email=from_email,
                    to=recipients,
                )
                if attachment_bytes:
                    patient_slug = letter.patient.get_full_name().replace(' ', '-').lower() if letter.patient else 'patient'
                    email_msg.attach(
                        f"clinical-letter-{patient_slug}.pdf",
                        attachment_bytes,
                        'application/pdf',
                    )
                email_msg.send(fail_silently=True)
            except Exception as e:
                logger.error(f"Failed to send email for letter {letter.id}: {e}")

        # Mark as sent, then send once that is committed (S7: nothing is sent for a save that did not happen). The
        # thread uses the recipients and PDF resolved above after the check, never ids looked up again later.
        # The first send makes the letter final and starts its revision period (``issued_at``, set once; a letter that
        # was final before this change keeps the time it was signed or last sent). Sending again moves ``sent_at`` only.
        sent_at = timezone.now()
        with transaction.atomic():
            locked = Letter.objects.select_for_update().get(pk=letter.pk)     # two sends cannot both be the first
            first_issue = locked.status == 'DRAFT'
            locked.status = 'SENT'
            locked.sent_to = recipients
            locked.issued_at = locked.issued_at or locked.signed_at or locked.sent_at or sent_at
            locked.sent_at = sent_at
            locked.save(update_fields=['status', 'sent_to', 'sent_at', 'issued_at'])
            if first_issue:
                LetterVersion.snapshot(locked, user=request.user, reason='Sent by email')
        transaction.on_commit(lambda: threading.Thread(target=_send, daemon=True).start())

        logger.info(f"Letter {letter.id} sent to {recipients}")
        return Response({'detail': f"Letter sent to {', '.join(recipients)}"})

    @action(detail=True, methods=['post'])
    def replicate(self, request, pk=None):
        """Replicate a clinical letter."""
        letter = self.get_object()

        # S7 (SEC-34): a copy keeps every reference, so a letter that points outside the caller's clinic group is
        # not copied.
        if foreign_letter_references(letter, request.user):
            return Response(
                {'detail': 'This letter refers to records outside your clinic and cannot be copied.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Deep copy
        new_letter = Letter.objects.get(pk=letter.pk)
        new_letter.pk = None
        new_letter.status = 'DRAFT'
        new_letter.is_signed = False
        new_letter.signature_data = None
        new_letter.signed_at = None
        new_letter.issued_at = None
        new_letter.sent_at = None
        new_letter.sent_to = []
        new_letter.created_by = request.user      # the copy is a new letter; its author is the person who copied it
        
        # Append ' (Copy)' to subject
        new_letter.subject = f"{new_letter.subject} (Copy)"
        
        # We don't copy the rendered_pdf as it needs to be generated afresh,
        # but wait, if it's identical initially, it should just be regenerated on next save.
        new_letter.rendered_pdf = None
        new_letter.save()

        # Regenerate PDF for the new letter using its content
        try:
            generator = LetterGeneratorService(new_letter)
            generator.generate_pdf()
        except Exception as e:
            logger.error(f"Failed to generate PDF for replicated letter {new_letter.id}: {e}")

        serializer = self.get_serializer(new_letter)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def request_editing(self, request, pk=None):
        """
        The author asks for permission to edit a final letter whose revision period has ended (client concern 12).

        POST /api/letters/letters/{id}/request_editing/
        Body: { "reason": "..." }   (required)
        """
        letter = self.get_object()
        req = record_editing.request_access(letter, request.user, request.data.get('reason'), http_request=request)
        return Response(record_editing.describe_request(req), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'])
    def versions(self, request, pk=None):
        """
        The saved states of a letter, newest first: the original as issued, then every change with its reason and editor.
        Readable by everyone who can see the letter.

        GET /api/letters/letters/{id}/versions/
        """
        letter = self.get_object()
        versions = letter.versions.select_related('created_by')
        return Response(LetterVersionSerializer(versions, many=True, context=self.get_serializer_context()).data)
