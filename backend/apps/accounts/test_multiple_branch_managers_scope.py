"""
Client concern 9 (2026-12-26): several Branch Managers per clinic, and a Branch Manager over several clinics.

The client's own example, with one Branch Manager role and the scope set only by the clinics assigned:

    solo      Branch Manager      Clinic 2
    city      City Manager        Clinic 2 and Clinic 3
    national  National Manager    Clinic 1, 2, 3 and 4 (every clinic of the group)

Clinic 2 therefore has three managers. These tests check that each manager sees, and can act on, exactly the clinics
assigned and nothing else, that two managers of one clinic see the same data, that a change by the Owner shows at the
next request, and that a manager left with no clinic sees nothing.

Not covered here, and not changed by item 9: invoices, payments, patient cases, the Dashboard and reports are not
branch-limited for any Branch Manager yet (SEC-28 / R-31, S3-B, S3-D and S3-E in PROJECT_STATUS_AND_ROADMAP.md).
"""
from datetime import date, time
from decimal import Decimal
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic, Practitioner
from apps.clinics.services.models import Service
from apps.notifications.services.notification_service import notification_push_recipient_ids
from apps.patients.models import Patient

USERS = '/api/users/'
PATIENTS = '/api/patients/'
DIARY = '/api/appointments/'
CLINICS = '/api/clinics/'
PHONE = '+639171234567'


def rows(response):
    data = response.data
    return data['results'] if isinstance(data, dict) and 'results' in data else data


class MultiManagerScopeBase(TestCase):
    def setUp(self):
        self.c1 = Clinic.objects.create(name='Clinic 1')
        self.c2 = Clinic.objects.create(name='Clinic 2', parent_clinic=self.c1, is_main_branch=False)
        self.c3 = Clinic.objects.create(name='Clinic 3', parent_clinic=self.c1, is_main_branch=False)
        self.c4 = Clinic.objects.create(name='Clinic 4', parent_clinic=self.c1, is_main_branch=False)
        self.clinics = {1: self.c1, 2: self.c2, 3: self.c3, 4: self.c4}

        self.owner = self._user('owner@x.com', 'OWNER', self.c1)
        self.solo = self._manager('solo@x.com', self.c2)
        self.city = self._manager('city@x.com', self.c2, self.c3)
        self.national = self._manager('national@x.com', self.c1, self.c2, self.c3, self.c4)

        prac_user = self._user('prac@x.com', 'PRACTITIONER', self.c2)
        self.prac = Practitioner.objects.create(user=prac_user, clinic=self.c2, consultation_fee=Decimal('500'))
        self.service = Service.objects.create(clinic=self.c1, name='Physio', duration_minutes=30, price=Decimal('1000'))

        # One front-desk person, one client and one appointment at every clinic.
        self.staff, self.patient, self.appt = {}, {}, {}
        for number, clinic in self.clinics.items():
            self.staff[number] = self._user(f'staff{number}@x.com', 'STAFF', clinic)
            self.patient[number] = Patient.objects.create(
                first_name=f'Client{number}', last_name='Reyes', clinic=self.c1, home_branch=clinic,
                date_of_birth=date(1990, 1, number))
            self.appt[number] = Appointment.objects.create(
                clinic=clinic, patient=self.patient[number], practitioner=self.prac, service=self.service,
                status='SCHEDULED', date=date.today(), start_time=time(8 + number, 0), end_time=time(8 + number, 30))
        self.client = APIClient()

    def _user(self, email, role, clinic):
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=self.c1, clinic_branch=clinic, role=role, phone=PHONE)

    def _manager(self, email, *clinics):
        manager = self._user(email, 'BRANCH_MANAGER', clinics[0])
        for clinic in clinics:
            UserBranchAccess.objects.create(user=manager, branch=clinic, is_managed=True)
        return manager

    def as_(self, user):
        # A real request loads the user from the database, so an Owner's change shows at once. Reload here too,
        # or a stale in-memory copy (with its old home clinic) would stand in for the next request.
        user.refresh_from_db()
        self.client.force_authenticate(user)
        return self.client

    def numbers(self, user, kind):
        """Which clinics' records the user sees, as numbers 1-4, for kind = patients | staff | diary."""
        if kind == 'patients':
            found = {r['id'] for r in rows(self.as_(user).get(PATIENTS))}
            return {n for n, p in self.patient.items() if p.id in found}
        if kind == 'staff':
            found = {r['id'] for r in rows(self.as_(user).get(USERS))}
            return {n for n, s in self.staff.items() if s.id in found}
        found = {r['id'] for r in rows(self.as_(user).get(DIARY))}
        return {n for n, a in self.appt.items() if a.id in found}


class EachManagerSeesExactlyTheAssignedClinicsTests(MultiManagerScopeBase):
    def test_clients(self):
        self.assertEqual(self.numbers(self.solo, 'patients'), {2})
        self.assertEqual(self.numbers(self.city, 'patients'), {2, 3})
        self.assertEqual(self.numbers(self.national, 'patients'), {1, 2, 3, 4})

    def test_appointments_in_the_diary(self):
        self.assertEqual(self.numbers(self.solo, 'diary'), {2})
        self.assertEqual(self.numbers(self.city, 'diary'), {2, 3})
        self.assertEqual(self.numbers(self.national, 'diary'), {1, 2, 3, 4})

    def test_staff(self):
        self.assertEqual(self.numbers(self.solo, 'staff'), {2})
        self.assertEqual(self.numbers(self.city, 'staff'), {2, 3})
        self.assertEqual(self.numbers(self.national, 'staff'), {1, 2, 3, 4})

    def test_the_owner_still_sees_everything(self):
        self.assertEqual(self.numbers(self.owner, 'patients'), {1, 2, 3, 4})
        self.assertEqual(self.numbers(self.owner, 'staff'), {1, 2, 3, 4})
        self.assertEqual(self.numbers(self.owner, 'diary'), {1, 2, 3, 4})

    def test_two_managers_of_one_clinic_see_the_same_clinic_data(self):
        """Clinic 2 has three managers: all see its client, its appointment and its staff."""
        for manager in (self.solo, self.city, self.national):
            self.assertIn(2, self.numbers(manager, 'patients'))
            self.assertIn(2, self.numbers(manager, 'diary'))
            self.assertIn(2, self.numbers(manager, 'staff'))

    def test_the_clinic_list_follows_the_assignment(self):
        names = lambda user: {c['name'] for c in rows(self.as_(user).get(CLINICS))}      # noqa: E731
        self.assertTrue({'Clinic 2'} <= names(self.solo))
        self.assertFalse({'Clinic 3', 'Clinic 4'} & names(self.solo))
        self.assertTrue({'Clinic 2', 'Clinic 3'} <= names(self.city))
        self.assertNotIn('Clinic 4', names(self.city))
        self.assertTrue({'Clinic 1', 'Clinic 2', 'Clinic 3', 'Clinic 4'} <= names(self.national))

    def test_me_lists_every_assigned_clinic(self):
        me = self.as_(self.city).get(f'{USERS}me/')
        self.assertEqual({b['name'] for b in me.data['manager_branches']}, {'Clinic 2', 'Clinic 3'})
        self.assertEqual(self.as_(self.solo).get(f'{USERS}me/').data['manager_branches'][0]['name'], 'Clinic 2')

    def test_the_staff_list_shows_each_manager_with_all_of_their_clinics(self):
        by_email = {r['email']: r for r in rows(self.as_(self.owner).get(USERS))}
        listed = lambda email: {b['name'] for b in by_email[email]['manager_branches']}   # noqa: E731
        self.assertEqual(listed('solo@x.com'), {'Clinic 2'})
        self.assertEqual(listed('city@x.com'), {'Clinic 2', 'Clinic 3'})
        self.assertEqual(listed('national@x.com'), {'Clinic 1', 'Clinic 2', 'Clinic 3', 'Clinic 4'})
        assigned = lambda email: {a['branch_name'] for a in by_email[email]['branch_assignments']}   # noqa: E731
        self.assertEqual(assigned('city@x.com'), {'Clinic 2', 'Clinic 3'})


class NothingOutsideTheAssignmentIsReachableTests(MultiManagerScopeBase):
    """Typing the address of a record or clinic the Owner did not assign must not work."""

    def test_a_client_of_an_unassigned_clinic_cannot_be_opened(self):
        self.assertEqual(self.as_(self.solo).get(f'{PATIENTS}{self.patient[3].id}/').status_code, 404)
        self.assertEqual(self.as_(self.city).get(f'{PATIENTS}{self.patient[4].id}/').status_code, 404)
        self.assertEqual(self.as_(self.city).get(f'{PATIENTS}{self.patient[3].id}/').status_code, 200)

    def test_an_unassigned_clinics_diary_is_refused(self):
        self.assertEqual(self.as_(self.solo).get(DIARY, {'clinic_branch': self.c3.id}).status_code, 403)
        self.assertEqual(self.as_(self.city).get(DIARY, {'clinic_branch': self.c4.id}).status_code, 403)
        self.assertEqual(self.as_(self.city).get(DIARY, {'clinic_branch': self.c3.id}).status_code, 200)

    def test_an_unassigned_appointment_cannot_be_changed(self):
        r = self.as_(self.solo).patch(f'{DIARY}{self.appt[3].id}/', {'notes': 'x'}, format='json')
        self.assertIn(r.status_code, (403, 404), getattr(r, 'data', None))
        self.appt[3].refresh_from_db()
        self.assertNotEqual(self.appt[3].notes, 'x')

    def test_the_staff_of_an_unassigned_clinic_cannot_be_opened_or_edited(self):
        self.assertEqual(self.as_(self.solo).get(f'{USERS}{self.staff[3].id}/').status_code, 404)
        r = self.as_(self.solo).patch(f'{USERS}{self.staff[3].id}/', {'position': 'Hacked'}, format='json')
        self.assertIn(r.status_code, (403, 404))
        self.staff[3].refresh_from_db()
        self.assertNotEqual(self.staff[3].position, 'Hacked')

    def test_an_unassigned_clinic_cannot_be_opened_or_changed(self):
        self.assertEqual(self.as_(self.solo).get(f'{CLINICS}{self.c3.id}/').status_code, 404)
        r = self.as_(self.solo).patch(f'{CLINICS}{self.c3.id}/', {'phone': '+639170000000'}, format='json')
        self.assertIn(r.status_code, (403, 404))

    def test_staff_cannot_be_placed_in_an_unassigned_clinic(self):
        data = {'email': 'new@x.com', 'first_name': 'New', 'last_name': 'Staff', 'role': 'STAFF', 'roles': ['STAFF'],
                'phone': PHONE, 'clinic_branch': self.c3.id}
        r = self.as_(self.solo).post(USERS, data, format='json')
        self.assertIn(r.status_code, (400, 403), getattr(r, 'data', None))
        self.assertFalse(User.objects.filter(email='new@x.com').exists())
        ok = self.as_(self.city).post(USERS, {**data, 'clinic_branch': self.c3.id}, format='json')
        self.assertEqual(ok.status_code, 201, getattr(ok, 'data', None))


class AssignmentChangesTakeEffectTests(MultiManagerScopeBase):
    def test_adding_a_clinic_opens_it_at_the_next_request(self):
        self.assertEqual(self.numbers(self.solo, 'patients'), {2})
        r = self.as_(self.owner).patch(f'{USERS}{self.solo.id}/', {'branch_ids': [self.c2.id, self.c4.id]}, format='json')
        self.assertEqual(r.status_code, 200, getattr(r, 'data', None))
        self.assertEqual(self.numbers(self.solo, 'patients'), {2, 4})
        self.assertEqual(self.numbers(self.solo, 'diary'), {2, 4})
        self.assertEqual(self.as_(self.solo).get(f'{PATIENTS}{self.patient[4].id}/').status_code, 200)

    def test_removing_a_clinic_closes_it_at_the_next_request(self):
        r = self.as_(self.owner).patch(f'{USERS}{self.city.id}/', {'branch_ids': [self.c2.id]}, format='json')
        self.assertEqual(r.status_code, 200, getattr(r, 'data', None))
        self.assertEqual(self.numbers(self.city, 'patients'), {2})
        self.assertEqual(self.numbers(self.city, 'diary'), {2})
        self.assertEqual(self.as_(self.city).get(f'{PATIENTS}{self.patient[3].id}/').status_code, 404)
        self.assertEqual(self.as_(self.city).get(DIARY, {'clinic_branch': self.c3.id}).status_code, 403)

    def test_removing_a_clinic_from_one_manager_leaves_the_other_managers_of_it_alone(self):
        self.assertEqual(self.as_(self.owner).patch(f'{USERS}{self.city.id}/', {'branch_ids': [self.c3.id]}, format='json').status_code, 200)
        self.assertEqual(self.numbers(self.city, 'patients'), {3})
        self.assertEqual(self.numbers(self.solo, 'patients'), {2})
        self.assertEqual(self.numbers(self.national, 'patients'), {1, 2, 3, 4})

    def test_a_manager_left_with_no_clinic_sees_no_client_appointment_or_staff(self):
        r = self.as_(self.owner).patch(f'{USERS}{self.city.id}/', {'branch_ids': []}, format='json')
        self.assertEqual(r.status_code, 200, getattr(r, 'data', None))
        self.assertEqual(self.numbers(self.city, 'patients'), set())
        self.assertEqual(self.numbers(self.city, 'diary'), set())
        self.assertEqual(self.numbers(self.city, 'staff'), set())
        self.assertEqual(self.as_(self.city).get(f'{USERS}me/').data['manager_branches'], [])

    def test_an_archived_manager_no_longer_reaches_the_clinics_but_the_others_still_do(self):
        self.assertIn(self.as_(self.owner).delete(f'{USERS}{self.city.id}/').status_code, (200, 204))
        self.assertEqual(self.numbers(self.solo, 'patients'), {2})
        self.assertEqual(self.numbers(self.national, 'patients'), {1, 2, 3, 4})
        self.assertEqual(list(self.city.get_managed_branches()), [])


class NotificationsReachEveryManagerOfTheClinicTests(MultiManagerScopeBase):
    def recipients(self, clinic):
        note = SimpleNamespace(clinic_branch_id=clinic.id, practitioner_id=None)
        return set(notification_push_recipient_ids(note, self.c1))

    def test_every_manager_of_a_clinic_is_told_and_no_one_else(self):
        at_clinic_2 = self.recipients(self.c2)
        for manager in (self.solo, self.city, self.national, self.owner):
            self.assertIn(manager.id, at_clinic_2)
        at_clinic_3 = self.recipients(self.c3)
        self.assertNotIn(self.solo.id, at_clinic_3)
        self.assertIn(self.city.id, at_clinic_3)
        self.assertIn(self.national.id, at_clinic_3)
        self.assertNotIn(self.city.id, self.recipients(self.c4))
        self.assertIn(self.national.id, self.recipients(self.c4))
