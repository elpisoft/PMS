"""
Utility for broadcasting live occupancy updates to connected clients via
Django Channels / Redis channel layer.

Called from the Appointment post_save signal after status changes that
affect occupancy (IN_PROGRESS, CHECKED_IN, COMPLETED, etc.).
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)


def occupancy_branch_group(clinic_id: int) -> str:
    """
    S3-F (SEC-28, 2026-12-08): one group per branch. OccupancyConsumer joins the groups of the branches whose Diary
    the user may open (apps.appointments.live_access). Superseded (2026-12-08): one group per customer,
    ``occupancy_<main clinic id>``, which sent every branch's practitioner and client names to every connected user.
    """
    return f'occupancy_branch_{int(clinic_id)}'


def emit_occupancy_update(appt) -> None:
    """
    Broadcast an OCCUPANCY_UPDATE event for the given Appointment to all
    WebSocket clients allowed to open the Diary of the appointment's branch (S3-F).

    Safe to call from synchronous Django code (signal handlers, DRF views).
    """
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    clinic_id = getattr(appt, 'clinic_id', None)
    if not clinic_id:
        return

    prac = getattr(appt, 'practitioner', None)
    if prac is None:
        return

    # Determine occupancy status
    occupied_statuses = {'IN_PROGRESS', 'CHECKED_IN', 'ARRIVED'}
    occupancy_status = 'occupied' if appt.status in occupied_statuses else 'available'

    patient_name = ''
    if appt.patient:
        try:
            patient_name = appt.patient.get_full_name()
        except Exception:
            pass

    service_name = ''
    if appt.service:
        try:
            service_name = appt.service.name
        except Exception:
            pass

    prac_name = ''
    if prac.user:
        try:
            prac_name = prac.user.get_full_name()
        except Exception:
            pass

    payload = {
        'type':            'OCCUPANCY_UPDATE',
        'practitioner_id': prac.id,
        'name':            prac_name,
        'status':          occupancy_status,
        'current_patient': patient_name if occupancy_status == 'occupied' else None,
        'start_time':      str(appt.start_time) if appt.start_time else None,
        'service':         service_name,
        'appointment_id':  appt.id,
        'appt_status':     appt.status,
    }

    group_name = occupancy_branch_group(clinic_id)

    try:
        async_to_sync(channel_layer.group_send)(
            group_name,
            {
                'type':    'occupancy_update',   # maps to OccupancyConsumer.occupancy_update()
                'clinic_id': clinic_id,           # checked again by the consumer; never sent to the browser
                'payload': payload,
            },
        )
        logger.debug(
            '[occupancy_events] sent OCCUPANCY_UPDATE → group=%s prac=%s status=%s',
            group_name, prac.id, occupancy_status,
        )
    except Exception as exc:
        logger.warning('[occupancy_events] group_send failed: %s', exc)
