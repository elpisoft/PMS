"""
Adjust sessions, client concern 8.G, 2026-12-28.

The client's role table lists "Adjust session balances" as "Authorised only". The Owner decided (2026-12-28) that this means
the Owner, and that it works like this:

  * Only the Owner may change the session numbers of a package that was already given. An ordinary edit never does.
  * A reason is required, and the change is written to the package's history as Sessions Adjusted, with who, when, what
    changed (from and to) and the reason.
  * A quantity never goes below the sessions already completed or booked, and a service with sessions in use cannot be
    removed, so a balance can never go below zero.
  * Nothing else about the package changes: not the price, not the invoice, not the appointments.

The neurological rehabilitation package of the client's example is used: one initial assessment, six treatments and one
reassessment, 8,000.00. Part-way through it has the assessment and two treatments completed and a third treatment booked.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.patients.models import PrivatePackageSession, PrivatePackageSessionAuditLog, PrivatePackageSessionUsage
from apps.patients.services import package_service
from apps.patients.test_package_dashboard import NEURO_PRICE, DashboardTestBase
from apps.patients.test_package_patient_assignment import ALL_ROLES, PACKAGES


class AdjustSessionsTestBase(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.followup = self._service('Follow-up', Decimal('900'))
        self.package = self._story()

    def _items(self, assessment=1, treatment=6, reassessment=1):
        """The whole list of services with their new quantities, as the Adjust sessions window sends it (0 leaves one out)."""
        rows = [(self.assessment, assessment), (self.treatment, treatment), (self.reassessment, reassessment)]
        return [{'service': service.id, 'quantity': quantity} for service, quantity in rows if quantity]

    def _adjust_sessions(self, items, reason='Two more treatments were agreed with the patient.', expect=200, package=None):
        package = package or self.package
        response = self.client.post(
            f'{PACKAGES}{package.id}/adjust-sessions/', {'items': items, 'reason': reason}, format='json',
        )
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _item(self, package, service):
        return package.items.get(service=service)

    def _audit_count(self, package=None):
        return (package or self.package).audit_logs.count()


# ── What the Owner may do ────────────────────────────────────────────────────

class OwnerAdjustsTheSessionsTests(AdjustSessionsTestBase):
    def test_raising_a_quantity_adds_the_sessions_to_the_balance(self):
        response = self._adjust_sessions(self._items(treatment=8))

        treatment = next(row for row in response.data['items'] if row['service'] == self.treatment.id)
        self.assertEqual((treatment['quantity'], treatment['completed'], treatment['booked'], treatment['remaining']), (8, 2, 1, 5))
        self.assertEqual(response.data['total_sessions'], 10)
        self.assertEqual(self._item(self.package, self.treatment).quantity, 8)

    def test_a_quantity_can_be_lowered_down_to_what_is_already_used_and_no_further(self):
        self._adjust_sessions(self._items(treatment=3))
        self.assertEqual(self._read(self.package)['remaining_sessions'], 1)       # only the reassessment is left

        refused = self._adjust_sessions(self._items(treatment=2), expect=400)

        self.assertIn('in use', str(refused.data['items']))
        self.assertEqual(self._item(self.package, self.treatment).quantity, 3)

    def test_a_balance_never_goes_below_zero(self):
        for quantity in (2, 1):
            with self.subTest(quantity):
                self._adjust_sessions(self._items(treatment=quantity), expect=400)
        for row in self._read(self.package)['items']:
            self.assertGreaterEqual(row['remaining'], 0, row)

    def test_a_service_with_sessions_in_use_cannot_be_removed(self):
        refused = self._adjust_sessions(self._items(assessment=0), expect=400)          # the assessment is Completed

        self.assertIn('cannot be removed', str(refused.data['items']))
        self.assertTrue(self.package.items.filter(service=self.assessment).exists())

    def test_a_service_nobody_has_used_can_be_removed(self):
        self._adjust_sessions(self._items(reassessment=0))

        self.assertFalse(self.package.items.filter(service=self.reassessment).exists())
        entry = self.package.audit_logs.get(action='SESSIONS_ADJUSTED')
        self.assertEqual(entry.changes['items']['removed'], [{'service': 'Reassessment', 'quantity': 1}])

    def test_a_new_service_can_be_added(self):
        items = self._items() + [{'service': self.followup.id, 'quantity': 2}]

        response = self._adjust_sessions(items)

        row = next(row for row in response.data['items'] if row['service'] == self.followup.id)
        self.assertEqual((row['quantity'], row['remaining']), (2, 2))
        entry = self.package.audit_logs.get(action='SESSIONS_ADJUSTED')
        self.assertEqual(entry.changes['items']['added'], [{'service': 'Follow-up', 'quantity': 2}])

    def test_a_cancelled_appointment_frees_a_session_and_the_floor_drops_with_it(self):
        booked = PrivatePackageSessionUsage.objects.get(item__package=self.package, appointment__status='SCHEDULED').appointment
        self._adjust_sessions(self._items(treatment=3))
        self._adjust_sessions(self._items(treatment=2), expect=400)

        self._cancel(booked)

        self._adjust_sessions(self._items(treatment=2))
        self.assertEqual(self._item(self.package, self.treatment).quantity, 2)

    def test_nothing_else_about_the_package_changes(self):
        before = PrivatePackageSession.objects.get(pk=self.package.pk)
        invoice_total = self._invoice(self.package).total_amount

        self._adjust_sessions(self._items(treatment=8))

        after = PrivatePackageSession.objects.get(pk=self.package.pk)
        self.assertEqual((after.price, after.title, after.status, after.notes), (before.price, before.title, before.status, before.notes))
        self.assertEqual(after.price, NEURO_PRICE)
        self.assertEqual(self._invoice(self.package).total_amount, invoice_total)
        self.assertEqual(PrivatePackageSessionUsage.objects.filter(item__package=after).count(), 4)

    def test_a_service_that_was_turned_off_stays_valid_so_the_rest_can_still_be_adjusted(self):
        self.treatment.is_active = False
        self.treatment.save()

        self._adjust_sessions(self._items(treatment=7))

        self.assertEqual(self._item(self.package, self.treatment).quantity, 7)

    def test_a_service_that_is_off_cannot_be_newly_added(self):
        self.followup.is_active = False
        self.followup.save()

        refused = self._adjust_sessions(self._items() + [{'service': self.followup.id, 'quantity': 1}], expect=400)

        self.assertIn('not available', str(refused.data['items']))

    def test_a_service_of_another_clinic_cannot_be_added(self):
        elsewhere = self._service('Elsewhere', Decimal('100'), clinic=self.other_clinic)

        refused = self._adjust_sessions(self._items() + [{'service': elsewhere.id, 'quantity': 1}], expect=400)

        self.assertIn('not available', str(refused.data['items']))


# ── The rules of the request ─────────────────────────────────────────────────

class AdjustSessionsRequestTests(AdjustSessionsTestBase):
    def test_a_reason_is_required(self):
        for reason in (None, '', '   '):
            with self.subTest(reason):
                response = self.client.post(
                    f'{PACKAGES}{self.package.id}/adjust-sessions/',
                    {'items': self._items(treatment=8), 'reason': reason} if reason is not None else {'items': self._items(treatment=8)},
                    format='json',
                )
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('reason', response.data)
        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)

    def test_the_reason_may_be_500_characters_and_no_longer(self):
        self._adjust_sessions(self._items(treatment=7), reason='a' * 500)
        refused = self._adjust_sessions(self._items(treatment=8), reason='a' * 501, expect=400)

        self.assertIn('reason', refused.data)
        self.assertEqual(self._item(self.package, self.treatment).quantity, 7)

    def test_a_request_that_changes_nothing_is_refused_and_writes_nothing(self):
        before = self._audit_count()

        refused = self._adjust_sessions(self._items(), expect=400)

        self.assertIn('Nothing was changed', str(refused.data['items']))
        self.assertEqual(self._audit_count(), before)

    def test_the_list_of_services_cannot_be_empty_and_a_quantity_cannot_be_zero(self):
        self._adjust_sessions([], expect=400)
        self._adjust_sessions([{'service': self.treatment.id, 'quantity': 0}], expect=400)
        self.assertEqual(self.package.items.count(), 3)

    def test_a_service_listed_twice_is_refused(self):
        items = self._items() + [{'service': self.treatment.id, 'quantity': 1}]

        self._adjust_sessions(items, expect=400)

    def test_a_service_that_is_not_a_number_is_refused(self):
        self._adjust_sessions([{'service': 'abc', 'quantity': 2}], expect=400)

    def test_an_ordinary_edit_cannot_change_the_sessions_even_for_the_owner(self):
        refused = self.client.patch(
            f'{PACKAGES}{self.package.id}/', {'items': self._items(treatment=8)}, format='json',
        )

        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn('Adjust sessions', str(refused.data['items']))
        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)

    def test_an_ordinary_edit_that_sends_the_services_back_unchanged_is_not_refused(self):
        """An older screen sends the whole package with every edit; the unchanged services are not a change."""
        response = self.client.patch(
            f'{PACKAGES}{self.package.id}/', {'items': self._items(), 'notes': 'Bring the exercise sheet.'}, format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([entry.action for entry in self.package.audit_logs.order_by('-id')[:1]], ['UPDATED'])

    def test_a_price_sent_with_the_adjustment_is_ignored(self):
        response = self.client.post(
            f'{PACKAGES}{self.package.id}/adjust-sessions/',
            {'items': self._items(treatment=8), 'reason': 'Because.', 'price': '1.00'}, format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(PrivatePackageSession.objects.get(pk=self.package.pk).price, NEURO_PRICE)


# ── Who may ──────────────────────────────────────────────────────────────────

class TheServiceHoldsTheReasonRuleItselfTests(AdjustSessionsTestBase):
    """
    The request checks the reason too, but `adjust_sessions` is the one place every caller goes through (a screen, a
    script, a later feature), so the rule is held there as well and is tested there, without the request in front of it.
    """

    def _adjust(self, reason, items=None):
        return package_service.adjust_sessions(self.admin, self.package, items or self._items(treatment=8), reason)

    def test_a_missing_or_blank_reason_is_refused_and_nothing_is_written(self):
        before = self._audit_count()
        for reason in (None, '', '   '):
            with self.subTest(reason), self.assertRaises(ValidationError) as caught:
                self._adjust(reason)
            self.assertIn('reason', caught.exception.detail)
        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)
        self.assertEqual(self._audit_count(), before)

    def test_a_reason_may_be_500_characters_and_not_501(self):
        with self.assertRaises(ValidationError) as caught:
            self._adjust('a' * 501)
        self.assertIn('reason', caught.exception.detail)
        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)

        self._adjust('a' * 500)

        self.assertEqual(self._item(self.package, self.treatment).quantity, 8)

    def test_the_reason_is_kept_without_the_spaces_around_it(self):
        self._adjust('   Two more treatments were agreed.   ')

        entry = self.package.audit_logs.filter(action='SESSIONS_ADJUSTED').latest('id')
        self.assertEqual(entry.reason, 'Two more treatments were agreed.')

    def test_a_blank_reason_is_checked_before_anything_else_changes(self):
        with self.assertRaises(ValidationError):
            self._adjust('   ', items=self._items(treatment=2))       # also below what is used: still the reason that is reported first

        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)


class OnlyTheOwnerMayAdjustTests(AdjustSessionsTestBase):
    def test_nobody_else_may_and_nothing_is_written(self):
        before = self._audit_count()
        for role in ALL_ROLES:
            if role == 'OWNER':
                continue
            with self.subTest(role):
                self._login(role)
                self._adjust_sessions(self._items(treatment=8), expect=403)
        self._owner()
        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)
        self.assertEqual(self._audit_count(), before)

    def test_someone_who_is_not_signed_in_is_refused(self):
        self.client.force_authenticate(None)

        self._adjust_sessions(self._items(treatment=8), expect=401)

    def test_another_clinics_owner_cannot_adjust_it(self):
        self._login('OWNER', clinic=self.other_clinic)

        self._adjust_sessions(self._items(treatment=8), expect=404)

        self.assertEqual(self._item(self.package, self.treatment).quantity, 6)

    def test_a_permission_group_does_not_give_a_manager_this_right(self):
        manager = self._group(
            self._user('manager-group@x.com', 'BRANCH_MANAGER'), 'Everything', patients='edit', invoices='edit', manage_clinical='edit',
        )
        self._as(manager)

        self._adjust_sessions(self._items(treatment=8), expect=403)


# ── The history keeps it ─────────────────────────────────────────────────────

class AdjustSessionsHistoryTests(AdjustSessionsTestBase):
    def test_the_entry_says_who_when_what_and_why(self):
        started = timezone.now() - timedelta(seconds=2)

        self._adjust_sessions(self._items(treatment=8), reason='Two more treatments were agreed.')

        entries = list(self.package.audit_logs.filter(action='SESSIONS_ADJUSTED'))
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(entry.reason, 'Two more treatments were agreed.')
        self.assertEqual(entry.changes['items']['quantity_changed'], [{'service': 'Treatment', 'from': 6, 'to': 8}])
        self.assertTrue(started <= entry.created_at <= timezone.now() + timedelta(seconds=2))
        self.assertFalse(self.package.audit_logs.filter(action='UPDATED').exists())

    def test_the_history_screen_lists_it_with_its_name_and_the_person(self):
        self._adjust_sessions(self._items(treatment=8))

        first = self._history(self.package)[0]

        self.assertEqual((first['action'], first['action_display']), ('SESSIONS_ADJUSTED', 'Sessions Adjusted'))
        self.assertEqual(first['user_name'], self.admin.get_full_name())
        self.assertTrue(first['reason'])

    def test_two_adjustments_are_two_entries_newest_first(self):
        self._adjust_sessions(self._items(treatment=8), reason='First.')
        self._adjust_sessions(self._items(treatment=9), reason='Second.')

        reasons = [row['reason'] for row in self._history(self.package) if row['action'] == 'SESSIONS_ADJUSTED']

        self.assertEqual(reasons, ['Second.', 'First.'])

    def test_a_clinician_sees_the_entry_because_it_is_a_session_entry_not_a_money_entry(self):
        self._adjust_sessions(self._items(treatment=8))
        self._login('PRACTITIONER')

        actions = [row['action'] for row in self._history(self.package)]

        self.assertIn('SESSIONS_ADJUSTED', actions)

    def test_a_refused_adjustment_writes_nothing(self):
        before = self._audit_count()

        self._adjust_sessions(self._items(treatment=2), expect=400)
        self._adjust_sessions(self._items(treatment=8), reason='', expect=400)
        self._login('STAFF')
        self._adjust_sessions(self._items(treatment=8), expect=403)

        self.assertEqual(self._audit_count(), before)

    def test_the_action_is_one_of_the_audit_choices(self):
        self.assertEqual(dict(PrivatePackageSessionAuditLog.ACTION_CHOICES)['SESSIONS_ADJUSTED'], 'Sessions Adjusted')
