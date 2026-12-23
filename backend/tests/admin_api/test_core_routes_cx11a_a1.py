"""A1 core RBAC, identity and legal evidence survive optional modules (plan A7, 494)."""
import pytest

from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, role, setup
from tests.events.checkin_helpers import make_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

CASES = (
    ("admin-financial-year", "get", ""),
    ("admin-financial-year", "put", "makerspace.financial_year_updated"),
    ("admin-makerspace-waiver", "get", ""),
    ("admin-makerspace-waiver", "put", "makerspace.waiver_published"),
    ("admin-membership-list-create", "get", ""),
    ("admin-membership-list-create", "post", "staff.created"),
    ("admin-membership-role-assign", "patch", "staff.roles_changed"),
    ("admin-membership-role-m2", "patch", "membership.role_changed"),
    ("admin-membership-revoke-m2", "post", "membership.revoked"),
    ("admin-membership-waiver-witness", "post", "membership.waiver_witnessed"),
    ("admin-membership-machine-scope", "get", ""),
    ("admin-membership-machine-scope", "put", "staff.machine_scope_changed"),
    ("admin-role-list-create", "get", ""),
    ("admin-memberships-roster", "get", ""),
    ("admin-walk-in-member-create", "get", ""),
    ("admin-walk-in-member-create", "post", "member.walk_in_created"),
    ("admin-member-claim-code-list-create", "get", ""),
    ("admin-member-claim-code-list-create", "post", "member.claim_code_issued"),
    ("admin-member-claim-code-revoke", "post", "member.claim_code_revoked"),
)
PARAMETERS = [(case, switch) for case in CASES for switch in (
    ("membership", "member_accounts", "machines") if case[0] == "admin-membership-machine-scope"
    else ("membership", "finance.ledger") if case[0] == "admin-financial-year"
    else ("membership", "member_accounts"))]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case,switch", PARAMETERS)
def test_core_admin_route_keeps_authorized_effect_on_off_and_restored(case, switch, native):
    world = setup(native)
    space, actor, _, _, memberships = world
    third = make_member(space, username="a1-third-member")
    memberships.append(model("MakerspaceMembership").objects.get(makerspace=space, user=third))
    name, method, audit = case
    member_role = role(space)
    waiver = model("MakerspaceWaiver").objects.create(makerspace=space, version="seed", body="Retained legal text")
    # Pin the legacy core walk-in branch deliberately; guest-pass admission is covered separately.
    model("GuestPassPolicy").objects.create(makerspace=space, walk_in_registration_creates="membership")
    machine_type = model("MachineType", "machines").objects.create(makerspace=space, name="Scope machine type", slug="a1-type")
    commands = []
    for i, membership in enumerate(memberships):
        kwargs, body, status = {"makerspace_id": space.pk}, {}, 200
        claim, target = None, None
        if name == "admin-financial-year" and method == "put":
            body = {"financial_year_start_month": i + 7}
        elif name == "admin-makerspace-waiver" and method == "put":
            body = {"version": f"desk-{i}", "body": f"Retained waiver text {i}"}
        elif name == "admin-membership-list-create" and method == "post":
            body, status = {"username": f"a1-created-person-{i}", "email": f"a1-created-{i}@example.test",
                            "role_id": member_role.pk}, 201
        elif name in {"admin-membership-role-assign", "admin-membership-role-m2", "admin-membership-machine-scope"}:
            staff = make_staff(space, username=f"a1-role-target-{i}", role_slug="machine_manager", access_status="active")
            target = model("MakerspaceMembership").staff_tracks.get(user=staff, makerspace=space)
            if name == "admin-membership-role-m2":
                kwargs = {"pk": target.pk}
            else:
                kwargs["membership_id"] = target.pk
            body = {"role_id": role(space, "event_manager").pk}
            if name == "admin-membership-machine-scope":
                body = {"machine_type_ids": [machine_type.pk], "machine_ids": []} if method == "put" else {}
                if method == "get":
                    model("MembershipMachineTypeScope", "machines").objects.create(membership=target, machine_type=machine_type)
        elif name in {"admin-membership-revoke-m2", "admin-membership-waiver-witness"}:
            kwargs = {"pk": membership.pk}
            if name.endswith("revoke-m2"):
                body = {"reason": "Desk revocation"}
        elif name == "admin-memberships-roster":
            kwargs, body = {}, {"makerspace_id": space.pk}
        elif name == "admin-walk-in-member-create" and method == "post":
            body, status = {"display_name": f"A1 walk-in {i}"}, 201
        elif name.startswith("admin-member-claim-code"):
            user = membership.user
            user.is_walk_in = True
            user.set_unusable_password()
            user.email_verified_at = None
            user.save(update_fields=["is_walk_in", "password", "email_verified_at"])
            if method == "get" or name.endswith("revoke"):
                from apps.accounts.services_claim import issue_claim_code
                claim = issue_claim_code(actor=actor, makerspace_id=space.pk, membership_id=membership.pk).claim
            if name.endswith("revoke"):
                kwargs["claim_id"] = claim.pk
            elif method == "post":
                body, status = {"membership_id": membership.pk}, 201

        def inspect(response, membership=membership, body=body, claim=claim, target=target, i=i):
            data = response.data
            if name == "admin-financial-year":
                space.refresh_from_db()
                month = body.get("financial_year_start_month", 4)
                assert data["financial_year_start_month"] == space.financial_year_start_month == month
                from apps.makerspaces.financial_year import fy_bounds
                from apps.makerspaces.local_time import local_now
                start, end = fy_bounds(space, local_now(space).date())
                assert (data["current_start"], data["current_end"]) == (start.isoformat(), end.isoformat())
                assert start.month == month
            elif name == "admin-makerspace-waiver":
                if method == "get":
                    assert data == {"has_waiver": True, "version": "seed", "body": waiver.body}
                else:
                    saved = model("MakerspaceWaiver").objects.get(makerspace=space, is_active=True)
                    assert (saved.body, saved.version, data) == (body["body"], body["version"],
                        {"has_waiver": True, "version": body["version"]})
                    assert model("MakerspaceWaiver").objects.filter(pk=waiver.pk).count() == 1
            elif name == "admin-membership-list-create":
                if method == "get":
                    assert {r["id"] for r in data["results"]} == {m.pk for m in memberships}
                    assert data["count"] == len(data["results"]) == 3
                else:
                    saved = model("MakerspaceMembership").objects.get(pk=data["id"])
                    assert (saved.user.username, saved.assigned_role_id, saved.status, saved.track) == (
                        body["username"], member_role.pk, "active", "community")
            elif name in {"admin-membership-role-assign", "admin-membership-role-m2"}:
                target.refresh_from_db()
                assert (data["id"], target.assigned_role_id, target.track) == (target.pk, body["role_id"], "staff")
                from apps.accounts.rbac_roles import membership_roles
                assert [r.pk for r in membership_roles(target)] == [body["role_id"]]
            elif name == "admin-membership-revoke-m2":
                membership.refresh_from_db()
                assert (data["id"], membership.status, membership.revocation_reason) == (
                    membership.pk, "revoked", body["reason"])
                assert membership.revoked_at is not None
            elif name == "admin-membership-waiver-witness":
                membership.refresh_from_db()
                assert (data["membership_id"], membership.witnessed_waiver_id, membership.witnessed_by_id) == (
                    membership.pk, waiver.pk, actor.pk)
                assert membership.witnessed_at is not None
            elif name == "admin-membership-machine-scope":
                assert (data["membership_id"], data["scoping_applies"], data["machine_type_ids"]) == (
                    target.pk, True, [machine_type.pk])
                from apps.machines.member_scope_services import current_scope
                assert current_scope(target) == [machine_type.pk]
            elif name == "admin-role-list-create":
                assert {r["id"] for r in data} == set(model("MakerspaceRole").objects.filter(
                    makerspace=space).values_list("pk", flat=True))
                assert len(data) == 10
            elif name == "admin-memberships-roster":
                assert (data["count"], {r["id"] for r in data["results"]}) == (3, {m.pk for m in memberships})
            elif name == "admin-walk-in-member-create":
                if method == "get":
                    assert (data["join_mode"], data["application_schema"], data["default_plan"]) == ("open", None, None)
                else:
                    user = model("User", "accounts").objects.get(pk=data["user_id"])
                    assert (user.display_name, user.is_walk_in, user.has_usable_password(), user.email_verified_at) == (
                        body["display_name"], True, False, None)
                    assert model("MakerspaceMembership").objects.get(makerspace=space, user=user).status == "active"
            elif name.endswith("revoke"):
                claim.refresh_from_db()
                assert data["id"] == claim.pk
                assert (claim.revoked_at is not None, claim.revoked_by_id) == (True, actor.pk)
            elif method == "get":
                assert {r["id"] for r in data} == set(model("MemberClaimCode", "accounts").objects.values_list("pk", flat=True))
                assert len(data) == 3
                assert all("code" not in r and "code_digest" not in r for r in data)
            else:
                saved = model("MemberClaimCode", "accounts").objects.get(pk=data["id"])
                from apps.accounts.services_claim import _digest
                assert (saved.membership_id, saved.issued_by_id, saved.code_digest) == (
                    membership.pk, actor.pk, _digest(data["code"]))
                assert data["code"] not in saved.code_digest
        command = Command(name, method, kwargs, body, inspect, status, audit)
        # The witness route's pre-733 pin (494: 403 for a foreign existing subject) is retired: 733 gives a caller with no
        # staff standing in the subject's space the missing-row 404, and 1169 authorizes before the body is read.
        commands.append(command)
    cycle(world, native, switch, commands, core=True)
    if name == "admin-makerspace-waiver" and method == "put":
        assert list(model("MakerspaceWaiver").objects.filter(makerspace=space).order_by("pk").values_list(
            "version", "body", "is_active")) == [("seed", "Retained legal text", False),
            ("desk-0", "Retained waiver text 0", False), ("desk-1", "Retained waiver text 1", False),
            ("desk-2", "Retained waiver text 2", True)]
