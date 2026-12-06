from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db.models import Q
from apps.common.permissions import HasFeaturePermission
from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
import django_filters
from apps.common.clinic_scope import record_clinic_scope
from .serializers import (
    ClinicalNoteSerializer, NoteTemplateSerializer,
    OutcomeMeasureSerializer, AttachmentSerializer,
    CaseDocumentSerializer
)
from .models import ClinicalNote, NoteTemplate, OutcomeMeasure, Attachment, CaseDocument


class ClinicalNoteFilter(django_filters.FilterSet):
    # R-27: `?appointment=<id>` was silently ignored (not a filter field). A number filter on the id: it only
    # narrows the already scoped queryset, so a foreign or unknown id simply returns no notes (no existence oracle),
    # and a non-numeric value is a 400 like any other bad filter value.
    appointment = django_filters.NumberFilter(field_name='appointment_id')

    class Meta:
        model = ClinicalNote
        fields = ['patient', 'practitioner', 'clinic', 'note_type', 'date', 'is_signed']


class ClinicalNoteViewSet(viewsets.ModelViewSet):
    """CRUD operations for clinical notes"""

    queryset = ClinicalNote.objects.filter(is_deleted=False).select_related(
        'patient', 'practitioner__user', 'appointment', 'clinic'
    )
    serializer_class = ClinicalNoteSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ClinicalNoteFilter
    search_fields = ['patient__first_name', 'patient__last_name', 'subjective', 'assessment']
    ordering_fields = ['date', 'created_at']

    def get_queryset(self):
        # R-27: Owners see their own clinic family only (main clinic + branches), never another customer's notes.
        # Superseded (2026-12-06): Owners received every clinic's notes. Other roles: own clinic, unchanged.
        return self.queryset.filter(clinic__in=record_clinic_scope(self.request.user))
    
    @action(detail=True, methods=['post'])
    def sign(self, request, pk=None):
        """Sign a clinical note"""
        note = self.get_object()
        if note.practitioner.user != request.user and not request.user.is_owner:
            return Response(
                {'error': 'Only the practitioner can sign this note'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        note.is_signed = True
        note.signed_at = timezone.now()
        note.save()
        return Response({'status': 'note signed'})


class NoteTemplateViewSet(viewsets.ModelViewSet):
    """CRUD operations for note templates"""
    
    queryset = NoteTemplate.objects.all().select_related('clinic', 'created_by')
    serializer_class = NoteTemplateSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['clinic', 'note_type', 'is_active']
    search_fields = ['name', 'description']
    
    def get_queryset(self):
        # Owners are limited to their own clinic like everyone else.
        return self.queryset.filter(clinic=self.request.user.clinic)


class OutcomeMeasureViewSet(viewsets.ModelViewSet):
    """CRUD operations for outcome measures"""

    queryset = OutcomeMeasure.objects.all().select_related('patient', 'practitioner__user')
    serializer_class = OutcomeMeasureSerializer
    permission_classes = [IsAuthenticated, HasFeaturePermission]
    rbac_feature = 'outcome_measures'
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['patient', 'practitioner', 'measure_name', 'date']
    ordering_fields = ['date', 'score']

    def get_queryset(self):
        # Only patients of the user's own clinic (or one of its branches), Owners included.
        clinic = self.request.user.clinic
        return self.queryset.filter(Q(patient__clinic=clinic) | Q(patient__clinic__parent_clinic=clinic))

    @action(detail=False, methods=['get'])
    def trends(self, request):
        """Get outcome measure trends for a patient"""
        patient_id = request.query_params.get('patient')
        measure_name = request.query_params.get('measure_name')
        
        if not patient_id or not measure_name:
            return Response(
                {'error': 'patient and measure_name parameters are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        measures = self.get_queryset().filter(
            patient_id=patient_id,
            measure_name=measure_name
        ).order_by('date')
        
        serializer = self.get_serializer(measures, many=True)
        return Response(serializer.data)


class AttachmentViewSet(viewsets.ModelViewSet):
    """CRUD operations for clinical attachments"""
    
    queryset = Attachment.objects.filter(is_deleted=False).select_related(
        'patient', 'clinical_note', 'uploaded_by'
    )
    serializer_class = AttachmentSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['patient', 'clinical_note', 'file_type']
    
    def get_queryset(self):
        # R-27: Owners see attachments of patients in their own clinic family only; other roles keep their own
        # clinic. Superseded (2026-12-06): Owners received every clinic's attachments.
        return self.queryset.filter(patient__clinic__in=record_clinic_scope(self.request.user))
    
    def perform_create(self, serializer):
        # Set file size and uploaded_by
        file = self.request.FILES.get('file')
        serializer.save(
            uploaded_by=self.request.user,
            file_size=file.size if file else 0
        )


class CaseDocumentViewSet(viewsets.ModelViewSet):
    """
    CRUD operations for CaseDocuments (letters, clinical notes, uploads).
    """

    queryset = CaseDocument.objects.filter(is_deleted=False).select_related(
        'patient', 'patient_case', 'clinic', 'uploaded_by'
    )
    serializer_class = CaseDocumentSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['patient', 'patient_case', 'category', 'source_type']
    search_fields = ['title', 'description', 'file_name']
    ordering_fields = ['created_at', 'category']

    def get_queryset(self):
        user = self.request.user
        qs = self.queryset.filter(clinic=user.clinic)
        return qs