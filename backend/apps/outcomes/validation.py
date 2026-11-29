"""
Validation of outcome-measure definitions (the master JSON) and of a patient's answers.

Definitions are data only: nothing in them is executed. Scoring uses the fixed methods in scoring.py.
"""
import re
from decimal import Decimal, InvalidOperation

from .catalogue import CATEGORIES

SCHEMA = 'malasakit.outcome-definition/1'
ITEM_TYPES = ('single_choice', 'multi_choice', 'yes_no', 'numeric', 'nrs', 'slider', 'text')
# The answer saved when a numeric question's own "does not apply" box is ticked. It is recorded but has no number.
NOT_APPLICABLE = 'not_applicable'
MAX_TEXT_ANSWER = 2000
NUMERIC_TYPES = ('numeric', 'nrs', 'slider')
SCORING_METHODS = ('sum', 'mean', 'percent_of_max', 'external')
SUBSCALE_METHODS = ('sum', 'mean', 'percent_of_max')
DIRECTIONS = ('higher_worse', 'higher_better')
LICENCE_CATEGORIES = ('A', 'B', 'C', 'D')
MISSING_RULES = ('invalid', 'prorate_mean', 'answered_only')
# Bounds a result band may set on a score: min / max include the number, above / below leave it out.
BAND_BOUNDS = ('min', 'max', 'above', 'below')
CODE_RE = re.compile(r'^[A-Z0-9][A-Z0-9_-]{1,39}$')
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+$')
ID_RE = re.compile(r'^[a-z][a-z0-9_]{0,39}$')


class DefinitionError(ValueError):
    """A definition is malformed. `errors` lists every problem found."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__('; '.join(self.errors))


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def has_option_ids(item):
    """True when the options of a single-choice item carry their own ids, so answers store the id, not the value."""
    return item['type'] == 'single_choice' and all('id' in o for o in item['options'])


def item_bounds(item):
    """(min, max) a single item can contribute to a score, as Decimals."""
    if item['type'] == 'single_choice':
        values = [_num(o['value']) for o in item['options']]
        return min(values), max(values)
    if item['type'] == 'yes_no':
        return Decimal(0), Decimal(1)
    if item['type'] == 'multi_choice':
        return Decimal(0), sum((_num(o['value']) for o in item['options']), Decimal(0))
    return _num(item['min']), _num(item['max'])


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _may_be_approved(licence):
    """
    Category A and D go through. B only with the owner's recorded permission, or with a recorded client decision to
    release it without that permission (client_decision: who decided, when and why). C never.
    """
    if licence['category'] in ('A', 'D'):
        return True
    if licence['category'] != 'B':
        return False
    confirmed = licence.get('permission_confirmed') is True and _text(licence.get('permission_note'))
    return confirmed or _text(licence.get('client_decision'))


def validate_definition(data):
    """Return the definition if valid, otherwise raise DefinitionError listing every problem."""
    errors = []
    if not isinstance(data, dict):
        raise DefinitionError(['The definition must be a JSON object.'])

    if data.get('schema') != SCHEMA:
        errors.append(f'schema must be "{SCHEMA}".')
    code = data.get('code')
    if not isinstance(code, str) or not CODE_RE.match(code):
        errors.append('code must be 2-40 characters: capital letters, digits, "_" or "-".')
    if not isinstance(data.get('version'), str) or not VERSION_RE.match(data['version']):
        errors.append('version must look like 1.0.0.')
    if not isinstance(data.get('name'), str) or not data['name'].strip():
        errors.append('name is required.')
    if data.get('category') not in CATEGORIES:
        errors.append(f'category must be one of {", ".join(CATEGORIES)}.')

    licence = data.get('licence')
    if not isinstance(licence, dict) or licence.get('category') not in LICENCE_CATEGORIES:
        errors.append('licence.category must be one of A, B, C, D.')
    elif not isinstance(licence.get('approved_for_production'), bool):
        errors.append('licence.approved_for_production must be true or false.')
    elif licence['approved_for_production'] and not _may_be_approved(licence):
        errors.append(
            'A category B or C instrument cannot be approved for production unless its permission is confirmed '
            '(category B with permission_confirmed true and a permission_note) or a client_decision is recorded.'
        )
    if isinstance(licence, dict) and 'client_decision' in licence and not _text(licence['client_decision']):
        errors.append('licence.client_decision must be text: who decided, when and why.')

    if 'instructions' in data and not isinstance(data['instructions'], str):
        errors.append('instructions must be text.')

    items = data.get('items')
    ids = []
    if not isinstance(items, list) or not items:
        errors.append('items must be a non-empty list.')
        items = []
    for index, item in enumerate(items):
        label = f'items[{index}]'
        if not isinstance(item, dict):
            errors.append(f'{label} must be an object.')
            continue
        item_id = item.get('id')
        if not isinstance(item_id, str) or not ID_RE.match(item_id):
            errors.append(f'{label}.id must be lowercase letters, digits or "_".')
        elif item_id in ids:
            errors.append(f'{label}.id "{item_id}" is used twice.')
        else:
            ids.append(item_id)
        label = f'item "{item_id}"'
        if item.get('type') not in ITEM_TYPES:
            errors.append(f'{label}: type must be one of {", ".join(ITEM_TYPES)}.')
            continue
        if not isinstance(item.get('prompt'), str) or not item['prompt'].strip():
            errors.append(f'{label}: prompt is required.')
        if 'title' in item and (not isinstance(item['title'], str) or not item['title'].strip()):
            errors.append(f'{label}: title must be text.')
        if not isinstance(item.get('required', True), bool):
            errors.append(f'{label}: required must be true or false.')
        if 'lead' in item and (not isinstance(item['lead'], str) or not item['lead'].strip()):
            errors.append(f'{label}: lead must be text.')
        if 'not_applicable' in item:
            if item['type'] not in NUMERIC_TYPES + ('single_choice',):
                errors.append(f'{label}: only a numeric or single-choice question can have a "does not apply" box.')
            elif not isinstance(item['not_applicable'], str) or not item['not_applicable'].strip():
                errors.append(f'{label}: not_applicable must be the text shown beside the box.')
        if item['type'] in ('single_choice', 'multi_choice'):
            options = item.get('options')
            if not isinstance(options, list) or len(options) < 2:
                errors.append(f'{label}: at least two options are required.')
            else:
                _validate_options(options, label, errors)
                if item['type'] == 'multi_choice':
                    if not all(isinstance(o, dict) and 'id' in o for o in options):
                        errors.append(f'{label}: every option of a tick-box question needs an id.')
                    if any(isinstance(o, dict) and (_num(o.get('value')) or 0) < 0 for o in options):
                        errors.append(f'{label}: tick-box options cannot score below zero.')
        elif item['type'] in NUMERIC_TYPES:
            low, high, step = _num(item.get('min')), _num(item.get('max')), _num(item.get('step', 1))
            if low is None or high is None or step is None:
                errors.append(f'{label}: min, max and step must be numbers.')
            elif low >= high:
                errors.append(f'{label}: min must be below max.')
            elif step <= 0:
                errors.append(f'{label}: step must be above zero.')
            elif (high - low) % step != 0:
                errors.append(f'{label}: max minus min must be a whole number of steps.')
            anchors = item.get('anchors')
            if anchors is not None and not (isinstance(anchors, dict) and all(isinstance(v, str) for v in anchors.values())):
                errors.append(f'{label}: anchors must map names to text.')

    scoring = data.get('scoring')
    if not isinstance(scoring, dict):
        errors.append('scoring is required.')
    else:
        _validate_scoring(scoring, items, ids, errors)

    if data.get('interpretation') is not None:
        _validate_interpretation(data['interpretation'], scoring, errors)

    if errors:
        raise DefinitionError(errors)
    return data


def _validate_options(options, label, errors):
    """
    Options need a numeric value and a label. Without ids, the value is the answer, so each value is used once.
    With an id on every option, the id is the answer and several options may score the same value.
    """
    with_ids = [o for o in options if isinstance(o, dict) and 'id' in o]
    if with_ids and len(with_ids) != len(options):
        errors.append(f'{label}: give every option an id, or none of them.')
    seen_values, seen_ids = [], []
    for option in options:
        if isinstance(option, dict) and 'group' in option and not _text(option['group']):
            errors.append(f'{label}: an option group must be text (the heading it is shown under).')
        value = _num(option.get('value')) if isinstance(option, dict) else None
        if value is None or not isinstance(option.get('label'), str) or not option['label'].strip():
            errors.append(f'{label}: every option needs a numeric value and a label.')
            continue
        if with_ids:
            if 'id' not in option:
                continue
            option_id = option['id']
            if not isinstance(option_id, str) or not ID_RE.match(option_id):
                errors.append(f'{label}: option ids must be lowercase letters, digits or "_".')
            elif option_id in seen_ids:
                errors.append(f'{label}: option id "{option_id}" is used twice.')
            else:
                seen_ids.append(option_id)
        elif value in seen_values:
            errors.append(f'{label}: option value {value} is used twice.')
        else:
            seen_values.append(value)


def _validate_interpretation(interpretation, scoring, errors):
    """
    Result bands: data only, never a formula. Each band lists conditions on the total or a subscale; all of a band's
    conditions must hold and the first matching band wins (see scoring.py).
    """
    if not isinstance(interpretation, dict):
        errors.append('interpretation must be an object or null.')
        return
    scoring = scoring if isinstance(scoring, dict) else {}
    if scoring.get('method') == 'external':
        errors.append('scoring.method "external" cannot have interpretation bands.')
        return

    def is_text(value):
        return isinstance(value, str) and bool(value.strip())

    for key in ('label', 'source'):
        if not is_text(interpretation.get(key)):
            errors.append(f'interpretation.{key} is required.')
    bands = interpretation.get('bands')
    if not isinstance(bands, list) or not bands:
        errors.append('interpretation.bands must be a non-empty list.')
        return
    scores = ['total'] + [s.get('id') for s in scoring.get('subscales') or [] if isinstance(s, dict)]
    for index, band in enumerate(bands):
        where = f'interpretation.bands[{index}]'
        if not isinstance(band, dict) or not is_text(band.get('label')):
            errors.append(f'{where} needs a label.')
            continue
        conditions = band.get('when')
        if not isinstance(conditions, list) or not conditions:
            errors.append(f'{where}.when must be a non-empty list.')
            continue
        for condition in conditions:
            if not isinstance(condition, dict):
                errors.append(f'{where}.when entries must be objects.')
                continue
            if condition.get('score') not in scores:
                errors.append(f'{where}: score must be "total" or a subscale id.')
            unknown = [k for k in condition if k != 'score' and k not in BAND_BOUNDS]
            if unknown:
                errors.append(f'{where}: unknown keys: {", ".join(map(str, unknown))}.')
            bounds = [condition[k] for k in BAND_BOUNDS if k in condition]
            if not bounds:
                errors.append(f'{where}: each condition needs at least one of {", ".join(BAND_BOUNDS)}.')
            elif any(isinstance(b, bool) or not isinstance(b, (int, float)) for b in bounds):
                errors.append(f'{where}: bounds must be numbers.')


def _validate_scoring(scoring, items, ids, errors):
    method = scoring.get('method')
    if method not in SCORING_METHODS:
        errors.append(f'scoring.method must be one of {", ".join(SCORING_METHODS)}.')
        return
    if scoring.get('direction') not in DIRECTIONS:
        errors.append('scoring.direction must be "higher_worse" or "higher_better".')

    texts = [i.get('id') for i in items if isinstance(i, dict) and i.get('type') == 'text']

    def check_items(listed, where):
        if not isinstance(listed, list) or not listed:
            errors.append(f'{where}.items must be a non-empty list.')
            return
        unknown = [i for i in listed if i not in ids]
        if unknown:
            errors.append(f'{where}.items refers to unknown items: {", ".join(map(str, unknown))}.')
        if any(i in texts for i in listed):
            errors.append(f'{where}.items cannot include a text item; text is never scored.')

    if method == 'external':
        if scoring.get('subscales') or scoring.get('items'):
            errors.append('scoring.method "external" cannot list items or subscales.')
        return

    check_items(scoring.get('items'), 'scoring')
    reverse = scoring.get('reverse_items', [])
    if not isinstance(reverse, list) or any(r not in (scoring.get('items') or []) for r in reverse):
        errors.append('scoring.reverse_items must be a subset of scoring.items.')
    elif any(isinstance(i, dict) and i.get('type') == 'multi_choice' and i.get('id') in reverse for i in items):
        errors.append('scoring.reverse_items cannot include a tick-box question.')

    _check_missing(scoring.get('missing', {'max_missing': 0, 'rule': 'invalid'}), method, 'scoring', errors)
    for flag in ('total_needs_subscales', 'total_from_subscales'):
        if not isinstance(scoring.get(flag, False), bool):
            errors.append(f'scoring.{flag} must be true or false.')
    if scoring.get('total_from_subscales') and not scoring.get('subscales'):
        errors.append('scoring.total_from_subscales needs subscales.')
    if 'total_name' in scoring and not _text(scoring['total_name']):
        errors.append('scoring.total_name must be text: what the main score is called.')
    weights = scoring.get('weights', {})
    scored = set(scoring.get('items') or []).union(*[set(s.get('items') or []) for s in scoring.get('subscales') or [] if isinstance(s, dict)])
    if not isinstance(weights, dict) or any(k not in scored for k in weights):
        errors.append('scoring.weights must map scored item ids to numbers.')
    elif any(_num(w) is None or _num(w) <= 0 for w in weights.values()):
        errors.append('scoring.weights must be numbers above zero.')

    for sub in scoring.get('subscales', []) or []:
        where = f'subscale "{sub.get("id") if isinstance(sub, dict) else sub}"'
        if not isinstance(sub, dict) or not isinstance(sub.get('id'), str) or not isinstance(sub.get('name'), str):
            errors.append('every subscale needs an id and a name.')
            continue
        if sub.get('method', 'sum') not in SUBSCALE_METHODS:
            errors.append(f'{where}: method must be one of {", ".join(SUBSCALE_METHODS)}.')
        check_items(sub.get('items'), where)
        if 'missing' in sub:
            _check_missing(sub['missing'], sub.get('method', 'sum'), where, errors)


def _check_missing(missing, method, where, errors):
    max_missing = missing.get('max_missing') if isinstance(missing, dict) else None
    rule = missing.get('rule') if isinstance(missing, dict) else None
    if not isinstance(max_missing, int) or isinstance(max_missing, bool) or max_missing < 0:
        errors.append(f'{where}.missing.max_missing must be a whole number, 0 or more.')
    elif rule not in MISSING_RULES:
        errors.append(f'{where}.missing.rule must be one of {", ".join(MISSING_RULES)}.')
    elif max_missing > 0 and rule == 'invalid':
        errors.append(f'{where}.missing.rule "invalid" cannot allow missing answers; use max_missing 0.')
    elif rule == 'answered_only' and method == 'sum':
        errors.append(f'{where}.missing.rule "answered_only" needs method mean or percent_of_max: a total of only some answers is not comparable.')


def validate_answers(definition, answers):
    """
    Check a patient's answers against the definition. Returns the cleaned answers (Decimal-free JSON values)
    or raises DefinitionError. Missing required items are reported; optional items may be left out.
    """
    errors = []
    if not isinstance(answers, dict):
        raise DefinitionError(['answers must be an object keyed by item id.'])
    items = {i['id']: i for i in definition['items']}
    cleaned = {}

    for key in answers:
        if key not in items:
            errors.append(f'"{key}" is not an item of this measure.')

    for item_id, item in items.items():
        value = answers.get(item_id)
        if item['type'] == 'text' and isinstance(value, str):
            value = value.strip()
        if value is None or value == '' or (item['type'] == 'multi_choice' and value == []):
            if item.get('required', True):
                errors.append(f'"{item_id}" needs an answer.')
            continue
        kind = item['type']
        if kind == 'text':
            if not isinstance(value, str):
                errors.append(f'"{item_id}" must be text.')
            elif len(value) > MAX_TEXT_ANSWER:
                errors.append(f'"{item_id}" must be {MAX_TEXT_ANSWER} characters or fewer.')
            else:
                cleaned[item_id] = value
        elif kind == 'multi_choice':
            allowed = [o['id'] for o in item['options']]
            if not isinstance(value, list) or any(not isinstance(v, str) or v not in allowed for v in value):
                errors.append(f'"{item_id}" is not one of the available options.')
            else:
                cleaned[item_id] = [option_id for option_id in allowed if option_id in value]
        elif 'not_applicable' in item and value == NOT_APPLICABLE:
            cleaned[item_id] = value
        elif kind == 'yes_no':
            if not isinstance(value, bool):
                errors.append(f'"{item_id}" must be yes or no.')
            else:
                cleaned[item_id] = value
        elif kind == 'single_choice' and has_option_ids(item):
            if not isinstance(value, str) or value not in [o['id'] for o in item['options']]:
                errors.append(f'"{item_id}" is not one of the available options.')
            else:
                cleaned[item_id] = value
        elif kind == 'single_choice':
            number = _num(value)
            allowed = [_num(o['value']) for o in item['options']]
            if number is None or number not in allowed:
                errors.append(f'"{item_id}" is not one of the available options.')
            else:
                cleaned[item_id] = _plain(number)
        else:
            number = _num(value)
            low, high, step = _num(item['min']), _num(item['max']), _num(item.get('step', 1))
            if number is None:
                errors.append(f'"{item_id}" must be a number.')
            elif not (low <= number <= high):
                errors.append(f'"{item_id}" must be between {_plain(low)} and {_plain(high)}.')
            elif (number - low) % step != 0:
                errors.append(f'"{item_id}" must move in steps of {_plain(step)} from {_plain(low)}.')
            else:
                cleaned[item_id] = _plain(number)

    if errors:
        raise DefinitionError(errors)
    return cleaned


def _plain(number):
    """Decimal -> int when whole, else float, so JSON stays readable."""
    return int(number) if number == number.to_integral_value() else float(number)
