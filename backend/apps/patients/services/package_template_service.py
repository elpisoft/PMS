"""
Business logic for clinic package templates (client concern 8.A, 2026-12-26).

A template is a package the clinic defines once: a name, the services it includes with a quantity for each, a price that
stands on its own, and an optional validity period. Owner and Branch Manager keep the list (Manage > Clinical > Clinic
Packages). When staff add a Private Package Session for a patient they pick an active template, and the patient's package
keeps its own copy (see `package_service.create_package_from_template`), so changing or deactivating a template later
never reaches a package that was already given out.

The list belongs to the main clinic and is shared by all of its branches. Nothing here is reachable from online booking.
All writes happen here, inside transactions, so the views stay thin.
"""
import logging
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch
from django.db.models.functions import Lower
from rest_framework.exceptions import ValidationError

from apps.patients.models import PackageTemplate, PackageTemplateItem
from apps.patients.services import package_service

logger = logging.getLogger(__name__)

NO_CLINIC = 'Your account is not linked to a clinic.'
NAME_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 1000
PRICE_MAX = Decimal('99999999.99')   # the largest value the price column can hold
QUANTITY_MAX = 999
VALIDITY_MAX_DAYS = 3650             # ten years


def main_clinic_of(user):
    """The main clinic the signed-in user's templates belong to, or None when the account has no clinic."""
    clinic = getattr(user, 'clinic', None)
    return clinic.main_clinic if clinic is not None else None


def templates_for(user):
    """
    Every template of the user's clinic (inactive ones too), with its services loaded, and `assigned_count`: how many
    patient packages were made from it. A user without a clinic sees nothing.
    """
    main = main_clinic_of(user)
    if main is None:
        return PackageTemplate.objects.none()
    items = PackageTemplateItem.objects.select_related('service')
    return (
        PackageTemplate.objects.filter(clinic=main)
        .select_related('created_by', 'modified_by')
        .prefetch_related(Prefetch('items', queryset=items))
        .annotate(assigned_count=Count('packages', distinct=True))
        # Said out loud: a query that counts drops the model's own ordering.
        .order_by(Lower('name'), 'id')
    )


# ── Validation helpers ────────────────────────────────────────────────────────

def _clean_name(value) -> str:
    name = ' '.join(str(value or '').split())
    if not name:
        raise ValidationError({'name': 'Enter a name for the package.'})
    if len(name) > NAME_MAX_LENGTH:
        raise ValidationError({'name': f'Use {NAME_MAX_LENGTH} characters or fewer.'})
    return name


def _clean_description(value) -> str:
    text = str(value or '').strip()
    if len(text) > DESCRIPTION_MAX_LENGTH:
        raise ValidationError({'description': f'Use {DESCRIPTION_MAX_LENGTH} characters or fewer.'})
    return text


def _clean_price(value) -> Decimal:
    price = package_service._clean_price(value)   # a number that is not negative, to two decimals
    if price > PRICE_MAX:
        raise ValidationError({'price': 'That price is too large.'})
    return price


def _clean_validity(value):
    """Days the package stays usable, or None for no expiry."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ValidationError({'validity_days': 'Enter a whole number of days, or leave it empty for no expiry.'})
    if days < 1 or days > VALIDITY_MAX_DAYS:
        raise ValidationError({'validity_days': f'Use a number of days from 1 to {VALIDITY_MAX_DAYS}, or leave it empty.'})
    return days


def _clean_items(raw_items, group_ids):
    """
    {service_id: (Service, quantity)} in the order entered. A service must be an active service of this clinic, listed
    once, with a quantity of at least 1 (the same rules as a patient's package, plus an upper limit).
    """
    wanted = package_service._clean_items(raw_items, group_ids)
    for service, quantity in wanted.values():
        if quantity > QUANTITY_MAX:
            raise ValidationError({'items': f'"{service.name}": use {QUANTITY_MAX} sessions or fewer.'})
    return wanted


def _check_name_is_free(main, name, exclude_id=None):
    clash = PackageTemplate.objects.filter(clinic=main, name__iexact=name)
    if exclude_id is not None:
        clash = clash.exclude(pk=exclude_id)
    if clash.exists():
        raise ValidationError({'name': f'A clinic package named "{name}" already exists.'})


def _write_items(template, wanted):
    """Replace the template's services with `wanted`. Nothing else points at these rows: patient packages copy them."""
    template.items.all().delete()
    PackageTemplateItem.objects.bulk_create([
        PackageTemplateItem(template=template, service=service, quantity=quantity, position=position)
        for position, (service, quantity) in enumerate(wanted.values())
    ])


def unavailable_service_names(template) -> list:
    """Names of included services that can no longer be used (turned off or removed since the template was saved)."""
    return [
        item.service.name for item in template.items.all()
        if not item.service.is_active or item.service.is_deleted
    ]


# ── Create / edit ─────────────────────────────────────────────────────────────

@transaction.atomic
def create_template(user, data):
    main = main_clinic_of(user)
    if main is None:
        raise ValidationError({'detail': NO_CLINIC})
    group_ids = package_service.clinic_group_ids(user.clinic)

    name = _clean_name(data.get('name'))
    _check_name_is_free(main, name)
    wanted = _clean_items(data.get('items'), group_ids)

    try:
        with transaction.atomic():
            template = PackageTemplate.objects.create(
                clinic=main,
                name=name,
                description=_clean_description(data.get('description')),
                price=_clean_price(data.get('price')),
                validity_days=_clean_validity(data.get('validity_days')),
                is_active=bool(data.get('is_active', True)),
                created_by=user,
                modified_by=user,
            )
    except IntegrityError:
        # Two people saved the same name at the same moment.
        raise ValidationError({'name': f'A clinic package named "{name}" already exists.'})
    _write_items(template, wanted)

    logger.info('Package template #%s created by %s', template.id, user.email)
    return template


@transaction.atomic
def update_template(user, template, data):
    """
    Change any of name, description, price, validity, active and the services (`items` replaces the whole list).
    Packages already given to patients are never touched: they hold their own copy.
    """
    # Locked, so a package being made from this template right now sees either the old version or the new one, never a mix.
    template = PackageTemplate.objects.select_for_update().get(pk=template.pk)
    main = template.clinic
    group_ids = package_service.clinic_group_ids(user.clinic)

    if 'name' in data:
        name = _clean_name(data['name'])
        _check_name_is_free(main, name, exclude_id=template.pk)
        template.name = name
    if 'description' in data:
        template.description = _clean_description(data['description'])
    if 'price' in data:
        template.price = _clean_price(data['price'])
    if 'validity_days' in data:
        template.validity_days = _clean_validity(data['validity_days'])
    if 'is_active' in data:
        template.is_active = bool(data['is_active'])

    wanted = _clean_items(data['items'], group_ids) if 'items' in data else None

    template.modified_by = user
    try:
        with transaction.atomic():
            template.save()
    except IntegrityError:
        # Two people saved the same name at the same moment (the same message as when the name is taken earlier).
        raise ValidationError({'name': f'A clinic package named "{template.name}" already exists.'})
    if wanted is not None:
        _write_items(template, wanted)

    logger.info('Package template #%s updated by %s', template.id, user.email)
    return template
