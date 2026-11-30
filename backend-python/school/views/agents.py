"""Agents (docs/agents.md, AG1).

The Super Admin's:
- GET/POST agents, GET/PATCH agents/{id}, POST agents/{id}/status
- GET/PATCH agent-settings
- GET/POST schools/{id}/agent, POST schools/{id}/agent/end (AG2)
- GET agents/{id}/schools, GET agents/{id}/commissions,
  GET agents/{id}/commission-summary (AG2)

The agent's own (an agent's session reaches nothing else -
school/authentication.py):
- GET agent/me
- GET agent/dashboard, agent/schools, agent/schools/{id}, agent/commissions,
  agent/summary (AG3)
- GET agent/reports/{kind}, agents/{id}/reports/{kind}, agent-commission-report (AG4)
- GET/POST agent/payouts, GET agent/payouts/{id}, POST agent/payouts/{id}/cancel;
  GET agent-payouts, GET agent-payouts/{id}, POST agent-payouts/{id}/approve|reject|pay,
  GET agents/dashboard (AG5)
- GET agent/notices, POST agent/notices/read (AG6)
"""

from __future__ import annotations

from django.db.models import Count, F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..agents.assignments import AssignmentService
from ..agents.commission import totals
from ..agents.requests import (
    AgentSettingsRequest,
    AgentStatusRequest,
    AssignAgentRequest,
    EndAssignmentRequest,
    StoreAgentRequest,
    UpdateAgentRequest,
)
from ..agents.resources import agent_resource, agent_settings_resource, assignment_resource, commission_resource
from ..agents.service import AgentService, AgentSettingsService
from ..enums import AgentCommissionStatus, UserRole
from ..models import Agent, AgentCommission, School
from ..fees.requests import raise_if
from ..validation import does_not_exist, selected_is_invalid
from ..pagination import LaravelPagination
from ..policies import authorize
from ..throttling import AgentReportThrottle, PayoutRequestThrottle


def super_admin_only(request) -> None:
    authorize(request.user.role == UserRole.SUPER_ADMIN)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def agents(request) -> Response:
    super_admin_only(request)

    if request.method == "POST":
        form = StoreAgentRequest(data=request.data)
        form.is_valid(raise_exception=True)
        agent = AgentService.create(form.validated_data, request.user)

        return Response(agent_resource(agent), status=status.HTTP_201_CREATED)

    rows = AgentService.listed(request.query_params).annotate(
        held=Count("assignments", filter=Q(assignments__ends_at__isnull=True))
    )
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows, request)

    return paginator.get_paginated_response([agent_resource(agent, schools_count=agent.held) for agent in page])


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def agent(request, agent_id: int) -> Response:
    super_admin_only(request)
    found = get_object_or_404(AgentService.query(), pk=agent_id)

    if request.method == "PATCH":
        form = UpdateAgentRequest(data=request.data, user=found.user)
        form.is_valid(raise_exception=True)
        found = AgentService.update(found, form.validated_data)

    return Response(agent_resource(found))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def agent_status(request, agent_id: int) -> Response:
    super_admin_only(request)
    found = get_object_or_404(Agent, pk=agent_id)

    form = AgentStatusRequest(data=request.data)
    form.is_valid(raise_exception=True)
    found = AgentService.change_status(found, form.validated_data["status"], form.validated_data.get("reason"))

    return Response(agent_resource(found))


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def agent_settings(request) -> Response:
    super_admin_only(request)

    if request.method == "PATCH":
        form = AgentSettingsRequest(data=request.data)
        form.is_valid(raise_exception=True)
        return Response(agent_settings_resource(AgentSettingsService.update(form.validated_data, request.user)))

    return Response(agent_settings_resource(AgentSettingsService.current()))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request) -> Response:
    """The signed-in agent's own record - never anybody else's."""
    authorize(UserRole.is_agent(request.user.role))
    found = get_object_or_404(AgentService.query(), user_id=request.user.id)

    return Response(agent_resource(found, for_agent=True))


# -- schools and their agents (AG2) ------------------------------------------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def school_agent(request, school_id: int) -> Response:
    """The school's agent now, any to come, and every period before."""
    super_admin_only(request)
    school = get_object_or_404(School, pk=school_id)

    if request.method == "POST":
        form = AssignAgentRequest(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        agent = AgentService.query().filter(pk=data["agent_id"]).first()

        if agent is None:
            raise_if({"agent_id": [does_not_exist("agent_id")]})

        AssignmentService.assign(
            school, agent, data.get("commission_rate"), data.get("starts_on"), data.get("reason"), request.user
        )

    return Response({"data": [assignment_resource(period) for period in AssignmentService.history(school.id)]})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def school_agent_end(request, school_id: int) -> Response:
    super_admin_only(request)
    school = get_object_or_404(School, pk=school_id)

    form = EndAssignmentRequest(data=request.data)
    form.is_valid(raise_exception=True)
    AssignmentService.end(school, form.validated_data.get("ends_on"), form.validated_data.get("reason"), request.user)

    return Response({"data": [assignment_resource(period) for period in AssignmentService.history(school.id)]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def agent_schools(request, agent_id: int) -> Response:
    """Every school the agent has had, the open ones first."""
    super_admin_only(request)
    agent = get_object_or_404(Agent, pk=agent_id)
    periods = (
        agent.assignments.select_related(*AssignmentService.WITH)
        .order_by(F("ends_at").desc(nulls_first=True), "-starts_at", "-id")
    )

    return Response({"data": [assignment_resource(period) for period in periods]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def agent_commissions(request, agent_id: int) -> Response:
    """The agent's commission lines, newest first; filtered by status or school."""
    super_admin_only(request)
    agent = get_object_or_404(Agent, pk=agent_id)
    rows = AgentCommission.objects.select_related("school", "payment").filter(agent_id=agent.id)
    wanted = request.query_params.get("status")

    if wanted:
        if wanted not in AgentCommissionStatus.values:
            raise_if({"status": [selected_is_invalid("status")]})
        rows = rows.filter(status=wanted)

    school_id = request.query_params.get("school_id")
    if school_id:
        if not str(school_id).isdigit():
            raise_if({"school_id": [selected_is_invalid("school_id")]})
        rows = rows.filter(school_id=int(school_id))

    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows.order_by("-created_at", "-id"), request)

    return paginator.get_paginated_response([commission_resource(line) for line in page])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def agent_commission_summary(request, agent_id: int) -> Response:
    """Pending, available, requested, paid and earned - per currency."""
    super_admin_only(request)
    agent = get_object_or_404(Agent, pk=agent_id)

    return Response({"by_currency": totals(AgentCommission.objects.filter(agent_id=agent.id))})


# -- the agent's own (AG3) -----------------------------------------------------


def signed_in_agent(request) -> Agent:
    """The agent behind the session - the only one these views ever read."""
    authorize(UserRole.is_agent(request.user.role))

    return get_object_or_404(AgentService.query(), user_id=request.user.id)


def own_schools(agent: Agent) -> list[dict]:
    from ..agents import portal
    from ..agents.resources import own_school_resource

    by_school: dict[int, list] = {}
    schools = {}

    for period in portal.schools_of(agent):
        by_school.setdefault(period.school_id, []).append(period)
        schools[period.school_id] = period.school

    earned = portal.earned_by_school(agent)

    return [own_school_resource(schools[sid], by_school[sid], earned.get(sid, {})) for sid in by_school]


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_dashboard(request) -> Response:
    from ..agents import portal

    agent = signed_in_agent(request)

    return Response(portal.dashboard(agent, portal.filters_from(request.query_params)))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_schools(request) -> Response:
    """Every school the agent has, or had, the current ones first."""
    return Response({"data": own_schools(signed_in_agent(request))})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_school(request, school_id: int) -> Response:
    """One of their schools - 404 for any school that was never theirs."""
    for school in own_schools(signed_in_agent(request)):
        if school["id"] == school_id:
            return Response(school)

    raise NotFound()


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_commissions(request) -> Response:
    from ..agents import portal
    from ..agents.resources import own_line_resource

    agent = signed_in_agent(request)
    rows = portal.lines_of(agent, portal.filters_from(request.query_params)).select_related("school", "payment")
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows.order_by("-created_at", "-id"), request)

    return paginator.get_paginated_response([own_line_resource(line) for line in page])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_summary(request) -> Response:
    """By month (`period=month`, the default) or by year (`period=year`)."""
    from ..agents import portal

    agent = signed_in_agent(request)
    period = request.query_params.get("period") or "month"

    if period not in ("month", "year"):
        raise_if({"period": [selected_is_invalid("period")]})

    return Response({"period": period, "data": portal.summary(agent, portal.filters_from(request.query_params), period)})


# -- reports and statements (AG4) ---------------------------------------------


def report_file(request, kind: str, agent: Agent, owner: str) -> HttpResponse:
    """One agent's report of `kind` as the `format` asked for (PDF unless CSV)."""
    from ..agents import portal, reports

    if kind not in reports.KINDS:
        raise NotFound()

    wanted = request.query_params.get("format") or "pdf"
    if wanted not in reports.FORMATS:
        raise_if({"format": [selected_is_invalid("format")]})

    filters = portal.filters_from(request.query_params)

    if kind == "statement" and wanted == "pdf":
        body = reports.statement_pdf(agent, filters)
        return pdf_file(body, f"commission-statement-{agent.code}.pdf".lower())

    report = reports.build(kind, agent, filters)

    if wanted == "csv":
        return reports.as_csv(report, owner)

    return pdf_file(reports.as_pdf(report, agent, owner), reports.file_name(report, owner, "pdf"))


def pdf_file(body: bytes, name: str) -> HttpResponse:
    reply = HttpResponse(body, content_type="application/pdf")
    reply["Content-Disposition"] = f'attachment; filename="{name}"'
    return reply


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([AgentReportThrottle])
def my_report(request, kind: str) -> HttpResponse:
    """The agent's own report or statement - nobody else's, whatever is asked."""
    agent = signed_in_agent(request)

    return report_file(request, kind, agent, agent.code)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([AgentReportThrottle])
def agent_report(request, agent_id: int, kind: str) -> HttpResponse:
    """Any agent's report or statement, for the Super Admin."""
    super_admin_only(request)
    agent = get_object_or_404(AgentService.query(), pk=agent_id)

    return report_file(request, kind, agent, agent.code)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@throttle_classes([AgentReportThrottle])
def all_agents_report(request) -> HttpResponse:
    """Commission across every agent, one row per agent and currency."""
    from ..agents import portal, reports

    super_admin_only(request)
    wanted = request.query_params.get("format") or "pdf"
    if wanted not in reports.FORMATS:
        raise_if({"format": [selected_is_invalid("format")]})

    report = reports.all_agents(portal.filters_from(request.query_params))

    if wanted == "csv":
        return reports.as_csv(report, "all-agents")

    return pdf_file(reports.as_pdf(report, None, "all-agents"), reports.file_name(report, "all-agents", "pdf"))


# -- payout requests (AG5) -----------------------------------------------------


class PayoutPostThrottle(PayoutRequestThrottle):
    """Counts asking (POST) only; reading the list is free."""

    def allow_request(self, request, view) -> bool:
        return request.method != "POST" or super().allow_request(request, view)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([PayoutPostThrottle])
def my_payouts(request) -> Response:
    """The agent's own requests, newest first, with what they may ask for;
    POST asks for one."""
    from ..agents.payouts import PayoutService, available_by_currency
    from ..agents.requests import PayoutRequestForm
    from ..agents.resources import payout_resource

    agent = signed_in_agent(request)

    if request.method == "POST":
        form = PayoutRequestForm(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        payout = PayoutService.request(agent, data["currency_code"], data["amount"], data.get("remarks"))

        return Response(payout_resource(payout, with_lines=True, for_agent=True), status=status.HTTP_201_CREATED)

    rows = PayoutService.query().filter(agent_id=agent.id).order_by("-created_at", "-id")
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows, request)
    response = paginator.get_paginated_response([payout_resource(p, for_agent=True) for p in page])
    response.data["available"] = available_by_currency(agent.id)
    response.data["minimum"] = str(AgentSettingsService.current().payout_minimum)

    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_payout(request, payout_id: int) -> Response:
    from ..agents.payouts import PayoutService
    from ..agents.resources import payout_resource

    agent = signed_in_agent(request)
    payout = get_object_or_404(PayoutService.query(), pk=payout_id, agent_id=agent.id)

    return Response(payout_resource(payout, with_lines=True, for_agent=True))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def my_payout_cancel(request, payout_id: int) -> Response:
    from ..agents.payouts import PayoutService
    from ..agents.resources import payout_resource

    agent = signed_in_agent(request)
    payout = get_object_or_404(PayoutService.query(), pk=payout_id, agent_id=agent.id)

    return Response(payout_resource(PayoutService.cancel(agent, payout), for_agent=True))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def payouts(request) -> Response:
    """Every payout request, the ones waiting first; filtered by status or agent."""
    from django.db.models import Case, IntegerField, Value, When

    from ..agents.payouts import PayoutService
    from ..agents.resources import payout_resource
    from ..enums import PayoutStatus

    super_admin_only(request)
    rows = PayoutService.query()
    wanted = request.query_params.get("status")

    if wanted:
        if wanted not in PayoutStatus.values:
            raise_if({"status": [selected_is_invalid("status")]})
        rows = rows.filter(status=wanted)

    agent_id = request.query_params.get("agent_id")
    if agent_id:
        if not str(agent_id).isdigit():
            raise_if({"agent_id": [selected_is_invalid("agent_id")]})
        rows = rows.filter(agent_id=int(agent_id))

    rows = rows.annotate(
        waiting=Case(
            When(status=PayoutStatus.REQUESTED, then=Value(0)),
            When(status=PayoutStatus.APPROVED, then=Value(1)),
            default=Value(2),
            output_field=IntegerField(),
        )
    ).order_by("waiting", "-created_at", "-id")
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows, request)
    response = paginator.get_paginated_response([payout_resource(p) for p in page])

    from ..agents.payouts import available as available_now

    for row, payout in zip(response.data["data"], page):
        row["available_now"] = str(available_now(payout.agent_id, payout.currency_code))

    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def payout(request, payout_id: int) -> Response:
    from ..agents.payouts import PayoutService
    from ..agents.resources import payout_resource

    super_admin_only(request)

    return Response(payout_resource(get_object_or_404(PayoutService.query(), pk=payout_id), with_lines=True))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def payout_decide(request, payout_id: int, action: str) -> Response:
    """approve, reject (with a reason) or pay (date, mode, reference)."""
    from ..agents.payouts import PayoutService
    from ..agents.requests import PayPayoutForm, RejectPayoutForm
    from ..agents.resources import payout_resource

    super_admin_only(request)
    found = get_object_or_404(PayoutService.query(), pk=payout_id)

    if action == "approve":
        found = PayoutService.approve(found, request.user)
    elif action == "reject":
        form = RejectPayoutForm(data=request.data)
        form.is_valid(raise_exception=True)
        found = PayoutService.reject(found, form.validated_data["reason"], request.user)
    elif action == "pay":
        form = PayPayoutForm(data=request.data)
        form.is_valid(raise_exception=True)
        found = PayoutService.pay(found, form.validated_data, request.user)
    else:
        raise NotFound()

    return Response(payout_resource(found, with_lines=True))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def agents_dashboard(request) -> Response:
    """The Super Admin's cards: agents, schools, commission, payout requests."""
    from ..agents.payouts import dashboard

    super_admin_only(request)

    return Response(dashboard())


# -- notices (AG6) -------------------------------------------------------------


def notice_resource(notice) -> dict:
    return {
        "id": notice.id,
        "event": notice.event,
        "title": notice.title,
        "body": notice.body,
        "link": notice.link,
        "read": notice.read_at is not None,
        "created_at": notice.created_at.isoformat() if notice.created_at else None,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_notices(request) -> Response:
    """The agent's notices, newest first, with how many are unread."""
    from ..models import AgentNotice

    agent = signed_in_agent(request)
    rows = AgentNotice.objects.filter(agent_id=agent.id).order_by("-created_at", "-id")
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows, request)
    response = paginator.get_paginated_response([notice_resource(notice) for notice in page])
    response.data["unread"] = rows.filter(read_at__isnull=True).count()

    return response


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def my_notices_read(request) -> Response:
    """Marks every unread notice of the agent's read."""
    from django.utils import timezone as tz

    from ..models import AgentNotice

    agent = signed_in_agent(request)
    marked = AgentNotice.objects.filter(agent_id=agent.id, read_at__isnull=True).update(read_at=tz.now())

    return Response({"marked": marked})
