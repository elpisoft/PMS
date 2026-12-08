"""S5 (SEC-33): no billing write may reach another customer, and no billing read may return another customer's data.

Two unrelated customers with synthetic data:
  X: main clinic X and branches X1 and X2 (Owner, Staff at X1, Branch Manager of X1, a practitioner per clinic);
  Y: main clinic Y and branch Y1 (the same roles).
Every clinic has a patient, a case and a completed appointment. X and Y each have an invoice with one line.

Requests use real SimpleJWT access tokens (the subscription middleware runs). After every refused request the
database is checked: no row created, nothing moved, X's paid amounts and account notes unchanged, nothing emailed.
The SEC-33 checks are numbered as in the 2026-12-08 pre-release review (audit §14.4).
"""
import datetime
import secrets
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.billing.models import AgeingDebtEntry, Invoice, InvoiceItem, InvoiceVersion, Payment
from apps.billing.serializers import InvoiceSerializer
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase
from apps.subscriptions.models import Subscription

DAY = datetime.date(2027, 1, 6)
SENTINEL_NOTES = 'S5-account-notes-'


class BillingCrossCustomerBase(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.f = {}
        for fam, branches in (('X', ('X1', 'X2')), ('Y', ('Y1',))):
            main = Clinic.objects.create(name=f'S5 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            clinics = {fam: main}
            for b in branches:
                clinics[b] = Clinic.objects.create(name=f'S5 Synthetic Branch {b}', is_main_branch=False,
                                                   parent_clinic=main, setup_complete=True)
            first_branch = clinics[branches[0]]
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            staff = cls._user(f'staff-{fam}', 'STAFF', main, first_branch)
            bm = cls._user(f'bm-{fam}', 'BRANCH_MANAGER', main, first_branch)
            UserBranchAccess.objects.create(user=bm, branch=first_branch, is_managed=True)
            service = Service.objects.create(clinic=main, name=f'S5 Service {fam}', duration_minutes=60,
                                             price=Decimal('100'), is_package=False, is_active=True)
            pracs, patients, cases, appts = {}, {}, {}, {}
            for i, (key, clinic) in enumerate(clinics.items()):
                pu = cls._user(f'pract-{key}', 'PRACTITIONER', main, clinic)
                pracs[key] = Practitioner.objects.create(user=pu, clinic=clinic, license_number='SYN',
                                                         specialization='Syn', consultation_fee=Decimal('1'))
                patients[key] = Patient.objects.create(
                    clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name=f'S5Person{key}',
                    date_of_birth='1990-01-01', gender='O', email=f's5-patient-{key.lower()}@example.invalid',
                    phone='+639170000000', account_notes=f'{SENTINEL_NOTES}{key}')
                cases[key] = PatientCase.objects.create(patient=patients[key], title=f'S5-{key}-{secrets.token_hex(3)}')
                appts[key] = Appointment.objects.create(
                    clinic=clinic, patient=patients[key], practitioner=pracs[key], service=service, date=DAY,
                    start_time=datetime.time(8 + i), end_time=datetime.time(9 + i), status='COMPLETED')
            # The family's invoice (with one line and a balance) on its main clinic's patient, via another appointment.
            billed = Appointment.objects.create(clinic=main, patient=patients[fam], practitioner=pracs[fam],
                                                service=service, date=DAY, start_time=datetime.time(14),
                                                end_time=datetime.time(15), status='COMPLETED')
            invoice = Invoice.objects.create(clinic=main, patient=patients[fam], appointment=billed, invoice_date=DAY,
                                             created_by=owner)
            InvoiceItem.objects.create(invoice=invoice, description='S5 line', quantity=1, unit_price=Decimal('1000'))
            invoice.update_totals()
            cls.f[fam] = dict(main=main, clinics=clinics, owner=owner, staff=staff, bm=bm, pracs=pracs,
                              patients=patients, cases=cases, appts=appts, service=service, invoice=invoice,
                              billed=billed)

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f's5-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def setUp(self):
        mail.outbox = []

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    # ── helpers ──────────────────────────────────────────────────────────────
    def assertRefused(self, response, *fields):
        self.assertEqual(response.status_code, 400, getattr(response, 'data', None))
        for field in fields:
            self.assertIn(field, response.data)

    def assertNoXLeak(self, response):
        body = response.content.decode()
        x = self.f['X']
        self.assertNotIn(x['invoice'].invoice_number, body)
        for patient in x['patients'].values():
            self.assertNotIn(patient.last_name, body)

    def x_state(self):
        """Everything of X that a refused write must leave as it was."""
        x = self.f['X']
        inv = Invoice.objects.get(pk=x['invoice'].pk)
        return dict(
            invoices=Invoice.objects.filter(clinic__in=x['clinics'].values()).count(),
            invoices_on_x_patients=Invoice.objects.filter(patient__in=x['patients'].values()).count(),
            invoices_on_x_appts=Invoice.objects.filter(appointment__clinic__in=x['clinics'].values()).count(),
            items=InvoiceItem.objects.filter(invoice=inv).count(),
            payments=Payment.objects.filter(invoice=inv).count(),
            versions=InvoiceVersion.objects.filter(invoice=inv).count(),
            amount_paid=inv.amount_paid, total=inv.total_amount, balance=inv.balance_due,
            notes=sorted(Patient.objects.filter(pk__in=[p.pk for p in x['patients'].values()])
                         .values_list('account_notes', flat=True)),
            debts=AgeingDebtEntry.objects.filter(patient__in=x['patients'].values()).count(),
            debts_in_x=AgeingDebtEntry.objects.filter(clinic__in=x['clinics'].values()).count(),
            appt_cases=sorted(str(a.patient_case_id) for a in Appointment.objects.filter(clinic__in=x['clinics'].values())),
        )

    def y_invoice(self, **kw):
        y = self.f['Y']
        data = dict(clinic=y['main'], patient=y['patients']['Y'], invoice_date=DAY, created_by=y['owner'])
        data.update(kw)
        return Invoice.objects.create(**data)


class OriginalExploitsTests(BillingCrossCustomerBase):
    """INV-1 to DEBT-2 from the 2026-12-08 pre-release review, as Owner Y. Each must be refused with nothing changed."""

    def setUp(self):
        super().setUp()
        self.y = self.api(self.f['Y']['owner'])
        self.x = self.f['X']
        self.before = self.x_state()

    def tearDown(self):
        self.assertEqual(self.x_state(), self.before)
        self.assertEqual(mail.outbox, [])

    def test_inv1_create_invoice_for_x_patient_and_appointment(self):
        n = Invoice.objects.count()
        r = self.y.post('/api/invoices/', {'patient': self.x['patients']['X'].id,
                                           'appointment': self.x['appts']['X'].id, 'invoice_date': str(DAY)},
                        format='json')
        self.assertRefused(r, 'patient', 'appointment')
        self.assertNoXLeak(r)
        self.assertEqual(Invoice.objects.count(), n)

    def test_inv2_move_own_invoice_into_x(self):
        inv = self.y_invoice()
        r = self.y.patch(f'/api/invoices/{inv.id}/', {'clinic': self.x['main'].id}, format='json')
        self.assertRefused(r, 'clinic')
        inv.refresh_from_db()
        self.assertEqual(inv.clinic_id, self.f['Y']['main'].id)
        self.assertEqual(self.api(self.x['owner']).get(f'/api/invoices/{inv.id}/').status_code, 404)

    def test_inv3_repoint_own_invoice_to_x_patient_with_account_notes(self):
        inv = self.y_invoice()
        r = self.y.patch(f'/api/invoices/{inv.id}/', {'patient': self.x['patients']['X'].id,
                                                      'account_notes': 'overwritten'}, format='json')
        self.assertRefused(r, 'patient')
        inv.refresh_from_db()
        self.assertEqual(inv.patient_id, self.f['Y']['patients']['Y'].id)
        # Y's own patient's notes are not touched either: the whole update is refused.
        self.assertEqual(Patient.objects.get(pk=self.f['Y']['patients']['Y'].pk).account_notes, f'{SENTINEL_NOTES}Y')

    def test_inv4_create_from_x_appointment_in_x_clinic(self):
        n = Invoice.objects.count()
        r = self.y.post('/api/invoices/create-from-appointment/', {
            'appointment': self.x['appts']['X1'].id, 'clinic': self.x['main'].id, 'invoice_date': str(DAY),
            'account_notes': 'overwritten'}, format='json')
        self.assertRefused(r, 'appointment', 'clinic')
        self.assertNoXLeak(r)
        self.assertEqual(Invoice.objects.count(), n)

    def test_inv5_already_invoiced_x_appointment_does_not_name_x_invoice(self):
        r = self.y.post('/api/invoices/create-from-appointment/', {
            'appointment': self.x['billed'].id, 'invoice_date': str(DAY)}, format='json')
        self.assertRefused(r, 'appointment')
        self.assertNoXLeak(r)

    def test_inv6_patient_outstanding_for_x_patient(self):
        r = self.y.get(f"/api/invoices/patient-outstanding/?patient_id={self.x['patients']['X'].id}")
        self.assertEqual(r.status_code, 404)
        self.assertNoXLeak(r)

    def test_pay1_payment_on_x_invoice(self):
        n = Payment.objects.count()
        r = self.y.post('/api/payments/', {'invoice': self.x['invoice'].id, 'payment_date': str(DAY),
                                           'amount': '100.00', 'payment_method': 'CASH'}, format='json')
        self.assertRefused(r, 'invoice')
        self.assertNoXLeak(r)
        self.assertEqual(Payment.objects.count(), n)

    def test_item1_line_on_x_invoice(self):
        r = self.y.post('/api/invoice-items/', {'invoice': self.x['invoice'].id, 'description': 'S5',
                                                'quantity': 1, 'unit_price': '5.00'}, format='json')
        self.assertRefused(r, 'invoice')

    def test_item2_move_own_line_onto_x_invoice(self):
        line = InvoiceItem.objects.create(invoice=self.y_invoice(), description='Y line', quantity=1,
                                          unit_price=Decimal('1'))
        r = self.y.patch(f'/api/invoice-items/{line.id}/', {'invoice': self.x['invoice'].id}, format='json')
        self.assertRefused(r, 'invoice')
        line.refresh_from_db()
        self.assertNotEqual(line.invoice_id, self.x['invoice'].id)

    def test_debt1_debt_entry_for_x_patient(self):
        n = AgeingDebtEntry.objects.count()
        r = self.y.post('/api/ageing-debt-entries/', {
            'clinic': self.f['Y']['main'].id, 'patient': self.x['patients']['X'].id, 'invoice_number': 'S5-1',
            'invoice_date': str(DAY), 'total_amount': '10.00', 'category': 'OTHER'}, format='json')
        self.assertRefused(r, 'patient')
        self.assertNoXLeak(r)
        self.assertEqual(AgeingDebtEntry.objects.count(), n)

    def test_debt2_move_own_debt_entry_into_x(self):
        y = self.f['Y']
        entry = AgeingDebtEntry.objects.create(clinic=y['main'], patient=y['patients']['Y'], total_amount=Decimal('10'),
                                               created_by=y['owner'])
        for field, value in (('clinic', self.x['main'].id), ('patient', self.x['patients']['X'].id)):
            with self.subTest(field=field):
                r = self.y.patch(f'/api/ageing-debt-entries/{entry.id}/', {field: value}, format='json')
                self.assertRefused(r, field)
        entry.refresh_from_db()
        self.assertEqual((entry.clinic_id, entry.patient_id), (y['main'].id, y['patients']['Y'].id))


class ForeignIdsAndActionsTests(BillingCrossCustomerBase):
    """Each foreign id alone inside an otherwise valid Y request; foreign record ids; detail actions."""

    def setUp(self):
        super().setUp()
        self.y = self.api(self.f['Y']['owner'])
        self.x = self.f['X']
        self.yf = self.f['Y']
        self.before = self.x_state()

    def tearDown(self):
        self.assertEqual(self.x_state(), self.before)
        self.assertEqual(mail.outbox, [])

    def test_invoice_create_each_foreign_field_alone(self):
        own = {'patient': self.yf['patients']['Y'].id, 'appointment': self.yf['appts']['Y'].id,
               'invoice_date': str(DAY)}
        foreign = {
            'patient': self.x['patients']['X'].id, 'appointment': self.x['appts']['X'].id,
            'clinic': self.x['main'].id, 'patient_case': self.x['cases']['X'].id,
            'created_by': self.x['owner'].id, 'modified_by': self.x['owner'].id,
        }
        n = Invoice.objects.count()
        for field, value in foreign.items():
            with self.subTest(field=field):
                r = self.y.post('/api/invoices/', {**own, field: value}, format='json')
                self.assertRefused(r, field)
        self.assertEqual(Invoice.objects.count(), n)

    def test_invoice_update_each_foreign_field_alone(self):
        inv = self.y_invoice(appointment=self.yf['appts']['Y'])
        foreign = {
            'patient': self.x['patients']['X'].id, 'appointment': self.x['appts']['X'].id,
            'clinic': self.x['main'].id, 'patient_case': self.x['cases']['X'].id,
            'created_by': self.x['owner'].id, 'modified_by': self.x['owner'].id,
        }
        for method in ('patch', 'put'):
            for field, value in foreign.items():
                with self.subTest(method=method, field=field):
                    body = {'invoice_date': str(DAY), field: value}
                    if method == 'put':
                        body.update({'clinic': self.yf['main'].id, 'patient': self.yf['patients']['Y'].id, field: value})
                    r = getattr(self.y, method)(f'/api/invoices/{inv.id}/', body, format='json')
                    self.assertRefused(r, field)
        inv.refresh_from_db()
        self.assertEqual((inv.clinic_id, inv.patient_id, inv.appointment_id, inv.patient_case_id),
                         (self.yf['main'].id, self.yf['patients']['Y'].id, self.yf['appts']['Y'].id, None))

    def test_create_from_appointment_each_foreign_field_alone(self):
        own_appt = Appointment.objects.create(clinic=self.yf['main'], patient=self.yf['patients']['Y'],
                                              practitioner=self.yf['pracs']['Y'], service=self.yf['service'], date=DAY,
                                              start_time=datetime.time(17), end_time=datetime.time(18))
        n = Invoice.objects.count()
        for field, value in (('appointment', self.x['appts']['X'].id), ('patient', self.x['patients']['X'].id),
                             ('clinic', self.x['main'].id)):
            with self.subTest(field=field):
                body = {'appointment': own_appt.id, 'invoice_date': str(DAY), field: value}
                r = self.y.post('/api/invoices/create-from-appointment/', body, format='json')
                self.assertRefused(r, field)
                self.assertNoXLeak(r)
        self.assertEqual(Invoice.objects.count(), n)

    def test_x_invoice_ids_answer_404(self):
        inv = self.x['invoice']
        for method, url, body in (
            ('get', f'/api/invoices/{inv.id}/', None),
            ('patch', f'/api/invoices/{inv.id}/', {'notes': 'S5'}),
            ('delete', f'/api/invoices/{inv.id}/', None),
            ('post', f'/api/invoices/{inv.id}/mark-paid/', {}),
            ('post', f'/api/invoices/{inv.id}/update-status/', {'status': 'PAID'}),
            ('post', f'/api/invoices/{inv.id}/add-item/', {'description': 'S5', 'unit_price': '1'}),
            ('post', f'/api/invoices/{inv.id}/send-email/', {'to_email': 'nobody@example.invalid'}),
            ('get', f'/api/invoices/{inv.id}/versions/', None),
        ):
            with self.subTest(url=url, method=method):
                r = getattr(self.y, method)(url, body, format='json') if body is not None else getattr(self.y, method)(url)
                self.assertEqual(r.status_code, 404)

    def test_create_version_on_x_invoice_answers_404(self):
        """Found in the S5 sweep: `create-version` looked the invoice up with no scope. It could replace X's lines,
        rewrite X's invoice and overwrite X's patient's account notes."""
        r = self.y.post(f"/api/invoices/{self.x['invoice'].id}/create-version/", {
            'notes': 'S5', 'account_notes': 'overwritten',
            'items': [{'description': 'S5', 'quantity': 1, 'unit_price': '1.00'}]}, format='json')
        self.assertEqual(r.status_code, 404)
        self.assertNoXLeak(r)
        self.assertEqual(Invoice.objects.get(pk=self.x['invoice'].pk).notes, self.x['invoice'].notes)

    def test_x_payment_item_and_debt_ids_answer_404(self):
        pay = Payment.objects.create(invoice=self.x['invoice'], payment_date=DAY, amount=Decimal('1'),
                                     payment_method='CASH', received_by=self.x['owner'])
        line = self.x['invoice'].items.first()
        debt = AgeingDebtEntry.objects.create(clinic=self.x['main'], patient=self.x['patients']['X'],
                                              total_amount=Decimal('5'), created_by=self.x['owner'])
        self.before = self.x_state()
        for url in (f'/api/payments/{pay.id}/', f'/api/invoice-items/{line.id}/', f'/api/ageing-debt-entries/{debt.id}/'):
            for method in ('get', 'patch', 'delete'):
                with self.subTest(url=url, method=method):
                    r = (self.y.patch(url, {}, format='json') if method == 'patch' else getattr(self.y, method)(url))
                    self.assertEqual(r.status_code, 404)
        for action in ('record-payment', 'mark-paid', 'write-off'):
            with self.subTest(action=action):
                r = self.y.post(f'/api/ageing-debt-entries/{debt.id}/{action}/', {'amount': '1.00'}, format='json')
                self.assertEqual(r.status_code, 404)

    def test_payment_update_to_x_invoice_or_x_receiver(self):
        inv = self.y_invoice()
        pay = Payment.objects.create(invoice=inv, payment_date=DAY, amount=Decimal('1'), payment_method='CASH',
                                     received_by=self.yf['owner'])
        for field, value in (('invoice', self.x['invoice'].id), ('received_by', self.x['owner'].id)):
            with self.subTest(field=field):
                r = self.y.patch(f'/api/payments/{pay.id}/', {field: value}, format='json')
                self.assertRefused(r, field)
        pay.refresh_from_db()
        self.assertEqual((pay.invoice_id, pay.received_by_id), (inv.id, self.yf['owner'].id))

    def test_debt_entry_foreign_users(self):
        n = AgeingDebtEntry.objects.count()
        for field in ('created_by', 'paid_by'):
            with self.subTest(field=field):
                r = self.y.post('/api/ageing-debt-entries/', {
                    'clinic': self.yf['main'].id, 'patient': self.yf['patients']['Y'].id, 'total_amount': '10.00',
                    'category': 'OTHER', field: self.x['owner'].id}, format='json')
                self.assertRefused(r, field)
        self.assertEqual(AgeingDebtEntry.objects.count(), n)


class MixedRelationshipTests(BillingCrossCustomerBase):
    """Inside one customer, an invoice's appointment and case must be its patient's."""

    def setUp(self):
        super().setUp()
        self.yf = self.f['Y']
        self.y = self.api(self.yf['owner'])

    def test_create_with_appointment_of_another_own_patient(self):
        n = Invoice.objects.count()
        r = self.y.post('/api/invoices/', {'patient': self.yf['patients']['Y'].id,
                                           'appointment': self.yf['appts']['Y1'].id, 'invoice_date': str(DAY)},
                        format='json')
        self.assertRefused(r, 'appointment')
        r = self.y.post('/api/invoices/create-from-appointment/', {
            'appointment': self.yf['appts']['Y1'].id, 'patient': self.yf['patients']['Y'].id,
            'invoice_date': str(DAY)}, format='json')
        self.assertRefused(r, 'appointment')
        self.assertEqual(Invoice.objects.count(), n)

    def test_update_with_case_or_appointment_of_another_own_patient(self):
        inv = self.y_invoice()
        for field, value in (('patient_case', self.yf['cases']['Y1'].id), ('appointment', self.yf['appts']['Y1'].id)):
            with self.subTest(field=field):
                r = self.y.patch(f'/api/invoices/{inv.id}/', {field: value}, format='json')
                self.assertRefused(r, field)
        inv.refresh_from_db()
        self.assertEqual((inv.appointment_id, inv.patient_case_id), (None, None))

    def test_editing_other_fields_of_an_older_mismatched_invoice_still_works(self):
        """The patient check runs only when the request sends patient, appointment or case."""
        inv = self.y_invoice(appointment=self.yf['appts']['Y1'])   # written directly, as an older row could be
        r = self.y.patch(f'/api/invoices/{inv.id}/', {'notes': 'S5 edit'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_legacy_foreign_invoice_on_own_appointment_is_not_named(self):
        """An invoice another customer wrote on this appointment before S5: refused without its number."""
        x = self.f['X']
        foreign = Invoice.objects.create(clinic=x['main'], patient=x['patients']['X'], appointment=self.yf['appts']['Y'],
                                         invoice_date=DAY, created_by=x['owner'])
        r = self.y.post('/api/invoices/create-from-appointment/', {
            'appointment': self.yf['appts']['Y'].id, 'invoice_date': str(DAY)}, format='json')
        self.assertRefused(r, 'appointment')
        self.assertNotIn(foreign.invoice_number, r.content.decode())


class OutstandingBalanceTests(BillingCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        # A legacy row: Y billed X's patient inside Y before S5. X must never see it, and nor must Y through X's id.
        self.foreign = Invoice.objects.create(clinic=self.f['Y']['main'], patient=self.x['patients']['X'],
                                              invoice_date=DAY, created_by=self.f['Y']['owner'])
        InvoiceItem.objects.create(invoice=self.foreign, description='legacy', quantity=1, unit_price=Decimal('7'))
        self.foreign.update_totals()
        self.foreign.refresh_from_db()

    def test_own_patient_lists_only_own_customer_invoices(self):
        r = self.api(self.x['owner']).get(f"/api/invoices/patient-outstanding/?patient_id={self.x['patients']['X'].id}")
        self.assertEqual(r.status_code, 200)
        numbers = [row['invoice_number'] for row in r.data['previous_outstanding_balances']]
        self.assertIn(self.x['invoice'].invoice_number, numbers)
        self.assertNotIn(self.foreign.invoice_number, numbers)
        self.assertEqual(Decimal(r.data['patient_previous_outstanding_total']), self.x['invoice'].balance_due)

    def test_unknown_and_malformed_patient_ids(self):
        client = self.api(self.x['owner'])
        for value in ('999999', 'abc', '-1'):
            with self.subTest(value=value):
                self.assertEqual(client.get(f'/api/invoices/patient-outstanding/?patient_id={value}').status_code, 404)
        self.assertEqual(client.get('/api/invoices/patient-outstanding/').status_code, 400)

    def test_invoice_response_previous_balances_stay_in_its_customer(self):
        other = Invoice.objects.create(clinic=self.x['main'], patient=self.x['patients']['X'], invoice_date=DAY,
                                       created_by=self.x['owner'])
        data = InvoiceSerializer(other).data
        numbers = [row['invoice_number'] for row in data['previous_outstanding_balances']]
        self.assertEqual(numbers, [self.x['invoice'].invoice_number])
        self.assertEqual(Decimal(data['patient_previous_outstanding_total']), self.x['invoice'].balance_due)


class OtherRolesTests(BillingCrossCustomerBase):
    """Staff, Branch Manager and Practitioner of Y: the same writes into X are refused."""

    def test_other_roles_refused(self):
        x, y = self.f['X'], self.f['Y']
        before = self.x_state()
        for label, user in (('staff', y['staff']), ('bm', y['bm']), ('practitioner', y['pracs']['Y1'].user)):
            client = self.api(user)
            with self.subTest(role=label, op='invoice'):
                r = client.post('/api/invoices/', {'patient': x['patients']['X1'].id,
                                                   'appointment': x['appts']['X1'].id, 'invoice_date': str(DAY)},
                                format='json')
                self.assertRefused(r, 'patient', 'appointment')
            with self.subTest(role=label, op='from-appointment'):
                r = client.post('/api/invoices/create-from-appointment/', {
                    'appointment': x['appts']['X1'].id, 'invoice_date': str(DAY)}, format='json')
                self.assertRefused(r, 'appointment')
            with self.subTest(role=label, op='payment'):
                r = client.post('/api/payments/', {'invoice': x['invoice'].id, 'payment_date': str(DAY),
                                                   'amount': '1.00', 'payment_method': 'CASH'}, format='json')
                self.assertRefused(r, 'invoice')
            with self.subTest(role=label, op='item'):
                r = client.post('/api/invoice-items/', {'invoice': x['invoice'].id, 'description': 'S5',
                                                        'quantity': 1, 'unit_price': '1.00'}, format='json')
                self.assertRefused(r, 'invoice')
            with self.subTest(role=label, op='debt'):
                r = client.post('/api/ageing-debt-entries/', {
                    'clinic': y['main'].id, 'patient': x['patients']['X1'].id, 'total_amount': '1.00',
                    'category': 'OTHER'}, format='json')
                self.assertRefused(r, 'patient')
            with self.subTest(role=label, op='outstanding'):
                r = client.get(f"/api/invoices/patient-outstanding/?patient_id={x['patients']['X'].id}")
                self.assertEqual(r.status_code, 404)
            with self.subTest(role=label, op='create-version'):
                r = client.post(f"/api/invoices/{x['invoice'].id}/create-version/", {'notes': 'S5'}, format='json')
                self.assertEqual(r.status_code, 404)
        self.assertEqual(self.x_state(), before)
        self.assertEqual(mail.outbox, [])


class AtomicityTests(BillingCrossCustomerBase):
    """A failure after the first write leaves nothing behind (no payment, no paid-amount change, no invoice)."""

    def _client(self, user):
        client = self.api(user)
        client.raise_request_exception = False
        return client

    def test_payment_rolls_back_when_the_version_snapshot_fails(self):
        x = self.f['X']
        inv = Invoice.objects.get(pk=x['invoice'].pk)
        paid, payments = inv.amount_paid, Payment.objects.count()
        with mock.patch.object(Invoice, 'create_version_snapshot', side_effect=RuntimeError('synthetic failure')):
            r = self._client(x['owner']).post('/api/payments/', {'invoice': inv.id, 'payment_date': str(DAY),
                                                                 'amount': '100.00', 'payment_method': 'CASH'},
                                              format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Payment.objects.count(), payments)
        self.assertEqual(Invoice.objects.get(pk=inv.pk).amount_paid, paid)

    def test_invoice_create_rolls_back_when_the_version_snapshot_fails(self):
        x = self.f['X']
        invoices, lines = Invoice.objects.count(), InvoiceItem.objects.count()
        with mock.patch.object(Invoice, 'create_version_snapshot', side_effect=RuntimeError('synthetic failure')):
            r = self._client(x['owner']).post('/api/invoices/', {
                'patient': x['patients']['X1'].id, 'appointment': x['appts']['X1'].id, 'invoice_date': str(DAY)},
                format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual((Invoice.objects.count(), InvoiceItem.objects.count()), (invoices, lines))

    def test_invoice_update_rolls_back_the_invoice_when_the_account_notes_write_fails(self):
        x = self.f['X']
        inv = Invoice.objects.get(pk=x['invoice'].pk)
        original = Patient.save

        def failing_save(patient, *args, **kwargs):
            if kwargs.get('update_fields') == ['account_notes']:
                raise RuntimeError('synthetic failure')
            return original(patient, *args, **kwargs)

        with mock.patch.object(Patient, 'save', failing_save):
            r = self._client(x['owner']).patch(f'/api/invoices/{inv.id}/', {'notes': 'S5 changed',
                                                                            'account_notes': 'S5'}, format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Invoice.objects.get(pk=inv.pk).notes, inv.notes)


class OwnerAccessKeptTests(BillingCrossCustomerBase):
    """Owner X keeps billing across the main clinic and every branch; other roles keep their own writes."""

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.o = self.api(self.x['owner'])

    def test_invoice_for_a_branch_patient_and_move_between_own_clinics(self):
        r = self.o.post('/api/invoices/', {'patient': self.x['patients']['X1'].id,
                                           'appointment': self.x['appts']['X1'].id, 'invoice_date': str(DAY)},
                        format='json')
        # (No `inline_items`: sending them fails with a 500 on main as well, a separate pre-existing defect.)
        self.assertEqual(r.status_code, 201, r.data)
        inv = Invoice.objects.get(pk=r.data['id'])
        self.assertEqual((inv.patient_id, inv.appointment_id), (self.x['patients']['X1'].id, self.x['appts']['X1'].id))
        self.assertEqual(inv.versions.count(), 1)
        r = self.o.patch(f'/api/invoices/{inv.id}/', {'clinic': self.x['clinics']['X2'].id,
                                                      'account_notes': 'S5 kept'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        inv.refresh_from_db()
        self.assertEqual(inv.clinic_id, self.x['clinics']['X2'].id)
        self.assertEqual(Patient.objects.get(pk=self.x['patients']['X1'].pk).account_notes, 'S5 kept')

    def test_create_from_branch_appointment_with_branch_clinic(self):
        r = self.o.post('/api/invoices/create-from-appointment/', {
            'appointment': self.x['appts']['X2'].id, 'clinic': self.x['clinics']['X2'].id, 'invoice_date': str(DAY),
            'account_notes': 'S5 from appointment'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        inv = Invoice.objects.get(pk=r.data['id'])
        self.assertEqual((inv.clinic_id, inv.appointment_id), (self.x['clinics']['X2'].id, self.x['appts']['X2'].id))
        self.assertEqual(inv.versions.filter(appointment=self.x['appts']['X2']).count(), 1)
        self.assertEqual(Patient.objects.get(pk=self.x['patients']['X2'].pk).account_notes, 'S5 from appointment')
        # Asking again names the caller's own invoice, as before.
        r = self.o.post('/api/invoices/create-from-appointment/', {
            'appointment': self.x['appts']['X2'].id, 'invoice_date': str(DAY)}, format='json')
        self.assertRefused(r, 'appointment')
        self.assertIn(inv.invoice_number, r.content.decode())

    def test_payments_lines_versions_and_debts_on_own_records(self):
        inv = Invoice.objects.get(pk=self.x['invoice'].pk)
        r = self.o.post('/api/payments/', {'invoice': inv.id, 'payment_date': str(DAY), 'amount': '100.00',
                                           'payment_method': 'CASH'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, Decimal('100.00'))
        self.assertEqual(inv.versions.count(), 1)
        r = self.o.post('/api/invoice-items/', {'invoice': inv.id, 'description': 'S5 extra', 'quantity': 1,
                                                'unit_price': '5.00'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        line = InvoiceItem.objects.get(pk=r.data['id'])
        r = self.o.patch(f'/api/invoice-items/{line.id}/', {'unit_price': '6.00'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.o.post(f'/api/invoices/{inv.id}/create-version/', {'notes': 'S5 v2', 'account_notes': 'S5 v2'},
                        format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Invoice.objects.get(pk=inv.pk).notes, 'S5 v2')
        r = self.o.post('/api/ageing-debt-entries/', {'clinic': self.x['main'].id, 'patient': self.x['patients']['X1'].id,
                                                      'total_amount': '10.00', 'category': 'OTHER'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        r = self.o.patch(f"/api/ageing-debt-entries/{r.data['id']}/", {'clinic': self.x['clinics']['X2'].id},
                         format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_branch_staff_and_manager_bill_in_their_customer(self):
        for label, user in (('staff', self.x['staff']), ('bm', self.x['bm'])):
            with self.subTest(role=label):
                client = self.api(user)
                appt = Appointment.objects.create(clinic=self.x['clinics']['X1'], patient=self.x['patients']['X1'],
                                                  practitioner=self.x['pracs']['X1'], service=self.x['service'],
                                                  date=DAY, start_time=datetime.time(18), end_time=datetime.time(19))
                r = client.post('/api/invoices/create-from-appointment/', {'appointment': appt.id,
                                                                           'invoice_date': str(DAY)}, format='json')
                self.assertEqual(r.status_code, 201, r.data)
                r = client.post('/api/payments/', {'invoice': r.data['id'], 'payment_date': str(DAY),
                                                   'amount': '1.00', 'payment_method': 'CASH'}, format='json')
                self.assertEqual(r.status_code, 201, r.data)

    def test_patient_of_a_deactivated_branch_can_still_be_billed(self):
        """The customer boundary includes inactive branches (R-30 decision), so older patients stay billable."""
        Clinic.objects.filter(pk=self.x['clinics']['X2'].pk).update(is_active=False)
        r = self.o.post('/api/invoices/', {'patient': self.x['patients']['X2'].id, 'invoice_date': str(DAY)},
                        format='json')
        self.assertEqual(r.status_code, 201, r.data)
