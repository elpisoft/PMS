"""Client concern 12 (2026-12-29): the "Editing approvals" permission.

It decides who may approve or reject a request to edit a finalised note or letter, and who may change the revision
period. The Owner always may. Branch Manager groups start with Edit, so the client's example (the Branch Manager
approves) works at once; front desk, practitioners and finance start with none; a read-only user may look. The Owner can
change any group's level in Setup, Users, Permissions.

Existing groups have no row for a new key, and a group answers "none" for a key it has no row for, so migration 0031 gives
every existing group the row its template should have. These tests run that function on the test database.
"""
import importlib

from django.apps import apps as django_apps
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import DEFAULT_PERMISSIONS, FEATURE_KEYS, FeaturePermission, PermissionGroup, User
from apps.clinics.models import Clinic

KEY = 'record_edit_approvals'
GROUPS = '/api/permission-groups/'
PHONE = '+639171234567'


def migration():
    return importlib.import_module('apps.accounts.migrations.0031_record_edit_approvals_permission')


class Base(TestCase):

    def setUp(self):
        self.clinic = Clinic.objects.create(name='Syn Main')
        self.owner = self.user('owner@example.invalid', 'OWNER')

    def user(self, email, role, **extra):
        return User.objects.create_user(email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
                                        clinic=self.clinic, clinic_branch=self.clinic, role=role, phone=PHONE, **extra)

    def group(self, template):
        return PermissionGroup.objects.get(clinic=self.clinic, role_template=template, is_system_template=True)


class DefaultsTests(Base):

    def test_the_key_is_a_feature_with_a_readable_label(self):
        self.assertIn(KEY, FEATURE_KEYS)
        labels = {row['key']: row['label'] for row in APIClient_for(self.owner).get(f'{GROUPS}feature-keys/').data}
        self.assertEqual(labels[KEY], 'Editing approvals')

    def test_role_defaults(self):
        self.assertEqual(DEFAULT_PERMISSIONS['OWNER'][KEY], 'edit')
        self.assertEqual(DEFAULT_PERMISSIONS['BRANCH_MANAGER'][KEY], 'edit')
        self.assertEqual(DEFAULT_PERMISSIONS['READ_ONLY'][KEY], 'view')
        for role in ('FRONTDESK', 'PRACTITIONER', 'FINANCE'):
            with self.subTest(role=role):
                self.assertEqual(DEFAULT_PERMISSIONS[role][KEY], 'none')

    def test_a_new_clinics_system_groups_carry_the_row(self):
        for template, level in (('OWNER', 'edit'), ('BRANCH_MANAGER', 'edit'),
                                ('FRONTDESK', 'none'), ('PRACTITIONER', 'none'), ('FINANCE', 'none')):
            with self.subTest(template=template):
                self.assertEqual(self.group(template).get_permission(KEY), level)
                self.assertTrue(FeaturePermission.objects.filter(group=self.group(template), feature_key=KEY).exists())

    def test_users_without_a_group_fall_back_to_their_role(self):
        cases = (('OWNER', True, True), ('BRANCH_MANAGER', True, True), ('READ_ONLY', True, False),
                 ('STAFF', False, False), ('PRACTITIONER', False, False), ('FINANCE', False, False))
        for role, can_view, can_edit in cases:
            with self.subTest(role=role):
                user = self.user(f'role-{role.lower()}@example.invalid', role)
                self.assertEqual(user.has_feature_permission(KEY, 'view'), can_view)
                self.assertEqual(user.has_feature_permission(KEY, 'edit'), can_edit)

    def test_a_group_decides_for_its_members(self):
        manager = self.user('bm@example.invalid', 'BRANCH_MANAGER')
        self.assertTrue(manager.has_feature_permission(KEY, 'edit'))
        group = PermissionGroup.objects.create(clinic=self.clinic, name='Managers without approvals', role_template='CUSTOM')
        FeaturePermission.objects.create(group=group, feature_key=KEY, access_level='none')
        manager.permission_group = group
        manager.save(update_fields=['permission_group'])
        manager = User.objects.get(pk=manager.pk)
        self.assertFalse(manager.has_feature_permission(KEY, 'view'))

    def test_a_group_with_no_row_answers_none(self):
        group = PermissionGroup.objects.create(clinic=self.clinic, name='Old group', role_template='CUSTOM')
        self.assertEqual(group.get_permission(KEY), 'none')


class BackFillTests(Base):
    """Migration 0031 on groups that were saved before the key existed."""

    def forget_the_row(self):
        FeaturePermission.objects.filter(feature_key=KEY).delete()

    def test_every_group_gets_the_row_its_template_should_have(self):
        custom = PermissionGroup.objects.create(clinic=self.clinic, name='Custom group', role_template='CUSTOM')
        reader = PermissionGroup.objects.create(clinic=self.clinic, name='Read only', role_template='READ_ONLY')
        self.forget_the_row()
        self.assertEqual(self.group('BRANCH_MANAGER').get_permission(KEY), 'none')          # the problem the migration solves

        migration().add_permission_rows(django_apps, None)

        for template, level in (('OWNER', 'edit'), ('BRANCH_MANAGER', 'edit'),
                                ('FRONTDESK', 'none'), ('PRACTITIONER', 'none'), ('FINANCE', 'none')):
            with self.subTest(template=template):
                self.assertEqual(self.group(template).get_permission(KEY), level)
        self.assertEqual(reader.get_permission(KEY), 'view')
        self.assertEqual(custom.get_permission(KEY), 'none')                                   # custom groups start closed

    def test_a_row_the_owner_already_set_is_never_overwritten(self):
        manager_group = self.group('BRANCH_MANAGER')
        FeaturePermission.objects.filter(group=manager_group, feature_key=KEY).update(access_level='view')
        migration().add_permission_rows(django_apps, None)
        self.assertEqual(manager_group.get_permission(KEY), 'view')

    def test_running_it_twice_changes_nothing(self):
        self.forget_the_row()
        migration().add_permission_rows(django_apps, None)
        first = sorted(FeaturePermission.objects.filter(feature_key=KEY).values_list('group_id', 'access_level'))
        migration().add_permission_rows(django_apps, None)
        self.assertEqual(sorted(FeaturePermission.objects.filter(feature_key=KEY).values_list('group_id', 'access_level')), first)

    def test_the_migration_can_be_reversed(self):
        migration().remove_permission_rows(django_apps, None)
        self.assertFalse(FeaturePermission.objects.filter(feature_key=KEY).exists())


def APIClient_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client
