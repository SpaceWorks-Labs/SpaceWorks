"""EVT-GAP-CD: edit-flow evidence for the holder's own-card routes (`/api/v1/member/cards/<kind>/<card_id>/...`).

Isolation (roles + tenancy) for every route, then the active / revoked card states."""
import pytest

from apps.makerspaces import member_card_services
from apps.makerspaces.models import MakerspaceMembership
from tests.card_designs.flow_cd_world import assert_holder_isolation, build, pair, send
from tests.l3_local.helpers import issue, member

pytestmark = pytest.mark.django_db

HOLDER_ROUTES = [
    ("member-card-email", "post", {}), ("member-card-rotate-link", "post", {}),
    ("member-card-settings", "patch", {"verify_show_name": True}),
    ("member-card-holder-photo", "post", {"content_type": "image/png"}), ("member-card-holder-photo", "put", {}),
    ("member-card-holder-photo", "delete", {}), ("member-card-photo-cleanup", "post", {}),
    ("member-card-photo-accept", "post", {"job_id": 1}), ("member-card-photo-discard", "post", {"job_id": 1}),
    ("member-card-photo-cutout", "post", {"consent": True}), ("member-card-photo-cutout", "patch", {"use": True}),
    ("member-card-photo-cutout", "delete", {}), ("member-card-photo-cutout", "put", {"opted_out": True}),
]


def _world(slug):
    from apps.id_programmes import cards as programme_cards
    from tests.id_programmes.test_flow_ip_routes import _world as programme_world
    w = programme_world(slug)
    w.mem2 = member(w.space, "member2")[0]
    w.card = issue(w.space, MakerspaceMembership.objects.get(makerspace=w.space, user=w.mem), by=w.sm)
    # The holder photo routes only exist for programme and event cards (a member card's photo is staff-set).
    w.pcard = programme_cards.add(w.sm, w.prog, name="Holder", email="holder@example.test", user=w.mem)
    programme_cards.decide(w.sm, w.prog, "approve", [w.pcard.pk])
    return w


@pytest.mark.parametrize("name,method,body", HOLDER_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in HOLDER_ROUTES])
def test_holder_routes_are_isolated_to_the_holder(name, method, body):
    w = _world("cdh-iso")
    photo = name == "member-card-holder-photo"
    kind, card = ("programme_card", w.pcard) if photo else ("member_card", w.card)
    assert_holder_isolation(w, name, {"kind": kind, "card_id": card.pk}, body=body, method=method)
    w.card.refresh_from_db()
    assert w.card.verify_show_name is False


def test_wallet_routes_are_isolated_to_the_holder():
    w = _world("cdh-wallet")
    assert_holder_isolation(w, "member-card-wallet", {"kind": "member_card", "card_id": w.card.pk, "platform": "apple"})
