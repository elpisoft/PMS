"""Recurring bookings get the checks a single booking gets (final pre-production audit, 2026-12-09).

create_recurring: every date must be inside the practitioner's working hours at the series' branch and must not
overlap the practitioner's active appointments; otherwise nothing is created and the dates are listed.
check_recurring_availability: stays inside the caller's customer and uses the series' branch when sent.
Synthetic data only: customer X (main M, branch B) and customer Y.
"""
import datetime
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.availability_service import format_minutes_12h, is_appointment_within_availability
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.patients.models import Patient, PatientCase

CREATE = '/api/appointments/create_recurring/'
CHECK = '/api/appointments/check_recurring_availability/'
WED = datetime.date(2027, 1, 6)            # a Wednesday, inside the default duty days (Mon-Fri, 8:00 AM - 5:00 PM)
NEXT_WED = WED + datetime.timedelta(days=7)


class RecurringBase(TestCase):

    def setUp(self):
        self.m = Clinic.objects.create(name='Recurring Synthetic M', is_main_branch=True, setup_complete=True)
        self.b = Clinic.objects.create(name='Recurring Synthetic B', is_main_branch=False, parent_clinic=self.m,
                                       setup_complete=True)
        self.y = Clinic.objects.create(name='Recurring Synthetic Y', is_main_branch=True, setup_complete=True)
        self.owner = self._user('owner-x', 'OWNER', self.m, self.m)
        self.owner_y = self._user('owner-y', 'OWNER', self.y, self.y)
        self.pract = self._practitioner('pract-x', self.m, self.m)
        self.pract_y = self._practitioner('pract-y', self.y, self.y)
        self.service = Service.objects.create(clinic=self.m, name='Recurring Service', duration_minutes=60,
                                              price=Decimal('100'), is_package=False, is_active=True)
        self.patient = self._patient(self.m)
        self.case = PatientCase.objects.create(patient=self.patient, title='Recurring case')
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def _user(self, label, role, clinic, branch):
        return User.objects.create_user(email=f'recurring-{label}@example.invalid', password='x',
                                        first_name='Synthetic', last_name=label, role=role, clinic=clinic,
                                        clinic_branch=branch)

    def _practitioner(self, label, clinic, branch):
        user = self._user(label, 'PRACTITIONER', clinic, branch)
        return Practitioner.objects.create(user=user, clinic=branch, license_number='SYN', specialization='Syn',
                                           consultation_fee=Decimal('1'))

    def _patient(self, clinic):
        return Patient.objects.create(clinic=clinic, home_branch=clinic, first_name='Synthetic', last_name='Recurring',
                                      date_of_birth='1990-01-01', gender='O', email='recurring@example.invalid',
                                      phone='+639170000000')

    def book(self, practitioner, clinic, day, hour, patient=None, status='SCHEDULED'):
        patient = patient or self.patient
        return Appointment.objects.create(clinic=clinic, patient=patient, practitioner=practitioner, date=day,
                                          start_time=datetime.time(hour), end_time=datetime.time(hour + 1),
                                          duration_minutes=60, status=status)

    def series(self, dates, start='10:00', **extra):
        body = {'service_id': self.service.id, 'duration_minutes': 60, 'dates': [str(d) for d in dates],
                'practitioner_id': self.pract.id, 'start_time': start, 'patient_id': self.patient.id,
                'clinic_id': self.m.id, 'patient_case': self.case.id, 'is_rebook': True}
        body.update(extra)
        return self.client.post(CREATE, body, format='json')


class CreateRecurringTests(RecurringBase):

    def test_free_dates_are_all_created(self):
        r = self.series([WED, NEXT_WED])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['created'], 2)
        self.assertEqual(Appointment.objects.filter(practitioner=self.pract).count(), 2)

    def test_an_overlap_refuses_the_whole_series(self):
        self.book(self.pract, self.m, NEXT_WED, 10)
        r = self.series([WED, NEXT_WED])
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual([d['date'] for d in r.data['unavailable_dates']], [str(NEXT_WED)])
        self.assertIn('overlaps', r.data['unavailable_dates'][0]['reason'])
        self.assertEqual(Appointment.objects.filter(practitioner=self.pract).count(), 1)   # nothing created

    def test_overlap_counts_every_branch_and_every_client(self):
        archived = self._patient(self.m)
        archived.is_archived = True
        archived.save(update_fields=['is_archived'])
        self.book(self.pract, self.b, WED, 10, patient=archived)   # other branch, archived client: still busy
        r = self.series([WED])
        self.assertEqual(r.status_code, 400, r.data)

    def test_cancelled_and_completed_appointments_do_not_block(self):
        self.book(self.pract, self.m, WED, 10, status='CANCELLED')
        self.book(self.pract, self.m, NEXT_WED, 10, status='COMPLETED')
        r = self.series([WED, NEXT_WED])
        self.assertEqual(r.status_code, 200, r.data)

    def test_outside_working_hours_refuses_with_a_12_hour_message(self):
        r = self.series([WED], start='18:00')   # after the default 5:00 PM duty end
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(Appointment.objects.count(), 0)
        r = self.series([WED], start='05:00')   # before clinic hours
        self.assertEqual(r.status_code, 400, r.data)
        reason = r.data['unavailable_dates'][0]['reason']
        self.assertIn('6:00 AM – 9:00 PM', reason)
        self.assertNotIn('06:00', reason)

    def test_inactive_at_the_series_branch_is_refused(self):
        UserBranchAccess.objects.create(user=self.pract.user, branch=self.b, is_active=False)
        r = self.series([WED], clinic_id=self.b.id)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(Appointment.objects.count(), 0)

    def test_duplicate_dates_are_booked_once(self):
        r = self.series([WED, WED])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['created'], 1)

    def test_bad_duration_is_a_400(self):
        for duration in ('abc', 0, -30, 2000):
            with self.subTest(duration=duration):
                r = self.series([WED], duration_minutes=duration)
                self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(Appointment.objects.count(), 0)


class CheckRecurringAvailabilityTests(RecurringBase):

    def check(self, practitioner_id, dates, **extra):
        body = {'practitioner_id': practitioner_id, 'dates': [str(d) for d in dates], 'start_time': '10:00',
                'duration_minutes': 60}
        body.update(extra)
        return self.client.post(CHECK, body, format='json')

    def test_own_booking_shows_booked(self):
        self.book(self.pract, self.m, WED, 10)
        r = self.check(self.pract.id, [WED, NEXT_WED])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([s['status'] for s in r.data['slots']], ['BOOKED', 'AVAILABLE'])

    def test_another_customers_practitioner_reveals_nothing(self):
        patient_y = self._patient(self.y)
        self.book(self.pract_y, self.y, WED, 10, patient=patient_y)
        r = self.check(self.pract_y.id, [WED])   # treated like an unknown id: clinic hours, own customer only
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['slots'][0]['status'], 'AVAILABLE')
        r = self.check(None, [WED])
        self.assertEqual(r.data['slots'][0]['status'], 'AVAILABLE')

    def test_the_series_branch_hours_apply(self):
        UserBranchAccess.objects.create(user=self.pract.user, branch=self.b, is_active=False)
        self.assertEqual(self.check(self.pract.id, [WED]).data['slots'][0]['status'], 'AVAILABLE')
        r = self.check(self.pract.id, [WED], clinic_branch=self.b.id)
        self.assertEqual(r.data['slots'][0]['status'], 'BOOKED')
        r = self.check(self.pract.id, [WED], clinic_branch=self.y.id)   # another customer's branch is ignored
        self.assertEqual(r.data['slots'][0]['status'], 'AVAILABLE')

    def test_bad_duration_is_a_400(self):
        self.assertEqual(self.check(self.pract.id, [WED], duration_minutes='abc').status_code, 400)


class TwelveHourMessageTests(TestCase):

    def test_format(self):
        self.assertEqual([format_minutes_12h(m) for m in (0, 360, 720, 765, 1020, 1260)],
                         ['12:00 AM', '6:00 AM', '12:00 PM', '12:45 PM', '5:00 PM', '9:00 PM'])

    def test_availability_messages_have_no_24_hour_times(self):
        ok, reason = is_appointment_within_availability(None, WED, datetime.time(20, 30), 60)
        self.assertFalse(ok)
        self.assertEqual(reason, 'Appointment (8:30 PM – 9:30 PM) extends outside clinic operating hours '
                                 '(6:00 AM – 9:00 PM).')
