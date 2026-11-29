"""
How measures are grouped in the Outcomes tab and the Manage library, following the client-approved library
structure of 2026-11-23 (docs/development/features/outcome-measure-questionnaires.md, section 1).

A definition's `category` names its section, or for Spine its sub-section (Lumbar or Cervical). "Most Used" is not a
category: it is a fixed list of measure codes shown first in the Outcomes tab and the Manage library, and those
measures also stay in their own section.

APPROVED is the client's whole list, in the client's order. A measure on it is listed in the Manage library even
before it has a definition file; it can be switched on only once the file exists.
"""

# Sections in display order: (section id, label, ((category, sub-section label), ...)).
SECTIONS = (
    ('general_msk', 'General Musculoskeletal', (('general_msk', ''),)),
    ('spine', 'Spine', (('lumbar', 'Lumbar'), ('cervical', 'Cervical'))),
    ('shoulder', 'Shoulder', (('shoulder', ''),)),
    ('elbow', 'Elbow', (('elbow', ''),)),
    ('wrist_hand', 'Wrist & Hand', (('wrist_hand', ''),)),
    ('hip', 'Hip', (('hip', ''),)),
    ('knee', 'Knee', (('knee', ''),)),
    ('foot_ankle', 'Foot & Ankle', (('foot_ankle', ''),)),
    ('hamstring', 'Hamstring', (('hamstring', ''),)),
    ('neuro_balance', 'Neurological & Balance', (('neuro_balance', ''),)),
)

# Categories used by definitions published before 2026-11-23. Published definitions can never change, so their old
# category is read as the new one: "pain" (NPRS, VAS) is General Musculoskeletal, "back" (Bournemouth) is Lumbar.
LEGACY_CATEGORIES = {'pain': 'general_msk', 'back': 'lumbar'}

# Measures taken out of the library because they are not on the client's approved list (2026-11-26). Every version is
# retired each time the library loads: hidden from the Manage library and from new assessments, while results already
# recorded stay in history. The definition file stays, so existing results keep pointing at what was asked.
RETIRED = ('VAS_PAIN',)

# Shown first in the Outcomes tab, in this order, when the clinic has them switched on.
MOST_USED = ('NPRS', 'PSFS', 'GROC', 'RMDQ', 'STARTBACK')
MOST_USED_LABEL = 'Most Used'

# The client's approved measures in the client's order: (code, name, abbreviation, category). A built measure shows
# the name in its definition file; the name here is used while it is not built.
APPROVED = (
    ('PSFS', 'Patient Specific Functional Scale', 'PSFS', 'general_msk'),
    ('MSK_HQ', 'Musculoskeletal Health Questionnaire', 'MSK-HQ', 'general_msk'),
    ('PCS', 'Pain Catastrophizing Scale', 'PCS', 'general_msk'),
    ('PSEQ', 'Pain Self-Efficacy Questionnaire', 'PSEQ', 'general_msk'),
    ('CSI', 'Central Sensitization Inventory', 'CSI', 'general_msk'),
    ('OMPSQ', 'Örebro Musculoskeletal Pain Questionnaire', 'ÖMPQ', 'general_msk'),
    ('OMPSQ_SF', 'Örebro Musculoskeletal Pain Questionnaire (Short Form)', 'ÖMPSQ-SF', 'general_msk'),
    ('NPRS', 'Numeric Pain Rating Scale', 'NPRS', 'general_msk'),
    ('GROC', 'Global Rating of Change', 'GROC', 'general_msk'),
    ('RMDQ', 'Roland-Morris Disability Questionnaire', 'RMDQ', 'lumbar'),
    ('STARTBACK', 'Keele STarT Back Screening Tool', 'STarT Back', 'lumbar'),
    ('BQ_BACK', 'Bournemouth Back Questionnaire', 'BQ', 'lumbar'),
    ('BQ_NECK', 'Bournemouth Neck Questionnaire', 'BQ Neck', 'cervical'),
    ('SPADI', 'Shoulder Pain and Disability Index', 'SPADI', 'shoulder'),
    ('PRTEE', 'Patient-Rated Tennis Elbow Evaluation', 'PRTEE', 'elbow'),
    ('PRWE', 'Patient-Rated Wrist Evaluation', 'PRWE', 'wrist_hand'),
    ('BCTQ', 'Boston Carpal Tunnel Questionnaire', 'BCTQ', 'wrist_hand'),
    ('VISA_G', 'VISA-G', 'VISA-G', 'hip'),
    ('KUJALA', 'Kujala Anterior Knee Pain Scale', 'Kujala', 'knee'),
    ('VISA_P', 'VISA-P', 'VISA-P', 'knee'),
    ('FAAM', 'Foot and Ankle Ability Measure', 'FAAM', 'foot_ankle'),
    ('VISA_A', 'VISA-A', 'VISA-A', 'foot_ankle'),
    ('VISA_H', 'VISA-H', 'VISA-H', 'hamstring'),
    ('BERG', 'Berg Balance Scale', 'BBS', 'neuro_balance'),
    ('DGI', 'Dynamic Gait Index', 'DGI', 'neuro_balance'),
    ('HIMAT', 'High-Level Mobility Assessment Tool', 'HiMAT', 'neuro_balance'),
)
# Another name the client uses for a measure, so a search finds it.
ALSO_KNOWN_AS = {'RMDQ': 'RMQ'}

# What each built measure is for, shown under "Purpose" in the library's Read me window: (text, source, link).
# Written from the source named, never from memory. Kept here and not in the definition files, so published versions
# stay unchanged. A new built-in measure needs an entry (a test checks this). Custom measures have none.
PURPOSES = {
    'NPRS': (
        "Measures how intense the patient feels their pain is, as a single number.",
        'SRALab Rehabilitation Measures Database, Numeric Pain Rating Scale',
        'https://www.sralab.org/rehabilitation-measures/numeric-pain-rating-scale',
    ),
    'GROC': (
        "Shows how much patients feel their condition has changed over a period, such as since they first came for "
        "treatment, as a single rating.",
        'The PainSMART Research Program, study protocol NCT06187428',
        'https://cdn.clinicaltrials.gov/large-docs/28/NCT06187428/Prot_002.pdf',
    ),
    'RMDQ': (
        "Measures disability in people with low back pain: how the pain affects their everyday activities.",
        'SRALab Rehabilitation Measures Database, Roland-Morris Disability Questionnaire',
        'https://www.sralab.org/rehabilitation-measures/roland-morris-disability-questionnaire',
    ),
    'STARTBACK': (
        "Screens people with back pain by their level of risk (low, medium or high), to help match each of them to "
        "suitable treatment.",
        'GOV.UK case study, Implementing stratified care for low back pain (STarT Back)',
        'https://www.gov.uk/government/case-studies/implementing-stratified-care-for-low-back-pain-start-back',
    ),
    'PSEQ': (
        "Measures how confident adults with ongoing pain are that they can do activities despite it. It helps with "
        "screening and planning care, and can be repeated to follow progress. It is meant for ongoing (chronic) pain "
        "rather than acute episodes.",
        'NovoPsych, Pain Self-Efficacy Questionnaire (after Nicholas, 2007)',
        'https://novopsych.com/assessments/pain-self-efficacy-questionnaire-pseq/',
    ),
    'BQ_BACK': (
        "A short, broad outcome measure for back pain, developed for routinely recording how patients are doing: "
        "pain, daily and social activities, mood, work and coping, as usually felt over one week. It was not "
        "developed for other musculoskeletal disorders.",
        'Bolton JE, Breen AC (1999), abstract and discussion as reproduced by Chiro.org',
        'https://chiro.org/LINKS/ABSTRACTS/The_Bournemouth_Questionnaire.shtml',
    ),
    'MSK_HQ': (
        "Assesses outcomes for people with a variety of musculoskeletal conditions, looking at their health over the "
        "past two weeks. One measure that can be used throughout their care.",
        'Oxford University Innovation, Musculoskeletal Health Questionnaire',
        'https://innovation.ox.ac.uk/outcome-measures/musculoskeletal-health-questionnaire-msk-hq/',
    ),
    'OMPSQ': (
        "Screens people with aches or pains such as back, shoulder or neck pain, to estimate the risk of being off work "
        "in the coming year. The developer says it was not designed to evaluate treatment outcome, so how well it shows "
        "change is not known, although some clinics repeat it to monitor progress.",
        'Linton SJ, 10 frequently asked questions about the screening questionnaire',
        'https://www.oru.se/globalassets/oru-en/research/environments/hs/jps/champ/10-frequently-asked-questions.pdf',
    ),
    'OMPSQ_SF': (
        "Screens people with a current pain problem to estimate their risk of future work disability.",
        'The questionnaire form and its scoring page (after Linton, Nicholas and MacDonald, 2011)',
        None,
    ),
    'HIMAT': (
        "Measures high-level mobility, for people whose goals need more than independent walking on level ground. It "
        "was developed after traumatic brain injury; it is also used after stroke and with multiple sclerosis, spinal "
        "cord injury and cerebral palsy, but has not yet been validated for those.",
        'The Center for Outcome Measurement in Brain Injury, HiMAT introduction',
        'https://tbims.org/himat/index.html',
    ),
}


def purpose_of(code):
    """{'text', 'source', 'url'} for a built-in measure, or None (a clinic's own measure)."""
    entry = PURPOSES.get(code)
    return dict(zip(('text', 'source', 'url'), entry)) if entry else None


NOT_AVAILABLE = 'not_available'
AWAITING_PERMISSION = 'awaiting_permission'
AVAILABLE = 'available'
# Approved measures that clinics cannot use because their owner requires a licence or permission, with the reason shown.
# A held measure has no library file, or one with licence.approved_for_production false (built, hidden until agreed).
# Findings and owners to contact: docs/research/outcome-measures/permission-requests.md
NEEDS_PERMISSION = {
    'PSFS': 'Permission for commercial software not confirmed. Copyright P Stratford 1995.',
    'PCS': 'Permission for commercial software not confirmed. Copyright Michael Sullivan; licensed and distributed by Mapi Research Trust.',
    'CSI': 'Permission for commercial software not confirmed. Developers: R. Neblett and the PRIDE Research Foundation.',
    'OMPSQ': 'Permission for commercial software not confirmed. Built and hidden until the developer agrees; the developer allows free copies for research or clinical use.',
    'BQ_NECK': 'Permission for commercial software not confirmed. Authors: Bolton and Humphreys; permission for the neck version not confirmed.',
    'SPADI': 'Permission for commercial software not confirmed. Authors: Roach and colleagues.',
    'PRTEE': 'Permission for commercial software not confirmed. Copyright Joy C. MacDermid.',
    'PRWE': 'Permission for commercial software not confirmed. Developer: Joy C. MacDermid.',
    'BCTQ': 'Permission for commercial software not confirmed. Authors: Levine and colleagues.',
    'VISA_G': 'Permission for commercial software not confirmed. Authors: Fearon and colleagues.',
    'KUJALA': 'Permission for commercial software not confirmed. Authors: Kujala and colleagues.',
    'VISA_P': 'Permission for commercial software not confirmed. Developer: Victorian Institute of Sport Tendon Study Group.',
    'FAAM': 'Permission for commercial software not confirmed. Authors: Martin and colleagues.',
    'VISA_A': 'Permission for commercial software not confirmed. Developer: Victorian Institute of Sport Tendon Study Group.',
    'VISA_H': 'Permission for commercial software not confirmed. Authors: Cacchio and colleagues.',
    'BERG': 'Permission for commercial software not confirmed. Developer: Katherine Berg; sources disagree on whether it is public domain.',
    'DGI': 'Permission for commercial software not confirmed. Developer: Anne Shumway-Cook.',
}

_ORDER = {row[0]: index for index, row in enumerate(APPROVED)}

_PLACE = {}
for _s_index, (_section, _label, _subs) in enumerate(SECTIONS):
    for _c_index, (_category, _sub_label) in enumerate(_subs):
        _PLACE[_category] = (_s_index, _c_index, _section, _label, _sub_label)

# A clinic's own measures (the custom builder). Listed after the approved sections, and only to that clinic.
CUSTOM_CATEGORY = 'custom'
_PLACE[CUSTOM_CATEGORY] = (len(SECTIONS), 0, CUSTOM_CATEGORY, 'Custom', '')

CATEGORIES = tuple(_PLACE) + tuple(LEGACY_CATEGORIES)


def classify(category):
    """{'group', 'group_label', 'subgroup_label'} for a category (legacy names included)."""
    place = _PLACE.get(LEGACY_CATEGORIES.get(category, category))
    if not place:
        return {'group': category, 'group_label': category, 'subgroup_label': ''}
    _, _, section, label, sub_label = place
    return {'group': section, 'group_label': label, 'subgroup_label': sub_label}


def sort_key(category, name, code=''):
    """Section order, then sub-section order (Lumbar before Cervical), then the client's order, then name."""
    place = _PLACE.get(LEGACY_CATEGORIES.get(category, category))
    section, sub_section = (place[0], place[1]) if place else (len(SECTIONS) + 1, 0)
    return (section, sub_section, _ORDER.get(code, len(APPROVED)), name.lower())


def most_used_rank(code):
    """Position in the Most Used list, or None when the measure is not in it."""
    return MOST_USED.index(code) if code in MOST_USED else None
