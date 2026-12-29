"""
Client concern 6 (2026-12-25): the staff form can give a practitioner one of the clinic's own disciplines, and a
specialty that is separate from it ("Medical Doctor (MD)" with the specialty "Orthopaedics").

The clinic's list itself (adding, renaming, hiding, deleting, who may) is tested in
apps/clinics/test_clinic_disciplines.py. These tests cover the staff create and edit endpoints.

Before this change a clinic's own discipline existed only in the browser that made it, and no form set the specialty
(`Practitioner.specialization`), although the Diary, the appointment screens, online booking and letters already show it.

Synthetic data only.
"""
from apps.accounts.models import User
from apps.accounts.test_staff_discipline import DisciplineTestBase, NOT_SENT, USERS
from apps.clinics.models import Clinic, ClinicDiscipline, Practitioner

MD = 'MEDICAL_DOCTOR_MD'
PT = 'PHYSICAL_THERAPY'
LONG_SPECIALTY = 'S' * 201


class StaffFormTestBase(DisciplineTestBase):
    def setUp(self):
        super().setUp()
        ClinicDiscipline.objects.create(clinic=self.clinic, code=MD, label='Medical Doctor (MD)')
        ClinicDiscipline.objects.create(clinic=self.clinic, code='ACUPUNCTURE', label='Acupuncture', is_active=False)
        self.other_clinic = Clinic.objects.create(name='Clinic 2')
        ClinicDiscipline.objects.create(clinic=self.other_clinic, code='THEIRS_ONLY', label='Theirs Only')

    def people_called(self, prefix='new'):
        return User.objects.filter(email__startswith=prefix).count()


class CreatingAPractitionerWithTheClinicsOwnDisciplineTests(StaffFormTestBase):
    def test_a_discipline_the_clinic_added_is_saved_and_shown_on_every_screen(self):
        response = self.create(['PRACTITIONER'], MD)
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']
        self.assertEqual(Practitioner.objects.get(user_id=user_id).discipline, MD)
        self.assertEqual(self.shown_everywhere(user_id), {'reopened': MD, 'listed': MD})

    def test_a_discipline_nobody_added_is_refused_and_nothing_is_created(self):
        response = self.create(['PRACTITIONER'], 'MADE_UP')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('not in your clinic', response.data['discipline'][0])
        self.assertEqual(self.people_called(), 0)

    def test_another_clinics_discipline_is_refused(self):
        response = self.create(['PRACTITIONER'], 'THEIRS_ONLY')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.people_called(), 0)

    def test_a_hidden_discipline_is_refused_for_a_new_practitioner(self):
        response = self.create(['PRACTITIONER'], 'ACUPUNCTURE')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.people_called(), 0)

    def test_the_built_in_disciplines_still_work(self):
        for code in ('OCCUPATIONAL_THERAPY', PT, 'DENTISTRY'):
            with self.subTest(code=code):
                self.assertEqual(self.create(['PRACTITIONER'], code).status_code, 201)


class EditingTheDisciplineTests(StaffFormTestBase):
    def test_a_practitioner_can_be_moved_to_the_clinics_own_discipline_and_it_shows_on_reopening(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=PT)
        self.assertEqual(self.edit(user.pk, discipline=MD).status_code, 200)
        self.assertEqual(self.shown_everywhere(user.pk), {'reopened': MD, 'listed': MD})

    def test_a_refused_discipline_leaves_the_saved_one_alone(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        for code in ('MADE_UP', 'THEIRS_ONLY', 'ACUPUNCTURE'):
            with self.subTest(code=code):
                self.assertEqual(self.edit(user.pk, discipline=code).status_code, 400)
        self.assertEqual(Practitioner.objects.get(user=user).discipline, MD)

    def test_a_practitioner_whose_discipline_was_hidden_since_can_still_be_edited(self):
        # Hiding a discipline only stops it being offered for new choices; it never breaks the people who have it.
        user, _ = self.make_practitioner('dr@x.com', discipline='ACUPUNCTURE')
        response = self.edit(user.pk, first_name='Rhea', discipline='ACUPUNCTURE')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Practitioner.objects.get(user=user).discipline, 'ACUPUNCTURE')

    def test_a_practitioner_with_a_code_the_clinic_list_does_not_know_can_still_be_saved_unchanged(self):
        # A code from before the list existed, with no row (for example one saved by hand): the form sends it back as it
        # is, and an unrelated change must not fail because of it.
        user, _ = self.make_practitioner('dr@x.com', discipline='LEGACY_CODE')
        response = self.edit(user.pk, first_name='Rhea', discipline='LEGACY_CODE')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Practitioner.objects.get(user=user).discipline, 'LEGACY_CODE')

    def test_a_blank_still_never_erases_a_saved_discipline(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        self.assertEqual(self.edit(user.pk, discipline='').status_code, 200)
        self.assertEqual(Practitioner.objects.get(user=user).discipline, MD)

    def test_renaming_the_discipline_changes_nothing_on_the_practitioner(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        self.client.patch(f"/api/clinic-disciplines/{ClinicDiscipline.objects.get(code=MD).pk}/",
                          {'label': 'Doctor of Medicine'}, format='json')
        self.assertEqual(self.reopened(user.pk)['discipline'], MD)


class TheSpecialtyTests(StaffFormTestBase):
    """A separate, optional field: Practitioner.specialization."""

    def specialty_of(self, user_id):
        return Practitioner.objects.get(user_id=user_id).specialization

    def test_a_practitioner_is_created_with_a_discipline_and_a_specialty_that_stay_separate(self):
        response = self.create(['PRACTITIONER'], MD, specialization='Orthopaedics')
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']
        profile = Practitioner.objects.get(user_id=user_id)
        self.assertEqual((profile.discipline, profile.specialization), (MD, 'Orthopaedics'))
        reopened = self.reopened(user_id)
        self.assertEqual((reopened['discipline'], reopened['specialization']), (MD, 'Orthopaedics'))
        self.assertEqual(self.listed(user_id)['specialization'], 'Orthopaedics')

    def test_the_specialty_is_optional(self):
        response = self.create(['PRACTITIONER'], MD)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.reopened(response.data['id'])['specialization'], '')

    def test_one_discipline_can_have_many_specialties_without_a_new_discipline_each(self):
        first = self.create(['PRACTITIONER'], MD, specialization='Orthopaedics')
        second = self.create(['PRACTITIONER'], MD, specialization='Paediatrics')
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(ClinicDiscipline.objects.filter(clinic=self.clinic, code=MD).count(), 1)
        self.assertEqual({self.specialty_of(first.data['id']), self.specialty_of(second.data['id'])},
                         {'Orthopaedics', 'Paediatrics'})

    def test_changing_one_never_changes_the_other(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')

        self.assertEqual(self.edit(user.pk, specialization='Cardiology').status_code, 200)
        profile = Practitioner.objects.get(user=user)
        self.assertEqual((profile.discipline, profile.specialization), (MD, 'Cardiology'))

        self.assertEqual(self.edit(user.pk, discipline=PT).status_code, 200)
        profile.refresh_from_db()
        self.assertEqual((profile.discipline, profile.specialization), (PT, 'Cardiology'))

    def test_an_edit_that_does_not_mention_the_specialty_leaves_it_alone(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        self.assertEqual(self.edit(user.pk, first_name='Rhea').status_code, 200)
        self.assertEqual(self.specialty_of(user.pk), 'Orthopaedics')

    def test_clearing_the_specialty_clears_it(self):
        # Unlike the discipline, which a blank never erases: the specialty is optional, so a person may remove it.
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        self.assertEqual(self.edit(user.pk, specialization='').status_code, 200)
        self.assertEqual(self.specialty_of(user.pk), '')
        self.assertEqual(self.reopened(user.pk)['specialization'], '')

    def test_extra_spaces_are_tidied(self):
        response = self.create(['PRACTITIONER'], MD, specialization='  Hand   Surgery ')
        self.assertEqual(self.specialty_of(response.data['id']), 'Hand Surgery')

    def test_the_specialty_has_the_columns_limit_of_two_hundred_characters(self):
        self.assertEqual(self.create(['PRACTITIONER'], MD, specialization='S' * 200).status_code, 201)
        response = self.create(['PRACTITIONER'], MD, specialization=LONG_SPECIALTY)
        self.assertEqual(response.status_code, 400, response.data)    # a message, not a server error
        self.assertIn('specialization', response.data)
        self.assertEqual(self.people_called(), 1)                      # only the one that fit

    def test_a_long_specialty_in_an_edit_is_refused_and_the_saved_one_kept(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        self.assertEqual(self.edit(user.pk, specialization=LONG_SPECIALTY).status_code, 400)
        self.assertEqual(self.specialty_of(user.pk), 'Orthopaedics')

    def test_only_practitioners_have_one(self):
        response = self.create(['STAFF'], NOT_SENT, specialization='Orthopaedics')
        self.assertEqual(response.status_code, 201, response.data)
        user_id = response.data['id']
        self.assertFalse(Practitioner.objects.filter(user_id=user_id).exists())
        self.assertEqual(self.reopened(user_id)['specialization'], '')
        self.assertEqual(self.listed(user_id)['specialization'], '')

    def test_giving_someone_the_practitioner_role_can_set_the_specialty_in_the_same_edit(self):
        user = self.make_user('rhea@x.com', 'STAFF')
        response = self.edit(user.pk, roles=['PRACTITIONER'], discipline=MD, specialization='Orthopaedics')
        self.assertEqual(response.status_code, 200, response.data)
        profile = Practitioner.objects.get(user=user)
        self.assertEqual((profile.discipline, profile.specialization), (MD, 'Orthopaedics'))

    def test_coming_back_as_a_practitioner_keeps_the_old_specialty_unless_a_new_one_is_sent(self):
        user, _ = self.make_practitioner('former@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        self.assertEqual(self.edit(user.pk, roles=['STAFF'], confirm_practitioner_removal=True).status_code, 200)
        self.assertEqual(self.reopened(user.pk)['specialization'], '')            # not shown while not a practitioner

        self.assertEqual(self.edit(user.pk, roles=['PRACTITIONER']).status_code, 200)
        self.assertEqual(self.specialty_of(user.pk), 'Orthopaedics')               # kept

        self.assertEqual(self.edit(user.pk, roles=['STAFF'], confirm_practitioner_removal=True).status_code, 200)
        self.assertEqual(self.edit(user.pk, roles=['PRACTITIONER'], specialization='Cardiology').status_code, 200)
        self.assertEqual(self.specialty_of(user.pk), 'Cardiology')                 # the new one

    def test_the_email_lookup_for_an_existing_practitioner_returns_the_specialty(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        response = self.client.get(f'{USERS}lookup/', {'email': user.email})
        self.assertEqual(response.data['user']['specialization'], 'Orthopaedics')

    def test_the_diary_lists_the_specialty_beside_the_discipline(self):
        user, _ = self.make_practitioner('dr@x.com', discipline=MD)
        Practitioner.objects.filter(user=user).update(specialization='Orthopaedics')
        response = self.client.get('/api/appointments/practitioners/')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        entry = next(p for p in response.data['practitioners'] if p['email'] == user.email)
        self.assertEqual((entry['discipline'], entry['specialization']), (MD, 'Orthopaedics'))
