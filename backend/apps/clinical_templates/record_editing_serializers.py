"""Serializers for editing requests and the revision-period setting (client concern 12, 2026-12-29)."""
from django.utils import timezone
from rest_framework import serializers

from .models import RecordEditingSettings, RecordEditRequest
from . import record_editing


class RecordEditRequestSerializer(serializers.ModelSerializer):
    """One request, with enough about its note or letter for a list to be read without opening anything."""

    kind = serializers.CharField(read_only=True)
    record_id = serializers.SerializerMethodField()
    record_label = serializers.SerializerMethodField()
    patient = serializers.SerializerMethodField()
    patient_name = serializers.SerializerMethodField()
    case_id = serializers.SerializerMethodField()
    clinic_name = serializers.CharField(source='clinic.name', read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    effective_status = serializers.SerializerMethodField()
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = RecordEditRequest
        fields = [
            'id', 'kind', 'record_id', 'record_label', 'patient', 'patient_name', 'case_id',
            'clinic', 'clinic_name',
            'requested_by', 'requested_by_name', 'reason', 'created_at',
            'status', 'effective_status', 'decided_by', 'decided_by_name', 'decided_at', 'decision_note',
            'expires_at', 'self_approved', 'can_decide',
        ]
        read_only_fields = fields

    def _now(self):
        return self.context.setdefault('_now', timezone.now())

    def get_record_id(self, obj):
        return obj.clinical_note_id or obj.letter_id

    def get_record_label(self, obj):
        if obj.clinical_note_id:
            note = obj.clinical_note
            template = note.template.name if note.template_id else 'Clinical note'
            return f'{template}, {note.date:%b} {note.date.day}, {note.date.year}'
        return obj.letter.subject

    def get_patient(self, obj):
        return obj.record.patient_id

    def get_patient_name(self, obj):
        return obj.record.patient.get_full_name()

    def get_case_id(self, obj):
        return getattr(obj.record, 'patient_case_id', None)

    def get_requested_by_name(self, obj):
        return obj.requested_by.get_full_name() if obj.requested_by_id else None

    def get_decided_by_name(self, obj):
        return obj.decided_by.get_full_name() if obj.decided_by_id else None

    def get_effective_status(self, obj):
        return obj.effective_status(self._now())

    def get_can_decide(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(user is not None and user.is_authenticated and record_editing.can_decide(user, obj))


class RecordEditingSettingsSerializer(serializers.Serializer):
    """The revision period, plus the fixed numbers the setting page explains."""

    revision_period_hours = serializers.IntegerField(
        min_value=0, max_value=RecordEditingSettings.MAX_REVISION_HOURS,
        error_messages={
            'min_value': 'The revision period cannot be negative.',
            'max_value': f'The revision period can be at most {RecordEditingSettings.MAX_REVISION_HOURS} hours (30 days).',
            'invalid': 'Enter a whole number of hours.',
        },
    )
