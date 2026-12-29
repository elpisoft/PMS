"""
Client concern 9 (2026-12-26): a clinic may have several Branch Managers.

Drops the partial unique index `one_branch_manager_per_clinic` that 0027 added (one `is_managed` row per clinic) and
updates the help text of `is_managed`. Nothing is rewritten: every existing row stays as it is.

Reverse: puts the constraint back. That fails, with the database's own message, while any clinic still has two Branch
Managers; the Owner removes the extra manager first. 0026 and 0027 are not edited, so a database that has not applied
them yet still gets the same history (and 0026 still stops if a clinic has two managers *before* it is first applied).
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0029_user_personal_details'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='userbranchaccess',
            name='one_branch_manager_per_clinic',
        ),
        migrations.AlterField(
            model_name='userbranchaccess',
            name='is_managed',
            field=models.BooleanField(
                default=False,
                help_text='True when this user is one of the Branch Managers of this clinic. A clinic can have several '
                          'Branch Managers and a Branch Manager can manage several clinics (client concern 9, 2026-12-26). '
                          'Practitioner / staff assignments stay False.',
            ),
        ),
    ]
