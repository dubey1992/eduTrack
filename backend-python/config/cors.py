"""Which origins the browser may call the API from.

One `.env` configures both stacks, so Laravel's `CORS_ALLOWED_ORIGINS` and
Django's own `DJANGO_CORS_ORIGINS` have to agree - and on the first live
deployment they did not, because only the Laravel key was set and Django
quietly kept its development default. The portal's first sign-in was
CORS-blocked by a file that looked configured.

So Django reads its own key first, and otherwise Laravel's - unless that is
Laravel's `*`, which django-cors-headers refuses as an origin and which a
live server must never mean anyway. Then, and only then, the development
default.
"""

import re

DEVELOPMENT = "http://127.0.0.1:5000,http://localhost:5000"


def allowed_origins(environ) -> list[str]:
    for key in ("DJANGO_CORS_ORIGINS", "CORS_ALLOWED_ORIGINS"):
        raw = (environ.get(key) or "").strip()
        if raw and raw != "*":
            return [origin.strip() for origin in raw.split(",") if origin.strip()]

    return DEVELOPMENT.split(",")


def tenant_origin_patterns(base_domain: str, debug: bool) -> list[str]:
    """Every school's own address (docs/multi-tenant.md, T2): HTTPS on one
    label under the base domain. While developing, `http://abc.localhost:5000`
    too - browsers send *.localhost to this machine, which is how a school's
    address is tried out without DNS."""
    label = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    patterns = [rf"^https://{label}\.{re.escape(base_domain)}$"]

    if debug:
        patterns.append(rf"^http://{label}\.localhost(?::\d+)?$")

    return patterns
