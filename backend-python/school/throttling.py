"""Rate limits, where a limit is the only thing between an endpoint and a script.

Ported from the `login` limiter in Laravel's RateServiceProvider. It is two
limits, not one, and both matter:

 - **5 a minute per account and address**, which is what stops one attacker
   guessing one person's password.
 - **30 a minute per address**, which is looser on purpose. A whole school
   office behind one NAT address signing in on a Monday morning is not an
   attack, and a single per-IP limit tight enough to stop guessing would lock
   out the office.

Both answer the standard envelope with `TOO_MANY_REQUESTS` (see errors.py), so
the client can tell "slow down" from "wrong password" and say so.
"""

from __future__ import annotations

from rest_framework.throttling import SimpleRateThrottle


class LoginThrottle(SimpleRateThrottle):
    """One attacker guessing one account, as opposed to one office."""

    scope = "login"
    rate = "5/min"

    def get_cache_key(self, request, view) -> str:
        email = str(request.data.get("email", "")).strip().lower()

        return self.cache_format % {
            "scope": self.scope,
            "ident": f"{email}|{self.get_ident(request)}",
        }


class LoginAddressThrottle(SimpleRateThrottle):
    """One office, as opposed to one attacker."""

    scope = "login-address"
    rate = "30/min"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class DemoRequestThrottle(SimpleRateThrottle):
    """The marketing page's demo form: a public write, limited like the early
    access form and counted apart from it."""

    scope = "demo-request"
    rate = "5/min"

    def get_cache_key(self, request, view) -> str | None:
        if request.method != "POST":
            return None

        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class EarlyAccessThrottle(SimpleRateThrottle):
    """The marketing page's signup form: a public write with no account behind
    it. Five a minute is more than any school needs and less than any bot
    wants. The panel's reads share the address but not the limit."""

    scope = "early-access"
    rate = "5/min"

    def get_cache_key(self, request, view) -> str | None:
        if request.method != "POST":
            return None

        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class MarketingContentThrottle(SimpleRateThrottle):
    """The homepage's words, read by anybody who opens the page.

    Generous rather than tight: this is a public page and a classroom of
    thirty behind one school address opening it at once is ordinary
    traffic, not an attack. The limit is here so a script cannot make the
    endpoint a cheap way to hammer the database - which the cache in front
    of it already makes unlikely (docs/marketing-content.md).
    """

    scope = "marketing-content"
    rate = "120/min"

    def get_cache_key(self, request, view) -> str | None:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class SitePageThrottle(SimpleRateThrottle):
    """The website's own pages - About Us, the privacy policy - read by
    anybody. The same reasoning as the homepage's words: generous for a
    classroom behind one address, there to stop a script, with the cache in
    front doing most of the work (docs/site-pages.md)."""

    scope = "site-page"
    rate = "120/min"

    def get_cache_key(self, request, view) -> str | None:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class PasswordResetThrottle(SimpleRateThrottle):
    """Tighter than signing in: each attempt can send a real email, so this is
    also a way to fill somebody's inbox."""

    scope = "password-reset"
    rate = "3/min"

    def get_cache_key(self, request, view) -> str:
        email = str(request.data.get("email", "")).strip().lower()

        return self.cache_format % {"scope": self.scope, "ident": f"{email}|{self.get_ident(request)}"}


class PasswordResetAddressThrottle(SimpleRateThrottle):
    scope = "password-reset-address"
    rate = "10/min"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class AttendantThrottle(SimpleRateThrottle):
    """One phone number being guessed at, as opposed to one office. The
    passcode's own lock (five wrong, then an administrator) is the real
    guard; this stops a script hammering the lock into place."""

    scope = "attendant-login"
    rate = "5/min"

    def get_cache_key(self, request, view) -> str:
        from .attendants import login_mobile

        mobile = login_mobile(str(request.data.get("mobile", ""))) or ""

        return self.cache_format % {"scope": self.scope, "ident": f"{mobile}|{self.get_ident(request)}"}


class AttendantAddressThrottle(SimpleRateThrottle):
    """A depot where every attendant signs in at once, as opposed to one
    attacker."""

    scope = "attendant-login-address"
    rate = "30/min"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class FamilyThrottle(AttendantThrottle):
    """One parent's number being guessed at (docs/parent-student-app.md). The
    passcode's own 15-minute lock is the real guard; this stops a script
    hammering it."""

    scope = "family-login"


class FamilyAddressThrottle(AttendantAddressThrottle):
    """A school gate on one network at pick-up time, as opposed to one
    attacker."""

    scope = "family-login-address"
    rate = "60/min"


class MapsLookupThrottle(SimpleRateThrottle):
    """Every call here costs money (docs/maps.md).

    Per user rather than per address, because the thing being limited is a
    search box somebody is holding a key down in, not an attacker. Generous
    enough that placing a dozen stops in a sitting never hits it: the cache
    means only a query nobody has typed today reaches Google at all.
    """

    scope = "maps-lookup"
    rate = "60/min"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk or self.get_ident(request)}


class DevicePushThrottle(SimpleRateThrottle):
    """The fingerprint readers' own endpoint (docs/biometric.md, B4).

    Per serial rather than per address: a school's devices sit behind one
    NAT address, and a limit tight enough to matter per address would throttle
    the school rather than the problem. A serial is the only thing a device
    says about itself, so it is also the only thing worth counting.

    Sixty a minute is far more than the firmware's own polling interval and
    far less than a leaked serial is worth to anybody. A device with no
    serial at all is not counted here - it is refused before it gets this
    far, and counting it would let one bad request spend a real device's
    allowance.
    """

    scope = "device-push"
    rate = "60/min"

    def get_cache_key(self, request, view) -> str | None:
        serial = (request.GET.get("SN") or request.GET.get("sn") or "").strip()

        if not serial:
            return None

        return self.cache_format % {"scope": self.scope, "ident": serial[:64]}


class PerAccountThrottle(SimpleRateThrottle):
    """Counted per signed-in account. For actions only a signed-in person can
    take, where the address says nothing and the account says everything."""

    def get_cache_key(self, request, view) -> str | None:
        if not request.user or not request.user.is_authenticated:
            return None

        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class CurrentPasswordThrottle(PerAccountThrottle):
    """Anything that asks for the current password while already signed in:
    changing the password, changing the email.

    Without it, somebody holding a stolen session could guess the password
    as fast as they liked, then change it - and changing it signs every
    other device out, so a borrowed session became the account for good.
    Per account, not per address: the attacker already has the session.
    """

    scope = "current-password"
    rate = "5/min"


class TestMessageThrottle(PerAccountThrottle):
    """Sending a test SMS, WhatsApp message or email. Each one goes to
    whatever number or address was typed in, on the school's own paid
    account, so an hourly ceiling is what stands between a compromised admin
    login and a spam run billed to the school."""

    scope = "test-message"
    rate = "10/hour"


class SendDocumentThrottle(PerAccountThrottle):
    """Emailing a progress report or a payslip. Generous - an accountant may
    send a whole staff's payslips one by one - but not unlimited."""

    scope = "send-document"
    rate = "120/hour"


class OfflineSnapshotThrottle(PerAccountThrottle):
    """The offline copy (docs/offline-web.md, O2): a whole school's students
    and fee dues in one answer. A trusted computer asks at sign-in and every
    half hour; anything much faster is a script copying the school's records,
    not an office keeping its copy fresh."""

    scope = "offline-snapshot"
    rate = "12/hour"


class AgentReportThrottle(PerAccountThrottle):
    """An agent's (or the Super Admin's) commission reports and statements
    (docs/agents.md, AG7). Each PDF is built on the server; generous for a
    person downloading what they need, not for a script pulling them in a
    loop."""

    scope = "agent-report"
    rate = "60/hour"


class PayoutRequestThrottle(PerAccountThrottle):
    """An agent asking to be paid. The balance check already stops a request
    for money that is not there; this stops a stuck button or a script
    filling the Super Admin's queue and inbox."""

    scope = "payout-request"
    rate = "20/hour"


class SignupThrottle(SimpleRateThrottle):
    """The website's sign-up form (docs/multi-tenant.md): a public write that
    sends an email. Five a minute from one address."""

    scope = "signup"
    rate = "5/min"

    def get_cache_key(self, request, view) -> str | None:
        if request.method != "POST":
            return None

        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class SignupHourlyThrottle(SignupThrottle):
    """And twenty an hour, so a slow script cannot fill a mailbox either."""

    scope = "signup-hour"
    rate = "20/hour"


class SignupLinkThrottle(SimpleRateThrottle):
    """Opening and using the emailed link: the token is long enough that
    guessing is hopeless, and this keeps it so."""

    scope = "signup-link"
    rate = "20/min"

    def get_cache_key(self, request, view) -> str | None:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}

