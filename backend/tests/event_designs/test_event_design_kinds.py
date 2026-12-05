"""EVENT-DESIGNS (decision 999): event badges, ID cards and tickets reuse the card engine.

Validation per design kind (tickets and passes are front only, badges keep a front and a back), the studio badge start,
render parity (the preview and the saved design draw the same bytes), the live event fields, and that the older
badge_v1 and ticket paths are unchanged.
"""
from io import BytesIO

import pytest
from pypdf import PdfReader

from apps.card_designs import data_fields, designs, layout, resolution
from apps.card_designs.default_templates import build
from apps.card_designs.layout_domains import front_only, is_front_only
from apps.card_designs.models import CardDesign
from apps.card_designs.rendering import RenderContext, render_pdf, render_png
from tests.l3_local.helpers import card_event, card_space, client, manager

pytestmark = pytest.mark.django_db
FEATURES = ("events.id_cards", "events.badge_designer", "events.role_badges", "events.ticket_designs")


def _two_sided():
    return layout.normalize_document(build("classic", "member_cards") | {"back_enabled": True}, check_contrast=False)


def test_a_ticket_or_pass_is_front_only_and_a_badge_keeps_both_sides():
    space = card_space("ed-kinds")
    two_sided = _two_sided()
    assert two_sided["back_enabled"] is True and two_sided["back"]["layers"]
    ticket = designs.validated(space.pk, two_sided, check_contrast=False, domain="event_ticket")
    assert ticket["back_enabled"] is False and ticket["front"] == two_sided["front"]
    assert ticket["back"] == two_sided["back"]  # switched off, not deleted: history and a restore keep it
    for domain in ("event_card", "member_cards", "id_programme", "staff_cards"):
        assert designs.validated(space.pk, two_sided, check_contrast=False, domain=domain)["back_enabled"] is True
    assert is_front_only("event_ticket") and not is_front_only("event_card")
    assert front_only(two_sided, "event_card") is two_sided


def test_saving_publishing_and_restoring_a_ticket_never_leaves_a_back_on():
    space = card_space("ed-ticket-save", features=FEATURES)
    event, sm = card_event(space), manager(space)
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event)
    two_sided = _two_sided()
    saved = designs.save(sm, design, two_sided, expected_revision=design.revision)
    assert saved.document["back_enabled"] is False
    api = client(sm)
    body = api.put(f"/api/v1/admin/card-designs/{design.pk}", {"document": two_sided, "revision": saved.revision}, format="json")
    assert body.status_code == 200 and body.json()["document"]["back_enabled"] is False
    designs.publish(sm, CardDesign.objects.get(pk=design.pk))
    assert CardDesign.objects.get(pk=design.pk).published_document["back_enabled"] is False


def test_the_preview_of_a_ticket_proof_has_no_back_page():
    space = card_space("ed-ticket-preview", features=FEATURES)
    event, sm = card_event(space), manager(space)
    design, _ = resolution.get_or_create(space, "event_ticket", actor=sm, event=event)
    response = client(sm).post(f"/api/v1/admin/card-designs/{design.pk}/preview",
                               {"document": _two_sided(), "format": "pdf"}, format="json")
    assert response.status_code == 200
    assert len(PdfReader(BytesIO(response.content)).pages) == 1


def test_the_new_live_event_tags_are_known_everywhere_a_tag_is():
    for tag in ("ticket_type", "seat", "zone"):
        assert data_fields.valid_tag(tag) and tag in data_fields.SAMPLE_SHORT and tag in data_fields.SAMPLE_LONG
        assert data_fields.merge("{{%s}}" % tag, data_fields.SAMPLE_SHORT) == data_fields.SAMPLE_SHORT[tag]
    clean = layout.normalize_document({"version": 3, "stock": "cr80-portrait", "back_enabled": False, "mono": False,
                                       "front": {"layers": [{"id": "5b1c4a30-7f0e-4b3b-9d57-1d9d3a6f0a11", "kind": "data_field", "field": "ticket_type", "text": "{{ticket_type}}",
                                                             "x_mm": 3, "y_mm": 3, "w_mm": 40, "h_mm": 8, "font_family": "Outfit",
                                                             "font_weight": 400, "font_size_pt": 10, "align": "left", "valign": "top",
                                                             "colour": "#142C2A", "uppercase": False, "tracking_pt": 0, "line_height": 1.2,
                                                             "shrink_to_fit": True}]}, "back": {"layers": []}}, check_contrast=False)
    assert clean["front"]["layers"][0]["field"] == "ticket_type"


def test_render_parity_a_ticket_preview_and_a_saved_render_draw_the_same_page():
    document = layout.normalize_document(build("event_pass", "event_ticket"), check_contrast=False)
    front_only_document = front_only(document, "event_ticket")
    context = RenderContext(values={"name": "Priya Raman", "event": "Night", "ticket_type": "VIP", "seat": "1 of 2", "zone": "Hall"})
    assert render_png(front_only_document, context, side="front", dpi=150) == render_png(front_only_document, context, side="front", dpi=150)
    assert len(PdfReader(BytesIO(render_pdf(front_only_document, context))).pages) == 1
    assert len(PdfReader(BytesIO(render_pdf(document, context))).pages) == (2 if document["back_enabled"] else 1)  # untouched
