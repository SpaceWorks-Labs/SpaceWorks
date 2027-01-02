"""D07 inventory lane A, part 1: admin_api state builders and facts for the generated slot/tenantless probes.

Every builder is `fn(operation, world) -> path bindings` and builds its state through the REAL writer (the same service the
route calls), inside `boundary_tenant_write`, so the HOME control is a genuine success and a foreign/missing equality proves
something. Nothing here relaxes an expectation. Importing this module never touches the database.

* staff targets: another person's staff-track row (the self row is refused by `require_authority`); `restore` needs a
  REVOKED row, made by `staff_account_lifecycle.revoke`; machine scope needs a Machine Manager.
* member targets: a member-track row of another person.
* member units / plan units: a unit made by `member_units.create_unit`, a plan carrying it (`set_plan_units`).
* guest-pass waiver / minor consent: the active waiver and guardian-terms made by the publishers.
"""

STAFF_ROUTES = {"admin-staff-roles-detail": "inventory_manager", "admin-staff-roles-revoke": "inventory_manager",
                "admin-staff-roles-restore": "inventory_manager", "admin-staff-unit-scope": "inventory_manager",
                "admin-membership-machine-scope": "machine_manager"}
MEMBER_ROUTES = {"admin-membership-role-assign", "admin-membership-unit"}


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def staff_target(operation, world):
    role = STAFF_ROUTES.get(operation.bare_name)
    if role is None:
        return {}
    from apps.accounts import staff_account_lifecycle as lifecycle
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import staff_account
    username = f"d07a-{operation.bare_name[:30]}-{world.space.pk}"
    with _write(world):
        user = User.objects.filter(username=username).first() or staff_account(world.space, username, role)
        row = MakerspaceMembership.staff_tracks.get(user=user, makerspace=world.space)
        if operation.bare_name == "admin-staff-roles-restore" and row.status == "active":
            lifecycle.revoke(world.actor, world.space.pk, row.pk, reason="D07 lane A restore control")
    return {"membership_id": row.pk}


def member_target(operation, world):
    if operation.bare_name not in MEMBER_ROUTES:
        return {}
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    username = f"d07a-member-{world.space.pk}"
    with _write(world):
        user = User.objects.filter(username=username).first() or User.objects.create_user(
            username=username, email=username + "@example.test", display_name=username,
            access_status=User.AccessStatus.ACTIVE)
        row = MakerspaceMembership.objects.filter(user=user, makerspace=world.space).first()
        if row is None:
            role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
            row = MakerspaceMembership.objects.create(user=user, makerspace=world.space, assigned_role=role,
                                                      role=role.legacy_role or "custom", status="active")
    return {"membership_id": row.pk}


MEMBER_ACTOR_NAMES = {"public-inventory-watch", "v1:public-inventory-watch", "hardware_requests:equipment-kit-public-detail",
                      "hardware_requests:equipment-kit-public-list"}


def _ensure_member(world):
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    with _write(world):
        if not MakerspaceMembership.objects.filter(user=world.actor, makerspace=world.space).exists():
            role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
            MakerspaceMembership.objects.create(user=world.actor, makerspace=world.space, assigned_role=role,
                                                role=role.legacy_role or "custom", status="active")


def _other_member(world):
    """A second active member: staff never log their own hours (decision 2187)."""
    from apps.makerspaces.models import MakerspaceMembership
    from apps.accounts.models import User
    from tests.return_helpers import make_user
    username = f"d07a-volunteer-{world.space.pk}"
    with _write(world):
        member = User.objects.filter(username=username).first() or make_user(username)
        if not MakerspaceMembership.objects.filter(user=member, makerspace=world.space).exists():
            from apps.makerspaces.models import MakerspaceRole
            role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
            MakerspaceMembership.objects.create(user=member, makerspace=world.space, assigned_role=role,
                                                role=role.legacy_role or "custom", status="active")
    return member


def assert_own_hours_refused(world):
    from datetime import date
    import pytest
    from apps.makerspaces import volunteer_hours
    from apps.makerspaces.models import VolunteerHourEntry
    _ensure_member(world)
    with _write(world):
        before = VolunteerHourEntry.objects.filter(makerspace=world.space, member=world.actor).count()
        with pytest.raises(volunteer_hours.CommunityError) as refused:
            volunteer_hours.log_hours(world.actor, world.space, world.actor, minutes=60, worked_on=date.today(),
                                      description="D07 own shift", by_staff=True)
        assert refused.value.error_code == "self_verification_forbidden"
        assert VolunteerHourEntry.objects.filter(makerspace=world.space, member=world.actor).count() == before


def member_actor(operation, world):
    """Routes answered to a MEMBER (`active_membership`): the census actor is staff, so give the same person the member-track
    row a member account always has (`make_membership`: the tenant's seeded Member role). Real rows, no authority shortcut."""
    if operation.bare_name.startswith(("member-admission", "member-join-prefill")):  # applicants are NOT members (lane E builds their request)
        return {}
    if ("/member/" in operation.path and "/day-passes/" not in operation.path) or operation.bare_name in MEMBER_ACTOR_NAMES:  # a day-pass buyer is NOT a member
        _ensure_member(world)
    return {}


def volunteer_rows(operation, world):
    """The volunteer lists need a witness: hours logged by staff (approved at once) and the credit they convert into."""
    if operation.bare_name not in {"admin-volunteer-hours", "admin-volunteer-credits"} or operation.method != "GET":
        return {}
    from datetime import date
    from apps.makerspaces import volunteer_credit, volunteer_hours
    from apps.makerspaces.models import VolunteerHourEntry
    member = _other_member(world)
    assert_own_hours_refused(world)
    with _write(world):
        if not VolunteerHourEntry.objects.filter(makerspace=world.space, member=member).exists():
            volunteer_hours.log_hours(world.actor, world.space, member, minutes=60, worked_on=date.today(),
                                      description="D07 lane A", by_staff=True)
        if operation.bare_name == "admin-volunteer-credits":
            from apps.makerspaces.models_community_policy import CommunityPolicy
            CommunityPolicy.objects.update_or_create(makerspace=world.space, defaults={
                "volunteer_minutes_per_credit": 60, "volunteer_credit_kind": "free_days", "volunteer_credit_days": 1})
            volunteer_credit.convert_available_minutes(world.actor, world.space, member, currency="usd")
    return {}


STAFF_LISTS = {"admin-users-inventory-managers": "inventory_manager", "admin-users-machine-managers": "machine_manager",
               "admin-users-event-managers": "event_manager", "admin-users-booking-managers": "booking_manager",
               "admin-users-handover": "handover"}


def staff_list_witness(operation, world):
    """The legacy staff lists answer one role's staff-track rows of the actor's scope: a real person holding that role is the witness.
    (`users/space-managers` lists nothing to a Space Manager by design, so it has no admitted control and is a hint-only case.)"""
    role = STAFF_LISTS.get(operation.bare_name)
    if role is None or operation.method != "GET":
        return {}
    from apps.accounts.models import User
    from tests.fixed_roles.helpers import staff_account
    username = f"d07a-list-{role}-{world.space.pk}"
    with _write(world):
        if not User.objects.filter(username=username).exists():
            staff_account(world.space, username, role)
    return {}


PUBLIC_SPACE_NAMES = {"public-booking-resource", "public-booking-website", "public-booking-website-image", "public-space-availability",
                      "public-bookable-space-list", "public-booking-submit"}


def public_space(operation, world):
    """The public booking routes read `is_public` + `is_active` spaces (`bookings.website_visibility.public_spaces`): the census
    room is made public through its own flags (the owner's two switches, no other state)."""
    if operation.bare_name not in PUBLIC_SPACE_NAMES:
        return {}
    from apps.bookings.models import BookableSpace
    from tests.census.adapters.d07_models import local_row
    with _write(world):
        room = local_row(BookableSpace, world)
        BookableSpace.objects.filter(pk=room.pk).update(is_public=True, is_active=True)
    return {}


QUIZ_ROUTES = {"admin-quiz-attempts", "member-quiz-attempts", "member-quizzes"}


def quiz_attempt(operation, world):
    """The quiz lists need a witness: a quiz (`services_quiz.create_quiz`) and a member's attempt at it (`submit_attempt`)."""
    if operation.bare_name not in QUIZ_ROUTES or operation.method != "GET":
        return {}
    from apps.forms_quiz.models import QuizAttempt
    from tests.census.adapters.d07_route_inputs_r13 import attempt_row
    _ensure_member(world)
    with _write(world):
        if not QuizAttempt.objects.filter(makerspace=world.space).exists():
            attempt_row(world)
    return {}


def failed_email(operation, world):
    """`retry` accepts only a FAILED (or stalled SENDING) log with stored content (`integrations.services.retry_email_log`): a
    failed log of this space, bound as the route's `pk` (the probe's explicit-target path, `EXPLICIT_NAMES`)."""
    if operation.bare_name != "admin-email-log-retry":
        return {}
    from apps.integrations.models_email import EmailLog
    with _write(world):
        row = EmailLog.objects.filter(makerspace=world.space, subject="D07 lane A retry").first() or EmailLog.objects.create(
            makerspace=world.space, to_email="d07a-retry@example.test", subject="D07 lane A retry", text_body="retry me",
            status=EmailLog.Status.FAILED, error="D07 census failure")
    return {"pk": row.pk}


def home_unit(world):
    from apps.makerspaces.member_units import create_unit
    from apps.makerspaces.models_member_units import MemberUnit
    with _write(world):
        return MemberUnit.objects.filter(makerspace=world.space, archived_at__isnull=True).order_by("pk").first() or create_unit(
            world.actor, world.space, name="D07 lane A unit")


def unit_plan(operation, world):
    if operation.bare_name != "admin-plan-units":
        return {}
    from apps.makerspaces.member_unit_assign import set_plan_units
    from apps.makerspaces.models import MembershipPlan
    from tests.census.adapters.d07_models import local_row
    plan = local_row(MembershipPlan, world)  # the census plan row (registered in world.objects, the one the shared probe binds)
    unit = home_unit(world)
    with _write(world):
        set_plan_units(world.actor, plan, [unit.pk])
    return {"plan_id": plan.pk}


def waiver(operation, world):
    from apps.makerspaces import minors, waiver_services
    from apps.makerspaces.models import MakerspaceWaiver
    from apps.makerspaces.models_minors import GuardianConsentTerms
    if operation.bare_name == "admin-guest-pass-waiver":
        with _write(world):
            if not MakerspaceWaiver.objects.filter(makerspace=world.space, is_active=True).exists():
                waiver_services.publish_waiver(world.actor, world.space, "D07 lane A waiver", "d07a-1")
    elif operation.bare_name == "admin-minor-consent-record":
        with _write(world):
            if not GuardianConsentTerms.objects.filter(makerspace=world.space, is_active=True).exists():
                minors.publish_terms(world.actor, world.space, "D07 lane A guardian terms", "d07a-1")
    if operation.bare_name in {"admin-guest-pass-waiver", "admin-guest-pass-revoke"}:
        from apps.makerspaces.models import GuestPass
        from tests.census.adapters.d07_models import local_row
        row = local_row(GuestPass, world)  # staff know a sponsored guest only once the guest took part (2335)
        with _write(world):
            GuestPass.objects.filter(pk=row.pk).update(status=GuestPass.Status.ACTIVE)
        return {"pass_id": row.pk}
    return {}


def facts(operation, world):
    name, method = operation.bare_name, operation.method
    if name == "admin-member-unit-move" and method == "POST":
        return {"parent_id": None}
    if name in {"admin-membership-unit", "admin-staff-unit-scope"} and method == "PUT":
        return {"unit_id": home_unit(world).pk}  # `UnitAssignmentSerializer`: one unit, null lifts it
    if name == "admin-plan-units" and method == "PUT":
        return {"unit_ids": [home_unit(world).pk]}
    if name == "admin-staff-roles-detail" and method == "PATCH":
        return {"roles": ["inventory_manager"]}  # the target's own role: a valid, distinct, built-in set
    if name == "admin-membership-machine-scope" and method == "PUT":
        return {"machine_type_ids": [], "machine_ids": []}
    if name == "admin-membership-role-assign" and method == "PATCH":
        from apps.makerspaces.models import MakerspaceRole
        return {"role_ids": [MakerspaceRole.objects.get(makerspace=world.space, slug="member").pk]}
    if name == "admin-makerspaces" and method == "POST":
        return {**{key: "https://hooks.example.test/d07" for key in ("slack_webhook_url", "mattermost_webhook_url", "discord_webhook_url")},
                "smtp_port": 587}
    return {}


BUILDERS = [failed_email, member_actor, public_space, quiz_attempt, volunteer_rows, staff_list_witness, staff_target, member_target, unit_plan, waiver]
FACTS = [facts]
