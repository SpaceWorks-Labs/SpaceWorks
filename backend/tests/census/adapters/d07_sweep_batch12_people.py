"""Staff card, invitation and role subjects for the role matrix."""
from uuid import uuid4


CARD_LIST = ("admin-staff-cards", "GET")
CARD_ISSUE = ("admin-staff-cards", "POST")
CARD_JOBS = ("admin-staff-card-jobs", "GET")
CUTOUTS = {("admin-staff-card-photo-cutout", method) for method in ("DELETE", "PATCH", "POST")}
CARDS = CUTOUTS | {CARD_LIST, CARD_ISSUE, CARD_JOBS}
INVITE_LIST = ("admin-staff-invitations", "GET")
INVITE_RESEND = ("admin-staff-invitation-resend", "POST")
INVITE_REVOKE = ("admin-staff-invitation-revoke", "POST")
BULK_INVITE = ("admin-staff-roles-bulk-invite", "POST")
INVITATIONS = {INVITE_LIST, INVITE_RESEND, INVITE_REVOKE, BULK_INVITE}
CHANGE = ("admin-staff-roles-detail", "PATCH")
RESTORE = ("admin-staff-roles-restore", "POST")
REVOKE = ("admin-staff-roles-revoke", "POST")
ROLE_CHANGES = {CHANGE, RESTORE, REVOKE}
RESET = ("admin-user-reset-password", "POST")
CASES = CARDS | INVITATIONS | ROLE_CHANGES | {RESET}
PII_PROJECTIONS = ROLE_CHANGES | {INVITE_RESEND, INVITE_REVOKE}


def staff_sheet(world, card):
    # 1290 sweep: queue a printable staff sheet targeting the live card under the control's requester; backend/apps/card_designs/views_staff_card_output.py:82-105 and serializers_staff_cards.py:68-74
    from apps.card_designs.jobs import enqueue

    job, created = enqueue(world.actor, world.space, "bulk_sheet", scope="staff_cards", targets=[card.pk])
    assert created
    return job


def card_command(case, world, objects):
    # 1290 sweep: issue to an active staff-track row and use the same person's community-card photo for cutouts; backend/apps/card_designs/views_staff_cards.py:42-76 and cutouts.py:29-40
    from apps.card_designs import staff_card_services
    from apps.makerspaces.member_card_services import issue_card
    from tests.census.adapters.d07_sweep_batch05_cards import cutout
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.rbac_f6_helpers import community_member
    from tests.shop.helpers import switch

    space = type(world.space).objects.get(pk=world.space.pk)
    if case == CARD_ISSUE:
        switch(space, "membership.staff_cards_auto_issue", on=False)
    community = community_member(space, f"d07-staff-card-{uuid4().hex[:8]}")
    target = assign_builtin_roles(community.user, space, "inventory_manager")
    if case == CARD_ISSUE:
        assert staff_card_services.live_card(target) is None
        return {}, {"membership_id": target.pk}, None, target
    card = staff_card_services.live_card(target) or staff_card_services.issue(world.actor, target)
    if case == CARD_LIST:
        return {}, None, {"q": community.user.username}, card
    if case == CARD_JOBS:
        return {}, None, None, staff_sheet(world, card)
    original = issue_card(world.actor, community)
    _, body, _ = cutout(world, original, case[1], objects, kind="member_card")
    return {"pk": card.pk}, body, None, card


def invitation_command(case, world):
    # 1290 sweep: list, rotate or revoke an open invitation; validate distinct built-in roles for bulk invitation; backend/apps/accounts/services_staff_invitations.py:64-92,94-124 and backend/apps/admin_api/views_staff_bulk.py:53-73
    from apps.accounts.services_staff_invitations import issue

    email = f"d07-invite-{uuid4().hex[:12]}@example.test"
    if case == BULK_INVITE:
        return {}, {"invites": [{"email": email, "roles": ["inventory_manager", "handover"]}]}, None, email
    row, _ = issue(world.actor, world.space.pk, email=email, roles=["inventory_manager"])
    bindings = {} if case == INVITE_LIST else {"invitation_id": row.pk}
    return bindings, None, None, row


def _mail_can_be_sent():
    from apps.integrations.models import PlatformEmailSettings

    config = PlatformEmailSettings.load()
    config.email_provider, config.from_email = "resend", "d07@example.test"
    config.set_email_provider_config({"api_key": "d07-provider-key"})
    config.save()


def command(case, world, objects):
    if case in CARDS:
        return card_command(case, world, objects)
    if case in INVITATIONS:
        return invitation_command(case, world)

    # 1290 sweep: use separate staff rows for role lifecycle and an ordinary community account for password reset; backend/apps/accounts/staff_account_lifecycle.py:45-75 and backend/apps/admin_api/services_user_access.py:25-48,89-118
    from apps.accounts.staff_account_lifecycle import revoke
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.rbac_f6_helpers import community_member

    community = community_member(world.space, f"d07-person-{uuid4().hex[:8]}")
    if case == RESET:
        _mail_can_be_sent()  # a person with a confirmed address gets the reset e-mail, never a shown password
        return {"pk": community.user_id}, {}, None, community.user
    row = assign_builtin_roles(community.user, world.space, "inventory_manager")
    if case == RESTORE:
        row = revoke(world.actor, world.space.pk, row.pk, reason="D07 retained role")
    body = {CHANGE: {"roles": ["booking_manager"]}, REVOKE: {"reason": "D07 revoke role"}}.get(case)
    return {"membership_id": row.pk}, body, None, row


def assert_control(case, response, witness):
    # 1290 sweep: tie ordinary staff projections to the addressed row and require state and privacy fields; backend/apps/accounts/views_staff_invitations.py:39-80, pii_presentation.py:119-131 and backend/apps/admin_api/views_staff_roles.py:118-148
    data = response.data
    if case == CARD_LIST:
        row, = data["results"]
        assert data["count"] == 1
        assert (row["membership_id"], row["card"]["id"], row["card"]["status"]) == (
            witness.membership_id, witness.pk, "valid")
    elif case == CARD_ISSUE:
        assert data["status"] == "valid" and data["number"].startswith("STF-")
    elif case == CARD_JOBS:
        assert (witness.pk, "staff_cards", "bulk_sheet", "queued", 1) in {
            (row["id"], row["scope"], row["kind"], row["state"], row["total"]) for row in data}
    elif case in CUTOUTS:
        state, use = {"DELETE": ("none", "original"), "PATCH": ("done", "cutout"),
                      "POST": ("queued", "original")}[case[1]]
        assert (data["available"], data["state"], data["use"]) == (True, state, use)
        if case[1] == "PATCH":
            assert data["image_url"] and data["width"] > 0 and data["height"] > 0
    elif case == INVITE_LIST:
        row = next(row for row in data["results"] if row["id"] == witness.pk)
        assert (row["email"], row["roles"], row["revoked_at"]) == (witness.email, ["inventory_manager"], None)
        assert "token" not in row and "pii_masked" not in row
    elif case in {INVITE_RESEND, INVITE_REVOKE}:
        assert (data["email"], data["roles"], data["makerspace"]) == (
            witness.email, ["inventory_manager"], witness.makerspace_id)
        assert "token" not in data and "pii_masked" not in data
        if case == INVITE_RESEND:
            assert data["id"] != witness.pk and data["revoked_at"] is None and data["delivery_status"]
        else:
            assert data["id"] == witness.pk and data["revoked_at"]
    elif case == BULK_INVITE:
        assert data["invited"] == len(data["invitation_ids"]) == len(data["delivery"]) == 1
        assert data["invitation_ids"][0] > 0
    elif case == RESET:
        assert (data["username"], data["outcome"], data["temporary_password"]) == (witness.username, "email_sent", None)
    else:
        assert (data["id"], data["user_id"], data["email"]) == (witness.pk, witness.user_id, witness.user.email)
        assert "pii_masked" not in data
        assert data["roles"] == (["booking_manager"] if case == CHANGE else ["inventory_manager"])
        if case == REVOKE:
            assert data["status"] == "revoked" and data["revoked_at"]
            assert data["revocation_reason"] == "D07 revoke role"
        else:
            assert (data["status"], data["revoked_at"], data["revocation_reason"]) == ("active", None, "")
