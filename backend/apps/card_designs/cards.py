"""Render one holder's card: the published design + a frozen snapshot of its values.

Single cards render in the request (one card is not heavy, SPEC §6); every bulk
output is a CardJob. Sensitive extras render only where the design places them and
only for a holder who opted in (Q-I5); nothing else ever reads them.
"""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from .holders import spec_for
from .layout import normalize_document
from .models import CardDesignAsset, CardHolderExtras
from .rendering import RenderContext, render_pdf, render_png
from .render_memo import memoized
from .storage import read_optional
from apps.card_designs.constants import CARD_ANSWER_FIELD_PREFIX, CARD_FACE_SIDES

FORMATS = ("pdf", "png")


def assets_for(makerspace_id, document):
    from .layout import asset_ids
    ids = tuple(sorted(asset_ids(document)))
    if not ids:
        return {}, {}
    return memoized("assets", (makerspace_id, ids), lambda: _read_assets(makerspace_id, ids))


def _read_assets(makerspace_id, ids):
    rows = CardDesignAsset.objects.filter(makerspace_id=makerspace_id, asset_id__in=ids, ready=True)
    data, colours = {}, {}
    for row in rows:
        key = str(row.asset_id)
        data[key] = memoized("asset_bytes", row.object_key, lambda: read_optional(row.object_key))
        colours[key] = row.mean_colour or "#808080"
    return data, colours


def extras_values(kind, card):
    row = (card._render_extras if hasattr(card, "_render_extras")
           else CardHolderExtras.objects.filter(**{kind: card}, consent_at__isnull=False).first())
    if row is None:
        return {}, False
    contact = " · ".join(part for part in (row.emergency_contact_name, row.emergency_contact_phone) if part)
    return {"blood_group": row.blood_group, "emergency_contact": contact}, True


def context_for(kind, card, document, *, artwork_space_id=None, preview=False, preview_label=""):
    spec = spec_for(kind)
    values = dict(spec.snapshot(card))
    extras, opted_in = extras_values(kind, card)
    values.update(extras)
    from . import tokens
    token = tokens.live(kind, card)
    assets, colours = assets_for(artwork_space_id if artwork_space_id is not None else card.makerspace_id, document)
    cutout, use_cutout = cutout_for(kind, card, document)
    return RenderContext(values=values, allow_sensitive=opted_in, desk_qr=spec.desk_payload(card),
                         photo_cutout=cutout, use_cutout=use_cutout,
                         checkin_qr=spec.checkin_payload(card),
                         verify_qr=tokens.url(token.token) if token else None, photo=spec.photo_bytes(card),
                         logos=spec.logos(card), assets=assets, asset_colours=colours, preview=preview,
                         preview_label=preview_label)


def cutout_flags(kind, card):
    """{"available", "use_cutout"} for the designer's "Preview as" list: is a ready cut-out of the holder's CURRENT photo
    on file, and did the holder (or staff) choose it. One small query; no bytes are read."""
    from . import cutouts
    own = cutouts.owner(kind, card)
    if own is None or not cutouts.cutout_on(card.makerspace, own[0]):  # switch off: every output prints the original
        return {"available": False, "use_cutout": False}
    row = cutouts.row_for(*own)
    ready = bool(row and row.state == "done" and row.source_key == (getattr(own[1], "photo_object_key", "") or ""))
    return {"available": ready, "use_cutout": bool(ready and row.use_cutout)}


def cutout_for(kind, card, document):
    """(cut-out PNG bytes, holder chose it) when a photo layer asks for one; the bytes never leave the server.
    Resolution is the BG-ERASER lane's `cutouts` module: a ready cut-out of the card's CURRENT photo only."""
    from .layout import sides
    wanted = any(layer["kind"] == "photo" and layer.get("variant", "original") != "original"
                 for side in sides(document) for layer in document[side]["layers"])
    if not wanted:
        return None, False
    from . import cutouts
    data = cutouts.photo_variant_bytes(kind, card, "cutout")
    own = cutouts.owner(kind, card)
    row = cutouts.row_for(*own) if own and data else None
    return data, bool(row and row.use_cutout)


def document_with_artwork_scope(kind, card):
    document, design = spec_for(kind).design(card)
    normalized = memoized("normalized_document", id(document), lambda: (document, normalize_document(
        document, check_contrast=False)))[1]
    return normalized, design.makerspace_id if design is not None else card.makerspace_id


def document_for(kind, card):
    return document_with_artwork_scope(kind, card)[0]


def render(kind, card, *, fmt="pdf", side="front", preview_label="", bleed_mm=0.0, crop_marks=False):
    """-> (bytes, content type, filename). `bleed_mm`/`crop_marks` give the print-ready variant (print_export)."""
    if fmt not in FORMATS or side not in CARD_FACE_SIDES:
        raise ValidationError({"format": gettext("Choose pdf or png, and the front or back.")})
    document, artwork_space_id = document_with_artwork_scope(kind, card)
    context = context_for(kind, card, document, artwork_space_id=artwork_space_id,
                          preview=bool(preview_label), preview_label=preview_label)
    name = spec_for(kind).filename(card)
    if bleed_mm or crop_marks:
        from .print_export import render_print_pdf, render_print_png
        if fmt == "png":
            return render_print_png(document, context, side=side, bleed_mm=bleed_mm), "image/png", f"{name}-{side}-print.png"
        return (render_print_pdf(document, context, bleed_mm=bleed_mm, crop_marks=crop_marks, title=name),
                "application/pdf", f"{name}-print.pdf")
    if fmt == "png":
        return render_png(document, context, side=side), "image/png", f"{name}-{side}.png"
    return render_pdf(document, context, title=name), "application/pdf", f"{name}.pdf"


def sample_context(makerspace, document, *, long=False):
    """Designer previews: sample people, placeholder QR codes, the real space branding."""
    from .data_fields import SAMPLE_LONG, SAMPLE_SHORT
    from .images import read_public_image
    assets, colours = assets_for(makerspace.pk, document)
    values = dict(SAMPLE_LONG if long else SAMPLE_SHORT)
    values["space"] = (makerspace.branding_config or {}).get("display_name") or makerspace.name
    from .layout import sides
    for side in sides(document):  # E-B1: an event answer previews as a sample answer
        for layer in document[side]["layers"]:
            if layer.get("field", "").startswith(CARD_ANSWER_FIELD_PREFIX):
                values.setdefault(layer["field"], "Sample answer")
    from .studio_samples import silhouette_png, wants_cutout
    return RenderContext(values=values, allow_sensitive=True, preview=True, preview_label="PREVIEW",
                         photo_cutout=silhouette_png() if wants_cutout(document) else None, use_cutout=True,
                         logos={"space": read_public_image(makerspace.logo_key)}, assets=assets,
                         asset_colours=colours)
