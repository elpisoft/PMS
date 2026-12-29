"""
Client concern 6 (2026-12-25): a clinic can add its own disciplines, and they work everywhere a discipline is used.

Reported by the client: administrators could not create a discipline that is not in the built-in list, or give a
practitioner a medical specialty, and found no place for either under Manage or Setup. Before this change a clinic's own
discipline lived only in the browser that made it (local storage); the server stored just a code, so another computer
showed the code in title case and a service could not be assigned to it.

Now the clinic's disciplines are a list on the server, shared by every branch of that clinic and never shown to another
clinic. The Owner and Branch Manager manage the list; everyone signed in can read it.

Synthetic data only.
"""
import importlib
from unittest import mock

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clinics import disciplines
from apps.clinics.models import Clinic, ClinicDiscipline, Practitioner
from apps.clinics.services.models import Service
from apps.letters.services import LetterGeneratorService
from apps.patients.models import PortalLink

LIST = '/api/clinic-disciplines/'
SERVICES = '/api/clinic-services/'
PHONE = '+639171234567'
BUILT_IN_CODES = [code for code, _ in disciplines.BUILT_IN_DISCIPLINES]


def rows(response):
    """The list a screen shows, whether or not the endpoint wraps it in a page."""
    data = response.data
    return data['results'] if isinstance(data, dict) and 'results' in data else data


class CodeRuleTests(SimpleTestCase):
    """The code a name is saved under. The staff form made the same codes before the list moved to the server."""

    def test_a_name_becomes_an_upper_case_code(self):
        # The same samples are checked against the form's own helper in frontend/tests/staff-discipline.test.mjs.
        samples = {
            'Sports Medicine': 'SPORTS_MEDICINE',
            'Medical Doctor (MD)': 'MEDICAL_DOCTOR_MD',
            '  Sports   Medicine ': 'SPORTS_MEDICINE',
            'MRI Technician': 'MRI_TECHNICIAN',
            'Physio-therapy!': 'PHYSIOTHERAPY',
            '!!!': '',
            '   ': '',
        }
        for name, code in samples.items():
            with self.subTest(name=name):
                self.assertEqual(disciplines.code_for_name(name), code)

    def test_a_long_name_is_cut_to_the_width_of_the_column(self):
        self.assertEqual(disciplines.code_for_name('a' * 80), 'A' * 50)

    def test_a_code_nobody_named_is_shown_title_cased_never_raw(self):
        self.assertEqual(disciplines.readable_code('SPORTS_MEDICINE'), 'Sports Medicine')
        self.assertEqual(disciplines.readable_code(''), '')

    def test_the_six_built_in_disciplines_are_unchanged(self):
        # Their codes are saved on practitioners and services in every clinic, so they must never change.
        self.assertEqual(BUILT_IN_CODES, [
            'OCCUPATIONAL_THERAPY', 'SPEECH_LANGUAGE_PATHOLOGIST', 'PHYSICAL_THERAPY',
            'OSTEOPATHY', 'DENTISTRY', 'MD_GENERAL_PRACTITIONER',
        ])


class DisciplineTestBase(TestCase):
    """Two separate clinics. Clinic A has a main clinic and one branch."""

    def setUp(self):
        cache.clear()
        self.main = Clinic.objects.create(name='Clinic A')
        self.branch = Clinic.objects.create(name='Clinic A Branch', parent_clinic=self.main, is_main_branch=False)
        self.other = Clinic.objects.create(name='Clinic B')

        self.owner = self.make_user('owner@a.com', 'OWNER')
        self.manager = self.make_user('manager@a.com', 'BRANCH_MANAGER', branch=self.branch)
        self.front_desk = self.make_user('desk@a.com', 'STAFF')
        self.clinician = self.make_user('dr@a.com', 'PRACTITIONER')
        self.owner_b = self.make_user('owner@b.com', 'OWNER', clinic=self.other)

    def make_user(self, email, role, clinic=None, branch=None):
        clinic = clinic or self.main
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=clinic, clinic_branch=branch or clinic, role=role, roles=[role], phone=PHONE,
        )

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def add(self, label='Medical Doctor (MD)', clinic=None, **extra):
        """A discipline row as the database holds it."""
        clinic = clinic or self.main
        return ClinicDiscipline.objects.create(
            clinic=clinic, code=disciplines.code_for_name(label), label=label, **extra,
        )

    def practitioner(self, user, discipline, clinic=None, **extra):
        return Practitioner.objects.create(user=user, clinic=clinic or self.main, discipline=discipline, **extra)

    def listed(self, user=None):
        response = self.api(user or self.owner).get(LIST)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def values(self, user=None):
        return [row['value'] for row in self.listed(user)]


class ReadingTheListTests(DisciplineTestBase):
    def test_every_signed_in_role_can_read_the_list(self):
        for user in (self.owner, self.manager, self.front_desk, self.clinician):
            with self.subTest(role=user.role):
                self.assertEqual(self.api(user).get(LIST).status_code, 200)

    def test_someone_not_signed_in_cannot(self):
        self.assertIn(APIClient().get(LIST).status_code, (401, 403))

    def test_the_six_built_in_disciplines_come_first_and_cannot_be_changed(self):
        listed = self.listed()
        self.assertEqual([row['value'] for row in listed[:6]], BUILT_IN_CODES)
        for row in listed[:6]:
            self.assertFalse(row['is_custom'])
            self.assertIsNone(row['id'])
            self.assertTrue(row['is_active'])
            self.assertFalse(row['can_delete'])

    def test_the_clinics_own_disciplines_follow_with_the_name_the_clinic_gave_them(self):
        self.add('Medical Doctor (MD)')
        self.add('Acupuncture')
        listed = self.listed()
        custom = [row for row in listed if row['is_custom']]
        self.assertEqual([row['label'] for row in custom], ['Acupuncture', 'Medical Doctor (MD)'])   # by name
        self.assertEqual(listed.index(custom[0]), 6)
        self.assertEqual(custom[1]['value'], 'MEDICAL_DOCTOR_MD')
        self.assertTrue(all(row['is_active'] for row in custom))

    def test_every_branch_of_the_clinic_shares_the_list(self):
        self.add('Medical Doctor (MD)')
        at_the_branch = self.make_user('desk2@a.com', 'STAFF', branch=self.branch)
        self.assertIn('MEDICAL_DOCTOR_MD', self.values(at_the_branch))

    def test_another_clinic_never_sees_them(self):
        self.add('Medical Doctor (MD)')
        self.assertNotIn('MEDICAL_DOCTOR_MD', self.values(self.owner_b))
        self.assertEqual(self.values(self.owner_b), BUILT_IN_CODES)

    def test_a_hidden_discipline_is_still_listed_but_marked(self):
        self.add('Acupuncture', is_active=False)
        row = next(r for r in self.listed() if r['value'] == 'ACUPUNCTURE')
        self.assertFalse(row['is_active'])

    def test_how_many_people_and_services_use_each_one_is_counted(self):
        self.add('Medical Doctor (MD)')
        self.practitioner(self.clinician, 'MEDICAL_DOCTOR_MD')
        second = self.make_user('dr2@a.com', 'PRACTITIONER', branch=self.branch)
        self.practitioner(second, 'MEDICAL_DOCTOR_MD', clinic=self.branch)       # a branch counts too
        Service.objects.create(clinic=self.main, name='Consult', discipline='MEDICAL_DOCTOR_MD')
        Service.objects.create(clinic=self.main, name='Removed', discipline='MEDICAL_DOCTOR_MD', is_deleted=True)
        row = next(r for r in self.listed() if r['value'] == 'MEDICAL_DOCTOR_MD')
        self.assertEqual((row['practitioner_count'], row['service_count']), (2, 1))
        self.assertFalse(row['can_delete'])

    def test_built_in_disciplines_show_how_many_use_them_too(self):
        self.practitioner(self.clinician, 'PHYSICAL_THERAPY')
        row = next(r for r in self.listed() if r['value'] == 'PHYSICAL_THERAPY')
        self.assertEqual(row['practitioner_count'], 1)
        self.assertFalse(row['can_delete'])

    def test_archived_practitioners_are_not_counted(self):
        self.add('Medical Doctor (MD)')
        self.practitioner(self.clinician, 'MEDICAL_DOCTOR_MD', is_deleted=True)
        row = next(r for r in self.listed() if r['value'] == 'MEDICAL_DOCTOR_MD')
        self.assertEqual(row['practitioner_count'], 0)


class AddingADisciplineTests(DisciplineTestBase):
    def add_via_api(self, user, label):
        return self.api(user).post(LIST, {'label': label}, format='json')

    def test_the_owner_adds_one_and_it_is_saved_for_the_clinic(self):
        response = self.add_via_api(self.owner, 'Medical Doctor (MD)')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['value'], 'MEDICAL_DOCTOR_MD')
        self.assertEqual(response.data['label'], 'Medical Doctor (MD)')
        self.assertTrue(response.data['is_custom'])
        self.assertTrue(response.data['is_active'])
        saved = ClinicDiscipline.objects.get()
        self.assertEqual((saved.clinic_id, saved.code, saved.created_by_id), (self.main.id, 'MEDICAL_DOCTOR_MD', self.owner.id))

    def test_a_branch_manager_adds_one_for_the_whole_clinic_not_just_their_branch(self):
        response = self.add_via_api(self.manager, 'Acupuncture')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(ClinicDiscipline.objects.get().clinic_id, self.main.id)   # the main clinic, shared by all branches

    def test_front_desk_and_practitioners_cannot_add_one(self):
        for user in (self.front_desk, self.clinician):
            with self.subTest(role=user.role):
                self.assertEqual(self.add_via_api(user, 'Acupuncture').status_code, 403)
        self.assertEqual(ClinicDiscipline.objects.count(), 0)

    def test_the_spaces_in_a_name_are_tidied(self):
        response = self.add_via_api(self.owner, '  Sports    Medicine ')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['label'], 'Sports Medicine')
        self.assertEqual(response.data['value'], 'SPORTS_MEDICINE')

    def test_the_same_name_in_another_clinic_is_fine(self):
        self.add('Acupuncture')
        self.assertEqual(self.add_via_api(self.owner_b, 'Acupuncture').status_code, 201)
        self.assertEqual(ClinicDiscipline.objects.filter(code='ACUPUNCTURE').count(), 2)

    def test_a_name_already_in_the_list_is_refused_whatever_its_capitals(self):
        self.add('Acupuncture')
        for name in ('Acupuncture', 'ACUPUNCTURE', 'acupuncture', '  acupuncture '):
            with self.subTest(name=name):
                response = self.add_via_api(self.owner, name)
                self.assertEqual(response.status_code, 400)
                self.assertIn('already in the list', response.data['label'])
        self.assertEqual(ClinicDiscipline.objects.count(), 1)

    def test_a_built_in_name_is_refused_by_name_and_by_code(self):
        for name in ('Physical Therapy', 'physical therapy', 'MD General Practitioner', 'MD: General Practitioner'):
            with self.subTest(name=name):
                response = self.add_via_api(self.owner, name)
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('already in the list', response.data['label'])
        self.assertEqual(ClinicDiscipline.objects.count(), 0)

    def test_a_hidden_discipline_with_the_same_name_says_to_show_it_again(self):
        self.add('Acupuncture', is_active=False)
        response = self.add_via_api(self.owner, 'acupuncture')
        self.assertEqual(response.status_code, 400)
        self.assertIn('hidden', response.data['label'])
        self.assertEqual(ClinicDiscipline.objects.count(), 1)

    def test_an_empty_symbol_only_or_too_long_name_is_refused_with_a_reason(self):
        cases = {'': 'Enter a discipline name', '   ': 'Enter a discipline name', '!!!': 'letters or numbers',
                 'x' * 51: '50 characters'}
        for name, reason in cases.items():
            with self.subTest(name=name[:12]):
                response = self.add_via_api(self.owner, name)
                self.assertEqual(response.status_code, 400)
                self.assertIn(reason, response.data['label'])
        self.assertEqual(self.api(self.owner).post(LIST, {}, format='json').status_code, 400)
        self.assertEqual(ClinicDiscipline.objects.count(), 0)

    def test_a_name_of_exactly_fifty_characters_is_accepted(self):
        self.assertEqual(self.add_via_api(self.owner, 'x' * 50).status_code, 201)

    def test_two_people_adding_the_same_name_at_once_get_a_clear_answer_not_a_server_error(self):
        with mock.patch.object(ClinicDiscipline.objects, 'create', side_effect=IntegrityError('duplicate')):
            response = self.add_via_api(self.owner, 'Acupuncture')
        self.assertEqual(response.status_code, 400)
        self.assertIn('already in the list', response.data['label'])


class ChangingADisciplineTests(DisciplineTestBase):
    def patch(self, user, pk, **data):
        return self.api(user).patch(f'{LIST}{pk}/', data, format='json')

    def test_renaming_changes_the_name_and_never_the_code(self):
        row = self.add('Mri Technician')
        response = self.patch(self.owner, row.pk, label='MRI Technician')
        self.assertEqual(response.status_code, 200, response.data)
        row.refresh_from_db()
        self.assertEqual((row.label, row.code), ('MRI Technician', 'MRI_TECHNICIAN'))
        self.assertEqual(response.data['value'], 'MRI_TECHNICIAN')

    def test_a_renamed_discipline_keeps_every_practitioner_and_service_that_uses_it(self):
        row = self.add('Mri Technician')
        profile = self.practitioner(self.clinician, 'MRI_TECHNICIAN')
        service = Service.objects.create(clinic=self.main, name='Scan', discipline='MRI_TECHNICIAN')
        self.assertEqual(self.patch(self.owner, row.pk, label='Radiographer').status_code, 200)
        profile.refresh_from_db()
        service.refresh_from_db()
        self.assertEqual((profile.discipline, service.discipline), ('MRI_TECHNICIAN', 'MRI_TECHNICIAN'))
        self.assertEqual(disciplines.label_for(profile.discipline, self.main), 'Radiographer')

    def test_only_the_capitals_of_its_own_name_may_change(self):
        row = self.add('mri technician')
        self.assertEqual(self.patch(self.owner, row.pk, label='MRI Technician').status_code, 200)

    def test_a_name_taken_by_another_discipline_or_a_built_in_one_is_refused(self):
        row = self.add('Acupuncture')
        self.add('Sports Medicine')
        for name in ('Sports Medicine', 'sports medicine', 'Physical Therapy'):
            with self.subTest(name=name):
                response = self.patch(self.owner, row.pk, label=name)
                self.assertEqual(response.status_code, 400)
                self.assertIn('already in the list', response.data['label'])
        row.refresh_from_db()
        self.assertEqual(row.label, 'Acupuncture')

    def test_an_empty_or_too_long_new_name_is_refused(self):
        row = self.add('Acupuncture')
        for name in ('', '  ', 'x' * 51):
            with self.subTest(name=name[:6]):
                self.assertEqual(self.patch(self.owner, row.pk, label=name).status_code, 400)

    def test_hiding_and_showing_a_discipline(self):
        row = self.add('Acupuncture')
        self.assertFalse(self.patch(self.owner, row.pk, is_active=False).data['is_active'])
        self.assertFalse(ClinicDiscipline.objects.get().is_active)
        self.assertTrue(self.patch(self.manager, row.pk, is_active=True).data['is_active'])

    def test_hiding_needs_a_real_true_or_false(self):
        row = self.add('Acupuncture')
        for value in ('false', 0, None, 'no'):
            with self.subTest(value=value):
                self.assertEqual(self.patch(self.owner, row.pk, is_active=value).status_code, 400)
        self.assertTrue(ClinicDiscipline.objects.get().is_active)

    def test_front_desk_and_practitioners_cannot_change_one(self):
        row = self.add('Acupuncture')
        for user in (self.front_desk, self.clinician):
            with self.subTest(role=user.role):
                self.assertEqual(self.patch(user, row.pk, label='Hacked').status_code, 403)
        self.assertEqual(ClinicDiscipline.objects.get().label, 'Acupuncture')

    def test_another_clinics_discipline_is_not_found_not_forbidden(self):
        theirs = self.add('Acupuncture', clinic=self.other)
        self.assertEqual(self.patch(self.owner, theirs.pk, label='Mine now').status_code, 404)
        self.assertEqual(self.api(self.owner).delete(f'{LIST}{theirs.pk}/').status_code, 404)
        self.assertEqual(ClinicDiscipline.objects.get().label, 'Acupuncture')

    def test_a_rename_refreshes_the_services_list_that_shows_the_name(self):
        row = self.add('Mri Technician')
        cache.set(f'clinic_services_{self.main.id}', ['stale'], 300)
        self.patch(self.owner, row.pk, label='MRI Technician')
        self.assertIsNone(cache.get(f'clinic_services_{self.main.id}'))


class DeletingADisciplineTests(DisciplineTestBase):
    def delete(self, user, pk):
        return self.api(user).delete(f'{LIST}{pk}/')

    def test_a_discipline_nothing_uses_can_be_deleted(self):
        row = self.add('Acupuncture')
        listed = next(r for r in self.listed() if r['value'] == 'ACUPUNCTURE')
        self.assertTrue(listed['can_delete'])
        self.assertEqual(self.delete(self.owner, row.pk).status_code, 204)
        self.assertEqual(ClinicDiscipline.objects.count(), 0)

    def test_one_a_practitioner_has_cannot_be_deleted(self):
        row = self.add('Acupuncture')
        self.practitioner(self.clinician, 'ACUPUNCTURE')
        response = self.delete(self.owner, row.pk)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Hide it instead', response.data['detail'])
        self.assertEqual(ClinicDiscipline.objects.count(), 1)

    def test_one_a_service_has_cannot_be_deleted(self):
        row = self.add('Acupuncture')
        Service.objects.create(clinic=self.main, name='Needling', discipline='ACUPUNCTURE')
        self.assertEqual(self.delete(self.owner, row.pk).status_code, 400)
        self.assertEqual(ClinicDiscipline.objects.count(), 1)

    def test_one_only_an_archived_practitioner_has_cannot_be_deleted_either(self):
        # They can be restored with this code, which would then have no name.
        row = self.add('Acupuncture')
        self.practitioner(self.clinician, 'ACUPUNCTURE', is_deleted=True)
        self.assertEqual(self.delete(self.owner, row.pk).status_code, 400)

    def test_front_desk_cannot_delete_one(self):
        row = self.add('Acupuncture')
        self.assertEqual(self.delete(self.front_desk, row.pk).status_code, 403)
        self.assertEqual(ClinicDiscipline.objects.count(), 1)


class MovingFromTheBrowserTests(DisciplineTestBase):
    """Migration clinics.0027: a clinic's own disciplines used to exist only in a browser; the server saved the code."""

    def recover(self):
        migration = importlib.import_module('apps.clinics.migrations.0027_recover_saved_disciplines')
        migration.recover_saved_disciplines(django_apps, None)

    def test_every_code_practitioners_already_carry_gets_a_row_named_from_the_code(self):
        self.practitioner(self.clinician, 'MRI_TECHNICIAN')
        self.recover()
        row = ClinicDiscipline.objects.get()
        self.assertEqual((row.clinic_id, row.code, row.label, row.is_active), (self.main.id, 'MRI_TECHNICIAN', 'Mri Technician', True))

    def test_a_practitioner_at_a_branch_adds_the_row_to_the_main_clinic_once(self):
        at_branch = self.make_user('dr2@a.com', 'PRACTITIONER', branch=self.branch)
        self.practitioner(self.clinician, 'SPORTS_MEDICINE')
        self.practitioner(at_branch, 'SPORTS_MEDICINE', clinic=self.branch)
        self.recover()
        self.assertEqual(list(ClinicDiscipline.objects.values_list('clinic_id', 'code')), [(self.main.id, 'SPORTS_MEDICINE')])

    def test_each_clinic_gets_its_own_row(self):
        other_doctor = self.make_user('dr@b.com', 'PRACTITIONER', clinic=self.other)
        self.practitioner(self.clinician, 'SPORTS_MEDICINE')
        self.practitioner(other_doctor, 'SPORTS_MEDICINE', clinic=self.other)
        self.recover()
        self.assertEqual(set(ClinicDiscipline.objects.values_list('clinic_id', flat=True)), {self.main.id, self.other.id})

    def test_built_in_and_blank_disciplines_get_no_row(self):
        second = self.make_user('dr2@a.com', 'PRACTITIONER')
        self.practitioner(self.clinician, 'PHYSICAL_THERAPY')
        self.practitioner(second, '')
        self.recover()
        self.assertEqual(ClinicDiscipline.objects.count(), 0)

    def test_an_archived_practitioners_code_is_recovered_too(self):
        self.practitioner(self.clinician, 'MRI_TECHNICIAN', is_deleted=True)
        self.recover()
        self.assertEqual(ClinicDiscipline.objects.count(), 1)

    def test_running_it_again_changes_nothing_and_keeps_a_name_the_owner_already_fixed(self):
        self.practitioner(self.clinician, 'MRI_TECHNICIAN')
        ClinicDiscipline.objects.create(clinic=self.main, code='MRI_TECHNICIAN', label='MRI Technician')
        self.recover()
        self.recover()
        self.assertEqual(list(ClinicDiscipline.objects.values_list('label', flat=True)), ['MRI Technician'])

    def test_no_practitioner_is_changed(self):
        profile = self.practitioner(self.clinician, 'MRI_TECHNICIAN')
        self.recover()
        profile.refresh_from_db()
        self.assertEqual(profile.discipline, 'MRI_TECHNICIAN')


class ClinicServicesTests(DisciplineTestBase):
    """Manage > Clinic Services: a service can be assigned to a discipline the clinic added."""

    def payload(self, **extra):
        data = {'name': 'Consultation', 'discipline': 'MEDICAL_DOCTOR_MD', 'duration_minutes': 30, 'price': '1500', 'color_hex': '#0D9488'}
        data.update(extra)
        return data

    def create(self, user=None, **extra):
        return self.api(user or self.owner).post(SERVICES, self.payload(**extra), format='json')

    def test_the_form_offers_the_built_in_disciplines_and_the_clinics_visible_own(self):
        self.add('Medical Doctor (MD)')
        self.add('Acupuncture', is_active=False)
        self.add('Theirs Only', clinic=self.other)
        response = self.api(self.owner).get(f'{SERVICES}discipline_choices/')
        values = [row['value'] for row in response.data]
        self.assertEqual(values, BUILT_IN_CODES + ['MEDICAL_DOCTOR_MD'])
        self.assertEqual(response.data[-1], {'value': 'MEDICAL_DOCTOR_MD', 'label': 'Medical Doctor (MD)'})

    def test_a_service_can_be_assigned_to_a_discipline_the_clinic_added(self):
        self.add('Medical Doctor (MD)')
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['discipline'], 'MEDICAL_DOCTOR_MD')
        self.assertEqual(response.data['discipline_label'], 'Medical Doctor (MD)')

    def test_the_diary_finds_that_service_for_a_practitioner_of_the_discipline(self):
        self.add('Medical Doctor (MD)')
        self.create()
        self.create(name='Cleaning', discipline='DENTISTRY')
        response = self.api(self.owner).get(f'{SERVICES}by_discipline/', {'discipline': 'MEDICAL_DOCTOR_MD'})
        self.assertEqual([row['name'] for row in response.data], ['Consultation'])

    def test_the_services_list_shows_the_clinics_name_for_the_discipline(self):
        self.add('Medical Doctor (MD)')
        self.create()
        row = rows(self.api(self.owner).get(SERVICES))[0]
        self.assertEqual((row['discipline'], row['discipline_label']), ('MEDICAL_DOCTOR_MD', 'Medical Doctor (MD)'))

    def test_a_renamed_discipline_shows_its_new_name_on_the_service_at_once(self):
        row = self.add('Mri Technician')
        self.create(discipline='MRI_TECHNICIAN')
        self.api(self.owner).get(SERVICES)                       # fills the five-minute cache
        self.api(self.owner).patch(f'{LIST}{row.pk}/', {'label': 'MRI Technician'}, format='json')
        shown = rows(self.api(self.owner).get(SERVICES))[0]
        self.assertEqual(shown['discipline_label'], 'MRI Technician')

    def test_a_discipline_nobody_added_is_refused(self):
        response = self.create(discipline='MADE_UP')
        self.assertEqual(response.status_code, 400)
        self.assertIn('discipline', response.data)
        self.assertEqual(Service.objects.count(), 0)

    def test_another_clinics_discipline_is_refused(self):
        self.add('Theirs Only', clinic=self.other)
        self.assertEqual(self.create(discipline='THEIRS_ONLY').status_code, 400)

    def test_a_hidden_discipline_is_not_offered_for_a_new_service(self):
        self.add('Acupuncture', is_active=False)
        self.assertEqual(self.create(discipline='ACUPUNCTURE').status_code, 400)

    def test_a_service_already_assigned_to_a_hidden_discipline_can_still_be_edited(self):
        row = self.add('Acupuncture')
        created = self.create(discipline='ACUPUNCTURE')
        self.assertEqual(created.status_code, 201, created.data)
        row.is_active = False
        row.save()
        service_id = created.data['id']
        edited = self.api(self.owner).patch(f'{SERVICES}{service_id}/', {'price': '2000', 'discipline': 'ACUPUNCTURE'}, format='json')
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(Service.objects.get(pk=service_id).discipline, 'ACUPUNCTURE')

    def test_a_hidden_discipline_cannot_be_chosen_for_another_service(self):
        self.add('Acupuncture', is_active=False)
        created = self.create(discipline='DENTISTRY')
        edited = self.api(self.owner).patch(f"{SERVICES}{created.data['id']}/", {'discipline': 'ACUPUNCTURE'}, format='json')
        self.assertEqual(edited.status_code, 400)

    def test_a_new_service_must_say_which_discipline_it_is_for(self):
        # Before, a direct API call that left it out was quietly given Occupational Therapy (the same hidden default as
        # client concern 4). The Manage form always sends one.
        data = self.payload()
        del data['discipline']
        response = self.api(self.owner).post(SERVICES, data, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('discipline', response.data)
        self.assertEqual(Service.objects.count(), 0)

    def test_a_blank_discipline_is_refused_too(self):
        self.assertEqual(self.create(discipline='').status_code, 400)

    def test_the_six_built_in_disciplines_still_work_unchanged(self):
        for code in BUILT_IN_CODES:
            with self.subTest(code=code):
                self.assertEqual(self.create(name=f'Service {code}', discipline=code).status_code, 201)


class PractitionerEndpointTests(DisciplineTestBase):
    """/api/practitioners/ can also write a discipline. Its fixed list is gone, so it must check the clinic's list."""

    def edit(self, profile, **data):
        return self.api(self.owner).patch(f'/api/practitioners/{profile.pk}/', data, format='json')

    def test_a_built_in_or_the_clinics_own_discipline_is_accepted(self):
        self.add('Medical Doctor (MD)')
        profile = self.practitioner(self.clinician, 'PHYSICAL_THERAPY')
        for code in ('OSTEOPATHY', 'MEDICAL_DOCTOR_MD'):
            with self.subTest(code=code):
                self.assertEqual(self.edit(profile, discipline=code).status_code, 200)
                profile.refresh_from_db()
                self.assertEqual(profile.discipline, code)

    def test_a_made_up_or_another_clinics_discipline_is_refused(self):
        self.add('Theirs Only', clinic=self.other)
        profile = self.practitioner(self.clinician, 'PHYSICAL_THERAPY')
        for code in ('MADE_UP', 'THEIRS_ONLY'):
            with self.subTest(code=code):
                response = self.edit(profile, discipline=code)
                self.assertEqual(response.status_code, 400)
                self.assertIn('discipline', response.data)
        profile.refresh_from_db()
        self.assertEqual(profile.discipline, 'PHYSICAL_THERAPY')


class OnlineBookingTests(DisciplineTestBase):
    """The public booking page cannot ask for the clinic's list, so the name travels with the code."""

    def setUp(self):
        super().setUp()
        self.add('Medical Doctor (MD)')
        self.profile = self.practitioner(self.clinician, 'MEDICAL_DOCTOR_MD', specialization='Orthopaedics')
        Service.objects.create(clinic=self.main, name='Consultation', discipline='MEDICAL_DOCTOR_MD')
        Service.objects.create(clinic=self.main, name='Cleaning', discipline='DENTISTRY')
        link, _ = PortalLink.get_or_create_for_clinic(self.main)
        response = APIClient().get(f'/api/public/portal/{link.token}/')
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        self.page = response.data

    def test_the_practitioner_carries_the_name_the_clinic_gave_the_discipline(self):
        entry = next(p for p in self.page['practitioners'] if p['id'] == self.profile.id)
        self.assertEqual((entry['discipline'], entry['discipline_label']), ('MEDICAL_DOCTOR_MD', 'Medical Doctor (MD)'))

    def test_the_specialty_is_there_beside_it(self):
        entry = next(p for p in self.page['practitioners'] if p['id'] == self.profile.id)
        self.assertEqual(entry['specialization'], 'Orthopaedics')

    def test_each_service_carries_its_discipline_name_too(self):
        services = {s['name']: s for s in self.page['categories'][0]['services']}
        self.assertEqual(services['Consultation']['discipline_label'], 'Medical Doctor (MD)')
        self.assertEqual(services['Cleaning']['discipline_label'], 'Dentistry')

    def test_another_clinics_wording_for_the_same_code_is_never_borrowed(self):
        # Clinic B named the code WONDER_CURE one way. A practitioner of clinic A who somehow holds the same code, with
        # no row of its own at clinic A, must show clinic A's fallback, never clinic B's wording.
        ClinicDiscipline.objects.create(clinic=self.other, code='WONDER_CURE', label="B Clinic's Own Wording")
        profile = self.practitioner(self.make_user('dr2@a.com', 'PRACTITIONER'), 'WONDER_CURE')
        link, _ = PortalLink.get_or_create_for_clinic(self.main)
        page = APIClient().get(f'/api/public/portal/{link.token}/').data
        entry = next(p for p in page['practitioners'] if p['id'] == profile.id)
        self.assertEqual(entry['discipline_label'], 'Wonder Cure')


class LetterTests(DisciplineTestBase):
    """The sender's discipline in a letter reads as the clinic's own name for it."""

    def render(self, profile):
        return LetterGeneratorService.replace_variables('<p>{{sender.discipline}}</p>', practitioner=profile)

    def test_a_built_in_discipline_is_printed_by_its_name(self):
        self.assertEqual(self.render(self.practitioner(self.clinician, 'PHYSICAL_THERAPY')), '<p><strong>Physical Therapy</strong></p>')

    def test_the_clinics_own_discipline_is_printed_as_the_clinic_wrote_it(self):
        self.add('Medical Doctor (MD)')
        self.assertEqual(self.render(self.practitioner(self.clinician, 'MEDICAL_DOCTOR_MD')), '<p><strong>Medical Doctor (MD)</strong></p>')

    def test_a_practitioner_at_a_branch_uses_the_main_clinics_name(self):
        self.add('Medical Doctor (MD)')
        at_branch = self.make_user('dr2@a.com', 'PRACTITIONER', branch=self.branch)
        self.assertIn('Medical Doctor (MD)', self.render(self.practitioner(at_branch, 'MEDICAL_DOCTOR_MD', clinic=self.branch)))

    def test_no_discipline_prints_nothing(self):
        self.assertEqual(self.render(self.practitioner(self.clinician, '')), '<p></p>')
