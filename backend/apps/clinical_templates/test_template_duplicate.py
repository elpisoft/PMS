"""Client concern 10 (2026-12-26): duplicate a clinical note template.

POST /api/clinical-templates/templates/{id}/duplicate/ saves a copy as "<name> Copy N", under the same discipline,
with everything copied and the original untouched. The copy is edited, renamed and moved to another discipline through
the ordinary update call, which must stay independent of the original.

Two synthetic customers, A and B, each with an Owner, a Practitioner, a Branch Manager and a Front Desk user. Requests
use real SimpleJWT access tokens, so the subscription middleware runs. `TemplateDuplicateBase` is shared with
apps.letters.test_template_duplicate.
"""
import copy
import datetime
import secrets
from unittest import mock

from django.db import IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.clinical_templates.models import ClinicalTemplate
from apps.clinics.models import Clinic
from apps.common import template_copy
from apps.subscriptions.models import Subscription

TEMPLATES = '/api/clinical-templates/templates/'
LETTER_TEMPLATES = '/api/letters/templates/'

STRUCTURE = {
    'version': '1.0',
    'sections': [
        {'id': 'sec_subjective', 'title': 'Subjective', 'order': 1, 'fields': [
            {'id': 'fld_cc', 'type': 'textarea', 'label': 'Chief complaint', 'required': True, 'rows': 3},
            {'id': 'fld_duration', 'type': 'select', 'label': 'Duration', 'options': [
                {'value': 'acute', 'label': 'Acute'}, {'value': 'chronic', 'label': 'Chronic'}]},
        ]},
        {'id': 'sec_objective', 'title': 'Objective', 'order': 2, 'fields': [
            {'id': 'fld_rom', 'type': 'nested_group', 'label': 'Range of motion', 'fields': [
                {'id': 'fld_flex', 'type': 'number', 'label': 'Flexion', 'min': 0, 'max': 180}]},
        ]},
    ],
}


class TemplateDuplicateBase(APITestCase):
    """Customers A and B (main clinic + one branch each) with one user of every kind that matters here."""

    @classmethod
    def setUpTestData(cls):
        cls.world = {}
        for fam in ('A', 'B'):
            main = Clinic.objects.create(name=f'Dup Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            branch = Clinic.objects.create(name=f'Dup Synthetic Branch {fam}1', is_main_branch=False,
                                           parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            manager = cls._user(f'manager-{fam}', 'BRANCH_MANAGER', main, branch)
            UserBranchAccess.objects.create(user=manager, branch=branch, is_managed=True)
            cls.world[fam] = dict(
                main=main, branch=branch, owner=owner, manager=manager,
                practitioner=cls._user(f'practitioner-{fam}', 'PRACTITIONER', main, branch),
                front=cls._user(f'front-{fam}', 'STAFF', main, branch),
            )

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'dup-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    def api(self, user=None):
        client = APIClient()
        if user is not None:
            client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    @staticmethod
    def rows(response):
        """The list of rows of a list response, paginated or not."""
        data = response.data
        return data['results'] if isinstance(data, dict) and 'results' in data else data


def snapshot(model, pk):
    """Every column of the row, `updated_at` included, to prove a row did not change."""
    return model.objects.filter(pk=pk).values().get()


class NoteTemplateFixtureMixin:
    def note_template(self, fam='A', **override):
        w = self.world[fam]
        fields = dict(clinic=w['main'], created_by=w['owner'], name='MD Initial Consultation',
                      description='First visit with a doctor', category='INITIAL', discipline='Medical Doctor',
                      structure=copy.deepcopy(STRUCTURE))
        fields.update(override)
        return ClinicalTemplate.objects.create(**fields)

    def duplicate(self, template, user=None, fam='A'):
        return self.api(user or self.world[fam]['owner']).post(f'{TEMPLATES}{template.pk}/duplicate/')


class NoteDuplicateNamingTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):

    def test_first_duplicate_is_copy_1_under_the_same_discipline(self):
        original = self.note_template()
        r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'MD Initial Consultation Copy 1')
        self.assertEqual(r.data['discipline'], 'Medical Doctor')
        self.assertEqual(r.data['category'], 'INITIAL')
        self.assertNotEqual(r.data['id'], original.pk)

    def test_three_duplicates_are_copy_1_2_3(self):
        original = self.note_template()
        names = [self.duplicate(original).data['name'] for _ in range(3)]
        self.assertEqual(names, ['MD Initial Consultation Copy 1', 'MD Initial Consultation Copy 2',
                                 'MD Initial Consultation Copy 3'])
        self.assertEqual(ClinicalTemplate.objects.filter(clinic=self.world['A']['main']).count(), 4)

    def test_a_copy_of_a_copy_continues_the_series(self):
        original = self.note_template()
        copy_1 = self.duplicate(original).data
        again = self.duplicate(ClinicalTemplate.objects.get(pk=copy_1['id'])).data
        self.assertEqual(again['name'], 'MD Initial Consultation Copy 2')
        self.assertEqual(self.duplicate(original).data['name'], 'MD Initial Consultation Copy 3')

    def test_the_smallest_free_number_is_used(self):
        original = self.note_template()
        self.note_template(name='MD Initial Consultation Copy 1')
        self.note_template(name='MD Initial Consultation Copy 3')
        self.assertEqual(self.duplicate(original).data['name'], 'MD Initial Consultation Copy 2')
        self.assertEqual(self.duplicate(original).data['name'], 'MD Initial Consultation Copy 4')

    def test_a_renamed_copy_frees_its_number(self):
        original = self.note_template()
        first = self.duplicate(original).data
        renamed = self.api(self.world['A']['owner']).patch(f"{TEMPLATES}{first['id']}/",
                                                             {'name': 'MD Follow-Up Consultation'}, format='json')
        self.assertEqual(renamed.status_code, 200, renamed.data)
        self.assertEqual(self.duplicate(original).data['name'], 'MD Initial Consultation Copy 1')

    def test_archived_deleted_and_older_version_names_are_taken(self):
        original = self.note_template()
        self.note_template(name='MD Initial Consultation Copy 1', is_archived=True, is_active=False)
        self.note_template(name='MD Initial Consultation Copy 2', is_deleted=True)
        self.note_template(name='MD Initial Consultation Copy 3', version=2)
        r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'MD Initial Consultation Copy 4')

    def test_capitals_are_ignored_when_numbering(self):
        original = self.note_template()
        self.note_template(name='md initial consultation copy 1')
        self.assertEqual(self.duplicate(original).data['name'], 'MD Initial Consultation Copy 2')

    def test_a_long_name_is_shortened_to_fit(self):
        original = self.note_template(name='L' * 200)
        names = [self.duplicate(original).data['name'] for _ in range(2)]
        for n, name in enumerate(names, start=1):
            self.assertLessEqual(len(name), 200)
            self.assertTrue(name.endswith(f' Copy {n}'), name)
        self.assertEqual(len(set(names)), 2)

    def test_numbers_are_counted_per_clinic(self):
        a, b = self.note_template('A', name='Shared Name'), self.note_template('B', name='Shared Name')
        self.assertEqual(self.duplicate(a, fam='A').data['name'], 'Shared Name Copy 1')
        self.assertEqual(self.duplicate(a, fam='A').data['name'], 'Shared Name Copy 2')
        self.assertEqual(self.duplicate(b, fam='B').data['name'], 'Shared Name Copy 1')

    def test_the_copy_is_listed_with_the_other_templates(self):
        original = self.note_template()
        copy_id = self.duplicate(original).data['id']
        listed = {row['id'] for row in self.rows(self.api(self.world['A']['owner']).get(TEMPLATES))}
        self.assertLessEqual({original.pk, copy_id}, listed)
        other = {row['id'] for row in self.rows(self.api(self.world['B']['owner']).get(TEMPLATES))}
        self.assertNotIn(copy_id, other)
        self.assertNotIn(original.pk, other)


class NoteDuplicateContentTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):

    def test_everything_is_copied(self):
        w = self.world['A']
        original = self.note_template(clinic_branch=w['branch'], description='Keep this wording')
        copy_ = ClinicalTemplate.objects.get(pk=self.duplicate(original).data['id'])
        self.assertEqual(copy_.structure, STRUCTURE)
        self.assertEqual((copy_.description, copy_.category, copy_.discipline, copy_.clinic_branch_id),
                         ('Keep this wording', 'INITIAL', 'Medical Doctor', w['branch'].pk))

    def test_the_copy_is_a_new_template_of_the_users_clinic(self):
        w = self.world['A']
        original = self.note_template(created_by=w['owner'])
        copy_ = ClinicalTemplate.objects.get(pk=self.duplicate(original, w['practitioner']).data['id'])
        self.assertEqual((copy_.clinic_id, copy_.created_by_id), (w['main'].pk, w['practitioner'].pk))
        self.assertEqual((copy_.version, copy_.parent_template_id), (1, None))
        self.assertEqual((copy_.is_system_template, copy_.is_active, copy_.is_archived), (False, True, False))

    def test_the_original_is_not_changed(self):
        original = self.note_template()
        before = snapshot(ClinicalTemplate, original.pk)
        for _ in range(2):
            self.duplicate(original)
        self.assertEqual(snapshot(ClinicalTemplate, original.pk), before)
        self.assertFalse(ClinicalTemplate.objects.filter(parent_template=original).exists())

    def test_the_structure_is_a_deep_copy(self):
        original = self.note_template()
        copy_ = original.duplicate(self.world['A']['owner'])
        # In memory on purpose: a reload from the database would hide a copy that shares the original's dict.
        copy_.structure['sections'][0]['fields'][0]['label'] = 'Changed in the copy'
        copy_.structure['sections'][1]['fields'][0]['fields'].clear()
        self.assertEqual(original.structure, STRUCTURE)
        self.assertIsNot(copy_.structure, original.structure)

    def test_rename_change_discipline_and_edit_a_section_without_touching_the_original(self):
        """The example in the request: rename Copy 1 to "MD Follow-Up Consultation" and change only what needs changing."""
        original = self.note_template()
        before = snapshot(ClinicalTemplate, original.pk)
        copy_id = self.duplicate(original).data['id']

        edited = copy.deepcopy(STRUCTURE)
        edited['sections'][0]['title'] = 'Subjective (follow-up)'
        edited['sections'].pop()
        r = self.api(self.world['A']['owner']).patch(
            f'{TEMPLATES}{copy_id}/',
            {'name': 'MD Follow-Up Consultation', 'discipline': 'Physiotherapy', 'structure': edited}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

        copy_ = ClinicalTemplate.objects.get(pk=copy_id)
        self.assertEqual((copy_.name, copy_.discipline), ('MD Follow-Up Consultation', 'Physiotherapy'))
        self.assertEqual(copy_.structure, edited)
        self.assertEqual(snapshot(ClinicalTemplate, original.pk), before)

    def test_editing_the_original_does_not_change_the_copy(self):
        original = self.note_template()
        copy_id = self.duplicate(original).data['id']
        before = snapshot(ClinicalTemplate, copy_id)
        r = self.api(self.world['A']['owner']).patch(
            f'{TEMPLATES}{original.pk}/', {'name': 'MD Initial Consultation (new wording)', 'discipline': 'Dentist'},
            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(snapshot(ClinicalTemplate, copy_id), before)

    def test_a_system_template_can_be_copied_into_the_clinic(self):
        system = ClinicalTemplate.objects.create(clinic=None, name='SOAP Note', category='SOAP', discipline='Medical Doctor',
                                                 structure=copy.deepcopy(STRUCTURE), is_system_template=True)
        before = snapshot(ClinicalTemplate, system.pk)
        r = self.duplicate(system)
        self.assertEqual(r.status_code, 201, r.data)
        copy_ = ClinicalTemplate.objects.get(pk=r.data['id'])
        self.assertEqual(copy_.name, 'SOAP Note Copy 1')
        self.assertEqual((copy_.clinic_id, copy_.is_system_template), (self.world['A']['main'].pk, False))
        self.assertEqual(copy_.structure, STRUCTURE)
        self.assertEqual(snapshot(ClinicalTemplate, system.pk), before)
        # The clinic can now edit its copy; the system template itself stays read-only.
        owner = self.api(self.world['A']['owner'])
        self.assertEqual(owner.patch(f'{TEMPLATES}{copy_.pk}/', {'description': 'Ours'}, format='json').status_code, 200)
        self.assertEqual(owner.patch(f'{TEMPLATES}{system.pk}/', {'description': 'Ours'}, format='json').status_code, 403)
        # Each customer numbers its own copies of the shared template.
        self.assertEqual(self.duplicate(system).data['name'], 'SOAP Note Copy 2')
        self.assertEqual(self.duplicate(system, fam='B').data['name'], 'SOAP Note Copy 1')

    def test_an_archived_template_can_be_copied_and_the_copy_is_active(self):
        archived = self.note_template(is_archived=True, is_active=False)
        r = self.duplicate(archived)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['is_active'], r.data['is_archived']), (True, False))
        archived.refresh_from_db()
        self.assertEqual((archived.is_active, archived.is_archived), (False, True))

    def test_an_old_version_is_copied_as_a_new_template(self):
        original = self.note_template()
        v2 = original.create_new_version(self.world['A']['owner'])
        r = self.duplicate(v2)
        self.assertEqual(r.status_code, 201, r.data)
        copy_ = ClinicalTemplate.objects.get(pk=r.data['id'])
        self.assertEqual((copy_.version, copy_.parent_template_id), (1, None))
        self.assertEqual(copy_.name, 'MD Initial Consultation Copy 1')


class NoteDuplicateAccessTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):

    def test_owner_and_practitioner_may_duplicate(self):
        original = self.note_template()
        for key in ('owner', 'practitioner'):
            with self.subTest(user=key):
                r = self.duplicate(original, self.world['A'][key])
                self.assertEqual(r.status_code, 201, r.data)

    def test_view_only_users_are_refused_and_nothing_is_created(self):
        original = self.note_template()
        for key in ('manager', 'front'):
            with self.subTest(user=key):
                r = self.duplicate(original, self.world['A'][key])
                self.assertEqual(r.status_code, 403, r.data)
                self.assertIn('permission', r.data['detail'])
        self.assertEqual(ClinicalTemplate.objects.filter(clinic=self.world['A']['main']).count(), 1)

    def test_the_check_follows_the_permission_group(self):
        w = self.world['A']
        original = self.note_template()
        for user, level, expected in ((w['manager'], 'edit', 201), (w['practitioner'], 'view', 403)):
            with self.subTest(user=user.email, level=level):
                group = PermissionGroup.objects.create(clinic=w['main'], name=f'Group {user.pk}', role_template='CUSTOM')
                FeaturePermission.objects.create(group=group, feature_key='manage_clinical', access_level=level)
                user.permission_group = group
                user.save(update_fields=['permission_group'])
                self.assertEqual(self.duplicate(original, user).status_code, expected)

    def test_not_signed_in(self):
        original = self.note_template()
        total = ClinicalTemplate.objects.count()
        r = self.api().post(f'{TEMPLATES}{original.pk}/duplicate/')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(ClinicalTemplate.objects.count(), total)

    def test_another_customers_template_is_not_found(self):
        a_template = self.note_template('A')
        total = ClinicalTemplate.objects.count()
        r = self.duplicate(a_template, fam='B')
        self.assertEqual(r.status_code, 404, r.data)
        self.assertEqual(ClinicalTemplate.objects.count(), total)

    def test_unknown_malformed_and_deleted_ids_are_not_found(self):
        gone = self.note_template(name='Deleted one', is_deleted=True)
        total = ClinicalTemplate.objects.count()
        owner = self.api(self.world['A']['owner'])
        for key in ('999999', 'abc', str(gone.pk)):
            with self.subTest(id=key):
                self.assertEqual(owner.post(f'{TEMPLATES}{key}/duplicate/').status_code, 404)
        self.assertEqual(ClinicalTemplate.objects.count(), total)

    def test_an_account_with_no_clinic_is_refused(self):
        original = self.note_template()
        orphan = self._user('orphan', 'OWNER', None, None)
        total = ClinicalTemplate.objects.count()
        client = APIClient()
        client.force_authenticate(orphan)
        r = client.post(f'{TEMPLATES}{original.pk}/duplicate/')
        self.assertEqual(r.status_code, 403, r.data)
        self.assertEqual(ClinicalTemplate.objects.count(), total)


class NoteDuplicateRetryTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):
    """Two copies made at the same moment may pick the same number; the database refuses the second, which looks again."""

    def stale_read_once(self):
        real, calls = template_copy._taken_names, []

        def read(model, clinic, stem):
            calls.append(1)
            return set() if len(calls) == 1 else real(model, clinic, stem)
        return mock.patch('apps.common.template_copy._taken_names', side_effect=read), calls

    def test_a_name_taken_in_the_meantime_is_skipped(self):
        original = self.note_template()
        self.note_template(name='MD Initial Consultation Copy 1')   # taken, but the first look misses it
        patch, calls = self.stale_read_once()
        with patch:
            r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'MD Initial Consultation Copy 2')
        self.assertEqual(len(calls), 2)

    def test_it_gives_up_with_409_when_the_name_stays_busy(self):
        original = self.note_template()
        self.note_template(name='MD Initial Consultation Copy 1')
        with mock.patch('apps.common.template_copy._taken_names', return_value=set()):
            r = self.duplicate(original)
        self.assertEqual(r.status_code, 409, r.data)
        self.assertEqual(ClinicalTemplate.objects.filter(clinic=self.world['A']['main']).count(), 2)

    def test_other_database_errors_are_not_hidden(self):
        original = self.note_template()
        with mock.patch.object(ClinicalTemplate.objects, 'create', side_effect=IntegrityError('boom')):
            with self.assertRaises(IntegrityError):
                original.duplicate(self.world['A']['owner'])


class NoteNameClashTests(NoteTemplateFixtureMixin, TemplateDuplicateBase):
    """Renaming a copy to a name the clinic already uses is refused on the name field, in words."""

    def test_renaming_to_a_used_name_is_refused(self):
        original = self.note_template()
        copy_id = self.duplicate(original).data['id']
        r = self.api(self.world['A']['owner']).patch(f'{TEMPLATES}{copy_id}/', {'name': original.name}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('already exists', r.data['name'][0])
        self.assertEqual(ClinicalTemplate.objects.get(pk=copy_id).name, 'MD Initial Consultation Copy 1')

    def test_creating_with_a_used_name_is_refused(self):
        self.note_template()
        total = ClinicalTemplate.objects.count()
        body = {'name': 'MD Initial Consultation', 'category': 'SOAP', 'structure': {'sections': []}}
        r = self.api(self.world['A']['owner']).post(TEMPLATES, body, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('name', r.data)
        self.assertEqual(ClinicalTemplate.objects.count(), total)

    def test_an_archived_templates_name_is_still_used(self):
        self.note_template(name='Old one', is_archived=True, is_active=False)
        mine = self.note_template(name='Mine')
        r = self.api(self.world['A']['owner']).patch(f'{TEMPLATES}{mine.pk}/', {'name': 'Old one'}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('name', r.data)

    def test_saving_a_template_under_its_own_name_is_fine(self):
        original = self.note_template()
        r = self.api(self.world['A']['owner']).put(
            f'{TEMPLATES}{original.pk}/',
            {'name': original.name, 'category': 'INITIAL', 'discipline': 'Medical Doctor', 'structure': STRUCTURE},
            format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_another_customers_name_does_not_count(self):
        self.note_template('A', name='Same name')
        body = {'name': 'Same name', 'category': 'SOAP', 'structure': {'sections': []}}
        self.assertEqual(self.api(self.world['B']['owner']).post(TEMPLATES, body, format='json').status_code, 201)
