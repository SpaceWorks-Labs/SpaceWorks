"""The space's brand kit for the Card Studio (decision 344(b)): its own colours, the logo slots a design of this kind
can place, and the allow-listed fonts. Read-only and derived; nothing new is stored.

Colours come from the space's theme (`theme_config.primary_color` / `accent_color`, the same values the public page
uses) and are offered only when they are valid `#RGB`/`#RRGGBB` (normalised to `#RRGGBB`), so a swatch can never carry
anything a document would refuse. Logos stay slots (space, organisation, event, symbol): a document never holds a URL.

CARD-STUDIO-CANVA lane L4 adds the editable part: `CardBrandKit` (heading/body fonts, up to 12 saved colours, a
revision for optimistic concurrency) and the colours drawn from the logo (`brand_palette`, computed on read, never
stored). `update` is the only writer; it audits the keys that really changed.
"""
import re

from django.db import IntegrityError, transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit

from . import brand_palette
from .fonts import STUDIO_FONTS, canonical, family_weights
from .models import CardBrandKit

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _hex(value):
    if not isinstance(value, str) or not _HEX.match(value.strip()):
        return None
    value = value.strip()
    if len(value) == 4:
        value = "#" + "".join(ch * 2 for ch in value[1:])
    return value.upper()


def build(design):
    space = design.makerspace
    theme = space.theme_config if isinstance(space.theme_config, dict) else {}
    colours, seen = [], set()
    for key, label in (("primary_color", gettext("Space colour")), ("accent_color", gettext("Space accent"))):
        value = _hex(theme.get(key))
        if value and value not in seen:
            seen.add(value)
            colours.append({"label": label, "hex": value})
    logos = [{"source": "space", "label": gettext("The space's logo")}]
    if design.organization_id or design.domain == "id_programme":
        logos.append({"source": "organisation", "label": gettext("The organisation's logo")})
    if design.event_id or design.domain in ("event_card", "event_ticket"):
        logos.append({"source": "event", "label": gettext("The event's logo")})
    logos.append({"source": "symbol", "label": gettext("Space Works symbol")})
    return {"colours": colours, "logos": logos, "fonts": list(STUDIO_FONTS), **editable(space)}


MAX_SAVED_COLOURS = 12
_FULL_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class BrandKitConflict(ValidationError):
    status_code = 409


def editable(space):
    """The stored part of the kit plus the logo colours: `revision` 0 means nothing was saved yet."""
    from apps.inventory.public_image_storage import public_url
    row = CardBrandKit.objects.filter(makerspace=space).first()
    return {"makerspace_id": space.pk, "makerspace_name": space.name, "logo_url": public_url(space.logo_key) or None,
            "heading_font": row.heading_font if row else "", "body_font": row.body_font if row else "",
            "saved_colours": list(row.saved_colours) if row else [], "revision": row.revision if row else 0,
            "logo_colours": brand_palette.logo_colours(space)}


def clean_font(field, value):
    """A blank clears the font; anything else must be a family the card font library knows (stored canonical)."""
    value = (value or "").strip()
    if not value:
        return ""
    family = canonical(value)
    if family not in STUDIO_FONTS and not family_weights(family):
        raise ValidationError({field: gettext("Choose a font from the card font library.")})
    return family


def clean_colours(values):
    seen, out = set(), []
    for value in values:
        if not isinstance(value, str) or not _FULL_HEX.match(value.strip()):
            raise ValidationError({"saved_colours": gettext("Colours must be written like #1A2B3C.")})
        hex_value = value.strip().upper()
        if hex_value not in seen:
            seen.add(hex_value)
            out.append(hex_value)
    if len(out) > MAX_SAVED_COLOURS:
        raise ValidationError({"saved_colours": gettext("Save at most %(count)s colours.") % {"count": MAX_SAVED_COLOURS}})
    return out


def _conflict():
    return BrandKitConflict({"revision": gettext("Someone else changed the brand kit. Reload to see their changes.")})


@transaction.atomic
def update(actor, space, data):
    """Apply the supplied keys (`expected_revision` plus any of heading_font, body_font, saved_colours).

    409 when `expected_revision` is not the stored one (0 = no row yet, so two first saves cannot both win). Keys whose
    value did not change are neither written nor audited; a no-op returns the current kit without a new revision."""
    changes = {}
    if "heading_font" in data:
        changes["heading_font"] = clean_font("heading_font", data["heading_font"])
    if "body_font" in data:
        changes["body_font"] = clean_font("body_font", data["body_font"])
    if "saved_colours" in data:
        changes["saved_colours"] = clean_colours(data["saved_colours"])
    lock_makerspaces((space.pk,), role="write")
    row = CardBrandKit.objects.select_for_update().filter(makerspace=space).first()
    if (row.revision if row else 0) != data["expected_revision"]:
        raise _conflict()
    if row is None:
        changed = sorted(key for key, value in changes.items() if value not in ("", []))
        if not changed:
            return None
        try:
            with transaction.atomic():  # the savepoint keeps the request usable if a twin first save won the race
                row = CardBrandKit.objects.create(makerspace=space, **changes)
        except IntegrityError as exc:
            raise _conflict() from exc
        audit.record(actor, "card_brand_kit.updated", makerspace=space, target=row,
                     meta={"fields": changed, "revision": row.revision})
        return row
    changed = sorted(key for key, value in changes.items() if getattr(row, key) != value)
    if changed:
        for key in changed:
            setattr(row, key, changes[key])
        row.revision += 1
        row.save(update_fields=[*changed, "revision", "updated_at"])
        audit.record(actor, "card_brand_kit.updated", makerspace=space, target=row,
                     meta={"fields": changed, "revision": row.revision})
    return row
