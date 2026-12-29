"""
Give every discipline that practitioners already carry a row in the new clinic list (client concern 6, 2026-12-25).

Until now a clinic's own discipline existed only in the browser that created it ("Create Discipline" kept its name in
local storage); the server stored just the code on the practitioner. Without a row, that code would be refused the next
time the practitioner is saved. This migration adds one row per code per clinic, named from the code in title case
("MRI_TECHNICIAN" becomes "Mri Technician"). The original capitals and punctuation were never sent to the server, so
the Owner can rename them in Manage. Nothing is changed or removed on any practitioner.
"""
import re

from django.db import migrations

# Written out here, not imported: a migration must keep working if the live list ever changes.
BUILT_IN_CODES = {
    'OCCUPATIONAL_THERAPY',
    'SPEECH_LANGUAGE_PATHOLOGIST',
    'PHYSICAL_THERAPY',
    'OSTEOPATHY',
    'DENTISTRY',
    'MD_GENERAL_PRACTITIONER',
}


def readable(code):
    words = [word.capitalize() for word in re.split(r'[_\s]+', code.strip()) if word]
    return (' '.join(words) or code)[:50]


def recover_saved_disciplines(apps, schema_editor):
    Clinic = apps.get_model('clinics', 'Clinic')
    Practitioner = apps.get_model('clinics', 'Practitioner')
    ClinicDiscipline = apps.get_model('clinics', 'ClinicDiscipline')

    parent_of = dict(Clinic.objects.values_list('id', 'parent_clinic_id'))

    def main_clinic_id(clinic_id):
        seen = set()
        while parent_of.get(clinic_id) is not None and clinic_id not in seen:
            seen.add(clinic_id)
            clinic_id = parent_of[clinic_id]
        return clinic_id

    wanted = set()
    saved = Practitioner.objects.exclude(discipline='').values_list('clinic_id', 'discipline').distinct()
    for clinic_id, code in saved:
        code = (code or '').strip()
        if code and code not in BUILT_IN_CODES:
            wanted.add((main_clinic_id(clinic_id), code))

    for clinic_id, code in sorted(wanted):
        ClinicDiscipline.objects.get_or_create(
            clinic_id=clinic_id,
            code=code,
            defaults={'label': readable(code), 'is_active': True},
        )


class Migration(migrations.Migration):

    dependencies = [
        ('clinics', '0026_clinic_disciplines'),
    ]

    operations = [
        # Going back leaves the rows in place; they are harmless and the table is dropped with 0026.
        migrations.RunPython(recover_saved_disciplines, migrations.RunPython.noop),
    ]
