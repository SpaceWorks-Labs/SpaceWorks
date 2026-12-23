"""Per-event card settings (approval at event level, #136; the first-aid extras switch,
Q-I5), the first-aid list itself, and the registrant's own ticket download (X49)."""
from django.utils.translation import gettext
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.request_parsing import require_object
from apps.core.lock_order import makerspace_write_boundary
from apps.audit import services as audit
from apps.openapi_errors import errors

from .id_cards_openapi import CardExtrasRowSerializer, EventCardSettingsRequestSerializer, EventCardSettingsSerializer
from . import unit_scope
from .id_cards_views import organiser_event
from .models import EventCardSettings, EventRegistration
from apps.constants import PRIVATE_NO_STORE

TAGS = ["Event ID cards"]


def _approval_required(event):
    from apps.card_designs.models import CardApprovalSetting
    row = CardApprovalSetting.objects.filter(event=event, group="event").first()
    return row.required if row else None


def _approval_inherited(event):
    from apps.card_designs.approval import event_organization_id, inherited
    return inherited(event.makerspace_id, "event", event_organization_id(event.pk))


class EventCardSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="This event's card settings", request=None,
                   responses={200: EventCardSettingsSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        event = organiser_event(request.user, pk)
        row = EventCardSettings.objects.filter(event=event).first()
        return Response({"extras_visible_to_organizers": bool(row and row.extras_visible_to_organizers),
                         "design_approval_required": _approval_required(event),
                         "design_approval_inherited": _approval_inherited(event)})

    @extend_schema(tags=TAGS, summary="Change this event's card settings (event settings authority)",
                   request=EventCardSettingsRequestSerializer, responses={200: EventCardSettingsSerializer, **errors(400, 401, 403, 404)})
    def put(self, request, pk):
        from apps.card_designs.approval import set_level
        from apps.makerspaces.settings_authority import assert_setting_write
        event = organiser_event(request.user, pk)
        extras_error = gettext("Use true or false.")
        body = require_object(request.data, "extras_visible_to_organizers", extras_error)
        extras = body.get("extras_visible_to_organizers")
        has_approval_setting = "design_approval_required" in body
        approval = body.get("design_approval_required")
        if extras is not None and type(extras) is not bool:
            raise ValidationError({"extras_visible_to_organizers": extras_error})
        if approval is not None and type(approval) is not bool:
            raise ValidationError({"design_approval_required": gettext("Use true, false or null (follow the space).")})
        if extras is None and not has_approval_setting:
            return self.get(request, pk)
        with makerspace_write_boundary((event.makerspace_id,), role="write", pii_tenants=()):
            event = organiser_event(request.user, pk)
            if has_approval_setting:
                assert_setting_write(request.user, event.makerspace, "events", "card_designs.approval")
            if extras is not None:
                row, _ = EventCardSettings.objects.get_or_create(event=event)
                if row.extras_visible_to_organizers != extras:
                    row.extras_visible_to_organizers = extras
                    row.save(update_fields=["extras_visible_to_organizers", "updated_at"])
                    audit.record(request.user, "event_card.extras_access_changed", makerspace=event.makerspace,
                                 target=row, meta={"event_id": event.pk, "enabled": extras})
            if has_approval_setting:
                set_level(request.user, event.makerspace, "event", approval, event=event)
        return self.get(request, pk)


class EventCardExtrasView(APIView):
    """Q-I5 exception: organisers read first-aid extras only when this event switched it on."""
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="First-aid extras of this event's card holders (when switched on)", request=None,
                   responses={200: CardExtrasRowSerializer(many=True), **errors(401, 403, 404)})
    def get(self, request, pk):
        from apps.accounts.pii_presentation import require_pii_access
        from apps.card_designs.models import CardHolderExtras
        event = organiser_event(request.user, pk)
        if not EventCardSettings.objects.filter(event=event, extras_visible_to_organizers=True).exists():
            raise NotFound()
        require_pii_access(request.user, event.makerspace_id)
        rows = CardHolderExtras.objects.filter(event_card__event=event, consent_at__isnull=False).select_related(
            "event_card")
        rows = unit_scope.narrow(rows, request.user, event.makerspace_id, "event_card__registration__member_id")
        with makerspace_write_boundary((event.makerspace_id,), role="write", pii_tenants=()):
            audit.record(request.user, "event_card.extras_viewed", makerspace=event.makerspace, target=event,
                         meta={"event_id": event.pk, "count": rows.count()})
        response = Response([{"card_id": row.event_card_id, "name": row.event_card.printed_name,
                              "blood_group": row.blood_group, "emergency_contact_name": row.emergency_contact_name,
                              "emergency_contact_phone": row.emergency_contact_phone} for row in rows])
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class MyTicketView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["My cards"], summary="My ticket for a registration (PDF or PNG)", request=None,
                   parameters=[OpenApiParameter("format", str, enum=["pdf", "png"]),
                               OpenApiParameter("Content-Disposition", str, OpenApiParameter.HEADER, response=[200]),
                               OpenApiParameter("X-Content-Type-Options", str, OpenApiParameter.HEADER, response=[200])],
                   responses={(200, "application/pdf"): OpenApiTypes.BINARY, (200, "image/png"): OpenApiTypes.BINARY,
                              **errors(401, 404, 410)})
    def get(self, request, pk):
        from .id_cards_tickets import render_ticket
        registration = get_object_or_404(EventRegistration.objects.select_related("event__makerspace"), pk=pk,
                                         member=request.user, status__in=("registered", "attended"))
        from .member_ticket_read import owner_ticket_read
        filename, data, content_type = owner_ticket_read(registration, actor=request.user,
            project=lambda live: render_ticket(live, fmt=request.query_params.get("format", "pdf")))
        response = HttpResponse(data, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response
