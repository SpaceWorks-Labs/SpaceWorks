"""B02 F1 (decision 2197) and F4: a revoked card stays revoked; role detection reads per event, not per card."""
import pytest

from apps.events import id_cards
from apps.events.id_cards_role_facts import RoleFacts
from apps.events.id_cards_roles import detect_role
from apps.events.models import EventIdCard
from tests.events.test_card_routes_conditions_mod2b import world

pytestmark = pytest.mark.django_db


def test_a_revoked_card_is_not_issued_again_until_staff_reissue_it():
    w = world("b02-revoked")
    id_cards.revoke(w.sm, w.card, "Lost and misused")
    assert id_cards.reconcile_event(w.event.pk) == (0, 0)
    assert not EventIdCard.objects.filter(event=w.event, status="active").exists()

    again = id_cards.reissue(w.sm, w.card)
    assert again.pk != w.card.pk and again.status == "active"
    assert id_cards.reissue(w.sm, w.card).pk == again.pk


def test_a_system_revocation_still_reissues_by_itself():
    w = world("b02-transferred")
    id_cards._revoke_locked(None, w.card, "Ticket transferred.")
    assert id_cards.reconcile_event(w.event.pk)[0] == 1


def test_loaded_role_facts_need_no_query_per_card(django_assert_num_queries):
    w = world("b02-facts")
    facts = RoleFacts(w.event, [w.registration], badges=True)
    with django_assert_num_queries(0):
        for _ in range(50):
            detect_role(w.event, w.registration, facts)
