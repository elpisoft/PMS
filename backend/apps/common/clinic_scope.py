"""Clinic scope for clinic-owned records (R-27, 2026-12-06).

Malasakit is multi-tenant: each customer is one clinic family (a main clinic and its branches). Records of one
family must never reach another.

- ``record_clinic_scope(user)``: the clinics whose records the user may see and write on the endpoints that use it.
  Owners get their whole clinic family (``User.get_managed_branches()``: the main clinic and its active branches,
  the same set appointments and billing use). Every other role keeps its own clinic only, the rule these endpoints
  already applied to non-Owners.
- ``user_clinic_family(user)``: the user's whole clinic family whatever the role. Used to keep references
  (patients of a note, appointments, practitioners, users) inside one customer.
- ``user_customer_clinics(user)`` (R-30, 2026-12-08): every clinic of the user's customer, the main clinic and
  all its branches *including inactive or deleted ones*. It is the boundary for the ids a write may reference
  (Diary, clients, cases). ``user_clinic_family`` drops inactive branches, which is right for what a user sees but
  would make an edit fail when it re-sends an existing reference to a practitioner, patient or user of a branch
  that was later deactivated. The customer boundary is the main clinic, not the active flag. Branch rules inside a
  family are separate and unchanged (``apps.accounts.utils.rbac``).

All return lazy ``Clinic`` querysets, so they run as a subquery inside ``__in`` filters (no extra round trip).
The ``customer_*`` helpers below build on ``user_customer_clinics`` for the related fields of write serializers.
"""
from django.db.models import Q


def _no_clinics():
    from apps.clinics.models import Clinic
    return Clinic.objects.none()


def record_clinic_scope(user):
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'clinic_id', None):
        return _no_clinics()
    if user.is_owner:
        return user.get_managed_branches()
    from apps.clinics.models import Clinic
    return Clinic.objects.filter(pk=user.clinic_id)


def user_clinic_family(user):
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'clinic_id', None):
        return _no_clinics()
    return user.clinic.main_clinic.get_all_branches()


def user_customer_clinics(user):
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'clinic_id', None):
        return _no_clinics()
    from apps.clinics.models import Clinic
    root_id = user.clinic.main_clinic.pk
    return Clinic.objects.filter(Q(pk=root_id) | Q(parent_clinic_id=root_id))


# Related-object scopes for write serializers (R-30). Each takes the request user and returns a lazy queryset.

def customer_patients(user):
    from apps.patients.models import Patient
    return Patient.objects.filter(clinic__in=user_customer_clinics(user))


def customer_cases(user):
    from apps.patients.models import PatientCase
    return PatientCase.objects.filter(patient__clinic__in=user_customer_clinics(user))


def customer_practitioners(user):
    from apps.clinics.models import Practitioner
    return Practitioner.objects.filter(clinic__in=user_customer_clinics(user))


def customer_services(user):
    from apps.clinics.services.models import Service
    return Service.objects.filter(clinic__in=user_customer_clinics(user))


def customer_locations(user):
    from apps.clinics.models import Location
    return Location.objects.filter(clinic__in=user_customer_clinics(user))


def customer_users(user):
    from apps.accounts.models import User
    return User.objects.filter(clinic__in=user_customer_clinics(user))


def customer_appointments(user):
    from apps.appointments.models import Appointment
    return Appointment.objects.filter(clinic__in=user_customer_clinics(user))


# Billing and template clinical notes (S5 / SEC-33, S6 / SEC-35, 2026-12-08). Same customer boundary as above.

def customer_invoices(user):
    from apps.billing.models import Invoice
    return Invoice.objects.filter(clinic__in=user_customer_clinics(user))


def customer_invoice_batches(user):
    from apps.billing.models import InvoiceBatch
    return InvoiceBatch.objects.filter(clinic__in=user_customer_clinics(user))


def customer_clinical_templates(user):
    """The customer's own note templates plus the shared system templates (which every clinic may use)."""
    from apps.clinical_templates.models import ClinicalTemplate
    return ClinicalTemplate.objects.filter(Q(is_system_template=True) | Q(clinic__in=user_customer_clinics(user)))


def customer_private_clinical_templates(user):
    """The customer's own note templates only (no system templates): what a template may name as its parent."""
    from apps.clinical_templates.models import ClinicalTemplate
    return ClinicalTemplate.objects.filter(clinic__in=user_customer_clinics(user), is_system_template=False)


def customer_letter_templates(user):
    """The customer's own letter templates (S7 / SEC-34, 2026-12-08). Letter templates have no shared system set."""
    from apps.letters.models import LetterTemplate
    return LetterTemplate.objects.filter(clinic__in=user_customer_clinics(user))


def foreign_letter_references(letter, user):
    """Names of the letter's references that lie outside ``user``'s customer (S7). Empty when all are the caller's.

    For actions on a stored letter (email, replicate): a row written before S7 may still point at another customer's
    patient, case, appointment, practitioner or template."""
    scopes = (('patient', customer_patients), ('patient_case', customer_cases),
              ('appointment', customer_appointments), ('practitioner', customer_practitioners),
              ('template', customer_letter_templates))
    return [name for name, scope in scopes
            if getattr(letter, f'{name}_id', None) and not scope(user).filter(pk=getattr(letter, f'{name}_id')).exists()]


def clinic_customer_clinics(clinic):
    """Every clinic of ``clinic``'s customer (main clinic and all branches, inactive ones included).

    For code that has a record but no request user, such as a serializer field computed for a stored invoice."""
    if clinic is None:
        return _no_clinics()
    from apps.clinics.models import Clinic
    root_id = clinic.main_clinic.pk
    return Clinic.objects.filter(Q(pk=root_id) | Q(parent_clinic_id=root_id))


def limit_related_fields(serializer, scopes):
    """Restrict writable related fields of ``serializer`` to the request user's scope.

    ``scopes`` maps a field name to a function ``user -> queryset``. An id outside the scope is then rejected by the
    field itself with the same "does not exist" error as an unknown id, during validation and so before anything is
    saved (no row, no file). Without a request every writable related field accepts nothing.
    A ``many=True`` field is limited through its child relation (R-30), since the list field itself has no queryset.
    """
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    for name, scope in scopes.items():
        field = serializer.fields.get(name)
        if field is None or field.read_only:
            continue
        target = getattr(field, 'child_relation', None) or field
        target.queryset = scope(user)
