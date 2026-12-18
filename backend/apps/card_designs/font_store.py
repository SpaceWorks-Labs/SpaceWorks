"""Where a card face's file is on THIS server: bundled, or fetched and cached locally.

Rendering never fetches from the network: a catalogue face that is not READY yet
returns None and the text falls back to the bundled Noto chain.
"""
import hashlib
import logging
import os
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from rest_framework.exceptions import NotFound

from .fonts import CANVAS_FONT_ROOT, bundled_path, code_ranges, family_from_slug, family_weights, slug

logger = logging.getLogger(__name__)


def cache_dir():
    root = Path(getattr(settings, "CARD_FONT_CACHE_DIR", "") or Path(tempfile.gettempdir()) / "spaceworks-card-fonts")
    root.mkdir(parents=True, exist_ok=True)
    return root


def object_key(family, weight):
    return f"card-fonts/{slug(family)}/{int(weight)}.ttf"


def local_path(family, weight):
    path = bundled_path(family, weight)
    if path is not None:
        return Path(path)
    from .models import CardFont
    row = CardFont.objects.filter(family=family, weight=weight, state=CardFont.State.READY).first()
    if row is None:
        return None
    target = cache_dir() / f"{slug(family)}-{int(weight)}-{row.sha256[:12]}.ttf"
    if target.exists():
        return target
    from .storage import read_optional
    data = read_optional(row.font_key)
    if not data or hashlib.sha256(data).hexdigest() != row.sha256:
        logger.warning("card_font_cache_mismatch", extra={"family": family, "weight": weight})
        return None
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        partial = Path(directory) / target.name
        partial.write_bytes(data)
        os.replace(partial, target)
    return target


def font_bytes(family, weight):
    """Bytes for the designer's FontFace loader; None when not available yet."""
    path = local_path(family, weight)
    if path is None:
        return None
    return Path(path).read_bytes()


def canvas_font_response(family_slug, weight, *, subset=None, coverage=False, preview=False):
    """Serve shared font resources after the caller's card or certificate admission."""
    if family_slug == "canvas-fallback" and weight == 0:
        if subset is not None and not re.fullmatch(r"(?:regular|bold)-[0-9]{1,4}-[0-9a-f]{12}", subset):
            raise NotFound()
        name = f"{subset}.ttf" if subset is not None else "coverage.json"
        try:
            content = (CANVAS_FONT_ROOT / name).read_bytes()
        except FileNotFoundError:
            raise NotFound() from None
        response = HttpResponse(content, content_type="font/ttf" if subset is not None else "application/json")
    else:
        family = family_from_slug(family_slug)
        if not family or subset is not None:
            raise NotFound()
        weights = family_weights(family)
        if coverage:
            from .rendering_text import face, nearest_face
            found = nearest_face(family, weight) if preview else face(family, weight) if weight in weights else None
            codes = (code for code in found[1] if code >= 0x1100) if found else ()
            response = JsonResponse({"ranges": code_ranges(codes)})
        else:
            candidates = sorted(weights, key=lambda candidate: abs(candidate - weight)) if preview else (weight,)
            candidates = (candidate for candidate in candidates if candidate in weights)
            content = next((data for candidate in candidates if (data := font_bytes(family, candidate))), None)
            if content is None:
                raise NotFound()
            response = HttpResponse(content, content_type="font/ttf")
    response["Cache-Control"] = "private, max-age=60" if family_slug == "canvas-fallback" and subset is None else "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
