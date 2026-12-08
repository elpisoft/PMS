"""S5 follow-up (2026-12-08): invoice totals when a payment or a line item moves to another invoice.

A payment or line moved from invoice A to invoice B must leave both invoices right: A loses the amount, B gains it.
Both recalculations happen in the same transaction as the move, so a failure leaves everything as it was.
Synthetic customer X from the S5 test module; real SimpleJWT tokens.
"""
from decimal import Decimal
from unittest import mock

from apps.billing.models import Invoice, InvoiceItem, InvoiceVersion, Payment
from apps.billing.test_s5_billing_cross_customer import DAY, BillingCrossCustomerBase

PAYMENTS = '/api/payments/'
ITEMS = '/api/invoice-items/'
REAL_RECALCULATE = Invoice.recalculate_amount_paid
REAL_UPDATE_TOTALS = Invoice.update_totals


def failing_for(pk, real):
    """A stand-in for an Invoice method that fails only for invoice `pk` and behaves normally for the others."""
    def method(invoice, *args, **kwargs):
        if invoice.pk == pk:
            raise RuntimeError('synthetic failure')
        return real(invoice, *args, **kwargs)
    return method


class InvoiceMoveBase(BillingCrossCustomerBase):

    def setUp(self):
        super().setUp()
        x = self.f['X']
        self.client_x = self.api(x['owner'])
        self.client_x.raise_request_exception = False
        self.a = x['invoice']                                                       # one line of 1000
        self.b = Invoice.objects.create(clinic=x['main'], patient=x['patients']['X'], invoice_date=DAY,
                                        created_by=x['owner'])
        InvoiceItem.objects.create(invoice=self.b, description='S5F line B', quantity=1, unit_price=Decimal('500'))
        self.b.update_totals()
        self.line_a = InvoiceItem.objects.get(invoice=self.a)

    def figures(self, invoice):
        inv = Invoice.objects.get(pk=invoice.pk)
        return inv.total_amount, inv.amount_paid, inv.balance_due


class PaymentMoveTests(InvoiceMoveBase):

    def setUp(self):
        super().setUp()
        self.payment = Payment.objects.create(invoice=self.a, payment_date=DAY, amount=Decimal('400'),
                                              payment_method='CASH')

    def test_moving_a_payment_recalculates_both_invoices(self):
        self.assertEqual(self.figures(self.a), (Decimal('1000'), Decimal('400'), Decimal('600')))
        r = self.client_x.patch(f'{PAYMENTS}{self.payment.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.figures(self.a), (Decimal('1000'), Decimal('0'), Decimal('1000')))
        self.assertEqual(self.figures(self.b), (Decimal('500'), Decimal('400'), Decimal('100')))

    def test_amount_change_on_the_same_invoice(self):
        r = self.client_x.patch(f'{PAYMENTS}{self.payment.id}/', {'amount': '250.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.figures(self.a), (Decimal('1000'), Decimal('250'), Decimal('750')))
        self.assertEqual(self.figures(self.b), (Decimal('500'), Decimal('0'), Decimal('500')))

    def test_failed_move_changes_nothing(self):
        before = (self.figures(self.a), self.figures(self.b))
        with mock.patch.object(Invoice, 'recalculate_amount_paid', autospec=True,
                               side_effect=failing_for(self.a.pk, REAL_RECALCULATE)):
            r = self.client_x.patch(f'{PAYMENTS}{self.payment.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Payment.objects.get(pk=self.payment.pk).invoice_id, self.a.pk)
        self.assertEqual((self.figures(self.a), self.figures(self.b)), before)

    def test_move_to_another_customers_invoice_refused(self):
        y_invoice = self.y_invoice()
        r = self.client_x.patch(f'{PAYMENTS}{self.payment.id}/', {'invoice': y_invoice.id}, format='json')
        self.assertRefused(r, 'invoice')
        self.assertEqual(Payment.objects.get(pk=self.payment.pk).invoice_id, self.a.pk)
        self.assertEqual(self.figures(y_invoice)[1], Decimal('0'))

    def test_failed_delete_keeps_the_payment_and_the_amount(self):
        versions = InvoiceVersion.objects.filter(invoice=self.a).count()
        with mock.patch.object(Invoice, 'create_version_snapshot', side_effect=RuntimeError('synthetic failure')):
            r = self.client_x.delete(f'{PAYMENTS}{self.payment.id}/')
        self.assertEqual(r.status_code, 500)
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk).exists())
        self.assertEqual(self.figures(self.a), (Decimal('1000'), Decimal('400'), Decimal('600')))
        self.assertEqual(InvoiceVersion.objects.filter(invoice=self.a).count(), versions)

    def test_delete_still_works(self):
        r = self.client_x.delete(f'{PAYMENTS}{self.payment.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.figures(self.a), (Decimal('1000'), Decimal('0'), Decimal('1000')))

    def test_failed_create_records_nothing(self):
        count = Payment.objects.count()
        with mock.patch.object(Invoice, 'create_version_snapshot', side_effect=RuntimeError('synthetic failure')):
            r = self.client_x.post(PAYMENTS, {'invoice': self.b.id, 'payment_date': str(DAY), 'amount': '100.00',
                                              'payment_method': 'CASH'}, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Payment.objects.count(), count)
        self.assertEqual(self.figures(self.b), (Decimal('500'), Decimal('0'), Decimal('500')))


class LineItemMoveTests(InvoiceMoveBase):

    def test_moving_a_line_recalculates_both_invoices(self):
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.figures(self.a), (Decimal('0'), Decimal('0'), Decimal('0')))
        self.assertEqual(self.figures(self.b), (Decimal('1500'), Decimal('0'), Decimal('1500')))

    def test_failed_move_changes_nothing(self):
        before = (self.figures(self.a), self.figures(self.b))
        with mock.patch.object(Invoice, 'update_totals', autospec=True,
                               side_effect=failing_for(self.a.pk, REAL_UPDATE_TOTALS)):
            r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(InvoiceItem.objects.get(pk=self.line_a.pk).invoice_id, self.a.pk)
        self.assertEqual((self.figures(self.a), self.figures(self.b)), before)

    def test_price_change_on_the_same_invoice(self):
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'unit_price': '800.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.figures(self.a), (Decimal('800'), Decimal('0'), Decimal('800')))

    def test_create_counts_in_the_total_and_a_failure_adds_nothing(self):
        body = {'invoice': self.b.id, 'description': 'S5F extra', 'quantity': 1, 'unit_price': '200.00'}
        r = self.client_x.post(ITEMS, body, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.figures(self.b), (Decimal('700'), Decimal('0'), Decimal('700')))
        count = InvoiceItem.objects.filter(invoice=self.b).count()
        with mock.patch.object(Invoice, 'update_totals', side_effect=RuntimeError('synthetic failure')):
            r = self.client_x.post(ITEMS, body, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(InvoiceItem.objects.filter(invoice=self.b).count(), count)
        self.assertEqual(self.figures(self.b), (Decimal('700'), Decimal('0'), Decimal('700')))

    def test_delete_recalculates_and_a_failure_keeps_the_line(self):
        with mock.patch.object(Invoice, 'update_totals', side_effect=RuntimeError('synthetic failure')):
            r = self.client_x.delete(f'{ITEMS}{self.line_a.id}/')
        self.assertEqual(r.status_code, 500)
        self.assertTrue(InvoiceItem.objects.filter(pk=self.line_a.pk).exists())
        r = self.client_x.delete(f'{ITEMS}{self.line_a.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.figures(self.a), (Decimal('0'), Decimal('0'), Decimal('0')))
