"""
A package's invoice in the general Invoices screens, client concern 8.G, 2026-12-28 (SEC-41 and SEC-42, for package invoices).

Before 8.G the general invoices, invoice-items and payments APIs let any signed-in user read every invoice of their clinic,
a package's included, and change it: record, edit or remove a payment, mark the invoice paid, change its status or its
lines. That walked around the package roles (the client's table: a clinician sees no financial information, and refunds and
adjustments are for the authorised person only) and left the package's history without the entry.

The Owner decided (2026-12-28): package invoices only.

  * A package's invoice, its lines and its payments are listed and read only by people who may record payments
    (`invoices: edit`: Owner, Branch Manager, Staff and Finance by default).
  * Nobody changes them through the general screens. Payments, refunds and adjustments are made from the package's own screen,
    so each one is written to the package's history with who and when. A wrong payment is corrected with a refund.
  * Sending the invoice by e-mail is not a change.
  * Every other invoice behaves exactly as before. SEC-41 stays open for ordinary invoices (a separate billing release).
"""
from datetime import date
from decimal import Decimal

from apps.billing.models import Invoice, InvoiceItem, Payment
from apps.patients.test_package_dashboard import DashboardTestBase
from apps.patients.test_package_patient_assignment import ALL_ROLES

INVOICES = '/api/invoices/'
ITEMS = '/api/invoice-items/'
PAYMENTS = '/api/payments/'

# Written out on purpose, not read from `package_access` (a test that reads what it checks passes whatever it says).
LOCKED = 'belongs to a Private Package Session'
MONEY_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'FINANCE')
HIDDEN_ROLES = ('PRACTITIONER', 'READ_ONLY')


class InvoiceGuardBase(DashboardTestBase):
    """A package with an invoice, a line and a payment, and an ordinary invoice with a line and a payment next to it."""

    def setUp(self):
        super().setUp()
        self.package = self._package()
        self._pay(self.package, '1000')
        self.invoice = self._invoice(self.package)
        self.line = self.invoice.items.get()
        self.payment = Payment.objects.get(invoice=self.invoice)

        self.ordinary = Invoice.objects.create(
            clinic=self.clinic, patient=self.patient, invoice_date=date.today(), status='DRAFT',
        )
        self.ordinary_line = InvoiceItem.objects.create(
            invoice=self.ordinary, description='Consultation', quantity=1, unit_price=500,
        )
        self.ordinary.update_totals()
        self.ordinary_payment = Payment.objects.create(
            invoice=self.ordinary, payment_date=date.today(), amount=Decimal('200'), payment_method='CASH',
            received_by=self.admin,
        )

    def _rows(self, url):
        data = self.client.get(url).data
        return data['results'] if isinstance(data, dict) and 'results' in data else data

    def _ids(self, url):
        return [row['id'] for row in self._rows(url)]

    def _state(self):
        """Everything about the package invoice that a change could touch, so a refused change can be shown to be a no-op."""
        invoice = Invoice.objects.get(pk=self.invoice.pk)
        return {
            'status': invoice.status, 'total': invoice.total_amount, 'paid': invoice.amount_paid,
            'balance': invoice.balance_due, 'deleted': invoice.is_deleted, 'due_date': invoice.due_date,
            'lines': list(invoice.items.order_by('id').values_list('id', 'description', 'unit_price', 'quantity')),
            'payments': list(Payment.objects.filter(invoice=invoice).order_by('id').values_list('id', 'amount')),
            'versions': invoice.versions.count(),
        }


# ── Every way of changing the invoice, as the screens and the API offer them ──

def _edit_invoice(t):
    return t.client.patch(f'{INVOICES}{t.invoice.id}/', {'due_date': '2027-01-31'}, format='json')


def _delete_invoice(t):
    return t.client.delete(f'{INVOICES}{t.invoice.id}/')


def _mark_paid(t):
    return t.client.post(f'{INVOICES}{t.invoice.id}/mark-paid/', {}, format='json')


def _set_status(t):
    return t.client.post(f'{INVOICES}{t.invoice.id}/update-status/', {'status': 'CANCELLED'}, format='json')


def _new_version(t):
    return t.client.post(f'{INVOICES}{t.invoice.id}/create-version/', {}, format='json')


def _add_line_action(t):
    body = {'description': 'Extra', 'quantity': 1, 'unit_price': '10.00'}
    return t.client.post(f'{INVOICES}{t.invoice.id}/add-item/', body, format='json')


def _add_line(t):
    body = {'invoice': t.invoice.id, 'description': 'Extra', 'quantity': 1, 'unit_price': '10.00'}
    return t.client.post(ITEMS, body, format='json')


def _edit_line(t):
    return t.client.patch(f'{ITEMS}{t.line.id}/', {'unit_price': '1.00'}, format='json')


def _delete_line(t):
    return t.client.delete(f'{ITEMS}{t.line.id}/')


def _record_payment(t):
    body = {'invoice': t.invoice.id, 'payment_date': date.today().isoformat(), 'amount': '100', 'payment_method': 'CASH'}
    return t.client.post(PAYMENTS, body, format='json')


def _edit_payment(t):
    return t.client.patch(f'{PAYMENTS}{t.payment.id}/', {'notes': 'changed'}, format='json')


def _delete_payment(t):
    return t.client.delete(f'{PAYMENTS}{t.payment.id}/')


EVERY_CHANGE = (
    ('edit the invoice', _edit_invoice),
    ('delete the invoice', _delete_invoice),
    ('mark it paid', _mark_paid),
    ('change its status', _set_status),
    ('make a new version', _new_version),
    ('add a line from the invoice', _add_line_action),
    ('add a line from the lines list', _add_line),
    ('change a line', _edit_line),
    ('delete a line', _delete_line),
    ('record a payment', _record_payment),
    ('change a payment', _edit_payment),
    ('delete a payment', _delete_payment),
)


class NobodyChangesAPackageInvoiceThroughTheGeneralScreensTests(InvoiceGuardBase):
    def test_every_change_is_refused_for_every_role_and_nothing_moves(self):
        before = self._state()
        for role in ALL_ROLES:
            for label, change in EVERY_CHANGE:
                with self.subTest(role=role, change=label):
                    self._login(role)

                    response = change(self)

                    if role in MONEY_ROLES:
                        self.assertEqual(response.status_code, 403, getattr(response, 'data', None))
                        self.assertIn(LOCKED, str(response.data['detail']))
                    else:
                        # They cannot even see the invoice, so for them it is not found (or refused when it is a create).
                        self.assertIn(response.status_code, (403, 404), getattr(response, 'data', None))
        self.assertEqual(self._state(), before)

    def test_the_owner_is_locked_out_too_and_the_refusal_says_where_to_go(self):
        self._owner()

        response = _record_payment(self)

        self.assertEqual(response.status_code, 403)
        self.assertIn("client's Private Package Sessions page", str(response.data['detail']))

    def test_a_line_cannot_be_moved_onto_a_package_invoice(self):
        self._login('STAFF')

        response = self.client.patch(f'{ITEMS}{self.ordinary_line.id}/', {'invoice': self.invoice.id}, format='json')

        self.assertEqual(response.status_code, 403, response.data)
        self.ordinary_line.refresh_from_db()
        self.assertEqual(self.ordinary_line.invoice_id, self.ordinary.id)
        self.assertEqual(self.invoice.items.count(), 1)

    def test_a_payment_cannot_be_moved_onto_a_package_invoice(self):
        self._login('STAFF')

        response = self.client.patch(f'{PAYMENTS}{self.ordinary_payment.id}/', {'invoice': self.invoice.id}, format='json')

        self.assertEqual(response.status_code, 403, response.data)
        self.ordinary_payment.refresh_from_db()
        self.assertEqual(self.ordinary_payment.invoice_id, self.ordinary.id)
        self.assertEqual(self._state()['paid'], Decimal('1000.00'))

    def test_a_line_or_payment_cannot_be_moved_off_a_package_invoice(self):
        self._login('STAFF')

        line = self.client.patch(f'{ITEMS}{self.line.id}/', {'invoice': self.ordinary.id}, format='json')
        payment = self.client.patch(f'{PAYMENTS}{self.payment.id}/', {'invoice': self.ordinary.id}, format='json')

        self.assertEqual((line.status_code, payment.status_code), (403, 403))
        self.line.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual((self.line.invoice_id, self.payment.invoice_id), (self.invoice.id, self.invoice.id))

    def test_a_payment_with_a_negative_amount_is_still_refused_before_anything_else(self):
        self._owner()

        response = self.client.post(PAYMENTS, {
            'invoice': self.invoice.id, 'payment_date': date.today().isoformat(), 'amount': '-100', 'payment_method': 'CASH',
        }, format='json')

        self.assertEqual(response.status_code, 400, response.data)

    def test_sending_the_invoice_by_email_is_not_a_change(self):
        self._login('STAFF')

        response = self.client.post(f'{INVOICES}{self.invoice.id}/send-email/', {}, format='json')

        self.assertNotIn(response.status_code, (403, 404), getattr(response, 'data', None))
        self.assertEqual(self._state()['payments'], [(self.payment.id, Decimal('1000.00'))])


class PackageScreensStillRecordTheMoneyTests(InvoiceGuardBase):
    def test_a_payment_from_the_package_screen_lands_on_the_invoice_and_in_the_history(self):
        staff = self._login('STAFF')

        self._pay(self.package, '500')

        self.assertEqual(self._state()['paid'], Decimal('1500.00'))
        entries = self._audit(self.package, 'PAYMENT_RECORDED')
        self.assertEqual(entries.count(), 2)                       # the 1,000 from setUp and this 500
        self.assertEqual(entries.last().user_id, staff.id)

    def test_a_refund_and_an_adjustment_from_the_package_screen_still_work_for_the_owner(self):
        self._owner()

        self._refund(self.package, '300')
        self._adjust(self.package, '200')

        self.assertEqual(self._audit(self.package, 'REFUND_ISSUED').count(), 1)
        self.assertEqual(self._audit(self.package, 'BALANCE_ADJUSTED').count(), 1)


# ── Who can read it ──────────────────────────────────────────────────────────

class WhoReadsAPackageInvoiceTests(InvoiceGuardBase):
    def test_the_people_who_may_record_payments_list_and_read_it(self):
        for role in MONEY_ROLES:
            with self.subTest(role):
                self._login(role)

                rows = {row['id']: row for row in self._rows(INVOICES)}

                self.assertTrue(rows[self.invoice.id]['is_private_package_invoice'])
                self.assertFalse(rows[self.ordinary.id]['is_private_package_invoice'])
                self.assertEqual(self.client.get(f'{INVOICES}{self.invoice.id}/').status_code, 200)
                self.assertIn(self.line.id, self._ids(ITEMS))
                self.assertIn(self.payment.id, self._ids(PAYMENTS))
                for tail in ('versions', 'audit-log'):
                    self.assertEqual(self.client.get(f'{INVOICES}{self.invoice.id}/{tail}/').status_code, 200, tail)

    def test_a_clinician_and_read_only_never_see_it_anywhere(self):
        for role in HIDDEN_ROLES:
            with self.subTest(role):
                self._login(role)

                self.assertNotIn(self.invoice.id, self._ids(INVOICES))
                self.assertNotIn(self.line.id, self._ids(ITEMS))
                self.assertNotIn(self.payment.id, self._ids(PAYMENTS))
                self.assertEqual(self.client.get(f'{INVOICES}{self.invoice.id}/').status_code, 404)
                self.assertEqual(self.client.get(f'{ITEMS}{self.line.id}/').status_code, 404)
                self.assertEqual(self.client.get(f'{PAYMENTS}{self.payment.id}/').status_code, 404)
                for tail in ('versions', 'audit-log'):
                    self.assertEqual(self.client.get(f'{INVOICES}{self.invoice.id}/{tail}/').status_code, 404, tail)

    def test_the_ordinary_invoice_stays_visible_to_everyone(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)

                self.assertIn(self.ordinary.id, self._ids(INVOICES))
                self.assertIn(self.ordinary_line.id, self._ids(ITEMS))
                self.assertIn(self.ordinary_payment.id, self._ids(PAYMENTS))
                self.assertEqual(self.client.get(f'{INVOICES}{self.ordinary.id}/').status_code, 200)

    def test_the_totals_and_the_outstanding_balance_leave_it_out_for_a_clinician(self):
        self._owner()
        owner_count = self.client.get(f'{INVOICES}stats/').data['count']
        owner_outstanding = self.client.get(f'{INVOICES}patient-outstanding/', {'patient_id': self.patient.id}).data
        self._login('PRACTITIONER')

        clinician_count = self.client.get(f'{INVOICES}stats/').data['count']
        clinician_outstanding = self.client.get(f'{INVOICES}patient-outstanding/', {'patient_id': self.patient.id}).data

        self.assertEqual((owner_count, clinician_count), (2, 1))
        self.assertEqual(len(owner_outstanding['previous_outstanding_balances']), 2)
        self.assertEqual(len(clinician_outstanding['previous_outstanding_balances']), 1)
        self.assertLess(
            Decimal(clinician_outstanding['patient_previous_outstanding_total']),
            Decimal(owner_outstanding['patient_previous_outstanding_total']),
        )

    def test_a_permission_group_decides_not_the_role_name(self):
        lead = self._group(self._user('lead@x.com', 'PRACTITIONER'), 'Lead clinician', patients='edit', invoices='edit')
        desk = self._group(self._user('desk@x.com', 'STAFF'), 'Desk, view only', patients='edit', invoices='view')

        self._as(lead)
        self.assertIn(self.invoice.id, self._ids(INVOICES))
        self._as(desk)
        self.assertNotIn(self.invoice.id, self._ids(INVOICES))

    def test_another_clinics_owner_sees_neither_invoice(self):
        self._login('OWNER', clinic=self.other_clinic)

        self.assertNotIn(self.invoice.id, self._ids(INVOICES))
        self.assertEqual(self.client.get(f'{INVOICES}{self.invoice.id}/').status_code, 404)


# ── Everything else is as it was ─────────────────────────────────────────────

class OrdinaryInvoicesAreUnchangedTests(InvoiceGuardBase):
    def test_front_desk_and_clinician_still_edit_an_ordinary_invoice_its_lines_and_payments(self):
        for role in ('STAFF', 'PRACTITIONER'):
            with self.subTest(role):
                self._login(role)

                edited = self.client.patch(f'{INVOICES}{self.ordinary.id}/', {'due_date': '2027-02-01'}, format='json')
                line = self.client.patch(f'{ITEMS}{self.ordinary_line.id}/', {'unit_price': '550.00'}, format='json')
                paid = self.client.post(PAYMENTS, {
                    'invoice': self.ordinary.id, 'payment_date': date.today().isoformat(), 'amount': '10', 'payment_method': 'CASH',
                }, format='json')

                self.assertEqual((edited.status_code, line.status_code, paid.status_code), (200, 200, 201), (edited.data, line.data))

    def test_an_ordinary_payment_can_still_be_changed_and_removed(self):
        self._login('STAFF')

        changed = self.client.patch(f'{PAYMENTS}{self.ordinary_payment.id}/', {'notes': 'checked'}, format='json')
        removed = self.client.delete(f'{PAYMENTS}{self.ordinary_payment.id}/')

        self.assertEqual((changed.status_code, removed.status_code), (200, 204))

    def test_a_new_ordinary_invoice_can_still_be_made(self):
        self._login('STAFF')

        response = self.client.post(INVOICES, {
            'patient': self.patient.id, 'clinic': self.clinic.id, 'invoice_date': date.today().isoformat(),
        }, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data['is_private_package_invoice'])
