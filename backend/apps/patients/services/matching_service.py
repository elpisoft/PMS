import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, List
from django.db.models import Q
from apps.patients.models import Patient
from apps.common.validators import normalize_international_phone

logger = logging.getLogger(__name__)

MATCH_EXACT = 'EXACT_MATCH'
MATCH_POSSIBLE = 'POSSIBLE_DUPLICATE'
MATCH_NONE = 'NEW_PATIENT'

# Words shown to staff for the details that matched (client concern 8.C, 2026-12-26).
_FIELD_WORDS = {'name': 'name', 'dob': 'date of birth', 'phone': 'phone', 'email': 'email'}


def describe_matched_fields(fields) -> str:
    """'name, date of birth, phone' for ['name', 'dob', 'phone']; unknown keys are left out."""
    return ', '.join(_FIELD_WORDS[f] for f in (fields or []) if f in _FIELD_WORDS)


class ArchivedClientError(Exception):
    """An online booking matched a client whose profile is archived. O-4: new bookings refuse archived clients."""


@dataclass
class MatchingResult:
    status: str
    existing_patient: Optional[Patient] = None
    matched_fields: List[str] = None


@dataclass
class ReturningLookup:
    """What the email + date of birth step of online booking found (client concern 8.C)."""
    patient: Optional[Patient] = None
    archived: bool = False    # the only client with these details is archived (O-4: refused, contact the clinic)
    ambiguous: bool = False   # different people share this email and date of birth (for example twins)


class PatientMatchingService:
    """
    Enterprise Patient Identity Management (PIM) Matching Engine.
    Evaluates new patient demographics against existing records to intelligently
    reuse profiles or flag possible duplicates without blocking workflows.
    """

    @staticmethod
    def _branch_ids(clinic) -> list:
        """Every branch of the clinic's group; a lone clinic is its own group."""
        try:
            return list(clinic.main_clinic.get_all_branches().values_list('id', flat=True))
        except AttributeError:
            return [clinic.id] if clinic else []

    @staticmethod
    def _person_key(patient) -> str:
        """Same first and last name, ignoring case and extra spaces."""
        return ' '.join(f"{patient.first_name} {patient.last_name}".lower().split())

    @classmethod
    def find_returning_patient(cls, clinic, email, dob) -> ReturningLookup:
        """
        The email + date of birth step of online booking (no sign-in): which existing client is this?

        Unchanged: the client is found by email and date of birth anywhere in the clinic group.
        New (client concern 8.C, 2026-12-26):
          - a profile merged into another is never used (it is only a shell of the surviving profile);
          - among several live profiles with the same email and date of birth the OLDEST is chosen, the same one every
            time (Superseded: the newest was chosen here while the booking step could pick another one);
          - if the profiles are different people (twins on one parent's email), nobody is chosen and the patient
            fills in the full form, where the name tells them apart;
          - if every profile is archived the lookup says so, so the booking can be refused (O-4).
        """
        email = (email or '').strip().lower()
        if isinstance(dob, str):
            try:
                dob = date.fromisoformat(dob.strip()[:10])
            except ValueError:
                return ReturningLookup()
        elif isinstance(dob, datetime):
            dob = dob.date()
        if not email or not dob:
            return ReturningLookup()

        branch_ids = cls._branch_ids(clinic)
        if not branch_ids:
            return ReturningLookup()

        candidates = list(
            Patient.objects.filter(
                clinic_id__in=branch_ids, email__iexact=email, date_of_birth=dob,
                is_deleted=False, is_merged=False,
            ).order_by('is_archived', 'created_at', 'id')
        )
        if not candidates:
            return ReturningLookup()

        pool = [c for c in candidates if not c.is_archived] or candidates
        if len({cls._person_key(c) for c in pool}) > 1:
            return ReturningLookup(ambiguous=True)
        chosen = pool[0]
        return ReturningLookup(patient=chosen, archived=chosen.is_archived)

    @classmethod
    def match_patient(
        cls, 
        first_name: str, 
        last_name: str, 
        dob, 
        phone: str, 
        clinic,
        email: str = None
    ) -> MatchingResult:
        
        # 1. Normalize Inputs
        first_name = (first_name or '').strip().lower()
        last_name = (last_name or '').strip().lower()
        
        # Phone normalization
        norm_phone = normalize_international_phone(phone) if phone else ''
        
        # Email normalization
        norm_email = (email or '').strip().lower()
        
        # DOB could be a string or date object; convert to string YYYY-MM-DD for comparison if needed
        dob_str = str(dob) if dob else ''

        if not first_name or not last_name or not dob_str:
            # Insufficient info for intelligent matching
            return MatchingResult(status=MATCH_NONE, matched_fields=[])

        # 2. Scope to the clinic network
        try:
            main_clinic = clinic.main_clinic
            branch_ids = list(main_clinic.get_all_branches().values_list('id', flat=True))
        except AttributeError:
            branch_ids = [clinic.id] if clinic else []

        if not branch_ids:
            return MatchingResult(status=MATCH_NONE, matched_fields=[])

        # 3. Fetch candidates (Any record matching at least one of the major criteria to reduce memory overhead)
        # We search for anyone with the same Name OR same Phone
        # 8.C (2026-12-26): a profile merged into another is skipped, and candidates are taken live-first and oldest-first,
        # so two profiles that match equally always give the same answer (the rules themselves are unchanged).
        candidates = Patient.objects.filter(
            clinic_id__in=branch_ids,
            is_deleted=False,
            is_merged=False,
        ).filter(
            Q(first_name__iexact=first_name, last_name__iexact=last_name) |
            Q(phone=norm_phone)
        ).order_by('is_archived', 'created_at', 'id')

        best_match = None
        best_match_count = 0
        best_matched_fields = []

        for candidate in candidates:
            match_count = 0
            matched_fields = []

            # Check Name
            if (candidate.first_name.strip().lower() == first_name and 
                candidate.last_name.strip().lower() == last_name):
                match_count += 1
                matched_fields.append('name')
            
            # Check DOB
            cand_dob = str(candidate.date_of_birth) if candidate.date_of_birth else ''
            if cand_dob and dob_str and cand_dob == dob_str:
                match_count += 1
                matched_fields.append('dob')

            # Check Phone
            cand_phone = candidate.phone or ''
            if cand_phone and norm_phone and cand_phone == norm_phone:
                match_count += 1
                matched_fields.append('phone')

            # Check Email
            cand_email = (candidate.email or '').strip().lower()
            if cand_email and norm_email and cand_email == norm_email:
                match_count += 1
                matched_fields.append('email')

            if match_count > best_match_count:
                best_match_count = match_count
                best_match = candidate
                best_matched_fields = matched_fields

        # 4. Evaluate Rules
        required_exact = 4 if norm_email else 3
        
        if best_match_count == required_exact:
            # Rule 1: EXACT MATCH (Name, DOB, Phone, and optionally Email all match)
            logger.info("[PIM] Exact match: reusing patient %s", best_match.id)
            return MatchingResult(
                status=MATCH_EXACT, 
                existing_patient=best_match, 
                matched_fields=best_matched_fields
            )
        
        elif best_match_count >= required_exact - 1:
            # Rule 2: POSSIBLE DUPLICATE (misses 1 of the fields)
            logger.info("[PIM] Possible duplicate of existing patient %s", best_match.id)
            return MatchingResult(
                status=MATCH_POSSIBLE, 
                existing_patient=best_match, 
                matched_fields=best_matched_fields
            )
        
        else:
            # Rule 3: NEW PATIENT (< 2 match)
            return MatchingResult(status=MATCH_NONE, matched_fields=[])
