"""unit-scope-wider-2 F6, F7, F9 (decision 2304): the card design of the whole space.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from apps.card_designs import (
    archive, designs, history, org_default, views_brand_kit, views_designs, views_title_cards, whole_space,
)
from apps.card_designs.models import CardDesign
from apps.card_designs.wallet import views_credentials
from apps.makerspaces import colleague_names, member_card_admin_views
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401

CHANGES = {
    "save": lambda design: designs.save.__wrapped__(ACTOR, design, {}, expected_revision=1),
    "publish": lambda design: designs.publish.__wrapped__(ACTOR, design),
    "submit": lambda design: designs.submit.__wrapped__(ACTOR, design),
    "delete": lambda design: archive.delete.__wrapped__(ACTOR, design),
    "archive": lambda design: archive.archive.__wrapped__(ACTOR, design),
    "unarchive": lambda design: archive.unarchive.__wrapped__(ACTOR, design),
}


class Reached(Exception):
    """The change went past the unit gate."""


@pytest.fixture
def past(monkeypatch):
    def stop(*args, **kwargs):
        raise Reached
    monkeypatch.setattr(designs, "_locked_editable", stop)
    monkeypatch.setattr(archive, "lock_domain_parent", stop)
    monkeypatch.setattr(archive, "_require_override", stop)


@pytest.mark.parametrize("change", CHANGES)
def test_a_design_of_the_whole_space_is_changed_by_whole_space_staff(limits, past, change):  # noqa: F811
    design = CardDesign(pk=1, makerspace_id=7, domain="member_cards")
    with pytest.raises(Reached):
        CHANGES[change](design)
    limits.narrow = {A.MANAGE_MEMBER_CARDS}
    assert refused(CHANGES[change], design)
    with pytest.raises(Reached):  # an event's cards belong to the event
        CHANGES[change](CardDesign(pk=2, makerspace_id=7, domain="event_badges"))


def test_approving_and_sending_back_ask_for_the_approvers_own_right(limits, past):  # noqa: F811
    decide = lambda: designs.decide.__wrapped__(  # noqa: E731
        ACTOR, CardDesign(pk=1, makerspace_id=7, domain="member_cards"), approve=True)
    limits.narrow = {A.MANAGE_MEMBER_CARDS}
    with pytest.raises(Reached):
        decide()
    limits.narrow = {A.APPROVE_CARD_DESIGNS}
    assert refused(decide)


def test_an_organisation_default_asks_in_every_space_it_prints_in(limits, monkeypatch):  # noqa: F811
    from apps.makerspaces import member_unit_scope
    from apps.tenant_rls import context
    monkeypatch.setattr(org_default, "in_use_space_ids", lambda organization_id: [7, 8])
    monkeypatch.setattr(context, "reach_context", lambda ids, label="": nullcontext())
    narrowed = set()
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda actor, space_id, action=None: space_id in narrowed)
    design = CardDesign(pk=1, makerspace_id=7, organization_id=4, domain="member_cards")
    whole_space.require_whole_space_design(ACTOR, design)
    assert whole_space.may_change(ACTOR, design)
    narrowed.add(8)
    assert refused(whole_space.require_whole_space_design, ACTOR, design)
    assert not whole_space.may_change(ACTOR, design)


@pytest.mark.parametrize("module, gate, view, method, action", [
    (views_designs, "space_for", views_designs.SpaceCardDesignListView, "post", A.MANAGE_MEMBER_CARDS),
    (views_title_cards, "_space", views_title_cards.CardNumberSchemeListView, "put", A.MANAGE_MEMBER_CARDS),
    (views_brand_kit, "space_for", views_brand_kit.SpaceCardBrandKitView, "put", A.MANAGE_MEMBER_CARDS),
    (member_card_admin_views, "_makerspace_for", member_card_admin_views.MemberCardTemplateView, "put",
     A.MANAGE_MEMBER_CARDS),
    (views_credentials, "_wallet_space", views_credentials.SpaceWalletCredentialsView, "patch", A.MANAGE_MAKERSPACE),
])
def test_whole_space_card_settings_refuse_a_unit_limit(limits, monkeypatch, module, gate, view, method, action):  # noqa: F811
    monkeypatch.setattr(module, gate, lambda *args, **kwargs: SPACE)
    monkeypatch.setattr(views_title_cards, "_write", views_title_cards._write.__wrapped__)  # no transaction here
    # Whoever holds one of the opening rights for the whole space may save, so a limited role holds only this one.
    limits.held, limits.narrow = {action}, {action}
    handler = getattr(view(), method)
    assert refused(getattr(handler, "__wrapped__", handler), *([view()] if hasattr(handler, "__wrapped__") else []),
                   NS(user=ACTOR, data={}), makerspace_id=7)


def test_history_leaves_out_a_colleague_of_another_unit(monkeypatch):
    monkeypatch.setattr(colleague_names, "visible_user_ids", lambda actor, space_id, action: {4})
    names = colleague_names.namer(ACTOR, 7, A.MANAGE_MEMBER_CARDS)

    def author(pk):
        row = NS(created_by=pk and NS(pk=pk, get_full_name=lambda: f"User {pk}", username="u"), revision=1,
                 created_at=None, document={})
        return history.describe(row, NS(revision=1, published_revision=1), {}, names)["created_by"]
    assert [author(4), author(ACTOR.pk), author(9), author(None)] == ["User 4", "User 3", "A colleague", ""]


@pytest.mark.django_db(transaction=True)
def test_the_design_routes_refuse_a_limited_lead_and_show_the_design_read_only():
    world, lead, boss, unlimit = three("usw2-cards", "membership.cards", "membership.card_designer")
    listed = f"/api/v1/admin/makerspaces/{world.space.pk}/card-designs"
    row = boss.get(listed).json()[0]
    url = f"/api/v1/admin/card-designs/{row['id']}"
    assert row["can_edit"] is True and lead.get(listed).json()[0]["can_edit"] is False
    body = {"document": row["document"], "expected_revision": row["revision"]}
    assert forbids(lead.put(url, body, format="json")) and forbids(lead.post(f"{url}/publish", {}, format="json"))
    unlimit()
    assert lead.put(url, body, format="json").status_code == 200
