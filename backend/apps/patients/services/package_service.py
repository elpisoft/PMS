"""
Business logic for Private Package Sessions (create / edit / assign).

All writes happen here, inside transactions, so views stay thin and the rules
(who owns the package, what may be edited, what is recorded in the audit log)
live in one place. See docs/development/features/private-package-sessions.md.
"""
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.utils.rbac import get_assigned_branch_ids
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, InvoiceItem, Payment
from apps.clinics.models import Clinic
from apps.clinics.services.models import Service
from apps.patients.models import (
    NO_SHOW_STATUSES,
    ClinicPackageSettings,
    PackageTemplate,
    Patient,
    PrivatePackageSession,
    PrivatePackageSessionAuditLog,
    PrivatePackageSessionItem,
    PrivatePackageSessionUsage,
    _counted_usages,
)
from apps.patients.services import package_payment_rules as payment_rules
from apps.patients.services.package_session_rules import (
    USED,
    appointment_snapshot,
    no_show_counts,
    session_state,
    write_session_log,
)

logger = logging.getLogger(__name__)

INVOICE_LINE_PREFIX = 'Package: '


# ── Scoping ───────────────────────────────────────────────────────────────────

def clinic_group_ids(clinic) -> list:
    """IDs of the main clinic and all its branches (same scope Cases use)."""
    if not clinic:
        return []
    return list(clinic.main_clinic.get_all_branches().values_list('id', flat=True))


def visible_branch_ids(user):
    """
    Which patients' packages a user may see, expressed as home-branch ids.
    Mirrors PatientViewSet.get_queryset: admins see the whole clinic group (None);
    managers see their managed branches; everyone else sees their assigned branches
    (branch accesses, else their own branch). A package is visible exactly when its
    patient is.
    """
    if user.is_owner:
        return None
    if user.is_branch_manager:
        return list(user.get_managed_branches().values_list('id', flat=True))
    ids = get_assigned_branch_ids(user)
    if not ids and user.clinic_branch_id:
        ids = [user.clinic_branch_id]
    return ids


def with_balances(queryset):
    """
    Prefetch items with their session counts annotated, so list screens do not run one query per item. The rules match
    `_counted_usages` and `_completed_usages` in models.py:
      * `used_count` (held): the appointment exists, is not soft-deleted, is not cancelled, and is not a no-show that
        the clinic gave back. It is the sessions Completed plus the sessions booked and still waiting.
      * `completed_count`: of those, the appointments marked Completed, plus the no-shows the clinic counts.
    """
    from django.db.models import DecimalField, Prefetch, Sum, Value
    from django.db.models.functions import Coalesce

    counted = (
        Q(usages__appointment__isnull=False)
        & Q(usages__appointment__is_deleted=False)
        & ~Q(usages__appointment__status='CANCELLED')
        & ~(Q(usages__appointment__status__in=NO_SHOW_STATUSES) & Q(usages__no_show_counted=False))
    )
    completed = counted & Q(usages__appointment__status__in=('COMPLETED', *NO_SHOW_STATUSES))
    # An explicit order, because Django drops a model's Meta.ordering from any query that groups (these counts do), which left
    # the order of a package's services, and of the package list below, to whatever the database returned. A package's
    # services read in the order they were entered, and the newest package comes first.
    items = PrivatePackageSessionItem.objects.select_related('service').annotate(
        used_count=Count('usages', filter=counted),
        completed_count=Count('usages', filter=completed),
    ).order_by('id')
    # Client concern 8.E: the refund rows (negative payments) of the package invoice, summed here so a list of packages
    # does not run one query per package. Zero when there are none.
    refunded_total = Coalesce(
        Sum('invoice__payments__amount', filter=Q(invoice__payments__amount__lt=0)),
        Value(Decimal('0.00')), output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    return queryset.select_related(
        'patient', 'clinic', 'invoice', 'source_template', 'created_by', 'modified_by',
    ).annotate(refunded_total=refunded_total).order_by('-created_at', '-id').prefetch_related(Prefetch('items', queryset=items))


# ── Validation helpers ────────────────────────────────────────────────────────

def _clean_title(value) -> str:
    title = (value or '').strip()
    if not title:
        raise ValidationError({'title': 'A title is required.'})
    if len(title) > 200:
        raise ValidationError({'title': 'The title must be 200 characters or fewer.'})
    return title


def _clean_price(value) -> Decimal:
    try:
        price = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({'price': 'Enter a valid price.'})
    if not price.is_finite() or price < 0:
        raise ValidationError({'price': 'The price cannot be negative.'})
    return price.quantize(Decimal('0.01'))


def _clean_items(raw_items, group_ids, keep_service_ids=()) -> dict:
    """
    Return {service_id: (Service, quantity)} after validating the payload. A service may be used only while it is on and
    belongs to this clinic, except the ones in `keep_service_ids` (the services a package already holds), which stay
    valid after they are turned off so that the rest of the package can still be adjusted.
    """
    if not raw_items:
        raise ValidationError({'items': 'Add at least one service.'})

    wanted = {}
    for row in raw_items:
        try:
            service_id = int(row.get('service'))
            quantity = int(row.get('quantity'))
        except (TypeError, ValueError, AttributeError):
            raise ValidationError({'items': 'Each service needs a valid service and quantity.'})
        if quantity < 1:
            raise ValidationError({'items': 'Each quantity must be at least 1.'})
        if service_id in wanted:
            raise ValidationError({'items': 'A service can only be listed once; increase its quantity instead.'})
        wanted[service_id] = quantity

    services = {
        s.id: s for s in Service.objects.filter(
            Q(is_active=True, is_deleted=False) | Q(id__in=list(keep_service_ids)),
            id__in=wanted.keys(), clinic_id__in=group_ids,
        )
    }
    missing = set(wanted) - set(services)
    if missing:
        raise ValidationError({'items': 'One or more services are not available at this clinic.'})
    return {sid: (services[sid], qty) for sid, qty in wanted.items()}


def _pretty_date(value) -> str:
    """'Dec 5, 2026', with no zero-padded day."""
    return f'{value.strftime("%b")} {value.day}, {value.year}'


def _log(package, user, action, changes=None, reason='', appointment=None):
    return PrivatePackageSessionAuditLog.objects.create(
        package=package, user=user, action=action,
        changes=changes or {}, reason=reason, appointment=appointment,
    )


def _invoice_has_payments(invoice) -> bool:
    return invoice.amount_paid > 0 or Payment.objects.filter(invoice=invoice).exists()


# ── Invoice ───────────────────────────────────────────────────────────────────

def _create_package_invoice(package, user, ip_address=None):
    """
    One invoice at the package price, created through the existing Invoice /
    InvoiceItem code and versioning. No invoice is created for a free (0) package.
    """
    if package.price <= 0:
        return None

    invoice = Invoice.objects.create(
        clinic=package.clinic,
        patient=package.patient,
        appointment=None,
        patient_case=None,
        invoice_date=timezone.localdate(),
        created_by=user,
        status='DRAFT',
    )
    InvoiceItem.objects.create(
        invoice=invoice,
        description=f'{INVOICE_LINE_PREFIX}{package.title}',
        quantity=1,
        unit_price=package.price,
    )
    invoice.update_totals()
    invoice.refresh_from_db()
    invoice.create_version_snapshot(
        user=user,
        change_summary={'created': f'Private Package Session invoice created for package #{package.id}.'},
        ip_address=ip_address,
    )
    package.invoice = invoice
    package.save(update_fields=['invoice', 'updated_at'])
    return invoice


def _sync_package_invoice(package, user, old_title, old_price, ip_address=None):
    """
    Keep the package invoice in step with the package, without silently changing
    an invoice that already has payments.
    """
    invoice = package.invoice
    price_changed = package.price != old_price
    title_changed = package.title != old_title

    if invoice is None or invoice.is_deleted:
        if price_changed and package.price > 0 and invoice is None:
            _create_package_invoice(package, user, ip_address)
        return

    if not (price_changed or title_changed):
        return

    if _invoice_has_payments(invoice):
        if price_changed:
            raise ValidationError({
                'price': 'This package invoice already has payments. Adjust the amount through the invoice instead.',
            })
        return  # title only: leave a paid invoice untouched

    line = invoice.items.filter(description__startswith=INVOICE_LINE_PREFIX).first()
    if line is None:
        return
    line.description = f'{INVOICE_LINE_PREFIX}{package.title}'
    line.unit_price = package.price
    line.save()
    invoice.update_totals()
    invoice.refresh_from_db()
    invoice.create_version_snapshot(
        user=user,
        change_summary={'package_updated': f'Package #{package.id} was edited.'},
        ip_address=ip_address,
    )


# ── Create ────────────────────────────────────────────────────────────────────

@transaction.atomic
def create_package(user, patient_id, title, price, notes, raw_items, ip_address=None,
                   template=None, expires_on=None):
    """
    Create a package with exactly the title, price and services given. `template` and `expires_on` are set only by
    `create_package_from_template`: they record where the package came from and the last day it can be used.
    """
    clinic = user.clinic
    group_ids = clinic_group_ids(clinic)
    if not group_ids:
        raise ValidationError({'detail': 'Your account has no clinic assigned.'})

    patients = Patient.objects.filter(
        id=patient_id, clinic_id__in=group_ids, is_deleted=False,
        is_archived=False, is_merged=False,
    )
    branches = visible_branch_ids(user)
    if branches is not None:
        patients = patients.filter(home_branch_id__in=branches)
    patient = patients.first()
    if patient is None:
        raise ValidationError({'patient': 'Patient not found.'})

    title = _clean_title(title)
    price = _clean_price(price)
    wanted = _clean_items(raw_items, group_ids)

    package = PrivatePackageSession.objects.create(
        patient=patient, clinic=clinic, title=title, price=price,
        notes=(notes or '').strip(), status='ACTIVE',
        source_template=template, expires_on=expires_on,
        created_by=user, modified_by=user,
    )
    PrivatePackageSessionItem.objects.bulk_create([
        PrivatePackageSessionItem(package=package, service=service, quantity=qty)
        for service, qty in wanted.values()
    ])

    created = {
        'title': title,
        'price': str(price),
        'items': [{'service': s.name, 'quantity': q} for s, q in wanted.values()],
    }
    if template is not None:
        created['clinic_package'] = {'id': template.id, 'name': template.name}
    if expires_on is not None:
        created['expires_on'] = expires_on.isoformat()
    _log(package, user, 'CREATED', changes=created)
    _create_package_invoice(package, user, ip_address)

    logger.info('Private package #%s created for patient #%s by %s', package.id, patient.id, user.email)
    return package


@transaction.atomic
def create_package_from_template(user, patient_id, template_id, notes='', ip_address=None):
    """
    Add a package for a patient from one of the clinic's active package templates (client concern 8.A).

    The server builds the package from the template, so nothing the browser sends can change its name, price or
    services. The package keeps its own copy: changing or deactivating the template later never reaches it. The
    validity period, if the template has one, is counted from today and gives the last day a session can be used.
    """
    clinic = user.clinic
    if not clinic_group_ids(clinic):
        raise ValidationError({'detail': 'Your account has no clinic assigned.'})
    try:
        template_id = int(template_id)
    except (TypeError, ValueError):
        raise ValidationError({'template': 'Choose a clinic package.'})

    # Locked, so an edit of the template cannot land halfway through reading it.
    template = (
        PackageTemplate.objects.select_for_update()
        .filter(pk=template_id, clinic=clinic.main_clinic).first()
    )
    if template is None:
        raise ValidationError({'template': 'Clinic package not found.'})
    if not template.is_active:
        raise ValidationError({
            'template': f'"{template.name}" is not active. Choose another package, or ask an Owner or Branch Manager '
                        'to turn it on in Manage > Clinical > Clinic Packages.',
        })

    items = list(template.items.select_related('service'))
    if not items:
        raise ValidationError({'template': f'"{template.name}" has no services. Ask an Owner or Branch Manager to fix it.'})
    gone = [i.service.name for i in items if not i.service.is_active or i.service.is_deleted]
    if gone:
        quoted = ', '.join(f'"{name}"' for name in gone)
        reason = 'which is no longer an active clinic service' if len(gone) == 1 \
            else 'which are no longer active clinic services'
        raise ValidationError({
            'template': f'"{template.name}" includes {quoted}, {reason}. Ask an Owner or Branch Manager to update '
                        'the package in Manage > Clinical > Clinic Packages.',
        })

    expires_on = (
        timezone.localdate() + timedelta(days=template.validity_days) if template.validity_days else None
    )
    return create_package(
        user=user, patient_id=patient_id, title=template.name, price=template.price, notes=notes,
        raw_items=[{'service': i.service_id, 'quantity': i.quantity} for i in items],
        ip_address=ip_address, template=template, expires_on=expires_on,
    )


# ── Edit ──────────────────────────────────────────────────────────────────────

def _apply_item_changes(package, wanted):
    """
    Make the package's items match `wanted` ({service_id: (Service, quantity)}).
    Never takes a quantity below the sessions already used, and never removes a
    service that has used sessions. Returns a changes dict for the audit log.
    """
    existing = {
        item.service_id: item
        for item in package.items.select_related('service').all()
    }
    changes = {'added': [], 'removed': [], 'quantity_changed': []}

    for service_id, item in existing.items():
        used = item.used
        if service_id not in wanted:
            if used > 0:
                raise ValidationError({
                    'items': f'"{item.service.name}" has {used} session(s) in use and cannot be removed.',
                })
            changes['removed'].append({'service': item.service.name, 'quantity': item.quantity})
            item.delete()
            continue

        new_qty = wanted[service_id][1]
        if new_qty < used:
            raise ValidationError({
                'items': f'"{item.service.name}" has {used} session(s) in use; the quantity cannot be lowered below that.',
            })
        if new_qty != item.quantity:
            changes['quantity_changed'].append({
                'service': item.service.name, 'from': item.quantity, 'to': new_qty,
            })
            item.quantity = new_qty
            item.save(update_fields=['quantity'])

    for service_id, (service, qty) in wanted.items():
        if service_id not in existing:
            PrivatePackageSessionItem.objects.create(package=package, service=service, quantity=qty)
            changes['added'].append({'service': service.name, 'quantity': qty})

    return {k: v for k, v in changes.items() if v}


@transaction.atomic
def update_package(user, package, data, ip_address=None):
    """
    Edit title, price, notes and/or status. Everything is recorded in the audit log with who and when.

    The services and their quantities are NOT changed here (client concern 8.G, 2026-12-28): that is `adjust_sessions`,
    which only the Owner may use and which needs a reason. Superseded (2026-12-28): `items` used to replace the list here.
    """
    if 'items' in data:
        raise ValidationError({'items': 'A package\'s sessions are changed with Adjust sessions (Owner only).'})
    # Lock the row so a concurrent assignment cannot slip past the quantity check.
    package = PrivatePackageSession.objects.select_for_update().get(pk=package.pk)
    changes = {}

    old_title, old_price = package.title, package.price

    if 'title' in data:
        title = _clean_title(data['title'])
        if title != package.title:
            changes['title'] = {'from': package.title, 'to': title}
            package.title = title
    if 'price' in data:
        price = _clean_price(data['price'])
        if price != package.price:
            changes['price'] = {'from': str(package.price), 'to': str(price)}
            package.price = price
    if 'notes' in data:
        notes = (data['notes'] or '').strip()
        if notes != package.notes:
            changes['notes'] = {'from': package.notes, 'to': notes}
            package.notes = notes

    status_change = None
    if 'status' in data and data['status'] != package.status:
        if data['status'] not in dict(PrivatePackageSession.STATUS_CHOICES):
            raise ValidationError({'status': 'Invalid status.'})
        status_change = {'from': package.status, 'to': data['status']}
        package.status = data['status']

    if not changes and not status_change:
        return package

    package.modified_by = user
    package.save()

    if 'price' in changes or 'title' in changes:
        _sync_package_invoice(package, user, old_title, old_price, ip_address)

    if changes:
        _log(package, user, 'UPDATED', changes=changes)
    if status_change:
        _log(package, user, 'STATUS_CHANGED', changes={'status': status_change})

    logger.info('Private package #%s updated by %s', package.id, user.email)
    return package


# ── Assign / unassign an appointment (decision D1: always explicit) ──────────

def price_matches(package, value) -> bool:
    """True when `value` is the price the package already has (to the cent). A value that is not a number is a change."""
    try:
        return Decimal(str(value)).quantize(Decimal('0.01')) == package.price
    except (InvalidOperation, TypeError, ValueError):
        return False


def items_match(package, raw_items) -> bool:
    """True when `raw_items` (a list of {service, quantity}) is exactly the package's services as they are saved now."""
    try:
        sent = {int(row.get('service')): int(row.get('quantity')) for row in (raw_items or [])}
    except (TypeError, ValueError, AttributeError):
        return False
    saved = {item.service_id: item.quantity for item in package.items.all()}
    return sent == saved


REASON_MAX_LENGTH = 500


@transaction.atomic
def adjust_sessions(user, package, raw_items, reason, ip_address=None):
    """
    The Owner changes the session numbers of a package that was already given (client concern 8.G, 2026-12-28; the client's
    table lists "Adjust session balances" as authorised only, and the Owner decided that means the Owner). `raw_items` is
    the whole list of services with their new quantities, as the Adjust sessions window sends it.

    The reason is required. The change is written to the history as Sessions Adjusted with who, when, what changed and
    the reason. A quantity never goes below the sessions already completed or booked, and a service with sessions in use
    cannot be removed, so a balance can never go below zero. Nothing else about the package changes.
    """
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError({'reason': 'A reason is required.'})
    if len(reason) > REASON_MAX_LENGTH:
        raise ValidationError({'reason': f'The reason must be {REASON_MAX_LENGTH} characters or fewer.'})

    # Lock the row so a concurrent assignment cannot slip past the quantity check.
    package = PrivatePackageSession.objects.select_for_update().get(pk=package.pk)
    group_ids = clinic_group_ids(user.clinic)
    kept = package.items.values_list('service_id', flat=True)
    wanted = _clean_items(raw_items, group_ids, keep_service_ids=kept)
    changes = _apply_item_changes(package, wanted)
    if not changes:
        raise ValidationError({'items': 'Nothing was changed.'})

    package.modified_by = user
    package.save()
    _log(package, user, 'SESSIONS_ADJUSTED', changes={'items': changes}, reason=reason)
    logger.info('Private package #%s sessions adjusted by %s', package.id, user.email)
    return package


def _active_invoices_for(appointment):
    """Non-deleted invoices that belong to the appointment, directly or via a version."""
    return Invoice.objects.filter(is_deleted=False).filter(
        Q(appointment=appointment) | Q(versions__appointment=appointment)
    ).distinct()


@transaction.atomic
def assign_appointment(user, package, appointment, reason='', ip_address=None):
    """
    Explicitly assign an existing appointment to a package. Nothing here runs
    automatically: only an authorized user calling this uses a session.

    Rules (D1, Q13, Q15):
      - same patient; the package is ACTIVE; the appointment is not cancelled;
      - the appointment is not already assigned to any package;
      - the appointment has no active invoice (Q13);
      - the appointment's service is in the package with a session left;
      - the clinic's payment rule allows a package in its current payment state to be used (client concern 8.E).
    """
    # Serialises assignments per package, so the last session cannot be taken twice.
    package = PrivatePackageSession.objects.select_for_update().get(pk=package.pk)

    if appointment.is_deleted:
        raise ValidationError({'appointment': 'Appointment not found.'})
    if appointment.patient_id != package.patient_id:
        raise ValidationError({'appointment': 'This appointment belongs to a different patient than the package.'})
    if package.status != 'ACTIVE':
        raise ValidationError({'package': 'Only an active package can be assigned to an appointment.'})
    if appointment.status == 'CANCELLED':
        raise ValidationError({'appointment': 'A cancelled appointment cannot be assigned to a package.'})
    if package.expires_on and appointment.date > package.expires_on:
        raise ValidationError({
            'appointment': f'This package expired on {_pretty_date(package.expires_on)}, before the appointment '
                           f'on {_pretty_date(appointment.date)}.',
        })
    if PrivatePackageSessionUsage.objects.filter(appointment=appointment).exists():
        raise ValidationError({'appointment': 'This appointment is already assigned to a package.'})
    if _active_invoices_for(appointment).exists():
        raise ValidationError({'appointment': 'This appointment already has an invoice and can no longer be added to a package.'})

    item = (
        package.items.select_related('service')
        .filter(service_id=appointment.service_id).first()
        if appointment.service_id else None
    )
    if item is None:
        raise ValidationError({'appointment': "This appointment's service is not part of the package."})
    used = item.used
    if used >= item.quantity:
        raise ValidationError({'appointment': f'No sessions left for "{item.service.name}" in this package.'})
    # Client concern 8.E: the clinic's payment rule. It is checked here and nowhere else: never when an appointment is
    # booked or completed, and a session that was already added stands when the rule changes.
    policy = payment_rules.payment_policy_for(package.clinic)
    if policy != ClinicPackageSettings.PAYMENT_ANY:       # the default rule needs no look at the invoice
        blocked = payment_rules.payment_block_reason(payment_rules.payment_figures(package)['payment_status'], policy)
        if blocked:
            raise ValidationError({'package': blocked})

    # An appointment that is already a no-show takes the clinic's rule at this moment, like one that becomes a no-show
    # while it is in the package. Otherwise it is counted (the column default).
    counted = no_show_counts(package.clinic) if appointment.status in NO_SHOW_STATUSES else True
    try:
        with transaction.atomic():
            usage = PrivatePackageSessionUsage.objects.create(
                item=item, appointment=appointment, created_by=user, no_show_counted=counted,
            )
    except IntegrityError:
        raise ValidationError({'appointment': 'This appointment is already assigned to a package.'})

    package.modified_by = user
    package.save(update_fields=['modified_by', 'updated_at'])
    snapshot = appointment_snapshot(appointment)
    _log(
        package, user, 'APPOINTMENT_ASSIGNED', appointment=appointment, reason=reason,
        changes={'service': item.service.name, 'session': f'{used + 1} of {item.quantity}', **snapshot},
    )
    if session_state(appointment.status, appointment.is_deleted, counted) == USED:
        # A session is used when the appointment is Completed, so adding one that is already Completed uses it now.
        write_session_log(
            package, user.id, 'SESSION_USED', appointment, usage,
            {'status': {'from': None, 'to': appointment.status}, **snapshot},
            'The appointment was already ' + ('Completed' if appointment.status == 'COMPLETED' else 'a counted no-show')
            + ' when it was added to the package.',
        )
    logger.info('Appointment #%s assigned to private package #%s by %s', appointment.id, package.id, user.email)
    return usage


@transaction.atomic
def unassign_appointment(user, package, appointment, reason='', ip_address=None):
    """
    Undo an assignment (Q15). The session returns to the package. Blocked once
    the appointment has an active invoice, so an invoice that already reflects
    the package is never silently contradicted.
    """
    package = PrivatePackageSession.objects.select_for_update().get(pk=package.pk)

    usage = PrivatePackageSessionUsage.objects.select_related('item__service').filter(
        item__package=package, appointment=appointment,
    ).first()
    if usage is None:
        raise ValidationError({'appointment': 'This appointment is not assigned to this package.'})
    if _active_invoices_for(appointment).exists():
        raise ValidationError({'appointment': 'This appointment already has an invoice, so its package assignment can no longer be removed.'})

    service_name = usage.item.service.name
    was_used = session_state(appointment.status, appointment.is_deleted, usage.no_show_counted) == USED
    snapshot = appointment_snapshot(appointment)
    usage.delete()

    package.modified_by = user
    package.save(update_fields=['modified_by', 'updated_at'])
    _log(
        package, user, 'APPOINTMENT_UNASSIGNED', appointment=appointment, reason=reason,
        changes={'service': service_name, **snapshot},
    )
    if was_used:
        # The appointment had used a session (Completed, or a counted no-show); taking it out of the package gives it back.
        _log(
            package, user, 'SESSION_RESTORED', appointment=appointment,
            changes={'service': service_name, 'status': {'from': appointment.status, 'to': None}, **snapshot},
            reason='The appointment was removed from the package, so its used session is back in the package.',
        )
    logger.info('Appointment #%s removed from private package #%s by %s', appointment.id, package.id, user.email)


def used_sessions(package):
    """
    The sessions of a package that are in use, one row each: the appointment that holds it and the clinical case that
    appointment belongs to, if any (client concern 8.B). It applies the same rule as the balances (`_counted_usages`),
    so the rows always add up to the "used" number on the package. A package belongs to the patient, so the cases
    here can differ from row to row and a row can have none.
    """
    return (
        _counted_usages(PrivatePackageSessionUsage.objects.filter(item__package=package))
        .select_related('item__service', 'appointment__practitioner__user', 'appointment__patient_case', 'created_by')
        .order_by('appointment__date', 'appointment__start_time', 'id')
    )


# ── Billing: a package-covered appointment has no service charge (R5) ────────

COVERED_SUFFIX = ' (Covered by Private Package Session)'


def get_usage(appointment):
    """The package usage of this appointment, or None."""
    return PrivatePackageSessionUsage.objects.select_related('item__package').filter(
        appointment=appointment,
    ).first()


def cover_service_line(appointment, items):
    """
    Return `items` (a list of invoice-line dicts) with the appointment's service
    line priced at 0 and marked as covered, when the appointment is assigned to a
    Private Package Session. Prices sent by the client for that line are ignored.
    Other lines (extras such as products) are left untouched. If no line matches
    the service, a covered 0-price line is added at the top. Appointments that
    are not assigned to a package get `items` back unchanged.
    """
    if appointment.service_id is None or get_usage(appointment) is None:
        return items

    name = appointment.service.name
    wanted = name.strip().lower()
    covered = {
        'description': f'{name}{COVERED_SUFFIX}',
        'quantity': 1,
        'unit_price': Decimal('0'),
        'discount_percent': Decimal('0'),
        'tax_percent': Decimal('0'),
        'service_code': '',
    }

    result, replaced = [], False
    for item in items:
        description = (item.get('description') or '').strip().lower()
        is_service_line = description == wanted or description.startswith(f'{wanted} (covered')
        if is_service_line and not replaced:
            result.append({**dict(item), **covered, 'service_code': item.get('service_code', '') or ''})
            replaced = True
        else:
            result.append(item)
    if not replaced:
        result.insert(0, covered)
    return result
