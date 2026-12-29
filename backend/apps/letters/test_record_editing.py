"""Client concern 12 (2026-12-29) for clinical letters: only the author edits, within a revision period, then with approval.

Letters follow the same rules as clinical notes (the rules live in ``clinical_templates.record_editing``), with three
differences these tests pin down:

* a letter has an author column (``created_by``); a letter with no known author is edited by the Owner;
* a letter becomes final when it is signed or first sent by email, and its revision period counts from that first moment
  (``issued_at``), so sending it again cannot restart the clock;
* a letter has no audit-log table, so its request row (who asked, why, who decided, when, until when) is the audit record,
  and its versions keep the original and every change.

Fixtures are the S7 synthetic customers (see test_s7_letters_cross_customer.py): customer X has a main clinic and
branches X1 and X2, an Owner, a front-desk user, a Branch Manager of X1 and a practitioner per clinic. The practitioner of
X1 is the author of the letters below unless a test says otherwise. Files go to an in-memory storage; the email thread is
synchronous, so ``mail.outbox`` shows what would be sent. Time is moved by choosing ``issued_at`` or ``expires_at``.
"""
import importlib
from datetime import timedelta

from django.apps import apps as django_apps
from django.core import mail
from django.utils import timezone

from apps.clinical_templates.models import RecordEditingSettings, RecordEditRequest
from apps.letters.models import Letter, LetterVersion
from apps.letters.test_s7_letters_cross_customer import LETTERS, LetterCrossCustomerBase
from apps.notifications.models import Notification
from apps.records.models import CaseDocument

EDIT_REQUESTS = '/api/clinical-templates/edit-requests/'
SETTINGS = '/api/clinical-templates/editing-settings/'
ORIGINAL = '<p>Original wording</p>'


class LetterEditingBase(LetterCrossCustomerBase):

    def setUp(self):
        super().setUp()
        self.owner, self.staff, self.bm = self.x['owner'], self.x['staff'], self.x['bm']   # BM manages X1
        self.author = self.x['pracs']['X1'].user                   # writes the letters
        self.colleague = self.x['pracs']['X2'].user                 # practitioner at the other branch
        self.peer = self._user('pract-X1-peer', 'PRACTITIONER', self.x['main'], self.x['clinics']['X1'])
        self.now = timezone.now()

    def make_letter(self, *, author='default', status='DRAFT', issued_ago=None, key='X1', subject='Referral',
                    content=ORIGINAL, pdf=None):
        """A letter for the client at branch ``key``. A final one was first signed or sent ``issued_ago`` ago."""
        d = self.x
        issued = self.now - issued_ago if issued_ago is not None else None
        return Letter.objects.create(
            clinic=d['main'], patient=d['patients'][key], patient_case=d['cases'][key], appointment=d['appts'][key],
            practitioner=d['pracs'][key], template=d['letter_template'], subject=subject, content_html=content,
            status=status, created_by=self.author if author == 'default' else author,
            issued_at=issued, is_signed=status == 'FINAL',
            signed_at=issued if status == 'FINAL' else None, sent_at=issued if status == 'SENT' else None,
            rendered_pdf=pdf,
        )

    def sent_letter(self, issued_ago=timedelta(hours=1), **kw):
        return self.make_letter(status='SENT', issued_ago=issued_ago, **kw)

    def locked_letter(self, **kw):
        return self.sent_letter(issued_ago=timedelta(days=5), **kw)           # the client's own example

    def make_user(self, label, role, key='X1'):
        return self._user(label, role, self.x['main'], self.x['clinics'][key])

    def set_period(self, hours):
        RecordEditingSettings.objects.update_or_create(clinic=self.x['main'], defaults={'revision_period_hours': hours})

    # ── calls ────────────────────────────────────────────────────────────────────────────────────────────────────────
    def edit(self, user, letter, **body):
        body.setdefault('content_html', '<p>Edited wording</p>')
        return self.api(user).patch(f'{LETTERS}{letter.id}/', body, format='json')

    def ask(self, user, letter, reason='The diagnosis is mis-spelt'):
        return self.api(user).post(f'{LETTERS}{letter.id}/request_editing/', {'reason': reason}, format='json')

    def decide(self, user, request_id, action, **body):
        return self.api(user).post(f'{EDIT_REQUESTS}{request_id}/{action}/', body, format='json')

    def refreshed(self, letter):
        return Letter.objects.get(pk=letter.pk)

    def assertDenied(self, response, code):
        self.assertEqual(response.status_code, 403, getattr(response, 'data', None))
        self.assertEqual(response.data.get('code'), code, response.data)


class AuthorTests(LetterEditingBase):

    def test_whoever_generates_a_letter_is_its_author(self):
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm),
                            ('practitioner', self.author)):
            with self.subTest(role=label):
                r = self.api(user).post(f'{LETTERS}generate/', self.generate_body(self.x, 'X1'), format='json')
                self.assertEqual(r.status_code, 201, r.data)
                self.assertEqual(Letter.objects.get(pk=r.data['id']).created_by_id, user.id)
                self.assertEqual(r.data['created_by_name'], user.get_full_name())
                self.assertEqual(r.data['edit_access']['state'], 'draft')
                self.assertTrue(r.data['edit_access']['can_edit'])

    def test_a_letter_made_through_the_plain_endpoint_has_its_author_too(self):
        d = self.x
        body = {'patient': d['patients']['X1'].id, 'patient_case': d['cases']['X1'].id, 'subject': 'Plain',
                'content_html': '<p>x</p>', 'practitioner': d['pracs']['X1'].id}
        r = self.api(self.staff).post(LETTERS, body, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Letter.objects.get(pk=r.data['id']).created_by_id, self.staff.id)
        self.assertEqual(Letter.objects.get(pk=r.data['id']).status, 'DRAFT')

    def test_the_author_cannot_be_set_by_the_caller(self):
        d = self.x
        body = {'patient': d['patients']['X1'].id, 'subject': 'Plain', 'content_html': '<p>x</p>',
                'created_by': self.owner.id, 'status': 'SENT', 'is_signed': True}
        r = self.api(self.staff).post(LETTERS, body, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        letter = Letter.objects.get(pk=r.data['id'])
        self.assertEqual((letter.created_by_id, letter.status, letter.is_signed), (self.staff.id, 'DRAFT', False))

    def test_only_the_author_can_edit_a_draft(self):
        letter = self.make_letter()
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm)):
            with self.subTest(role=label):
                self.assertDenied(self.edit(user, letter), 'not_author')
        self.assertEqual(self.refreshed(letter).content_html, ORIGINAL)
        self.assertEqual(self.edit(self.author, letter).status_code, 200)
        self.assertEqual(self.refreshed(letter).content_html, '<p>Edited wording</p>')

    def test_another_practitioner_cannot_even_see_the_letter(self):
        letter = self.make_letter()
        self.assertEqual(self.edit(self.peer, letter).status_code, 404)
        self.assertEqual(self.refreshed(letter).content_html, ORIGINAL)

    def test_the_refusal_names_the_author_and_the_letter_can_still_be_read(self):
        letter = self.make_letter()
        r = self.edit(self.owner, letter)
        self.assertIn(self.author.get_full_name(), r.data['detail'])
        self.assertEqual(self.api(self.owner).get(f'{LETTERS}{letter.id}/').status_code, 200)

    def test_a_draft_has_no_time_limit(self):
        letter = self.make_letter()
        Letter.objects.filter(pk=letter.pk).update(created_at=self.now - timedelta(days=200))
        self.assertEqual(self.edit(self.author, letter).status_code, 200)

    def test_the_owner_stands_in_for_a_letter_with_no_known_author(self):
        letter = self.make_letter(author=None)
        self.assertDenied(self.edit(self.staff, letter), 'not_author')
        self.assertDenied(self.edit(self.bm, letter), 'not_author')
        r = self.edit(self.owner, letter)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['edit_access']['author_name'], None)

    def test_the_status_signature_and_recipients_change_only_through_sign_and_send(self):
        draft, sent = self.make_letter(), self.sent_letter()
        r = self.api(self.author).patch(f'{LETTERS}{draft.id}/', {
            'status': 'FINAL', 'is_signed': True, 'signature_data': 'forged', 'sent_to': ['someone@example.invalid']},
            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        draft = self.refreshed(draft)
        self.assertEqual((draft.status, draft.is_signed, draft.signature_data, draft.sent_to), ('DRAFT', False, '', []))

        # A final letter cannot be turned back into a draft, which would lift every limit on editing it.
        r = self.api(self.author).patch(f'{LETTERS}{sent.id}/', {'status': 'DRAFT', 'is_signed': False}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.refreshed(sent).status, 'SENT')
        self.assertEqual(self.api(self.author).get(f'{LETTERS}{sent.id}/').data['edit_access']['requires_reason'], True)


class SignAndSendTests(LetterEditingBase):

    def sign(self, user, letter):
        return self.api(user).post(f'{LETTERS}{letter.id}/sign/', {'signature_data': 'data:image/png;base64,AAA'}, format='json')

    def test_only_the_author_signs_and_the_signed_letter_is_kept_as_version_1(self):
        letter = self.make_letter()
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm)):
            with self.subTest(role=label):
                self.assertDenied(self.sign(user, letter), 'not_author')
        self.assertEqual(self.refreshed(letter).status, 'DRAFT')

        r = self.sign(self.author, letter)
        self.assertEqual(r.status_code, 200, r.data)
        letter = self.refreshed(letter)
        self.assertEqual((letter.status, letter.is_signed), ('FINAL', True))
        self.assertIsNotNone(letter.signed_at)
        self.assertEqual(letter.issued_at, letter.signed_at)
        version = letter.versions.get()
        self.assertEqual((version.version_number, version.status, version.amendment_reason, version.created_by_id),
                         (1, 'FINAL', 'Signed', self.author.id))
        self.assertEqual(version.content_html, ORIGINAL)

    def test_a_final_letter_is_not_signed_again(self):
        letter = self.make_letter(status='FINAL', issued_ago=timedelta(hours=40))
        before = self.refreshed(letter)
        r = self.sign(self.author, letter)
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'already_final'), r.data)
        after = self.refreshed(letter)
        self.assertEqual((after.signed_at, after.issued_at), (before.signed_at, before.issued_at))
        self.assertFalse(after.versions.exists())

    def test_signing_again_cannot_restart_the_revision_period(self):
        letter = self.make_letter(status='FINAL', issued_ago=timedelta(hours=50))
        before = self.refreshed(letter)
        self.assertDenied(self.sign(self.author, letter), 'locked')          # past its period, even signing is closed
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        after = self.refreshed(letter)
        self.assertEqual((after.signed_at, after.issued_at), (before.signed_at, before.issued_at))

    def test_a_draft_is_sent_by_its_author_only(self):
        letter = self.make_letter()
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm)):
            with self.subTest(role=label):
                r = self.send(self.api(user), letter)
                self.assertDenied(r, 'not_author')
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.refreshed(letter).status, 'DRAFT')

    def test_the_first_send_makes_the_letter_final_and_keeps_it_as_version_1(self):
        letter = self.make_letter()
        r = self.send(self.api(self.author), letter)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(mail.outbox), 1)
        letter = self.refreshed(letter)
        self.assertEqual(letter.status, 'SENT')
        self.assertEqual(letter.issued_at, letter.sent_at)
        version = letter.versions.get()
        self.assertEqual((version.version_number, version.status, version.amendment_reason, version.content_html),
                         (1, 'SENT', 'Sent by email', ORIGINAL))

    def test_a_final_letter_can_be_sent_again_by_anyone_who_can_see_it(self):
        letter = self.sent_letter(issued_ago=timedelta(days=10))
        issued = self.refreshed(letter).issued_at
        for label, user in (('front desk', self.staff), ('owner', self.owner), ('author', self.author)):
            with self.subTest(role=label):
                r = self.send(self.api(user), letter, to='gp@example.invalid')
                self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(mail.outbox), 3)
        again = self.refreshed(letter)
        self.assertEqual(again.issued_at, issued)                           # the revision period never restarts
        self.assertGreater(again.sent_at, issued)                           # the latest send is still recorded
        self.assertFalse(again.versions.exists())                           # nothing was changed, so nothing to keep

    def test_sending_again_cannot_extend_the_revision_period(self):
        letter = self.sent_letter(issued_ago=timedelta(hours=50))
        self.assertEqual(self.send(self.api(self.author), letter, to='gp@example.invalid').status_code, 200)
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')

    def test_a_letter_that_was_final_before_issued_at_existed_keeps_its_old_clock(self):
        letter = self.sent_letter(issued_ago=timedelta(hours=50))
        Letter.objects.filter(pk=letter.pk).update(issued_at=None)           # as it was before this release
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        self.assertEqual(self.send(self.api(self.staff), letter, to='gp@example.invalid').status_code, 200)
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        self.assertEqual(self.refreshed(letter).issued_at.replace(microsecond=0),
                         (self.now - timedelta(hours=50)).replace(microsecond=0))


class FinalLetterEditingTests(LetterEditingBase):

    def test_inside_the_period_the_author_edits_with_a_reason(self):
        letter = self.sent_letter(issued_ago=timedelta(hours=47))
        r = self.edit(self.author, letter)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('amendment_reason', r.data)
        r = self.edit(self.author, letter, amendment_reason='   ')
        self.assertEqual(r.status_code, 400, 'a blank reason is no reason')
        self.assertEqual(self.refreshed(letter).content_html, ORIGINAL)
        self.assertFalse(letter.versions.exists())

        r = self.edit(self.author, letter, amendment_reason='Wrong diagnosis named')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.refreshed(letter).content_html, '<p>Edited wording</p>')
        self.assertEqual(r.data['edit_access']['state'], 'revision_period')

    def test_the_original_and_every_change_are_kept_with_reason_and_editor(self):
        letter = self.sent_letter(pdf='letters/pdfs/original-letter.pdf')
        self.assertEqual(self.edit(self.author, letter, content_html='<p>Second</p>', amendment_reason='First fix').status_code, 200)
        self.assertEqual(self.edit(self.author, letter, content_html='<p>Third</p>', subject='Referral (corrected)',
                                   amendment_reason='Second fix').status_code, 200)

        versions = list(letter.versions.order_by('version_number'))
        self.assertEqual([v.version_number for v in versions], [1, 2, 3])
        self.assertEqual([v.content_html for v in versions], [ORIGINAL, '<p>Second</p>', '<p>Third</p>'])
        self.assertEqual([v.amendment_reason for v in versions], ['', 'First fix', 'Second fix'])
        self.assertEqual(versions[2].subject, 'Referral (corrected)')
        self.assertEqual(versions[0].subject, 'Referral')
        self.assertTrue(all(v.status == 'SENT' for v in versions))
        self.assertTrue(all(v.created_by_id == self.author.id for v in versions))
        self.assertEqual(versions[0].rendered_pdf.name, 'letters/pdfs/original-letter.pdf')   # the issued file stays reachable

    def test_the_version_history_is_readable_by_everyone_who_can_see_the_letter(self):
        letter = self.sent_letter()
        self.edit(self.author, letter, amendment_reason='Typo')
        for label, user in (('owner', self.owner), ('front desk', self.staff), ('branch manager', self.bm),
                            ('author', self.author)):
            with self.subTest(role=label):
                r = self.api(user).get(f'{LETTERS}{letter.id}/versions/')
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual([v['version_number'] for v in r.data], [2, 1])            # newest first
                self.assertEqual(r.data[0]['amendment_reason'], 'Typo')
                self.assertEqual(r.data[0]['created_by_name'], self.author.get_full_name())
                self.assertEqual(r.data[1]['content_html'], ORIGINAL)
        self.assertEqual(self.api(self.f['Y']['owner']).get(f'{LETTERS}{letter.id}/versions/').status_code, 404)

    def test_a_save_that_changes_nothing_writes_nothing_and_needs_no_reason(self):
        letter = self.sent_letter()
        before = self.refreshed(letter)
        r = self.api(self.author).patch(f'{LETTERS}{letter.id}/', {'subject': 'Referral', 'content_html': ORIGINAL}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(letter.versions.exists())
        self.assertEqual(self.refreshed(letter).updated_at, before.updated_at)

    def test_after_the_period_even_the_author_is_locked_out(self):
        letter = self.locked_letter()
        r = self.edit(self.author, letter, amendment_reason='A late correction')
        self.assertDenied(r, 'locked')
        self.assertIn('Request editing access', r.data['detail'])
        self.assertDenied(self.edit(self.owner, letter, amendment_reason='r'), 'not_author')
        self.assertEqual(self.refreshed(letter).content_html, ORIGINAL)
        self.assertFalse(letter.versions.exists())

    def test_the_default_period_is_48_hours_and_it_can_be_changed(self):
        inside = self.sent_letter(issued_ago=timedelta(hours=47, minutes=59))
        outside = self.sent_letter(issued_ago=timedelta(hours=48, minutes=1))
        self.assertEqual(self.edit(self.author, inside, amendment_reason='r').status_code, 200)
        self.assertDenied(self.edit(self.author, outside, amendment_reason='r'), 'locked')
        self.assertEqual(self.api(self.owner).patch(SETTINGS, {'revision_period_hours': 72}, format='json').status_code, 200)
        self.assertEqual(self.edit(self.author, outside, amendment_reason='r').status_code, 200)
        self.set_period(0)
        self.assertDenied(self.edit(self.author, self.sent_letter(issued_ago=timedelta(seconds=3)), amendment_reason='r'), 'locked')

    def test_a_signed_letter_counts_from_when_it_was_signed(self):
        letter = self.make_letter(status='FINAL', issued_ago=timedelta(hours=49))
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        fresh = self.make_letter(status='FINAL', issued_ago=timedelta(hours=3))
        self.assertEqual(self.edit(self.author, fresh, amendment_reason='r').status_code, 200)

    def test_a_final_letter_without_any_issue_time_counts_as_past_its_period(self):
        letter = self.sent_letter()
        Letter.objects.filter(pk=letter.pk).update(issued_at=None, signed_at=None, sent_at=None)
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')

    def test_a_final_letter_is_never_deleted_and_a_draft_only_by_its_author(self):
        draft, sent = self.make_letter(), self.sent_letter()
        self.assertDenied(self.api(self.owner).delete(f'{LETTERS}{draft.id}/'), 'not_author')
        self.assertEqual(self.api(self.author).delete(f'{LETTERS}{draft.id}/').status_code, 204)
        self.assertDenied(self.api(self.author).delete(f'{LETTERS}{sent.id}/'), 'final_letter')
        self.assertDenied(self.api(self.owner).delete(f'{LETTERS}{sent.id}/'), 'not_author')
        self.assertTrue(Letter.objects.filter(pk=sent.pk, is_deleted=False).exists())

    def test_the_other_customers_owner_reaches_nothing(self):
        letter = self.sent_letter()
        y = self.api(self.f['Y']['owner'])
        self.assertEqual(y.patch(f'{LETTERS}{letter.id}/', {'subject': 'x'}, format='json').status_code, 404)
        self.assertEqual(y.post(f'{LETTERS}{letter.id}/request_editing/', {'reason': 'x'}, format='json').status_code, 404)


class LetterRequestFlowTests(LetterEditingBase):

    def test_the_client_example_end_to_end(self):
        """Issued five days ago; the author asks, the Branch Manager approves; only that letter opens, for 24 hours."""
        letter, other = self.locked_letter(), self.locked_letter()
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')

        r = self.ask(self.author, letter, 'Recorded the wrong side')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['status'], 'PENDING')
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'request_pending')

        r = self.decide(self.bm, r.data['id'], 'approve', note='Go ahead')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['status'], 'APPROVED')

        self.assertEqual(self.edit(self.author, letter, content_html='<p>Right side</p>', amendment_reason='Wrong side').status_code, 200)
        self.assertDenied(self.edit(self.author, other, amendment_reason='r'), 'locked')           # only that letter
        self.assertDenied(self.edit(self.bm, letter, amendment_reason='r'), 'not_author')          # only its author
        self.assertDenied(self.edit(self.owner, letter, amendment_reason='r'), 'not_author')

        # The request row is the audit record for a letter.
        req = RecordEditRequest.objects.get(letter=letter)
        self.assertEqual((req.requested_by_id, req.reason), (self.author.id, 'Recorded the wrong side'))
        self.assertEqual((req.decided_by_id, req.decision_note, req.self_approved), (self.bm.id, 'Go ahead', False))
        self.assertIsNotNone(req.decided_at)
        self.assertAlmostEqual((req.expires_at - req.decided_at).total_seconds(), 24 * 3600, delta=2)
        self.assertEqual([v.amendment_reason for v in letter.versions.order_by('version_number')], ['', 'Wrong side'])
        self.assertEqual(letter.versions.get(version_number=1).content_html, ORIGINAL)

    def test_access_ends_after_24_hours(self):
        letter = self.locked_letter()
        req_id = self.ask(self.author, letter).data['id']
        self.decide(self.owner, req_id, 'approve')
        self.assertEqual(self.edit(self.author, letter, amendment_reason='r').status_code, 200)
        RecordEditRequest.objects.filter(pk=req_id).update(expires_at=self.now - timedelta(minutes=1))
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        self.assertTrue(self.api(self.author).get(f'{LETTERS}{letter.id}/').data['edit_access']['can_request'])

    def test_a_reason_is_required_and_only_the_author_can_ask(self):
        letter = self.locked_letter()
        for reason in ('', '   ', None):
            with self.subTest(reason=reason):
                r = self.api(self.author).post(f'{LETTERS}{letter.id}/request_editing/', {'reason': reason}, format='json')
                self.assertEqual(r.status_code, 400, r.data)
        for label, user in (('owner', self.owner), ('branch manager', self.bm), ('front desk', self.staff)):
            with self.subTest(role=label):
                self.assertDenied(self.ask(user, letter), 'not_author')
        self.assertFalse(RecordEditRequest.objects.exists())

    def test_nothing_to_ask_for_on_a_draft_or_an_open_letter_and_one_request_waits_at_a_time(self):
        r = self.ask(self.author, self.make_letter())
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'not_final'))
        r = self.ask(self.author, self.sent_letter())
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'already_editable'))
        letter = self.locked_letter()
        self.assertEqual(self.ask(self.author, letter).status_code, 201)
        r = self.ask(self.author, letter)
        self.assertEqual((r.status_code, r.data.get('code')), (400, 'request_pending'))

    def test_a_rejection_needs_a_note_and_leaves_the_letter_locked(self):
        letter = self.locked_letter()
        req_id = self.ask(self.author, letter).data['id']
        self.assertEqual(self.decide(self.owner, req_id, 'reject').status_code, 400)
        r = self.decide(self.owner, req_id, 'reject', note='Speak to the clinical lead')
        self.assertEqual((r.status_code, r.data['status']), (200, 'REJECTED'))
        self.assertDenied(self.edit(self.author, letter, amendment_reason='r'), 'locked')
        self.assertEqual(self.ask(self.author, letter, 'The lead agrees').status_code, 201)

    def test_the_author_can_withdraw_a_waiting_request(self):
        letter = self.locked_letter()
        req_id = self.ask(self.author, letter).data['id']
        self.assertEqual(self.decide(self.owner, req_id, 'cancel').status_code, 403)
        self.assertEqual(self.decide(self.author, req_id, 'cancel').data['status'], 'CANCELLED')

    def test_only_the_owner_may_approve_their_own_request(self):
        mine = self.locked_letter(author=self.owner)
        req_id = self.ask(self.owner, mine).data['id']
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)
        self.assertTrue(RecordEditRequest.objects.get(pk=req_id).self_approved)
        self.assertEqual(self.edit(self.owner, mine, amendment_reason='r').status_code, 200)

        bms = self.locked_letter(author=self.bm)
        bm_req = self.ask(self.bm, bms).data['id']
        self.assertDenied(self.decide(self.bm, bm_req, 'approve'), 'own_request')
        self.assertEqual(self.decide(self.owner, bm_req, 'approve').status_code, 200)

    def test_a_branch_manager_decides_only_for_letters_at_their_branches(self):
        elsewhere = self.locked_letter(key='X2', author=self.colleague)
        req_id = self.ask(self.colleague, elsewhere).data['id']
        self.assertEqual(self.decide(self.bm, req_id, 'approve').status_code, 404)
        self.assertEqual(self.decide(self.owner, req_id, 'approve').status_code, 200)
        here = self.locked_letter()
        self.assertEqual(self.decide(self.bm, self.ask(self.author, here).data['id'], 'approve').status_code, 200)

    def test_the_branch_of_a_letter_follows_its_appointment_not_the_clinic_it_was_saved_under(self):
        """Letters are saved under the main clinic, so the request is filed under the branch of the letter's appointment."""
        letter = self.locked_letter()
        self.assertEqual(letter.clinic_id, self.x['main'].id)
        req = RecordEditRequest.objects.get(pk=self.ask(self.author, letter).data['id'])
        self.assertEqual(req.clinic_id, self.x['clinics']['X1'].id)

    def test_a_branch_manager_without_the_permission_cannot_decide(self):
        from apps.accounts.models import FeaturePermission, PermissionGroup
        group = PermissionGroup.objects.create(clinic=self.x['main'], name='View only', role_template='CUSTOM')
        FeaturePermission.objects.create(group=group, feature_key='record_edit_approvals', access_level='view')
        self.bm.permission_group = group
        self.bm.save(update_fields=['permission_group'])
        req_id = self.ask(self.author, self.locked_letter()).data['id']
        self.assertDenied(self.decide(self.bm, req_id, 'approve'), 'not_approver')

    def test_requests_for_letters_and_notes_are_listed_together_and_can_be_filtered(self):
        from apps.clinical_templates.models import ClinicalNote
        from apps.clinical_templates.test_s6_note_cross_customer import DAY
        letter_req = self.ask(self.author, self.locked_letter()).data['id']
        note = ClinicalNote.objects.create(
            clinic=self.x['clinics']['X1'], patient=self.x['patients']['X1'], practitioner=self.x['pracs']['X1'],
            appointment=self.x['appts']['X1'], patient_case=self.x['cases']['X1'], template=self.x['template'],
            date=DAY, created_by=self.author, status='finalized', signed_at=self.now - timedelta(days=5))
        note_req = self.api(self.author).post(
            f'/api/clinical-templates/notes/{note.id}/request_editing/', {'reason': 'Typo'}, format='json').data['id']

        owner = self.api(self.owner)
        ids = lambda q='': {row['id'] for row in owner.get(f'{EDIT_REQUESTS}{q}').data['results']}
        self.assertEqual(ids(), {letter_req, note_req})
        self.assertEqual(ids('?kind=letter'), {letter_req})
        self.assertEqual(ids('?kind=note'), {note_req})
        row = owner.get(f'{EDIT_REQUESTS}{letter_req}/').data
        self.assertEqual((row['kind'], row['requested_by_name']), ('letter', self.author.get_full_name()))
        self.assertEqual(row['patient_name'], self.x['patients']['X1'].get_full_name())
        self.assertNotIn(ORIGINAL, str(row))

    def test_approvers_are_told_and_the_requester_hears_the_decision(self):
        req_id = self.ask(self.author, self.locked_letter()).data['id']
        told = set(Notification.objects.filter(notification_type='EDIT_REQUEST').values_list('recipient_id', flat=True))
        self.assertEqual(told, {self.owner.id, self.bm.id})
        self.decide(self.owner, req_id, 'approve')
        decision = Notification.objects.get(notification_type='EDIT_DECISION')
        self.assertEqual(decision.recipient_id, self.author.id)
        self.assertIn('letter', decision.message)

    def test_the_other_customers_owner_cannot_see_or_decide_the_request(self):
        req_id = self.ask(self.author, self.locked_letter()).data['id']
        y = self.api(self.f['Y']['owner'])
        self.assertEqual(y.get(EDIT_REQUESTS).data['results'], [])
        self.assertEqual(y.post(f'{EDIT_REQUESTS}{req_id}/approve/', {}, format='json').status_code, 404)


class MigrationBackFillTests(LetterEditingBase):
    """The functions the letters migration runs on existing rows, called on the test database."""

    @staticmethod
    def migration():
        # The back-fill moved from 0005 to 0006 on 2026-12-29 (production: PostgreSQL refused the index in 0005).
        return importlib.import_module('apps.letters.migrations.0006_fill_letter_author_and_issued_at')

    def test_the_author_comes_from_the_case_document_then_from_the_practitioner(self):
        generated = self.api(self.staff).post(f'{LETTERS}generate/', self.generate_body(self.x, 'X1'), format='json').data['id']
        via_document = Letter.objects.get(pk=generated)
        via_practitioner = self.make_letter()
        nobody = self.make_letter(subject='No known author')
        Letter.objects.filter(pk__in=[via_document.pk, via_practitioner.pk, nobody.pk]).update(created_by=None)
        Letter.objects.filter(pk=nobody.pk).update(practitioner=None)
        kept = self.make_letter(author=self.owner)

        self.migration().fill_author(django_apps, None)

        self.assertEqual(self.refreshed(via_document).created_by_id, self.staff.id)          # who uploaded its case document
        self.assertEqual(self.refreshed(via_practitioner).created_by_id, self.author.id)      # the practitioner's account
        self.assertIsNone(self.refreshed(nobody).created_by_id)                                # the Owner stands in for it
        self.assertEqual(self.refreshed(kept).created_by_id, self.owner.id)                   # never overwritten
        self.assertTrue(CaseDocument.objects.filter(source_type='LETTER', source_id=via_document.pk).exists())

    def test_the_issue_time_is_the_signing_time_else_the_last_send_time(self):
        signed = self.make_letter(status='FINAL', issued_ago=timedelta(days=3))
        sent = self.sent_letter(issued_ago=timedelta(days=2))
        both = self.sent_letter(issued_ago=timedelta(days=2))
        draft = self.make_letter()
        Letter.objects.filter(pk__in=[signed.pk, sent.pk, both.pk]).update(issued_at=None)
        Letter.objects.filter(pk=both.pk).update(signed_at=self.now - timedelta(days=4))
        fixed = self.sent_letter(issued_ago=timedelta(days=1))

        self.migration().fill_issued_at(django_apps, None)
        self.migration().fill_issued_at(django_apps, None)                    # safe to run twice

        same = lambda a, b: abs((a - b).total_seconds()) < 1
        self.assertTrue(same(self.refreshed(signed).issued_at, self.refreshed(signed).signed_at))
        self.assertTrue(same(self.refreshed(sent).issued_at, self.refreshed(sent).sent_at))
        self.assertTrue(same(self.refreshed(both).issued_at, self.refreshed(both).signed_at))      # signing came first
        self.assertIsNone(self.refreshed(draft).issued_at)
        self.assertTrue(same(self.refreshed(fixed).issued_at, self.now - timedelta(days=1)))        # already set: untouched
