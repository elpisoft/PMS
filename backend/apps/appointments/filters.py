import django_filters
from django.db.models import Q
from apps.common.clinic_scope import customer_appointments, customer_locations, customer_practitioners
from .models import Appointment, AppointmentReminder, PractitionerSchedule


class AppointmentFilter(django_filters.FilterSet):
    # Date range
    date        = django_filters.DateFilter(field_name='date')
    date_from   = django_filters.DateFilter(field_name='date', lookup_expr='gte')
    date_to     = django_filters.DateFilter(field_name='date', lookup_expr='lte')

    # Clinic / branch
    clinic      = django_filters.NumberFilter(field_name='clinic__id')

    # Practitioner
    practitioner = django_filters.NumberFilter(field_name='practitioner__id')

    # Status
    status      = django_filters.MultipleChoiceFilter(
        choices=[
            ('SCHEDULED',   'Scheduled'),
            ('CONFIRMED',   'Confirmed'),
            ('CHECKED_IN',  'Checked In'),
            ('IN_PROGRESS', 'In Progress'),
            ('COMPLETED',   'Completed'),
            ('CANCELLED',   'Cancelled'),
            ('NO_SHOW',     'No Show'),
            ('ARRIVED',     'Arrived'),
            ('DNA',         'Did Not Arrive'),
        ]
    )

    # Arrival status
    arrival_status = django_filters.MultipleChoiceFilter(
        choices=[
            ('NO_STATUS', 'No Status'),
            ('ARRIVED',   'Arrived'),
            ('DNA',       'Did Not Arrive'),
        ]
    )

    # Search patient name
    patient_name = django_filters.CharFilter(method='filter_patient_name')

    def filter_patient_name(self, queryset, name, value):
        return queryset.filter(
            Q(patient__first_name__icontains=value) |
            Q(patient__last_name__icontains=value)
        )

    class Meta:
        model   = Appointment
        fields  = [
            'date', 'date_from', 'date_to',
            'clinic', 'practitioner', 'status', 'arrival_status',
            'patient_name',
        ]


# S2 / SEC-32 (2026-12-08): the id filters of the read-only schedule and reminder endpoints only accept ids of the
# caller's customer. An id of another customer gets the same 400 ("Select a valid choice") as an id that does not
# exist, so the filters cannot be used to probe which ids exist elsewhere.

def _for_request(helper):
    """django-filter calls a callable queryset with the request."""
    return lambda request: helper(getattr(request, 'user', None))


class PractitionerScheduleFilter(django_filters.FilterSet):
    practitioner = django_filters.ModelChoiceFilter(queryset=_for_request(customer_practitioners))
    location     = django_filters.ModelChoiceFilter(queryset=_for_request(customer_locations))

    class Meta:
        model  = PractitionerSchedule
        fields = ['practitioner', 'location', 'weekday', 'is_available']


class AppointmentReminderFilter(django_filters.FilterSet):
    appointment = django_filters.ModelChoiceFilter(queryset=_for_request(customer_appointments))

    class Meta:
        model  = AppointmentReminder
        fields = ['appointment', 'reminder_type', 'is_successful']
