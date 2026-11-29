"""
Custom outcome measures: a clinic's own questionnaire, turned into the same definition format as the library, so
questionnaires, scoring, result bands, history, graphs, print and email work unchanged.

The builder sends only what a clinic may decide. Codes, versions, licence fields, option ids and score ranges are
set here, and the result is checked by validate_definition. Nothing in it is executed.

A saved version never changes: editing publishes the next version and deleting retires the measure, so results
already recorded keep exactly what was asked.
"""
import re
import secrets

from django.db import transaction
from django.utils import timezone

from .catalogue import CUSTOM_CATEGORY
from .models import ClinicOutcomeMeasure, OutcomeDefinition
from .services import CUSTOM_PREFIX
from .validation import ID_RE, SCHEMA, DefinitionError, _num, _plain, item_bounds, validate_definition

MAX_ITEMS = 100
MAX_OPTIONS = 20
MAX_SUBSCALES = 10
MAX_BANDS = 10
MAX_SCALE_STEPS = 20  # a numbered scale shows one button per step
MAX_NUMBER = 100000
METHODS = ('sum', 'mean', 'percent_of_max')
TYPES = ('single_choice', 'yes_no', 'nrs', 'slider', 'numeric', 'text')
BAND_SOURCE = 'Set by the clinic that created this measure.'
CONFIRM_MESSAGE = 'Confirm that your clinic wrote these questions or holds permission to use them.'

# The client's "Not Included" list: these need the rights holder's permission and cannot be recreated here.
# Short forms are matched with their capitals so ordinary words are not caught.
NOT_INCLUDED = (
    ('Oswestry Disability Index', r'(?i:oswestry)|\bODI\b'),
    ('Neck Disability Index', r'(?i:neck disability index)|\bNDI\b'),
    ('Lower Extremity Functional Scale', r'(?i:lower extremity functional)|\bLEFS\b'),
    ('DASH / QuickDASH', r'(?i:quick ?dash|disabilit(y|ies) of (the )?arm)|\bDASH\b'),
    ('Oxford Shoulder, Hip or Knee Score', r'(?i:oxford (shoulder|hip|knee))|\b(OSS|OHS|OKS)\b'),
    ('KOOS', r'\bKOOS\b|(?i:knee injury and osteoarthritis outcome)'),
    ('HOOS', r'\bHOOS\b|(?i:hip disability and osteoarthritis outcome)'),
)


def not_included_match(*texts):
    """The excluded instrument a name refers to, or None."""
    joined = ' '.join(texts)
    return next((label for label, pattern in NOT_INCLUDED if re.search(pattern, joined)), None)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _sequence(value):
    return value if isinstance(value, list) else []


def _text(value, limit, label, errors, required=False):
    if value is None:
        value = ''
    if not isinstance(value, str):
        errors.append(f'{label} must be text.')
        return ''
    value = value.strip()
    if required and not value:
        errors.append(f'{label} is required.')
    elif len(value) > limit:
        errors.append(f'{label} must be {limit} characters or fewer.')
    return value


def _number(value, label, errors):
    number = _num(value)
    if number is None or not number.is_finite() or abs(number) > MAX_NUMBER:
        errors.append(f'{label} must be a number between -{MAX_NUMBER} and {MAX_NUMBER}.')
        return None
    return _plain(number)


def _build_item(raw, position, errors):
    where = f'Question {position}'
    raw = _mapping(raw)
    kind = raw.get('type')
    if kind not in TYPES:
        errors.append(f'{where}: choose a question type.')
        return None
    item_id = raw.get('id') or f'q{position}'
    if not isinstance(item_id, str) or not ID_RE.match(item_id):
        errors.append(f'{where}: the question id is not valid.')
        return None
    item = {
        'id': item_id, 'type': kind, 'required': raw.get('required') is not False,
        'prompt': _text(raw.get('prompt'), 1000, f'{where}: the question', errors, required=True),
    }
    title = _text(raw.get('title'), 120, f'{where}: the heading', errors)
    if title:
        item['title'] = title

    if kind == 'single_choice':
        options = _sequence(raw.get('options'))
        if not 2 <= len(options) <= MAX_OPTIONS:
            errors.append(f'{where}: give between 2 and {MAX_OPTIONS} answers.')
            return None
        built = []
        for number, option in enumerate(options, 1):
            option = _mapping(option)
            label = _text(option.get('label'), 200, f'{where}, answer {number}: the text', errors, required=True)
            value = _number(option.get('value'), f'{where}, answer {number}: points', errors)
            # Every option has an id, so two answers may be worth the same points.
            built.append({'id': f'o{number}', 'value': value, 'label': label})
        item['options'] = built
    elif kind in ('nrs', 'slider', 'numeric'):
        low = _number(raw.get('min'), f'{where}: the lowest value', errors)
        high = _number(raw.get('max'), f'{where}: the highest value', errors)
        step = _number(raw.get('step', 1), f'{where}: the step', errors)
        if low is None or high is None or step is None:
            return None
        if kind == 'nrs':
            if any(not isinstance(n, int) for n in (low, high)):
                errors.append(f'{where}: a numbered scale uses whole numbers.')
            if high - low > MAX_SCALE_STEPS:
                errors.append(f'{where}: a numbered scale can have at most {MAX_SCALE_STEPS + 1} numbers; use a slider.')
                return None
            step = 1
        if low >= high:
            errors.append(f'{where}: the lowest value must be below the highest.')
            return None
        if step <= 0 or (_num(high) - _num(low)) % _num(step) != 0:
            errors.append(f'{where}: the range must be a whole number of steps.')
            return None
        item.update(min=low, max=high, step=step)
        anchors = {}
        for key, name in (('min', 'lowest'), ('mid', 'middle'), ('max', 'highest')):
            text = _text(_mapping(raw.get('anchors')).get(key), 80, f'{where}: the {name} label', errors)
            if text:
                anchors[key] = text
        if anchors:
            item['anchors'] = anchors
        unit = _text(raw.get('unit'), 20, f'{where}: the unit', errors)
        if unit:
            item['unit'] = unit
    return item


def _score_range(method, scored):
    """The smallest and largest score possible, used for the "out of" text and the graph."""
    if method == 'percent_of_max':
        return [0, 100]
    lows, highs = zip(*(item_bounds(item) for item in scored))
    low, high = sum(lows), sum(highs)
    if method == 'mean':
        low, high = low / len(scored), high / len(scored)
    return [_plain(round(low, 2)), _plain(round(high, 2))]


def _check_group(method, scored, where, errors):
    if method not in METHODS:
        errors.append(f'{where}: choose how the score is calculated.')
        return None
    low, high = _score_range(method, scored)
    if method == 'percent_of_max' and all(a == b for a, b in map(item_bounds, scored)):
        errors.append(f'{where}: a percentage needs answers worth different points.')
    return [low, high]


def build_definition(payload, *, code, version, owner_name, user):
    """The validated definition for what the builder sent. Raises DefinitionError listing every problem."""
    errors = []
    payload = _mapping(payload)
    if payload.get('confirm_rights') is not True:
        errors.append(CONFIRM_MESSAGE)
    name = _text(payload.get('name'), 200, 'The name', errors, required=True)
    if name and len(name) < 3:
        errors.append('The name must be at least 3 characters.')
    abbreviation = _text(payload.get('abbreviation'), 40, 'The short name', errors)
    excluded = not_included_match(name, abbreviation)
    if excluded:
        errors.append(
            f'"{excluded}" is on the list of measures that need the rights holder\'s permission, so it cannot be '
            'created here.'
        )
    description = _text(payload.get('description'), 500, 'The description', errors)
    instructions = _text(payload.get('instructions'), 2000, 'The instructions', errors)

    raw_items = _sequence(payload.get('items'))
    if not 1 <= len(raw_items) <= MAX_ITEMS:
        errors.append(f'Add between 1 and {MAX_ITEMS} questions.')
        raise DefinitionError(errors)
    items, scored, reverse = [], [], []
    for position, raw in enumerate(raw_items, 1):
        item = _build_item(raw, position, errors)
        if item is None:
            continue
        if any(other['id'] == item['id'] for other in items):
            errors.append(f'Question {position}: the question id is used twice.')
        items.append(item)
        if item['type'] != 'text' and _mapping(raw).get('scored') is not False:
            scored.append(item)
            if _mapping(raw).get('reverse') is True:
                reverse.append(item['id'])
    if errors:
        raise DefinitionError(errors)
    if not scored:
        raise DefinitionError(['Include at least one question in the score.'])

    rules = _mapping(payload.get('scoring'))
    method, direction = rules.get('method'), rules.get('direction')
    if direction not in ('higher_worse', 'higher_better'):
        errors.append('Choose whether a higher score is better or worse.')
    total_range = _check_group(method, scored, 'Scoring', errors)
    allowed_missing = rules.get('max_missing', 0)
    if not isinstance(allowed_missing, int) or isinstance(allowed_missing, bool) or not 0 <= allowed_missing < len(scored):
        errors.append('The unanswered questions allowed must be 0 or more, and fewer than the scored questions.')
        allowed_missing = 0
    scoring = {
        'method': method, 'direction': direction, 'items': [i['id'] for i in scored], 'range': total_range,
        'missing': {'max_missing': allowed_missing, 'rule': 'prorate_mean' if allowed_missing else 'invalid'},
    }
    if reverse:
        scoring['reverse_items'] = reverse

    by_id = {i['id']: i for i in scored}
    subscales = []
    raw_subscales = _sequence(rules.get('subscales'))
    if len(raw_subscales) > MAX_SUBSCALES:
        errors.append(f'At most {MAX_SUBSCALES} sub-scores.')
        raw_subscales = []
    for number, raw in enumerate(raw_subscales, 1):
        where = f'Sub-score {number}'
        raw = _mapping(raw)
        title = _text(raw.get('name'), 80, f'{where}: the name', errors, required=True)
        listed = [i for i in _sequence(raw.get('items')) if isinstance(i, str)]
        chosen = [by_id[i] for i in listed if i in by_id]
        if not chosen or len(chosen) != len(listed) or len(set(listed)) != len(listed):
            errors.append(f'{where}: choose its questions from those included in the score.')
            continue
        sub_method = raw.get('method', 'sum')
        sub_range = _check_group(sub_method, chosen, where, errors)
        subscales.append({'id': f's{number}', 'name': title, 'method': sub_method, 'items': listed, 'range': sub_range})
    if subscales:
        scoring['subscales'] = subscales

    interpretation = None
    raw_bands = _mapping(payload.get('interpretation'))
    if raw_bands.get('bands'):
        heading = _text(raw_bands.get('label'), 60, 'Result bands: the heading', errors) or 'Result'
        bands = _sequence(raw_bands.get('bands'))
        if len(bands) > MAX_BANDS:
            errors.append(f'At most {MAX_BANDS} result bands.')
            bands = []
        built = []
        scores = {'total'} | {s['id'] for s in subscales}
        for number, raw in enumerate(bands, 1):
            where = f'Result band {number}'
            raw = _mapping(raw)
            label = _text(raw.get('label'), 80, f'{where}: the name', errors, required=True)
            condition = {'score': raw.get('score') or 'total'}
            if condition['score'] not in scores:
                errors.append(f'{where}: choose the score it applies to.')
            for key, word in (('min', 'from'), ('max', 'to')):
                if raw.get(key) not in (None, ''):
                    condition[key] = _number(raw.get(key), f'{where}: "{word}"', errors)
            low, high = condition.get('min'), condition.get('max')
            if 'min' not in condition and 'max' not in condition:
                errors.append(f'{where}: give a "from" or a "to" score.')
            elif low is not None and high is not None and low > high:
                errors.append(f'{where}: "from" must not be above "to".')
            built.append({'label': label, 'when': [condition]})
        interpretation = {'label': heading, 'bands': built, 'source': BAND_SOURCE}
    if errors:
        raise DefinitionError(errors)

    return validate_definition({
        'schema': SCHEMA, 'code': code, 'version': version, 'name': name, 'abbreviation': abbreviation,
        'category': CUSTOM_CATEGORY, 'language': 'en', 'description': description, 'instructions': instructions,
        'licence': {
            'category': 'D', 'owner': owner_name,
            'notes': (
                f'Created in the clinic\'s own builder. User {user.pk} confirmed on {timezone.localdate().isoformat()} '
                'that the clinic wrote these questions or holds permission to use them.'
            ),
            'approved_for_production': True,
        },
        'sources': [], 'items': items, 'scoring': scoring, 'interpretation': interpretation, 'mcid': None,
    })


def _store(data, clinic, creator):
    return OutcomeDefinition.objects.create(
        code=data['code'], version=data['version'], name=data['name'], abbreviation=data['abbreviation'],
        category=data['category'], language=data['language'], definition=data, licence_category='D',
        licence_notes=data['licence']['notes'], platform_approved=True, clinic=clinic, created_by=creator,
    )


def custom_measures(clinic):
    """The clinic's custom measures that are not deleted, latest version of each, by name."""
    latest = {}
    for row in OutcomeDefinition.objects.filter(clinic=clinic, retired_at__isnull=True).order_by('created_at', 'id'):
        latest[row.code] = row
    return sorted(latest.values(), key=lambda row: row.name.lower())


def custom_measure(clinic, code):
    return next((row for row in custom_measures(clinic) if row.code == code), None)


def can_manage(user, definition):
    """Change or delete: the creator, an Owner or a Branch Manager, and only with Edit on outcome measures."""
    if definition.clinic_id is None or not user.has_feature_permission('outcome_measures', 'edit'):
        return False
    return bool(user.is_owner or user.is_branch_manager or definition.created_by_id == user.pk)


@transaction.atomic
def create_measure(*, user, clinic, payload):
    """Publish a new custom measure and switch it on for the clinic."""
    code = f'{CUSTOM_PREFIX}{clinic.pk}-{secrets.token_hex(4).upper()}'
    data = build_definition(payload, code=code, version='1.0.0', owner_name=clinic.name, user=user)
    row = _store(data, clinic, user)
    ClinicOutcomeMeasure.objects.update_or_create(clinic=clinic, code=code, defaults={'enabled': True, 'updated_by': user})
    return row


@transaction.atomic
def update_measure(*, user, current, payload):
    """Publish the next version. Returns the current one unchanged when nothing a patient or score sees differs."""
    rows = list(OutcomeDefinition.objects.select_for_update().filter(code=current.code, clinic_id=current.clinic_id))
    latest = max(rows, key=lambda row: int(row.version.split('.')[0]))
    version = f'{int(latest.version.split(".")[0]) + 1}.0.0'
    data = build_definition(payload, code=latest.code, version=version, owner_name=latest.clinic.name, user=user)
    ignored = ('version', 'licence')
    if {k: v for k, v in data.items() if k not in ignored} == {k: v for k, v in latest.definition.items() if k not in ignored}:
        return latest
    return _store(data, latest.clinic, latest.created_by)


def delete_measure(current):
    """Take a custom measure out of use. Its results, and the versions they point at, are kept."""
    OutcomeDefinition.objects.filter(code=current.code, clinic_id=current.clinic_id, retired_at__isnull=True).update(
        retired_at=timezone.now())
