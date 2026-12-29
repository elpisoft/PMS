"""
Patient package dashboard, client concern 8.F, 2026-12-27.

The client's section F asks that, under the patient's Private Package Sessions, authorised staff can see for each package:

  1. the package name and the purchase date;
  2. the included services and how many sessions each has;
  3. the completed and remaining sessions of each service;
  4. the package status and the expiry date;
  5. the payment status and what is still owed;
  6. the appointments that use the package;
  7. the deductions, reversals and adjustments, as a history;

and that a receptionist manages assignments and payments according to their permissions, while a clinician can read the
session balances "without requiring access to unnecessary financial information".

The first seven are read from the package list row, `used-sessions`, `history` and `payments`, as the dashboard window
reads them, with the client's own example: a neurological rehabilitation package of one initial assessment, six
treatments and one reassessment, 8,000.00 in all, valid for 30 days.

The last point is the one that needed a change. The Owner agreed on 2026-12-23 that a Practitioner gets "view balances only, no
prices". The rule is one question, "may this person record payments?" (the `invoices: edit` permission, which the Owner
manages in Permissions); whoever may not receives no price, no invoice, no payment status, no amount owed or refunded, no
payment entries in the history and no price in any entry (services/package_access.py).
"""
import json
import re
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.models import FeaturePermission, PermissionGroup
from apps.patients.models import PrivatePackageSession
from apps.patients.package_serializers import PrivatePackageSessionSerializer
from apps.patients.services import package_access, package_service
from apps.patients.test_package_billing import FULL_MESSAGE, MoneyTestBase
from apps.patients.test_package_patient_assignment import ALL_ROLES, PACKAGES

TEMPLATES = '/api/package-templates/'
NEURO_PRICE = Decimal('8000.00')
# Written out here on purpose, not read from `package_access`: a test that reads the very list it is checking passes whatever
# that list forgot. A deliberate-breaks run (2026-12-27) left `refunded_amount` out of the hidden fields and nothing noticed.
MONEY_FIELDS = (
    'price',
    'invoice',
    'invoice_number',
    'invoice_status',
    'invoice_total',
    'invoice_amount_paid',
    'invoice_balance_due',
    'payment_status',
    'outstanding_amount',
    'refunded_amount',
)
# Also written out on purpose (see above): the history entries that are about money.
MONEY_ACTIONS = ('PAYMENT_RECORDED', 'REFUND_ISSUED', 'BALANCE_ADJUSTED')
CLINICIAN_ROLES = ('PRACTITIONER', 'READ_ONLY')
MONEY_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'FINANCE')


class DashboardTestBase(MoneyTestBase):
    """The client's neurological rehabilitation package: one assessment, six treatments, one reassessment, 8,000.00."""

    def setUp(self):
        super().setUp()
        self.assessment = self._service('Initial Assessment', Decimal('1500'))
        self.treatment = self._service('Treatment', Decimal('1200'))
        self.reassessment = self._service('Reassessment', Decimal('1000'))
        self.neuro = self._template(
            name='Neurological Rehabilitation', price=NEURO_PRICE, validity_days=30,
            items=[(self.assessment, 1), (self.treatment, 6), (self.reassessment, 1)],
        )

    def _neuro(self):
        return self._add_package(self.neuro)

    def _story(self):
        """The package part-way through: the assessment and two treatments done, a third treatment booked."""
        package = self._neuro()
        self._complete(self._held(package, self.shoulder, service=self.assessment))
        for _ in range(2):
            self._complete(self._held(package, self.shoulder, service=self.treatment))
        self._held(package, self.knee, service=self.treatment)
        return package

    def _rows(self, **params):
        data = self.client.get(PACKAGES, params or {'patient': self.patient.id}).data
        return data['results'] if isinstance(data, dict) and 'results' in data else data

    def _row(self, package):
        rows = [row for row in self._rows() if row['id'] == package.id]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def _group(self, user, name, **levels):
        """Give `user` a custom permission group that grants exactly `levels` (feature -> level) and nothing else."""
        group = PermissionGroup.objects.create(clinic=self.clinic, name=name, role_template='CUSTOM')
        for key, level in levels.items():
            FeaturePermission.objects.create(group=group, feature_key=key, access_level=level)
        user.permission_group = group
        user.save()
        return user

    def _as(self, user):
        self.client.force_authenticate(user)
        return user


def _by_service(data):
    """{service name: (allocated, completed, booked, remaining)} from a package row."""
    return {
        item['service_name']: (item['quantity'], item['completed'], item['booked'], item['remaining'])
        for item in data['items']
    }


# ── Points 1 to 7, read the way the dashboard reads them ─────────────────────

class DashboardForAMoneyUserTests(DashboardTestBase):
    """Signed in as the Owner (who may see the money), with the client's own example package."""

    def setUp(self):
        super().setUp()
        self.package = self._story()

    def test_1_the_package_name_and_the_purchase_date(self):
        data = self._row(self.package)

        self.assertEqual(data['title'], 'Neurological Rehabilitation')
        self.assertEqual(data['patient_name'], self.patient.get_full_name())
        self.assertEqual(parse_datetime(data['created_at']), PrivatePackageSession.objects.get(pk=self.package.pk).created_at)
        self.assertEqual(data['created_by_name'], self.admin.get_full_name())

    def test_2_the_included_services_and_their_session_allocations(self):
        data = self._row(self.package)

        self.assertEqual(
            {item['service_name']: item['quantity'] for item in data['items']},
            {'Initial Assessment': 1, 'Treatment': 6, 'Reassessment': 1},
        )
        self.assertEqual(data['total_sessions'], 8)

    def test_3_completed_booked_and_remaining_sessions_of_each_service(self):
        data = self._row(self.package)

        self.assertEqual(_by_service(data), {
            'Initial Assessment': (1, 1, 0, 0),
            'Treatment': (6, 2, 1, 3),
            'Reassessment': (1, 0, 0, 1),
        })
        self.assertEqual(
            (data['completed_sessions'], data['booked_sessions'], data['remaining_sessions'], data['used_sessions']),
            (3, 1, 4, 4),
        )

    def test_3_the_allocations_are_tracked_separately_so_one_service_cannot_use_anothers_sessions(self):
        package = self._neuro()
        self._complete(self._held(package, self.shoulder, service=self.assessment))

        # the one assessment is used, so a second cannot be added, however many treatments are left
        second = self._appointment_in(self.shoulder, service=self.assessment)
        self._assign(package, second, expect=400)

        self.assertEqual(_by_service(self._row(package))['Treatment'], (6, 0, 0, 6))

    def test_4_the_package_status_and_the_expiry_date(self):
        data = self._row(self.package)

        self.assertEqual((data['package_status'], data['is_expired']), ('ACTIVE', False))
        self.assertEqual(data['expires_on'], (timezone.localdate() + timedelta(days=30)).isoformat())

    def test_4_a_package_past_its_last_day_reads_expired(self):
        PrivatePackageSession.objects.filter(pk=self.package.pk).update(expires_on=timezone.localdate() - timedelta(days=1))

        data = self._row(self.package)

        self.assertEqual((data['package_status'], data['is_expired']), ('EXPIRED', True))

    def test_4_a_package_without_a_validity_period_has_no_expiry(self):
        open_ended = self._template(name='No expiry', price=Decimal('500'), items=[(self.treatment, 2)])

        data = self._row(self._add_package(open_ended))

        self.assertIsNone(data['expires_on'])
        self.assertEqual((data['package_status'], data['is_expired']), ('ACTIVE', False))

    def test_5_the_payment_status_and_what_is_still_owed(self):
        package = self._neuro()
        self.assertEqual(
            (self._row(package)['payment_status'], self._row(package)['outstanding_amount']), ('UNPAID', '8000.00'),
        )

        self._pay(package, '3000')
        part = self._row(package)
        self.assertEqual((part['payment_status'], part['outstanding_amount']), ('PARTIALLY_PAID', '5000.00'))
        self.assertEqual((part['invoice_total'], part['invoice_amount_paid'], part['invoice_balance_due']),
                         ('8000.00', '3000.00', '5000.00'))
        self.assertTrue(part['invoice_number'])

        self._pay(package, '5000')
        paid = self._row(package)
        self.assertEqual((paid['payment_status'], paid['outstanding_amount']), ('PAID', '0.00'))

    def test_5_the_payment_history_lists_every_payment_with_who_took_it(self):
        package = self._neuro()
        self._pay(package, '3000')
        self._pay(package, '1000', method='GCASH')

        money = self._money(package)

        self.assertEqual(sorted(row['amount'] for row in money['payments']), ['1000.00', '3000.00'])
        self.assertEqual(money['summary']['outstanding'], '4000.00')
        self.assertEqual(money['summary']['payment_status'], 'PARTIALLY_PAID')

    def test_6_the_appointments_that_use_the_package_with_their_service_practitioner_and_case(self):
        rows = self._used_sessions(self.package)

        self.assertEqual(len(rows), 4)
        self.assertEqual(
            sorted((row['service_name'], row['session_state']) for row in rows),
            [('Initial Assessment', 'COMPLETED'), ('Treatment', 'BOOKED'), ('Treatment', 'COMPLETED'), ('Treatment', 'COMPLETED')],
        )
        for row in rows:
            self.assertTrue(row['appointment'])
            self.assertEqual(row['practitioner_name'], self.practitioner_user.get_full_name())
        cases = sorted((row['service_name'], row['session_state'], row['case']['title']) for row in rows)
        self.assertEqual(cases, [
            ('Initial Assessment', 'COMPLETED', 'Right shoulder rehabilitation'),
            ('Treatment', 'BOOKED', 'Left knee rehabilitation'),
            ('Treatment', 'COMPLETED', 'Right shoulder rehabilitation'),
            ('Treatment', 'COMPLETED', 'Right shoulder rehabilitation'),
        ])

    def test_7_the_history_shows_deductions_reversals_and_adjustments(self):
        package = self._neuro()
        appointment = self._held(package, self.shoulder, service=self.assessment)
        self._complete(appointment)                          # a deduction
        self._patch_status(appointment, 'IN_PROGRESS')       # reversed: the completion was a mistake
        self._pay(package, '3000')
        self._adjust(package, '500')                         # an adjustment to what is owed
        self._refund(package, '1000')                        # money back

        entries = self._history(package)

        self.assertEqual(
            [entry['action'] for entry in reversed(entries)],
            ['CREATED', 'APPOINTMENT_ASSIGNED', 'SESSION_USED', 'SESSION_RESTORED',
             'PAYMENT_RECORDED', 'BALANCE_ADJUSTED', 'REFUND_ISSUED'],
        )
        for entry in entries:
            self.assertEqual(entry['user_name'], self.admin.get_full_name())
            self.assertTrue(entry['created_at'])
            self.assertTrue(entry['action_display'])
        by_action = {entry['action']: entry for entry in entries}
        self.assertEqual(by_action['SESSION_USED']['appointment'], appointment.id)
        self.assertEqual(by_action['BALANCE_ADJUSTED']['reason'], 'Goodwill discount.')
        self.assertEqual(by_action['REFUND_ISSUED']['reason'], 'Four sessions were not used.')

    def test_the_row_says_the_money_is_included(self):
        data = self._row(self.package)

        self.assertTrue(data['money_visible'])
        for field in MONEY_FIELDS:
            self.assertIn(field, data)
        self.assertEqual(data['price'], '8000.00')


# ── The receptionist manages assignments and payments ────────────────────────

class ReceptionistTests(DashboardTestBase):
    """A Staff (front desk) user: the client's "receptionists manage package assignments and payments"."""

    def setUp(self):
        super().setUp()
        self.owners_package = self._neuro()
        self.desk = self._login('STAFF')

    def test_a_receptionist_adds_a_package_from_a_clinic_package_and_sees_its_price(self):
        package = self._neuro()

        data = self._row(package)

        self.assertTrue(data['money_visible'])
        self.assertEqual((data['price'], data['payment_status'], data['outstanding_amount']), ('8000.00', 'UNPAID', '8000.00'))

    def test_a_receptionist_assigns_an_appointment_and_records_a_payment(self):
        package = self._neuro()
        appointment = self._appointment_in(self.shoulder, service=self.assessment)

        self._assign(package, appointment)
        self._pay(package, '2000')

        data = self._row(package)
        self.assertEqual((data['booked_sessions'], data['remaining_sessions']), (1, 7))
        self.assertEqual((data['payment_status'], data['outstanding_amount']), ('PARTIALLY_PAID', '6000.00'))
        self.assertEqual(self._money(package)['summary']['received'], '2000.00')
        self.assertEqual(len(self._used_sessions(package)), 1)
        self.assertIn('PAYMENT_RECORDED', [entry['action'] for entry in self._history(package)])

    def test_a_receptionist_cannot_refund_or_adjust(self):
        self._refund(self.owners_package, '100', expect=403)
        self._adjust(self.owners_package, '100', expect=403)

    def test_a_receptionist_cannot_keep_the_clinics_packages(self):
        payload = {'name': 'My own', 'price': '100', 'items': [{'service': self.treatment.id, 'quantity': 1}]}

        self.assertEqual(self.client.post(TEMPLATES, payload, format='json').status_code, 403)
        self.assertEqual(self.client.patch(f'{TEMPLATES}{self.neuro.id}/', {'price': '1'}, format='json').status_code, 403)

    def test_a_receptionist_cannot_change_the_price_but_the_owner_can(self):
        """Superseded (2026-12-28, 8.G): a receptionist could change the price because they may see it; now only the Owner."""
        refused = self.client.patch(f'{PACKAGES}{self.owners_package.id}/', {'price': '7500.00'}, format='json')
        self.assertEqual(refused.status_code, 403, refused.data)
        self.assertEqual(str(refused.data['detail']), package_access.PRICE_OWNER_ONLY)
        self.assertEqual(PrivatePackageSession.objects.get(pk=self.owners_package.pk).price, NEURO_PRICE)

        self._owner()
        allowed = self.client.patch(f'{PACKAGES}{self.owners_package.id}/', {'price': '7500.00'}, format='json')
        self.assertEqual(allowed.status_code, 200, allowed.data)
        self.assertEqual(allowed.data['price'], '7500.00')

    def test_an_older_screen_that_sends_every_field_back_can_still_edit_the_notes(self):
        """
        An older screen sends the name, price, status and services with every edit. With those unchanged, a receptionist who
        may only edit the notes must not be refused. (Moved here from the clinician tests, 2026-12-28, 8.G: a clinician can
        no longer edit at all.)
        """
        package = self.owners_package
        row = self._read(package)
        payload = {
            'title': row['title'], 'price': row['price'], 'status': row['status'], 'notes': 'Same fields, new note.',
            'items': [{'service': item['service'], 'quantity': item['quantity']} for item in row['items']],
        }
        before = list(package.audit_logs.values_list('id', flat=True))

        response = self.client.patch(f'{PACKAGES}{package.id}/', payload, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        new_entries = package.audit_logs.exclude(id__in=before)
        self.assertEqual([entry.action for entry in new_entries], ['UPDATED'])
        self.assertEqual(set(new_entries[0].changes), {'notes'})
        self.assertEqual(PrivatePackageSession.objects.get(pk=package.pk).price, NEURO_PRICE)

    def test_a_receptionist_cannot_rename_cancel_or_change_the_sessions(self):
        package = self.owners_package
        for body, message in (
            ({'title': 'Renamed by the desk'}, package_access.NAME_STATUS_DENIED),
            ({'status': 'CANCELLED'}, package_access.NAME_STATUS_DENIED),
            ({'items': [{'service': self.treatment.id, 'quantity': 9}]}, package_access.SESSIONS_OWNER_ONLY),
        ):
            with self.subTest(body):
                response = self.client.patch(f'{PACKAGES}{package.id}/', body, format='json')
                self.assertEqual(response.status_code, 403, response.data)
                self.assertEqual(str(response.data['detail']), message)
        stored = PrivatePackageSession.objects.get(pk=package.pk)
        self.assertEqual((stored.title, stored.status), ('Neurological Rehabilitation', 'ACTIVE'))
        self.assertEqual(stored.items.get(service=self.treatment).quantity, 6)


# ── The clinician reads the balances and not the money ───────────────────────

class ClinicianViewTests(DashboardTestBase):
    """A Practitioner: "view session balances without access to unnecessary financial information"."""

    def setUp(self):
        super().setUp()
        self.package = self._story()
        self._pay(self.package, '3000')          # the money exists; the clinician must not receive any of it
        self._owner()
        self.client.patch(f'{PACKAGES}{self.package.id}/', {'notes': 'Agreed with the patient.'}, format='json')
        self.clinician = self._login('PRACTITIONER')

    def _no_money(self, data):
        self.assertFalse(data['money_visible'])
        for field in MONEY_FIELDS:
            self.assertNotIn(field, data, field)

    def test_the_detail_row_has_the_balances_and_none_of_the_money(self):
        data = self._read(self.package)

        self._no_money(data)
        self.assertEqual(data['title'], 'Neurological Rehabilitation')
        self.assertEqual(_by_service(data), {
            'Initial Assessment': (1, 1, 0, 0), 'Treatment': (6, 2, 1, 3), 'Reassessment': (1, 0, 0, 1),
        })
        self.assertEqual((data['completed_sessions'], data['booked_sessions'], data['remaining_sessions']), (3, 1, 4))
        self.assertEqual((data['package_status'], data['expires_on']), ('ACTIVE', (timezone.localdate() + timedelta(days=30)).isoformat()))

    def test_the_list_row_has_the_same(self):
        data = self._row(self.package)

        self._no_money(data)
        self.assertEqual(data['remaining_sessions'], 4)

    def test_nothing_in_any_reply_carries_the_price_or_an_amount_paid(self):
        replies = [
            self.client.get(f'{PACKAGES}{self.package.id}/'),
            self.client.get(PACKAGES, {'patient': self.patient.id}),
            self.client.get(f'{PACKAGES}{self.package.id}/history/'),
            self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/'),
        ]
        for response in replies:
            text = json.dumps(response.data, default=str)
            self.assertEqual(response.status_code, 200)
            for amount in ('8000.00', '3000.00', '5000.00'):
                self.assertNotIn(amount, text)

    def test_the_payments_window_is_refused(self):
        self._money(self.package, expect=403)
        self._pay(self.package, '100', expect=403)

    def test_the_history_has_the_session_entries_and_no_money_entries(self):
        self._owner()
        self._adjust(self.package, '500')
        self._refund(self.package, '1000')
        # The Owner's history holds all three kinds of money entry, so leaving them out of a clinician's means something.
        owner_actions = {entry['action'] for entry in self._history(self.package)}
        self.assertTrue(set(MONEY_ACTIONS) <= owner_actions, owner_actions)
        self._login('PRACTITIONER')

        actions = {entry['action'] for entry in self._history(self.package)}

        self.assertTrue({'CREATED', 'APPOINTMENT_ASSIGNED', 'SESSION_USED', 'UPDATED'} <= actions, actions)
        self.assertFalse(actions & set(MONEY_ACTIONS), actions)

    def test_the_history_shows_no_price_even_in_the_entries_that_remain(self):
        for entry in self._history(self.package):
            self.assertNotIn('price', entry['changes'] or {}, entry)
        created = [entry for entry in self._history(self.package) if entry['action'] == 'CREATED']
        self.assertEqual(len(created), 1)

    def test_an_edit_of_only_the_price_is_left_out_of_the_clinicians_history(self):
        self._owner()   # Superseded (2026-12-28, 8.G): the clinician added the package; now the Owner does
        package = self._neuro()
        self.client.patch(f'{PACKAGES}{package.id}/', {'price': '9000.00'}, format='json')
        self._login('PRACTITIONER')

        actions = [entry['action'] for entry in self._history(package)]

        self.assertEqual(actions, ['CREATED'])

    def test_a_clinician_cannot_edit_a_package_at_all(self):
        """
        Superseded (2026-12-28, 8.G): a clinician could not change the price but could edit the notes, add a package and
        add appointments. The client's role table gives a clinician "view remaining sessions" only, so now none of those.
        """
        before = PrivatePackageSession.objects.get(pk=self.package.pk)
        for body in ({'price': '1.00'}, {'notes': 'Bring the exercise sheet.'}, {'title': 'Mine'}, {'status': 'CANCELLED'}):
            with self.subTest(body):
                refused = self.client.patch(f'{PACKAGES}{self.package.id}/', body, format='json')
                self.assertEqual(refused.status_code, 403, refused.data)
        after = PrivatePackageSession.objects.get(pk=self.package.pk)
        self.assertEqual((after.price, after.notes, after.title, after.status), (before.price, before.notes, before.title, before.status))

    def test_a_clinician_cannot_add_a_package_or_an_appointment(self):
        added = self.client.post(PACKAGES, {'patient': self.patient.id, 'template': self.neuro.id}, format='json')
        self.assertEqual(added.status_code, 403, added.data)
        appointment = self._appointment_in(self.shoulder, service=self.assessment)
        self._assign(self.package, appointment, expect=403)

    def test_adding_a_package_and_adding_an_appointment_return_no_money_to_someone_who_may_not_see_it(self):
        """
        Superseded (2026-12-28, 8.G): this ran as the clinician, who could then add packages. The add and assign replies
        are now checked for a front-desk user whose permission group only views invoices: someone who may add a package
        and must still not receive its money.
        """
        desk = self._group(self._user('nomoney@x.com', 'STAFF'), 'Desk, view only', patients='edit', invoices='view')
        self._as(desk)

        response = self.client.post(PACKAGES, {'patient': self.patient.id, 'template': self.neuro.id}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self._no_money(response.data)

        package = PrivatePackageSession.objects.get(pk=response.data['id'])
        appointment = self._appointment_in(self.shoulder, service=self.assessment)
        assigned = self._assign(package, appointment)
        self._no_money(assigned.data)

    def test_a_package_the_clinic_rule_holds_back_reads_pending_with_its_reason_and_no_amount(self):
        self._owner()
        self._policy('FULL')
        held_back = self._neuro()
        self._login('PRACTITIONER')

        data = self._read(held_back)

        self._no_money(data)
        self.assertEqual(data['package_status'], 'PENDING')
        self.assertIn(FULL_MESSAGE, data['payment_block_reason'])
        self.assertFalse(any(character.isdigit() for character in data['payment_block_reason']))

    def test_the_session_screens_still_work_for_a_clinician(self):
        rows = self._used_sessions(self.package)

        self.assertEqual(len(rows), 4)
        self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/history/').status_code, 200)

    def test_a_clinician_still_sees_only_their_own_clinics_packages(self):
        self._login('PRACTITIONER', clinic=self.other_clinic)

        self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/').status_code, 404)
        self.assertEqual(self._rows(patient=self.patient.id), [])


# ── Who is a "money" user: the permission, not the role name ─────────────────

class WhoSeesTheMoneyTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.package = self._neuro()
        self._pay(self.package, '1000')

    def test_by_role_the_owner_manager_front_desk_and_finance_see_it_and_the_clinician_and_read_only_do_not(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)
                sees = role in MONEY_ROLES

                data = self._read(self.package)

                self.assertEqual(data['money_visible'], sees)
                for field in MONEY_FIELDS:
                    self.assertEqual(field in data, sees, field)
                self._money(self.package, expect=200 if sees else 403)
                for tail in ('history', 'used-sessions'):
                    self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/{tail}/').status_code, 200)

    def test_the_two_clinician_roles_are_the_ones_without_it(self):
        self.assertEqual(set(ALL_ROLES) - set(MONEY_ROLES), set(CLINICIAN_ROLES))

    def test_a_permission_group_that_lets_a_practitioner_record_payments_shows_them_the_money(self):
        user = self._group(self._user('lead@x.com', 'PRACTITIONER'), 'Lead clinician', patients='edit', invoices='edit')
        self._as(user)

        data = self._read(self.package)

        self.assertTrue(data['money_visible'])
        self.assertEqual(data['price'], '8000.00')
        self._money(self.package, expect=200)

    def test_a_permission_group_that_only_views_invoices_hides_the_money_from_front_desk(self):
        user = self._group(self._user('desk@x.com', 'STAFF'), 'Desk, view only', patients='edit', invoices='view')
        self._as(user)

        data = self._read(self.package)

        self.assertFalse(data['money_visible'])
        self.assertNotIn('price', data)
        self._money(self.package, expect=403)

    def test_a_group_with_no_invoice_access_at_all_hides_it_too(self):
        user = self._group(self._user('nobilling@x.com', 'BRANCH_MANAGER'), 'No billing', patients='edit')
        self._as(user)

        self.assertFalse(self._read(self.package)['money_visible'])

    def test_a_person_with_two_roles_gets_the_wider_rule(self):
        user = self._user('both@x.com', 'PRACTITIONER')
        user.roles = ['PRACTITIONER', 'STAFF']
        user.save()
        self._as(user)

        self.assertTrue(self._read(self.package)['money_visible'])

    def test_the_owner_sees_it_whatever_a_permission_group_says(self):
        self._group(self.admin, 'Owner with a narrow group', patients='view', invoices='none')
        self._owner()

        self.assertTrue(self._read(self.package)['money_visible'])


# ── Safety nets ──────────────────────────────────────────────────────────────

class FailClosedTests(DashboardTestBase):
    def test_the_hidden_fields_are_exactly_the_fields_of_the_package_reply_that_are_about_money(self):
        """A money field added to the package reply later must be added to the hidden list, or this fails."""
        names = PrivatePackageSessionSerializer().fields.keys()
        about_money = {name for name in names if re.search(r'price|invoice|payment|paid|owed|outstanding|refund|balance|amount|cost|fee', name)}
        # Sent to everyone on purpose: it names no amount, and a clinician has to know why a package is Pending.
        about_money.discard('payment_block_reason')

        self.assertEqual(about_money, set(MONEY_FIELDS))
        self.assertEqual(set(package_access.PACKAGE_MONEY_FIELDS), set(MONEY_FIELDS))

    def test_the_money_history_actions_are_the_three_the_money_screens_write(self):
        self.assertEqual(set(package_access.MONEY_AUDIT_ACTIONS), set(MONEY_ACTIONS))

    def test_the_serializer_used_without_the_views_say_so_leaves_the_money_out(self):
        package = self._neuro()
        self._pay(package, '500')

        data = PrivatePackageSessionSerializer(PrivatePackageSession.objects.get(pk=package.pk)).data

        self.assertFalse(data['money_visible'])
        for field in MONEY_FIELDS:
            self.assertNotIn(field, data)
        self.assertEqual(data['total_sessions'], 8)

    def test_a_clinician_gets_the_same_number_of_queries_for_one_package_or_five(self):
        self._neuro()
        self._login('PRACTITIONER')
        with CaptureQueriesContext(connection) as few:
            self.client.get(PACKAGES, {'patient': self.patient.id})
        self._owner()
        for _ in range(4):
            self._neuro()
        self._login('PRACTITIONER')

        with CaptureQueriesContext(connection) as more:
            response = self.client.get(PACKAGES, {'patient': self.patient.id})

        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(more), len(few))


# ── The order is stated, not left to the database ────────────────────────────

class OrderIsStatedTests(DashboardTestBase):
    """
    Django drops a model's Meta.ordering from a query that groups, and the package queries count sessions, so the order of
    a package's services and of the package list was left to whatever the database returned. It looked right until the
    tables were busy: found 2026-12-28, when a template test failed in a full run and passed on its own. The queries now
    state the order they mean, and these tests fail if either loses it.
    """

    def test_the_package_queries_state_their_order(self):
        queryset = package_service.with_balances(PrivatePackageSession.objects.all())
        items = next(
            lookup.queryset for lookup in queryset._prefetch_related_lookups
            if getattr(lookup, 'prefetch_to', None) == 'items'
        )

        # `ordered` is False for a grouped query that has only a default ordering, which is exactly the bug.
        self.assertTrue(queryset.ordered)
        self.assertTrue(items.ordered)
        self.assertIn('ORDER BY', str(queryset.query).upper())
        self.assertIn('ORDER BY', str(items.query).upper())

    def test_a_package_lists_its_services_in_the_order_the_clinic_entered_them(self):
        # Entered treatment first, then reassessment, then assessment: neither the alphabet nor the order the services
        # were made in gives this by chance.
        template = self._template(
            name='Treatment first', price=Decimal('3000.00'),
            items=[(self.treatment, 2), (self.reassessment, 1), (self.assessment, 1)],
        )
        package = self._add_package(template)

        self.assertEqual(
            [item['service_name'] for item in self._row(package)['items']],
            ['Treatment', 'Reassessment', 'Initial Assessment'],
        )

    def test_the_newest_package_comes_first_and_a_tie_goes_to_the_later_one(self):
        oldest, middle, newest, tied = self._neuro(), self._neuro(), self._neuro(), self._neuro()
        now = timezone.now()
        for package, days_ago in ((oldest, 3), (middle, 1), (newest, 0), (tied, 0)):
            PrivatePackageSession.objects.filter(pk=package.pk).update(created_at=now - timedelta(days=days_ago))

        ids = [row['id'] for row in self._rows()]

        # `newest` and `tied` share a moment: the one added later (the higher id) is listed first.
        self.assertEqual(ids, [tied.id, newest.id, middle.id, oldest.id])


# ── The history filter on its own ────────────────────────────────────────────

class WithoutMoneyTests(SimpleTestCase):
    @staticmethod
    def _entry(action, changes=None):
        return {'id': 1, 'action': action, 'changes': changes}

    def test_payment_refund_and_balance_entries_are_dropped(self):
        entries = [self._entry(action, {'amount': '100.00'}) for action in MONEY_ACTIONS]

        self.assertEqual(package_access.without_money(entries), [])

    def test_session_entries_are_kept_as_they_are(self):
        entries = [self._entry(action, {'service': 'Treatment'}) for action in
                   ('APPOINTMENT_ASSIGNED', 'SESSION_USED', 'SESSION_RESTORED', 'SESSION_RELEASED', 'STATUS_CHANGED')]

        self.assertEqual(package_access.without_money(entries), entries)

    def test_the_price_is_taken_out_of_a_created_entry_and_the_entry_stays(self):
        entry = self._entry('CREATED', {'price': '8000.00', 'title': 'Neurological Rehabilitation'})

        kept = package_access.without_money([entry])

        self.assertEqual(kept, [self._entry('CREATED', {'title': 'Neurological Rehabilitation'})])

    def test_an_edit_of_only_the_price_is_dropped(self):
        entry = self._entry('UPDATED', {'price': {'from': '8000.00', 'to': '9000.00'}})

        self.assertEqual(package_access.without_money([entry]), [])

    def test_an_edit_of_the_price_and_the_title_keeps_the_title(self):
        entry = self._entry('UPDATED', {'price': {'from': '1', 'to': '2'}, 'title': {'from': 'A', 'to': 'B'}})

        kept = package_access.without_money([entry])

        self.assertEqual(kept, [self._entry('UPDATED', {'title': {'from': 'A', 'to': 'B'}})])

    def test_an_entry_with_no_changes_is_kept(self):
        self.assertEqual(package_access.without_money([self._entry('SESSION_USED', None)]), [self._entry('SESSION_USED', None)])

    def test_the_input_is_not_changed(self):
        entry = self._entry('CREATED', {'price': '8000.00'})

        package_access.without_money([entry])

        self.assertEqual(entry['changes'], {'price': '8000.00'})
