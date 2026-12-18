"""Print-ready output of a Studio certificate (bleed and crop marks optional, or a PNG), through the card engine's own
exporter: the trim is the ordinary `draw_side`, so it is the same page the issued PDF prints."""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from .shared_render import build, uses_shared


def render_print(certificate, *, png=False, bleed_mm=0.0, crop_marks=False):
    """(bytes, content type). A design saved before the Studio (version 2 on the old renderer) has no print-ready form."""
    from apps.card_designs.print_export import render_print_pdf, render_print_png
    if not uses_shared(certificate.layout_snapshot):
        raise ValidationError({"format": gettext("Open this design in the studio and save it before exporting it print-ready.")})
    document, context = build(certificate)
    if png:
        return render_print_png(document, context, side="front", bleed_mm=bleed_mm, dpi=300), "image/png"
    return render_print_pdf(document, context, sides=("front",), bleed_mm=bleed_mm, crop_marks=crop_marks,
                            title="Certificate"), "application/pdf"
