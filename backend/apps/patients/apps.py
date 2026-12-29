from django.apps import AppConfig


class PatientsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.patients'

    def ready(self):
        from . import signals  # noqa: F401  (connects the package-session rules to appointment changes, client concern 8.D)
