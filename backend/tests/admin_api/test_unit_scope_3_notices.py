"""unit-scope-3 F8 (decision 2242): limited staff post notices to their unit, and only the unit reads them.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
import pytest

from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)
from tests.return_helpers import authenticated_client


def test_the_notices_of_the_units_above_reach_a_member():
    from apps.notifications.notice_units import _with_ancestors
    assert _with_ancestors(["/A/B/"]) == ["/A/", "/A/B/"]
    assert _with_ancestors([]) == []


def test_a_limited_role_posts_no_public_notice(limits, monkeypatch):
    from apps.notifications import notice_units
    limits.narrow = {A.MANAGE_MEMBERS}
    monkeypatch.setattr(notice_units, "unit_paths_for", lambda *args: ["/IN/"])
    assert refused(notice_units.for_post, ACTOR, SPACE, None, "public")
    monkeypatch.setattr(notice_units, "unit_paths_for", lambda *args: None)  # limited by a grouping, not a unit
    assert refused(notice_units.for_post, ACTOR, SPACE, None, "members")
    limits.narrow = set()
    assert notice_units.for_post(ACTOR, SPACE, None, "public") is None


SWITCHES = ("notifications.notice_board", "membership.broadcasts")


@pytest.mark.django_db(transaction=True)
def test_a_limited_leads_notice_reaches_their_unit_only():
    from apps.notifications.models_notices import SpaceNotice
    world, lead, boss, _unlimit = three("us3-note", *SWITCHES, modules=("notifications",))
    url = world.url("admin-space-notices")
    assert forbids(lead.post(url, {"title": "All", "audience": "public"}, format="json"))
    assert lead.post(url, {"title": "Out", "unit": world.outside.pk}, format="json").status_code == 400
    posted = lead.post(url, {"title": "Unit night"}, format="json")
    assert posted.status_code == 201, posted.content
    assert posted.json()["unit"] == world.inside.pk and posted.json()["can_edit"] is True
    assert boss.post(url, {"title": "Space"}, format="json").json()["unit"] is None

    near, far = authenticated_client(world.near.user), authenticated_client(world.far.user)
    board = world.url("member-space-notices")
    titles = lambda client: {row["title"] for row in client.get(board).json()}  # noqa: E731
    assert titles(near) == {"Unit night", "Space"} and titles(far) == {"Space"}
    dismiss = world.url("member-space-notice-dismiss", pk=posted.json()["id"])
    assert far.post(dismiss).status_code == 404 and near.post(dismiss).status_code == 204
    # Switching unit limits off widens nobody's view of a unit's notice.
    world.space.enabled_features = [f for f in world.space.enabled_features if f != "membership.unit_scoped_staff"]
    world.space.save(update_fields=["enabled_features"])
    assert titles(far) == {"Space"}
    assert SpaceNotice.objects.get(title="Unit night").unit_id == world.inside.pk


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_edits_only_their_units_notices():
    from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal
    world, lead, boss, unlimit = three("us3-edit", *SWITCHES, modules=("notifications",))
    url = world.url("admin-space-notices")
    whole = boss.post(url, {"title": "Space"}, format="json").json()["id"]
    theirs = boss.post(url, {"title": "Out", "unit": world.outside.pk}, format="json").json()["id"]
    mine = lead.post(url, {"title": "In"}, format="json").json()["id"]
    for membership in (world.near, world.far):
        SpaceNoticeDismissal.objects.create(notice_id=whole, makerspace=world.space, user=membership.user)
    rows = {row["id"]: row for row in lead.get(url).json()["results"]}
    assert set(rows) == {whole, mine} and rows[whole]["can_edit"] is False
    assert rows[whole]["dismissed_count"] == 1
    assert {row["id"]: row for row in boss.get(url).json()["results"]}[whole]["dismissed_count"] == 2
    one = lambda pk: world.url("admin-space-notice", pk=pk)  # noqa: E731
    assert forbids(lead.patch(one(whole), {"title": "X"}, format="json")) and forbids(lead.delete(one(whole)))
    assert lead.patch(one(theirs), {"title": "X"}, format="json").status_code == 404
    assert lead.delete(one(theirs)).status_code == 404
    assert lead.patch(one(mine), {"title": "In 2"}, format="json").status_code == 200
    assert lead.patch(one(mine), {"audience": "public"}, format="json").status_code == 400
    assert not SpaceNotice.objects.filter(title="X").exists()
    unlimit()
    assert lead.patch(one(whole), {"title": "Now mine"}, format="json").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_a_pinned_unit_notice_is_announced_to_the_unit_only():
    from apps.audit.models import AuditLog
    world, lead, boss, _unlimit = three("us3-pin", *SWITCHES, modules=("notifications",))
    url = world.url("admin-space-notices")
    for client, body, reached in ((lead, {"title": "In"}, 1), (boss, {"title": "Unit", "unit": world.inside.pk}, 1)):
        pk = client.post(url, {**body, "pinned": True}, format="json").json()["id"]
        entry = AuditLog.objects.get(action="notice.announced", meta__notice_id=pk)
        assert entry.meta["recipient_count"] == reached


def test_a_role_that_is_also_limited_by_grouping_posts_to_no_whole_unit(limits, monkeypatch):
    """r2 F5: a notice cannot be addressed to a grouping, so it would go past what the role reaches."""
    from types import SimpleNamespace as NS
    from apps.makerspaces import member_unit_scope as scope
    from apps.notifications import notice_units
    unit = NS(pk=4)
    rows = NS(filter=lambda *args, **kwargs: rows, first=lambda: unit)
    monkeypatch.setattr(notice_units.MemberUnit, "objects", rows)
    monkeypatch.setattr(notice_units, "unit_paths_for", lambda *args: ["/IN/"])
    monkeypatch.setattr(scope, "_grouping_rules", lambda *args: None)
    limits.narrow = {A.MANAGE_MEMBERS}
    assert notice_units.for_post(ACTOR, SPACE, 4, "members") is unit
    monkeypatch.setattr(scope, "_grouping_rules", lambda *args: {1: ["/students/"]})
    assert refused(notice_units.for_post, ACTOR, SPACE, 4, "members")


@pytest.mark.django_db(transaction=True)
def test_a_lead_limited_by_unit_and_grouping_reads_the_units_notices_and_edits_none():
    from apps.groupings.models import GroupingDimension, GroupingValue, StaffGroupingScope
    from apps.makerspaces.models import MakerspaceMembership
    world, lead, boss, _unlimit = three("us3-both", *SWITCHES, "membership.groupings",
                                        "membership.grouping_scoped_staff", modules=("notifications",))
    url = world.url("admin-space-notices")
    mine = lead.post(url, {"title": "In"}, format="json").json()["id"]
    kind = GroupingDimension.objects.create(makerspace=world.space, name="Kind", slug="kind")
    value = GroupingValue.objects.create(makerspace=world.space, dimension=kind, name="Students", slug="students",
                                         path="/students/")
    StaffGroupingScope.objects.create(makerspace=world.space, value=value, membership=MakerspaceMembership.staff_tracks
                                      .get(makerspace=world.space, user=world.lead))
    assert forbids(lead.post(url, {"title": "All of us", "unit": world.inside.pk}, format="json"))
    row = next(row for row in lead.get(url).json()["results"] if row["id"] == mine)
    assert row["can_edit"] is False
    assert forbids(lead.patch(world.url("admin-space-notice", pk=mine), {"title": "X"}, format="json"))
    assert boss.post(url, {"title": "Unit", "unit": world.inside.pk}, format="json").status_code == 201
