"""
Client concern 12 (2026-12-29), data part: give letters that already exist an author and a start date for their
revision period. The columns and the version table are made by 0005.

This is a separate migration on purpose. PostgreSQL refuses to create an index on a table whose rows were changed in the
same transaction while their foreign-key checks are still pending ("cannot CREATE INDEX ... because it has pending
trigger events"). Django creates the index for ``created_by`` at the end of the migration that adds the column, so
the update of ``created_by_id`` cannot run in that same migration. With no letters in the database the combined version
passed; on a database with letters it failed (production deployment, 2026-12-29).

Letters get an author where one can be known, in this order: the person recorded as having uploaded the letter's case
document (the case document made when the letter was generated, so this is the real writer of every letter made since
that sync was added), then the account of the letter's practitioner. A letter with neither stays without an author; the
Owner acts as the author of such a letter (see ``clinical_templates.record_editing``). A letter that is already signed or
sent gets ``issued_at`` from the time it was signed, else the time it was last sent (the earliest time the database still
knows), which starts its revision period. Only empty values are filled, so running it again changes nothing. No version
rows are written here: the first edit of a letter saves its original state as version 1 before anything changes.

Reverse: nothing is undone. The values stay, and 0005's reverse drops the columns.
"""
from django.db import migrations
from django.db.models import F, OuterRef, Subquery


def fill_author(apps, schema_editor):
    Letter = apps.get_model('letters', 'Letter')
    Practitioner = apps.get_model('clinics', 'Practitioner')
    CaseDocument = apps.get_model('records', 'CaseDocument')

    # 1. The person who uploaded the letter's case document.
    Letter.objects.filter(created_by__isnull=True).update(
        created_by_id=Subquery(
            CaseDocument.objects.filter(source_type='LETTER', source_id=OuterRef('pk'), uploaded_by__isnull=False)
            .order_by('id').values('uploaded_by_id')[:1]
        )
    )
    # 2. Otherwise the practitioner's account.
    Letter.objects.filter(created_by__isnull=True, practitioner__isnull=False).update(
        created_by_id=Subquery(Practitioner.objects.filter(pk=OuterRef('practitioner_id')).values('user_id')[:1])
    )


def fill_issued_at(apps, schema_editor):
    Letter = apps.get_model('letters', 'Letter')
    final = Letter.objects.filter(status__in=['FINAL', 'SENT'], issued_at__isnull=True)
    final.filter(signed_at__isnull=False).update(issued_at=F('signed_at'))
    final.filter(sent_at__isnull=False, issued_at__isnull=True).update(issued_at=F('sent_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('letters', '0005_letter_created_by_and_versions'),
        ('clinics', '0027_recover_saved_disciplines'),
        ('records', '0002_casedocument'),
    ]

    operations = [
        migrations.RunPython(fill_author, migrations.RunPython.noop),
        migrations.RunPython(fill_issued_at, migrations.RunPython.noop),
    ]
