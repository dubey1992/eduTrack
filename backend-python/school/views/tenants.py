"""The Super Admin's Tenants list (docs/multi-tenant.md, T4).

Thin views: the rules are in school/tenants.py.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .. import tenants
from ..enums import SchoolStatus
from ..models import School
from ..pagination import LaravelPagination
from ..policies import SchoolPolicy, authorize
from ..requests import SwitchTenantRequest
from ..resources import tenant_resource


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def index(request) -> Response:
    authorize(SchoolPolicy.tenants(request.user))

    found = tenants.visible_to({
        "search": request.query_params.get("search"),
        "status": request.query_params.get("status"),
        "category": request.query_params.get("category"),
        "setup": request.query_params.get("setup"),
    })

    paginator = LaravelPagination()
    page = list(paginator.paginate_queryset(found, request))
    numbers = tenants.figures(page)

    return paginator.get_paginated_response([tenant_resource(school, numbers[school.id]) for school in page])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def deactivate(request, school_id: int) -> Response:
    return _switch(request, school_id, SchoolStatus.INACTIVE)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def activate(request, school_id: int) -> Response:
    return _switch(request, school_id, SchoolStatus.ACTIVE)


def _switch(request, school_id: int, status_value: str) -> Response:
    authorize(SchoolPolicy.tenants(request.user))

    form = SwitchTenantRequest(data=request.data)
    form.is_valid(raise_exception=True)

    school = get_object_or_404(School, pk=school_id)
    result = tenants.switch(school, status_value, form.validated_data.get("reason"))

    turned = "back on" if status_value == SchoolStatus.ACTIVE else "off"
    message = f"{school.name} is switched {turned}."
    if result["schools"] > 1:
        message = f"{school.name} and its {result['schools'] - 1} branch(es) are switched {turned}."

    return Response({"message": message, **result})
