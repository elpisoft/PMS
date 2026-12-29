"""
Package roles, client concern 8.G, 2026-12-28.

The client's section G asks that package management use Malasakit's existing roles, and gives this table:

                                        Administrator   Receptionist   Clinician
  Create or edit package templates      Yes             No             No
  Assign packages to patients           Yes             Yes            No
  View remaining sessions               Yes             Yes            Yes
  Record payments                       Yes             Yes            No
  View financial information            Yes             Yes            Restricted
  Process refunds                       Authorised only No             No
  Adjust session balances               Authorised only No             No

Here "Administrator" is the Owner and the Branch Manager, "Receptionist" is Staff (front desk) and "Clinician" is the
Practitioner. Finance keeps the billing rights it already had, and Read only only reads.

The Owner decided (2026-12-28) what the table leaves open, who changes a package that was already given:

  * Front desk edits the notes only.
  * A Branch Manager also renames the package and changes its status (cancel, complete, reopen).
  * Only the Owner changes the price, and only the Owner changes the session numbers (Adjust sessions, with a reason).
  * Refunds, and lowering what is owed, stay with the Owner.

Written out on purpose, never read from `package_access`: a test that reads the list it is checking passes whatever that list
forgot.
"""
from apps.patients.models import PrivatePackageSession, PrivatePackageSessionAuditLog
from apps.patients.test_package_dashboard import NEURO_PRICE, DashboardTestBase
from apps.patients.test_package_patient_assignment import ALL_ROLES, PACKAGES

TEMPLATES = '/api/package-templates/'
SETTINGS = '/api/package-settings/'

EVERYONE = ALL_ROLES
OWNER_ONLY = ('OWNER',)
MANAGERS = ('OWNER', 'BRANCH_MANAGER')
FRONT_DESK_UP = ('OWNER', 'BRANCH_MANAGER', 'STAFF')
MONEY_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF', 'FINANCE')
CLINICIANS = ('PRACTITIONER', 'READ_ONLY')

# The two numbers the clinic package screens must not show a clinician.
TEMPLATE_MONEY_FIELDS = ('price', 'regular_total')


def _patch(body):
    return lambda t, package, appointment: t.client.patch(f'{PACKAGES}{package.id}/', body, format='json')


def _get(tail):
    return lambda t, package, appointment: t.client.get(f'{PACKAGES}{package.id}/{tail}')


def _post(tail, body):
    return lambda t, package, appointment: t.client.post(f'{PACKAGES}{package.id}/{tail}', body, format='json')


def _assign(t, package, appointment):
    return t.client.post(f'{PACKAGES}{package.id}/assign-appointment/', {'appointment': appointment.id}, format='json')


def _unassign(t, package, appointment):
    return t.client.post(f'{PACKAGES}{package.id}/unassign-appointment/', {'appointment': appointment.id}, format='json')


def _add_from_clinic_package(t, package, appointment):
    return t.client.post(PACKAGES, {'patient': t.patient.id, 'template': t.neuro.id}, format='json')


def _make_one_off(t, package, appointment):
    return t.client.post(PACKAGES, t._payload(), format='json')


def _hold_it_first(t, package, appointment):
    t._assign(package, appointment)


def _pay_it_first(t, package, appointment):
    t._pay(package, '1000')


def _adjust_the_sessions(t, package, appointment):
    items = [{'service': t.assessment.id, 'quantity': 1}, {'service': t.treatment.id, 'quantity': 8},
             {'service': t.reassessment.id, 'quantity': 1}]
    return t.client.post(f'{PACKAGES}{package.id}/adjust-sessions/', {'items': items, 'reason': 'Agreed.'}, format='json')


# (what the person does, who may, status when they may, the request, what to set up first as the Owner)
ACTIONS = (
    ('read the package',                    EVERYONE,      200, _get(''), None),
    ('read the history',                    EVERYONE,      200, _get('history/'), None),
    ('read the sessions in use',            EVERYONE,      200, _get('used-sessions/'), None),
    ('add a package from a clinic package', FRONT_DESK_UP, 201, _add_from_clinic_package, None),
    ('make a one-off package',              MANAGERS,      201, _make_one_off, None),
    ('edit the notes',                      FRONT_DESK_UP, 200, _patch({'notes': 'Seen on Monday.'}), None),
    ('rename it',                           MANAGERS,      200, _patch({'title': 'Renamed'}), None),
    ('cancel it',                           MANAGERS,      200, _patch({'status': 'CANCELLED'}), None),
    ('change its price',                    OWNER_ONLY,    200, _patch({'price': '9000.00'}), None),
    ('add an appointment to it',            FRONT_DESK_UP, 200, _assign, None),
    ('remove an appointment from it',       FRONT_DESK_UP, 200, _unassign, _hold_it_first),
    ('see its payments',                    MONEY_ROLES,   200, _get('payments/'), None),
    ('record a payment',                    MONEY_ROLES,   201, _post('payments/', {'amount': '500', 'payment_method': 'CASH'}), None),
    ('refund money',                        OWNER_ONLY,    201, _post('refund/', {'amount': '100', 'payment_method': 'CASH', 'reason': 'A mistake.'}), _pay_it_first),
    ('lower what is owed',                  OWNER_ONLY,    201, _post('adjust-balance/', {'amount': '100', 'reason': 'Goodwill.'}), None),
    ('adjust the sessions',                 OWNER_ONLY,    200, _adjust_the_sessions, None),
)


class RoleTestBase(DashboardTestBase):
    def _fresh(self, setup=None):
        """A new package and an appointment for it, made as the Owner, so one attempt never changes the next."""
        self._owner()
        self._hour = 7                          # one appointment per attempt: the helper moves an hour on each time
        package = self._neuro()
        appointment = self._appointment_in(self.shoulder, service=self.assessment)
        if setup:
            setup(self, package, appointment)
        return package, appointment

    def _traces(self):
        return PrivatePackageSession.objects.count(), PrivatePackageSessionAuditLog.objects.count()

    def _stored(self, package):
        row = PrivatePackageSession.objects.get(pk=package.pk)
        return row.notes, row.title, row.status, row.price


# ── The client's table, row by row ───────────────────────────────────────────

class EveryRoleAndEveryActionTests(RoleTestBase):
    def test_who_may_do_what(self):
        for what, who, ok, request, setup in ACTIONS:
            for role in ALL_ROLES:
                with self.subTest(action=what, role=role):
                    package, appointment = self._fresh(setup)
                    self._login(role)
                    before = self._traces()

                    response = request(self, package, appointment)

                    if role in who:
                        self.assertEqual(response.status_code, ok, getattr(response, 'data', None))
                    else:
                        self.assertEqual(response.status_code, 403, getattr(response, 'data', None))
                        self.assertEqual(self._traces(), before)     # a refused attempt leaves no package and no history

    def test_someone_who_is_not_signed_in_may_do_none_of_it(self):
        package, appointment = self._fresh()
        self.client.force_authenticate(None)

        for what, _who, _ok, request, _setup in ACTIONS:
            with self.subTest(action=what):
                self.assertEqual(request(self, package, appointment).status_code, 401)

    def test_another_clinics_owner_gets_nothing(self):
        package, appointment = self._fresh()
        self._login('OWNER', clinic=self.other_clinic)

        for what, _who, _ok, request, _setup in ACTIONS:
            if what.startswith(('add a package', 'make a one-off')):
                continue            # they create nothing of ours, but a create has no package to look up
            with self.subTest(action=what):
                self.assertIn(request(self, package, appointment).status_code, (403, 404))

    def test_the_table_rows_in_the_clients_words(self):
        """The same facts as the matrix, written as the client's seven rows, so a reader can check them against the PDF."""
        rows = {
            'Create or edit package templates': ('OWNER', 'BRANCH_MANAGER'),
            'Assign packages to patients': ('OWNER', 'BRANCH_MANAGER', 'STAFF'),
            'View remaining sessions': ALL_ROLES,
            'Record payments': MONEY_ROLES,
            'Process refunds': ('OWNER',),
            'Adjust session balances': ('OWNER',),
        }
        by_action = {what: who for what, who, *_ in ACTIONS}
        self.assertEqual(set(by_action['add a package from a clinic package']), set(rows['Assign packages to patients']))
        self.assertEqual(set(by_action['add an appointment to it']), set(rows['Assign packages to patients']))
        self.assertEqual(set(by_action['read the package']), set(rows['View remaining sessions']))
        self.assertEqual(set(by_action['record a payment']), set(rows['Record payments']))
        self.assertEqual(set(by_action['refund money']), set(rows['Process refunds']))
        self.assertEqual(set(by_action['adjust the sessions']), set(rows['Adjust session balances']))
        self.assertEqual(set(MANAGERS), set(rows['Create or edit package templates']))


# ── Changing a package that was already given ────────────────────────────────

class WhoChangesWhatTests(RoleTestBase):
    def _edit(self, role, body, expect):
        package, _ = self._fresh()
        self._login(role)
        response = self.client.patch(f'{PACKAGES}{package.id}/', body, format='json')
        self.assertEqual(response.status_code, expect, getattr(response, 'data', None))
        return package, response

    def test_front_desk_edits_the_notes_and_nothing_else(self):
        package, _ = self._edit('STAFF', {'notes': 'Seen on Monday.'}, 200)
        self.assertEqual(PrivatePackageSession.objects.get(pk=package.pk).notes, 'Seen on Monday.')

        for body, message in (
            ({'title': 'Renamed'}, 'Only an Owner or Branch Manager can rename, cancel, complete or reopen a package'),
            ({'status': 'COMPLETED'}, 'Only an Owner or Branch Manager can rename, cancel, complete or reopen a package'),
            ({'price': '1.00'}, 'Only the Owner can change the price'),
            ({'items': [{'service': self.treatment.id, 'quantity': 9}]}, 'sessions'),
        ):
            with self.subTest(body):
                _, response = self._edit('STAFF', body, 403)
                self.assertIn(message, str(response.data['detail']))

    def test_a_branch_manager_also_renames_and_cancels_but_does_not_touch_the_price_or_the_sessions(self):
        package, _ = self._edit('BRANCH_MANAGER', {'title': 'Renamed by the manager'}, 200)
        self.assertEqual(PrivatePackageSession.objects.get(pk=package.pk).title, 'Renamed by the manager')
        package, _ = self._edit('BRANCH_MANAGER', {'status': 'CANCELLED'}, 200)
        self.assertEqual(PrivatePackageSession.objects.get(pk=package.pk).status, 'CANCELLED')

        _, price = self._edit('BRANCH_MANAGER', {'price': '1.00'}, 403)
        _, sessions = self._edit('BRANCH_MANAGER', {'items': [{'service': self.treatment.id, 'quantity': 9}]}, 403)

        self.assertIn('Only the Owner can change the price', str(price.data['detail']))
        self.assertIn('Owner', str(sessions.data['detail']))

    def test_the_owner_changes_the_price_but_not_the_sessions_in_an_ordinary_edit(self):
        package, _ = self._edit('OWNER', {'price': '9000.00'}, 200)
        self.assertEqual(str(PrivatePackageSession.objects.get(pk=package.pk).price), '9000.00')

        _, refused = self._edit('OWNER', {'items': [{'service': self.treatment.id, 'quantity': 9}]}, 400)

        self.assertIn('Adjust sessions', str(refused.data['items']))

    def test_a_clinician_and_read_only_change_nothing(self):
        for role in CLINICIANS:
            for body in ({'notes': 'x'}, {'title': 'x'}, {'status': 'CANCELLED'}, {'price': '1.00'}):
                with self.subTest(role=role, body=body):
                    package, _ = self._fresh()
                    before = self._stored(package)
                    self._login(role)

                    response = self.client.patch(f'{PACKAGES}{package.id}/', body, format='json')

                    self.assertEqual(response.status_code, 403, response.data)
                    self.assertEqual(self._stored(package), before)
                    self.assertEqual(before[3], NEURO_PRICE)

    def test_finance_cannot_change_a_package_either(self):
        self._edit('FINANCE', {'notes': 'x'}, 403)

    def test_a_mixed_edit_is_all_or_nothing(self):
        """A manager who sends a new name and a new price is refused for the price, and the name is not saved either."""
        for role, body in (('BRANCH_MANAGER', {'title': 'Renamed', 'price': '1.00'}), ('STAFF', {'notes': 'A note', 'title': 'Renamed'})):
            with self.subTest(role):
                package, _ = self._fresh()
                before = self._stored(package)
                self._login(role)

                response = self.client.patch(f'{PACKAGES}{package.id}/', body, format='json')

                self.assertEqual(response.status_code, 403, response.data)
                self.assertEqual(self._stored(package), before)

    def test_an_edit_that_changes_nothing_writes_nothing(self):
        package, _ = self._fresh()
        self._login('STAFF')
        row = self._read(package)
        before = package.audit_logs.count()

        response = self.client.patch(f'{PACKAGES}{package.id}/', {'title': row['title'], 'price': row['price']}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(package.audit_logs.count(), before)


class AnOlderScreenSendsEverythingBackTests(RoleTestBase):
    """
    Until 8.G the edit window sent the name, price, status and services with every edit. A person who may only edit the
    notes must not be refused because the screen they have open still sends the rest, unchanged.
    """

    def _whole_package(self, package, **changes):
        row = self._read(package)
        body = {
            'title': row['title'], 'price': row['price'], 'status': row['status'], 'notes': row['notes'],
            'items': [{'service': item['service'], 'quantity': item['quantity']} for item in row['items']],
        }
        body.update(changes)
        return body

    def test_front_desk_changes_the_notes_with_everything_else_unchanged(self):
        package, _ = self._fresh()
        self._login('STAFF')
        before = package.audit_logs.count()

        response = self.client.patch(f'{PACKAGES}{package.id}/', self._whole_package(package, notes='A new note.'), format='json')

        self.assertEqual(response.status_code, 200, response.data)
        new = package.audit_logs.order_by('id')[before:]
        self.assertEqual([(entry.action, set(entry.changes)) for entry in new], [('UPDATED', {'notes'})])

    def test_the_price_may_be_sent_as_8000_or_8000_00(self):
        package, _ = self._fresh()
        self._login('STAFF')

        for price in ('8000', '8000.00', 8000):
            with self.subTest(price):
                response = self.client.patch(
                    f'{PACKAGES}{package.id}/', self._whole_package(package, price=price, notes=f'note {price}'), format='json',
                )
                self.assertEqual(response.status_code, 200, response.data)

    def test_the_same_screen_with_a_real_change_to_a_field_the_person_may_not_change_is_still_refused(self):
        package, _ = self._fresh()
        self._login('STAFF')

        response = self.client.patch(f'{PACKAGES}{package.id}/', self._whole_package(package, price='7000.00'), format='json')

        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(PrivatePackageSession.objects.get(pk=package.pk).price, NEURO_PRICE)

    def test_a_branch_manager_renames_with_the_price_and_services_unchanged(self):
        package, _ = self._fresh()
        self._login('BRANCH_MANAGER')

        response = self.client.patch(f'{PACKAGES}{package.id}/', self._whole_package(package, title='Renamed'), format='json')

        self.assertEqual(response.status_code, 200, response.data)
        entry = package.audit_logs.order_by('-id').first()
        self.assertEqual((entry.action, set(entry.changes)), ('UPDATED', {'title'}))

    def test_the_owner_with_the_services_unchanged_is_not_told_to_use_adjust_sessions(self):
        package, _ = self._fresh()

        response = self.client.patch(f'{PACKAGES}{package.id}/', self._whole_package(package, price='9000.00'), format='json')

        self.assertEqual(response.status_code, 200, response.data)

    def test_a_clinician_is_refused_even_when_nothing_would_change(self):
        package, _ = self._fresh()
        body = self._whole_package(package)          # read as the Owner: a clinician's screen has no price to send back
        self._login('PRACTITIONER')

        response = self.client.patch(f'{PACKAGES}{package.id}/', body, format='json')

        self.assertEqual(response.status_code, 403, response.data)


# ── The clinic's own packages (templates) ────────────────────────────────────

class ClinicPackageRoleTests(RoleTestBase):
    def _new_template(self, role='OWNER'):
        return {'name': f'Back Pain {role}', 'price': '5000.00', 'items': [{'service': self.treatment.id, 'quantity': 4}]}

    def test_everyone_signed_in_reads_the_clinics_packages(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)
                self.assertEqual(self.client.get(TEMPLATES).status_code, 200)
                self.assertEqual(self.client.get(f'{TEMPLATES}{self.neuro.id}/').status_code, 200)
                self.assertEqual(self.client.get(SETTINGS).status_code, 200)

    def test_only_an_owner_or_branch_manager_keeps_them(self):
        for role in ALL_ROLES:
            with self.subTest(role):
                self._login(role)
                created = self.client.post(TEMPLATES, self._new_template(role), format='json')
                edited = self.client.patch(f'{TEMPLATES}{self.neuro.id}/', {'is_active': True}, format='json')
                rule = self.client.patch(SETTINGS, {'no_show_policy': 'COUNTS'}, format='json')
                allowed = role in MANAGERS
                self.assertEqual(created.status_code, 201 if allowed else 403, getattr(created, 'data', None))
                self.assertEqual(edited.status_code, 200 if allowed else 403, getattr(edited, 'data', None))
                self.assertEqual(rule.status_code, 200 if allowed else 403, getattr(rule, 'data', None))

    def test_a_clinician_reads_the_services_of_a_package_but_not_what_it_costs(self):
        for role in CLINICIANS:
            with self.subTest(role):
                self._login(role)

                rows = self.client.get(TEMPLATES).data
                detail = self.client.get(f'{TEMPLATES}{self.neuro.id}/').data

                self.assertTrue(rows)
                for row in list(rows) + [detail]:
                    for field in TEMPLATE_MONEY_FIELDS:
                        self.assertNotIn(field, row, field)
                    self.assertTrue(row['name'])
                    self.assertTrue(row['items'])                    # the services and their quantities are still there
                self.assertEqual(detail['name'], 'Neurological Rehabilitation')
                self.assertEqual([(item['quantity']) for item in detail['items']], [1, 6, 1])

    def test_the_people_who_handle_the_money_read_the_price(self):
        for role in MONEY_ROLES:
            with self.subTest(role):
                self._login(role)

                detail = self.client.get(f'{TEMPLATES}{self.neuro.id}/').data

                self.assertEqual(detail['price'], '8000.00')
                self.assertIn('regular_total', detail)

    def test_the_permission_decides_not_the_role_name(self):
        lead = self._group(self._user('lead@x.com', 'PRACTITIONER'), 'Lead clinician', patients='edit', invoices='edit')
        desk = self._group(self._user('desk@x.com', 'STAFF'), 'Desk, view only', patients='edit', invoices='view')
        manager = self._group(self._user('mgr@x.com', 'BRANCH_MANAGER'), 'No billing', patients='edit')

        self._as(lead)
        self.assertIn('price', self.client.get(f'{TEMPLATES}{self.neuro.id}/').data)
        self._as(desk)
        self.assertNotIn('price', self.client.get(f'{TEMPLATES}{self.neuro.id}/').data)
        self._as(manager)
        self.assertIn('price', self.client.get(f'{TEMPLATES}{self.neuro.id}/').data)    # a manager keeps the clinic's packages

    def test_a_package_a_clinician_reads_still_has_the_sessions_and_a_clinician_cannot_make_one(self):
        self._login('PRACTITIONER')

        self.assertEqual(self.client.post(PACKAGES, {'patient': self.patient.id, 'template': self.neuro.id}, format='json').status_code, 403)
        self.assertEqual(PrivatePackageSession.objects.count(), 0)
