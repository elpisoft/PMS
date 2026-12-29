"""Client concern 12 (2026-12-29): only a note's author may edit it, within a revision period, then only with an approval.

Fixtures are the S6 synthetic customers (see test_s6_note_cross_customer.py): customer X has a main clinic and branches X1
and X2, an Owner, a front-desk user and a Branch Manager of X1, and a practitioner per clinic. Customer Y is unrelated.
Every note here is written by the practitioner of X1 (the "author") unless a test says otherwise.

Time is moved by choosing when a note was finalised (``signed_at``) or when an approval ends (``expires_at``), the same
two columns the app reads, so no clock is patched. Requests use real SimpleJWT tokens. Every request goes through the
HTTP API; the database is read back to prove what was, and was not, written.
"""
from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import FeaturePermission, PermissionGroup, User, UserBranchAccess
from apps.clinical_templates.models import (
    ClinicalNote, ClinicalNoteAuditLog, ClinicalNoteVersion, RecordEditingSettings, RecordEditRequest,
)
from apps.clinical_templates.test_s6_note_cross_customer import DAY, NOTES, NoteCrossCustomerBase
from apps.notifications.models import Notification

EDIT_REQUESTS = '/api/clinical-templates/edit-requests/'
SETTINGS = '/api/clinical-templates/editing-settings/'
GLOBAL_AUDIT = '/api/clinical-templates/global-audit/'
APPROVALS = 'record_edit_approvals'


class RecordEditingBase(NoteCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.x = self.f['X']
        self.owner = self.x['owner']
        self.staff = self.x['staff']
        self.bm = self.x['bm']                         # Branch Manager of X1
        self.author = self.x['pracs']['X1'].user       # the practitioner who writes the notes
        self.colleague = self.x['pracs']['X2'].user    # a practitioner at the other branch (cannot even see X1's notes)
        self.peer = self.make_user('pract-X1-peer', 'PRACTITIONER')    # another practitioner at X1
        self.now = timezone.now()

    # ── builders ─────────────────────────────────────────────────────────────────────────────────────────────────────
    def make_note(self, *, author='default', key='X1', final=False, signed_ago=timedelta(hours=1), content=None):
        """A note at clinic ``key`` written by ``author`` (default: the X1 practitioner). A final note was signed ``signed_ago`` ago."""
        x = self.x
        note = ClinicalNote.objects.create(
            clinic=x['clinics'][key], patient=x['patients'][key], practitioner=x['pracs'][key],
            appointment=x['appts'][key], patient_case=x['cases'][key], template=x['template'], date=DAY,
            created_by=self.author if author == 'default' else author,
            status='finalized' if final else 'drafted',
            signed_at=(self.now - signed_ago) if final else None,
        )
        if content is not None:
            note.set_content(content)
            note.save(update_fields=['encrypted_content'])
        return note

    def make_user(self, label, role, branch_key='X1'):
        return self._user(label, role, self.x['main'], self.x['clinics'][branch_key])

    def set_period(self, hours):
        RecordEditingSettings.objects.update_or_create(
            clinic=self.x['main'], defaults={'revision_period_hours': hours})

    def without_approvals(self, user, level='none'):
        """Give ``user`` a permission group whose "Editing approvals" level is ``level`` ('none' or 'view'): no right to decide."""
        group = PermissionGroup.objects.create(clinic=self.x['main'], name=f'No approvals {user.pk}', role_template='CUSTOM')
        FeaturePermission.objects.create(group=group, feature_key=APPROVALS, access_level=level)
        user.permission_group = group
        user.save(update_fields=['permission_group'])

    # ── calls ────────────────────────────────────────────────────────────────────────────────────────────────────────
    def edit(self, user, note, **body):
        """What the app sends to save a note: the content and the note's current status (a save without a status reads as 'drafted')."""
        body.setdefault('content', {'s6': 'edited'})
        body.setdefault('status', self.refreshed(note).status)
        return self.api(user).patch(f'{NOTES}{note.id}/', body, format='json')

    def ask(self, user, note, reason='The plan names the wrong shoulder'):
        return self.api(user).post(f'{NOTES}{note.id}/request_editing/', {'reason': reason}, format='json')

    def decide(self, user, request_id, action, **body):
        return self.api(user).post(f'{EDIT_REQUESTS}{request_id}/{action}/', body, format='json')

    def refreshed(self, note):
        return ClinicalNote.objects.get(pk=note.pk)

    def assertDenied(self, response, code):
        self.assertEqual(response.status_code, 403, getattr(response, 'data', None))
        self.assertEqual(response.data.get('code'), code, response.data)


class AuthorOnlyEditingTests(RecordEditingBase):

    def test_only_the_author_can_edit_a_draft(self):
        note = self.make_note()
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm),
                            ('another practitioner', self.peer)):
            with self.subTest(role=label):
                self.assertDenied(self.edit(user, note), 'not_author')
        self.assertEqual(self.refreshed(note).version_number, 1)
        self.assertEqual(self.edit(self.author, note).status_code, 200)

    def test_the_refusal_names_the_author_and_says_the_note_can_still_be_read(self):
        note = self.make_note()
        r = self.edit(self.owner, note)
        self.assertIn(self.author.get_full_name(), r.data['detail'])
        self.assertEqual(self.api(self.owner).get(f'{NOTES}{note.id}/').status_code, 200)

    def test_a_draft_can_be_edited_by_its_author_without_a_time_limit(self):
        note = self.make_note()
        ClinicalNote.objects.filter(pk=note.pk).update(created_at=self.now - timedelta(days=90))
        self.assertEqual(self.edit(self.author, note).status_code, 200)

    def test_the_owner_cannot_edit_anothers_final_note_even_inside_the_period(self):
        note = self.make_note(final=True, signed_ago=timedelta(minutes=5))
        self.assertDenied(self.edit(self.owner, note, amendment_reason='I know better'), 'not_author')

    def test_an_older_note_without_created_by_belongs_to_its_practitioner(self):
        note = self.make_note(author=None)
        self.assertEqual(self.edit(self.author, note).status_code, 200)
        self.assertDenied(self.edit(self.owner, note), 'not_author')

    def test_the_owner_can_edit_the_notes_the_owner_wrote(self):
        note = self.make_note(author=self.owner)
        self.assertEqual(self.edit(self.owner, note).status_code, 200)
        self.assertDenied(self.edit(self.author, note), 'not_author')

    def test_a_practitioner_at_another_branch_cannot_reach_the_note_at_all(self):
        note = self.make_note()
        self.assertEqual(self.edit(self.colleague, note).status_code, 404)
        self.assertEqual(self.refreshed(note).version_number, 1)

    def test_another_customers_owner_cannot_reach_the_note_at_all(self):
        note = self.make_note()
        r = self.edit(self.f['Y']['owner'], note)
        self.assertIn(r.status_code, (403, 404))
        self.assertEqual(self.refreshed(note).version_number, 1)

    def test_autosave_is_for_the_authors_draft_only(self):
        note = self.make_note()
        url = f'{NOTES}{note.id}/autosave/'
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm)):
            with self.subTest(role=label):
                self.assertDenied(self.api(user).post(url, {'content': {'a': 'overwritten'}}, format='json'), 'not_author')
        self.assertEqual(self.refreshed(note).encrypted_content, '')
        self.assertEqual(self.api(self.author).post(url, {'content': {'a': 'mine'}}, format='json').status_code, 200)
        self.assertEqual(self.refreshed(note).content, {'a': 'mine'})

    def test_a_final_note_is_not_autosaved_even_by_its_author(self):
        note = self.make_note(final=True, content={'a': 'original'})
        r = self.api(self.author).post(f'{NOTES}{note.id}/autosave/', {'content': {'a': 'changed'}}, format='json')
        self.assertDenied(r, 'final_note')
        self.assertEqual(self.refreshed(note).content, {'a': 'original'})

    def test_deleting_a_draft_is_for_its_author_and_a_final_note_is_never_deleted(self):
        draft = self.make_note()
        self.assertDenied(self.api(self.owner).delete(f'{NOTES}{draft.id}/'), 'not_author')
        self.assertEqual(self.api(self.author).delete(f'{NOTES}{draft.id}/').status_code, 204)

        final = self.make_note(final=True)
        self.assertDenied(self.api(self.author).delete(f'{NOTES}{final.id}/'), 'final_note')
        self.assertDenied(self.api(self.owner).delete(f'{NOTES}{final.id}/'), 'not_author')
        self.assertTrue(ClinicalNote.objects.filter(pk=final.pk, is_deleted=False).exists())


class RevisionPeriodTests(RecordEditingBase):

    def test_the_author_may_edit_a_final_note_inside_the_period_with_a_reason(self):
        note = self.make_note(final=True, signed_ago=timedelta(hours=47), content={'s6': 'original'})
        original = self.refreshed(note).encrypted_content

        r = self.edit(self.author, note)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('amendment_reason', r.data)
        self.assertEqual(self.refreshed(note).encrypted_content, original)

        r = self.edit(self.author, note, content={'s6': 'corrected'}, amendment_reason='   ')
        self.assertEqual(r.status_code, 400, 'a blank reason is no reason')

        r = self.edit(self.author, note, content={'s6': 'corrected'}, amendment_reason='Wrong side recorded')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.refreshed(note).content, {'s6': 'corrected'})

    def test_the_original_and_every_change_are_kept_with_reason_and_editor(self):
        note = self.make_note(final=True, content={'s6': 'original'})
        original = self.refreshed(note).encrypted_content
        self.assertEqual(self.edit(self.author, note, content={'s6': 'second'}, amendment_reason='First fix').status_code, 200)
        self.assertEqual(self.edit(self.author, note, content={'s6': 'third'}, amendment_reason='Second fix').status_code, 200)

        versions = list(ClinicalNoteVersion.objects.filter(clinical_note=note).order_by('version_number'))
        self.assertEqual([v.version_number for v in versions], [1, 2, 3])
        self.assertEqual(versions[0].encrypted_content, original)            # the note as it was finalised
        self.assertEqual(versions[0].amendment_reason, '')
        self.assertEqual([v.amendment_reason for v in versions[1:]], ['First fix', 'Second fix'])
        self.assertTrue(all(v.created_by_id == self.author.id for v in versions))
        self.assertEqual(self.refreshed(note).version_number, 3)

    def test_the_reason_reaches_the_history_screen(self):
        note = self.make_note(final=True, content={'s6': 'original'})
        self.edit(self.author, note, content={'s6': 'second'}, amendment_reason='Typo in the dosage')
        r = self.api(self.owner).get(f'{NOTES}{note.id}/history/')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn('Typo in the dosage', str(r.data))

    def test_a_change_that_touches_no_text_needs_no_reason(self):
        # Moving a note to another case changes where it is filed, not what it says (still author only).
        note = self.make_note(final=True)
        other_case = self.x['cases']['X1'].__class__.objects.create(patient=self.x['patients']['X1'], title='Another case')
        r = self.api(self.author).patch(f'{NOTES}{note.id}/', {'patient_case': other_case.id, 'status': 'finalized'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertDenied(self.api(self.owner).patch(f'{NOTES}{note.id}/', {'patient_case': self.x['cases']['X1'].id,
                                                                            'status': 'finalized'}, format='json'), 'not_author')

    def test_after_the_period_even_the_author_is_locked_out(self):
        note = self.make_note(final=True, signed_ago=timedelta(hours=49), content={'s6': 'original'})
        r = self.edit(self.author, note, amendment_reason='A late correction')
        self.assertDenied(r, 'locked')
        self.assertIn('Request editing access', r.data['detail'])
        self.assertEqual(self.refreshed(note).content, {'s6': 'original'})
        self.assertFalse(ClinicalNoteVersion.objects.filter(clinical_note=note).exists())

    def test_the_default_period_is_48_hours(self):
        self.assertEqual(self.api(self.owner).get(SETTINGS).data['revision_period_hours'], 48)
        self.assertFalse(RecordEditingSettings.objects.exists(), 'reading the default writes nothing')
        inside = self.make_note(final=True, signed_ago=timedelta(hours=47, minutes=59))
        outside = self.make_note(final=True, signed_ago=timedelta(hours=48, minutes=1))
        self.assertEqual(self.edit(self.author, inside, amendment_reason='r').status_code, 200)
        self.assertDenied(self.edit(self.author, outside, amendment_reason='r'), 'locked')

    def test_a_longer_period_reaches_older_notes_too(self):
        note = self.make_note(final=True, signed_ago=timedelta(hours=60))
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')
        self.set_period(72)
        self.assertEqual(self.edit(self.author, note, amendment_reason='r').status_code, 200)

    def test_a_shorter_period_locks_notes_sooner(self):
        note = self.make_note(final=True, signed_ago=timedelta(hours=5))
        self.set_period(4)
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')

    def test_a_period_of_zero_locks_a_note_the_moment_it_is_final(self):
        note = self.make_note(final=True, signed_ago=timedelta(seconds=5))
        self.set_period(0)
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')

    def test_a_final_note_without_a_finalisation_time_counts_as_past_its_period(self):
        note = self.make_note(final=True)
        ClinicalNote.objects.filter(pk=note.pk).update(signed_at=None)
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')

    def test_a_final_note_cannot_be_set_back_to_a_draft(self):
        note = self.make_note(final=True)
        r = self.api(self.author).patch(f'{NOTES}{note.id}/', {'status': 'drafted'}, format='json')
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(self.refreshed(note).status, 'finalized')


class RequestFlowTests(RecordEditingBase):

    def locked_note(self, **kw):
        return self.make_note(final=True, signed_ago=timedelta(days=5), **kw)      # the client's own example

    def test_the_client_example_end_to_end(self):
        """Finalised five days ago; the physiotherapist asks, the Branch Manager approves, only that note opens for 24 hours."""
        note, other = self.locked_note(content={'s6': 'original'}), self.locked_note()
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')

        r = self.ask(self.author, note, 'Recorded the wrong side')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['status'], 'PENDING')
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'request_pending')

        r = self.decide(self.bm, r.data['id'], 'approve', note='Fine, go ahead')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], 'APPROVED')

        # Only the author, only this note.
        self.assertEqual(self.edit(self.author, note, content={'s6': 'right side'}, amendment_reason='Wrong side').status_code, 200)
        self.assertDenied(self.edit(self.author, other, amendment_reason='r'), 'locked')
        self.assertDenied(self.edit(self.bm, note, amendment_reason='r'), 'not_author')
        self.assertDenied(self.edit(self.owner, note, amendment_reason='r'), 'not_author')

        req = RecordEditRequest.objects.get(clinical_note=note)
        self.assertEqual(req.decided_by_id, self.bm.id)
        self.assertEqual(req.decision_note, 'Fine, go ahead')
        self.assertFalse(req.self_approved)
        self.assertAlmostEqual((req.expires_at - req.decided_at).total_seconds(), 24 * 3600, delta=2)
        versions = ClinicalNoteVersion.objects.filter(clinical_note=note).order_by('version_number')
        self.assertEqual([v.amendment_reason for v in versions], ['', 'Wrong side'])

    def test_access_ends_after_24_hours(self):
        note = self.locked_note()
        req_id = self.ask(self.author, note).data['id']
        self.decide(self.owner, req_id, 'approve')
        self.assertEqual(self.edit(self.author, note, amendment_reason='r').status_code, 200)

        RecordEditRequest.objects.filter(pk=req_id).update(expires_at=self.now - timedelta(minutes=1))
        r = self.edit(self.author, note, amendment_reason='r')
        self.assertDenied(r, 'locked')
        self.assertEqual(self.api(self.author).get(f'{NOTES}{note.id}/').data['edit_access']['can_request'], True)

    def test_access_is_still_open_just_before_it_ends(self):
        note = self.locked_note()
        req_id = self.ask(self.author, note).data['id']
        self.decide(self.owner, req_id, 'approve')
        RecordEditRequest.objects.filter(pk=req_id).update(expires_at=self.now + timedelta(minutes=1))
        self.assertEqual(self.edit(self.author, note, amendment_reason='r').status_code, 200)

    def test_a_new_request_can_follow_an_expired_one(self):
        note = self.locked_note()
        first = self.ask(self.author, note).data['id']
        self.decide(self.owner, first, 'approve')
        RecordEditRequest.objects.filter(pk=first).update(expires_at=self.now - timedelta(minutes=1))
        r = self.ask(self.author, note, 'One more correction')
        self.assertEqual(r.status_code, 201, r.data)

    def test_a_reason_is_required_to_ask(self):
        note = self.locked_note()
        for reason in ('', '   ', None):
            with self.subTest(reason=reason):
                r = self.api(self.author).post(f'{NOTES}{note.id}/request_editing/', {'reason': reason}, format='json')
                self.assertEqual(r.status_code, 400, r.data)
                self.assertIn('reason', r.data)
        self.assertFalse(RecordEditRequest.objects.exists())

    def test_a_very_long_reason_is_refused(self):
        r = self.ask(self.author, self.locked_note(), 'x' * 1001)
        self.assertEqual(r.status_code, 400, r.data)

    def test_only_the_author_can_ask(self):
        note = self.locked_note()
        for label, user in (('owner', self.owner), ('branch manager', self.bm), ('front desk', self.staff),
                            ('another practitioner', self.peer)):
            with self.subTest(role=label):
                self.assertDenied(self.ask(user, note), 'not_author')
        self.assertFalse(RecordEditRequest.objects.exists())

    def test_nothing_to_ask_for_on_a_draft_or_while_the_note_is_still_open(self):
        draft = self.make_note()
        r = self.ask(self.author, draft)
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'not_final'), r.data)
        open_note = self.make_note(final=True, signed_ago=timedelta(hours=2))
        r = self.ask(self.author, open_note)
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'already_editable'), r.data)

    def test_one_request_waits_at_a_time(self):
        note = self.locked_note()
        self.assertEqual(self.ask(self.author, note).status_code, 201)
        r = self.ask(self.author, note)
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'request_pending'), r.data)
        self.assertEqual(RecordEditRequest.objects.filter(clinical_note=note).count(), 1)

    def test_a_rejected_request_leaves_the_note_locked_and_can_be_made_again(self):
        note = self.locked_note()
        req_id = self.ask(self.author, note).data['id']
        r = self.decide(self.owner, req_id, 'reject')
        self.assertEqual(r.status_code, 400, 'a rejection needs a note')
        r = self.decide(self.owner, req_id, 'reject', note='Please talk to the clinical lead first')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], 'REJECTED')
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')
        self.assertEqual(self.ask(self.author, note, 'Lead agrees').status_code, 201)

    def test_the_author_can_withdraw_a_waiting_request_and_nobody_else_can(self):
        note = self.locked_note()
        req_id = self.ask(self.author, note).data['id']
        r = self.decide(self.owner, req_id, 'cancel')
        self.assertEqual((r.status_code, r.data.get('code')), (403, 'not_requester'), r.data)
        r = self.decide(self.author, req_id, 'cancel')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], 'CANCELLED')
        self.assertIsNone(RecordEditRequest.objects.get(pk=req_id).decided_by)
        self.assertEqual(self.ask(self.author, note).status_code, 201)

    def test_a_request_can_be_decided_only_once(self):
        req_id = self.ask(self.author, self.locked_note()).data['id']
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)
        for action, body in (('approve', {}), ('reject', {'note': 'too late'}), ('cancel', {})):
            with self.subTest(action=action):
                r = self.decide(self.owner if action != 'cancel' else self.author, req_id, action, **body)
                self.assertEqual((r.status_code, r.data.get('code')), (400, 'already_decided'), r.data)
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.APPROVED)

    def test_the_author_cannot_approve_their_own_access(self):
        req_id = self.ask(self.author, self.locked_note()).data['id']
        r = self.decide(self.author, req_id, 'approve')
        self.assertIn(r.status_code, (403, 404))
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)

    def test_a_note_may_only_be_edited_by_the_author_who_asked(self):
        """Approval is for the original author. If the note's author is someone else, an approval for another requester opens nothing."""
        note = self.locked_note()
        RecordEditRequest.objects.create(
            clinical_note=note, clinic=note.clinic, requested_by=self.peer, reason='not the author',
            status=RecordEditRequest.APPROVED, decided_by=self.owner, decided_at=self.now,
            expires_at=self.now + timedelta(hours=20))
        self.assertDenied(self.edit(self.author, note, amendment_reason='r'), 'locked')
        self.assertDenied(self.edit(self.peer, note, amendment_reason='r'), 'not_author')


class ApproverTests(RecordEditingBase):

    def locked_note(self, **kw):
        return self.make_note(final=True, signed_ago=timedelta(days=5), **kw)

    def pending(self, note=None, user=None):
        note = note or self.locked_note()
        return self.ask(user or self.author, note).data['id']

    def test_the_owner_and_an_authorised_branch_manager_can_decide(self):
        for label, decider in (('owner', self.owner), ('branch manager', self.bm)):
            with self.subTest(decider=label):
                req_id = self.pending()
                self.assertEqual(self.decide(decider, req_id, 'approve').status_code, 200)
                self.assertEqual(RecordEditRequest.objects.get(pk=req_id).decided_by_id, decider.id)

    def test_a_branch_manager_decides_only_for_the_branches_they_manage(self):
        elsewhere = self.make_note(key='X2', author=self.colleague, final=True, signed_ago=timedelta(days=5))
        req_id = self.ask(self.colleague, elsewhere).data['id']
        self.assertEqual(self.decide(self.bm, req_id, 'approve').status_code, 404)    # not theirs to see, so not theirs to decide
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)

    def test_a_branch_manager_who_can_see_a_branch_but_does_not_manage_it_cannot_decide_for_it(self):
        # Seeing is wider than deciding: a branch the manager is only assigned to shows its requests (so they can read
        # them), but the buttons and the server's answer both say it is not theirs to decide. The rule is the one shared
        # function ``can_decide_for_clinic``, used for notes and letters alike.
        UserBranchAccess.objects.create(user=self.bm, branch=self.x['clinics']['X2'], is_managed=False)
        elsewhere = self.make_note(key='X2', author=self.colleague, final=True, signed_ago=timedelta(days=5))
        req_id = self.ask(self.colleague, elsewhere).data['id']
        seen = self.api(self.bm).get(f'{EDIT_REQUESTS}{req_id}/')
        self.assertEqual(seen.status_code, 200, getattr(seen, 'data', None))     # readable: the branch is assigned to them
        self.assertFalse(seen.data['can_decide'])
        self.assertDenied(self.decide(self.bm, req_id, 'approve'), 'not_approver')
        self.assertDenied(self.decide(self.bm, req_id, 'reject', note='no'), 'not_approver')
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)

    def test_a_branch_manager_without_the_permission_cannot_decide(self):
        req_id = self.pending()
        self.without_approvals(self.bm)                                        # no access: the request is not even visible
        self.assertEqual(self.decide(self.bm, req_id, 'approve').status_code, 404)
        self.assertEqual(self.decide(self.bm, req_id, 'reject', note='no').status_code, 404)
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)

    def test_a_branch_manager_who_may_only_view_can_read_but_not_decide(self):
        req_id = self.pending()
        self.without_approvals(self.bm, level='view')
        self.assertEqual(self.api(self.bm).get(f'{EDIT_REQUESTS}{req_id}/').status_code, 200)
        self.assertDenied(self.decide(self.bm, req_id, 'approve'), 'not_approver')
        self.assertDenied(self.decide(self.bm, req_id, 'reject', note='no'), 'not_approver')
        self.assertFalse(self.api(self.bm).get(f'{EDIT_REQUESTS}{req_id}/').data['can_decide'])
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)

    def test_front_desk_and_practitioners_cannot_decide(self):
        req_id = self.pending()
        for label, user in (('front desk', self.staff), ('another practitioner', self.peer)):
            with self.subTest(role=label):
                r = self.decide(user, req_id, 'approve')
                self.assertIn(r.status_code, (403, 404), r.data)
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)

    def test_a_read_only_user_can_read_requests_but_not_decide_them(self):
        reader = self.make_user('readonly-X', 'READ_ONLY')
        req_id = self.pending()
        listing = self.api(reader).get(EDIT_REQUESTS)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([row['id'] for row in listing.data['results']], [req_id])
        self.assertDenied(self.decide(reader, req_id, 'approve'), 'not_approver')

    def test_only_the_owner_may_approve_their_own_request(self):
        owner_note = self.make_note(author=self.owner, final=True, signed_ago=timedelta(days=5))
        req_id = self.ask(self.owner, owner_note).data['id']
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)
        req = RecordEditRequest.objects.get(pk=req_id)
        self.assertTrue(req.self_approved)
        self.assertEqual(req.decided_by_id, req.requested_by_id)
        self.assertEqual(self.edit(self.owner, owner_note, amendment_reason='r').status_code, 200)

        bm_note = self.make_note(author=self.bm, final=True, signed_ago=timedelta(days=5))
        bm_req = self.ask(self.bm, bm_note).data['id']
        self.assertDenied(self.decide(self.bm, bm_req, 'approve'), 'own_request')
        self.assertEqual(self.decide(self.owner, bm_req, 'approve').status_code, 200)
        self.assertFalse(RecordEditRequest.objects.get(pk=bm_req).self_approved)

    def test_a_branch_manager_cannot_reject_their_own_request_either(self):
        bm_note = self.make_note(author=self.bm, final=True, signed_ago=timedelta(days=5))
        bm_req = self.ask(self.bm, bm_note).data['id']
        self.assertDenied(self.decide(self.bm, bm_req, 'reject', note='no'), 'own_request')

    def test_another_customers_owner_cannot_see_or_decide_the_request(self):
        req_id = self.pending()
        other = self.api(self.f['Y']['owner'])
        self.assertEqual(other.get(EDIT_REQUESTS).data['results'], [])
        r = other.post(f'{EDIT_REQUESTS}{req_id}/approve/', {}, format='json')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(RecordEditRequest.objects.get(pk=req_id).status, RecordEditRequest.PENDING)

    def test_the_deciding_rule_itself_refuses_another_customers_owner(self):
        # The list scope already hides another customer's requests (the 404 above). This is the second layer, checked
        # on its own: even a request that reached the rule would be refused to someone outside the clinic's customer.
        from apps.clinical_templates import record_editing
        clinic = self.x['clinics']['X1']
        req = RecordEditRequest.objects.get(pk=self.pending())
        self.assertFalse(record_editing.can_decide_for_clinic(self.f['Y']['owner'], clinic))
        self.assertFalse(record_editing.can_decide(self.f['Y']['owner'], req))
        self.assertTrue(record_editing.can_decide_for_clinic(self.owner, clinic))
        self.assertTrue(record_editing.can_decide(self.owner, req))


class ListAndVisibilityTests(RecordEditingBase):

    def setUp(self):
        super().setUp()
        self.in_x1 = self.make_note(final=True, signed_ago=timedelta(days=5))
        self.in_x2 = self.make_note(key='X2', author=self.colleague, final=True, signed_ago=timedelta(days=5))
        self.r1 = self.ask(self.author, self.in_x1).data['id']
        self.r2 = self.ask(self.colleague, self.in_x2).data['id']

    def ids(self, user, query=''):
        r = self.api(user).get(f'{EDIT_REQUESTS}{query}')
        self.assertEqual(r.status_code, 200, r.data)
        return {row['id'] for row in r.data['results']}

    def test_each_person_sees_what_their_role_allows(self):
        self.assertEqual(self.ids(self.owner), {self.r1, self.r2})
        self.assertEqual(self.ids(self.bm), {self.r1})                  # manages X1 only
        self.assertEqual(self.ids(self.author), {self.r1})              # their own
        self.assertEqual(self.ids(self.colleague), {self.r2})
        self.assertEqual(self.ids(self.staff), set())                   # front desk has no approvals right
        self.assertEqual(self.ids(self.f['Y']['owner']), set())

    def test_a_branch_manager_without_the_permission_sees_only_their_own(self):
        self.without_approvals(self.bm)
        self.assertEqual(self.ids(self.bm), set())

    def test_the_list_filters_by_status_and_kind(self):
        self.decide(self.owner, self.r1, 'approve')
        self.decide(self.owner, self.r2, 'reject', note='no')
        self.assertEqual(self.ids(self.owner, '?status=pending'), set())
        self.assertEqual(self.ids(self.owner, '?status=approved'), {self.r1})
        self.assertEqual(self.ids(self.owner, '?status=rejected'), {self.r2})
        self.assertEqual(self.ids(self.owner, '?status=approved,rejected'), {self.r1, self.r2})
        self.assertEqual(self.ids(self.owner, '?kind=letter'), set())
        self.assertEqual(self.ids(self.owner, '?kind=note'), {self.r1, self.r2})

    def test_an_approval_that_has_ended_is_listed_as_expired(self):
        self.decide(self.owner, self.r1, 'approve')
        RecordEditRequest.objects.filter(pk=self.r1).update(expires_at=self.now - timedelta(hours=1))
        self.assertEqual(self.ids(self.owner, '?status=expired'), {self.r1})
        self.assertEqual(self.ids(self.owner, '?status=approved'), set())
        row = self.api(self.owner).get(f'{EDIT_REQUESTS}{self.r1}/').data
        self.assertEqual(row['effective_status'], 'EXPIRED')
        self.assertEqual(row['status'], 'APPROVED')                      # what was decided never changes

    def test_a_row_carries_what_the_screen_needs(self):
        row = self.api(self.owner).get(f'{EDIT_REQUESTS}{self.r1}/').data
        self.assertEqual(row['kind'], 'note')
        self.assertEqual(row['record_id'], self.in_x1.id)
        self.assertEqual(row['requested_by_name'], self.author.get_full_name())
        self.assertEqual(row['reason'], 'The plan names the wrong shoulder')
        self.assertTrue(row['can_decide'])
        self.assertFalse(self.api(self.author).get(f'{EDIT_REQUESTS}{self.r1}/').data['can_decide'])

    def test_the_list_never_contains_clinical_content(self):
        self.in_x1.set_content({'secret': 'clinical text that must not leak'})
        self.in_x1.save(update_fields=['encrypted_content'])
        self.assertNotIn('clinical text', str(self.api(self.owner).get(EDIT_REQUESTS).data))


class SettingsTests(RecordEditingBase):

    def test_the_owner_changes_the_period_and_it_is_remembered(self):
        r = self.api(self.owner).patch(SETTINGS, {'revision_period_hours': 72}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['revision_period_hours'], 72)
        row = RecordEditingSettings.objects.get(clinic=self.x['main'])
        self.assertEqual((row.revision_period_hours, row.modified_by_id), (72, self.owner.id))
        again = self.api(self.owner).get(SETTINGS).data
        self.assertEqual(again['revision_period_hours'], 72)
        self.assertEqual(again['modified_by_name'], self.owner.get_full_name())
        self.assertEqual((again['default_revision_period_hours'], again['approval_window_hours']), (48, 24))

    def test_an_authorised_branch_manager_changes_it_and_it_applies_to_every_branch(self):
        self.assertEqual(self.api(self.bm).patch(SETTINGS, {'revision_period_hours': 24}, format='json').status_code, 200)
        branch_note = self.make_note(key='X2', author=self.colleague, final=True, signed_ago=timedelta(hours=30))
        self.assertDenied(self.edit(self.colleague, branch_note, amendment_reason='r'), 'locked')

    def test_others_cannot_change_it(self):
        self.without_approvals(self.bm)
        for label, user in (('branch manager without the permission', self.bm), ('front desk', self.staff),
                            ('practitioner', self.author)):
            with self.subTest(role=label):
                r = self.api(user).patch(SETTINGS, {'revision_period_hours': 1}, format='json')
                self.assertEqual(r.status_code, 403, r.data)
        self.assertFalse(RecordEditingSettings.objects.exists())

    def test_a_read_only_user_may_read_but_not_change(self):
        reader = self.make_user('readonly-X', 'READ_ONLY')
        self.assertEqual(self.api(reader).get(SETTINGS).status_code, 200)
        self.assertFalse(self.api(reader).get(SETTINGS).data['can_edit'])
        self.assertEqual(self.api(reader).patch(SETTINGS, {'revision_period_hours': 1}, format='json').status_code, 403)

    def test_values_outside_the_range_are_refused(self):
        for value in (-1, 721, 'soon', None, 1.5):
            with self.subTest(value=value):
                r = self.api(self.owner).patch(SETTINGS, {'revision_period_hours': value}, format='json')
                self.assertEqual(r.status_code, 400, r.data)
        for value in (0, 720):
            with self.subTest(value=value):
                self.assertEqual(self.api(self.owner).patch(SETTINGS, {'revision_period_hours': value}, format='json').status_code, 200)

    def test_one_customer_cannot_change_anothers_period(self):
        self.api(self.f['Y']['owner']).patch(SETTINGS, {'revision_period_hours': 1}, format='json')
        self.assertEqual(self.api(self.owner).get(SETTINGS).data['revision_period_hours'], 48)
        self.assertEqual(RecordEditingSettings.objects.filter(clinic=self.x['main']).count(), 0)


class EditAccessPayloadTests(RecordEditingBase):
    """The block every note carries so the screens can draw the right button without a second call."""

    def access(self, user, note):
        r = self.api(user).get(f'{NOTES}{note.id}/')
        self.assertEqual(r.status_code, 200, r.data)
        return r.data['edit_access']

    def test_each_state(self):
        draft = self.make_note()
        mine = self.access(self.author, draft)
        self.assertEqual((mine['state'], mine['can_edit'], mine['requires_reason']), ('draft', True, False))
        theirs = self.access(self.owner, draft)
        self.assertEqual((theirs['state'], theirs['can_edit'], theirs['can_request']), ('not_author', False, False))
        self.assertEqual(theirs['author_name'], self.author.get_full_name())

        fresh = self.make_note(final=True, signed_ago=timedelta(hours=2))
        a = self.access(self.author, fresh)
        self.assertEqual((a['state'], a['can_edit'], a['requires_reason']), ('revision_period', True, True))
        self.assertIsNotNone(a['editable_until'])
        self.assertEqual(self.access(self.bm, fresh)['state'], 'not_author')

        old = self.make_note(final=True, signed_ago=timedelta(days=5))
        a = self.access(self.author, old)
        self.assertEqual((a['state'], a['can_edit'], a['can_request']), ('locked', False, True))
        self.assertEqual(a['revision_period_hours'], 48)
        self.assertEqual(self.access(self.owner, old)['can_request'], False)

        req_id = self.ask(self.author, old).data['id']
        a = self.access(self.author, old)
        self.assertEqual((a['can_request'], a['pending_request']['id']), (False, req_id))

        self.decide(self.owner, req_id, 'approve')
        a = self.access(self.author, old)
        self.assertEqual((a['state'], a['can_edit'], a['requires_reason']), ('approved', True, True))
        self.assertEqual(a['last_request']['decided_by_name'], self.owner.get_full_name())


class AuditAndNotificationTests(RecordEditingBase):

    def locked_note(self):
        return self.make_note(final=True, signed_ago=timedelta(days=5))

    def test_every_step_of_a_request_is_in_the_note_audit_with_who_and_when(self):
        note = self.locked_note()
        asked = self.ask(self.author, note, 'Recorded the wrong side').data['id']
        self.decide(self.owner, asked, 'approve', note='ok')
        second = self.ask(self.author, note, 'Again')
        # The first approval is still running, so a second request is refused; reject path uses another note.
        self.assertEqual(second.status_code, 400)

        other = self.locked_note()
        rid = self.ask(self.author, other, 'Because').data['id']
        self.decide(self.bm, rid, 'reject', note='Not now')
        cancelled_note = self.locked_note()
        cid = self.ask(self.author, cancelled_note, 'Never mind soon').data['id']
        self.decide(self.author, cid, 'cancel')

        rows = {(r.clinical_note_id, r.action): r for r in ClinicalNoteAuditLog.objects.filter(
            action__in=['EDIT_REQUESTED', 'EDIT_APPROVED', 'EDIT_REJECTED', 'EDIT_CANCELLED'])}
        requested, approved = rows[(note.id, 'EDIT_REQUESTED')], rows[(note.id, 'EDIT_APPROVED')]
        self.assertEqual((requested.user_id, requested.changes['reason']), (self.author.id, 'Recorded the wrong side'))
        self.assertEqual((approved.user_id, approved.changes['decision_note']), (self.owner.id, 'ok'))
        self.assertFalse(approved.changes['self_approved'])
        self.assertIn('expires_at', approved.changes)
        self.assertEqual(approved.changes['request_id'], asked)
        rejected = rows[(other.id, 'EDIT_REJECTED')]
        self.assertEqual((rejected.user_id, rejected.changes['decision_note']), (self.bm.id, 'Not now'))
        self.assertEqual(rows[(cancelled_note.id, 'EDIT_CANCELLED')].user_id, self.author.id)
        self.assertTrue(all(r.created_at for r in rows.values()))

    def test_a_self_approval_is_marked_in_the_audit(self):
        note = self.make_note(author=self.owner, final=True, signed_ago=timedelta(days=5))
        rid = self.ask(self.owner, note).data['id']
        self.decide(self.owner, rid, 'approve')
        row = ClinicalNoteAuditLog.objects.get(clinical_note=note, action='EDIT_APPROVED')
        self.assertTrue(row.changes['self_approved'])

    def test_approvers_are_told_and_the_requester_hears_the_decision(self):
        note = self.locked_note()
        rid = self.ask(self.author, note, 'Please').data['id']
        told = set(Notification.objects.filter(notification_type='EDIT_REQUEST').values_list('recipient_id', flat=True))
        self.assertEqual(told, {self.owner.id, self.bm.id})              # not the front desk, not the requester
        self.decide(self.owner, rid, 'approve')
        decision = Notification.objects.get(notification_type='EDIT_DECISION')
        self.assertEqual(decision.recipient_id, self.author.id)
        self.assertIn('approved', decision.message)

    def test_a_branch_manager_who_cannot_decide_is_not_told(self):
        self.without_approvals(self.bm)
        self.ask(self.author, self.locked_note())
        told = set(Notification.objects.filter(notification_type='EDIT_REQUEST').values_list('recipient_id', flat=True))
        self.assertEqual(told, {self.owner.id})

    def test_a_rejection_message_carries_the_reason(self):
        rid = self.ask(self.author, self.locked_note()).data['id']
        self.decide(self.owner, rid, 'reject', note='Ask the clinical lead')
        self.assertIn('Ask the clinical lead', Notification.objects.get(notification_type='EDIT_DECISION').message)

    def test_an_approval_message_carries_the_approvers_note_and_says_who_wrote_it(self):
        # Found in the browser run of 2026-12-29: the Approve dialog offers "Note for the author", but the author was never shown it.
        rid = self.ask(self.author, self.locked_note()).data['id']
        self.decide(self.bm, rid, 'approve', note='Please correct only the side.')
        message = Notification.objects.get(notification_type='EDIT_DECISION').message
        self.assertIn('Please correct only the side.', message)
        self.assertIn(self.bm.get_full_name(), message)

    def test_an_approval_without_a_note_says_nothing_about_one(self):
        rid = self.ask(self.author, self.locked_note()).data['id']
        self.decide(self.owner, rid, 'approve')
        self.assertNotIn('Note from', Notification.objects.get(notification_type='EDIT_DECISION').message)

    def test_notification_links_open_pages_that_exist(self):
        """Approvers land on the requests page; the author lands on the case page, which is a real route (/patients/...)."""
        note = self.locked_note()
        rid = self.ask(self.author, note, 'Please').data['id']
        links = set(Notification.objects.filter(notification_type='EDIT_REQUEST').values_list('link_url', flat=True))
        self.assertEqual(links, {'/manage?category=communications&item=editing-requests'})
        self.decide(self.owner, rid, 'approve')
        decision = Notification.objects.get(notification_type='EDIT_DECISION')
        self.assertEqual(
            decision.link_url, f'/patients/{note.patient_id}/cases/{note.patient_case_id}/clinical-documentation')

    def test_notifications_carry_no_clinical_content(self):
        note = self.locked_note()
        note.set_content({'secret': 'private clinical text'})
        note.save(update_fields=['encrypted_content'])
        self.ask(self.author, note)
        for n in Notification.objects.filter(notification_type='EDIT_REQUEST'):
            self.assertNotIn('private clinical text', n.message)

    def test_the_global_clinical_audit_still_loads_with_the_new_actions(self):
        note = self.locked_note()
        rid = self.ask(self.author, note).data['id']
        self.decide(self.owner, rid, 'approve')
        r = self.api(self.owner).get(GLOBAL_AUDIT)
        self.assertEqual(r.status_code, 200, getattr(r, 'data', None))
        actions = {row['action'] for row in r.data['results']}
        self.assertTrue({'EDIT_REQUESTED', 'EDIT_APPROVED'} <= actions, actions)

    def test_the_note_audit_log_endpoint_lists_the_request_steps(self):
        note = self.locked_note()
        rid = self.ask(self.author, note).data['id']
        self.decide(self.owner, rid, 'approve')
        r = self.api(self.owner).get(f'{NOTES}{note.id}/audit_log/')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue({'EDIT_REQUESTED', 'EDIT_APPROVED'} <= {row['action'] for row in r.data}, r.data)

    def test_old_versions_and_logs_survive_an_approved_edit(self):
        note = self.make_note(final=True, signed_ago=timedelta(days=5), content={'s6': 'original'})
        original = self.refreshed(note).encrypted_content
        rid = self.ask(self.author, note).data['id']
        self.decide(self.owner, rid, 'approve')
        self.edit(self.author, note, content={'s6': 'amended'}, amendment_reason='Correction')
        first = ClinicalNoteVersion.objects.get(clinical_note=note, version_number=1)
        self.assertEqual(first.encrypted_content, original)
        self.assertEqual(ClinicalNoteAuditLog.objects.filter(clinical_note=note, action='EDIT_REQUESTED').count(), 1)
