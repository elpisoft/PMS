from rest_framework import serializers

from .catalogue import ALSO_KNOWN_AS, classify, most_used_rank
from .custom import can_manage
from .models import OutcomeAssessment, OutcomeDefinition


class GroupFieldsMixin(serializers.Serializer):
    """Library section, Spine sub-section and Most Used position of a measure (see catalogue.py)."""
    group = serializers.SerializerMethodField()
    group_label = serializers.SerializerMethodField()
    subgroup_label = serializers.SerializerMethodField()
    most_used_rank = serializers.SerializerMethodField()
    also_known_as = serializers.SerializerMethodField()

    @staticmethod
    def _field(obj, name):
        return obj[name] if isinstance(obj, dict) else getattr(obj, name)

    def get_group(self, obj):
        return classify(self._field(obj, 'category'))['group']

    def get_group_label(self, obj):
        return classify(self._field(obj, 'category'))['group_label']

    def get_subgroup_label(self, obj):
        return classify(self._field(obj, 'category'))['subgroup_label']

    def get_most_used_rank(self, obj):
        return most_used_rank(self._field(obj, 'code'))

    def get_also_known_as(self, obj):
        return ALSO_KNOWN_AS.get(self._field(obj, 'code'), '')


class OutcomeDefinitionSerializer(GroupFieldsMixin, serializers.ModelSerializer):
    is_custom = serializers.SerializerMethodField()
    can_manage = serializers.SerializerMethodField()

    def get_is_custom(self, obj):
        return obj.clinic_id is not None

    def get_can_manage(self, obj):
        """Whether the requesting user may change or delete it (custom measures only)."""
        request = self.context.get('request')
        return bool(request and can_manage(request.user, obj))

    class Meta:
        model = OutcomeDefinition
        fields = [
            'id', 'code', 'version', 'name', 'abbreviation', 'category', 'group', 'group_label', 'subgroup_label',
            'most_used_rank', 'also_known_as', 'language', 'licence_category', 'definition', 'is_custom', 'can_manage',
        ]


class LibraryEntrySerializer(GroupFieldsMixin, serializers.Serializer):
    """
    A library row: a built measure with this clinic's on/off state, or an approved measure not built yet
    (`id` null). Items are not included.
    """
    id = serializers.IntegerField(allow_null=True)
    code = serializers.CharField()
    version = serializers.CharField()
    name = serializers.CharField()
    abbreviation = serializers.CharField()
    category = serializers.CharField()
    description = serializers.CharField()
    licence_category = serializers.CharField()
    enabled = serializers.BooleanField()
    pinned_version = serializers.CharField()
    availability = serializers.CharField()
    availability_note = serializers.CharField()
    question_count = serializers.IntegerField(allow_null=True)
    score_range = serializers.ListField(allow_null=True)
    is_custom = serializers.BooleanField()


class OutcomeAssessmentSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source='definition.code', read_only=True)
    version = serializers.CharField(source='definition.version', read_only=True)
    measure_name = serializers.CharField(source='definition.name', read_only=True)
    abbreviation = serializers.CharField(source='definition.abbreviation', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    voided_by_name = serializers.SerializerMethodField()

    class Meta:
        model = OutcomeAssessment
        fields = [
            'id', 'patient', 'patient_case', 'appointment', 'practitioner', 'definition',
            'code', 'version', 'measure_name', 'abbreviation',
            'assessed_on', 'scores', 'status', 'void_reason', 'completed_at', 'created_by_name',
            'voided_at', 'voided_by_name',
        ]

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() if obj.created_by else ''

    def get_voided_by_name(self, obj):
        return obj.voided_by.get_full_name() if obj.voided_by else ''


class OutcomeAssessmentDetailSerializer(OutcomeAssessmentSerializer):
    answers = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()
    scoring_snapshot = serializers.JSONField(read_only=True)

    class Meta(OutcomeAssessmentSerializer.Meta):
        fields = OutcomeAssessmentSerializer.Meta.fields + ['answers', 'items', 'scoring_snapshot']

    def get_answers(self, obj):
        return obj.answers

    def get_items(self, obj):
        """The questions exactly as asked at the time (from the version used, not the latest)."""
        return obj.definition.definition['items']


class AssessmentCreateSerializer(serializers.Serializer):
    patient = serializers.IntegerField()
    definition = serializers.IntegerField()
    answers = serializers.DictField()
    assessed_on = serializers.DateField(required=False)
    patient_case = serializers.IntegerField(required=False, allow_null=True)
    appointment = serializers.IntegerField(required=False, allow_null=True)
    # The recording user's own password, checked before anything is saved.
    password = serializers.CharField(write_only=True, trim_whitespace=False)
