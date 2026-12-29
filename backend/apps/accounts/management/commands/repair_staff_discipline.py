"""
Report, and optionally clear, the discipline values the old staff form left on people who are not practitioners.

Background (client concern 4, 2026-12-24): the staff form held a hidden default of Occupational Therapy and sent it for
every role, so receptionists and other non-practitioners were saved with it. The app no longer shows or stores a
discipline for anyone who is not a practitioner, so those leftovers are harmless, but this command removes them.

    python manage.py repair_staff_discipline            # report only: changes nothing
    python manage.py repair_staff_discipline --apply    # clear the leftover value on non-practitioners

Only the discipline copy on the user row is cleared, and only for people who do not hold the Practitioner role.
A practitioner's own discipline is never touched. The report lists user ids and counts, never names or emails.

It also counts practitioners saved as Occupational Therapy. Before 2026-12-24 that was the database default, so a real
choice cannot be told from a default: the Owner has to review those in Setup, Users, Staff. They are not changed.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

OCCUPATIONAL_THERAPY = 'OCCUPATIONAL_THERAPY'
MAX_IDS_SHOWN = 20


class Command(BaseCommand):
    help = (
        'Report the leftover discipline values on non-practitioners; with --apply, clear them. '
        "Never changes a practitioner's discipline."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply', action='store_true',
            help='Clear the leftover discipline on non-practitioners. Without it, nothing is changed.',
        )

    def handle(self, *args, **options):
        from apps.accounts.models import User
        from apps.clinics.models import Practitioner

        people_with_a_value = User._base_manager.exclude(discipline='')
        leftovers = sorted(
            u.pk for u in people_with_a_value if 'PRACTITIONER' not in u.get_effective_roles()
        )

        live_profiles = Practitioner.objects.filter(is_deleted=False)
        total_practitioners = live_profiles.count()
        saved_as_ot = live_profiles.filter(discipline=OCCUPATIONAL_THERAPY).count()
        blank = live_profiles.filter(discipline='').count()

        self.stdout.write(self.style.MIGRATE_HEADING('Non-practitioners with a discipline stored'))
        self.stdout.write(f'  {len(leftovers)} user(s)' + (f'   ids: {self._ids(leftovers)}' if leftovers else ''))

        self.stdout.write(self.style.MIGRATE_HEADING('Practitioners'))
        self.stdout.write(f'  {total_practitioners} practitioner profile(s) in total')
        self.stdout.write(f'  {saved_as_ot} saved as Occupational Therapy (a real choice or the old default: cannot be told apart)')
        self.stdout.write(f'  {blank} with no discipline yet')

        self.stdout.write('')
        if not leftovers:
            self.stdout.write(self.style.SUCCESS('Nothing to clear.'))
            return

        if not options['apply']:
            self.stdout.write(f'Report only. Run with --apply to clear the {len(leftovers)} leftover value(s) above.')
            return

        with transaction.atomic():
            cleared = User._base_manager.filter(pk__in=leftovers).update(discipline='')
        self.stdout.write(self.style.SUCCESS(f'Cleared the leftover discipline on {cleared} user(s).'))

    @staticmethod
    def _ids(ids):
        shown = ', '.join(str(i) for i in ids[:MAX_IDS_SHOWN])
        return shown + (f', ... (+{len(ids) - MAX_IDS_SHOWN} more)' if len(ids) > MAX_IDS_SHOWN else '')
