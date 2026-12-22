"""Website sign-up (docs/multi-tenant.md, "Website sign-up").

The form and the emailed link are public and throttled; reviewing is the
Super Admin's. Thin views: the rules are in school/signups.py.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .. import audit, signups
from ..models import SchoolSignup
from ..pagination import LaravelPagination
from ..policies import SchoolPolicy, authorize
from ..requests import RejectSignupRequest, StoreSignupRequest, VerifySignupRequest
from ..resources import signup_resource
from ..throttling import SignupHourlyThrottle, SignupLinkThrottle, SignupThrottle

SENT = (
    "We have sent a link to confirm your address and choose a password. "
    "It works for 24 hours."
)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SignupThrottle, SignupHourlyThrottle])
def store(request) -> Response:
    form = StoreSignupRequest(data=request.data)
    form.is_valid(raise_exception=True)

    signups.record(form.validated_data, ip=audit.ip_of(request))

    # The same answer whatever happened, so the form says nothing about which
    # addresses already have accounts.
    return Response({"message": SENT}, status=status.HTTP_202_ACCEPTED)


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SignupLinkThrottle])
def verify(request) -> Response:
    if request.method == "GET":
        signup = signups.by_token(request.query_params.get("token"))
        return Response({"school_name": signup.school_name, "first_name": signup.first_name, "email": signup.email})

    form = VerifySignupRequest(data=request.data)
    form.is_valid(raise_exception=True)

    signup = signups.verify(form.validated_data["token"], form.validated_data["password"])

    return Response({
        "school_name": signup.school_name,
        "message": "Your email is confirmed. We will email you as soon as your school is switched on.",
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def index(request) -> Response:
    authorize(SchoolPolicy.review_signups(request.user))

    found = signups.visible_to({
        "status": request.query_params.get("status"),
        "search": request.query_params.get("search"),
    })
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(found, request)

    return paginator.get_paginated_response([signup_resource(row) for row in page])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detail(request, signup_id: int) -> Response:
    authorize(SchoolPolicy.review_signups(request.user))

    return Response(signup_resource(get_object_or_404(SchoolSignup, pk=signup_id)))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def approve(request, signup_id: int) -> Response:
    authorize(SchoolPolicy.review_signups(request.user))

    signup = signups.approve(get_object_or_404(SchoolSignup, pk=signup_id), request.user)

    return Response(signup_resource(signup))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def reject(request, signup_id: int) -> Response:
    authorize(SchoolPolicy.review_signups(request.user))

    form = RejectSignupRequest(data=request.data)
    form.is_valid(raise_exception=True)

    signup = signups.reject(
        get_object_or_404(SchoolSignup, pk=signup_id), request.user, form.validated_data.get("reason")
    )

    return Response(signup_resource(signup))
