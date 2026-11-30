"""Agents (docs/agents.md, AG1).

The Super Admin's:
- GET/POST agents, GET/PATCH agents/{id}, POST agents/{id}/status
- GET/PATCH agent-settings

The agent's own (an agent's session reaches nothing else -
school/authentication.py):
- GET agent/me
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..agents.requests import AgentSettingsRequest, AgentStatusRequest, StoreAgentRequest, UpdateAgentRequest
from ..agents.resources import agent_resource, agent_settings_resource
from ..agents.service import AgentService, AgentSettingsService
from ..enums import UserRole
from ..models import Agent
from ..pagination import LaravelPagination
from ..policies import authorize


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

    rows = AgentService.listed(request.query_params)
    paginator = LaravelPagination()
    page = paginator.paginate_queryset(rows, request)

    return paginator.get_paginated_response([agent_resource(agent) for agent in page])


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
