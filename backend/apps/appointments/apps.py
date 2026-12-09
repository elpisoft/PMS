from django.apps import AppConfig


class AppointmentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.appointments'

    def ready(self):
        # Register the post_save signal that broadcasts occupancy updates.
        from django.db.models.signals import post_save
        from .models import Appointment
        from .signals import broadcast_occupancy_on_status_change

        post_save.connect(broadcast_occupancy_on_status_change, sender=Appointment)

        # S3-F (SEC-28): tell open Diary / occupancy sockets when a user's branch access changes.
        from .live_access import connect_signals
        connect_signals()

        # P2 (2026-12-08): clear the Diary practitioner list cache when staff, access rows or clinics change.
        from . import practitioner_cache
        practitioner_cache.connect_signals()
