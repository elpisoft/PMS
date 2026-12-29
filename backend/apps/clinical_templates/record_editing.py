"""
Who may edit a clinical note or a letter, and how to ask for access to edit a finalised one
(client concern 12, 2026-12-29).

One set of rules serves notes and letters, so they cannot drift apart:

* Only the **author** may edit a record. Everybody else may read it, whatever their role: the Owner, Branch Managers and
  front desk included. The author of a note is the user who created it (older notes without one: the assigned
  practitioner's account); of a letter, ``Letter.created_by``. A record with no known author may be edited, under the
  same rules, by the Owner, so no record is ever stuck for good.
* A **draft** can be edited by its author without a time limit.
* A **finalised** record can be edited by its author for the clinic's revision period after it was finalised (48 hours by
  default, set in ``RecordEditingSettings``), and after that only while an approved request is still running.
* A request is made by the author, with a reason, and decided by the Owner or a Branch Manager holding the "Editing
  approvals" permission for the record's clinic. Approval unlocks only that record, only for its author, for 24 hours.
  The Owner may approve their own request (it is recorded as self-approved); nobody else may.

Everything here is plain functions over the models, called by the note and letter viewsets, so each rule lives in one place
and is tested once.
"""
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import ClinicalNote, ClinicalNoteAuditLog, RecordEditingSettings, RecordEditRequest

APPROVAL_FEATURE = 'record_edit_approvals'
APPROVAL_WINDOW = timedelta(hours=24)
MAX_REASON_LENGTH = 1000

STATE_DRAFT = 'draft'
STATE_REVISION = 'revision_period'
STATE_APPROVED = 'approved'
STATE_LOCKED = 'locked'
STATE_NOT_AUTHOR = 'not_author'

FINAL_LETTER_STATUSES = ('FINAL', 'SENT')


# ── The revision period ──────────────────────────────────────────────────────────────────────────────────────────────

def revision_hours_for(clinic, cache=None) -> int:
    """
    The revision period of ``clinic``'s main clinic, in hours. Reading never creates the settings row, so listing notes
    writes nothing; a clinic that has never set a period has the default. ``cache`` (a dict) lets a list of records ask
    once per clinic.
    """
    if clinic is None:
        return RecordEditingSettings.DEFAULT_REVISION_HOURS
    key = clinic.pk
    if cache is not None and key in cache:
        return cache[key]
    hours = (
        RecordEditingSettings.objects.filter(clinic_id=clinic.main_clinic.pk)
        .values_list('revision_period_hours', flat=True).first()
    )
    hours = RecordEditingSettings.DEFAULT_REVISION_HOURS if hours is None else hours
    if cache is not None:
        cache[key] = hours
    return hours


# ── Authors ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def note_author_id(note) -> Optional[int]:
    """The user who wrote the note: its creator, or for older notes the assigned practitioner's account."""
    if note.created_by_id:
        return note.created_by_id
    practitioner = getattr(note, 'practitioner', None)
    return getattr(practitioner, 'user_id', None)


def letter_author_id(letter) -> Optional[int]:
    return letter.created_by_id


def _author_name(record, author_id) -> Optional[str]:
    if author_id is None:
        return None
    if record.created_by_id == author_id and record.created_by is not None:
        return record.created_by.get_full_name()
    practitioner = getattr(record, 'practitioner', None)
    user = getattr(practitioner, 'user', None)
    if user is not None and user.pk == author_id:
        return user.get_full_name()
    return None


# ── Edit state of one record for one user ────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class EditAccess:
    state: str                              # one of the STATE_* values
    can_edit: bool
    is_author: bool
    author_name: Optional[str]
    is_final: bool                          # a final record needs a reason with every change
    editable_until: Optional[object]        # end of the revision period or of the approved access, when there is one
    can_request: bool                       # the author may ask for access now
    pending_request: Optional[RecordEditRequest]
    last_request: Optional[RecordEditRequest]
    revision_hours: int


def _access(record, *, author_id, is_final, finalised_at, user, now, hours) -> EditAccess:
    requests = list(record.edit_requests.all())     # uses the prefetch when the view made one
    pending = next((r for r in requests if r.status == RecordEditRequest.PENDING), None)
    last_request = requests[0] if requests else None   # newest first (Meta.ordering)

    if author_id is None:
        is_author = bool(user and user.is_authenticated and user.is_owner)
    else:
        is_author = bool(user and user.is_authenticated and user.pk == author_id)
    author_name = _author_name(record, author_id)

    if not is_final:
        state = STATE_DRAFT if is_author else STATE_NOT_AUTHOR
        return EditAccess(state, is_author, is_author, author_name, False, None, False, pending, last_request, hours)

    if not is_author:
        return EditAccess(STATE_NOT_AUTHOR, False, False, author_name, True, None, False, pending, last_request, hours)

    ends = []   # (end time, state) for each way the author may edit right now
    if finalised_at is not None:
        deadline = finalised_at + timedelta(hours=hours)
        if now < deadline:
            ends.append((deadline, STATE_REVISION))
    for r in requests:
        if r.grants_access(now) and (r.requested_by_id is None or r.requested_by_id == user.pk):
            ends.append((r.expires_at, STATE_APPROVED))
    if ends:
        until, state = max(ends, key=lambda pair: pair[0])
        return EditAccess(state, True, True, author_name, True, until, False, pending, last_request, hours)

    return EditAccess(STATE_LOCKED, False, True, author_name, True, None, pending is None, pending, last_request, hours)


def note_edit_access(note, user, *, now=None, hours_cache=None) -> EditAccess:
    now = now or timezone.now()
    return _access(
        note, author_id=note_author_id(note), is_final=note.status == 'finalized',
        finalised_at=note.signed_at, user=user, now=now, hours=revision_hours_for(note.clinic, hours_cache),
    )


def letter_edit_access(letter, user, *, now=None, hours_cache=None) -> EditAccess:
    now = now or timezone.now()
    return _access(
        letter, author_id=letter_author_id(letter), is_final=letter.status in FINAL_LETTER_STATUSES,
        finalised_at=letter.issued_at or letter.signed_at or letter.sent_at, user=user, now=now,
        hours=revision_hours_for(letter.clinic, hours_cache),
    )


def edit_access_for(record, user, *, now=None, hours_cache=None) -> EditAccess:
    if isinstance(record, ClinicalNote):
        return note_edit_access(record, user, now=now, hours_cache=hours_cache)
    return letter_edit_access(record, user, now=now, hours_cache=hours_cache)


def _kind(record) -> str:
    return 'note' if isinstance(record, ClinicalNote) else 'letter'


def record_clinic(record):
    """
    The branch a record belongs to. It decides which Branch Managers may see and decide a request for it.

    A note is saved at the branch of its appointment. A letter is saved under the writer's own clinic, which is the main
    clinic for most users, so a letter's branch is worked out as for its letterhead: the branch of its appointment, else the
    client's own branch, else the clinic it was saved under.
    """
    if isinstance(record, ClinicalNote):
        return record.clinic
    from apps.letters.services import LetterGeneratorService
    return LetterGeneratorService.letterhead_clinic(record.patient, record.clinic, record.appointment) or record.clinic


def refusal_for(record, access: EditAccess) -> PermissionDenied:
    """The answer for someone who may not edit ``record`` now. The ``code`` lets the screens react without reading text."""
    kind = _kind(record)
    if not access.is_author:
        who = access.author_name or 'its author'
        return PermissionDenied({
            'detail': f'Only {who} can edit this {kind}. You can read it, but not change it.',
            'code': 'not_author',
        })
    if access.pending_request is not None:
        return PermissionDenied({
            'detail': f'Your request to edit this {kind} is waiting for approval.',
            'code': 'request_pending',
        })
    return PermissionDenied({
        'detail': (
            f'This {kind} is final and its revision period has ended. Use "Request editing access" and give a reason; '
            f'an Owner or Branch Manager can unlock it for 24 hours.'
        ),
        'code': 'locked',
    })


def require_edit_access(record, user, *, now=None) -> EditAccess:
    """Return the access when ``user`` may edit ``record``; otherwise raise the refusal (HTTP 403 with a ``code``)."""
    access = edit_access_for(record, user, now=now)
    if not access.can_edit:
        raise refusal_for(record, access)
    return access


# ── Describing requests ──────────────────────────────────────────────────────────────────────────────────────────────

def _name(user) -> Optional[str]:
    return user.get_full_name() if user is not None else None


def describe_request(req: Optional[RecordEditRequest], now=None) -> Optional[dict]:
    if req is None:
        return None
    now = now or timezone.now()
    return {
        'id': req.pk,
        'status': req.effective_status(now),
        'reason': req.reason,
        'requested_at': req.created_at,
        'requested_by_name': _name(req.requested_by),
        'decided_by_name': _name(req.decided_by),
        'decided_at': req.decided_at,
        'decision_note': req.decision_note,
        'expires_at': req.expires_at,
        'self_approved': req.self_approved,
    }


def describe_access(access: EditAccess, now=None) -> dict:
    """The block the note and letter payloads carry as ``edit_access`` (what the screens read to draw their buttons)."""
    now = now or timezone.now()
    return {
        'can_edit': access.can_edit,
        'state': access.state,
        'is_author': access.is_author,
        'author_name': access.author_name,
        'requires_reason': access.is_final and access.can_edit,
        'editable_until': access.editable_until,
        'can_request': access.can_request,
        'revision_period_hours': access.revision_hours,
        'pending_request': describe_request(access.pending_request, now),
        'last_request': describe_request(access.last_request, now),
    }


# ── Who may decide ───────────────────────────────────────────────────────────────────────────────────────────────────

def _same_customer(user, clinic) -> bool:
    return bool(user.clinic and clinic and user.clinic.main_clinic.pk == clinic.main_clinic.pk)


def can_decide_for_clinic(user, clinic) -> bool:
    """
    May ``user`` approve or reject requests for records at ``clinic``? The Owner, for every clinic of their customer; anyone
    else only with the "Editing approvals" permission at Edit, and only for the clinics they manage.
    """
    if not (user and user.is_authenticated and clinic is not None and _same_customer(user, clinic)):
        return False
    if user.is_owner:
        return True
    if not user.has_feature_permission(APPROVAL_FEATURE, 'edit'):
        return False
    from apps.accounts.utils.rbac import manager_scope_ids
    return clinic.pk in manager_scope_ids(user)


def can_decide(user, req: RecordEditRequest) -> bool:
    """Whether ``user`` may decide ``req`` now: it is waiting, they may decide for its clinic, and it is not their own."""
    if req.status != RecordEditRequest.PENDING or not can_decide_for_clinic(user, req.clinic):
        return False
    if req.requested_by_id == user.pk:
        return user.is_owner     # only the Owner may approve their own request
    return True


def visible_requests(user):
    """
    The requests ``user`` may read: everything in their customer for the Owner; with "Editing approvals" at View or
    above, the requests of the clinics they manage or are assigned to; and in every case their own.
    """
    qs = RecordEditRequest.objects.select_related(
        'clinic', 'requested_by', 'decided_by',
        'clinical_note__patient', 'clinical_note__template', 'letter__patient',
    )
    own = Q(requested_by=user)
    if not user.clinic:
        return qs.filter(own)
    main = user.clinic.main_clinic
    if user.is_owner:
        return qs.filter(Q(clinic=main) | Q(clinic__parent_clinic=main))
    if user.has_feature_permission(APPROVAL_FEATURE, 'view'):
        from apps.accounts.utils.rbac import get_allowed_branches, manager_scope_ids
        ids = set(manager_scope_ids(user)) | set(get_allowed_branches(user) or [])
        return qs.filter(own | Q(clinic_id__in=ids))
    return qs.filter(own)


def approvers_for(clinic, *, exclude_user_id=None):
    """The users who may decide requests for ``clinic`` (used to notify them)."""
    from apps.accounts.models import User
    family = clinic.main_clinic.get_all_branches()
    candidates = User.objects.filter(is_active=True, is_deleted=False, clinic__in=family)
    if exclude_user_id is not None:
        candidates = candidates.exclude(pk=exclude_user_id)
    return [u for u in candidates.select_related('clinic') if can_decide_for_clinic(u, clinic)]


# ── Audit and notification helpers ───────────────────────────────────────────────────────────────────────────────────

def _client_ip(http_request):
    if http_request is None:
        return None
    forwarded = http_request.META.get('HTTP_X_FORWARDED_FOR')
    return forwarded.split(',')[0].strip() if forwarded else http_request.META.get('REMOTE_ADDR')


def _audit(req: RecordEditRequest, user, action, http_request=None, **changes):
    """A note's audit row for a step of a request. Letters have no audit table; their request row is the record."""
    if req.clinical_note_id is None:
        return
    ClinicalNoteAuditLog.objects.create(
        clinical_note=req.clinical_note,
        user=user,
        action=action,
        ip_address=_client_ip(http_request),
        user_agent=(http_request.META.get('HTTP_USER_AGENT', '') if http_request is not None else ''),
        changes={'request_id': req.pk, **changes},
    )


def _record_link(record) -> str:
    """Where the record can be read: its case's documentation page, else the client's profile (both are real routes)."""
    patient_id = record.patient_id
    case_id = getattr(record, 'patient_case_id', None)
    if case_id:
        return f'/patients/{patient_id}/cases/{case_id}/clinical-documentation'
    return f'/clients/{patient_id}'


MANAGE_REQUESTS_LINK = '/manage?category=communications&item=editing-requests'


def _notify(req: RecordEditRequest, *, recipient, notification_type, title, message, link):
    from apps.notifications.models import Notification
    record = req.record
    Notification.objects.create(
        clinic=req.clinic.main_clinic,
        notification_type=notification_type,
        title=title,
        message=message,
        link_url=link,
        patient=record.patient,
        clinic_branch=req.clinic,
        recipient=recipient,
    )


def _record_phrase(req: RecordEditRequest) -> str:
    record = req.record
    return f"{'note' if req.clinical_note_id else 'letter'} for {record.patient.get_full_name()}"


# ── The request flow ─────────────────────────────────────────────────────────────────────────────────────────────────

def _clean_reason(reason, *, required_message) -> str:
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError({'reason': required_message})
    if len(reason) > MAX_REASON_LENGTH:
        raise ValidationError({'reason': f'Please keep the reason under {MAX_REASON_LENGTH} characters.'})
    return reason


def request_access(record, user, reason, *, http_request=None, now=None) -> RecordEditRequest:
    """
    The author asks for permission to edit a finalised record whose revision period has ended. Refused when the user is not
    the author, when the record is a draft or is already editable, and when a request for it is already waiting.
    """
    now = now or timezone.now()
    reason = _clean_reason(reason, required_message='Please say why you need to edit this record.')
    with transaction.atomic():
        locked = type(record).objects.select_for_update().get(pk=record.pk)   # two clicks cannot make two requests
        access = edit_access_for(locked, user, now=now)
        if not access.is_author:
            raise refusal_for(locked, access)
        if not access.is_final:
            raise ValidationError({'detail': 'A draft can be edited without a request.', 'code': 'not_final'})
        if access.can_edit:
            raise ValidationError({'detail': 'You can already edit this record.', 'code': 'already_editable'})
        if access.pending_request is not None:
            raise ValidationError({'detail': 'A request for this record is already waiting for approval.', 'code': 'request_pending'})
        try:
            with transaction.atomic():
                req = RecordEditRequest.objects.create(
                    clinical_note=locked if isinstance(locked, ClinicalNote) else None,
                    letter=None if isinstance(locked, ClinicalNote) else locked,
                    clinic=record_clinic(locked),
                    requested_by=user,
                    reason=reason,
                )
        except IntegrityError:
            raise ValidationError({'detail': 'A request for this record is already waiting for approval.', 'code': 'request_pending'})
        _audit(req, user, 'EDIT_REQUESTED', http_request, reason=reason)

        for approver in approvers_for(req.clinic, exclude_user_id=user.pk):
            _notify(
                req, recipient=approver, notification_type='EDIT_REQUEST',
                title='Editing access requested',
                message=f'{user.get_full_name()} asks to edit a {_record_phrase(req)}.',
                link=MANAGE_REQUESTS_LINK,
            )
    return req


def _lock_pending(req_id) -> RecordEditRequest:
    req = RecordEditRequest.objects.select_for_update(of=('self',)).select_related('clinic', 'requested_by').get(pk=req_id)
    if req.status != RecordEditRequest.PENDING:
        raise ValidationError({'detail': 'This request has already been answered.', 'code': 'already_decided'})
    return req


def approve(req: RecordEditRequest, approver, note='', *, http_request=None, now=None) -> RecordEditRequest:
    now = now or timezone.now()
    with transaction.atomic():
        req = _lock_pending(req.pk)
        if not can_decide(approver, req):
            raise _decision_refusal(approver, req)
        req.status = RecordEditRequest.APPROVED
        req.decided_by = approver
        req.decided_at = now
        req.decision_note = (note or '').strip()
        req.expires_at = now + APPROVAL_WINDOW
        req.self_approved = req.requested_by_id == approver.pk
        req.save()
        _audit(req, approver, 'EDIT_APPROVED', http_request, expires_at=req.expires_at.isoformat(),
               self_approved=req.self_approved, decision_note=req.decision_note)
        said = f' Note from {approver.get_full_name()}: {req.decision_note}' if req.decision_note else ''
        _tell_requester(req, approver, f'Your request was approved. You can edit the {_record_phrase(req)} for 24 hours.{said}')
    return req


def reject(req: RecordEditRequest, approver, note, *, http_request=None, now=None) -> RecordEditRequest:
    now = now or timezone.now()
    note = _clean_reason(note, required_message='Please say why the request is rejected.')
    with transaction.atomic():
        req = _lock_pending(req.pk)
        if not can_decide(approver, req):
            raise _decision_refusal(approver, req)
        req.status = RecordEditRequest.REJECTED
        req.decided_by = approver
        req.decided_at = now
        req.decision_note = note
        req.save()
        _audit(req, approver, 'EDIT_REJECTED', http_request, decision_note=note)
        _tell_requester(req, approver, f'Your request to edit the {_record_phrase(req)} was rejected: {note}')
    return req


def cancel(req: RecordEditRequest, user, *, http_request=None, now=None) -> RecordEditRequest:
    now = now or timezone.now()
    with transaction.atomic():
        req = _lock_pending(req.pk)
        if req.requested_by_id != user.pk:
            raise PermissionDenied({'detail': 'Only the person who made the request can cancel it.', 'code': 'not_requester'})
        req.status = RecordEditRequest.CANCELLED
        req.decided_at = now
        req.save()
        _audit(req, user, 'EDIT_CANCELLED', http_request)
    return req


def _decision_refusal(approver, req: RecordEditRequest) -> PermissionDenied:
    if req.requested_by_id == approver.pk and can_decide_for_clinic(approver, req.clinic):
        return PermissionDenied({
            'detail': 'You cannot approve your own request. Ask the Owner or another authorised Branch Manager.',
            'code': 'own_request',
        })
    return PermissionDenied({
        'detail': 'You are not authorised to decide editing requests for this clinic.',
        'code': 'not_approver',
    })


def _tell_requester(req: RecordEditRequest, decider, message):
    if req.requested_by_id is None or req.requested_by_id == decider.pk:
        return
    _notify(
        req, recipient=req.requested_by, notification_type='EDIT_DECISION',
        title='Editing access decision', message=message, link=_record_link(req.record),
    )
