import logging
from datetime import date, time, datetime
from typing import List, Tuple, Optional, Dict, Any
from django.db.models import Q
from apps.clinics.models import Practitioner
from apps.appointments.models import Appointment, BlockAppointment, PractitionerSchedule

logger = logging.getLogger(__name__)

DAY_MAP = {
    0: 'Mon',
    1: 'Tue',
    2: 'Wed',
    3: 'Thu',
    4: 'Fri',
    5: 'Sat',
    6: 'Sun'
}

CLINIC_START = 6 * 60   # 06:00 (360 mins)
CLINIC_END   = 21 * 60  # 21:00 (1260 mins)


def time_to_minutes(t) -> int:
    """Convert time object or 'HH:MM' string to minutes from midnight."""
    if isinstance(t, str):
        parts = t.strip().split(':')
        return int(parts[0]) * 60 + int(parts[1])
    return t.hour * 60 + t.minute


def minutes_to_time(m: int) -> time:
    """Convert minutes from midnight to time object."""
    m = max(0, min(1439, m))
    return time(m // 60, m % 60)


def format_minutes_12h(m: int) -> str:
    """Minutes from midnight as a 12-hour time for messages, e.g. 1260 -> '9:00 PM' (never 24-hour)."""
    m = max(0, min(24 * 60, m))
    hour, minute = divmod(m, 60)
    suffix = 'AM' if hour % 24 < 12 else 'PM'
    return f"{(hour % 12) or 12}:{minute:02d} {suffix}"


def subtract_interval(working_ranges: List[Tuple[int, int]], subtract_start: int, subtract_end: int) -> List[Tuple[int, int]]:
    """Subtract an interval [subtract_start, subtract_end] from a list of working ranges."""
    if subtract_end <= subtract_start:
        return working_ranges
        
    new_ranges = []
    for r_start, r_end in working_ranges:
        if subtract_end <= r_start or subtract_start >= r_end:
            new_ranges.append((r_start, r_end))
        else:
            if r_start < subtract_start:
                new_ranges.append((r_start, subtract_start))
            if r_end > subtract_end:
                new_ranges.append((subtract_end, r_end))
    return new_ranges


def practitioner_home_branch_id(practitioner) -> Optional[int]:
    """The practitioner's home branch: the user's clinic_branch, else the practitioner profile's clinic."""
    user = getattr(practitioner, 'user', None)
    return getattr(user, 'clinic_branch_id', None) or getattr(practitioner, 'clinic_id', None)


def schedule_for_branch(practitioner, duty_schedule, branch_id):
    """
    The periods of a combined duty_schedule ({day: [{start, end, branch_id?}]}) that belong to ``branch_id``.
    A period without branch_id belongs to the home branch. Days left without periods are dropped, so they count as
    days off (not as "no schedule", which would mean clinic hours). ``branch_id`` None: the schedule unchanged.
    """
    if not branch_id or not isinstance(duty_schedule, dict) or not duty_schedule:
        return duty_schedule
    home_id = practitioner_home_branch_id(practitioner)
    filtered = {}
    for day, blocks in duty_schedule.items():
        if not isinstance(blocks, list):
            continue
        kept = []
        for block in blocks:
            owner = block.get('branch_id') if isinstance(block, dict) else None
            try:
                owner = int(owner) if owner else home_id
            except (TypeError, ValueError):
                owner = home_id
            if owner == branch_id:
                kept.append(block)
        if kept:
            filtered[day] = kept
    return filtered or {'_none': []}   # non-empty, so no day matches: no working day at this branch


def practitioner_branch_eligibility(practitioner, branch) -> Tuple[bool, str]:
    """
    O-1 (owner rule, 2026-12-09): may ``practitioner`` work at ``branch``?
    Yes with an active branch assignment (UserBranchAccess) there. Yes at their home branch when no assignment row
    says otherwise (an inactive row refuses), because their own hours are that branch's schedule. No anywhere else.
    The hours for the time itself are checked by get_practitioner_working_windows. Returns (ok, message).
    """
    if practitioner is None or not branch or not getattr(practitioner, 'user_id', None):
        return True, ''
    from apps.accounts.models import UserBranchAccess
    branch_id = int(branch.pk if hasattr(branch, 'pk') else branch)
    row = UserBranchAccess.objects.filter(user_id=practitioner.user_id, branch_id=branch_id).values('is_active').first()
    if row is not None:
        if row['is_active']:
            return True, ''
    elif branch_id == practitioner_home_branch_id(practitioner):
        return True, ''
    branch_name = getattr(branch, 'name', None)
    if not branch_name:
        from apps.clinics.models import Clinic
        branch_name = Clinic.objects.filter(pk=branch_id).values_list('name', flat=True).first() or 'this branch'
    return False, f"This practitioner is not assigned to work at {branch_name}."


def practitioner_is_active(practitioner) -> bool:
    """Active practitioner (O-4): profile not deleted, user active and not deleted, and the Practitioner role."""
    if practitioner is None:
        return True
    user = getattr(practitioner, 'user', None)
    return bool(
        not getattr(practitioner, 'is_deleted', False)
        and user is not None and user.is_active and not getattr(user, 'is_deleted', False)
        and 'PRACTITIONER' in (user.get_effective_roles() or [])
    )


def new_booking_party_errors(patient=None, practitioner=None) -> Dict[str, str]:
    """
    O-4 (2026-12-09): a new booking, or a change to another client or practitioner, refuses an archived client and an
    inactive practitioner. Existing appointments keep both and stay visible; they still block their time.
    """
    errors = {}
    if patient is not None and getattr(patient, 'is_archived', False):
        errors['patient'] = 'This client is archived. Restore the client before booking.'
    if practitioner is not None and not practitioner_is_active(practitioner):
        errors['practitioner'] = 'This practitioner is no longer active. Choose another practitioner.'
    return errors


def get_practitioner_working_windows(
    practitioner: Optional[Practitioner],
    target_date: date,
    branch: Optional[Any] = None,
) -> List[Tuple[int, int]]:
    """
    Returns the practitioner's available working windows [(start_min, end_min), ...]
    for target_date, accounting for branch-specific duty days/schedule (UserBranchAccess),
    split shifts, legacy duty hours, and lunch breaks.
    Clamped to clinic operating hours [CLINIC_START, CLINIC_END].
    """
    weekday = target_date.weekday()
    day_key = DAY_MAP[weekday]

    if not practitioner:
        # Fallback to standard clinic operating hours with default lunch
        base_windows = [(CLINIC_START, CLINIC_END)]
        return subtract_interval(base_windows, 12 * 60, 13 * 60)

    # 1. Check UserBranchAccess first if branch is provided
    duty_days = None
    duty_sched = None
    duty_start_time = None
    duty_end_time = None
    lunch_start_time = None
    lunch_end_time = None

    branch_id = None
    if branch and getattr(practitioner, 'user_id', None):
        from apps.accounts.models import UserBranchAccess
        branch_id = int(branch.pk if hasattr(branch, 'pk') else branch)
        uba = UserBranchAccess.objects.filter(
            user_id=practitioner.user_id,
            branch_id=branch_id,
        ).first()
        if uba:
            if not uba.is_active:
                # Practitioner is inactive at this branch
                return []
            if uba.duty_schedule or uba.duty_days:
                duty_days = uba.duty_days
                duty_sched = uba.duty_schedule
                duty_start_time = uba.duty_start_time
                duty_end_time = uba.duty_end_time
                lunch_start_time = uba.lunch_start_time
                lunch_end_time = uba.lunch_end_time
        elif branch_id != practitioner_home_branch_id(practitioner):
            # O-1 (2026-12-09): no assignment row at this branch, and it is not the practitioner's home branch: they
            # do not work here. Superseded (2026-12-09): the practitioner's own (global) hours were used at any branch.
            return []

    # 2. Check PractitionerSchedule table first (legacy location-based)
    if duty_sched is None and duty_days is None and getattr(practitioner, 'pk', None):
        sched_qs = PractitionerSchedule.objects.filter(
            practitioner=practitioner,
            weekday=weekday,
            is_available=True,
        ).order_by('start_time')
        if sched_qs.exists():
            windows = []
            for s in sched_qs:
                s_start = max(time_to_minutes(s.start_time), CLINIC_START)
                s_end = min(time_to_minutes(s.end_time), CLINIC_END)
                if s_end > s_start:
                    windows.append((s_start, s_end))
            return windows

    # 3. Fallback to global Practitioner schedule if not resolved from branch
    if duty_sched is None and duty_days is None:
        duty_days = practitioner.duty_days or []
        # O-1 (2026-12-09): for a given branch, only the combined schedule's periods at that branch count (periods
        # without a branch_id belong to the home branch). Superseded (2026-12-09): periods at other branches counted.
        duty_sched = schedule_for_branch(practitioner, practitioner.duty_schedule, branch_id)
        duty_start_time = practitioner.duty_start_time
        duty_end_time = practitioner.duty_end_time
        lunch_start_time = practitioner.lunch_start_time
        lunch_end_time = practitioner.lunch_end_time
    else:
        duty_days = duty_days or []

    # If duty_schedule is configured with days, it defines the schedule days
    if duty_sched and isinstance(duty_sched, dict) and len(duty_sched) > 0:
        if day_key not in duty_sched:
            return []
    elif duty_days and len(duty_days) > 0:
        if day_key not in duty_days:
            return []

    # 4. Build candidate blocks
    working_ranges: List[Tuple[int, int]] = []
    if duty_sched and isinstance(duty_sched, dict) and day_key in duty_sched:
        blocks = duty_sched[day_key]
        if isinstance(blocks, list) and len(blocks) > 0:
            for b in blocks:
                try:
                    b_start = time_to_minutes(b['start'])
                    b_end = time_to_minutes(b['end'])
                    if b_end > b_start:
                        working_ranges.append((b_start, b_end))
                except Exception:
                    pass
    elif duty_start_time and duty_end_time:
        start_min = time_to_minutes(duty_start_time)
        end_min = time_to_minutes(duty_end_time)
        if end_min > start_min:
            working_ranges.append((start_min, end_min))

    if not working_ranges:
        # If no specific duty schedule or hours, default to clinic hours
        working_ranges = [(CLINIC_START, CLINIC_END)]

    # 5. Subtract lunch break
    if lunch_start_time and lunch_end_time:
        l_start = time_to_minutes(lunch_start_time)
        l_end = time_to_minutes(lunch_end_time)
        working_ranges = subtract_interval(working_ranges, l_start, l_end)
    elif not (duty_sched and isinstance(duty_sched, dict) and day_key in duty_sched):
        # Subtract standard clinic lunch 12:00-13:00 for non-split schedules
        working_ranges = subtract_interval(working_ranges, 12 * 60, 13 * 60)

    # 6. Clamp to clinic hours
    clamped_ranges: List[Tuple[int, int]] = []
    for r_start, r_end in working_ranges:
        c_start = max(r_start, CLINIC_START)
        c_end = min(r_end, CLINIC_END)
        if c_end > c_start:
            clamped_ranges.append((c_start, c_end))

    return clamped_ranges


def is_appointment_within_availability(
    practitioner: Optional[Practitioner],
    target_date: date,
    start_time: Any,
    duration_minutes: int,
    branch: Optional[Any] = None,
) -> Tuple[bool, str]:
    """
    Validates the Core Business Rule:
        start_time + duration_minutes <= availability_end
    
    The entire appointment must fit inside one continuous availability window.
    Exact end time is valid (appointment_end == availability_end).
    """
    start_min = time_to_minutes(start_time)
    duration = int(duration_minutes or 0)
    if duration <= 0:
        duration = 15

    end_min = start_min + duration

    # Messages show times in 12-hour format (CLAUDE.md UI convention). Superseded (2026-12-09): 24-hour times
    # ("06:00 – 21:00", "17:00") were shown to staff in booking errors.
    if start_min < CLINIC_START or end_min > CLINIC_END:
        return (
            False,
            f"Appointment ({format_minutes_12h(start_min)} – {format_minutes_12h(end_min)}) "
            f"extends outside clinic operating hours ({format_minutes_12h(CLINIC_START)} – "
            f"{format_minutes_12h(CLINIC_END)})."
        )

    eligible, reason = practitioner_branch_eligibility(practitioner, branch)   # O-1
    if not eligible:
        return (False, reason)

    windows = get_practitioner_working_windows(practitioner, target_date, branch=branch)
    if not windows:
        day_name = target_date.strftime('%A')
        branch_name = f" at {branch.name}" if hasattr(branch, 'name') and branch and getattr(branch, 'name', None) else ""
        return (False, f"Practitioner is not scheduled to work on {day_name}{branch_name}.")

    # Check if the entire appointment fits within at least one continuous window
    for w_start, w_end in windows:
        if w_start <= start_min and end_min <= w_end:
            return (True, "")

    # If it didn't fit, provide a specific helpful error
    # Check if it started inside a window but exceeded the end time
    for w_start, w_end in windows:
        if w_start <= start_min < w_end and end_min > w_end:
            return (
                False,
                f"Appointment duration ({duration} mins) extends beyond practitioner's "
                f"availability end time ({format_minutes_12h(w_end)})."
            )

    return (
        False,
        "The requested appointment time falls outside the practitioner's available working hours."
    )


ACTIVE_BOOKING_STATUSES = ('SCHEDULED', 'CONFIRMED', 'CHECKED_IN', 'IN_PROGRESS')
OVERLAP_MESSAGE = 'This appointment overlaps with an existing appointment for this practitioner.'


def public_booking_busy_ranges(practitioner, branch, target_date, exclude_appointment_id=None) -> List[Tuple[int, int]]:
    """
    O-6 (2026-12-09): busy time for patient-facing booking through a public link, in minutes from midnight.
    - Appointments: the statuses a staff booking checks (ACTIVE_BOOKING_STATUSES), for every client, archived ones
      included (O-4). With a practitioner: theirs at any branch. Without: the branch's appointments with no
      practitioner.
    - Blocks: patient-facing booking treats blocks as unavailable (owner decision 2026-10-26), using the shared rule
      BlockAppointment.affecting() inside the clinic family. Without a practitioner: clinic-wide blocks only.
    - Online bookings waiting for the clinic (PENDING) or confirmed, for the practitioner.
    Superseded (2026-12-09): the rebooking link used its own block rule (the practitioner's blocks or any block without
    a practitioner at the branch), skipped archived clients, and counted completed and no-show appointments.
    """
    from apps.common.clinic_scope import clinic_customer_clinics
    from apps.patients.models import PortalBooking
    family = clinic_customer_clinics(branch)
    appts = Appointment.objects.filter(date=target_date, status__in=ACTIVE_BOOKING_STATUSES, is_deleted=False)
    blocks = BlockAppointment.objects.filter(date=target_date, is_deleted=False, clinic__in=family)
    if practitioner is not None:
        appts = appts.filter(practitioner=practitioner)
        blocks = blocks.filter(BlockAppointment.affecting(practitioner)).distinct()
        portal = PortalBooking.objects.filter(appointment_date=target_date, practitioner=practitioner,
                                              status__in=['PENDING', 'CONFIRMED']).select_related('service')
    else:
        appts = appts.filter(clinic=branch, practitioner__isnull=True)
        blocks = blocks.filter(practitioner__isnull=True, visibility_type='ALL')
        portal = PortalBooking.objects.none()
    if exclude_appointment_id:
        appts = appts.exclude(pk=exclude_appointment_id)
    ranges = [(time_to_minutes(s), time_to_minutes(e)) for s, e in appts.values_list('start_time', 'end_time') if s and e]
    ranges += [(time_to_minutes(s), time_to_minutes(e)) for s, e in blocks.values_list('start_time', 'end_time') if s and e]
    for booking in portal:
        start = time_to_minutes(booking.appointment_time)
        ranges.append((start, start + (booking.service.duration_minutes if booking.service else 60)))
    return ranges


def recurring_unavailable_dates(practitioner, branch, dates, start_time, end_time, duration_minutes) -> List[Dict[str, str]]:
    """
    Final pre-production audit (2026-12-09): the dates of a recurring series that a single booking would refuse.
    The same two checks as AppointmentSerializer.validate: the practitioner's working hours at ``branch``
    (is_appointment_within_availability) and no overlap with the practitioner's active appointments
    (ACTIVE_BOOKING_STATUSES, any branch). Blocks are not checked: staff bookings over a block are allowed
    (owner decision 2026-10-26). Returns [{'date': 'YYYY-MM-DD', 'reason': ...}] in date order; empty when all pass.
    One query for the appointments of all dates, plus the availability lookups per date.
    """
    busy: Dict[date, List[Tuple[time, time]]] = {}
    if practitioner is not None and dates:
        rows = Appointment.objects.filter(
            practitioner=practitioner, date__in=list(dates), status__in=ACTIVE_BOOKING_STATUSES, is_deleted=False,
        ).values_list('date', 'start_time', 'end_time')
        for day, s, e in rows:
            if s and e:
                busy.setdefault(day, []).append((s, e))
    unavailable = []
    for day in dates:
        ok, reason = is_appointment_within_availability(practitioner, day, start_time, duration_minutes, branch=branch)
        if not ok:
            unavailable.append({'date': day.isoformat(), 'reason': reason})
        elif any(start_time < e and end_time > s for s, e in busy.get(day, ())):
            unavailable.append({'date': day.isoformat(), 'reason': OVERLAP_MESSAGE})
    return unavailable


def generate_available_slots(
    practitioner: Optional[Practitioner],
    target_date: date,
    duration_minutes: int,
    booked_ranges: Optional[List[Tuple[int, int]]] = None,
    slot_interval: int = 15,
    branch: Optional[Any] = None,
) -> List[str]:
    """
    Generates available slot start times ('HH:MM') for target_date.
    Ensures that for every slot:
        slot_start + duration_minutes <= window_end
    and slot does not overlap any booked_ranges.
    """
    duration = int(duration_minutes or 15)
    if duration <= 0:
        duration = 15

    windows = get_practitioner_working_windows(practitioner, target_date, branch=branch)
    all_booked = booked_ranges or []

    available_slots: List[str] = []

    for w_start, w_end in windows:
        m = w_start
        # Crucial condition: slot + duration must fit entirely inside this window
        while m + duration <= w_end:
            slot_start = m
            slot_end = m + duration

            if slot_end <= CLINIC_END:
                # Check overlap with existing appointments / blocks
                overlaps = any(
                    slot_start < b_end and slot_end > b_start
                    for b_start, b_end in all_booked
                )
                if not overlaps:
                    available_slots.append(f"{m // 60:02d}:{m % 60:02d}")

            m += slot_interval

    return sorted(list(dict.fromkeys(available_slots)))
