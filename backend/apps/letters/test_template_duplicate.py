"""Client concern 10 (2026-12-26): duplicate a letter template.

POST /api/letters/templates/{id}/duplicate/ saves a copy as "<name> Copy N", under the same discipline, with the body,
header, footer, layout switches and merge fields copied and the original untouched. The copy is edited, renamed and
moved to another discipline through the ordinary update call, which must stay independent of the original.

Same two synthetic customers and rules as the note template tests (apps.clinical_templates.test_template_duplicate).
"""
from unittest import mock

from django.db import IntegrityError

from apps.clinical_templates.test_template_duplicate import LETTER_TEMPLATES, TemplateDuplicateBase, snapshot
from apps.common import template_copy
from apps.letters.models import LetterTemplate
from apps.accounts.models import FeaturePermission, PermissionGroup

# Every switch is set away from its default, so a copy that dropped one would show.
LETTER = dict(
    name='Medical Referral Letter', description='Refer a patient to a specialist', category='REFERRAL',
    discipline='Medical Doctor', layout_letter_head=False, layout_remove_top_space=True, layout_date=False,
    layout_addressee=False, content_html='<p>Dear {{recipient.name}},</p><p>Please see {{patient.full_name}}.</p>',
    header_html='<h1>Our header</h1>', footer_html='<p>Our footer</p>', include_logo=False, include_signature=False,
    merge_fields=['patient.full_name', 'recipient.name'],
)
LETTER_FIELDS = [f for f in LETTER if f != 'name']


class LetterTemplateFixtureMixin:
    def letter_template(self, fam='A', **override):
        w = self.world[fam]
        fields = dict(LETTER, clinic=w['main'], created_by=w['owner'])
        fields.update(override)
        return LetterTemplate.objects.create(**fields)

    def duplicate(self, template, user=None, fam='A'):
        return self.api(user or self.world[fam]['owner']).post(f'{LETTER_TEMPLATES}{template.pk}/duplicate/')


class LetterDuplicateNamingTests(LetterTemplateFixtureMixin, TemplateDuplicateBase):

    def test_first_duplicate_is_copy_1_under_the_same_discipline(self):
        original = self.letter_template()
        r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'Medical Referral Letter Copy 1')
        self.assertEqual(r.data['discipline'], 'Medical Doctor')
        self.assertEqual(r.data['category'], 'REFERRAL')
        self.assertNotEqual(r.data['id'], original.pk)

    def test_three_duplicates_are_copy_1_2_3(self):
        original = self.letter_template()
        names = [self.duplicate(original).data['name'] for _ in range(3)]
        self.assertEqual(names, ['Medical Referral Letter Copy 1', 'Medical Referral Letter Copy 2',
                                 'Medical Referral Letter Copy 3'])
        self.assertEqual(LetterTemplate.objects.filter(clinic=self.world['A']['main']).count(), 4)

    def test_a_copy_of_a_copy_continues_the_series(self):
        original = self.letter_template()
        copy_1 = self.duplicate(original).data
        self.assertEqual(self.duplicate(LetterTemplate.objects.get(pk=copy_1['id'])).data['name'],
                         'Medical Referral Letter Copy 2')
        self.assertEqual(self.duplicate(original).data['name'], 'Medical Referral Letter Copy 3')

    def test_the_smallest_free_number_is_used(self):
        original = self.letter_template()
        self.letter_template(name='Medical Referral Letter Copy 1')
        self.letter_template(name='Medical Referral Letter Copy 3')
        self.assertEqual(self.duplicate(original).data['name'], 'Medical Referral Letter Copy 2')
        self.assertEqual(self.duplicate(original).data['name'], 'Medical Referral Letter Copy 4')

    def test_a_renamed_copy_frees_its_number(self):
        original = self.letter_template()
        first = self.duplicate(original).data
        renamed = self.api(self.world['A']['owner']).patch(f"{LETTER_TEMPLATES}{first['id']}/",
                                                             {'name': 'Specialist Referral'}, format='json')
        self.assertEqual(renamed.status_code, 200, renamed.data)
        self.assertEqual(self.duplicate(original).data['name'], 'Medical Referral Letter Copy 1')

    def test_archived_deleted_and_older_version_names_are_taken(self):
        original = self.letter_template()
        self.letter_template(name='Medical Referral Letter Copy 1', is_active=False)
        self.letter_template(name='Medical Referral Letter Copy 2', is_deleted=True)
        self.letter_template(name='Medical Referral Letter Copy 3', version=2)
        r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'Medical Referral Letter Copy 4')

    def test_capitals_are_ignored_when_numbering(self):
        original = self.letter_template()
        self.letter_template(name='medical referral letter copy 1')
        self.assertEqual(self.duplicate(original).data['name'], 'Medical Referral Letter Copy 2')

    def test_a_long_name_is_shortened_to_fit(self):
        original = self.letter_template(name='L' * 200)
        names = [self.duplicate(original).data['name'] for _ in range(2)]
        for n, name in enumerate(names, start=1):
            self.assertLessEqual(len(name), 200)
            self.assertTrue(name.endswith(f' Copy {n}'), name)
        self.assertEqual(len(set(names)), 2)

    def test_numbers_are_counted_per_clinic(self):
        a, b = self.letter_template('A', name='Shared Name'), self.letter_template('B', name='Shared Name')
        self.assertEqual(self.duplicate(a, fam='A').data['name'], 'Shared Name Copy 1')
        self.assertEqual(self.duplicate(a, fam='A').data['name'], 'Shared Name Copy 2')
        self.assertEqual(self.duplicate(b, fam='B').data['name'], 'Shared Name Copy 1')

    def test_the_copy_is_listed_with_the_other_templates(self):
        original = self.letter_template()
        copy_id = self.duplicate(original).data['id']
        listed = {row['id'] for row in self.rows(self.api(self.world['A']['owner']).get(LETTER_TEMPLATES))}
        self.assertEqual(listed, {original.pk, copy_id})
        other = {row['id'] for row in self.rows(self.api(self.world['B']['owner']).get(LETTER_TEMPLATES))}
        self.assertFalse(other & {original.pk, copy_id})


class LetterDuplicateContentTests(LetterTemplateFixtureMixin, TemplateDuplicateBase):

    def test_everything_is_copied(self):
        w = self.world['A']
        original = self.letter_template(clinic_branch=w['branch'])
        copy_ = LetterTemplate.objects.get(pk=self.duplicate(original).data['id'])
        for field in LETTER_FIELDS:
            with self.subTest(field=field):
                self.assertEqual(getattr(copy_, field), LETTER[field])
        self.assertEqual(copy_.clinic_branch_id, w['branch'].pk)

    def test_the_copy_is_a_new_template_of_the_users_clinic(self):
        w = self.world['A']
        original = self.letter_template()
        copy_ = LetterTemplate.objects.get(pk=self.duplicate(original, w['practitioner']).data['id'])
        self.assertEqual((copy_.clinic_id, copy_.created_by_id), (w['main'].pk, w['practitioner'].pk))
        self.assertEqual((copy_.version, copy_.parent_template_id, copy_.is_active), (1, None, True))

    def test_the_original_is_not_changed(self):
        original = self.letter_template()
        before = snapshot(LetterTemplate, original.pk)
        for _ in range(2):
            self.duplicate(original)
        self.assertEqual(snapshot(LetterTemplate, original.pk), before)
        self.assertFalse(LetterTemplate.objects.filter(parent_template=original).exists())

    def test_the_merge_field_list_is_a_copy(self):
        original = self.letter_template()
        copy_ = original.duplicate(self.world['A']['owner'])
        # In memory on purpose: a reload from the database would hide a copy that shares the original's list.
        copy_.merge_fields.append('only.in.the.copy')
        self.assertEqual(original.merge_fields, LETTER['merge_fields'])
        self.assertIsNot(copy_.merge_fields, original.merge_fields)

    def test_rename_change_discipline_and_edit_the_body_without_touching_the_original(self):
        original = self.letter_template()
        before = snapshot(LetterTemplate, original.pk)
        copy_id = self.duplicate(original).data['id']
        r = self.api(self.world['A']['owner']).patch(
            f'{LETTER_TEMPLATES}{copy_id}/',
            {'name': 'Physio Referral Letter', 'discipline': 'Physiotherapy', 'content_html': '<p>Changed</p>',
             'include_logo': True}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        copy_ = LetterTemplate.objects.get(pk=copy_id)
        self.assertEqual((copy_.name, copy_.discipline, copy_.content_html, copy_.include_logo),
                         ('Physio Referral Letter', 'Physiotherapy', '<p>Changed</p>', True))
        self.assertEqual(snapshot(LetterTemplate, original.pk), before)

    def test_editing_the_original_does_not_change_the_copy(self):
        original = self.letter_template()
        copy_id = self.duplicate(original).data['id']
        before = snapshot(LetterTemplate, copy_id)
        r = self.api(self.world['A']['owner']).patch(
            f'{LETTER_TEMPLATES}{original.pk}/', {'content_html': '<p>New wording</p>', 'discipline': 'Dentist'},
            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(snapshot(LetterTemplate, copy_id), before)

    def test_an_inactive_template_can_be_copied_and_the_copy_is_active(self):
        archived = self.letter_template(is_active=False)
        r = self.duplicate(archived)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['is_active'])
        archived.refresh_from_db()
        self.assertFalse(archived.is_active)

    def test_an_old_version_is_copied_as_a_new_template(self):
        original = self.letter_template()
        v2 = original.create_new_version(self.world['A']['owner'])
        r = self.duplicate(v2)
        self.assertEqual(r.status_code, 201, r.data)
        copy_ = LetterTemplate.objects.get(pk=r.data['id'])
        self.assertEqual((copy_.version, copy_.parent_template_id), (1, None))
        self.assertEqual(copy_.name, 'Medical Referral Letter Copy 1')


class LetterDuplicateAccessTests(LetterTemplateFixtureMixin, TemplateDuplicateBase):

    def test_owner_and_practitioner_may_duplicate(self):
        original = self.letter_template()
        for key in ('owner', 'practitioner'):
            with self.subTest(user=key):
                self.assertEqual(self.duplicate(original, self.world['A'][key]).status_code, 201)

    def test_view_only_users_are_refused_and_nothing_is_created(self):
        original = self.letter_template()
        for key in ('manager', 'front'):
            with self.subTest(user=key):
                r = self.duplicate(original, self.world['A'][key])
                self.assertEqual(r.status_code, 403, r.data)
                self.assertIn('permission', r.data['detail'])
        self.assertEqual(LetterTemplate.objects.count(), 1)

    def test_the_check_follows_the_permission_group(self):
        w = self.world['A']
        original = self.letter_template()
        for user, level, expected in ((w['manager'], 'edit', 201), (w['practitioner'], 'view', 403)):
            with self.subTest(user=user.email, level=level):
                group = PermissionGroup.objects.create(clinic=w['main'], name=f'Group {user.pk}', role_template='CUSTOM')
                FeaturePermission.objects.create(group=group, feature_key='manage_clinical', access_level=level)
                user.permission_group = group
                user.save(update_fields=['permission_group'])
                self.assertEqual(self.duplicate(original, user).status_code, expected)

    def test_not_signed_in(self):
        original = self.letter_template()
        r = self.api().post(f'{LETTER_TEMPLATES}{original.pk}/duplicate/')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(LetterTemplate.objects.count(), 1)

    def test_another_clinics_template_is_not_found(self):
        a_template = self.letter_template('A')
        r = self.duplicate(a_template, fam='B')
        self.assertEqual(r.status_code, 404, r.data)
        self.assertEqual(LetterTemplate.objects.count(), 1)

    def test_unknown_malformed_and_deleted_ids_are_not_found(self):
        gone = self.letter_template(name='Deleted one', is_deleted=True)
        owner = self.api(self.world['A']['owner'])
        for key in ('999999', 'abc', str(gone.pk)):
            with self.subTest(id=key):
                self.assertEqual(owner.post(f'{LETTER_TEMPLATES}{key}/duplicate/').status_code, 404)
        self.assertEqual(LetterTemplate.objects.count(), 1)


class LetterDuplicateRetryTests(LetterTemplateFixtureMixin, TemplateDuplicateBase):
    """Two copies made at the same moment may pick the same number; the database refuses the second, which looks again."""

    def test_a_name_taken_in_the_meantime_is_skipped(self):
        original = self.letter_template()
        self.letter_template(name='Medical Referral Letter Copy 1')   # taken, but the first look misses it
        real, calls = template_copy._taken_names, []

        def read(model, clinic, stem):
            calls.append(1)
            return set() if len(calls) == 1 else real(model, clinic, stem)

        with mock.patch('apps.common.template_copy._taken_names', side_effect=read):
            r = self.duplicate(original)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['name'], 'Medical Referral Letter Copy 2')

    def test_it_gives_up_with_409_when_the_name_stays_busy(self):
        original = self.letter_template()
        self.letter_template(name='Medical Referral Letter Copy 1')
        with mock.patch('apps.common.template_copy._taken_names', return_value=set()):
            r = self.duplicate(original)
        self.assertEqual(r.status_code, 409, r.data)
        self.assertEqual(LetterTemplate.objects.filter(clinic=self.world['A']['main']).count(), 2)

    def test_other_database_errors_are_not_hidden(self):
        original = self.letter_template()
        with mock.patch.object(LetterTemplate.objects, 'create', side_effect=IntegrityError('boom')):
            with self.assertRaises(IntegrityError):
                original.duplicate(self.world['A']['owner'])


class LetterNameClashTests(LetterTemplateFixtureMixin, TemplateDuplicateBase):
    """A name the clinic already uses is refused on the name field. Before 2026-12-26 it was an HTTP 500."""

    def body(self, **override):
        return {'name': 'Brand new letter', 'content_html': '<p>Hello</p>', **override}

    def test_creating_with_a_used_name_is_refused_not_a_500(self):
        self.letter_template()
        r = self.api(self.world['A']['owner']).post(LETTER_TEMPLATES, self.body(name=LETTER['name']), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('already exists', r.data['name'][0])
        self.assertEqual(LetterTemplate.objects.count(), 1)

    def test_renaming_to_a_used_name_is_refused(self):
        original = self.letter_template()
        copy_id = self.duplicate(original).data['id']
        r = self.api(self.world['A']['owner']).patch(f'{LETTER_TEMPLATES}{copy_id}/', {'name': original.name},
                                                       format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('name', r.data)
        self.assertEqual(LetterTemplate.objects.get(pk=copy_id).name, 'Medical Referral Letter Copy 1')

    def test_an_inactive_templates_name_is_still_used(self):
        self.letter_template(name='Old one', is_active=False)
        mine = self.letter_template(name='Mine')
        r = self.api(self.world['A']['owner']).patch(f'{LETTER_TEMPLATES}{mine.pk}/', {'name': 'Old one'}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('name', r.data)

    def test_saving_a_template_under_its_own_name_is_fine(self):
        original = self.letter_template()
        r = self.api(self.world['A']['owner']).put(
            f'{LETTER_TEMPLATES}{original.pk}/', self.body(name=original.name), format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_another_clinics_name_does_not_count(self):
        self.letter_template('A', name='Same name')
        r = self.api(self.world['B']['owner']).post(LETTER_TEMPLATES, self.body(name='Same name'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
