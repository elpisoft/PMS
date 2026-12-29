"""
`repair_staff_discipline` (client concern 4, 2026-12-24): report, and optionally clear, the Occupational Therapy value the
old staff form left on receptionists and other people who are not practitioners.

It must never change a practitioner, must change nothing without --apply, and must not print names or emails.

Synthetic data only.
"""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.clinics.models import Clinic, Practitioner

OT = 'OCCUPATIONAL_THERAPY'
PT = 'PHYSICAL_THERAPY'
PHONE = '+639171234567'


class RepairStaffDisciplineTests(TestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Clinic 1')
        self.receptionist = self.person('desk@example.com', 'STAFF', discipline=OT)
        self.finance = self.person('money@example.com', 'FINANCE', discipline=OT)
        self.owner = self.person('boss@example.com', 'OWNER', discipline='SOMETHING')
        self.clean_staff = self.person('clean@example.com', 'STAFF')
        self.dr_ot = self.practitioner('dr.ot@example.com', OT)
        self.dr_pt = self.practitioner('dr.pt@example.com', PT)
        self.dr_blank = self.practitioner('dr.blank@example.com', '')
        # an Owner who is also a practitioner keeps their discipline
        self.owner_dr = self.practitioner('owner.dr@example.com', PT, roles=['OWNER', 'PRACTITIONER'])

    def person(self, email, role, roles=None, **extra):
        return User.objects.create_user(
            email=email, password='x', first_name='Test', last_name='User', clinic=self.clinic,
            clinic_branch=self.clinic, role=role, roles=roles or [role], phone=PHONE, **extra,
        )

    def practitioner(self, email, discipline, roles=None):
        user = self.person(email, 'PRACTITIONER', roles=roles, discipline=discipline)
        Practitioner.objects.create(user=user, clinic=self.clinic, discipline=discipline)
        return user

    def run_command(self, *args):
        out = StringIO()
        call_command('repair_staff_discipline', *args, stdout=out)
        return out.getvalue()

    def stored(self, user):
        return User.objects.get(pk=user.pk).discipline

    def test_the_report_changes_nothing(self):
        report = self.run_command()

        self.assertEqual(self.stored(self.receptionist), OT)
        self.assertEqual(self.stored(self.finance), OT)
        self.assertEqual(self.stored(self.owner), 'SOMETHING')
        self.assertIn('Report only', report)

    def test_the_report_counts_the_leftovers_and_the_practitioners(self):
        report = self.run_command()

        self.assertIn('3 user(s)', report)                       # receptionist, finance, owner
        self.assertIn('4 practitioner profile(s) in total', report)
        self.assertIn('1 saved as Occupational Therapy', report)  # only dr.ot
        self.assertIn('1 with no discipline yet', report)

    def test_the_report_shows_ids_but_no_names_or_emails(self):
        report = self.run_command()

        self.assertIn(str(self.receptionist.pk), report)
        for hidden in ('desk@example.com', 'money@example.com', 'boss@example.com', 'Test'):
            self.assertNotIn(hidden, report)

    def test_apply_clears_the_leftovers_of_people_who_are_not_practitioners(self):
        report = self.run_command('--apply')

        for user in (self.receptionist, self.finance, self.owner):
            self.assertEqual(self.stored(user), '', user.email)
        self.assertIn('Cleared the leftover discipline on 3 user(s)', report)

    def test_apply_never_touches_a_practitioner(self):
        self.run_command('--apply')

        self.assertEqual(Practitioner.objects.get(user=self.dr_ot).discipline, OT)
        self.assertEqual(Practitioner.objects.get(user=self.dr_pt).discipline, PT)
        self.assertEqual(Practitioner.objects.get(user=self.dr_blank).discipline, '')
        self.assertEqual(Practitioner.objects.get(user=self.owner_dr).discipline, PT)
        # and the copy on their user row stays too
        self.assertEqual(self.stored(self.dr_ot), OT)
        self.assertEqual(self.stored(self.owner_dr), PT)

    def test_a_second_run_finds_nothing_left_to_clear(self):
        self.run_command('--apply')
        report = self.run_command('--apply')

        self.assertIn('0 user(s)', report)
        self.assertIn('Nothing to clear', report)

    def test_with_nothing_to_clear_apply_changes_nothing(self):
        User.objects.filter(pk__in=[self.receptionist.pk, self.finance.pk, self.owner.pk]).update(discipline='')

        report = self.run_command('--apply')

        self.assertIn('Nothing to clear', report)
        self.assertEqual(self.stored(self.dr_ot), OT)
