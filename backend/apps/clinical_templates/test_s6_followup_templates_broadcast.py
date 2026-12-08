"""S6 follow-up (2026-12-08): note-template relationships and the timing of the occupancy broadcast.

A. A note template's `clinic_branch` and `parent_template` must belong to the caller's customer; the parent must be a
   private template (not a shared system template), and never the template itself or one of its descendants.
B. The occupancy broadcast that follows an appointment save is sent only after the transaction commits, so a note that
   is refused or rolled back never broadcasts, and a saved note broadcasts once, after commit.

Synthetic customers X and Y, real SimpleJWT tokens; fixtures from the S6 test module.
"""
from unittest import mock

from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalNoteVersion, ClinicalTemplate
from apps.clinical_templates.test_s6_note_cross_customer import NOTES, NoteCrossCustomerBase
from apps.clinics.models import Clinic

TEMPLATES = '/api/clinical-templates/templates/'


def template_body(**override):
    body = {'name': 'S6F template', 'category': 'SOAP', 'structure': {'sections': []}}
    body.update(override)
    return body


class TemplateRelationshipTests(NoteCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.x, self.yf = self.f['X'], self.f['Y']
        self.y = self.api(self.yf['owner'])
        self.x_template_latest = self.api(self.x['owner']).get(f"{TEMPLATES}{self.x['template'].id}/").data[
            'is_latest_version']

    def tearDown(self):
        # Nothing of X's template, nor the shared system template, was hung under or changed by Y.
        self.assertFalse(ClinicalTemplate.objects.filter(parent_template=self.x['template']).exists())
        self.assertFalse(ClinicalTemplate.objects.filter(parent_template=self.system_template).exists())
        self.assertEqual(self.api(self.x['owner']).get(f"{TEMPLATES}{self.x['template'].id}/").data['is_latest_version'],
                         self.x_template_latest)

    def test_create_with_foreign_branch_or_parent(self):
        n = ClinicalTemplate.objects.count()
        for field, value in (('clinic_branch', self.x['clinics']['X1'].id), ('parent_template', self.x['template'].id),
                             ('parent_template', self.system_template.id)):
            with self.subTest(field=field, value=value):
                r = self.y.post(TEMPLATES, template_body(**{field: value}), format='json')
                self.assertEqual(r.status_code, 400, r.data)
                self.assertIn(field, r.data)
                self.assertNotIn(self.x['clinics']['X1'].name, r.content.decode())
        self.assertEqual(ClinicalTemplate.objects.count(), n)

    def test_update_with_foreign_branch_or_parent(self):
        own = self.yf['template']
        for method in ('patch', 'put'):
            for field, value in (('clinic_branch', self.x['clinics']['X1'].id),
                                 ('parent_template', self.x['template'].id),
                                 ('parent_template', self.system_template.id)):
                with self.subTest(method=method, field=field, value=value):
                    body = {field: value} if method == 'patch' else template_body(**{field: value})
                    r = getattr(self.y, method)(f'{TEMPLATES}{own.id}/', body, format='json')
                    self.assertEqual(r.status_code, 400, r.data)
                    self.assertIn(field, r.data)
        own.refresh_from_db()
        self.assertEqual((own.clinic_branch_id, own.parent_template_id), (None, None))

    def test_self_parent_and_cycles(self):
        own = self.yf['template']
        child = ClinicalTemplate.objects.create(clinic=self.yf['main'], name='S6F child', category='SOAP',
                                                structure={'sections': []}, parent_template=own, version=2)
        r = self.y.patch(f'{TEMPLATES}{own.id}/', {'parent_template': own.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        r = self.y.patch(f'{TEMPLATES}{own.id}/', {'parent_template': child.id}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        own.refresh_from_db()
        self.assertIsNone(own.parent_template_id)

    def test_x_template_ids_answer_404_or_403(self):
        x_tmpl = self.x['template']
        for method in ('patch', 'delete'):
            with self.subTest(method=method):
                r = (self.y.patch(f'{TEMPLATES}{x_tmpl.id}/', {'name': 'S6F'}, format='json') if method == 'patch'
                     else self.y.delete(f'{TEMPLATES}{x_tmpl.id}/'))
                self.assertEqual(r.status_code, 404)
        r = self.y.post(f'{TEMPLATES}{x_tmpl.id}/create_version/', {}, format='json')
        self.assertEqual(r.status_code, 404)
        r = self.y.patch(f'{TEMPLATES}{self.system_template.id}/', {'name': 'S6F'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_other_roles_refused(self):
        for label, user in (('staff', self.yf['staff']), ('bm', self.yf['bm']), ('practitioner', self.yf['pracs']['Y1'].user)):
            with self.subTest(role=label):
                client = self.api(user)
                r = client.post(TEMPLATES, template_body(clinic_branch=self.x['clinics']['X1'].id), format='json')
                self.assertEqual(r.status_code, 400, r.data)
                r = client.post(TEMPLATES, template_body(parent_template=self.x['template'].id), format='json')
                self.assertEqual(r.status_code, 400, r.data)


class TemplateAccessKeptTests(NoteCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.o = self.api(self.x['owner'])

    def test_owner_uses_own_branches_parents_and_system_templates(self):
        r = self.o.post(TEMPLATES, template_body(clinic_branch=self.x['clinics']['X2'].id,
                                                 parent_template=self.x['template'].id), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['clinic_branch'], r.data['parent_template']),
                         (self.x['clinics']['X2'].id, self.x['template'].id))
        ids =[t['id'] for t in self.o.get(f'{TEMPLATES}?page_size=100').data.get('results', [])] or \
              [t['id'] for t in self.o.get(TEMPLATES).data]
        self.assertIn(self.system_template.id, ids)
        self.assertEqual(self.o.get(f'{TEMPLATES}{self.system_template.id}/').status_code, 200)

    def test_owner_updates_own_template(self):
        """Was a 500 before the 2026-12-08 template-edit fix (KeyError: 'is_system_template' on every PATCH; reproduced
        on HEAD 9a1afa0). See TemplateEditTests below."""
        client = self.api(self.x['owner'])
        client.raise_request_exception = False
        r = client.patch(f"{TEMPLATES}{self.x['template'].id}/", {'clinic_branch': self.x['clinics']['X1'].id},
                         format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(ClinicalTemplate.objects.get(pk=self.x['template'].pk).clinic_branch_id,
                         self.x['clinics']['X1'].id)

    def test_inactive_branch_still_accepted(self):
        Clinic.objects.filter(pk=self.x['clinics']['X2'].pk).update(is_active=False)
        r = self.o.post(TEMPLATES, template_body(clinic_branch=self.x['clinics']['X2'].id), format='json')
        self.assertEqual(r.status_code, 201, r.data)

    def test_create_version_action_still_works(self):
        r = self.o.post(f"{TEMPLATES}{self.x['template'].id}/create_version/", {}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['parent_template'], self.x['template'].id)

    def test_staff_creates_template_for_own_branch(self):
        r = self.api(self.x['staff']).post(TEMPLATES, template_body(clinic_branch=self.x['clinics']['X1'].id),
                                           format='json')
        self.assertEqual(r.status_code, 201, r.data)


class TemplateEditTests(NoteCrossCustomerBase):
    """Template editing (fix 2026-12-08). Before: every PATCH answered 500 (KeyError: 'is_system_template'), and a
    duplicate name on create or PUT reached the database (IntegrityError, 500). The uniqueness rules are unchanged:
    (clinic, name, version) for every template, (name, version) among system templates."""

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.o = self.api(self.x['owner'])
        self.o.raise_request_exception = False
        self.t = self.x['template']
        self.other = ClinicalTemplate.objects.create(clinic=self.x['main'], name='S6F other', category='SOAP',
                                                     structure={'sections': []})

    def url(self, template):
        return f'{TEMPLATES}{template.id}/'

    def test_partial_updates(self):
        for body in ({'description': 'S6F edited'}, {'name': 'S6F renamed'}, {'discipline': 'Physiotherapy'},
                     {'structure': {'sections': [{'title': 'S6F'}]}}, {'is_active': False},
                     {'clinic_branch': self.x['clinics']['X2'].id}, {'clinic_branch': None}):
            with self.subTest(body=body):
                r = self.o.patch(self.url(self.t), body, format='json')
                self.assertEqual(r.status_code, 200, r.data)
        t = ClinicalTemplate.objects.get(pk=self.t.pk)
        self.assertEqual((t.name, t.description, t.is_active, t.clinic_id, t.version, t.is_system_template),
                         ('S6F renamed', 'S6F edited', False, self.x['main'].id, 1, False))

    def test_full_update(self):
        body = template_body(name='S6F put', description='S6F full', clinic_branch=self.x['clinics']['X1'].id)
        r = self.o.put(self.url(self.t), body, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        t = ClinicalTemplate.objects.get(pk=self.t.pk)
        self.assertEqual((t.name, t.clinic_branch_id, t.clinic_id, t.version), ('S6F put', self.x['clinics']['X1'].id,
                                                                              self.x['main'].id, 1))

    def test_edit_on_inactive_branch(self):
        Clinic.objects.filter(pk=self.x['clinics']['X2'].pk).update(is_active=False)
        r = self.o.patch(self.url(self.t), {'clinic_branch': self.x['clinics']['X2'].id}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_other_roles_keep_their_edit_rights(self):
        for label, user in (('staff', self.x['staff']), ('bm', self.x['bm']),
                            ('practitioner', self.x['pracs']['X1'].user)):
            with self.subTest(role=label):
                r = self.api(user).patch(self.url(self.t), {'description': f'S6F by {label}'}, format='json')
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual(ClinicalTemplate.objects.get(pk=self.t.pk).description, f'S6F by {label}')
        r = self.api(self.f['Y']['owner']).patch(self.url(self.t), {'description': 'S6F by Y'}, format='json')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.api(self.x['staff']).delete(self.url(self.t)).status_code, 403)

    def test_duplicate_names_refused_with_400(self):
        n = ClinicalTemplate.objects.count()
        r = self.o.post(TEMPLATES, template_body(name=self.t.name), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        r = self.o.patch(self.url(self.other), {'name': self.t.name}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        r = self.o.put(self.url(self.other), template_body(name=self.t.name), format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(ClinicalTemplate.objects.count(), n)
        self.assertEqual(ClinicalTemplate.objects.get(pk=self.other.pk).name, 'S6F other')
        # Re-sending a template's own name is not a conflict with itself.
        r = self.o.put(self.url(self.t), template_body(name=self.t.name, description='S6F same name'), format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_names_free_across_customers_and_system_templates(self):
        # Another customer may use the same name (the rule is per clinic).
        r = self.api(self.f['Y']['owner']).post(TEMPLATES, template_body(name=self.t.name), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        # A clinic template may share a system template's name (that rule is among system templates only).
        r = self.o.post(TEMPLATES, template_body(name=self.system_template.name), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(r.data['is_system_template'])
        r = self.o.patch(self.url(self.other), {'name': self.system_template.name + ' 2'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_system_templates_unchanged(self):
        self.assertEqual(self.o.get(self.url(self.system_template)).status_code, 200)
        for method in ('patch', 'put', 'delete'):
            with self.subTest(method=method):
                r = getattr(self.o, method)(self.url(self.system_template), template_body(), format='json')
                self.assertEqual(r.status_code, 403)
        r = self.o.patch(self.url(self.t), {'is_system_template': True}, format='json')   # read-only: ignored
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ClinicalTemplate.objects.get(pk=self.t.pk).is_system_template)
        self.system_template.refresh_from_db()
        self.assertEqual((self.system_template.name, self.system_template.is_system_template),
                         ('S6 system template', True))

    def test_versions_then_edit(self):
        r = self.o.post(f'{TEMPLATES}{self.t.id}/create_version/', {}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        v2 = ClinicalTemplate.objects.get(pk=r.data['id'])
        self.assertEqual((v2.version, v2.name, v2.parent_template_id), (2, self.t.name, self.t.id))
        r = self.o.patch(self.url(v2), {'description': 'S6F v2'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self.o.patch(self.url(self.t), {'description': 'S6F v1'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        # A new template with the name of an existing version 1 is still a duplicate.
        self.assertEqual(self.o.post(TEMPLATES, template_body(name=self.t.name), format='json').status_code, 400)

    def test_archived_templates(self):
        r = self.o.post(f'{TEMPLATES}{self.other.id}/archive/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.other.refresh_from_db()
        self.assertEqual((self.other.is_archived, self.other.is_active), (True, False))
        self.assertEqual(self.o.get(self.url(self.other)).status_code, 200)
        active = [t['id'] for t in self.o.get(f'{TEMPLATES}active/').data]
        self.assertNotIn(self.other.id, active)
        self.assertIn(self.t.id, active)
        r = self.o.patch(self.url(self.other), {'description': 'S6F archived edit'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.other.refresh_from_db()
        self.assertEqual((self.other.is_archived, self.other.description), (True, 'S6F archived edit'))
        self.assertEqual(self.api(self.x['staff']).post(f'{TEMPLATES}{self.t.id}/archive/', {}, format='json')
                         .status_code, 403)


class BroadcastAfterCommitTests(NoteCrossCustomerBase):
    """The occupancy broadcast is queued with transaction.on_commit. In a test the request runs inside the test's
    transaction, so captureOnCommitCallbacks shows exactly what would be sent at commit."""

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.o = self.api(self.x['owner'])

    def test_saved_note_broadcasts_once_after_commit(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            r = self.o.post(NOTES, self.note_body('X', 'X2'), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Appointment.objects.get(pk=self.x['appts']['X2'].pk).status, 'COMPLETED')
        self.occupancy.assert_not_called()          # nothing sent before the commit
        for callback in callbacks:
            callback()                              # the commit
        self.occupancy.assert_called_once()
        self.assertEqual(self.occupancy.call_args.args[0].pk, self.x['appts']['X2'].pk)
        self.assertEqual(self.occupancy.call_args.args[0].status, 'COMPLETED')

    def test_rolled_back_note_never_broadcasts(self):
        client = self.api(self.x['owner'])
        client.raise_request_exception = False
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            with mock.patch.object(ClinicalNoteVersion.objects, 'create', side_effect=RuntimeError('synthetic failure')):
                r = client.post(NOTES, self.note_body('X', 'X1', bare=True), format='json')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(callbacks, [])
        self.occupancy.assert_not_called()
        bare = Appointment.objects.get(pk=self.x['bare']['X1'].pk)
        self.assertEqual((bare.status, bare.patient_case_id), ('SCHEDULED', None))

    def test_refused_note_never_broadcasts(self):
        y = self.f['Y']
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            r = self.api(y['owner']).post(NOTES, self.note_body('X', 'X1'), format='json')
            r2 = self.o.post(NOTES, self.note_body('X', 'X', appointment=self.x['appts']['X1'].id), format='json')
        self.assertEqual((r.status_code, r2.status_code), (400, 400))
        self.assertEqual(callbacks, [])
        self.occupancy.assert_not_called()

    def test_note_edit_and_case_link_still_work(self):
        note = self.x['note']
        with self.captureOnCommitCallbacks(execute=True):
            r = self.o.patch(f'{NOTES}{note.id}/', {'appointment': self.x['bare']['X'].id,
                                                    'patient_case': self.x['cases']['X'].id,
                                                    'content': {'s6f': 'edited'}}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Appointment.objects.get(pk=self.x['bare']['X'].pk).patient_case_id, self.x['cases']['X'].id)
        self.assertEqual(ClinicalNote.objects.get(pk=note.pk).version_number, note.version_number + 1)

    def test_plain_appointment_status_change_still_broadcasts_on_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            appt = Appointment.objects.get(pk=self.x['appts']['X1'].pk)
            appt.status = 'ARRIVED'
            appt.save(update_fields=['status'])
        self.occupancy.assert_called_once()
