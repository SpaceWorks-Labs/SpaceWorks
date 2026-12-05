"""NOT LOADED (name does not match d09_effects_*): lane B declarations blocked by frozen-executor limits, see D09-LANE-B.md."""
from uuid import uuid4

from tests.census.generated_service_effects_census_D09 import Effect, register
from tests.census.generated_service_setup_census_D09 import enable_features

_SPACE_URL = {"browser": (404, "not_found"), "native": (403, "permission_denied")}
_PK_URL = {"browser": (404, "not_found"), "native": (404, "not_found")}
_UNIT = "makerspaces.MemberUnit"
_UNIT_GATES = ("membership", "membership.units")


def _new_unit(world, parent=None, archived=False):
    from django.utils import timezone

    from apps.makerspaces.models_member_units import MemberUnit

    tag = uuid4().hex[:5].upper()
    return MemberUnit.objects.create(
        makerspace=world.space, parent=parent, name=f"Census {tag}", slug=f"census-{tag.lower()}", code=f"C{tag[:4]}",
        level=parent.level + 1 if parent else 0, path=f"{parent.path if parent else '/'}C{tag[:4]}/",
        archived_at=timezone.now() if archived else None)


def units_on(world):
    enable_features(world, "membership.units")
    return {}


def unit_movable(world):
    enable_features(world, "membership.units")
    world.census_parent = _new_unit(world).pk
    return {"pk": _new_unit(world).pk}


def unit_live(world):
    enable_features(world, "membership.units")
    return {"pk": _new_unit(world).pk}


def unit_archived(world):
    enable_features(world, "membership.units")
    return {"pk": _new_unit(world, archived=True).pk}


register("apps.admin_api.views_member_units.MemberUnitListView", "POST", Effect(
    audit=("member_unit.created",), tables=(_UNIT,), rows={_UNIT: {"name": "name"}}, scope={_UNIT: {"makerspace": "space"}},
    values={"name": "Census unit"}, after={_UNIT: {"level": 0}}, status=201,
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.member_units.create_unit"),
    actions=("manage_member_units",), gates=_UNIT_GATES, setup=units_on, outsider=_SPACE_URL,
))

register("apps.admin_api.views_member_units.MemberUnitMoveView", "POST", Effect(
    audit=("member_unit.moved",), tables=(_UNIT,), rows={_UNIT: {}}, scope={_UNIT: {"makerspace": "space"}},
    values={"parent_id": lambda world: world.census_parent}, after={_UNIT: {"level": 1}}, idempotent=True,
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.member_units.move_unit"),
    actions=("manage_member_units",), gates=_UNIT_GATES, setup=unit_movable, outsider=_SPACE_URL,
))

register("apps.admin_api.views_member_units.MemberUnitArchiveView", "POST", Effect(
    audit=("member_unit.archived",), tables=(_UNIT,), rows={_UNIT: {}}, scope={_UNIT: {"makerspace": "space"}},
    after={_UNIT: {"archived_at": "set"}}, bodyless=True, object_keys=("pk",),
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.member_units.archive_unit"),
    actions=("manage_member_units",), gates=_UNIT_GATES, setup=unit_live, outsider=_SPACE_URL,
))

register("apps.admin_api.views_member_units.MemberUnitRestoreView", "POST", Effect(
    audit=("member_unit.restored",), tables=(_UNIT,), rows={_UNIT: {}}, scope={_UNIT: {"makerspace": "space"}},
    after={_UNIT: {"archived_at": None}}, bodyless=True, object_keys=("pk",),
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.member_units.restore_unit"),
    actions=("manage_member_units",), gates=_UNIT_GATES, setup=unit_archived, outsider=_SPACE_URL,
))

_TITLE = "makerspaces.MembershipTitle"
_LINK = "makerspaces.MembershipInviteLink"


def titles_on(world):
    enable_features(world, "membership.titles")
    return {}


def links_on(world):
    enable_features(world, "membership.admission_tools")
    return {}


def link_live(world):
    from apps.makerspaces.models import MembershipInviteLink

    enable_features(world, "membership.admission_tools")
    link = MembershipInviteLink.objects.create(
        makerspace=world.space, code_digest=uuid4().hex + uuid4().hex, label="Census link", max_uses=1, created_by=world.actor)
    return {"pk": link.pk}


def title_assignable(world):
    from apps.makerspaces.models import MakerspaceMembership, MembershipTitle

    enable_features(world, "membership.titles")
    world.census_title = MembershipTitle.objects.create(makerspace=world.space, name=f"Census {uuid4().hex[:6]}").pk
    return {"pk": MakerspaceMembership.objects.get(user=world.member, makerspace=world.space).pk}


register("apps.admin_api.views_membership_desk.MembershipTitleListView", "POST", Effect(
    audit=("membership.title_created",), tables=(_TITLE,), rows={_TITLE: {"name": "name"}}, scope={_TITLE: {"makerspace": "space"}},
    values={"name": "Census title"}, status=201, sources=("apps.makerspaces.membership_features.membership_feature_on",
                                                            "apps.makerspaces.membership_titles.save_title"),
    actions=("manage_members",), gates=("membership", "membership.titles"), setup=titles_on, outsider=_SPACE_URL,
))

register("apps.admin_api.views_membership_desk.InviteLinkListView", "POST", Effect(
    audit=("membership.invite_link_created",), tables=(_LINK,), rows={_LINK: {"label": "label", "max_uses": "max_uses"}},
    scope={_LINK: {"makerspace": "space"}}, values={"label": "Census link", "max_uses": 3}, status=201,
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.membership_invite_links.create_link"),
    actions=("manage_members",), gates=("membership", "membership.admission_tools"), setup=links_on, outsider=_SPACE_URL,
))

register("apps.admin_api.views_membership_desk.InviteLinkRevokeView", "POST", Effect(
    audit=("membership.invite_link_revoked",), tables=(_LINK,), rows={_LINK: {}}, scope={_LINK: {"makerspace": "space"}},
    after={_LINK: {"revoked_at": "set"}}, bodyless=True, object_keys=("pk",),
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.membership_invite_links.revoke_link"),
    actions=("manage_members",), gates=("membership",), setup=link_live, outsider=_PK_URL,
))

register("apps.admin_api.views_membership_records.MembershipTitleAssignmentsView", "POST", Effect(
    audit=("membership.title_assigned",), tables=("makerspaces.MembershipTitleAssignment",),
    rows={"makerspaces.MembershipTitleAssignment": {}}, scope={"makerspaces.MembershipTitleAssignment": {"makerspace": "space"}},
    values={"title_id": lambda world: world.census_title}, idempotent=True,
    sources=("apps.makerspaces.membership_features.membership_feature_on", "apps.makerspaces.membership_titles.assign"),
    actions=("manage_members",), gates=("membership",), setup=title_assignable, outsider=_PK_URL,
))


