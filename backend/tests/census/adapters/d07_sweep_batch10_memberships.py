"""Community and staff lifecycle subjects for the D07 role controls."""
from datetime import timedelta
from uuid import uuid4


CONSENTS = ("admin-membership-consents", "GET")
ERASURE_REJECT = ("admin-membership-erasure-reject", "POST")
ERASURE_QUEUE = ("admin-membership-erasure-requests", "GET")
EXTEND = ("admin-membership-extend", "POST")
HISTORY = ("admin-membership-history", "GET")
INVITATION = ("admin-membership-invitations", "POST")
INVITE_LINKS = ("admin-membership-invite-links", "GET")
PLANS = ("admin-membership-plans", "GET")
RECORD = ("admin-membership-record", "GET")
WORKLIST = ("admin-membership-renewal-worklist", "GET")
REQUEST_APPROVE = ("admin-membership-request-approve", "POST")
REQUEST_QUEUE = ("admin-membership-requests", "GET")
REVOKE = ("admin-membership-revoke", "DELETE")
ROLE = ("admin-membership-role-m2", "PATCH")
RENEWAL_APPROVE = ("admin-membership-term-approve-renewal", "POST")
TERMS_LIST = ("admin-membership-terms", "GET")
TERMS_CREATE = ("admin-membership-terms", "POST")
TITLES = ("admin-membership-titles", "GET")
TITLE_LIST = ("admin-membership-title-assignments", "GET")
TITLE_ASSIGN = ("admin-membership-title-assignments", "POST")
TITLE_UNASSIGN = ("admin-membership-title-unassign", "DELETE")
BULK = ("admin-member-register-bulk", "POST")
WAIVER = ("admin-membership-waiver-witness", "POST")
ROSTER = ("admin-memberships-roster", "GET")
MINORS = ("admin-minors", "GET")
EVENT_HISTORY = ("admin-member-event-history", "GET")

QUERY_CASES = {REQUEST_QUEUE, ROSTER}
TERM_CASES = {PLANS, HISTORY, EXTEND, WORKLIST, RENEWAL_APPROVE, TERMS_LIST, TERMS_CREATE}
TITLE_CASES = {TITLES, TITLE_LIST, TITLE_ASSIGN, TITLE_UNASSIGN, BULK}
CASES = TERM_CASES | TITLE_CASES | QUERY_CASES | {
    CONSENTS, ERASURE_REJECT, ERASURE_QUEUE, INVITATION, INVITE_LINKS, RECORD, REQUEST_APPROVE,
    REVOKE, ROLE, WAIVER, MINORS, EVENT_HISTORY,
}
NOTE = "D07 desk decision"


def new_member(world):
    from tests.rbac_f6_helpers import community_member

    return community_member(world.space, f"d07-membership-{uuid4().hex[:10]}")


def term_command(case, world):
    # 1290 sweep: open a real rolling term and history event, with a near end date and a plan that requires renewal approval; backend/apps/makerspaces/membership_plan_services.py:49-115, membership_renewal_desk.py:32-58,98-146 and membership_renewal_conditions.py:115-132
    from django.utils import timezone
    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.models import MembershipPlan

    plan = MembershipPlan.objects.create(makerspace=world.space, name="D07 rolling term", interval="custom_days",
                                         custom_days=21, payment_mode="free", auto_renew=True, renewal_requires_approval=True)
    if case == PLANS:
        return {}, None, plan
    member = new_member(world)
    if case == TERMS_CREATE:
        return {"pk": member.pk}, {"plan_id": plan.pk}, member
    term = create_term(world.actor, member, plan, starts_at=timezone.now() - timedelta(days=16))
    if case == EXTEND:
        return {"pk": member.pk}, {"days": 5, "reason": NOTE}, term
    if case == RENEWAL_APPROVE:
        return {"pk": term.pk}, None, term
    return {"pk": member.pk} if case != WORKLIST else {}, None, term


def title_command(case, world):
    # 1290 sweep: bind a real local title and leave a different assignment after removal; backend/apps/admin_api/views_membership_records.py:48-85 and backend/apps/makerspaces/member_register_bulk.py:71-78,110-151
    from apps.makerspaces.membership_titles import assign
    from tests.census.adapters.d07_sweep_batch04_cards import new_title

    title = new_title(world)
    if case == TITLES:
        return {}, None, title.pk
    member = new_member(world)
    if case == BULK:
        return {}, {"action": "assign_title", "title_id": title.pk, "membership_ids": [member.pk]}, member.pk
    if case == TITLE_ASSIGN:
        return {"pk": member.pk}, {"title_id": title.pk, "primary": True}, title.pk
    assign(world.actor, member, title, primary=True)
    if case == TITLE_LIST:
        return {"pk": member.pk}, None, title.pk
    retained = new_title(world)
    assign(world.actor, member, retained, primary=False)
    return {"pk": member.pk, "title_id": title.pk}, None, retained.pk


def admission_command(case, world):
    # 1290 sweep: use the tenant's Member role and a verified applicant waiting for staff review; backend/apps/admin_api/views_member_memberships.py:144-209 and backend/apps/makerspaces/membership_legacy.py:36-66
    from django.utils import timezone
    from apps.makerspaces import membership_services
    from apps.makerspaces.models import MembershipRequest
    from tests.return_helpers import make_user

    username = f"d07-admit-{uuid4().hex[:12]}"
    role = world.space.roles.get(slug="member")
    if case == INVITATION:
        email = f"{username}@example.test"
        return {}, {"role_id": role.pk, "invite_email": email}, email
    applicant = make_user(username, access_status="active", email_verified_at=timezone.now())
    outcome = membership_services.request_membership(applicant, world.space)
    row = MembershipRequest.objects.get(pk=outcome["request_id"])
    assert (row.user_id, row.state) == (applicant.pk, "requested")
    if case == REQUEST_QUEUE:
        return {}, None, row
    return {"pk": row.pk}, {"role_id": role.pk}, applicant.pk


def staff_command(case, world):
    # 1290 sweep: exercise staff-role changes with a different active, non-manager staff row; backend/apps/admin_api/views_member_memberships.py:256-272 and views_users.py:85-104
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import staff_account

    target = staff_account(world.space, f"d07-staff-target-{uuid4().hex[:10]}", "machine_manager")
    row = MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=target)
    if case == REVOKE:
        return {"pk": row.pk}, None, row
    return {"pk": row.pk}, {"role_id": world.space.roles.get(slug="event_manager").pk}, row


def member_command(case, world):
    # 1290 sweep: seed the explicit community member and build each dependent row through its lifecycle writer; backend/apps/admin_api/views_membership_records.py:26-45,88-107 and views_membership_erasure_import.py:134-162
    from apps.makerspaces import membership_consent, membership_erasure, membership_records, minors, waiver_services

    member = new_member(world)
    if case == CONSENTS:
        from apps.makerspaces.membership_admission_settings import update_settings

        update_settings(world.actor, world.space, {"consent_purposes": [{"key": "d07", "label": "D07 consent"}],
                                                   "privacy_notice_version": "d07-v1"})
        consent = membership_consent.give(member.user, member, "d07")
        return {"pk": member.pk}, None, consent
    if case in {ERASURE_QUEUE, ERASURE_REJECT}:
        requested = membership_erasure.request_erasure(member.user, member)
        if case == ERASURE_QUEUE:
            return {}, None, requested
        return {"pk": requested.pk}, {"note": NOTE}, requested
    if case == RECORD:
        record = membership_records.update_record(world.actor, member, {"state_code": "27"})
        return {"pk": member.pk}, None, record
    if case == WAIVER:
        waiver = waiver_services.publish_waiver(world.actor, world.space, "D07 workshop safety waiver", "d07-v1")
        return {"pk": member.pk}, None, waiver
    if case == MINORS:
        # 1290 sweep: record a minor through the real policy and use a separate local guardian; backend/apps/makerspaces/minors.py:113-143
        guardian = new_member(world)
        profile = minors.record_minor(world.actor, world.space, member.user, declared_under_age=True,
                                      guardian_user=guardian.user)
        return {}, None, profile
    return {}, None, member


def command(case, world):
    if case in TERM_CASES:
        return term_command(case, world)
    if case in TITLE_CASES:
        return title_command(case, world)
    if case in {INVITATION, REQUEST_APPROVE, REQUEST_QUEUE}:
        return admission_command(case, world)
    if case in {ROLE, REVOKE}:
        return staff_command(case, world)
    if case == EVENT_HISTORY:
        # 1290 sweep: bind the route's user to a real local attendee with a visible registration; backend/apps/events/views_event_history.py:65-81 and member_history.py:66-94
        from tests.census.adapters.d07_sweep_batch05_events import event, participant

        registration = participant(event(world, ended=True), status="attended")
        return {"user_id": registration.member_id}, None, registration
    if case == INVITE_LINKS:
        # 1290 sweep: seed a live link using the digest-only writer; backend/apps/makerspaces/membership_invite_links.py:30-63
        from apps.makerspaces.membership_invite_links import create_link

        link, _code = create_link(world.actor, world.space, label="D07 invitation link")
        return {}, None, link
    return member_command(case, world)


def assert_control(case, prepared, response, witness):
    # 1290 sweep: match the returned lifecycle row to the addressed fixture in addition to the declared witness; backend/apps/admin_api/views_membership_desk.py:67-126 and views_membership_records.py:26-107
    data = getattr(response, "data", None)
    if case == ERASURE_QUEUE:
        assert witness.pk in {row["id"] for row in data["results"]}
    elif case in {PLANS, TERMS_LIST, CONSENTS, INVITE_LINKS}:
        assert witness.pk in {row["id"] for row in data}
    elif case in QUERY_CASES:
        assert (data["count"], [row["id"] for row in data["results"]]) == (1, [witness.pk])
    elif case == HISTORY:
        assert ("active", witness.plan.name) in {(row["kind"], row["plan"]) for row in data}
    elif case == WORKLIST:
        assert (witness.membership_id, witness.pk) in {(row["id"], row["desk"]["term_id"]) for row in data}
    elif case == TERMS_CREATE:
        assert (data["membership"], data["plan"], data["status"]) == (witness.pk, prepared.body["plan_id"], "active")
    elif case == RENEWAL_APPROVE:
        assert (data["id"], data["plan"], data["status"]) == (witness.pk, witness.plan_id, "active")
    elif case == EXTEND:
        from django.utils.dateparse import parse_datetime

        assert (data["id"], parse_datetime(data["ends_at"])) == (witness.pk, witness.ends_at + timedelta(days=5))
    elif case == TITLES:
        assert witness in {row["id"] for row in data}
    elif case in {TITLE_LIST, TITLE_ASSIGN, TITLE_UNASSIGN}:
        assert [row["title"]["id"] for row in data] == [witness]
    elif case == BULK:
        assert data == [{"id": witness, "ok": True, "code": ""}]
    elif case == INVITATION:
        assert (data["invite_email"], data["state"], data["assigned_role"]["id"]) == (
            witness, "invited", prepared.body["role_id"])
    elif case == REQUEST_APPROVE:
        assert (data["user"]["id"], data["status"], data["assigned_role"]["id"]) == (
            witness, "active", prepared.body["role_id"])
    elif case == ROLE:
        assert (data["id"], data["user"]["id"], data["role_ids"]) == (witness.pk, witness.user_id, [prepared.body["role_id"]])
    elif case == ERASURE_REJECT:
        assert (data["id"], data["status"], data["decision_note"]) == (witness.pk, "rejected", NOTE)
    elif case == RECORD:
        assert data["state_code"] == witness.state_code and data["updated_at"] is not None
    elif case == WAIVER:
        assert (data["membership_id"], data["waiver_id"], data["waiver_version"]) == (
            prepared.bindings["pk"], witness.pk, witness.version)
        assert data["witnessed_at"] is not None
    elif case == MINORS:
        assert (witness.pk, witness.user_id, True, "none") in {
            (row["id"], row["user_id"], row["declared_under_age"], row["consent_state"]) for row in data["results"]}
        assert all("date_of_birth" not in row for row in data["results"])
    elif case == EVENT_HISTORY:
        assert (witness.pk, witness.event_id, "attended") in {
            (row["registration_id"], row["event"]["id"], row["status"]) for row in data["registrations"]}
