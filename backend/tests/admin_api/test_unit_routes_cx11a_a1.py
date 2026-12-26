"""A1 unit links and import-review routes; 481/494/524 standing, 517/520 ordering."""
import pytest

from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

CASES = (
    ("admin-member-unit-move", "post", "member_unit.moved"),
    ("admin-membership-unit", "get", ""),
    ("admin-membership-unit", "put", "membership.unit_changed"),
    ("admin-plan-units", "get", ""),
    ("admin-plan-units", "put", "membership_plan.units_changed"),
    ("admin-staff-unit-scope", "put", "staff.unit_scope_changed"),
    ("admin-member-import-reviews", "get", ""),
    ("admin-member-import-review-approve", "post", "member_unit.import_reviewed"),
    ("admin-member-import-review-reject", "post", "member_unit.import_reviewed"),
)
PARAMETERS = [(case, switch) for case in CASES for switch in (
    ("membership", "member_accounts", "membership.units", "membership.unit_scoped_staff")
    if case[0] == "admin-staff-unit-scope" else ("membership", "member_accounts", "membership.units"))]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case,switch", PARAMETERS)
def test_unit_route_retains_assignments_and_refuses_fresh_and_replayed_commands(case, switch, native):
    world = setup(native)
    space, actor, _, _, memberships = world
    name, method, audit = case
    parent = model("MemberUnit").objects.create(makerspace=space, name="Retained parent", slug="parent",
                                               code="ROOT", path="/ROOT/")
    commands = []
    for i, membership in enumerate(memberships):
        unit = model("MemberUnit").objects.create(makerspace=space, name=f"Retained unit {i}", slug=f"unit-{i}",
            code=f"U{i}", path=f"/U{i}/")
        plan = model("MembershipPlan").objects.create(makerspace=space, name=f"Retained plan {i}",
            slug=f"plan-{i}", interval="monthly", amount=0)
        imported = model("ImportedMember").objects.create(makerspace=space, name=f"Pending {i}",
            email=f"pending-{i}@example.test", status="record_only")
        review = model("ImportedMemberUnit").objects.create(makerspace=space, imported=imported,
            unit=unit, review_status="pending")
        kwargs, body = {"makerspace_id": space.pk}, {}
        if name == "admin-member-unit-move":
            kwargs["pk"], body = unit.pk, {"parent_id": parent.pk}
        elif name == "admin-membership-unit":
            kwargs["membership_id"], body = membership.pk, {"unit_id": unit.pk}
            if method == "get":
                model("MembershipUnit").objects.create(makerspace=space, membership=membership, unit=unit)
        elif name == "admin-plan-units":
            kwargs["plan_id"], body = plan.pk, {"unit_ids": [unit.pk]}
            if method == "get":
                model("PlanUnit").objects.create(makerspace=space, plan=plan, unit=unit)
        elif name == "admin-staff-unit-scope":
            staff = make_staff(space, username=f"a1-scoped-{i}", role_slug="event_manager", access_status="active")
            target = model("MakerspaceMembership").staff_tracks.get(makerspace=space, user=staff)
            kwargs["membership_id"], body = target.pk, {"unit_id": unit.pk}
        elif name != "admin-member-import-reviews":
            kwargs["imported_id"] = imported.pk

        def inspect(response, unit=unit, plan=plan, imported=imported, review=review,
                    membership=membership, kwargs=kwargs):
            data = response.data
            if name == "admin-member-unit-move":
                unit.refresh_from_db()
                assert (data["id"], unit.parent_id, unit.level, unit.path) == (
                    unit.pk, parent.pk, 1, f"/ROOT/{unit.code}/")
            elif name == "admin-membership-unit":
                saved = model("MembershipUnit").objects.get(membership=membership)
                assert (data["membership_id"], data["unit"]["id"], saved.unit_id) == (
                    membership.pk, unit.pk, unit.pk)
            elif name == "admin-plan-units":
                assert data == {"unit_ids": [unit.pk]}
                assert list(model("PlanUnit").objects.filter(plan=plan).values_list("unit_id", flat=True)) == [unit.pk]
            elif name == "admin-staff-unit-scope":
                saved = model("StaffUnitScope").objects.get(membership_id=kwargs["membership_id"])
                assert (data["membership_id"], data["unit"]["id"], saved.unit_id) == (
                    kwargs["membership_id"], unit.pk, unit.pk)
                from apps.makerspaces.member_unit_scope import unit_paths_for
                assert unit_paths_for(saved.membership.user, space.pk) == [unit.path]
            elif name == "admin-member-import-reviews":
                assert data["count"] == 2 and data["next"] is None
                data = data["results"]
                assert {r["id"] for r in data} == set(model("ImportedMember").objects.values_list("pk", flat=True))
                assert len(data) == 2
                assert [(r["review_status"], r["name"], r["email"]) for r in data] == [
                    ("pending", f"Pending {i}", f"pending-{i}@example.test") for i in range(2)]
            else:
                review.refresh_from_db()
                imported.refresh_from_db()
                state = "approved" if name.endswith("approve") else "rejected"
                assert data == {"id": imported.pk, "review_status": state, "invited": state == "approved"}
                assert review.review_status == state
                assert review.reviewed_at is not None
                if state == "approved":
                    assert imported.status == "invited"
                    invitation = imported.invitation
                    assert (invitation.invite_email, invitation.user_id, invitation.state) == (
                        imported.email, None, "invited")
                    assert model("MembershipRequestUnit").objects.get(request=invitation).unit_id == unit.pk
                else:
                    assert (imported.status, imported.invitation_id) == ("cancelled", None)
        commands.append(Command(name, method, kwargs, body if method != "get" else {}, inspect, audit=audit,
            off_feature="membership.unit_scoped_staff" if name == "admin-staff-unit-scope" else ""))
    cycle(world, native, switch, commands)
