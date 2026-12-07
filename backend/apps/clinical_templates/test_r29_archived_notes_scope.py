"""R-29 (SEC-26): archived clinical notes follow the same clinic scope as active notes.

`GET /api/clinical-templates/notes/archived/?patient=<id>` and `POST /api/clinical-templates/notes/<id>/restore/`
used to query every clinic. Two unrelated customers (clinic families X and Y), each with a main clinic and a branch.
Owners keep their whole family; branch-restricted roles keep their branches; nobody reaches the other customer, and a
foreign id answers 404 like an unknown one. Requests use real SimpleJWT access tokens (the subscription middleware
runs) and every archived note carries random sentinels in fields the serializer returns.
"""
import datetime
import secrets

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.appointments.models import Appointment
from apps.clinical_templates.models import ClinicalNote, ClinicalNoteAuditLog, ClinicalTemplate
from apps.clinics.models import Clinic, Practitioner
from apps.patients.models import Patient
from apps.subscriptions.models import Subscription

NOTES = '/api/clinical-templates/notes/'
DAY = datetime.date(2026, 12, 7)


def _sentinel(label):
    return f'R29-{label}-{secrets.token_hex(4)}'


class ArchivedNotesScopeBase(APITestCase):
    """Families X (main X, branch XB) and Y (main Y, branch YB). Per clinic: one patient, one archived note (its own
    appointment) and one active note (another appointment)."""

    @classmethod
    def setUpTestData(cls):
        cls.s = {}      # sentinel per clinic key: amendment reason (returned to anyone) and note text
        cls.fam = {}    # family -> main, branch, owner, staff, bm, branch_staff, pract
        cls.rec = {}    # clinic key (X, XB, Y, YB) -> clinic, patient, archived, active, archived_appt
        for fam in ('X', 'Y'):
            main = Clinic.objects.create(name=f'R29 Synthetic Main {fam}', is_main_branch=True, setup_complete=True)
            branch = Clinic.objects.create(name=f'R29 Synthetic Branch {fam}B', is_main_branch=False,
                                           parent_clinic=main, setup_complete=True)
            owner = cls._user(f'owner-{fam}', 'OWNER', main, main)
            sub = Subscription.objects.filter(clinic=main).first() or Subscription.objects.create(clinic=main, user=owner)
            sub.status = Subscription.STATUS_ACTIVE
            sub.end_date = timezone.now() + datetime.timedelta(days=30)
            sub.save()
            staff = cls._user(f'staff-{fam}', 'STAFF', main, main)                   # main clinic only
            branch_staff = cls._user(f'branchstaff-{fam}', 'STAFF', main, branch)   # branch only
            bm = cls._user(f'bm-{fam}', 'BRANCH_MANAGER', main, branch)
            UserBranchAccess.objects.create(user=bm, branch=branch, is_managed=True)
            pract_user = cls._user(f'pract-{fam}', 'PRACTITIONER', main, main)
            pract = Practitioner.objects.create(user=pract_user, clinic=main, license_number='SYN', specialization='Syn')
            template = ClinicalTemplate.objects.create(name=f'R29 SOAP {fam}', clinic=main, created_by=owner,
                                                       is_active=True, structure={'sections': []})
            cls.fam[fam] = dict(main=main, branch=branch, owner=owner, staff=staff, bm=bm,
                                branch_staff=branch_staff, pract=pract)

            for where, clinic in ((fam, main), (f'{fam}B', branch)):
                patient = Patient.objects.create(clinic=clinic, home_branch=clinic, first_name='Synthetic',
                                                 last_name=f'Person{where}', date_of_birth='1990-01-01', gender='O',
                                                 email=f'r29-patient-{where.lower()}@example.invalid')
                appts = [Appointment.objects.create(clinic=clinic, patient=patient, practitioner=pract, date=DAY,
                                                    start_time=datetime.time(9 + i), end_time=datetime.time(10 + i))
                         for i in range(2)]
                cls.s[where] = _sentinel(f'{where}-REASON')
                cls.s[f'{where}-TEXT'] = _sentinel(f'{where}-TEXT')
                archived = cls._note(patient, appts[0], pract, clinic, template, is_deleted=True,
                                     reason=cls.s[where], text=cls.s[f'{where}-TEXT'])
                active = cls._note(patient, appts[1], pract, clinic, template, is_deleted=False,
                                   reason=f'active-{where}', text=f'active-{where}')
                cls.rec[where] = dict(clinic=clinic, patient=patient, archived=archived, active=active,
                                      archived_appt=appts[0])

    @staticmethod
    def _user(label, role, clinic, branch):
        user = User.objects.create_user(email=f'r29-{label.lower()}@example.invalid',
                                        password='Syn-' + secrets.token_urlsafe(16), first_name='Synthetic',
                                        last_name=label, role=role, clinic=clinic, clinic_branch=branch)
        user.must_change_password = False
        user.password_changed = True
        user.save(update_fields=['must_change_password', 'password_changed'])
        return user

    @staticmethod
    def _note(patient, appt, pract, clinic, template, is_deleted, reason, text):
        note = ClinicalNote(patient=patient, appointment=appt, practitioner=pract, clinic=clinic, template=template,
                            date=DAY, is_deleted=is_deleted, amendment_reason=reason)
        note.set_content({'subjective': text})
        note.save()
        return note

    def api(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        return client

    def archived(self, user, patient_id):
        return self.api(user).get(f'{NOTES}archived/', {'patient': patient_id})

    def restore(self, user, note):
        return self.api(user).post(f'{NOTES}{note.id}/restore/')

    @staticmethod
    def body(response):
        return response.content.decode('utf-8', errors='ignore')

    def users(self, fam):
        f = self.fam[fam]
        return {'owner': f['owner'], 'staff': f['staff'], 'bm': f['bm'], 'branch_staff': f['branch_staff']}

    def all_sentinels(self, where):
        return (self.s[where], self.s[f'{where}-TEXT'])


class ArchivedListScopeTests(ArchivedNotesScopeBase):
    def test_owner_lists_archived_notes_of_main_clinic_and_branch(self):
        for fam in ('X', 'Y'):
            for where in (fam, f'{fam}B'):
                with self.subTest(owner=fam, patient=where):
                    r = self.archived(self.fam[fam]['owner'], self.rec[where]['patient'].id)
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual([n['id'] for n in r.data], [self.rec[where]['archived'].id])  # archived only
                    # Same customer: the note text is still returned to the Owner.
                    self.assertEqual(r.data[0]['decrypted_content']['subjective'], self.s[f'{where}-TEXT'])
                    self.assertEqual(r.data[0]['amendment_reason'], self.s[where])

    def test_every_role_gets_404_for_the_other_customers_patients(self):
        for own, foreign in (('X', 'Y'), ('Y', 'X')):
            for role, user in self.users(own).items():
                for where in (foreign, f'{foreign}B'):
                    with self.subTest(user=f'{role}-{own}', patient=where):
                        r = self.archived(user, self.rec[where]['patient'].id)
                        self.assertEqual(r.status_code, 404)
                        body = self.body(r)
                        for sentinel in self.all_sentinels(where):
                            self.assertNotIn(sentinel, body)
                        self.assertNotIn(f'Person{where}', body)   # no patient name either

    def test_foreign_patient_answers_like_unknown_or_malformed_id(self):
        owner = self.fam['X']['owner']
        foreign = self.archived(owner, self.rec['Y']['patient'].id)
        unknown = self.archived(owner, 987654321)
        malformed = self.archived(owner, 'abc')
        self.assertEqual((foreign.status_code, unknown.status_code, malformed.status_code), (404, 404, 404))
        self.assertEqual(foreign.data, unknown.data)
        self.assertEqual(foreign.data, malformed.data)
        missing = self.api(owner).get(f'{NOTES}archived/')
        self.assertEqual(missing.status_code, 400)   # unchanged: the parameter is required

    def test_branch_restricted_roles_keep_their_branch_scope(self):
        # (user key, own clinic key, other clinic key of the same customer)
        cases = (('staff', 'X', 'XB'), ('branch_staff', 'XB', 'X'), ('bm', 'XB', 'X'))
        for role, mine, other in cases:
            user = self.fam['X'][role]
            with self.subTest(user=role, clinic=mine):
                r = self.archived(user, self.rec[mine]['patient'].id)
                self.assertEqual(r.status_code, 200)
                self.assertEqual([n['id'] for n in r.data], [self.rec[mine]['archived'].id])
                self.assertEqual(r.data[0]['decrypted_content']['subjective'], self.s[f'{mine}-TEXT'])
            with self.subTest(user=role, clinic=other):
                # Same customer, other branch: the patient exists for them, but none of its notes are in scope.
                r = self.archived(user, self.rec[other]['patient'].id)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.data, [])
                for sentinel in self.all_sentinels(other):
                    self.assertNotIn(sentinel, self.body(r))


class RestoreScopeTests(ArchivedNotesScopeBase):
    def test_owner_restores_notes_in_main_clinic_and_branch(self):
        owner = self.fam['X']['owner']
        for where in ('X', 'XB'):
            note = self.rec[where]['archived']
            with self.subTest(note=where):
                r = self.restore(owner, note)
                self.assertEqual(r.status_code, 200, r.data)
                note.refresh_from_db()
                self.assertFalse(note.is_deleted)
                self.assertTrue(ClinicalNoteAuditLog.objects.filter(clinical_note=note, user=owner,
                                                                    action='RESTORED').exists())
                # Restored notes are back in the normal list and out of the archive.
                listed = self.api(owner).get(NOTES, {'patient': self.rec[where]['patient'].id})
                self.assertIn(note.id, [n['id'] for n in listed.data['results']])
                self.assertEqual(self.archived(owner, self.rec[where]['patient'].id).data, [])

    def test_other_customers_notes_cannot_be_restored(self):
        for own, foreign in (('X', 'Y'), ('Y', 'X')):
            for role, user in self.users(own).items():
                for where in (foreign, f'{foreign}B'):
                    note = self.rec[where]['archived']
                    with self.subTest(user=f'{role}-{own}', note=where):
                        r = self.restore(user, note)
                        self.assertEqual(r.status_code, 404)
                        for sentinel in self.all_sentinels(where):
                            self.assertNotIn(sentinel, self.body(r))
                        note.refresh_from_db()
                        self.assertTrue(note.is_deleted)
                        self.assertFalse(ClinicalNoteAuditLog.objects.filter(clinical_note=note).exists())

    def test_foreign_note_answers_like_unknown_id(self):
        owner = self.fam['X']['owner']
        foreign = self.restore(owner, self.rec['Y']['archived'])
        unknown = self.api(owner).post(f'{NOTES}987654321/restore/')
        self.assertEqual((foreign.status_code, unknown.status_code), (404, 404))
        self.assertEqual(foreign.data, unknown.data)

    def test_non_owner_in_scope_is_still_forbidden(self):
        # Unchanged rule: only Owners (or superusers) restore. In scope -> 403; out of scope -> 404.
        for role, where in (('staff', 'X'), ('branch_staff', 'XB'), ('bm', 'XB')):
            note = self.rec[where]['archived']
            with self.subTest(user=role):
                r = self.restore(self.fam['X'][role], note)
                self.assertEqual(r.status_code, 403)
                note.refresh_from_db()
                self.assertTrue(note.is_deleted)
        r = self.restore(self.fam['X']['bm'], self.rec['X']['archived'])   # main clinic is outside the BM's branch
        self.assertEqual(r.status_code, 404)

    def test_duplicate_session_check_still_applies(self):
        # Unchanged rule: a note cannot be restored over an active note for the same session.
        where = 'XB'
        rec = self.rec[where]
        ClinicalNote.objects.filter(pk=rec['active'].pk).update(appointment=rec['archived_appt'])
        r = self.restore(self.fam['X']['owner'], rec['archived'])
        self.assertEqual(r.status_code, 400)
        rec['archived'].refresh_from_db()
        self.assertTrue(rec['archived'].is_deleted)


class ActiveListUnchangedTests(ArchivedNotesScopeBase):
    """The scope helper was extracted from get_queryset(); the active list must behave as before."""

    def test_active_list_scope(self):
        expected = {
            ('X', 'owner'): {'X', 'XB'},
            ('X', 'staff'): {'X'},
            ('X', 'branch_staff'): {'XB'},
            ('X', 'bm'): {'XB'},
            ('Y', 'owner'): {'Y', 'YB'},
        }
        for (fam, role), wheres in expected.items():
            with self.subTest(user=f'{role}-{fam}'):
                r = self.api(self.fam[fam][role]).get(NOTES, {'page_size': 100})
                self.assertEqual(r.status_code, 200)
                ids = {n['id'] for n in r.data['results']}
                self.assertEqual(ids, {self.rec[w]['active'].id for w in wheres})

    def test_foreign_active_note_detail_is_404(self):
        r = self.api(self.fam['X']['owner']).get(f"{NOTES}{self.rec['Y']['active'].id}/")
        self.assertEqual(r.status_code, 404)
