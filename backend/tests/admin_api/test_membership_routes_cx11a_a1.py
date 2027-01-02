"""A1 membership admin effects, not serializer-error stand-ins (481/494/517/520/524)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.admin_api.route_helpers_cx11a_a1 import Command, cycle, model, role, setup

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]

CASES = (
    ("admin-membership-admission", "get", "", ""),
    ("admin-membership-admission", "patch", "", "membership.admission_settings_updated"),
    ("admin-membership-capabilities", "patch", "", "membership.can_verify_changed"),
    ("admin-membership-verify", "post", "", "membership.verified"),
    ("admin-membership-unverify", "post", "", "membership.unverified"),
    ("admin-invitation-requests", "get", "", ""),
    ("admin-invitation-request-invite", "post", "", "invitation_request.invited"),
    ("admin-invitation-request-decline", "post", "", "invitation_request.declined"),
    ("admin-membership-invitations", "post", "", "membership.invited"),
    ("admin-membership-request-approve", "post", "", "membership.approved"),
    ("admin-membership-request-revoke", "post", "", "membership.revoked"),
    ("admin-membership-plans", "post", "", "membership_plan.created"),
    ("admin-membership-terms", "post", "", "membership.term_created"),
    ("admin-membership-term-cancel", "post", "", "membership.term_cancelled"),
    ("admin-membership-titles", "get", "titles", ""),
    ("admin-membership-titles", "post", "titles", "membership.title_created"),
    ("admin-membership-erasure-approve", "post", "erasure", "membership.erasure_approved"),
    ("admin-membership-extend", "post", "renewal_desk", "membership.extended"),
    ("admin-membership-renewal-reminders", "post", "renewal_desk", "membership.renewal_reminder_sent"),
    ("admin-membership-join-requests-bulk-decide", "post", "admission_tools", "membership.bulk_decided"),
)
PARAMETERS = [(case, key) for case in CASES for key in (
    ("membership", "member_accounts", "membership." + case[2]) if case[2]
    else ("membership", "member_accounts", "membership.public_plans") if case[0] == "admin-membership-plans"
    else ("membership", "member_accounts"))]


def commands_for(world, name, method, feature, audit):
    space, actor, _, _, memberships = world
    member_role = role(space)
    plan = model("MembershipPlan").objects.create(makerspace=space, name="Seed plan", slug="seed-plan",
        interval="monthly", amount=0, currency="inr")
    title = model("MembershipTitle").objects.create(makerspace=space, name="Retained title")
    commands = []
    for i, membership in enumerate(memberships):
        now = timezone.now()
        kwargs, body, status = {"makerspace_id": space.pk}, {}, 200
        applicant = model("User", "accounts").objects.create_user(username=f"a1-applicant-{i}",
            email=f"a1-applicant-{i}@example.test", access_status="active")
        request = model("MembershipRequest").objects.create(makerspace=space, user=applicant,
            requested_by=applicant, invite_email=applicant.email, kind="request", state="requested")
        lead = model("InvitationRequest").objects.create(makerspace=space, name=f"Lead {i}",
            email=f"a1-lead-{i}@example.test")
        term = None
        if name in {"admin-membership-term-cancel", "admin-membership-extend", "admin-membership-renewal-reminders"}:
            term = model("MembershipTerm").objects.create(membership=membership, plan=plan,
                starts_at=now - timedelta(days=20), ends_at=now + timedelta(days=5), price=0, currency="inr")
        if name == "admin-membership-admission" and method == "patch":
            body = {"request_expiry_days": 45 + i}
        elif name == "admin-membership-capabilities":
            kwargs, body = {"pk": membership.pk}, {"can_verify": True}
        elif name in {"admin-membership-verify", "admin-membership-unverify"}:
            kwargs = {"pk": membership.pk}
            if name.endswith("unverify"):
                type(membership).objects.filter(pk=membership.pk).update(verified_at=now)
        elif name in {"admin-invitation-request-invite", "admin-invitation-request-decline"}:
            kwargs = {"pk": lead.pk}
            body = {"role_id": member_role.pk} if name.endswith("invite") else {}
        elif name == "admin-membership-invitations":
            body, status = {"invite_email": f"a1-invited-{i}@example.test", "role_id": member_role.pk}, 201
        elif name in {"admin-membership-request-approve", "admin-membership-request-revoke"}:
            kwargs = {"pk": request.pk}
            body = {"role_id": member_role.pk} if name.endswith("approve") else {"reason": "Desk decline"}
        elif name == "admin-membership-plans":
            body, status = {"name": f"Created plan {i}", "slug": f"created-plan-{i}", "interval": "monthly",
                            "amount": "0.000", "currency": "inr"}, 201
        elif name == "admin-membership-terms":
            kwargs, body, status = {"pk": membership.pk}, {"plan_id": plan.pk}, 201
        elif name == "admin-membership-term-cancel":
            kwargs = {"pk": term.pk}
        elif name == "admin-membership-titles" and method == "post":
            body, status = {"name": f"Created title {i}"}, 201
        elif name == "admin-membership-erasure-approve":
            erasure = model("MembershipErasureRequest").objects.create(makerspace=space, membership=membership)
            kwargs, body = {"pk": erasure.pk}, {"note": "Reviewed erasure"}
        elif name == "admin-membership-extend":
            kwargs, body = {"pk": membership.pk}, {"days": 7, "reason": "Desk concession"}
        elif name == "admin-membership-renewal-reminders":
            body = {"membership_ids": [membership.pk]}
        elif name == "admin-membership-join-requests-bulk-decide":
            body = {"request_ids": [request.pk], "decision": "reject", "reason": "Desk decline"}

        def inspect(response, membership=membership, request=request, lead=lead, term=term,
                    body=body, i=i, now=now, kwargs=kwargs):
            data = response.data
            if name == "admin-membership-admission":
                if method == "patch":
                    saved = model("MakerspaceMembershipSettings").objects.get(makerspace=space)
                    assert (data["request_expiry_days"], saved.request_expiry_days) == (45 + i, 45 + i)
                    assert saved.configured is True
                else:
                    assert data["configured"] is False
                    assert data["joining_fee"] == "0.00"
            elif name == "admin-membership-capabilities":
                membership.refresh_from_db()
                assert (data["id"], data["can_verify"], membership.can_verify) == (membership.pk, True, True)
            elif name in {"admin-membership-verify", "admin-membership-unverify"}:
                membership.refresh_from_db()
                expected = name.endswith("unverify")
                assert data["id"] == membership.pk
                assert (membership.verified_at is None) is expected
            elif name == "admin-invitation-requests":
                assert {row["id"] for row in data["results"]} == set(model("InvitationRequest").objects.values_list("pk", flat=True))
                assert data["count"] == 2
            elif name in {"admin-invitation-request-invite", "admin-invitation-request-decline"}:
                lead.refresh_from_db()
                state = "invited" if name.endswith("invite") else "declined"
                assert (data["id"], data["status"], lead.status, lead.handled_by_id) == (lead.pk, state, state, actor.pk)
                if state == "invited":
                    invitation = model("MembershipRequest").objects.get(makerspace=space, invite_email=lead.email)
                    assert (invitation.user_id, invitation.kind, invitation.state, invitation.assigned_role_id) == (
                        None, "invite", "invited", member_role.pk)
            elif name == "admin-membership-invitations":
                saved = model("MembershipRequest").objects.get(pk=data["id"])
                assert (saved.invite_email, saved.kind, saved.state, saved.user_id) == (
                    body["invite_email"], "invite", "invited", None)
            elif name == "admin-membership-request-approve":
                request.refresh_from_db()
                saved = model("MakerspaceMembership").objects.get(pk=data["id"])
                assert (request.state, saved.user_id, saved.status, saved.assigned_role_id) == (
                    "active", request.user_id, "active", member_role.pk)
            elif name in {"admin-membership-request-revoke", "admin-membership-join-requests-bulk-decide"}:
                request.refresh_from_db()
                assert request.state == "revoked"
                if name.endswith("bulk-decide"):
                    assert data == [{"id": request.pk, "ok": True, "code": ""}]
                else:
                    assert (data["id"], data["state"]) == (request.pk, "revoked")
            elif name == "admin-membership-plans":
                saved = model("MembershipPlan").objects.get(pk=data["id"])
                assert (saved.name, saved.amount, saved.currency) == (body["name"], 0, "inr")
            elif name == "admin-membership-titles":
                if method == "get":
                    assert [row["id"] for row in data] == [title.pk]
                else:
                    assert model("MembershipTitle").objects.get(pk=data["id"]).name == body["name"]
            elif name == "admin-membership-erasure-approve":
                saved = model("MembershipErasureRequest").objects.get(pk=kwargs["pk"])
                membership.refresh_from_db()
                assert (data["id"], saved.status, membership.status) == (saved.pk, "approved", "revoked")
                assert model("User", "accounts").objects.filter(pk=membership.user_id, is_active=True).count() == 1
            elif name == "admin-membership-renewal-reminders":
                assert data == {"sent": [membership.pk], "skipped": []}
            else:
                saved = model("MembershipTerm").objects.get(pk=data["id"])
                assert (saved.membership_id, saved.plan_id) == (membership.pk, plan.pk)
                if name.endswith("term-cancel"):
                    assert (saved.pk, saved.status) == (term.pk, "cancelled")
                elif name.endswith("extend"):
                    assert (saved.pk, saved.ends_at) == (term.pk, term.ends_at + timedelta(days=7))
                else:
                    assert (saved.price, saved.currency, saved.status) == (0, "inr", "active")
                    assert model("Payment", "payments").objects.filter(member=membership.user).count() == 0
        commands.append(Command(name, method, kwargs, body, inspect, status, audit))
    return commands


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("case,switch", PARAMETERS)
def test_membership_admin_route_retains_effect_refuses_replay_and_restores(case, switch, native):
    world = setup(native)
    off = (403, "feature_disabled") if switch == "membership.public_plans" else None
    cycle(world, native, switch, commands_for(world, *case), off=off)


@pytest.mark.parametrize("native", [False, True])
def test_request_revocation_audits_once_and_replay_does_not_write(native):
    from apps.makerspaces.membership_revocation import revoke_request
    from tests.modules.test_switch_matrix_objects_ev_support import no_writes
    world = setup(native)
    space, actor, client, _, _ = world
    command = commands_for(world, "admin-membership-request-revoke", "post", "", "membership.revoked")[0]
    response = command.send(client)
    from tests.modules.switch_matrix_object_helpers import response_pair
    assert response_pair(response) == (200, None)
    row = model("MembershipRequest").objects.get(pk=command.kwargs["pk"])
    logs = model("AuditLog", "audit").objects.filter(makerspace=space, actor=actor,
        action="membership.revoked", target_id=str(row.pk))
    assert list(logs.values_list("action", "meta")) == [
        ("membership.revoked", {"from_state": "requested", "to_state": "revoked"})]
    retained = model("MembershipRequest").objects.filter(pk=row.pk).values().get()
    history = list(logs.values())
    with no_writes():
        assert revoke_request(actor, row).pk == row.pk
    assert model("MembershipRequest").objects.filter(pk=row.pk).values().get() == retained
    assert list(logs.values()) == history
