"""
Audit history of a package, client concern 8.G, 2026-12-28.

The client's section G ends: "All package assignments, deductions, reversals, cancellations and financial adjustments
should be recorded with the responsible user and timestamp." This file takes each of those, one by one, and checks the
history the package screen reads (Edit History):

  * assignments         an appointment added to or removed from the package
  * deductions          a session used because the appointment was completed (or a no-show the clinic counts)
  * reversals           a session restored because the completion was undone, or released because the appointment was cancelled
  * cancellations       the package itself cancelled
  * financial           a payment, a refund, lowering what is owed
  * and the Owner's changes to the sessions (Adjust sessions, with a reason)

Every entry names the person and the time, each event writes exactly one entry, the list reads newest first, and nothing can
edit or remove an entry through the API.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.patients.models import PrivatePackageSession
from apps.patients.test_package_billing import MoneyTestBase
from apps.patients.test_package_patient_assignment import PACKAGES


class HistoryTestBase(MoneyTestBase):
    def setUp(self):
        super().setUp()
        self.package = self._package()

    def _entries(self, package=None, action=None):
        """The history as the Owner reads it (a clinician is not sent the money entries), newest first."""
        self._owner()
        rows = self._history(package or self.package)
        return [row for row in rows if action is None or row['action'] == action]

    def _one(self, action, package=None):
        rows = self._entries(package, action)
        self.assertEqual(len(rows), 1, f'{action}: {rows}')
        return rows[0]

    def _when(self, entry):
        return parse_datetime(entry['created_at'])

    def _says_who_and_when(self, entry, person, since):
        self.assertEqual(entry['user'], person.id, entry)
        self.assertEqual(entry['user_name'], person.get_full_name(), entry)
        self.assertTrue(since <= self._when(entry) <= timezone.now() + timedelta(seconds=2), entry['created_at'])


# ── The client's list, one kind of event at a time ───────────────────────────

class EachKindOfEventIsRecordedTests(HistoryTestBase):
    def setUp(self):
        super().setUp()
        self.since = timezone.now() - timedelta(seconds=2)

    def test_adding_a_package(self):
        staff = self._login('STAFF')
        package = self._package()

        entry = self._one('CREATED', package)

        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(len(self._entries(package)), 1)

    def test_assigning_an_appointment(self):
        staff = self._login('STAFF')
        appointment = self._appointment_in(self.shoulder)
        self._assign(self.package, appointment)

        entry = self._one('APPOINTMENT_ASSIGNED')

        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(entry['appointment'], appointment.id)

    def test_removing_an_appointment(self):
        appointment = self._held(self.package, self.shoulder)
        manager = self._login('BRANCH_MANAGER')

        response = self.client.post(
            f'{PACKAGES}{self.package.id}/unassign-appointment/', {'appointment': appointment.id}, format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        entry = self._one('APPOINTMENT_UNASSIGNED')
        self._says_who_and_when(entry, manager, self.since)
        self.assertEqual(entry['appointment'], appointment.id)

    def test_a_deduction_is_credited_to_the_person_who_completed_the_appointment(self):
        appointment = self._held(self.package, self.shoulder)
        staff = self._login('STAFF')

        self._complete(appointment)

        entry = self._one('SESSION_USED')
        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(entry['appointment'], appointment.id)

    def test_a_reversal_is_credited_to_the_person_who_undid_the_completion(self):
        appointment = self._held(self.package, self.shoulder)
        self._complete(appointment)
        manager = self._login('BRANCH_MANAGER')

        self._patch_status(appointment, 'SCHEDULED')

        entry = self._one('SESSION_RESTORED')
        self._says_who_and_when(entry, manager, self.since)
        self.assertEqual(entry['appointment'], appointment.id)
        self.assertEqual(self._counts(self.package)['completed'], 0)

    def test_a_cancelled_appointment_releases_its_session_and_names_who_cancelled_it(self):
        appointment = self._held(self.package, self.shoulder)
        staff = self._login('STAFF')

        self._cancel(appointment)

        entry = self._one('SESSION_RELEASED')
        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(entry['appointment'], appointment.id)

    def test_a_no_show_the_clinic_counts_is_a_deduction_with_the_rule_named(self):
        appointment = self._held(self.package, self.shoulder)
        staff = self._login('STAFF')

        self._patch_status(appointment, 'NO_SHOW')

        entry = self._one('SESSION_USED')
        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(entry['changes']['no_show_rule'], 'COUNTS')

    def test_a_no_show_the_clinic_gives_back_is_a_release_with_the_rule_named(self):
        self._set_rule('RETURNS')
        appointment = self._held(self.package, self.shoulder)
        staff = self._login('STAFF')

        self._patch_status(appointment, 'NO_SHOW')

        entry = self._one('SESSION_RELEASED')
        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(entry['changes']['no_show_rule'], 'RETURNS')

    def test_cancelling_the_package(self):
        manager = self._login('BRANCH_MANAGER')

        response = self.client.patch(f'{PACKAGES}{self.package.id}/', {'status': 'CANCELLED'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        entry = self._one('STATUS_CHANGED')
        self._says_who_and_when(entry, manager, self.since)
        self.assertIn('CANCELLED', str(entry['changes']['status']))

    def test_changing_the_name_the_price_and_the_notes(self):
        self._owner()
        response = self.client.patch(
            f'{PACKAGES}{self.package.id}/', {'title': 'Renamed', 'price': '6000.00', 'notes': 'Agreed.'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        entry = self._one('UPDATED')

        self._says_who_and_when(entry, self.admin, self.since)
        self.assertEqual(set(entry['changes']), {'title', 'price', 'notes'})
        self.assertEqual(entry['changes']['price'], {'from': '7200.00', 'to': '6000.00'})

    def test_a_payment(self):
        staff = self._login('STAFF')
        self._pay(self.package, '1500')

        entry = self._one('PAYMENT_RECORDED')

        self._says_who_and_when(entry, staff, self.since)
        self.assertEqual(Decimal(entry['changes']['amount']), Decimal('1500'))

    def test_a_refund_with_its_reason(self):
        self._pay(self.package, '2000')
        self._owner()
        self._refund(self.package, '500', reason='Two sessions were not needed.')

        entry = self._one('REFUND_ISSUED')

        self._says_who_and_when(entry, self.admin, self.since)
        self.assertEqual(entry['reason'], 'Two sessions were not needed.')
        self.assertEqual(Decimal(entry['changes']['amount']), Decimal('500'))

    def test_lowering_what_is_owed_with_its_reason(self):
        self._owner()
        self._adjust(self.package, '700', reason='Goodwill, agreed with the Owner.')

        entry = self._one('BALANCE_ADJUSTED')

        self._says_who_and_when(entry, self.admin, self.since)
        self.assertEqual(entry['reason'], 'Goodwill, agreed with the Owner.')
        self.assertEqual(Decimal(entry['changes']['amount']), Decimal('700'))

    def test_adjusting_the_sessions_with_its_reason(self):
        self._owner()
        items = [{'service': self.physio.id, 'quantity': 8}]
        response = self.client.post(
            f'{PACKAGES}{self.package.id}/adjust-sessions/', {'items': items, 'reason': 'Two more were agreed.'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        entry = self._one('SESSIONS_ADJUSTED')

        self._says_who_and_when(entry, self.admin, self.since)
        self.assertEqual(entry['reason'], 'Two more were agreed.')
        self.assertEqual(entry['changes']['items']['quantity_changed'], [{'service': 'Physio Session', 'from': 6, 'to': 8}])


# ── The history as a whole ───────────────────────────────────────────────────

class TheHistoryAsAWholeTests(HistoryTestBase):
    def _a_busy_package(self):
        """Assignments, a deduction, a reversal, a deduction again, a cancellation, three money entries and an adjustment."""
        staff = self._login('STAFF')
        first = self._held(self.package, self.shoulder)
        second = self._held(self.package, self.knee)
        self._complete(first)
        manager = self._login('BRANCH_MANAGER')
        self._patch_status(first, 'SCHEDULED')
        self._complete(first)
        self._login('STAFF')
        self._cancel(second)
        self._pay(self.package, '3000')
        self._owner()
        self._refund(self.package, '500')
        self._adjust(self.package, '200')
        self.client.post(
            f'{PACKAGES}{self.package.id}/adjust-sessions/',
            {'items': [{'service': self.physio.id, 'quantity': 7}], 'reason': 'One more was agreed.'}, format='json',
        )
        return staff, manager

    def test_every_entry_of_a_busy_package_names_a_person_and_a_time(self):
        self._a_busy_package()

        entries = self._entries()

        self.assertEqual(len(entries), 11)
        for entry in entries:
            with self.subTest(entry['action']):
                self.assertIsNotNone(entry['user'], entry)
                self.assertTrue(entry['user_name'], entry)
                self.assertIsNotNone(self._when(entry), entry)

    def test_each_event_wrote_exactly_one_entry(self):
        self._a_busy_package()

        actions = [row['action'] for row in self._entries()]

        expected = {
            'CREATED': 1, 'APPOINTMENT_ASSIGNED': 2, 'SESSION_USED': 2, 'SESSION_RESTORED': 1, 'SESSION_RELEASED': 1,
            'PAYMENT_RECORDED': 1, 'REFUND_ISSUED': 1, 'BALANCE_ADJUSTED': 1, 'SESSIONS_ADJUSTED': 1,
        }
        self.assertEqual({action: actions.count(action) for action in set(actions)}, expected)

    def test_the_list_reads_newest_first(self):
        self._a_busy_package()

        entries = self._entries()

        times = [self._when(entry) for entry in entries]
        self.assertEqual(times, sorted(times, reverse=True))
        self.assertEqual(entries[0]['action'], 'SESSIONS_ADJUSTED')
        self.assertEqual(entries[-1]['action'], 'CREATED')

    def test_completing_the_same_appointment_again_does_not_deduct_twice(self):
        appointment = self._held(self.package, self.shoulder)
        self._complete(appointment)

        again = self.client.post(f'/api/appointments/{appointment.id}/complete/', {}, format='json')

        self.assertIn(again.status_code, (200, 400), getattr(again, 'data', None))
        self.assertEqual(len(self._entries(action='SESSION_USED')), 1)
        self.assertEqual(self._counts(self.package)['completed'], 1)

    def test_undoing_a_completion_twice_does_not_restore_twice(self):
        appointment = self._held(self.package, self.shoulder)
        self._complete(appointment)
        self._patch_status(appointment, 'SCHEDULED')
        self._patch_status(appointment, 'SCHEDULED')

        self.assertEqual(len(self._entries(action='SESSION_RESTORED')), 1)
        self.assertEqual(self._counts(self.package)['completed'], 0)


# ── Nothing edits the history ────────────────────────────────────────────────

class TheHistoryCannotBeChangedTests(HistoryTestBase):
    def test_the_history_address_only_reads(self):
        self._owner()
        url = f'{PACKAGES}{self.package.id}/history/'
        before = self.package.audit_logs.count()

        for method in ('post', 'put', 'patch', 'delete'):
            with self.subTest(method):
                response = getattr(self.client, method)(url, {'action': 'CREATED'}, format='json')
                self.assertIn(response.status_code, (403, 404, 405))

        self.assertEqual(self.package.audit_logs.count(), before)

    def test_there_is_no_address_for_one_entry(self):
        self._owner()
        entry = self.package.audit_logs.first()

        for url in (
            f'{PACKAGES}{self.package.id}/history/{entry.id}/', f'/api/private-package-audit-logs/{entry.id}/',
            '/api/private-package-audit-logs/', f'/api/private-package-session-audit-logs/{entry.id}/',
        ):
            for method in ('get', 'patch', 'delete'):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 404)

    def test_a_package_cannot_be_deleted_so_its_history_stays(self):
        self._owner()

        response = self.client.delete(f'{PACKAGES}{self.package.id}/')

        self.assertEqual(response.status_code, 405)
        self.assertTrue(PrivatePackageSession.objects.filter(pk=self.package.pk).exists())
        self.assertGreaterEqual(self.package.audit_logs.count(), 1)

    def test_a_clinician_reads_the_session_entries_and_not_the_money_entries(self):
        self._pay(self.package, '1000')
        appointment = self._held(self.package, self.shoulder)
        self._complete(appointment)
        self._login('PRACTITIONER')

        actions = {row['action'] for row in self._history(self.package)}

        self.assertEqual(actions, {'CREATED', 'APPOINTMENT_ASSIGNED', 'SESSION_USED'})
