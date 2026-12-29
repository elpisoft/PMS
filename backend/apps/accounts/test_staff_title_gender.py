"""
Client concern 1 (2026-12-23): a staff member's title and gender must be kept after saving.

Before the fix the staff form sent both values, but the User table had no columns for them,
so the server dropped them and the form showed its defaults (Mr / Male) on reopen.

Synthetic data only.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics.models import Clinic

USERS = '/api/users/'
PHONE = '+639171234567'


class StaffTitleGenderTests(TestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Clinic 1')
        self.other_clinic = Clinic.objects.create(name='Clinic 2')
        self.owner = self._user('owner@x.com', 'OWNER', self.clinic)
        self.outsider = self._user('outsider@y.com', 'OWNER', self.other_clinic)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def _user(self, email, role, clinic):
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=clinic, clinic_branch=clinic, role=role, phone=PHONE,
        )

    def _create(self, email='new@x.com', **extra):
        data = {'email': email, 'first_name': 'New', 'last_name': 'Staff', 'role': 'STAFF',
                'roles': ['STAFF'], 'phone': PHONE}
        data.update(extra)
        return self.client.post(USERS, data, format='json')

    def _reopen(self, user_id):
        response = self.client.get(f'{USERS}{user_id}/')
        self.assertEqual(response.status_code, 200)
        return response.data

    # ── The client's scenario: create, change the defaults, save, reopen ──────────────

    def test_title_and_gender_chosen_at_creation_survive_reopening(self):
        response = self._create(title='Miss', gender='Female')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['title'], 'Miss')
        self.assertEqual(response.data['gender'], 'Female')

        reopened = self._reopen(response.data['id'])
        self.assertEqual(reopened['title'], 'Miss')
        self.assertEqual(reopened['gender'], 'Female')

        stored = User.objects.get(pk=response.data['id'])
        self.assertEqual((stored.title, stored.gender), ('Miss', 'Female'))

    def test_title_and_gender_changed_in_edit_survive_reopening(self):
        user_id = self._create(title='Mr', gender='Male').data['id']

        response = self.client.patch(f'{USERS}{user_id}/', {'title': 'Dr', 'gender': 'Other'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

        reopened = self._reopen(user_id)
        self.assertEqual(reopened['title'], 'Dr')
        self.assertEqual(reopened['gender'], 'Other')

    def test_the_form_sends_every_option_and_each_one_is_kept(self):
        for title in ['Mr', 'Ms', 'Mrs', 'Miss', 'Dr', 'Prof', 'Assoc Prof']:
            user_id = self._create(email=f'{title.replace(" ", "")}@x.com', title=title).data['id']
            self.assertEqual(self._reopen(user_id)['title'], title)
        for index, gender in enumerate(['Male', 'Female', 'Other', 'Prefer not to say']):
            user_id = self._create(email=f'g{index}@x.com', gender=gender).data['id']
            self.assertEqual(self._reopen(user_id)['gender'], gender)

    # ── Nothing is invented and nothing is lost by unrelated edits ────────────────────

    def test_an_unrelated_edit_keeps_title_and_gender(self):
        user_id = self._create(title='Miss', gender='Female').data['id']

        response = self.client.patch(f'{USERS}{user_id}/', {'phone': '+639171234999'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

        reopened = self._reopen(user_id)
        self.assertEqual((reopened['title'], reopened['gender']), ('Miss', 'Female'))

    def test_nothing_chosen_stays_blank_instead_of_showing_mr_and_male(self):
        user_id = self._create().data['id']
        reopened = self._reopen(user_id)
        self.assertEqual(reopened['title'], '')
        self.assertEqual(reopened['gender'], '')

    def test_a_value_can_be_cleared_again(self):
        user_id = self._create(title='Miss', gender='Female').data['id']

        response = self.client.patch(f'{USERS}{user_id}/', {'title': '', 'gender': ''}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

        reopened = self._reopen(user_id)
        self.assertEqual((reopened['title'], reopened['gender']), ('', ''))

    # ── Values that are not on the form's lists are refused, not silently dropped ─────

    def test_an_unknown_title_is_refused_on_create_and_edit(self):
        response = self._create(title='Lord')
        self.assertEqual(response.status_code, 400)
        self.assertIn('title', response.data)

        user_id = self._create(email='ok@x.com').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'title': 'Lord'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('title', response.data)

    def test_an_unknown_gender_is_refused_on_create_and_edit(self):
        response = self._create(gender='Robot')
        self.assertEqual(response.status_code, 400)
        self.assertIn('gender', response.data)

        user_id = self._create(email='ok@x.com').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'gender': 'Robot'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('gender', response.data)

    # ── Clinic isolation is unchanged ─────────────────────────────────────────────────

    def test_another_clinics_owner_cannot_change_title_or_gender(self):
        user_id = self._create(title='Miss', gender='Female').data['id']

        self.client.force_authenticate(self.outsider)
        response = self.client.patch(f'{USERS}{user_id}/', {'title': 'Dr', 'gender': 'Male'}, format='json')
        self.assertEqual(response.status_code, 404)

        stored = User.objects.get(pk=user_id)
        self.assertEqual((stored.title, stored.gender), ('Miss', 'Female'))
