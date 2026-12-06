"""
Single-use refresh tokens: atomic refresh-token rotation (authentication hardening, task B1).

SimpleJWT 5.5.1's ``TokenRefreshSerializer.validate()`` checks the blacklist, issues a new token pair
and blacklists the presented refresh token in separate autocommitted queries, with no lock. Requests
that carry the same refresh token at the same moment can all pass the blacklist check, and each one
gets its own new refresh token: parallel sessions, each renewable for the full refresh lifetime.

``AtomicTokenRefreshSerializer`` keeps SimpleJWT's checks, rotation and responses, and runs them in
one transaction that holds a row lock on the presented token's ``OutstandingToken`` row:

1. The token is checked as SimpleJWT checks it (signature, expiry, type, blacklist). A token that
   fails is refused before any lock is taken or anything is written.
2. ``SELECT ... FOR UPDATE`` locks that token's row, found by its unique ``jti``. Requests carrying
   the same token wait here until the transaction holding the lock ends. Requests carrying other
   tokens, including other sessions of the same user, do not wait.
3. SimpleJWT's own ``validate()`` runs under the lock. It decodes the token again and reads the
   blacklist with a new query, so a request that waited sees the entry committed by the request that
   went first and is refused with SimpleJWT's usual 401. The check in step 1 is never trusted for
   this decision.
4. The presented token's blacklist entry and the new token's outstanding entry commit together, and
   the new tokens are returned only after the commit. An error rolls both back, so the presented
   token stays usable and nothing is left half rotated.

Step 3 relies on READ COMMITTED isolation, the PostgreSQL and Django default; the project sets no
isolation level. Under REPEATABLE READ or SERIALIZABLE a request that waited would end in a server
error instead of a 401, but it still could not start a second session, because a token can be
blacklisted only once (``BlacklistedToken.token`` is unique).

No schema change: the lock uses SimpleJWT's existing ``OutstandingToken`` table.
"""
from django.conf import settings
from django.db import transaction
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.views import TokenRefreshView

BLACKLIST_APP = 'rest_framework_simplejwt.token_blacklist'


def refresh_consumes_token():
    """True when a refresh uses up the presented token: rotation with blacklisting (the project's setting)."""
    return bool(
        api_settings.ROTATE_REFRESH_TOKENS
        and api_settings.BLACKLIST_AFTER_ROTATION
        and BLACKLIST_APP in settings.INSTALLED_APPS
    )


def lock_outstanding_token(token):
    """Lock the token's ``OutstandingToken`` row until the current transaction ends."""
    jti = token[api_settings.JTI_CLAIM]
    # of=('self',) keeps the lock on this table even if the query ever joins the nullable user
    # (PostgreSQL refuses FOR UPDATE on the nullable side of an outer join). only('id'): the lock
    # needs no columns, and the row also stores the full token text.
    rows = OutstandingToken.objects.select_for_update(of=('self',)).only('id')
    try:
        rows.get(jti=jti)
    except OutstandingToken.DoesNotExist:
        # Sign-in (RefreshToken.for_user) and rotation always create the row. If it is missing,
        # for example deleted by hand, create it as SimpleJWT's blacklist() would, then lock it.
        # A concurrent request inserting the same jti waits on the unique index until this
        # transaction ends, then finds the row and queues for its lock.
        token.outstand()
        rows.get(jti=jti)


class AtomicTokenRefreshSerializer(TokenRefreshSerializer):
    """SimpleJWT's refresh serializer, safe for simultaneous requests that carry the same token."""

    def validate(self, attrs):
        if not refresh_consumes_token():
            # Without rotation and blacklisting a refresh token is reusable by design.
            return super().validate(attrs)

        token = self.token_class(attrs['refresh'])  # 1. check without a lock; TokenError -> 401
        with transaction.atomic():
            lock_outstanding_token(token)            # 2. wait for any request using this token
            return super().validate(attrs)           # 3-4. re-check, rotate and blacklist under the lock


class AtomicTokenRefreshView(TokenRefreshView):
    """POST /api/auth/token/refresh/. Same request, responses and errors as SimpleJWT's TokenRefreshView."""

    serializer_class = AtomicTokenRefreshSerializer
