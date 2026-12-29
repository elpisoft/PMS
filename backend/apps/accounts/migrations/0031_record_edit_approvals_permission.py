"""
Client concern 12 (2026-12-29): the new permission "Editing approvals" (feature key ``record_edit_approvals``).

A permission group answers "none" for a key it has never stored, so without this step every existing Branch Manager group
would lose the right the Owner decided they start with. The step gives each existing group the level its template gets in
``DEFAULT_PERMISSIONS``: Edit for the Owner and Branch Manager templates, View for Read-Only, None for the others
(Frontdesk, Practitioner, Finance, Custom). A group that already has the row is left alone, so running it twice changes
nothing, and the Owner can then change any group in Setup → Users → Permissions as usual.

The level lists are written out here, not imported, so this migration keeps its meaning if the defaults change later.
Legacy template codes (MANAGER, ADMIN_ASSISTANT) are treated as Branch Manager, as ``accounts.roles`` does.

Reverse: deletes the rows this step could have added (every ``record_edit_approvals`` row).
"""
from django.db import migrations

FEATURE_KEY = 'record_edit_approvals'

LEVEL_BY_TEMPLATE = {
    'OWNER': 'edit',
    'ADMIN': 'edit',
    'BRANCH_MANAGER': 'edit',
    'MANAGER': 'edit',
    'ADMIN_ASSISTANT': 'edit',
    'READ_ONLY': 'view',
}


def add_permission_rows(apps, schema_editor):
    PermissionGroup = apps.get_model('accounts', 'PermissionGroup')
    FeaturePermission = apps.get_model('accounts', 'FeaturePermission')

    have_row = set(
        FeaturePermission.objects.filter(feature_key=FEATURE_KEY).values_list('group_id', flat=True)
    )
    new_rows = [
        FeaturePermission(
            group_id=group_id,
            feature_key=FEATURE_KEY,
            access_level=LEVEL_BY_TEMPLATE.get(template, 'none'),
        )
        for group_id, template in PermissionGroup.objects.values_list('id', 'role_template')
        if group_id not in have_row
    ]
    FeaturePermission.objects.bulk_create(new_rows, batch_size=500)


def remove_permission_rows(apps, schema_editor):
    apps.get_model('accounts', 'FeaturePermission').objects.filter(feature_key=FEATURE_KEY).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0030_allow_several_branch_managers_per_clinic'),
    ]

    operations = [
        migrations.RunPython(add_permission_rows, remove_permission_rows),
    ]
