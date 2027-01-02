"""The holder's printed-card view (SPEC §8 "Printed card view"): the design drawn in the browser.

`face` returns what the browser needs to draw the published design itself -- the normalised
document, the card's own field values, its photo, logos, design artwork and both QR codes
as inline data -- so the wallet shows the real design front and back as vector layers.
The server PDF/PNG stays the source of truth for printing. Only the holder reads this,
for a live (not revoked) card; the opt-in extras appear only when the holder opted in,
exactly as on the printed card. `fonts` serves the card fonts the design uses, from this
app (never a font CDN).
"""
from django.utils.translation import gettext
import base64

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.openapi_errors import errors
from .serializers_openapi import CardFaceSerializer

from .holder_access import own_card
from apps.constants import PRIVATE_NO_STORE

TAGS = ["My cards"]
SENSITIVE = ("blood_group", "emergency_contact")
MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"RIFF", "image/webp"))


def data_uri(data):
    if not data:
        return None
    mime = next((kind for magic, kind in MAGIC if data.startswith(magic)), None)
    if mime is None or (mime == "image/webp" and data[8:12] != b"WEBP"):
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def qr_uri(payload):
    import segno
    return segno.make(payload, error="m").svg_data_uri(border=4, dark="#000000", light="#FFFFFF") if payload else None


def live_card(user, kind, card_id):
    spec, card = own_card(user, kind, card_id, staff_ok=True)
    if spec.standing(card) == "revoked":
        raise PermissionDenied(gettext("This card was revoked."))
    return spec, card


def face(kind, card):
    from .cards import context_for, document_with_artwork_scope
    from .rendering_extras import barcode_payload, barcode_svg_uri
    document, artwork_space_id = document_with_artwork_scope(kind, card)
    context = context_for(kind, card, document, artwork_space_id=artwork_space_id)
    values = {key: value for key, value in context.values.items()
              if context.allow_sensitive or key not in SENSITIVE}
    return {"document": document, "values": {key: "" if value is None else str(value) for key, value in values.items()},
            "photo": data_uri(context.photo), "photo_cutout": data_uri(context.photo_cutout),
            "use_cutout": context.use_cutout,
            "logos": {name: data_uri(data) for name, data in (context.logos or {}).items()},
            "assets": {key: data_uri(data) for key, data in (context.assets or {}).items()},
            "desk_qr": qr_uri(context.desk_qr), "verify_qr": qr_uri(context.verify_qr),
            "checkin_qr": qr_uri(context.checkin_qr),
            "barcodes": _barcodes(document, context, barcode_payload, barcode_svg_uri)}


def _barcodes(document, context, payload, svg):
    """Code 128 under the bare source key (as before), every other symbology the design uses under "source:symbology"."""
    from .layout import sides
    out = {source: svg(payload({"source": source}, context)) for source in ("number", "desk")}
    for side in sides(document):
        for layer in document[side]["layers"]:
            symbology = layer.get("symbology", "code128") if layer["kind"] == "barcode" else None
            if symbology and symbology != "code128":
                key = f"{layer.get('source', 'number')}:{symbology}"
                out[key] = svg(payload({"source": layer.get("source", "number")}, context), symbology)
    return out


class MyCardFaceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="My card's published design and values, for the printed-card view",
                   request=None, responses={200: CardFaceSerializer, **errors(401, 403, 404)})
    def get(self, request, kind, card_id):
        _spec, card = live_card(request.user, kind, card_id)
        response = Response(face(kind, card))
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class MyCardFontView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, operation_id="member_card_font_file",
                   summary="A card font my card's design uses (served by this app, never Google)", request=None,
                   responses={(200, "font/ttf"): OpenApiTypes.BINARY, **errors(401, 403, 404)})
    def get(self, request, kind, card_id, family_slug, weight):
        from . import font_store, fonts
        from .cards import document_for
        _spec, card = live_card(request.user, kind, card_id)
        document = document_for(kind, card)
        from .layout import sides
        used = {style["font_family"] for side in sides(document) for layer in document[side]["layers"]
                for style in (layer, *(layer.get("spans") or ())) if style.get("font_family")}
        family = fonts.canonical(next((name for name in {*used, *map(fonts.canonical, used)}
                                       if fonts.slug(name) == family_slug), None))
        data = font_store.font_bytes(family, weight) if family else None
        if data is None:
            raise NotFound()
        response = HttpResponse(data, content_type="font/ttf")
        response["Cache-Control"] = "private, max-age=86400"
        return response
