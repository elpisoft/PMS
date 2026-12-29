from rest_framework import serializers
from apps.clinics import disciplines
from apps.clinics.models import Practitioner
from .models import Service


class ServiceSerializer(serializers.ModelSerializer):
    image_url   = serializers.SerializerMethodField()
    clinic_name = serializers.CharField(source='clinic.name', read_only=True)

    # Human-readable label for the discipline value
    discipline_label = serializers.SerializerMethodField()

    # Legacy field — kept for appointment backward-compat; not writable via API
    assigned_practitioners = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Practitioner.objects.filter(is_deleted=False),
        required=False,
    )

    class Meta:
        model  = Service
        fields = [
            'id', 'clinic', 'clinic_name',
            'name', 'description', 'duration_minutes',
            'price', 'image', 'image_url', 'color_hex',
            'discipline', 'discipline_label',
            'sort_order', 'is_active', 'show_in_portal',
            'is_package', 'session_allocation',
            'assigned_practitioners',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'clinic', 'clinic_name', 'image_url',
            'discipline_label', 'created_at', 'updated_at',
        ]

    def get_image_url(self, obj) -> str | None:
        request = self.context.get('request')
        if obj.image and request:
            return request.build_absolute_uri(obj.image.url)
        return None

    def get_discipline_label(self, obj) -> str:
        """The name of the discipline: a built-in one's fixed name, or the name the clinic gave its own."""
        # One lookup per clinic for the whole list, not one per service.
        names = self.context.setdefault('_discipline_labels', {})
        if obj.clinic_id not in names:
            names[obj.clinic_id] = disciplines.labels_for(obj.clinic)
        return disciplines.label_for(obj.discipline, labels=names[obj.clinic_id])

    def validate_name(self, value):
        """Name must be unique per clinic — exclude current instance on update."""
        request = self.context.get('request')
        qs = Service.objects.filter(
            clinic=request.user.clinic,
            name__iexact=value,
            is_deleted=False,
        )
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                "A service with this name already exists in your clinic."
            )
        return value

    def validate_discipline(self, value):
        """A built-in discipline, or one this clinic added and has not hidden. The service's own current value always
        stays valid, so saving an unrelated change never fails because its discipline was hidden since."""
        request = self.context.get('request')
        clinic = getattr(getattr(request, 'user', None), 'clinic', None)
        current = self.instance.discipline if self.instance is not None else ''
        value = (value or '').strip()
        if not disciplines.is_allowed(value, clinic, current=current):
            raise serializers.ValidationError(disciplines.UNKNOWN_DISCIPLINE)
        return value

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price must be a positive number.")
        return value

    def validate_duration_minutes(self, value):
        if value <= 0:
            raise serializers.ValidationError("Duration must be greater than 0 minutes.")
        return value

    def validate_color_hex(self, value):
        import re
        if not re.match(r'^#[0-9A-Fa-f]{6}$', value):
            raise serializers.ValidationError("Enter a valid hex color e.g. #0D9488")
        return value

    def validate(self, attrs):
        # Prevent creation of new package services
        if self.instance is None:
            # The Manage form always sends one; a direct API call that left it out used to be given Occupational Therapy.
            if not attrs.get('discipline'):
                raise serializers.ValidationError({'discipline': 'Select the discipline this service is assigned to.'})
            if attrs.get('is_package'):
                raise serializers.ValidationError({
                    'is_package': 'Creating package services is no longer supported. Pre-Approved Sessions must be configured at the Case level.'
                })
            attrs['is_package'] = False
            attrs['session_allocation'] = None
        else:
            # Prevent converting an existing non-package service into a package
            if attrs.get('is_package') and not getattr(self.instance, 'is_package', False):
                raise serializers.ValidationError({
                    'is_package': 'Converting an existing service into a package is not supported. Pre-Approved Sessions must be configured at the Case level.'
                })
            # Preserve legacy package validation for existing package services if updated
            if getattr(self.instance, 'is_package', False) and attrs.get('is_package', True):
                session_allocation = attrs.get('session_allocation', self.instance.session_allocation)
                if not session_allocation or session_allocation < 1:
                    raise serializers.ValidationError({
                        'session_allocation': 'Session allocation must be at least 1 for a package service.'
                    })

        return attrs