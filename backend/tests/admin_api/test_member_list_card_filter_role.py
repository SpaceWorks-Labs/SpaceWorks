"""Who holds a member card is for the people who may scan cards: the member list never tells it to another role."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.admin_api import views_memberships


@pytest.mark.parametrize("wanted", ["true", "false"])
def test_the_card_filter_asks_for_the_scan_action_and_the_plain_list_does_not(monkeypatch, wanted):
    asked = []
    monkeypatch.setattr(views_memberships, "require_module", lambda *_args: None)
    monkeypatch.setattr(rbac, "can", lambda _actor, action, space: asked.append((action, space)))
    space, members = SimpleNamespace(pk=7), object()

    def listed(**query):
        return views_memberships._filter_by_card(SimpleNamespace(query_params=query, user=None), space, members)

    assert listed() is members and asked == []
    with pytest.raises(PermissionDenied):
        listed(has_active_card=wanted)
    assert asked == [(rbac.Action.SCAN_MEMBER_CARDS, 7)]
