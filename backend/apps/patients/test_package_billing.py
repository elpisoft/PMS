"""
Billing and payment integration, client concern 8.E, 2026-12-26.

The client's section E asks for six things. This file checks each one against the real API and the real billing code:

  1. An invoice is generated (or linked) when a package is purchased.
  2. Full and part payments are recorded through the existing payment system.
  3. Outstanding balances and the payment history are shown.
  4. Payment status (Unpaid / Partially paid / Paid) is tracked separately from package status
     (Pending / Active / Completed / Expired / Cancelled).
  5. Authorised refunds and payment adjustments are possible (Owner only, with a reason, nothing edited or deleted).
  6. The clinic can restrict the use of a package while payment is outstanding.

The owner's decisions behind it (2026-12-26): three payment rules (any time / after a first payment / only when fully paid,
checked only when an appointment is added to a package); a refund also lowers the package price by default; "payment
adjustment" means lowering what is owed, for the Owner only.

The six-session physiotherapy package used throughout costs 7,200.00.
"""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.billing.models import Invoice, InvoiceItem, Payment
from apps.clinical_templates.models import ClinicalNote, ClinicalTemplate
from apps.clinics.models import Clinic
from apps.patients.models import ClinicPackageSettings, PrivatePackageSession
from apps.patients.services import package_payment_rules as rules
from apps.patients.services import package_payment_service as money_service
from apps.patients.test_package_patient_assignment import ALL_ROLES, PACKAGES
from apps.patients.test_package_session_tracking import SessionTrackingTestBase

SETTINGS = '/api/package-settings/'
PAYMENTS = '/api/payments/'
PRICE = Decimal('7200.00')

PARTIAL_MESSAGE = 'needs a first payment'
FULL_MESSAGE = 'must be fully paid'


class MoneyTestBase(SessionTrackingTestBase):
    """A patient with a six-session physiotherapy package at 7,200.00, and an Owner signed in."""

    def setUp(self):
        super().setUp()
        self._emails = 0

    # ── who is signed in ─────────────────────────────────────────────────────
    def _login(self, role, clinic=None):
        self._emails += 1
        user = self._user(f'{role.lower()}-{self._emails}@x.com', role, clinic)
        self.client.force_authenticate(user)
        return user

    def _owner(self):
        self.client.force_authenticate(self.admin)

    # ── the money endpoints ──────────────────────────────────────────────────
    def _url(self, package, tail):
        return f'{PACKAGES}{package.id}/{tail}/'

    def _pay(self, package, amount, expect=201, method='CASH', **extra):
        body = {'amount': str(amount), 'payment_method': method, **extra}
        response = self.client.post(self._url(package, 'payments'), body, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _refund(self, package, amount, reason='Four sessions were not used.', expect=201, method='CASH', **extra):
        body = {'amount': str(amount), 'payment_method': method, 'reason': reason, **extra}
        response = self.client.post(self._url(package, 'refund'), body, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _adjust(self, package, amount, reason='Goodwill discount.', expect=201):
        response = self.client.post(self._url(package, 'adjust-balance'), {'amount': str(amount), 'reason': reason}, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _money(self, package, expect=200):
        response = self.client.get(self._url(package, 'payments'))
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response.data

    def _policy(self, value, expect=200):
        response = self.client.patch(SETTINGS, {'payment_policy': value}, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    # ── what the package reads ───────────────────────────────────────────────
    def _statuses(self, package):
        data = self._read(package)
        return data['payment_status'], data['package_status']

    def _invoice(self, package):
        return Invoice.objects.get(pk=PrivatePackageSession.objects.get(pk=package.pk).invoice_id)

    def _figures(self, package):
        invoice = self._invoice(package)
        return {
            'total': invoice.total_amount, 'paid': invoice.amount_paid, 'balance': invoice.balance_due,
            'status': invoice.status,
        }

    def _text(self, response):
        return str(response.data)

    def _audit(self, package, action):
        return package.audit_logs.filter(action=action).order_by('id')


# ── 1. An invoice is generated or linked when a package is purchased ─────────

class InvoiceIsLinkedTests(MoneyTestBase):
    def test_a_priced_package_gets_one_invoice_at_the_package_price(self):
        package = self._package()

        data = self._read(package)
        invoice = self._invoice(package)
        self.assertEqual(data['invoice'], invoice.id)
        self.assertEqual(Decimal(data['invoice_total']), PRICE)
        self.assertEqual(invoice.items.count(), 1)
        self.assertEqual(invoice.patient_id, self.patient.id)
        self.assertEqual(invoice.status, 'DRAFT')

    def test_a_free_package_has_no_invoice_and_nothing_to_pay(self):
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        package = self._add_package(free)

        data = self._read(package)
        self.assertIsNone(data['invoice'])
        self.assertEqual(data['payment_status'], 'NO_CHARGE')
        self.assertEqual(data['outstanding_amount'], '0.00')

    def test_buying_the_same_package_twice_makes_two_invoices(self):
        first, second = self._package(), self._package()

        self.assertNotEqual(self._invoice(first).id, self._invoice(second).id)

    def test_a_priced_package_whose_invoice_is_gone_is_unpaid_and_gets_a_new_invoice_with_its_first_payment(self):
        package = self._package()
        PrivatePackageSession.objects.filter(pk=package.pk).update(invoice=None)
        self.assertEqual(self._statuses(package), ('UNPAID', 'ACTIVE'))
        self.assertEqual(self._read(package)['outstanding_amount'], '7200.00')

        self._pay(package, '1000')

        invoice = self._invoice(package)
        self.assertEqual(invoice.total_amount, PRICE)
        self.assertEqual(invoice.amount_paid, Decimal('1000.00'))
        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'ACTIVE'))


# ── 2. Full and part payments, through the existing payment system ───────────

class RecordPaymentTests(MoneyTestBase):
    def test_a_part_payment_then_the_rest(self):
        package = self._package()

        self._pay(package, '3000')
        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'ACTIVE'))
        self.assertEqual(self._figures(package)['paid'], Decimal('3000.00'))
        self.assertEqual(self._figures(package)['balance'], Decimal('4200.00'))
        self.assertEqual(self._figures(package)['status'], 'PARTIALLY_PAID')

        self._pay(package, '4200', method='GCASH')
        self.assertEqual(self._statuses(package), ('PAID', 'ACTIVE'))
        self.assertEqual(self._figures(package)['balance'], Decimal('0.00'))
        self.assertEqual(self._figures(package)['status'], 'PAID')

    def test_a_full_payment_in_one_go(self):
        package = self._package()

        self._pay(package, '7200')

        self.assertEqual(self._statuses(package), ('PAID', 'ACTIVE'))

    def test_it_is_a_payment_of_the_existing_payment_system(self):
        package = self._package()
        response = self._pay(package, '1500', method='BANK_TRANSFER', reference_number='REF-77', bank_name='BDO', notes='First visit')

        payment = Payment.objects.get(invoice=self._invoice(package))
        self.assertEqual(payment.amount, Decimal('1500.00'))
        self.assertEqual(payment.payment_method, 'BANK_TRANSFER')
        self.assertEqual(payment.bank_name, 'BDO')
        self.assertEqual(payment.reference_number, 'REF-77')
        self.assertTrue(payment.receipt_number.startswith('RCP-'))
        self.assertEqual(payment.received_by_id, self.admin.id)
        self.assertEqual(response.data['payments'][0]['receipt_number'], payment.receipt_number)
        # and the generic payment list (the one Clients > Invoices uses) shows the same row
        listed = self.client.get(PAYMENTS, {'invoice': payment.invoice_id}).data
        rows = listed['results'] if isinstance(listed, dict) else listed
        self.assertEqual([r['receipt_number'] for r in rows], [payment.receipt_number])

    def test_the_invoice_gets_a_version_snapshot_and_the_package_history_a_line(self):
        package = self._package()
        invoice = self._invoice(package)
        before = invoice.versions.count()

        self._pay(package, '2000', notes='Cash at the desk')

        self.assertEqual(invoice.versions.count(), before + 1)
        entry = self._audit(package, 'PAYMENT_RECORDED').get()
        self.assertEqual(entry.user_id, self.admin.id)
        self.assertEqual(entry.changes['payment_note'], 'Cash at the desk')       # a note, not a reason
        self.assertEqual(entry.reason, '')
        self.assertEqual(entry.changes['amount'], '2000.00')
        self.assertEqual(entry.changes['balance_due'], '5200.00')
        self.assertEqual(entry.changes['payment_status'], 'PARTIALLY_PAID')
        self.assertTrue(entry.changes['receipt_number'].startswith('RCP-'))

    def test_more_than_the_balance_due_is_refused_and_nothing_is_recorded(self):
        package = self._package()
        self._pay(package, '3000')

        response = self._pay(package, '4200.01', expect=400)

        self.assertIn('more than the balance due', self._text(response))
        self.assertEqual(Payment.objects.filter(invoice=self._invoice(package)).count(), 1)
        self.assertEqual(self._figures(package)['paid'], Decimal('3000.00'))

    def test_a_package_that_is_already_paid_takes_no_more(self):
        package = self._package()
        self._pay(package, '7200')

        response = self._pay(package, '1', expect=400)

        self.assertIn('already fully paid', self._text(response))

    def test_bad_amounts_are_refused(self):
        package = self._package()
        for bad in ('0', '-5', 'abc', '10.005', '', None):
            with self.subTest(bad):
                body = {'payment_method': 'CASH'}
                if bad is not None:
                    body['amount'] = bad
                response = self.client.post(self._url(package, 'payments'), body, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Payment.objects.filter(invoice=self._invoice(package)).count(), 0)

    def test_a_method_or_bank_that_does_not_exist_is_refused(self):
        package = self._package()

        self._pay(package, '100', method='BARTER', expect=400)
        self._pay(package, '100', bank_name='NOT-A-BANK', expect=400)

    def test_a_payment_dated_in_the_future_is_refused_and_a_past_date_is_kept(self):
        package = self._package()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        last_week = (date.today() - timedelta(days=7)).isoformat()

        self._pay(package, '100', payment_date=tomorrow, expect=400)
        self._pay(package, '100', payment_date=last_week)

        self.assertEqual(Payment.objects.get(invoice=self._invoice(package)).payment_date, date.today() - timedelta(days=7))

    def test_a_free_package_cannot_take_a_payment(self):
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        package = self._add_package(free)

        response = self._pay(package, '100', expect=400)

        self.assertIn('no charge', self._text(response))

    def test_a_cancelled_invoice_cannot_take_a_payment(self):
        package = self._package()
        Invoice.objects.filter(pk=self._invoice(package).pk).update(status='CANCELLED')

        response = self._pay(package, '100', expect=400)

        self.assertIn('cancelled', self._text(response))

    def test_a_payment_can_still_be_recorded_on_a_cancelled_package(self):
        # Money received is a fact: the patient may still be paying for sessions used before the package was cancelled.
        package = self._package()
        self.client.patch(f'{PACKAGES}{package.id}/', {'status': 'CANCELLED'}, format='json')

        self._pay(package, '500')

        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'CANCELLED'))

    def test_two_payments_of_the_whole_balance_cannot_both_go_through(self):
        package = self._package()
        self._pay(package, '7200')

        self._pay(package, '7200', expect=400)

        self.assertEqual(Payment.objects.filter(invoice=self._invoice(package)).count(), 1)

    def test_a_failure_part_way_records_nothing(self):
        package = self._package()

        with mock.patch('apps.patients.services.package_payment_service._log', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self._pay(package, '1000')

        self.assertEqual(Payment.objects.filter(invoice=self._invoice(package)).count(), 0)
        self.assertEqual(self._figures(package)['paid'], Decimal('0.00'))
        self.assertEqual(self._statuses(package)[0], 'UNPAID')


class WhoMayRecordAPaymentTests(MoneyTestBase):
    """The client's table: the Owner, Branch Manager and Staff record payments; a Practitioner only views."""

    def setUp(self):
        super().setUp()
        self.package = self._package()

    def test_owner_branch_manager_staff_and_finance_may_record_a_payment(self):
        for role in ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'FINANCE'):
            with self.subTest(role):
                self._login(role)
                self._pay(self.package, '100')
        self.assertEqual(self._figures(self.package)['paid'], Decimal('400.00'))

    def test_a_practitioner_and_a_read_only_user_may_not(self):
        for role in ('PRACTITIONER', 'READ_ONLY'):
            with self.subTest(role):
                self._login(role)
                self._pay(self.package, '100', expect=403)
        self.assertEqual(self._figures(self.package)['paid'], Decimal('0.00'))

    def test_someone_who_is_not_signed_in_is_refused(self):
        self.client.force_authenticate(None)

        self._pay(self.package, '100', expect=401)

    def test_another_clinics_user_cannot_reach_the_package(self):
        self._login('OWNER', clinic=self.other_clinic)

        self._pay(self.package, '100', expect=404)
        self._money(self.package, expect=404)

    def test_a_branch_user_cannot_record_a_payment_for_another_branchs_patient(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        self._login('STAFF', clinic=branch)

        self._pay(self.package, '100', expect=404)

    def test_the_people_who_may_record_a_payment_can_read_the_history(self):
        """
        Superseded (2026-12-27, client concern 8.F): in 8.E every role that could open invoices could read the payment
        history, which let a Practitioner read every payment and refund. The history is now read by the same people who
        may record a payment (invoices: edit); the clinician's view is in test_package_dashboard.py.
        """
        for role, expected in (
            ('OWNER', 200), ('BRANCH_MANAGER', 200), ('STAFF', 200), ('FINANCE', 200), ('PRACTITIONER', 403), ('READ_ONLY', 403),
        ):
            with self.subTest(role):
                self._login(role)
                self._money(self.package, expect=expected)


# ── 3. Outstanding balances and payment history ──────────────────────────────

class OutstandingAndHistoryTests(MoneyTestBase):
    def test_the_package_shows_what_is_still_owed(self):
        package = self._package()
        self._pay(package, '2500')

        data = self._read(package)

        self.assertEqual(data['outstanding_amount'], '4700.00')
        self.assertEqual(data['invoice_amount_paid'], '2500.00')
        self.assertEqual(data['refunded_amount'], '0.00')

    def test_the_history_lists_every_payment_newest_first_with_its_receipt(self):
        package = self._package()
        self._pay(package, '1000', payment_date=(date.today() - timedelta(days=3)).isoformat(), notes='Deposit')
        self._pay(package, '2000', method='GCASH', reference_number='G-1')

        money = self._money(package)

        self.assertEqual([p['amount'] for p in money['payments']], ['2000.00', '1000.00'])
        newest = money['payments'][0]
        self.assertEqual(newest['kind'], 'PAYMENT')
        self.assertEqual(newest['method_display'], 'GCash')
        self.assertEqual(newest['reference_number'], 'G-1')
        self.assertTrue(newest['receipt_number'].startswith('RCP-'))
        self.assertTrue(newest['received_by_name'])
        self.assertEqual(money['payments'][1]['notes'], 'Deposit')

    def test_the_summary_adds_up(self):
        package = self._package()
        self._pay(package, '3000')

        summary = self._money(package)['summary']

        self.assertEqual(summary['price'], '7200.00')
        self.assertEqual(summary['invoice_total'], '7200.00')
        self.assertEqual(summary['received'], '3000.00')
        self.assertEqual(summary['refunded'], '0.00')
        self.assertEqual(summary['paid'], '3000.00')
        self.assertEqual(summary['outstanding'], '4200.00')
        self.assertEqual(summary['payment_status'], 'PARTIALLY_PAID')
        self.assertTrue(summary['invoice_number'].startswith('INV-'))

    def test_a_package_with_no_payments_has_an_empty_history(self):
        package = self._package()

        money = self._money(package)

        self.assertEqual(money['payments'], [])
        self.assertEqual(money['adjustments'], [])

    def test_a_free_package_has_an_empty_history_and_no_invoice_number(self):
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        package = self._add_package(free)

        money = self._money(package)

        self.assertEqual(money['payments'], [])
        self.assertIsNone(money['summary']['invoice_number'])
        self.assertEqual(money['summary']['payment_status'], 'NO_CHARGE')

    def test_each_purchase_keeps_its_own_history(self):
        first, second = self._package(), self._package()
        self._pay(first, '1000')
        self._pay(second, '500')

        self.assertEqual([p['amount'] for p in self._money(first)['payments']], ['1000.00'])
        self.assertEqual([p['amount'] for p in self._money(second)['payments']], ['500.00'])

    def test_the_package_history_names_every_money_action(self):
        package = self._package()
        self._pay(package, '3000')
        self._refund(package, '1000')
        self._adjust(package, '200')

        history = self.client.get(self._url(package, 'history')).data

        names = {row['action']: row['action_display'] for row in history}
        self.assertEqual(names['PAYMENT_RECORDED'], 'Payment Recorded')
        self.assertEqual(names['REFUND_ISSUED'], 'Refund Issued')
        self.assertEqual(names['BALANCE_ADJUSTED'], 'Balance Adjusted')

    def test_listing_packages_does_not_run_a_query_per_package(self):
        package = self._package()
        self._pay(package, '1000')
        self._refund(package, '200', lower_price=False)
        with CaptureQueriesContext(connection) as few:
            self.client.get(PACKAGES, {'patient': self.patient.id})
        for _ in range(4):
            other = self._package()
            self._pay(other, '500')
            self._refund(other, '100', lower_price=False)

        with CaptureQueriesContext(connection) as more:
            response = self.client.get(PACKAGES, {'patient': self.patient.id})

        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(more), len(few))


# ── 4. Payment status is separate from package status ────────────────────────

class StatusesAreSeparateTests(MoneyTestBase):
    def test_every_payment_state_with_an_active_package(self):
        package = self._package()
        self.assertEqual(self._statuses(package), ('UNPAID', 'ACTIVE'))
        self._pay(package, '1')
        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'ACTIVE'))
        self._pay(package, '7199')
        self.assertEqual(self._statuses(package), ('PAID', 'ACTIVE'))

    def test_a_cancelled_package_keeps_its_own_payment_state(self):
        paid, unpaid = self._package(), self._package()
        self._pay(paid, '7200')
        for package in (paid, unpaid):
            self.client.patch(f'{PACKAGES}{package.id}/', {'status': 'CANCELLED'}, format='json')

        self.assertEqual(self._statuses(paid), ('PAID', 'CANCELLED'))
        self.assertEqual(self._statuses(unpaid), ('UNPAID', 'CANCELLED'))

    def test_marking_it_completed_by_hand_shows_completed(self):
        package = self._package()
        self.client.patch(f'{PACKAGES}{package.id}/', {'status': 'COMPLETED'}, format='json')

        self.assertEqual(self._statuses(package), ('UNPAID', 'COMPLETED'))

    def test_a_package_whose_sessions_are_all_used_is_completed_by_itself(self):
        package = self._package(sessions=2)
        for _ in range(2):
            self._complete(self._held(package, self.shoulder))

        self.assertEqual(self._read(package)['status'], 'ACTIVE')            # the stored status was never touched
        self.assertEqual(self._statuses(package), ('UNPAID', 'COMPLETED'))

    def test_booked_sessions_that_are_not_completed_do_not_complete_it(self):
        package = self._package(sessions=2)
        for _ in range(2):
            self._held(package, self.shoulder)

        self.assertEqual(self._statuses(package), ('UNPAID', 'ACTIVE'))

    def test_a_package_past_its_last_day_is_expired(self):
        package = self._package()
        PrivatePackageSession.objects.filter(pk=package.pk).update(expires_on=date.today() - timedelta(days=1))

        data = self._read(package)
        self.assertEqual((data['payment_status'], data['package_status']), ('UNPAID', 'EXPIRED'))
        self.assertTrue(data['is_expired'])

    def test_the_last_day_itself_is_not_yet_expired(self):
        package = self._package()
        PrivatePackageSession.objects.filter(pk=package.pk).update(expires_on=date.today())

        self.assertEqual(self._statuses(package)[1], 'ACTIVE')

    def test_the_order_is_cancelled_then_completed_then_expired_then_pending_then_active(self):
        today = date.today()
        past = today - timedelta(days=1)
        cases = [
            # stored, expires_on, purchased, completed, blocked -> shown
            ('CANCELLED', past, 6, 6, True, 'CANCELLED'),
            ('COMPLETED', past, 6, 0, True, 'COMPLETED'),
            ('ACTIVE', past, 6, 6, True, 'COMPLETED'),
            ('ACTIVE', past, 6, 2, True, 'EXPIRED'),
            ('ACTIVE', None, 6, 2, True, 'PENDING'),
            ('ACTIVE', None, 6, 2, False, 'ACTIVE'),
            ('ACTIVE', today, 6, 0, False, 'ACTIVE'),
        ]
        for stored, expires_on, purchased, completed, blocked, shown in cases:
            with self.subTest(stored=stored, expires_on=expires_on, completed=completed, blocked=blocked):
                self.assertEqual(rules.package_status(stored, expires_on, today, purchased, completed, blocked), shown)

    def test_nothing_is_completed_by_a_package_with_no_sessions(self):
        self.assertEqual(rules.package_status('ACTIVE', None, date.today(), 0, 0, False), 'ACTIVE')

    def test_payment_status_comes_from_the_amounts_not_the_invoice_status_word(self):
        package = self._package()
        invoice = self._invoice(package)
        Invoice.objects.filter(pk=invoice.pk).update(status='OVERDUE')

        self.assertEqual(self._statuses(package)[0], 'UNPAID')
        self._pay(package, '100')
        self.assertEqual(self._statuses(package)[0], 'PARTIALLY_PAID')

    def test_an_invoice_marked_paid_by_hand_reads_as_paid(self):
        package = self._package()
        self._invoice(package).mark_paid()

        self.assertEqual(self._statuses(package)[0], 'PAID')

    def test_a_cancelled_invoice_with_nothing_paid_owes_nothing(self):
        package = self._package()
        Invoice.objects.filter(pk=self._invoice(package).pk).update(status='CANCELLED')

        data = self._read(package)
        self.assertEqual((data['payment_status'], data['outstanding_amount']), ('NO_CHARGE', '0.00'))


# ── 6. The clinic can restrict use while payment is outstanding ──────────────

class PaymentPolicySettingTests(MoneyTestBase):
    def test_the_default_is_that_a_package_can_be_used_whatever_has_been_paid(self):
        self.assertEqual(self.client.get(SETTINGS).data['payment_policy'], 'ANY')

    def test_reading_packages_never_creates_the_settings_row(self):
        self._package()

        self.client.get(PACKAGES, {'patient': self.patient.id})

        self.assertFalse(ClinicPackageSettings.objects.filter(clinic=self.clinic).exists())

    def test_the_three_choices_can_be_saved(self):
        for value in ('PARTIAL', 'FULL', 'ANY'):
            with self.subTest(value):
                self.assertEqual(self._policy(value).data['payment_policy'], value)
                self.assertEqual(self.client.get(SETTINGS).data['payment_policy'], value)

    def test_a_choice_that_does_not_exist_is_refused(self):
        self._policy('SOMETIMES', expect=400)

        self.assertEqual(self.client.get(SETTINGS).data['payment_policy'], 'ANY')

    def test_saving_it_leaves_the_no_show_rule_alone_and_remembers_who_changed_it(self):
        self._set_rule('RETURNS')
        self._policy('FULL')

        data = self.client.get(SETTINGS).data
        self.assertEqual((data['no_show_policy'], data['payment_policy']), ('RETURNS', 'FULL'))
        self.assertTrue(data['modified_by_name'])

    def test_saving_the_no_show_rule_leaves_the_payment_rule_alone(self):
        self._policy('PARTIAL')

        self._set_rule('RETURNS')

        self.assertEqual(self.client.get(SETTINGS).data['payment_policy'], 'PARTIAL')

    def test_owner_and_branch_manager_may_change_it_and_staff_may_not(self):
        for role, expected in (('OWNER', 200), ('BRANCH_MANAGER', 200), ('STAFF', 403), ('PRACTITIONER', 403)):
            with self.subTest(role):
                self._login(role)
                self.client.patch(SETTINGS, {'payment_policy': 'FULL'}, format='json')
                self.assertEqual(self.client.patch(SETTINGS, {'payment_policy': 'PARTIAL'}, format='json').status_code, expected)

    def test_everyone_signed_in_can_read_it(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)
                self.assertEqual(self.client.get(SETTINGS).status_code, 200)


class PaymentPolicyTests(MoneyTestBase):
    """The rule is checked when an appointment is added to the package, and nowhere else."""

    def _try(self, package):
        return self._assign(package, self._appointment_in(self.shoulder), expect=400)

    def test_any_time_is_how_packages_always_worked(self):
        package = self._package()                      # nothing paid, rule not set

        self._held(package, self.shoulder)

        self.assertEqual(self._counts(package)['booked'], 1)

    def test_after_a_first_payment_an_unpaid_package_is_refused(self):
        self._policy('PARTIAL')
        package = self._package()
        appointment = self._appointment_in(self.shoulder)

        response = self._assign(package, appointment, expect=400)

        self.assertIn(PARTIAL_MESSAGE, self._text(response))
        self.assertEqual(self._counts(package)['booked'], 0)
        self.assertEqual(self._actions(package), ['CREATED'])             # nothing was written

    def test_after_a_first_payment_a_part_paid_package_can_be_used(self):
        self._policy('PARTIAL')
        package = self._package()
        self._pay(package, '1')

        self._held(package, self.shoulder)

        self.assertEqual(self._counts(package)['booked'], 1)

    def test_only_when_fully_paid_refuses_unpaid_and_part_paid(self):
        self._policy('FULL')
        package = self._package()
        self.assertIn(FULL_MESSAGE, self._text(self._try(package)))
        self._pay(package, '7199')

        self.assertIn(FULL_MESSAGE, self._text(self._try(package)))
        self.assertEqual(self._counts(package)['booked'], 0)

    def test_only_when_fully_paid_accepts_a_fully_paid_package(self):
        self._policy('FULL')
        package = self._package()
        self._pay(package, '7200')

        self._held(package, self.shoulder)

        self.assertEqual(self._counts(package)['booked'], 1)

    def test_the_package_reads_pending_with_the_reason_until_the_rule_is_met(self):
        self._policy('FULL')
        package = self._package()

        data = self._read(package)
        self.assertEqual(data['package_status'], 'PENDING')
        self.assertIn(FULL_MESSAGE, data['payment_block_reason'])
        self.assertEqual(data['status'], 'ACTIVE')                         # the stored status is untouched

        self._pay(package, '7200')
        data = self._read(package)
        self.assertEqual(data['package_status'], 'ACTIVE')
        self.assertIsNone(data['payment_block_reason'])

    def test_a_part_paid_package_is_pending_under_full_and_active_under_partial(self):
        package = self._package()
        self._pay(package, '100')

        self._policy('FULL')
        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'PENDING'))
        self._policy('PARTIAL')
        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'ACTIVE'))

    def test_a_package_with_no_charge_is_never_held_back(self):
        self._policy('FULL')
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        package = self._add_package(free)

        self.assertEqual(self._statuses(package), ('NO_CHARGE', 'ACTIVE'))
        self._held(package, self.shoulder)

    def test_a_package_with_no_invoice_counts_as_unpaid(self):
        self._policy('PARTIAL')
        package = self._package()
        PrivatePackageSession.objects.filter(pk=package.pk).update(invoice=None)

        self.assertIn(PARTIAL_MESSAGE, self._text(self._try(package)))

    def test_the_rule_never_stops_an_appointment_being_completed(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)      # added while the rule was "any time"
        self._policy('FULL')

        self._complete(appointment)

        self.assertEqual(self._counts(package)['completed'], 1)

    def test_it_never_stops_a_clinical_note_being_saved(self):
        # A saved clinical note completes the appointment (client concern 8.D); payment must never get in its way.
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._policy('FULL')
        template = ClinicalTemplate.objects.create(
            name='SOAP', clinic=self.clinic, created_by=self.admin, is_active=True, structure={'sections': []},
        )

        ClinicalNote.objects.create(
            patient=self.patient, clinic=self.clinic, appointment=appointment, template=template,
            date=date.today(), created_by=self.practitioner_user, practitioner=self.practitioner, status='drafted',
        )

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'COMPLETED')
        self.assertEqual(self._counts(package)['completed'], 1)

    def test_it_never_stops_an_appointment_being_rescheduled_or_cancelled(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._policy('FULL')

        appointment.date = date.today() + timedelta(days=5)
        appointment.save()
        self._cancel(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})

    def test_sessions_already_added_stand_when_the_rule_is_tightened(self):
        package = self._package()
        first = self._held(package, self.shoulder)
        second = self._held(package, self.knee)

        self._policy('FULL')

        self.assertEqual(self._counts(package)['booked'], 2)
        self.assertEqual(sorted(u['appointment'] for u in self._used_sessions(package)), sorted([first.id, second.id]))

    def test_taking_an_appointment_out_of_the_package_is_never_blocked(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._policy('FULL')

        response = self.client.post(self._url(package, 'unassign-appointment'), {'appointment': appointment.id}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self._counts(package)['booked'], 0)

    def test_changing_the_rule_applies_to_the_next_appointment_added(self):
        package = self._package()
        self._held(package, self.shoulder)                  # any time
        self._policy('FULL')
        self._try(package)                                  # now refused
        self._policy('ANY')

        self._held(package, self.knee)                      # and allowed again

        self.assertEqual(self._counts(package)['booked'], 2)

    def test_paying_unblocks_the_package(self):
        self._policy('PARTIAL')
        package = self._package()
        self._try(package)

        self._pay(package, '500')
        self._held(package, self.shoulder)

        self.assertEqual(self._counts(package)['booked'], 1)

    def test_a_refund_that_keeps_the_price_can_hold_a_package_back_again(self):
        self._policy('FULL')
        package = self._package()
        self._pay(package, '7200')
        self._held(package, self.shoulder)

        self._refund(package, '1000', lower_price=False)

        self.assertEqual(self._statuses(package), ('PARTIALLY_PAID', 'PENDING'))
        self.assertIn(FULL_MESSAGE, self._text(self._try(package)))

    def test_a_refund_that_lowers_the_price_leaves_a_paid_package_usable(self):
        self._policy('FULL')
        package = self._package()
        self._pay(package, '7200')

        self._refund(package, '4800')                       # the default: the price comes down with it

        self.assertEqual(self._statuses(package), ('PAID', 'ACTIVE'))
        self._held(package, self.shoulder)

    def test_the_rule_of_the_main_clinic_applies_to_a_package_of_a_branch(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        package = self._package()
        PrivatePackageSession.objects.filter(pk=package.pk).update(clinic=branch)
        self._policy('FULL')

        self.assertEqual(self._statuses(package)[1], 'PENDING')

    def test_another_clinics_rule_does_not_apply(self):
        ClinicPackageSettings.objects.create(clinic=self.other_clinic, payment_policy='FULL')
        package = self._package()

        self._held(package, self.shoulder)


# ── 5. Authorised refunds ────────────────────────────────────────────────────

class RefundTests(MoneyTestBase):
    """The client's example: a 7,200.00 package, 2 of 6 sessions used, 4 unused sessions refunded (4,800.00)."""

    def setUp(self):
        super().setUp()
        self.package = self._package()
        self._pay(self.package, '7200')

    def test_a_refund_of_the_unused_sessions_leaves_nothing_owed(self):
        self._refund(self.package, '4800')

        figures = self._figures(self.package)
        self.assertEqual(figures['total'], Decimal('2400.00'))
        self.assertEqual(figures['paid'], Decimal('2400.00'))
        self.assertEqual(figures['balance'], Decimal('0.00'))
        self.assertEqual(figures['status'], 'PAID')
        self.assertEqual(self._statuses(self.package), ('PAID', 'ACTIVE'))

    def test_the_refund_is_a_negative_row_of_the_existing_payment_system(self):
        self._refund(self.package, '4800', method='GCASH', reference_number='RF-1')

        row = Payment.objects.filter(invoice=self._invoice(self.package), amount__lt=0).get()
        self.assertEqual(row.amount, Decimal('-4800.00'))
        self.assertEqual(row.payment_method, 'GCASH')
        self.assertEqual(row.reference_number, 'RF-1')
        self.assertEqual(row.received_by_id, self.admin.id)
        self.assertTrue(row.receipt_number.startswith('RCP-'))
        self.assertTrue(row.notes.startswith('Refund: '))

    def test_the_invoice_shows_a_refund_line_and_keeps_the_original_line(self):
        self._refund(self.package, '4800', reason='Four sessions were not used.')

        lines = list(self._invoice(self.package).items.order_by('id').values_list('description', 'total'))
        self.assertEqual(lines[0], ('Package: 6 Physiotherapy Sessions', Decimal('7200.00')))
        self.assertEqual(lines[1], ('Refund: Four sessions were not used.', Decimal('-4800.00')))

    def test_the_history_shows_the_refund_and_what_lowered_the_price(self):
        self._refund(self.package, '4800')

        money = self._money(self.package)

        self.assertEqual([(p['kind'], p['amount']) for p in money['payments']], [('REFUND', '-4800.00'), ('PAYMENT', '7200.00')])
        self.assertEqual([(a['description'], a['amount']) for a in money['adjustments']],
                         [('Refund: Four sessions were not used.', '-4800.00')])
        summary = money['summary']
        self.assertEqual((summary['price'], summary['invoice_total'], summary['received'], summary['refunded'], summary['paid']),
                         ('7200.00', '2400.00', '7200.00', '4800.00', '2400.00'))
        self.assertEqual(self._read(self.package)['refunded_amount'], '4800.00')

    def test_keeping_the_price_makes_the_unpaid_amount_show_again(self):
        # For a payment that was entered by mistake: the money goes back, the price is unchanged.
        self._refund(self.package, '4800', lower_price=False)

        figures = self._figures(self.package)
        self.assertEqual((figures['total'], figures['paid'], figures['balance']), (PRICE, Decimal('2400.00'), Decimal('4800.00')))
        self.assertEqual(figures['status'], 'PARTIALLY_PAID')
        self.assertEqual(self._statuses(self.package), ('PARTIALLY_PAID', 'ACTIVE'))
        self.assertEqual(self._money(self.package)['adjustments'], [])

    def test_refunding_everything_and_the_price_voids_the_sale(self):
        self._refund(self.package, '7200')

        figures = self._figures(self.package)
        self.assertEqual((figures['total'], figures['paid'], figures['balance']), (Decimal('0.00'), Decimal('0.00'), Decimal('0.00')))
        self.assertEqual(figures['status'], 'CANCELLED')
        self.assertEqual(self._statuses(self.package), ('NO_CHARGE', 'ACTIVE'))

    def test_refunding_everything_but_keeping_the_price_makes_it_unpaid_again(self):
        self._refund(self.package, '7200', lower_price=False)

        self.assertEqual(self._figures(self.package)['status'], 'DRAFT')
        self.assertEqual(self._statuses(self.package), ('UNPAID', 'ACTIVE'))
        self.assertEqual(self._read(self.package)['outstanding_amount'], '7200.00')

    def test_refunds_add_up_and_never_exceed_what_was_paid(self):
        self._refund(self.package, '4800')
        self._refund(self.package, '2000')

        response = self._refund(self.package, '500', expect=400)

        self.assertIn('more than the amount paid', self._text(response))
        self.assertEqual(self._figures(self.package)['paid'], Decimal('400.00'))

    def test_more_than_was_paid_is_refused_and_nothing_changes(self):
        before = (self._figures(self.package), Payment.objects.count(), InvoiceItem.objects.count())

        response = self._refund(self.package, '7200.01', expect=400)

        self.assertIn('more than the amount paid', self._text(response))
        self.assertEqual((self._figures(self.package), Payment.objects.count(), InvoiceItem.objects.count()), before)

    def test_nothing_to_refund_on_an_unpaid_package(self):
        unpaid = self._package()

        response = self._refund(unpaid, '100', expect=400)

        self.assertIn('nothing to refund', self._text(response))

    def test_a_free_package_has_nothing_to_refund(self):
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        package = self._add_package(free)

        self._refund(package, '100', expect=400)

    def test_a_reason_is_required(self):
        for reason in ('', '   ', None):
            with self.subTest(reason):
                body = {'amount': '100', 'payment_method': 'CASH'}
                if reason is not None:
                    body['reason'] = reason
                response = self.client.post(self._url(self.package, 'refund'), body, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Payment.objects.filter(amount__lt=0).count(), 0)

    def test_a_reason_that_is_too_long_is_refused(self):
        self._refund(self.package, '100', reason='x' * 501, expect=400)

    def test_bad_amounts_and_methods_are_refused(self):
        for body in (
            {'amount': '0', 'payment_method': 'CASH', 'reason': 'x'},
            {'amount': '-100', 'payment_method': 'CASH', 'reason': 'x'},
            {'amount': '1.234', 'payment_method': 'CASH', 'reason': 'x'},
            {'amount': '100', 'payment_method': 'BARTER', 'reason': 'x'},
            {'amount': '100', 'reason': 'x'},
        ):
            with self.subTest(body):
                self.assertEqual(self.client.post(self._url(self.package, 'refund'), body, format='json').status_code, 400)

    def test_lowering_the_price_cannot_take_an_overpaid_invoice_below_zero(self):
        # An invoice paid beyond its total (possible before 8.E): a refund of the excess keeps the price.
        cheap = self._template(name='Cheap', price=Decimal('1000'), items=[(self.physio, 1)])
        package = self._add_package(cheap)
        Payment.objects.create(
            invoice=self._invoice(package), payment_date=date.today(), amount=Decimal('1500'),
            payment_method='CASH', received_by=self.admin,
        )

        response = self._refund(package, '1200', expect=400)
        self.assertIn('more than the invoice total', self._text(response))
        self._refund(package, '500', lower_price=False)

        self.assertEqual(self._statuses(package)[0], 'PAID')

    def test_the_package_history_records_who_why_how_much_and_where_it_stands(self):
        self._refund(self.package, '4800', reason='Four sessions were not used.', reference_number='RF-9')

        entry = self._audit(self.package, 'REFUND_ISSUED').get()
        self.assertEqual(entry.user_id, self.admin.id)
        self.assertEqual(entry.reason, 'Four sessions were not used.')
        self.assertEqual(entry.changes['amount'], '4800.00')
        self.assertEqual(entry.changes['lowered_price'], True)
        self.assertEqual(entry.changes['invoice_total_before'], '7200.00')
        self.assertEqual(entry.changes['invoice_total'], '2400.00')
        self.assertEqual(entry.changes['balance_due'], '0.00')
        self.assertEqual(entry.changes['reference_number'], 'RF-9')
        self.assertTrue(entry.changes['receipt_number'].startswith('RCP-'))

    def test_the_invoice_gets_a_version_snapshot(self):
        invoice = self._invoice(self.package)
        before = invoice.versions.count()

        self._refund(self.package, '4800')

        self.assertEqual(invoice.versions.count(), before + 1)

    def test_a_failure_part_way_changes_nothing(self):
        before = (self._figures(self.package), Payment.objects.count(), InvoiceItem.objects.count())

        with mock.patch('apps.patients.services.package_payment_service._snapshot', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self._refund(self.package, '4800')

        self.assertEqual((self._figures(self.package), Payment.objects.count(), InvoiceItem.objects.count()), before)
        self.assertFalse(self._audit(self.package, 'REFUND_ISSUED').exists())

    def test_only_the_owner_may_refund(self):
        for role in ('BRANCH_MANAGER', 'STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY'):
            with self.subTest(role):
                self._login(role)
                self._refund(self.package, '100', expect=403)
        self.assertEqual(Payment.objects.filter(amount__lt=0).count(), 0)
        self._owner()
        self._refund(self.package, '100')

    def test_someone_who_is_not_signed_in_is_refused(self):
        self.client.force_authenticate(None)

        self._refund(self.package, '100', expect=401)

    def test_another_clinics_owner_cannot_refund(self):
        self._login('OWNER', clinic=self.other_clinic)

        self._refund(self.package, '100', expect=404)


# ── 5. Authorised adjustments: lowering what is owed ─────────────────────────

class AdjustBalanceTests(MoneyTestBase):
    def setUp(self):
        super().setUp()
        self.package = self._package()

    def test_an_owner_can_take_an_amount_off_an_unpaid_package(self):
        self._adjust(self.package, '1200', reason='Goodwill discount.')

        figures = self._figures(self.package)
        self.assertEqual((figures['total'], figures['paid'], figures['balance']), (Decimal('6000.00'), Decimal('0.00'), Decimal('6000.00')))
        self.assertEqual(self._statuses(self.package), ('UNPAID', 'ACTIVE'))
        self.assertEqual(self._read(self.package)['outstanding_amount'], '6000.00')

    def test_it_is_a_line_of_minus_the_amount_and_the_original_line_stays(self):
        self._adjust(self.package, '1200', reason='Goodwill discount.')

        lines = list(self._invoice(self.package).items.order_by('id').values_list('description', 'total'))
        self.assertEqual(lines, [('Package: 6 Physiotherapy Sessions', Decimal('7200.00')), ('Adjustment: Goodwill discount.', Decimal('-1200.00'))])
        self.assertEqual(self._money(self.package)['adjustments'][0]['amount'], '-1200.00')

    def test_no_money_moves(self):
        self._adjust(self.package, '1200')

        self.assertEqual(Payment.objects.count(), 0)

    def test_it_can_settle_a_part_paid_package(self):
        self._pay(self.package, '3000')

        self._adjust(self.package, '4200')

        self.assertEqual(self._statuses(self.package), ('PAID', 'ACTIVE'))
        self.assertEqual(self._figures(self.package)['total'], Decimal('3000.00'))

    def test_it_can_never_take_the_price_below_what_was_paid(self):
        self._pay(self.package, '3000')

        response = self._adjust(self.package, '4200.01', expect=400)

        self.assertIn('more than what is still owed', self._text(response))
        self.assertEqual(self._figures(self.package)['total'], PRICE)

    def test_writing_off_an_unpaid_package_entirely_voids_the_invoice_and_leaves_no_charge(self):
        self._adjust(self.package, '7200')

        self.assertEqual(self._figures(self.package)['status'], 'CANCELLED')
        self.assertEqual(self._statuses(self.package), ('NO_CHARGE', 'ACTIVE'))

    def test_a_reason_is_required(self):
        for reason in ('', '   ', None):
            with self.subTest(reason):
                body = {'amount': '100'}
                if reason is not None:
                    body['reason'] = reason
                self.assertEqual(self.client.post(self._url(self.package, 'adjust-balance'), body, format='json').status_code, 400)
        self.assertEqual(self._figures(self.package)['total'], PRICE)

    def test_bad_amounts_are_refused(self):
        for amount in ('0', '-1', 'abc', '1.999'):
            with self.subTest(amount):
                self._adjust(self.package, amount, expect=400)

    def test_a_free_or_cancelled_invoice_has_nothing_to_adjust(self):
        free = self._template(name='Free assessment', price=Decimal('0'), items=[(self.physio, 1)])
        self._adjust(self._add_package(free), '10', expect=400)
        Invoice.objects.filter(pk=self._invoice(self.package).pk).update(status='CANCELLED')

        self._adjust(self.package, '10', expect=400)

    def test_the_package_history_and_the_invoice_record_it(self):
        invoice = self._invoice(self.package)
        before = invoice.versions.count()

        self._adjust(self.package, '1200', reason='Goodwill discount.')

        entry = self._audit(self.package, 'BALANCE_ADJUSTED').get()
        self.assertEqual((entry.user_id, entry.reason), (self.admin.id, 'Goodwill discount.'))
        self.assertEqual((entry.changes['amount'], entry.changes['invoice_total_before'], entry.changes['invoice_total']),
                         ('1200.00', '7200.00', '6000.00'))
        self.assertEqual(invoice.versions.count(), before + 1)

    def test_only_the_owner_may_adjust(self):
        for role in ('BRANCH_MANAGER', 'STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY'):
            with self.subTest(role):
                self._login(role)
                self._adjust(self.package, '100', expect=403)
        self.assertEqual(self._figures(self.package)['total'], PRICE)

    def test_a_failure_part_way_changes_nothing(self):
        with mock.patch('apps.patients.services.package_payment_service._snapshot', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self._adjust(self.package, '100')

        self.assertEqual(self._figures(self.package)['total'], PRICE)
        self.assertFalse(self._audit(self.package, 'BALANCE_ADJUSTED').exists())

    def test_a_later_price_edit_before_any_payment_keeps_the_adjustment_line(self):
        self._adjust(self.package, '1200')

        self.client.patch(f'{PACKAGES}{self.package.id}/', {'price': '8000'}, format='json')

        self.assertEqual(self._figures(self.package)['total'], Decimal('6800.00'))      # 8,000 less the 1,200 adjustment


# ── The service keeps the rules itself, not only the API in front of it ──────

class ServiceKeepsItsOwnRulesTests(MoneyTestBase):
    """
    The API checks the reason and fills in the "lower the price" box before the service runs, so the tests above cannot
    tell whether the service holds the same rules. A management command, a shell session or a later screen would call
    the service directly, so these tests do. The deliberate-breaks run of 2026-12-27 found both rules could be switched
    off in the service with every API test still passing; these tests close that gap.
    """

    def setUp(self):
        super().setUp()
        self.package = self._package()

    def _refund_now(self, **fields):
        data = {'amount': '100', 'payment_method': 'CASH', 'reason': 'Four sessions were not used.', **fields}
        return money_service.refund_package(self.admin, self.package, {k: v for k, v in data.items() if v is not None})

    def _adjust_now(self, **fields):
        data = {'amount': '100', 'reason': 'Goodwill discount.', **fields}
        return money_service.adjust_balance(self.admin, self.package, {k: v for k, v in data.items() if v is not None})

    # ── A reason is always required ──────────────────────────────────────────
    def test_a_refund_without_a_reason_is_refused_by_the_service_itself(self):
        self._pay(self.package, '7200')

        for reason in ('', '   ', None):
            with self.subTest(reason):
                with self.assertRaises(ValidationError) as caught:
                    self._refund_now(reason=reason)
                self.assertIn('A reason is required', str(caught.exception.detail['reason']))

        self.assertEqual(Payment.objects.filter(amount__lt=0).count(), 0)
        self.assertEqual(self._figures(self.package)['total'], PRICE)
        self.assertFalse(self._audit(self.package, 'REFUND_ISSUED').exists())

    def test_an_adjustment_without_a_reason_is_refused_by_the_service_itself(self):
        for reason in ('', '   ', None):
            with self.subTest(reason):
                with self.assertRaises(ValidationError) as caught:
                    self._adjust_now(reason=reason)
                self.assertIn('A reason is required', str(caught.exception.detail['reason']))

        self.assertEqual(self._figures(self.package)['total'], PRICE)
        self.assertEqual(self._invoice(self.package).items.count(), 1)
        self.assertFalse(self._audit(self.package, 'BALANCE_ADJUSTED').exists())

    def test_a_refund_reason_over_500_characters_is_refused_by_the_service_itself(self):
        self._pay(self.package, '7200')

        with self.assertRaises(ValidationError) as caught:
            self._refund_now(reason='x' * 501)

        self.assertIn('500 characters', str(caught.exception.detail['reason']))
        self.assertEqual(Payment.objects.filter(amount__lt=0).count(), 0)

    def test_an_adjustment_reason_over_500_characters_is_refused_by_the_service_itself(self):
        with self.assertRaises(ValidationError) as caught:
            self._adjust_now(reason='x' * 501)

        self.assertIn('500 characters', str(caught.exception.detail['reason']))
        self.assertEqual(self._figures(self.package)['total'], PRICE)

    def test_the_reason_is_trimmed_before_it_is_kept_on_a_refund(self):
        self._pay(self.package, '7200')

        refund = self._refund_now(reason='  Unused sessions.  ')

        self.assertEqual(refund.notes, 'Refund: Unused sessions.')
        self.assertEqual(self._audit(self.package, 'REFUND_ISSUED').get().reason, 'Unused sessions.')
        self.assertEqual(self._invoice(self.package).items.order_by('id').last().description, 'Refund: Unused sessions.')

    def test_the_reason_is_trimmed_before_it_is_kept_on_an_adjustment(self):
        line = self._adjust_now(reason='  Goodwill discount.  ')

        self.assertEqual(line.description, 'Adjustment: Goodwill discount.')
        self.assertEqual(self._audit(self.package, 'BALANCE_ADJUSTED').get().reason, 'Goodwill discount.')

    # ── The "lower the price" box ────────────────────────────────────────────
    def test_a_refund_with_no_choice_made_lowers_the_price_by_default(self):
        self._pay(self.package, '7200')

        self._refund_now(amount='4800')            # no lower_price key at all: what an API default or a script would send

        figures = self._figures(self.package)
        self.assertEqual((figures['total'], figures['paid'], figures['balance']), (Decimal('2400.00'), Decimal('2400.00'), Decimal('0.00')))
        lines = list(self._invoice(self.package).items.order_by('id').values_list('description', 'total'))
        self.assertEqual(lines[1], ('Refund: Four sessions were not used.', Decimal('-4800.00')))
        self.assertTrue(self._audit(self.package, 'REFUND_ISSUED').get().changes['lowered_price'])

    def test_a_refund_with_the_box_ticked_off_keeps_the_price(self):
        self._pay(self.package, '7200')

        self._refund_now(amount='400', reason='Entered by mistake.', lower_price=False)

        figures = self._figures(self.package)
        self.assertEqual((figures['total'], figures['paid'], figures['balance']), (PRICE, Decimal('6800.00'), Decimal('400.00')))
        self.assertEqual(self._invoice(self.package).items.count(), 1)
        self.assertFalse(self._audit(self.package, 'REFUND_ISSUED').get().changes['lowered_price'])


# ── Payments on a package invoice, through the generic payment API ───────────

class GenericPaymentApiGuardTests(MoneyTestBase):
    """
    The general payments API and a package's invoice (client concern 8.G, 2026-12-28).

    Superseded (2026-12-28): front desk could record a payment on a package invoice from Clients > Invoices, and the Owner
    could change or remove one there. Now a package's invoice and its payments are changed only from the package screens,
    so the package's history keeps who did what, and the Owner-only refund and adjustment rules cannot be walked around.
    """

    # Written out on purpose, not read from `package_access` (a test that reads what it checks passes whatever it says).
    LOCKED = 'belongs to a Private Package Session'
    MONEY_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'FINANCE')

    def setUp(self):
        super().setUp()
        self.package = self._package()
        self.invoice = self._invoice(self.package)
        self.payment = Payment.objects.create(
            invoice=self.invoice, payment_date=date.today(), amount=Decimal('1000'), payment_method='CASH',
            received_by=self.admin,
        )
        self.other_invoice = Invoice.objects.create(
            clinic=self.clinic, patient=self.patient, invoice_date=date.today(), status='DRAFT',
        )
        InvoiceItem.objects.create(invoice=self.other_invoice, description='Consultation', quantity=1, unit_price=500)
        self.other_invoice.update_totals()
        self.other_payment = Payment.objects.create(
            invoice=self.other_invoice, payment_date=date.today(), amount=Decimal('200'), payment_method='CASH',
            received_by=self.admin,
        )

    def _patch(self, payment, expect, **body):
        response = self.client.patch(f'{PAYMENTS}{payment.id}/', body or {'notes': 'checked'}, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _delete(self, payment, expect):
        response = self.client.delete(f'{PAYMENTS}{payment.id}/')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _locked(self, response):
        self.assertIn(self.LOCKED, str(response.data['detail']))

    def _ids(self, url):
        data = self.client.get(url).data
        rows = data['results'] if isinstance(data, dict) and 'results' in data else data
        return [row['id'] for row in rows]

    def test_nobody_records_a_payment_on_a_package_invoice_from_the_invoice_screen(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)

                response = self.client.post(PAYMENTS, {
                    'invoice': self.invoice.id, 'payment_date': date.today().isoformat(), 'amount': '500',
                    'payment_method': 'CASH',
                }, format='json')

                self.assertEqual(response.status_code, 403, response.data)
                self._locked(response)
        self._owner()      # the last role in the loop is read-only, who does not receive the payment status
        self.assertEqual(self._figures(self.package)['paid'], Decimal('1000.00'))
        self.assertEqual(self._statuses(self.package)[0], 'PARTIALLY_PAID')

    def test_the_payment_is_recorded_from_the_package_screen_instead(self):
        self._login('STAFF')

        self._pay(self.package, '500')

        self.assertEqual(self._figures(self.package)['paid'], Decimal('1500.00'))
        self.assertEqual(self._audit(self.package, 'PAYMENT_RECORDED').count(), 1)

    def test_the_people_who_see_the_money_can_read_a_package_payment_but_not_change_or_remove_it(self):
        for role in self.MONEY_ROLES:
            with self.subTest(role):
                self._login(role)

                self.assertEqual(self.client.get(f'{PAYMENTS}{self.payment.id}/').status_code, 200)
                self._locked(self._patch(self.payment, 403))
                self._locked(self._delete(self.payment, 403))

        self.assertEqual(self._figures(self.package)['paid'], Decimal('1000.00'))

    def test_a_clinician_and_read_only_do_not_see_a_package_payment_at_all(self):
        for role in ('PRACTITIONER', 'READ_ONLY'):
            with self.subTest(role):
                self._login(role)

                ids = self._ids(PAYMENTS)
                self.assertNotIn(self.payment.id, ids)
                self.assertIn(self.other_payment.id, ids)
                self.assertEqual(self.client.get(f'{PAYMENTS}{self.payment.id}/').status_code, 404)
                self._patch(self.payment, 404)
                self._delete(self.payment, 404)

        self.assertEqual(self._figures(self.package)['paid'], Decimal('1000.00'))

    def test_the_owner_cannot_change_or_remove_one_either_a_wrong_payment_is_corrected_with_a_refund(self):
        """Superseded (2026-12-28, 8.G): the Owner could change or remove a package payment on the Invoices screen."""
        self._owner()

        self._locked(self._patch(self.payment, 403))
        self._locked(self._delete(self.payment, 403))
        self.assertEqual(self._figures(self.package)['paid'], Decimal('1000.00'))

        self._refund(self.package, '1000', reason='Entered on the wrong package.')
        self.assertEqual(self._figures(self.package)['paid'], Decimal('0.00'))
        self.assertEqual(self._audit(self.package, 'REFUND_ISSUED').count(), 1)

    def test_a_payment_cannot_be_moved_onto_a_package_invoice(self):
        self._login('STAFF')

        response = self._patch(self.other_payment, 403, invoice=self.invoice.id)

        self._locked(response)
        self.other_payment.refresh_from_db()
        self.assertEqual(self.other_payment.invoice_id, self.other_invoice.id)
        self.assertEqual(self._figures(self.package)['paid'], Decimal('1000.00'))

    def test_nobody_can_change_or_remove_a_refund_not_even_the_owner(self):
        self._pay(self.package, '2000')
        self._refund(self.package, '500')
        refund = Payment.objects.get(invoice=self.invoice, amount__lt=0)

        self._patch(refund, 403)
        self._delete(refund, 403)
        self._login('STAFF')
        self._patch(refund, 403)
        self._delete(refund, 403)

        refund.refresh_from_db()
        self.assertEqual(refund.amount, Decimal('-500.00'))

    def test_the_generic_api_still_cannot_make_a_refund_row(self):
        response = self.client.post(PAYMENTS, {
            'invoice': self.invoice.id, 'payment_date': date.today().isoformat(), 'amount': '-100', 'payment_method': 'CASH',
        }, format='json')

        self.assertEqual(response.status_code, 400, response.data)

    def test_other_invoices_behave_exactly_as_before(self):
        self._login('STAFF')

        self._patch(self.other_payment, 200, notes='checked')
        self._delete(self.other_payment, 204)
        self._login('PRACTITIONER')
        again = Payment.objects.create(
            invoice=self.other_invoice, payment_date=date.today(), amount=Decimal('50'), payment_method='CASH',
            received_by=self.admin,
        )
        self._patch(again, 200, notes='still open to any signed-in user, as before')


# ── The six points together, as the client describes them ────────────────────

class ClientSectionETests(MoneyTestBase):
    def test_the_six_points_in_one_story(self):
        self._policy('PARTIAL')
        # 1. buying the package makes an invoice at the package price
        package = self._package()
        self.assertEqual(Decimal(self._read(package)['invoice_total']), PRICE)
        self.assertEqual(self._statuses(package), ('UNPAID', 'PENDING'))                 # 6. held back until a first payment
        self._assign(package, self._appointment_in(self.shoulder), expect=400)

        # 2. a part payment through the existing payment system
        self._pay(package, '3000', method='GCASH', reference_number='G-100')
        # 3. the balance and the history
        data = self._read(package)
        self.assertEqual(data['outstanding_amount'], '4200.00')
        self.assertEqual(len(self._money(package)['payments']), 1)
        # 4. payment status and package status are separate: part paid and active
        self.assertEqual((data['payment_status'], data['package_status']), ('PARTIALLY_PAID', 'ACTIVE'))
        appointment = self._held(package, self.shoulder)                                 # 6. now allowed
        self._complete(appointment)
        self.assertEqual(self._counts(package)['completed'], 1)

        # the rest is paid
        self._pay(package, '4200')
        self.assertEqual(self._statuses(package), ('PAID', 'ACTIVE'))

        # 5. the Owner refunds the unused sessions
        self._login('BRANCH_MANAGER')
        self._refund(package, '6000', expect=403)
        self._owner()
        self._refund(package, '6000', reason='Five sessions were not used.')
        data = self._read(package)
        self.assertEqual((data['payment_status'], data['invoice_total'], data['invoice_amount_paid']), ('PAID', '1200.00', '1200.00'))
        self.assertEqual(self._counts(package)['completed'], 1)                          # the session already used stays used
