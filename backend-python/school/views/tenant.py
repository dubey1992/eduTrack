"""Which school this address is (docs/multi-tenant.md, T2).

Public: the sign-in page at a school's address asks it, to say whose sign-in
it is before anybody has signed in. A school's name on its own address is
no secret; nothing else about the school is given here.

No authentication at all, not even an optional one: a token from another
school would otherwise turn this question into a refusal.
"""

from __future__ import annotations

from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .. import subdomains


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def current(request) -> Response:
    # An address no school has never gets here: TenantMiddleware answers 404.
    school = getattr(request, "tenant", None)

    if school is None:
        return Response({"school": None})

    return Response({
        "school": {
            "name": school.name,
            "subdomain": school.subdomain,
            "portal_url": subdomains.portal_url(school.subdomain),
        }
    })
