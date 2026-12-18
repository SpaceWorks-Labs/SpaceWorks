"""Staff contributor queues: ``?state=`` and ``?role=`` filters, per-state counts and the applicant's name.

Counts are taken over the event's role rows matching ``?role=`` (before the state filter), so each
queue tab shows its size from the same request. Staff (``manage_team``) already read every row;
the name is added on this staff list only, as on shift signups (EV-30), never on owner projections.
"""
from django.db.models import Count
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers

from .errors import ProgrammeError
from .models_roles import ROLES
from .projections import role

ROLE_STATES = ("draft", "proposed", "applied", "approved", "declined", "withdrawn", "revoked", "completed")
ROLE_KINDS = tuple(key for key, _label in ROLES)
PARAMETERS = [
    OpenApiParameter("state", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
        description="Comma-separated role states to list: " + " | ".join(ROLE_STATES) + ". Omit for every state."),
    OpenApiParameter("role", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
        description="Comma-separated roles to list: " + " | ".join(ROLE_KINDS) + ". Omit for every role."),
]


def _values(request, name, allowed):
    raw = request.query_params.get(name, "")
    values = tuple(dict.fromkeys(value.strip() for value in raw.split(",") if value.strip()))
    unknown = [value for value in values if value not in allowed]
    if unknown:
        raise ProgrammeError("invalid_filter", gettext("Choose a known filter value."), status=400, fields={name: unknown})
    return values


def filtered(request, rows):
    """Return ``(rows filtered by ?role= and ?state=, state_counts after the role filter only)``."""
    roles, states = _values(request, "role", ROLE_KINDS), _values(request, "state", ROLE_STATES)
    if roles:
        rows = rows.filter(role__in=roles)
    counts = dict.fromkeys(ROLE_STATES, 0)
    counts.update(rows.order_by().values_list("state").annotate(total=Count("pk")))
    return (rows.filter(state__in=states) if states else rows), counts


def staff_role(row):
    return {**role(row), "member_id": row.member_id, "member_name": row.member.display_name or row.member.username}


def page_schema(item):
    return inline_serializer(name="AdminEventRolesPage", fields={"count": serializers.IntegerField(),
        "next": serializers.URLField(allow_null=True), "previous": serializers.URLField(allow_null=True),
        "results": item(many=True), "state_counts": serializers.DictField(child=serializers.IntegerField())})
