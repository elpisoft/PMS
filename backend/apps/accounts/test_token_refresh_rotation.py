"""
Authentication hardening task B1: a refresh token can be used only once, even when several requests
carrying it arrive at the same moment (apps/accounts/token_refresh.py).

The concurrency tests use TransactionTestCase and real threads. Django gives every thread its own
database connection, so the requests overlap inside PostgreSQL as requests from separate workers do.
Users and tokens are synthetic and exist only in the test database. Token values never go into
assertion messages: test tokens are signed with the configured key.
"""
import itertools
import logging
import threading
import time
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from unittest import mock, skipUnless

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import resolve
from rest_framework.test import APIClient
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, BlacklistMixin, RefreshToken
from rest_framework_simplejwt.utils import aware_utcnow

from apps.accounts.models import User
from apps.accounts.token_refresh import AtomicTokenRefreshSerializer, AtomicTokenRefreshView
from apps.clinics.models import Clinic

REFRESH_URL = '/api/auth/token/refresh/'
ME_URL = '/api/auth/me/'
JTI = api_settings.JTI_CLAIM
IS_POSTGRESQL = connection.vendor == 'postgresql'

# SimpleJWT's own methods, kept before any test patches them.
BLACKLIST = BlacklistMixin.blacklist
CHECK_BLACKLIST = BlacklistMixin.check_blacklist
OUTSTAND = BlacklistMixin.outstand


class SyntheticFailure(Exception):
    """Raised inside a rotation to test the rollback."""


def post_refresh(raw):
    """POST a refresh token to the endpoint. Returns (status code, response body)."""
    response = APIClient().post(REFRESH_URL, {'refresh': raw}, format='json')
    return response.status_code, response.json()


def jti_of(raw):
    """The jti of a token string. The signature is not checked, so a blacklisted token works too."""
    return RefreshToken(raw, verify=False)[JTI]


def run_together(calls, timeout=30):
    """Run each callable in its own thread, all released at once by a barrier. Each thread uses its
    own database connection and closes it at the end. Returns the results in call order."""
    barrier = threading.Barrier(len(calls))
    results, errors = [None] * len(calls), []

    def worker(index, call):
        try:
            barrier.wait(timeout=10)
            results[index] = call()
        except BaseException as exc:  # re-raised in the test thread below
            errors.append(exc)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=worker, args=(index, call), name=f'request-{index}')
        for index, call in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout)
    if any(thread.is_alive() for thread in threads):
        raise AssertionError('a request thread did not finish in time')
    if errors:
        raise errors[0]
    return results


def start_thread(name, call, results):
    """Start one call in a named thread with its own connection; its result (or exception) goes to results[name]."""
    def run():
        try:
            results[name] = call()
        except BaseException as exc:  # inspected by the test thread
            results[name] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=run, name=name)
    thread.start()
    return thread


def wait_until(condition, timeout=10.0, interval=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(interval)
    return False


def backend_pid():
    """PostgreSQL backend id of this thread's connection."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_backend_pid()')
        return cursor.fetchone()[0]


def blocking_pids(pid):
    """Backends that the given PostgreSQL backend is waiting for."""
    if pid is None:
        return []
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_blocking_pids(%s)', [pid])
        return list(cursor.fetchone()[0] or [])


class CheckTrace:
    """Per thread, the outcome of each SimpleJWT blacklist check: 'clear' or 'blacklisted'."""

    def __init__(self, record_pids=False):
        self.outcomes, self.pids = {}, {}
        self.record_pids = record_pids

    def check(self, token):
        name = threading.current_thread().name
        if self.record_pids and name not in self.pids:
            self.pids[name] = backend_pid()  # the connection this request runs on
        outcome = 'error'
        try:
            CHECK_BLACKLIST(token)
            outcome = 'clear'
        except TokenError:
            outcome = 'blacklisted'
            raise
        finally:
            self.outcomes.setdefault(name, []).append(outcome)


@contextmanager
def traced_blacklist_checks(record_pids=False):
    trace = CheckTrace(record_pids)
    with mock.patch.object(BlacklistMixin, 'check_blacklist', lambda token: trace.check(token)):
        yield trace


@contextmanager
def blacklisting_held_until(condition, timeout=10):
    """Hold every request that reaches the blacklisting step until condition() is true."""
    def blacklist(token):
        wait_until(condition, timeout)
        return BLACKLIST(token)

    with mock.patch.object(BlacklistMixin, 'blacklist', blacklist):
        yield


class _Collector(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())
        if record.exc_info:
            self.lines.append(logging.Formatter().formatException(record.exc_info))


@contextmanager
def all_log_records():
    """Collect every record of the root, django, apps and SimpleJWT loggers, down to DEBUG."""
    collector = _Collector()
    loggers = [logging.getLogger(name) for name in ('', 'django', 'apps', 'rest_framework_simplejwt')]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(collector)
        logger.setLevel(logging.DEBUG)
    try:
        yield collector.lines
    finally:
        for logger, level in zip(loggers, levels):
            logger.removeHandler(collector)
            logger.setLevel(level)


class SyntheticUsersMixin:
    """Synthetic users, each in its own clinic, and checks on their token rows."""

    _labels = itertools.count(1)

    def make_user(self):
        label = next(self._labels)
        clinic = Clinic.objects.create(name=f'B1 Synthetic Clinic {label}')
        return User.objects.create_user(
            email=f'b1-user-{label}@example.test', first_name='Synthetic', last_name=f'User {label}',
            role='OWNER', clinic=clinic, clinic_branch=clinic,
        )

    def sign_in(self, user):
        """A refresh token as sign-in issues it. RefreshToken.for_user also records its outstanding row."""
        return str(RefreshToken.for_user(user))

    def token_rows(self, user):
        """(outstanding rows, blacklisted rows, jtis of the live tokens) for a user."""
        outstanding = OutstandingToken.objects.filter(user=user)
        live = set(outstanding.filter(blacklistedtoken__isnull=True).values_list('jti', flat=True))
        return outstanding.count(), BlacklistedToken.objects.filter(token__user=user).count(), live

    def assert_refused(self, status, body, detail=None, code='token_not_valid'):
        self.assertEqual(status, 401)
        self.assertFalse({'access', 'refresh'} & set(body), 'a refused response carried a token')
        if code is not None:
            self.assertEqual(body.get('code'), code)
        if detail is not None:
            self.assertEqual(body.get('detail'), detail)

    def assert_one_rotation(self, user, presented_jti, results):
        """Exactly one request was rotated and the others refused. The user has one live refresh
        token, the one returned to that request, and the presented token is blacklisted once."""
        winners = [body for status, body in results if status == 200]
        self.assertEqual(len(winners), 1, f'{len(winners)} of {len(results)} refreshes succeeded')
        for status, body in results:
            if status != 200:
                self.assert_refused(status, body, detail='Token is blacklisted')
        new_jti = jti_of(winners[0]['refresh'])
        self.assertNotEqual(new_jti, presented_jti)
        self.assertEqual(self.token_rows(user), (2, 1, {new_jti}))
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=presented_jti).exists())
        return winners[0]


class TokenRefreshEndpointTests(SyntheticUsersMixin, TestCase):
    """One request at a time: the endpoint behaves as SimpleJWT's did (tests C and F, normal use)."""

    def setUp(self):
        self.user = self.make_user()

    def test_refresh_route_uses_the_atomic_view_and_serializer(self):
        match = resolve(REFRESH_URL)
        self.assertEqual(match.url_name, 'token_refresh')
        self.assertIs(match.func.view_class, AtomicTokenRefreshView)
        self.assertIs(AtomicTokenRefreshView().get_serializer_class(), AtomicTokenRefreshSerializer)

    def test_rotation_with_blacklisting_is_configured(self):
        # The lock applies when a refresh uses up the token, which is the project's configuration.
        self.assertTrue(api_settings.ROTATE_REFRESH_TOKENS)
        self.assertTrue(api_settings.BLACKLIST_AFTER_ROTATION)

    def test_refresh_rotates_the_token_and_blacklists_the_old_one(self):
        raw = self.sign_in(self.user)
        presented = jti_of(raw)
        status, body = post_refresh(raw)

        self.assertEqual(status, 200)
        self.assertEqual(set(body), {'access', 'refresh'})
        refresh, access = RefreshToken(body['refresh']), AccessToken(body['access'])  # valid, not blacklisted
        self.assertNotEqual(refresh[JTI], presented)
        self.assertEqual(str(refresh[api_settings.USER_ID_CLAIM]), str(self.user.pk))
        self.assertEqual(str(access[api_settings.USER_ID_CLAIM]), str(self.user.pk))
        self.assertEqual(self.token_rows(self.user), (2, 1, {refresh[JTI]}))

        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {body["access"]}')
        me = client.get(ME_URL)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json().get('email'), self.user.email)

        # The session goes on: the new refresh token can itself be used, once.
        self.assertEqual(post_refresh(body['refresh'])[0], 200)

    def test_a_used_refresh_token_is_refused(self):  # test C
        raw = self.sign_in(self.user)
        self.assertEqual(post_refresh(raw)[0], 200)
        rows = self.token_rows(self.user)

        status, body = post_refresh(raw)

        self.assert_refused(status, body, detail='Token is blacklisted')
        self.assertEqual(self.token_rows(self.user), rows)  # nothing issued, nothing written

    def test_invalid_expired_wrong_type_and_signed_out_tokens_are_refused(self):  # test F
        header, payload, signature = self.sign_in(self.user).split('.')
        tampered = '.'.join([header, payload, ('B' if signature[0] == 'A' else 'A') + signature[1:]])
        expired = RefreshToken.for_user(self.user)
        expired.set_exp(from_time=aware_utcnow() - timedelta(days=30))
        signed_out = self.sign_in(self.user)
        RefreshToken(signed_out).blacklist()  # what the logout endpoint does
        cases = [
            ('not a token', 'not-a-token', 'Token is invalid'),
            ('tampered signature', tampered, 'Token is invalid'),
            ('access token sent as a refresh token', str(AccessToken.for_user(self.user)), 'Token has wrong type'),
            ('expired', str(expired), 'Token is expired'),
            ('signed out (blacklisted)', signed_out, 'Token is blacklisted'),
        ]
        for name, raw, detail in cases:
            with self.subTest(name):
                rows = self.token_rows(self.user)
                status, body = post_refresh(raw)
                self.assert_refused(status, body, detail=detail)
                self.assertEqual(self.token_rows(self.user), rows)

    def test_an_inactive_users_token_is_refused_and_not_used_up(self):
        raw = self.sign_in(self.user)
        presented = jti_of(raw)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])

        status, body = post_refresh(raw)

        # DRF's AuthenticationFailed, as before: 401 with a detail and no code field.
        self.assert_refused(status, body, detail='No active account found for the given token.', code=None)
        self.assertEqual(self.token_rows(self.user), (1, 0, {presented}))

    def test_a_request_without_a_token_is_a_validation_error(self):
        response = APIClient().post(REFRESH_URL, {}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('refresh', response.json())

    def test_no_token_appears_in_log_records(self):
        raw = self.sign_in(self.user)
        with all_log_records() as lines:
            status, body = post_refresh(raw)              # rotated
            replay_status, _ = post_refresh(raw)          # refused: already used
            invalid_status, _ = post_refresh('not-a-token')
        self.assertEqual((status, replay_status, invalid_status), (200, 401, 401))
        self.assertTrue(lines, 'the refused requests should have produced log records')
        secrets = [part for token in (raw, body['refresh'], body['access']) for part in token.split('.')[1:]]
        self.assertFalse(
            any(secret in line for line in lines for secret in secrets),
            'a token value appeared in a log record',
        )


@skipUnlessDBFeature('has_select_for_update')
class SimultaneousRefreshTests(SyntheticUsersMixin, TransactionTestCase):
    """Requests carrying the same refresh token at the same moment: exactly one is rotated (tests A,
    B, D, E and G). Each request runs in its own thread, on its own database connection."""

    def race(self, requests, *, overlap=False):
        """Send `requests` simultaneous refreshes of one fresh token and check that one was rotated.
        overlap=True holds the request that reaches the blacklisting step until every request has run
        its first blacklist check, so all of them overlap whatever the thread timing."""
        user = self.make_user()
        raw = self.sign_in(user)
        presented = jti_of(raw)
        with traced_blacklist_checks() as trace:
            hold = blacklisting_held_until(lambda: len(trace.outcomes) >= requests) if overlap else nullcontext()
            with hold:
                results = run_together([lambda: post_refresh(raw)] * requests)
        winner = self.assert_one_rotation(user, presented, results)
        return winner, trace

    @skipUnless(IS_POSTGRESQL, 'PostgreSQL only')
    def test_transactions_run_under_read_committed(self):
        """The re-check under the lock relies on READ COMMITTED: each query sees rows committed before
        it started. It is PostgreSQL's and Django's default; the project sets no isolation level."""
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('SHOW transaction_isolation')
            self.assertEqual(cursor.fetchone()[0], 'read committed')

    def test_two_simultaneous_refreshes_rotate_once(self):  # test A
        winner = None
        for round_number in range(1, 6):
            with self.subTest(round=round_number):
                winner, _ = self.race(2)
        if winner is None:
            self.fail('no round rotated exactly once')
        # The winning pair works: its access token authenticates and its refresh token rotates.
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {winner["access"]}')
        self.assertEqual(client.get(ME_URL).status_code, 200)
        self.assertEqual(post_refresh(winner['refresh'])[0], 200)

    def test_three_five_and_ten_simultaneous_refreshes_rotate_once(self):  # test B
        for requests in (3, 5, 10):
            for round_number in range(1, 4):
                with self.subTest(requests=requests, round=round_number):
                    self.race(requests)

    def test_with_forced_overlap_every_waiting_request_checks_again_under_the_lock(self):
        """All requests pass the first blacklist check before any of them writes. Exactly one is
        rotated anyway: each of the others waited for the lock, checked again under it and found the
        token blacklisted. None relied on its first, stale check."""
        for requests in (2, 5, 10):
            with self.subTest(requests=requests):
                _, trace = self.race(requests, overlap=True)
                outcomes = sorted(tuple(checks) for checks in trace.outcomes.values())
                self.assertEqual(outcomes, [('clear', 'blacklisted')] * (requests - 1) + [('clear', 'clear')])

    @skipUnless(IS_POSTGRESQL, 'uses pg_blocking_pids')
    def test_a_request_that_waited_for_the_lock_checks_the_blacklist_again(self):
        """Step by step: the first request holds the token's row lock in the middle of its rotation.
        The second passes the first blacklist check, then waits in PostgreSQL for the first request's
        lock. When the first commits, the second checks again, finds the token blacklisted and is
        refused."""
        user = self.make_user()
        raw = self.sign_in(user)
        presented = jti_of(raw)
        first_inside, release_first = threading.Event(), threading.Event()

        def blacklist(token):
            if threading.current_thread().name == 'first':
                first_inside.set()                # mid-rotation, holding the row lock
                release_first.wait(timeout=10)
            return BLACKLIST(token)

        results, first, second, waited = {}, None, None, False
        with traced_blacklist_checks(record_pids=True) as trace, \
                mock.patch.object(BlacklistMixin, 'blacklist', blacklist):
            try:
                first = start_thread('first', lambda: post_refresh(raw), results)
                self.assertTrue(first_inside.wait(timeout=10), 'the first request never reached the rotation')
                second = start_thread('second', lambda: post_refresh(raw), results)
                waited = wait_until(
                    lambda: trace.pids.get('first') in blocking_pids(trace.pids.get('second')), timeout=5)
            finally:
                release_first.set()
                for thread in (first, second):
                    if thread:
                        thread.join(30)

        for name in ('first', 'second'):
            if isinstance(results.get(name), BaseException):
                raise results[name]
        self.assertTrue(waited, "the second request did not wait for the first request's lock")
        self.assertEqual(trace.outcomes['first'], ['clear', 'clear'])
        self.assertEqual(trace.outcomes['second'], ['clear', 'blacklisted'])
        self.assertEqual(results['first'][0], 200)
        self.assert_one_rotation(user, presented, [results['first'], results['second']])

    def test_different_users_refresh_at_the_same_time(self):  # test D
        users = [self.make_user() for _ in range(5)]
        tokens = [self.sign_in(user) for user in users]

        results = run_together([lambda raw=raw: post_refresh(raw) for raw in tokens])

        self.assertEqual([status for status, _ in results], [200] * 5)
        for user, (_, body) in zip(users, results):
            self.assertEqual(self.token_rows(user), (2, 1, {jti_of(body['refresh'])}))

    def test_the_lock_covers_one_token_only(self):  # test D
        """While one session's rotation holds its lock, another user and the same user's other
        session (another device) refresh without waiting for it."""
        holder, other = self.make_user(), self.make_user()
        held_raw, same_user_raw, other_raw = self.sign_in(holder), self.sign_in(holder), self.sign_in(other)
        held_jti = jti_of(held_raw)
        holding, release = threading.Event(), threading.Event()

        def blacklist(token):
            if token[JTI] == held_jti:
                holding.set()
                release.wait(timeout=15)
            return BLACKLIST(token)

        results, others, still_held = {}, [], False
        with mock.patch.object(BlacklistMixin, 'blacklist', blacklist):
            held = start_thread('held', lambda: post_refresh(held_raw), results)
            try:
                self.assertTrue(holding.wait(timeout=10), 'the held request never reached the rotation')
                others = run_together([lambda: post_refresh(other_raw), lambda: post_refresh(same_user_raw)], timeout=8)
                still_held = held.is_alive()
            finally:
                release.set()
                held.join(30)

        self.assertTrue(still_held, 'the other refreshes should finish while the first lock is held')
        self.assertEqual([status for status, _ in others], [200, 200])
        self.assertEqual(results['held'][0], 200)
        rows, blacklisted, live = self.token_rows(holder)
        self.assertEqual((rows, blacklisted, len(live)), (4, 2, 2))  # each of the two sessions rotated once

    def test_an_error_during_rotation_rolls_everything_back(self):  # test E
        def after_blacklisting(presented):
            def blacklist(token):
                BLACKLIST(token)
                raise SyntheticFailure('synthetic failure after blacklisting the presented token')
            return mock.patch.object(BlacklistMixin, 'blacklist', blacklist)

        def while_saving_the_new_token(presented):
            def outstand(token):
                if token[JTI] != presented:  # the new, rotated token
                    raise SyntheticFailure('synthetic failure while saving the new token')
                return OUTSTAND(token)
            return mock.patch.object(BlacklistMixin, 'outstand', outstand)

        for failure in (after_blacklisting, while_saving_the_new_token):
            with self.subTest(failure=failure.__name__):
                user = self.make_user()
                raw = self.sign_in(user)
                presented = jti_of(raw)

                with failure(presented), self.assertLogs('django.request', 'ERROR'):
                    with self.assertRaises(SyntheticFailure):
                        post_refresh(raw)

                # Nothing was committed: the token is not blacklisted and no new token was saved.
                self.assertEqual(self.token_rows(user), (1, 0, {presented}))
                # The presented token is still the session's token and rotates normally, once.
                self.assert_one_rotation(user, presented, [post_refresh(raw)])

    def test_replays_of_a_rotated_token_are_all_refused(self):  # test G
        user = self.make_user()
        raw = self.sign_in(user)
        status, body = post_refresh(raw)
        self.assertEqual(status, 200)
        new_jti = jti_of(body['refresh'])

        one_after_another = [post_refresh(raw) for _ in range(5)]
        at_once = run_together([lambda: post_refresh(raw)] * 5)

        for replay_status, replay_body in one_after_another + at_once:
            self.assert_refused(replay_status, replay_body, detail='Token is blacklisted')
        self.assertEqual(self.token_rows(user), (2, 1, {new_jti}))  # no further session was started

    def test_a_token_whose_outstanding_row_is_missing_is_still_used_once(self):
        user = self.make_user()
        raw = self.sign_in(user)
        presented = jti_of(raw)
        OutstandingToken.objects.filter(jti=presented).delete()

        with traced_blacklist_checks() as trace, blacklisting_held_until(lambda: len(trace.outcomes) >= 5):
            results = run_together([lambda: post_refresh(raw)] * 5)

        self.assert_one_rotation(user, presented, results)
