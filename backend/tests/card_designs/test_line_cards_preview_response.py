import pytest

from apps.constants import PRIVATE_NO_STORE
from tests.card_designs.flow_cd_world import build, override, pair, send
from tests.l3_local.helpers import issue, member


@pytest.mark.django_db
def test_card_preview_uses_the_design_domain_validation():
    world = build("card-preview-domain")
    design = override(world)
    layer = next(layer for layer in design.document["front"]["layers"] if layer["kind"] == "desk_qr")
    layer["kind"] = "checkin_qr"
    response = send(world.sm, "admin-card-design-preview", {"pk": design.pk}, {"document": design.document})
    assert (response.status_code, response.data["source"].code) == (400, "checkin_qr_event_card_only")


@pytest.mark.django_db
def test_preview_responses_are_private_and_not_cacheable(monkeypatch):
    world = build("card-preview-cache")
    design = override(world)
    monkeypatch.setattr("apps.card_designs.rendering.render_png", lambda *args, **kwargs: b"image")
    image = send(world.sm, "admin-card-design-preview", {"pk": design.pk}, {"document": design.document})
    holders = send(world.sm, "admin-card-design-holders", {"pk": design.pk}, method="get")
    for response in (image, holders):
        assert response.status_code == 200
        assert response["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_plan_override_cannot_preview_a_member_without_that_plan():
    world = build("audit-plan-preview")
    design = override(world)
    card = issue(world.space, member(world.space, "no-plan")[1], by=world.sm)
    response = send(world.sm, "admin-card-design-holder-values", {"pk": design.pk, "holder_id": card.pk}, method="get")
    assert pair(response) == (404, "not_found")
