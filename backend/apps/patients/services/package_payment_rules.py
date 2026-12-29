"""
Payment status, package status and the "may it be used?" rule for Private Package Sessions
(client concern 8.E, 2026-12-26).

A package has two statuses that are worked out separately and never stored:

    Payment status   from the package invoice:  UNPAID, PARTIALLY_PAID, PAID, or NO_CHARGE (nothing to pay).
    Package status   PENDING, ACTIVE, COMPLETED, EXPIRED or CANCELLED. Only ACTIVE, COMPLETED and CANCELLED are stored
                     (`PrivatePackageSession.status`); EXPIRED, PENDING and an automatic COMPLETED are computed.

Money figures come from the invoice, which is what Clients > Invoices shows too, so the two screens can never disagree:
`amount_paid` is the sum of its payment rows (a refund is a negative row, so it is already taken off), and `balance_due`
is what is still owed after the price was lowered by any refund or adjustment line.

The clinic's rule (`ClinicPackageSettings.payment_policy`) is checked in exactly one place, when staff add an appointment
to the package (`package_service.assign_appointment`). It is never checked when an appointment is booked, completed or
has its clinical note saved, so payment can never stop clinical work, and a session that is already held or used stands
when the rule changes. Pure functions here, so the rules can be tested without a database.
"""
from decimal import Decimal

from apps.patients.models import ClinicPackageSettings

ZERO = Decimal('0')

# Payment status
UNPAID = 'UNPAID'
PARTIALLY_PAID = 'PARTIALLY_PAID'
PAID = 'PAID'
NO_CHARGE = 'NO_CHARGE'

# Package status (display)
PENDING = 'PENDING'
ACTIVE = 'ACTIVE'
COMPLETED = 'COMPLETED'
EXPIRED = 'EXPIRED'
CANCELLED = 'CANCELLED'

PAYMENT_NEEDED_FULL = (
    'This package must be fully paid before it can be used. Record the payment, then add the appointment again.'
)
PAYMENT_NEEDED_FIRST = (
    'This package needs a first payment before it can be used. Record the payment, then add the appointment again.'
)


def _money(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def payment_figures(package, refunded_total=None) -> dict:
    """
    The package's money, from its invoice.

    `refunded_total` is the sum of the invoice's refund rows (zero or negative), annotated by `with_balances`. When it is
    not given the invoice's payment rows are summed here, which costs one query.
    """
    invoice = package.invoice
    price = _money(package.price)

    if invoice is None or getattr(invoice, 'is_deleted', False):
        # A free package has no invoice. A priced package without one (its invoice was removed) owes its whole price,
        # and recording a payment makes the invoice again.
        status = NO_CHARGE if price <= 0 else UNPAID
        return {
            'has_invoice': False, 'price': price, 'total': price, 'paid': ZERO, 'refunded': ZERO,
            'outstanding': price if price > 0 else ZERO, 'payment_status': status,
        }

    if refunded_total is None:
        from django.db.models import Sum
        refunded_total = invoice.payments.filter(amount__lt=0).aggregate(total=Sum('amount'))['total']
    refunded = -_money(refunded_total)
    total = _money(invoice.total_amount)
    paid = _money(invoice.amount_paid)

    if invoice.status == 'CANCELLED':
        # The invoice was cancelled in Clients > Invoices: nothing is owed on it any more.
        outstanding = ZERO
        status = PAID if paid > 0 else NO_CHARGE
    else:
        outstanding = max(_money(invoice.balance_due), ZERO)
        if total <= 0 and paid <= 0:
            status = NO_CHARGE
        elif outstanding <= 0:
            status = PAID
        elif paid > 0:
            status = PARTIALLY_PAID
        else:
            status = UNPAID
    return {
        'has_invoice': True, 'price': price, 'total': total, 'paid': paid, 'refunded': refunded,
        'outstanding': outstanding, 'payment_status': status,
    }


def payment_block_reason(payment_status: str, policy: str) -> str | None:
    """
    Why the clinic's rule stops this package being used right now, or None when it may be used. A package with no charge
    is never held back, and neither is any package under the default rule (ANY).
    """
    if policy == ClinicPackageSettings.PAYMENT_FULL and payment_status in (UNPAID, PARTIALLY_PAID):
        return PAYMENT_NEEDED_FULL
    if policy == ClinicPackageSettings.PAYMENT_PARTIAL and payment_status == UNPAID:
        return PAYMENT_NEEDED_FIRST
    return None


def package_status(stored_status: str, expires_on, today, purchased: int, completed: int, blocked_by_payment: bool) -> str:
    """
    The status shown to staff. Order matters: a cancelled package stays Cancelled; one whose sessions are all deducted
    (or that staff marked Completed) is Completed even when it is also past its last day; then Expired; then Pending
    (the clinic's rule is holding it back); otherwise Active.
    """
    if stored_status == CANCELLED:
        return CANCELLED
    if stored_status == COMPLETED or (purchased > 0 and completed >= purchased):
        return COMPLETED
    if expires_on and expires_on < today:
        return EXPIRED
    if blocked_by_payment:
        return PENDING
    return ACTIVE


def payment_policy_for(clinic) -> str:
    """
    The clinic's payment rule, read without creating the settings row (a list screen must not write). A clinic that has
    never saved package settings has the default, ANY: a package can be used whatever has been paid.
    """
    if clinic is None:
        return ClinicPackageSettings.PAYMENT_ANY
    value = (
        ClinicPackageSettings.objects.filter(clinic=clinic.main_clinic)
        .values_list('payment_policy', flat=True).first()
    )
    return value or ClinicPackageSettings.PAYMENT_ANY
