"""
Money on a Private Package Session (client concern 8.E, 2026-12-26): record a payment, refund, lower what is owed, and
read the payment history.

Everything goes through the existing billing code, so there is one payment system, not two: a payment is a `Payment`
row on the package's invoice (receipt number, `Invoice.recalculate_amount_paid`, version snapshot, the reports that sum
payments), and what the screens show is read back from that invoice (see package_payment_rules.py).

  * Record payment (Owner, Branch Manager, Staff and Finance, who can edit invoices): a positive row. It can never be
    more than the balance due, so an invoice is never overpaid from here.
  * Refund (Owner only, a reason is required): a negative `Payment` row, the money going back. By default the same amount
    also comes off the package invoice as a "Refund:" line of minus that amount, so a refund of the unused sessions leaves
    nothing owed. Ticking that off keeps the price, for a payment that was entered by mistake; the unpaid amount then
    shows again.
  * Adjust balance (Owner only, a reason is required): a "Adjustment:" line of minus the amount, for a write-off or a
    one-off discount. It can never take the price below what was already paid.

Nothing is edited or deleted: a mistake is fixed with another row, and every action writes the package history and an
invoice version snapshot in the same transaction. The package row is locked first and the invoice row second, so two
people acting on one package at once are taken one after the other.
"""
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.billing.models import Invoice, InvoiceItem, Payment
from apps.patients.models import PrivatePackageSession
from apps.patients.services import package_payment_rules as rules
from apps.patients.services.package_service import _create_package_invoice, _log

logger = logging.getLogger(__name__)

REFUND_LINE_PREFIX = 'Refund: '
ADJUSTMENT_LINE_PREFIX = 'Adjustment: '

NO_CHARGE_MESSAGE = 'This package has no charge, so there is nothing to pay.'


def peso(value) -> str:
    return f'₱{Decimal(str(value)):,.2f}'


def _lock(package) -> PrivatePackageSession:
    """Serialises everything that touches this package's money (and its assignments, which lock the same row)."""
    return PrivatePackageSession.objects.select_for_update().get(pk=package.pk)


def _invoice_of(package, user, ip_address, create_if_missing=False) -> Invoice | None:
    """
    The package's invoice, locked. A priced package whose invoice is gone gets a new one when a payment is recorded;
    nothing else makes an invoice. Returns None for a package that has none and may not have one made.
    """
    invoice = package.invoice
    if invoice is None or getattr(invoice, 'is_deleted', False):
        if not create_if_missing:
            return None
        invoice = _create_package_invoice(package, user, ip_address)  # None for a free package
        if invoice is None:
            return None
    return Invoice.objects.select_for_update().get(pk=invoice.pk)


def _clean_reason(value, required=True) -> str:
    reason = (value or '').strip()
    if required and not reason:
        raise ValidationError({'reason': 'A reason is required.'})
    if len(reason) > 500:
        raise ValidationError({'reason': 'The reason must be 500 characters or fewer.'})
    return reason


def _clean_amount(value) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount <= 0:
        raise ValidationError({'amount': 'The amount must be more than zero.'})
    return amount.quantize(Decimal('0.01'))


def _clean_date(value):
    today = timezone.localdate()
    value = value or today
    if value > today:
        raise ValidationError({'payment_date': "The date can't be in the future."})
    return value


def _snapshot(invoice, user, ip_address, summary):
    invoice.refresh_from_db()
    invoice.create_version_snapshot(user=user, change_summary=summary, ip_address=ip_address)


def _credit_line(invoice, description, amount) -> InvoiceItem:
    """A line of minus `amount` on the invoice, through the same item and totals code as every other line."""
    line = InvoiceItem.objects.create(invoice=invoice, description=description[:500], quantity=1, unit_price=-amount)
    invoice.update_totals()
    invoice.refresh_from_db()
    if invoice.total_amount <= 0 and invoice.status != 'CANCELLED':
        # Everything was refunded or written off: the sale is void. A cancelled invoice stays out of what is owed.
        invoice.status = 'CANCELLED'
        invoice.save(update_fields=['status', 'updated_at'])
    return line


def _after(invoice, package) -> dict:
    """What the package's money reads after an action, kept in the history line."""
    invoice.refresh_from_db()
    package.invoice = invoice
    figures = rules.payment_figures(package)
    return {
        'invoice_number': invoice.invoice_number,
        'invoice_total': str(figures['total']),
        'paid': str(figures['paid']),
        'balance_due': str(figures['outstanding']),
        'payment_status': figures['payment_status'],
    }


# ── Record a payment ──────────────────────────────────────────────────────────

@transaction.atomic
def record_payment(user, package, data, ip_address=None) -> Payment:
    """
    A full or part payment on the package invoice, made through the existing Payment code. The amount cannot be more
    than the balance due. A priced package that has no invoice gets one first.
    """
    package = _lock(package)
    amount = _clean_amount(data['amount'])
    payment_date = _clean_date(data.get('payment_date'))

    invoice = _invoice_of(package, user, ip_address, create_if_missing=True)
    if invoice is None or invoice.total_amount <= 0:
        raise ValidationError({'amount': NO_CHARGE_MESSAGE})
    if invoice.status == 'CANCELLED':
        raise ValidationError({
            'amount': 'The invoice for this package is cancelled. Open it again in Clients > Invoices before recording a payment.',
        })
    outstanding = max(Decimal(str(invoice.balance_due)), Decimal('0'))
    if outstanding <= 0:
        raise ValidationError({'amount': 'This package is already fully paid.'})
    if amount > outstanding:
        raise ValidationError({'amount': f'The amount is more than the balance due, {peso(outstanding)}.'})

    payment = Payment.objects.create(
        invoice=invoice, payment_date=payment_date, amount=amount,
        payment_method=data['payment_method'], bank_name=data.get('bank_name') or '',
        reference_number=(data.get('reference_number') or '').strip(), notes=(data.get('notes') or '').strip(),
        received_by=user,
    )
    _snapshot(invoice, user, ip_address, {
        'payment_added': {'amount': str(payment.amount), 'method': payment.payment_method, 'package': package.id},
    })
    _log(package, user, 'PAYMENT_RECORDED', changes={
        'amount': str(payment.amount), 'method': payment.payment_method, 'receipt_number': payment.receipt_number,
        'reference_number': payment.reference_number, 'payment_note': payment.notes, **_after(invoice, package),
    })
    logger.info('Payment %s recorded on private package #%s by %s', payment.receipt_number, package.id, user.email)
    return payment


# ── Refund ────────────────────────────────────────────────────────────────────

@transaction.atomic
def refund_package(user, package, data, ip_address=None) -> Payment:
    """
    Money going back to the patient. Never more than what has been paid. By default the package invoice also drops by the
    same amount (`lower_price`), so what the patient still owes does not change; with it off, the price stays and the
    unpaid amount rises. Owner only (enforced by the view); a reason is required.
    """
    package = _lock(package)
    amount = _clean_amount(data['amount'])
    reason = _clean_reason(data.get('reason'))
    payment_date = _clean_date(data.get('payment_date'))
    lower_price = bool(data.get('lower_price', True))

    invoice = _invoice_of(package, user, ip_address)
    paid = Decimal(str(invoice.amount_paid)) if invoice else Decimal('0')
    if invoice is None or paid <= 0:
        raise ValidationError({'amount': 'Nothing has been paid on this package, so there is nothing to refund.'})
    if amount > paid:
        raise ValidationError({'amount': f'The refund is more than the amount paid, {peso(paid)}.'})
    if lower_price and amount > Decimal(str(invoice.total_amount)):
        raise ValidationError({
            'amount': f'The refund is more than the invoice total, {peso(invoice.total_amount)}. '
                      'Keep the price as it is, or refund up to the invoice total.',
        })

    total_before = Decimal(str(invoice.total_amount))
    if lower_price:
        _credit_line(invoice, f'{REFUND_LINE_PREFIX}{reason}', amount)
        invoice.refresh_from_db()
    refund = Payment.objects.create(
        invoice=invoice, payment_date=payment_date, amount=-amount,
        payment_method=data['payment_method'], bank_name=data.get('bank_name') or '',
        reference_number=(data.get('reference_number') or '').strip(), notes=f'{REFUND_LINE_PREFIX}{reason}',
        received_by=user,
    )
    _snapshot(invoice, user, ip_address, {
        'refund_issued': {
            'amount': str(amount), 'method': refund.payment_method, 'package': package.id, 'lowered_price': lower_price,
        },
    })
    _log(package, user, 'REFUND_ISSUED', reason=reason, changes={
        'amount': str(amount), 'method': refund.payment_method, 'receipt_number': refund.receipt_number,
        'reference_number': refund.reference_number, 'lowered_price': lower_price,
        'invoice_total_before': str(total_before), **_after(invoice, package),
    })
    logger.info('Refund %s issued on private package #%s by %s', refund.receipt_number, package.id, user.email)
    return refund


# ── Adjust the balance ────────────────────────────────────────────────────────

@transaction.atomic
def adjust_balance(user, package, data, ip_address=None) -> InvoiceItem:
    """
    Lower what the patient owes (a write-off or one-off discount) without any money moving. It can never take the invoice
    below what was already paid. Owner only (enforced by the view); a reason is required.
    """
    package = _lock(package)
    amount = _clean_amount(data['amount'])
    reason = _clean_reason(data.get('reason'))

    invoice = _invoice_of(package, user, ip_address)
    if invoice is None or invoice.total_amount <= 0:
        raise ValidationError({'amount': NO_CHARGE_MESSAGE})
    if invoice.status == 'CANCELLED':
        raise ValidationError({'amount': 'The invoice for this package is cancelled, so there is nothing left to adjust.'})
    outstanding = max(Decimal(str(invoice.balance_due)), Decimal('0'))
    if amount > outstanding:
        raise ValidationError({
            'amount': f'The adjustment is more than what is still owed, {peso(outstanding)}. '
                      'It cannot take the price below what was already paid.',
        })

    total_before = Decimal(str(invoice.total_amount))
    line = _credit_line(invoice, f'{ADJUSTMENT_LINE_PREFIX}{reason}', amount)
    _snapshot(invoice, user, ip_address, {
        'balance_adjusted': {'amount': str(amount), 'package': package.id},
    })
    _log(package, user, 'BALANCE_ADJUSTED', reason=reason, changes={
        'amount': str(amount), 'invoice_total_before': str(total_before), **_after(invoice, package),
    })
    logger.info('Balance of private package #%s lowered by %s by %s', package.id, amount, user.email)
    return line


# ── Read ──────────────────────────────────────────────────────────────────────

def payment_overview(package) -> dict:
    """
    The package's money and its payment history, newest first: the figures, every payment and refund row, and the lines
    that lowered the price (a refund line or an adjustment).
    """
    figures = rules.payment_figures(package, refunded_total=getattr(package, 'refunded_total', None))
    invoice = package.invoice if figures['has_invoice'] else None
    payments = (
        Payment.objects.filter(invoice=invoice).select_related('received_by').order_by('-payment_date', '-created_at', '-id')
        if invoice else Payment.objects.none()
    )
    lines = invoice.items.filter(unit_price__lt=0).order_by('-id') if invoice else InvoiceItem.objects.none()
    return {'figures': figures, 'invoice': invoice, 'payments': payments, 'credit_lines': lines}
