"""
Count how package sessions stand under the "used when the appointment is Completed" rule. Read-only.

Background (client concern 8.D, 2026-12-26): before this change a session counted as used the moment an appointment was
added to a package. Now it is held then (shown as Booked) and used when the appointment is marked Completed. The numbers
a package shows as "remaining" do not change, because a booked session is still held back from the balance. What changes is how each
held session is described, and a past appointment that was never marked Completed or Cancelled now shows as overdue.

    python manage.py report_package_sessions

Run it before deploying, so the Owner knows how many past appointments staff will need to mark Completed or Cancelled.
It changes nothing and prints counts only: no names, ids or contact details.
"""
from django.core.management.base import BaseCommand
from django.db.models import Count, Sum
from django.utils import timezone

from apps.patients.models import (
    NO_SHOW_STATUSES,
    ClinicPackageSettings,
    PrivatePackageSession,
    PrivatePackageSessionItem,
    PrivatePackageSessionUsage,
    _completed_usages,
    _counted_usages,
)


class Command(BaseCommand):
    help = 'Report (counts only) how many package sessions are completed, booked and overdue. Changes nothing.'

    def handle(self, *args, **options):
        today = timezone.localdate()
        usages = PrivatePackageSessionUsage.objects.all()

        held = _counted_usages(usages)
        completed = _completed_usages(usages)
        counted_no_shows = completed.filter(appointment__status__in=NO_SHOW_STATUSES)
        booked = held.exclude(pk__in=completed.values('pk'))
        booked_upcoming = booked.filter(appointment__date__gte=today)
        booked_overdue = booked.filter(appointment__date__lt=today)

        released = usages.filter(appointment__isnull=False).exclude(pk__in=held.values('pk'))
        orphaned = usages.filter(appointment__isnull=True)

        packages = PrivatePackageSession.objects.all()
        purchased = (
            PrivatePackageSessionItem.objects.filter(package__status='ACTIVE')
            .aggregate(total=Sum('quantity'))['total'] or 0
        )
        by_status = dict(packages.values_list('status').annotate(n=Count('id')))

        rows = [
            ('Packages (all)', packages.count()),
            ('Packages active', by_status.get('ACTIVE', 0)),
            ('Sessions purchased in active packages', purchased),
            ('Sessions held (completed + booked)', held.count()),
            ('  Completed (appointment marked Completed, or a counted no-show)', completed.count()),
            ('    of which counted no-shows', counted_no_shows.count()),
            ('  Booked, upcoming (appointment today or later)', booked_upcoming.count()),
            ('  Booked, overdue (date has passed, never marked Completed or Cancelled)', booked_overdue.count()),
            ('Sessions given back (cancelled, deleted, or no-show returned)', released.count()),
            ('Links whose appointment was deleted for good', orphaned.count()),
            ('Clinics whose rule gives no-show sessions back',
             ClinicPackageSettings.objects.filter(no_show_policy=ClinicPackageSettings.NO_SHOW_RETURNS).count()),
        ]
        self.stdout.write('Package sessions under the "used when Completed" rule (counts only)')
        width = max(len(label) for label, _ in rows)
        for label, value in rows:
            self.stdout.write(f'{label.ljust(width)}  {value}')
        self.stdout.write(
            '\nA booked session is still held back from the balance, so no package\'s "remaining" number changes when this goes live. '
            'The overdue sessions are the ones staff should mark Completed or Cancelled.'
        )
