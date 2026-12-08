"""S5 follow-up (2026-12-08): an invoice's status follows its recalculated paid amount.

Existing rules (Invoice.save): something paid and at least the total -> PAID; something paid, less than the total ->
PARTIALLY_PAID; CANCELLED and OVERDUE are never changed automatically. New: when the payments are removed or moved
away and the paid amount drops to zero while something is still owed, a PAID or PARTIALLY_PAID invoice returns to
DRAFT, the status of every new unpaid invoice. Before, it kept PAID / PARTIALLY_PAID with nothing paid.
A manual "mark as paid" (status PAID, no payment row) is not changed.

Invoice A: one line of 1000. Invoice B: one line of 500. Synthetic customer X (and Y for the refusals).
"""
from decimal import Decimal
from unittest import mock

from apps.billing.models import Invoice, Payment
from apps.billing.test_s5_billing_cross_customer import DAY
from apps.billing.test_s5_followup_recalculation import ITEMS, PAYMENTS, REAL_RECALCULATE, InvoiceMoveBase, failing_for

D = Decimal


class PaymentStatusBase(InvoiceMoveBase):

    def pay(self, invoice, amount, client=None):
        r = (client or self.client_x).post(PAYMENTS, {'invoice': invoice.id, 'payment_date': str(DAY),
                                                      'amount': str(amount), 'payment_method': 'CASH'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return Payment.objects.get(pk=r.data['id'])

    def state(self, invoice):
        inv = Invoice.objects.get(pk=invoice.pk)
        return inv.status, inv.amount_paid, inv.balance_due

    def set_status(self, invoice, status):
        Invoice.objects.filter(pk=invoice.pk).update(status=status)


class PaymentDecreaseTests(PaymentStatusBase):

    def test_full_payment_reduced_then_removed(self):
        p = self.pay(self.a, 1000)
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'amount': '400.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('400'), D('600')))
        self.assertEqual(self.client_x.delete(f'{PAYMENTS}{p.id}/').status_code, 204)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))

    def test_full_payment_removed(self):
        p = self.pay(self.a, 1000)
        self.assertEqual(self.client_x.delete(f'{PAYMENTS}{p.id}/').status_code, 204)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))

    def test_partial_payment_reduced_to_zero(self):
        p = self.pay(self.a, 400)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('400'), D('600')))
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'amount': '0.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))

    def test_partial_payment_removed(self):
        p = self.pay(self.a, 400)
        self.assertEqual(self.client_x.delete(f'{PAYMENTS}{p.id}/').status_code, 204)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))

    def test_decrease_that_leaves_something_paid(self):
        p1, _ = self.pay(self.a, 300), self.pay(self.a, 700)
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))
        self.assertEqual(self.client_x.delete(f'{PAYMENTS}{p1.id}/').status_code, 204)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('700'), D('300')))


class PaymentIncreaseTests(PaymentStatusBase):

    def test_draft_to_partial_to_paid(self):
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))
        p = self.pay(self.a, 400)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('400'), D('600')))
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'amount': '1000.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))

    def test_second_payment_completes_the_invoice(self):
        self.pay(self.a, 400)
        self.pay(self.a, 600)
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))


class PaymentMoveStatusTests(PaymentStatusBase):

    def test_only_payment_moved_away(self):
        p = self.pay(self.a, 500)
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))
        self.assertEqual(self.state(self.b), ('PAID', D('500'), D('0')))

    def test_one_of_two_payments_moved_away(self):
        self.pay(self.a, 600)
        p = self.pay(self.a, 400)
        self.assertEqual(self.state(self.a)[0], 'PAID')
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('600'), D('400')))
        self.assertEqual(self.state(self.b), ('PARTIALLY_PAID', D('400'), D('100')))

    def test_failed_move_keeps_both_statuses(self):
        p = self.pay(self.a, 500)
        before = (self.state(self.a), self.state(self.b))
        self.assertEqual(before[0][0], 'PARTIALLY_PAID')
        with mock.patch.object(Invoice, 'recalculate_amount_paid', autospec=True,
                               side_effect=failing_for(self.a.pk, REAL_RECALCULATE)):
            r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'invoice': self.b.id}, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Payment.objects.get(pk=p.pk).invoice_id, self.a.pk)
        self.assertEqual((self.state(self.a), self.state(self.b)), before)

    def test_failed_delete_keeps_paid(self):
        p = self.pay(self.a, 1000)
        with mock.patch.object(Invoice, 'create_version_snapshot', side_effect=RuntimeError('synthetic failure')):
            r = self.client_x.delete(f'{PAYMENTS}{p.id}/')
        self.assertEqual(r.status_code, 500)
        self.assertTrue(Payment.objects.filter(pk=p.pk).exists())
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))


class TotalChangeStatusTests(PaymentStatusBase):

    def test_line_price_change_moves_between_partial_and_paid(self):
        self.pay(self.a, 400)
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'unit_price': '400.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PAID', D('400'), D('0')))
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'unit_price': '900.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PARTIALLY_PAID', D('400'), D('500')))

    def test_new_line_on_a_paid_invoice(self):
        self.pay(self.b, 500)
        self.assertEqual(self.state(self.b)[0], 'PAID')
        r = self.client_x.post(ITEMS, {'invoice': self.b.id, 'description': 'S5F extra', 'quantity': 1,
                                       'unit_price': '250.00'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.state(self.b), ('PARTIALLY_PAID', D('500'), D('250')))

    def test_unpaid_invoice_stays_draft_when_its_total_changes(self):
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'unit_price': '1200.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1200')))


class SpecialStatusTests(PaymentStatusBase):

    def test_cancelled_and_overdue_are_not_changed(self):
        for status in ('CANCELLED', 'OVERDUE'):
            with self.subTest(status=status):
                p = self.pay(self.a, 400)
                self.set_status(self.a, status)
                self.assertEqual(self.client_x.delete(f'{PAYMENTS}{p.id}/').status_code, 204)
                self.assertEqual(self.state(self.a), (status, D('0'), D('1000')))

    def test_manual_mark_as_paid_is_kept(self):
        # The patient invoices page marks an invoice paid with PATCH status=PAID and no payment row.
        r = self.client_x.patch(f'/api/invoices/{self.a.id}/', {'status': 'PAID'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a)[0], 'PAID')
        r = self.client_x.patch(f'{ITEMS}{self.line_a.id}/', {'description': 'S5F renamed line'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a)[0], 'PAID')
        # A zero payment recorded later does not lower anything either.
        self.pay(self.a, '0.00')
        self.assertEqual(self.state(self.a)[0], 'PAID')

    def test_mark_paid_action(self):
        r = self.client_x.post(f'/api/invoices/{self.a.id}/mark-paid/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('PAID', D('1000'), D('0')))

    def test_pending_invoice_paid_then_refunded_returns_to_draft(self):
        """Documents the chosen rule: the status before payment is not stored, so the unpaid status is DRAFT."""
        self.set_status(self.a, 'PENDING')
        p = self.pay(self.a, 1000)
        self.assertEqual(self.state(self.a)[0], 'PAID')
        self.client_x.delete(f'{PAYMENTS}{p.id}/')
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))

    def test_zero_total_paid_invoice_is_kept(self):
        zero = Invoice.objects.create(clinic=self.f['X']['main'], patient=self.f['X']['patients']['X'],
                                      invoice_date=DAY, created_by=self.f['X']['owner'])
        p = self.pay(zero, 100)
        self.assertEqual(self.state(zero)[0], 'PAID')
        self.client_x.delete(f'{PAYMENTS}{p.id}/')
        self.assertEqual(self.state(zero), ('PAID', D('0'), D('0')))


class CrossCustomerStatusTests(PaymentStatusBase):

    def test_other_customer_cannot_change_x_payments_or_status(self):
        p = self.pay(self.a, 1000)
        before = self.state(self.a)
        y = self.f['Y']
        client_y = self.api(y['owner'])
        y_invoice = self.y_invoice()
        r = client_y.post(PAYMENTS, {'invoice': self.a.id, 'payment_date': str(DAY), 'amount': '10.00',
                                     'payment_method': 'CASH'}, format='json')
        self.assertRefused(r, 'invoice')
        self.assertEqual(client_y.delete(f'{PAYMENTS}{p.id}/').status_code, 404)
        self.assertEqual(client_y.patch(f'{PAYMENTS}{p.id}/', {'invoice': y_invoice.id}, format='json').status_code,
                         404)
        y_payment = Payment.objects.create(invoice=y_invoice, payment_date=DAY, amount=D('50'), payment_method='CASH')
        r = client_y.patch(f'{PAYMENTS}{y_payment.id}/', {'invoice': self.a.id}, format='json')
        self.assertRefused(r, 'invoice')
        r = client_y.post(f'/api/invoices/{self.a.id}/update-status/', {'status': 'DRAFT'}, format='json')
        self.assertEqual(r.status_code, 404)
        # X's payment can't be moved to Y's invoice by X either.
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'invoice': y_invoice.id}, format='json')
        self.assertRefused(r, 'invoice')
        self.assertEqual(self.state(self.a), before)
        self.assertEqual(Payment.objects.filter(invoice=self.a).count(), 1)
        self.assertEqual(self.state(y_invoice)[1], D('50'))

    def test_owner_moves_payment_between_own_branches(self):
        x = self.f['X']
        branch_invoice = Invoice.objects.create(clinic=x['clinics']['X1'], patient=x['patients']['X1'],
                                                invoice_date=DAY, created_by=x['owner'])
        branch_invoice.items.create(description='S5F branch line', quantity=1, unit_price=D('300'))
        branch_invoice.update_totals()
        p = self.pay(self.a, 300)
        r = self.client_x.patch(f'{PAYMENTS}{p.id}/', {'invoice': branch_invoice.id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.state(self.a), ('DRAFT', D('0'), D('1000')))
        self.assertEqual(self.state(branch_invoice), ('PAID', D('300'), D('0')))
