"""
Disciplines: the six built-in ones, and each clinic's own (client concern 6, 2026-12-25).

A practitioner's discipline is saved as a short code ("PHYSICAL_THERAPY"). The six built-in codes are the same for every
clinic. A clinic can add its own, kept in `ClinicDiscipline`: they belong to the main clinic, are shared by all of its
branches, and never appear for another clinic. A saved code is never changed, so a clinic can rename a discipline
without touching the practitioners and services that use it.

The model module is imported inside the functions on purpose: `clinics.services.models` imports this module for the
built-in list, and `clinics.models` is not loaded yet at that point.
"""
import re

# The disciplines every clinic has. Their codes are saved on practitioners and services, so they never change.
BUILT_IN_DISCIPLINES = [
    ('OCCUPATIONAL_THERAPY',        'Occupational Therapy'),
    ('SPEECH_LANGUAGE_PATHOLOGIST', 'Speech Language Pathologist'),
    ('PHYSICAL_THERAPY',            'Physical Therapy'),
    ('OSTEOPATHY',                  'Osteopathy'),
    ('DENTISTRY',                   'Dentistry'),
    ('MD_GENERAL_PRACTITIONER',     'MD: General Practitioner'),
]
BUILT_IN_CODES = {code for code, _ in BUILT_IN_DISCIPLINES}

# The columns that hold a discipline are 50 characters wide; the name box in the staff form stops at the same length.
DISCIPLINE_CODE_MAX_LENGTH = 50
DISCIPLINE_NAME_MAX_LENGTH = 50

UNKNOWN_DISCIPLINE = "That discipline is not in your clinic's list. Choose one from the list."


def clean_name(name) -> str:
    """The name as a person typed it, with the spaces tidied: '  Sports   Medicine ' becomes 'Sports Medicine'."""
    return ' '.join(str(name or '').split())


def code_for_name(name) -> str:
    """
    The code a new discipline gets from its name: 'Sports Medicine' becomes 'SPORTS_MEDICINE'.
    Same rule as the staff form used before the list moved to the server, so a code saved earlier still matches.
    Returns '' when the name has no letters or numbers to build a code from.
    """
    code = re.sub(r'\s+', '_', clean_name(name).upper())
    return re.sub(r'[^A-Z0-9_]', '', code)[:DISCIPLINE_CODE_MAX_LENGTH]


def readable_code(code) -> str:
    """'SPORTS_MEDICINE' becomes 'Sports Medicine'. Used only when no name is known for a code."""
    return ' '.join(word.capitalize() for word in re.split(r'[_\s]+', str(code or '').strip()) if word)


def main_clinic_of(clinic):
    """The main clinic of any clinic or branch, or None."""
    return clinic.main_clinic if clinic is not None else None


def custom_disciplines(clinic):
    """Every discipline this clinic added, hidden ones included. Empty when there is no clinic."""
    from apps.clinics.models import ClinicDiscipline
    main = main_clinic_of(clinic)
    if main is None:
        return ClinicDiscipline.objects.none()
    return ClinicDiscipline.objects.filter(clinic=main)


def labels_for(clinic) -> dict:
    """code -> name for the built-in disciplines and every one this clinic added (hidden ones too)."""
    labels = dict(BUILT_IN_DISCIPLINES)
    labels.update({row.code: row.label for row in custom_disciplines(clinic)})
    return labels


def label_for(code, clinic=None, labels=None) -> str:
    """
    A readable name for a saved discipline code, or '' when there is none. Pass `labels` (from `labels_for`) when
    naming many codes so the clinic is read once. A code nobody knows is shown title-cased, never as the raw code.
    """
    code = str(code or '').strip()
    if not code:
        return ''
    known = labels if labels is not None else labels_for(clinic)
    return known.get(code) or readable_code(code)


def choices_for(clinic) -> list:
    """The disciplines to offer for a new choice: the built-in ones, then the clinic's own that are not hidden."""
    rows = [{'value': code, 'label': label} for code, label in BUILT_IN_DISCIPLINES]
    rows.extend(
        {'value': row.code, 'label': row.label}
        for row in custom_disciplines(clinic).filter(is_active=True).order_by('label')
    )
    return rows


def is_allowed(code, clinic, current='') -> bool:
    """
    May `code` be saved for this clinic? A built-in discipline, or one the clinic added and has not hidden. The value
    already saved on the record being edited (`current`) is always allowed, so saving an unrelated change never fails
    because the discipline was hidden or renamed since.
    """
    code = str(code or '').strip()
    if not code:
        return False
    if code in BUILT_IN_CODES or (current and code == str(current).strip()):
        return True
    return custom_disciplines(clinic).filter(code=code, is_active=True).exists()
