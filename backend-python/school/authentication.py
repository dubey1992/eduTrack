"""Who is calling, established from the bearer token.

This is Sanctum's guard, rewritten. It reads the same `personal_access_tokens`
rows Laravel writes (see school/tokens.py for why that is possible at all), so
a session started on one backend keeps working on the other.

Django's own auth is not involved. `users` is Laravel's table, not
`auth_user`, and bolting Django's user model onto it would mean carrying
permissions, groups and a session framework this API has no use for. What DRF
actually needs from `request.user` is `is_authenticated`, which the User model
answers directly.
"""

from __future__ import annotations

from rest_framework.authentication import BaseAuthentication, get_authorization_header

from . import audit, tenancy, tokens
from .enums import UserRole, UserStatus
from .models import User

# Everything the Family app calls lives under here.
FAMILY_API = "/api/v1/family/"

# Public pages - privacy, terms - which anybody may read, a family included.
PUBLIC_PAGES = "/api/v1/pages/"

# What an agent's session may reach (docs/agents.md): the Agent Portal's own
# API, their own account - signing out, password, sessions, profile - and the
# public pages. `/me` is matched exactly: as a prefix it would also let in
# /meetings and /messages.
AGENT_API = "/api/v1/agent/"
AGENT_ACCOUNT = ("/api/v1/auth/", "/api/v1/profile", PUBLIC_PAGES)
AGENT_ME = "/api/v1/me"


def agent_may_reach(path: str) -> bool:
    return path == AGENT_ME or path.startswith((AGENT_API, *AGENT_ACCOUNT))


class SanctumTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        """Returns (user, token) for a good token, None for no token at all.

        None rather than an exception for a *missing* header: that is what
        tells DRF the request is anonymous, which the permission classes then
        turn into a 401. A *bad* token is also None here, deliberately - the
        client is told "not signed in", and gets no way to tell a token that
        never existed from one that has been revoked.
        """
        header = get_authorization_header(request).split()

        if not header or header[0].lower() != self.keyword.lower().encode():
            return None

        if len(header) != 2:
            return None

        token = tokens.find(header[1].decode(errors="replace"))

        if token is None:
            return None

        # Sanctum's morph. Anything else in this column is a token for some
        # other kind of holder, and is not a user session.
        if token.tokenable_type != tokens.TOKENABLE_TYPE:
            return None

        user = User.objects.filter(pk=token.tokenable_id).select_related("school").first()

        if user is None:
            return None

        # Who holds it decides whether it lapses, so the lookup above comes
        # first: the bus crew's session runs until they sign out
        # (school/tokens.py, lapses).
        #
        # An expired session is gone for good: deleting it here keeps the
        # list of signed-in devices honest without a clean-up job.
        if tokens.has_expired(token, user):
            token.delete()
            return None

        # A deactivated account keeps its tokens - deactivating does not
        # revoke them - so the check belongs here, on every request, not only
        # at login. Otherwise an account switched off this morning stays
        # signed in until its holder happens to sign out.
        if user.status != UserStatus.ACTIVE:
            return None

        # The same for everybody at a school that has been switched off
        # (docs/multi-tenant.md, T4). Switching it off ends the sessions too;
        # this catches anything that slipped past.
        if tenancy.school_is_off(user):
            return None

        # A parent's or student's session reaches the Family app's own API and
        # nothing else - no staff screen, report or list, whatever that view's
        # own checks would say (docs/parent-student-app.md, F0). One rule
        # here, so a staff endpoint added later cannot forget it.
        if UserRole.is_family(user.role) and not request.path.startswith((FAMILY_API, PUBLIC_PAGES)):
            # Imported here: school.errors imports DRF's views, which are still
            # loading when DRF reads this class from its settings.
            from .errors import FamilyAppOnly

            raise FamilyAppOnly()

        # The same fence for an agent: no school screen, list or report, and
        # nothing of the Super Admin's, whatever that view's own checks say.
        if UserRole.is_agent(user.role) and not agent_may_reach(request.path):
            from .errors import AgentPortalOnly

            raise AgentPortalOnly()

        # At a school's own address only that school's accounts - or its
        # branches' - are let in (docs/multi-tenant.md, T2). The token is
        # known to be good here, so the refusal can say where to go.
        tenancy.assert_belongs(user, getattr(request, "tenant", None))

        tokens.touch(token)
        audit.set_actor(user)

        return (user, token)

    def authenticate_header(self, request) -> str:
        """Present so DRF answers 401 rather than 403 for an anonymous call.

        Without an authenticate_header, DRF treats a missing credential as a
        permission failure and returns 403 - and a client that gets 403 does
        not know to send the user back to sign in.
        """
        return self.keyword
