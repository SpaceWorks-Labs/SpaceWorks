"""Membership tracks: fail-closed managers, per-track status, role writes, manager guard."""

import ast
from pathlib import Path

import pytest
from rest_framework.exceptions import PermissionDenied, ValidationError

import apps.makerspaces
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.role_membership_writes import replace_membership_roles

from .ua1_helpers import community, person, platform, space, staff_row

pytestmark = pytest.mark.django_db
APPS_DIR = Path(apps.makerspaces.__file__).resolve().parent.parent
# Whole-tenant capture, restore, export, purge and the managers themselves may read
# every track; everything else picks one track explicitly.
ALL_TRACKS_ALLOWLIST = ("backup/", "tenant_migration/", "data_export/", "makerspaces/lifecycle_purge",
                        "makerspaces/membership_managers.py", "makerspaces/models_memberships.py",
                        # One account per person (U-A1): the person's PROFILE, its images, share cache and the
                        # member-unit row lookups read the person's whole relation to a space, never authority.
                        "makerspaces/account_profile", "makerspaces/member_unit_assign.py",
                        "makerspaces/member_unit_scope.py", "makerspaces/profile_image",
                        "makerspaces/public_profile_cache.py", "makerspaces/public_profile_share.py",
                        # Membership PRESENCE in one makerspace (decision 63: staff live on the staff track, so
                        # both tracks count) - a payment subject, or an incident reporter/assignee. Each read is
                        # filtered by makerspace and decides no authority.
                        "payments/subject_validation.py", "maintenance/incidents/",
                        # Decision 960 lanes. Authority-summary notices find the spaces a person's retained rows (either
                        # track) touch, to pick whom to tell; the activity feed resolves a member id from an audit row to
                        # a user id for the page link (filtered by the row's makerspace); a grouping value attaches to
                        # the membership row itself after `unit_scope.require_member_in_scope` (same as member_unit_assign).
                        "accounts/authority_summary_notices.py", "audit/views_activity.py", "groupings/assign.py",
                        # Presence, never authority (decision 63): a person's own showcase-image key is vetted against
                        # their relation to the space (sibling of profile_images), and the own-application export
                        # (CEN-AE defect 3) only asks whether the caller has ANY row in the space before it exports.
                        "makerspaces/showcase_images.py", "makerspaces/views_admission.py",
                        # Which spaces to lock before a person's tracks change, and which spaces' logs hold the receipt
                        # of a password a superadmin reset. Neither grants anything.
                        "accounts/transition_services.py", "admin_api/services_user_access.py",
                        # A name search in the log: either track names a person, rbac and the name rule then narrow it.
                        "audit/person_filter.py",
                        # A person is at the event as member or as staff: active rows of either track, presence only.
                        "events/person_admission.py",
                        # Locks every row that carries the actor's authority in the one space before a payout step.
                        "payments/event_payouts/transactions.py")


def test_default_manager_and_reverse_relations_are_community_only():
    makerspace, user = space("tracks"), person("tracks")
    member = community(user, makerspace)
    staff = staff_row(user, makerspace, "inventory_manager")
    assert list(MakerspaceMembership.objects.filter(user=user)) == [member]
    assert list(user.makerspace_memberships.all()) == [member]
    assert list(makerspace.memberships.filter(user=user)) == [member]
    assert list(MakerspaceMembership.staff_tracks.filter(user=user)) == [staff]
    assert MakerspaceMembership.track_manager("staff").get(pk=staff.pk) == staff
    assert MakerspaceMembership.all_tracks.filter(user=user).count() == 2


def test_status_is_per_track():
    makerspace, user = space("status"), person("status")
    member = community(user, makerspace)
    staff = staff_row(user, makerspace, "event_manager", status="revoked")
    assert member.status == "active" and staff.status == "revoked"


def test_role_writes_follow_the_track():
    makerspace, user, root = space("writes"), person("writes"), platform()
    member = community(user, makerspace)
    with pytest.raises(ValidationError):
        replace_membership_roles(membership=member, roles=[makerspace.roles.get(slug="event_manager")],
                                 actor=root, reason="test")
    staff = staff_row(user, makerspace, "event_manager")
    with pytest.raises(ValidationError):
        replace_membership_roles(membership=staff, roles=[makerspace.roles.get(slug="member")],
                                 actor=root, reason="test")
    changes = replace_membership_roles(
        membership=staff, roles=[makerspace.roles.get(slug=slug) for slug in ("event_manager", "booking_manager")],
        actor=root, reason="test")
    assert changes["after"] == ["event_manager", "booking_manager"]


def test_only_the_superadmin_changes_a_space_manager_row():
    makerspace, manager, other = space("sm"), person("sm"), person("sm-other")
    peer = staff_row(person("peer"), makerspace, "space_manager")
    row = staff_row(manager, makerspace, "event_manager")
    sm_role = makerspace.roles.get(slug="space_manager")
    with pytest.raises(PermissionDenied) as caught:
        replace_membership_roles(membership=row, roles=[sm_role], actor=peer.user, reason="test")
    assert caught.value.get_codes() == "space_manager_superadmin_only"
    with pytest.raises(PermissionDenied):
        replace_membership_roles(membership=peer, roles=[makerspace.roles.get(slug="event_manager")],
                                 actor=other, reason="test")
    replace_membership_roles(membership=row, roles=[sm_role], actor=platform(), reason="test")


def _all_tracks_sites():
    sites = []
    for path in APPS_DIR.rglob("*.py"):
        relative = path.relative_to(APPS_DIR).as_posix()
        if "migrations" in path.parts or relative.startswith(ALL_TRACKS_ALLOWLIST):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            receiver = getattr(node.value, "id", None) or getattr(node.value, "attr", None)
            if node.attr == "all_tracks" or (
                    node.attr == "_base_manager" and receiver == "MakerspaceMembership"):
                sites.append(f"{relative}:{node.lineno}")
    return sites


def test_unfiltered_membership_reads_stay_inside_the_allowlist():
    assert _all_tracks_sites() == []
