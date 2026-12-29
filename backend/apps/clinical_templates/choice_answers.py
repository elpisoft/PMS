"""
How a Multiple Choice, Check Boxes or Dropdown answer reads on a printed note (client concern 11, 2026-12-27).

A note saves one string (Multiple Choice, Dropdown) or a list of strings (Check Boxes) per choice field, holding the
chosen options' saved values. A template may also add a last choice, "Other (please specify)": a person who picks it and
types a reason is saved as one entry that reads ``__other__:`` followed by what they typed, for example
``__other__:Sleeps poorly``. The choice and its text travel together, so a copied, versioned or autosaved note can never
keep the text of an Other that was unticked.

The same rule is written in TypeScript in ``frontend/src/features/clinical-template/otherOption.helpers.ts`` (the forms
and the View screen use it); both have tests over the same cases, so change them together.

Printing used to show the saved value of an option (``requires_mobility_assistance``), not its label. A printed answer is
now the label the template gives it, and a saved value that matches no option (the option was removed or renamed) is
printed as saved rather than hidden.
"""

OTHER_VALUE = '__other__'
OTHER_PREFIX = f'{OTHER_VALUE}:'

# Multiple Choice, Check Boxes and Dropdown, as the template builder names them.
CHOICE_FIELD_TYPES = ('radio', 'checkbox_group', 'select')


def is_other_value(value):
    return isinstance(value, str) and (value == OTHER_VALUE or value.startswith(OTHER_PREFIX))


def other_text(value):
    """What was typed after "Other", exactly as typed ('' when nothing was)."""
    return value[len(OTHER_PREFIX):] if is_other_value(value) else ''


def describe_other(value):
    """An Other answer as a reader sees it: "Other: Sleeps poorly", or only "Other" when nothing was typed."""
    text = other_text(value).strip()
    return f'Other: {text}' if text else 'Other'


def _label_of(field, value):
    options = field.get('options') if isinstance(field, dict) else None
    for option in options if isinstance(options, list) else []:
        if isinstance(option, dict) and option.get('value') == value:
            label = option.get('label')
            return value if label is None else str(label)
    return value


def chosen_answers(field, value):
    """The answers of a choice field as readable text, in the order saved, with Other last."""
    if isinstance(value, (list, tuple)):
        entries = list(value)
    elif value is None:
        entries = []
    else:
        entries = [value]
    chosen = []
    other = None
    for entry in entries:
        if is_other_value(entry):
            other = describe_other(entry)
        elif entry is not None and entry != '':
            chosen.append(_label_of(field, str(entry)))
    return chosen if other is None else chosen + [other]


def format_choice_answer(field, value):
    """The printed answer of a Multiple Choice, Check Boxes or Dropdown field ('' when nothing is chosen)."""
    return ', '.join(chosen_answers(field, value))


def readable_raw_value(value):
    """A saved value printed without its template (the template was deleted): a list is joined, Other entries decoded."""
    if isinstance(value, list):
        return ', '.join(describe_other(item) if is_other_value(item) else str(item) for item in value)
    if is_other_value(value):
        return describe_other(value)
    return str(value)
