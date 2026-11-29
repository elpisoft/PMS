"""
Server-side scoring. Only the fixed methods below exist; a definition cannot supply a formula.

  sum             total of the scored items
  mean            total divided by the number of items scored
  percent_of_max  total as a percentage of the largest total possible for the items scored
  external        the instrument is scored by its owner's service; nothing is computed here

Missing answers follow the definition's own rule: "invalid" (the score is not valid if any scored item is
missing), "prorate_mean" (up to max_missing items are replaced by the mean of the answered ones) or "answered_only"
(up to max_missing items may be left out and the score uses the answered ones alone: their mean, or their total as a
percentage of their own largest total). A subscale may set its own rule; otherwise it follows the total's. With
"total_needs_subscales", the total has no score while any subscale has none. A question answered with its "does not
apply" box counts as missing. A tick-box question counts the sum of the ticked options. "weights" multiply an item's
value (a function item counting half). With "total_from_subscales" the total is the sum of the subscale scores, valid
only when every subscale is. "total_name" says what the main score is called, for an instrument that reports separate
scores.

A definition may also name result bands ("interpretation"). The band is worked out here, from the computed scores,
and saved with the result.
"""
from decimal import Decimal

from .validation import NOT_APPLICABLE, _plain, has_option_ids, item_bounds


def _item_value(item, answer, reverse):
    """Numeric value an answer contributes, with reverse scoring applied."""
    if item['type'] == 'yes_no':
        value = Decimal(1 if answer else 0)
    elif item['type'] == 'multi_choice':
        value = sum((Decimal(str(o['value'])) for o in item['options'] if o['id'] in answer), Decimal(0))
    elif has_option_ids(item):
        value = Decimal(str(next(o['value'] for o in item['options'] if o['id'] == answer)))
    else:
        value = Decimal(str(answer))
    if reverse:
        low, high = item_bounds(item)
        value = low + high - value
    return value


def _score_group(item_ids, method, definition, answers, reverse_ids, missing):
    items = {i['id']: i for i in definition['items']}
    weights = {k: Decimal(str(w)) for k, w in (definition['scoring'].get('weights') or {}).items()}
    max_missing = missing.get('max_missing', 0)
    rule = missing.get('rule', 'invalid')

    values = {}
    for item_id in item_ids:
        if item_id in answers and answers[item_id] != NOT_APPLICABLE:
            values[item_id] = _item_value(items[item_id], answers[item_id], item_id in reverse_ids) * weights.get(item_id, 1)
    absent = [i for i in item_ids if i not in values]

    result = {'answered': len(values), 'missing': len(absent), 'valid': True, 'score': None}
    if not values or len(absent) > max_missing or (absent and rule == 'invalid'):
        result['valid'] = False
        return result

    total = sum(values.values(), Decimal(0))
    counted = len(values)
    scored_ids = list(values) if rule == 'answered_only' else item_ids
    if absent and rule == 'prorate_mean':
        total = total / counted * len(item_ids)
        counted = len(item_ids)
        result['prorated'] = True
    elif absent:  # answered_only: shown as "left unanswered", not as averaged (older results carry neither key)
        result['answered_only'] = True

    if method == 'sum':
        score = total
    elif method == 'mean':
        score = total / counted
    else:  # percent_of_max
        lows, highs = zip(*((b * weights.get(i, 1) for b in item_bounds(items[i])) for i in scored_ids))
        low, high = sum(lows, Decimal(0)), sum(highs, Decimal(0))
        score = (total - low) / (high - low) * 100 if high != low else Decimal(0)
    result['score'] = _plain(round(score, 2))
    return result


def _within(score, condition):
    value = Decimal(str(score))
    checks = {'min': value.__ge__, 'max': value.__le__, 'above': value.__gt__, 'below': value.__lt__}
    return all(check(Decimal(str(condition[key]))) for key, check in checks.items() if key in condition)


def _band_for(bands, scores):
    """
    Label of the first band whose conditions all hold, or None. Bands are read in order, so as soon as one needs a
    score that is not valid the answer is unknown: a later band is never chosen in its place.
    """
    for band in bands:
        needed = [
            scores['total'] if c['score'] == 'total' else scores['subscales'].get(c['score']) for c in band['when']
        ]
        if any(not group or not group['valid'] or group['score'] is None for group in needed):
            return None
        if all(_within(group['score'], c) for group, c in zip(needed, band['when'])):
            return band['label']
    return None


def score_assessment(definition, answers):
    """
    Return {'method', 'direction', 'total', 'subscales'} for validated answers, plus 'interpretation'
    ({'label', 'band'}) when the definition has result bands.
    """
    scoring = definition['scoring']
    method = scoring['method']
    out = {'method': method, 'direction': scoring.get('direction'), 'total': None, 'subscales': {}}
    if method == 'external':
        return out

    missing = scoring.get('missing', {'max_missing': 0, 'rule': 'invalid'})
    reverse = set(scoring.get('reverse_items', []))
    out['total'] = _score_group(scoring['items'], method, definition, answers, reverse, missing)
    out['total']['range'] = scoring.get('range')
    for sub in scoring.get('subscales', []) or []:
        result = _score_group(sub['items'], sub.get('method', 'sum'), definition, answers, reverse, sub.get('missing', missing))
        result['name'] = sub['name']
        result['range'] = sub.get('range')
        out['subscales'][sub['id']] = result
    if scoring.get('total_from_subscales'):
        parts = list(out['subscales'].values())
        if all(p['valid'] for p in parts):
            out['total']['score'] = _plain(round(sum((Decimal(str(p['score'])) for p in parts), Decimal(0)), 2))
            out['total']['valid'] = True
            out['total'].pop('prorated', None)
            if any(p.get('prorated') for p in parts):
                out['total']['prorated'] = True
        else:
            out['total'].update(valid=False, score=None)
    if scoring.get('total_name'):
        out['total']['name'] = scoring['total_name']
    if scoring.get('total_needs_subscales') and any(not s['valid'] for s in out['subscales'].values()):
        out['total'].update(valid=False, score=None)
        out['total'].pop('prorated', None)
        out['total'].pop('answered_only', None)
    interpretation = definition.get('interpretation')
    if interpretation:
        out['interpretation'] = {'label': interpretation['label'], 'band': _band_for(interpretation['bands'], out)}
    return out
