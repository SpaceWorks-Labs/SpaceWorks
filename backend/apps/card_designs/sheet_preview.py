"""Batch print preview: the first sheet of a bulk job, rendered before the job is queued.

Bounded on purpose so it stays a request-sized task (#133): at most one sheet of cards
(10 CR80 cards on A4), front and back, rasterised at 96 dpi. The counts say how many
sheets the real job will print. Real holders appear on it, so it is audited like an
export summary (`card_job.previewed`, counts only) and refuses a superadmin without a
PII window.
"""
import base64
from math import ceil

from django.db.models import QuerySet

from apps.accounts.pii_presentation import require_pii_access
from apps.audit import services as audit

from . import batch_cards
from .cards import context_for, document_with_artwork_scope
from .render_memo import render_scope
from .layout import sides
from .raster import pdf_page_to_png
from .sheets import grid, render_sheets

PREVIEW_DPI = 96
PREVIEW_CARDS = 40


def _uri(png):
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


@render_scope()
def preview(actor, makerspace, kind, card_ids, params, *, scope):
    require_pii_access(actor, makerspace.pk)
    if isinstance(card_ids, QuerySet):
        total = card_ids.count()
        ids = list(card_ids[:PREVIEW_CARDS])
    else:
        ids = list(card_ids)
        total = len(ids)
        ids = ids[:PREVIEW_CARDS]
    paper, order = params.get("paper", "a4"), params.get("order", "duplex")
    result = {"total": total, "per_page": 0, "sheets": 0, "paper": paper, "order": order, "front": None,
              "back": None, "mixed_sizes": False}
    if not ids:
        return result
    cards = batch_cards.load(kind, makerspace.pk, ids)
    if not cards:
        return result
    batch_cards.prepare(kind, cards)
    rendered = [(document_with_artwork_scope(kind, card), card) for card in cards]
    document = rendered[0][0][0]
    size = (document["front"]["page_width_mm"], document["front"]["page_height_mm"])
    same = [(doc, space_id, card) for (doc, space_id), card in rendered
            if (doc["front"]["page_width_mm"], doc["front"]["page_height_mm"]) == size]
    columns, rows, _left, _top = grid(paper, *size)
    per_page = columns * rows
    page = [(doc, context_for(kind, card, doc, artwork_space_id=space_id))
            for doc, space_id, card in same[:per_page]]
    pdf = render_sheets(page, paper=paper, order=order, crop_marks=params.get("crop_marks", True),
                        title="Sheet preview")
    result.update(per_page=per_page, sheets=ceil(total / per_page), mixed_sizes=len(same) != len(rendered),
                  front=_uri(pdf_page_to_png(pdf, 0, dpi=PREVIEW_DPI)))
    if any("back" in sides(doc) for doc, _ctx in page):
        result["back"] = _uri(pdf_page_to_png(pdf, 1, dpi=PREVIEW_DPI))
    from django.db import transaction
    from apps.core.lock_order import lock_makerspaces

    with transaction.atomic():
        lock_makerspaces((makerspace.pk,), role="write")
        audit.record(actor, "card_job.previewed", makerspace=makerspace, target=makerspace,
                     meta={"scope": scope, "count": total, "shown": len(page), "paper": paper})
    return result
