"""Staff application queues: a validated ``?state=`` filter and per-state counts.

Counts are taken over the rows the caller may already see (a reviewer's assigned subjects, or
every submitted application for event authority), BEFORE the state filter, so each queue tab can
show its size without a second request and without widening what the caller can read.
"""
from django.db.models import Count
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers

from .admission_errors import fail

# Every application state a submitted application can hold; drafts never reach staff.
QUEUE_STATES = ("submitted", "offered", "waitlisted", "confirmed", "rejected", "declined", "expired", "withdrawn")

STATE_PARAMETER = OpenApiParameter(
    "state", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
    description="Comma-separated application states to list: " + " | ".join(QUEUE_STATES) + ". Omit for every state.")


def requested_states(request):
    raw = request.query_params.get("state", "")
    states = tuple(dict.fromkeys(value.strip() for value in raw.split(",") if value.strip()))
    unknown = [value for value in states if value not in QUEUE_STATES]
    if unknown:
        fail("invalid_filter", gettext("Choose a known application state."), status=400, fields={"state": unknown})
    return states


def queue_page_schema(item):
    return inline_serializer(name="ProgrammeApplicationPage", fields={
        "count": serializers.IntegerField(), "next": serializers.CharField(allow_null=True),
        "previous": serializers.CharField(allow_null=True), "results": item(many=True),
        "state_counts": serializers.DictField(child=serializers.IntegerField())})


def state_counts(rows):
    counts = dict.fromkeys(QUEUE_STATES, 0)
    counts.update(rows.order_by().values_list("state").annotate(total=Count("pk")))
    return counts

