"""
Clinic packages (package templates), client concern 8.A, 2026-12-26.

A clinic defines its standard packages once (Manage > Clinical > Clinic Packages). Staff add a Private Package Session for a
patient from an active one, and the patient's package keeps its own copy. These tests follow the eight points of the
client's section A: create packages with several services and a quantity for each, a price that stands on its own, edit,
activate and deactivate, make the active ones available to staff, keep them out of online booking, and never let a change
reach a package a patient already has. They also cover who may do what, and that one clinic never sees another's.
"""
import json
from datetime import date, time, timedelta
from decimal import Decimal
from unittest import mock

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.clinics.models import Clinic
from apps.patients.models import (
    PackageTemplate,
    PackageTemplateItem,
    PortalLink,
    PrivatePackageSession,
    PrivatePackageSessionUsage,
)
from apps.patients.test_private_package_api import PrivatePackageApiTestBase

TEMPLATES = '/api/package-templates/'
PACKAGES = '/api/private-packages/'

ALL_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY')


def _message(response, field):
    """The text of an error for one field, whether DRF gave a string or a list."""
    value = response.data.get(field)
    if isinstance(value, (list, tuple)):
        value = ' '.join(str(v) for v in value)
    return str(value)


class TemplateTestBase(PrivatePackageApiTestBase):
    """The client's example: one initial assessment, six treatments and one reassessment."""

    def setUp(self):
        super().setUp()
        self.initial = self._service('Initial Assessment', Decimal('1500'))
        self.treatment = self._service('Neuro Treatment', Decimal('1500'))
        self.reassess = self._service('Reassessment', Decimal('1000'))
        self._emails = 0

    def _as(self, role, clinic=None):
        self._emails += 1
        user = self._user(f'{role.lower()}-{self._emails}@x.com', role, clinic)
        self.client.force_authenticate(user)
        return user

    def _template_payload(self, **overrides):
        data = {
            'name': 'Neurological Rehabilitation',
            'description': 'One initial assessment, six treatments and one reassessment.',
            'price': '8000.00',
            'validity_days': None,
            'items': [
                {'service': self.initial.id, 'quantity': 1},
                {'service': self.treatment.id, 'quantity': 6},
                {'service': self.reassess.id, 'quantity': 1},
            ],
        }
        data.update(overrides)
        return data

    def _post_template(self, expect=201, **overrides):
        response = self.client.post(TEMPLATES, self._template_payload(**overrides), format='json')
        self.assertEqual(response.status_code, expect, response.data)
        return response

    def _appointment_on(self, service, day, hour=9):
        return Appointment.objects.create(
            clinic=self.clinic, patient=self.patient, practitioner=self.practitioner,
            service=service, status='SCHEDULED',
            date=day, start_time=time(hour, 0), end_time=time(hour, 30),
        )


# ── A.1 to A.4: create, with several services and a quantity for each ───────

class CreateTemplateTests(TemplateTestBase):
    def test_the_neurological_rehabilitation_example(self):
        data = self._post_template().data

        self.assertEqual(data['name'], 'Neurological Rehabilitation')
        self.assertEqual(
            [(i['service_name'], i['quantity']) for i in data['items']],
            [('Initial Assessment', 1), ('Neuro Treatment', 6), ('Reassessment', 1)],
        )
        self.assertEqual(data['total_sessions'], 8)
        self.assertTrue(data['is_active'])
        self.assertIsNone(data['validity_days'])
        self.assertEqual(data['assigned_count'], 0)
        self.assertEqual(data['created_by_name'], self.admin.get_full_name())
        self.assertEqual(PackageTemplate.objects.get(pk=data['id']).clinic, self.clinic)

    def test_four_six_and_eight_session_packages(self):
        for sessions in (4, 6, 8):
            with self.subTest(sessions):
                data = self._post_template(
                    name=f'{sessions}-session Physio',
                    items=[{'service': self.physio.id, 'quantity': sessions}],
                ).data
                self.assertEqual(data['total_sessions'], sessions)

    def test_each_service_keeps_its_own_number_of_sessions(self):
        data = self._post_template().data
        by_service = {i['service']: i['quantity'] for i in data['items']}
        self.assertEqual(by_service, {self.initial.id: 1, self.treatment.id: 6, self.reassess.id: 1})

    def test_the_price_stands_on_its_own(self):
        """Cheaper than, dearer than and unrelated to the services' own prices (11,500 in total)."""
        for index, price in enumerate(('8000.00', '20000.00', '0.00')):
            with self.subTest(price):
                data = self._post_template(name=f'Package {index}', price=price).data
                self.assertEqual(data['price'], price)
                self.assertEqual(data['regular_total'], '11500.00')

    def test_bad_prices_are_refused(self):
        for price in ('-1', 'abc', '100000000.00', '12.345'):
            with self.subTest(price):
                self._post_template(expect=400, price=price)
        response = self.client.post(
            TEMPLATES, {k: v for k, v in self._template_payload().items() if k != 'price'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('price', response.data)
        self.assertEqual(PackageTemplate.objects.count(), 0)

    def test_the_largest_price_the_column_holds_is_accepted(self):
        self.assertEqual(self._post_template(price='99999999.99').data['price'], '99999999.99')

    def test_a_service_can_only_be_listed_once_and_quantities_start_at_one(self):
        twice = [{'service': self.physio.id, 'quantity': 1}, {'service': self.physio.id, 'quantity': 2}]
        self.assertIn('once', _message(self._post_template(expect=400, items=twice), 'items'))
        self._post_template(expect=400, items=[{'service': self.physio.id, 'quantity': 0}])
        self._post_template(expect=400, items=[{'service': self.physio.id, 'quantity': 1000}])
        self.assertEqual(PackageTemplate.objects.count(), 0)

    def test_at_least_one_service_is_needed(self):
        self._post_template(expect=400, items=[])
        response = self.client.post(
            TEMPLATES, {k: v for k, v in self._template_payload().items() if k != 'items'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('items', response.data)

    def test_only_active_services_of_this_clinic_can_be_included(self):
        other = self._service('Elsewhere', Decimal('100'), clinic=self.other_clinic)
        off = self._service('Switched off', Decimal('100'), is_active=False)
        gone = self._service('Removed', Decimal('100'), is_deleted=True)
        for service_id in (other.id, off.id, gone.id, 999999):
            with self.subTest(service_id):
                self._post_template(expect=400, items=[{'service': service_id, 'quantity': 1}])
        self.assertEqual(PackageTemplate.objects.count(), 0)

    def test_a_service_of_a_branch_of_the_clinic_can_be_included(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        at_branch = self._service('Branch only', Decimal('300'), clinic=branch)
        self._post_template(items=[{'service': at_branch.id, 'quantity': 2}])

    def test_name_rules(self):
        self._post_template(expect=400, name='')
        self._post_template(expect=400, name='   ')
        self._post_template(expect=400, name='x' * 201)
        self.assertEqual(self._post_template(name='  Neuro   Rehab  ').data['name'], 'Neuro Rehab')

    def test_a_name_is_used_once_per_clinic_whatever_the_capitals(self):
        self._post_template()
        clash = self._post_template(expect=400, name='NEUROLOGICAL rehabilitation')
        self.assertIn('already exists', _message(clash, 'name'))
        self.assertEqual(PackageTemplate.objects.filter(clinic=self.clinic).count(), 1)

    def test_the_database_refuses_the_same_name_in_other_capitals_even_if_the_check_is_skipped(self):
        PackageTemplate.objects.create(clinic=self.clinic, name='Neuro Rehab', price=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PackageTemplate.objects.create(clinic=self.clinic, name='neuro rehab', price=1)

    def test_two_clinics_may_use_the_same_name(self):
        PackageTemplate.objects.create(clinic=self.other_clinic, name='Neurological Rehabilitation', price=1)
        self._post_template()

    def test_description_has_a_limit_and_can_be_left_out(self):
        self._post_template(expect=400, description='x' * 1001)
        data = {k: v for k, v in self._template_payload().items() if k != 'description'}
        response = self.client.post(TEMPLATES, data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['description'], '')

    def test_validity_is_optional_and_limited(self):
        self.assertEqual(self._post_template(name='A', validity_days=90).data['validity_days'], 90)
        self.assertIsNone(self._post_template(name='B', validity_days=None).data['validity_days'])
        for bad in (0, -5, 3651, 'abc'):
            with self.subTest(bad):
                self._post_template(expect=400, name=f'C{bad}', validity_days=bad)

    def test_it_is_not_active_unless_asked(self):
        self.assertFalse(self._post_template(is_active=False).data['is_active'])


# ── A.5: edit, activate, deactivate ─────────────────────────────────────────

class EditTemplateTests(TemplateTestBase):
    def setUp(self):
        super().setUp()
        self.tid = self._post_template().data['id']
        self.url = f'{TEMPLATES}{self.tid}/'

    def _patch(self, data, expect=200):
        response = self.client.patch(self.url, data, format='json')
        self.assertEqual(response.status_code, expect, response.data)
        return response

    def test_edit_name_description_price_and_validity(self):
        editor = self._as('BRANCH_MANAGER')
        data = self._patch({'name': 'Neuro Rehab Plus', 'description': 'New text', 'price': '9500.00', 'validity_days': 120}).data
        self.assertEqual(
            (data['name'], data['description'], data['price'], data['validity_days']),
            ('Neuro Rehab Plus', 'New text', '9500.00', 120),
        )
        row = PackageTemplate.objects.get(pk=self.tid)
        self.assertEqual(row.modified_by, editor)
        self.assertEqual(row.created_by, self.admin)
        self.assertEqual(data['modified_by_name'], editor.get_full_name())

    def test_validity_and_description_can_be_cleared(self):
        self._patch({'validity_days': 60})
        data = self._patch({'validity_days': None, 'description': ''}).data
        self.assertIsNone(data['validity_days'])
        self.assertEqual(data['description'], '')

    def test_editing_the_services_replaces_the_list_and_keeps_the_order_entered(self):
        data = self._patch({'items': [
            {'service': self.reassess.id, 'quantity': 2},
            {'service': self.initial.id, 'quantity': 1},
        ]}).data
        self.assertEqual([(i['service_name'], i['quantity']) for i in data['items']],
                         [('Reassessment', 2), ('Initial Assessment', 1)])
        self.assertEqual(data['total_sessions'], 3)
        self.assertEqual(PackageTemplateItem.objects.filter(template_id=self.tid).count(), 2)

    def test_an_edit_that_fails_changes_nothing(self):
        before = self.client.get(self.url).data
        self._patch({'name': 'Half saved', 'items': [{'service': 999999, 'quantity': 1}]}, expect=400)
        self.assertEqual(self.client.get(self.url).data, before)

    def test_a_name_taken_by_another_package_is_refused_but_its_own_is_fine(self):
        self._post_template(name='Second package')
        self.assertIn('already exists', _message(self._patch({'name': 'second PACKAGE'}, expect=400), 'name'))
        self._patch({'name': 'NEUROLOGICAL REHABILITATION'})   # only the capitals of its own name change

    def test_turn_off_and_on_again(self):
        self.assertFalse(self._patch({'is_active': False}).data['is_active'])
        self.assertTrue(self._patch({'is_active': True}).data['is_active'])

    def test_the_list_can_be_limited_to_the_active_ones(self):
        self._post_template(name='Second package')
        self._patch({'is_active': False})
        everything = self.client.get(TEMPLATES).data
        active = self.client.get(TEMPLATES, {'is_active': 'true'}).data
        off = self.client.get(TEMPLATES, {'is_active': 'false'}).data
        self.assertEqual(len(everything), 2)
        self.assertEqual([t['name'] for t in active], ['Second package'])
        self.assertEqual([t['id'] for t in off], [self.tid])

    def test_the_list_is_in_name_order(self):
        self._post_template(name='Alpha')
        self._post_template(name='Zeta')
        self.assertEqual([t['name'] for t in self.client.get(TEMPLATES).data],
                         ['Alpha', 'Neurological Rehabilitation', 'Zeta'])

    def test_there_is_no_delete_and_no_full_replace(self):
        self.assertEqual(self.client.delete(self.url).status_code, 405)
        self.assertEqual(self.client.put(self.url, self._template_payload(), format='json').status_code, 405)
        self.assertTrue(PackageTemplate.objects.filter(pk=self.tid).exists())

    def test_a_service_turned_off_later_is_flagged(self):
        self.treatment.is_active = False
        self.treatment.save()
        data = self.client.get(self.url).data
        self.assertEqual(data['unavailable_services'], ['Neuro Treatment'])
        flags = {i['service_name']: i['is_available'] for i in data['items']}
        self.assertEqual(flags, {'Initial Assessment': True, 'Neuro Treatment': False, 'Reassessment': True})


# ── Who may do what, and one clinic never sees another's ────────────────────

class TemplatePermissionTests(TemplateTestBase):
    def test_only_owner_and_branch_manager_can_create_and_edit(self):
        tid = self._post_template().data['id']
        for role in ('OWNER', 'BRANCH_MANAGER'):
            with self.subTest(role):
                self._as(role)
                self.assertEqual(
                    self.client.post(TEMPLATES, self._template_payload(name=f'By {role}'), format='json').status_code, 201,
                )
                self.assertEqual(self.client.patch(f'{TEMPLATES}{tid}/', {'description': role}, format='json').status_code, 200)
        before = PackageTemplate.objects.count()
        for role in ('STAFF', 'PRACTITIONER', 'FINANCE', 'READ_ONLY'):
            with self.subTest(role):
                self._as(role)
                self.assertEqual(
                    self.client.post(TEMPLATES, self._template_payload(name=f'By {role}'), format='json').status_code, 403,
                )
                self.assertEqual(self.client.patch(f'{TEMPLATES}{tid}/', {'name': 'Hijacked'}, format='json').status_code, 403)
        self.assertEqual(PackageTemplate.objects.count(), before)
        self.assertNotEqual(PackageTemplate.objects.get(pk=tid).name, 'Hijacked')

    def test_everyone_signed_in_can_read_the_clinics_list(self):
        self._post_template()
        for role in ALL_ROLES:
            with self.subTest(role):
                self._as(role)
                listed = self.client.get(TEMPLATES)
                self.assertEqual(listed.status_code, 200)
                self.assertEqual([t['name'] for t in listed.data], ['Neurological Rehabilitation'])

    def test_signed_out_gets_nothing(self):
        tid = self._post_template().data['id']
        signed_out = APIClient()
        self.assertEqual(signed_out.get(TEMPLATES).status_code, 401)
        self.assertEqual(signed_out.get(f'{TEMPLATES}{tid}/').status_code, 401)
        self.assertEqual(signed_out.post(TEMPLATES, self._template_payload(name='X'), format='json').status_code, 401)

    def test_another_clinic_cannot_see_or_change_the_list(self):
        tid = self._post_template().data['id']
        stranger = self._user('stranger@x.com', 'OWNER', clinic=self.other_clinic)
        self.client.force_authenticate(stranger)
        self.assertEqual(self.client.get(TEMPLATES).data, [])
        self.assertEqual(self.client.get(f'{TEMPLATES}{tid}/').status_code, 404)
        self.assertEqual(self.client.patch(f'{TEMPLATES}{tid}/', {'name': 'Taken over'}, format='json').status_code, 404)
        # ... and cannot put this clinic's services into a package of their own
        mine = self.client.post(TEMPLATES, self._template_payload(name='Theirs'), format='json')
        self.assertEqual(mine.status_code, 400)
        self.assertEqual(PackageTemplate.objects.get(pk=tid).name, 'Neurological Rehabilitation')

    def test_every_branch_shares_the_main_clinics_list(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        self._post_template()
        for role in ('STAFF', 'BRANCH_MANAGER'):
            with self.subTest(role):
                self._as(role, clinic=branch)
                self.assertEqual([t['name'] for t in self.client.get(TEMPLATES).data], ['Neurological Rehabilitation'])

    def test_a_branch_manager_at_a_branch_adds_to_the_main_clinics_list(self):
        branch = Clinic.objects.create(name='Branch', parent_clinic=self.clinic)
        self._as('BRANCH_MANAGER', clinic=branch)
        data = self._post_template().data
        self.assertEqual(PackageTemplate.objects.get(pk=data['id']).clinic, self.clinic)

    def test_an_account_with_no_clinic_sees_and_makes_nothing(self):
        loner = User.objects.create_user(
            email='loner@x.com', password='testpassword123', first_name='L', last_name='N', role='OWNER',
        )
        self.client.force_authenticate(loner)
        self.assertEqual(self.client.get(TEMPLATES).data, [])
        self._post_template(expect=400)
        self.assertEqual(PackageTemplate.objects.count(), 0)


# ── A.6 and A.8: staff add a package from an active one; nothing reaches it later ──

class AddPackageFromTemplateTests(TemplateTestBase):
    def setUp(self):
        super().setUp()
        self.tid = self._post_template(validity_days=None).data['id']
        self.staff = self._as('STAFF')

    def _add(self, expect=201, **extra):
        body = {'patient': self.patient.id, 'template': self.tid}
        body.update(extra)
        response = self.client.post(PACKAGES, body, format='json')
        self.assertEqual(response.status_code, expect, response.data)
        return response

    def _as_owner(self):
        self.client.force_authenticate(self.admin)

    def test_front_desk_adds_a_package_from_a_clinic_package(self):
        data = self._add(notes='Paid in two parts').data

        self.assertEqual(data['title'], 'Neurological Rehabilitation')
        self.assertEqual(data['price'], '8000.00')
        self.assertEqual(
            [(i['service_name'], i['quantity'], i['used']) for i in data['items']],
            [('Initial Assessment', 1, 0), ('Neuro Treatment', 6, 0), ('Reassessment', 1, 0)],
        )
        self.assertEqual((data['total_sessions'], data['used_sessions'], data['remaining_sessions']), (8, 0, 8))
        self.assertEqual(data['source_template'], self.tid)
        self.assertEqual(data['source_template_name'], 'Neurological Rehabilitation')
        self.assertEqual(data['notes'], 'Paid in two parts')
        self.assertIsNone(data['expires_on'])
        self.assertFalse(data['is_expired'])
        package = PrivatePackageSession.objects.get(pk=data['id'])
        self.assertEqual(package.created_by, self.staff)
        self.assertEqual(package.patient, self.patient)

    def test_the_package_invoice_uses_the_clinic_packages_price_not_the_service_prices(self):
        package = PrivatePackageSession.objects.get(pk=self._add().data['id'])
        self.assertEqual(package.invoice.total_amount, Decimal('8000.00'))
        self.assertEqual(
            list(package.invoice.items.values_list('description', flat=True)),
            ['Package: Neurological Rehabilitation'],
        )

    def test_the_history_records_which_clinic_package_it_came_from(self):
        package = PrivatePackageSession.objects.get(pk=self._add().data['id'])
        log = package.audit_logs.get(action='CREATED')
        self.assertEqual(log.user, self.staff)
        self.assertEqual(log.changes['clinic_package'], {'id': self.tid, 'name': 'Neurological Rehabilitation'})
        self.assertEqual(log.changes['price'], '8000.00')

    def test_a_patient_can_buy_the_same_package_more_than_once_and_each_has_its_own_balance(self):
        first = self._add().data['id']
        second = self._add().data['id']
        self.assertNotEqual(first, second)

        appointment = self._appointment(self.treatment)
        assigned = self.client.post(f'{PACKAGES}{first}/assign-appointment/', {'appointment': appointment.id}, format='json')
        self.assertEqual(assigned.status_code, 200, assigned.data)

        self.assertEqual(self.client.get(f'{PACKAGES}{first}/').data['used_sessions'], 1)
        self.assertEqual(self.client.get(f'{PACKAGES}{second}/').data['used_sessions'], 0)
        self._as_owner()
        self.assertEqual(self.client.get(f'{TEMPLATES}{self.tid}/').data['assigned_count'], 2)

    def test_sessions_are_tracked_separately_for_each_service(self):
        pid = self._add().data['id']
        appointment = self._appointment(self.treatment)
        self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': appointment.id}, format='json')

        items = {i['service_name']: (i['quantity'], i['used'], i['remaining'])
                 for i in self.client.get(f'{PACKAGES}{pid}/').data['items']}
        self.assertEqual(items, {
            'Initial Assessment': (1, 0, 1),
            'Neuro Treatment': (6, 1, 5),
            'Reassessment': (1, 0, 1),
        })

    def test_a_service_outside_the_package_cannot_use_it(self):
        pid = self._add().data['id']
        appointment = self._appointment(self.physio)     # not part of this package
        response = self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': appointment.id}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_changing_the_clinic_package_never_changes_a_package_already_given(self):
        """A.8: the name, price, services, quantities, invoice and expiry of an existing package stay as bought."""
        self._as_owner()
        self.client.patch(f'{TEMPLATES}{self.tid}/', {'validity_days': 30}, format='json')
        self.client.force_authenticate(self.staff)
        pid = self._add().data['id']
        before = self.client.get(f'{PACKAGES}{pid}/').data

        self._as_owner()
        edited = self.client.patch(f'{TEMPLATES}{self.tid}/', {
            'name': 'Renamed package', 'price': '9999.00', 'validity_days': 365, 'description': 'changed',
            'items': [{'service': self.initial.id, 'quantity': 2}],
        }, format='json')
        self.assertEqual(edited.status_code, 200, edited.data)

        after = self.client.get(f'{PACKAGES}{pid}/').data
        for field in ('title', 'price', 'expires_on', 'invoice_total', 'total_sessions', 'status'):
            self.assertEqual(after[field], before[field], field)
        self.assertEqual(
            [(i['service'], i['quantity']) for i in after['items']],
            [(i['service'], i['quantity']) for i in before['items']],
        )
        self.assertEqual(after['source_template'], self.tid)

        # ... while a package added now follows the new version
        self.client.force_authenticate(self.staff)
        newer = self._add().data
        self.assertEqual((newer['title'], newer['price'], newer['total_sessions']), ('Renamed package', '9999.00', 2))

    def test_turning_a_clinic_package_off_leaves_existing_packages_working(self):
        pid = self._add().data['id']
        self._as_owner()
        self.client.patch(f'{TEMPLATES}{self.tid}/', {'is_active': False}, format='json')

        self.client.force_authenticate(self.staff)
        appointment = self._appointment(self.treatment)
        assigned = self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': appointment.id}, format='json')
        self.assertEqual(assigned.status_code, 200, assigned.data)
        self.assertEqual(self.client.get(f'{PACKAGES}{pid}/').data['status'], 'ACTIVE')

    def test_an_inactive_clinic_package_cannot_be_given_to_a_patient(self):
        self._as_owner()
        self.client.patch(f'{TEMPLATES}{self.tid}/', {'is_active': False}, format='json')
        self.client.force_authenticate(self.staff)
        response = self._add(expect=400)
        self.assertIn('not active', _message(response, 'template'))
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_removing_the_template_row_keeps_every_package_made_from_it(self):
        pid = self._add().data['id']
        PackageTemplate.objects.get(pk=self.tid).delete()
        package = PrivatePackageSession.objects.get(pk=pid)
        self.assertIsNone(package.source_template)
        self.assertEqual((package.title, package.price, package.items.count()), ('Neurological Rehabilitation', Decimal('8000.00'), 3))

    def test_a_service_that_was_turned_off_blocks_the_package_with_a_clear_message(self):
        self.treatment.is_active = False
        self.treatment.save()
        response = self._add(expect=400)
        message = _message(response, 'template')
        self.assertIn('Neuro Treatment', message)
        self.assertIn('Clinic Packages', message)
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_a_removed_service_blocks_the_package_too(self):
        self.reassess.is_deleted = True
        self.reassess.save()
        self.assertIn('Reassessment', _message(self._add(expect=400), 'template'))

    def test_a_clinic_package_of_another_clinic_is_refused(self):
        foreign_service = self._service('Elsewhere', Decimal('100'), clinic=self.other_clinic)
        foreign = PackageTemplate.objects.create(clinic=self.other_clinic, name='Foreign', price=1)
        PackageTemplateItem.objects.create(template=foreign, service=foreign_service, quantity=1)
        response = self._add(expect=400, template=foreign.id)
        self.assertIn('not found', _message(response, 'template'))
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_an_unknown_or_malformed_clinic_package_is_refused(self):
        self._add(expect=400, template=999999)
        self._add(expect=400, template='abc')

    def test_a_name_price_or_services_sent_with_a_clinic_package_are_refused_not_ignored(self):
        for extra in ({'title': 'My own name'}, {'price': '1.00'}, {'items': [{'service': self.physio.id, 'quantity': 1}]}):
            with self.subTest(list(extra)):
                self.assertIn('takes its name', _message(self._add(expect=400, **extra), 'template'))
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_the_patient_must_still_be_one_the_user_may_see(self):
        stranger = self._patient('Stranger', self.other_clinic)
        response = self._add(expect=400, patient=stranger.id)
        self.assertIn('patient', response.data)
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_a_patient_is_needed(self):
        response = self.client.post(PACKAGES, {'template': self.tid}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PrivatePackageSession.objects.count(), 0)

    def test_every_role_that_could_add_packages_can_add_one_from_a_clinic_package(self):
        # Superseded (2026-12-28, 8.G): a Practitioner could add one too; now only the Owner, Branch Manager and Staff.
        for role in ('OWNER', 'BRANCH_MANAGER', 'STAFF'):
            with self.subTest(role):
                self._as(role)
                self._add()
        for role in ('PRACTITIONER', 'FINANCE', 'READ_ONLY'):
            with self.subTest(role):
                self._as(role)
                self._add(expect=403)

    def test_only_owner_and_branch_manager_can_make_a_custom_package(self):
        for role in ('OWNER', 'BRANCH_MANAGER'):
            with self.subTest(role):
                self._as(role)
                response = self.client.post(PACKAGES, self._payload(title=f'Custom by {role}'), format='json')
                self.assertEqual(response.status_code, 201, response.data)
                self.assertIsNone(response.data['source_template'])
        before = PrivatePackageSession.objects.count()
        for role in ('STAFF',):
            with self.subTest(role):
                self._as(role)
                response = self.client.post(PACKAGES, self._payload(title='Sneaky'), format='json')
                self.assertEqual(response.status_code, 403)
                self.assertIn('custom package', str(response.data['detail']))
        # Superseded (2026-12-28, 8.G): a Practitioner now has no package rights at all, so the refusal is the general one.
        self._as('PRACTITIONER')
        self.assertEqual(self.client.post(PACKAGES, self._payload(title='Sneaky'), format='json').status_code, 403)
        self.assertEqual(PrivatePackageSession.objects.count(), before)


# ── Validity (the "Validity Period" field) ──────────────────────────────────

class ValidityTests(TemplateTestBase):
    def setUp(self):
        super().setUp()
        self.tid = self._post_template(validity_days=90).data['id']
        self._as('STAFF')

    def _add(self):
        response = self.client.post(PACKAGES, {'patient': self.patient.id, 'template': self.tid}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_the_last_day_is_counted_from_the_day_the_package_is_added(self):
        with mock.patch('apps.patients.services.package_service.timezone.localdate', return_value=date(2026, 3, 1)):
            data = self._add()
        self.assertEqual(data['expires_on'], '2026-05-30')
        self.assertEqual(
            PrivatePackageSession.objects.get(pk=data['id']).audit_logs.get(action='CREATED').changes['expires_on'],
            '2026-05-30',
        )

    def test_no_validity_means_no_expiry(self):
        self.client.force_authenticate(self.admin)
        self.client.patch(f'{TEMPLATES}{self.tid}/', {'validity_days': None}, format='json')
        self.client.force_authenticate(self._user('s2@x.com', 'STAFF'))
        self.assertIsNone(self._add()['expires_on'])

    def test_a_session_can_be_used_up_to_and_including_the_last_day_but_not_after(self):
        pid = self._add()['id']
        last_day = date(2026, 1, 10)
        PrivatePackageSession.objects.filter(pk=pid).update(expires_on=last_day)

        on_time = self._appointment_on(self.treatment, last_day)
        ok = self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': on_time.id}, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)

        late = self._appointment_on(self.treatment, last_day + timedelta(days=1), hour=11)
        refused = self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': late.id}, format='json')
        self.assertEqual(refused.status_code, 400)
        self.assertIn('expired on Jan 10, 2026', _message(refused, 'appointment'))
        self.assertFalse(PrivatePackageSessionUsage.objects.filter(appointment=late).exists())

    def test_a_package_with_no_expiry_has_no_limit(self):
        self.client.force_authenticate(self.admin)
        pid = self.client.post(PACKAGES, self._payload(), format='json').data['id']
        far = self._appointment_on(self.physio, date(2040, 1, 1))
        ok = self.client.post(f'{PACKAGES}{pid}/assign-appointment/', {'appointment': far.id}, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)

    def test_the_package_says_when_it_has_expired(self):
        pid = self._add()['id']
        today = timezone.localdate()
        for expires_on, expected in ((today - timedelta(days=1), True), (today, False), (today + timedelta(days=1), False), (None, False)):
            with self.subTest(expires_on):
                PrivatePackageSession.objects.filter(pk=pid).update(expires_on=expires_on)
                self.assertEqual(self.client.get(f'{PACKAGES}{pid}/').data['is_expired'], expected)


# ── A.7: never in online booking ─────────────────────────────────────────────

class HiddenFromOnlineBookingTests(TemplateTestBase):
    def setUp(self):
        super().setUp()
        self.link, _ = PortalLink.get_or_create_for_clinic(self.clinic)
        self.public = APIClient()
        self.public_url = f'/api/public/portal/{self.link.token}/'

    def _public_payload(self):
        response = self.public.get(self.public_url)
        self.assertEqual(response.status_code, 200)
        return response

    def test_a_clinic_package_changes_nothing_in_the_public_booking_page(self):
        before = json.dumps(self._public_payload().data, sort_keys=True, default=str)

        tid = self._post_template().data['id']
        self.client.force_authenticate(self._user('desk@x.com', 'STAFF'))
        self.client.post(PACKAGES, {'patient': self.patient.id, 'template': tid}, format='json')
        self.client.force_authenticate(self.admin)
        self.client.patch(f'{TEMPLATES}{tid}/', {'is_active': False}, format='json')

        response = self._public_payload()
        self.assertEqual(json.dumps(response.data, sort_keys=True, default=str), before)
        text = response.content.decode()
        self.assertNotIn('Neurological Rehabilitation', text)
        self.assertNotIn('package-templates', text)

    def test_the_services_in_a_package_stay_bookable_one_by_one(self):
        self._post_template()
        listed = {
            service['name']
            for category in self._public_payload().data['categories']
            for service in category['services']
        }
        self.assertTrue({'Initial Assessment', 'Neuro Treatment', 'Reassessment'} <= listed)

    def test_the_clinic_packages_api_is_closed_to_the_public(self):
        tid = self._post_template().data['id']
        self.assertEqual(self.public.get(TEMPLATES).status_code, 401)
        self.assertEqual(self.public.get(f'{TEMPLATES}{tid}/').status_code, 401)
        self.assertEqual(self.public.get(PACKAGES).status_code, 401)
        self.assertEqual(self.public.post(PACKAGES, {'patient': self.patient.id, 'template': tid}, format='json').status_code, 401)
