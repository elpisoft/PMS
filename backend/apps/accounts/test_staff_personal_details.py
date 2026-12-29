"""
Client concern 5 (2026-12-23): a staff member's date of birth, middle name, nickname and address
must be kept after saving.

Before the fix the staff form sent all four, but the User table had no columns for them, so the
server dropped them and the form showed blanks (mm/dd/yyyy) on reopen. Same cause as concern 1.

Synthetic data only.
"""
from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics.models import Clinic

USERS = '/api/users/'
PHONE = '+639171234567'


class StaffPersonalDetailsTests(TestCase):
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

    def _as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def _form(self, **extra):
        """What the staff form posts for a new Frontdesk account (every field, as the browser sends it)."""
        data = {
            'email': 'new@x.com', 'first_name': 'New', 'last_name': 'Staff',
            'middle_name': '', 'nickname': '', 'title': '', 'gender': '',
            'position': '', 'phone': PHONE, 'address': '', 'date_of_birth': '',
            'role': 'STAFF', 'roles': ['STAFF'],
        }
        data.update(extra)
        return data

    def _create(self, **extra):
        return self.client.post(USERS, self._form(**extra), format='json')

    def _reopen(self, user_id, client=None):
        response = (client or self.client).get(f'{USERS}{user_id}/')
        self.assertEqual(response.status_code, 200)
        return response.data

    # ── The client's scenario: set a date of birth, save, reopen ──────────────────────

    def test_date_of_birth_set_in_edit_survives_reopening(self):
        user_id = self._create().data['id']

        response = self.client.patch(f'{USERS}{user_id}/', self._form(date_of_birth='1990-12-12'), format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['date_of_birth'], '1990-12-12')

        self.assertEqual(self._reopen(user_id)['date_of_birth'], '1990-12-12')
        self.assertEqual(User.objects.get(pk=user_id).date_of_birth, date(1990, 12, 12))

    def test_every_personal_detail_chosen_at_creation_survives_reopening(self):
        response = self._create(
            middle_name='Reyes', nickname='Mia', date_of_birth='1985-03-07',
            address='12 Mabini St, Quezon City, Metro Manila, 1100', title='Dr', gender='Female',
            position='Senior Receptionist',
        )
        self.assertEqual(response.status_code, 201, response.data)

        reopened = self._reopen(response.data['id'])
        self.assertEqual(reopened['middle_name'], 'Reyes')
        self.assertEqual(reopened['nickname'], 'Mia')
        self.assertEqual(reopened['date_of_birth'], '1985-03-07')
        self.assertEqual(reopened['address'], '12 Mabini St, Quezon City, Metro Manila, 1100')
        self.assertEqual(reopened['title'], 'Dr')
        self.assertEqual(reopened['gender'], 'Female')
        self.assertEqual(reopened['position'], 'Senior Receptionist')
        self.assertEqual(reopened['phone'], PHONE)

    def test_every_personal_detail_changed_in_edit_survives_reopening(self):
        user_id = self._create(middle_name='Old', nickname='Old', date_of_birth='1980-01-01', address='Old').data['id']

        response = self.client.patch(
            f'{USERS}{user_id}/',
            self._form(middle_name='Santos', nickname='Ana', date_of_birth='1992-06-30', address='5 Rizal Ave, Manila',
                       first_name='Maria', last_name='Cruz'),
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        reopened = self._reopen(user_id)
        self.assertEqual(reopened['first_name'], 'Maria')
        self.assertEqual(reopened['last_name'], 'Cruz')
        self.assertEqual(reopened['middle_name'], 'Santos')
        self.assertEqual(reopened['nickname'], 'Ana')
        self.assertEqual(reopened['date_of_birth'], '1992-06-30')
        self.assertEqual(reopened['address'], '5 Rizal Ave, Manila')

    # ── Other roles go through the same create and edit code ──────────────────────────

    def test_personal_details_are_kept_for_a_practitioner_and_a_branch_manager(self):
        details = dict(middle_name='Reyes', nickname='Doc', date_of_birth='1980-02-29',
                       address='1 Rizal St, Iloilo', title='Dr', gender='Male')
        practitioner = self._create(email='doc@x.com', role='PRACTITIONER', roles=['PRACTITIONER'],
                                    discipline='PHYSICAL_THERAPY', clinic_branch=self.clinic.id, **details)
        self.assertEqual(practitioner.status_code, 201, practitioner.data)
        manager = self._create(email='bm@x.com', role='BRANCH_MANAGER', roles=['BRANCH_MANAGER'],
                               clinic_branch=self.clinic.id, branch_ids=[self.clinic.id], **details)
        self.assertEqual(manager.status_code, 201, manager.data)

        for response in (practitioner, manager):
            reopened = self._reopen(response.data['id'])
            for field, value in details.items():
                self.assertEqual(reopened[field], value, f"{reopened['email']}: {field}")

        edited = self.client.patch(
            f"{USERS}{practitioner.data['id']}/",
            {'date_of_birth': '1981-03-01', 'middle_name': 'Santos', 'address': '2 Rizal St, Iloilo'}, format='json',
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        reopened = self._reopen(practitioner.data['id'])
        self.assertEqual((reopened['date_of_birth'], reopened['middle_name'], reopened['address']),
                         ('1981-03-01', 'Santos', '2 Rizal St, Iloilo'))
        self.assertEqual(reopened['discipline'], 'PHYSICAL_THERAPY')  # the edit did not disturb other fields

    # ── An empty date input posts '' ──────────────────────────────────────────────────

    def test_an_empty_date_of_birth_is_accepted_and_stored_as_no_date(self):
        response = self._create(date_of_birth='')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(User.objects.get(pk=response.data['id']).date_of_birth)
        self.assertIsNone(self._reopen(response.data['id'])['date_of_birth'])

    def test_date_of_birth_can_be_cleared_again(self):
        user_id = self._create(date_of_birth='1990-12-12').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'date_of_birth': ''}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(self._reopen(user_id)['date_of_birth'])

    # ── An edit that does not touch these fields must not wipe them ───────────────────

    def test_an_unrelated_edit_keeps_the_personal_details(self):
        user_id = self._create(middle_name='Reyes', nickname='Mia', date_of_birth='1985-03-07', address='12 Mabini St').data['id']

        response = self.client.patch(f'{USERS}{user_id}/', {'position': 'Office Manager'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

        reopened = self._reopen(user_id)
        self.assertEqual(reopened['position'], 'Office Manager')
        self.assertEqual(reopened['middle_name'], 'Reyes')
        self.assertEqual(reopened['nickname'], 'Mia')
        self.assertEqual(reopened['date_of_birth'], '1985-03-07')
        self.assertEqual(reopened['address'], '12 Mabini St')

    def test_the_form_can_clear_text_details(self):
        user_id = self._create(middle_name='Reyes', nickname='Mia', address='12 Mabini St').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'middle_name': '', 'nickname': '', 'address': ''}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        reopened = self._reopen(user_id)
        self.assertEqual((reopened['middle_name'], reopened['nickname'], reopened['address']), ('', '', ''))

    # ── Bad values are refused, not dropped ───────────────────────────────────────────

    def test_a_future_date_of_birth_is_refused(self):
        tomorrow = (date.today() + timedelta(days=2)).isoformat()
        self.assertEqual(self._create(date_of_birth=tomorrow).status_code, 400)
        user_id = self._create(email='ok@x.com').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'date_of_birth': tomorrow}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('date_of_birth', response.data)
        self.assertIsNone(User.objects.get(pk=user_id).date_of_birth)

    def test_a_date_of_birth_that_is_not_a_date_is_refused(self):
        self.assertEqual(self._create(date_of_birth='not-a-date').status_code, 400)
        self.assertEqual(self._create(date_of_birth='1850-01-01').status_code, 400)

    # ── The rules the staff form now mirrors (2026-12-25): same line, same words, same key ────────────
    # The form (`dateOfBirthError`, `PERSONAL_FIELD_MAX_LENGTH` in staffPersonal.helpers.ts) catches a wrong date or
    # an over-long entry before anything is sent, and shows the server's own reason beside the field if it is refused
    # anyway. These tests keep the two sides in step.

    def test_a_two_digit_year_typed_in_the_browser_is_refused_with_a_reason_under_the_date_key(self):
        # Typing 12/12/90 into the browser's date control gives the year 0090.
        response = self._create(date_of_birth='0090-12-12')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(response.data), ['date_of_birth'])
        self.assertEqual(str(response.data['date_of_birth'][0]), 'Enter a valid date of birth.')
        self.assertFalse(User.objects.filter(email='new@x.com').exists())

    def test_the_first_day_of_1900_is_accepted_and_the_last_day_of_1899_is_not(self):
        accepted = self._create(email='a@x.com', date_of_birth='1900-01-01')
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertEqual(self._reopen(accepted.data['id'])['date_of_birth'], '1900-01-01')

        refused = self._create(email='b@x.com', date_of_birth='1899-12-31')
        self.assertEqual(refused.status_code, 400)
        self.assertIn('date_of_birth', refused.data)

    def test_a_refused_date_in_an_edit_leaves_the_saved_date_alone(self):
        user_id = self._create(date_of_birth='1990-12-12').data['id']
        response = self.client.patch(f'{USERS}{user_id}/', {'date_of_birth': '0090-12-12'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('date_of_birth', response.data)
        self.assertEqual(self._reopen(user_id)['date_of_birth'], '1990-12-12')

    def test_the_text_fields_hold_exactly_what_the_form_lets_a_person_type(self):
        # The form stops typing at 100 characters (middle name, nickname) and 500 (address); all of it is saved.
        longest = dict(middle_name='M' * 100, nickname='N' * 100, address='A' * 500)
        response = self._create(**longest)
        self.assertEqual(response.status_code, 201, response.data)
        reopened = self._reopen(response.data['id'])
        self.assertEqual({key: len(reopened[key]) for key in longest}, {'middle_name': 100, 'nickname': 100, 'address': 500})

        # One more than the form allows is refused, naming the field.
        for number, (field, size) in enumerate([('middle_name', 101), ('nickname', 101), ('address', 501)]):
            refused = self._create(email=f'long{number}@x.com', **{field: 'X' * size})
            self.assertEqual(refused.status_code, 400, field)
            self.assertIn(field, refused.data)

    # ── Date of birth and address are personal: not for every colleague ───────────────

    def test_colleagues_do_not_get_date_of_birth_or_address_but_still_get_names(self):
        user_id = self._create(
            middle_name='Reyes', nickname='Mia', date_of_birth='1985-03-07', address='12 Mabini St',
        ).data['id']
        colleague = self._user('colleague@x.com', 'STAFF', self.clinic)
        reopened = self._reopen(user_id, self._as(colleague))
        self.assertNotIn('date_of_birth', reopened)
        self.assertNotIn('address', reopened)
        self.assertEqual(reopened['middle_name'], 'Reyes')
        self.assertEqual(reopened['nickname'], 'Mia')

        listing = self._as(colleague).get(USERS)
        self.assertEqual(listing.status_code, 200)
        rows = listing.data['results'] if isinstance(listing.data, dict) and 'results' in listing.data else listing.data
        others = [row for row in rows if row['id'] != colleague.id]  # a person does see their own details
        self.assertIn(user_id, [row['id'] for row in others])
        for row in others:
            self.assertNotIn('date_of_birth', row)
            self.assertNotIn('address', row)

    def test_a_person_sees_their_own_date_of_birth_and_address(self):
        user_id = self._create(date_of_birth='1985-03-07', address='12 Mabini St').data['id']
        me = self._as(User.objects.get(pk=user_id)).get('/api/users/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data['date_of_birth'], '1985-03-07')
        self.assertEqual(me.data['address'], '12 Mabini St')

    def test_another_clinics_owner_cannot_read_or_change_them(self):
        user_id = self._create(date_of_birth='1985-03-07').data['id']
        outsider = self._as(self.outsider)
        self.assertEqual(outsider.get(f'{USERS}{user_id}/').status_code, 404)
        self.assertEqual(outsider.patch(f'{USERS}{user_id}/', {'date_of_birth': '2000-01-01'}, format='json').status_code, 404)
        self.assertEqual(User.objects.get(pk=user_id).date_of_birth, date(1985, 3, 7))
