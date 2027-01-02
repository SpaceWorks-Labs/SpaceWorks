import pytest

from apps.card_designs import staff_card_services, tokens
from apps.makerspaces import member_card_services
from tests.l3_local.helpers import manager, member
from tests.parity_0120.o_b4b.test_staff_cards import _space, _staff, _verify

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def card_test_host(settings):
    """Mirror the O-B4 fixture for the platform test host."""
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}

def test_visible_staff_card_is_distinguished_from_other_space_cards(monkeypatch):
    space = _space("fp2-staff-card-type")
    actor = manager(space)
    _user, track = _staff(space)
    card = staff_card_services.issue(actor, track)
    token = tokens.live("staff_card", card).token
    response = _verify(token)
    assert response.status_code == 200
    assert response.data["staff_card"] is True
    assert response.data["issuer"]["kind"] == "space"
    assert response.data["label"].startswith("Staff")

    _user, membership = member(space)
    member_card = member_card_services.issue_card(actor, membership)
    member_response = _verify(tokens.live("member_card", member_card).token)
    assert member_response.status_code == 200
    assert member_response.data["issuer"]["kind"] == "space"
    assert "staff_card" not in member_response.data

    from apps.card_designs import verification

    monkeypatch.setattr(verification, "gettext", lambda message: f"translated: {message}")
    staff_card_services.reissue(actor, card)
    old_card = _verify(token)
    assert old_card.status_code == 200
    assert old_card.data["status"] == "revoked"
    assert old_card.data["note"] == "translated: A newer card was issued."
    assert "staff_card" not in old_card.data and old_card.data["label"] is None
