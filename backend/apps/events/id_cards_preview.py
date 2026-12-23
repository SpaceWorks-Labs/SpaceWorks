"""Batch print preview for an event's active ID cards (the first sheet, before a job)."""
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.card_designs import sheet_preview
from apps.card_designs.serializers_history import SheetPreviewRequestSerializer, SheetPreviewSerializer
from apps.card_designs.views_jobs import job_params
from apps.card_designs.views_sheet_preview import DESCRIPTION
from apps.openapi_errors import errors

from . import unit_scope
from .id_cards_views import organiser_event
from .models import EventIdCard

TAGS = ["Event ID cards"]


def _status_set(rows, status_set, roles):
    """E-B2 ready-made audiences. Cards exist only for confirmed registrations, so `all` is every live card."""
    if status_set == "role" and not roles:
        raise ValidationError({"roles": gettext("Choose at least one role.")})
    if status_set == "attendees_without_crew":
        return rows.filter(registration__is_crew=False)
    if status_set == "crew":
        return rows.filter(registration__is_crew=True)
    if status_set in ("checked_in", "not_checked_in"):
        attended = rows.filter(registration__status="attended")
        return attended if status_set == "checked_in" else rows.exclude(pk__in=attended.values("pk"))
    return rows


def event_card_ids(event, values, *, actor=None):
    """The active cards a bulk job or its preview prints, narrowed by ids, a status set, roles and check-in."""
    rows = EventIdCard.objects.filter(event=event, status="active")
    rows = unit_scope.narrow(rows, actor, event.makerspace_id, "registration__member_id")
    if values.get("status_set"):
        rows = _status_set(rows, values["status_set"], values.get("roles"))
    if "card_ids" in values:
        rows = rows.filter(pk__in=values["card_ids"])
    if values.get("roles"):
        rows = rows.filter(role__in=values["roles"])
    if values.get("checked_in") is not None:
        attended = rows.filter(registration__status="attended")
        rows = attended if values["checked_in"] else rows.exclude(pk__in=attended.values("pk"))
    return list(rows.order_by("pk").values_list("pk", flat=True))


class EventCardSheetPreviewView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "card_render"

    @extend_schema(tags=TAGS, summary="Preview the first print sheet of an event card bulk job",
                   description=DESCRIPTION, request=SheetPreviewRequestSerializer,
                   responses={200: SheetPreviewSerializer, **errors(400, 401, 403, 404, 429)})
    def post(self, request, pk):
        from .id_cards import require_live_output
        event = organiser_event(request.user, pk)
        require_live_output(event)
        data = SheetPreviewRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        return Response(sheet_preview.preview(request.user, event.makerspace, "event_card", event_card_ids(event, values, actor=request.user),
                                              job_params(values),
                                              scope="event"))
