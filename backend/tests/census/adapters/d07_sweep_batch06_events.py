"""Route-local event lifecycle, ticket and speaker controls for the role census."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4


REGISTRATION_STATES = {
    "admin-event-registration-approve": "registered",
    "admin-event-registration-reject": "rejected",
    "admin-event-registration-promote": "registered",
    "admin-event-registration-correct-attendance": "registered",
    "admin-event-registration-restore": "registered",
}
PAYABLE = {"admin-event-registration-collect-payment", "admin-event-registration-pay-link"}
REVOKES = {"admin-event-invite-revoke", "admin-event-promo-revoke"}
CASES = {
    *((name, "POST") for name in REGISTRATION_STATES.keys() | PAYABLE | REVOKES),
    ("admin-event-publish", "POST"), ("admin-event-registration-list", "POST"),
    ("admin-event-money-settings", "PATCH"), ("admin-event-organizers", "PUT"),
    ("admin-event-promos", "POST"), ("admin-event-speaker-candidates", "GET"),
    ("admin-event-speakers", "POST"),
}


def new_event(world, *, publish=False, approval=False, capacity=8, amount=Decimal("0"), running=False):
    # 1290 sweep: use a real draft and publish only for routes that need live registration; backend/apps/events/services_event_details.py:21-29 and services_lifecycle.py:55-85
    from django.utils import timezone
    from apps.events import services

    now = timezone.now()
    start = now - timedelta(minutes=10) if running else now + timedelta(days=3)
    target = services.create_event(makerspace=world.space, actor=world.actor, title="D07 workshop",
        description="", location="Workshop", location_kind="indoor", is_public=True,
        starts_at=start, ends_at=start + timedelta(hours=2), capacity=capacity,
        registration_audience="accounts", registration_requires_approval=approval, payment_amount=amount)
    # persona-fx-events-r2 F12: `members` is refused as an explicit choice while the world space has no membership
    # module (decision 2150), so the event is created for accounts and keeps its earlier members-only audience as a
    # stored value, which the refusal never touches.
    type(target).objects.filter(pk=target.pk).update(registration_audience="members")
    target.refresh_from_db()
    return services.publish(target, actor=world.actor) if publish else target


def member(world, prefix="guest"):
    from django.utils import timezone
    from tests.events.checkin_helpers import make_member

    person = make_member(world.space, username=f"d07-{prefix}-{uuid4().hex[:8]}")
    person.email_verified_at = timezone.now()
    person.save(update_fields=["email_verified_at"])
    return person


def registration_command(world, name):
    # 1290 sweep: stage approval, manual promotion, attendance and cancellation through the workflow; backend/apps/events/services_registration_state.py:86-184,237-246 and services_registration_tools.py:118-142
    from apps.events import services
    from apps.events.orders_pay_link import member_payments_url
    from apps.events.services_checkin import pending_ticket_charge

    approval = name in {"admin-event-registration-approve", "admin-event-registration-reject",
                        "admin-event-registration-promote"}
    promote = name == "admin-event-registration-promote"
    correction = name == "admin-event-registration-correct-attendance"
    target = new_event(world, publish=True, approval=approval, capacity=1 if promote else 8,
                       amount=Decimal("15.00") if name in PAYABLE else Decimal("0"), running=correction)
    person = member(world)
    if name == "admin-event-registration-list":
        return {"pk": target.pk}, {"member_id": person.pk}, None, (target, person)

    if promote:
        first = services.register(target, member=member(world), actor=world.actor, staff_registration=True)
        first = services.approve_registration(first, actor=world.actor)
        assert first.status == "registered"
    row = services.register(target, member=person, actor=world.actor, staff_registration=True)
    if promote:
        row = services.approve_registration(row, actor=world.actor)
        assert row.status == "waitlisted"
        services.cancel_registration(first, actor=world.actor)
    elif correction:
        row = services.mark_attended(row, actor=world.actor)
        assert row.status == "attended"
    elif name == "admin-event-registration-restore":
        row = services.cancel_registration(row, actor=world.actor)
        assert row.status == "cancelled"
    elif approval:
        assert row.status == "pending_approval"

    if name in PAYABLE:
        # 1290 sweep: collect an actual pending registration charge or return its account payment link; backend/apps/events/services_checkin.py:187-240 and orders_pay_link.py:19-45
        payment = pending_ticket_charge(row)
        assert payment is not None and payment.amount == Decimal("15.00")
        if name.endswith("collect-payment"):
            from apps.payments.maker_checker import requires_confirmation

            # 1290 sweep: retain maker-checker when enabled and expect its pending settlement; backend/apps/payments/reconciliation.py:195-202
            status = "pending" if requires_confirmation(world.space) else "paid_offline"
            return {"pk": row.pk}, {"method": "cash", "reference": "D07 ticket receipt"}, None, (payment.pk, status)
        return {"pk": row.pk}, {"send": False}, None, member_payments_url(world.space)
    return {"pk": row.pk}, None, None, row


def command(op, world, event_editor):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name = op.bare_name
    with boundary_tenant_write(world.space.pk):
        if name in REGISTRATION_STATES.keys() | PAYABLE | {"admin-event-registration-list"}:
            return registration_command(world, name)
        if name == "admin-event-money-settings":
            # 1290 sweep: read the settings row's CAS version and submit a real change; backend/apps/payments/views_event_money.py:83-103
            from apps.payments.models_event_money import EventMoneySettings

            row = EventMoneySettings.for_makerspace(world.space)
            return {}, {"expected_version": row.version, "prize_tds_enabled": not row.prize_tds_enabled}, None, row

        target = new_event(world)
        bindings = {"pk": target.pk}
        if name == "admin-event-publish":
            return bindings, {}, None, target
        if name == "admin-event-organizers":
            # 1290 sweep: assign an active organization whose roster includes both event editors; backend/apps/events/services_organizers.py:35-56
            from apps.organizations.models import Organization, OrganizationMembership

            org = Organization.objects.create(slug=f"d07-organizer-{uuid4().hex[:8]}", name="D07 organizer")
            for actor in (world.actor, event_editor):
                OrganizationMembership.objects.create(organization=org, user=actor)
            return bindings, {"organization_ids": [org.pk]}, None, org
        if name == "admin-event-promos":
            # 1290 sweep: a discount code needs exactly one positive discount; backend/apps/events/promos.py:33-40
            return bindings, {"kind": "discount", "percent_off": 15}, None, target
        if name in REVOKES:
            # 1290 sweep: revoke a live code issued by the addressed event; backend/apps/events/views_invites.py:53-71 and views_ticketing.py:53-71
            from apps.events.invites import create_invite
            from apps.events.promos import create_promo

            row, _ = (create_invite(target, actor=world.actor) if name == "admin-event-invite-revoke"
                      else create_promo(target, actor=world.actor, percent_off=15))
            return {"pk": row.pk}, None, None, row

        # 1290 sweep: search for and assign an actual scoped community member; backend/apps/events/views_speakers.py:39-48,88-100 and speaker_identity.py:24-60
        person = member(world, "speaker")
        if name == "admin-event-speaker-candidates":
            return bindings, None, {"search": person.username}, person
        return bindings, {"user_id": person.pk, "grant_check_in": False}, None, person


def assert_control(op, response, witness):
    # 1290 sweep: tie the declared response to the addressed event, registration, charge or speaker; backend/apps/events/views_admin_registrations.py:143-171,211-227, views_ticketing_staff.py:136-171 and views_speakers.py:39-48,88-100
    name = op.bare_name
    if (name, op.method) not in CASES:
        return
    data = response.data
    if name in REVOKES:
        assert data["id"] == witness.pk and data["revoked_at"] and "code" not in data
    elif name in REGISTRATION_STATES:
        key = "registration_id" if name.endswith("correct-attendance") else "id"
        assert (data[key], data["status"]) == (witness.pk, REGISTRATION_STATES[name])
    elif name == "admin-event-registration-list":
        target, person = witness
        assert (data["event_id"], data["name"], data["status"]) == (target.pk, person.display_name, "registered")
    elif name.endswith("collect-payment"):
        payment_id, status = witness
        assert data == {"payment_id": payment_id, "payment_status": status, "checkout_url": ""}
    elif name.endswith("pay-link"):
        assert data == {"pay_link": witness, "sent": False, "reason": ""}  # nothing was asked to be sent, so no reason
    elif name == "admin-event-money-settings":
        assert (data["version"], data["prize_tds_enabled"]) == (witness.version + 1, not witness.prize_tds_enabled)
    elif name == "admin-event-publish":
        assert (data["id"], data["status"]) == (witness.pk, "published")
    elif name == "admin-event-organizers":
        assert [row["id"] for row in data["organizers"]] == [witness.pk]
    elif name == "admin-event-promos":
        assert (data["kind"], data["percent_off"], bool(data["code"])) == ("discount", 15, True)
    elif name == "admin-event-speaker-candidates":
        assert [(row["id"], row["relation"]) for row in data["results"]] == [(witness.pk, "member")]
    else:
        assert (data["user"]["id"], data["status"]) == (witness.pk, "linked")
