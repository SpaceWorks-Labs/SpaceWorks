"""The space's editable brand kit (CARD-STUDIO-CANVA lane L4): fonts and saved colours, plus the logo's colours.

Reached by space id, like the template routes, and open to anyone who may manage member cards, ID programmes or events
in the space (`template_access.space_for`: 404 outside the space, 403 for local staff without any of the three actions).
READING is also open to anyone who may edit a card design in the space, event organisers included (decision 965,
`template_access.space_for_read`); PUT stays with space staff (decision 964).
The logo itself is NOT handled here: the logo maker and the crop dialog send their PNG through the existing
`PUT /admin/makerspace/<id>/logo` route, which keeps its own guard, validation and audit.
"""
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.makerspaces.member_unit_scope import require_space_wide_any
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import assert_write_allowed

from . import brand_kit
from .serializers_brand_kit import CardBrandKitEditableSerializer, CardBrandKitUpdateSerializer
from .template_access import ACTIONS, space_for, space_for_read

TAGS = ["Card brand kit"]


class SpaceCardBrandKitView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="The space's saved fonts and colours, and the colours drawn from its logo",
                   description="`revision` is 0 until the first save. `logo_colours` is computed from the space logo "
                               "(at most 6, with WCAG AA hints) and is empty without a logo or when it cannot be read.",
                   request=None, responses={200: CardBrandKitEditableSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = space_for_read(request.user, makerspace_id)
        return Response(CardBrandKitEditableSerializer(brand_kit.editable(space)).data)

    @extend_schema(tags=TAGS, summary="Save the space's brand fonts and colours (optimistic concurrency)",
                   description="Send `expected_revision` with any of `heading_font`, `body_font` (blank clears) and "
                               "`saved_colours` (up to 12, `#RRGGBB`). 409 when the kit changed since you read it. "
                               "Audited as `card_brand_kit.updated` with the keys that changed. "
                               "Staff limited to one unit get 403 `unit_scope_forbids`.",
                   request=CardBrandKitUpdateSerializer,
                   responses={200: CardBrandKitEditableSerializer, **errors(400, 401, 403, 404, 409, 423)})
    def put(self, request, makerspace_id):
        try:
            space = space_for(request.user, makerspace_id)
        except NotFound:
            space_for_read(request.user, makerspace_id)  # still NotFound for an outsider
            raise PermissionDenied() from None  # a reader (an event organiser) may look but not save (decision 964/965)
        require_space_wide_any(request.user, space.pk, ACTIONS)  # decision 2304
        assert_write_allowed(space.pk)
        data = CardBrandKitUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        brand_kit.update(request.user, space, data.validated_data)
        return Response(CardBrandKitEditableSerializer(brand_kit.editable(space)).data)
