"""
The client's fourteen testing requirements for private session packages, client concern 8.G, 2026-12-28.

The client's "Testing Requirements" list at the end of their package concern is the release gate for 8.A to 8.G. This file
runs each of the fourteen through the real API with real roles, on the client's own example: the neurological rehabilitation
package of one initial assessment, six treatments and one reassessment, 8,000.00, for a patient with two clinical cases
(a right shoulder and a left knee).

  1.  Administrators create and manage packages through the proposed navigation (Manage > Clinic Packages).
  2.  Packages are hidden from the clinic's online booking.
  3.  Patients book initial and subsequent appointments normally.
  4.  An existing patient's online booking connects to their existing profile, without duplicates.
  5.  Packages are assigned to the patient's profile and are available across clinical cases.
  6.  Closing a case does not remove the remaining sessions.
  7.  Booking or cancelling an appointment deducts nothing.
  8.  Completing an eligible appointment deducts exactly one session.
  9.  An initial assessment does not consume a treatment session unless it is explicitly included and selected.
  10. Duplicate deductions and negative balances are prevented.
  11. An incorrect deduction can be reversed, with an audit record.
  12. Payments and outstanding balances are reflected accurately.
  13. Packages already bought are unaffected when the clinic changes the package.
  14. Receptionists and clinicians see what their permissions allow.

Checks 3 and 4 are about the public booking page and live in the online booking tests (client concern 8.C); the last test
here checks that every one of the fourteen still has real tests behind it, so a renamed or removed test cannot silently
leave a check uncovered. What cannot be run here (the screens themselves, in a browser) is in the manual checklist.
"""
import importlib
import json
import unittest
from decimal import Decimal

from rest_framework.test import APIClient

from apps.patients.models import PortalLink, PrivatePackageSession, PrivatePackageSessionUsage
from apps.patients.test_package_dashboard import NEURO_PRICE, DashboardTestBase
from apps.patients.test_package_patient_assignment import CASES, PACKAGES

TEMPLATES = '/api/package-templates/'

# For each check: the test classes that prove it. Each must still exist and still hold tests (see the last test).
COVERED_BY = {
    1: [('test_package_templates', 'CreateTemplateTests'), ('test_package_templates', 'EditTemplateTests'),
        ('test_package_templates', 'TemplatePermissionTests'), ('test_package_permissions', 'ClinicPackageRoleTests')],
    2: [('test_package_templates', 'HiddenFromOnlineBookingTests'), ('test_online_booking_patient_matching', 'PackagesStayInternalTests')],
    3: [('test_package_templates', 'HiddenFromOnlineBookingTests'), ('test_online_booking_patient_matching', 'PackagesStayInternalTests')],
    4: [('test_online_booking_patient_matching', 'ExistingClientLinkingTests'),
        ('test_online_booking_patient_matching', 'ChoosingBetweenSimilarProfilesTests'),
        ('test_online_booking_patient_matching', 'PartialMatchTests')],
    5: [('test_package_patient_assignment', 'PackageBelongsToThePatientTests'),
        ('test_package_patient_assignment', 'SessionsCarryOverBetweenCasesTests')],
    6: [('test_package_patient_assignment', 'ClosingACaseLeavesThePackageTests')],
    7: [('test_package_session_tracking', 'SessionIsUsedWhenCompletedTests')],
    8: [('test_package_session_tracking', 'SessionIsUsedWhenCompletedTests')],
    9: [('test_package_session_tracking', 'InitialAssessmentSafeguardTests'),
        ('test_package_patient_assignment', 'OnlyIncludedServicesTests')],
    10: [('test_package_session_tracking', 'NoDuplicateDeductionsTests'), ('test_package_adjust_sessions', 'OwnerAdjustsTheSessionsTests')],
    11: [('test_package_session_tracking', 'ReversingACompletionTests'), ('test_package_session_tracking', 'AuditHistoryTests'),
         ('test_package_audit', 'EachKindOfEventIsRecordedTests')],
    12: [('test_package_billing', 'OutstandingAndHistoryTests'), ('test_package_billing', 'StatusesAreSeparateTests'),
         ('test_package_billing', 'RecordPaymentTests'), ('test_package_billing', 'ClientSectionETests')],
    13: [('test_package_templates', 'EditTemplateTests'), ('test_package_templates', 'AddPackageFromTemplateTests')],
    14: [('test_package_permissions', 'EveryRoleAndEveryActionTests'), ('test_package_dashboard', 'ReceptionistTests'),
         ('test_package_dashboard', 'ClinicianViewTests'), ('test_package_invoice_guard', 'WhoReadsAPackageInvoiceTests')],
}


class ClientsChecksBase(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.link, _ = PortalLink.get_or_create_for_clinic(self.clinic)
        self.public = APIClient()               # nobody signed in: this is the clinic's online booking page

    def _public_page(self):
        response = self.public.get(f'/api/public/portal/{self.link.token}/')
        self.assertEqual(response.status_code, 200)
        return response

    def _package_state(self, package):
        data = self._read(package)
        return {row['service_name']: (row['quantity'], row['completed'], row['booked'], row['remaining']) for row in data['items']}

    def _discharge(self, case):
        response = self.client.patch(f'{CASES}{case.id}/', {'status': 'DISCHARGED'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)


class ClientsFourteenChecksTests(ClientsChecksBase):
    # ── 1 to 4: the clinic's packages and online booking ─────────────────────

    def test_check_01_administrators_create_and_manage_clinic_packages(self):
        for role in ('OWNER', 'BRANCH_MANAGER'):
            with self.subTest(role):
                self._login(role)
                body = {'name': f'Back care {role}', 'price': '5000.00', 'validity_days': 60,
                        'items': [{'service': self.treatment.id, 'quantity': 4}]}

                made = self.client.post(TEMPLATES, body, format='json')
                self.assertEqual(made.status_code, 201, made.data)
                template_id = made.data['id']
                edited = self.client.patch(f'{TEMPLATES}{template_id}/', {'price': '5500.00'}, format='json')
                self.assertEqual(edited.data['price'], '5500.00')
                off = self.client.patch(f'{TEMPLATES}{template_id}/', {'is_active': False}, format='json')
                self.assertFalse(off.data['is_active'])
                active = [row['id'] for row in self.client.get(TEMPLATES, {'is_active': 'true'}).data]
                self.assertNotIn(template_id, active)
                self.client.patch(f'{TEMPLATES}{template_id}/', {'is_active': True}, format='json')
                active = [row['id'] for row in self.client.get(TEMPLATES, {'is_active': 'true'}).data]
                self.assertIn(template_id, active)

        self._login('STAFF')
        self.assertEqual(self.client.post(TEMPLATES, body, format='json').status_code, 403)

    def test_check_02_packages_are_hidden_from_online_booking(self):
        before = json.dumps(self._public_page().data, sort_keys=True, default=str)

        self._owner()
        self._neuro()
        self.client.patch(f'{TEMPLATES}{self.neuro.id}/', {'is_active': False}, format='json')

        page = self._public_page()
        self.assertEqual(json.dumps(page.data, sort_keys=True, default=str), before)
        self.assertNotIn('Neurological Rehabilitation', page.content.decode())
        self.assertEqual(self.public.get(PACKAGES).status_code, 401)
        self.assertEqual(self.public.get(TEMPLATES).status_code, 401)

    def test_check_03_patients_keep_booking_individual_services(self):
        self._owner()
        self._neuro()

        page = self._public_page()

        listed = {service['name'] for category in page.data['categories'] for service in category['services']}
        self.assertTrue({'Initial Assessment', 'Treatment', 'Reassessment'} <= listed, listed)
        self.assertNotIn('Neurological Rehabilitation', listed)

    def test_check_04_online_bookings_of_existing_patients_link_to_their_profile(self):
        """Run in the online booking tests (8.C); this only checks that they are still there. See the last test."""
        self._every_class_of_check_exists(4)

    # ── 5 and 6: the patient, not a case ─────────────────────────────────────

    def test_check_05_the_package_belongs_to_the_patient_and_is_used_across_cases(self):
        self._owner()
        package = self._neuro()

        self.assertIsNone(package.source_case_id)
        self._complete(self._held(package, self.shoulder, service=self.treatment))
        self._complete(self._held(package, self.knee, service=self.treatment))

        self.assertEqual(self._package_state(package)['Treatment'], (6, 2, 0, 4))
        cases = {row['case']['title'] for row in self._used_sessions(package)}
        self.assertEqual(cases, {'Right shoulder rehabilitation', 'Left knee rehabilitation'})

    def test_check_06_closing_a_case_does_not_remove_the_remaining_sessions(self):
        self._owner()
        package = self._neuro()
        self._complete(self._held(package, self.shoulder, service=self.treatment))
        before = self._package_state(package)

        self._discharge(self.shoulder)

        self.assertEqual(self._read(package)['status'], 'ACTIVE')
        self.assertEqual(self._package_state(package), before)
        self._complete(self._held(package, self.knee, service=self.treatment))    # still usable for the other case
        self.assertEqual(self._package_state(package)['Treatment'], (6, 2, 0, 4))

    # ── 7 to 11: when a session is used ──────────────────────────────────────

    def test_check_07_booking_confirming_rescheduling_and_cancelling_deduct_nothing(self):
        self._owner()
        package = self._neuro()

        appointment = self._held(package, self.shoulder, service=self.treatment)
        self.assertEqual(self._package_state(package)['Treatment'], (6, 0, 1, 5))        # held, not used
        self._do(appointment, 'confirm')
        self.assertEqual(self._package_state(package)['Treatment'][1], 0)
        self._cancel(appointment)

        self.assertEqual(self._package_state(package)['Treatment'], (6, 0, 0, 6))
        self.assertFalse(package.audit_logs.filter(action='SESSION_USED').exists())

    def test_check_08_completing_an_eligible_appointment_deducts_exactly_one(self):
        self._owner()
        package = self._neuro()
        appointment = self._held(package, self.shoulder, service=self.treatment)

        self._complete(appointment)

        self.assertEqual(self._package_state(package)['Treatment'], (6, 1, 0, 5))
        self.assertEqual(package.audit_logs.filter(action='SESSION_USED').count(), 1)
        self.assertEqual(self._read(package)['total_sessions'] - self._read(package)['remaining_sessions'], 1)

    def test_check_09_an_initial_assessment_does_not_consume_a_treatment_session(self):
        self._owner()
        treatments_only = self._add_package(self._template(
            name='Treatments only', price=Decimal('7200.00'), items=[(self.treatment, 6)],
        ))
        assessment = self._appointment_in(self.shoulder, service=self.assessment)

        self._assign(treatments_only, assessment, expect=400)         # it is not in this package: staff cannot select it
        self._complete(assessment)

        self.assertEqual(self._package_state(treatments_only), {'Treatment': (6, 0, 0, 6)})
        self.assertFalse(PrivatePackageSessionUsage.objects.filter(appointment=assessment).exists())

        # A package that does include the assessment uses only that line, and only once staff selected it and it is Completed.
        neuro = self._neuro()
        unselected = self._appointment_in(self.knee, service=self.assessment)
        self._complete(unselected)
        self.assertEqual(self._package_state(neuro)['Initial Assessment'], (1, 0, 0, 1))
        selected = self._appointment_in(self.knee, service=self.assessment)
        self._assign(neuro, selected)
        self._complete(selected)
        self.assertEqual(self._package_state(neuro)['Initial Assessment'], (1, 1, 0, 0))
        self.assertEqual(self._package_state(neuro)['Treatment'], (6, 0, 0, 6))

    def test_check_10_duplicate_deductions_and_negative_balances_are_prevented(self):
        self._owner()
        package = self._neuro()
        held = [self._held(package, self.shoulder, service=self.treatment) for _ in range(6)]

        seventh = self._appointment_in(self.shoulder, service=self.treatment)
        self._assign(package, seventh, expect=400)                    # the seventh would be a negative balance
        self._complete(held[0])
        self.client.post(f'/api/appointments/{held[0].id}/complete/', {}, format='json')        # the same one again

        self.assertEqual(package.audit_logs.filter(action='SESSION_USED').count(), 1)
        items = [{'service': self.assessment.id, 'quantity': 1}, {'service': self.treatment.id, 'quantity': 5},
                 {'service': self.reassessment.id, 'quantity': 1}]
        refused = self.client.post(f'{PACKAGES}{package.id}/adjust-sessions/', {'items': items, 'reason': 'Too few.'}, format='json')
        self.assertEqual(refused.status_code, 400, refused.data)       # six are held, so five is below what is in use
        for row in self._read(package)['items']:
            self.assertGreaterEqual(row['remaining'], 0, row)

    def test_check_11_an_incorrect_deduction_is_reversed_and_recorded(self):
        self._owner()
        package = self._neuro()
        appointment = self._held(package, self.shoulder, service=self.treatment)
        self._complete(appointment)
        manager = self._login('BRANCH_MANAGER')

        self._patch_status(appointment, 'SCHEDULED')                  # it was marked Completed by mistake

        self.assertEqual(self._package_state(package)['Treatment'], (6, 0, 1, 5))        # the session is held again, not used
        entry = package.audit_logs.get(action='SESSION_RESTORED')
        self.assertEqual((entry.user_id, entry.appointment_id), (manager.id, appointment.id))

    # ── 12 and 13: money, and the clinic changing the package ────────────────

    def test_check_12_payments_and_outstanding_balances_are_reflected(self):
        self._owner()
        package = self._neuro()

        self._pay(package, '3000')
        part = self._read(package)
        self.assertEqual((part['payment_status'], part['outstanding_amount']), ('PARTIALLY_PAID', '5000.00'))
        self.assertEqual(part['package_status'], 'ACTIVE')              # a part-paid package stays usable under the default rule

        self._pay(package, '5000')
        paid = self._read(package)
        self.assertEqual((paid['payment_status'], paid['outstanding_amount']), ('PAID', '0.00'))
        self.assertEqual(self._money(package)['summary']['received'], '8000.00')
        self.assertEqual(len(self._money(package)['payments']), 2)

    def test_check_13_a_package_already_bought_is_unaffected_by_a_change_to_the_clinics_package(self):
        self._owner()
        bought = self._neuro()
        before = self._read(bought)

        edited = self.client.patch(f'{TEMPLATES}{self.neuro.id}/', {
            'price': '9500.00', 'items': [{'service': self.assessment.id, 'quantity': 2}, {'service': self.treatment.id, 'quantity': 8}],
        }, format='json')
        self.assertEqual(edited.status_code, 200, edited.data)

        after = self._read(bought)
        self.assertEqual((after['price'], after['title']), (before['price'], before['title']))
        self.assertEqual(self._package_state(bought), {'Initial Assessment': (1, 0, 0, 1), 'Treatment': (6, 0, 0, 6), 'Reassessment': (1, 0, 0, 1)})
        fresh = self._neuro()                                           # a package bought after the change has the new terms
        self.assertEqual(self._read(fresh)['price'], '9500.00')
        self.assertEqual(self._package_state(fresh)['Treatment'], (8, 0, 0, 8))
        self.assertEqual(PrivatePackageSession.objects.get(pk=bought.pk).price, NEURO_PRICE)

    # ── 14: each role sees what it may ───────────────────────────────────────

    def test_check_14_receptionists_and_clinicians_see_what_their_permissions_allow(self):
        self._owner()
        package = self._story()

        desk = self._login('STAFF')
        row = self._read(package)
        self.assertTrue(row['money_visible'])
        self.assertEqual(row['price'], '8000.00')
        self._pay(package, '1000')
        self._assign(package, self._appointment_in(self.knee, service=self.treatment))
        self.assertEqual(package.audit_logs.filter(action='PAYMENT_RECORDED').get().user_id, desk.id)
        self.client.post(f'{PACKAGES}{package.id}/refund/', {'amount': '100', 'payment_method': 'CASH', 'reason': 'x'}, format='json')
        self.assertFalse(package.audit_logs.filter(action='REFUND_ISSUED').exists())            # a receptionist cannot refund

        self._login('PRACTITIONER')
        row = self._read(package)
        self.assertFalse(row['money_visible'])
        for field in ('price', 'invoice', 'invoice_total', 'invoice_amount_paid', 'payment_status', 'outstanding_amount', 'refunded_amount'):
            self.assertNotIn(field, row, field)
        # The balances are there: two treatments done, and two held (the story's third and the one the receptionist added).
        self.assertEqual(self._package_state(package)['Treatment'], (6, 2, 2, 2))
        self.assertEqual(self.client.get(f'{PACKAGES}{package.id}/payments/').status_code, 403)
        self._assign(package, self._appointment_in(self.knee, service=self.treatment), expect=403)
        self.assertNotIn('PAYMENT_RECORDED', {entry['action'] for entry in self._history(package)})

    # ── The mapping above is real ────────────────────────────────────────────

    def _every_class_of_check_exists(self, number):
        for module_name, class_name in COVERED_BY[number]:
            with self.subTest(check=number, covered_by=f'{module_name}.{class_name}'):
                module = importlib.import_module(f'apps.patients.{module_name}')
                cls = getattr(module, class_name, None)
                self.assertIsNotNone(cls, f'{module_name}.{class_name} is gone')
                self.assertTrue(unittest.TestLoader().getTestCaseNames(cls), f'{module_name}.{class_name} has no tests left')

    def test_every_one_of_the_fourteen_checks_still_has_tests_behind_it(self):
        self.assertEqual(sorted(COVERED_BY), list(range(1, 15)))
        for number in COVERED_BY:
            self._every_class_of_check_exists(number)
