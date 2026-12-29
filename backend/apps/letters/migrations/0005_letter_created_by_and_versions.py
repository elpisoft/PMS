"""
Client concern 12 (2026-12-29): who wrote a letter, and a saved copy of each state of it.

Adds ``Letter.created_by``, ``Letter.issued_at`` and the ``LetterVersion`` table. Structure only: the values for letters
that already exist are filled by 0006. They cannot be filled here, because PostgreSQL refuses to create the index for
``created_by`` (queued to the end of this migration) on a table whose rows this same migration has changed ("cannot
CREATE INDEX ... because it has pending trigger events"; production deployment, 2026-12-29). No version rows are written:
the first edit of a letter saves its original state as version 1 before anything changes.

Reverse: the author column and the version table are dropped; nothing else is touched.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('letters', '0004_letter_layout_addressee_letter_layout_date_and_more'),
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
    ]
