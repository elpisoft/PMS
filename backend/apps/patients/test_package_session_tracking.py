"""
Automatic session tracking, client concern 8.D, 2026-12-26.

The client's section D asks for eight things. This file checks each one against the real API and the real status paths:

  1. Purchased, completed and remaining sessions are tracked once a package is assigned.
  2. One eligible session is deducted when an appointment is marked Completed.
  3. Nothing is deducted when an appointment is booked, confirmed, checked in, started, rescheduled or cancelled.
  4. The clinic's configured policy applies to no-shows.
  5. A session is never deducted twice, and a balance never goes below zero.
  6. A deducted session is restored when an incorrect completion is reversed.
  7. When more than one package is eligible, staff choose which one covers the appointment.
  8. Deductions, reversals and manual adjustments are recorded in the audit history.

And the initial assessment safeguard: a new initial assessment must never use a treatment package's session by itself.

A session is *held* (shown as Booked) from the moment an appointment is assigned, so the same session cannot be given
to two appointments. It is *deducted* (shown as Completed) only when the appointment is marked Completed.
"""
from datetime import date, time, timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalTemplate
from apps.clinics.models import Clinic
from apps.patients.models import ClinicPackageSettings, PrivatePackageSessionUsage
from apps.patients.services.package_session_rules import PackageSessionUnavailable
from apps.patients.test_package_patient_assignment import ALL_ROLES, PACKAGES, PatientAssignmentTestBase

APPOINTMENTS = '/api/appointments/'
SETTINGS = '/api/package-settings/'

SEND_DNA_FOLLOWUP = 'apps.notifications.services.communication_service.send_dna_followup'


class SessionTrackingTestBase(PatientAssignmentTestBase):
    def _package(self, sessions=6):
        """A package of physiotherapy sessions, added to the patient from a clinic package."""
        if sessions == 6:
            return self._add_package(self.six_physio)
        template = self._template(name=f'{sessions} Physiotherapy', price=Decimal('1000'), items=[(self.physio, sessions)])
        return self._add_package(template)

    def _held(self, package, case=None, service=None, status='SCHEDULED'):
        """An appointment added to the package, so one session is held for it."""
        appointment = self._appointment_in(case, service=service, status=status)
        self._assign(package, appointment)
        return appointment

    def _do(self, appointment, action, body=None, expect=200):
        response = self.client.post(f'{APPOINTMENTS}{appointment.id}/{action}/', body or {}, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _complete(self, appointment):
        return self._do(appointment, 'complete')

    def _cancel(self, appointment):
        return self._do(appointment, 'cancel', {'cancellation_reason': 'The patient asked to cancel.'})

    def _patch_status(self, appointment, status, expect=200):
        with mock.patch(SEND_DNA_FOLLOWUP):     # a no-show sends the patient a follow-up; not wanted here
            response = self.client.patch(f'{APPOINTMENTS}{appointment.id}/', {'status': status}, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response

    def _counts(self, package):
        data = self._read(package)
        return {
            'total': data['total_sessions'], 'completed': data['completed_sessions'],
            'booked': data['booked_sessions'], 'remaining': data['remaining_sessions'],
        }

    def _actions(self, package):
        return list(package.audit_logs.order_by('id').values_list('action', flat=True))

    def _set_rule(self, policy):
        response = self.client.patch(SETTINGS, {'no_show_policy': policy}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def _usage(self, appointment):
        return PrivatePackageSessionUsage.objects.get(appointment=appointment)


# ── 1, 2 and 3: a session is held when assigned and used when Completed ──────

class SessionIsUsedWhenCompletedTests(SessionTrackingTestBase):
    def test_a_new_package_shows_purchased_and_remaining(self):
        package = self._package()

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})

    def test_assigning_an_appointment_books_a_session_and_deducts_nothing(self):
        package = self._package()
        self._held(package, self.shoulder)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})
        item = self._read(package)['items'][0]
        self.assertEqual((item['completed'], item['booked'], item['used'], item['remaining']), (0, 1, 1, 5))
        self.assertEqual(self._actions(package), ['CREATED', 'APPOINTMENT_ASSIGNED'])

    def test_marking_the_appointment_completed_uses_the_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._complete(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        item = self._read(package)['items'][0]
        self.assertEqual((item['completed'], item['booked'], item['used'], item['remaining']), (1, 0, 1, 5))

    def test_confirming_checking_in_and_starting_deduct_nothing(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        for action in ('confirm', 'check_in', 'start'):
            self._do(appointment, action)
            self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5}, action)

        self.assertEqual(self._actions(package), ['CREATED', 'APPOINTMENT_ASSIGNED'])

    def test_rescheduling_deducts_nothing(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        appointment.date = date.today() + timedelta(days=7)
        appointment.start_time, appointment.end_time = time(15, 0), time(15, 30)
        appointment.save()

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})
        self.assertEqual(self._actions(package), ['CREATED', 'APPOINTMENT_ASSIGNED'])

    def test_cancelling_a_booked_appointment_gives_its_session_back_and_deducts_nothing(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._cancel(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        self.assertEqual(self._actions(package), ['CREATED', 'APPOINTMENT_ASSIGNED', 'SESSION_RELEASED'])

    def test_a_clinical_note_completes_the_appointment_and_uses_the_session(self):
        """Writing a note already marks the appointment Completed (existing rule), so it uses the session like the button."""
        package = self._package()
        appointment = self._held(package, self.shoulder)
        template = ClinicalTemplate.objects.create(
            name='SOAP', clinic=self.clinic, created_by=self.admin, is_active=True, structure={'sections': []},
        )

        ClinicalNote.objects.create(
            patient=self.patient, clinic=self.clinic, appointment=appointment, template=template,
            date=date.today(), created_by=self.practitioner_user, practitioner=self.practitioner, status='drafted',
        )

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'COMPLETED')
        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        used = package.audit_logs.get(action='SESSION_USED')
        self.assertEqual(used.user, self.practitioner_user)      # the note's writer, not the last person to edit the visit

    def test_the_sessions_window_lists_each_session_with_its_state(self):
        package = self._package()
        done = self._held(package, self.shoulder)
        waiting = self._held(package, self.knee)
        self._complete(done)

        rows = {row['appointment']: row for row in self._used_sessions(package)}

        self.assertEqual(rows[done.id]['session_state'], 'COMPLETED')
        self.assertEqual(rows[waiting.id]['session_state'], 'BOOKED')
        self.assertFalse(rows[waiting.id]['is_overdue'])

    def test_a_booked_session_in_the_past_is_flagged_overdue_and_stays_held(self):
        package = self._package()
        stale = self._appointment_in(self.shoulder)
        stale.date = date.today() - timedelta(days=9)
        stale.save()
        self._assign(package, stale)

        row = self._used_sessions(package)[0]

        self.assertEqual((row['session_state'], row['is_overdue']), ('BOOKED', True))
        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})

    def test_a_cancelled_appointment_is_not_listed_as_a_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._cancel(appointment)

        self.assertEqual(self._used_sessions(package), [])


# ── 5: never twice, never below zero ─────────────────────────────────────────

class NoDuplicateDeductionsTests(SessionTrackingTestBase):
    def test_marking_completed_twice_deducts_once_and_logs_once(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._complete(appointment)
        self._complete(appointment)

        self.assertEqual(self._counts(package)['completed'], 1)
        self.assertEqual(self._actions(package).count('SESSION_USED'), 1)

    def test_saving_a_completed_appointment_again_deducts_and_logs_nothing_more(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        appointment.refresh_from_db()
        appointment.notes = 'Follow up in two weeks.'
        appointment.save()

        self.assertEqual(self._counts(package)['completed'], 1)
        self.assertEqual(self._actions(package).count('SESSION_USED'), 1)

    def test_an_appointment_can_only_be_in_one_package_so_one_session_covers_one_visit(self):
        first, second = self._package(), self._package()
        appointment = self._held(first, self.shoulder)

        response = self._assign(second, appointment, expect=400)

        self.assertIn('already assigned', str(response.data))
        self.assertEqual(self._counts(second)['booked'], 0)

    def test_booked_sessions_stop_a_package_being_over_booked(self):
        """Holding a session when it is assigned (not when it is completed) is what keeps the balance from going below zero."""
        package = self._package(2)
        self._held(package, self.shoulder)
        self._held(package, self.shoulder)

        response = self._assign(package, self._appointment_in(self.knee), expect=400)

        self.assertIn('No sessions left', str(response.data))
        self.assertEqual(self._counts(package), {'total': 2, 'completed': 0, 'booked': 2, 'remaining': 0})

    def test_completing_the_booked_visits_never_takes_the_balance_below_zero(self):
        package = self._package(2)
        first, second = self._held(package, self.shoulder), self._held(package, self.shoulder)

        self._complete(first)
        self._complete(second)

        self.assertEqual(self._counts(package), {'total': 2, 'completed': 2, 'booked': 0, 'remaining': 0})

    def test_a_released_appointment_cannot_come_back_when_its_session_was_given_to_another(self):
        package = self._package(1)
        first = self._held(package)
        self._cancel(first)
        self._held(package)                     # takes the one session

        response = self._patch_status(first, 'SCHEDULED', expect=400)

        self.assertIn('no free session', response.data['detail'])
        first.refresh_from_db()
        self.assertEqual(first.status, 'CANCELLED')
        self.assertEqual(self._counts(package), {'total': 1, 'completed': 0, 'booked': 1, 'remaining': 0})

    def test_a_released_appointment_can_come_back_while_its_session_is_still_free(self):
        package = self._package(1)
        appointment = self._held(package)
        self._cancel(appointment)

        self._patch_status(appointment, 'SCHEDULED')

        self.assertEqual(self._counts(package), {'total': 1, 'completed': 0, 'booked': 1, 'remaining': 0})

    def test_a_restored_deleted_appointment_is_checked_the_same_way(self):
        package = self._package(1)
        first = self._held(package)
        first.soft_delete()
        self._held(package)

        with self.assertRaises(PackageSessionUnavailable):
            first.restore()

        first.refresh_from_db()
        self.assertTrue(first.is_deleted)

    def test_marking_a_booked_appointment_completed_is_never_refused(self):
        package = self._package(1)
        appointment = self._held(package)

        self._complete(appointment)

        self.assertEqual(self._counts(package), {'total': 1, 'completed': 1, 'booked': 0, 'remaining': 0})


# ── 6: reversing an incorrect completion ─────────────────────────────────────

class ReversingACompletionTests(SessionTrackingTestBase):
    def test_undoing_completed_restores_the_session_and_keeps_it_booked(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        self._patch_status(appointment, 'IN_PROGRESS')

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})
        self.assertEqual(
            self._actions(package), ['CREATED', 'APPOINTMENT_ASSIGNED', 'SESSION_USED', 'SESSION_RESTORED'],
        )

    def test_completing_again_after_an_undo_uses_exactly_one_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)
        self._patch_status(appointment, 'IN_PROGRESS')

        self._complete(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        self.assertEqual(self._actions(package)[2:], ['SESSION_USED', 'SESSION_RESTORED', 'SESSION_USED'])

    def test_cancelling_after_completion_gives_the_session_back(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        self._cancel(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        restored = package.audit_logs.get(action='SESSION_RESTORED')
        self.assertIn('cancelled after it had used the session', restored.reason)

    def test_removing_a_completed_appointment_from_the_package_returns_the_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        response = self.client.post(
            f'{PACKAGES}{package.id}/unassign-appointment/', {'appointment': appointment.id}, format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        self.assertEqual(
            self._actions(package)[-2:], ['APPOINTMENT_UNASSIGNED', 'SESSION_RESTORED'],
        )

    def test_a_deleted_appointment_gives_its_session_back(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        appointment.soft_delete()

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        self.assertEqual(self._actions(package)[-1], 'SESSION_RESTORED')

    def test_deleting_an_appointment_for_good_frees_the_session_and_keeps_the_history(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        response = self.client.delete(f'{APPOINTMENTS}{appointment.id}/')

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        line = package.audit_logs.get(action='SESSION_RESTORED')
        self.assertEqual(line.reason, 'The appointment was deleted.')
        self.assertEqual(line.changes['case']['title'], 'Right shoulder rehabilitation')
        self.assertIsNone(line.appointment)


# ── 4: the clinic's no-show rule ─────────────────────────────────────────────

class NoShowRuleTests(SessionTrackingTestBase):
    def test_the_default_rule_counts_a_no_show_as_a_used_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._patch_status(appointment, 'NO_SHOW')

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        self.assertTrue(self._usage(appointment).no_show_counted)
        used = package.audit_logs.get(action='SESSION_USED')
        self.assertEqual(used.changes['no_show_rule'], 'COUNTS')
        self.assertIn('counts it as a used session', used.reason)

    def test_the_other_rule_gives_the_session_back_for_a_no_show(self):
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._patch_status(appointment, 'NO_SHOW')

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        self.assertFalse(self._usage(appointment).no_show_counted)
        released = package.audit_logs.get(action='SESSION_RELEASED')
        self.assertEqual(released.changes['no_show_rule'], 'RETURNS')

    def test_did_not_arrive_follows_the_same_rule(self):
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._patch_status(appointment, 'DNA')

        self.assertEqual(self._counts(package)['remaining'], 6)

    def test_changing_the_rule_does_not_change_a_no_show_that_already_happened(self):
        package = self._package()
        earlier = self._held(package, self.shoulder)
        self._patch_status(earlier, 'NO_SHOW')                  # counted, under the default rule
        self._set_rule('RETURNS')
        later = self._held(package, self.knee)

        self._patch_status(later, 'NO_SHOW')                    # returned, under the new rule

        self.assertTrue(self._usage(earlier).no_show_counted)
        self.assertFalse(self._usage(later).no_show_counted)
        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})

    def test_undoing_a_counted_no_show_restores_the_session_and_keeps_it_booked(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._patch_status(appointment, 'NO_SHOW')

        self._patch_status(appointment, 'SCHEDULED')

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})
        self.assertEqual(self._actions(package)[-1], 'SESSION_RESTORED')
        self.assertTrue(self._usage(appointment).no_show_counted)

    def test_undoing_a_returned_no_show_takes_a_session_again_only_while_one_is_free(self):
        self._set_rule('RETURNS')
        package = self._package(1)
        first = self._held(package)
        self._patch_status(first, 'NO_SHOW')                   # returned
        second = self._held(package)                           # takes the one session

        response = self._patch_status(first, 'SCHEDULED', expect=400)

        self.assertIn('no free session', response.data['detail'])
        first.refresh_from_db()
        self.assertEqual(first.status, 'NO_SHOW')
        self.assertEqual(second.status, 'SCHEDULED')

    def test_a_no_show_that_becomes_dna_keeps_the_rule_it_was_given(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._patch_status(appointment, 'NO_SHOW')              # counted
        self._set_rule('RETURNS')

        self._patch_status(appointment, 'DNA')

        self.assertTrue(self._usage(appointment).no_show_counted)
        self.assertEqual(self._counts(package)['completed'], 1)
        self.assertEqual(self._actions(package).count('SESSION_USED'), 1)

    def test_completing_a_no_show_afterwards_uses_the_session_once(self):
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._patch_status(appointment, 'NO_SHOW')              # returned

        self._complete(appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        self.assertTrue(self._usage(appointment).no_show_counted)

    def test_adding_an_appointment_that_is_already_a_no_show_takes_the_rule_at_that_moment(self):
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._appointment_in(self.shoulder, status='NO_SHOW')

        self._assign(package, appointment)

        self.assertFalse(self._usage(appointment).no_show_counted)
        self.assertEqual(self._counts(package)['remaining'], 6)

    def test_adding_an_appointment_that_is_already_completed_uses_the_session_and_says_so(self):
        package = self._package()
        appointment = self._appointment_in(self.shoulder, status='COMPLETED')

        self._assign(package, appointment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})
        used = package.audit_logs.get(action='SESSION_USED')
        self.assertIn('already Completed when it was added', used.reason)


# ── The clinic's rule: who can read and change it ────────────────────────────

class PackageSettingsApiTests(SessionTrackingTestBase):
    def test_the_default_rule_counts_a_no_show(self):
        response = self.client.get(SETTINGS)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['no_show_policy'], 'COUNTS')

    def test_an_owner_can_change_the_rule_and_it_records_who(self):
        response = self.client.patch(SETTINGS, {'no_show_policy': 'RETURNS'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['no_show_policy'], 'RETURNS')
        self.assertEqual(response.data['modified_by_name'], self.admin.get_full_name())
        self.assertEqual(self.client.get(SETTINGS).data['no_show_policy'], 'RETURNS')

    def test_only_an_owner_or_branch_manager_can_change_it_and_everyone_signed_in_can_read_it(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                user = self.admin if role == 'OWNER' else self._user(f'{role.lower()}@x.com', role)
                self.client.force_authenticate(user)

                self.assertEqual(self.client.get(SETTINGS).status_code, 200)
                changed = self.client.patch(SETTINGS, {'no_show_policy': 'COUNTS'}, format='json')
                self.assertEqual(changed.status_code, 200 if role in ('OWNER', 'BRANCH_MANAGER') else 403, role)

    def test_an_unknown_rule_is_refused(self):
        response = self.client.patch(SETTINGS, {'no_show_policy': 'IGNORE'}, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get(SETTINGS).data['no_show_policy'], 'COUNTS')

    def test_someone_who_is_not_signed_in_gets_nothing(self):
        self.client.force_authenticate(None)

        self.assertIn(self.client.get(SETTINGS).status_code, (401, 403))
        self.assertIn(self.client.patch(SETTINGS, {'no_show_policy': 'RETURNS'}, format='json').status_code, (401, 403))

    def test_a_branch_shares_the_main_clinics_rule_and_another_clinic_has_its_own(self):
        branch = Clinic.objects.create(name='Branch Two', parent_clinic=self.clinic)
        branch_user = self._user('branch.staff@x.com', 'STAFF', clinic=branch)
        outsider = self._user('outsider@x.com', 'OWNER', clinic=self.other_clinic)
        self._set_rule('RETURNS')

        self.client.force_authenticate(branch_user)
        self.assertEqual(self.client.get(SETTINGS).data['no_show_policy'], 'RETURNS')
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(SETTINGS).data['no_show_policy'], 'COUNTS')
        self.assertEqual(ClinicPackageSettings.objects.count(), 2)

    def test_a_branch_appointments_no_show_follows_the_main_clinics_rule(self):
        self._set_rule('RETURNS')
        branch = Clinic.objects.create(name='Branch Three', parent_clinic=self.clinic)
        package = self._package()
        package.clinic = branch
        package.save(update_fields=['clinic'])
        appointment = self._held(package, self.shoulder)

        self._patch_status(appointment, 'NO_SHOW')

        self.assertFalse(self._usage(appointment).no_show_counted)


# ── 7: staff choose the package ──────────────────────────────────────────────

class StaffChoosePackageTests(SessionTrackingTestBase):
    def test_completing_an_appointment_never_picks_a_package_by_itself(self):
        first, second = self._package(), self._package()
        appointment = self._appointment_in(self.shoulder)

        self._complete(appointment)

        self.assertEqual(self._counts(first)['completed'], 0)
        self.assertEqual(self._counts(second)['completed'], 0)
        self.assertFalse(PrivatePackageSessionUsage.objects.filter(appointment=appointment).exists())
        self.assertNotIn('SESSION_USED', self._actions(first) + self._actions(second))

    def test_only_the_package_staff_chose_is_used(self):
        first, second = self._package(), self._package()
        appointment = self._held(second, self.shoulder)

        self._complete(appointment)

        self.assertEqual(self._counts(first), {'total': 6, 'completed': 0, 'booked': 0, 'remaining': 6})
        self.assertEqual(self._counts(second), {'total': 6, 'completed': 1, 'booked': 0, 'remaining': 5})

    def test_the_appointment_shows_which_package_covers_it(self):
        self._package()
        chosen = self._package()
        appointment = self._held(chosen, self.shoulder)

        data = self.client.get(f'{APPOINTMENTS}{appointment.id}/').data

        self.assertEqual(data['private_package_id'], chosen.id)


# ── The initial assessment safeguard ─────────────────────────────────────────

class InitialAssessmentSafeguardTests(SessionTrackingTestBase):
    """A patient with treatment sessions left can book and complete a new initial assessment without touching them."""

    def test_a_completed_assessment_that_is_not_in_the_package_uses_no_session(self):
        package = self._package()
        self._held(package, self.shoulder)
        assessment = self._appointment_in(self.shoulder, service=self.consult)

        self._complete(assessment)

        self.assertEqual(self._counts(package), {'total': 6, 'completed': 0, 'booked': 1, 'remaining': 5})
        self.assertNotIn('SESSION_USED', self._actions(package))

    def test_an_assessment_cannot_be_added_to_a_treatment_package(self):
        package = self._package()
        assessment = self._appointment_in(self.shoulder, service=self.consult)

        response = self._assign(package, assessment, expect=400)

        self.assertIn('not part of the package', str(response.data))
        self.assertFalse(PrivatePackageSessionUsage.objects.filter(appointment=assessment).exists())

    def test_a_package_that_includes_the_assessment_uses_only_that_line(self):
        template = self._template(name='Neuro rehab', items=[(self.consult, 1), (self.physio, 6)])
        package = self._add_package(template)
        assessment = self._held(package, self.shoulder, service=self.consult)

        self._complete(assessment)

        items = {row['service_name']: row for row in self._read(package)['items']}
        self.assertEqual((items['Initial Consultation']['completed'], items['Initial Consultation']['remaining']), (1, 0))
        self.assertEqual((items['Physio Session']['completed'], items['Physio Session']['remaining']), (0, 6))

    def test_a_package_that_is_not_active_takes_no_new_appointment(self):
        package = self._package()
        self.client.patch(f'{PACKAGES}{package.id}/', {'status': 'CANCELLED'}, format='json')

        response = self._assign(package, self._appointment_in(self.shoulder), expect=400)

        self.assertIn('active package', str(response.data))

    def test_an_expired_package_takes_no_appointment_after_its_last_day(self):
        template = self._template(name='Short', items=[(self.physio, 3)], validity_days=5)
        package = self._add_package(template)
        late = self._appointment_in(self.shoulder)
        late.date = date.today() + timedelta(days=30)
        late.save()

        response = self._assign(package, late, expect=400)

        self.assertIn('expired', str(response.data))

    def test_an_appointment_inside_the_validity_still_uses_its_session_when_marked_completed_late(self):
        """Validity is judged by the appointment's date when it is added; marking it Completed after the last day is fine."""
        template = self._template(name='Short', items=[(self.physio, 3)], validity_days=5)
        package = self._add_package(template)
        appointment = self._held(package, self.shoulder)
        package.expires_on = date.today() - timedelta(days=1)
        package.save(update_fields=['expires_on'])

        self._complete(appointment)

        self.assertEqual(self._counts(package)['completed'], 1)


# ── 8: the audit history ─────────────────────────────────────────────────────

class AuditHistoryTests(SessionTrackingTestBase):
    def test_a_used_session_records_who_what_and_when(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._do(appointment, 'start')

        self._complete(appointment)

        line = package.audit_logs.get(action='SESSION_USED')
        self.assertEqual(line.user, self.admin)
        self.assertEqual(line.appointment_id, appointment.id)
        self.assertEqual(line.changes['status'], {'from': 'IN_PROGRESS', 'to': 'COMPLETED'})
        self.assertEqual(line.changes['service'], 'Physio Session')
        self.assertEqual(line.changes['appointment_date'], date.today().isoformat())
        self.assertEqual(line.changes['case']['title'], 'Right shoulder rehabilitation')
        self.assertEqual(line.reason, 'The appointment was marked Completed.')
        self.assertIsNotNone(line.created_at)

    def test_marking_did_not_arrive_from_the_appointment_screen_records_who_did_it(self):
        # The appointment screen's "Did not arrive" saves the status in a second step that lists only its own fields;
        # the person who did it must still be on the history line.
        package = self._package()
        appointment = self._held(package, self.shoulder)

        with mock.patch(SEND_DNA_FOLLOWUP):
            response = self.client.patch(
                f'{APPOINTMENTS}{appointment.id}/edit/', {'arrival_status': 'DNA'}, format='json',
            )
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))

        line = package.audit_logs.get(action='SESSION_USED')
        self.assertEqual(line.user, self.admin)
        self.assertEqual(line.changes['status'], {'from': 'SCHEDULED', 'to': 'DNA'})

    def test_a_restored_session_records_who_reversed_it(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)
        self.client.force_authenticate(self._user('manager@x.com', 'BRANCH_MANAGER'))

        self._patch_status(appointment, 'SCHEDULED')

        line = package.audit_logs.get(action='SESSION_RESTORED')
        self.assertEqual(line.user.email, 'manager@x.com')
        self.assertIn('no longer Completed', line.reason)

    def test_a_patients_own_cancellation_is_not_blamed_on_the_last_person_who_edited_the_appointment(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        appointment.updated_by = self.admin
        appointment.save(update_fields=['updated_by', 'updated_at'])

        appointment.status = 'CANCELLED'
        appointment.save(update_fields=['status', 'updated_at'])      # as the patient's reminder link does: no user

        line = package.audit_logs.get(action='SESSION_RELEASED')
        self.assertIsNone(line.user)

    def test_a_manual_adjustment_of_the_package_is_recorded(self):
        """
        Superseded (2026-12-28, 8.G): the sessions were changed by sending the items with an ordinary edit and logged as
        UPDATED, with no reason. Now the Owner uses Adjust sessions, which needs a reason and logs SESSIONS_ADJUSTED.
        """
        package = self._package()
        self._held(package, self.shoulder)
        items = [{'service': self.physio.id, 'quantity': 8}]

        response = self.client.post(
            f'{PACKAGES}{package.id}/adjust-sessions/', {'items': items, 'reason': 'Two extra sessions agreed.'}, format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        line = package.audit_logs.get(action='SESSIONS_ADJUSTED')
        self.assertEqual(line.user, self.admin)
        self.assertEqual(line.reason, 'Two extra sessions agreed.')
        self.assertEqual(line.changes['items']['quantity_changed'], [{'service': 'Physio Session', 'from': 6, 'to': 8}])
        self.assertFalse(package.audit_logs.filter(action='UPDATED').exists())
        self.assertEqual(self._counts(package), {'total': 8, 'completed': 0, 'booked': 1, 'remaining': 7})

    def test_the_history_screen_gets_the_new_actions_with_their_names(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)
        self._patch_status(appointment, 'SCHEDULED')

        history = self._history(package)

        names = [row['action_display'] for row in history]
        self.assertIn('Session Used', names)
        self.assertIn('Session Restored', names)

    def test_the_history_never_shows_a_session_event_for_an_appointment_that_is_in_no_package(self):
        package = self._package()
        appointment = self._appointment_in(self.shoulder)

        self._complete(appointment)
        self._cancel(appointment)

        self.assertEqual(self._actions(package), ['CREATED'])


# ── The appointment screen's view of its session ─────────────────────────────

class AppointmentSessionStateTests(SessionTrackingTestBase):
    def _state(self, appointment):
        return self.client.get(f'{APPOINTMENTS}{appointment.id}/').data['private_package_session_state']

    def test_each_state_is_reported(self):
        package = self._package()
        booked = self._held(package, self.shoulder)
        completed = self._held(package, self.shoulder)
        cancelled = self._held(package, self.shoulder)
        no_show = self._held(package, self.knee)
        self._complete(completed)
        self._cancel(cancelled)
        self._patch_status(no_show, 'NO_SHOW')
        outside = self._appointment_in(self.knee)

        self.assertEqual(self._state(booked), 'BOOKED')
        self.assertEqual(self._state(completed), 'COMPLETED')
        self.assertEqual(self._state(cancelled), 'CANCELLED')
        self.assertEqual(self._state(no_show), 'NO_SHOW_USED')
        self.assertIsNone(self._state(outside))

    def test_a_returned_no_show_is_reported_as_returned(self):
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._held(package, self.shoulder)

        self._patch_status(appointment, 'NO_SHOW')

        self.assertEqual(self._state(appointment), 'NO_SHOW_RETURNED')

    def test_the_answer_to_the_save_that_marks_a_no_show_already_shows_the_clinic_rule(self):
        # The appointment is loaded with its package link before the save; the answer to that same save must show the
        # rule that was just applied, not the copy loaded earlier (which still says the default, "counted").
        self._set_rule('RETURNS')
        package = self._package()
        appointment = self._held(package, self.shoulder)

        response = self._patch_status(appointment, 'NO_SHOW')

        self.assertEqual(response.data['private_package_session_state'], 'NO_SHOW_RETURNED')
        self.assertEqual(self._state(appointment), 'NO_SHOW_RETURNED')       # and so does the next read

    def test_the_answer_to_a_counted_no_show_that_is_marked_back_to_scheduled_shows_a_booked_session(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._patch_status(appointment, 'NO_SHOW')

        response = self._patch_status(appointment, 'SCHEDULED')

        self.assertEqual(response.data['private_package_session_state'], 'BOOKED')

    def test_the_diary_list_carries_the_state_too(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)
        self._complete(appointment)

        rows = self.client.get(APPOINTMENTS, {'date': date.today().isoformat()}).data
        rows = rows['results'] if isinstance(rows, dict) and 'results' in rows else rows

        row = next(r for r in rows if r['id'] == appointment.id)
        self.assertEqual(row['private_package_session_state'], 'COMPLETED')


# ── Safety: the hook must never break the clinic's work ──────────────────────

class StatusHookSafetyTests(SessionTrackingTestBase):
    def test_a_failure_while_writing_the_history_never_blocks_marking_an_appointment_completed(self):
        package = self._package()
        appointment = self._held(package, self.shoulder)

        with mock.patch(
            'apps.patients.services.package_session_rules.write_session_log', side_effect=RuntimeError('boom'),
        ), self.assertLogs('apps.patients.services.package_session_rules', level='ERROR'):
            self._complete(appointment)

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'COMPLETED')
        self.assertEqual(self._counts(package)['completed'], 1)     # the balance never depended on the history line

    def test_an_appointment_that_is_in_no_package_costs_one_lookup_and_writes_nothing_extra(self):
        outside = self._appointment_in(self.knee)
        outside.status = 'CONFIRMED'

        with CaptureQueriesContext(connection) as queries:
            outside.save(update_fields=['status', 'updated_at'])

        sql = [q['sql'] for q in queries.captured_queries]
        self.assertEqual(sum('private_package_session_usages' in q for q in sql), 1, sql)
        self.assertFalse(any('private_package_session_audit_logs' in q for q in sql))

    def test_saving_fields_that_cannot_change_the_status_costs_nothing(self):
        outside = self._appointment_in(self.knee)
        outside.notes = 'Bring the old scans.'

        with CaptureQueriesContext(connection) as queries:
            outside.save(update_fields=['notes', 'updated_at'])

        self.assertFalse(any('private_package_session_usages' in q['sql'] for q in queries.captured_queries))

    def test_a_new_appointment_costs_nothing(self):
        with CaptureQueriesContext(connection) as queries:
            self._appointment_in(self.knee)

        self.assertFalse(any('private_package_session_usages' in q['sql'] for q in queries.captured_queries))

    def test_the_package_list_still_loads_in_a_fixed_number_of_queries(self):
        package = self._package()
        for _ in range(3):
            self._held(package, self.shoulder)

        with CaptureQueriesContext(connection) as few:
            self.client.get(PACKAGES, {'patient': self.patient.id})
        for _ in range(3):
            self._held(self._package(), self.knee)
        with CaptureQueriesContext(connection) as more:
            self.client.get(PACKAGES, {'patient': self.patient.id})

        self.assertEqual(len(few), len(more))


# ── The pre-deploy count ─────────────────────────────────────────────────────

class ReportCommandTests(SessionTrackingTestBase):
    def _report(self):
        out = StringIO()
        call_command('report_package_sessions', stdout=out)
        return out.getvalue()

    def _number(self, report, label):
        line = next(line for line in report.splitlines() if line.strip().startswith(label))
        return int(line.split()[-1])

    def test_it_counts_each_state_and_changes_nothing(self):
        package = self._package()
        done = self._held(package, self.shoulder)
        self._held(package, self.knee)
        stale = self._appointment_in(self.shoulder)
        stale.date = date.today() - timedelta(days=4)
        stale.save()
        self._assign(package, stale)
        gone = self._held(package, self.shoulder)
        self._complete(done)
        self._cancel(gone)
        audit_before = package.audit_logs.count()

        report = self._report()

        self.assertEqual(self._number(report, 'Sessions held'), 3)
        self.assertEqual(self._number(report, 'Completed'), 1)
        self.assertEqual(self._number(report, 'Booked, upcoming'), 1)
        self.assertEqual(self._number(report, 'Booked, overdue'), 1)
        self.assertEqual(self._number(report, 'Sessions given back'), 1)
        self.assertEqual(package.audit_logs.count(), audit_before)

    def test_it_prints_counts_only(self):
        package = self._package()
        self._held(package, self.shoulder)

        report = self._report()

        for private in (self.patient.first_name, self.patient.last_name, self.admin.email, 'shoulder'):
            self.assertNotIn(private, report)
