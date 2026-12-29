"""
Client concern 12 (2026-12-29): who wrote a letter, and a saved copy of each state of it.

Adds ``Letter.created_by``, ``Letter.issued_at`` and the ``LetterVersion`` table. Letters that already exist are given an author where one can
be known, in this order: the person recorded as having uploaded the letter's case document (the case document made when
the letter was generated, so this is the real writer of every letter made since that sync was added), then the account
of the letter's practitioner. A letter with neither stays without an author; the Owner acts as the author of such a
letter (see ``clinical_templates.record_editing``). A letter that is already signed or sent gets ``issued_at`` from the
time it was signed, else the time it was last sent (the earliest time the database still knows), which starts its
revision period. No version rows are written here: the first edit of a letter saves its original state as version 1
before anything changes.

Reverse: the author column and the version table are dropped; nothing else is touched.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import OuterRef, Subquery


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
    from django.db.models import F
    Letter = apps.get_model('letters', 'Letter')
    final = Letter.objects.filter(status__in=['FINAL', 'SENT'], issued_at__isnull=True)
    final.filter(signed_at__isnull=False).update(issued_at=F('signed_at'))
    final.filter(sent_at__isnull=False, issued_at__isnull=True).update(issued_at=F('sent_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('letters', '0004_letter_layout_addressee_letter_layout_date_and_more'),
        ('clinics', '0027_recover_saved_disciplines'),
        ('records', '0002_casedocument'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='letter',
            name='created_by',
            field=models.ForeignKey(blank=True, help_text='The author: the only user who may edit this letter (client concern 12).', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_letters', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='letter',
            name='issued_at',
            field=models.DateTimeField(blank=True, help_text='When the letter first became final. Starts its revision period; never changes afterwards.', null=True),
        ),
        migrations.CreateModel(
            name='LetterVersion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('version_number', models.PositiveIntegerField()),
                ('subject', models.CharField(max_length=255)),
                ('content_html', models.TextField(blank=True, default='')),
                ('layout_letter_head', models.BooleanField(default=True)),
                ('layout_remove_top_space', models.BooleanField(default=False)),
                ('layout_date', models.BooleanField(default=True)),
                ('layout_addressee', models.BooleanField(default=True)),
                ('status', models.CharField(choices=[('DRAFT', 'Draft'), ('FINAL', 'Final'), ('SENT', 'Sent')], default='DRAFT', max_length=10)),
                ('is_signed', models.BooleanField(default=False)),
                ('signed_at', models.DateTimeField(blank=True, null=True)),
                ('rendered_pdf', models.FileField(blank=True, max_length=255, null=True, upload_to='letters/pdfs/')),
                ('amendment_reason', models.TextField(blank=True, default='')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_letter_versions', to=settings.AUTH_USER_MODEL)),
                ('letter', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='versions', to='letters.letter')),
            ],
            options={
                'db_table': 'letter_versions',
                'ordering': ['-version_number'],
                'constraints': [models.UniqueConstraint(fields=('letter', 'version_number'), name='unique_letter_version')],
            },
        ),
        migrations.RunPython(fill_author, migrations.RunPython.noop),
        migrations.RunPython(fill_issued_at, migrations.RunPython.noop),
    ]
