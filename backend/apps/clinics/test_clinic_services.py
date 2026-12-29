"""
Manage > Clinical > Clinic Services, and the service list the appointment screens read (2026-12-29).

A clinic created its services and the new-appointment window still said "No services configured". The list behind
both screens is ``GET /api/clinic-services/``. These tests hold what it must return:

- every service of the clinic, not only the first page of 20 (the screens never asked for a second page);
- the same answer whatever another screen asked for a moment earlier: the five-minute cache used to keep one answer per
  clinic and hand it to every caller, so a list filtered to active services (the invoice screen) could be served to the
  Manage page, and the reverse;
- a change made on the Manage page at once (create, edit, switch off, remove);
- a removed service's name free again: removing keeps the row (old appointments point at it), and the database used to
  refuse a new service with the same name with a server error.

Who may see the list is unchanged: every signed-in user of the clinic, and nobody from another clinic.
"""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics.models import Clinic
from apps.clinics.services.models import Service

SERVICES = '/api/clinic-services/'
PHONE = '+639171234567'


def rows(response):
    """The list a screen shows, whether or not the endpoint wraps it in a page."""
    data = response.data
    return data['results'] if isinstance(data, dict) and 'results' in data else data


def names(response):
    return [row['name'] for row in rows(response)]


class ServicesTestBase(TestCase):
    """Clinic A (a main clinic and a branch) and Clinic B, a different customer."""

    def setUp(self):
        cache.clear()
        self.main = Clinic.objects.create(name='Clinic A')
        self.branch = Clinic.objects.create(name='Clinic A Branch', parent_clinic=self.main, is_main_branch=False)
        self.other = Clinic.objects.create(name='Clinic B')

        self.owner = self.make_user('owner@a.com', 'OWNER')
        # Staff are saved under the main clinic with their own branch in clinic_branch (UserViewSet.create).
        self.front_desk = self.make_user('desk@a.com', 'STAFF', branch=self.branch)
        self.owner_b = self.make_user('owner@b.com', 'OWNER', clinic=self.other)

    def make_user(self, email, role, clinic=None, branch=None):
        clinic = clinic or self.main
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=clinic, clinic_branch=branch or clinic, role=role, roles=[role], phone=PHONE,
        )

    def api(self, user=None):
        client = APIClient()
        client.force_authenticate(user or self.owner)
        return client

    def service(self, name, clinic=None, **extra):
        """A service as the database holds it."""
        data = {'discipline': 'PHYSICAL_THERAPY', 'duration_minutes': 30, 'price': '1500'}
        data.update(extra)
        return Service.objects.create(clinic=clinic or self.main, name=name, **data)

    def payload(self, **extra):
        data = {'name': 'Initial Consultation', 'discipline': 'PHYSICAL_THERAPY', 'duration_minutes': 60,
                'price': '1500.00', 'color_hex': '#0D9488', 'description': 'First visit', 'is_active': True,
                'show_in_portal': True}
        data.update(extra)
        return data

    def create(self, user=None, **extra):
        return self.api(user).post(SERVICES, self.payload(**extra), format='json')

    def listed(self, user=None, **params):
        response = self.api(user).get(SERVICES, params)
        self.assertEqual(response.status_code, 200, response.data)
        return names(response)


class CreatingAServiceTests(ServicesTestBase):
    """The Manage form's fields arrive and come back as they were typed."""

    def test_every_field_of_the_form_is_saved(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        saved = Service.objects.get(pk=response.data['id'])
        self.assertEqual(
            (saved.clinic_id, saved.name, saved.discipline, saved.duration_minutes, str(saved.price), saved.color_hex,
             saved.description, saved.is_active, saved.show_in_portal),
            (self.main.id, 'Initial Consultation', 'PHYSICAL_THERAPY', 60, '1500.00', '#0D9488', 'First visit', True,
             True),
        )
        self.assertEqual(response.data['discipline_label'], 'Physical Therapy')

    def test_a_new_service_is_listed_for_the_appointment_screens_at_once(self):
        self.assertEqual(self.listed(), [])                         # fills the five-minute cache with an empty list
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.listed(), ['Initial Consultation'])

    def test_a_service_made_before_any_practitioner_exists_is_listed(self):
        # The client's case: the services were set up before anyone was added as a practitioner.
        self.create()
        self.assertEqual(self.listed(), ['Initial Consultation'])

    def test_front_desk_of_a_branch_sees_the_clinics_services(self):
        self.create()
        self.assertEqual(self.listed(self.front_desk), ['Initial Consultation'])

    def test_another_clinic_never_sees_them(self):
        self.create()
        self.assertEqual(self.listed(self.owner_b), [])

    def test_the_name_must_be_new_to_the_clinic(self):
        self.create()
        response = self.create()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['name'], ['A service with this name already exists in your clinic.'])

    def test_capitals_do_not_make_a_name_new(self):
        self.create()
        self.assertEqual(self.create(name='INITIAL consultation').status_code, 400)

    def test_another_clinic_may_use_the_same_name(self):
        self.create()
        self.assertEqual(self.create(user=self.owner_b).status_code, 201)


class RemovedServiceNameTests(ServicesTestBase):
    """Removing a service keeps its row, because appointments already made point at it."""

    def test_a_removed_services_name_can_be_used_for_a_new_service(self):
        first = self.create()
        self.assertEqual(self.api().delete(f"{SERVICES}{first.data['id']}/").status_code, 204)
        again = self.create()
        self.assertEqual(again.status_code, 201, again.data)
        self.assertNotEqual(again.data['id'], first.data['id'])
        self.assertEqual(self.listed(), ['Initial Consultation'])

    def test_the_removed_row_is_kept_and_stays_removed(self):
        first = self.create()
        self.api().delete(f"{SERVICES}{first.data['id']}/")
        self.create()
        removed = Service.objects.get(pk=first.data['id'])
        self.assertTrue(removed.is_deleted)
        self.assertFalse(removed.is_active)

    def test_a_service_can_be_renamed_to_a_removed_services_name(self):
        first = self.create()
        self.api().delete(f"{SERVICES}{first.data['id']}/")
        other = self.create(name='Follow-up')
        response = self.api().patch(f"{SERVICES}{other.data['id']}/", {'name': 'Initial Consultation'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_two_live_services_still_cannot_share_a_name_in_the_database(self):
        from django.db import IntegrityError, transaction
        self.service('Initial Consultation')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.service('Initial Consultation')


class WholeListTests(ServicesTestBase):
    """The screens read the list once and never ask for a second page."""

    def test_every_service_is_listed_not_only_the_first_twenty(self):
        for number in range(1, 26):
            self.service(f'Service {number:02d}')
        listed = self.listed()
        self.assertEqual(len(listed), 25)
        self.assertEqual(listed[0], 'Service 01')
        self.assertEqual(listed[-1], 'Service 25')

    def test_the_list_is_a_plain_list(self):
        self.service('Initial Consultation')
        response = self.api().get(SERVICES)
        self.assertIsInstance(response.data, list)


class CachedListTests(ServicesTestBase):
    """One clinic's answer is cached for five minutes; it must never be handed to a caller that asked for something else."""

    def setUp(self):
        super().setUp()
        self.service('Active Service')
        self.service('Switched Off', is_active=False)
        self.service('Dental Cleaning', discipline='DENTISTRY')

    def test_a_list_of_active_services_does_not_change_the_full_list(self):
        # The invoice screen asks for active services only; the Manage page then asked for every service and was handed
        # the active ones, so a switched-off service vanished from the page that switches it back on.
        self.assertEqual(self.listed(is_active='true'), ['Active Service', 'Dental Cleaning'])
        self.assertEqual(self.listed(), ['Active Service', 'Dental Cleaning', 'Switched Off'])

    def test_the_full_list_does_not_change_a_list_of_active_services(self):
        self.assertEqual(self.listed(), ['Active Service', 'Dental Cleaning', 'Switched Off'])
        self.assertEqual(self.listed(is_active='true'), ['Active Service', 'Dental Cleaning'])

    def test_a_search_or_a_discipline_is_answered_for_itself(self):
        self.listed()
        self.assertEqual(self.listed(search='dental'), ['Dental Cleaning'])
        self.assertEqual(self.listed(discipline='DENTISTRY'), ['Dental Cleaning'])

    def test_the_invoice_screens_request_still_works(self):
        # billing.api.ts: GET /clinic-services/?is_active=true&page_size=100
        self.assertEqual(self.listed(is_active='true', page_size=100), ['Active Service', 'Dental Cleaning'])

    def test_switching_a_service_off_shows_at_once(self):
        self.listed()
        active = Service.objects.get(name='Active Service')
        self.assertEqual(self.api().patch(f'{SERVICES}{active.pk}/toggle_active/', {}, format='json').status_code, 200)
        self.assertEqual(self.listed(is_active='true'), ['Dental Cleaning'])
        self.assertEqual(self.listed(), ['Active Service', 'Dental Cleaning', 'Switched Off'])
        self.assertFalse(next(r for r in rows(self.api().get(SERVICES)) if r['name'] == 'Active Service')['is_active'])

    def test_an_edit_shows_at_once(self):
        self.listed()
        active = Service.objects.get(name='Active Service')
        self.api().patch(f'{SERVICES}{active.pk}/', {'price': '2500.00'}, format='json')
        row = next(r for r in rows(self.api().get(SERVICES)) if r['name'] == 'Active Service')
        self.assertEqual(row['price'], '2500.00')

    def test_a_removal_shows_at_once(self):
        self.listed()
        active = Service.objects.get(name='Active Service')
        self.api().delete(f'{SERVICES}{active.pk}/')
        self.assertEqual(self.listed(), ['Dental Cleaning', 'Switched Off'])

    def test_the_cache_is_kept_per_clinic(self):
        self.listed()
        self.service('Theirs', clinic=self.other)
        self.assertEqual(self.listed(self.owner_b), ['Theirs'])
        self.assertEqual(self.listed(), ['Active Service', 'Dental Cleaning', 'Switched Off'])

    def test_the_plain_list_is_still_served_from_the_cache(self):
        self.listed()
        with self.assertNumQueries(0):
            # The user is already loaded by force_authenticate, so a cached answer reads nothing from the database.
            response = self.api().get(SERVICES)
        self.assertEqual(response.status_code, 200)
