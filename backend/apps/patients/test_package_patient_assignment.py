"""
Patient package assignment, client concern 8.B, 2026-12-26.

The client's section B asks for six things. This file checks each one against the real API:

  1. A package belongs to the patient's profile, never to a clinical case.
  2. A patient can buy the same package more than once; each purchase keeps its own balance and payment history.
  3. Unused sessions carry over between the patient's different clinical cases.
  4. Closing or discharging a case does not close the patient's package.
  5. A package can only be used for the services it includes.
  6. Each session in use records which appointment, and which clinical case, it relates to (where there is one).

The client's example is the main scenario: six physiotherapy sessions, three used for a right shoulder case, one for a
left knee case, two left on the patient's profile for the next eligible physiotherapy appointment.
"""
from datetime import date, time, timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.appointments.models import Appointment
from apps.billing.models import Payment
from apps.clinics.models import Clinic
from apps.patients.models import PatientCase, PrivatePackageSession, PrivatePackageSessionUsage
from apps.patients.test_private_package_api import PrivatePackageApiTestBase

PACKAGES = '/api/private-packages/'
CASES = '/api/patient-cases/'

ALL_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY')


class PatientAssignmentTestBase(PrivatePackageApiTestBase):
    """A patient with two open cases and a clinic package of six physiotherapy sessions."""

    def setUp(self):
        super().setUp()
        self.shoulder = PatientCase.objects.create(
            patient=self.patient, title='Right shoulder rehabilitation', status='OPEN',
        )
        self.knee = PatientCase.objects.create(
            patient=self.patient, title='Left knee rehabilitation', status='OPEN',
        )
        self.six_physio = self._template(
            name='6 Physiotherapy Sessions', price=Decimal('7200.00'), items=[(self.physio, 6)],
        )
        self._hour = 7

    def _add_package(self, template=None, patient=None):
        """Add a package to the patient's profile from a clinic package, through the API."""
        response = self.client.post(
            PACKAGES, {'patient': (patient or self.patient).id, 'template': (template or self.six_physio).id}, format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        return PrivatePackageSession.objects.get(pk=response.data['id'])

    def _appointment_in(self, case, service=None, status='SCHEDULED'):
        """A physiotherapy appointment for the patient, in `case` (or in none), each one an hour after the last."""
        self._hour += 1
        return Appointment.objects.create(
            clinic=self.clinic, patient=self.patient, practitioner=self.practitioner,
            service=service or self.physio, status=status, patient_case=case,
            date=date.today(), start_time=time(self._hour, 0), end_time=time(self._hour, 30),
        )

    def _assign(self, package, appointment, expect=200):
        response = self.client.post(
            f'{PACKAGES}{package.id}/assign-appointment/', {'appointment': appointment.id}, format='json',
        )
        self.assertEqual(response.status_code, expect, response.data)
        return response

    def _read(self, package):
        response = self.client.get(f'{PACKAGES}{package.id}/')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def _used_sessions(self, package, expect=200):
        response = self.client.get(f'{PACKAGES}{package.id}/used-sessions/')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return response.data

    def _history(self, package):
        response = self.client.get(f'{PACKAGES}{package.id}/history/')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data


# ── 1. The package belongs to the patient, not to a case ─────────────────────

class PackageBelongsToThePatientTests(PatientAssignmentTestBase):
    def test_a_package_is_added_to_the_patient_without_choosing_a_case(self):
        package = self._add_package()

        self.assertEqual(package.patient_id, self.patient.id)
        self.assertIsNone(package.source_case_id)
        self.assertIsNone(self._read(package)['source_case'])

    def test_adding_a_package_creates_no_case_and_changes_none(self):
        before = list(PatientCase.objects.order_by('id').values('id', 'title', 'status', 'is_archived', 'session_source'))

        self._add_package()

        after = list(PatientCase.objects.order_by('id').values('id', 'title', 'status', 'is_archived', 'session_source'))
        self.assertEqual(before, after)

    def test_a_patient_with_no_case_at_all_can_still_have_a_package(self):
        PatientCase.objects.filter(patient=self.patient).delete()

        package = self._add_package()

        self.assertEqual(self._read(package)['remaining_sessions'], 6)
        listed = self.client.get(PACKAGES, {'patient': self.patient.id}).data
        rows = listed['results'] if isinstance(listed, dict) and 'results' in listed else listed
        self.assertEqual([row['id'] for row in rows], [package.id])

    def test_the_package_is_listed_once_for_the_patient_whatever_their_cases(self):
        package = self._add_package()
        PatientCase.objects.create(patient=self.patient, title='Lower back pain', status='OPEN')

        listed = self.client.get(PACKAGES, {'patient': self.patient.id}).data
        rows = listed['results'] if isinstance(listed, dict) and 'results' in listed else listed

        self.assertEqual([row['id'] for row in rows], [package.id])


# ── 3 and 6, with the client's example ───────────────────────────────────────

class SessionsCarryOverBetweenCasesTests(PatientAssignmentTestBase):
    """Six physiotherapy sessions: three for the right shoulder, one for the left knee, two still on the profile."""

    def _use_the_clients_example(self):
        package = self._add_package()
        for _ in range(3):
            self._assign(package, self._appointment_in(self.shoulder))
        self._assign(package, self._appointment_in(self.knee))
        return package

    def test_the_clients_example_leaves_two_sessions_on_the_profile(self):
        package = self._use_the_clients_example()

        data = self._read(package)
        self.assertEqual((data['total_sessions'], data['used_sessions'], data['remaining_sessions']), (6, 4, 2))
        self.assertEqual(data['status'], 'ACTIVE')

        rows = self._used_sessions(package)
        by_case = {}
        for row in rows:
            by_case[row['case']['title']] = by_case.get(row['case']['title'], 0) + 1
        self.assertEqual(by_case, {'Right shoulder rehabilitation': 3, 'Left knee rehabilitation': 1})

    def test_the_two_left_belong_to_the_patient_so_a_third_case_can_use_them(self):
        package = self._use_the_clients_example()
        back = PatientCase.objects.create(patient=self.patient, title='Lower back pain', status='OPEN')

        self._assign(package, self._appointment_in(back))
        self._assign(package, self._appointment_in(self.shoulder))

        data = self._read(package)
        self.assertEqual((data['used_sessions'], data['remaining_sessions']), (6, 0))
        # And then it is used up: a seventh is refused, as before.
        response = self._assign(package, self._appointment_in(self.knee), expect=400)
        self.assertIn('No sessions left', str(response.data['appointment']))

    def test_an_appointment_with_no_case_can_use_a_session_and_shows_no_case(self):
        package = self._add_package()

        self._assign(package, self._appointment_in(None))

        rows = self._used_sessions(package)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['case'])

    def test_every_row_names_the_appointment_its_time_the_service_and_who_added_it(self):
        package = self._add_package()
        appointment = self._appointment_in(self.shoulder)
        self._assign(package, appointment)

        (row,) = self._used_sessions(package)

        self.assertEqual(row['appointment'], appointment.id)
        self.assertEqual(row['appointment_date'], date.today().isoformat())
        self.assertEqual(row['appointment_start_time'], '08:00:00')
        self.assertEqual(row['appointment_status'], 'SCHEDULED')
        self.assertEqual(row['appointment_status_display'], 'Scheduled')
        self.assertEqual(row['service'], self.physio.id)
        self.assertEqual(row['service_name'], 'Physio Session')
        self.assertEqual(row['practitioner_name'], self.practitioner_user.get_full_name())
        self.assertEqual(row['assigned_by_name'], self.admin.get_full_name())
        self.assertTrue(row['assigned_at'])
        self.assertEqual(
            row['case'],
            {'id': self.shoulder.id, 'title': 'Right shoulder rehabilitation', 'status': 'OPEN', 'is_archived': False},
        )

    def test_rows_come_in_date_and_time_order_whatever_order_they_were_added(self):
        tomorrow = date.today() + timedelta(days=1)
        # Three appointments: today at 8:00 AM, today at 9:00 AM, and tomorrow at 6:00 AM (a later day but an earlier time).
        # Added in three different orders, the list must always read earliest first, so it cannot be following the order
        # the sessions were added, the newest first, the time of day alone or the date alone.
        for label, order in {'earliest first': (0, 1, 2), 'latest first': (2, 1, 0), 'mixed': (1, 2, 0)}.items():
            with self.subTest(label):
                package = self._add_package()
                appointments = [
                    self._appointment_in(self.shoulder),
                    self._appointment_in(self.knee),
                    self._appointment_in(self.knee),
                ]
                Appointment.objects.filter(pk=appointments[2].pk).update(
                    date=tomorrow, start_time=time(6, 0), end_time=time(6, 30),
                )
                for index in order:
                    self._assign(package, appointments[index])

                rows = self._used_sessions(package)

                self.assertEqual([row['appointment'] for row in rows], [a.id for a in appointments])

    def test_a_cancelled_appointment_is_not_listed_and_returns_its_session(self):
        package = self._add_package()
        kept = self._appointment_in(self.shoulder)
        dropped = self._appointment_in(self.knee)
        self._assign(package, kept)
        self._assign(package, dropped)

        Appointment.objects.filter(pk=dropped.pk).update(status='CANCELLED')

        self.assertEqual([row['appointment'] for row in self._used_sessions(package)], [kept.id])
        self.assertEqual(self._read(package)['remaining_sessions'], 5)

    def test_a_deleted_appointment_is_not_listed(self):
        package = self._add_package()
        gone = self._appointment_in(self.shoulder)
        self._assign(package, gone)

        Appointment.objects.filter(pk=gone.pk).update(is_deleted=True)

        self.assertEqual(self._used_sessions(package), [])
        self.assertEqual(self._read(package)['remaining_sessions'], 6)

    def test_a_no_show_stays_listed_with_its_status(self):
        package = self._add_package()
        missed = self._appointment_in(self.shoulder, status='NO_SHOW')
        self._assign(package, missed)

        (row,) = self._used_sessions(package)

        self.assertEqual(row['appointment_status'], 'NO_SHOW')
        self.assertEqual(row['appointment_status_display'], 'No Show')

    def test_the_rows_always_add_up_to_the_used_number(self):
        package = self._use_the_clients_example()
        Appointment.objects.filter(patient_case=self.knee).update(status='CANCELLED')

        data = self._read(package)

        self.assertEqual(len(self._used_sessions(package)), data['used_sessions'])
        self.assertEqual(data['used_sessions'], 3)

    def test_only_this_packages_sessions_are_listed(self):
        first = self._add_package()
        second = self._add_package()
        self._assign(first, self._appointment_in(self.shoulder))
        self._assign(second, self._appointment_in(self.knee))

        self.assertEqual([r['case']['title'] for r in self._used_sessions(first)], ['Right shoulder rehabilitation'])
        self.assertEqual([r['case']['title'] for r in self._used_sessions(second)], ['Left knee rehabilitation'])

    def test_moving_an_appointment_to_another_case_moves_its_row_but_not_the_history(self):
        package = self._add_package()
        appointment = self._appointment_in(self.shoulder)
        self._assign(package, appointment)

        Appointment.objects.filter(pk=appointment.pk).update(patient_case=self.knee)

        (row,) = self._used_sessions(package)
        self.assertEqual(row['case']['title'], 'Left knee rehabilitation')
        recorded = [e for e in self._history(package) if e['action'] == 'APPOINTMENT_ASSIGNED'][0]
        self.assertEqual(recorded['changes']['case']['title'], 'Right shoulder rehabilitation')


# ── 4. Closing a case leaves the package alone ───────────────────────────────

class ClosingACaseLeavesThePackageTests(PatientAssignmentTestBase):
    def _discharge(self, case):
        response = self.client.patch(f'{CASES}{case.id}/', {'status': 'DISCHARGED'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        case.refresh_from_db()
        self.assertEqual(case.status, 'DISCHARGED')

    def _archive(self, case):
        response = self.client.post(f'{CASES}{case.id}/archive/')
        self.assertEqual(response.status_code, 200, response.data)
        case.refresh_from_db()
        self.assertTrue(case.is_archived)

    def _package_with_a_shoulder_session(self):
        package = self._add_package()
        self._assign(package, self._appointment_in(self.shoulder))
        return package

    def test_discharging_a_case_leaves_the_package_active_and_its_balance_unchanged(self):
        package = self._package_with_a_shoulder_session()
        before = self._read(package)

        self._discharge(self.shoulder)

        after = self._read(package)
        self.assertEqual(after['status'], 'ACTIVE')
        self.assertEqual(
            (after['total_sessions'], after['used_sessions'], after['remaining_sessions']),
            (before['total_sessions'], before['used_sessions'], before['remaining_sessions']),
        )
        self.assertEqual(after['updated_at'], before['updated_at'])

    def test_archiving_a_case_leaves_the_package_active_and_its_balance_unchanged(self):
        package = self._package_with_a_shoulder_session()
        before = self._read(package)

        self._archive(self.shoulder)

        after = self._read(package)
        self.assertEqual(after['status'], 'ACTIVE')
        self.assertEqual(after['remaining_sessions'], before['remaining_sessions'])

    def test_the_remaining_sessions_still_go_to_another_case_after_a_discharge(self):
        package = self._package_with_a_shoulder_session()
        self._discharge(self.shoulder)

        self._assign(package, self._appointment_in(self.knee))

        data = self._read(package)
        self.assertEqual((data['used_sessions'], data['remaining_sessions'], data['status']), (2, 4, 'ACTIVE'))

    def test_a_discharged_cases_sessions_stay_on_record_with_the_cases_status(self):
        package = self._package_with_a_shoulder_session()
        self._discharge(self.shoulder)
        self._archive(self.shoulder)

        (row,) = self._used_sessions(package)

        self.assertEqual(row['case']['title'], 'Right shoulder rehabilitation')
        self.assertEqual(row['case']['status'], 'DISCHARGED')
        self.assertTrue(row['case']['is_archived'])

    def test_discharging_every_case_still_leaves_the_package_usable_for_the_patient(self):
        package = self._package_with_a_shoulder_session()
        self._discharge(self.shoulder)
        self._discharge(self.knee)

        self._assign(package, self._appointment_in(None))

        self.assertEqual(self._read(package)['status'], 'ACTIVE')
        self.assertEqual(self._read(package)['remaining_sessions'], 4)

    def test_closing_a_case_writes_nothing_to_the_packages_history(self):
        package = self._package_with_a_shoulder_session()
        entries = len(self._history(package))

        self._discharge(self.shoulder)
        self._archive(self.shoulder)

        self.assertEqual(len(self._history(package)), entries)


# ── 2. The same package, more than once ──────────────────────────────────────

class SamePackageBoughtTwiceTests(PatientAssignmentTestBase):
    def test_the_same_clinic_package_can_be_added_twice(self):
        first = self._add_package()
        second = self._add_package()

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(PrivatePackageSession.objects.filter(patient=self.patient).count(), 2)
        for package in (first, second):
            self.assertEqual(self._read(package)['remaining_sessions'], 6)
            self.assertEqual(self._read(package)['title'], '6 Physiotherapy Sessions')

    def test_each_purchase_has_its_own_invoice(self):
        first = self._add_package()
        second = self._add_package()

        first_data, second_data = self._read(first), self._read(second)

        self.assertIsNotNone(first_data['invoice'])
        self.assertIsNotNone(second_data['invoice'])
        self.assertNotEqual(first_data['invoice'], second_data['invoice'])
        self.assertNotEqual(first_data['invoice_number'], second_data['invoice_number'])
        self.assertEqual(first_data['invoice_total'], '7200.00')
        self.assertEqual(second_data['invoice_total'], '7200.00')

    def test_using_a_session_from_one_purchase_leaves_the_other_untouched(self):
        first = self._add_package()
        second = self._add_package()

        self._assign(first, self._appointment_in(self.shoulder))
        self._assign(first, self._appointment_in(self.shoulder))

        self.assertEqual(self._read(first)['remaining_sessions'], 4)
        self.assertEqual(self._read(second)['remaining_sessions'], 6)
        self.assertEqual(self._used_sessions(second), [])

    def test_a_payment_on_one_purchase_does_not_change_the_others_balance(self):
        first = self._add_package()
        second = self._add_package()

        Payment.objects.create(
            invoice=first.invoice, payment_date=date.today(), amount=Decimal('3000.00'),
            payment_method='CASH', received_by=self.admin,
        )

        first_data, second_data = self._read(first), self._read(second)
        self.assertEqual(first_data['invoice_amount_paid'], '3000.00')
        self.assertEqual(first_data['invoice_balance_due'], '4200.00')
        self.assertEqual(second_data['invoice_amount_paid'], '0.00')
        self.assertEqual(second_data['invoice_balance_due'], '7200.00')

    def test_a_second_purchase_is_not_blocked_while_the_first_still_has_sessions(self):
        first = self._add_package()
        self._assign(first, self._appointment_in(self.shoulder))

        second = self._add_package()

        self.assertEqual(self._read(second)['remaining_sessions'], 6)
        self.assertEqual(self._read(first)['remaining_sessions'], 5)

    def test_a_custom_package_with_the_same_name_can_also_be_repeated(self):
        for _ in range(2):
            self._create(title='Custom rehab', price='5000.00', items=[{'service': self.physio.id, 'quantity': 2}])

        self.assertEqual(PrivatePackageSession.objects.filter(patient=self.patient, title='Custom rehab').count(), 2)

    def test_the_patients_own_packages_are_all_listed(self):
        first = self._add_package()
        second = self._add_package()

        listed = self.client.get(PACKAGES, {'patient': self.patient.id}).data
        rows = listed['results'] if isinstance(listed, dict) and 'results' in listed else listed

        self.assertEqual({row['id'] for row in rows}, {first.id, second.id})


# ── 5. Only the services the package includes ────────────────────────────────

class OnlyIncludedServicesTests(PatientAssignmentTestBase):
    def test_a_service_outside_the_package_is_refused_and_nothing_changes(self):
        package = self._add_package()
        massage = self._service('Massage', Decimal('800'))
        appointment = self._appointment_in(self.shoulder, service=massage)

        response = self._assign(package, appointment, expect=400)

        self.assertIn("service is not part of the package", str(response.data['appointment']))
        self.assertEqual(self._read(package)['used_sessions'], 0)
        self.assertFalse(PrivatePackageSessionUsage.objects.filter(appointment=appointment).exists())
        self.assertEqual([e['action'] for e in self._history(package)], ['CREATED'])

    def test_each_package_accepts_only_its_own_services(self):
        massage = self._service('Massage', Decimal('800'))
        massage_pack = self._template(name='3 Massages', price=Decimal('2100.00'), items=[(massage, 3)])
        physio_package = self._add_package()
        massage_package = self._add_package(template=massage_pack)
        physio_visit = self._appointment_in(self.shoulder)
        massage_visit = self._appointment_in(self.shoulder, service=massage)

        self._assign(physio_package, massage_visit, expect=400)
        self._assign(massage_package, physio_visit, expect=400)
        self._assign(physio_package, physio_visit)
        self._assign(massage_package, massage_visit)

        self.assertEqual(self._read(physio_package)['used_sessions'], 1)
        self.assertEqual(self._read(massage_package)['used_sessions'], 1)

    def test_a_package_with_several_services_keeps_a_balance_for_each(self):
        template = self._template(
            name='Rehab Program', items=[(self.physio, 2), (self.consult, 1)], price=Decimal('3000.00'),
        )
        package = self._add_package(template=template)

        self._assign(package, self._appointment_in(self.shoulder))
        self._assign(package, self._appointment_in(self.knee, service=self.consult))

        by_service = {i['service_name']: (i['used'], i['remaining']) for i in self._read(package)['items']}
        self.assertEqual(by_service, {'Physio Session': (1, 1), 'Initial Consultation': (1, 0)})
        self._assign(package, self._appointment_in(self.shoulder, service=self.consult), expect=400)


# ── 6. The history records the appointment and the case ──────────────────────

class HistoryRecordsTheCaseTests(PatientAssignmentTestBase):
    def _entry(self, package, action):
        return [e for e in self._history(package) if e['action'] == action][0]

    def test_the_assignment_entry_records_the_date_time_and_case(self):
        package = self._add_package()
        appointment = self._appointment_in(self.shoulder)
        self._assign(package, appointment)

        changes = self._entry(package, 'APPOINTMENT_ASSIGNED')['changes']

        self.assertEqual(changes['appointment_date'], date.today().isoformat())
        self.assertEqual(changes['appointment_time'], '08:00')
        self.assertEqual(changes['case'], {'id': self.shoulder.id, 'title': 'Right shoulder rehabilitation'})
        self.assertEqual(changes['service'], 'Physio Session')
        self.assertEqual(changes['session'], '1 of 6')

    def test_an_appointment_with_no_case_is_recorded_as_having_none(self):
        package = self._add_package()
        self._assign(package, self._appointment_in(None))

        changes = self._entry(package, 'APPOINTMENT_ASSIGNED')['changes']

        self.assertIn('case', changes)
        self.assertIsNone(changes['case'])

    def test_removing_an_appointment_records_its_date_and_case_too(self):
        package = self._add_package()
        appointment = self._appointment_in(self.knee)
        self._assign(package, appointment)

        response = self.client.post(
            f'{PACKAGES}{package.id}/unassign-appointment/', {'appointment': appointment.id}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        changes = self._entry(package, 'APPOINTMENT_UNASSIGNED')['changes']
        self.assertEqual(changes['case'], {'id': self.knee.id, 'title': 'Left knee rehabilitation'})
        self.assertEqual(changes['appointment_time'], '08:00')
        self.assertEqual(self._used_sessions(package), [])

    def test_the_history_keeps_the_case_title_after_the_case_is_renamed(self):
        package = self._add_package()
        self._assign(package, self._appointment_in(self.shoulder))

        PatientCase.objects.filter(pk=self.shoulder.pk).update(title='Shoulder (renamed)')

        changes = self._entry(package, 'APPOINTMENT_ASSIGNED')['changes']
        self.assertEqual(changes['case']['title'], 'Right shoulder rehabilitation')
        self.assertEqual(self._used_sessions(package)[0]['case']['title'], 'Shoulder (renamed)')

    def test_a_removed_case_leaves_the_row_without_a_case_but_the_history_keeps_the_name(self):
        package = self._add_package()
        self._assign(package, self._appointment_in(self.shoulder))

        self.shoulder.delete()

        self.assertIsNone(self._used_sessions(package)[0]['case'])
        changes = self._entry(package, 'APPOINTMENT_ASSIGNED')['changes']
        self.assertEqual(changes['case']['title'], 'Right shoulder rehabilitation')


# ── The used-sessions list: who can read it, and what it costs ───────────────

class UsedSessionsAccessTests(PatientAssignmentTestBase):
    def setUp(self):
        super().setUp()
        self.package = self._add_package()
        self._assign(self.package, self._appointment_in(self.shoulder))
        self._emails = 0

    def _as(self, role, clinic=None):
        self._emails += 1
        self.client.force_authenticate(self._user(f'{role.lower()}-{self._emails}@x.com', role, clinic))

    def test_whoever_can_read_the_package_can_read_its_used_sessions(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._as(role)
                readable = self.client.get(f'{PACKAGES}{self.package.id}/').status_code
                listed = self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code
                self.assertEqual(listed, readable)

    def test_the_four_package_roles_can_read_it(self):
        for role in ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'PRACTITIONER'):
            with self.subTest(role):
                self._as(role)
                self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code, 200)

    def test_it_is_read_only(self):
        for method in ('post', 'put', 'patch', 'delete'):
            with self.subTest(method):
                response = getattr(self.client, method)(f'{PACKAGES}{self.package.id}/used-sessions/', {}, format='json')
                self.assertIn(response.status_code, (403, 404, 405))
        self.assertEqual(len(self._used_sessions(self.package)), 1)

    def test_someone_who_is_not_signed_in_is_refused(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code, 401)

    def test_another_clinics_user_cannot_see_it(self):
        self._as('OWNER', clinic=self.other_clinic)
        self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code, 404)

    def test_a_branch_user_cannot_see_the_sessions_of_another_branchs_patient(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        self._as('STAFF', clinic=branch)
        self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code, 404)

    def test_the_number_of_queries_does_not_grow_with_the_number_of_sessions(self):
        def queries():
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(self.client.get(f'{PACKAGES}{self.package.id}/used-sessions/').status_code, 200)
            return len(captured)

        one = queries()
        for case in (self.shoulder, self.knee, None, self.knee, self.shoulder):
            self._assign(self.package, self._appointment_in(case))
        self.assertEqual(len(self._used_sessions(self.package)), 6)

        self.assertEqual(queries(), one)
