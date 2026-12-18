"""Desk instant print: one card face as a 300-dpi PNG on the chosen stock (O-B4, parity C19).

`GET admin/member-cards/<pk>/print-face?side=front|back&stock=<stock>`. The browser keeps both faces in
memory and prints them with `@page { size: <w>mm <h>mm }`, so printing works with the network down once
the faces are fetched. The card is drawn by the same renderer as downloads (`cards.render`); when the
chosen stock is bigger than the card it is centred on a white page of exactly that size at 300 dpi, and
scaled down when it is smaller. POST records the batch once after the client receives all faces.
Needs `MANAGE_MEMBER_CARDS` and the `membership.card_desk_print` switch.
"""
import io

from django.http import HttpResponse
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.makerspaces.guards import require_feature_locked
from apps.makerspaces.platform import feature_enabled
from apps.tenant_migration.gate_runtime import tenant_write
from apps.accounts.pii_presentation import require_pii_access
from apps.openapi_errors import errors

from .stocks import STOCKS
from .switches import DESK_PRINT

TAGS = ["Card designs"]
DPI = 300


def fit_to_stock(png, stock):
    """Centre the card PNG on a white page of the stock's size at 300 dpi (scaled down if it is bigger)."""
    from PIL import Image
    width_mm, height_mm = STOCKS[stock]
    size = (round(width_mm * DPI / 25.4), round(height_mm * DPI / 25.4))
    card = Image.open(io.BytesIO(png)).convert("RGB")
    if card.width > size[0] or card.height > size[1]:
        ratio = min(size[0] / card.width, size[1] / card.height)
        card = card.resize((max(1, int(card.width * ratio)), max(1, int(card.height * ratio))), Image.LANCZOS)
    page = Image.new("RGB", size, (255, 255, 255))
    page.paste(card, ((size[0] - card.width) // 2, (size[1] - card.height) // 2))
    out = io.BytesIO()
    page.save(out, format="PNG", dpi=(DPI, DPI))
    return out.getvalue(), size


class DeskPrintRecordSerializer(serializers.Serializer):
    operation_id = serializers.UUIDField()
    card_ids = serializers.ListField(child=serializers.IntegerField(min_value=1),
                                     min_length=1, max_length=100)


class DeskPrintConflict(APIException):
    status_code = 409

    def __init__(self):
        super().__init__({"code": "operation_id_reused", "detail": gettext("This print reference belongs to a different batch.")})


class DeskPrintRecordMixin:
    @extend_schema(tags=TAGS, summary="Record a prepared desk print batch",
                   description="After successfully fetching all faces. Repeating the same operation ID for the "
                               "same actor and cards returns 204 without recording another print.",
                   request=DeskPrintRecordSerializer, responses={204: None, **errors(400, 401, 403, 404, 409, 429)})
    def post(self, request, pk):
        data = DeskPrintRecordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        operation = str(data.validated_data["operation_id"])
        ids = set(data.validated_data["card_ids"])
        if pk not in ids or len(ids) != len(data.validated_data["card_ids"]):
            raise ValidationError({"card_ids": gettext("List each card once, including the card in the address.")})

        anchor = self.printable_card(request.user, pk)
        with tenant_write(anchor.makerspace_id):
            require_feature_locked(anchor.makerspace_id, DESK_PRINT)
            cards = [self.printable_card(request.user, card_id) for card_id in sorted(ids)]
            if any(card.makerspace_id != anchor.makerspace_id for card in cards):
                raise NotFound()
            prior = AuditLog.objects.filter(makerspace_id=anchor.makerspace_id, actor_id=request.user.pk,
                                            action=self.print_action, meta__desk_print_operation=operation)
            recorded = set(prior.values_list("target_id", flat=True))
            if recorded and recorded != {str(card_id) for card_id in ids}:
                raise DeskPrintConflict()
            if not recorded:
                # Check revocation against locked rows before writing any member of the batch.
                locked = type(anchor).objects.filter(makerspace_id=anchor.makerspace_id, pk__in=ids)
                cards = list(locked.select_for_update().order_by("pk"))
                if len(cards) != len(ids):
                    raise NotFound()
                if any(not card.is_active for card in cards):
                    raise PermissionDenied(gettext("A revoked card cannot be printed."))
                self.record_batch(request.user, cards, operation)
        return Response(status=204)


class MemberCardPrintFaceView(DeskPrintRecordMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "card_render"

    print_action = "member_card.printed"

    @staticmethod
    def record_batch(actor, cards, operation):
        from apps.makerspaces.member_card_services import record_print

        record_print(actor, cards, desk_print_operation=operation)

    @staticmethod
    def printable_card(actor, pk):
        from apps.accounts import rbac
        from apps.makerspaces.member_card_admin_views_l3 import _card
        from apps.makerspaces.member_unit_scope import require_user_in_scope

        card = _card(actor, pk)
        require_user_in_scope(actor, card.makerspace_id, card.membership.user_id if card.membership_id else None,
                              rbac.Action.MANAGE_MEMBER_CARDS)
        if not feature_enabled(card.makerspace, DESK_PRINT):
            raise NotFound()
        from .holders_member import is_revoked

        if is_revoked(card):
            raise PermissionDenied(gettext("A revoked card cannot be printed."))
        require_pii_access(actor, card.makerspace_id)
        return card

    @extend_schema(tags=TAGS, summary="One member card face for desk printing (PNG, 300 dpi)",
                   description="Read-only. Off unless the space turned on desk printing.",
                   parameters=[OpenApiParameter("side", str, enum=["front", "back"]),
                               OpenApiParameter("stock", str, enum=sorted(STOCKS), required=False,
                                                description="Centre the card on this stock; default: the card's own size.")],
                   request=None, responses={(200, "image/png"): OpenApiTypes.BINARY, **errors(400, 401, 403, 404, 429)})
    def get(self, request, pk):
        from .cards import render

        card = self.printable_card(request.user, pk)
        side, stock = request.query_params.get("side", "front"), request.query_params.get("stock")
        if side not in ("front", "back") or (stock and stock not in STOCKS):
            raise ValidationError({"detail": gettext("Choose the front or back, and a known stock.")})
        data, _type, filename = render("member_card", card, fmt="png", side=side)
        if stock:
            data, _size = fit_to_stock(data, stock)
        response = HttpResponse(data, content_type="image/png")
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response
