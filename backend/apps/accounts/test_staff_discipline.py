"""
Client concern 4 (2026-12-24): a staff member's discipline must be kept as it was chosen, or stay blank.

Reported by the client:
  - a Medical Receptionist with no discipline selected showed "Occupational Therapy";
  - a Physiotherapist with Physiotherapy selected showed "Occupational Therapy" (not on every screen).

Causes found in the code (none of them visible in the browser):
  - the staff form held a hidden default of Occupational Therapy and sent it for every role, so a receptionist was
    saved with it, and a practitioner whose discipline was left alone was saved with it too;
  - the server replaced a blank practitioner discipline with Occupational Therapy whenever it read one, created one,
    updated one or added the role, and the database column itself defaulted to it;
  - the online booking page read the discipline copy on the User row, while the Diary and the staff form read the
    copy on the Practitioner row, and only some write paths kept the two equal.

A discipline belongs to practitioners. The system never invents one: it keeps what was chosen, or leaves it blank.
A new practitioner must have one, because the Appointment and booking screens match services to it.

Synthetic data only.
"""
import itertools

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics.models import Clinic, ClinicDiscipline, Practitioner
from apps.patients.models import PortalLink
from apps.subscriptions.models import Subscription

USERS = '/api/users/'
OT = 'OCCUPATIONAL_THERAPY'
PT = 'PHYSICAL_THERAPY'
CUSTOM = 'PHYSIOTHERAPY'   # what the form's "Create Discipline..." makes of the name "Physiotherapy"
PHONE = '+639171234567'
NOT_SENT = object()


class DisciplineTestBase(TestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Clinic 1')
        # The clinic's own discipline used in these tests. Since client concern 6 it lives in the clinic's list on the
        # server, and the staff form may only save a discipline that is in that list.
        ClinicDiscipline.objects.create(clinic=self.clinic, code=CUSTOM, label='Physiotherapy')
        self.owner = self.make_user('owner@x.com', 'OWNER')
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.counter = itertools.count(1)

    def make_user(self, email, role, **extra):
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=self.clinic, clinic_branch=self.clinic, role=role, roles=[role], phone=PHONE, **extra,
        )

    def make_practitioner(self, email='dr@x.com', discipline='', user_discipline=''):
        """A practitioner as the database holds them: discipline on the profile, and the copy on the user row."""
        user = self.make_user(email, 'PRACTITIONER', discipline=user_discipline)
        profile = Practitioner.objects.create(user=user, clinic=self.clinic, discipline=discipline)
        return user, profile

    def form(self, roles, discipline=NOT_SENT, **extra):
        """What the staff form posts. `discipline` is left out unless given, like a form that has no such field."""
        n = next(self.counter)
        data = {
            'email': f'new{n}@x.com', 'first_name': 'New', 'last_name': f'Person{n}', 'phone': PHONE,
            'role': roles[0], 'roles': roles, 'position': '', 'clinic_branch': self.clinic.id,
        }
        if discipline is not NOT_SENT:
            data['discipline'] = discipline
        data.update(extra)
        return data

    def create(self, roles, discipline=NOT_SENT, **extra):
        return self.client.post(USERS, self.form(roles, discipline, **extra), format='json')

    def edit(self, user_id, **data):
        return self.client.patch(f'{USERS}{user_id}/', data, format='json')

    def reopened(self, user_id):
        response = self.client.get(f'{USERS}{user_id}/')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def listed(self, user_id):
        response = self.client.get(USERS)
        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data['results'] if isinstance(response.data, dict) and 'results' in response.data else response.data
        return next(row for row in rows if row['id'] == user_id)

    def shown_everywhere(self, user_id):
        """The discipline the staff screens show for this person: the form's data and the table's row."""
        return {'reopened': self.reopened(user_id).get('discipline'), 'listed': self.listed(user_id).get('discipline')}


class ReceptionistTests(DisciplineTestBase):
    """Client example 1: a Medical Receptionist with no discipline selected showed Occupational Therapy."""

    def test_a_receptionist_saved_with_the_old_hidden_default_has_no_discipline(self):
        # The form used to send this for every role, whether or not its Discipline field was shown.
        response = self.create(['STAFF'], OT)
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']

        self.assertEqual(User.objects.get(pk=user_id).discipline, '', 'the hidden default was stored')
        self.assertEqual(response.data['discipline'], '')
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': '', 'listed': ''})

    def test_a_receptionist_created_without_a_discipline_has_none(self):
        response = self.create(['STAFF'])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.shown_everywhere(response.data['id']), {'reopened': '', 'listed': ''})

    def test_editing_a_receptionist_does_not_give_them_a_discipline(self):
        user_id = self.create(['STAFF']).data['id']

        response = self.edit(user_id, first_name='Rhea', discipline=OT)
        self.assertEqual(response.status_code, 200, response.data)

        self.assertEqual(User.objects.get(pk=user_id).discipline, '')
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': '', 'listed': ''})

    def test_a_form_that_sends_a_blank_discipline_for_a_receptionist_is_fine(self):
        # What the corrected form sends for anyone who is not a practitioner.
        response = self.create(['STAFF'], '')
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']
        self.assertEqual(self.edit(user_id, discipline='').status_code, 200)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': '', 'listed': ''})

    def test_an_old_stored_default_on_someone_who_is_not_a_practitioner_is_not_shown(self):
        # Accounts created before the fix already hold the hidden default. The screens must not show it.
        staff = self.make_user('rhea@x.com', 'STAFF', discipline=OT)
        manager = self.make_user('finance@x.com', 'FINANCE', discipline=OT)
        for person in (staff, manager, self.owner):
            User.objects.filter(pk=person.pk).update(discipline=OT)

        for person in (staff, manager, self.owner):
            self.assertEqual(self.shown_everywhere(person.pk), {'reopened': '', 'listed': ''}, person.email)


class PractitionerKeepsTheirDisciplineTests(DisciplineTestBase):
    """Client example 2: the discipline that was selected must be the one that is kept and shown."""

    def test_a_built_in_discipline_is_kept(self):
        response = self.create(['PRACTITIONER'], PT)
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']

        self.assertEqual(Practitioner.objects.get(user_id=user_id).discipline, PT)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': PT, 'listed': PT})

    def test_a_custom_discipline_is_kept(self):
        response = self.create(['PRACTITIONER'], CUSTOM)
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']

        self.assertEqual(Practitioner.objects.get(user_id=user_id).discipline, CUSTOM)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': CUSTOM, 'listed': CUSTOM})

    def test_a_practitioner_who_really_is_occupational_therapy_keeps_it(self):
        user_id = self.create(['PRACTITIONER'], OT).data['id']
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': OT, 'listed': OT})

    def test_changing_the_discipline_is_saved_on_both_copies(self):
        user_id = self.create(['PRACTITIONER'], PT).data['id']

        response = self.edit(user_id, discipline='OSTEOPATHY')
        self.assertEqual(response.status_code, 200, response.data)

        self.assertEqual(Practitioner.objects.get(user_id=user_id).discipline, 'OSTEOPATHY')
        self.assertEqual(User.objects.get(pk=user_id).discipline, 'OSTEOPATHY')
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': 'OSTEOPATHY', 'listed': 'OSTEOPATHY'})

    def test_an_edit_that_does_not_mention_the_discipline_leaves_it_alone(self):
        user_id = self.create(['PRACTITIONER'], CUSTOM).data['id']
        self.assertEqual(self.edit(user_id, position='Senior').status_code, 200)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': CUSTOM, 'listed': CUSTOM})

    def test_a_blank_in_an_edit_does_not_erase_the_saved_discipline(self):
        user_id = self.create(['PRACTITIONER'], PT).data['id']
        self.assertEqual(self.edit(user_id, discipline='').status_code, 200)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': PT, 'listed': PT})


class NothingIsInventedTests(DisciplineTestBase):
    """A blank discipline stays blank. It used to come back as Occupational Therapy from every path."""

    def test_a_practitioner_with_no_discipline_is_shown_with_none(self):
        user, _ = self.make_practitioner(discipline='')
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': '', 'listed': ''})

    def test_a_practitioner_whose_profile_is_missing_is_shown_with_none(self):
        user = self.make_user('noprofile@x.com', 'PRACTITIONER')
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': '', 'listed': ''})

    def test_editing_a_practitioner_with_no_discipline_does_not_make_it_occupational_therapy(self):
        user, profile = self.make_practitioner(discipline='')

        self.assertEqual(self.edit(user.pk, discipline='', position='Senior').status_code, 200)

        profile.refresh_from_db()
        self.assertEqual(profile.discipline, '')
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': '', 'listed': ''})

    def test_the_database_has_no_default_discipline_for_a_practitioner(self):
        # A default here is a trap for every new code path, and for the Django admin's add form.
        user = self.make_user('plain@x.com', 'PRACTITIONER')
        self.assertEqual(Practitioner.objects.create(user=user, clinic=self.clinic).discipline, '')

    def test_giving_someone_the_practitioner_role_from_the_roles_endpoint_does_not_invent_one(self):
        user = self.make_user('later@x.com', 'STAFF')

        response = self.client.put(f'{USERS}{user.pk}/roles/', {'roles': ['PRACTITIONER']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

        self.assertEqual(Practitioner.objects.get(user=user).discipline, '')
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': '', 'listed': ''})


class ANewPractitionerNeedsADisciplineTests(DisciplineTestBase):
    """The Appointment and booking screens match services to the discipline, so a new practitioner must have one."""

    def test_a_new_practitioner_without_a_discipline_is_refused_and_nothing_is_created(self):
        response = self.create(['PRACTITIONER'])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('discipline', response.data)
        self.assertFalse(User.objects.filter(email__startswith='new').exists())

    def test_a_blank_discipline_for_a_new_practitioner_is_refused(self):
        response = self.create(['PRACTITIONER'], '   ')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('discipline', response.data)
        self.assertFalse(User.objects.filter(email__startswith='new').exists())

    def test_an_owner_who_is_also_a_practitioner_needs_one_too(self):
        response = self.create(['OWNER', 'PRACTITIONER'])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('discipline', response.data)

    def test_adding_the_practitioner_role_needs_a_discipline(self):
        user = self.make_user('rhea@x.com', 'STAFF')

        refused = self.edit(user.pk, roles=['PRACTITIONER'])
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn('discipline', refused.data)
        self.assertFalse(Practitioner.objects.filter(user=user).exists())

        accepted = self.edit(user.pk, roles=['PRACTITIONER'], discipline=CUSTOM)
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(Practitioner.objects.get(user=user).discipline, CUSTOM)
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': CUSTOM, 'listed': CUSTOM})

    def test_a_very_long_discipline_is_refused_with_a_message_not_a_server_error(self):
        # The discipline column holds 50 characters; a long custom name used to fail with HTTP 500.
        response = self.create(['PRACTITIONER'], 'A' * 51)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('discipline', response.data)

    def test_a_clinic_at_its_clinician_limit_hears_about_the_limit_before_the_discipline(self):
        # Creating and editing use the same order: the plan's seat limit first, then the discipline. A clinic with
        # no free seat is told to upgrade whether or not the form sent a discipline.
        subscription, _ = Subscription.objects.get_or_create(clinic=self.clinic)
        subscription.clinician_limit = 1
        subscription.save()
        self.make_practitioner('first@x.com', discipline=PT)

        for discipline in (NOT_SENT, PT):
            with self.subTest(discipline='not sent' if discipline is NOT_SENT else discipline):
                response = self.create(['PRACTITIONER'], discipline)
                self.assertEqual(response.status_code, 403, response.data)
                self.assertEqual(response.data['error'], 'CLINICIAN_LIMIT_REACHED')
        self.assertFalse(User.objects.filter(email__startswith='new').exists())

    def test_a_clinic_with_a_free_seat_is_told_the_discipline_is_missing(self):
        subscription, _ = Subscription.objects.get_or_create(clinic=self.clinic)
        subscription.clinician_limit = 2
        subscription.save()
        self.make_practitioner('first@x.com', discipline=PT)   # 1 of 2 seats used

        refused = self.create(['PRACTITIONER'])
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn('discipline', refused.data)
        self.assertFalse(User.objects.filter(email__startswith='new').exists())

        accepted = self.create(['PRACTITIONER'], PT)
        self.assertEqual(accepted.status_code, 201, accepted.data)


class ARemovedPractitionerComingBackTests(DisciplineTestBase):
    """Someone who stops being a practitioner and later becomes one again keeps what they had unless they choose anew."""

    def remove_the_practitioner_role(self, user_id):
        response = self.edit(user_id, roles=['STAFF'], confirm_practitioner_removal=True)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(Practitioner.objects.get(user_id=user_id).is_deleted)

    def former_practitioner(self, discipline):
        user, _ = self.make_practitioner('former@x.com', discipline=discipline, user_discipline=discipline)
        self.remove_the_practitioner_role(user.pk)
        return user.pk

    def test_nobody_shows_a_discipline_after_they_stop_being_a_practitioner(self):
        user_id = self.former_practitioner(PT)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': '', 'listed': ''})

    def test_coming_back_without_choosing_one_keeps_the_discipline_they_had(self):
        user_id = self.former_practitioner(PT)

        response = self.edit(user_id, roles=['PRACTITIONER'])
        self.assertEqual(response.status_code, 200, response.data)

        profile = Practitioner.objects.get(user_id=user_id)
        self.assertFalse(profile.is_deleted)
        self.assertEqual(profile.discipline, PT)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': PT, 'listed': PT})

    def test_coming_back_with_a_new_choice_uses_the_new_choice(self):
        user_id = self.former_practitioner(PT)

        response = self.edit(user_id, roles=['PRACTITIONER'], discipline='OSTEOPATHY')
        self.assertEqual(response.status_code, 200, response.data)

        self.assertEqual(Practitioner.objects.get(user_id=user_id).discipline, 'OSTEOPATHY')
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': 'OSTEOPATHY', 'listed': 'OSTEOPATHY'})

    def test_coming_back_with_nothing_saved_and_nothing_chosen_is_refused(self):
        user_id = self.former_practitioner('')

        response = self.edit(user_id, roles=['PRACTITIONER'])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('discipline', response.data)
        self.assertTrue(Practitioner.objects.get(user_id=user_id).is_deleted)   # nothing was restored


class ReadingAnExistingPersonByEmailTests(DisciplineTestBase):
    """The staff form looks a person up by email to add them to another clinic."""

    def lookup(self, email):
        response = self.client.get(f'{USERS}lookup/', {'email': email})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_a_practitioner_is_found_with_their_own_discipline(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=CUSTOM)
        self.assertEqual(self.lookup(user.email)['user']['discipline'], CUSTOM)

    def test_a_practitioner_with_none_is_found_with_none(self):
        user, _ = self.make_practitioner('dr@x.com', discipline='')
        self.assertEqual(self.lookup(user.email)['user']['discipline'], '')

    def test_someone_who_is_not_a_practitioner_is_found_with_none(self):
        user = self.make_user('rhea@x.com', 'STAFF', discipline=OT)
        self.assertEqual(self.lookup(user.email)['user']['discipline'], '')


class OneSourceOfTruthTests(DisciplineTestBase):
    """The discipline lives on the practitioner. Every screen must show that one, including online booking."""

    def portal_entry(self, profile):
        link, _ = PortalLink.get_or_create_for_clinic(self.clinic)
        response = APIClient().get(f'/api/public/portal/{link.token}/')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        return next(p for p in response.data['practitioners'] if p['id'] == profile.id)

    def test_online_booking_shows_the_practitioners_own_discipline_even_when_the_user_copy_differs(self):
        # How a practitioner created before the discipline column existed (or by the roles endpoint) is held.
        _, profile = self.make_practitioner(discipline=PT, user_discipline='')
        self.assertEqual(self.portal_entry(profile)['discipline'], PT)

    def test_online_booking_does_not_show_a_stale_user_copy(self):
        _, profile = self.make_practitioner(discipline=CUSTOM, user_discipline=OT)
        self.assertEqual(self.portal_entry(profile)['discipline'], CUSTOM)

    def test_online_booking_treats_a_blank_discipline_as_none(self):
        _, profile = self.make_practitioner(discipline='', user_discipline=OT)
        self.assertIsNone(self.portal_entry(profile)['discipline'])
