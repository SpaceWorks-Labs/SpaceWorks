"""unit-scope-wider-2 F4, F5, F7, F9 and leads L1, L3 (decision 2304): settings and the public page of the whole space.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest

from apps.accounts.models import User
from apps.makerspaces import public_page_editor_views as pages, public_page_services, settings_authority_views as authority
from apps.makerspaces import staff_limits, website_settings_views
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import StaffUnitScope
from apps.notifications import views as notifications
from apps.tenant_migration import views_selfhost_move
from tests.fixed_roles.helpers import staff_account
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)


def test_asking_to_move_the_space_is_for_whole_space_staff(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views_selfhost_move.SelfHostMoveRequestView, "_space", lambda *args: SPACE)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(views_selfhost_move.SelfHostMoveRequestView().post, NS(user=ACTOR, data={}), 7)


def test_website_origins_are_set_by_whole_space_staff(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(website_settings_views.WebsiteOriginsView, "space", lambda *args: SPACE)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    view = website_settings_views.WebsiteOriginsView
    assert refused(view.put.__wrapped__, view(), NS(user=ACTOR, data={"origins": []}), 7)


@pytest.mark.parametrize("view, writes", [
    (pages.PageEditorView, True), (pages.PagePublishView, True), (pages.PageUnpublishView, True),
    (pages.PageHandleView, True), (pages.PagePreviewView, False),
])
def test_the_public_page_is_changed_by_whole_space_staff_and_previewed_by_all(view, writes):
    assert view.writes_page is writes


def test_the_page_services_ask_too(limits, monkeypatch):  # noqa: F811
    owner = NS(pk=7)
    adapter = NS(lock_owner=lambda pk, actor: (owner, actor), lookup=lambda row: {}, page=NS(objects=NS(
        select_for_update=lambda: NS(filter=lambda **kwargs: NS(first=lambda: None)))))
    monkeypatch.setattr(public_page_services, "adapter", lambda kind: adapter)
    lock = public_page_services.lock_state
    lock("makerspace", 7, ACTOR)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(lock, "makerspace", 7, ACTOR)
    lock("makerspace", 7, ACTOR, write=False)  # preview
    lock("organization", 7, ACTOR)  # an organization's page has its own managers


def test_the_shared_read_mark_is_set_by_whole_space_staff(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(notifications, "legacy_staff_feed_space", lambda user, pk: SPACE)
    limits.held = limits.narrow = {A.VIEW_INVENTORY}
    request = NS(user=ACTOR, data={})
    assert refused(notifications.NotificationMarkReadView().post, request, 7, 1)
    assert refused(notifications.NotificationMarkAllReadView().post, request, 7)


def test_settings_grants_list_only_people_of_the_own_unit(monkeypatch):
    rows = [NS(user_id=pk, user=User(pk=pk, username=f"u{pk}")) for pk in (4, 9)]
    manager = NS(filter=lambda **kwargs: NS(select_related=lambda *args: rows))
    monkeypatch.setattr(MakerspaceMembership, "objects", manager)
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", manager)
    monkeypatch.setattr(authority, "_live_grants", lambda space: [NS(grantee_id=4), NS(grantee_id=9)])
    monkeypatch.setattr("apps.makerspaces.settings_authority_writes.eligible_grantee", lambda *args: True)
    listed = lambda values, **kwargs: NS(data=[getattr(row, "grantee_id", None) or row.pk for row in values])  # noqa: E731
    monkeypatch.setattr(authority, "GrantSerializer", listed)
    monkeypatch.setattr(authority, "CandidateSerializer", listed)
    for allowed, expected in ((None, [4, 9]), ({4}, [4])):
        monkeypatch.setattr(staff_limits, "visible_user_ids", lambda *args, _allowed=allowed: _allowed)
        payload = authority._grants_payload(NS(user=ACTOR), SPACE)
        assert payload["grants"] == expected and all(row == expected for row in payload["candidates"].values())


@pytest.mark.usefixtures("source_ready")
@pytest.mark.django_db(transaction=True)
def test_the_routes_refuse_a_limited_lead():
    world, lead, boss, unlimit = three("usw2-settings")
    base = f"/api/v1/admin/makerspace/{world.space.pk}"
    move = f"{base}/selfhost-move-request"
    assert lead.get(move).status_code == 200 and forbids(lead.post(move, {"note": "x"}, format="json"))
    names = lambda client: {row["id"] for people in client.get(  # noqa: E731
        f"{base}/settings-authority/grants").json()["candidates"].values() for row in people}
    # Space Managers need no grant, so the people to choose from are those who only manage a module.
    near, far = (staff_account(world.space, f"usw2-stock-{key}", "inventory_manager") for key in ("in", "out"))
    StaffUnitScope.objects.create(makerspace=world.space, unit=world.inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=near))
    assert names(lead) == {near.pk} and names(boss) == {near.pk, far.pk}
    unlimit()
    assert lead.post(move, {"note": "x"}, format="json").status_code == 201
