"""
Keeps package sessions in step with appointment status changes (client concern 8.D, 2026-12-26).

The rules live in services/package_session_rules.py; this module only connects them to the Appointment model, so every
way an appointment can change (the Diary, the check-in / start / complete buttons, a saved clinical note, a cancellation,
a patient's own link, a deletion) goes through them. It is connected in `PatientsConfig.ready()`.
"""
from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from apps.appointments.models import Appointment
from apps.patients.services import package_session_rules as rules


@receiver(pre_save, sender=Appointment, dispatch_uid='patients.package_sessions.pre_save')
def before_appointment_saved(sender, instance, update_fields=None, **kwargs):
    rules.remember_previous(instance, update_fields)
    rules.guard_reactivation(instance)


@receiver(post_save, sender=Appointment, dispatch_uid='patients.package_sessions.post_save')
def after_appointment_saved(sender, instance, created, **kwargs):
    rules.follow_status_change(instance, created=created)


@receiver(pre_delete, sender=Appointment, dispatch_uid='patients.package_sessions.pre_delete')
def before_appointment_deleted(sender, instance, **kwargs):
    rules.follow_deletion(instance)
